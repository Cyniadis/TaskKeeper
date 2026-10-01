"""Liste du jour : génération manuelle, cases à cocher, reports.

Aucune dépendance web. La liste reste en base tant qu'on ne la régénère pas :
si on ouvre l'appli le lendemain, l'ancienne liste est toujours là (`is_stale`)
et cocher une tâche enregistre la date *de la liste*, pas celle d'aujourd'hui.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import date, timedelta

from ..domain.priority import effective_priority, lateness_days
from ..domain.selector import select_daily
from ..domain.task import Task
from ..persistence.db import Plan, PlanItem, PlanRepository, SettingsRepository, TaskRepository


@dataclass
class ViewItem:
    task: Task
    completed: bool
    priority: float
    late_days: int
    rescheduled: bool        # report manuel ou échéance explicite
    next_due: date | None    # cible du bouton « prochaine échéance »

    @property
    def priority_level(self) -> str:
        if self.priority >= 14:
            return "high"
        if self.priority >= 8:
            return "mid"
        return "low"


@dataclass
class PlanView:
    generated_on: date
    is_stale: bool
    items: list[ViewItem]
    budget: int
    flexibility_pct: int

    @property
    def total_minutes(self) -> int:
        return sum(i.task.duration for i in self.items)

    @property
    def done_minutes(self) -> int:
        return sum(i.task.duration for i in self.items if i.completed)

    @property
    def progress_pct(self) -> int:
        total = self.total_minutes
        return round(100 * self.done_minutes / total) if total else 0


def weekend_date(today: date) -> date:
    """Prochain samedi (aujourd'hui si on est samedi) ; le dimanche vise le samedi suivant."""
    return today + timedelta(days=(5 - today.weekday()) % 7)


class PlanService:
    def __init__(
        self, tasks: TaskRepository, plan: PlanRepository, settings: SettingsRepository
    ) -> None:
        self._tasks = tasks
        self._plan = plan
        self._settings = settings

    # -- lecture ------------------------------------------------------

    def next_due(self, task: Task, today: date) -> date | None:
        if not task.is_recurring:
            return None
        base = max(task.due_date() or today, today)
        return base + timedelta(days=task.frequency_obj.interval_days)

    def get_view(self, today: date) -> PlanView | None:
        plan = self._plan.get()
        if plan is None:
            return None
        settings = self._settings.load()
        by_id = {t.id: t for t in self._tasks.get_all()}
        items = []
        for item in plan.items:
            task = by_id.get(item.task_id)
            if task is None:
                continue
            items.append(ViewItem(
                task=task,
                completed=item.completed,
                priority=effective_priority(task, today, settings),
                late_days=lateness_days(task, today),
                rescheduled=task.due_override is not None and not item.completed,
                next_due=self.next_due(task, today),
            ))
        return PlanView(
            generated_on=plan.generated_on,
            is_stale=plan.generated_on < today,
            items=items,
            budget=settings.daily_budget,
            flexibility_pct=round(settings.flexibility * 100),
        )

    # -- génération ---------------------------------------------------

    def generate(self, today: date) -> None:
        """(Re)génère la liste. Les tâches déjà cochées *aujourd'hui* restent et
        comptent dans le budget ; une ancienne liste est remplacée."""
        tasks = self._tasks.get_all()
        by_id = {t.id: t for t in tasks}
        settings = self._settings.load()

        current = self._plan.get()
        kept: list[PlanItem] = []
        if current is not None and current.generated_on == today:
            kept = [i for i in current.items if i.completed and i.task_id in by_id]

        done_minutes = sum(by_id[i.task_id].duration for i in kept)
        remaining = dataclasses.replace(
            settings, daily_budget=max(0, settings.daily_budget - done_minutes)
        )
        selection = select_daily(tasks, today, remaining)

        items = kept + [PlanItem(t.id, 0) for t in selection.selected]
        for position, item in enumerate(items):
            item.position = position
        self._plan.save(Plan(generated_on=today, items=items))

    # -- cocher / décocher -----------------------------------------------

    def toggle(self, task_id: str) -> None:
        plan = self._plan.get()
        task = self._tasks.get(task_id)
        item = self._find(plan, task_id)
        if plan is None or task is None or item is None:
            return
        if item.completed:
            task.done_date = item.prev_done_date
            task.due_override = item.prev_due_override
            item.completed = False
        else:
            item.prev_done_date = task.done_date
            item.prev_due_override = task.due_override
            task.complete(plan.generated_on)
            item.completed = True
        self._tasks.update(task)
        self._plan.save(plan)

    def mark_done_today(self, task_id: str, today: date) -> None:
        """Liste d'hier cochée : « c'était aujourd'hui » décale la réalisation."""
        plan = self._plan.get()
        task = self._tasks.get(task_id)
        item = self._find(plan, task_id)
        if plan is None or task is None or item is None or not item.completed:
            return
        task.done_date = today
        self._tasks.update(task)

    # -- reports --------------------------------------------------------

    def reschedule(self, task_id: str, day: date, today: date) -> None:
        """Impose la tâche à partir de `day`. Si c'est dû aujourd'hui (ou avant),
        elle rejoint la liste ; sinon elle en sort."""
        task = self._tasks.get(task_id)
        if task is None:
            return
        task.reschedule(day)
        self._tasks.update(task)
        if day <= today:
            self._ensure_in_plan(task_id)
        else:
            self._remove_from_plan(task_id)

    def skip(self, task_id: str, today: date) -> None:
        """Annuler cette occurrence (récurrente) : prochaine échéance dans un intervalle."""
        task = self._tasks.get(task_id)
        if task is None:
            return
        task.skip(today)
        self._tasks.update(task)
        self._remove_from_plan(task_id)

    def unschedule(self, task_id: str) -> None:
        """Ponctuelle : la retirer de la liste du jour (plus d'échéance)."""
        task = self._tasks.get(task_id)
        if task is None:
            return
        task.due_override = None
        self._tasks.update(task)
        self._remove_from_plan(task_id)

    # -- interne ---------------------------------------------------------

    @staticmethod
    def _find(plan: Plan | None, task_id: str) -> PlanItem | None:
        if plan is None:
            return None
        return next((i for i in plan.items if i.task_id == task_id), None)

    def _ensure_in_plan(self, task_id: str) -> None:
        plan = self._plan.get()
        if plan is None or self._find(plan, task_id) is not None:
            return
        plan.items.append(PlanItem(task_id, len(plan.items)))
        self._plan.save(plan)

    def _remove_from_plan(self, task_id: str) -> None:
        plan = self._plan.get()
        if plan is None or self._find(plan, task_id) is None:
            return
        plan.items = [i for i in plan.items if i.task_id != task_id]
        for position, item in enumerate(plan.items):
            item.position = position
        self._plan.save(plan)
