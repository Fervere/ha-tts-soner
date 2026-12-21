"""Diagnostikk: last ned fra integrasjonen (⋮ → Last ned diagnostikk) når noe ikke virker."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import TtsSonerConfigEntry
from .const import CONF_BORTE_PERSONER, CONF_EV_MOTTAKERE, CONF_MOTTAKERE

# Telefonnavn og personer sier hvem som bor i huset.
SKJUL = {CONF_MOTTAKERE, CONF_EV_MOTTAKERE, CONF_BORTE_PERSONER, "mottakere"}
# Så mange av de siste avspillingene tas med.
AVSPILLINGER = 30


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TtsSonerConfigEntry
) -> dict[str, Any]:
    manager = entry.runtime_data
    plan = manager.plan()
    alarmer = [
        {k: v for k, v in alarm.items() if k not in ("push", "mottakere")}
        for alarm in manager.alarmer.alarmer.values()
    ]
    return {
        "oppsett": async_redact_data(dict(entry.options), SKJUL),
        "chime_tts": hass.services.has_service("chime_tts", "say"),
        "tilstand": {
            "modus": plan.modus,
            "grunn": plan.grunn,
            "plan": [d.som_dict() for d in plan.detaljer],
            "spiller_na": manager.spiller_na,
            "i_ko": manager.antall_i_ko,
            "i_nattko": len(manager.nattko.elementer),
            "i_gjesterom_ko": len(manager.gjesteko.elementer),
            "sover": manager.sover(),
            "sovende": manager.sovende(),
            "alle_borte": manager.alle_borte(),
            "borte_hoyttalere": manager.borte(),
            "testmodus": manager.tilstand.testmodus,
            "push_av": len(manager.push_av),
        },
        "alarmer": alarmer,
        "alarmliste": manager.alarmliste.antall(),
        "enhetsvakt": manager.enhetsvakt.antall(),
        "brann_aktiv": manager.brannvakt.aktiv,
        # Hvor lang tid talen og avspillingen tok, og feil fra Chime TTS.
        "siste_avspillinger": manager.statistikk.elementer[:AVSPILLINGER],
    }
