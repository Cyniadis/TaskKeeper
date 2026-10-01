from datetime import date, timedelta

from app.domain.settings import PlanSettings
from app.domain.task import Task, TaskKind
from app.services.plan_service import weekend_date

TODAY = date(2026, 11, 28)  # samedi
YESTERDAY = TODAY - timedelta(days=1)


def add(services, name="t", duration=10, **kw) -> Task:
    kw.setdefault("created_date", TODAY)
    task = Task(name=name, duration=duration, **kw)
    services.tasks.add(task)
    return task


def plan_ids(services):
    view = services.plan.get_view(TODAY)
    return [i.task.id for i in view.items]


def test_no_plan_until_generated(services):
    add(services)
    assert services.plan.get_view(TODAY) is None


def test_generate_selects_due_tasks_and_persists(services):
    a, b = add(services, "a"), add(services, "b")
    services.plan.generate(TODAY)
    assert set(plan_ids(services)) == {a.id, b.id}


def test_generate_respects_budget_window(services):
    services.settings.save(PlanSettings(daily_budget=30))  # fenêtre 24..36
    for i in range(6):
        add(services, f"t{i}", duration=10)
    services.plan.generate(TODAY)
    total = services.plan.get_view(TODAY).total_minutes
    assert 24 <= total <= 36


def test_toggle_records_plan_date_and_can_be_undone(services):
    t = add(services, frequency="1xsemaine")
    t.reschedule(TODAY)
    services.tasks.update(t)
    services.plan.generate(TODAY)

    services.plan.toggle(t.id)
    done = services.tasks.get(t.id)
    assert done.done_date == TODAY and done.due_override is None

    services.plan.toggle(t.id)
    undone = services.tasks.get(t.id)
    assert undone.done_date is None
    assert undone.due_override == TODAY  # le report manuel est restauré


def test_stale_plan_flagged_and_checking_uses_plan_date(services):
    t = add(services, created_date=YESTERDAY)
    services.plan.generate(YESTERDAY)

    view = services.plan.get_view(TODAY)
    assert view.is_stale and view.generated_on == YESTERDAY

    services.plan.toggle(t.id)
    assert services.tasks.get(t.id).done_date == YESTERDAY  # pas aujourd'hui


def test_mark_done_today_shifts_completion(services):
    t = add(services, created_date=YESTERDAY)
    services.plan.generate(YESTERDAY)
    services.plan.toggle(t.id)
    services.plan.mark_done_today(t.id, TODAY)
    assert services.tasks.get(t.id).done_date == TODAY


def test_mark_done_today_ignored_if_not_completed(services):
    t = add(services, created_date=YESTERDAY)
    services.plan.generate(YESTERDAY)
    services.plan.mark_done_today(t.id, TODAY)
    assert services.tasks.get(t.id).done_date is None


def test_regenerating_same_day_keeps_completed_and_counts_them_in_budget(services):
    services.settings.save(PlanSettings(daily_budget=30, flexibility=0.0))
    done = add(services, "faite", duration=20, due_override=TODAY)  # imposée : toujours dans la liste
    for i in range(4):
        add(services, f"autre{i}", duration=10)
    services.plan.generate(TODAY)
    assert done.id in plan_ids(services)
    services.plan.toggle(done.id)

    services.plan.generate(TODAY)
    view = services.plan.get_view(TODAY)
    completed = [i for i in view.items if i.completed]
    assert [i.task.id for i in completed] == [done.id]
    assert view.total_minutes == 30  # 20 faites + 10 restantes


def test_regenerating_next_day_replaces_old_plan(services):
    t = add(services, created_date=YESTERDAY, frequency="1xsemaine")
    services.plan.generate(YESTERDAY)
    services.plan.toggle(t.id)  # faite hier, prochaine échéance dans 7 jours
    other = add(services, "autre", created_date=YESTERDAY)
    services.plan.generate(TODAY)
    view = services.plan.get_view(TODAY)
    assert not view.is_stale
    assert [i.task.id for i in view.items] == [other.id]


def test_reschedule_today_adds_to_plan(services):
    existing = add(services, "a")
    later = add(services, "b", frequency="1xsemaine", done_date=TODAY - timedelta(days=2))
    services.plan.generate(TODAY)
    assert later.id not in plan_ids(services)

    services.plan.reschedule(later.id, TODAY, TODAY)
    assert later.id in plan_ids(services) and existing.id in plan_ids(services)


def test_reschedule_future_removes_from_plan(services):
    t = add(services)
    services.plan.generate(TODAY)
    services.plan.reschedule(t.id, TODAY + timedelta(days=3), TODAY)
    assert t.id not in plan_ids(services)
    assert services.tasks.get(t.id).due_override == TODAY + timedelta(days=3)


def test_skip_removes_and_pushes_due_by_one_interval(services):
    t = add(services, frequency="1xsemaine")
    services.plan.generate(TODAY)
    services.plan.skip(t.id, TODAY)
    assert t.id not in plan_ids(services)
    assert services.tasks.get(t.id).due_date() == TODAY + timedelta(days=7)
    services.plan.generate(TODAY)
    assert t.id not in plan_ids(services)


def test_unschedule_onetime(services):
    o = add(services, "rdv", kind=TaskKind.ONETIME, due_override=TODAY)
    services.plan.generate(TODAY)
    assert o.id in plan_ids(services)
    services.plan.unschedule(o.id)
    assert o.id not in plan_ids(services)
    assert services.tasks.get(o.id).due_override is None


def test_onetime_completion_is_final(services):
    o = add(services, "rdv", kind=TaskKind.ONETIME, due_override=TODAY)
    services.plan.generate(TODAY)
    services.plan.toggle(o.id)
    assert services.tasks.get(o.id).is_finished
    services.plan.generate(TODAY)
    view = services.plan.get_view(TODAY)
    assert [i.completed for i in view.items] == [True]


def test_deleting_a_task_drops_it_from_the_view(services):
    t = add(services)
    services.plan.generate(TODAY)
    services.tasks.delete(t.id)
    assert services.plan.get_view(TODAY).items == []


def test_next_due_date_and_weekend():
    assert weekend_date(date(2026, 11, 28)) == date(2026, 11, 28)   # samedi
    assert weekend_date(date(2026, 11, 29)) == date(2026, 12, 5)    # dimanche
    assert weekend_date(date(2026, 11, 25)) == date(2026, 11, 28)   # mercredi


def test_next_due_from_today_when_due_now(services):
    t = add(services, frequency="1xsemaine")
    assert services.plan.next_due(t, TODAY) == TODAY + timedelta(days=7)
    o = add(services, kind=TaskKind.ONETIME)
    assert services.plan.next_due(o, TODAY) is None
