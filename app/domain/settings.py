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


# -- saisie / validation ----------------------------------------------------------------

# (nom du champ, type, minimum, maximum). `flexibility_pct` est le champ de saisie en %
# de `flexibility` (0,2 <-> 20).
SETTING_FIELDS: list[tuple[str, type, float, float]] = [
    ("daily_budget", int, 10, 600),
    ("flexibility_pct", float, 0, 50),
    ("lateness_speed", float, 0, 5),
    ("proportional_factor", float, 0, 20),
    ("proportional_cap", float, 0, 10),
    ("weekday_bonus", float, 0, 20),
    ("advance_days", int, 0, 7),
    ("overdue_factor", float, 0.1, 5),
    ("overdue_min_days", int, 0, 60),
    ("overdue_max_days", int, 1, 365),
    ("big_task_minutes", int, 1, 480),
    ("max_big_overdue_per_day", int, 0, 10),
]

SETTING_LABELS = {
    "daily_budget": "Budget quotidien",
    "flexibility_pct": "Flexibilité",
    "priority_mode": "Mode de priorité",
    "lateness_speed": "Points par jour de retard",
    "proportional_factor": "Points par intervalle de retard",
    "proportional_cap": "Plafond",
    "weekday_bonus": "Bonus du jour préféré",
    "advance_days": "Avancement",
    "overdue_factor": "Facteur",
    "overdue_min_days": "Minimum",
    "overdue_max_days": "Maximum",
    "big_task_minutes": "Seuil d'une grosse tâche",
    "max_big_overdue_per_day": "Grosses tâches imposées par jour",
}


def settings_to_form(settings: PlanSettings) -> dict[str, str]:
    """Valeurs du formulaire (chaînes) pour des réglages donnés."""
    values = {name: f"{getattr(settings, name):g}" for name, *_ in SETTING_FIELDS if name != "flexibility_pct"}
    values["flexibility_pct"] = f"{settings.flexibility * 100:g}"
    values["priority_mode"] = settings.priority_mode.value
    return values


def parse_settings(raw: dict[str, object]) -> tuple[PlanSettings | None, dict[str, str]]:
    """Valide des valeurs brutes (chaînes d'un formulaire ou nombres d'un fichier).

    Renvoie (réglages, {}) ou (None, erreurs par champ). La virgule décimale est acceptée.
    """
    errors: dict[str, str] = {}
    values: dict[str, float | int] = {}
    for name, kind, low, high in SETTING_FIELDS:
        label = SETTING_LABELS[name]
        text = str(raw.get(name, "")).strip().replace(",", ".")
        try:
            number = float(text)
        except ValueError:
            errors[name] = f"{label} : nombre attendu."
            continue
        if kind is int:
            if not number.is_integer():
                errors[name] = f"{label} : nombre entier attendu."
                continue
            number = int(number)
        if not low <= number <= high:  # NaN et infini échouent aussi ici
            errors[name] = f"{label} : entre {low:g} et {high:g}."
            continue
        values[name] = number

    try:
        mode = PriorityMode(str(raw.get("priority_mode", "")).strip())
    except ValueError:
        errors["priority_mode"] = "Mode de priorité inconnu."
        mode = None

    if "overdue_min_days" in values and "overdue_max_days" in values:
        if values["overdue_max_days"] < values["overdue_min_days"]:
            errors["overdue_max_days"] = "Le maximum doit être au moins égal au minimum."

    if errors:
        return None, errors

    flexibility = float(values.pop("flexibility_pct")) / 100
    return PlanSettings(flexibility=flexibility, priority_mode=mode, **values), {}
