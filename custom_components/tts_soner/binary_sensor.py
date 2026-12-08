"""Aktiv alarm: på så lenge en alarm venter på kvittering."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TtsSonerConfigEntry
from .entity import TtsSonerEntitet
from .manager import TtsSonerManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AktivAlarm(entry.runtime_data)])


class AktivAlarm(TtsSonerEntitet, BinarySensorEntity):
    """På når minst én alarm ikke er kvittert."""

    _attr_name = "Aktiv alarm"
    _attr_device_class = BinarySensorDeviceClass.SAFETY

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "aktiv_alarm")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.lytt(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        return bool(self.manager.alarmer.alarmer)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "alarmer": [
                {
                    "id": a["id"],
                    "melding": a["push"]["melding"],
                    "start": a["start"],
                    "stille_til": a.get("stille_til"),
                    "neste_gjentakelse": a.get("neste"),
                }
                for a in self.manager.alarmer.alarmer.values()
            ]
        }
