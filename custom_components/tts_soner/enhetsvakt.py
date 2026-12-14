"""Enhetsvakt: passer på at utstyret virker, og varsler gjennom TTS-soner.

Finner selv det som skal følges med på, uten faste lister:
- sikkerhet: røykvarslere, gass, CO, vannlekkasje, sikkerhetssensorer og låser
  som mister kontakten
- problem: binærsensorer med enhetsklasse «problem» som slår inn
- tjeneste: tjenester i Uptime Kuma som er nede
- frakoblet: alt annet som er utilgjengelig

Hver kategori kan varsles straks, tas med i en daglig samlemelding, eller slås av.
Feil som er rettet, fjernes fra telefonene. Når hver feil startet, lagres, så en
omstart av Home Assistant ikke gjør gamle feil «nye».
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import CoreState, Event, HomeAssistant, State, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.helpers.start import async_at_started
from homeassistant.loader import async_get_loaded_integration
from homeassistant.util import dt as dt_util, slugify

from .const import (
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
    DOMAIN,
    EV_AV,
    EV_DAGLIG,
    EV_EGNE_VARSLER,
    EV_FRAKOBLET,
    EV_KATEGORIER,
    EV_MANGE,
    EV_MODUSER,
    EV_OPPSTART_MIN,
    EV_PROBLEM,
    EV_SIKKERHET,
    EV_STRAKS,
    EV_TJENESTE,
    STANDARD_EV_MODUS,
    STANDARD_EV_PRIORITET,
    STANDARD_EV_SAMLE_TID,
    STANDARD_EV_VENT,
    TJENESTE_EV_IGNORER,
)
from .alarmliste import KILDE_ENHETSVAKT, LISTE_PRIORITETER
from .lagring import EnhetsvaktLager, na_iso
from .logic import PRIORITET_INFO, PRIORITETER

if TYPE_CHECKING:
    from .manager import TtsSonerManager

_LOGGER = logging.getLogger(__name__)

# Enhetsklasser som regnes som sikkerhetsutstyr.
SIKKERHET_KLASSER = frozenset({"smoke", "gas", "carbon_monoxide", "moisture", "safety"})
SIKKERHET_DOMENER = frozenset({"lock"})
# Domener som ikke sier noe om at utstyr virker, eller som er tomme av natur.
IKKE_FOLG = frozenset(
    {
        "ai_task", "automation", "button", "conversation", "event", "image",
        "input_boolean", "input_button", "input_datetime", "input_number",
        "input_select", "input_text", "notify", "scene", "script", "stt", "tts",
        "update", "wake_word",
    }
)
TYPE_SIKKERHET = "sikkerhet"
TYPE_PROBLEM = "problem"
TYPE_TJENESTE = "tjeneste"
TYPE_VANLIG = "vanlig"

TITTEL = {
    EV_SIKKERHET: "🛡️ Svarer ikke",
    EV_PROBLEM: "⚠️ Problem",
    EV_TJENESTE: "🔴 Nede",
    EV_FRAKOBLET: "🔌 Frakoblet",
}
KATEGORI_NAVN = {
    EV_SIKKERHET: "Sikkerhetsutstyr",
    EV_PROBLEM: "Problem-sensorer",
    EV_TJENESTE: "Tjenester",
    EV_FRAKOBLET: "Frakoblet utstyr",
}
OVERSKRIFT = {
    EV_SIKKERHET: "Sikkerhetsutstyr uten kontakt",
    EV_PROBLEM: "Problemer",
    EV_TJENESTE: "Tjenester som er nede",
    EV_FRAKOBLET: "Frakoblet",
}
SAMLE_TAG = "tts_soner_enhetsvakt_samle"
PANEL_STI = "/varsling/enhetsvakt"
MAKS_LINJER = 15
MAKS_NAVN = 3


# --- Ren logikk (testes uten Home Assistant) ---------------------------------------


def entitetstype(
    domene: str,
    enhetsklasse: str | None,
    plattform: str | None,
    oversettelse: str | None,
) -> str | None:
    """Hva slags ting entiteten er, eller None hvis den ikke skal følges."""
    if domene in IKKE_FOLG or plattform == DOMAIN:
        return None
    if plattform == "uptime_kuma" and domene == "sensor" and oversettelse == "status":
        return TYPE_TJENESTE
    if domene == "binary_sensor" and enhetsklasse == "problem":
        # Effektstyring o.l. varsler selv om sine avvik og samlesensorer.
        return None if plattform in EV_EGNE_VARSLER else TYPE_PROBLEM
    if domene in SIKKERHET_DOMENER or (
        domene == "binary_sensor" and enhetsklasse in SIKKERHET_KLASSER
    ):
        return TYPE_SIKKERHET
    return TYPE_VANLIG


def vurder(type_: str | None, tilstand: str) -> str | None:
    """Kategorien til feilen, eller None hvis alt er i orden."""
    if type_ is None:
        return None
    if tilstand == STATE_UNAVAILABLE:
        return EV_SIKKERHET if type_ == TYPE_SIKKERHET else EV_FRAKOBLET
    if type_ == TYPE_PROBLEM and tilstand == STATE_ON:
        return EV_PROBLEM
    if type_ == TYPE_TJENESTE and tilstand == "down":
        return EV_TJENESTE
    return None


@dataclass
class Funn:
    """Én entitet med en feil."""

    entity_id: str
    kategori: str
    navn: str
    tilstand: str
    siden: datetime
    enhet_id: str | None = None
    enhet: str | None = None
    rom: str | None = None
    omrade_id: str | None = None
    plattform: str | None = None


@dataclass
class Gruppe:
    """Feil på samme enhet og i samme kategori, varslet sammen."""

    nokkel: str
    kategori: str
    enhet_id: str | None
    enhet: str | None
    rom: str | None
    funn: list[Funn] = field(default_factory=list)
    detalj: str | None = None
    omrade_id: str | None = None
    plattform: str | None = None

    @property
    def entiteter(self) -> list[str]:
        return sorted(f.entity_id for f in self.funn)

    @property
    def siden(self) -> datetime:
        return min(f.siden for f in self.funn)

    @property
    def tittel_navn(self) -> str:
        return self.enhet or (self.funn[0].navn if self.funn else "?")


def kort_navn(navn: str, enhet: str | None) -> str:
    """«Tekniskrom støvsuger Margot Problem» på enheten «Tekniskrom støvsuger Margot» blir «Problem»."""
    if enhet and navn.lower().startswith(enhet.lower()):
        rest = navn[len(enhet):].strip(" -–:·")
        if rest:
            return rest
    return navn


def grupper(funn: Iterable[Funn]) -> list[Gruppe]:
    """Samle feilene per enhet og kategori. Entiteter uten enhet får hver sin gruppe."""
    ut: dict[str, Gruppe] = {}
    for f in funn:
        nokkel = f"{f.kategori}:{f.enhet_id or f.entity_id}"
        if nokkel not in ut:
            ut[nokkel] = Gruppe(
                nokkel, f.kategori, f.enhet_id, f.enhet, f.rom, omrade_id=f.omrade_id,
                plattform=f.plattform,
            )
        ut[nokkel].funn.append(f)
    return sorted(
        ut.values(),
        key=lambda g: (
            EV_KATEGORIER.index(g.kategori),
            (g.rom or "~").lower(),
            g.tittel_navn.lower(),
        ),
    )


def sensorliste(gruppe: Gruppe) -> str:
    """Navnene på sensorene, korte, høyst noen få."""
    navn = sorted({kort_navn(f.navn, gruppe.enhet) for f in gruppe.funn})
    if len(navn) > MAKS_NAVN:
        return ", ".join(navn[:MAKS_NAVN]) + f" og {len(navn) - MAKS_NAVN} til"
    return ", ".join(navn)


def linje(gruppe: Gruppe) -> str:
    """Én linje i samlemeldingen."""
    hvor = f" ({gruppe.rom})" if gruppe.rom else ""
    if gruppe.enhet is None:
        return f"• {gruppe.funn[0].navn}{hvor}"
    return f"• {gruppe.enhet}{hvor}: {sensorliste(gruppe)}"


def straksmelding(gruppe: Gruppe) -> tuple[str, str]:
    """Tittel og tekst for et varsel som sendes med en gang."""
    tittel = f"{TITTEL[gruppe.kategori]}: {gruppe.tittel_navn}"
    hvor = f"{gruppe.rom}: " if gruppe.rom else ""
    if gruppe.kategori == EV_TJENESTE:
        adresse = f" ({gruppe.detalj})" if gruppe.detalj else ""
        return tittel, f"Uptime Kuma får ikke svar fra {gruppe.tittel_navn}{adresse}."
    if gruppe.kategori == EV_PROBLEM:
        return tittel, f"{hvor}{sensorliste(gruppe)}"
    if gruppe.enhet is None:
        return tittel, f"{hvor}{gruppe.funn[0].navn} har ikke kontakt."
    return tittel, f"{hvor}{sensorliste(gruppe)} har ikke kontakt."


def mangemelding(kategori: str, grupper_: list[Gruppe], maks_linjer: int = 8) -> tuple[str, str]:
    """Ett varsel for mange nye feil av samme type på én gang."""
    tittel = f"{TITTEL[kategori]}: {len(grupper_)} nye"
    linjer = [linje(g) for g in grupper_[:maks_linjer]]
    if len(grupper_) > maks_linjer:
        linjer.append(f"… og {len(grupper_) - maks_linjer} til. Se Varsling → Enhetsvakt.")
    return tittel, f"Mange feil på en gang ({KATEGORI_NAVN[kategori].lower()}):\n" + "\n".join(linjer)


def samlemelding(
    nye: list[Gruppe], fortsatt: int, maks_linjer: int = MAKS_LINJER
) -> tuple[str, str]:
    """Tittel og tekst for den daglige samlemeldingen."""
    antall = len(nye)
    tittel = f"🔌 Enhetsvakt: {antall} {'ny feil' if antall == 1 else 'nye feil'}"
    deler: list[str] = []
    brukt = 0
    utelatt = 0
    for kategori in EV_KATEGORIER:
        i_kategori = [g for g in nye if g.kategori == kategori]
        if not i_kategori:
            continue
        linjer = []
        for g in i_kategori:
            if brukt >= maks_linjer:
                utelatt += 1
                continue
            linjer.append(linje(g))
            brukt += 1
        if linjer:
            deler.append(f"{OVERSKRIFT[kategori]}:\n" + "\n".join(linjer))
    tekst = "\n\n".join(deler)
    if utelatt:
        tekst += f"\n… og {utelatt} til. Se Varsling → Enhetsvakt."
    if fortsatt:
        tekst += f"\n\nFortsatt nede fra før: {fortsatt}."
    return tittel, tekst


def hoyeste_prioritet(prioriteter: Iterable[str]) -> str:
    ut = PRIORITET_INFO
    for p in prioriteter:
        if p in PRIORITETER and PRIORITETER.index(p) > PRIORITETER.index(ut):
            ut = p
    return ut


def les_tid(verdi: Any, standard: str = STANDARD_EV_SAMLE_TID) -> time:
    if isinstance(verdi, time):
        return verdi
    tid = dt_util.parse_time(str(verdi or "")) if verdi else None
    return tid or dt_util.parse_time(standard)  # type: ignore[return-value]


@dataclass
class Oppsett:
    """Innstillingene til enhetsvakten, lest fra integrasjonens oppsett."""

    pa: bool = False
    mottakere: list[str] = field(default_factory=list)
    samle_pa: bool = True
    samle_tid: time = field(default_factory=lambda: les_tid(None))
    unntak: set[str] = field(default_factory=set)
    unntak_enheter: set[str] = field(default_factory=set)
    unntak_omrader: set[str] = field(default_factory=set)
    unntak_integrasjoner: set[str] = field(default_factory=set)
    uten_enhet: bool = False
    lagre: bool = False
    modus: dict[str, str] = field(default_factory=lambda: dict(STANDARD_EV_MODUS))
    prioritet: dict[str, str] = field(
        default_factory=lambda: dict(STANDARD_EV_PRIORITET)
    )
    vent: dict[str, float] = field(default_factory=lambda: dict(STANDARD_EV_VENT))

    @classmethod
    def fra(cls, opt: dict[str, Any]) -> Oppsett:
        o = cls()
        o.pa = bool(opt.get(CONF_EV_PA, False))
        o.mottakere = [
            str(m).split(".", 1)[1] if str(m).startswith("notify.") else str(m)
            for m in opt.get(CONF_EV_MOTTAKERE) or []
        ]
        o.samle_pa = bool(opt.get(CONF_EV_SAMLE_PA, True))
        o.samle_tid = les_tid(opt.get(CONF_EV_SAMLE_TID))
        o.unntak = set(opt.get(CONF_EV_UNNTAK) or [])
        o.unntak_enheter = set(opt.get(CONF_EV_UNNTAK_ENHETER) or [])
        o.unntak_omrader = set(opt.get(CONF_EV_UNNTAK_OMRADER) or [])
        o.unntak_integrasjoner = set(opt.get(CONF_EV_UNNTAK_INTEGRASJONER) or [])
        o.uten_enhet = bool(opt.get(CONF_EV_UTEN_ENHET, False))
        o.lagre = bool(opt.get(CONF_EV_LAGRE, False))
        for k in EV_KATEGORIER:
            modus = opt.get(CONF_EV_MODUS[k], STANDARD_EV_MODUS[k])
            o.modus[k] = modus if modus in EV_MODUSER else STANDARD_EV_MODUS[k]
            prio = opt.get(CONF_EV_PRIORITET[k], STANDARD_EV_PRIORITET[k])
            o.prioritet[k] = prio if prio in PRIORITETER else STANDARD_EV_PRIORITET[k]
            try:
                o.vent[k] = max(0.0, float(opt.get(CONF_EV_VENT[k], STANDARD_EV_VENT[k])))
            except (TypeError, ValueError):
                o.vent[k] = float(STANDARD_EV_VENT[k])
        return o


def klar(f: Funn, oppsett: Oppsett, na: datetime) -> bool:
    """Har feilen vart lenge nok til å regnes med?"""
    return na - f.siden >= timedelta(minutes=oppsett.vent[f.kategori])


# --- Home Assistant ---------------------------------------------------------------


class Enhetsvakt:
    """Ser over alle entiteter hvert minutt og varsler etter innstillingene."""

    def __init__(self, hass: HomeAssistant, manager: TtsSonerManager) -> None:
        self.hass = hass
        self.manager = manager
        self.lager = EnhetsvaktLager(hass, manager.entry.entry_id)
        self.oppsett = Oppsett.fra(manager.oppsett)
        self.funn: dict[str, Funn] = {}
        self.grupper: list[Gruppe] = []
        self.oppstart_til: datetime | None = None
        self.sist_skannet: datetime | None = None
        self._sist_status: tuple[Any, ...] = ()
        self._ventende: Callable[[], None] | None = None
        # To sjekker samtidig (hvert minutt og etter en endring) skal ikke sende dobbelt.
        self._las = asyncio.Lock()
        # Enhet -> hovedentiteter. Regnes ut på nytt bare når entitetsregisteret endres,
        # ikke ved hver skann hvert minutt.
        self._hoved: dict[str, list[str]] | None = None

    # --- Start og innstillinger ---------------------------------------------------

    async def async_start(self) -> None:
        await self.lager.async_last()
        entry = self.manager.entry
        entry.async_on_unload(
            async_track_time_change(self.hass, self._hvert_minutt, second=30)
        )
        entry.async_on_unload(self._avbryt_ventende)
        entry.async_on_unload(
            self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._register_endret
            )
        )
        if self.hass.state is CoreState.running:
            # Bare integrasjonen ble lastet på nytt: alt annet er allerede i gang.
            self.oppstart_til = dt_util.now()
        else:
            self.oppstart_til = dt_util.now() + timedelta(minutes=EV_OPPSTART_MIN)
            entry.async_on_unload(async_at_started(self.hass, self._ved_oppstart))
        self._planlegg_sjekk(2)

    @callback
    def _register_endret(self, _event: Event) -> None:
        self._hoved = None

    @callback
    def _ved_oppstart(self, _hass: HomeAssistant) -> None:
        self.oppstart_til = dt_util.now() + timedelta(minutes=EV_OPPSTART_MIN)

    @callback
    def les_oppsett(self, opt: dict[str, Any]) -> None:
        """Nye innstillinger brukes med en gang, uten omlasting."""
        self.oppsett = Oppsett.fra(opt)
        self._planlegg_sjekk(1)

    @callback
    def _avbryt_ventende(self) -> None:
        if self._ventende:
            self._ventende()
            self._ventende = None

    @callback
    def _planlegg_sjekk(self, sekunder: float) -> None:
        self._avbryt_ventende()

        @callback
        def _kjor(_na: datetime) -> None:
            self._ventende = None
            self.manager.entry.async_create_background_task(
                self.hass, self.async_sjekk(), f"{DOMAIN}_enhetsvakt"
            )

        self._ventende = async_call_later(self.hass, sekunder, _kjor)

    @callback
    def _hvert_minutt(self, na: datetime) -> None:
        self.manager.entry.async_create_background_task(
            self.hass, self.async_sjekk(na), f"{DOMAIN}_enhetsvakt"
        )

    # --- Skann ---------------------------------------------------------------------

    def skann(self, na: datetime | None = None) -> dict[str, Funn]:
        """Finn alle feil akkurat nå. Oppdaterer når hver feil startet."""
        na = na or dt_util.now()
        o = self.oppsett
        ent_reg = er.async_get(self.hass)
        enh_reg = dr.async_get(self.hass)
        om_reg = ar.async_get(self.hass)
        siden = self.lager.siden
        if self._hoved is None:
            self._hoved = self._hovedentiteter(ent_reg)
        hoved = self._hoved
        enhet_nede: dict[str, bool] = {}
        funn: dict[str, Funn] = {}
        for tilstand in self.hass.states.async_all():
            entity_id = tilstand.entity_id
            if entity_id in o.unntak:
                continue
            oppforing = ent_reg.async_get(entity_id)
            if oppforing is None or oppforing.disabled_by or oppforing.hidden_by:
                continue
            if oppforing.platform in o.unntak_integrasjoner:
                continue
            enhet = enh_reg.async_get(oppforing.device_id) if oppforing.device_id else None
            if enhet and enhet.id in o.unntak_enheter:
                continue
            omrade_id = oppforing.area_id or (enhet.area_id if enhet else None)
            if omrade_id and omrade_id in o.unntak_omrader:
                continue
            enhetsklasse = (
                oppforing.device_class
                or oppforing.original_device_class
                or tilstand.attributes.get("device_class")
            )
            kategori = vurder(
                entitetstype(
                    oppforing.domain, enhetsklasse, oppforing.platform,
                    oppforing.translation_key,
                ),
                tilstand.state,
            )
            if kategori is None:
                continue
            if kategori == EV_FRAKOBLET:
                if enhet is None:
                    if not o.uten_enhet:
                        continue
                else:
                    # Bare når hele enheten er nede: én død sensor på en enhet
                    # som ellers virker (f.eks. et rom støvsugeren ikke har), er støy.
                    if enhet.id not in enhet_nede:
                        enhet_nede[enhet.id] = self._enhet_nede(hoved.get(enhet.id))
                    if not enhet_nede[enhet.id]:
                        continue
            start = dt_util.parse_datetime(siden.get(entity_id) or "") or na
            omrade = om_reg.async_get_area(omrade_id) if omrade_id else None
            funn[entity_id] = Funn(
                entity_id=entity_id,
                kategori=kategori,
                navn=self._navn(tilstand, oppforing),
                tilstand=tilstand.state,
                siden=start,
                enhet_id=enhet.id if enhet else None,
                enhet=(enhet.name_by_user or enhet.name) if enhet else None,
                rom=omrade.name if omrade else None,
                omrade_id=omrade_id,
                plattform=oppforing.platform,
            )
        # En brannmelder uten kontakt meldes som sikkerhetsutstyr, ikke også som frakoblet.
        sikkerhet = {f.enhet_id for f in funn.values() if f.kategori == EV_SIKKERHET and f.enhet_id}
        for entity_id in [
            e for e, f in funn.items() if f.kategori == EV_FRAKOBLET and f.enhet_id in sikkerhet
        ]:
            del funn[entity_id]
        # Husk når hver feil startet; glem det som er i orden igjen.
        endret = False
        for entity_id, f in funn.items():
            if entity_id not in siden:
                siden[entity_id] = f.siden.isoformat(timespec="seconds")
                endret = True
        for entity_id in [e for e in siden if e not in funn]:
            del siden[entity_id]
            endret = True
        rapportert = [e for e in self.lager.rapportert if e in funn]
        if len(rapportert) != len(self.lager.rapportert):
            self.lager.data["rapportert"] = rapportert
            endret = True
        if endret:
            self.lager.lagre()
        self.funn = funn
        self.grupper = grupper(funn.values())
        self.sist_skannet = na
        return funn

    @staticmethod
    def _hovedentiteter(ent_reg: er.EntityRegistry) -> dict[str, list[str]]:
        """Enhet -> hovedentitetene (ikke diagnose/innstilling) som følges med på."""
        hoved: dict[str, list[str]] = {}
        for o in ent_reg.entities.values():
            if (
                o.device_id
                and not o.disabled_by
                and not o.hidden_by
                and o.entity_category is None
                and entitetstype(o.domain, None, o.platform, o.translation_key) is not None
            ):
                hoved.setdefault(o.device_id, []).append(o.entity_id)
        return hoved

    def _enhet_nede(self, hovedentiteter: list[str] | None) -> bool:
        """Er alle hovedentitetene utilgjengelige? Uten hovedentiteter: ja."""
        for entity_id in hovedentiteter or ():
            tilstand = self.hass.states.get(entity_id)
            if tilstand is not None and tilstand.state != STATE_UNAVAILABLE:
                return False
        return True

    @staticmethod
    def _navn(tilstand: State, oppforing: er.RegistryEntry) -> str:
        if tilstand.name and tilstand.name != tilstand.entity_id:
            return tilstand.name
        return oppforing.name or oppforing.original_name or tilstand.entity_id

    def _adresse(self, enhet_id: str | None) -> str | None:
        """Adressen Uptime Kuma sjekker, hvis den finnes som sensor."""
        if not enhet_id:
            return None
        for o in er.async_entries_for_device(er.async_get(self.hass), enhet_id):
            if o.entity_id.endswith(("_monitored_url", "_monitored_hostname")):
                tilstand = self.hass.states.get(o.entity_id)
                if tilstand and tilstand.state not in (STATE_UNAVAILABLE, "unknown", ""):
                    return tilstand.state
        return None

    # --- Varsling ------------------------------------------------------------------

    @property
    def i_oppstart(self) -> bool:
        return self.oppstart_til is not None and dt_util.now() < self.oppstart_til

    def _mottakere(self) -> list[str]:
        """Bare de valgte. Enhetsvakten sender aldri til alle."""
        return list(self.oppsett.mottakere)

    @property
    def mangler_mottakere(self) -> bool:
        return self.oppsett.pa and not self.oppsett.mottakere

    async def async_sjekk(self, na: datetime | None = None) -> None:
        """Skann, send det som skal sendes straks, fjern det som er rettet."""
        async with self._las:
            await self._async_sjekk(na or dt_util.now())

    async def _async_sjekk(self, na: datetime) -> None:
        try:
            self.skann(na)
            if self.oppsett.pa and not self.i_oppstart and not self.mangler_mottakere:
                await self._async_straks(na)
                samle = self.oppsett.samle_tid
                if (
                    self.oppsett.samle_pa
                    and (na.hour, na.minute) == (samle.hour, samle.minute)
                    and not self._samlet_i_dag(na)
                ):
                    await self._async_samlemelding(na, alle=False)
            elif (not self.oppsett.pa or self.mangler_mottakere) and self.lager.varslet:
                await self._async_fjern_alle()
            if not self.i_oppstart:
                self._rydd_alarmliste()
        except Exception:  # noqa: BLE001 - én feil skal ikke stoppe vakten
            _LOGGER.exception("Enhetsvakten feilet")
        self._si_fra()

    def _til_alarmlista(self, gruppe: Gruppe, tag: str) -> None:
        """En feil som er varslet før (f.eks. før alarmlista fantes, eller som info),
        men som mangler i lista: legg den inn uten å sende push på nytt."""
        prioritet = self.oppsett.prioritet[gruppe.kategori]
        rad_id = slugify(tag)
        liste = self.manager.alarmliste
        if prioritet not in LISTE_PRIORITETER or rad_id in liste.rader:
            return
        tittel, melding = straksmelding(gruppe)
        liste.meld(
            rad_id,
            prioritet=prioritet,
            melding=melding,
            tittel=tittel,
            kilde=KILDE_ENHETSVAKT,
            folges=True,
            url=f"/config/devices/device/{gruppe.enhet_id}" if gruppe.enhet_id else PANEL_STI,
        )

    def _rydd_alarmliste(self) -> None:
        """Rader fra enhetsvakten som ikke lenger er varslet (f.eks. vakten er slått av)."""
        varslet = {slugify(v["tag"]) for v in self.lager.varslet.values()}
        liste = self.manager.alarmliste
        for rad_id, rad in list(liste.rader.items()):
            if rad.get("kilde") == KILDE_ENHETSVAKT and rad.get("aktiv") and rad_id not in varslet:
                liste.til_normal(rad_id)

    def _samlet_i_dag(self, na: datetime) -> bool:
        """Er dagens samlemelding allerede sendt (f.eks. to sjekker samme minutt)?"""
        sist = dt_util.parse_datetime(self.lager.sist_samle or "")
        if sist is None:
            return False
        tid = self.oppsett.samle_tid
        planlagt = na.replace(hour=tid.hour, minute=tid.minute, second=0, microsecond=0)
        return sist >= planlagt

    async def _async_straks(self, na: datetime) -> None:
        o = self.oppsett
        aktuelle = {
            g.nokkel: g
            for g in grupper(
                f for f in self.funn.values()
                if o.modus[f.kategori] == EV_STRAKS and klar(f, o, na)
            )
        }
        varslet = self.lager.varslet
        # Rettet, ignorert eller ikke lenger «straks»: fjern fra telefonene.
        for nokkel in [n for n in varslet if n not in aktuelle]:
            await self._async_fjern(nokkel)
        nye: dict[str, list[Gruppe]] = {}
        for nokkel, gruppe in aktuelle.items():
            tidligere = varslet.get(nokkel)
            if tidligere and set(gruppe.entiteter) <= set(tidligere["entiteter"]):
                if set(gruppe.entiteter) != set(tidligere["entiteter"]):
                    tidligere["entiteter"] = gruppe.entiteter
                    self.lager.lagre()
                self._til_alarmlista(gruppe, tidligere["tag"])
                continue
            nye.setdefault(gruppe.kategori, []).append(gruppe)
        for kategori, liste in nye.items():
            if len(liste) > EV_MANGE:
                await self._async_send_mange(kategori, liste)
            else:
                for gruppe in liste:
                    await self._async_send(gruppe)

    async def _async_send_mange(self, kategori: str, liste: list[Gruppe]) -> None:
        """Mange nye feil av samme type på én gang (f.eks. Zigbee nede): ett varsel."""
        tittel, melding = mangemelding(kategori, liste)
        tag = f"tts_soner_ev_mange_{kategori}"
        svar = await self.manager.async_varsle(
            melding,
            self.oppsett.prioritet[kategori],
            varsle_tts=False,
            tale=False,
            mottakere=self._mottakere(),
            lagre=self.oppsett.lagre,
            tag=tag,
            tittel=tittel,
            url=PANEL_STI,
            knapper=[{"tittel": "Åpne Enhetsvakt", "uri": PANEL_STI}],
            alarm_id=tag,
            kilde=KILDE_ENHETSVAKT,
            folges=True,
        )
        for gruppe in liste:
            self.lager.varslet[gruppe.nokkel] = {
                "entiteter": gruppe.entiteter,
                "tag": tag,
                "mottakere": list(svar.get("push") or []),
                "kategori": kategori,
                "tid": na_iso(),
            }
        self.lager.lagre()

    async def _async_send(self, gruppe: Gruppe) -> None:
        if gruppe.kategori == EV_TJENESTE:
            gruppe.detalj = self._adresse(gruppe.enhet_id)
        tittel, melding = straksmelding(gruppe)
        tag = f"tts_soner_ev_{slugify(gruppe.nokkel)}"
        url = f"/config/devices/device/{gruppe.enhet_id}" if gruppe.enhet_id else None
        knapper: list[dict[str, Any]] = []
        if url:
            knapper.append({"tittel": "Åpne enheten", "uri": url})
        knapper.append(
            {
                "tittel": "Ignorer",
                "handling": f"{DOMAIN}.{TJENESTE_EV_IGNORER}",
                "data": {"entity_id": gruppe.entiteter},
            }
        )
        svar = await self.manager.async_varsle(
            melding,
            self.oppsett.prioritet[gruppe.kategori],
            varsle_tts=False,
            tale=False,
            mottakere=self._mottakere(),
            lagre=self.oppsett.lagre,
            tag=tag,
            tittel=tittel,
            url=url or PANEL_STI,
            knapper=knapper,
            alarm_id=tag,
            kilde=KILDE_ENHETSVAKT,
            folges=True,
        )
        self.lager.varslet[gruppe.nokkel] = {
            "entiteter": gruppe.entiteter,
            "tag": tag,
            "mottakere": list(svar.get("push") or []),
            "kategori": gruppe.kategori,
            "tid": na_iso(),
        }
        self.lager.lagre()

    async def _async_fjern(self, nokkel: str) -> None:
        varsel = self.lager.varslet.pop(nokkel, None)
        self.lager.lagre()
        # Et felles varsel for mange feil fjernes først når alle er rettet.
        if varsel and any(v["tag"] == varsel["tag"] for v in self.lager.varslet.values()):
            return
        if varsel:
            # Feilen er rettet: lyseblå i alarmlista til noen kvitterer.
            self.manager.alarmliste.til_normal(slugify(varsel["tag"]))
        if varsel and varsel.get("mottakere"):
            await self.manager._async_fjern_push(varsel["mottakere"], varsel["tag"])  # noqa: SLF001

    async def _async_fjern_alle(self) -> None:
        for nokkel in list(self.lager.varslet):
            await self._async_fjern(nokkel)

    async def async_samlemelding(
        self, na: datetime | None = None, alle: bool = False
    ) -> dict[str, Any]:
        """Send én melding med nye feil. `alle`: ta med alt, også det som er rapportert før."""
        async with self._las:
            na = na or dt_util.now()
            if self.sist_skannet is None:
                self.skann(na)
            return await self._async_samlemelding(na, alle)

    async def _async_samlemelding(self, na: datetime, alle: bool) -> dict[str, Any]:
        o = self.oppsett
        if not o.mottakere:
            return {"sendt": False, "nye": 0, "fortsatt": 0, "grunn": "ingen_mottakere"}
        kandidater = [
            f for f in self.funn.values()
            if o.modus[f.kategori] == EV_DAGLIG and klar(f, o, na)
        ]
        rapportert = set(self.lager.rapportert)
        nye = kandidater if alle else [f for f in kandidater if f.entity_id not in rapportert]
        self.lager.sist_samle = na.isoformat(timespec="seconds")
        if not nye:
            self.lager.lagre()
            return {"sendt": False, "nye": 0, "fortsatt": len(kandidater)}
        nye_grupper = grupper(nye)
        nye_ider = {f.entity_id for f in nye}
        fortsatt = len(grupper(f for f in kandidater if f.entity_id not in nye_ider))
        tittel, melding = samlemelding(nye_grupper, fortsatt)
        await self.manager.async_varsle(
            melding,
            hoyeste_prioritet(o.prioritet[g.kategori] for g in nye_grupper),
            varsle_tts=False,
            tale=False,
            mottakere=self._mottakere(),
            lagre=self.oppsett.lagre,
            tag=SAMLE_TAG,
            tittel=tittel,
            url=PANEL_STI,
            knapper=[{"tittel": "Åpne Enhetsvakt", "uri": PANEL_STI}],
            alarmliste=False,  # En rapport, ikke en feil. Feilene står i Enhetsvakt.
        )
        self.lager.data["rapportert"] = sorted(rapportert | {f.entity_id for f in nye})
        self.lager.lagre()
        return {"sendt": True, "nye": len(nye_grupper), "fortsatt": fortsatt}

    # --- Ignorer ---------------------------------------------------------------------

    async def async_ignorer(
        self,
        entity_ids: Iterable[str] = (),
        enheter: Iterable[str] = (),
        omrader: Iterable[str] = (),
        integrasjoner: Iterable[str] = (),
    ) -> dict[str, list[str]]:
        """Legg i unntakslistene. Varsler om dem fjernes fra telefonene."""
        entry = self.manager.entry
        nye_opt = dict(entry.options)
        lagt_til: dict[str, list[str]] = {}
        for nokkel, verdier in (
            (CONF_EV_UNNTAK, entity_ids),
            (CONF_EV_UNNTAK_ENHETER, enheter),
            (CONF_EV_UNNTAK_OMRADER, omrader),
            (CONF_EV_UNNTAK_INTEGRASJONER, integrasjoner),
        ):
            liste = list(nye_opt.get(nokkel) or [])
            nye = [v for v in dict.fromkeys(verdier) if v and v not in liste]
            if nye:
                nye_opt[nokkel] = liste + nye
                lagt_til[nokkel] = nye
        if lagt_til:
            self.hass.config_entries.async_update_entry(entry, options=nye_opt)
        return lagt_til

    def _integrasjonsnavn(self, plattform: str | None) -> str | None:
        if not plattform:
            return None
        try:
            return async_get_loaded_integration(self.hass, plattform).name
        except Exception:  # noqa: BLE001 - ukjent eller ikke lastet: bruk domenet
            return plattform

    # --- Status til siden og sensoren -------------------------------------------------

    def neste_samlemelding(self) -> str | None:
        o = self.oppsett
        if not (o.pa and o.samle_pa) or not any(m == EV_DAGLIG for m in o.modus.values()):
            return None
        na = dt_util.now()
        neste = na.replace(
            hour=o.samle_tid.hour, minute=o.samle_tid.minute, second=0, microsecond=0
        )
        if neste <= na:
            neste += timedelta(days=1)
        return neste.isoformat(timespec="minutes")

    def status(self) -> dict[str, Any]:
        o = self.oppsett
        na = dt_util.now()
        enh_reg = dr.async_get(self.hass)
        om_reg = ar.async_get(self.hass)
        rapportert = set(self.lager.rapportert)
        ut_grupper = []
        for g in self.grupper:
            modus = o.modus[g.kategori]
            ut_grupper.append(
                {
                    "nokkel": g.nokkel,
                    "kategori": g.kategori,
                    "modus": modus,
                    "enhet": g.enhet,
                    "enhet_id": g.enhet_id,
                    "rom": g.rom,
                    "omrade_id": g.omrade_id,
                    "plattform": g.plattform,
                    "integrasjon": self._integrasjonsnavn(g.plattform),
                    "siden": g.siden.isoformat(timespec="seconds"),
                    "klar": any(klar(f, o, na) for f in g.funn),
                    "varslet": g.nokkel in self.lager.varslet
                    or (modus == EV_DAGLIG and all(f.entity_id in rapportert for f in g.funn)),
                    "entiteter": [
                        {"entity_id": f.entity_id, "navn": kort_navn(f.navn, g.enhet),
                         "tilstand": f.tilstand}
                        for f in sorted(g.funn, key=lambda f: f.navn.lower())
                    ],
                }
            )
        return {
            "pa": o.pa,
            "i_oppstart": self.i_oppstart,
            "oppstart_til": self.oppstart_til.isoformat(timespec="seconds")
            if self.oppstart_til else None,
            "sist_skannet": self.sist_skannet.isoformat(timespec="seconds")
            if self.sist_skannet else None,
            "sist_samle": self.lager.sist_samle,
            "neste_samle": self.neste_samlemelding(),
            "grupper": ut_grupper,
            "mangler_mottakere": self.mangler_mottakere,
            "ignorert": sorted(o.unntak),
            "ignorert_enheter": [
                {"id": e, "navn": (d.name_by_user or d.name) if (d := enh_reg.async_get(e)) else e}
                for e in sorted(o.unntak_enheter)
            ],
            "ignorert_omrader": [
                {"id": a, "navn": om.name if (om := om_reg.async_get_area(a)) else a}
                for a in sorted(o.unntak_omrader)
            ],
            "ignorert_integrasjoner": [
                {"id": i, "navn": self._integrasjonsnavn(i)} for i in sorted(o.unntak_integrasjoner)
            ],
        }

    def antall(self) -> dict[str, int]:
        """Antall enheter med feil per kategori (bare kategorier som ikke er slått av)."""
        ut = dict.fromkeys(EV_KATEGORIER, 0)
        for g in self.grupper:
            if self.oppsett.modus[g.kategori] != EV_AV:
                ut[g.kategori] += 1
        return ut

    @callback
    def _si_fra(self) -> None:
        """Oppdater sensoren og siden bare når noe faktisk er endret."""
        status = (
            self.oppsett.pa,
            tuple((g.nokkel, tuple(g.entiteter)) for g in self.grupper),
            tuple(sorted(self.lager.varslet)),
            self.i_oppstart,
        )
        if status != self._sist_status:
            self._sist_status = status
            self.manager.oppdatert()
