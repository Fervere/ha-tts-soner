"""Felles tilstand, kø, nattkø, push, logg og avspilling for TTS-soner."""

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
    CONF_ALARM_GJENTA,
    CONF_ALARM_PAUSE,
    CONF_BABYROM,
    CONF_CHIME_ADVARSEL,
    CONF_CHIME_ALARM,
    CONF_CHIME_ALARM_SLUTT,
    CONF_CHIME_INFO,
    CONF_EKSTRA,
    CONF_FELLES,
    CONF_GJESTEROM,
    CONF_MOTTAKERE,
    CONF_SOVN_SENSOR,
    CONF_SPRAK,
    CONF_STEMME,
    CONF_TESTHOYTTALER,
    CONF_TONEHOYDE,
    CONF_TTS_PLATFORM,
    DOMAIN,
    LOGG_LENGDE,
    PAUSE_MELLOM,
    PUSH,
    STANDARD_ALARM_GJENTA,
    STANDARD_ALARM_PAUSE,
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


def mottaker_id(verdi: str) -> str:
    """`notify.mobile_app_x` og `mobile_app_x` er samme mottaker."""
    verdi = verdi.strip()
    return verdi.split(".", 1)[1] if verdi.startswith("notify.") else verdi


def mottaker_navn(mottaker: str) -> str:
    """`mobile_app_kjell_vegar_mobil` → `Kjell vegar mobil`."""
    navn = mottaker.removeprefix("mobile_app_").replace("_", " ").strip()
    return navn[:1].upper() + navn[1:] if navn else mottaker


@dataclass
class _Jobb:
    """Én melding som venter på å bli spilt."""

    melding: str
    prioritet: str
    soner: bool = True
    ekstra: bool = True
    fremtid: asyncio.Future[dict[str, Any]] | None = None


class _Lagret:
    """Liten hjelper for data som skal overleve omstart."""

    def __init__(self, hass: HomeAssistant, navn: str) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{navn}")
        self.data: dict[str, Any] = {}

    async def async_last(self) -> None:
        self.data = dict(await self._store.async_load() or {})

    async def async_slett_fil(self) -> None:
        await self._store.async_remove()

    @callback
    def lagre(self) -> None:
        self._store.async_delay_save(lambda: self.data, 1)


class NattKo(_Lagret):
    """Meldinger som venter til du er våken."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        super().__init__(hass, f"{entry_id}.nattko")

    @property
    def elementer(self) -> list[dict[str, str]]:
        return self.data.setdefault("elementer", [])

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
        self.lagre()

    @callback
    def fjern(self, uids: list[str]) -> None:
        self.data["elementer"] = [e for e in self.elementer if e["uid"] not in uids]
        self.lagre()

    @callback
    def ta_alle(self) -> list[dict[str, str]]:
        alle = self.elementer
        self.data["elementer"] = []
        self.lagre()
        return alle


class VarselLogg(_Lagret):
    """De siste varslene, og når siste varsel ble sendt."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        super().__init__(hass, f"{entry_id}.logg")

    @property
    def elementer(self) -> list[dict[str, Any]]:
        return self.data.setdefault("elementer", [])

    @property
    def sist_varslet(self) -> datetime | None:
        if verdi := self.data.get("sist_varslet"):
            return dt_util.parse_datetime(verdi)
        return None

    @callback
    def merk_sendt(self) -> None:
        self.data["sist_varslet"] = dt_util.now().isoformat(timespec="seconds")
        self.lagre()

    @callback
    def legg_til(self, element: dict[str, Any]) -> None:
        self.elementer.insert(0, element)
        del self.elementer[LOGG_LENGDE:]
        self.lagre()


class TtsSonerManager:
    """Holder oppsett og tilstand, sender push og spiller av i riktig rekkefølge."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        opt = {**entry.data, **entry.options}
        self.oppsett = opt
        self.hoyttalere = Hoyttalere(
            felles=list(opt.get(CONF_FELLES, [])),
            babyrom=list(opt.get(CONF_BABYROM, [])),
            gjesterom=list(opt.get(CONF_GJESTEROM, [])),
            ekstra=list(opt.get(CONF_EKSTRA, [])),
            testhoyttaler=opt.get(CONF_TESTHOYTTALER) or None,
        )
        self.mottakere: list[str] = [
            mottaker_id(m) for m in opt.get(CONF_MOTTAKERE, [])
        ]
        self.push_av: set[str] = set()
        self.sovn_sensor: str | None = opt.get(CONF_SOVN_SENSOR) or None
        self.tilstand = Tilstand()
        self.nattko = NattKo(hass, entry.entry_id)
        self.logg = VarselLogg(hass, entry.entry_id)
        self.spiller_na: str | None = None
        self.siste_spilt: tuple[str, str] | None = None
        self._lyttere: list[Callable[[], None]] = []
        self._ko: deque[_Jobb] = deque()
        self._signal = asyncio.Event()

    # --- Oppstart og stopp ---------------------------------------------------

    async def async_start(self) -> None:
        """Last lagrede data, start køarbeideren og følg med på søvn og klokke."""
        await self.nattko.async_last()
        await self.logg.async_last()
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

    def plan(
        self, prioritet: str = PRIORITET_INFO, soner: bool = True, ekstra: bool = True
    ) -> Plan:
        return lag_plan(
            self.hoyttalere,
            self.tilstand,
            dt_util.now().time(),
            prioritet,
            self.tilgjengelig,
            soner=soner,
            ekstra=ekstra,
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
        """Flytt nattkøen til avspillingskøen, i rekkefølge.
        Ekstra-høyttalerne fikk meldingene da de kom, så de hoppes over nå."""
        for element in self.nattko.ta_alle():
            self._legg_i_ko(
                _Jobb(element["melding"], element["prioritet"], ekstra=False)
            )
        self.oppdatert()

    # --- Inngangen: varsle og si ---------------------------------------------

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
        soner: bool = True,
    ) -> dict[str, Any]:
        """Spill av på høyttalerne. Sover du, venter sonene i nattkøen,
        mens ekstra-høyttalerne får meldingen med en gang."""
        melding = (melding or "").strip()
        if not melding:
            raise ServiceValidationError("Meldingen er tom")
        self._sjekk_chime()

        if (
            soner
            and prioritet != PRIORITET_ALARM
            and not ignorer_sovn
            and not self.tilstand.testmodus
            and self.sover()
        ):
            self.nattko.legg_til(melding, prioritet)
            svar: dict[str, Any] = {
                "status": "nattko",
                "i_nattko": len(self.nattko.elementer),
            }
            if self.hoyttalere.ekstra:
                self._legg_i_ko(_Jobb(melding, prioritet, soner=False, ekstra=True))
            self.oppdatert()
            return svar

        jobb = _Jobb(
            melding,
            prioritet,
            soner=soner,
            ekstra=True,
            fremtid=self.hass.loop.create_future() if vent else None,
        )
        self._legg_i_ko(jobb)
        if jobb.fremtid is not None:
            return await jobb.fremtid
        return {"status": "i_ko", "foran_i_ko": len(self._ko) - 1}

    async def async_varsle(
        self,
        melding: str,
        prioritet: str = PRIORITET_INFO,
        varsle_tts: bool = False,
        tts_melding: str | None = None,
        push: bool = True,
        mottakere: list[str] | None = None,
        lagre: bool = True,
        tag: str | None = None,
        tittel: str | None = None,
        ignorer_sovn: bool = False,
    ) -> dict[str, Any]:
        """Alt det gamle Master-scriptet gjorde: push, høyttalere og logg."""
        melding = (melding or "").strip()
        if not melding:
            raise ServiceValidationError("Meldingen er tom")
        if prioritet not in PRIORITETER:
            prioritet = PRIORITET_INFO
        tale = (tts_melding or "").strip() or melding
        # Som før: advarsel spilles alltid; info og alarm når varsle_tts er på.
        soner = varsle_tts or prioritet == PRIORITET_ADVARSEL
        svar: dict[str, Any] = {}

        # Push først, så telefonene får det med en gang.
        if push:
            svar["push"] = await self._async_push(
                melding, prioritet, mottakere, tag, tittel
            )
        else:
            svar["push"] = []

        # Høyttalere: sonene etter reglene, ekstra-høyttalerne alltid.
        hoyttaler_svar: dict[str, Any] = {"status": "ikke_bedt_om"}
        if self.hass.services.has_service(CHIME_TTS, "say"):
            if soner or self.hoyttalere.ekstra:
                hoyttaler_svar = await self.async_say(
                    tale, prioritet, ignorer_sovn=ignorer_sovn, soner=soner
                )
        elif soner:
            _LOGGER.warning("Chime TTS mangler, kan ikke spille '%s'", tale)
            hoyttaler_svar = {"status": "chime_tts_mangler"}
        svar["hoyttalere"] = hoyttaler_svar

        self.logg.merk_sendt()
        if lagre:
            self.logg.legg_til(
                {
                    "tid": dt_util.now().isoformat(timespec="seconds"),
                    "melding": melding,
                    "prioritet": prioritet,
                    "push": svar["push"],
                    "hoyttalere": hoyttaler_svar.get("status"),
                }
            )
        self.oppdatert()
        return svar

    @callback
    def gjenta_siste(self) -> bool:
        """Spill forrige melding på nytt, etter reglene slik de er nå."""
        if not self.siste_spilt:
            return False
        melding, prioritet = self.siste_spilt
        self._legg_i_ko(_Jobb(melding, prioritet))
        return True

    # --- Push -----------------------------------------------------------------

    def aktive_mottakere(self, onsket: list[str] | None) -> list[str]:
        if onsket is None:
            valgte = list(self.mottakere)
        else:
            valgte = [mottaker_id(m) for m in onsket]
        return [m for m in valgte if m not in self.push_av]

    async def _async_push(
        self,
        melding: str,
        prioritet: str,
        mottakere: list[str] | None,
        tag: str | None,
        tittel: str | None,
    ) -> list[str]:
        oppsett = PUSH[prioritet]
        er_alarm = prioritet == PRIORITET_ALARM
        data: dict[str, Any] = {
            "title": tittel or oppsett["tittel"],
            "message": melding,
            "data": {
                "ttl": oppsett["ttl"],
                "priority": oppsett["priority"],
                "importance": oppsett["importance"],
                "notification_icon": oppsett["notification_icon"],
                "channel": oppsett["channel"],
                "tag": tag or f"smart_notification_{int(dt_util.now().timestamp())}",
                "push": {
                    "interruption-level": oppsett["interruption-level"],
                    "sound": (
                        {"name": "default", "critical": 1, "volume": 1.0}
                        if er_alarm
                        else "default"
                    ),
                },
            },
        }

        async def _send(mottaker: str) -> str | None:
            if not self.hass.services.has_service("notify", mottaker):
                _LOGGER.warning("Fant ikke notify.%s, hopper over", mottaker)
                return None
            try:
                await self.hass.services.async_call(
                    "notify", mottaker, data, blocking=True
                )
            except Exception as err:  # noqa: BLE001 - én telefon skal ikke stoppe resten
                _LOGGER.error("Push til %s feilet: %s", mottaker, err)
                return None
            return mottaker

        resultater = await asyncio.gather(
            *(_send(m) for m in self.aktive_mottakere(mottakere))
        )
        return [m for m in resultater if m]

    # --- Avspilling -----------------------------------------------------------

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
                resultat = await self._spill(jobb)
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

    def chime_data(self, melding: str, prioritet: str, plan: Plan) -> dict[str, Any]:
        """Data til chime_tts.say."""
        data: dict[str, Any] = {
            "message": melding,
            "tts_platform": self.oppsett.get(CONF_TTS_PLATFORM, STANDARD_TTS_PLATFORM),
            "chime_path": self._chime(prioritet),
            "volume_level": plan.volum_niva(),
            "tts_speed": TEMPO.get(prioritet, 100),
            "announce": True,
            "fade_audio": True,
            "join_players": False,
            "cache": prioritet != PRIORITET_ALARM,
        }
        for nokkel in (CONF_SPRAK, CONF_STEMME):
            if verdi := (self.oppsett.get(nokkel) or "").strip():
                data[nokkel] = verdi
        if tonehoyde := self.oppsett.get(CONF_TONEHOYDE):
            data["tts_pitch"] = int(tonehoyde) if float(tonehoyde).is_integer() else tonehoyde
        if prioritet == PRIORITET_ALARM:
            data["end_chime_path"] = self.oppsett.get(
                CONF_CHIME_ALARM_SLUTT, STANDARD_CHIME_ALARM_SLUTT
            )
            if gjenta := int(self.oppsett.get(CONF_ALARM_GJENTA, STANDARD_ALARM_GJENTA)):
                data["repeat"] = gjenta
                data["repeat_delay"] = int(
                    self.oppsett.get(CONF_ALARM_PAUSE, STANDARD_ALARM_PAUSE)
                )
        return data

    async def _spill(self, jobb: _Jobb) -> dict[str, Any]:
        """Regn ut planen akkurat nå og spill av."""
        self._sjekk_chime()
        plan = self.plan(jobb.prioritet, soner=jobb.soner, ekstra=jobb.ekstra)
        svar: dict[str, Any] = {
            "status": "spilt" if plan.maal else "ikke_spilt",
            "hoyttalere": plan.maal,
            "volum": {e: round(v) for e, v in plan.volumer.items()},
            "modus": plan.modus,
            "grunn": plan.grunn,
        }
        if not plan.maal:
            _LOGGER.debug("Spiller ikke '%s': %s", jobb.melding, plan.grunn)
            return svar

        _LOGGER.debug("Spiller '%s' på %s (%s)", jobb.melding, plan.maal, plan.modus)
        await self.hass.services.async_call(
            CHIME_TTS,
            "say",
            self.chime_data(jobb.melding, jobb.prioritet, plan),
            target={"entity_id": plan.maal},
            blocking=True,
        )
        if jobb.soner:
            self.siste_spilt = (jobb.melding, jobb.prioritet)
        return svar
