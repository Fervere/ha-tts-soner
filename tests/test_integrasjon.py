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
    if klokke:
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
    assert _maal(chime_kall[0]) == ["media_player.gjesterom", "media_player.kjokken",
                                    "media_player.stue", VERKSTED]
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


async def test_advarsel_bare_med_varsle_tts(hass, freezer, chime_kall, push_kall):
    entry = await _sett_opp(hass, freezer, "10:00:00", advarsel_spill="med_varsle_tts")
    await _varsle(hass, "Dør åpen", prioritet="advarsel")
    await _vent_paa_ko(hass)
    # Bare ekstra-høyttaleren, som får alt uansett.
    assert _maal(chime_kall[0]) == [VERKSTED]
    await _varsle(hass, "Vannlekkasje", prioritet="advarsel", varsle_tts=True)
    await _vent_paa_ko(hass)
    assert _maal(chime_kall[1]) == sorted(SONER + [VERKSTED])

    # Valget gjelder med en gang, uten omlasting.
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "advarsel_spill": "alltid"}
    )
    await hass.async_block_till_done()
    await _varsle(hass, "Dør åpen igjen", prioritet="advarsel")
    await _vent_paa_ko(hass)
    assert _maal(chime_kall[2]) == sorted(SONER + [VERKSTED])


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


async def test_oppsett_er_ett_klikk(hass, freezer, chime_kall):
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert res["type"] is FlowResultType.FORM and res["step_id"] == "user"
    res = await hass.config_entries.flow.async_configure(res["flow_id"], {})
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert res["options"] == {}
    await hass.async_block_till_done()
    # Uten høyttalere: alt er på plass og ingenting spilles.
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").state == "0"
    svar = await hass.services.async_call(
        DOMAIN, "varsle", {"message": "Hei", "varsle_tts": True},
        blocking=True, return_response=True,
    )
    assert svar["push"] == []


async def test_endre_oppsett_via_meny(hass, freezer, chime_kall, push_kall):
    entry = await _sett_opp(hass, freezer, "10:00:00")
    res = await hass.config_entries.options.async_init(entry.entry_id)
    assert res["type"] is FlowResultType.MENU
    res = await hass.config_entries.options.async_configure(
        res["flow_id"], {"next_step_id": "hoyttalere"}
    )
    nytt = {**{k: OPPSETT[k] for k in ("felles", "babyrom", "ekstra")}, "sovn_sensorer": ["binary_sensor.sover"], "sovn_modus": "noen"}
    res = await hass.config_entries.options.async_configure(res["flow_id"], nytt)
    assert res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "testhoyttaler" not in entry.options  # Tømt felt fjernes.
    assert entry.options["chime_info"] == "bright"  # Andre steg er urørt.
    assert hass.states.get("switch.tts_soner_hoyttaler_gjesterom") is None
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").state == "4"


# --- v0.4: push per plattform, knapper, kvittering, logg, flere søvnsensorer ---

from datetime import timedelta  # noqa: E402

from pytest_homeassistant_custom_component.common import async_fire_time_changed  # noqa: E402


def _mobiler(hass: HomeAssistant) -> None:
    """Kjell Vegar har Android, Sarah har iPhone."""
    MockConfigEntry(domain="mobile_app", data={
        "device_name": "KV", "os_name": "Android",
        "app_id": "io.homeassistant.companion.android"}).add_to_hass(hass)
    MockConfigEntry(domain="mobile_app", data={
        "device_name": "Sarah", "os_name": "iOS",
        "app_id": "io.robbie.HomeAssistant"}).add_to_hass(hass)


async def _gaa_frem(hass, freezer, minutter: int) -> None:
    await hass.async_block_till_done()  # Behandle endringer før klokka hopper.
    freezer.tick(timedelta(minutes=minutter))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)


async def test_push_per_plattform_med_bilde_lenke_og_knapper(hass, freezer, chime_kall, push_kall):
    _mobiler(hass)
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(
        hass, "Noen ved døra", prioritet="advarsel", bilde="camera.inngang",
        url="/lovelace/kamera", undertittel="Inngang",
        knapper=[
            {"tittel": "Lås døra", "handling": "lock.lock", "mal": "lock.ytterdor"},
            {"tittel": "Lys ute", "handling": "light.turn_on", "mal": "light.ute"},
            {"tittel": "Kamera", "uri": "/lovelace/kamera"},
            {"tittel": "Fjerde", "handling": "light.turn_off", "mal": "light.ute"},
        ],
    )
    android = push_kall[KV][0].data["data"]
    assert android["image"] == "/api/camera_proxy/camera.inngang"
    assert android["clickAction"] == "/lovelace/kamera"
    assert android["subject"] == "Inngang"
    assert "push" not in android
    assert len(android["actions"]) == 3  # Android viser høyst 3.
    assert android["actions"][0]["authenticationRequired"] is True  # Lås krever opplåsing.
    assert android["actions"][2] == {"action": "URI", "title": "Kamera", "uri": "/lovelace/kamera"}

    iphone = push_kall[SARAH][0].data["data"]
    assert iphone["entity_id"] == "camera.inngang"
    assert iphone["url"] == "/lovelace/kamera"
    assert iphone["subtitle"] == "Inngang"
    assert iphone["push"]["interruption-level"] == "time-sensitive"
    assert "ttl" not in iphone and "image" not in iphone
    assert len(iphone["actions"]) == 4


async def test_knapp_i_push_kjorer_handling_og_logges(hass, freezer, chime_kall, push_kall):
    _mobiler(hass)
    await _sett_opp(hass, freezer, "10:00:00")
    laast: list[ServiceCall] = []

    async def _las(call: ServiceCall) -> None:
        laast.append(call)

    hass.services.async_register("lock", "lock", _las)
    svar = await _varsle(hass, "Ytterdøra er åpen", knapper=[
        {"tittel": "Lås døra", "handling": "lock.lock", "mal": "lock.ytterdor"}])
    action = push_kall[KV][0].data["data"]["actions"][0]["action"]

    hass.bus.async_fire("mobile_app_notification_action", {"action": action})
    await hass.async_block_till_done()
    assert laast[0].data["entity_id"] in ("lock.ytterdor", ["lock.ytterdor"])
    logg = await hass.services.async_call(DOMAIN, "hent_logg", {}, blocking=True, return_response=True)
    element = next(v for v in logg["varsler"] if v["id"] == svar["varsel_id"])
    assert element["hendelser"][0]["hva"] == "Lås døra"
    assert element["hendelser"][0]["resultat"] == "utført"


async def test_alarm_med_kvittering_gjentas_til_kvittert(hass, freezer, chime_kall, push_kall):
    _mobiler(hass)
    await _sett_opp(hass, freezer, "10:00:00")
    svar = await _varsle(hass, "Vannlekkasje!", prioritet="alarm", kvittering=True,
                         alarm_id="vann", gjenta_hvert=2)
    await _vent_paa_ko(hass)
    assert svar["alarm_id"] == "vann"
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "on"
    android = push_kall[KV][0].data["data"]
    assert android["persistent"] is True and android["tag"] == "tts_soner_alarm_vann"
    assert android["actions"][0]["action"] == "TTSSONER_KVITTER_vann"
    assert len(chime_kall) == 1  # Alarm spilles på høyttalerne som standard.

    await _gaa_frem(hass, freezer, 2)
    assert len(push_kall[KV]) == 2 and len(chime_kall) == 2

    hass.bus.async_fire("mobile_app_notification_action", {"action": "TTSSONER_KVITTER_vann"})
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "off"
    assert push_kall[SARAH][-1].data["message"] == "clear_notification"

    await _gaa_frem(hass, freezer, 4)
    assert len(chime_kall) == 2  # Ingen flere gjentakelser.


async def test_stille_holder_hoyttalerne_stille_men_push_fortsetter(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Person i hagen", prioritet="alarm", kvittering=True,
                  alarm_id="hage", gjenta_hvert=2)
    await _vent_paa_ko(hass)
    await hass.services.async_call(DOMAIN, "stille", {"minutter": 10}, blocking=True)
    await _gaa_frem(hass, freezer, 2)
    assert len(chime_kall) == 1
    assert len(push_kall[KV]) == 2
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "on"
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.tts_soner_kvitter_alarm"}, blocking=True
    )
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "off"


async def test_alarm_gir_opp_etter_maks_varighet(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Test", prioritet="alarm", kvittering=True,
                  gjenta_hvert=0, maks_varighet=3)
    await _gaa_frem(hass, freezer, 3)
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "off"


async def test_alarmvalg_bare_med_varsle_tts_og_valgte(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00", alarm_spill="med_varsle_tts",
                    alarm_liste=["media_player.soverom"])
    await _varsle(hass, "Alarm uten tts", prioritet="alarm")
    await _vent_paa_ko(hass)
    assert _maal(chime_kall[0]) == [VERKSTED]
    await _varsle(hass, "Alarm valgte", prioritet="alarm", varsle_tts=True,
                  alarm_hoyttalere="valgte")
    await _vent_paa_ko(hass)
    assert _maal(chime_kall[1]) == ["media_player.soverom"]


async def test_hent_logg_filter_og_kalender(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Post", prioritet="info")
    await _varsle(hass, "Dør åpen", prioritet="advarsel")
    await _varsle(hass, "Røyk", prioritet="alarm")
    await _vent_paa_ko(hass)

    svar = await hass.services.async_call(
        DOMAIN, "hent_logg", {"prioritet": ["alarm", "advarsel"]},
        blocking=True, return_response=True,
    )
    assert [v["melding"] for v in svar["varsler"]] == ["Røyk", "Dør åpen"]
    svar = await hass.services.async_call(
        DOMAIN, "hent_logg", {"sok": "pos"}, blocking=True, return_response=True
    )
    assert [v["melding"] for v in svar["varsler"]] == ["Post"]

    hendelser = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": "calendar.tts_soner_varsler_alarm", "start_date_time": "2026-12-08 00:00:00",
         "end_date_time": "2026-12-09 00:00:00"},
        blocking=True, return_response=True,
    )
    assert [h["summary"] for h in hendelser["calendar.tts_soner_varsler_alarm"]["events"]] == ["Røyk"]


async def test_flere_sovnsensorer(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "06:00:00", sovn_sensor=None,
                    sovn_sensorer=["binary_sensor.kv", "binary_sensor.sarah"])
    hass.states.async_set("binary_sensor.kv", "on")
    hass.states.async_set("binary_sensor.sarah", "on")
    await hass.async_block_till_done()
    assert (await _si(hass, "Post", vent=False))["status"] == "nattko"
    await _vent_paa_ko(hass)

    hass.states.async_set("binary_sensor.kv", "off")  # Sarah sover fortsatt.
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert all("Post" != k.data["message"] or VERKSTED in k.data["entity_id"] for k in chime_kall)
    assert hass.states.get("todo.tts_soner_nattko").state == "1"

    hass.states.async_set("binary_sensor.sarah", "off")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert hass.states.get("todo.tts_soner_nattko").state == "0"


async def test_sovn_modus_alle(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "06:00:00", sovn_sensor=None,
                    sovn_sensorer=["binary_sensor.kv", "binary_sensor.sarah"],
                    sovn_modus="alle")
    hass.states.async_set("binary_sensor.kv", "on")
    hass.states.async_set("binary_sensor.sarah", "off")
    await hass.async_block_till_done()
    assert (await _si(hass, "Hei"))["status"] == "spilt"


# --- v0.5: egen side i menyen -----------------------------------------------------


async def test_side_info_logg_og_lagre(hass, freezer, chime_kall, push_kall, hass_ws_client):
    _mobiler(hass)
    # Ekte klokke her: innloggingen til websocket sjekker tiden.
    entry = await _sett_opp(hass, freezer, None)
    await _varsle(hass, "Røyk", prioritet="alarm")
    await _varsle(hass, "Post")
    klient = await hass_ws_client(hass)

    await klient.send_json_auto_id({"type": "tts_soner/info"})
    info = (await klient.receive_json())["result"]["entry"]
    assert info["entities"]["baby_sover"] == "switch.tts_soner_baby_sover"
    assert info["values"]["felles"] == OPPSETT["felles"]
    assert {s["name"] for s in info["sections"]} == {"sovn", "gruppe", "automatikk", "volum", "natt", "alarm", "lyd", "logg", "jul", "enhetsvakt"}
    alarm = next(s for s in info["sections"] if s["name"] == "alarm")
    modus = next(f for f in alarm["fields"] if f["key"] == "alarm_modus")
    assert modus["type"] == "select" and modus["labels"]["regler"].startswith("Etter")
    assert {m["id"]: m["os"] for m in info["recipients"]}[SARAH] == "ios"
    assert any(h["entity_id"] == VERKSTED for h in info["speakers"])

    await klient.send_json_auto_id({"type": "tts_soner/logg", "prioritet": ["alarm"]})
    logg = (await klient.receive_json())["result"]["varsler"]
    assert [v["melding"] for v in logg] == ["Røyk"]

    # Ugyldig: samme høyttaler i to roller.
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "babyrom": ["media_player.kjokken"]}})
    svar = await klient.receive_json()
    assert not svar["success"] and "én rolle" in svar["error"]["message"]

    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "gjesterom": [], "alarm_modus": "regler", "logg_dager": "30",
        "mottakere": ["notify.mobile_app_kv"], "voice": ""}})
    svar = await klient.receive_json()
    assert svar["success"], svar
    await hass.async_block_till_done()
    assert entry.options["alarm_modus"] == "regler"
    assert entry.options["logg_dager"] == 30
    assert entry.options["mottakere"] == [KV]
    assert "voice" not in entry.options
    assert hass.states.get("switch.tts_soner_hoyttaler_gjesterom") is None

    # Info-volum per høyttaler: tomme felt hoppes over, over 100 avvises.
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "info_volum": {VERKSTED: 150}}})
    svar = await klient.receive_json()
    assert not svar["success"]
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "info_volum": {"media_player.kjokken": "15", "media_player.stue": "", VERKSTED: 60}}})
    svar = await klient.receive_json()
    assert svar["success"], svar
    await hass.async_block_till_done()
    assert entry.options["info_volum"] == {"media_player.kjokken": 15, VERKSTED: 60}
    assert entry.runtime_data.tilstand.info_volum == {"media_player.kjokken": 15, VERKSTED: 60}


async def test_siden_registreres_i_menyen(hass, freezer, chime_kall):
    from unittest.mock import AsyncMock, patch

    from custom_components.tts_soner import panel

    hass.config.components.add("frontend")
    hass.http = AsyncMock()
    with (
        patch.object(panel.panel_custom, "async_register_panel", AsyncMock()) as registrer,
        patch.object(panel.frontend, "async_remove_panel") as fjern,
    ):
        entry = await _sett_opp(hass, freezer, "10:00:00")
        kwargs = registrer.call_args.kwargs
        assert kwargs["frontend_url_path"] == "varsling"
        assert kwargs["sidebar_title"] == "Varsling"
        assert kwargs["module_url"].startswith("/tts_soner_static/tts-soner-panel.js?v=")
        # Omlasting (f.eks. etter Lagre) skal ikke fjerne siden.
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        fjern.assert_not_called()
        # Sletting fjerner den.
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
        fjern.assert_called_once()


# --- v0.6: Baby sover fra sensorer, Gjester følger egen bryter -------------------


async def test_baby_sover_styres_av_sensor_med_forsinkelse(hass, freezer, chime_kall):
    hass.states.async_set("binary_sensor.seng_trykk", "off")
    hass.states.async_set("sensor.krybbe_baby_count", "0")
    await _sett_opp(hass, freezer, "10:00:00",
                    baby_sensorer=["binary_sensor.seng_trykk", "sensor.krybbe_baby_count"],
                    baby_pa_min=5, baby_av_min=15)
    bryter = "switch.tts_soner_baby_sover"
    assert hass.states.get(bryter).state == "off"

    hass.states.async_set("sensor.krybbe_baby_count", "1")  # Frigate ser babyen
    await hass.async_block_till_done()
    assert hass.states.get(bryter).state == "off"
    assert hass.states.get(bryter).attributes["endres"]["til"] is True
    await _gaa_frem(hass, freezer, 5)
    assert hass.states.get(bryter).state == "on"

    # Kort tomt i senga: ikke av før det har gått 15 minutter.
    hass.states.async_set("sensor.krybbe_baby_count", "0")
    await _gaa_frem(hass, freezer, 3)
    hass.states.async_set("binary_sensor.seng_trykk", "on")
    await _gaa_frem(hass, freezer, 20)
    assert hass.states.get(bryter).state == "on"

    # Sensor som mister kontakt endrer ingenting.
    hass.states.async_set("binary_sensor.seng_trykk", "unavailable")
    await _gaa_frem(hass, freezer, 20)
    assert hass.states.get(bryter).state == "on"

    hass.states.async_set("binary_sensor.seng_trykk", "off")
    await _gaa_frem(hass, freezer, 15)
    assert hass.states.get(bryter).state == "off"

    # Manuelt på gjelder til sensoren endrer seg.
    await hass.services.async_call("switch", "turn_on", {"entity_id": bryter}, blocking=True)
    await _gaa_frem(hass, freezer, 30)
    assert hass.states.get(bryter).state == "on"


async def test_gjester_folger_input_boolean_begge_veier(hass, freezer, chime_kall):
    hass.states.async_set("input_boolean.gjeste_modus", "on")
    slatt: list[ServiceCall] = []

    async def _av(call: ServiceCall) -> None:
        slatt.append(call)
        hass.states.async_set("input_boolean.gjeste_modus", "off")

    hass.services.async_register("input_boolean", "turn_off", _av)
    await _sett_opp(hass, freezer, "10:00:00", gjester_entitet="input_boolean.gjeste_modus")
    bryter = "switch.tts_soner_overnattingsgjester"
    assert hass.states.get(bryter).state == "on"
    assert "media_player.gjesterom" not in (await _si(hass))["hoyttalere"]

    await hass.services.async_call("switch", "turn_off", {"entity_id": bryter}, blocking=True)
    await hass.async_block_till_done()
    assert slatt and hass.states.get(bryter).state == "off"
    assert "media_player.gjesterom" in (await _si(hass))["hoyttalere"]


async def test_siden_far_beskjed_mens_integrasjonen_lastes_pa_nytt(hass, freezer, chime_kall, hass_ws_client):
    entry = await _sett_opp(hass, freezer, None)
    klient = await hass_ws_client(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await klient.send_json_auto_id({"type": "tts_soner/info"})
    svar = (await klient.receive_json())["result"]
    assert svar == {"entry": None, "reloading": True}


# --- v0.7: dagtid fra søvnsensorer -------------------------------------------------


async def test_dagtid_fra_sovnsensorer_og_fokusnavn(hass, freezer, chime_kall):
    hass.states.async_set("binary_sensor.kv_klokke", "off")
    hass.states.async_set("sensor.sarah_focus_name", "")
    await _sett_opp(hass, freezer, "23:30:00", sovn_sensor=None,
                    sovn_sensorer=["binary_sensor.kv_klokke", "sensor.sarah_focus_name"],
                    dagtid_kilde="sovn")
    dagtid = "binary_sensor.tts_soner_dagtid"
    # Sent, men ingen sover: dagtid, gjesterommet spiller og vanlig volum.
    assert hass.states.get(dagtid).state == "on"
    svar = await _si(hass)
    assert "media_player.gjesterom" in svar["hoyttalere"]
    assert chime_kall[0].data["volume_level"]["media_player.kjokken"] == 0.4

    # Sarah slår på Søvn-fokus: natt.
    hass.states.async_set("sensor.sarah_focus_name", "Søvn")
    await hass.async_block_till_done()
    assert hass.states.get(dagtid).state == "off"
    assert hass.states.get("sensor.tts_soner_modus").state == "Natt"
    svar = await _si(hass, ignorer_sovn=True)
    # Gjesterommet følger felles: spiller også om natta, med nattvolum.
    assert "media_player.gjesterom" in svar["hoyttalere"]
    assert chime_kall[1].data["volume_level"]["media_player.gjesterom"] == 0.25

    # Jobb-fokus er ikke søvn.
    hass.states.async_set("sensor.sarah_focus_name", "Jobb")
    await hass.async_block_till_done()
    assert hass.states.get(dagtid).state == "on"

    # «Not sleeping» og «Ikke søvn» er heller ikke søvn.
    for tekst in ("Not sleeping", "ikke_sover", "Søvn"):
        hass.states.async_set("sensor.sarah_focus_name", tekst)
        await hass.async_block_till_done()
        assert hass.states.get(dagtid).state == ("off" if tekst == "Søvn" else "on"), tekst


async def test_dagtid_begge(hass, freezer, chime_kall):
    hass.states.async_set("binary_sensor.kv_klokke", "off")
    await _sett_opp(hass, freezer, "23:30:00", sovn_sensor=None,
                    sovn_sensorer=["binary_sensor.kv_klokke"], dagtid_kilde="begge")
    # Ingen sover, men utenfor klokkeslettene: natt.
    assert hass.states.get("binary_sensor.tts_soner_dagtid").state == "off"


async def test_borte_testhoyttaler_vises_og_kan_tas_ut(hass, freezer, chime_kall, hass_ws_client):
    entry = await _sett_opp(hass, freezer, None, testhoyttaler="media_player.gammel_respeaker", ekstra=[])
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.tts_soner_testmodus"}, blocking=True
    )
    svar = await _si(hass)
    assert svar["status"] == "ikke_spilt"
    assert svar["grunn"] == "Testmodus er på, men ingen av testhøyttalerne svarer"
    attr = hass.states.get("sensor.tts_soner_aktive_hoyttalere").attributes
    grunn = {d["entity_id"]: d["grunn"] for d in attr["detaljer"]}
    assert grunn["media_player.gammel_respeaker"] == "finnes ikke lenger"

    klient = await hass_ws_client(hass)
    await klient.send_json_auto_id({"type": "tts_soner/info"})
    info = (await klient.receive_json())["result"]["entry"]
    assert info["missing"] == ["media_player.gammel_respeaker"]
    borte = [h for h in info["speakers"] if h["borte"]]
    assert [h["entity_id"] for h in borte] == ["media_player.gammel_respeaker"]

    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "testhoyttalere": [], "testhoyttaler": ""}})
    assert (await klient.receive_json())["success"]
    await hass.async_block_till_done()
    assert "testhoyttaler" not in entry.options
    assert entry.options["testhoyttalere"] == []


async def test_flere_testhoyttalere_endres_uten_omlasting(hass, freezer, chime_kall, hass_ws_client):
    entry = await _sett_opp(hass, freezer, None, ekstra=[])
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.tts_soner_testmodus"}, blocking=True
    )
    # Gammel enkelt-testhøyttaler (respeaker) gjelder fortsatt.
    assert (await _si(hass))["hoyttalere"] == ["media_player.respeaker"]

    manager = entry.runtime_data
    klient = await hass_ws_client(hass)
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "testhoyttalere": ["media_player.kjokken", "media_player.soverom"],
        "testhoyttaler": ""}})
    assert (await klient.receive_json())["success"]
    await hass.async_block_till_done()
    # Samme integrasjon kjører fortsatt (ingen omlasting), og testen er oppdatert.
    assert entry.runtime_data is manager
    svar = await _si(hass)
    assert sorted(svar["hoyttalere"]) == ["media_player.kjokken", "media_player.soverom"]
    grunn = {d["entity_id"]: d["grunn"] for d in
             hass.states.get("sensor.tts_soner_aktive_hoyttalere").attributes["detaljer"]}
    assert grunn["media_player.stue"] == "ikke med i testen"


async def test_alarmhoyttalere_endres_uten_omlasting(hass, freezer, chime_kall, hass_ws_client):
    entry = await _sett_opp(hass, freezer, None, ekstra=[])
    manager = entry.runtime_data
    klient = await hass_ws_client(hass)
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "alarm_liste": ["media_player.soverom"]}})
    assert (await klient.receive_json())["success"]
    await hass.async_block_till_done()
    assert entry.runtime_data is manager
    assert manager.alarm_liste == ["media_player.soverom"]
    assert entry.options["alarm_liste"] == ["media_player.soverom"]


# --- Reservestemme og statistikk -------------------------------------------------


def _falsk_tale(monkeypatch, hass, oppforsel: dict[str, object]):
    """Bytt ut forhåndsgenereringen: «treg» = tidsavbrudd, «feil» = feil, ellers sekunder."""
    kall: list[str] = []

    async def _lag(self, stemme, melding, grense):
        kall.append(stemme.motor)
        hva = oppforsel.get(stemme.motor, 0.3)
        if hva == "treg":
            raise TimeoutError
        if hva == "feil":
            raise HomeAssistantError("Edge svarer ikke")
        return hva

    monkeypatch.setattr(
        "custom_components.tts_soner.manager.TtsSonerManager._lag_tale", _lag
    )
    return kall


async def test_reserve_naar_hovedstemmen_er_treg(hass, freezer, chime_kall, monkeypatch):
    tale = _falsk_tale(monkeypatch, hass, {"edge_tts_service_edge_tts": "treg"})
    entry = await _sett_opp(hass, freezer, "10:00:00", tts_reserve="tts.piper",
                            reserve_voice="no_NO-talesyntese-medium", reserve_sekunder=5)
    svar = await _si(hass, "Hei")
    assert svar["reserve"] == "treg"
    assert tale == ["edge_tts_service_edge_tts", "tts.piper"]
    data = chime_kall[-1].data
    assert data["tts_platform"] == "tts.piper"
    assert data["voice"] == "no_NO-talesyntese-medium"

    # Ingen høyttaler startet (falsk Chime), så målingen lagres etter ventetiden.
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    rad = entry.runtime_data.statistikk.elementer[0]
    assert rad["reserve"] == "treg"
    assert rad["motor"] == "tts.piper"
    assert rad["hovedmotor"] == "edge_tts_service_edge_tts"
    assert set(rad["hoyttalere"].values()) == {None}


async def test_reserve_ved_feil_kan_slaas_av(hass, freezer, chime_kall, monkeypatch):
    _falsk_tale(monkeypatch, hass, {"edge_tts_service_edge_tts": "feil"})
    await _sett_opp(hass, freezer, "10:00:00", tts_reserve="tts.piper",
                    reserve_ved_feil=False)
    svar = await _si(hass, "Hei")
    assert "reserve" not in svar
    assert chime_kall[-1].data["tts_platform"] == "edge_tts_service_edge_tts"


async def test_reserve_brukes_alltid_for_alarm(hass, freezer, chime_kall, monkeypatch):
    tale = _falsk_tale(monkeypatch, hass, {})
    await _sett_opp(hass, freezer, "10:00:00", tts_reserve="tts.piper",
                    reserve_direkte=["alarm"])
    svar = await _si(hass, "Brann", prioritet="alarm")
    assert svar["reserve"] == "haster"
    assert tale == ["tts.piper"]
    assert chime_kall[-1].data["tts_platform"] == "tts.piper"
    await _si(hass, "Hei")
    assert chime_kall[-1].data["tts_platform"] == "edge_tts_service_edge_tts"


async def test_statistikk_maaler_tid_til_lyd(hass, freezer, hass_ws_client, monkeypatch):
    _falsk_tale(monkeypatch, hass, {"edge_tts_service_edge_tts": 0.8})
    spilt: list[ServiceCall] = []

    async def _say(call: ServiceCall) -> None:
        spilt.append(call)
        for e in call.data["entity_id"]:
            hass.states.async_set(e, "playing")
        await hass.async_block_till_done()
        for e in call.data["entity_id"]:
            hass.states.async_set(e, "idle")

    hass.services.async_register("chime_tts", "say", _say)
    entry = await _sett_opp(hass, None, None, ekstra=[])
    await _si(hass, "Hei")
    await hass.async_block_till_done()
    rad = entry.runtime_data.statistikk.elementer[0]
    assert rad["generering_s"] == 0.8
    assert rad["totalt_s"] is not None
    assert all(v is not None for v in rad["hoyttalere"].values())

    klient = await hass_ws_client(hass)
    await klient.send_json_auto_id({"type": "tts_soner/statistikk", "dager": 7})
    svar = await klient.receive_json()
    assert svar["success"]
    stat = svar["result"]
    assert stat["antall"] == 1
    assert stat["per_prioritet"]["info"] == 1
    assert stat["per_dag"][-1]["info"] == 1
    assert {h["entity_id"] for h in stat["hoyttalere"]} == set(rad["hoyttalere"])
    assert stat["motorer"][0]["motor"] == "edge_tts_service_edge_tts"
    assert stat["motorer"][0]["median"] == 0.8
    assert [r["antall"] for r in stat["per_prioritet_tall"]] == [1, 0, 0]

    await klient.send_json_auto_id({"type": "tts_soner/statistikk", "dager": 1,
                                    "prioritet": ["alarm"]})
    svar = await klient.receive_json()
    assert svar["result"]["antall"] == 0
    assert svar["result"]["per_prioritet_tall"][0]["antall"] == 1


async def test_lyd_endres_uten_omlasting(hass, freezer, chime_kall, hass_ws_client, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    entry = await _sett_opp(hass, None, None)
    manager = entry.runtime_data
    klient = await hass_ws_client(hass)
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "tempo_info": 120, "pause_for": 500, "senk_musikk": False, "chime_info": "tada"}})
    assert (await klient.receive_json())["success"]
    await hass.async_block_till_done()
    assert entry.runtime_data is manager
    await _si(hass, "Hei")
    data = chime_kall[-1].data
    assert data["tts_speed"] == 120
    assert data["initial_delay"] == 500
    assert data["announce"] is False
    assert data["chime_path"] == "tada"


async def test_prov_stemme(hass, chime_kall, hass_ws_client, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    monkeypatch.setattr("custom_components.tts_soner.manager.PROVE_VENT", 0.05)
    await _sett_opp(hass, None, None)
    klient = await hass_ws_client(hass)
    await klient.send_json_auto_id({"type": "tts_soner/prov", "entity_id": "media_player.stue",
                                    "motor": "tts.piper", "stemme": "no_NO-nvcc-medium"})
    svar = await klient.receive_json()
    assert svar["success"], svar
    data = chime_kall[-1].data
    assert data["entity_id"] in ("media_player.stue", ["media_player.stue"])
    assert data["tts_platform"] == "tts.piper"
    assert data["voice"] == "no_NO-nvcc-medium"


async def test_hovedstemmen_brukes_naar_piper_feiler_for_alarm(hass, freezer, chime_kall, monkeypatch):
    tale = _falsk_tale(monkeypatch, hass, {"tts.piper": "feil"})
    entry = await _sett_opp(hass, freezer, "10:00:00", tts_reserve="tts.piper",
                            reserve_direkte=["alarm"])
    svar = await _si(hass, "Brann", prioritet="alarm")
    assert "reserve" not in svar
    assert tale == ["tts.piper", "edge_tts_service_edge_tts"]
    assert chime_kall[-1].data["tts_platform"] == "edge_tts_service_edge_tts"
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    rad = entry.runtime_data.statistikk.elementer[0]
    assert rad["reserve_feil"] == "Edge svarer ikke"
    assert rad["motor"] == "edge_tts_service_edge_tts"


async def test_vent_paa_treg_hovedstemme_naar_reserven_feiler(hass, freezer, chime_kall, monkeypatch):
    kall: list[tuple[str, object]] = []

    async def _lag(self, stemme, melding, grense):
        kall.append((stemme.motor, grense))
        if stemme.motor == "tts.piper":
            raise HomeAssistantError("Piper er nede")
        if grense:
            raise TimeoutError
        return 12.0

    monkeypatch.setattr("custom_components.tts_soner.manager.TtsSonerManager._lag_tale", _lag)
    await _sett_opp(hass, freezer, "10:00:00", tts_reserve="tts.piper", reserve_sekunder=5)
    await _si(hass, "Hei")
    # Reserven har en grense, så en alarm ikke blir hengende i minutter.
    assert kall == [("edge_tts_service_edge_tts", 5.0), ("tts.piper", 30),
                    ("edge_tts_service_edge_tts", None)]
    assert chime_kall[-1].data["tts_platform"] == "edge_tts_service_edge_tts"


async def test_grupper_spiller_i_takt_med_volum_per_hoyttaler(hass, freezer, chime_kall):
    felles = "media_player.g_felles"
    alle = "media_player.g_alle"
    hass.states.async_set(
        felles, "idle", {"group_members": ["media_player.kjokken", "media_player.stue"]}
    )
    # Det gruppen selv oppgir, stemmer ikke alltid: de valgte medlemmene gjelder
    hass.states.async_set(alle, "idle", {"group_members": ["media_player.kjokken"]})
    volum: list[tuple[str, float]] = []

    async def _volum(call: ServiceCall) -> None:
        ider = call.data["entity_id"]
        for e in [ider] if isinstance(ider, str) else ider:
            volum.append((e, call.data["volume_level"]))

    hass.services.async_register("media_player", "volume_set", _volum)
    await _sett_opp(hass, freezer, "10:00:00", gruppe_1=felles, gruppe_1_medlemmer=["media_player.kjokken", "media_player.stue"], gruppe_2=alle, gruppe_2_medlemmer=["media_player.kjokken", "media_player.stue", "media_player.gjesterom", "media_player.soverom"])
    hass.states.async_set("media_player.kjokken", "idle", {"volume_level": 0.6})
    aktive = hass.states.get("sensor.tts_soner_aktive_hoyttalere").attributes
    assert aktive["grupper"] == [alle]
    assert aktive["via_gruppe"]["media_player.soverom"] == alle

    svar = await _si(hass)
    assert svar["grupper"] == [alle]
    kall = {tuple(_maal(k)): k.data for k in chime_kall}
    assert set(kall) == {(alle,), (VERKSTED,)}
    assert "volume_level" not in kall[(alle,)]  # volumet er satt på hver høyttaler
    assert kall[(alle,)]["message"] == "Hei"
    # Volum etter rollen før, og tilbake etterpå (bare kjøkken hadde volum å huske)
    assert sorted(volum[:4]) == [
        ("media_player.gjesterom", 0.4), ("media_player.kjokken", 0.4),
        ("media_player.soverom", 0.3), ("media_player.stue", 0.4),
    ]
    assert volum[4:] == [("media_player.kjokken", 0.6)]

    # Baby sover: soverom er ute, felles-gruppen brukes, gjesterom for seg
    chime_kall.clear()
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.tts_soner_baby_sover"}, blocking=True
    )
    svar = await _si(hass)
    assert svar["grupper"] == [felles]
    assert {tuple(_maal(k)) for k in chime_kall} == {
        (felles,), tuple(sorted(["media_player.gjesterom", VERKSTED]))
    }

    # Stue slått av: ingen gruppe uten stua, hver for seg som før
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.tts_soner_baby_sover"}, blocking=True
    )
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.tts_soner_hoyttaler_stue"},
        blocking=True,
    )
    chime_kall.clear()
    svar = await _si(hass)
    assert "grupper" not in svar
    assert len(chime_kall) == 1 and "media_player.stue" not in _maal(chime_kall[0])

    # Stue dratt ut (utilgjengelig): gruppen med alle brukes som vanlig
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.tts_soner_hoyttaler_stue"},
        blocking=True,
    )
    hass.states.async_set("media_player.stue", "unavailable")
    await hass.async_block_till_done()
    chime_kall.clear()
    svar = await _si(hass)
    assert svar["grupper"] == [alle]


async def test_gruppe_uten_medlemmer_brukes_ikke(hass, freezer, chime_kall):
    gruppe = "media_player.cast_gruppe"
    hass.states.async_set(gruppe, "idle", {})
    await _sett_opp(hass, freezer, "10:00:00", gruppe_1=gruppe)
    await _si(hass)
    assert len(chime_kall) == 1 and gruppe not in _maal(chime_kall[0])


async def test_volumgrense_stopper_slider_og_automasjoner(hass, freezer, chime_kall):
    # Felles stod på 60 før grensen: settes ned til grensen.
    from pytest_homeassistant_custom_component.common import mock_restore_cache
    from homeassistant.core import State
    mock_restore_cache(hass, [State("number.tts_soner_volum_felles", "60")])
    await _sett_opp(hass, freezer, "10:00:00", maks_volum_felles=40)
    felles = "number.tts_soner_volum_felles"
    assert float(hass.states.get(felles).state) == 40
    assert hass.states.get(felles).attributes["maks"] == 40
    await hass.services.async_call(
        "number", "set_value", {"entity_id": felles, "value": 80}, blocking=True
    )
    assert float(hass.states.get(felles).state) == 40
    await hass.services.async_call(
        "number", "set_value", {"entity_id": felles, "value": 25}, blocking=True
    )
    assert float(hass.states.get(felles).state) == 25
    # Uten grense: som før.
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.tts_soner_volum_ekstra", "value": 95},
        blocking=True,
    )
    assert float(hass.states.get("number.tts_soner_volum_ekstra").state) == 95


async def test_gammel_gjesterom_volum_fjernes(hass, freezer, chime_kall):
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    register = er.async_get(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="TTS-soner", data={}, options=dict(OPPSETT))
    entry.add_to_hass(hass)
    register.async_get_or_create(
        "number", DOMAIN, f"{entry.entry_id}_volum_gjesterom", config_entry=entry,
        suggested_object_id="tts_soner_volum_gjesterom",
    )
    assert register.async_get("number.tts_soner_volum_gjesterom")
    await hass.config.async_set_time_zone("Europe/Oslo")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert register.async_get("number.tts_soner_volum_gjesterom") is None
    assert hass.states.get("number.tts_soner_volum_alarm_om_natta_maks") is not None


async def test_hengende_avspilling_stopper_ikke_koen(hass, freezer, push_kall, monkeypatch):
    """Henger Chime TTS, går køen videre etter tidsgrensen, så neste melding spilles."""
    from custom_components.tts_soner import manager as manager_modul

    monkeypatch.setattr(manager_modul, "SPILL_MAKS", 0.2)
    spilt: list[str] = []
    henger = asyncio.Event()

    async def _say(call: ServiceCall) -> None:
        spilt.append(call.data["message"])
        if call.data["message"] == "Henger":
            await henger.wait()

    hass.services.async_register("chime_tts", "say", _say)
    hass.services.async_register("media_player", "media_stop", lambda call: None)
    entry = await _sett_opp(hass, freezer, "12:00:00")
    manager = entry.runtime_data
    forste = asyncio.ensure_future(manager.async_say("Henger", "info", vent=True))
    andre_oppgave = asyncio.ensure_future(manager.async_say("Neste", "info", vent=True))
    for _ in range(20):
        await asyncio.sleep(0)
    assert spilt == ["Henger"]
    freezer.tick(1)
    async_fire_time_changed(hass)
    andre = await asyncio.wait_for(andre_oppgave, 5)
    assert spilt == ["Henger", "Neste"]
    assert andre["status"] == "spilt"
    with pytest.raises(TimeoutError):
        await forste


# --- Baby sover låst på for hånd, og bortemodus ---------------------------------


async def test_baby_sover_last_pa_for_haand_til_babytid(hass, freezer, chime_kall):
    hass.states.async_set("binary_sensor.seng_trykk", "off")
    await _sett_opp(hass, freezer, "20:40:00",
                    baby_sensorer=["binary_sensor.seng_trykk"],
                    baby_pa_min=1, baby_av_min=15)
    bryter = "switch.tts_soner_baby_sover"
    await hass.services.async_call("switch", "turn_on", {"entity_id": bryter}, blocking=True)
    await hass.async_block_till_done()
    attr = hass.states.get(bryter).attributes
    assert attr["laast_til"].startswith("2026-12-09T07:00")

    # Sensoren hopper av og på: bryteren står på hele kvelden.
    for verdi in ("on", "off", "on", "off"):
        hass.states.async_set("binary_sensor.seng_trykk", verdi)
        await _gaa_frem(hass, freezer, 20)
        assert hass.states.get(bryter).state == "on"

    # Kl. 07:00 går låsen ut, og sensoren (av) bestemmer igjen.
    freezer.move_to(datetime.fromisoformat("2026-12-09T07:00:00+01:00"))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(bryter).state == "off"
    assert hass.states.get(bryter).attributes["laast_til"] is None

    # Av for hånd låser ikke: sensoren slår den på igjen.
    hass.states.async_set("binary_sensor.seng_trykk", "on")
    await _gaa_frem(hass, freezer, 2)
    assert hass.states.get(bryter).state == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": bryter}, blocking=True)
    hass.states.async_set("binary_sensor.seng_trykk", "off")
    await _gaa_frem(hass, freezer, 1)
    hass.states.async_set("binary_sensor.seng_trykk", "on")
    await _gaa_frem(hass, freezer, 2)
    assert hass.states.get(bryter).state == "on"


async def test_bortemodus_venter_til_noen_kommer_hjem(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("person.a", "not_home")
    hass.states.async_set("person.b", "not_home")
    hass.states.async_set("input_boolean.barnevakt", "off")
    hass.states.async_set("binary_sensor.inngangsdor", "off")
    await _sett_opp(hass, freezer, "10:00:00",
                    borte_personer=["person.a", "person.b"],
                    hjemme_tegn=["input_boolean.barnevakt"],
                    hjemkomst_sensorer=["binary_sensor.inngangsdor"])
    ko = "todo.tts_soner_nattko"

    # Alle ute: sonene venter, push sendes, ekstra-høyttaleren får den.
    svar = await _si(hass, "Posten har kommet", vent=False)
    assert svar["status"] == "borte"
    await _vent_paa_ko(hass)
    assert hass.states.get(ko).state == "1"
    assert push_kall[KV] and push_kall[SARAH]
    assert all(_maal(k) == [VERKSTED] for k in chime_kall)

    # varsle med push sender ikke push to ganger.
    for liste in push_kall.values():
        liste.clear()
    svar = await _varsle(hass, "Vaskemaskinen er ferdig", varsle_tts=True)
    assert svar["hoyttalere"]["status"] == "borte"
    assert len(push_kall[KV]) == 1
    assert hass.states.get(ko).state == "2"

    # Alarm spilles alltid.
    chime_kall.clear()
    await _si(hass, "Brann", prioritet="alarm")
    assert any("media_player.kjokken" in _maal(k) for k in chime_kall)

    # Inngangsdøren åpnes: køen spilles to minutter etter, når dere er inne.
    chime_kall.clear()
    hass.states.async_set("binary_sensor.inngangsdor", "on")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    await _gaa_frem(hass, freezer, 1)
    assert hass.states.get(ko).state == "2"
    await _gaa_frem(hass, freezer, 1)
    assert hass.states.get(ko).state == "0"
    assert len([k for k in chime_kall if "media_player.kjokken" in _maal(k)]) == 2


async def test_barnevakt_og_hjemkomst_avslutter_bortemodus(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("person.a", "not_home")
    hass.states.async_set("input_boolean.barnevakt", "on")
    await _sett_opp(hass, freezer, "10:00:00",
                    borte_personer=["person.a"],
                    hjemme_tegn=["input_boolean.barnevakt"])
    ko = "todo.tts_soner_nattko"
    # Barnevakt hjemme: spilles som vanlig.
    assert (await _si(hass, "Hei"))["status"] != "borte"

    hass.states.async_set("input_boolean.barnevakt", "off")
    await hass.async_block_till_done()
    assert (await _si(hass, "Hei", vent=False))["status"] == "borte"
    await _vent_paa_ko(hass)
    assert hass.states.get(ko).state == "1"

    # Person kommer hjem: køen spilles.
    chime_kall.clear()
    hass.states.async_set("person.a", "home")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert hass.states.get(ko).state == "0"
    assert any("media_player.kjokken" in _maal(k) for k in chime_kall)

    # Ukjent posisjon teller som hjemme.
    hass.states.async_set("person.a", "unknown")
    await hass.async_block_till_done()
    assert (await _si(hass, "Hei"))["status"] != "borte"


# --- Tale av, ekstra-høyttalere og brannalarm -------------------------------------


async def test_tale_av_gir_bare_push(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    svar = await _varsle(hass, "36 nye feil", prioritet="advarsel", tale=False)
    await _vent_paa_ko(hass)
    assert sorted(svar["push"]) == [KV, SARAH]
    assert chime_kall == []  # Heller ikke verkstedet.


async def test_ekstra_spiller_bare_det_sonene_far(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00", ekstra_spill="som_sonene")
    await _varsle(hass, "Posten har kommet")
    await _vent_paa_ko(hass)
    assert chime_kall == []
    await _varsle(hass, "Middag", varsle_tts=True)
    await _vent_paa_ko(hass)
    assert _maal(chime_kall[0]) == sorted(SONER + [VERKSTED])


async def test_ekstra_spiller_bare_advarsel_og_alarm(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00", ekstra_spill="advarsel_alarm")
    await _varsle(hass, "Middag", varsle_tts=True)
    await _vent_paa_ko(hass)
    assert _maal(chime_kall[0]) == sorted(SONER)
    await _varsle(hass, "Dør åpen", prioritet="advarsel")
    await _vent_paa_ko(hass)
    assert _maal(chime_kall[1]) == sorted(SONER + [VERKSTED])


async def test_lang_melding_leser_tittelen(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    liste = "Frakoblet:\n" + "\n".join(f"• Enhet {i} (Hage): Batteri og 8 til" for i in range(20))
    await _varsle(hass, liste, tittel="🔌 Enhetsvakt: 20 nye feil", varsle_tts=True)
    await _vent_paa_ko(hass)
    assert chime_kall[0].data["message"] == "Enhetsvakt: 20 nye feil"
    assert push_kall[KV][0].data["message"] == liste  # Push får hele lista.


async def test_brannalarm_overalt_til_noen_kvitterer(hass, freezer, chime_kall, push_kall):
    _mobiler(hass)
    hass.states.async_set("binary_sensor.royk_kjeller", "off")
    await _sett_opp(hass, freezer, "02:00:00", brann_sensorer=["binary_sensor.royk_kjeller"])
    hass.states.async_set("binary_sensor.sover", "on")  # Natt, og noen sover.
    await hass.async_block_till_done()

    hass.states.async_set("binary_sensor.royk_kjeller", "on")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "on"
    # Alle høyttalere, også babyrommet om natta og verkstedet.
    assert _maal(chime_kall[0]) == sorted(SONER + [VERKSTED])
    assert chime_kall[0].data["message"].startswith("Brannalarm! Røyk i")
    iphone = push_kall[SARAH][0].data
    assert iphone["title"] == "🔥 Brannalarm"
    assert iphone["data"]["push"]["interruption-level"] == "critical"

    await _gaa_frem(hass, freezer, 1)
    assert len(chime_kall) == 2 and len(push_kall[KV]) == 2

    # Røyken er borte: beskjed på push, men alarmen må fortsatt kvitteres.
    hass.states.async_set("binary_sensor.royk_kjeller", "off")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert push_kall[KV][-1].data["title"] == "Røyken er borte"
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "on"
    assert len(chime_kall) == 2

    hass.bus.async_fire("mobile_app_notification_action", {"action": "TTSSONER_KVITTER_brann"})
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "off"
    await _gaa_frem(hass, freezer, 3)
    assert len(chime_kall) == 2


async def test_brannmelder_uten_kontakt_er_ikke_brann(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("binary_sensor.royk_kjeller", "off")
    await _sett_opp(hass, freezer, "10:00:00", brann_sensorer=["binary_sensor.royk_kjeller"])
    hass.states.async_set("binary_sensor.royk_kjeller", "unavailable")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "off"
    assert chime_kall == [] and push_kall[KV] == []


async def test_sover_pa_gjesterommet_bryter(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "23:00:00")
    bryter = "switch.tts_soner_sover_pa_gjesterommet"
    assert hass.states.get(bryter).state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": bryter}, blocking=True)
    await _si(hass, "God natt")
    await _vent_paa_ko(hass)
    assert "media_player.gjesterom" not in _maal(chime_kall[0])
    assert "media_player.kjokken" in _maal(chime_kall[0])


async def test_sover_pa_gjesterommet_spiller_natta_der_om_morgenen(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "23:00:00")
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.tts_soner_sover_pa_gjesterommet"},
        blocking=True,
    )
    await _si(hass, "Posten har kommet")
    await _vent_paa_ko(hass)
    assert "media_player.gjesterom" not in _maal(chime_kall[0])
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").attributes["i_gjesterom_ko"] == 1

    # Fortsatt natt: ingenting skjer.
    await _gaa_frem(hass, freezer, 30)
    assert len(chime_kall) == 1

    # Dagtid: bare gjesterommet får meldingen den gikk glipp av.
    freezer.move_to(datetime.fromisoformat("2026-12-09T07:00:00+01:00"))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert len(chime_kall) == 2
    assert chime_kall[1].data["message"] == "Posten har kommet"
    assert _maal(chime_kall[1]) == ["media_player.gjesterom"]
    assert hass.states.get("sensor.tts_soner_aktive_hoyttalere").attributes["i_gjesterom_ko"] == 0


async def test_overnattingsgjester_far_ikke_meldinger_om_morgenen(hass, freezer, chime_kall):
    await _sett_opp(hass, freezer, "23:00:00")
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.tts_soner_overnattingsgjester"}, blocking=True,
    )
    await _si(hass, "Posten har kommet")
    await _vent_paa_ko(hass)
    freezer.move_to(datetime.fromisoformat("2026-12-09T07:00:00+01:00"))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert len(chime_kall) == 1
    assert "media_player.gjesterom" not in _maal(chime_kall[0])


async def test_delvis_leggetid_soverom_stille_fellesareal_spiller(hass, freezer, chime_kall):
    """Én sover: soverommet er stille, fellesareal spiller. Alle sover: nattkø."""
    await _sett_opp(
        hass, freezer, "14:00:00", babyrom=[], soverom=["media_player.soverom"],
        sovn_sensorer=["binary_sensor.sover2"], leggemodus="delvis",
    )
    hass.states.async_set("binary_sensor.sover", "on")
    hass.states.async_set("binary_sensor.sover2", "off")
    await hass.async_block_till_done()
    svar = await _si(hass, "Post", vent=False)
    assert svar["status"] != "nattko"
    await _vent_paa_ko(hass)
    maal = _maal(chime_kall[-1])
    assert "media_player.kjokken" in maal and "media_player.soverom" not in maal
    # Advarsler slipper gjennom på soverommet (standard natteregel).
    await _si(hass, "Vann", prioritet="advarsel", vent=False)
    await _vent_paa_ko(hass)
    assert "media_player.soverom" in _maal(chime_kall[-1])

    hass.states.async_set("binary_sensor.sover2", "on")
    await hass.async_block_till_done()
    assert (await _si(hass, "Natt", vent=False))["status"] == "nattko"


async def test_brannmelder_som_faller_ut_under_brann_er_ikke_roykfri(
    hass, freezer, chime_kall, push_kall
):
    """En røykvarsler som brenner opp (utilgjengelig) betyr ikke at røyken er borte."""
    _mobiler(hass)
    hass.states.async_set("binary_sensor.royk_kjeller", "off")
    await _sett_opp(hass, freezer, "10:00:00", brann_sensorer=["binary_sensor.royk_kjeller"])
    hass.states.async_set("binary_sensor.royk_kjeller", "on")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    hass.states.async_set("binary_sensor.royk_kjeller", "unavailable")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert all(k.data.get("title") != "Røyken er borte" for k in push_kall[KV])
    liste = hass.config_entries.async_entries(DOMAIN)[0].runtime_data.alarmliste
    assert {r["id"]: r["status"] for r in liste.liste()} == {"brann": "ny"}
    # Tilbake og uten røyk: nå er den borte
    hass.states.async_set("binary_sensor.royk_kjeller", "off")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert push_kall[KV][-1].data["title"] == "Røyken er borte"
    assert {r["id"]: r["status"] for r in liste.liste()} == {"brann": "normal"}


# --- Alarmer som skal høres ------------------------------------------------------

SIKRING = (
    "Sikring truet. 50.4 A. Billading stoppet og alle prioriterte laster koblet ut. "
    "Størst akkurat nå: bereder 1,8 kW, ventilasjon 0,8 kW, soverom varme 0,8 kW."
)


async def test_lang_alarm_kortes_og_caches(hass, freezer, chime_kall, push_kall):
    """En lang alarm leses kortere, så Chime TTS rekker den før tidsgrensen."""
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, SIKRING, prioritet="alarm")
    await _vent_paa_ko(hass)
    data = chime_kall[0].data
    assert data["message"] == (
        "Sikring truet. 50.4 A. Billading stoppet og alle prioriterte laster koblet ut."
    )
    assert data["cache"] is True
    assert push_kall[KV][0].data["message"] == SIKRING  # Push får hele teksten.

    # Samme tekst som advarsel leses i sin helhet (under 250 tegn).
    chime_kall.clear()
    await _varsle(hass, SIKRING, prioritet="advarsel")
    await _vent_paa_ko(hass)
    assert chime_kall[0].data["message"] == SIKRING


async def test_alarm_som_feiler_provs_igjen_enklere(hass, freezer, push_kall):
    kall: list[ServiceCall] = []

    async def _say(call: ServiceCall) -> None:
        kall.append(call)
        if len(kall) == 1:
            raise HomeAssistantError("Service call timed out after 80.0s")

    hass.services.async_register("chime_tts", "say", _say)
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje!", prioritet="alarm", kvittering=True, alarm_id="vann")
    await _vent_paa_ko(hass)
    assert len(kall) == 2
    assert kall[0].data["repeat"] == 2
    assert "repeat" not in kall[1].data
    assert kall[1].data["announce"] is False and kall[1].data["fade_audio"] is False

    # Vanlige meldinger prøves ikke igjen.
    kall.clear()
    kall.append(None)  # Neste kall er nummer to: feiler ikke, så legg inn en feil selv.

    async def _feil(call: ServiceCall) -> None:
        kall.append(call)
        raise HomeAssistantError("feil")

    hass.services.async_register("chime_tts", "say", _feil)
    with pytest.raises(HomeAssistantError):
        await _si(hass, "Hei")
    assert len(kall) == 2


async def test_alarm_kvittert_mens_talen_lages_spilles_ikke(
    hass, freezer, chime_kall, push_kall, monkeypatch
):
    from custom_components.tts_soner import manager as manager_modul

    slipp = asyncio.Event()
    startet = asyncio.Event()

    async def _treg_tale(self, stemme, melding, grense):
        startet.set()
        await slipp.wait()
        return 0.1

    monkeypatch.setattr(manager_modul.TtsSonerManager, "_lag_tale", _treg_tale)
    hass.services.async_register("media_player", "media_stop", lambda call: None)
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje!", prioritet="alarm", kvittering=True, alarm_id="vann")
    await asyncio.wait_for(startet.wait(), 5)
    await hass.services.async_call(DOMAIN, "kvitter", {"alarm_id": "vann"}, blocking=True)
    slipp.set()
    await _vent_paa_ko(hass)
    assert chime_kall == []


async def test_alarm_gjentakelser_hoper_seg_ikke_opp(hass, freezer, push_kall):
    henger = asyncio.Event()
    spilt: list[str] = []

    async def _say(call: ServiceCall) -> None:
        spilt.append(call.data["message"])
        await henger.wait()

    hass.services.async_register("chime_tts", "say", _say)
    entry = await _sett_opp(hass, freezer, "10:00:00")
    manager = entry.runtime_data
    await _varsle(hass, "Vannlekkasje!", prioritet="alarm", kvittering=True, alarm_id="vann")
    for _ in range(20):
        await asyncio.sleep(0)
    assert spilt == ["Vannlekkasje!"]  # Henger i avspillingen.
    alarm = manager.alarmer.alarmer["vann"]
    for _ in range(3):
        await manager._async_gjenta_alarm(alarm)
    assert [j.alarm_id for j in manager._ko] == ["vann"]

    # Samme alarm_id på nytt: den gamle teksten i køen fjernes.
    await _varsle(hass, "Vannlekkasje på badet!", prioritet="alarm", kvittering=True,
                  alarm_id="vann")
    assert [j.melding for j in manager._ko] == ["Vannlekkasje på badet!"]
    henger.set()
    await _vent_paa_ko(hass)


async def test_push_false_gir_ingen_push_naar_alle_er_ute(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("person.a", "not_home")
    await _sett_opp(hass, freezer, "10:00:00", borte_personer=["person.a"])
    svar = await _varsle(hass, "Vaskemaskinen er ferdig", varsle_tts=True, push=False)
    assert svar["hoyttalere"]["status"] == "borte"
    assert push_kall[KV] == [] and push_kall[SARAH] == []
    # Bare én mottaker valgt: de andre får heller ikke en ekstra.
    await _varsle(hass, "Posten", varsle_tts=True, mottakere=[KV])
    assert len(push_kall[KV]) == 1 and push_kall[SARAH] == []


async def test_brannalarm_gaar_ogsaa_til_telefon_med_push_av(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("binary_sensor.royk_kjeller", "off")
    entry = await _sett_opp(hass, freezer, "10:00:00", brann_sensorer=["binary_sensor.royk_kjeller"])
    entry.runtime_data.push_av.add(SARAH)
    await _varsle(hass, "Vanlig info")
    assert push_kall[SARAH] == []
    hass.states.async_set("binary_sensor.royk_kjeller", "on")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert push_kall[SARAH][0].data["title"] == "🔥 Brannalarm"


async def test_diagnostikk_skjuler_mottakere(hass, freezer, chime_kall, push_kall):
    from custom_components.tts_soner.diagnostics import async_get_config_entry_diagnostics

    entry = await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje!", prioritet="alarm", kvittering=True, alarm_id="vann")
    await _vent_paa_ko(hass)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["oppsett"]["mottakere"] == "**REDACTED**"
    assert diag["chime_tts"] is True
    assert diag["alarmer"][0]["id"] == "vann" and "mottakere" not in diag["alarmer"][0]
    assert diag["tilstand"]["modus"] == "Normal"


async def test_telefonen_hjemme_venter_paa_doren(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("person.a", "not_home")
    hass.states.async_set("binary_sensor.inngangsdor", "off")
    await _sett_opp(hass, freezer, "10:00:00", borte_personer=["person.a"],
                    hjemkomst_sensorer=["binary_sensor.inngangsdor"], hjemkomst_vent=2)
    ko = "todo.tts_soner_nattko"
    await _si(hass, "Posten har kommet", vent=False)
    assert hass.states.get(ko).state == "1"

    # Telefonen melder hjemme i oppkjørselen: vent på døren.
    hass.states.async_set("person.a", "home")
    await _gaa_frem(hass, freezer, 1)
    assert hass.states.get(ko).state == "1"
    # Døren åpnes: spilles etter ventetiden (2 min), ikke etter reserven på 10.
    hass.states.async_set("binary_sensor.inngangsdor", "on")
    await _gaa_frem(hass, freezer, 1)
    assert hass.states.get(ko).state == "1"
    await _gaa_frem(hass, freezer, 1)
    assert hass.states.get(ko).state == "0"


async def test_telefonen_hjemme_uten_doren_spilles_etter_reserve(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("person.a", "not_home")
    hass.states.async_set("binary_sensor.inngangsdor", "off")
    await _sett_opp(hass, freezer, "10:00:00", borte_personer=["person.a"],
                    hjemkomst_sensorer=["binary_sensor.inngangsdor"])
    ko = "todo.tts_soner_nattko"
    await _si(hass, "Posten har kommet", vent=False)
    hass.states.async_set("person.a", "home")
    await _gaa_frem(hass, freezer, 19)
    assert hass.states.get(ko).state == "1"
    await _gaa_frem(hass, freezer, 1)
    assert hass.states.get(ko).state == "0"


async def test_ble_sporer_inne_spiller_koen_med_en_gang(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("person.a", "not_home")
    hass.states.async_set("device_tracker.telefon_ble", "not_home")
    hass.states.async_set("binary_sensor.inngangsdor", "off")
    await _sett_opp(hass, freezer, "10:00:00", borte_personer=["person.a"],
                    hjemme_tegn=["device_tracker.telefon_ble"],
                    hjemkomst_sensorer=["binary_sensor.inngangsdor"])
    ko = "todo.tts_soner_nattko"
    await _si(hass, "Posten har kommet", vent=False)
    assert hass.states.get(ko).state == "1"
    hass.states.async_set("device_tracker.telefon_ble", "home")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert hass.states.get(ko).state == "0"


# --- Julemodus --------------------------------------------------------------------


def _falsk_modell(hass, svar="Ho ho ho, vaskemaskinen er ferdig!", feil=False):
    """Falsk ai_task.generate_data og conversation.process som husker kallene."""
    from homeassistant.core import SupportsResponse

    kall: list[ServiceCall] = []

    async def _ai(call: ServiceCall):
        kall.append(call)
        if feil:
            raise HomeAssistantError("modellen er nede")
        return {"conversation_id": "x", "data": svar}

    async def _samtale(call: ServiceCall):
        kall.append(call)
        return {"response": {"response_type": "action_done",
                             "speech": {"plain": {"speech": svar}}}}

    hass.services.async_register("ai_task", "generate_data", _ai,
                                 supports_response=SupportsResponse.ONLY)
    hass.services.async_register("conversation", "process", _samtale,
                                 supports_response=SupportsResponse.OPTIONAL)
    return kall


async def _jul_pa(hass, entry):
    entry.runtime_data.tilstand.julemodus = True


async def test_julemodus_skriver_om_meldingen(hass, freezer, chime_kall, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    modell = _falsk_modell(hass)
    entry = await _sett_opp(hass, freezer, "10:00:00",
                            jul_agent="ai_task.gemma")
    await _jul_pa(hass, entry)
    svar = await _si(hass, "Vaskemaskinen er ferdig")
    assert svar["julemelding"] == "Ho ho ho, vaskemaskinen er ferdig!"
    assert chime_kall[-1].data["message"] == "Ho ho ho, vaskemaskinen er ferdig!"
    assert modell[0].data["entity_id"] == "ai_task.gemma"
    assert modell[0].data["instructions"].endswith("Varsel: Vaskemaskinen er ferdig")
    # Siste varsel og gjenta siste beholder originalen.
    assert entry.runtime_data.siste_spilt[0] == "Vaskemaskinen er ferdig"


async def test_julemodus_av_rorer_ikke_meldingen(hass, freezer, chime_kall, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    modell = _falsk_modell(hass)
    await _sett_opp(hass, freezer, "10:00:00")
    svar = await _si(hass, "Hei")
    assert "julemelding" not in svar
    assert not modell
    assert chime_kall[-1].data["message"] == "Hei"


async def test_julemodus_leser_originalen_naar_modellen_feiler(
    hass, freezer, chime_kall, monkeypatch
):
    _falsk_tale(monkeypatch, hass, {})
    _falsk_modell(hass, feil=True)
    entry = await _sett_opp(hass, freezer, "10:00:00")
    await _jul_pa(hass, entry)
    svar = await _si(hass, "Hei")
    assert "julemelding" not in svar
    assert chime_kall[-1].data["message"] == "Hei"


async def test_julemodus_leser_originalen_naar_modellen_er_treg(
    hass, freezer, chime_kall, monkeypatch
):
    _falsk_tale(monkeypatch, hass, {})

    async def _treg(self, melding):
        # Klokka står stille i testene: tidsavbruddet kommer som det ville gjort.
        raise TimeoutError

    monkeypatch.setattr(
        "custom_components.tts_soner.manager.TtsSonerManager._spor_modellen", _treg
    )
    entry = await _sett_opp(hass, freezer, "10:00:00", jul_sekunder=2)
    await _jul_pa(hass, entry)
    svar = await _si(hass, "Hei")
    assert "julemelding" not in svar
    assert chime_kall[-1].data["message"] == "Hei"


async def test_julemodus_hopper_over_alarm(hass, freezer, chime_kall, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    modell = _falsk_modell(hass)
    entry = await _sett_opp(hass, freezer, "10:00:00")
    await _jul_pa(hass, entry)
    await _si(hass, "Brann i kjelleren", prioritet="alarm")
    assert not modell
    assert chime_kall[-1].data["message"] == "Brann i kjelleren"


async def test_julemodus_husker_omskrivingen(hass, freezer, chime_kall, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    modell = _falsk_modell(hass)
    entry = await _sett_opp(hass, freezer, "10:00:00")
    await _jul_pa(hass, entry)
    await _si(hass, "Hei")
    await _si(hass, "Hei")
    assert len(modell) == 1
    assert "entity_id" not in modell[0].data  # standard AI-oppgave


async def test_julemodus_med_samtaleagent(hass, freezer, chime_kall, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    modell = _falsk_modell(hass, svar="«God jul, posten er kommet!» 🎄")
    entry = await _sett_opp(hass, freezer, "10:00:00", jul_agent="conversation.gemma")
    await _jul_pa(hass, entry)
    svar = await _si(hass, "Posten er kommet")
    assert modell[0].data["agent_id"] == "conversation.gemma"
    assert svar["julemelding"] == "God jul, posten er kommet!"


async def test_julemodus_hviler_etter_feil(hass, freezer, chime_kall, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    modell = _falsk_modell(hass, feil=True)
    entry = await _sett_opp(hass, freezer, "10:00:00")
    await _jul_pa(hass, entry)
    await _si(hass, "Hei")
    await _si(hass, "Hallo")
    # Modellen er nede: neste melding venter ikke på den igjen.
    assert len(modell) == 1
    assert chime_kall[-1].data["message"] == "Hallo"


async def test_julemodus_nekter_innebygd_agent(hass, freezer, chime_kall, monkeypatch):
    _falsk_tale(monkeypatch, hass, {})
    modell = _falsk_modell(hass)
    entry = await _sett_opp(hass, freezer, "10:00:00",
                            jul_agent="conversation.home_assistant")
    await _jul_pa(hass, entry)
    svar = await _si(hass, "Slå av lyset i stua")
    assert not modell
    assert "julemelding" not in svar
    assert chime_kall[-1].data["message"] == "Slå av lyset i stua"


async def test_julemodus_ny_instruks_glemmer_gammel_tekst(
    hass, freezer, chime_kall, monkeypatch
):
    _falsk_tale(monkeypatch, hass, {})
    modell = _falsk_modell(hass)
    entry = await _sett_opp(hass, freezer, "10:00:00")
    await _jul_pa(hass, entry)
    await _si(hass, "Hei")
    manager = entry.runtime_data
    assert manager.oppdater_direkte({**entry.options, "jul_instruks": "Skriv på rim."})
    await _si(hass, "Hei")
    assert len(modell) == 2
    assert modell[1].data["instructions"].startswith("Skriv på rim.")


def test_rens_jul():
    from custom_components.tts_soner.manager import rens_jul

    assert rens_jul("<think>hmm</think>**Ho ho ho!** Posten er her.") == "Ho ho ho! Posten er her."
    assert rens_jul("Svar: «God jul»") == "God jul"


# --- Rettelser: tom tale, sletting, stopp-grense og køposisjon ------------------


async def test_varsle_med_bare_emoji_sender_push_uten_hoyttalere(
    hass, freezer, chime_kall, push_kall
):
    entry = await _sett_opp(hass, freezer, "10:00:00")
    manager = entry.runtime_data
    svar = await _varsle(hass, "🔥", prioritet="alarm", kvittering=True, alarm_id="brann")
    await _vent_paa_ko(hass)
    assert sorted(svar["push"]) == [KV, SARAH]
    assert svar["hoyttalere"] == {"status": "ikke_bedt_om"}
    assert chime_kall == []
    # Alarmen er registrert, men gjentakelsene skal heller ikke prøve å lese opp.
    alarm = manager.alarmer.alarmer["brann"]
    assert alarm["soner"] is False and alarm["ekstra"] is False
    await manager._async_gjenta_alarm(alarm)
    await _vent_paa_ko(hass)
    assert chime_kall == []
    assert len(push_kall[KV]) == 2


async def test_sletting_fjerner_alarmliste_og_statistikk(hass, freezer, chime_kall):
    from unittest.mock import AsyncMock, patch

    from custom_components.tts_soner.alarmliste import AlarmListe
    from custom_components.tts_soner.statistikk import Avspillinger

    entry = await _sett_opp(hass, freezer, "10:00:00")
    with (
        patch.object(AlarmListe, "async_slett_fil", AsyncMock()) as liste,
        patch.object(Avspillinger, "async_slett_fil", AsyncMock()) as statistikk,
    ):
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    liste.assert_awaited_once()
    statistikk.assert_awaited_once()


async def test_kvittering_henger_ikke_naar_media_stop_henger(
    hass, freezer, push_kall, monkeypatch
):
    from custom_components.tts_soner import manager as manager_modul

    monkeypatch.setattr(manager_modul, "STOPP_GRENSE", 0.2)
    slipp = asyncio.Event()
    spilt: list[str] = []

    async def _say(call: ServiceCall) -> None:
        spilt.append(call.data["message"])
        await slipp.wait()

    async def _henger(call: ServiceCall) -> None:
        await asyncio.Event().wait()

    hass.services.async_register("chime_tts", "say", _say)
    hass.services.async_register("media_player", "media_stop", _henger)
    entry = await _sett_opp(hass, freezer, "10:00:00")
    manager = entry.runtime_data
    await _varsle(hass, "Vannlekkasje!", prioritet="alarm", kvittering=True, alarm_id="vann")
    for _ in range(50):
        if spilt:
            break
        await asyncio.sleep(0)
    assert spilt == ["Vannlekkasje!"]
    oppgave = asyncio.ensure_future(manager.async_kvitter("vann"))
    for _ in range(20):
        await asyncio.sleep(0)
    assert not oppgave.done()  # Venter på media_stop som henger.
    # Klokka står stille i testene: flytt den forbi grensen.
    freezer.tick(1)
    async_fire_time_changed(hass)
    ider = await asyncio.wait_for(oppgave, 5)
    assert ider == ["vann"]
    slipp.set()
    await _vent_paa_ko(hass)


async def test_alarm_melder_riktig_plass_i_koen(hass, freezer):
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
    svar = await _si(hass, "ALARM", prioritet="alarm", vent=False)
    assert svar["foran_i_ko"] == 0
    vanlig = await _si(hass, "fire", vent=False)
    assert vanlig["foran_i_ko"] == 3
    slipp.set()
    await _vent_paa_ko(hass)


async def test_lagre_uten_endringer_og_loggdager_uten_omlasting(
    hass, freezer, chime_kall, hass_ws_client
):
    entry = await _sett_opp(hass, freezer, None, ekstra=[])
    manager = entry.runtime_data
    klient = await hass_ws_client(hass)
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {}})
    assert (await klient.receive_json())["success"]
    await hass.async_block_till_done()
    assert entry.runtime_data is manager
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {"logg_dager": 3}})
    assert (await klient.receive_json())["success"]
    await hass.async_block_till_done()
    assert entry.runtime_data is manager
    assert manager.logg.dager == manager.alarmliste.dager == manager.statistikk.dager == 3


async def test_endrede_mottakere_laster_pa_nytt(hass, freezer, chime_kall, hass_ws_client):
    """Push-bryterne lages ved oppstart, så nye mottakere krever omlasting."""
    entry = await _sett_opp(hass, freezer, None, ekstra=[])
    manager = entry.runtime_data
    klient = await hass_ws_client(hass)
    await klient.send_json_auto_id({"type": "tts_soner/lagre", "endringer": {
        "mottakere": [KV]}})
    assert (await klient.receive_json())["success"]
    await hass.async_block_till_done()
    assert entry.runtime_data is not manager


async def test_kvittering_avbryter_den_som_venter_pa_alarmen(hass, freezer, push_kall):
    slipp = asyncio.Event()
    spilt: list[str] = []

    async def _say(call: ServiceCall) -> None:
        spilt.append(call.data["message"])
        await slipp.wait()

    hass.services.async_register("chime_tts", "say", _say)
    hass.services.async_register("media_player", "media_stop", lambda call: None)
    entry = await _sett_opp(hass, freezer, "10:00:00")
    manager = entry.runtime_data
    await _si(hass, "Opptatt", vent=False)
    for _ in range(50):
        if spilt:
            break
        await asyncio.sleep(0)
    venter = asyncio.ensure_future(
        manager.async_say("Alarm", "alarm", vent=True, alarm_id="vann")
    )
    for _ in range(20):
        await asyncio.sleep(0)
    await manager._stopp_lyd(["vann"])
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(venter, 5)
    slipp.set()
    await _vent_paa_ko(hass)
    assert spilt == ["Opptatt"]


async def test_provespilling_krever_admin(
    hass, freezer, chime_kall, hass_ws_client, hass_read_only_access_token
):
    # Klokka står ikke stille her: innloggingen sjekker at nøkkelen er gyldig nå.
    await _sett_opp(hass, freezer, None)
    klient = await hass_ws_client(hass, hass_read_only_access_token)
    await klient.send_json_auto_id(
        {"type": "tts_soner/prov", "entity_id": "media_player.kjokken"}
    )
    svar = await klient.receive_json()
    assert not svar["success"]
    assert svar["error"]["code"] == "unauthorized"
    assert chime_kall == []


async def test_gjentakelse_av_advarsel_venter_mens_alle_sover(hass, freezer, chime_kall, push_kall):
    """En advarsel som må kvitteres, havner i nattkøen. Gjentakelsene skal heller
    ikke spille på sonene om natta, bare push og verkstedet."""
    await _sett_opp(hass, freezer, "06:00:00")
    hass.states.async_set("binary_sensor.sover", "on")
    await hass.async_block_till_done()
    svar = await _varsle(hass, "Fryseren er varm", prioritet="advarsel",
                         kvittering=True, alarm_id="fryser", gjenta_hvert=2)
    await _vent_paa_ko(hass)
    assert svar["hoyttalere"]["status"] == "nattko"
    assert [_maal(k) for k in chime_kall] == [[VERKSTED]]

    await _gaa_frem(hass, freezer, 2)
    assert len(push_kall[KV]) == 2  # Push gjentas som før.
    assert [_maal(k) for k in chime_kall] == [[VERKSTED], [VERKSTED]]

    # Ingen sover lenger: nattkøen spilles, og gjentakelsene går til sonene igjen.
    hass.states.async_set("binary_sensor.sover", "off")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    await _gaa_frem(hass, freezer, 2)
    assert "media_player.stue" in _maal(chime_kall[-1])

