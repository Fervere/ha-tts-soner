"""Felles tilstand, kø, nattkø og avspilling for TTS-soner."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any
from uuid import uuid4

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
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
    CONF_SOVN_SENSOR,
    CONF_TESTHOYTTALER,
    CONF_TTS_PLATFORM,
    DOMAIN,
    PAUSE_MELLOM,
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
    PRIORITETER,
    Hoyttalere,
    Plan,
    Tilstand,
    lag_plan,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class _Jobb:
    """Én melding som venter på å bli spilt."""

    melding: str
    prioritet: str
    fremtid: asyncio.Future[dict[str, Any]] | None = None


class NattKo:
    """Meldinger som venter til du er våken. Lagres på disk."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{entry_id}.nattko"
        )
        self.elementer: list[dict[str, str]] = []

    async def async_last(self) -> None:
        data = await self._store.async_load()
        self.elementer = list((data or {}).get("elementer", []))

    async def async_slett_fil(self) -> None:
        await self._store.async_remove()

    @callback
    def _lagre(self) -> None:
        self._store.async_delay_save(lambda: {"elementer": self.elementer}, 1)

    @callback
    def legg_til(self, melding: str, prioritet: str) -> None:
        if prioritet not in PRIORITETER:
            prioritet = PRIORITET_INFO
        self.elementer.append(
            {
                "uid": uuid4().hex,
                "melding": melding,
                "prioritet": prioritet,
                "tid": dt_util.now().isoformat(timespec="seconds"),
            }
        )
        self._lagre()

    @callback
    def fjern(self, uids: list[str]) -> None:
        self.elementer = [e for e in self.elementer if e["uid"] not in uids]
        self._lagre()

    @callback
    def ta_alle(self) -> list[dict[str, str]]:
        alle, self.elementer = self.elementer, []
        self._lagre()
        return alle


class TtsSonerManager:
    """Holder oppsett og tilstand, og spiller av via Chime TTS i riktig rekkefølge."""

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
        self.sovn_sensor: str | None = opt.get(CONF_SOVN_SENSOR) or None
        self.tilstand = Tilstand()
        self.nattko = NattKo(hass, entry.entry_id)
        self.spiller_na: str | None = None
        self._lyttere: list[Callable[[], None]] = []
        self._ko: deque[_Jobb] = deque()
        self._signal = asyncio.Event()

    # --- Oppstart og stopp ---------------------------------------------------

    async def async_start(self) -> None:
        """Last nattkøen, start køarbeideren og følg med på søvn og klokke."""
        await self.nattko.async_last()
        self.entry.async_create_background_task(
            self.hass, self._arbeider(), f"{DOMAIN}_ko"
        )
        self.entry.async_on_unload(self._avbryt_ventende)
        self.entry.async_on_unload(
            async_track_time_change(self.hass, self._hvert_minutt, second=0)
        )
        if self.sovn_sensor:
            self.entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, [self.sovn_sensor], self._sovn_endret
                )
            )
        self.entry.async_on_unload(async_at_started(self.hass, self._ved_oppstart))

    @callback
    def _avbryt_ventende(self) -> None:
        for jobb in self._ko:
            if jobb.fremtid and not jobb.fremtid.done():
                jobb.fremtid.cancel()
        self._ko.clear()

    @callback
    def _ved_oppstart(self, _hass: HomeAssistant) -> None:
        # Ble Home Assistant startet på nytt etter at du sto opp?
        if self.nattko.elementer and not self.sover():
            self.spill_nattko()

    # --- Varsling av entiteter -----------------------------------------------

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

    # --- Regler ---------------------------------------------------------------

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

    def sover(self) -> bool:
        """Sant når søvnsensoren er på."""
        if not self.sovn_sensor:
            return False
        tilstand = self.hass.states.get(self.sovn_sensor)
        return tilstand is not None and tilstand.state == STATE_ON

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

    @property
    def antall_i_ko(self) -> int:
        return len(self._ko)

    # --- Nattkø ---------------------------------------------------------------

    @callback
    def _sovn_endret(self, event: Event) -> None:
        ny = event.data.get("new_state")
        if ny is not None and ny.state != STATE_ON and self.nattko.elementer:
            if ny.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                return  # Klokka mistet kontakt, du har ikke nødvendigvis stått opp.
            self.spill_nattko()
        self.oppdatert()

    @callback
    def _hvert_minutt(self, na: datetime) -> None:
        senest = self.tilstand.nattko_senest
        if self.nattko.elementer and (na.hour, na.minute) == (
            senest.hour,
            senest.minute,
        ):
            _LOGGER.debug("Nattkø: senest-tid nådd, spiller av")
            self.spill_nattko()

    @callback
    def spill_nattko(self) -> None:
        """Flytt alle meldinger fra nattkøen til avspillingskøen, i rekkefølge."""
        for element in self.nattko.ta_alle():
            self._legg_i_ko(_Jobb(element["melding"], element["prioritet"]))
        self.oppdatert()

    # --- Avspilling -----------------------------------------------------------

    def _sjekk_chime(self) -> None:
        if not self.hass.services.has_service(CHIME_TTS, "say"):
            raise HomeAssistantError(
                "Chime TTS er ikke installert eller ikke lastet (chime_tts.say finnes ikke)"
            )

    @callback
    def _legg_i_ko(self, jobb: _Jobb) -> None:
        if jobb.prioritet == PRIORITET_ALARM:
            self._ko.appendleft(jobb)  # Alarm går foran alt som venter.
        else:
            self._ko.append(jobb)
        self._signal.set()
        self.oppdatert()

    async def async_say(
        self,
        melding: str,
        prioritet: str,
        ignorer_sovn: bool = False,
        vent: bool = False,
    ) -> dict[str, Any]:
        """Legg meldingen i kø, eller i nattkøen hvis du sover."""
        melding = (melding or "").strip()
        if not melding:
            raise ServiceValidationError("Meldingen er tom")
        self._sjekk_chime()

        if (
            prioritet != PRIORITET_ALARM
            and not ignorer_sovn
            and not self.tilstand.testmodus
            and self.sover()
        ):
            self.nattko.legg_til(melding, prioritet)
            self.oppdatert()
            return {"status": "nattko", "i_nattko": len(self.nattko.elementer)}

        jobb = _Jobb(
            melding,
            prioritet,
            self.hass.loop.create_future() if vent else None,
        )
        self._legg_i_ko(jobb)
        if jobb.fremtid is not None:
            return await jobb.fremtid
        return {"status": "i_ko", "foran_i_ko": len(self._ko) - 1}

    async def _arbeider(self) -> None:
        """Spiller meldingene én og én, så de ikke snakker i munnen på hverandre."""
        while True:
            while not self._ko:
                self._signal.clear()
                await self._signal.wait()
            jobb = self._ko.popleft()
            self.spiller_na = jobb.melding
            self.oppdatert()
            try:
                resultat = await self._spill(jobb.melding, jobb.prioritet)
            except Exception as err:  # noqa: BLE001 - én feil skal ikke stoppe køen
                _LOGGER.error("Klarte ikke å spille '%s': %s", jobb.melding, err)
                if jobb.fremtid and not jobb.fremtid.done():
                    jobb.fremtid.set_exception(err)
            else:
                if jobb.fremtid and not jobb.fremtid.done():
                    jobb.fremtid.set_result(resultat)
            finally:
                self.spiller_na = None
                self.oppdatert()
            if self._ko:
                await asyncio.sleep(PAUSE_MELLOM)

    def _chime(self, prioritet: str) -> str:
        if prioritet == PRIORITET_ALARM:
            return self.oppsett.get(CONF_CHIME_ALARM, STANDARD_CHIME_ALARM)
        if prioritet == PRIORITET_ADVARSEL:
            return self.oppsett.get(CONF_CHIME_ADVARSEL, STANDARD_CHIME_ADVARSEL)
        return self.oppsett.get(CONF_CHIME_INFO, STANDARD_CHIME_INFO)

    async def _spill(self, melding: str, prioritet: str) -> dict[str, Any]:
        """Regn ut planen akkurat nå og spill av."""
        self._sjekk_chime()
        plan = self.plan(prioritet)
        svar: dict[str, Any] = {
            "status": "spilt" if plan.maal else "ikke_spilt",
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
            "tts_platform": self.oppsett.get(CONF_TTS_PLATFORM, STANDARD_TTS_PLATFORM),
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
