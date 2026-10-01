"""Compare les modes de priorité (linéaire / proportionnel) sur vos tâches.

Simule N jours : chaque jour on génère la liste et on suppose que TOUT ce qui
est proposé est fait (cas idéal). Aucune donnée n'est modifiée en base.

    python -m scripts.compare_priority --db-path data/taskkeeper.db --days 28
"""
from __future__ import annotations

import argparse
import copy
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from app.domain.priority import lateness_days
from app.domain.selector import select_daily
from app.domain.settings import PlanSettings, PriorityMode
from app.domain.task import Task
from app.persistence.db import SettingsRepository, TaskRepository, make_engine


def simulate(tasks: list[Task], start: date, days: int, settings: PlanSettings) -> dict:
    tasks = copy.deepcopy(tasks)
    counts: Counter[str] = Counter()
    first_day: list[Task] = []
    minutes: list[int] = []
    max_late: dict[str, int] = {}
    for offset in range(days):
        day = start + timedelta(days=offset)
        selection = select_daily(tasks, day, settings)
        if offset == 0:
            first_day = list(selection.selected)
        minutes.append(selection.total_minutes)
        for t in tasks:
            late = lateness_days(t, day)
            max_late[t.name] = max(max_late.get(t.name, 0), late)
        for t in selection.selected:
            counts[t.name] += 1
            t.complete(day)
    return {"counts": counts, "first_day": first_day, "minutes": minutes, "max_late": max_late}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", type=Path, default=Path("data/taskkeeper.db"))
    parser.add_argument("--days", type=int, default=28)
    parser.add_argument("--start", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()

    engine = make_engine(args.db_path)
    tasks = [t for t in TaskRepository(engine).get_all() if t.is_recurring]
    base = SettingsRepository(engine).load()

    results = {}
    for mode in (PriorityMode.LINEAR, PriorityMode.PROPORTIONAL):
        settings = PlanSettings(**{**base.__dict__, "priority_mode": mode})
        results[mode] = simulate(tasks, args.start, args.days, settings)

    print(f"Budget {base.daily_budget} min ±{int(base.flexibility * 100)} % — {args.days} jours simulés\n")
    for mode, res in results.items():
        avg = sum(res["minutes"]) / len(res["minutes"])
        print(f"=== {mode.value} === (moyenne {avg:.0f} min/jour, "
              f"min {min(res['minutes'])}, max {max(res['minutes'])})")
        print("Jour 1 :")
        for t in res["first_day"]:
            print(f"  {t.icon} {t.name} ({t.duration} min)")
        print()

    print(f"{'Tâche':<56} {'fréq.':<10} {'linéaire':>8} {'propor.':>8} {'retard max (lin/prop)':>22}")
    lin, prop = results[PriorityMode.LINEAR], results[PriorityMode.PROPORTIONAL]
    for t in sorted(tasks, key=lambda t: t.frequency_obj.days):
        print(f"{t.name[:55]:<56} {t.frequency:<10} {lin['counts'][t.name]:>8} {prop['counts'][t.name]:>8} "
              f"{lin['max_late'][t.name]:>10} / {prop['max_late'][t.name]:<8}")


if __name__ == "__main__":
    main()
