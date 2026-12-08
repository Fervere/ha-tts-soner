"""Klokkeslett for babytid og dagtid."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import TtsSonerConfigEntry
from .entity import TtsSonerEntitet
from .manager import TtsSonerManager

KLOKKESLETT: list[tuple[str, str, str]] = [
    # (felt i Tilstand, navn, ikon)
    ("baby_fra", "Babyrom fra", "mdi:baby-face-outline"),
    ("baby_til", "Babyrom til", "mdi:baby-face-outline"),
    ("dag_fra", "Dagtid fra", "mdi:weather-sunny"),
    ("dag_til", "Dagtid til", "mdi:weather-night"),
    ("nattko_senest", "Nattkø senest", "mdi:playlist-clock"),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities(Klokkeslett(manager, f, n, i) for f, n, i in KLOKKESLETT)


class Klokkeslett(TtsSonerEntitet, TimeEntity, RestoreEntity):
    """Et klokkeslett som styrer reglene."""

    def __init__(
        self, manager: TtsSonerManager, felt: str, navn: str, ikon: str
    ) -> None:
        super().__init__(manager, felt)
        self._felt = felt
        self._attr_name = navn
        self._attr_icon = ikon

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if siste := await self.async_get_last_state():
            try:
                verdi = time.fromisoformat(siste.state)
            except ValueError:
                return
            setattr(self.manager.tilstand, self._felt, verdi)
            self.manager.oppdatert()

    @property
    def native_value(self) -> time:
        return getattr(self.manager.tilstand, self._felt)

    async def async_set_value(self, value: time) -> None:
        setattr(self.manager.tilstand, self._felt, value.replace(second=0, microsecond=0))
        self.async_write_ha_state()
        self.manager.oppdatert()
