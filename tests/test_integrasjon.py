"""Tester integrasjonen inne i en ekte (test-)Home Assistant."""

import asyncio
from datetime import datetime

from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tts_soner.const import DOMAIN

KV = "mobile_app_kv"
SARAH = "mobile_app_sarah"
SONER = ["media_player.kjokken", "media_player.stue",
         "media_player.soverom", "media_player.gjesterom"]
VERKSTED = "media_player.verksted"

OPPSETT = {
    "felles": ["media_player.kjokken", "media_player.stue"],
    "babyrom": ["media_player.soverom"],
    "gjesterom": ["media_player.gjesterom"],
    "ekstra": [VERKSTED],
    "testhoyttaler": "media_player.respeaker",
    "sovn_sensor": "binary_sensor.sover",
    "mottakere": [KV, SARAH],
    "tts_platform": "edge_tts_service_edge_tts",
    "voice": "nb-NO-PernilleNeural",
    "tts_pitch": 0,
    "chime_info": "bright",
    "chime_advarsel": "drumroll",
    "chime_alarm": "dun_dun_dun",
    "chime_alarm_slutt": "error",
    "alarm_gjenta": 2.0,
    "alarm_pause": 1000.0,
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Tillat custom_components i disse testene."""
    yield


@pytest.fixture(autouse=True)
def ingen_pause(monkeypatch):
    monkeypatch.setattr("custom_components.tts_soner.manager.PAUSE_MELLOM", 0)


@pytest.fixture
def chime_kall(hass: HomeAssistant) -> list[ServiceCall]:
    """Falsk chime_tts.say som bare husker kallene."""
    kall: list[ServiceCall] = []

    async def _say(call: ServiceCall) -> None:
        kall.append(call)

    hass.services.async_register("chime_tts", "say", _say)
    return kall


@pytest.fixture
def push_kall(hass: HomeAssistant) -> dict[str, list[ServiceCall]]:
    """Falske mobil-notify-handlinger."""
    kall: dict[str, list[ServiceCall]] = {KV: [], SARAH: []}
    for navn in kall:
        async def _send(call: ServiceCall, navn=navn) -> None:
            kall[navn].append(call)

        hass.services.async_register("notify", navn, _send)
    return kall


async def _sett_opp(hass: HomeAssistant, freezer: FrozenDateTimeFactory,
                    klokke: str, **endre):
    await hass.config.async_set_time_zone("Europe/Oslo")
    freezer.move_to(
        datetime.fromisoformat(f"2026-12-08T{klokke}").replace(
            tzinfo=dt_util.get_time_zone("Europe/Oslo")
        )
    )
    for e in ["kjokken", "stue", "soverom", "gjesterom", "respeaker", "verksted"]:
        hass.states.async_set(f"media_player.{e}", "idle", {"friendly_name": e.title()})
    hass.states.async_set("binary_sensor.sover", "off")
    entry = MockConfigEntry(domain=DOMAIN, title="TTS-soner", data={},
                            options={**OPPSETT, **endre})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def _si(hass, melding="Hei", prioritet="info", vent=True, **ekstra):
    return await hass.services.async_call(
        DOMAIN, "say",
        {"message": melding, "prioritet": prioritet, "vent": vent, **ekstra},
        blocking=True, return_response=True,
    )


async def _varsle(hass, melding="Hei", **felt):
    return await hass.services.async_call(
        DOMAIN, "varsle", {"message": melding, **felt},
        blocking=True, return_response=True,
    )


async def _vent_paa_ko(hass: HomeAssistant) -> None:
    """Vent til køarbeideren er ferdig."""
    manager = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    for _ in range(200):
        await asyncio.sleep(0)
        if not manager.antall_i_ko and manager.spiller_na is None:
            await hass.async_block_till_done()
            return
    raise AssertionError("Køen ble aldri tom")


def _maal(kall: ServiceCall) -> list[str]:
    return sorted(kall.data["entity_id"])


# --- Høyttalere ----------------------------------------------------------------


async def test_entiteter_og_formiddag(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").state == "5"
    assert hass.states.get("sensor.tts_soner_modus").state == "Normal"
    assert hass.states.get("number.tts_soner_volum_babyrom").state == "30.0"
    assert hass.states.get("time.tts_soner_babyrom_til").state == "17:00:00"
    assert hass.states.get("switch.tts_soner_hoyttaler_verksted") is not None
    assert hass.states.get("switch.tts_soner_push_kv") is not None
    assert hass.states.get("button.tts_soner_gjenta_siste") is not None

    svar = await _si(hass)
    assert svar["status"] == "spilt"
    data = chime_kall[0].data
    assert _maal(chime_kall[0]) == sorted(SONER + [VERKSTED])
    assert data["volume_level"] == {
        "media_player.kjokken": 0.4, "media_player.stue": 0.4,
        "media_player.soverom": 0.3, "media_player.gjesterom": 0.4,
        VERKSTED: 0.8,
    }
    assert data["voice"] == "nb-NO-PernilleNeural"
    assert "tts_pitch" not in data and "repeat" not in data


async def test_baby_sover(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.tts_soner_baby_sover"}, blocking=True
    )
    assert hass.states.get("sensor.tts_soner_modus").state == "Baby sover"
    await _si(hass, prioritet="advarsel")
    assert "media_player.soverom" not in chime_kall[0].data["entity_id"]
    assert chime_kall[0].data["volume_level"]["media_player.kjokken"] == 0.25
    assert chime_kall[0].data["chime_path"] == "drumroll"


async def test_natt_og_alarm_med_gjentakelse(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "23:30:00")
    await _si(hass)
    assert _maal(chime_kall[0]) == ["media_player.kjokken", "media_player.stue", VERKSTED]
    await _si(hass, prioritet="alarm")
    alarm = chime_kall[1].data
    assert len(alarm["entity_id"]) == 5
    assert alarm["volume_level"] == 0.9
    assert alarm["repeat"] == 2 and alarm["repeat_delay"] == 1000
    assert alarm["end_chime_path"] == "error"


async def test_hoyttaler_av_og_utilgjengelig(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    for bryter in ("hoyttaler_stue", "hoyttaler_verksted"):
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": f"switch.tts_soner_{bryter}"},
            blocking=True,
        )
    hass.states.async_set("media_player.gjesterom", "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").state == "2"
    await _si(hass)
    assert _maal(chime_kall[0]) == ["media_player.kjokken", "media_player.soverom"]


async def test_uten_chime_tts_gir_feil(hass, freezer):
    await _sett_opp(hass, freezer, "10:00:00")
    with pytest.raises(HomeAssistantError):
        await _si(hass)


async def test_gjenta_siste(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _si(hass, "Posten har kommet")
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.tts_soner_gjenta_siste"}, blocking=True
    )
    await _vent_paa_ko(hass)
    assert [k.data["message"] for k in chime_kall] == ["Posten har kommet"] * 2


# --- Kø og nattkø -------------------------------------------------------------


async def test_nattko_ved_sovn_og_avspilling_ved_oppvaakning(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "06:00:00")
    hass.states.async_set("binary_sensor.sover", "on")
    await hass.async_block_till_done()

    svar = await _si(hass, "Post i postkassa", vent=False)
    assert svar["status"] == "nattko"
    await _vent_paa_ko(hass)
    # Verkstedet får meldingen med en gang, sonene venter.
    assert _maal(chime_kall[0]) == [VERKSTED]
    await _si(hass, "Vaskemaskin ferdig", prioritet="advarsel", vent=False)
    await _vent_paa_ko(hass)
    assert hass.states.get("todo.tts_soner_nattko").state == "2"

    hass.states.async_set("binary_sensor.sover", "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get("todo.tts_soner_nattko").state == "2"

    freezer.move_to(dt_util.now().replace(hour=7, minute=30))
    hass.states.async_set("binary_sensor.sover", "off")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    morgen = chime_kall[2:]
    assert [k.data["message"] for k in morgen] == ["Post i postkassa", "Vaskemaskin ferdig"]
    assert all(VERKSTED not in k.data["entity_id"] for k in morgen)
    assert hass.states.get("todo.tts_soner_nattko").state == "0"


async def test_alarm_gaar_foran_i_koen(hass, freezer):
    await _sett_opp(hass, freezer, "10:00:00")
    spilt: list[str] = []
    slipp = asyncio.Event()

    async def _treg_say(call: ServiceCall) -> None:
        spilt.append(call.data["message"])
        await slipp.wait()

    hass.services.async_register("chime_tts", "say", _treg_say)
    for m in ("en", "to", "tre"):
        await _si(hass, m, vent=False)
    for _ in range(50):
        if spilt:
            break
        await asyncio.sleep(0)
    await _si(hass, "ALARM", prioritet="alarm", vent=False)
    slipp.set()
    await _vent_paa_ko(hass)
    assert spilt == ["en", "ALARM", "to", "tre"]


# --- varsle (erstatter Master) -------------------------------------------------


async def test_varsle_info_push_til_alle_og_bare_verksted(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    svar = await _varsle(hass, "Posten har kommet")
    await _vent_paa_ko(hass)
    assert sorted(svar["push"]) == [KV, SARAH]
    data = push_kall[KV][0].data
    assert data["title"] == "📢 Husvarsel"
    assert data["data"]["ttl"] == 3600
    assert data["data"]["channel"] == "Husvarsel"
    assert data["data"]["push"]["interruption-level"] == "active"
    # Info uten varsle_tts: bare verkstedet leser.
    assert _maal(chime_kall[0]) == [VERKSTED]
    logg = hass.states.get("sensor.tts_soner_siste_varsel")
    assert logg.state == "10:00 - Posten har kommet"
    assert hass.states.get("sensor.tts_soner_sist_varslet").state != "unknown"


async def test_varsle_advarsel_spilles_alltid_med_egen_tekst(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje på badet!", prioritet="advarsel",
                  tts_melding="Vannlekkasje", mottakere=["notify.mobile_app_sarah"])
    await _vent_paa_ko(hass)
    assert push_kall[KV] == []
    sarah = push_kall[SARAH][0].data
    assert sarah["message"] == "Vannlekkasje på badet!"
    assert sarah["data"]["push"]["interruption-level"] == "time-sensitive"
    assert chime_kall[0].data["message"] == "Vannlekkasje"
    assert _maal(chime_kall[0]) == sorted(SONER + [VERKSTED])


async def test_varsle_alarm_kritisk_push(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Røyk!", prioritet="alarm", varsle_tts=True, tag="royk")
    await _vent_paa_ko(hass)
    data = push_kall[SARAH][0].data["data"]
    assert data["push"]["sound"]["critical"] == 1
    assert data["channel"] == "alarm_stream"
    assert data["tag"] == "royk"
    assert chime_kall[0].data["volume_level"] == 0.9


async def test_varsle_push_bryter_av_og_uten_lagring(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.tts_soner_push_kv"}, blocking=True
    )
    svar = await _varsle(hass, "Hemmelig", lagre=False)
    assert svar["push"] == [SARAH]
    assert hass.states.get("sensor.tts_soner_siste_varsel").state == "unknown"
    assert hass.states.get("sensor.tts_soner_sist_varslet").state != "unknown"


async def test_varsle_info_med_tts_nar_du_sover(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "06:00:00")
    hass.states.async_set("binary_sensor.sover", "on")
    await hass.async_block_till_done()
    svar = await _varsle(hass, "Søppel i morgen", varsle_tts=True)
    await _vent_paa_ko(hass)
    assert svar["hoyttalere"]["status"] == "nattko"
    assert _maal(chime_kall[0]) == [VERKSTED]
    assert len(push_kall[KV]) == 1


# --- Oppsett --------------------------------------------------------------------


async def test_oppsett_via_skjema(hass, push_kall):
    for e in ["kjokken", "soverom"]:
        hass.states.async_set(f"media_player.{e}", "idle")
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert res["type"] is FlowResultType.FORM and res["step_id"] == "user"

    res = await hass.config_entries.flow.async_configure(
        res["flow_id"], {"felles": ["media_player.soverom"], "babyrom": ["media_player.soverom"]}
    )
    assert res["errors"] == {"base": "duplikat"}

    res = await hass.config_entries.flow.async_configure(
        res["flow_id"], {"felles": ["media_player.kjokken"], "babyrom": ["media_player.soverom"]}
    )
    assert res["step_id"] == "push"
    res = await hass.config_entries.flow.async_configure(
        res["flow_id"], {"mottakere": ["notify.mobile_app_kv"]}
    )
    assert res["step_id"] == "lyd"
    res = await hass.config_entries.flow.async_configure(res["flow_id"], {})
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert res["options"]["mottakere"] == [KV]
    assert res["options"]["chime_info"] == "bright"


async def test_endre_oppsett_via_meny(hass, freezer, chime_kall, push_kall):
    entry = await _sett_opp(hass, freezer, "10:00:00")
    res = await hass.config_entries.options.async_init(entry.entry_id)
    assert res["type"] is FlowResultType.MENU
    res = await hass.config_entries.options.async_configure(
        res["flow_id"], {"next_step_id": "hoyttalere"}
    )
    nytt = {k: OPPSETT[k] for k in ("felles", "babyrom", "ekstra", "sovn_sensor")}
    res = await hass.config_entries.options.async_configure(res["flow_id"], nytt)
    assert res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "testhoyttaler" not in entry.options  # Tømt felt fjernes.
    assert entry.options["chime_info"] == "bright"  # Andre steg er urørt.
    assert hass.states.get("switch.tts_soner_hoyttaler_gjesterom") is None
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").state == "4"
