"""Import des données de l'ancienne appli (taskkeeper.db, format Streamlit).

Ancien format : tables `recurring_chores`, `onetime_tasks`, `groceries`,
chacune (id, payload JSON). Règles de migration :
- l'icône vient de l'ancienne `category` (les noms n'ont pas d'emoji) ;
- dates de réalisation/échéance et priorités courantes sont ignorées :
  chaque tâche repart de sa priorité initiale, due dès aujourd'hui ;
- les ponctuelles sont toutes importées « à faire » (l'état fait/pas fait est
  ignoré comme les dates) ;
- les courses sont reprises telles quelles.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from ..domain.grocery import GroceryItem, GroceryState
from ..domain.task import Task, TaskKind
from .db import GroceryRepository, TaskRepository

CATEGORY_ICONS = {
    "kitchen": "🍴",
    "laundry": "👕",
    "bedroom": "🛏",
    "living_room": "🛋️",
    "garden": "🌱",
    "car": "🚘",
    "pet": "😺",
    "admin": "📞",
    "hobby": "⚔",
    "other": "🔧",
}


@dataclass
class MigrationReport:
    recurring: int = 0
    onetime: int = 0
    groceries: int = 0
    unknown_categories: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        lines = [
            f"Récurrentes migrées : {self.recurring}",
            f"Ponctuelles migrées : {self.onetime} (toutes remises « à faire »)",
            f"Courses migrées     : {self.groceries}",
        ]
        if self.unknown_categories:
            lines.append(
                "Catégories inconnues (icône 🔧) : " + ", ".join(sorted(set(self.unknown_categories)))
            )
        return "\n".join(lines)


def _payloads(conn: sqlite3.Connection, table: str) -> list[dict]:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    if not exists:
        return []
    return [json.loads(p) for (p,) in conn.execute(f"SELECT payload FROM {table}")]


def _icon(category: str | None, report: MigrationReport) -> str:
    if category in CATEGORY_ICONS:
        return CATEGORY_ICONS[category]
    if category:
        report.unknown_categories.append(category)
    return CATEGORY_ICONS["other"]


def read_legacy(legacy_db: Path, today: date) -> tuple[list[Task], list[GroceryItem], MigrationReport]:
    report = MigrationReport()
    # Ouverture en lecture seule : on ne touche jamais à l'ancienne base.
    conn = sqlite3.connect(f"file:{legacy_db}?mode=ro", uri=True)
    try:
        chores = _payloads(conn, "recurring_chores")
        onetime = _payloads(conn, "onetime_tasks")
        groceries = _payloads(conn, "groceries")
    finally:
        conn.close()

    tasks: list[Task] = []
    for d in chores:
        tasks.append(Task(
            id=d["id"], kind=TaskKind.RECURRING, name=d["name"],
            icon=_icon(d.get("category"), report), duration=int(d.get("duration", 10)),
            frequency=d.get("frequency", "1xjour"),
            initial_priority=float(d.get("initial_priority", 5)),
            prereq_id=d.get("prereq_id"), prereq_window_days=int(d.get("prereq_window_days", 1)),
            created_date=today,
        ))
        report.recurring += 1

    for d in onetime:
        # L'état « fait » est ignoré comme les dates : dans les vraies données,
        # toutes les ponctuelles portaient la même date de réalisation (artefact).
        tasks.append(Task(
            id=d["id"], kind=TaskKind.ONETIME, name=d["name"],
            icon=_icon(d.get("category"), report), duration=int(d.get("duration", 10)),
            initial_priority=5.0, created_date=today,
        ))
        report.onetime += 1

    items: list[GroceryItem] = []
    for d in groceries:
        last = d.get("last_bought_date")
        items.append(GroceryItem(
            id=str(d["id"]), name=d["name"], state=GroceryState(d.get("state", "to_buy")),
            last_bought_date=date.fromisoformat(last) if last else None,
        ))
        report.groceries += 1

    return tasks, items, report


def run_migration(
    legacy_db: Path,
    task_repo: TaskRepository,
    grocery_repo: GroceryRepository,
    today: date,
    *,
    force: bool = False,
) -> MigrationReport:
    if not force and (task_repo.get_all() or grocery_repo.get_all()):
        raise RuntimeError("La nouvelle base contient déjà des données : utilisez --force pour l'écraser.")
    tasks, groceries, report = read_legacy(legacy_db, today)
    task_repo.replace_all(tasks)
    grocery_repo.replace_all(groceries)
    return report
