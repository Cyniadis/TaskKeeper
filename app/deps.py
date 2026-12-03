"""Assemblage des dépôts et services ; surchargeable dans les tests."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from sqlalchemy.engine import Engine

from . import config
from .persistence.db import (
    GroceryRepository, PlanRepository, SettingsRepository, TaskRepository, make_engine,
)
from .services.backup_service import BackupService
from .services.grocery_service import GroceryService
from .services.plan_service import PlanService
from .services.settings_service import SettingsService
from .services.task_service import TaskService


@dataclass
class Services:
    tasks: TaskRepository
    groceries: GroceryRepository
    settings: SettingsRepository
    plan: PlanService
    grocery: GroceryService
    task: TaskService
    settings_service: SettingsService
    backup: BackupService


def build_services(engine: Engine) -> Services:
    tasks = TaskRepository(engine)
    settings = SettingsRepository(engine)
    groceries = GroceryRepository(engine)
    return Services(
        tasks=tasks,
        groceries=groceries,
        settings=settings,
        plan=PlanService(tasks, PlanRepository(engine), settings),
        grocery=GroceryService(groceries),
        task=TaskService(tasks),
        settings_service=SettingsService(settings),
        backup=BackupService(engine),
    )


@lru_cache(maxsize=1)
def get_services() -> Services:
    return build_services(make_engine(config.DB_PATH))


def get_today() -> date:
    return date.today()
