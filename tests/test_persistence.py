import json
import sqlite3
from datetime import date

import pytest

from app.domain.grocery import GroceryItem, GroceryState
from app.domain.settings import PlanSettings, PriorityMode
from app.domain.task import Task, TaskKind
from app.persistence.db import (
    GroceryRepository, Plan, PlanItem, PlanRepository, SettingsRepository,
    TaskRepository, make_engine,
)
from app.persistence.legacy_import import run_migration

TODAY = date(2026, 11, 28)


def test_task_roundtrip():
    repo = TaskRepository(make_engine(None))
    t = Task(name="Lessive", icon="👕", duration=5, frequency="1xsemaine", initial_priority=8,
             preferred_weekday=3, created_date=TODAY, done_date=date(2026, 11, 20),
             due_override=date(2026, 12, 1))
    repo.add(t)
    assert repo.get(t.id) == t
    t.complete(TODAY)
    repo.update(t)
    assert repo.get(t.id).done_date == TODAY
    assert repo.get(t.id).due_override is None


def test_delete_clears_prereq_references():
    repo = TaskRepository(make_engine(None))
    a, b = Task(name="a"), Task(name="b")
    b.prereq_id = a.id
    repo.add(a), repo.add(b)
    repo.delete(a.id)
    assert repo.get(b.id).prereq_id is None


def test_data_survives_reopening_the_file(tmp_path):
    path = tmp_path / "x.db"
    engine = make_engine(path)
    TaskRepository(engine).add(Task(name="persistante", created_date=TODAY))
    SettingsRepository(engine).save(PlanSettings(daily_budget=90))
    PlanRepository(engine).save(Plan(TODAY, [PlanItem("abc", 0)]))
    engine.dispose()

    engine2 = make_engine(path)
    assert [t.name for t in TaskRepository(engine2).get_all()] == ["persistante"]
    assert SettingsRepository(engine2).load().daily_budget == 90
    plan = PlanRepository(engine2).get()
    assert plan.generated_on == TODAY and plan.items[0].task_id == "abc"


def test_settings_defaults_and_roundtrip():
    repo = SettingsRepository(make_engine(None))
    assert repo.load() == PlanSettings()
    custom = PlanSettings(daily_budget=45, flexibility=0.1, priority_mode=PriorityMode.PROPORTIONAL)
    repo.save(custom)
    assert repo.load() == custom


def test_plan_replaced_on_save_and_cleared():
    repo = PlanRepository(make_engine(None))
    assert repo.get() is None
    repo.save(Plan(TODAY, [PlanItem("a", 0), PlanItem("b", 1, True, date(2026, 11, 1))]))
    repo.save(Plan(TODAY, [PlanItem("c", 0)]))
    assert [i.task_id for i in repo.get().items] == ["c"]
    repo.clear()
    assert repo.get() is None


def test_grocery_roundtrip():
    repo = GroceryRepository(make_engine(None))
    g = GroceryItem(name="Riz")
    repo.add(g)
    g.mark_bought(TODAY)
    repo.update(g)
    loaded = repo.get(g.id)
    assert loaded.state is GroceryState.BOUGHT and loaded.last_bought_date == TODAY


# -- migration -----------------------------------------------------------------

@pytest.fixture
def legacy_db(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    for table in ("recurring_chores", "onetime_tasks", "groceries"):
        conn.execute(f"CREATE TABLE {table} (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    chores = [
        {"id": "c1", "name": "Vaisselle", "category": "kitchen", "duration": 5,
         "frequency": "1xjour", "priority": 13.0, "initial_priority": 8,
         "due_date": "2026-08-08", "done_date": "2026-08-05",
         "state": {"completed": True, "due_date_state": "normal"}},
        {"id": "c2", "name": "Litière", "category": "pet", "duration": 10,
         "frequency": "1xsemaine", "initial_priority": 4},
    ]
    onetime = [
        {"id": "o1", "name": "Trier", "category": "bedroom", "duration": 30,
         "state": {"completed": False, "due_date_state": "normal"}},
        {"id": "o2", "name": "Déjà fait", "category": "car", "duration": 10,
         "state": {"completed": True, "due_date_state": "normal"}},
    ]
    groceries = [{"id": "g1", "name": "Riz", "state": "bought", "last_bought_date": "2026-11-01"}]
    for table, rows in (("recurring_chores", chores), ("onetime_tasks", onetime), ("groceries", groceries)):
        for r in rows:
            conn.execute(f"INSERT INTO {table} VALUES (?, ?)", (r["id"], json.dumps(r)))
    conn.commit()
    conn.close()
    return path


def test_migration_resets_dates_and_priorities_and_maps_icons(legacy_db):
    engine = make_engine(None)
    tasks_repo, groceries_repo = TaskRepository(engine), GroceryRepository(engine)
    report = run_migration(legacy_db, tasks_repo, groceries_repo, TODAY)

    assert (report.recurring, report.onetime, report.groceries) == (2, 2, 1)
    vaisselle = tasks_repo.get("c1")
    assert vaisselle.icon == "🍴" and vaisselle.initial_priority == 8
    assert vaisselle.done_date is None and vaisselle.due_override is None
    assert vaisselle.created_date == TODAY
    assert tasks_repo.get("o1").kind is TaskKind.ONETIME
    # L'état « fait » de l'ancienne base est ignoré : tout repart « à faire ».
    assert tasks_repo.get("o2").done_date is None
    assert groceries_repo.get("g1").last_bought_date == date(2026, 11, 1)


def test_migration_refuses_to_overwrite_without_force(legacy_db):
    engine = make_engine(None)
    tasks_repo, groceries_repo = TaskRepository(engine), GroceryRepository(engine)
    run_migration(legacy_db, tasks_repo, groceries_repo, TODAY)
    with pytest.raises(RuntimeError):
        run_migration(legacy_db, tasks_repo, groceries_repo, TODAY)
    run_migration(legacy_db, tasks_repo, groceries_repo, TODAY, force=True)
    assert len(tasks_repo.get_all()) == 4
