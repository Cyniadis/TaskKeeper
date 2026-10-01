# TaskKeeper

Tâches récurrentes et ponctuelles, liste du jour, courses.
FastAPI + HTMX + Jinja + DaisyUI, SQLite. Interface en français, adaptée au mobile.

## Lancer en local

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
TASKKEEPER_DB_PATH=data/taskkeeper.db uvicorn app.main:app --reload
pytest
```

## Migrer l'ancienne base (une seule fois)

```bash
python -m scripts.migrate_legacy --legacy-db ancien/taskkeeper.db --db-path data/taskkeeper.db
```

Les dates et priorités sont ignorées : chaque tâche repart de sa priorité initiale.

## Déployer (NAS / Docker)

```bash
docker compose up -d --build
```

Les données sont dans `./data` (volume monté sur `/data`).

## Comparer linéaire / proportionnel

```bash
python -m scripts.compare_priority --db-path data/taskkeeper.db --days 28
```

L'ancienne version Streamlit reste disponible dans l'historique de la branche `main`.
