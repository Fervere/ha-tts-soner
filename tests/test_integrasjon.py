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

OPPSETT = {
    "felles": ["media_player.kjokken", "media_player.stue"],
    "babyrom": ["media_player.soverom"],
    "gjesterom": ["media_player.gjesterom"],
    "testhoyttaler": "media_player.respeaker",
    "tts_platform": "edge_tts_service_edge_tts",
    "chime_info": "bright",
    "chime_advarsel": "drumroll",
    "chime_alarm": "dun_dun_dun",
    "chime_alarm_slutt": "error",
    "sovn_sensor": "binary_sensor.sover",
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Tillat custom_components i disse testene."""
    yield


@pytest.fixture
def chime_kall(hass: HomeAssistant) -> list[ServiceCall]:
    """Falsk chime_tts.say som bare husker kallene."""
    kall: list[ServiceCall] = []

    async def _say(call: ServiceCall) -> None:
        kall.append(call)

    hass.services.async_register("chime_tts", "say", _say)
    return kall


async def _sett_opp(hass: HomeAssistant, freezer: FrozenDateTimeFactory, klokke: str):
    await hass.config.async_set_time_zone("Europe/Oslo")
    freezer.move_to(
        datetime.fromisoformat(f"2026-12-08T{klokke}").replace(
            tzinfo=dt_util.get_time_zone("Europe/Oslo")
        )
    )
    for e in ["kjokken", "stue", "soverom", "gjesterom", "respeaker"]:
        hass.states.async_set(f"media_player.{e}", "idle", {"friendly_name": e.title()})
    hass.states.async_set("binary_sensor.sover", "off")
    entry = MockConfigEntry(domain=DOMAIN, title="TTS-soner", data={}, options=OPPSETT)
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


async def test_entiteter_og_formiddag(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").state == "4"
    assert hass.states.get("sensor.tts_soner_modus").state == "Normal"
    assert hass.states.get("switch.tts_soner_baby_sover").state == "off"
    assert hass.states.get("number.tts_soner_volum").state == "40.0"
    assert hass.states.get("time.tts_soner_babyrom_til").state == "17:00:00"
    assert hass.states.get("switch.tts_soner_hoyttaler_kjokken") is not None

    svar = await _si(hass)
    assert svar["status"] == "spilt"
    assert len(chime_kall) == 1
    data = chime_kall[0].data
    assert data["volume_level"] == 0.4
    assert data["chime_path"] == "bright"
    assert sorted(data["entity_id"]) == sorted(
        ["media_player.kjokken", "media_player.stue",
         "media_player.soverom", "media_player.gjesterom"]
    )


async def test_baby_sover(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.tts_soner_baby_sover"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.tts_soner_modus").state == "Baby sover"
    attr = hass.states.get("sensor.tts_soner_aktive_hoyttalere").attributes
    assert "media_player.soverom" not in attr["aktive"]

    svar = await _si(hass, prioritet="advarsel")
    assert "media_player.soverom" not in chime_kall[0].data["entity_id"]
    assert chime_kall[0].data["volume_level"] == 0.25
    assert chime_kall[0].data["chime_path"] == "drumroll"
    assert svar["modus"] == "Baby sover"


async def test_natt_og_alarm(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "23:30:00")
    await _si(hass)
    assert sorted(chime_kall[0].data["entity_id"]) == [
        "media_player.kjokken", "media_player.stue"
    ]
    await _si(hass, prioritet="alarm")
    assert len(chime_kall[1].data["entity_id"]) == 4
    assert chime_kall[1].data["volume_level"] == 0.9
    assert chime_kall[1].data["end_chime_path"] == "error"


async def test_hoyttaler_av_og_utilgjengelig(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await hass.services.async_call(
        "switch", "turn_off",
        {"entity_id": "switch.tts_soner_hoyttaler_stue"}, blocking=True,
    )
    hass.states.async_set("media_player.gjesterom", "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").state == "2"
    await _si(hass)
    assert sorted(chime_kall[0].data["entity_id"]) == [
        "media_player.kjokken", "media_player.soverom"
    ]


async def test_varsler_av_spiller_ikke(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.tts_soner_hoyttalervarsler"},
        blocking=True,
    )
    svar = await _si(hass)
    assert svar["status"] == "ikke_spilt"
    assert chime_kall == []


async def test_uten_chime_tts_gir_feil(hass, freezer):
    await _sett_opp(hass, freezer, "10:00:00")
    with pytest.raises(HomeAssistantError):
        await _si(hass)


async def test_oppsett_via_skjema(hass):
    for e in ["kjokken", "soverom"]:
        hass.states.async_set(f"media_player.{e}", "idle")
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert res["type"] is FlowResultType.FORM

    duplikat = {**OPPSETT, "felles": ["media_player.soverom"],
                "babyrom": ["media_player.soverom"]}
    res = await hass.config_entries.flow.async_configure(res["flow_id"], duplikat)
    assert res["errors"] == {"base": "duplikat"}

    ok = {**OPPSETT, "felles": ["media_player.kjokken"],
          "babyrom": ["media_player.soverom"], "gjesterom": []}
    res = await hass.config_entries.flow.async_configure(res["flow_id"], ok)
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert res["options"]["babyrom"] == ["media_player.soverom"]


async def test_endre_oppsett_fjerner_gamle_brytere(hass, freezer, chime_kall):
    entry = await _sett_opp(hass, freezer, "10:00:00")
    res = await hass.config_entries.options.async_init(entry.entry_id)
    nytt = {**OPPSETT, "gjesterom": []}
    res = await hass.config_entries.options.async_configure(res["flow_id"], nytt)
    assert res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("switch.tts_soner_hoyttaler_gjesterom") is None
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").state == "3"


async def test_nattko_ved_sovn_og_avspilling_ved_oppvaakning(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "06:00:00")
    hass.states.async_set("binary_sensor.sover", "on")
    await hass.async_block_till_done()

    svar = await _si(hass, "Post i postkassa", vent=False)
    assert svar["status"] == "nattko"
    await _si(hass, "Vaskemaskin ferdig", prioritet="advarsel", vent=False)
    assert hass.states.get("todo.tts_soner_nattko").state == "2"
    assert chime_kall == []

    # Alarm venter aldri.
    await _si(hass, "Røykvarsler", prioritet="alarm")
    assert len(chime_kall) == 1

    # Klokka mister kontakt: ikke spill.
    hass.states.async_set("binary_sensor.sover", "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get("todo.tts_soner_nattko").state == "2"

    freezer.move_to(dt_util.now().replace(hour=7, minute=30))
    hass.states.async_set("binary_sensor.sover", "off")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert [k.data["message"] for k in chime_kall[1:]] == [
        "Post i postkassa", "Vaskemaskin ferdig"
    ]
    assert chime_kall[2].data["chime_path"] == "drumroll"
    assert hass.states.get("todo.tts_soner_nattko").state == "0"


async def test_ignorer_sovn_og_knapp(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    hass.states.async_set("binary_sensor.sover", "on")
    await hass.async_block_till_done()
    await _si(hass, "Nå", ignorer_sovn=True)
    assert len(chime_kall) == 1

    await _si(hass, "Senere", vent=False)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.tts_soner_spill_nattko_na"},
        blocking=True,
    )
    await _vent_paa_ko(hass)
    assert chime_kall[-1].data["message"] == "Senere"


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
    for _ in range(50):  # La «en» begynne å spille før alarmen kommer.
        if spilt:
            break
        await asyncio.sleep(0)
    await _si(hass, "ALARM", prioritet="alarm", vent=False)
    slipp.set()
    await _vent_paa_ko(hass)
    assert spilt == ["en", "ALARM", "to", "tre"]


async def _vent_paa_ko(hass: HomeAssistant) -> None:
    """Vent til køarbeideren er ferdig (pausen mellom meldinger er slått av)."""
    manager = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    for _ in range(200):
        await asyncio.sleep(0)
        if not manager.antall_i_ko and manager.spiller_na is None:
            await hass.async_block_till_done()
            return
    raise AssertionError("Køen ble aldri tom")


@pytest.fixture(autouse=True)
def ingen_pause(monkeypatch):
    monkeypatch.setattr("custom_components.tts_soner.manager.PAUSE_MELLOM", 0)
