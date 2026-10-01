"""Configuration lue depuis l'environnement."""
from __future__ import annotations

import os
from pathlib import Path

# Fichier SQLite : dans Docker, /data est un volume monté depuis le NAS.
DB_PATH = Path(os.environ.get("TASKKEEPER_DB_PATH", "data/taskkeeper.db"))
