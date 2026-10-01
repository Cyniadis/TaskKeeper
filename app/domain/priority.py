"""Priorité effective d'une tâche : calculée à la volée, jamais stockée."""
from __future__ import annotations

from datetime import date

from .settings import PlanSettings, PriorityMode
from .task import Task


def lateness_days(task: Task, today: date) -> int:
    due = task.due_date()
    if due is None or due >= today:
        return 0
    return (today - due).days


def effective_priority(task: Task, today: date, settings: PlanSettings) -> float:
    late = lateness_days(task, today)
    base = task.initial_priority
    if late == 0:
        return base

    if settings.priority_mode is PriorityMode.PROPORTIONAL and task.is_recurring:
        interval = task.frequency_obj.days
        rise = settings.proportional_factor * late / interval
        return base + min(rise, settings.proportional_cap * base)

    return base + settings.lateness_speed * late


def score(task: Task, today: date, settings: PlanSettings) -> float:
    """Priorité effective + bonus si aujourd'hui est le jour préféré."""
    value = effective_priority(task, today, settings)
    if task.preferred_weekday is not None and task.preferred_weekday == today.weekday():
        value += settings.weekday_bonus
    return value
