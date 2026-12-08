"""Oppsett av TTS-soner: høyttalere, push-mottakere og lyd."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
)

from .const import (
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
    NAVN,
    STANDARD_ALARM_GJENTA,
    STANDARD_ALARM_PAUSE,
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


def _tall(minst: float, mest: float, steg: float, enhet: str | None = None):
    konfig = NumberSelectorConfig(
        min=minst, max=mest, step=steg, mode=NumberSelectorMode.BOX
    )
    if enhet:
        konfig["unit_of_measurement"] = enhet
    return NumberSelector(konfig)


HOYTTALER_SKJEMA = vol.Schema(
    {
        vol.Optional(CONF_FELLES, default=[]): _FLERE,
        vol.Optional(CONF_BABYROM, default=[]): _FLERE,
        vol.Optional(CONF_GJESTEROM, default=[]): _FLERE,
        vol.Optional(CONF_EKSTRA, default=[]): _FLERE,
        vol.Optional(CONF_TESTHOYTTALER): _EN,
        vol.Optional(CONF_SOVN_SENSOR): _SOVN,
    }
)

LYD_SKJEMA = vol.Schema(
    {
        vol.Required(CONF_TTS_PLATFORM, default=STANDARD_TTS_PLATFORM): TextSelector(),
        vol.Optional(CONF_SPRAK): TextSelector(),
        vol.Optional(CONF_STEMME): TextSelector(),
        vol.Optional(CONF_TONEHOYDE, default=0): _tall(-12, 12, 1),
        vol.Required(CONF_CHIME_INFO, default=STANDARD_CHIME_INFO): TextSelector(),
        vol.Required(
            CONF_CHIME_ADVARSEL, default=STANDARD_CHIME_ADVARSEL
        ): TextSelector(),
        vol.Required(CONF_CHIME_ALARM, default=STANDARD_CHIME_ALARM): TextSelector(),
        vol.Required(
            CONF_CHIME_ALARM_SLUTT, default=STANDARD_CHIME_ALARM_SLUTT
        ): TextSelector(),
        vol.Required(CONF_ALARM_GJENTA, default=STANDARD_ALARM_GJENTA): _tall(0, 5, 1),
        vol.Required(CONF_ALARM_PAUSE, default=STANDARD_ALARM_PAUSE): _tall(
            0, 5000, 100, "ms"
        ),
    }
)


def push_skjema(hass: HomeAssistant, valgte: list[str]) -> vol.Schema:
    """Velg blant notify-handlingene som finnes (mobilappene først)."""
    tjenester = sorted(
        hass.services.async_services_for_domain("notify"),
        key=lambda t: (not t.startswith("mobile_app_"), t),
    )
    valg = [t for t in tjenester if t not in ("notify", "send_message")]
    valg += [v for v in valgte if v not in valg]
    return vol.Schema(
        {
            vol.Optional(CONF_MOTTAKERE, default=[]): SelectSelector(
                SelectSelectorConfig(options=valg, multiple=True, custom_value=True)
            ),
        }
    )


def _valider_hoyttalere(svar: dict[str, Any]) -> dict[str, str]:
    """Hver høyttaler kan bare ha én rolle, og minst én må være valgt."""
    roller = [
        svar.get(CONF_FELLES, []),
        svar.get(CONF_BABYROM, []),
        svar.get(CONF_GJESTEROM, []),
        svar.get(CONF_EKSTRA, []),
    ]
    alle = [e for liste in roller for e in liste]
    if not alle:
        return {"base": "ingen_hoyttalere"}
    if len(alle) != len(set(alle)):
        return {"base": "duplikat"}
    return {}


def _rens_mottakere(svar: dict[str, Any]) -> dict[str, Any]:
    svar = dict(svar)
    svar[CONF_MOTTAKERE] = [
        m.split(".", 1)[1] if m.startswith("notify.") else m
        for m in svar.get(CONF_MOTTAKERE, [])
    ]
    return svar


def _flett(
    gamle: dict[str, Any], skjema: vol.Schema, nye: dict[str, Any]
) -> dict[str, Any]:
    """Felter i dette skjemaet som er tømt, fjernes; resten beholdes."""
    ut = dict(gamle)
    for nokkel in skjema.schema:
        ut.pop(str(nokkel), None)
    ut.update(nye)
    return ut


class TtsSonerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Førstegangsoppsett: høyttalere, så push, så lyd."""

    VERSION = 1

    def __init__(self) -> None:
        self._svar: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        feil: dict[str, str] = {}
        if user_input is not None:
            feil = _valider_hoyttalere(user_input)
            if not feil:
                self._svar.update(user_input)
                return await self.async_step_push()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                HOYTTALER_SKJEMA, user_input or {}
            ),
            errors=feil,
        )

    async def async_step_push(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._svar.update(_rens_mottakere(user_input))
            return await self.async_step_lyd()
        return self.async_show_form(
            step_id="push", data_schema=push_skjema(self.hass, [])
        )

    async def async_step_lyd(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._svar.update(user_input)
            return self.async_create_entry(title=NAVN, data={}, options=self._svar)
        return self.async_show_form(step_id="lyd", data_schema=LYD_SKJEMA)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TtsSonerOptionsFlow()


class TtsSonerOptionsFlow(OptionsFlow):
    """Endre oppsettet senere: velg hva du vil endre fra en meny."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init", menu_options=["hoyttalere", "push", "lyd"]
        )

    def _lagre(self, skjema: vol.Schema, svar: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(
            data=_flett(dict(self.config_entry.options), skjema, svar)
        )

    async def async_step_hoyttalere(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        feil: dict[str, str] = {}
        if user_input is not None:
            feil = _valider_hoyttalere(user_input)
            if not feil:
                return self._lagre(HOYTTALER_SKJEMA, user_input)
        return self.async_show_form(
            step_id="hoyttalere",
            data_schema=self.add_suggested_values_to_schema(
                HOYTTALER_SKJEMA, user_input or dict(self.config_entry.options)
            ),
            errors=feil,
        )

    async def async_step_push(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        valgte = list(self.config_entry.options.get(CONF_MOTTAKERE, []))
        skjema = push_skjema(self.hass, valgte)
        if user_input is not None:
            return self._lagre(skjema, _rens_mottakere(user_input))
        return self.async_show_form(
            step_id="push",
            data_schema=self.add_suggested_values_to_schema(
                skjema, {CONF_MOTTAKERE: valgte}
            ),
        )

    async def async_step_lyd(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self._lagre(LYD_SKJEMA, user_input)
        return self.async_show_form(
            step_id="lyd",
            data_schema=self.add_suggested_values_to_schema(
                LYD_SKJEMA, dict(self.config_entry.options)
            ),
        )
