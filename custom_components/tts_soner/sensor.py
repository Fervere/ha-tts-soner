"""Sensorer som viser hvor TTS spilles akkurat nå, og hvorfor."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)

from . import TtsSonerConfigEntry
from .entity import TtsSonerEntitet
from .logic import Plan
from .manager import TtsSonerManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities([AktiveHoyttalere(manager), Modus(manager)])


def _svarer(tilstand: State | None) -> bool:
    return tilstand is not None and tilstand.state not in (
        STATE_UNAVAILABLE,
        STATE_UNKNOWN,
    )


class _PlanSensor(TtsSonerEntitet, SensorEntity):
    """Oppdateres når innstillinger, klokka eller høyttalere endrer seg."""

    def __init__(self, manager: TtsSonerManager, nokkel: str) -> None:
        super().__init__(manager, nokkel)
        self._plan: Plan = manager.plan()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.lytt(self._oppdater))
        self.async_on_remove(
            async_track_time_change(self.hass, self._hvert_minutt, second=0)
        )
        if self.manager.sovn_sensor:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, [self.manager.sovn_sensor], self._sovn_endret
                )
            )
        if hoyttalere := self.manager.alle_entiteter():
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, hoyttalere, self._hoyttaler_endret
                )
            )
        self._oppdater()

    @callback
    def _hvert_minutt(self, _na: datetime) -> None:
        self._oppdater()

    @callback
    def _sovn_endret(self, _event: Event) -> None:
        self._oppdater()

    @callback
    def _hoyttaler_endret(self, event: Event) -> None:
        # Bare tilgjengelighet betyr noe for reglene, ikke hva som spilles.
        if _svarer(event.data.get("old_state")) != _svarer(event.data.get("new_state")):
            self._oppdater()

    @callback
    def _oppdater(self) -> None:
        self._plan = self.manager.plan()
        if self.hass is not None:
            self.async_write_ha_state()


class AktiveHoyttalere(_PlanSensor):
    """Antall høyttalere som får en vanlig info-melding nå."""

    _attr_name = "Aktive høyttalere"
    _attr_icon = "mdi:speaker-multiple"
    _attr_native_unit_of_measurement = "høyttalere"

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "aktive_hoyttalere")

    @property
    def native_value(self) -> int:
        return len(self._plan.maal)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "aktive": self._plan.maal,
            "aktive_navn": [self.manager.vennlig_navn(e) for e in self._plan.maal],
            "volum": round(self._plan.volum),
            "modus": self._plan.modus,
            "grunn": self._plan.grunn,
            "sover": self.manager.sover(),
            "i_nattko": len(self.manager.nattko.elementer),
            "i_ko": self.manager.antall_i_ko,
            "spiller_na": self.manager.spiller_na,
            "detaljer": [
                {**d.som_dict(), "navn": self.manager.vennlig_navn(d.entity_id)}
                for d in self._plan.detaljer
            ],
        }


class Modus(_PlanSensor):
    """Normal, Baby sover, Natt, Test eller Av."""

    _attr_name = "Modus"
    _attr_icon = "mdi:account-voice"

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "modus")

    @property
    def native_value(self) -> str:
        return self._plan.modus
