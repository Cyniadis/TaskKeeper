"""Import unique depuis l'ancien taskkeeper.db.

    python -m scripts.migrate_legacy --legacy-db ancien/taskkeeper.db --db-path data/taskkeeper.db
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from app.persistence.db import GroceryRepository, TaskRepository, make_engine
from app.persistence.legacy_import import run_migration


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-db", type=Path, required=True)
    parser.add_argument("--db-path", type=Path, default=Path("data/taskkeeper.db"))
    parser.add_argument("--force", action="store_true", help="écrase une base non vide")
    args = parser.parse_args()

    engine = make_engine(args.db_path)
    report = run_migration(
        args.legacy_db, TaskRepository(engine), GroceryRepository(engine),
        today=date.today(), force=args.force,
    )
    print(report)


if __name__ == "__main__":
    main()
