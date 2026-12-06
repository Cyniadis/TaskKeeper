"""Calendrier en lecture seule : place chaque tâche à sa date.

Pas de dépendance web ni base. Règles :
- une tâche en retard est placée sur *aujourd'hui* (« en retard ») ;
- sinon elle est placée à son échéance (« prévue ») ;
- une récurrente est ensuite répétée à chaque intervalle (« estimée »), en supposant
  qu'elle soit faite le jour même de l'échéance ;
- dans le passé, on n'affiche que la dernière réalisation connue (« faite »).
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..domain.task import Task

LATE, DUE, ESTIMATE, DONE = "late", "due", "estimate", "done"
_ORDER = {LATE: 0, DUE: 1, ESTIMATE: 2, DONE: 3}

VIEWS = {"semaine": "Semaine", "mois": "Mois"}


@dataclass(frozen=True)
class Entry:
    task: Task
    status: str


@dataclass
class Day:
    date: date
    in_period: bool = True          # faux : jour d'un mois voisin (grille du mois)
    is_today: bool = False
    entries: list[Entry] = field(default_factory=list)

    @property
    def minutes(self) -> int:
        return sum(e.task.duration for e in self.entries if e.status != DONE)


@dataclass
class CalendarView:
    view: str
    anchor: date                    # un jour de la période affichée
    start: date                     # premier jour affiché
    end: date                       # dernier jour affiché
    weeks: list[list[Day]]          # semaine : 1 ligne ; mois : 4 à 6 lignes
    previous: date
    next: date


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _span(view: str, anchor: date) -> tuple[date, date, date, date]:
    """(début affiché, fin affichée, ancre précédente, ancre suivante)."""
    if view == "semaine":
        start = monday(anchor)
        return start, start + timedelta(days=6), anchor - timedelta(days=7), anchor + timedelta(days=7)
    first = anchor.replace(day=1)
    last = anchor.replace(day=calendar.monthrange(anchor.year, anchor.month)[1])
    prev_anchor = first - timedelta(days=1)
    next_anchor = last + timedelta(days=1)
    return monday(first), monday(last) + timedelta(days=6), prev_anchor.replace(day=1), next_anchor


def _occurrences(task: Task, today: date, end: date) -> list[tuple[date, str]]:
    if task.is_finished:
        return []
    due = task.due_date()
    out: list[tuple[date, str]] = []
    if due is not None:
        if due < today:
            out.append((today, LATE))
            nxt = today
        else:
            out.append((due, DUE))
            nxt = due
        if task.is_recurring:
            step = timedelta(days=task.frequency_obj.interval_days)
            nxt += step
            while nxt <= end:
                out.append((nxt, ESTIMATE))
                nxt += step
    if task.done_date is not None and task.done_date < today:
        out.append((task.done_date, DONE))
    return out


def build(tasks: list[Task], today: date, view: str = "mois", anchor: date | None = None) -> CalendarView:
    view = view if view in VIEWS else "mois"
    anchor = anchor or today
    start, end, prev_anchor, next_anchor = _span(view, anchor)

    by_day: dict[date, list[Entry]] = {}
    for task in tasks:
        for day, status in _occurrences(task, today, end):
            if start <= day <= end:
                by_day.setdefault(day, []).append(Entry(task, status))

    days = []
    for offset in range((end - start).days + 1):
        d = start + timedelta(days=offset)
        entries = sorted(by_day.get(d, []), key=lambda e: (_ORDER[e.status], e.task.name.lower()))
        in_period = view == "semaine" or (d.year, d.month) == (anchor.year, anchor.month)
        days.append(Day(d, in_period, d == today, entries))
    weeks = [days[i:i + 7] for i in range(0, len(days), 7)]
    return CalendarView(view, anchor, start, end, weeks, prev_anchor, next_anchor)
