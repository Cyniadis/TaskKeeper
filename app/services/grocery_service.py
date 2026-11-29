"""Liste de courses : règles métier, sans dépendance web."""
from __future__ import annotations

from datetime import date

from ..domain.grocery import GroceryItem, GroceryState
from ..persistence.db import GroceryRepository

MAX_NAME_LENGTH = 80

_STATE_ORDER = {GroceryState.TO_BUY: 0, GroceryState.BOUGHT: 1, GroceryState.NOT_TO_BUY: 2}


def clean_name(raw: str) -> str:
    """Espaces normalisés, longueur bornée ; chaîne vide si rien d'utilisable."""
    return " ".join(raw.split())[:MAX_NAME_LENGTH]


class GroceryService:
    def __init__(self, repo: GroceryRepository) -> None:
        self._repo = repo

    def list_items(self) -> list[GroceryItem]:
        """Triés par état (à acheter, acheté, ne pas acheter) puis par nom."""
        return sorted(
            self._repo.get_all(),
            key=lambda g: (_STATE_ORDER[g.state], g.name.casefold()),
        )

    def add(self, raw_name: str) -> GroceryItem | None:
        """Ajoute un article. Si le nom existe déjà (sans tenir compte de la casse),
        l'article existant repasse « à acheter » au lieu de créer un doublon."""
        name = clean_name(raw_name)
        if not name:
            return None
        existing = next(
            (g for g in self._repo.get_all() if g.name.casefold() == name.casefold()), None
        )
        if existing is not None:
            if existing.state is not GroceryState.TO_BUY:
                existing.state = GroceryState.TO_BUY
                self._repo.update(existing)
            return existing
        item = GroceryItem(name=name)
        self._repo.add(item)
        return item

    def set_state(self, item_id: str, state: GroceryState, today: date) -> None:
        item = self._repo.get(item_id)
        if item is None:
            return
        item.set_state(state, today)
        self._repo.update(item)

    def rename(self, item_id: str, raw_name: str) -> None:
        name = clean_name(raw_name)
        item = self._repo.get(item_id)
        if item is None or not name:
            return
        item.name = name
        self._repo.update(item)

    def remove(self, item_id: str) -> None:
        self._repo.delete(item_id)
