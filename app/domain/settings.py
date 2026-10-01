"""Réglages de la génération de la liste quotidienne."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PriorityMode(str, Enum):
    LINEAR = "linear"              # +vitesse points par jour de retard
    PROPORTIONAL = "proportional"  # le retard est comparé à l'intervalle de la tâche


@dataclass
class PlanSettings:
    daily_budget: int = 60            # minutes
    flexibility: float = 0.2          # ±20 % autour du budget
    priority_mode: PriorityMode = PriorityMode.LINEAR
    lateness_speed: float = 0.5       # linéaire : points gagnés par jour de retard
    proportional_factor: float = 5.0  # proportionnel : points par « intervalle » de retard
    proportional_cap: float = 3.0     # proportionnel : montée max = cap × priorité initiale
    weekday_bonus: float = 3.0        # bonus de score le jour préféré
    advance_days: int = 2             # une tâche peut être avancée de N jours le jour préféré
    # Seuil d'imposition : une tâche trop en retard est imposée, même hors budget.
    overdue_factor: float = 0.5       # seuil = intervalle de la tâche × facteur…
    overdue_min_days: int = 2         # …mais au moins N jours…
    overdue_max_days: int = 30        # …et au plus N jours (sinon une tâche annuelle attendrait 6 mois)
    big_task_minutes: int = 20        # une tâche d'au moins N minutes est « grosse »
    max_big_overdue_per_day: int = 1  # nombre max de grosses tâches imposées par ce seuil, par jour

    def overdue_threshold_days(self, interval_days: float) -> float:
        """Retard (en jours) au-delà duquel une tâche d'intervalle donné est imposée."""
        raw = interval_days * self.overdue_factor
        return min(max(raw, self.overdue_min_days), self.overdue_max_days)

    def budget_window(self) -> tuple[int, int]:
        """(minimum, maximum) de minutes autorisées sur la journée."""
        import math

        low = math.ceil(self.daily_budget * (1 - self.flexibility))
        high = math.floor(self.daily_budget * (1 + self.flexibility))
        return low, high
