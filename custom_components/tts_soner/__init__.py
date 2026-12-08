"""TTS-soner: bestemmer hvilke høyttalere som får spille TTS-varsler."""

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

from .const import ATTR_MESSAGE, ATTR_PRIORITET, DOMAIN, TJENESTE_SAY
from .logic import PRIORITET_INFO, PRIORITETER
from .manager import TtsSonerManager

PLATFORMS: list[Platform] = [
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.TIME,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type TtsSonerConfigEntry = ConfigEntry[TtsSonerManager]

SAY_SKJEMA = vol.Schema(
    {
        vol.Required(ATTR_MESSAGE): cv.string,
        vol.Optional(ATTR_PRIORITET, default=PRIORITET_INFO): vol.In(PRIORITETER),
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registrer handlingen tts_soner.say."""

    async def _say(call: ServiceCall) -> ServiceResponse:
        entries = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED
        ]
        if not entries:
            raise ServiceValidationError("TTS-soner er ikke satt opp")
        manager: TtsSonerManager = entries[0].runtime_data
        return await manager.async_say(
            call.data[ATTR_MESSAGE], call.data[ATTR_PRIORITET]
        )

    hass.services.async_register(
        DOMAIN,
        TJENESTE_SAY,
        _say,
        schema=SAY_SKJEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> bool:
    entry.runtime_data = TtsSonerManager(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_last_pa_nytt))
    return True


async def _last_pa_nytt(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> None:
    """Oppsettet er endret: last integrasjonen på nytt."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: TtsSonerConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
