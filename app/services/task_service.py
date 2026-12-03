"""Tâches : validation de la saisie, création / modification, liste de la bibliothèque.

Aucune dépendance web : les routes passent des chaînes brutes (`TaskInput`),
le service renvoie la tâche enregistrée ou un dictionnaire d'erreurs par champ.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from ..domain.frequency import Period
from ..domain.task import Task, TaskKind
from ..persistence.db import TaskRepository

MAX_NAME_LENGTH = 80
MAX_ICON_LENGTH = 12
DEFAULT_ICON = "🔧"

WEEKDAYS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

SORTS = {"name": "Nom", "due": "Échéance", "priority": "Priorité"}


@dataclass
class TaskInput:
    """Valeurs brutes du formulaire (toutes des chaînes)."""
    kind: str = TaskKind.RECURRING.value
    id: str = ""                    # vide : création
    name: str = ""
    icon: str = ""
    duration: str = "10"
    # récurrentes
    freq_count: str = "1"
    freq_period: str = Period.WEEK.value
    initial_priority: str = "5"
    preferred_weekday: str = ""
    prereq_id: str = ""
    prereq_window_days: str = "1"
    done_date: str = ""
    # ponctuelles
    due_date: str = ""


@dataclass
class SaveResult:
    task: Task | None = None
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class LibraryRow:
    task: Task
    due: date | None
    late_days: int          # > 0 : en retard
    days_until_due: int     # >= 0 : dû dans N jours (0 : aujourd'hui)
    prereq_name: str | None

    @property
    def status(self) -> str:
        if self.late_days > 0:
            return "late"
        if self.days_until_due == 0:
            return "today"
        return "future"


def _parse_int(raw: str, label: str, low: int, high: int, errors: dict, key: str) -> int | None:
    try:
        value = int(raw.strip())
    except (ValueError, AttributeError):
        errors[key] = f"{label} : nombre entier attendu."
        return None
    if not low <= value <= high:
        errors[key] = f"{label} : entre {low} et {high}."
        return None
    return value


def _parse_date(raw: str, label: str, errors: dict, key: str) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        errors[key] = f"{label} : date invalide."
        return None


class TaskService:
    def __init__(self, repo: TaskRepository) -> None:
        self._repo = repo

    # -- lecture ------------------------------------------------------

    def get(self, task_id: str) -> Task | None:
        return self._repo.get(task_id)

    def recurring_options(self, exclude_id: str = "") -> list[Task]:
        """Candidats au rôle de prérequis, triés par nom."""
        return sorted(
            (t for t in self._repo.get_all() if t.is_recurring and t.id != exclude_id),
            key=lambda t: t.name.casefold(),
        )

    def library(
        self, today: date, q: str = "", sort: str = "name", late_only: bool = False
    ) -> list[LibraryRow]:
        tasks = self._repo.get_all()
        names = {t.id: t.name for t in tasks}
        needle = q.strip().casefold()
        rows: list[LibraryRow] = []
        for t in tasks:
            if not t.is_recurring:
                continue
            if needle and needle not in t.name.casefold():
                continue
            due = t.due_date()
            late = (today - due).days if due and due < today else 0
            until = (due - today).days if due and due >= today else 0
            if late_only and late == 0:
                continue
            rows.append(LibraryRow(
                task=t, due=due, late_days=late, days_until_due=until,
                prereq_name=names.get(t.prereq_id) if t.prereq_id else None,
            ))

        by_name = lambda r: r.task.name.casefold()  # noqa: E731
        if sort == "due":
            rows.sort(key=lambda r: (r.due or date.max, by_name(r)))
        elif sort == "priority":
            rows.sort(key=lambda r: (-r.task.initial_priority, by_name(r)))
        else:
            rows.sort(key=by_name)
        return rows

    def onetime(self) -> tuple[list[Task], list[Task]]:
        """(à faire, terminées) : à faire par échéance puis nom ; terminées par date décroissante."""
        tasks = [t for t in self._repo.get_all() if not t.is_recurring]
        todo = sorted(
            (t for t in tasks if not t.is_finished),
            key=lambda t: (t.due_override or date.max, t.name.casefold()),
        )
        done = sorted((t for t in tasks if t.is_finished), key=lambda t: (t.done_date, t.name), reverse=True)
        return todo, done

    # -- écriture -----------------------------------------------------

    def save(self, data: TaskInput, today: date) -> SaveResult:
        errors: dict[str, str] = {}
        existing = self._repo.get(data.id) if data.id else None
        if data.id and existing is None:
            return SaveResult(errors={"form": "Cette tâche n'existe plus."})

        kind = existing.kind if existing else (
            TaskKind.ONETIME if data.kind == TaskKind.ONETIME.value else TaskKind.RECURRING
        )

        name = " ".join(data.name.split())[:MAX_NAME_LENGTH]
        if not name:
            errors["name"] = "Le nom est obligatoire."
        icon = data.icon.strip()[:MAX_ICON_LENGTH] or DEFAULT_ICON
        duration = _parse_int(data.duration, "Durée", 1, 480, errors, "duration")

        values: dict = {"name": name, "icon": icon, "kind": kind}

        if kind is TaskKind.RECURRING:
            count = _parse_int(data.freq_count, "Fréquence", 1, 99, errors, "frequency")
            try:
                period = Period(data.freq_period)
            except ValueError:
                errors["frequency"] = "Période invalide."
                period = None
            try:
                priority = float(data.initial_priority.strip().replace(",", "."))
                if not 0 <= priority <= 30:
                    raise ValueError
            except ValueError:
                errors["initial_priority"] = "Priorité : nombre entre 0 et 30."
                priority = None

            weekday = None
            if data.preferred_weekday.strip():
                weekday = _parse_int(data.preferred_weekday, "Jour", 0, 6, errors, "preferred_weekday")

            window = _parse_int(data.prereq_window_days or "1", "Fenêtre", 0, 30, errors, "prereq_window_days")
            prereq_id = data.prereq_id.strip() or None
            if prereq_id:
                error = self._prereq_error(prereq_id, data.id)
                if error:
                    errors["prereq_id"] = error

            done = _parse_date(data.done_date, "Dernière réalisation", errors, "done_date")
            if done is not None and done > today:
                errors["done_date"] = "La dernière réalisation ne peut pas être dans le futur."

            if not errors:
                values.update(
                    frequency=f"{count}x{period.value}", initial_priority=priority,
                    preferred_weekday=weekday, prereq_id=prereq_id,
                    prereq_window_days=window, done_date=done,
                )
        else:
            due = _parse_date(data.due_date, "Échéance", errors, "due_date")
            if not errors:
                values["due_override"] = due

        if errors:
            return SaveResult(errors=errors)

        values["duration"] = duration
        if existing is None:
            task = Task(created_date=today, **values)
            self._repo.add(task)
        else:
            task = existing
            for key, value in values.items():
                setattr(task, key, value)
            self._repo.update(task)
        return SaveResult(task=task)

    def delete(self, task_id: str) -> None:
        self._repo.delete(task_id)

    def reopen(self, task_id: str) -> None:
        """Remet une ponctuelle terminée « à faire »."""
        task = self._repo.get(task_id)
        if task is None or task.is_recurring:
            return
        task.done_date = None
        self._repo.update(task)

    # -- interne ------------------------------------------------------

    def _prereq_error(self, prereq_id: str, task_id: str) -> str | None:
        tasks = {t.id: t for t in self._repo.get_all()}
        prereq = tasks.get(prereq_id)
        if prereq is None or not prereq.is_recurring:
            return "Prérequis introuvable."
        if task_id:
            if prereq_id == task_id:
                return "Une tâche ne peut pas être son propre prérequis."
            # Cycle : la chaîne de prérequis du candidat ne doit pas repasser par cette tâche.
            seen: set[str] = set()
            current: str | None = prereq_id
            while current and current not in seen:
                if current == task_id:
                    return "Ce prérequis créerait une boucle."
                seen.add(current)
                nxt = tasks.get(current)
                current = nxt.prereq_id if nxt else None
        return None
