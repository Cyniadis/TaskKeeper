"""Sauvegarde / restauration : orchestration, sans dépendance web."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy.engine import Engine

from ..persistence.backup import BackupError, dump_json, export_data, parse_backup, restore
from ..persistence.db import (
    GroceryRepository, PlanRepository, SettingsRepository, TaskRepository,
)


@dataclass
class RestoreSummary:
    tasks: int
    groceries: int
    plan_items: int | None  # None : la sauvegarde ne contenait pas de liste du jour


class BackupService:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._tasks = TaskRepository(engine)
        self._groceries = GroceryRepository(engine)
        self._settings = SettingsRepository(engine)
        self._plan = PlanRepository(engine)

    def export_json(self, today: date) -> str:
        return dump_json(export_data(self._tasks, self._groceries, self._settings, self._plan, today))

    def filename(self, today: date) -> str:
        return f"taskkeeper-{today.isoformat()}.json"

    def restore_from(self, payload: bytes) -> RestoreSummary:
        """Valide puis applique ; lève BackupError (rien n'est modifié dans ce cas)."""
        backup = parse_backup(payload)
        restore(self._engine, backup)
        return RestoreSummary(
            tasks=len(backup.tasks), groceries=len(backup.groceries),
            plan_items=None if backup.plan is None else len(backup.plan.items),
        )


__all__ = ["BackupError", "BackupService", "RestoreSummary"]
