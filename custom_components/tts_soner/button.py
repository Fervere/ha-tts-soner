"""Knapp for å spille nattkøen med en gang."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    manager = entry.runtime_data
    async_add_entities(
        [
            SpillNattKo(manager),
            GjentaSiste(manager),
            KvitterAlarm(manager),
            StilleAlarm(manager),
        ]
    )


class SpillNattKo(TtsSonerEntitet, ButtonEntity):
    """Spill alt som ligger i nattkøen nå, selv om du fortsatt sover."""

    _attr_name = "Spill nattkø nå"
    _attr_icon = "mdi:play-box-multiple"

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "spill_nattko")

    async def async_press(self) -> None:
        self.manager.spill_nattko()


class GjentaSiste(TtsSonerEntitet, ButtonEntity):
    """Spill forrige melding på nytt, der reglene tillater det nå."""

    _attr_name = "Gjenta siste"
    _attr_icon = "mdi:replay"

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "gjenta_siste")

    async def async_press(self) -> None:
        self.manager.gjenta_siste()


class KvitterAlarm(TtsSonerEntitet, ButtonEntity):
    """Kvitter alle aktive alarmer: lyden stopper og push fjernes."""

    _attr_name = "Kvitter alarm"
    _attr_icon = "mdi:check-circle"

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "kvitter_alarm")

    async def async_press(self) -> None:
        await self.manager.async_kvitter(av=await self.manager.hvem(self._context))


class StilleAlarm(TtsSonerEntitet, ButtonEntity):
    """Stopp alarmlyden nå. Alarmen er fortsatt aktiv og må kvitteres."""

    _attr_name = "Stille alarm"
    _attr_icon = "mdi:volume-off"

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "stille_alarm")

    async def async_press(self) -> None:
        await self.manager.async_stille(av=await self.manager.hvem(self._context))
