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

## Calendrier

L'onglet **Calendrier** (lecture seule) affiche les tâches par semaine ou par mois. Une tâche est
placée à son échéance ; si elle est en retard, sur aujourd'hui. Les récurrentes sont répétées à
chaque intervalle (« estimées », en supposant qu'elles soient faites à l'échéance). Les ponctuelles
sans échéance n'apparaissent pas.

## Fichiers CSS / JS (embarqués)

Le site n'utilise aucun service externe : le CSS (Tailwind + DaisyUI) et htmx sont dans
`app/web/static/` et servis par l'application. Ils sont versionnés dans git, donc **lancer
l'application en local ne demande pas Node**. Docker les recompile à chaque build (Node n'existe
que dans l'étape de build, pas dans l'image finale).

Après avoir modifié des classes CSS dans un template :

```bash
./scripts/build_assets.sh   # nécessite Node ; met à jour app/web/static/css/app.css
```

Un test (`tests/test_assets.py`) échoue si `app.css` n'est plus à jour par rapport aux templates
(quand `node_modules` est installé).

## Sauvegarde et restauration

Dans **Paramètres → Sauvegarde** : « Exporter » télécharge un fichier JSON (tâches, courses,
réglages, liste du jour) ; « Restaurer » le recharge. Le fichier est entièrement validé avant
toute écriture et appliqué en une seule transaction : un fichier invalide ne modifie rien.

Il n'y a pas de sauvegarde automatique : les données vivent dans `./data/taskkeeper.db`
(volume Docker). Pensez à exporter de temps en temps, ou à copier ce dossier.

## Comparer linéaire / proportionnel

```bash
python -m scripts.compare_priority --db-path data/taskkeeper.db --days 28
```

L'ancienne version Streamlit reste disponible dans l'historique de la branche `main`.
