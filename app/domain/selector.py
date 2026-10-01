"""Sélection des tâches du jour. Logique pure, sans I/O.

Différences avec l'ancien sélecteur :
- le budget est une fenêtre (±flexibilité) et on maximise la somme des
  *scores* (priorité effective + bonus du jour préféré), pas le temps rempli ;
- à score égal, on garde le total de minutes le plus proche du budget ;
- une tâche récurrente est due quand « dernière réalisation + intervalle »
  est atteint (l'ancien code testait la condition inverse) ;
- le jour préféré permet d'avancer une tâche pas encore due (advance_days).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .priority import lateness_days, score
from .settings import PlanSettings
from .task import Task

_NEG = -1


@dataclass
class Selection:
    selected: list[Task]                     # imposées d'abord, puis par score décroissant
    mandatory_ids: set[str] = field(default_factory=set)   # imposées (report manuel + retard excessif)
    overdue_ids: set[str] = field(default_factory=set)     # sous-ensemble imposé par le seuil de retard
    scores: dict[str, float] = field(default_factory=dict)

    @property
    def total_minutes(self) -> int:
        return sum(t.duration for t in self.selected)


def prereq_satisfied(prereq: Task, today: date, window_days: int) -> bool:
    """Prérequis fait aujourd'hui ou au plus `window_days` jours avant."""
    if prereq.done_date is None:
        return False
    return 0 <= (today - prereq.done_date).days <= window_days


def is_mandatory(task: Task, today: date) -> bool:
    """Imposée : report manuel (ou échéance de ponctuelle) arrivé à terme."""
    return (
        not task.is_finished
        and not task.is_done_on(today)
        and task.due_override is not None
        and task.due_override <= today
    )


def is_eligible(
    task: Task, today: date, index: dict[str, Task], settings: PlanSettings
) -> bool:
    """Peut être choisie par l'algorithme (hors tâches imposées)."""
    if task.is_finished or task.is_done_on(today):
        return False

    # Une ponctuelle n'est jamais choisie par l'algorithme : seule son échéance l'impose.
    if not task.is_recurring:
        return False

    if task.prereq_id:
        prereq = index.get(task.prereq_id)
        if prereq is None or not prereq_satisfied(prereq, today, task.prereq_window_days):
            return False

    due = task.due_date()
    if due is None:
        return False
    if due <= today:
        return True

    # Avancement : le jour préféré, une tâche bientôt due peut passer avant.
    if task.preferred_weekday is not None and task.preferred_weekday == today.weekday():
        return (due - today).days <= settings.advance_days
    return False


def overdue_ratio(task: Task, today: date, settings: PlanSettings) -> float:
    """Retard rapporté au seuil de la tâche (> 1 : imposée par le seuil)."""
    threshold = settings.overdue_threshold_days(task.frequency_obj.days)
    return lateness_days(task, today) / threshold


def select_overdue(
    eligible: list[Task], today: date, settings: PlanSettings
) -> list[Task]:
    """Tâches imposées par le seuil de retard, parmi les tâches éligibles.

    Les petites tâches sont toujours imposées (elles pèsent peu sur le budget).
    Les grosses sont plafonnées par jour ; on garde les plus en retard
    *par rapport à leur seuil*, donc indépendamment de leur fréquence.
    """
    overdue = [t for t in eligible if overdue_ratio(t, today, settings) > 1]
    small = [t for t in overdue if t.duration < settings.big_task_minutes]
    big = sorted(
        (t for t in overdue if t.duration >= settings.big_task_minutes),
        key=lambda t: -overdue_ratio(t, today, settings),
    )
    return small + big[: settings.max_big_overdue_per_day]


def select_daily(tasks: list[Task], today: date, settings: PlanSettings) -> Selection:
    index = {t.id: t for t in tasks}

    mandatory = [t for t in tasks if is_mandatory(t, today)]
    manual_ids = {t.id for t in mandatory}
    eligible = [
        t for t in tasks
        if t.id not in manual_ids and t.duration > 0 and is_eligible(t, today, index, settings)
    ]

    forced = select_overdue(eligible, today, settings)
    overdue_ids = {t.id for t in forced}
    mandatory = mandatory + forced
    mandatory_ids = manual_ids | overdue_ids
    candidates = [t for t in eligible if t.id not in overdue_ids]

    scores = {t.id: score(t, today, settings) for t in mandatory + candidates}
    mandatory.sort(key=lambda t: -scores[t.id])

    low, high = settings.budget_window()
    mandatory_minutes = sum(t.duration for t in mandatory)
    room_high = high - mandatory_minutes
    room_low = max(0, low - mandatory_minutes)

    chosen: list[Task] = []
    if room_high > 0 and candidates:
        chosen = _best_subset(candidates, scores, room_low, room_high, settings.daily_budget - mandatory_minutes)
        chosen.sort(key=lambda t: -scores[t.id])

    return Selection(
        selected=mandatory + chosen, mandatory_ids=mandatory_ids,
        overdue_ids=overdue_ids, scores=scores,
    )


def _best_subset(
    candidates: list[Task],
    scores: dict[str, float],
    room_low: int,
    room_high: int,
    target: int,
) -> list[Task]:
    """Sous-ensemble de total ≤ room_high qui maximise la somme des scores.

    Si un total dans [room_low, room_high] est atteignable, on ne regarde
    que ceux-là ; à score égal, on prend le total le plus proche de `target`.
    Sinon (pas assez de tâches pour atteindre le minimum), on prend le
    meilleur total atteignable.
    """
    values = [int(round(scores[t.id] * 100)) for t in candidates]
    n = len(candidates)

    # dp[i][t] = meilleure valeur avec les i premières tâches et exactement t minutes.
    dp = [[_NEG] * (room_high + 1) for _ in range(n + 1)]
    dp[0][0] = 0
    for i, (task, value) in enumerate(zip(candidates, values), start=1):
        duration = task.duration
        for t in range(room_high + 1):
            best = dp[i - 1][t]
            if t >= duration and dp[i - 1][t - duration] != _NEG:
                best = max(best, dp[i - 1][t - duration] + value)
            dp[i][t] = best

    reachable = [t for t in range(room_high + 1) if dp[n][t] != _NEG]
    window = [t for t in reachable if t >= room_low]
    pool = window or reachable
    best_t = max(pool, key=lambda t: (dp[n][t], -abs(t - target)))

    chosen: list[Task] = []
    t = best_t
    for i in range(n, 0, -1):
        if dp[i][t] != dp[i - 1][t]:
            chosen.append(candidates[i - 1])
            t -= candidates[i - 1].duration
    return chosen
