"""SQLite via SQLModel : vraies colonnes, un seul fichier.

Les tables sont des modèles « de stockage » ; le reste de l'appli ne manipule
que les objets du domaine (Task, GroceryItem, PlanSettings), convertis ici.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import date
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Field, Session, SQLModel, create_engine, delete, select

from ..domain.grocery import GroceryItem, GroceryState
from ..domain.settings import PlanSettings, PriorityMode
from ..domain.task import Task, TaskKind


# -- tables -------------------------------------------------------------

class TaskRow(SQLModel, table=True):
    __tablename__ = "tasks"

    id: str = Field(primary_key=True)
    kind: str
    name: str
    icon: str = "🔧"
    duration: int = 10
    frequency: str = "1xjour"
    initial_priority: float = 5.0
    preferred_weekday: int | None = None
    prereq_id: str | None = None
    prereq_window_days: int = 1
    created_date: date
    done_date: date | None = None
    due_override: date | None = None


class GroceryRow(SQLModel, table=True):
    __tablename__ = "groceries"

    id: str = Field(primary_key=True)
    name: str
    state: str = GroceryState.TO_BUY.value
    last_bought_date: date | None = None


class SettingRow(SQLModel, table=True):
    __tablename__ = "settings"

    key: str = Field(primary_key=True)
    value: str  # JSON


class PlanRow(SQLModel, table=True):
    """Liste du jour courante (une seule ligne, id = 1)."""
    __tablename__ = "plan"

    id: int = Field(default=1, primary_key=True)
    generated_on: date


class PlanItemRow(SQLModel, table=True):
    __tablename__ = "plan_items"

    task_id: str = Field(primary_key=True)
    position: int
    completed: bool = False
    prev_done_date: date | None = None  # pour décocher : restaure la réalisation précédente
    prev_due_override: date | None = None  # idem pour un report manuel effacé par la réalisation


# -- moteur --------------------------------------------------------------

def make_engine(db_path: Path | str | None) -> Engine:
    """`None` ou ':memory:' -> base en mémoire (tests)."""
    if db_path is None or str(db_path) == ":memory:":
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    else:
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(
            f"sqlite:///{path}", connect_args={"check_same_thread": False}
        )
    SQLModel.metadata.create_all(engine)
    return engine


# -- conversions ----------------------------------------------------------

def _task_to_row(t: Task) -> TaskRow:
    return TaskRow(
        id=t.id, kind=t.kind.value, name=t.name, icon=t.icon, duration=t.duration,
        frequency=t.frequency, initial_priority=t.initial_priority,
        preferred_weekday=t.preferred_weekday, prereq_id=t.prereq_id,
        prereq_window_days=t.prereq_window_days, created_date=t.created_date,
        done_date=t.done_date, due_override=t.due_override,
    )


def _row_to_task(r: TaskRow) -> Task:
    return Task(
        id=r.id, kind=TaskKind(r.kind), name=r.name, icon=r.icon, duration=r.duration,
        frequency=r.frequency, initial_priority=r.initial_priority,
        preferred_weekday=r.preferred_weekday, prereq_id=r.prereq_id,
        prereq_window_days=r.prereq_window_days, created_date=r.created_date,
        done_date=r.done_date, due_override=r.due_override,
    )


def _grocery_to_row(g: GroceryItem) -> GroceryRow:
    return GroceryRow(
        id=g.id, name=g.name, state=g.state.value, last_bought_date=g.last_bought_date
    )


def _row_to_grocery(r: GroceryRow) -> GroceryItem:
    return GroceryItem(
        id=r.id, name=r.name, state=GroceryState(r.state), last_bought_date=r.last_bought_date
    )


# -- repositories ---------------------------------------------------------

class TaskRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get_all(self) -> list[Task]:
        with Session(self._engine) as s:
            return [_row_to_task(r) for r in s.exec(select(TaskRow)).all()]

    def get(self, task_id: str) -> Task | None:
        with Session(self._engine) as s:
            row = s.get(TaskRow, task_id)
            return _row_to_task(row) if row else None

    def add(self, task: Task) -> None:
        with Session(self._engine) as s:
            s.add(_task_to_row(task))
            s.commit()

    def update(self, task: Task) -> None:
        with Session(self._engine) as s:
            s.merge(_task_to_row(task))
            s.commit()

    def delete(self, task_id: str) -> None:
        """Supprime la tâche et nettoie ce qui la référençait (prérequis, plan)."""
        with Session(self._engine) as s:
            row = s.get(TaskRow, task_id)
            if row is not None:
                s.delete(row)
            for other in s.exec(select(TaskRow).where(TaskRow.prereq_id == task_id)).all():
                other.prereq_id = None
                s.add(other)
            item = s.get(PlanItemRow, task_id)
            if item is not None:
                s.delete(item)
            s.commit()

    def replace_all(self, tasks: list[Task]) -> None:
        with Session(self._engine) as s:
            s.exec(delete(TaskRow))
            s.exec(delete(PlanItemRow))
            s.exec(delete(PlanRow))
            for t in tasks:
                s.add(_task_to_row(t))
            s.commit()


class GroceryRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get_all(self) -> list[GroceryItem]:
        with Session(self._engine) as s:
            return [_row_to_grocery(r) for r in s.exec(select(GroceryRow)).all()]

    def get(self, item_id: str) -> GroceryItem | None:
        with Session(self._engine) as s:
            row = s.get(GroceryRow, item_id)
            return _row_to_grocery(row) if row else None

    def add(self, item: GroceryItem) -> None:
        with Session(self._engine) as s:
            s.add(_grocery_to_row(item))
            s.commit()

    def update(self, item: GroceryItem) -> None:
        with Session(self._engine) as s:
            s.merge(_grocery_to_row(item))
            s.commit()

    def delete(self, item_id: str) -> None:
        with Session(self._engine) as s:
            row = s.get(GroceryRow, item_id)
            if row is not None:
                s.delete(row)
                s.commit()

    def replace_all(self, items: list[GroceryItem]) -> None:
        with Session(self._engine) as s:
            s.exec(delete(GroceryRow))
            for g in items:
                s.add(_grocery_to_row(g))
            s.commit()


class SettingsRepository:
    """Réglages du plan : une ligne clé/valeur JSON par champ de PlanSettings."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def load(self) -> PlanSettings:
        defaults = PlanSettings()
        with Session(self._engine) as s:
            stored = {r.key: json.loads(r.value) for r in s.exec(select(SettingRow)).all()}
        values = {}
        for f in dataclasses.fields(PlanSettings):
            if f.name in stored:
                raw = stored[f.name]
                values[f.name] = PriorityMode(raw) if f.name == "priority_mode" else raw
        return dataclasses.replace(defaults, **values)

    @staticmethod
    def rows_for(settings: PlanSettings) -> list[SettingRow]:
        rows = []
        for f in dataclasses.fields(PlanSettings):
            value = getattr(settings, f.name)
            if isinstance(value, PriorityMode):
                value = value.value
            rows.append(SettingRow(key=f.name, value=json.dumps(value)))
        return rows

    def save(self, settings: PlanSettings) -> None:
        with Session(self._engine) as s:
            for row in self.rows_for(settings):
                s.merge(row)
            s.commit()


@dataclasses.dataclass
class PlanItem:
    task_id: str
    position: int
    completed: bool = False
    prev_done_date: date | None = None
    prev_due_override: date | None = None


@dataclasses.dataclass
class Plan:
    generated_on: date
    items: list[PlanItem]


class PlanRepository:
    """La liste du jour reste en base tant qu'on ne la régénère pas."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self) -> Plan | None:
        with Session(self._engine) as s:
            meta = s.get(PlanRow, 1)
            if meta is None:
                return None
            rows = s.exec(select(PlanItemRow).order_by(PlanItemRow.position)).all()
            items = [
                PlanItem(r.task_id, r.position, r.completed, r.prev_done_date, r.prev_due_override)
                for r in rows
            ]
            return Plan(generated_on=meta.generated_on, items=items)

    def save(self, plan: Plan) -> None:
        with Session(self._engine) as s:
            s.exec(delete(PlanItemRow))
            s.merge(PlanRow(id=1, generated_on=plan.generated_on))
            for item in plan.items:
                s.add(PlanItemRow(
                    task_id=item.task_id, position=item.position,
                    completed=item.completed, prev_done_date=item.prev_done_date,
                    prev_due_override=item.prev_due_override,
                ))
            s.commit()

    def clear(self) -> None:
        with Session(self._engine) as s:
            s.exec(delete(PlanItemRow))
            s.exec(delete(PlanRow))
            s.commit()
