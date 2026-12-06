from datetime import date, timedelta

from app.domain.task import Task, TaskKind
from app.services import calendar_service as cs

TODAY = date(2026, 11, 28)  # samedi


def task(name="A", freq="1xsemaine", **kw):
    kw.setdefault("created_date", TODAY)
    return Task(name=name, frequency=freq, **kw)


def statuses(view, day):
    return [(e.task.name, e.status) for w in view.weeks for d in w if d.date == day for e in d.entries]


def test_week_runs_monday_to_sunday():
    v = cs.build([], TODAY, "semaine")
    assert (v.start, v.end) == (date(2026, 11, 23), date(2026, 11, 29))
    assert len(v.weeks) == 1 and len(v.weeks[0]) == 7
    assert v.previous == TODAY - timedelta(days=7) and v.next == TODAY + timedelta(days=7)


def test_month_grid_is_full_weeks_with_neighbour_days_marked():
    v = cs.build([], TODAY, "mois")
    assert v.start.weekday() == 0 and v.end.weekday() == 6
    days = [d for w in v.weeks for d in w]
    assert all(len(w) == 7 for w in v.weeks)
    assert {d.date.month for d in days if d.in_period} == {11}
    assert any(not d.in_period for d in days)
    assert v.previous == date(2026, 10, 1) and v.next == date(2026, 12, 1)


def test_due_task_then_estimates_each_interval():
    t = task(due_override=TODAY + timedelta(days=1))          # dimanche 29
    v = cs.build([t], TODAY, "mois")                          # grille du 26 oct. au 6 déc.
    assert statuses(v, date(2026, 11, 29)) == [("A", "due")]
    assert statuses(v, date(2026, 12, 6)) == [("A", "estimate")]
    assert statuses(cs.build([t], TODAY, "mois", date(2026, 12, 20)), date(2026, 12, 13)) == [("A", "estimate")]


def test_late_task_sits_on_today_and_estimates_follow_from_today():
    t = task(done_date=TODAY - timedelta(days=20))            # échue il y a 13 jours
    v = cs.build([t], TODAY, "semaine", TODAY + timedelta(days=7))
    assert statuses(cs.build([t], TODAY, "semaine"), TODAY)[0] == ("A", "late")
    assert statuses(v, TODAY + timedelta(days=7)) == [("A", "estimate")]


def test_last_done_is_shown_in_the_past_only():
    t = task(done_date=TODAY - timedelta(days=2))
    v = cs.build([t], TODAY, "semaine")
    assert ("A", "done") in statuses(v, TODAY - timedelta(days=2))
    today_done = task("B", done_date=TODAY)
    assert all(s != "done" for _, s in statuses(cs.build([today_done], TODAY, "semaine"), TODAY))


def test_onetime_without_due_or_finished_is_absent():
    nodue = Task(name="X", kind=TaskKind.ONETIME, created_date=TODAY)
    finished = Task(name="Y", kind=TaskKind.ONETIME, created_date=TODAY, due_override=TODAY, done_date=TODAY)
    v = cs.build([nodue, finished], TODAY, "mois")
    assert not [e for w in v.weeks for d in w for e in d.entries]


def test_onetime_with_due_is_not_repeated():
    t = Task(name="X", kind=TaskKind.ONETIME, created_date=TODAY, due_override=TODAY + timedelta(days=3))
    v = cs.build([t], TODAY, "mois", date(2026, 12, 1))
    assert sum(len(d.entries) for w in v.weeks for d in w) == 1


def test_entries_sorted_late_first_and_minutes_ignore_done():
    late = task("Z", done_date=TODAY - timedelta(days=30), duration=5)
    due = task("A", due_override=TODAY, duration=10)
    v = cs.build([due, late], TODAY, "semaine")
    day = next(d for d in v.weeks[0] if d.date == TODAY)
    assert [e.status for e in day.entries] == ["late", "due"] and day.minutes == 15 and day.is_today


# -- page ----------------------------------------------------------------------------

def test_calendar_page_defaults_to_month_and_lists_today(client, services):
    services.tasks.add(task("Lessive", icon="👕", due_override=TODAY))
    r = client.get("/calendrier")
    assert r.status_code == 200 and "Novembre 2026" in r.text
    assert "samedi 28 novembre 2026" in r.text and "Lessive" in r.text
    assert 'aria-current="page"' in r.text and "Calendrier" in r.text


def test_calendar_week_view_and_navigation_links(client, services):
    services.tasks.add(task("Lessive", due_override=TODAY))
    r = client.get("/calendrier?vue=semaine&date=2026-11-28")
    assert "23 – 29 novembre 2026" in r.text and "Lessive" in r.text
    assert "vue=semaine&date=2026-11-21" in r.text and "vue=semaine&date=2026-12-05" in r.text


def test_calendar_is_read_only(client, services):
    services.tasks.add(task("Lessive", due_override=TODAY))
    page = client.get("/calendrier").text + client.get("/calendrier?vue=semaine").text
    assert "<form" not in page and "hx-post" not in page and "<input" not in page


def test_calendar_bad_parameters_fall_back(client):
    assert client.get("/calendrier?vue=an&date=pas-une-date&jour=zzz").status_code == 200
