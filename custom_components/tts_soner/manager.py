"""Felles tilstand og avspilling for TTS-soner."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from .const import (
    CHIME_TTS,
    CONF_BABYROM,
    CONF_CHIME_ADVARSEL,
    CONF_CHIME_ALARM,
    CONF_CHIME_ALARM_SLUTT,
    CONF_CHIME_INFO,
    CONF_FELLES,
    CONF_GJESTEROM,
    CONF_TESTHOYTTALER,
    CONF_TTS_PLATFORM,
    STANDARD_CHIME_ADVARSEL,
    STANDARD_CHIME_ALARM,
    STANDARD_CHIME_ALARM_SLUTT,
    STANDARD_CHIME_INFO,
    STANDARD_TTS_PLATFORM,
    TEMPO,
)
from .logic import (
    PRIORITET_ADVARSEL,
    PRIORITET_ALARM,
    PRIORITET_INFO,
    Hoyttalere,
    Plan,
    Tilstand,
    lag_plan,
)

_LOGGER = logging.getLogger(__name__)


class TtsSonerManager:
    """Holder oppsett, brukerstyrt tilstand og spiller av via Chime TTS."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        opt = {**entry.data, **entry.options}
        self.oppsett = opt
        self.hoyttalere = Hoyttalere(
            felles=list(opt.get(CONF_FELLES, [])),
            babyrom=list(opt.get(CONF_BABYROM, [])),
            gjesterom=list(opt.get(CONF_GJESTEROM, [])),
            testhoyttaler=opt.get(CONF_TESTHOYTTALER) or None,
        )
        self.tilstand = Tilstand()
        self._lyttere: list[Callable[[], None]] = []
        self._las = asyncio.Lock()

    # --- Varsling av entiteter -------------------------------------------

    @callback
    def lytt(self, tilbakekall: Callable[[], None]) -> Callable[[], None]:
        """Registrer en lytter. Returnerer funksjon som fjerner den."""
        self._lyttere.append(tilbakekall)

        @callback
        def _fjern() -> None:
            if tilbakekall in self._lyttere:
                self._lyttere.remove(tilbakekall)

        return _fjern

    @callback
    def oppdatert(self) -> None:
        """Si fra til alle entiteter at noe er endret."""
        for tilbakekall in list(self._lyttere):
            tilbakekall()

    # --- Regler -----------------------------------------------------------

    def alle_entiteter(self) -> list[str]:
        """Alle høyttalere integrasjonen følger med på."""
        ut = [e for e, _ in self.hoyttalere.alle()]
        if self.hoyttalere.testhoyttaler and self.hoyttalere.testhoyttaler not in ut:
            ut.append(self.hoyttalere.testhoyttaler)
        return ut

    def tilgjengelig(self, entity_id: str) -> bool:
        tilstand = self.hass.states.get(entity_id)
        return tilstand is not None and tilstand.state not in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        )

    def vennlig_navn(self, entity_id: str) -> str:
        """Navnet brukeren ser. Faller tilbake på registeret ved oppstart,
        før høyttalerne har fått tilstand."""
        tilstand = self.hass.states.get(entity_id)
        if tilstand and tilstand.name and tilstand.name != entity_id:
            return tilstand.name
        if oppforing := er.async_get(self.hass).async_get(entity_id):
            if oppforing.name or oppforing.original_name:
                return oppforing.name or oppforing.original_name
            if oppforing.device_id and (
                enhet := dr.async_get(self.hass).async_get(oppforing.device_id)
            ):
                return enhet.name_by_user or enhet.name or entity_id
        return entity_id.split(".", 1)[-1].replace("_", " ").capitalize()

    def plan(self, prioritet: str = PRIORITET_INFO) -> Plan:
        return lag_plan(
            self.hoyttalere,
            self.tilstand,
            dt_util.now().time(),
            prioritet,
            self.tilgjengelig,
        )

    # --- Avspilling -------------------------------------------------------

    def _chime(self, prioritet: str) -> str:
        if prioritet == PRIORITET_ALARM:
            return self.oppsett.get(CONF_CHIME_ALARM, STANDARD_CHIME_ALARM)
        if prioritet == PRIORITET_ADVARSEL:
            return self.oppsett.get(CONF_CHIME_ADVARSEL, STANDARD_CHIME_ADVARSEL)
        return self.oppsett.get(CONF_CHIME_INFO, STANDARD_CHIME_INFO)

    async def async_say(self, melding: str, prioritet: str) -> dict[str, Any]:
        """Spill av meldingen der reglene sier det er greit."""
        melding = (melding or "").strip()
        if not melding:
            raise ServiceValidationError("Meldingen er tom")
        if not self.hass.services.has_service(CHIME_TTS, "say"):
            raise HomeAssistantError(
                "Chime TTS er ikke installert eller ikke lastet (chime_tts.say finnes ikke)"
            )

        # Låsen gjør at meldinger spilles én og én, i rekkefølge.
        async with self._las:
            plan = self.plan(prioritet)
            svar: dict[str, Any] = {
                "spilt": bool(plan.maal),
                "hoyttalere": plan.maal,
                "volum": round(plan.volum),
                "modus": plan.modus,
                "grunn": plan.grunn,
            }
            if not plan.maal:
                _LOGGER.debug("Spiller ikke '%s': %s", melding, plan.grunn)
                return svar

            data: dict[str, Any] = {
                "message": melding,
                "tts_platform": self.oppsett.get(
                    CONF_TTS_PLATFORM, STANDARD_TTS_PLATFORM
                ),
                "chime_path": self._chime(prioritet),
                "volume_level": plan.volum_niva,
                "tts_speed": TEMPO.get(prioritet, 100),
                "announce": True,
                "fade_audio": True,
                "join_players": False,
                "cache": prioritet != PRIORITET_ALARM,
            }
            if prioritet == PRIORITET_ALARM:
                data["end_chime_path"] = self.oppsett.get(
                    CONF_CHIME_ALARM_SLUTT, STANDARD_CHIME_ALARM_SLUTT
                )

            _LOGGER.debug("Spiller '%s' på %s (%s)", melding, plan.maal, plan.modus)
            await self.hass.services.async_call(
                CHIME_TTS,
                "say",
                data,
                target={"entity_id": plan.maal},
                blocking=True,
            )
            return svar
