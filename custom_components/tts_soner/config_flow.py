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
    AreaSelector,
    AreaSelectorConfig,
    BooleanSelector,
    DeviceSelector,
    DeviceSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TimeSelector,
)

from .logic import (
    ALARM_ALLE,
    ALARM_AV,
    ALARM_REGLER,
    ALARM_VALGTE,
    NATT_PRIORITETER,
    NATT_ROLLER,
    NATT_SPILL,
    NATT_STANDARD,
    NATT_STILLE,
    PRIORITET_ADVARSEL,
    PRIORITET_ALARM,
    PRIORITET_INFO,
    STANDARD_TALE_MAKS,
    natt_nokkel,
)
from .const import (
    CONF_JUL_AGENT,
    CONF_JUL_INSTRUKS,
    CONF_JUL_PRIORITETER,
    CONF_JUL_SEKUNDER,
    STANDARD_JUL_INSTRUKS,
    STANDARD_JUL_PRIORITETER,
    STANDARD_JUL_SEKUNDER,
    CONF_BRANN_SENSORER,
    CONF_EKSTRA_SPILL,
    CONF_TALE_MAKS,
    CONF_TALE_MAKS_ALARM,
    STANDARD_TALE_MAKS_ALARM,
    EKSTRA_ALLE,
    EKSTRA_VALG,
    CHIME_LYDER,
    CONF_PAUSE_FOR,
    CONF_RESERVE_DIREKTE,
    CONF_RESERVE_SEKUNDER,
    CONF_RESERVE_SPRAK,
    CONF_RESERVE_STEMME,
    CONF_RESERVE_VED_FEIL,
    CONF_SENK_MUSIKK,
    CONF_ADVARSEL_SPILL,
    CONF_MAKS_VOLUM,
    CONF_TEMPO_ADVARSEL,
    CONF_TEMPO_ALARM,
    CONF_TEMPO_INFO,
    CONF_TTS_RESERVE,
    STANDARD_PAUSE_FOR,
    STANDARD_RESERVE_SEKUNDER,
    TEMPO,
    ALARM_SPILL_ALLTID,
    ALARM_SPILL_MED_TTS,
    CONF_ALARM_GJENTA,
    CONF_ALARM_LISTE,
    CONF_BABY_AV_MIN,
    CONF_BABY_PA_MIN,
    CONF_BABY_SENSORER,
    CONF_DAGTID_KILDE,
    CONF_BORTE_PERSONER,
    CONF_GJESTER_ENTITET,
    CONF_HJEMKOMST,
    CONF_HJEMKOMST_VENT,
    CONF_HJEMKOMST_RESERVE,
    STANDARD_HJEMKOMST_RESERVE,
    STANDARD_HJEMKOMST_VENT,
    CONF_HJEMME_TEGN,
    DAGTID_BEGGE,
    DAGTID_SOVN,
    DAGTID_TID,
    STANDARD_BABY_AV_MIN,
    STANDARD_BABY_PA_MIN,
    CONF_ALARM_MODUS,
    CONF_ALARM_PAUSE,
    CONF_ALARM_SPILL,
    CONF_KVITTER_GJENTA,
    CONF_KVITTER_MAKS,
    CONF_LOGG_DAGER,
    CONF_SOVN_MODUS,
    CONF_LEGGEMODUS,
    LEGG_FELLES,
    LEGG_DELVIS,
    CONF_SOVN_SENSORER,
    CONF_STILLE_MIN,
    SOVN_ALLE,
    SOVN_NOEN,
    STANDARD_KVITTER_GJENTA,
    STANDARD_KVITTER_MAKS,
    STANDARD_LOGG_DAGER,
    STANDARD_STILLE_MIN,
    CONF_BABYROM,
    CONF_SOVEROM,
    CONF_CHIME_ADVARSEL,
    CONF_CHIME_ALARM,
    CONF_CHIME_ALARM_SLUTT,
    CONF_CHIME_INFO,
    CONF_EKSTRA,
    CONF_EV_LAGRE,
    CONF_EV_MODUS,
    CONF_EV_MOTTAKERE,
    CONF_EV_PA,
    CONF_EV_PRIORITET,
    STANDARD_EV_PRIORITET,
    CONF_EV_SAMLE_PA,
    CONF_EV_SAMLE_TID,
    CONF_EV_UNNTAK,
    CONF_EV_UNNTAK_ENHETER,
    CONF_EV_UNNTAK_INTEGRASJONER,
    CONF_EV_UNNTAK_OMRADER,
    CONF_EV_UTEN_ENHET,
    CONF_EV_VENT,
    EV_KATEGORIER,
    EV_MODUSER,
    STANDARD_EV_MODUS,
    STANDARD_EV_SAMLE_TID,
    STANDARD_EV_VENT,
    CONF_FELLES,
    CONF_GRUPPE_MEDLEMMER,
    CONF_GRUPPER,
    CONF_GJESTEROM,
    CONF_MOTTAKERE,
    CONF_SOVN_SENSOR,
    CONF_SPRAK,
    CONF_STEMME,
    CONF_TESTHOYTTALER,
    CONF_TESTHOYTTALERE,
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
    EntitySelectorConfig(
        domain=["binary_sensor", "input_boolean", "switch", "sensor"], multiple=True
    )
)


def _valg(nokkel: str, verdier: list[str]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(options=verdier, translation_key=nokkel)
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
        **{
            felt: valg
            for gruppe, medlemmer in zip(CONF_GRUPPER, CONF_GRUPPE_MEDLEMMER, strict=True)
            for felt, valg in ((vol.Optional(gruppe), _EN), (vol.Optional(medlemmer), _FLERE))
        },
        vol.Optional(CONF_SOVEROM, default=[]): _FLERE,
        vol.Optional(CONF_BABYROM, default=[]): _FLERE,
        vol.Optional(CONF_GJESTEROM, default=[]): _FLERE,
        vol.Optional(CONF_EKSTRA, default=[]): _FLERE,
        vol.Optional(CONF_TESTHOYTTALERE, default=[]): _FLERE,
        vol.Optional(CONF_SOVN_SENSORER, default=[]): _SOVN,
        vol.Required(CONF_SOVN_MODUS, default=SOVN_NOEN): _valg(
            CONF_SOVN_MODUS, [SOVN_NOEN, SOVN_ALLE]
        ),
        vol.Required(CONF_LEGGEMODUS, default=LEGG_FELLES): _valg(
            CONF_LEGGEMODUS, [LEGG_FELLES, LEGG_DELVIS]
        ),
    }
)

# Natteregler: per rom, om info og advarsel spilles om natta (alarm går alltid ut).
NATT_SKJEMA = vol.Schema(
    {
        vol.Required(natt_nokkel(rom, prioritet), default=NATT_STANDARD[rom][prioritet]): _valg(
            "natt_regel", [NATT_SPILL, NATT_STILLE]
        )
        for rom in NATT_ROLLER
        for prioritet in NATT_PRIORITETER
    }
)

ALARM_SKJEMA = vol.Schema(
    {
        vol.Required(CONF_ALARM_SPILL, default=ALARM_SPILL_ALLTID): _valg(
            CONF_ALARM_SPILL, [ALARM_SPILL_ALLTID, ALARM_SPILL_MED_TTS]
        ),
        vol.Required(CONF_ALARM_MODUS, default=ALARM_ALLE): _valg(
            CONF_ALARM_MODUS, [ALARM_ALLE, ALARM_REGLER, ALARM_VALGTE, ALARM_AV]
        ),
        vol.Optional(CONF_ALARM_LISTE, default=[]): _FLERE,
        vol.Required(CONF_ALARM_GJENTA, default=STANDARD_ALARM_GJENTA): _tall(0, 5, 1),
        vol.Required(CONF_ALARM_PAUSE, default=STANDARD_ALARM_PAUSE): _tall(
            0, 5000, 100, "ms"
        ),
        vol.Required(CONF_TALE_MAKS_ALARM, default=STANDARD_TALE_MAKS_ALARM): _tall(
            0, 1000, 10, "tegn"
        ),
        vol.Required(CONF_KVITTER_GJENTA, default=STANDARD_KVITTER_GJENTA): _tall(
            0, 60, 1, "min"
        ),
        vol.Required(CONF_KVITTER_MAKS, default=STANDARD_KVITTER_MAKS): _tall(
            0, 1440, 5, "min"
        ),
        vol.Required(CONF_STILLE_MIN, default=STANDARD_STILLE_MIN): _tall(
            1, 240, 1, "min"
        ),
        vol.Optional(CONF_BRANN_SENSORER, default=[]): EntitySelector(
            EntitySelectorConfig(domain="binary_sensor", multiple=True)
        ),
    }
)

AUTOMATIKK_SKJEMA = vol.Schema(
    {
        vol.Optional(CONF_BABY_SENSORER, default=[]): EntitySelector(
            EntitySelectorConfig(
                domain=["binary_sensor", "input_boolean", "switch", "sensor"],
                multiple=True,
            )
        ),
        vol.Required(CONF_BABY_PA_MIN, default=STANDARD_BABY_PA_MIN): _tall(
            0, 60, 1, "min"
        ),
        vol.Required(CONF_BABY_AV_MIN, default=STANDARD_BABY_AV_MIN): _tall(
            0, 120, 1, "min"
        ),
        vol.Optional(CONF_GJESTER_ENTITET): EntitySelector(
            EntitySelectorConfig(domain=["input_boolean", "switch", "binary_sensor"])
        ),
        vol.Optional(CONF_BORTE_PERSONER, default=[]): EntitySelector(
            EntitySelectorConfig(domain="person", multiple=True)
        ),
        vol.Optional(CONF_HJEMME_TEGN, default=[]): EntitySelector(
            EntitySelectorConfig(
                # device_tracker: f.eks. BLE (Bermuda, ESPresense) som sier «home».
                domain=["input_boolean", "switch", "binary_sensor", "device_tracker"],
                multiple=True,
            )
        ),
        vol.Optional(CONF_HJEMKOMST, default=[]): EntitySelector(
            EntitySelectorConfig(domain="binary_sensor", multiple=True)
        ),
        vol.Required(CONF_HJEMKOMST_VENT, default=STANDARD_HJEMKOMST_VENT): _tall(
            0, 10, 0.5, "min"
        ),
        vol.Required(CONF_HJEMKOMST_RESERVE, default=STANDARD_HJEMKOMST_RESERVE): _tall(
            1, 120, 1, "min"
        ),
        vol.Required(CONF_DAGTID_KILDE, default=DAGTID_TID): _valg(
            CONF_DAGTID_KILDE, [DAGTID_TID, DAGTID_SOVN, DAGTID_BEGGE]
        ),
    }
)

VOLUM_SKJEMA = vol.Schema(
    {
        vol.Required(nokkel, default=100): _tall(0, 100, 5, "%")
        for nokkel in CONF_MAKS_VOLUM.values()
    }
)

LOGG_SKJEMA = vol.Schema(
    {
        vol.Required(CONF_LOGG_DAGER, default=STANDARD_LOGG_DAGER): _tall(
            1, 730, 1, "dager"
        ),
    }
)

_PRIORITET_VALG = SelectSelector(
    SelectSelectorConfig(
        options=[PRIORITET_INFO, PRIORITET_ADVARSEL, PRIORITET_ALARM],
        translation_key="prioritet",
    )
)

ENHETSVAKT_SKJEMA = vol.Schema(
    {
        vol.Required(CONF_EV_PA, default=False): BooleanSelector(),
        vol.Optional(CONF_EV_MOTTAKERE, default=[]): SelectSelector(
            SelectSelectorConfig(options=[], multiple=True, custom_value=True)
        ),
        vol.Required(CONF_EV_SAMLE_PA, default=True): BooleanSelector(),
        vol.Required(CONF_EV_LAGRE, default=False): BooleanSelector(),
        vol.Required(CONF_EV_SAMLE_TID, default=STANDARD_EV_SAMLE_TID): TimeSelector(),
        **{
            felt: valg
            for k in EV_KATEGORIER
            for felt, valg in (
                (
                    vol.Required(CONF_EV_MODUS[k], default=STANDARD_EV_MODUS[k]),
                    _valg("ev_modus", list(EV_MODUSER)),
                ),
                (vol.Required(CONF_EV_PRIORITET[k], default=STANDARD_EV_PRIORITET[k]), _PRIORITET_VALG),
                (
                    vol.Required(CONF_EV_VENT[k], default=STANDARD_EV_VENT[k]),
                    _tall(0, 1440, 1, "min"),
                ),
            )
        },
        vol.Required(CONF_EV_UTEN_ENHET, default=False): BooleanSelector(),
        vol.Optional(CONF_EV_UNNTAK, default=[]): EntitySelector(
            EntitySelectorConfig(multiple=True)
        ),
        vol.Optional(CONF_EV_UNNTAK_ENHETER, default=[]): DeviceSelector(
            DeviceSelectorConfig(multiple=True)
        ),
        vol.Optional(CONF_EV_UNNTAK_OMRADER, default=[]): AreaSelector(
            AreaSelectorConfig(multiple=True)
        ),
        vol.Optional(CONF_EV_UNNTAK_INTEGRASJONER, default=[]): SelectSelector(
            SelectSelectorConfig(options=[], multiple=True, custom_value=True)
        ),
    }
)

_LYD = SelectSelector(
    SelectSelectorConfig(options=CHIME_LYDER, custom_value=True, sort=True)
)

LYD_SKJEMA = vol.Schema(
    {
        vol.Required(CONF_TTS_PLATFORM, default=STANDARD_TTS_PLATFORM): TextSelector(),
        vol.Optional(CONF_SPRAK): TextSelector(),
        vol.Optional(CONF_STEMME): TextSelector(),
        vol.Optional(CONF_TTS_RESERVE): TextSelector(),
        vol.Optional(CONF_RESERVE_SPRAK): TextSelector(),
        vol.Optional(CONF_RESERVE_STEMME): TextSelector(),
        vol.Required(CONF_RESERVE_VED_FEIL, default=True): BooleanSelector(),
        vol.Required(
            CONF_RESERVE_SEKUNDER, default=STANDARD_RESERVE_SEKUNDER
        ): _tall(0, 30, 1, "s"),
        vol.Optional(CONF_RESERVE_DIREKTE, default=[]): SelectSelector(
            SelectSelectorConfig(
                options=[PRIORITET_INFO, PRIORITET_ADVARSEL, PRIORITET_ALARM],
                multiple=True,
                translation_key="prioritet",
            )
        ),
        vol.Required(CONF_ADVARSEL_SPILL, default=ALARM_SPILL_ALLTID): _valg(
            CONF_ADVARSEL_SPILL, [ALARM_SPILL_ALLTID, ALARM_SPILL_MED_TTS]
        ),
        vol.Required(CONF_EKSTRA_SPILL, default=EKSTRA_ALLE): _valg(
            CONF_EKSTRA_SPILL, list(EKSTRA_VALG)
        ),
        vol.Required(CONF_TALE_MAKS, default=STANDARD_TALE_MAKS): _tall(
            0, 1000, 10, "tegn"
        ),
        vol.Required(CONF_TEMPO_INFO, default=TEMPO["info"]): _tall(50, 200, 5, "%"),
        vol.Required(CONF_TEMPO_ADVARSEL, default=TEMPO["advarsel"]): _tall(50, 200, 5, "%"),
        vol.Required(CONF_TEMPO_ALARM, default=TEMPO["alarm"]): _tall(50, 200, 5, "%"),
        vol.Optional(CONF_TONEHOYDE, default=0): _tall(-12, 12, 1),
        vol.Required(CONF_PAUSE_FOR, default=STANDARD_PAUSE_FOR): _tall(0, 3000, 100, "ms"),
        vol.Required(CONF_SENK_MUSIKK, default=True): BooleanSelector(),
        vol.Required(CONF_CHIME_INFO, default=STANDARD_CHIME_INFO): _LYD,
        vol.Required(CONF_CHIME_ADVARSEL, default=STANDARD_CHIME_ADVARSEL): _LYD,
        vol.Required(CONF_CHIME_ALARM, default=STANDARD_CHIME_ALARM): _LYD,
        vol.Required(CONF_CHIME_ALARM_SLUTT, default=STANDARD_CHIME_ALARM_SLUTT): _LYD,
    }
)

# Julemodus: slås av og på med bryteren «Julemodus». Uten valgt agent brukes
# standard AI-oppgave fra Home Assistant (Innstillinger → System → Generelt).
JUL_SKJEMA = vol.Schema(
    {
        vol.Optional(CONF_JUL_AGENT): EntitySelector(
            EntitySelectorConfig(
                domain=["ai_task", "conversation"],
                # Den innebygde agenten er ingen språkmodell: den styrer huset.
                exclude_entities=["conversation.home_assistant"],
            )
        ),
        vol.Required(CONF_JUL_INSTRUKS, default=STANDARD_JUL_INSTRUKS): TextSelector(
            TextSelectorConfig(multiline=True)
        ),
        vol.Required(CONF_JUL_PRIORITETER, default=STANDARD_JUL_PRIORITETER): SelectSelector(
            SelectSelectorConfig(
                options=[PRIORITET_INFO, PRIORITET_ADVARSEL, PRIORITET_ALARM],
                multiple=True,
                translation_key="prioritet",
            )
        ),
        vol.Required(CONF_JUL_SEKUNDER, default=STANDARD_JUL_SEKUNDER): _tall(1, 60, 1, "s"),
    }
)


def _notify_valg(hass: HomeAssistant, valgte: list[str]) -> list[str]:
    """Notify-handlingene som finnes (mobilappene først), pluss de som er valgt."""
    tjenester = sorted(
        hass.services.async_services_for_domain("notify"),
        key=lambda t: (not t.startswith("mobile_app_"), t),
    )
    valg = [t for t in tjenester if t not in ("notify", "send_message")]
    return valg + [v for v in valgte if v not in valg]


def push_skjema(hass: HomeAssistant, valgte: list[str]) -> vol.Schema:
    """Velg blant notify-handlingene som finnes (mobilappene først)."""
    valg = _notify_valg(hass, valgte)
    return vol.Schema(
        {
            vol.Optional(CONF_MOTTAKERE, default=[]): SelectSelector(
                SelectSelectorConfig(options=valg, multiple=True, custom_value=True)
            ),
        }
    )


def enhetsvakt_skjema(hass: HomeAssistant, valgte: list[str]) -> vol.Schema:
    """Enhetsvakten, med mottakerne som finnes nå å velge blant."""
    valg = _notify_valg(hass, valgte)
    return ENHETSVAKT_SKJEMA.extend(
        {
            vol.Optional(CONF_EV_MOTTAKERE, default=[]): SelectSelector(
                SelectSelectorConfig(options=valg, multiple=True, custom_value=True)
            ),
        }
    )


def _valider_hoyttalere(svar: dict[str, Any]) -> dict[str, str]:
    """Hver høyttaler kan bare ha én rolle, og minst én må være valgt."""
    roller = [
        svar.get(CONF_FELLES, []),
        svar.get(CONF_SOVEROM, []),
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
    if skjema is HOYTTALER_SKJEMA:
        ut.pop(CONF_SOVN_SENSOR, None)  # Gammel enkeltsensor erstattes av lista.
        ut.pop(CONF_TESTHOYTTALER, None)  # Gammel enkelt-testhøyttaler likeså.
    ut.update(nye)
    return ut


def _med_gamle_sovn(oppsett: dict[str, Any]) -> dict[str, Any]:
    """Vis gammel enkelt-søvnsensor og enkelt-testhøyttaler i de nye listene."""
    oppsett = dict(oppsett)
    if gammel_test := oppsett.get(CONF_TESTHOYTTALER):
        tester = list(oppsett.get(CONF_TESTHOYTTALERE, []))
        if gammel_test not in tester:
            oppsett[CONF_TESTHOYTTALERE] = [*tester, gammel_test]
    if gammel := oppsett.get(CONF_SOVN_SENSOR):
        lista = list(oppsett.get(CONF_SOVN_SENSORER, []))
        if gammel not in lista:
            oppsett[CONF_SOVN_SENSORER] = [*lista, gammel]
    return oppsett


class TtsSonerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Førstegangsoppsett: ett klikk. Resten gjøres på siden «Varsling»."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title=NAVN, data={}, options={})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))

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
            step_id="init",
            menu_options=[
                "hoyttalere", "push", "automatikk", "volum", "natt", "lyd", "alarm", "logg",
                "enhetsvakt", "jul",
            ],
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
                HOYTTALER_SKJEMA,
                user_input or _med_gamle_sovn(dict(self.config_entry.options)),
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

    async def async_step_alarm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self._lagre(ALARM_SKJEMA, user_input)
        return self.async_show_form(
            step_id="alarm",
            data_schema=self.add_suggested_values_to_schema(
                ALARM_SKJEMA, dict(self.config_entry.options)
            ),
        )

    async def async_step_volum(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self._lagre(VOLUM_SKJEMA, user_input)
        return self.async_show_form(
            step_id="volum",
            data_schema=self.add_suggested_values_to_schema(
                VOLUM_SKJEMA, dict(self.config_entry.options)
            ),
        )

    async def async_step_natt(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self._lagre(NATT_SKJEMA, user_input)
        return self.async_show_form(
            step_id="natt",
            data_schema=self.add_suggested_values_to_schema(
                NATT_SKJEMA, dict(self.config_entry.options)
            ),
        )

    async def async_step_logg(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self._lagre(LOGG_SKJEMA, user_input)
        return self.async_show_form(
            step_id="logg",
            data_schema=self.add_suggested_values_to_schema(
                LOGG_SKJEMA, dict(self.config_entry.options)
            ),
        )

    async def async_step_automatikk(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self._lagre(AUTOMATIKK_SKJEMA, user_input)
        return self.async_show_form(
            step_id="automatikk",
            data_schema=self.add_suggested_values_to_schema(
                AUTOMATIKK_SKJEMA, dict(self.config_entry.options)
            ),
        )

    async def async_step_enhetsvakt(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        valgte = list(self.config_entry.options.get(CONF_EV_MOTTAKERE, []))
        skjema = enhetsvakt_skjema(self.hass, valgte)
        feil: dict[str, str] = {}
        if user_input is not None:
            svar = dict(user_input)
            svar[CONF_EV_MOTTAKERE] = _rens_mottakere(
                {CONF_MOTTAKERE: svar.get(CONF_EV_MOTTAKERE, [])}
            )[CONF_MOTTAKERE]
            if svar.get(CONF_EV_PA) and not svar[CONF_EV_MOTTAKERE]:
                feil["base"] = "ev_mangler_mottakere"
            else:
                return self._lagre(ENHETSVAKT_SKJEMA, svar)
        return self.async_show_form(
            step_id="enhetsvakt",
            data_schema=self.add_suggested_values_to_schema(
                skjema, {**self.config_entry.options, **(user_input or {})}
            ),
            errors=feil,
        )

    async def async_step_jul(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self._lagre(JUL_SKJEMA, user_input)
        return self.async_show_form(
            step_id="jul",
            data_schema=self.add_suggested_values_to_schema(
                JUL_SKJEMA, dict(self.config_entry.options)
            ),
        )
