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
from .services.plan_service import PlanService


@dataclass
class Services:
    tasks: TaskRepository
    groceries: GroceryRepository
    settings: SettingsRepository
    plan: PlanService


def build_services(engine: Engine) -> Services:
    tasks = TaskRepository(engine)
    settings = SettingsRepository(engine)
    return Services(
        tasks=tasks,
        groceries=GroceryRepository(engine),
        settings=settings,
        plan=PlanService(tasks, PlanRepository(engine), settings),
    )


@lru_cache(maxsize=1)
def get_services() -> Services:
    return build_services(make_engine(config.DB_PATH))


def get_today() -> date:
    return date.today()
