"""Réglages de la génération de la liste : lecture, validation, enregistrement."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..domain.settings import PlanSettings, parse_settings
from ..persistence.db import SettingsRepository


@dataclass
class SettingsResult:
    settings: PlanSettings | None = None
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


class SettingsService:
    def __init__(self, repo: SettingsRepository) -> None:
        self._repo = repo

    def get(self) -> PlanSettings:
        return self._repo.load()

    def save(self, raw: dict[str, object]) -> SettingsResult:
        """Enregistre seulement si tout est valide (un champ faux n'écrase rien)."""
        settings, errors = parse_settings(raw)
        if errors:
            return SettingsResult(errors=errors)
        self._repo.save(settings)
        return SettingsResult(settings=settings)

    def reset(self) -> PlanSettings:
        defaults = PlanSettings()
        self._repo.save(defaults)
        return defaults
