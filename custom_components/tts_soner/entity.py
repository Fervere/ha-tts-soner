"""Felles grunnklasse for TTS-soner-entiteter."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAVN
from .manager import TtsSonerManager


class TtsSonerEntitet(Entity):
    """Alle entiteter samles på én enhet, «TTS-soner»."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: TtsSonerManager, nokkel: str) -> None:
        self.manager = manager
        self._attr_unique_id = f"{manager.entry.entry_id}_{nokkel}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry.entry_id)},
            name=NAVN,
            manufacturer="Fervere",
            model="Høyttalerregler",
            entry_type=DeviceEntryType.SERVICE,
        )
