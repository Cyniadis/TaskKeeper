"""Fréquence d'une tâche récurrente, au format « 2xsemaine » (inchangé)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Period(str, Enum):
    DAY = "jour"
    WEEK = "semaine"
    MONTH = "mois"
    YEAR = "an"

    @property
    def length_in_days(self) -> float:
        return {
            Period.DAY: 1.0,
            Period.WEEK: 7.0,
            Period.MONTH: 30.4,
            Period.YEAR: 365.0,
        }[self]


@dataclass(frozen=True)
class Frequency:
    count: int = 1
    period: Period = Period.DAY

    @classmethod
    def parse(cls, text: str | None) -> "Frequency":
        """Texte invalide ou vide -> 1xjour, comme dans l'ancienne appli."""
        if text:
            try:
                count_str, period_str = text.lower().split("x", 1)
                count = int(count_str)
                if count >= 1:
                    return cls(count=count, period=Period(period_str))
            except ValueError:
                pass
        return cls()

    @property
    def days(self) -> float:
        """Intervalle moyen entre deux réalisations (peut être fractionnaire)."""
        return self.period.length_in_days / self.count

    @property
    def interval_days(self) -> int:
        """Intervalle arrondi au jour, minimum 1 : sert à calculer les échéances."""
        return max(1, round(self.days))

    def __str__(self) -> str:
        return f"{self.count}x{self.period.value}"
