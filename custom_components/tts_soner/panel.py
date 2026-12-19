"""Egen side i menyen («Varsling») og websocket-API for den.

Bygd på samme måte som Effektstyring: én JavaScript-fil uten avhengigheter,
som leser levende verdier fra hass.states og resten fra websocket.
"""

from __future__ import annotations

from datetime import timedelta
import json
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    selector,
)
from homeassistant.util import dt as dt_util

from .config_flow import (
    ALARM_SKJEMA,
    AUTOMATIKK_SKJEMA,
    ENHETSVAKT_SKJEMA,
    HOYTTALER_SKJEMA,
    JUL_SKJEMA,
    LOGG_SKJEMA,
    LYD_SKJEMA,
    NATT_SKJEMA,
    VOLUM_SKJEMA,
    _med_gamle_sovn,
    _valider_hoyttalere,
)
from .const import (
    CHIME_LYDER,
    CONF_CHIME_ADVARSEL,
    CONF_CHIME_ALARM,
    CONF_CHIME_ALARM_SLUTT,
    CONF_CHIME_INFO,
    CONF_BABYROM,
    CONF_SOVEROM,
    CONF_LEGGEMODUS,
    CONF_EKSTRA,
    CONF_EV_MOTTAKERE,
    CONF_INFO_VOLUM,
    CONF_EV_PA,
    CONF_FELLES,
    CONF_GRUPPE_MEDLEMMER,
    CONF_GRUPPER,
    CONF_GJESTEROM,
    CONF_MOTTAKERE,
    CONF_SOVN_MODUS,
    CONF_SOVN_SENSOR,
    CONF_SOVN_SENSORER,
    CONF_TESTHOYTTALER,
    CONF_TESTHOYTTALERE,
    DOMAIN,
    LOGG_MAKS,
)
from .logic import PRIORITETER
from .statistikk import oppsummer
from .push import plattform

_LOGGER = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).parent / "frontend"
PANEL_FIL = "tts-soner-panel.js"
PANEL_URL = "varsling"
PANEL_KOMPONENT = "tts-soner-panel"
STATISK_URL = "/tts_soner_static"
_NOKKEL = f"{DOMAIN}_panel"

ROLLE_NOKLER = (CONF_FELLES, CONF_SOVEROM, CONF_BABYROM, CONF_GJESTEROM, CONF_EKSTRA)
CHIME_NOKLER = (CONF_CHIME_INFO, CONF_CHIME_ADVARSEL, CONF_CHIME_ALARM, CONF_CHIME_ALARM_SLUTT)
# Lydene som faktisk er installert med Chime TTS (fylles ved oppstart).
CHIME_VALG: list[str] = []

# Seksjonene i Innstillinger-fanen. Høyttalerrollene har egen fane.
SEKSJONER: list[tuple[str, vol.Schema, list[str] | None]] = [
    ("sovn", HOYTTALER_SKJEMA, [CONF_SOVN_SENSORER, CONF_SOVN_MODUS, CONF_LEGGEMODUS]),
    ("gruppe", HOYTTALER_SKJEMA, [f for p in zip(CONF_GRUPPER, CONF_GRUPPE_MEDLEMMER, strict=True) for f in p]),
    ("automatikk", AUTOMATIKK_SKJEMA, None),
    ("volum", VOLUM_SKJEMA, None),
    ("natt", NATT_SKJEMA, None),
    ("alarm", ALARM_SKJEMA, None),
    ("lyd", LYD_SKJEMA, None),
    ("logg", LOGG_SKJEMA, None),
    ("jul", JUL_SKJEMA, None),
    # Vises i egen fane, «Enhetsvakt».
    ("enhetsvakt", ENHETSVAKT_SKJEMA, None),
]
ALLE_SKJEMA = (
    HOYTTALER_SKJEMA, AUTOMATIKK_SKJEMA, NATT_SKJEMA, ALARM_SKJEMA, LYD_SKJEMA, VOLUM_SKJEMA,
    LOGG_SKJEMA, ENHETSVAKT_SKJEMA, JUL_SKJEMA,
)
MOTTAKER_NOKLER = (CONF_MOTTAKERE, CONF_EV_MOTTAKERE)


async def async_setup_panel(hass: HomeAssistant, versjon: str) -> None:
    """Registrer filen og siden én gang."""
    if "frontend" not in hass.config.components or hass.http is None:
        _LOGGER.debug("Frontend ikke lastet: siden i menyen registreres ikke")
        return
    if not CHIME_VALG:
        CHIME_VALG.extend(await hass.async_add_executor_job(_finn_chime_lyder, hass))
    tilstand = hass.data.setdefault(_NOKKEL, {"statisk": False, "panel": False})
    if not tilstand["statisk"]:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATISK_URL, str(FRONTEND_DIR), cache_headers=False)]
        )
        tilstand["statisk"] = True
    if not tilstand["panel"]:
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL,
            webcomponent_name=PANEL_KOMPONENT,
            sidebar_title="Varsling",
            sidebar_icon="mdi:bullhorn",
            module_url=f"{STATISK_URL}/{PANEL_FIL}?v={versjon}",
            require_admin=False,
        )
        tilstand["panel"] = True


def _finn_chime_lyder(hass: HomeAssistant) -> list[str]:
    """Lydene i Chime TTS sin mappe, ellers lista vi kjenner."""
    mappe = Path(hass.config.path("custom_components", "chime_tts", "mp3s"))
    try:
        lyder = sorted(f.stem for f in mappe.glob("*.mp3"))
    except OSError:
        lyder = []
    return lyder or list(CHIME_LYDER)


@callback
def async_fjern_panel_hvis_ubrukt(hass: HomeAssistant) -> None:
    """Fjern siden når ingen oppsett er lastet."""
    tilstand = hass.data.get(_NOKKEL)
    if not tilstand or not tilstand["panel"]:
        return
    if any(
        e.state is ConfigEntryState.LOADED
        for e in hass.config_entries.async_entries(DOMAIN)
    ):
        return
    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    tilstand["panel"] = False


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_info)
    websocket_api.async_register_command(hass, ws_logg)
    websocket_api.async_register_command(hass, ws_slett_varsler)
    websocket_api.async_register_command(hass, ws_lagre)
    websocket_api.async_register_command(hass, ws_statistikk)
    websocket_api.async_register_command(hass, ws_prov)


# --- Tekster fra oversettelsesfilen ---------------------------------------------


def _les_tekster() -> dict[str, Any]:
    fil = Path(__file__).parent / "translations" / "nb.json"
    return json.loads(fil.read_text(encoding="utf-8"))


async def _tekster(hass: HomeAssistant) -> dict[str, Any]:
    lager = hass.data.setdefault(f"{DOMAIN}_tekster", {})
    if "nb" not in lager:
        lager["nb"] = await hass.async_add_executor_job(_les_tekster)
    return lager["nb"]


# --- Felt ------------------------------------------------------------------------


def _alle_felt() -> dict[str, Any]:
    """Nøkkel -> selector for alt som kan endres fra siden."""
    ut: dict[str, Any] = {}
    for skjema in ALLE_SKJEMA:
        for nokkel, felt in skjema.schema.items():
            ut[str(nokkel)] = felt
    ut[CONF_MOTTAKERE] = None  # Egen liste, se _mottakere.
    ut[CONF_EV_MOTTAKERE] = None  # Likeså.
    ut[CONF_TESTHOYTTALER] = selector.EntitySelector(
        selector.EntitySelectorConfig(domain="media_player")
    )
    return ut


def _valgfri(nokkel: str) -> bool:
    for skjema in ALLE_SKJEMA:
        for k in skjema.schema:
            if str(k) == nokkel:
                return isinstance(k, vol.Optional) and not isinstance(k, vol.Required)
    return True


def _standard(nokkel: str) -> Any:
    for skjema in ALLE_SKJEMA:
        for k in skjema.schema:
            if str(k) == nokkel and k.default is not vol.UNDEFINED:
                return k.default()
    return None


def _beskriv(nokkel: str, felt: Any, tekster: dict[str, Any]) -> dict[str, Any]:
    steg = tekster.get("options", {}).get("step", {})
    navn = beskrivelse = None
    for s in steg.values():
        navn = navn or s.get("data", {}).get(nokkel)
        beskrivelse = beskrivelse or s.get("data_description", {}).get(nokkel)
    ut: dict[str, Any] = {"key": nokkel, "label": navn or nokkel, "help": beskrivelse}
    if isinstance(felt, selector.BooleanSelector):
        ut.update(type="boolean")
    elif isinstance(felt, selector.NumberSelector):
        c = felt.config
        ut.update(type="number", min=c.get("min"), max=c.get("max"),
                  step=c.get("step"), unit=c.get("unit_of_measurement", ""))
    elif isinstance(felt, selector.SelectSelector):
        c = felt.config
        valg = [o if isinstance(o, str) else o["value"] for o in c["options"]]
        if nokkel in CHIME_NOKLER:
            valg = CHIME_VALG or valg
            ut["custom"] = True
        etiketter = (
            tekster.get("selector", {}).get(c.get("translation_key") or "", {})
            .get("options", {})
        )
        ut.update(type="multi" if c.get("multiple") else "select", options=valg,
                  labels={v: etiketter.get(v, v) for v in valg})
    elif isinstance(felt, selector.TimeSelector):
        ut.update(type="time")
    elif isinstance(felt, selector.TextSelector) and felt.config.get("multiline"):
        ut.update(type="textarea")
    elif isinstance(felt, selector.EntitySelector):
        domene = felt.config.get("domain")
        ut.update(type="entities" if felt.config.get("multiple") else "entity",
                  domain=domene if isinstance(domene, list) else [domene] if domene else [],
                  exclude=list(felt.config.get("exclude_entities") or []))
    else:
        ut.update(type="text")
    return ut


def _valider_info_volum(verdi: Any) -> dict[str, int] | None:
    """{entity_id: 0–100}. Tom verdi for en høyttaler = bruk rollevolumet."""
    if verdi in (None, "", {}):
        return None
    if not isinstance(verdi, dict):
        raise vol.Invalid("Info-volum må være en liste over høyttalere")
    ut: dict[str, int] = {}
    for entity_id, niva in verdi.items():
        if niva in (None, ""):
            continue
        entity_id = cv.entity_id(entity_id)
        try:
            tall = float(str(niva).replace(",", "."))
        except ValueError as err:
            raise vol.Invalid(f"Ugyldig volum for {entity_id}") from err
        if not 0 <= tall <= 100:
            raise vol.Invalid("Volumet må være mellom 0 og 100")
        ut[entity_id] = round(tall)
    return ut or None


def _valider(nokkel: str, verdi: Any) -> Any:
    if nokkel == CONF_INFO_VOLUM:
        return _valider_info_volum(verdi)
    felt = _alle_felt()
    if nokkel not in felt:
        raise vol.Invalid(f"Ukjent innstilling: {nokkel}")
    if nokkel in MOTTAKER_NOKLER:
        if not isinstance(verdi, list):
            raise vol.Invalid("Mottakere må være en liste")
        return [
            str(m).split(".", 1)[1] if str(m).startswith("notify.") else str(m)
            for m in verdi if str(m).strip()
        ]
    if verdi in ("", None) and _valgfri(nokkel):
        return None
    if isinstance(felt[nokkel], selector.NumberSelector) and isinstance(verdi, str):
        verdi = verdi.replace(",", ".").strip()
    resultat = felt[nokkel](verdi)
    if isinstance(felt[nokkel], selector.TextSelector):
        resultat = str(resultat).strip()
    return resultat


# --- Oppslag ---------------------------------------------------------------------


def _entry(hass: HomeAssistant, entry_id: str | None) -> ConfigEntry | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and entry_id in (None, entry.entry_id):
            return entry
    return None


def _omrade(hass: HomeAssistant, entity_id: str) -> str | None:
    oppforing = er.async_get(hass).async_get(entity_id)
    if oppforing is None:
        return None
    omrade_id = oppforing.area_id
    if not omrade_id and oppforing.device_id:
        if enhet := dr.async_get(hass).async_get(oppforing.device_id):
            omrade_id = enhet.area_id
    if omrade_id and (omrade := ar.async_get(hass).async_get_area(omrade_id)):
        return omrade.name
    return None


def _hoyttalere(hass: HomeAssistant, manager: Any) -> list[dict[str, Any]]:
    register = er.async_get(hass)
    i_bruk = set(manager.alle_entiteter())
    ut = []
    sett: set[str] = set()
    for tilstand in hass.states.async_all("media_player"):
        oppforing = register.async_get(tilstand.entity_id)
        # Skjulte vises bare hvis de er i bruk, så de kan tas ut igjen.
        if oppforing and oppforing.hidden and tilstand.entity_id not in i_bruk:
            continue
        sett.add(tilstand.entity_id)
        ut.append(
            {
                "entity_id": tilstand.entity_id,
                "navn": manager.vennlig_navn(tilstand.entity_id),
                "omrade": _omrade(hass, tilstand.entity_id),
                "tilstand": tilstand.state,
                "plattform": oppforing.platform if oppforing else None,
                "borte": False,
            }
        )
    # Høyttalere i oppsettet som ikke finnes lenger (slettet, deaktivert eller nytt navn).
    for entity_id in sorted(i_bruk - sett):
        ut.append(
            {
                "entity_id": entity_id,
                "navn": manager.vennlig_navn(entity_id),
                "omrade": None,
                "tilstand": "borte",
                "plattform": None,
                "borte": True,
            }
        )
    return sorted(
        ut,
        key=lambda h: (not h["borte"], (h["omrade"] or "~").lower(), h["navn"].lower()),
    )


def _mottakere(hass: HomeAssistant, valgte: list[str]) -> list[dict[str, Any]]:
    tjenester = set(hass.services.async_services_for_domain("notify"))
    tjenester -= {"notify", "send_message", "persistent_notification"}
    alle = sorted(tjenester | set(valgte), key=lambda t: (not t.startswith("mobile_app_"), t))
    return [
        {
            "id": t,
            "os": plattform(hass, t),
            "mobil": t.startswith("mobile_app_"),
            "finnes": t in tjenester,
        }
        for t in alle
    ]


def _entiteter(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str]:
    prefiks = f"{entry.entry_id}_"
    return {
        o.unique_id.removeprefix(prefiks): o.entity_id
        for o in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if o.unique_id.startswith(prefiks) and not o.disabled
    }


# --- Kommandoer ------------------------------------------------------------------


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/info", vol.Optional("entry_id"): str}
)
@websocket_api.async_response
async def ws_info(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Alt siden trenger som ikke står i tilstandene."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None:
        # Finnes oppsettet, men lastes på nytt akkurat nå? Da prøver siden igjen.
        laster = any(
            e.state
            in (
                ConfigEntryState.NOT_LOADED,
                ConfigEntryState.SETUP_IN_PROGRESS,
                ConfigEntryState.UNLOAD_IN_PROGRESS,
            )
            and e.disabled_by is None
            for e in hass.config_entries.async_entries(DOMAIN)
        )
        connection.send_result(msg["id"], {"entry": None, "reloading": laster})
        return
    manager = entry.runtime_data
    tekster = await _tekster(hass)
    oppsett = _med_gamle_sovn(dict(entry.options))
    felt = _alle_felt()

    seksjoner = []
    for navn, skjema, bare in SEKSJONER:
        nokler = [str(k) for k in skjema.schema if bare is None or str(k) in bare]
        seksjoner.append(
            {"name": navn, "fields": [_beskriv(k, felt[k], tekster) for k in nokler]}
        )
    verdier = {
        k: oppsett.get(k, _standard(k))
        for k in felt
        if k not in MOTTAKER_NOKLER
    }
    for k in MOTTAKER_NOKLER:
        verdier[k] = list(oppsett.get(k, []))
    verdier[CONF_INFO_VOLUM] = dict(oppsett.get(CONF_INFO_VOLUM) or {})

    plan = manager.plan()
    connection.send_result(
        msg["id"],
        {
            "entry": {
                "entry_id": entry.entry_id,
                "entities": _entiteter(hass, entry),
                "values": verdier,
                "sections": seksjoner,
                "speakers": _hoyttalere(hass, manager),
                "recipients": _mottakere(
                    hass, [*verdier[CONF_MOTTAKERE], *verdier[CONF_EV_MOTTAKERE]]
                ),
                "watch": manager.enhetsvakt.status(),
                "plan": {
                    "modus": plan.modus,
                    "grunn": plan.grunn,
                    "detaljer": [
                        {**d.som_dict(), "navn": manager.vennlig_navn(d.entity_id)}
                        for d in plan.detaljer
                    ],
                },
                "alarms": list(manager.alarmer.alarmer.values()),
                "alarm_list": manager.alarmliste.liste(),
                "alarm_history": manager.alarmliste.historikk(300),
                "night_queue": manager.nattko.elementer,
                "missing": manager.borte(),
                "sleeping": manager.sovende(),
                "asleep": manager.sover(),
                "playing": manager.spiller_na,
                "queue": manager.antall_i_ko,
            }
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/logg",
        vol.Optional("entry_id"): str,
        vol.Optional("prioritet"): [vol.In(PRIORITETER)],
        vol.Optional("sok"): str,
        vol.Optional("dager"): vol.Coerce(float),
        vol.Optional("antall", default=100): vol.All(vol.Coerce(int), vol.Range(1, LOGG_MAKS)),
    }
)
@callback
def ws_logg(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Søk i varselloggen."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "TTS-soner er ikke satt opp")
        return
    siden = (
        dt_util.now() - timedelta(days=msg["dager"]) if msg.get("dager") else None
    )
    varsler = entry.runtime_data.logg.sok(
        prioriteter=msg.get("prioritet") or None,
        antall=msg["antall"],
        siden=siden,
        tekst=msg.get("sok"),
    )
    connection.send_result(msg["id"], {"varsler": varsler})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/slett_varsler",
        vol.Optional("entry_id"): str,
        vol.Required("ider"): [str],
    }
)
@websocket_api.require_admin
@callback
def ws_slett_varsler(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Slett varsler fra loggen (også fra kalenderne og «Siste varsel»)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "TTS-soner er ikke satt opp")
        return
    manager = entry.runtime_data
    slettet = manager.logg.slett(msg["ider"])
    manager.oppdatert()
    connection.send_result(msg["id"], {"slettet": slettet})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/lagre",
        vol.Optional("entry_id"): str,
        vol.Required("endringer"): dict,
    }
)
@websocket_api.require_admin
@callback
def ws_lagre(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Lagre innstillinger fra siden, med samme regler som oppsettet."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "TTS-soner er ikke satt opp")
        return
    nye = dict(entry.options)
    try:
        for nokkel, verdi in msg["endringer"].items():
            gyldig = _valider(nokkel, verdi)
            if gyldig is None:
                nye.pop(nokkel, None)
            else:
                nye[nokkel] = gyldig
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return

    if CONF_SOVN_SENSORER in msg["endringer"]:
        nye.pop(CONF_SOVN_SENSOR, None)
    if CONF_TESTHOYTTALERE in msg["endringer"]:
        nye.pop(CONF_TESTHOYTTALER, None)
    if any(k in msg["endringer"] for k in ROLLE_NOKLER):
        if feil := _valider_hoyttalere(nye):
            tekst = {
                "duplikat": "En høyttaler kan bare ha én rolle.",
                "ingen_hoyttalere": "Velg minst én høyttaler.",
            }.get(feil["base"], feil["base"])
            connection.send_error(msg["id"], "invalid_format", tekst)
            return
    if nye.get(CONF_EV_PA) and not nye.get(CONF_EV_MOTTAKERE):
        connection.send_error(
            msg["id"], "invalid_format",
            "Velg minst én mottaker før enhetsvakten slås på.",
        )
        return

    hass.config_entries.async_update_entry(entry, options=nye)
    connection.send_result(msg["id"], {"ok": True})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/statistikk",
        vol.Optional("entry_id"): str,
        vol.Optional("dager", default=7): vol.All(vol.Coerce(int), vol.Range(1, 366)),
        vol.Optional("nullstill", default=False): bool,
        vol.Optional("prioritet"): [vol.In(PRIORITETER)],
    }
)
@callback
def ws_statistikk(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Hvor ofte og hvor raskt det spilles, per høyttaler og stemme."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "TTS-soner er ikke satt opp")
        return
    manager = entry.runtime_data
    if msg["nullstill"]:
        if not connection.user.is_admin:
            connection.send_error(
                msg["id"], websocket_api.ERR_UNAUTHORIZED,
                "Bare administratorer kan nullstille statistikken",
            )
            return
        manager.statistikk.nullstill()
    avspillinger = manager.statistikk.elementer
    navn = {
        e: manager.vennlig_navn(e)
        for rad in avspillinger for e in (rad.get("hoyttalere") or {})
    }
    connection.send_result(
        msg["id"],
        oppsummer(
            avspillinger, manager.logg.elementer, msg["dager"], navn,
            prioriteter=msg.get("prioritet") or None,
        ),
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/prov",
        vol.Optional("entry_id"): str,
        vol.Required("entity_id"): str,
        vol.Optional("prioritet", default="info"): vol.In(PRIORITETER),
        vol.Optional("melding"): str,
        vol.Optional("motor"): str,
        vol.Optional("sprak"): vol.Any(str, None),
        vol.Optional("stemme"): vol.Any(str, None),
        vol.Optional("chime"): vol.Any(str, None),
        vol.Optional("tempo"): vol.Any(vol.All(vol.Coerce(float), vol.Range(10, 500)), None),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_prov(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Spill en prøve med valgt stemme eller lyd på én høyttaler."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "TTS-soner er ikke satt opp")
        return
    try:
        svar = await entry.runtime_data.async_prov(
            msg["entity_id"],
            prioritet=msg["prioritet"],
            melding=msg.get("melding"),
            motor=msg.get("motor"),
            sprak=msg.get("sprak"),
            stemme=msg.get("stemme"),
            chime=msg.get("chime"),
            tempo=msg.get("tempo"),
        )
    except Exception as err:  # noqa: BLE001 - vis feilen på siden
        connection.send_error(msg["id"], "feilet", str(err) or type(err).__name__)
        return
    connection.send_result(msg["id"], svar)
