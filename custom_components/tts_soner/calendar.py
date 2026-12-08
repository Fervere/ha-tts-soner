"""Varselloggen som kalendere: én per prioritet, så kalendervisningen kan filtrere."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import TtsSonerConfigEntry
from .const import LOGG_MAKS
from .entity import TtsSonerEntitet
from .logic import PRIORITET_ADVARSEL, PRIORITET_ALARM, PRIORITET_INFO
from .manager import TtsSonerManager

KALENDERE = [
    (PRIORITET_INFO, "Varsler info", "mdi:information-outline"),
    (PRIORITET_ADVARSEL, "Varsler advarsel", "mdi:alert-outline"),
    (PRIORITET_ALARM, "Varsler alarm", "mdi:alarm-light"),
]

# Et varsel vises som en hendelse på ett minutt.
VARIGHET = timedelta(minutes=1)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities(Varselkalender(manager, p, n, i) for p, n, i in KALENDERE)


def _hendelse(element: dict[str, Any]) -> CalendarEvent | None:
    start = dt_util.parse_datetime(element["tid"])
    if start is None:
        return None
    linjer = []
    if element.get("tittel"):
        linjer.append(element["tittel"])
    if element.get("push"):
        linjer.append("Push: " + ", ".join(element["push"]))
    if element.get("hoyttalere"):
        linjer.append(f"Høyttalere: {element['hoyttalere']}")
    for h in element.get("hendelser", []):
        hvem = f" ({h['av']})" if h.get("av") else ""
        resultat = f": {h['resultat']}" if h.get("resultat") else ""
        linjer.append(f"{h['tid'][11:16]} {h['hva']}{resultat}{hvem}")
    return CalendarEvent(
        start=start,
        end=start + VARIGHET,
        summary=element["melding"],
        description="\n".join(linjer) or None,
        uid=element.get("id"),
    )


class Varselkalender(TtsSonerEntitet, CalendarEntity):
    """Alle varsler med én prioritet."""

    def __init__(
        self, manager: TtsSonerManager, prioritet: str, navn: str, ikon: str
    ) -> None:
        super().__init__(manager, f"kalender_{prioritet}")
        self._prioritet = prioritet
        self._attr_name = navn
        self._attr_icon = ikon

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.lytt(self.async_write_ha_state))

    @property
    def event(self) -> CalendarEvent | None:
        """Siste varsel, mens det fortsatt er «pågående» (ett minutt)."""
        siste = self.manager.logg.sok(prioriteter=[self._prioritet], antall=1)
        if siste and (hendelse := _hendelse(siste[0])) and hendelse.end > dt_util.now():
            return hendelse
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        elementer = self.manager.logg.sok(
            prioriteter=[self._prioritet],
            antall=LOGG_MAKS,
            siden=start_date - VARIGHET,
            til=end_date,
        )
        return [h for e in elementer if (h := _hendelse(e))]
