"""Article de la liste de courses."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from enum import Enum


class GroceryState(str, Enum):
    TO_BUY = "to_buy"
    BOUGHT = "bought"
    NOT_TO_BUY = "not_to_buy"


def new_id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class GroceryItem:
    name: str
    state: GroceryState = GroceryState.TO_BUY
    last_bought_date: date | None = None
    id: str = field(default_factory=new_id)

    def mark_bought(self, day: date) -> None:
        self.state = GroceryState.BOUGHT
        self.last_bought_date = day

    def set_state(self, state: GroceryState, today: date) -> None:
        """« Acheté » enregistre la date d'achat ; les autres états la conservent."""
        if state is GroceryState.BOUGHT:
            self.mark_bought(today)
        else:
            self.state = state
