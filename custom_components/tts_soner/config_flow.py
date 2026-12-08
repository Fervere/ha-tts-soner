"""Oppsett av TTS-soner: hvilke høyttalere har hvilken rolle."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    TextSelector,
)

from .const import (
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
    NAVN,
    STANDARD_CHIME_ADVARSEL,
    STANDARD_CHIME_ALARM,
    STANDARD_CHIME_ALARM_SLUTT,
    STANDARD_CHIME_INFO,
    STANDARD_TTS_PLATFORM,
)

_FLERE = EntitySelector(EntitySelectorConfig(domain="media_player", multiple=True))
_EN = EntitySelector(EntitySelectorConfig(domain="media_player"))
_SOVN = EntitySelector(
    EntitySelectorConfig(domain=["binary_sensor", "input_boolean", "switch"])
)

SKJEMA = vol.Schema(
    {
        vol.Optional(CONF_FELLES, default=[]): _FLERE,
        vol.Optional(CONF_BABYROM, default=[]): _FLERE,
        vol.Optional(CONF_GJESTEROM, default=[]): _FLERE,
        vol.Optional(CONF_TESTHOYTTALER): _EN,
        vol.Optional(CONF_SOVN_SENSOR): _SOVN,
        vol.Required(CONF_TTS_PLATFORM, default=STANDARD_TTS_PLATFORM): TextSelector(),
        vol.Required(CONF_CHIME_INFO, default=STANDARD_CHIME_INFO): TextSelector(),
        vol.Required(
            CONF_CHIME_ADVARSEL, default=STANDARD_CHIME_ADVARSEL
        ): TextSelector(),
        vol.Required(CONF_CHIME_ALARM, default=STANDARD_CHIME_ALARM): TextSelector(),
        vol.Required(
            CONF_CHIME_ALARM_SLUTT, default=STANDARD_CHIME_ALARM_SLUTT
        ): TextSelector(),
    }
)


def _valider(svar: dict[str, Any]) -> dict[str, str]:
    """Sjekk at hver høyttaler bare har én rolle, og at minst én er valgt."""
    roller = [svar.get(CONF_FELLES, []), svar.get(CONF_BABYROM, []),
              svar.get(CONF_GJESTEROM, [])]
    alle = [e for liste in roller for e in liste]
    if not alle:
        return {"base": "ingen_hoyttalere"}
    if len(alle) != len(set(alle)):
        return {"base": "duplikat"}
    return {}


class TtsSonerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Førstegangsoppsett."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        feil: dict[str, str] = {}
        if user_input is not None:
            feil = _valider(user_input)
            if not feil:
                return self.async_create_entry(title=NAVN, data={}, options=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SKJEMA, user_input or {}),
            errors=feil,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TtsSonerOptionsFlow()


class TtsSonerOptionsFlow(OptionsFlow):
    """Endre roller og avspillingsvalg senere."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        feil: dict[str, str] = {}
        if user_input is not None:
            feil = _valider(user_input)
            if not feil:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                SKJEMA, user_input or dict(self.config_entry.options)
            ),
            errors=feil,
        )
