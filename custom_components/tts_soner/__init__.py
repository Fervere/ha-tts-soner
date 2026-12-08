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

from .const import (
    ATTR_IGNORER_SOVN,
    ATTR_LAGRE,
    ATTR_MESSAGE,
    ATTR_MOTTAKERE,
    ATTR_PRIORITET,
    ATTR_PUSH,
    ATTR_TAG,
    ATTR_TITTEL,
    ATTR_TTS_MELDING,
    ATTR_VARSLE_TTS,
    ATTR_VENT,
    DOMAIN,
    TJENESTE_SAY,
    TJENESTE_VARSLE,
)
from .logic import PRIORITET_INFO, PRIORITETER
from .manager import NattKo, TtsSonerManager, VarselLogg

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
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
        vol.Optional(ATTR_TTS_MELDING): vol.Any(None, cv.string),
        vol.Optional(ATTR_PUSH, default=True): cv.boolean,
        vol.Optional(ATTR_MOTTAKERE): vol.Any(None, cv.ensure_list_csv),
        vol.Optional(ATTR_LAGRE, default=True): cv.boolean,
        vol.Optional(ATTR_TAG): vol.Any(None, cv.string),
        vol.Optional(ATTR_TITTEL): vol.Any(None, cv.string),
        vol.Optional(ATTR_IGNORER_SOVN, default=False): cv.boolean,
    }
)


def _manager(hass: HomeAssistant) -> TtsSonerManager:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError("TTS-soner er ikke satt opp")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registrer handlingene tts_soner.say og tts_soner.varsle."""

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
            tts_melding=d.get(ATTR_TTS_MELDING),
            push=d[ATTR_PUSH],
            mottakere=d.get(ATTR_MOTTAKERE),
            lagre=d[ATTR_LAGRE],
            tag=d.get(ATTR_TAG),
            tittel=d.get(ATTR_TITTEL),
            ignorer_sovn=d[ATTR_IGNORER_SOVN],
        )

    for navn, funksjon, skjema in (
        (TJENESTE_SAY, _say, SAY_SKJEMA),
        (TJENESTE_VARSLE, _varsle, VARSLE_SKJEMA),
    ):
        hass.services.async_register(
            DOMAIN,
            navn,
            funksjon,
            schema=skjema,
            supports_response=SupportsResponse.OPTIONAL,
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> bool:
    entry.runtime_data = TtsSonerManager(hass, entry)
    await entry.runtime_data.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_last_pa_nytt))
    return True


async def _last_pa_nytt(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> None:
    """Oppsettet er endret: last integrasjonen på nytt."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> None:
    """Integrasjonen er slettet: fjern lagret nattkø og logg."""
    await NattKo(hass, entry.entry_id).async_slett_fil()
    await VarselLogg(hass, entry.entry_id).async_slett_fil()
