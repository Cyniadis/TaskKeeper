"""Formatage de dates en français, sans dépendre de la locale système."""
from __future__ import annotations

from datetime import date

_WEEKDAYS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_MONTHS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]


_MONTHS_SHORT_FR = [
    "janv.", "févr.", "mars", "avr.", "mai", "juin",
    "juil.", "août", "sept.", "oct.", "nov.", "déc.",
]


def format_date_short_fr(d: date) -> str:
    """'sam. 28 nov.'"""
    return f"{_WEEKDAYS_FR[d.weekday()][:3]}. {d.day} {_MONTHS_SHORT_FR[d.month - 1]}"


def format_date_fr(d: date) -> str:
    """'samedi 28 novembre 2026'"""
    return f"{_WEEKDAYS_FR[d.weekday()]} {d.day} {_MONTHS_FR[d.month - 1]} {d.year}"
