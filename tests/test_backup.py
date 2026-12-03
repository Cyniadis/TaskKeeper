import copy
import html
import json
from datetime import date, timedelta

import pytest

from app.deps import build_services
from app.domain.grocery import GroceryItem, GroceryState
from app.domain.settings import PlanSettings, PriorityMode
from app.domain.task import Task, TaskKind
from app.persistence.backup import (
    MAX_BYTES, Backup, BackupError, parse_backup, restore,
)
from app.persistence.db import make_engine

TODAY = date(2026, 11, 28)


def populate(services) -> None:
    wash = Task(id="wash0001", name="Lessive", icon="👕", duration=5, frequency="1xsemaine",
                initial_priority=8, preferred_weekday=3, created_date=TODAY - timedelta(days=30),
                done_date=TODAY - timedelta(days=9))
    putaway = Task(id="putw0002", name="Ranger l'été \"é\"", icon="🧺", duration=10,
                   frequency="2xsemaine", prereq_id=wash.id, prereq_window_days=2,
                   created_date=TODAY, due_override=TODAY + timedelta(days=2))
    trier = Task(id="trie0003", name="Trier", kind=TaskKind.ONETIME, duration=30,
                 created_date=TODAY, due_override=TODAY)
    for t in (wash, putaway, trier):
        services.tasks.add(t)
    rice = GroceryItem(id="rice0001", name="Riz")
    rice.mark_bought(TODAY - timedelta(days=3))
    services.groceries.add(rice)
    services.groceries.add(GroceryItem(id="caviar01", name="Caviar", state=GroceryState.NOT_TO_BUY))
    services.settings.save(PlanSettings(daily_budget=75, flexibility=0.15,
                                        priority_mode=PriorityMode.PROPORTIONAL, overdue_min_days=3))
    services.plan.generate(TODAY)
    services.plan.toggle("trie0003")


def snapshot(services):
    return (
        sorted(services.tasks.get_all(), key=lambda t: t.id),
        sorted(services.groceries.get_all(), key=lambda g: g.id),
        services.settings.load(),
        services.plan._plan.get(),
    )


@pytest.fixture
def filled(services):
    populate(services)
    return services


@pytest.fixture
def exported(filled) -> dict:
    return json.loads(filled.backup.export_json(TODAY))


def payload(data) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode()


def text_of(response) -> str:
    """Texte de la réponse : espaces normalisés, entités HTML décodées."""
    return html.unescape(" ".join(response.text.split()))


# -- export -----------------------------------------------------------------------------

def test_export_structure(exported):
    assert exported["format"] == "taskkeeper-backup" and exported["version"] == 1
    assert exported["exported_on"] == "2026-11-28"
    assert {t["name"] for t in exported["tasks"]} == {"Lessive", 'Ranger l\'été "é"', "Trier"}
    assert len(exported["groceries"]) == 2
    assert exported["settings"]["daily_budget"] == 75
    assert exported["settings"]["priority_mode"] == "proportional"
    assert exported["plan"]["generated_on"] == "2026-11-28"
    assert any(i["completed"] for i in exported["plan"]["items"])


def test_export_of_empty_database(services):
    data = json.loads(services.backup.export_json(TODAY))
    assert data["tasks"] == [] and data["groceries"] == [] and data["plan"] is None
    assert data["settings"]["daily_budget"] == 60


def test_export_keeps_accents_readable(filled):
    assert "Ranger l'été" in filled.backup.export_json(TODAY)  # pas de é
    assert filled.backup.filename(TODAY) == "taskkeeper-2026-11-28.json"


# -- aller-retour ------------------------------------------------------------------------

def test_round_trip_restores_everything_identically(filled):
    before = snapshot(filled)
    text = filled.backup.export_json(TODAY)

    fresh = build_services(make_engine(None))
    summary = fresh.backup.restore_from(text.encode())
    assert (summary.tasks, summary.groceries, summary.plan_items) == (3, 2, 2)
    assert snapshot(fresh) == before


def test_restore_replaces_existing_data(filled):
    text = filled.backup.export_json(TODAY)
    filled.tasks.add(Task(name="Intruse", created_date=TODAY))
    filled.groceries.add(GroceryItem(name="Intrus"))
    filled.settings.save(PlanSettings(daily_budget=10))
    filled.plan.generate(TODAY + timedelta(days=1))

    filled.backup.restore_from(text.encode())
    assert "Intruse" not in [t.name for t in filled.tasks.get_all()]
    assert "Intrus" not in [g.name for g in filled.groceries.get_all()]
    assert filled.settings.load().daily_budget == 75
    assert filled.plan._plan.get().generated_on == TODAY


def test_restore_without_plan_clears_the_current_one(filled, exported):
    exported["plan"] = None
    summary = filled.backup.restore_from(payload(exported))
    assert summary.plan_items is None and filled.plan._plan.get() is None


def test_restored_data_is_usable_by_the_app(filled, client):
    client.post("/parametres/import", files={"file": ("b.json", filled.backup.export_json(TODAY), "application/json")})
    assert "Lessive" in client.get("/bibliotheque").text
    assert "Trier" in client.get("/").text            # liste du jour restaurée
    assert "Riz" in client.get("/courses").text


def test_utf8_bom_is_accepted(exported):
    assert parse_backup(b"\xef\xbb\xbf" + payload(exported)).tasks


# -- fichiers invalides : rien ne doit changer ----------------------------------------------

def broken(mutate):
    def build(data):
        data = copy.deepcopy(data)
        mutate(data)
        return data
    return build


INVALID = {
    "pas du json": lambda d: b"{ ceci n'est pas du json",
    "pas du texte": lambda d: b"\xff\xfe\x00\x01",
    "tableau": lambda d: b"[1, 2, 3]",
    "mauvais format": broken(lambda d: d.update(format="autre")),
    "mauvaise version": broken(lambda d: d.update(version=99)),
    "tâches absentes": broken(lambda d: d.pop("tasks")),
    "courses absentes": broken(lambda d: d.pop("groceries")),
    "réglages absents": broken(lambda d: d.pop("settings")),
    "type inconnu": broken(lambda d: d["tasks"][0].update(kind="autre")),
    "fréquence invalide": broken(
        lambda d: next(t for t in d["tasks"] if t["kind"] == "recurring").update(frequency="souvent")),
    "durée négative": broken(lambda d: d["tasks"][0].update(duration=-5)),
    "durée booléenne": broken(lambda d: d["tasks"][0].update(duration=True)),
    "jour préféré hors limites": broken(lambda d: d["tasks"][0].update(preferred_weekday=9)),
    "date invalide": broken(lambda d: d["tasks"][0].update(done_date="hier")),
    "nom vide": broken(lambda d: d["tasks"][0].update(name="  ")),
    "id en double": broken(lambda d: d["tasks"][1].update(id=d["tasks"][0]["id"])),
    "prérequis inconnu": broken(lambda d: d["tasks"][0].update(prereq_id="zzz")),
    "état de course inconnu": broken(lambda d: d["groceries"][0].update(state="bizarre")),
    "réglage hors limites": broken(lambda d: d["settings"].update(daily_budget=100000)),
    "mode inconnu": broken(lambda d: d["settings"].update(priority_mode="magique")),
    "ligne de liste inconnue": broken(lambda d: d["plan"]["items"][0].update(task_id="zzz")),
    "ligne de liste en double": broken(lambda d: d["plan"]["items"].append(dict(d["plan"]["items"][0]))),
}


@pytest.mark.parametrize("name", list(INVALID))
def test_invalid_file_is_refused_and_changes_nothing(filled, exported, name):
    before = snapshot(filled)
    build = INVALID[name]
    data = build(exported) if build.__code__.co_argcount else build()
    data = data if isinstance(data, bytes) else payload(data)
    with pytest.raises(BackupError):
        filled.backup.restore_from(data)
    assert snapshot(filled) == before


def test_prereq_loop_is_refused(exported):
    ids = {t["name"]: t for t in exported["tasks"]}
    ids["Lessive"]["prereq_id"] = ids['Ranger l\'été "é"']["id"]   # Lessive ↔ Ranger
    with pytest.raises(BackupError, match="boucle"):
        parse_backup(payload(exported))


def test_prereq_on_onetime_task_is_refused(exported):
    ids = {t["name"]: t for t in exported["tasks"]}
    ids["Lessive"]["prereq_id"] = ids["Trier"]["id"]
    with pytest.raises(BackupError, match="prérequis"):
        parse_backup(payload(exported))


def test_oversized_file_is_refused(exported):
    with pytest.raises(BackupError, match="volumineux"):
        parse_backup(b" " * (MAX_BYTES + 1))


def test_error_messages_name_the_culprit(exported):
    exported["tasks"][0]["duration"] = -5
    with pytest.raises(BackupError) as info:
        parse_backup(payload(exported))
    assert exported["tasks"][0]["name"] in str(info.value) and "duration" in str(info.value)


def test_restore_is_atomic_when_the_database_rejects_the_data(filled):
    """Si l'écriture échoue en cours de route, les anciennes données sont conservées."""
    before = snapshot(filled)
    dup = Task(id="same0001", name="a", created_date=TODAY)
    bad = Backup(tasks=[dup, Task(id="same0001", name="b", created_date=TODAY)], groceries=[],
                 settings=PlanSettings(), plan=None)
    with pytest.raises(Exception):
        restore(filled.backup._engine, bad)
    assert snapshot(filled) == before


# -- routes ----------------------------------------------------------------------------------

def test_export_route_downloads_a_json_file(client, filled):
    r = client.get("/parametres/export")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.headers["content-disposition"] == 'attachment; filename="taskkeeper-2026-11-28.json"'
    assert json.loads(r.text)["version"] == 1


def test_import_route_success_refreshes_settings_form(client, filled, exported):
    exported["settings"]["daily_budget"] = 90
    filled.settings.save(PlanSettings(daily_budget=20))
    r = client.post("/parametres/import", files={"file": ("sauvegarde.json", payload(exported), "application/json")})
    assert r.status_code == 200 and "<html" not in r.text
    assert "Restauré : 3 tâches, 2 articles de courses, liste du jour (2 lignes)." in text_of(r)
    assert 'hx-swap-oob="true"' in r.text and 'name="daily_budget" value="90"' in r.text
    assert filled.settings.load().daily_budget == 90


def test_import_route_error_changes_nothing(client, filled):
    before = snapshot(filled)
    r = client.post("/parametres/import", files={"file": ("x.json", b"pas du json", "application/json")})
    assert r.status_code == 200
    assert "Le fichier n'est pas un JSON valide. Rien n'a été modifié." in text_of(r)
    assert 'role="alert"' in r.text
    assert 'hx-swap-oob' not in r.text
    assert snapshot(filled) == before


def test_import_route_refuses_huge_upload(client, filled):
    before = snapshot(filled)
    r = client.post("/parametres/import",
                    files={"file": ("x.json", b" " * (MAX_BYTES + 10), "application/json")})
    assert "volumineux" in text_of(r) and snapshot(filled) == before


def test_import_without_file_is_a_validation_error(client):
    assert client.post("/parametres/import").status_code == 422
