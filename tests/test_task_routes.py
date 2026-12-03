from datetime import date, timedelta

from app.domain.task import Task, TaskKind

TODAY = date(2026, 11, 28)  # samedi


def add(services, name="Vaisselle", **kw) -> Task:
    kw.setdefault("created_date", TODAY)
    t = Task(name=name, duration=10, icon="🍴", **kw)
    services.tasks.add(t)
    return t


def form(**kw) -> dict:
    base = {"kind": "recurring", "back": "library", "name": "Aspirateur", "icon": "🧹",
            "duration": "20", "freq_count": "1", "freq_period": "semaine",
            "initial_priority": "6", "preferred_weekday": "", "prereq_id": "",
            "prereq_window_days": "1", "done_date": "", "due_date": ""}
    base.update(kw)
    return base


# -- bibliothèque ---------------------------------------------------------------------------

def test_library_page_lists_recurring_with_details(client, services):
    wash = add(services, "Lessive", frequency="1xsemaine", preferred_weekday=3,
               done_date=TODAY - timedelta(days=10))
    add(services, "Ranger", frequency="1xsemaine", prereq_id=wash.id)
    add(services, "Débarras du garage", kind=TaskKind.ONETIME)
    r = client.get("/bibliotheque")
    assert r.status_code == 200 and "<html" in r.text
    assert 'id="task-modal"' in r.text and 'id="library"' in r.text
    assert "Lessive" in r.text and "Ranger" in r.text
    assert "Débarras" not in r.text                   # les ponctuelles ont leur écran
    assert "📌 jeudi" in r.text and "↳ après Lessive" in r.text
    assert "+3 j" in r.text                          # échéance dépassée de 3 jours
    assert "2 tâches" in r.text


def test_library_filter_fragment(client, services):
    add(services, "Vaisselle")
    add(services, "Litière")
    r = client.get("/bibliotheque/liste", params={"q": "vais"})
    assert "<html" not in r.text and "Vaisselle" in r.text and "Litière" not in r.text
    assert "1 tâche" in r.text and "1 tâches" not in r.text
    assert "Aucune tâche ne correspond" in client.get("/bibliotheque/liste", params={"q": "zzz"}).text


def test_filters_are_kept_in_the_page_controls(client, services):
    add(services, "Vaisselle")
    page = client.get("/bibliotheque").text
    assert 'value=""' in page and 'name="sort"' in page and 'name="late"' in page


def test_invalid_sort_falls_back_to_name(client, services):
    add(services, "b"), add(services, "a")
    text = client.get("/bibliotheque/liste", params={"sort": "bidon"}).text
    assert text.index(">a<") < text.index(">b<")


# -- fiche ------------------------------------------------------------------------------------

def test_new_task_form(client):
    r = client.get("/taches/new", params={"kind": "recurring", "back": "library"})
    assert r.status_code == 200 and "<html" not in r.text
    assert "Nouvelle tâche" in r.text and 'name="freq_count"' in r.text
    assert 'name="due_date"' not in r.text
    assert "Supprimer" not in r.text


def test_new_onetime_form_has_due_date_and_no_frequency(client):
    r = client.get("/taches/new", params={"kind": "onetime", "back": "onetime"})
    assert "Nouvelle ponctuelle" in r.text and 'name="due_date"' in r.text
    assert 'name="freq_count"' not in r.text and 'hx-target="#onetime"' in r.text


def test_edit_form_is_prefilled_with_prereq_options(client, services):
    wash = add(services, "Lessive")
    t = add(services, "Ranger", frequency="2xsemaine", initial_priority=7.5, preferred_weekday=3,
            prereq_id=wash.id, prereq_window_days=2, done_date=TODAY - timedelta(days=1))
    r = client.get(f"/taches/{t.id}/edit", params={"back": "library"})
    assert 'value="Ranger"' in r.text and 'value="7.5"' in r.text
    assert 'value="2"' in r.text and f'value="{(TODAY - timedelta(days=1)).isoformat()}"' in r.text
    assert f'<option value="{wash.id}" selected>' in r.text
    assert f'<option value="{t.id}"' not in r.text          # pas son propre prérequis
    assert '<option value="3" selected>Jeudi</option>' in r.text
    assert "Supprimer" in r.text  # bouton 🗑 (aria-label)


def test_edit_unknown_task_just_refreshes_the_list(client):
    r = client.get("/taches/zzz/edit", params={"back": "library"})
    assert r.status_code == 200 and 'id="library"' in r.text


# -- enregistrement ----------------------------------------------------------------------------

def test_save_new_task_returns_list_and_clears_modal(client, services):
    r = client.post("/taches/save", data=form())
    assert r.status_code == 200
    assert 'id="library"' in r.text and "Aspirateur" in r.text
    assert 'hx-swap-oob="true"' in r.text and 'id="task-modal"' in r.text
    assert [t.name for t in services.tasks.get_all()] == ["Aspirateur"]


def test_save_existing_task_updates_it(client, services):
    t = add(services, "Vaisselle")
    client.post("/taches/save", data=form(id=t.id, name="Vaisselle du soir", duration="15"))
    got = services.tasks.get(t.id)
    assert got.name == "Vaisselle du soir" and got.duration == 15
    assert len(services.tasks.get_all()) == 1


def test_save_with_errors_keeps_the_modal_open(client, services):
    r = client.post("/taches/save", data=form(name="", duration="0"))
    assert r.status_code == 200
    assert r.headers["HX-Retarget"] == "#task-modal" and r.headers["HX-Reswap"] == "innerHTML"
    assert "Le nom est obligatoire." in r.text and "Durée" in r.text
    assert 'role="alert"' in r.text
    assert services.tasks.get_all() == []


def test_save_error_keeps_what_the_user_typed(client):
    r = client.post("/taches/save", data=form(name="Mon nom", duration="9999"))
    assert 'value="Mon nom"' in r.text and 'value="9999"' in r.text


def test_prereq_loop_is_refused_in_the_form(client, services):
    a = add(services, "A")
    b = add(services, "B", prereq_id=a.id)
    r = client.post("/taches/save", data=form(id=a.id, name="A", prereq_id=b.id))
    assert "boucle" in r.text and r.headers["HX-Retarget"] == "#task-modal"
    assert services.tasks.get(a.id).prereq_id is None


def test_prereq_set_in_form_is_used_by_the_daily_plan(client, services):
    wash = add(services, "Lessive", frequency="1xsemaine")
    client.post("/taches/save", data=form(name="Ranger", prereq_id=wash.id, freq_period="jour"))
    ranger = next(t for t in services.tasks.get_all() if t.name == "Ranger")
    assert ranger.prereq_id == wash.id
    client.post("/plan/generate")
    plan_page = client.get("/").text
    assert "Lessive" in plan_page and "Ranger" not in plan_page   # bloquée tant que la lessive n'est pas faite


def test_delete_from_library(client, services):
    a = add(services, "A")
    r = client.post(f"/taches/{a.id}/delete", data={"back": "library"})
    assert r.status_code == 200 and services.tasks.get(a.id) is None
    assert 'hx-swap-oob="true"' in r.text
    assert client.post("/taches/zzz/delete", data={"back": "library"}).status_code == 200


def test_delete_removes_task_from_current_daily_plan(client, services):
    a = add(services, "A")
    client.post("/plan/generate")
    assert "A" in client.get("/").text
    client.post(f"/taches/{a.id}/delete", data={"back": "library"})
    assert services.plan.get_view(TODAY).items == []


# -- ponctuelles ----------------------------------------------------------------------------------

def test_onetime_page_sections(client, services):
    add(services, "Trier", kind=TaskKind.ONETIME)
    add(services, "RDV", kind=TaskKind.ONETIME, due_override=TODAY + timedelta(days=3))
    add(services, "Échue", kind=TaskKind.ONETIME, due_override=TODAY - timedelta(days=2))
    add(services, "Vaisselle", frequency="1xjour")
    finished = add(services, "Finie", kind=TaskKind.ONETIME)
    finished.complete(TODAY)
    services.tasks.update(finished)

    page = client.get("/ponctuelles").text
    assert "3 à faire" in page
    assert "échue +2 j" in page and "mar. 1 déc." in page
    assert "sans échéance" not in page
    assert "Terminées (1)" in page and "↩ Refaire" in page
    assert "Vaisselle" not in page


def test_create_onetime_with_due_date_via_form(client, services):
    r = client.post("/taches/save", data=form(kind="onetime", back="onetime", name="Dentiste",
                                              due_date="2026-12-10"))
    assert 'id="onetime"' in r.text and "Dentiste" in r.text
    got = services.tasks.get_all()[0]
    assert got.kind is TaskKind.ONETIME and got.due_override == date(2026, 12, 10)


def test_add_today_puts_onetime_in_the_daily_plan(client, services):
    o = add(services, "Trier", kind=TaskKind.ONETIME)
    client.post("/plan/generate")
    assert "Trier" not in client.get("/").text

    r = client.post(f"/taches/{o.id}/add-today")
    assert "aujourd'hui" in r.text and 'id="onetime"' in r.text
    assert services.tasks.get(o.id).due_override == TODAY
    assert "Trier" in client.get("/").text


def test_add_today_without_existing_plan_is_picked_up_at_generation(client, services):
    o = add(services, "Trier", kind=TaskKind.ONETIME)
    client.post(f"/taches/{o.id}/add-today")
    client.post("/plan/generate")
    assert "Trier" in client.get("/").text


def test_add_today_button_hidden_once_imposed(client, services):
    add(services, "Trier", kind=TaskKind.ONETIME, due_override=TODAY)
    assert "Ajouter à la liste du jour" not in client.get("/ponctuelles").text


def test_add_today_ignores_recurring_finished_and_unknown(client, services):
    rec = add(services, "Vaisselle", frequency="1xjour")
    fin = add(services, "Finie", kind=TaskKind.ONETIME)
    fin.complete(TODAY)
    services.tasks.update(fin)
    for task_id in (rec.id, fin.id, "zzz"):
        assert client.post(f"/taches/{task_id}/add-today").status_code == 200
    assert services.tasks.get(rec.id).due_override is None
    assert services.tasks.get(fin.id).due_override is None


def test_reopen_route(client, services):
    o = add(services, "Finie", kind=TaskKind.ONETIME)
    o.complete(TODAY)
    services.tasks.update(o)
    client.post(f"/taches/{o.id}/reopen")
    assert services.tasks.get(o.id).done_date is None
    assert "Terminées" not in client.get("/ponctuelles").text


def test_names_are_html_escaped_in_library_and_form(client, services):
    t = add(services, '<img src=x onerror=alert(1)>', frequency="1xjour")
    assert "<img src=x" not in client.get("/bibliotheque").text
    assert "<img src=x" not in client.get(f"/taches/{t.id}/edit").text
