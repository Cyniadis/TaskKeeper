from datetime import date, timedelta

from app.domain.task import Task, TaskKind
from app.services.task_service import TaskInput

TODAY = date(2026, 11, 28)  # samedi


def rec(**kw) -> TaskInput:
    base = dict(kind="recurring", name="Vaisselle", icon="🍴", duration="5",
                freq_count="1", freq_period="jour", initial_priority="8")
    base.update(kw)
    return TaskInput(**base)


def one(**kw) -> TaskInput:
    base = dict(kind="onetime", name="Trier", icon="📦", duration="30")
    base.update(kw)
    return TaskInput(**base)


def add_task(services, name="t", **kw) -> Task:
    t = Task(name=name, created_date=TODAY, **kw)
    services.tasks.add(t)
    return t


# -- création ----------------------------------------------------------------------

def test_create_recurring(services):
    r = services.task.save(rec(freq_count="2", freq_period="semaine", preferred_weekday="3",
                               initial_priority="7,5"), TODAY)
    assert r.ok
    t = services.tasks.get(r.task.id)
    assert (t.name, t.icon, t.duration, t.frequency) == ("Vaisselle", "🍴", 5, "2xsemaine")
    assert t.initial_priority == 7.5 and t.preferred_weekday == 3
    assert t.created_date == TODAY and t.done_date is None
    assert t.kind is TaskKind.RECURRING


def test_create_onetime_with_and_without_due_date(services):
    a = services.task.save(one(), TODAY).task
    b = services.task.save(one(name="RDV", due_date="2026-12-15"), TODAY).task
    assert a.kind is TaskKind.ONETIME and a.due_override is None
    assert b.due_override == date(2026, 12, 15)


def test_blank_icon_gets_default_and_name_is_cleaned(services):
    t = services.task.save(rec(name="  Passer   l'aspirateur ", icon="  "), TODAY).task
    assert t.name == "Passer l'aspirateur" and t.icon == "🔧"


# -- validation --------------------------------------------------------------------

def test_validation_errors_are_reported_per_field_and_nothing_is_saved(services):
    r = services.task.save(
        rec(name=" ", duration="0", freq_count="abc", initial_priority="99",
            preferred_weekday="9", prereq_window_days="-1", done_date="pas-une-date"), TODAY)
    assert not r.ok
    assert set(r.errors) == {"name", "duration", "frequency", "initial_priority",
                             "preferred_weekday", "prereq_window_days", "done_date"}
    assert services.tasks.get_all() == []


def test_invalid_period_and_duration_bounds(services):
    assert "frequency" in services.task.save(rec(freq_period="siècle"), TODAY).errors
    assert "duration" in services.task.save(rec(duration="481"), TODAY).errors
    assert services.task.save(rec(duration="480"), TODAY).ok


def test_done_date_cannot_be_in_the_future(services):
    r = services.task.save(rec(done_date=(TODAY + timedelta(days=1)).isoformat()), TODAY)
    assert "done_date" in r.errors
    assert services.task.save(rec(done_date=TODAY.isoformat()), TODAY).ok


def test_invalid_onetime_due_date(services):
    assert "due_date" in services.task.save(one(due_date="31/12/2026"), TODAY).errors


# -- modification ----------------------------------------------------------------------

def test_update_keeps_kind_dates_and_manual_postponement(services):
    t = add_task(services, "Lessive", frequency="1xsemaine", due_override=TODAY + timedelta(days=3))
    r = services.task.save(
        rec(id=t.id, name="Grosse lessive", freq_count="1", freq_period="mois", duration="15",
            done_date="2026-11-20"), TODAY)
    assert r.ok
    got = services.tasks.get(t.id)
    assert got.name == "Grosse lessive" and got.frequency == "1xmois" and got.duration == 15
    assert got.done_date == date(2026, 11, 20)
    assert got.due_override == TODAY + timedelta(days=3)  # le report manuel n'est pas touché
    assert got.created_date == TODAY and len(services.tasks.get_all()) == 1


def test_update_cannot_change_kind(services):
    t = add_task(services, "Trier", kind=TaskKind.ONETIME)
    services.task.save(one(id=t.id, kind="recurring", name="Trier 2"), TODAY)
    assert services.tasks.get(t.id).kind is TaskKind.ONETIME


def test_update_unknown_id_is_an_error_not_a_creation(services):
    r = services.task.save(rec(id="zzz"), TODAY)
    assert "form" in r.errors and services.tasks.get_all() == []


def test_clearing_done_date_and_weekday(services):
    t = add_task(services, "x", frequency="1xjour", done_date=TODAY, preferred_weekday=2)
    services.task.save(rec(id=t.id, done_date="", preferred_weekday=""), TODAY)
    got = services.tasks.get(t.id)
    assert got.done_date is None and got.preferred_weekday is None


# -- prérequis --------------------------------------------------------------------------

def test_prereq_is_saved_with_window(services):
    wash = add_task(services, "Lessive")
    r = services.task.save(rec(name="Ranger", prereq_id=wash.id, prereq_window_days="2"), TODAY)
    got = services.tasks.get(r.task.id)
    assert got.prereq_id == wash.id and got.prereq_window_days == 2


def test_prereq_must_exist_and_be_recurring(services):
    one_time = add_task(services, "Trier", kind=TaskKind.ONETIME)
    assert "prereq_id" in services.task.save(rec(prereq_id="zzz"), TODAY).errors
    assert "prereq_id" in services.task.save(rec(prereq_id=one_time.id), TODAY).errors


def test_prereq_cannot_be_itself_nor_create_a_loop(services):
    a = add_task(services, "A")
    b = add_task(services, "B", prereq_id=a.id)
    c = add_task(services, "C", prereq_id=b.id)
    assert "prereq_id" in services.task.save(rec(id=a.id, prereq_id=a.id), TODAY).errors
    # A après C, alors que C après B après A : boucle
    assert "prereq_id" in services.task.save(rec(id=a.id, prereq_id=c.id), TODAY).errors
    # B après A déjà existant : pas de boucle si on le ré-enregistre tel quel
    assert services.task.save(rec(id=b.id, prereq_id=a.id), TODAY).ok


def test_prereq_options_exclude_self_and_onetime(services):
    a = add_task(services, "Banane")
    b = add_task(services, "abricot")
    add_task(services, "ponctuelle", kind=TaskKind.ONETIME)
    assert [t.name for t in services.task.recurring_options()] == ["abricot", "Banane"]
    assert [t.name for t in services.task.recurring_options(exclude_id=a.id)] == ["abricot"]


# -- bibliothèque -------------------------------------------------------------------------

def test_library_lists_only_recurring_sorted_by_name(services):
    add_task(services, "Zèbre", frequency="1xjour")
    add_task(services, "abeille", frequency="1xjour")
    add_task(services, "ponctuelle", kind=TaskKind.ONETIME)
    rows = services.task.library(TODAY)
    assert [r.task.name for r in rows] == ["abeille", "Zèbre"]


def test_library_search_is_case_insensitive(services):
    add_task(services, "Vaisselle")
    add_task(services, "Litière")
    assert [r.task.name for r in services.task.library(TODAY, q="  VAIS")] == ["Vaisselle"]
    assert services.task.library(TODAY, q="zzz") == []


def test_library_status_and_late_filter(services):
    late = add_task(services, "retard", frequency="1xsemaine", done_date=TODAY - timedelta(days=10))
    today = add_task(services, "aujourdhui", frequency="1xsemaine", done_date=TODAY - timedelta(days=7))
    future = add_task(services, "bientot", frequency="1xsemaine", done_date=TODAY - timedelta(days=2))
    by = {r.task.id: r for r in services.task.library(TODAY)}
    assert (by[late.id].status, by[late.id].late_days) == ("late", 3)
    assert by[today.id].status == "today"
    assert (by[future.id].status, by[future.id].days_until_due) == ("future", 5)
    assert [r.task.name for r in services.task.library(TODAY, late_only=True)] == ["retard"]


def test_library_sorts(services):
    add_task(services, "b", frequency="1xjour", initial_priority=3, done_date=TODAY - timedelta(days=1))
    add_task(services, "a", frequency="1xjour", initial_priority=9, done_date=TODAY - timedelta(days=5))
    add_task(services, "c", frequency="1xjour", initial_priority=9, done_date=TODAY - timedelta(days=3))
    names = lambda sort: [r.task.name for r in services.task.library(TODAY, sort=sort)]  # noqa: E731
    assert names("name") == ["a", "b", "c"]
    assert names("due") == ["a", "c", "b"]        # la plus ancienne échéance d'abord
    assert names("priority") == ["a", "c", "b"]   # priorité décroissante, puis nom
    assert names("n_importe_quoi") == ["a", "b", "c"]


def test_library_shows_prereq_name(services):
    wash = add_task(services, "Lessive")
    add_task(services, "Ranger", prereq_id=wash.id)
    row = next(r for r in services.task.library(TODAY) if r.task.name == "Ranger")
    assert row.prereq_name == "Lessive"


# -- ponctuelles ----------------------------------------------------------------------------

def test_onetime_split_and_order(services):
    later = add_task(services, "b-plus-tard", kind=TaskKind.ONETIME, due_override=TODAY + timedelta(days=5))
    soon = add_task(services, "a-bientot", kind=TaskKind.ONETIME, due_override=TODAY + timedelta(days=1))
    none = add_task(services, "sans-echeance", kind=TaskKind.ONETIME)
    finished = add_task(services, "finie", kind=TaskKind.ONETIME)
    finished.complete(TODAY)
    services.tasks.update(finished)
    add_task(services, "recurrente", frequency="1xjour")
    todo, done = services.task.onetime()
    assert [t.name for t in todo] == ["a-bientot", "b-plus-tard", "sans-echeance"]
    assert [t.name for t in done] == ["finie"]


def test_reopen_only_applies_to_onetime(services):
    o = add_task(services, "fini", kind=TaskKind.ONETIME)
    o.complete(TODAY)
    services.tasks.update(o)
    r = add_task(services, "rec", frequency="1xjour", done_date=TODAY)
    services.task.reopen(o.id)
    services.task.reopen(r.id)
    services.task.reopen("zzz")
    assert services.tasks.get(o.id).done_date is None
    assert services.tasks.get(r.id).done_date == TODAY


def test_delete_clears_references(services):
    a = add_task(services, "A")
    b = add_task(services, "B", prereq_id=a.id)
    services.task.delete(a.id)
    assert services.tasks.get(a.id) is None and services.tasks.get(b.id).prereq_id is None
