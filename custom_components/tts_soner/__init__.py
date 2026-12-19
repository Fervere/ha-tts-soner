"""TTS-soner: varsler på mobil og høyttalere, med regler for hvor og hvor høyt."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_ALARM_HOYTTALERE,
    ATTR_ALARM_ID,
    ATTR_ALARMLISTE,
    ATTR_ENTITET,
    ATTR_NORMAL_TILSTAND,
    ATTR_ANTALL,
    ATTR_BILDE,
    ATTR_GJENTA_HVERT,
    ATTR_KNAPPER,
    ATTR_KVITTERING,
    ATTR_MAKS_VARIGHET,
    ATTR_SIDEN,
    ATTR_SOK,
    ATTR_UNDERTITTEL,
    ATTR_URL,
    ATTR_IGNORER_SOVN,
    ATTR_LAGRE,
    ATTR_MESSAGE,
    ATTR_MOTTAKERE,
    ATTR_PRIORITET,
    ATTR_PUSH,
    ATTR_TALE,
    ATTR_TAG,
    ATTR_TITTEL,
    ATTR_TTS_MELDING,
    ATTR_VARSLE_TTS,
    ATTR_VENT,
    DOMAIN,
    TJENESTE_EV_IGNORER,
    TJENESTE_EV_SAMLE,
    TJENESTE_HENT_LOGG,
    TJENESTE_KVITTER,
    TJENESTE_NORMAL,
    TJENESTE_SAY,
    TJENESTE_STILLE,
    TJENESTE_VARSLE,
)
from .alarmliste import AlarmListe
from .lagring import AktiveAlarmer, EnhetsvaktLager, NattKo, VarselLogg
from .logic import ALARM_MODUSER, PRIORITET_INFO, PRIORITETER
from .manager import TtsSonerManager
from .statistikk import Avspillinger
from .panel import (
    async_fjern_panel_hvis_ubrukt,
    async_setup_panel,
    async_setup_websocket,
)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CALENDAR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.TIME,
    Platform.SENSOR,
    Platform.TODO,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type TtsSonerConfigEntry = ConfigEntry[TtsSonerManager]

_PRIORITET = vol.All(vol.Lower, vol.In(PRIORITETER))

SAY_SKJEMA = vol.Schema(
    {
        vol.Required(ATTR_MESSAGE): cv.string,
        vol.Optional(ATTR_PRIORITET, default=PRIORITET_INFO): _PRIORITET,
        vol.Optional(ATTR_IGNORER_SOVN, default=False): cv.boolean,
        vol.Optional(ATTR_VENT, default=False): cv.boolean,
    }
)

VARSLE_SKJEMA = vol.Schema(
    {
        vol.Required(ATTR_MESSAGE): cv.string,
        vol.Optional(ATTR_PRIORITET, default=PRIORITET_INFO): _PRIORITET,
        vol.Optional(ATTR_VARSLE_TTS, default=False): cv.boolean,
        vol.Optional(ATTR_TALE, default=True): cv.boolean,
        vol.Optional(ATTR_TTS_MELDING): vol.Any(None, cv.string),
        vol.Optional(ATTR_PUSH, default=True): cv.boolean,
        vol.Optional(ATTR_MOTTAKERE): vol.Any(None, cv.ensure_list_csv),
        vol.Optional(ATTR_LAGRE, default=True): cv.boolean,
        vol.Optional(ATTR_TAG): vol.Any(None, cv.string),
        vol.Optional(ATTR_TITTEL): vol.Any(None, cv.string),
        vol.Optional(ATTR_IGNORER_SOVN, default=False): cv.boolean,
        vol.Optional(ATTR_UNDERTITTEL): vol.Any(None, cv.string),
        vol.Optional(ATTR_BILDE): vol.Any(None, cv.string),
        vol.Optional(ATTR_URL): vol.Any(None, cv.string),
        vol.Optional(ATTR_KNAPPER): vol.Any(None, [vol.Any(cv.string, dict)]),
        vol.Optional(ATTR_KVITTERING, default=False): cv.boolean,
        vol.Optional(ATTR_ALARM_ID): vol.Any(None, cv.string),
        vol.Optional(ATTR_GJENTA_HVERT): vol.Any(None, vol.Coerce(float)),
        vol.Optional(ATTR_MAKS_VARIGHET): vol.Any(None, vol.Coerce(float)),
        vol.Optional(ATTR_ALARM_HOYTTALERE): vol.Any(None, vol.In(ALARM_MODUSER)),
        vol.Optional(ATTR_ALARMLISTE, default=True): cv.boolean,
        vol.Optional(ATTR_ENTITET): vol.Any(None, cv.entity_id),
        vol.Optional(ATTR_NORMAL_TILSTAND): vol.Any(None, cv.string),
    }
)

KVITTER_SKJEMA = vol.Schema({vol.Optional(ATTR_ALARM_ID): vol.Any(None, cv.string)})

NORMAL_SKJEMA = vol.Schema({vol.Required(ATTR_ALARM_ID): cv.string})

STILLE_SKJEMA = vol.Schema(
    {
        vol.Optional(ATTR_ALARM_ID): vol.Any(None, cv.string),
        vol.Optional("minutter"): vol.Any(None, vol.Coerce(float)),
    }
)

HENT_LOGG_SKJEMA = vol.Schema(
    {
        vol.Optional(ATTR_PRIORITET): vol.Any(
            None, vol.All(cv.ensure_list, [_PRIORITET])
        ),
        vol.Optional(ATTR_ANTALL, default=50): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=1000)
        ),
        vol.Optional(ATTR_SIDEN): vol.Any(None, cv.datetime),
        vol.Optional(ATTR_SOK): vol.Any(None, cv.string),
    }
)


EV_IGNORER_SKJEMA = vol.All(
    vol.Schema(
        {
            vol.Optional("entity_id", default=[]): cv.entity_ids,
            vol.Optional("device_id", default=[]): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("area_id", default=[]): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("integrasjon", default=[]): vol.All(cv.ensure_list, [cv.string]),
        }
    ),
    vol.Any(
        vol.Schema({vol.Required("entity_id"): vol.Length(min=1)}, extra=vol.ALLOW_EXTRA),
        vol.Schema({vol.Required("device_id"): vol.Length(min=1)}, extra=vol.ALLOW_EXTRA),
        vol.Schema({vol.Required("area_id"): vol.Length(min=1)}, extra=vol.ALLOW_EXTRA),
        vol.Schema({vol.Required("integrasjon"): vol.Length(min=1)}, extra=vol.ALLOW_EXTRA),
        msg="Velg minst én entitet, enhet, område eller integrasjon",
    ),
)

EV_SAMLE_SKJEMA = vol.Schema({vol.Optional("alle", default=False): cv.boolean})


def _manager(hass: HomeAssistant) -> TtsSonerManager:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError("TTS-soner er ikke satt opp")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registrer handlingene og websocket-kommandoene til siden."""
    async_setup_websocket(hass)

    async def _say(call: ServiceCall) -> ServiceResponse:
        return await _manager(hass).async_say(
            call.data[ATTR_MESSAGE],
            call.data[ATTR_PRIORITET],
            ignorer_sovn=call.data[ATTR_IGNORER_SOVN],
            vent=call.data[ATTR_VENT],
        )

    async def _varsle(call: ServiceCall) -> ServiceResponse:
        d = call.data
        return await _manager(hass).async_varsle(
            d[ATTR_MESSAGE],
            d[ATTR_PRIORITET],
            varsle_tts=d[ATTR_VARSLE_TTS],
            tale=d[ATTR_TALE],
            tts_melding=d.get(ATTR_TTS_MELDING),
            push=d[ATTR_PUSH],
            mottakere=d.get(ATTR_MOTTAKERE),
            lagre=d[ATTR_LAGRE],
            tag=d.get(ATTR_TAG),
            tittel=d.get(ATTR_TITTEL),
            ignorer_sovn=d[ATTR_IGNORER_SOVN],
            undertittel=d.get(ATTR_UNDERTITTEL),
            bilde=d.get(ATTR_BILDE),
            url=d.get(ATTR_URL),
            knapper=d.get(ATTR_KNAPPER),
            kvittering=d[ATTR_KVITTERING],
            alarm_id=d.get(ATTR_ALARM_ID),
            gjenta_hvert=d.get(ATTR_GJENTA_HVERT),
            maks_varighet=d.get(ATTR_MAKS_VARIGHET),
            alarm_hoyttalere=d.get(ATTR_ALARM_HOYTTALERE),
            alarmliste=d[ATTR_ALARMLISTE],
            entitet=d.get(ATTR_ENTITET),
            normal_tilstand=d.get(ATTR_NORMAL_TILSTAND),
        )

    async def _kvitter(call: ServiceCall) -> ServiceResponse:
        ider = await _manager(hass).async_kvitter(call.data.get(ATTR_ALARM_ID))
        return {"kvittert": ider}

    async def _normal(call: ServiceCall) -> ServiceResponse:
        return {"normal": _manager(hass).async_normal(call.data[ATTR_ALARM_ID])}

    async def _stille(call: ServiceCall) -> ServiceResponse:
        ider = await _manager(hass).async_stille(
            call.data.get(ATTR_ALARM_ID), call.data.get("minutter")
        )
        return {"stilnet": ider}

    async def _hent_logg(call: ServiceCall) -> ServiceResponse:
        d = call.data
        siden = d.get(ATTR_SIDEN)
        if siden is not None and siden.tzinfo is None:
            siden = dt_util.as_local(siden)
        varsler = _manager(hass).logg.sok(
            prioriteter=d.get(ATTR_PRIORITET),
            antall=d[ATTR_ANTALL],
            siden=siden,
            tekst=d.get(ATTR_SOK),
        )
        return {"antall": len(varsler), "varsler": varsler}

    async def _ev_ignorer(call: ServiceCall) -> ServiceResponse:
        nye = await _manager(hass).enhetsvakt.async_ignorer(
            call.data["entity_id"], call.data["device_id"], call.data["area_id"],
            call.data["integrasjon"],
        )
        return {"ignorert": nye}

    async def _ev_samle(call: ServiceCall) -> ServiceResponse:
        return await _manager(hass).enhetsvakt.async_samlemelding(alle=call.data["alle"])

    for navn, funksjon, skjema in (
        (TJENESTE_SAY, _say, SAY_SKJEMA),
        (TJENESTE_EV_IGNORER, _ev_ignorer, EV_IGNORER_SKJEMA),
        (TJENESTE_EV_SAMLE, _ev_samle, EV_SAMLE_SKJEMA),
        (TJENESTE_VARSLE, _varsle, VARSLE_SKJEMA),
        (TJENESTE_KVITTER, _kvitter, KVITTER_SKJEMA),
        (TJENESTE_STILLE, _stille, STILLE_SKJEMA),
        (TJENESTE_NORMAL, _normal, NORMAL_SKJEMA),
    ):
        hass.services.async_register(
            DOMAIN,
            navn,
            funksjon,
            schema=skjema,
            supports_response=SupportsResponse.OPTIONAL,
        )
    hass.services.async_register(
        DOMAIN,
        TJENESTE_HENT_LOGG,
        _hent_logg,
        schema=HENT_LOGG_SKJEMA,
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> bool:
    entry.runtime_data = TtsSonerManager(hass, entry)
    await entry.runtime_data.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    integrasjon = await async_get_integration(hass, DOMAIN)
    await async_setup_panel(hass, str(integrasjon.version))
    entry.async_on_unload(entry.add_update_listener(_last_pa_nytt))
    return True


async def _last_pa_nytt(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> None:
    """Oppsettet er endret. Små endringer brukes med en gang, ellers lastes integrasjonen på nytt."""
    if entry.runtime_data.oppdater_direkte(dict(entry.options)):
        return
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> bool:
    lastet_ut = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    # Siden i menyen blir stående når integrasjonen bare lastes på nytt (f.eks.
    # etter Lagre). Å fjerne og legge den til igjen mens noen ser på den, får
    # nettleseren (særlig Firefox) til å feile. Den fjernes når integrasjonen
    # deaktiveres eller slettes.
    if lastet_ut and entry.disabled_by is not None:
        async_fjern_panel_hvis_ubrukt(hass)
    return lastet_ut


async def async_remove_entry(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> None:
    """Integrasjonen er slettet: fjern siden, lagret nattkø, logg, alarmer,
    alarmliste, statistikk og enhetsvakt."""
    async_fjern_panel_hvis_ubrukt(hass)
    await NattKo(hass, entry.entry_id).async_slett_fil()
    await VarselLogg(hass, entry.entry_id, 0).async_slett_fil()
    await AktiveAlarmer(hass, entry.entry_id).async_slett_fil()
    await EnhetsvaktLager(hass, entry.entry_id).async_slett_fil()
    await AlarmListe(hass, entry.entry_id).async_slett_fil()
    await Avspillinger(hass, entry.entry_id, 0).async_slett_fil()
