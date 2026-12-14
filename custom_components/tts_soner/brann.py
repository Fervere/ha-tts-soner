"""Brannalarm: røykvarslere som gir alarm på alle høyttalere og kritisk push.

Røyk fra en av de valgte røykvarslerne gir en alarm som må kvitteres:
alle høyttalere med alarmvolum (også babyrommet og om natta), gjentatt hvert
minutt, og kritisk push til alle mottakerne (også der push er slått av). Den gir aldri opp før noen
kvitterer. Røykvarslerne selv piper som før; dette kommer i tillegg.

En røykvarsler som mister kontakten, er ikke brann: det melder enhetsvakten.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.start import async_at_started

from .alarmliste import KILDE_BRANN
from .const import BRANN_ALARM_ID, BRANN_GJENTA_MIN, CONF_BRANN_SENSORER, DOMAIN
from .logic import ALARM_ALLE, PRIORITET_ALARM, PRIORITET_INFO

if TYPE_CHECKING:
    from .manager import TtsSonerManager

_LOGGER = logging.getLogger(__name__)

TITTEL = "🔥 Brannalarm"
TAG_STILLE = "tts_soner_brann_stille"


def brannmelding(steder: list[str]) -> tuple[str, str]:
    """Teksten på push og det som leses opp."""
    hvor = steder[0] if len(steder) == 1 else ", ".join(steder[:-1]) + f" og {steder[-1]}"
    return (
        f"Røyk oppdaget: {hvor}.",
        f"Brannalarm! Røyk i {hvor}.",
    )


class Brannvakt:
    """Følger med på røykvarslerne og starter brannalarmen."""

    def __init__(self, hass: HomeAssistant, manager: TtsSonerManager) -> None:
        self.hass = hass
        self.manager = manager
        self.sensorer: list[str] = list(manager.oppsett.get(CONF_BRANN_SENSORER) or [])

    @property
    def aktiv(self) -> bool:
        """Brannalarmen venter på kvittering."""
        return BRANN_ALARM_ID in self.manager.alarmer.alarmer

    def utlost(self) -> list[str]:
        """Røykvarslerne som melder røyk nå."""
        return [
            e for e in self.sensorer
            if (s := self.hass.states.get(e)) is not None and s.state == STATE_ON
        ]

    def roykfri(self) -> bool:
        """Alle røykvarslerne melder «ingen røyk». En som ikke svarer, vet vi ikke om."""
        return all(
            (s := self.hass.states.get(e)) is not None and s.state == STATE_OFF
            for e in self.sensorer
        )

    async def async_start(self) -> None:
        if not self.sensorer:
            return
        entry = self.manager.entry
        entry.async_on_unload(
            async_track_state_change_event(self.hass, self.sensorer, self._endret)
        )
        entry.async_on_unload(async_at_started(self.hass, self._ved_oppstart))

    @callback
    def _ved_oppstart(self, _hass: HomeAssistant) -> None:
        # Røyk som kom mens Home Assistant startet. En alarm som allerede var
        # aktiv, er lagret og gjentas som før.
        if (utlost := self.utlost()) and not self.aktiv:
            self._start(utlost)
        elif self.roykfri():
            # Røyken forsvant mens Home Assistant var av: lyseblå i alarmlista.
            self.manager.alarmliste.til_normal(BRANN_ALARM_ID)

    @callback
    def _endret(self, event: Event) -> None:
        ny = event.data.get("new_state")
        gammel = event.data.get("old_state")
        if ny is None:
            return
        ble_pa = ny.state == STATE_ON and (gammel is None or gammel.state != STATE_ON)
        if ble_pa:
            self._start(self.utlost())
            return
        # Bare «av» betyr at røyken er borte. En røykvarsler som brenner opp
        # eller mister kontakten under en brann, er ikke røykfri.
        if (
            ny.state == STATE_OFF
            and (gammel is None or gammel.state != STATE_OFF)
            and self.roykfri()
        ):
            self.manager.entry.async_create_task(
                self.hass, self._async_stille(), f"{DOMAIN}_brann_stille"
            )

    @callback
    def _start(self, utlost: list[str]) -> None:
        if not utlost:
            return
        _LOGGER.warning("Brannalarm: røyk fra %s", ", ".join(utlost))
        self.manager.entry.async_create_task(
            self.hass, self._async_varsle(utlost), f"{DOMAIN}_brann"
        )

    async def _async_varsle(self, utlost: list[str]) -> None:
        melding, tale = brannmelding([self.sted(e) for e in utlost])
        try:
            await self.manager.async_varsle(
                melding,
                PRIORITET_ALARM,
                varsle_tts=True,
                tts_melding=tale,
                tittel=TITTEL,
                ignorer_sovn=True,
                kvittering=True,
                alarm_id=BRANN_ALARM_ID,
                gjenta_hvert=BRANN_GJENTA_MIN,
                maks_varighet=0,
                alarm_hoyttalere=ALARM_ALLE,
                kilde=KILDE_BRANN,
                folges=True,
                # Brann går til alle telefonene, også der push er slått av.
                tving_push=True,
            )
        except Exception:  # En brannalarm skal aldri stoppe på en feil
            _LOGGER.exception("Klarte ikke å sende brannalarmen")

    async def _async_stille(self) -> None:
        """Røyken er borte: si fra på push. Alarmen må fortsatt kvitteres."""
        self.manager.alarmliste.til_normal(BRANN_ALARM_ID)
        if not self.aktiv:
            return
        await self.manager.async_varsle(
            "Røykvarslerne melder ikke røyk lenger. Brannalarmen må fortsatt kvitteres.",
            PRIORITET_INFO,
            tale=False,
            tittel="Røyken er borte",
            tag=TAG_STILLE,
        )

    def sted(self, entity_id: str) -> str:
        """«Kjeller stue» (rommet), ellers navnet på røykvarsleren."""
        oppforing = er.async_get(self.hass).async_get(entity_id)
        omrade_id = oppforing.area_id if oppforing else None
        if omrade_id is None and oppforing and oppforing.device_id:
            enhet = dr.async_get(self.hass).async_get(oppforing.device_id)
            omrade_id = enhet.area_id if enhet else None
        if omrade_id and (omrade := ar.async_get(self.hass).async_get_area(omrade_id)):
            return omrade.name
        return self.manager.vennlig_navn(entity_id)
