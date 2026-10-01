"""Modèle de tâche unique : récurrente ou ponctuelle.

Pas de dépendance à FastAPI ni à la base. Les échéances et priorités sont
*calculées* à partir de la dernière réalisation, jamais stockées.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum

from .frequency import Frequency


class TaskKind(str, Enum):
    RECURRING = "recurring"
    ONETIME = "onetime"


def new_id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class Task:
    name: str
    kind: TaskKind = TaskKind.RECURRING
    icon: str = "🔧"
    duration: int = 10                      # minutes
    frequency: str = "1xjour"               # récurrentes uniquement
    initial_priority: float = 5.0
    preferred_weekday: int | None = None    # 0 = lundi … 6 = dimanche
    prereq_id: str | None = None
    prereq_window_days: int = 1
    created_date: date = field(default_factory=date.today)
    done_date: date | None = None           # dernière réalisation
    due_override: date | None = None        # échéance forcée (report manuel, échéance d'une ponctuelle)
    id: str = field(default_factory=new_id)

    def __post_init__(self) -> None:
        if self.preferred_weekday is not None and not 0 <= self.preferred_weekday <= 6:
            raise ValueError("preferred_weekday doit être entre 0 (lundi) et 6 (dimanche).")

    # -- état ---------------------------------------------------------

    @property
    def is_recurring(self) -> bool:
        return self.kind is TaskKind.RECURRING

    @property
    def frequency_obj(self) -> Frequency:
        return Frequency.parse(self.frequency)

    @property
    def is_finished(self) -> bool:
        """Une ponctuelle faite est terminée pour de bon ; une récurrente ne l'est jamais."""
        return not self.is_recurring and self.done_date is not None

    def is_done_on(self, day: date) -> bool:
        return self.done_date == day

    def due_date(self) -> date | None:
        """Échéance courante.

        - report manuel / échéance explicite : `due_override`
        - récurrente : dernière réalisation + intervalle (jamais faite : dès sa création)
        - ponctuelle sans échéance : None (elle n'arrive que si on l'ajoute à la main)
        """
        if self.due_override is not None:
            return self.due_override
        if not self.is_recurring:
            return None
        interval = self.frequency_obj.interval_days
        if self.done_date is None:
            return self.created_date
        return self.done_date + timedelta(days=interval)

    # -- transitions --------------------------------------------------

    def complete(self, day: date) -> None:
        self.done_date = day
        self.due_override = None

    def reschedule(self, day: date) -> None:
        """Report manuel : la tâche sera imposée dans la liste à partir de `day`."""
        self.due_override = day

    def skip(self, today: date) -> None:
        """Annuler cette occurrence : prochaine échéance dans un intervalle."""
        self.due_override = today + timedelta(days=self.frequency_obj.interval_days)
