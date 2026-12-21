"""Hjernen i TTS-soner: kø, nattkø, push, alarmer som må kvitteres, og logg."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import logging
import re
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util, slugify

from .const import (
    CONF_JUL_AGENT,
    CONF_JUL_INSTRUKS,
    CONF_JUL_PRIORITETER,
    CONF_JUL_SEKUNDER,
    JUL_HUSK_S,
    STANDARD_JUL_INSTRUKS,
    STANDARD_JUL_PRIORITETER,
    STANDARD_JUL_SEKUNDER,
    CONF_EKSTRA_SPILL,
    CONF_TALE_MAKS,
    CONF_TALE_MAKS_ALARM,
    STANDARD_TALE_MAKS_ALARM,
    EKSTRA_ADVARSEL,
    EKSTRA_ALLE,
    EKSTRA_SOM_SONENE,
    ALARM_SPILL_ALLTID,
    CHIME_TTS,
    CONF_ALARM_GJENTA,
    CONF_ALARM_LISTE,
    CONF_INFO_VOLUM,
    CONF_ALARM_MODUS,
    CONF_ALARM_PAUSE,
    CONF_ALARM_SPILL,
    CONF_ADVARSEL_SPILL,
    CONF_BABY_AV_MIN,
    CONF_BABY_PA_MIN,
    CONF_BABY_SENSORER,
    CONF_BABYROM,
    CONF_SOVEROM,
    CONF_LEGGEMODUS,
    LEGG_FELLES,
    LEGG_DELVIS,
    CONF_CHIME_ADVARSEL,
    CONF_DAGTID_KILDE,
    CONF_CHIME_ALARM,
    CONF_CHIME_ALARM_SLUTT,
    CONF_CHIME_INFO,
    CONF_EKSTRA,
    CONF_EV_LAGRE,
    CONF_EV_MODUS,
    CONF_EV_MOTTAKERE,
    CONF_EV_PA,
    CONF_EV_PRIORITET,
    CONF_EV_SAMLE_PA,
    CONF_EV_SAMLE_TID,
    CONF_EV_UNNTAK,
    CONF_EV_UNNTAK_ENHETER,
    CONF_EV_UNNTAK_INTEGRASJONER,
    CONF_EV_UNNTAK_OMRADER,
    CONF_EV_UTEN_ENHET,
    CONF_EV_VENT,
    CONF_FELLES,
    CONF_GRUPPE_MEDLEMMER,
    CONF_GRUPPER,
    CONF_BORTE_PERSONER,
    CONF_GJESTER_ENTITET,
    CONF_HJEMKOMST,
    CONF_HJEMKOMST_VENT,
    CONF_HJEMKOMST_RESERVE,
    STANDARD_HJEMKOMST_RESERVE,
    STANDARD_HJEMKOMST_VENT,
    CONF_HJEMME_TEGN,
    CONF_GJESTEROM,
    CONF_KVITTER_GJENTA,
    CONF_KVITTER_MAKS,
    CONF_LOGG_DAGER,
    CONF_MOTTAKERE,
    CONF_SOVN_MODUS,
    CONF_SOVN_SENSOR,
    CONF_SOVN_SENSORER,
    CONF_SPRAK,
    CONF_STEMME,
    CONF_STILLE_MIN,
    CONF_TESTHOYTTALER,
    CONF_TESTHOYTTALERE,
    CONF_TONEHOYDE,
    CONF_TTS_PLATFORM,
    CONF_PAUSE_FOR,
    CONF_RESERVE_DIREKTE,
    CONF_RESERVE_SEKUNDER,
    CONF_RESERVE_SPRAK,
    CONF_RESERVE_STEMME,
    CONF_RESERVE_VED_FEIL,
    CONF_SENK_MUSIKK,
    CONF_TTS_RESERVE,
    STANDARD_PAUSE_FOR,
    STANDARD_RESERVE_SEKUNDER,
    TEMPO_NOKLER,
    DAGTID_BEGGE,
    DAGTID_SOVN,
    DAGTID_TID,
    DOMAIN,
    KNAPP_PREFIKS,
    PAUSE_MELLOM,
    SOVN_ALLE,
    SOVN_NOEN,
    STANDARD_ALARM_GJENTA,
    STANDARD_ALARM_PAUSE,
    STANDARD_BABY_AV_MIN,
    STANDARD_BABY_PA_MIN,
    STANDARD_CHIME_ADVARSEL,
    STANDARD_CHIME_ALARM,
    STANDARD_CHIME_ALARM_SLUTT,
    STANDARD_CHIME_INFO,
    STANDARD_KVITTER_GJENTA,
    STANDARD_KVITTER_MAKS,
    STANDARD_LOGG_DAGER,
    STANDARD_STILLE_MIN,
    STANDARD_TTS_PLATFORM,
    TEMPO,
)
from .alarmliste import KILDE_VARSLE, LISTE_PRIORITETER, AlarmListe
from .brann import Brannvakt
from .enhetsvakt import Enhetsvakt
from .lagring import AktiveAlarmer, NattKo, VarselLogg, na_iso, ny_id
from .statistikk import Avspillinger
from .logic import (
    ALARM_ALLE,
    ALARM_MODUSER,
    GRUNN_SOVER_GJESTEROM,
    NATT_NOKLER,
    PRIORITET_ADVARSEL,
    PRIORITET_ALARM,
    PRIORITET_INFO,
    PRIORITETER,
    ROLLE_GJEST,
    STANDARD_TALE_MAKS,
    Hoyttalere,
    Plan,
    del_med_grupper,
    Tilstand,
    i_tidsrom,
    lag_plan,
    les_natteregler,
    _kort,
    rens_tale,
    taletekst,
)
from .push import fjern_push, lag_actions, lag_push, normaliser_knapper, plattform

_LOGGER = logging.getLogger(__name__)
# Sekunder vi venter på at gruppen blir ferdig før volumet settes tilbake
GRUPPE_VENT = 30
# Sekunder vi venter på media_stop før vi gir opp (en høyttaler kan henge).
STOPP_GRENSE = 10

# Hvor lenge knapper i push virker etter at varselet ble sendt.
KNAPP_LEVETID = timedelta(days=7)


def mottaker_id(verdi: str) -> str:
    """`notify.mobile_app_x` og `mobile_app_x` er samme mottaker."""
    verdi = verdi.strip()
    return verdi.split(".", 1)[1] if verdi.startswith("notify.") else verdi


def mottaker_navn(mottaker: str) -> str:
    """`mobile_app_kjell_vegar_mobil` → `Kjell vegar mobil`."""
    navn = mottaker.removeprefix("mobile_app_").replace("_", " ").strip()
    return navn[:1].upper() + navn[1:] if navn else mottaker


AKTIVE_TILSTANDER = {"on", "home", "detected", "occupied", "true", "open", "playing"}
# Tekst som betyr søvn, f.eks. fokusnavnet fra iPhone («Søvn»/«Sleep»).
SOVN_ORD = ("søvn", "sover", "sleep", "sleeping", "asleep", "bedtime", "natt")
# Tekst som sier det motsatte, f.eks. «Not sleeping» eller «Ikke søvn».
IKKE_SOVN_ORD = ("ikke", "not", "awake", "våken", "no")


def _betyr_sovn(tekst: str) -> bool:
    """Tekst fra en sensor som betyr søvn: «Søvn», men ikke «Not sleeping»."""
    if not any(o in tekst for o in SOVN_ORD):
        return False
    ord_ = set(re.split(r"[\W_]+", tekst))
    return not ord_ & set(IKKE_SOVN_ORD)


def er_aktiv(tilstand: Any) -> bool:
    """Er en sensor «på»? Av/på-sensorer, eller tall over 0 (f.eks. Frigate-telling)."""
    if tilstand is None or tilstand.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return False
    if tilstand.state.lower() in AKTIVE_TILSTANDER:
        return True
    try:
        return float(tilstand.state) > 0
    except ValueError:
        return False


def les_info_volum(opt: dict[str, Any]) -> dict[str, float]:
    """Eget info-volum per høyttaler, 0–100. Ugyldige verdier hoppes over."""
    ut: dict[str, float] = {}
    for entity_id, verdi in dict(opt.get(CONF_INFO_VOLUM) or {}).items():
        try:
            ut[str(entity_id)] = max(0.0, min(100.0, float(verdi)))
        except (TypeError, ValueError):
            continue
    return ut


def les_testhoyttalere(opt: dict[str, Any]) -> list[str]:
    """Lista over testhøyttalere, også fra den gamle enkelt-innstillingen."""
    liste = list(opt.get(CONF_TESTHOYTTALERE) or [])
    if (gammel := opt.get(CONF_TESTHOYTTALER)) and gammel not in liste:
        liste.append(gammel)
    return liste


def _rund(verdi: float | None) -> float | None:
    return None if verdi is None else round(verdi, 2)


def _minutter(verdi: Any, standard: float) -> float:
    try:
        return max(0.0, float(verdi))
    except (TypeError, ValueError):
        return standard


@dataclass
class _Jobb:
    """Én melding som venter på å bli spilt."""

    melding: str
    prioritet: str
    soner: bool = True
    ekstra: bool = True
    alarm_modus: str | None = None
    alarm_id: str | None = None
    fremtid: asyncio.Future[dict[str, Any]] | None = None
    # Det som faktisk leses opp, når det er annet enn meldingen (julemodus).
    tale: str | None = None
    # Spill bare på disse høyttalerne (morgenkøen for gjesterommet).
    kun: list[str] | None = None
    opprettet: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class Stemme:
    """Hvilken TTS-motor, språk og stemme som lager talen."""

    motor: str
    sprak: str | None = None
    stemme: str | None = None


@dataclass
class _Maling:
    """Når hver høyttaler begynte å spille, regnet fra kallet til Chime TTS."""

    maal: list[str]
    t0: float
    startet: dict[str, float] = field(default_factory=dict)
    stopp: Callable[[], None] | None = None
    ferdig: Callable[[], None] | None = None
    lagret: bool = False

    @property
    def alle_startet(self) -> bool:
        return all(e in self.startet for e in self.maal)


# Julemodus: innstillinger som tømmer det som er husket, og agenter som ikke er
# språkmodeller (den innebygde styrer huset i stedet for å skrive tekst).
JUL_NOKLER = {CONF_JUL_AGENT, CONF_JUL_INSTRUKS}
JUL_FORBUDT = {"conversation.home_assistant"}
# Sekunder julemodus hviler etter at modellen feilet eller var for treg.
JUL_PAUSE_S = 120
_TENKING = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def rens_jul(svar: str) -> str:
    """Svaret fra modellen som tale: uten tenking, markdown og anførselstegn."""
    tekst = _TENKING.sub("", str(svar or ""))
    tekst = re.sub(r"[*_#`~>]+", " ", tekst)
    tekst = re.sub(r"^\s*(svar|varsel|ny tekst)\s*:\s*", "", tekst, flags=re.IGNORECASE)
    return rens_tale(tekst).strip(' "\'«»“”')


# Øvre grense for å lage talen når ingen reserve er valgt (bare for målingen).
MAKS_GENERERING = 60
# Grense for reserven og for nytt forsøk med hovedstemmen, så en alarm ikke
# blir hengende i minutter når begge stemmene sliter.
RESERVE_GRENSE = 30
# Hvor lenge vi venter på at høyttalere som ikke har startet, skal starte.
MALING_ETTERPA = 10
PROVE_VENT = 5
# Lengste tid én melding får bruke på høyttalerne. Henger avspillingen,
# går køen videre, så ingenting (og aller minst en alarm) blir stående og vente.
SPILL_MAKS = 180


class TtsSonerManager:
    """Holder oppsett og tilstand, sender push og spiller av i riktig rekkefølge."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        opt = {**entry.data, **entry.options}
        self.oppsett = opt
        self.hoyttalere = Hoyttalere(
            felles=list(opt.get(CONF_FELLES, [])),
            soverom=list(opt.get(CONF_SOVEROM, [])),
            babyrom=list(opt.get(CONF_BABYROM, [])),
            gjesterom=list(opt.get(CONF_GJESTEROM, [])),
            ekstra=list(opt.get(CONF_EKSTRA, [])),
            testhoyttalere=les_testhoyttalere(opt),
        )
        self.mottakere: list[str] = [mottaker_id(m) for m in opt.get(CONF_MOTTAKERE, [])]
        self.push_av: set[str] = set()

        sensorer = list(opt.get(CONF_SOVN_SENSORER, []))
        if (gammel := opt.get(CONF_SOVN_SENSOR)) and gammel not in sensorer:
            sensorer.append(gammel)
        self.sovn_sensorer: list[str] = sensorer
        self.sovn_modus: str = opt.get(CONF_SOVN_MODUS, SOVN_NOEN)
        self.leggemodus: str = opt.get(CONF_LEGGEMODUS, LEGG_FELLES)

        self.alarm_spill: str = opt.get(CONF_ALARM_SPILL, ALARM_SPILL_ALLTID)
        modus = opt.get(CONF_ALARM_MODUS, ALARM_ALLE)
        self.alarm_modus: str = modus if modus in ALARM_MODUSER else ALARM_ALLE
        self.alarm_liste: list[str] = list(opt.get(CONF_ALARM_LISTE, []))

        self.baby_sensorer: list[str] = list(opt.get(CONF_BABY_SENSORER, []))
        self.baby_pa_min = _minutter(opt.get(CONF_BABY_PA_MIN), STANDARD_BABY_PA_MIN)
        self.baby_av_min = _minutter(opt.get(CONF_BABY_AV_MIN), STANDARD_BABY_AV_MIN)
        self.gjester_entitet: str | None = opt.get(CONF_GJESTER_ENTITET) or None
        self.borte_personer: list[str] = list(opt.get(CONF_BORTE_PERSONER, []))
        self.hjemme_tegn: list[str] = list(opt.get(CONF_HJEMME_TEGN, []))
        self.hjemkomst_sensorer: list[str] = list(opt.get(CONF_HJEMKOMST, []))
        self._borte_sist = False
        self._hjemkomst_timer: Callable[[], None] | None = None
        # Trykket på Baby sover for hånd: sensorene får ikke endre den før dette
        self.baby_last_til: datetime | None = None
        kilde = opt.get(CONF_DAGTID_KILDE, DAGTID_TID)
        self.dagtid_kilde: str = kilde if kilde in (DAGTID_TID, DAGTID_SOVN, DAGTID_BEGGE) else DAGTID_TID
        self.baby_venter: dict[str, Any] | None = None  # {"til": bool, "tid": iso}
        self._baby_maal: bool | None = None
        self._baby_timer: Callable[[], None] | None = None

        self.tilstand = Tilstand()
        self.tilstand.info_volum = les_info_volum(opt)
        self.nattko = NattKo(hass, entry.entry_id)
        # Meldinger gjesterommet gikk glipp av mens noen sov der.
        self.gjesteko = NattKo(hass, entry.entry_id, "gjesterom_ko")
        self.logg = VarselLogg(
            hass, entry.entry_id, int(opt.get(CONF_LOGG_DAGER, STANDARD_LOGG_DAGER))
        )
        self.alarmer = AktiveAlarmer(hass, entry.entry_id)
        self.alarmliste = AlarmListe(
            hass, entry.entry_id, int(opt.get(CONF_LOGG_DAGER, STANDARD_LOGG_DAGER))
        )
        self.statistikk = Avspillinger(
            hass, entry.entry_id, int(opt.get(CONF_LOGG_DAGER, STANDARD_LOGG_DAGER))
        )
        self.spiller_na: str | None = None
        self.siste_spilt: tuple[str, str] | None = None
        self._spiller_jobb: _Jobb | None = None
        self._spiller_maal: list[str] = []
        self._sov_sist = False
        self._lyttere: list[Callable[[], None]] = []
        self._samler = 0
        self._endret_under_samling = False
        self._ko: deque[_Jobb] = deque()
        self._signal = asyncio.Event()
        self._malinger: set[Callable[[], None]] = set()
        # Julemodus: original -> (omskrevet, når), så samme melding leses likt.
        self._jul_husk: dict[str, tuple[str, float]] = {}
        # Feilet modellen nylig, hoppes julemodus over til da (monotonic), så ikke
        # hver melding venter på en modell som er nede.
        self._jul_pause_til = 0.0
        self.enhetsvakt = Enhetsvakt(hass, self)
        self.brannvakt = Brannvakt(hass, self)

    # --- Oppstart og stopp ---------------------------------------------------

    async def async_start(self) -> None:
        """Last lagrede data, start køarbeideren og følg med på søvn, klokke og knapper."""
        await self.nattko.async_last()
        await self.gjesteko.async_last()
        await self.logg.async_last()
        await self.alarmer.async_last()
        await self.alarmliste.async_start(self.entry)
        self.entry.async_on_unload(self.alarmliste.lytt(self.oppdatert))
        await self.statistikk.async_last()
        self.logg.rydd()
        self._sov_sist = self.hele_huset_sover()
        self.entry.async_create_background_task(
            self.hass, self._arbeider(), f"{DOMAIN}_ko"
        )
        self.entry.async_on_unload(self._avbryt_ventende)
        self.entry.async_on_unload(self._stopp_malinger)
        self.entry.async_on_unload(
            async_track_time_change(self.hass, self._hvert_minutt, second=0)
        )
        if self.sovn_sensorer:
            self.entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, self.sovn_sensorer, self._sovn_endret
                )
            )
        self.entry.async_on_unload(
            self.hass.bus.async_listen(
                "mobile_app_notification_action", self._knapp_trykket
            )
        )
        if self.baby_sensorer:
            self.entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, self.baby_sensorer, self._baby_sensor_endret
                )
            )
            self.entry.async_on_unload(self._avbryt_baby_timer)
        if self.gjester_entitet:
            self.entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, [self.gjester_entitet], self._gjester_endret
                )
            )
        hjemme = [*self.borte_personer, *self.hjemme_tegn]
        if self.borte_personer:
            self.entry.async_on_unload(
                async_track_state_change_event(self.hass, hjemme, self._hjemme_endret)
            )
        if self.borte_personer and self.hjemkomst_sensorer:
            self.entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, self.hjemkomst_sensorer, self._hjemkomst
                )
            )
            self.entry.async_on_unload(self._avbryt_hjemkomst)
        self._les_automatikk()
        self._borte_sist = self.alle_borte()
        self.entry.async_on_unload(async_at_started(self.hass, self._ved_oppstart))
        await self.enhetsvakt.async_start()
        await self.brannvakt.async_start()

    # --- Automatikk: Baby sover og Gjester ------------------------------------

    def baby_detektert(self) -> bool:
        return any(er_aktiv(self.hass.states.get(e)) for e in self.baby_sensorer)

    @callback
    def _les_automatikk(self) -> None:
        """Sett Baby sover og Gjester rett fra sensorene (ved oppstart)."""
        if self.baby_sensorer:
            self._baby_maal = self.baby_detektert()
            if self.baby_last():
                self.tilstand.baby_sover = True  # trykket på for hånd: gjelder fortsatt
            else:
                self.tilstand.baby_sover = self._baby_maal
        if self.gjester_entitet:
            self.tilstand.gjester = er_aktiv(self.hass.states.get(self.gjester_entitet))

    @callback
    def _avbryt_baby_timer(self) -> None:
        if self._baby_timer:
            self._baby_timer()
            self._baby_timer = None
        self.baby_venter = None

    @callback
    def _baby_sensor_endret(self, event: Event) -> None:
        ny = event.data.get("new_state")
        if ny is None or ny.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return  # En sensor som mister kontakt, endrer ingenting.
        maal = self.baby_detektert()
        if maal == self._baby_maal:
            return
        self._baby_maal = maal
        self._avbryt_baby_timer()
        if self.baby_last():
            # Trykket på for hånd: sensoren får ikke slå den av før låsen går ut
            self.oppdatert()
            return
        if maal == self.tilstand.baby_sover:
            self.oppdatert()
            return
        minutter = self.baby_pa_min if maal else self.baby_av_min
        if minutter <= 0:
            self._sett_baby(maal)
            return
        self.baby_venter = {
            "til": maal,
            "tid": (dt_util.now() + timedelta(minutes=minutter)).isoformat(timespec="seconds"),
        }

        @callback
        def _ferdig(_na: datetime) -> None:
            self._baby_timer = None
            self.baby_venter = None
            self._sett_baby(maal)

        self._baby_timer = async_call_later(self.hass, minutter * 60, _ferdig)
        self.oppdatert()

    @callback
    def _sett_baby(self, verdi: bool) -> None:
        self.tilstand.baby_sover = verdi
        _LOGGER.debug("Baby sover: %s (fra sensor)", verdi)
        self.oppdatert()

    @callback
    def manuell_baby(self, verdi: bool) -> None:
        """Noen trykket på bryteren.

        På: låst på til neste babytid starter (sensorene får ikke slå den av).
        Av: av nå, og sensorene styrer igjen fra neste endring."""
        self._avbryt_baby_timer()
        self.baby_last_til = self._neste_babytid() if (verdi and self.baby_sensorer) else None
        self.tilstand.baby_sover = verdi
        self.oppdatert()

    def baby_last(self, na: datetime | None = None) -> bool:
        """Er Baby sover låst på for hånd nå?"""
        if self.baby_last_til is None:
            return False
        return (na or dt_util.now()) < self.baby_last_til

    def _neste_babytid(self) -> datetime:
        """Neste gang babytiden starter (standard 07:00), minst en time fram."""
        na = dt_util.now()
        fra = self.tilstand.baby_fra
        neste = na.replace(hour=fra.hour, minute=fra.minute, second=0, microsecond=0)
        if neste <= na + timedelta(hours=1):
            neste += timedelta(days=1)
        return neste

    @callback
    def gjenopprett_baby_las(self, til: datetime) -> None:
        """Etter omstart: låsen fra før gjelder fortsatt."""
        if not self.baby_sensorer or dt_util.now() >= til:
            return
        self.baby_last_til = til
        self.tilstand.baby_sover = True
        self.oppdatert()

    @callback
    def _sjekk_baby_las(self, na: datetime) -> None:
        if self.baby_last_til is None or self.baby_last(na):
            return
        self.baby_last_til = None
        _LOGGER.debug("Baby sover: låsen gikk ut, sensorene styrer igjen")
        maal = self.baby_detektert()
        self._baby_maal = maal
        if maal != self.tilstand.baby_sover:
            self._sett_baby(maal)
        else:
            self.oppdatert()

    # --- Bortemodus: alle er ute ---------------------------------------------

    def hjemme_tegn_pa(self) -> list[str]:
        """Gjester, barnevakt og lignende som er på nå."""
        return [e for e in self.hjemme_tegn if er_aktiv(self.hass.states.get(e))]

    def alle_borte(self) -> bool:
        """Alle valgte personer er ute, og ingen gjester eller barnevakt er hjemme.
        Ukjent posisjon teller som hjemme."""
        if not self.borte_personer:
            return False
        if self.tilstand.gjester or self.hjemme_tegn_pa():
            return False
        for person in self.borte_personer:
            tilstand = self.hass.states.get(person)
            if tilstand is None or tilstand.state in (
                STATE_UNAVAILABLE, STATE_UNKNOWN, "home"
            ):
                return False
        return True

    @callback
    def _hjemme_endret(self, event: Event | None = None) -> None:
        borte = self.alle_borte()
        var_borte = self._borte_sist
        self._borte_sist = borte
        if var_borte and not borte:
            person = event is not None and event.data.get("entity_id") in self.borte_personer
            if person and self.hjemkomst_sensorer:
                # Telefonen melder hjemme før dere er inne (ofte i oppkjørselen):
                # vent på døren, men ikke for alltid.
                _LOGGER.debug("Noen er hjemme: bortekøen venter på døren")
                reserve = _minutter(
                    self.oppsett.get(CONF_HJEMKOMST_RESERVE), STANDARD_HJEMKOMST_RESERVE
                )
                self._planlegg_hjemkomst(reserve, bare_hvis_ingen=True)
            else:
                _LOGGER.debug("Noen er hjemme: spiller bortekøen")
                self._spill_ko_hjemme()
        self.oppdatert()

    @callback
    def _hjemkomst(self, event: Event) -> None:
        """Inngangsdøren åpnes: spill det som venter når dere er inne,
        selv om telefonen ikke er hjemme ennå."""
        ny = event.data.get("new_state")
        gammel = event.data.get("old_state")
        if ny is None or not er_aktiv(ny) or (gammel is not None and er_aktiv(gammel)):
            return
        if not self.nattko.elementer:
            return
        vent = _minutter(self.oppsett.get(CONF_HJEMKOMST_VENT), STANDARD_HJEMKOMST_VENT)
        self._planlegg_hjemkomst(vent)

    @callback
    def _planlegg_hjemkomst(self, minutter: float, bare_hvis_ingen: bool = False) -> None:
        """Spill bortekøen om litt. Døren erstatter ventetiden fra telefonen."""
        if bare_hvis_ingen and self._hjemkomst_timer:
            return
        self._avbryt_hjemkomst()
        if minutter <= 0:
            self._spill_ko_hjemme()
            return

        @callback
        def _spill(_na: datetime) -> None:
            self._hjemkomst_timer = None
            self._spill_ko_hjemme()

        self._hjemkomst_timer = async_call_later(self.hass, minutter * 60, _spill)

    @callback
    def _avbryt_hjemkomst(self) -> None:
        if self._hjemkomst_timer:
            self._hjemkomst_timer()
            self._hjemkomst_timer = None

    @callback
    def _spill_ko_hjemme(self) -> None:
        # Sover noen, venter køen til morgenen som vanlig.
        if self.nattko.elementer and not self.hele_huset_sover():
            self.spill_nattko()

    @callback
    def _gjester_endret(self, event: Event) -> None:
        ny = event.data.get("new_state")
        if ny is None or ny.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return
        self.tilstand.gjester = er_aktiv(ny)
        self._hjemme_endret()

    async def async_sett_gjester(self, verdi: bool) -> None:
        """Gjester-bryteren: styrer den valgte entiteten hvis det er valgt en."""
        if not self.gjester_entitet:
            self.tilstand.gjester = verdi
            self._hjemme_endret()
            return
        domene = self.gjester_entitet.split(".", 1)[0]
        if domene not in ("input_boolean", "switch"):
            raise HomeAssistantError(
                f"Overnattingsgjester følger {self.gjester_entitet}, som ikke kan slås av og på herfra"
            )
        await self.hass.services.async_call(
            domene, "turn_on" if verdi else "turn_off",
            target={"entity_id": self.gjester_entitet}, blocking=True,
        )

    @callback
    def _fjern_fra_ko(self, alarm_ider: list[str]) -> None:
        """Fjern alarmens jobber fra køen. Den som venter på en av dem, får beskjed."""
        beholdt: deque[_Jobb] = deque()
        for jobb in self._ko:
            if jobb.alarm_id in alarm_ider:
                if jobb.fremtid and not jobb.fremtid.done():
                    jobb.fremtid.cancel()
            else:
                beholdt.append(jobb)
        self._ko = beholdt

    def _avbryt_ventende(self) -> None:
        for jobb in self._ko:
            if jobb.fremtid and not jobb.fremtid.done():
                jobb.fremtid.cancel()
        self._ko.clear()

    @callback
    def _ved_oppstart(self, _hass: HomeAssistant) -> None:
        self._les_automatikk()
        self._borte_sist = self.alle_borte()
        self._sov_sist = self.hele_huset_sover()
        # Ble Home Assistant startet på nytt etter at alle sto opp?
        if self.nattko.elementer and not self._sov_sist:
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
        """Si fra til alle entiteter at noe er endret.

        Mens et varsel sendes (`_samlet`), samles endringene, så hver entitet
        skrives én gang i stedet for mange."""
        if self._samler:
            self._endret_under_samling = True
            return
        for tilbakekall in list(self._lyttere):
            tilbakekall()

    @contextmanager
    def _samlet(self) -> Iterator[None]:
        self._samler += 1
        try:
            yield
        finally:
            self._samler -= 1
            if not self._samler and self._endret_under_samling:
                self._endret_under_samling = False
                self.oppdatert()

    # --- Regler ---------------------------------------------------------------

    def alle_entiteter(self) -> list[str]:
        """Alle høyttalere integrasjonen følger med på."""
        ut = [e for e, _ in self.hoyttalere.alle()]
        for ekstra in [*self.hoyttalere.testhoyttalere, *self.alarm_liste]:
            if ekstra and ekstra not in ut:
                ut.append(ekstra)
        return ut

    def tilgjengelig(self, entity_id: str) -> bool:
        tilstand = self.hass.states.get(entity_id)
        return tilstand is not None and tilstand.state not in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        )

    def sovende(self) -> list[str]:
        """Søvnsensorene som sier «sover» nå: på, eller tekst som «Søvn»."""
        ut = []
        for e in self.sovn_sensorer:
            t = self.hass.states.get(e)
            if t is None or t.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                continue
            tekst = t.state.strip().lower()
            if tekst == STATE_ON or (
                e.startswith("sensor.") and _betyr_sovn(tekst)
            ):
                ut.append(e)
        return ut

    def er_dagtid(self) -> bool:
        """Dagtid etter oppsettet: klokkeslett, søvnsensorer eller begge."""
        etter_klokka = i_tidsrom(
            dt_util.now().time(), self.tilstand.dag_fra, self.tilstand.dag_til
        )
        if self.dagtid_kilde == DAGTID_SOVN and self.sovn_sensorer:
            return not self.sover()
        if self.dagtid_kilde == DAGTID_BEGGE and self.sovn_sensorer:
            return etter_klokka and not self.sover()
        return etter_klokka

    def sover(self) -> bool:
        """«Noen sover» eller «alle sover», etter oppsettet."""
        if not self.sovn_sensorer:
            return False
        pa = len(self.sovende())
        if self.sovn_modus == SOVN_ALLE:
            return pa == len(self.sovn_sensorer)
        return pa > 0

    def hele_huset_sover(self) -> bool:
        """Skal alle rom vente i nattkøen? Ved delvis leggetid først når alle sover."""
        if self.leggemodus == LEGG_DELVIS:
            return bool(self.sovn_sensorer) and len(self.sovende()) == len(self.sovn_sensorer)
        return self.sover()

    def vennlig_navn(self, entity_id: str) -> str:
        """Navnet brukeren ser. Faller tilbake på registeret ved oppstart."""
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

    # Innstillinger som kan endres uten at integrasjonen lastes på nytt.
    # Lyd og stemme leses ved hver avspilling, så de trenger heller ingen omlasting.
    DIREKTE = {
        CONF_TESTHOYTTALER, CONF_TESTHOYTTALERE, CONF_ALARM_LISTE, CONF_INFO_VOLUM,
        CONF_ADVARSEL_SPILL, CONF_EKSTRA_SPILL, CONF_TALE_MAKS, CONF_TALE_MAKS_ALARM, CONF_HJEMKOMST_VENT, CONF_HJEMKOMST_RESERVE, CONF_TTS_PLATFORM, CONF_SPRAK, CONF_STEMME, CONF_TONEHOYDE,
        CONF_TTS_RESERVE, CONF_RESERVE_SPRAK, CONF_RESERVE_STEMME,
        CONF_RESERVE_VED_FEIL, CONF_RESERVE_SEKUNDER, CONF_RESERVE_DIREKTE,
        *TEMPO_NOKLER.values(), CONF_PAUSE_FOR, CONF_SENK_MUSIKK,
        CONF_CHIME_INFO, CONF_CHIME_ADVARSEL, CONF_CHIME_ALARM, CONF_CHIME_ALARM_SLUTT,
        # Ikke CONF_MOTTAKERE: push-bryterne lages og ryddes bare ved oppstart.
        CONF_LOGG_DAGER,
        *CONF_GRUPPER, *CONF_GRUPPE_MEDLEMMER,
        CONF_EV_PA, CONF_EV_MOTTAKERE, CONF_EV_SAMLE_PA, CONF_EV_SAMLE_TID, CONF_EV_UNNTAK,
        CONF_EV_UNNTAK_ENHETER, CONF_EV_UNNTAK_OMRADER, CONF_EV_UNNTAK_INTEGRASJONER,
        CONF_EV_UTEN_ENHET, CONF_EV_LAGRE, *NATT_NOKLER,
        *CONF_EV_MODUS.values(), *CONF_EV_PRIORITET.values(), *CONF_EV_VENT.values(),
        CONF_JUL_AGENT, CONF_JUL_INSTRUKS, CONF_JUL_PRIORITETER, CONF_JUL_SEKUNDER,
    }

    @callback
    def oppdater_direkte(self, nye: dict[str, Any]) -> bool:
        """Bruk nye innstillinger med en gang hvis bare innstillinger i DIREKTE er endret.

        Er ingenting endret, trengs heller ingen omlasting."""
        gamle = self.oppsett
        nye = {**self.entry.data, **nye}
        endret = {k for k in set(gamle) | set(nye) if gamle.get(k) != nye.get(k)}
        if not endret:
            return True
        if not endret <= self.DIREKTE:
            return False
        if endret & JUL_NOKLER:
            # Ny instruks eller modell: ikke gjenbruk det den gamle skrev.
            self._jul_husk.clear()
            self._jul_pause_til = 0.0
        self.oppsett = nye
        self.hoyttalere.testhoyttalere = les_testhoyttalere(nye)
        self.alarm_liste = list(nye.get(CONF_ALARM_LISTE) or [])
        self.tilstand.info_volum = les_info_volum(nye)
        dager = int(nye.get(CONF_LOGG_DAGER, STANDARD_LOGG_DAGER))
        self.logg.dager = self.alarmliste.dager = self.statistikk.dager = dager
        self.enhetsvakt.les_oppsett(nye)
        self.oppdatert()
        return True

    def borte(self) -> list[str]:
        """Høyttalere i oppsettet som ikke finnes i Home Assistant lenger."""
        return [e for e in self.alle_entiteter() if self.hass.states.get(e) is None]

    def plan(
        self,
        prioritet: str = PRIORITET_INFO,
        soner: bool = True,
        ekstra: bool = True,
        alarm_modus: str | None = None,
    ) -> Plan:
        plan = self._plan(prioritet, soner, ekstra, alarm_modus)
        for d in plan.detaljer:
            if not d.spiller and self.hass.states.get(d.entity_id) is None:
                d.grunn = "finnes ikke lenger"
        return plan

    def _plan(
        self,
        prioritet: str,
        soner: bool,
        ekstra: bool,
        alarm_modus: str | None,
    ) -> Plan:
        tilstand = replace(
            self.tilstand,
            sover_na=bool(self.sovende()),
            natteregler=les_natteregler(self.oppsett),
        )
        return lag_plan(
            self.hoyttalere,
            tilstand,
            dt_util.now().time(),
            prioritet,
            self.tilgjengelig,
            soner=soner,
            ekstra=ekstra,
            alarm_modus=alarm_modus or self.alarm_modus,
            alarm_liste=self.alarm_liste,
            dagtid=self.er_dagtid(),
        )

    @property
    def antall_i_ko(self) -> int:
        return len(self._ko)

    # --- Søvn og nattkø ------------------------------------------------------

    @callback
    def _sovn_endret(self, event: Event) -> None:
        ny = event.data.get("new_state")
        if ny is None or ny.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            # En klokke som mister kontakt betyr ikke at noen har stått opp.
            self.oppdatert()
            return
        sover = self.hele_huset_sover()
        var_sovende = self._sov_sist
        self._sov_sist = sover
        if var_sovende and not sover and self.nattko.elementer:
            self.spill_nattko()
        self._sjekk_gjesteko()
        self.oppdatert()

    @callback
    def spill_nattko(self) -> None:
        """Flytt nattkøen til avspillingskøen, i rekkefølge.
        Ekstra-høyttalerne fikk meldingene da de kom, så de hoppes over nå."""
        for element in self.nattko.ta_alle():
            self._legg_i_ko(_Jobb(element["melding"], element["prioritet"], ekstra=False))
        self.oppdatert()

    def gjesterom_natt(self) -> bool:
        """Sover noen på gjesterommet, og er det natt der (som på soverommet)?"""
        return self.tilstand.sover_gjesterom and (
            not self.er_dagtid() or bool(self.sovende())
        )

    @callback
    def _sjekk_gjesteko(self, tving: bool = False) -> None:
        """Spill det gjesterommet gikk glipp av, når det ikke er natt der lenger."""
        if not self.gjesteko.elementer or (self.gjesterom_natt() and not tving):
            return
        maal = [e for e, rolle in self.hoyttalere.soner() if rolle == ROLLE_GJEST]
        for element in self.gjesteko.ta_alle():
            if maal:
                self._legg_i_ko(_Jobb(
                    element["melding"], element["prioritet"], ekstra=False, kun=maal,
                ))
        self.oppdatert()

    @callback
    def _hvert_minutt(self, na: datetime) -> None:
        senest = self.tilstand.nattko_senest
        self._sjekk_baby_las(na)
        senest_na = (na.hour, na.minute) == (senest.hour, senest.minute)
        if self.nattko.elementer and senest_na:
            _LOGGER.debug("Nattkø: senest-tid nådd, spiller av")
            self.spill_nattko()
        self._sjekk_gjesteko(tving=senest_na)
        if na.minute == 0:
            self.logg.rydd()
        self._sjekk_alarmer(na)

    # --- Inngangen: si og varsle ---------------------------------------------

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
        alarm_modus: str | None = None,
        alarm_id: str | None = None,
        pushet: bool = False,
        ekstra: bool | None = None,
    ) -> dict[str, Any]:
        """Spill av på høyttalerne. Sover noen, venter sonene i nattkøen,
        mens ekstra-høyttalerne får meldingen med en gang. Er alle ute, venter
        sonene til noen kommer hjem, og meldingen sendes på push (om den ikke
        alt er sendt)."""
        melding = rens_tale(melding)
        if not melding:
            raise ServiceValidationError("Meldingen er tom")
        self._sjekk_chime()
        if ekstra is None:
            ekstra = self.skal_spille_ekstra(prioritet, soner)
        ekstra = ekstra and bool(self.hoyttalere.ekstra)

        if soner and self._sonene_venter(prioritet, ignorer_sovn):
            # Sover alle, venter sonene til morgenen. Er alle ute, venter de til
            # noen kommer hjem, og meldingen sendes på push (om den ikke alt er sendt).
            self.nattko.legg_til(melding, prioritet)
            sover = self.hele_huset_sover()
            svar: dict[str, Any] = {
                "status": "nattko" if sover else "borte",
                "i_nattko": len(self.nattko.elementer),
            }
            if not sover and not pushet:
                varsel_id = ny_id()
                svar["push"] = await self._async_push(
                    self.aktive_mottakere(None),
                    {
                        "prioritet": prioritet, "melding": melding, "tittel": None,
                        "undertittel": None, "tag": f"tts_soner_{varsel_id}",
                        "bilde": None, "url": None, "knapper": [],
                        "varsel_id": varsel_id, "alarm_id": None,
                    },
                )
            if ekstra:
                self._legg_i_ko(_Jobb(melding, prioritet, soner=False, ekstra=True))
            self.oppdatert()
            return svar

        jobb = _Jobb(
            melding,
            prioritet,
            soner=soner,
            ekstra=ekstra,
            alarm_modus=alarm_modus,
            alarm_id=alarm_id,
            fremtid=self.hass.loop.create_future() if vent else None,
        )
        self._legg_i_ko(jobb)
        if jobb.fremtid is not None:
            return await jobb.fremtid
        # En alarm legges først i køen, så posisjonen er ikke alltid sist.
        foran = next(i for i, j in enumerate(self._ko) if j is jobb)
        return {"status": "i_ko", "foran_i_ko": foran}

    def _sonene_venter(self, prioritet: str, ignorer_sovn: bool) -> bool:
        """Skal sonene vente (nattkø) fordi alle sover eller alle er ute?
        Alarm, ignorer_sovn og testmodus spilles alltid med en gang."""
        if prioritet == PRIORITET_ALARM or ignorer_sovn or self.tilstand.testmodus:
            return False
        return self.hele_huset_sover() or self.alle_borte()

    def skal_spille_ekstra(self, prioritet: str, soner: bool) -> bool:
        """Ekstra-høyttalerne: alt, bare det sonene også får, eller advarsel og alarm.
        Alarm går alltid ut. Leses ved hvert varsel, så valget gjelder uten omlasting."""
        if prioritet == PRIORITET_ALARM:
            return True
        valg = self.oppsett.get(CONF_EKSTRA_SPILL, EKSTRA_ALLE)
        if valg == EKSTRA_SOM_SONENE:
            return soner
        if valg == EKSTRA_ADVARSEL:
            return prioritet == PRIORITET_ADVARSEL
        return True

    def _tale_maks(self, prioritet: str) -> int:
        """Lengste tekst som leses opp (0 = ingen grense). Alarm har egen, kortere grense:
        den leses flere ganger på mange høyttalere, og må bli ferdig før Chime TTS gir opp."""
        maks = int(_minutter(self.oppsett.get(CONF_TALE_MAKS), STANDARD_TALE_MAKS))
        if prioritet != PRIORITET_ALARM:
            return maks
        alarm = int(_minutter(self.oppsett.get(CONF_TALE_MAKS_ALARM), STANDARD_TALE_MAKS_ALARM))
        if alarm <= 0:
            return maks
        return min(maks, alarm) if maks > 0 else alarm

    def _skal_spille_soner(self, prioritet: str, varsle_tts: bool) -> bool:
        if prioritet == PRIORITET_ALARM:
            return varsle_tts or self.alarm_spill == ALARM_SPILL_ALLTID
        if prioritet == PRIORITET_ADVARSEL:
            # Leses ved hvert varsel, så valget gjelder uten omlasting.
            return varsle_tts or (
                self.oppsett.get(CONF_ADVARSEL_SPILL, ALARM_SPILL_ALLTID)
                == ALARM_SPILL_ALLTID
            )
        return varsle_tts

    async def async_varsle(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Send et varsel (se `_async_varsle`). Entitetene oppdateres én gang til slutt."""
        with self._samlet():
            return await self._async_varsle(*args, **kwargs)

    async def _async_varsle(
        self,
        melding: str,
        prioritet: str = PRIORITET_INFO,
        varsle_tts: bool = False,
        tts_melding: str | None = None,
        tale: bool = True,
        push: bool = True,
        mottakere: list[str] | None = None,
        lagre: bool = True,
        tag: str | None = None,
        tittel: str | None = None,
        ignorer_sovn: bool = False,
        undertittel: str | None = None,
        bilde: str | None = None,
        url: str | None = None,
        knapper: list[Any] | None = None,
        kvittering: bool = False,
        alarm_id: str | None = None,
        gjenta_hvert: float | None = None,
        maks_varighet: float | None = None,
        alarm_hoyttalere: str | None = None,
        alarmliste: bool = True,
        entitet: str | None = None,
        normal_tilstand: str | None = None,
        kilde: str = KILDE_VARSLE,
        folges: bool = False,
        tving_push: bool = False,
    ) -> dict[str, Any]:
        """Alt i ett: push, høyttalere, logg, alarmlista og eventuelt alarm som må kvitteres.

        Advarsler og alarmer havner i alarmlista. `entitet` sier når feilen er borte
        (når den får `normal_tilstand`, standard «off»). `folges` betyr at kilden selv
        sier fra med `async_normal`. `tving_push` sender også til telefoner der push
        er slått av med bryteren (brann).
        """
        melding = (melding or "").strip()
        if not melding:
            raise ServiceValidationError("Meldingen er tom")
        if prioritet not in PRIORITETER:
            prioritet = PRIORITET_INFO
        if alarm_hoyttalere and alarm_hoyttalere not in ALARM_MODUSER:
            raise ServiceValidationError(
                f"alarm_hoyttalere må være en av {', '.join(ALARM_MODUSER)}"
            )
        tale_ut = taletekst(
            melding, tittel, tts_melding, self._tale_maks(prioritet)
        ) or rens_tale(melding)
        varsel_id = ny_id()
        kvitter_id = slugify(alarm_id) if (kvittering and alarm_id) else (
            varsel_id if kvittering else None
        )
        tag = (tag or "").strip() or (
            f"tts_soner_alarm_{kvitter_id}" if kvitter_id else f"tts_soner_{varsel_id}"
        )
        knapp_liste = normaliser_knapper(knapper)
        # tale: av = bare push og logg, ingen høyttaler (heller ikke ekstra).
        soner = tale and self._skal_spille_soner(prioritet, varsle_tts)
        ekstra = tale and self.skal_spille_ekstra(prioritet, soner)
        if not tale_ut and (soner or ekstra):
            # Bare emoji eller tegn som ikke kan leses opp: send push, men hopp
            # over høyttalerne (også ved gjentakelser), ellers feiler varselet
            # etter at push alt er sendt.
            _LOGGER.debug("Ingenting å lese opp i '%s', bare push", melding)
            soner = ekstra = False
        valgte = self.aktive_mottakere(mottakere, tving=tving_push) if push else []
        svar: dict[str, Any] = {"varsel_id": varsel_id, "tag": tag}

        # En alarm med samme id som allerede er aktiv, erstattes.
        # Den gamle teksten som venter i køen, skal ikke spilles.
        if kvitter_id and kvitter_id in self.alarmer.alarmer:
            self.alarmer.fjern(kvitter_id)
            self._fjern_fra_ko([kvitter_id])

        # Push først, så telefonene får det med en gang.
        push_felt = {
            "prioritet": prioritet, "melding": melding, "tittel": tittel,
            "undertittel": undertittel, "tag": tag, "bilde": bilde, "url": url,
            "knapper": knapp_liste, "varsel_id": varsel_id, "alarm_id": kvitter_id,
        }
        svar["push"] = await self._async_push(valgte, push_felt)
        if knapp_liste:
            self._husk_knapper(varsel_id, knapp_liste)

        # Høyttalere: sonene etter reglene, ekstra-høyttalerne alltid.
        hoyttaler_svar: dict[str, Any] = {"status": "ikke_bedt_om"}
        if self.hass.services.has_service(CHIME_TTS, "say"):
            if soner or (ekstra and self.hoyttalere.ekstra):
                hoyttaler_svar = await self.async_say(
                    tale_ut, prioritet, ignorer_sovn=ignorer_sovn, soner=soner,
                    alarm_modus=alarm_hoyttalere, alarm_id=kvitter_id,
                    # Push er alt avgjort her (også push: false), så bortemodus skal
                    # ikke sende en ekstra til alle mottakerne.
                    pushet=True, ekstra=ekstra,
                )
        elif soner:
            _LOGGER.warning("Chime TTS mangler, kan ikke spille '%s'", tale_ut)
            hoyttaler_svar = {"status": "chime_tts_mangler"}
        svar["hoyttalere"] = hoyttaler_svar

        if kvitter_id:
            na = dt_util.now()
            gjenta = _minutter(
                gjenta_hvert,
                _minutter(self.oppsett.get(CONF_KVITTER_GJENTA), STANDARD_KVITTER_GJENTA),
            )
            maks = _minutter(
                maks_varighet,
                _minutter(self.oppsett.get(CONF_KVITTER_MAKS), STANDARD_KVITTER_MAKS),
            )
            self.alarmer.sett(
                kvitter_id,
                {
                    "id": kvitter_id,
                    "varsel_id": varsel_id,
                    "start": na.isoformat(timespec="seconds"),
                    "neste": (na + timedelta(minutes=gjenta)).isoformat(timespec="seconds")
                    if gjenta else None,
                    "slutt": (na + timedelta(minutes=maks)).isoformat(timespec="seconds")
                    if maks else None,
                    "gjenta_min": gjenta,
                    "stille_til": None,
                    "tale": tale_ut,
                    "soner": soner,
                    "ekstra": ekstra,
                    "alarm_modus": alarm_hoyttalere,
                    "ignorer_sovn": ignorer_sovn,
                    "mottakere": valgte,
                    "push": push_felt,
                },
            )
            svar["alarm_id"] = kvitter_id

        if alarmliste and prioritet in LISTE_PRIORITETER:
            liste_id = kvitter_id or (slugify(alarm_id) if alarm_id else None) or varsel_id
            self.alarmliste.meld(
                liste_id,
                prioritet=prioritet,
                melding=melding,
                tittel=tittel,
                kilde=kilde,
                varsel_id=varsel_id,
                alarm_id=kvitter_id,
                folges=folges,
                entitet=(entitet or "").strip() or None,
                normal_tilstand=normal_tilstand,
                url=url,
            )
            svar["alarmliste_id"] = liste_id

        self.logg.merk_sendt()
        if lagre:
            self.logg.legg_til(
                {
                    "id": varsel_id,
                    "tid": na_iso(),
                    "melding": melding,
                    "tittel": tittel,
                    "prioritet": prioritet,
                    "push": svar["push"],
                    "hoyttalere": hoyttaler_svar.get("status"),
                    "alarm_id": kvitter_id,
                    "bilde": bilde,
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

    def aktive_mottakere(self, onsket: list[str] | None, tving: bool = False) -> list[str]:
        valgte = list(self.mottakere) if onsket is None else [mottaker_id(m) for m in onsket]
        if tving:
            return valgte
        return [m for m in valgte if m not in self.push_av]

    async def _async_push(self, mottakere: list[str], felt: dict[str, Any]) -> list[str]:
        async def _send(mottaker: str) -> str | None:
            if not self.hass.services.has_service("notify", mottaker):
                _LOGGER.warning("Fant ikke notify.%s, hopper over", mottaker)
                return None
            os = plattform(self.hass, mottaker)
            data = lag_push(
                os=os,
                prioritet=felt["prioritet"],
                melding=felt["melding"],
                tittel=felt["tittel"],
                undertittel=felt["undertittel"],
                tag=felt["tag"],
                bilde=felt["bilde"],
                url=felt["url"],
                actions=lag_actions(
                    felt["knapper"], felt["varsel_id"], felt["alarm_id"], os
                ),
                vedvarende=bool(felt["alarm_id"]),
            )
            try:
                await self.hass.services.async_call("notify", mottaker, data, blocking=True)
            except Exception as err:  # noqa: BLE001 - én telefon skal ikke stoppe resten
                _LOGGER.error("Push til %s feilet: %s", mottaker, err)
                return None
            return mottaker

        resultater = await asyncio.gather(*(_send(m) for m in mottakere))
        return [m for m in resultater if m]

    async def _async_fjern_push(self, mottakere: list[str], tag: str) -> None:
        """Fjern varselet fra alle telefonene samtidig."""

        async def _fjern(mottaker: str) -> None:
            if not self.hass.services.has_service("notify", mottaker):
                return
            try:
                await self.hass.services.async_call(
                    "notify", mottaker, fjern_push(tag), blocking=True
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Klarte ikke å fjerne push hos %s: %s", mottaker, err)

        await asyncio.gather(*(_fjern(m) for m in mottakere))

    # --- Knapper i push ------------------------------------------------------

    @callback
    def _husk_knapper(self, varsel_id: str, knapper: list[dict[str, Any]]) -> None:
        lager = self.alarmer.data.setdefault("knapper", {})
        grense = dt_util.now() - KNAPP_LEVETID
        for gammel in [k for k, v in lager.items()
                       if (t := dt_util.parse_datetime(v["tid"])) and t < grense]:
            del lager[gammel]
        lager[varsel_id] = {"tid": na_iso(), "knapper": knapper}
        self.alarmer.lagre()

    async def hvem(self, context: Context | None) -> str | None:
        if context and context.user_id:
            if bruker := await self.hass.auth.async_get_user(context.user_id):
                return bruker.name
        return None

    async def _knapp_trykket(self, event: Event) -> None:
        action = str(event.data.get("action", ""))
        if not action.startswith(f"{KNAPP_PREFIKS}_"):
            return
        av = await self.hvem(event.context)
        rest = action.removeprefix(f"{KNAPP_PREFIKS}_")
        if rest.startswith("KVITTER_"):
            await self.async_kvitter(rest.removeprefix("KVITTER_"), av=av)
            return
        if rest.startswith("STILLE_"):
            await self.async_stille(rest.removeprefix("STILLE_"), av=av)
            return

        varsel_id, _, nummer = rest.rpartition("_")
        lagret = self.alarmer.data.get("knapper", {}).get(varsel_id)
        if not lagret or not nummer.isdigit() or int(nummer) >= len(lagret["knapper"]):
            _LOGGER.warning("Ukjent eller utløpt knapp: %s", action)
            return
        knapp = lagret["knapper"][int(nummer)]
        domene, tjeneste = knapp["handling"].split(".", 1)
        mal = {"entity_id": knapp["mal"]} if knapp.get("mal") else None
        try:
            await self.hass.services.async_call(
                domene, tjeneste, knapp.get("data") or {}, target=mal,
                blocking=True, context=event.context,
            )
            resultat = "utført"
        except Exception as err:  # noqa: BLE001 - vis feilen i loggen, ikke krasj
            _LOGGER.error("Knappen «%s» feilet: %s", knapp["tittel"], err)
            resultat = f"feilet: {err}"
        self.logg.legg_til_hendelse(
            varsel_id, {"hva": knapp["tittel"], "resultat": resultat, "av": av}
        )
        self.oppdatert()

    # --- Alarmer som må kvitteres ---------------------------------------------

    @callback
    def _sjekk_alarmer(self, na: datetime) -> None:
        for alarm_id, alarm in list(self.alarmer.alarmer.items()):
            slutt = dt_util.parse_datetime(alarm["slutt"]) if alarm.get("slutt") else None
            if slutt and na >= slutt:
                self.entry.async_create_task(
                    self.hass,
                    self.async_kvitter(alarm_id, av=None, grunn="utløpt"),
                    f"{DOMAIN}_alarm_utlopt",
                )
                continue
            neste = dt_util.parse_datetime(alarm["neste"]) if alarm.get("neste") else None
            if not neste or na < neste:
                continue
            alarm["neste"] = (
                na + timedelta(minutes=alarm["gjenta_min"])
            ).isoformat(timespec="seconds")
            self.alarmer.lagre()
            self.entry.async_create_task(
                self.hass, self._async_gjenta_alarm(alarm), f"{DOMAIN}_alarm_gjenta"
            )

    async def _async_gjenta_alarm(self, alarm: dict[str, Any]) -> None:
        """Send push på nytt og spill på høyttalerne, hvis ikke stilnet."""
        await self._async_push(alarm["mottakere"], alarm["push"])
        prioritet = alarm["push"]["prioritet"]
        soner = alarm["soner"]
        if soner and self._sonene_venter(prioritet, alarm.get("ignorer_sovn", False)):
            # Advarsel eller info som må kvitteres: sover alle eller er alle ute,
            # venter sonene som for vanlige meldinger. Ellers hadde hver gjentakelse
            # spilt på soverommet om natta, mens selve varselet lå i nattkøen.
            soner = False
        jobb = _Jobb(
            alarm["tale"], prioritet,
            soner=soner, ekstra=alarm.get("ekstra", True),
            alarm_modus=alarm.get("alarm_modus"), alarm_id=alarm["id"],
        )
        tale = soner or (jobb.ekstra and bool(self.hoyttalere.ekstra))
        if not tale or not self._alarm_aktiv(jobb):
            return
        if not self.hass.services.has_service(CHIME_TTS, "say"):
            return
        # Venter den samme alarmen allerede i køen, er det nok med den: tar
        # avspillingen lengre tid enn gjentakelsen, skal de ikke hope seg opp.
        if any(j.alarm_id == jobb.alarm_id for j in self._ko):
            _LOGGER.debug("Alarmen %s venter allerede i køen", jobb.alarm_id)
            return
        self._legg_i_ko(jobb)

    def _valgte_alarmer(self, alarm_id: str | None) -> list[str]:
        if alarm_id:
            alarm_id = slugify(alarm_id)
            return [alarm_id] if alarm_id in self.alarmer.alarmer else []
        return list(self.alarmer.alarmer)

    def _alarm_aktiv(self, jobb: _Jobb) -> bool:
        """Skal alarmen bak jobben fortsatt høres (ikke kvittert eller stilnet)?
        Jobber uten alarm: alltid."""
        if jobb.alarm_id is None:
            return True
        if (alarm := self.alarmer.alarmer.get(jobb.alarm_id)) is None:
            return False
        stille_til = dt_util.parse_datetime(alarm.get("stille_til") or "")
        return stille_til is None or dt_util.now() >= stille_til

    async def _stopp(self, maal: list[str]) -> None:
        """Stopp avspillingen på høyttalerne (etter at den hang)."""
        try:
            async with asyncio.timeout(STOPP_GRENSE):
                await self.hass.services.async_call(
                    "media_player", "media_stop", target={"entity_id": maal}, blocking=True,
                )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Klarte ikke å stoppe avspillingen: %s", err)

    async def _stopp_lyd(self, alarm_ider: list[str]) -> None:
        """Fjern alarmen fra køen og stopp den hvis den spilles nå."""
        self._fjern_fra_ko(alarm_ider)
        jobb = self._spiller_jobb
        if jobb and jobb.alarm_id in alarm_ider and self._spiller_maal:
            try:
                # Samme grense som _stopp(): en høyttaler som henger, skal ikke
                # få kvittering eller «stille» til å henge.
                async with asyncio.timeout(STOPP_GRENSE):
                    await self.hass.services.async_call(
                        "media_player", "media_stop",
                        target={"entity_id": self._spiller_maal}, blocking=True,
                    )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Klarte ikke å stoppe avspillingen: %s", err)

    async def async_kvitter(
        self, alarm_id: str | None = None, av: str | None = None, grunn: str = "kvittert"
    ) -> list[str]:
        """Avslutt alarmen(e): ingen flere gjentakelser, lyden stopper, push fjernes.

        Kvittering gjelder også alarmlista. En alarm som bare er utløpt (ingen har
        kvittert), blir stående i lista.
        """
        ider = self._valgte_alarmer(alarm_id)
        rader = (
            self.alarmliste.velg(slugify(alarm_id) if alarm_id else None)
            if grunn == "kvittert" else []
        )
        if not ider and not rader:
            return []
        varsler = {r: self.alarmliste.rader[r].get("varsel_id") for r in rader}
        kvitterte_rader = self.alarmliste.kvitter(rader, av)
        for rad_id in kvitterte_rader:
            if rad_id not in ider and (varsel_id := varsler.get(rad_id)):
                self.logg.legg_til_hendelse(varsel_id, {"hva": grunn, "av": av})
        if not ider:
            self.oppdatert()
            return kvitterte_rader
        await self._stopp_lyd(ider)
        for alarm_id in ider:
            if alarm := self.alarmer.fjern(alarm_id):
                await self._async_fjern_push(alarm["mottakere"], alarm["push"]["tag"])
                self.logg.legg_til_hendelse(
                    alarm["varsel_id"], {"hva": grunn, "av": av}
                )
        self.oppdatert()
        return sorted({*ider, *kvitterte_rader})

    @callback
    def async_normal(self, alarm_id: str) -> bool:
        """Feilen bak en rad i alarmlista er borte."""
        return self.alarmliste.til_normal(slugify(alarm_id))

    async def async_stille(
        self, alarm_id: str | None = None, minutter: float | None = None,
        av: str | None = None,
    ) -> list[str]:
        """Stopp lyden nå og hold høyttalerne stille en stund. Alarmen er fortsatt aktiv."""
        ider = self._valgte_alarmer(alarm_id)
        if not ider:
            return []
        lengde = _minutter(
            minutter, _minutter(self.oppsett.get(CONF_STILLE_MIN), STANDARD_STILLE_MIN)
        )
        til = (dt_util.now() + timedelta(minutes=lengde)).isoformat(timespec="seconds")
        await self._stopp_lyd(ider)
        for alarm_id in ider:
            alarm = self.alarmer.alarmer[alarm_id]
            alarm["stille_til"] = til
            self.logg.legg_til_hendelse(
                alarm["varsel_id"], {"hva": f"stille i {lengde:g} min", "av": av}
            )
        self.alarmer.lagre()
        self.oppdatert()
        return ider

    # --- Avspilling -----------------------------------------------------------

    async def _arbeider(self) -> None:
        """Spiller meldingene én og én, så de ikke snakker i munnen på hverandre."""
        while True:
            while not self._ko:
                self._signal.clear()
                await self._signal.wait()
            jobb = self._ko.popleft()
            self.spiller_na = jobb.melding
            self._spiller_jobb = jobb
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
                self._spiller_jobb = None
                self._spiller_maal = []
                self.oppdatert()
            if self._ko:
                await asyncio.sleep(PAUSE_MELLOM)

    def _chime(self, prioritet: str) -> str:
        if prioritet == PRIORITET_ALARM:
            return self.oppsett.get(CONF_CHIME_ALARM, STANDARD_CHIME_ALARM)
        if prioritet == PRIORITET_ADVARSEL:
            return self.oppsett.get(CONF_CHIME_ADVARSEL, STANDARD_CHIME_ADVARSEL)
        return self.oppsett.get(CONF_CHIME_INFO, STANDARD_CHIME_INFO)

    # --- Stemme og reserve -----------------------------------------------------

    def hovedstemme(self) -> Stemme:
        o = self.oppsett
        return Stemme(
            str(o.get(CONF_TTS_PLATFORM) or STANDARD_TTS_PLATFORM).strip(),
            (o.get(CONF_SPRAK) or "").strip() or None,
            (o.get(CONF_STEMME) or "").strip() or None,
        )

    def reservestemme(self) -> Stemme | None:
        o = self.oppsett
        motor = (o.get(CONF_TTS_RESERVE) or "").strip()
        if not motor:
            return None
        reserve = Stemme(
            motor,
            (o.get(CONF_RESERVE_SPRAK) or "").strip() or None,
            (o.get(CONF_RESERVE_STEMME) or "").strip() or None,
        )
        return None if reserve == self.hovedstemme() else reserve

    def motor_id(self, motor: str) -> str:
        """`edge_tts_x` og `tts.edge_tts_x` er samme motor; gamle motorer har ikke `tts.`."""
        motor = motor.strip()
        if motor.startswith("tts.") or self.hass.states.get(f"tts.{motor}") is None:
            return motor
        return f"tts.{motor}"

    async def _lag_tale(self, stemme: Stemme, melding: str, grense: float | None) -> float:
        """Lag talen på forhånd (havner i Home Assistants hurtigminne, så Chime TTS
        slipper å vente). Gir sekundene det tok, og feiler eller går ut på tid."""
        # Hentes her, så integrasjonen virker selv om TTS ikke er lastet.
        from homeassistant.components.tts import (  # noqa: PLC0415
            async_get_media_source_audio,
        )
        from homeassistant.components.tts.media_source import (  # noqa: PLC0415
            generate_media_source_id,
        )

        start = time.monotonic()
        kilde = generate_media_source_id(
            self.hass,
            melding,
            engine=self.motor_id(stemme.motor),
            language=stemme.sprak,
            options={"voice": stemme.stemme} if stemme.stemme else {},
            cache=True,
        )
        await asyncio.wait_for(
            async_get_media_source_audio(self.hass, kilde), grense or MAKS_GENERERING
        )
        return time.monotonic() - start

    async def _forsok(self, stemme: Stemme, melding: str, grense: float | None) -> tuple[float | None, str | None]:
        """Prøv å lage talen. Gir (sekunder, None) eller (sekunder brukt, feiltekst)."""
        start = time.monotonic()
        try:
            return await self._lag_tale(stemme, melding, grense), None
        except TimeoutError:
            return time.monotonic() - start, f"brukte mer enn {grense or MAKS_GENERERING:g} s"
        except Exception as err:  # noqa: BLE001 - alle feil fra TTS-motoren
            return time.monotonic() - start, str(err) or type(err).__name__

    # --- Julemodus -----------------------------------------------------------------

    def jul_gjelder(self, prioritet: str) -> bool:
        """Skal meldinger med denne prioriteten skrives om nå?"""
        if not self.tilstand.julemodus:
            return False
        valgte = self.oppsett.get(CONF_JUL_PRIORITETER)
        if valgte is None:
            valgte = STANDARD_JUL_PRIORITETER
        return prioritet in valgte

    async def _julete(self, jobb: _Jobb) -> dict[str, Any]:
        """Skriv meldingen om til noe julete med språkmodellen.

        Gir {"brukt", "tekst", "sekunder", "feil"}. Feiler modellen, eller bruker den
        for lang tid, er tekst None, og den vanlige meldingen leses. Et varsel skal
        aldri bli borte fordi nissen ikke svarer."""
        ut: dict[str, Any] = {"brukt": False, "tekst": None, "sekunder": None, "feil": None}
        if not self._jul_for_jobb(jobb):
            return ut
        ut["brukt"] = True
        na = time.monotonic()
        self._jul_husk = {k: v for k, v in self._jul_husk.items() if na - v[1] < JUL_HUSK_S}
        if (husket := self._jul_husk.get(jobb.melding)) is not None:
            ut.update(tekst=husket[0], sekunder=0.0)
            return ut
        if na < self._jul_pause_til:
            ut["feil"] = "hoppet over: språkmodellen feilet nylig"
            return ut
        grense = _minutter(self.oppsett.get(CONF_JUL_SEKUNDER), STANDARD_JUL_SEKUNDER)
        try:
            async with asyncio.timeout(grense or STANDARD_JUL_SEKUNDER):
                svar = await self._spor_modellen(jobb.melding)
        except TimeoutError:
            ut["feil"] = f"brukte mer enn {grense:g} s"
        except Exception as err:  # noqa: BLE001 - alle feil fra modellen
            ut["feil"] = str(err) or type(err).__name__
        else:
            tekst = rens_jul(svar)
            if not tekst:
                ut["feil"] = "tomt svar"
            else:
                maks = self._tale_maks(jobb.prioritet)
                if maks > 0:
                    tekst = _kort(tekst, maks)
                ut["tekst"] = tekst
                self._jul_husk[jobb.melding] = (tekst, time.monotonic())
        ut["sekunder"] = time.monotonic() - na
        if ut["feil"]:
            self._jul_pause_til = time.monotonic() + JUL_PAUSE_S
            _LOGGER.warning(
                "Julemodus: leser den vanlige meldingen fordi språkmodellen %s", ut["feil"]
            )
        return ut

    def _jul_for_jobb(self, jobb: _Jobb) -> bool:
        return self.jul_gjelder(jobb.prioritet) and bool(jobb.melding.strip())

    async def _spor_modellen(self, melding: str) -> str:
        """Send instruksen og meldingen til AI-oppgaven eller samtaleagenten."""
        agent = str(self.oppsett.get(CONF_JUL_AGENT) or "").strip()
        if agent in JUL_FORBUDT:
            # Den innebygde agenten tolker teksten som kommandoer til huset.
            raise HomeAssistantError(f"{agent} kan ikke skrive om tekst, velg en språkmodell")
        instruks = str(self.oppsett.get(CONF_JUL_INSTRUKS) or "").strip() or STANDARD_JUL_INSTRUKS
        tekst = f"{instruks}\n\nVarsel: {melding}"
        if agent.startswith("conversation."):
            svar = await self.hass.services.async_call(
                "conversation", "process",
                {"text": tekst, "agent_id": agent, "language": self.hass.config.language},
                blocking=True, return_response=True,
            )
            tale = (((svar or {}).get("response") or {}).get("speech") or {}).get("plain") or {}
            if ((svar or {}).get("response") or {}).get("response_type") == "error":
                raise HomeAssistantError(str(tale.get("speech") or "agenten svarte med feil"))
            return str(tale.get("speech") or "")
        data: dict[str, Any] = {"task_name": "TTS-soner julemodus", "instructions": tekst}
        if agent:
            data["entity_id"] = agent
        svar = await self.hass.services.async_call(
            "ai_task", "generate_data", data, blocking=True, return_response=True
        )
        return str((svar or {}).get("data") or "")

    async def _velg_stemme(self, jobb: _Jobb) -> dict[str, Any]:
        """Bestem hvilken stemme som leser meldingen, og mål hvor lang tid talen tar.

        Reserven brukes for prioritetene som er satt til den, når hovedstemmen feiler,
        eller når den bruker lengre tid enn grensen. Virker ikke reserven heller,
        går vi tilbake til hovedstemmen, så det blir lyd hvis en av dem virker."""
        hoved = self.hovedstemme()
        reserve = self.reservestemme()
        o = self.oppsett
        melding = jobb.tale or jobb.melding
        ut: dict[str, Any] = {
            "stemme": hoved, "hovedmotor": hoved.motor,
            "reservemotor": reserve.motor if reserve else None, "reserve": None,
            "generering_s": None, "hoved_feil": None, "hoved_s": None, "reserve_feil": None,
        }

        if reserve and jobb.prioritet in (o.get(CONF_RESERVE_DIREKTE) or []):
            sek, feil = await self._forsok(reserve, melding, None)
            if feil is None:
                ut.update(stemme=reserve, reserve="haster", generering_s=sek)
                return ut
            _LOGGER.warning(
                "%s feilet (%s), bruker %s i stedet", reserve.motor, feil, hoved.motor
            )
            ut["reserve_feil"] = feil
            sek, feil = await self._forsok(hoved, melding, RESERVE_GRENSE)
            ut.update(generering_s=sek if feil is None else None, hoved_feil=feil)
            return ut

        grense = None
        if reserve:
            grense = _minutter(o.get(CONF_RESERVE_SEKUNDER), STANDARD_RESERVE_SEKUNDER) or None
        sek, feil = await self._forsok(hoved, melding, grense)
        if feil is None:
            ut["generering_s"] = sek
            return ut
        treg = feil.startswith("brukte mer enn")
        ut.update(hoved_feil=feil, hoved_s=sek)
        if not reserve or (not treg and not o.get(CONF_RESERVE_VED_FEIL, True)):
            _LOGGER.warning("Stemmen %s: %s", hoved.motor, feil)
            return ut

        _LOGGER.warning("Bruker reservestemmen %s fordi %s %s", reserve.motor, hoved.motor, feil)
        sek_r, feil_r = await self._forsok(reserve, melding, RESERVE_GRENSE)
        if feil_r is None:
            ut.update(stemme=reserve, reserve="treg" if treg else "feil", generering_s=sek_r)
            return ut

        # Reserven virker heller ikke.
        _LOGGER.warning("Reservestemmen %s feilet også: %s", reserve.motor, feil_r)
        ut["reserve_feil"] = feil_r
        if treg:
            # Hovedstemmen var bare treg: vent på den i stedet.
            sek_h, feil_h = await self._forsok(hoved, melding, None)
            if feil_h is None:
                ut["generering_s"] = (sek or 0) + sek_h
        return ut

    def gruppe_deling(
        self, plan: Plan
    ) -> tuple[list[tuple[str, list[str]]], list[str]] | None:
        """([(gruppe, medlemmer som spiller)], resten) når grupper kan brukes."""
        grupper: dict[str, list[str]] = {}
        for nokkel, med_nokkel in zip(CONF_GRUPPER, CONF_GRUPPE_MEDLEMMER, strict=True):
            gruppe = self.oppsett.get(nokkel)
            if not gruppe:
                continue
            tilstand = self.hass.states.get(gruppe)
            if tilstand is None or tilstand.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                continue
            grupper[gruppe] = list(self.oppsett.get(med_nokkel) or [])
        if not grupper:
            return None
        valgt, rest = del_med_grupper(plan, grupper)
        return (valgt, rest) if valgt else None

    async def _si(
        self,
        data: dict[str, Any],
        plan: Plan,
        deling: tuple[list[tuple[str, list[str]]], list[str]] | None,
    ) -> None:
        """chime_tts.say på planen. Med grupper: gruppene og resten samtidig.

        Volumet settes på hvert medlem før avspillingen og tilbake etterpå:
        gruppevolum på Google-grupper endrer bare medlemmene i forhold til
        hverandre, så rollevolum og nattvolum hadde ikke blitt riktig.
        """
        if deling is None:
            await self.hass.services.async_call(
                CHIME_TTS, "say", data, target={"entity_id": plan.maal}, blocking=True
            )
            return
        valgt, rest = deling
        spiller = [m for _g, ms in valgt for m in ms]
        for_volum = {
            m: v
            for m in spiller
            if (t := self.hass.states.get(m)) is not None
            and isinstance(v := t.attributes.get("volume_level"), (int, float))
        }
        await self._sett_volum({m: round(plan.volumer[m] / 100, 2) for m in spiller})
        uten_volum = {k: v for k, v in data.items() if k != "volume_level"}
        kall = [
            self.hass.services.async_call(
                CHIME_TTS, "say", uten_volum, target={"entity_id": [g]}, blocking=True
            )
            for g, _ms in valgt
        ]
        if rest:
            rest_plan = Plan(rest, {e: plan.volumer[e] for e in rest}, plan.modus, [])
            kall.append(
                self.hass.services.async_call(
                    CHIME_TTS,
                    "say",
                    {**data, "volume_level": rest_plan.volum_niva()},
                    target={"entity_id": rest},
                    blocking=True,
                )
            )
        try:
            resultater = await asyncio.gather(*kall, return_exceptions=True)
            await asyncio.gather(*(self._vent_til_ferdig(g) for g, _ms in valgt))
        finally:
            await self._sett_volum(for_volum)
        for resultat in resultater:
            if isinstance(resultat, BaseException):
                raise resultat

    async def _sett_volum(self, volumer: dict[str, float]) -> list[str]:
        """Sett volum. Svarer med høyttalerne der det feilet."""

        async def _en(entity_id: str, niva: float) -> str | None:
            try:
                await self.hass.services.async_call(
                    "media_player",
                    "volume_set",
                    {"volume_level": niva},
                    target={"entity_id": entity_id},
                    blocking=True,
                )
            except Exception as err:  # noqa: BLE001 - én høyttaler skal ikke stoppe resten
                _LOGGER.debug("Fikk ikke satt volum på %s: %s", entity_id, err)
                return entity_id
            return None

        feil = await asyncio.gather(*(_en(e, n) for e, n in volumer.items()))
        return [e for e in feil if e]

    async def _vent_til_ferdig(self, entity_id: str) -> None:
        """Vent til gruppen er ferdig før volumet settes tilbake (høyst GRUPPE_VENT)."""
        slutt = time.monotonic() + GRUPPE_VENT
        while time.monotonic() < slutt:
            tilstand = self.hass.states.get(entity_id)
            if tilstand is None or tilstand.state != "playing":
                return
            await asyncio.sleep(0.5)

    def chime_data(
        self, melding: str, prioritet: str, plan: Plan, stemme: Stemme | None = None
    ) -> dict[str, Any]:
        """Data til chime_tts.say."""
        stemme = stemme or self.hovedstemme()
        senk = bool(self.oppsett.get(CONF_SENK_MUSIKK, True))
        data: dict[str, Any] = {
            "message": melding,
            "tts_platform": stemme.motor,
            "chime_path": self._chime(prioritet),
            "volume_level": plan.volum_niva(),
            "tts_speed": self.tempo(prioritet),
            "announce": senk,
            "fade_audio": senk,
            "join_players": False,
            # Talen er laget på forhånd med cache (_velg_stemme), og en alarm som
            # gjentas, har samme tekst: uten cache lages alt på nytt hver gang.
            "cache": True,
        }
        if stemme.sprak:
            data[CONF_SPRAK] = stemme.sprak
        if stemme.stemme:
            data[CONF_STEMME] = stemme.stemme
        if tonehoyde := self.oppsett.get(CONF_TONEHOYDE):
            data["tts_pitch"] = int(tonehoyde) if float(tonehoyde).is_integer() else tonehoyde
        if pause := int(_minutter(self.oppsett.get(CONF_PAUSE_FOR), STANDARD_PAUSE_FOR)):
            data["initial_delay"] = pause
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

    def tempo(self, prioritet: str) -> int:
        verdi = self.oppsett.get(TEMPO_NOKLER.get(prioritet, ""))
        try:
            return int(float(verdi)) if verdi not in (None, "") else TEMPO.get(prioritet, 100)
        except (TypeError, ValueError):
            return TEMPO.get(prioritet, 100)

    def _start_maling(self, maal: list[str]) -> _Maling:
        """Følg med på når hver høyttaler begynner å spille."""
        maling = _Maling(maal=list(maal), t0=time.monotonic())

        @callback
        def _endret(event: Event) -> None:
            ny = event.data.get("new_state")
            gammel = event.data.get("old_state")
            entity_id = event.data["entity_id"]
            if (
                ny is not None
                and ny.state == "playing"
                and (gammel is None or gammel.state != "playing")
                and entity_id not in maling.startet
            ):
                maling.startet[entity_id] = time.monotonic() - maling.t0
                if maling.ferdig and maling.alle_startet:
                    maling.ferdig()

        maling.stopp = async_track_state_change_event(self.hass, maal, _endret)
        return maling

    @callback
    def _fullfor_maling(self, rad: dict[str, Any], maling: _Maling, opprettet: float) -> None:
        """Lagre målingen når alle har startet, eller når vi har ventet lenge nok."""
        avbryt: Callable[[], None] | None = None

        @callback
        def _lagre(_na: Any = None) -> None:
            if maling.lagret:
                return
            maling.lagret = True
            if avbryt is not None:
                if _na is None:
                    avbryt()
                self._malinger.discard(avbryt)
            if maling.stopp:
                maling.stopp()
            startet = maling.startet
            rad["hoyttalere"] = {
                e: (round(startet[e], 2) if e in startet else None) for e in maling.maal
            }
            rad["totalt_s"] = (
                round(maling.t0 - opprettet + min(startet.values()), 2) if startet else None
            )
            self.statistikk.legg_til(rad)

        if maling.alle_startet:
            _lagre()
            return
        avbryt = async_call_later(self.hass, MALING_ETTERPA, _lagre)
        self._malinger.add(avbryt)
        maling.ferdig = _lagre

    @callback
    def _stopp_malinger(self) -> None:
        for avbryt in list(self._malinger):
            avbryt()
        self._malinger.clear()

    async def _spill(self, jobb: _Jobb) -> dict[str, Any]:
        """Regn ut planen akkurat nå og spill av."""
        self._sjekk_chime()
        plan = self.plan(
            jobb.prioritet, soner=jobb.soner, ekstra=jobb.ekstra,
            alarm_modus=jobb.alarm_modus,
        )
        if jobb.kun is not None:
            plan = Plan(
                [e for e in plan.maal if e in jobb.kun],
                {e: v for e, v in plan.volumer.items() if e in jobb.kun},
                plan.modus,
                [d for d in plan.detaljer if d.entity_id in jobb.kun],
                plan.grunn or "Gjesterommet spiller ikke nå",
            )
        elif jobb.soner and jobb.prioritet != PRIORITET_ALARM and any(
            d.grunn == GRUNN_SOVER_GJESTEROM for d in plan.detaljer
        ):
            # Noen sover på gjesterommet: rommet får meldingen om morgenen.
            self.gjesteko.legg_til(jobb.melding, jobb.prioritet)
            self.oppdatert()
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

        self._spiller_maal = list(plan.maal)
        ko_s = time.monotonic() - jobb.opprettet
        jul = await self._julete(jobb)
        if jul["tekst"]:
            jobb.tale = jul["tekst"]
            svar["julemelding"] = jul["tekst"]
        valg = await self._velg_stemme(jobb)
        stemme: Stemme = valg["stemme"]
        svar["stemme"] = stemme.motor
        if valg["reserve"]:
            svar["reserve"] = valg["reserve"]
        rad: dict[str, Any] = {
            "tid": na_iso(),
            "melding": jobb.melding[:120],
            "prioritet": jobb.prioritet,
            "motor": stemme.motor,
            "hovedmotor": valg["hovedmotor"],
            "reservemotor": valg["reservemotor"],
            "reserve": valg["reserve"],
            "reserve_feil": valg["reserve_feil"],
            "hoved_feil": valg["hoved_feil"],
            "hoved_s": _rund(valg["hoved_s"]),
            "ko_s": _rund(ko_s),
            "generering_s": _rund(valg["generering_s"]),
            "chime_feil": None,
        }
        if jul["brukt"]:
            rad.update(
                jul=jobb.tale[:120] if jobb.tale else None,
                jul_s=_rund(jul["sekunder"]), jul_feil=jul["feil"],
            )

        deling = self.gruppe_deling(plan)
        grupper = [g for g, _ms in deling[0]] if deling else []
        if grupper:
            svar["grupper"] = grupper
            rad["grupper"] = grupper
        _LOGGER.debug(
            "Spiller '%s' på %s (%s, %s, grupper %s)", jobb.melding, plan.maal,
            plan.modus, stemme.motor, grupper,
        )
        if not self._alarm_aktiv(jobb):
            _LOGGER.debug("Alarmen '%s' ble kvittert før den rakk å spille", jobb.melding)
            return {**svar, "status": "kvittert"}
        maling = self._start_maling([*grupper, *deling[1]] if deling else list(plan.maal))
        data = self.chime_data(jobb.tale or jobb.melding, jobb.prioritet, plan, stemme)
        try:
            async with asyncio.timeout(SPILL_MAKS):
                try:
                    await self._si(data, plan, deling)
                except Exception as err:
                    if jobb.prioritet != PRIORITET_ALARM or not self._alarm_aktiv(jobb):
                        raise
                    # En alarm skal høres. Prøv én gang til, enklere: én gjennomlesning,
                    # uten å vente på at musikk pauses, og uten grupper.
                    _LOGGER.warning(
                        "Alarmen '%s' feilet (%s). Prøver igjen, enklere.", jobb.melding, err
                    )
                    rad["chime_feil"] = f"{err or type(err).__name__} (prøvde igjen)"
                    enkel = {k: v for k, v in data.items() if k not in ("repeat", "repeat_delay")}
                    enkel.update(announce=False, fade_audio=False)
                    await self._si(enkel, plan, None)
                    svar["prov_igjen"] = True
        except TimeoutError:
            rad["chime_feil"] = f"brukte mer enn {SPILL_MAKS} s, hoppet videre"
            _LOGGER.warning(
                "Avspillingen av '%s' brukte mer enn %s s. Køen går videre.",
                jobb.melding, SPILL_MAKS,
            )
            await self._stopp(plan.maal)
            raise
        except Exception as err:
            rad["chime_feil"] = str(err) or type(err).__name__
            raise
        finally:
            rad["lengde_s"] = _rund(time.monotonic() - maling.t0)
            self._fullfor_maling(rad, maling, jobb.opprettet)
        if jobb.soner and jobb.kun is None:
            self.siste_spilt = (jobb.melding, jobb.prioritet)
        return svar

    async def async_prov(
        self,
        entity_id: str,
        prioritet: str = PRIORITET_INFO,
        melding: str | None = None,
        motor: str | None = None,
        sprak: str | None = None,
        stemme: str | None = None,
        chime: str | None = None,
        tempo: float | None = None,
    ) -> dict[str, Any]:
        """Spill en prøve på én høyttaler med valgt stemme, uten å lagre noe."""
        self._sjekk_chime()
        if prioritet not in PRIORITETER:
            prioritet = PRIORITET_INFO
        valgt = Stemme(motor.strip(), sprak or None, stemme or None) if motor else self.hovedstemme()
        tekst = (melding or "").strip() or "Hei! Slik høres varslene ut med denne stemmen."
        svar: dict[str, Any] = {"motor": valgt.motor}
        try:
            svar["generering_s"] = _rund(await self._lag_tale(valgt, tekst, 30))
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"Stemmen {valgt.motor} feilet: {err or type(err).__name__}") from err
        plan = Plan(maal=[entity_id], volumer={entity_id: self.tilstand.volum_test},
                    modus="prøve", detaljer=[])
        data = self.chime_data(tekst, prioritet, plan, valgt)
        if chime is not None:
            data["chime_path"] = chime
        if tempo:
            data["tts_speed"] = int(tempo)
        data.pop("repeat", None)
        maling = self._start_maling([entity_id])
        try:
            await self.hass.services.async_call(
                CHIME_TTS, "say", data, target={"entity_id": [entity_id]}, blocking=True
            )
            # Noen høyttalere melder «playing» litt etter at Chime TTS er ferdig.
            if not maling.alle_startet:
                startet = self.hass.loop.create_future()
                maling.ferdig = lambda: startet.done() or startet.set_result(True)
                try:
                    await asyncio.wait_for(startet, PROVE_VENT)
                except TimeoutError:
                    pass
        finally:
            if maling.stopp:
                maling.stopp()
        svar["start_s"] = _rund(maling.startet.get(entity_id))
        return svar
