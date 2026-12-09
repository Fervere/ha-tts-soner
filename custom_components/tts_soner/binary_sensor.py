"""Aktiv alarm: på så lenge en alarm venter på kvittering."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from datetime import datetime

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TtsSonerConfigEntry
from .entity import TtsSonerEntitet
from .manager import TtsSonerManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AktivAlarm(entry.runtime_data), Dagtid(entry.runtime_data)])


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


KILDE_NAVN = {"tid": "klokkeslett", "sovn": "søvnsensorer", "begge": "klokkeslett og søvnsensorer"}


class Dagtid(TtsSonerEntitet, BinarySensorEntity):
    """På når det er dagtid etter TTS-soner: klokkeslett, søvnsensorer eller begge.

    Kan brukes i andre automasjoner, f.eks. påminnelser som bare skal komme på dagtid.
    """

    _attr_name = "Dagtid"
    _attr_icon = "mdi:weather-sunny"

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "dagtid")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.lytt(self.async_write_ha_state))
        self.async_on_remove(
            async_track_time_change(self.hass, self._hvert_minutt, second=0)
        )

    @callback
    def _hvert_minutt(self, _na: datetime) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self.manager.er_dagtid()

    @property
    def icon(self) -> str:
        return "mdi:weather-sunny" if self.is_on else "mdi:weather-night"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        t = self.manager.tilstand
        return {
            "styres_av": KILDE_NAVN.get(self.manager.dagtid_kilde, self.manager.dagtid_kilde),
            "fra": t.dag_fra.strftime("%H:%M"),
            "til": t.dag_til.strftime("%H:%M"),
            "sovende": self.manager.sovende(),
        }
