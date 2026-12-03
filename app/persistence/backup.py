"""Sauvegarde / restauration JSON de toutes les données.

Format (version 1) :

    {"format": "taskkeeper-backup", "version": 1, "exported_on": "2026-12-03",
     "tasks": [...], "groceries": [...], "settings": {...},
     "plan": {"generated_on": "...", "items": [...]} | null}

L'import valide TOUT le fichier avant d'écrire quoi que ce soit, puis remplace les
données en une seule transaction : un fichier invalide ne modifie jamais la base.
"""
from __future__ import annotations

import dataclasses
import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.engine import Engine
from sqlmodel import Session, delete

from ..domain.grocery import GroceryItem, GroceryState
from ..domain.settings import PlanSettings, PriorityMode, parse_settings
from ..domain.task import Task, TaskKind
from .db import (
    GroceryRepository, GroceryRow, Plan, PlanItem, PlanItemRow, PlanRepository, PlanRow,
    SettingRow, SettingsRepository, TaskRepository, TaskRow, _grocery_to_row, _task_to_row,
)

FORMAT = "taskkeeper-backup"
VERSION = 1
MAX_BYTES = 5 * 1024 * 1024
_FREQUENCY = re.compile(r"^[1-9]\d?x(jour|semaine|mois|an)$")


class BackupError(ValueError):
    """Fichier de sauvegarde illisible ou invalide (message affichable)."""


@dataclass
class Backup:
    tasks: list[Task]
    groceries: list[GroceryItem]
    settings: PlanSettings
    plan: Plan | None


# -- export ----------------------------------------------------------------------------

def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def export_data(
    tasks: TaskRepository, groceries: GroceryRepository, settings: SettingsRepository,
    plan: PlanRepository, today: date,
) -> dict[str, Any]:
    current_plan = plan.get()
    saved_settings = dataclasses.asdict(settings.load())
    saved_settings["priority_mode"] = settings.load().priority_mode.value
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_on": today.isoformat(),
        "tasks": [
            {
                "id": t.id, "kind": t.kind.value, "name": t.name, "icon": t.icon,
                "duration": t.duration, "frequency": t.frequency,
                "initial_priority": t.initial_priority,
                "preferred_weekday": t.preferred_weekday, "prereq_id": t.prereq_id,
                "prereq_window_days": t.prereq_window_days,
                "created_date": _iso(t.created_date), "done_date": _iso(t.done_date),
                "due_override": _iso(t.due_override),
            }
            for t in sorted(tasks.get_all(), key=lambda t: (t.kind.value, t.name.casefold(), t.id))
        ],
        "groceries": [
            {"id": g.id, "name": g.name, "state": g.state.value,
             "last_bought_date": _iso(g.last_bought_date)}
            for g in sorted(groceries.get_all(), key=lambda g: (g.name.casefold(), g.id))
        ],
        "settings": saved_settings,
        "plan": None if current_plan is None else {
            "generated_on": current_plan.generated_on.isoformat(),
            "items": [
                {"task_id": i.task_id, "position": i.position, "completed": i.completed,
                 "prev_done_date": _iso(i.prev_done_date),
                 "prev_due_override": _iso(i.prev_due_override)}
                for i in current_plan.items
            ],
        },
    }


def dump_json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


# -- validation ----------------------------------------------------------------------------

def _obj(value: Any, where: str) -> dict:
    if not isinstance(value, dict):
        raise BackupError(f"{where} : objet attendu.")
    return value


def _list(data: dict, key: str) -> list:
    value = data.get(key)
    if not isinstance(value, list):
        raise BackupError(f"Section « {key} » absente ou invalide.")
    return value


def _text(d: dict, key: str, where: str, *, maxlen: int, allow_empty: bool = False) -> str:
    value = d.get(key)
    if not isinstance(value, str) or (not value.strip() and not allow_empty):
        raise BackupError(f"{where} : champ « {key} » invalide.")
    if len(value) > maxlen:
        raise BackupError(f"{where} : champ « {key} » trop long.")
    return value


def _number(d: dict, key: str, where: str, low: float, high: float, *, integer: bool) -> float:
    value = d.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BackupError(f"{where} : champ « {key} » invalide.")
    if integer and int(value) != value:
        raise BackupError(f"{where} : champ « {key} » doit être entier.")
    if not low <= value <= high:
        raise BackupError(f"{where} : champ « {key} » hors limites.")
    return int(value) if integer else float(value)


def _date(d: dict, key: str, where: str, *, required: bool = False) -> date | None:
    value = d.get(key)
    if value is None:
        if required:
            raise BackupError(f"{where} : champ « {key} » obligatoire.")
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BackupError(f"{where} : date invalide pour « {key} ».") from None


def _parse_task(raw: Any, index: int) -> Task:
    where = f"Tâche n° {index}"
    d = _obj(raw, where)
    name = _text(d, "name", where, maxlen=200)
    where = f"Tâche « {name} »"
    try:
        kind = TaskKind(d.get("kind"))
    except ValueError:
        raise BackupError(f"{where} : type inconnu.") from None
    frequency = d.get("frequency", "1xjour")
    if kind is TaskKind.RECURRING and not (isinstance(frequency, str) and _FREQUENCY.match(frequency)):
        raise BackupError(f"{where} : fréquence invalide.")
    weekday = d.get("preferred_weekday")
    if weekday is not None:
        weekday = int(_number(d, "preferred_weekday", where, 0, 6, integer=True))
    prereq = d.get("prereq_id")
    if prereq is not None and not isinstance(prereq, str):
        raise BackupError(f"{where} : champ « prereq_id » invalide.")
    return Task(
        id=_text(d, "id", where, maxlen=64), kind=kind, name=name,
        icon=_text(d, "icon", where, maxlen=32, allow_empty=True),
        duration=int(_number(d, "duration", where, 1, 1440, integer=True)),
        frequency=frequency if isinstance(frequency, str) else "1xjour",
        initial_priority=_number(d, "initial_priority", where, 0, 100, integer=False),
        preferred_weekday=weekday, prereq_id=prereq,
        prereq_window_days=int(_number(d, "prereq_window_days", where, 0, 365, integer=True)),
        created_date=_date(d, "created_date", where, required=True),
        done_date=_date(d, "done_date", where), due_override=_date(d, "due_override", where),
    )


def _parse_grocery(raw: Any, index: int) -> GroceryItem:
    where = f"Article n° {index}"
    d = _obj(raw, where)
    name = _text(d, "name", where, maxlen=200)
    where = f"Article « {name} »"
    try:
        state = GroceryState(d.get("state"))
    except ValueError:
        raise BackupError(f"{where} : état inconnu.") from None
    return GroceryItem(
        id=_text(d, "id", where, maxlen=64), name=name, state=state,
        last_bought_date=_date(d, "last_bought_date", where),
    )


def _parse_settings(raw: Any) -> PlanSettings:
    d = _obj(raw, "Réglages")
    form = {k: v for k, v in d.items()}
    flexibility = d.get("flexibility")
    if isinstance(flexibility, bool) or not isinstance(flexibility, (int, float)):
        raise BackupError("Réglages : champ « flexibility » invalide.")
    form["flexibility_pct"] = flexibility * 100
    settings, errors = parse_settings(form)
    if errors:
        raise BackupError("Réglages invalides : " + " ".join(errors.values()))
    return settings


def _parse_plan(raw: Any, task_ids: set[str]) -> Plan | None:
    if raw is None:
        return None
    d = _obj(raw, "Liste du jour")
    items = []
    seen: set[str] = set()
    for i, item_raw in enumerate(_list(d, "items"), start=1):
        where = f"Liste du jour, ligne {i}"
        item = _obj(item_raw, where)
        task_id = _text(item, "task_id", where, maxlen=64)
        if task_id not in task_ids:
            raise BackupError(f"{where} : tâche inconnue.")
        if task_id in seen:
            raise BackupError(f"{where} : tâche en double.")
        seen.add(task_id)
        completed = item.get("completed", False)
        if not isinstance(completed, bool):
            raise BackupError(f"{where} : champ « completed » invalide.")
        items.append(PlanItem(
            task_id=task_id,
            position=int(_number(item, "position", where, 0, 100000, integer=True)),
            completed=completed,
            prev_done_date=_date(item, "prev_done_date", where),
            prev_due_override=_date(item, "prev_due_override", where),
        ))
    return Plan(generated_on=_date(d, "generated_on", "Liste du jour", required=True), items=items)


def parse_backup(payload: bytes | str) -> Backup:
    """Lit et valide un fichier de sauvegarde ; lève BackupError sinon."""
    if isinstance(payload, bytes):
        if len(payload) > MAX_BYTES:
            raise BackupError("Fichier trop volumineux (5 Mo maximum).")
        try:
            payload = payload.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise BackupError("Le fichier n'est pas du texte UTF-8.") from None
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        raise BackupError("Le fichier n'est pas un JSON valide.") from None
    data = _obj(data, "Fichier")
    if data.get("format") != FORMAT:
        raise BackupError("Ce fichier n'est pas une sauvegarde TaskKeeper.")
    if data.get("version") != VERSION:
        raise BackupError(f"Version de sauvegarde non prise en charge ({data.get('version')!r}).")

    tasks = [_parse_task(t, i) for i, t in enumerate(_list(data, "tasks"), start=1)]
    groceries = [_parse_grocery(g, i) for i, g in enumerate(_list(data, "groceries"), start=1)]

    for label, items in (("tâches", tasks), ("articles de courses", groceries)):
        ids = [x.id for x in items]
        if len(ids) != len(set(ids)):
            raise BackupError(f"Identifiants en double parmi les {label}.")

    by_id = {t.id: t for t in tasks}
    for t in tasks:
        if t.prereq_id is not None:
            prereq = by_id.get(t.prereq_id)
            if prereq is None or not prereq.is_recurring or prereq.id == t.id:
                raise BackupError(f"Tâche « {t.name} » : prérequis invalide.")
    for t in tasks:  # pas de boucle de prérequis
        seen: set[str] = set()
        current: str | None = t.id
        while current:
            if current in seen:
                raise BackupError(f"Tâche « {t.name} » : prérequis en boucle.")
            seen.add(current)
            current = by_id[current].prereq_id

    return Backup(
        tasks=tasks, groceries=groceries,
        settings=_parse_settings(data.get("settings")),
        plan=_parse_plan(data.get("plan"), set(by_id)),
    )


# -- restauration -----------------------------------------------------------------------------

def restore(engine: Engine, backup: Backup) -> None:
    """Remplace toutes les données par celles de la sauvegarde, en une seule transaction."""
    with Session(engine) as s:
        for table in (PlanItemRow, PlanRow, TaskRow, GroceryRow, SettingRow):
            s.exec(delete(table))
        for t in backup.tasks:
            s.add(_task_to_row(t))
        for g in backup.groceries:
            s.add(_grocery_to_row(g))
        for row in SettingsRepository.rows_for(backup.settings):
            s.add(row)
        if backup.plan is not None:
            s.add(PlanRow(id=1, generated_on=backup.plan.generated_on))
            for item in backup.plan.items:
                s.add(PlanItemRow(
                    task_id=item.task_id, position=item.position, completed=item.completed,
                    prev_done_date=item.prev_done_date, prev_due_override=item.prev_due_override,
                ))
        s.commit()  # en cas d'erreur avant ce point, tout est annulé
