"""Alarmlista: blinker til kvittert, lyseblå når feilen gikk over av seg selv."""

from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.tts_soner.alarmliste import er_normal, sorter, status
from custom_components.tts_soner.const import DOMAIN

from test_integrasjon import (  # noqa: F401 - fixtures
    KV,
    auto_enable_custom_integrations,
    chime_kall,
    ingen_pause,
    push_kall,
    _mobiler,
    _sett_opp,
    _varsle,
    _vent_paa_ko,
)

LEKKASJE = "binary_sensor.vannlekkasje"


def _liste(hass: HomeAssistant) -> list[dict]:
    return hass.config_entries.async_entries(DOMAIN)[0].runtime_data.alarmliste.liste()


def _status(hass: HomeAssistant) -> dict[str, str]:
    return {r["id"]: r["status"] for r in _liste(hass)}


async def _kvitter(hass: HomeAssistant, alarm_id: str | None = None) -> dict:
    return await hass.services.async_call(
        DOMAIN, "kvitter", {"alarm_id": alarm_id} if alarm_id else {},
        blocking=True, return_response=True,
    )


# --- Ren logikk ---------------------------------------------------------------------


def test_status():
    assert status({"aktiv": True, "kvittert": None}) == "ny"
    assert status({"aktiv": False, "kvittert": None}) == "normal"
    assert status({"aktiv": True, "kvittert": "2026-12-08T10:00:00"}) == "kvittert"


def test_er_normal():
    assert er_normal("off", None) is True
    assert er_normal("on", None) is False
    assert er_normal("closed", "off, closed") is True
    assert er_normal("unavailable", None) is None
    assert er_normal(None, None) is None


def test_sorter_nye_forst_og_alarm_for_advarsel():
    rader = [
        {"id": "a", "aktiv": True, "kvittert": "x", "prioritet": "alarm", "sist": "3"},
        {"id": "b", "aktiv": False, "prioritet": "alarm", "sist": "4"},
        {"id": "c", "aktiv": True, "prioritet": "advarsel", "sist": "5"},
        {"id": "d", "aktiv": True, "prioritet": "alarm", "sist": "1"},
        {"id": "e", "aktiv": True, "prioritet": "alarm", "sist": "2"},
    ]
    assert [r["id"] for r in sorter(rader)] == ["e", "d", "c", "b", "a"]


# --- I Home Assistant ---------------------------------------------------------------


async def test_info_havner_ikke_i_lista(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Posten har kommet")
    await _varsle(hass, "Ikke i lista", prioritet="advarsel", alarmliste=False)
    assert _liste(hass) == []


async def test_gikk_over_av_seg_selv_blir_lyseblaa_til_kvittert(hass, freezer, chime_kall, push_kall):
    hass.states.async_set(LEKKASJE, "on")
    await _sett_opp(hass, freezer, "10:00:00")
    svar = await _varsle(hass, "Vannlekkasje i kjelleren", prioritet="advarsel",
                         alarm_id="vann", entitet=LEKKASJE)
    assert svar["alarmliste_id"] == "vann"
    assert _status(hass) == {"vann": "ny"}
    assert hass.states.get("sensor.tts_soner_alarmliste").state == "1"

    hass.states.async_set(LEKKASJE, "off")
    await hass.async_block_till_done()
    assert _status(hass) == {"vann": "normal"}
    assert hass.states.get("sensor.tts_soner_alarmliste").state == "1"

    assert (await _kvitter(hass, "vann"))["kvittert"] == ["vann"]
    assert _liste(hass) == []
    assert hass.states.get("sensor.tts_soner_alarmliste").state == "0"


async def test_kvittert_men_aktiv_blir_staende_til_feilen_er_borte(hass, freezer, chime_kall, push_kall):
    hass.states.async_set(LEKKASJE, "on")
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje", prioritet="alarm", alarm_id="vann", entitet=LEKKASJE)
    await _vent_paa_ko(hass)
    await _kvitter(hass, "vann")
    assert _status(hass) == {"vann": "kvittert"}
    assert hass.states.get("sensor.tts_soner_alarmliste").state == "0"

    hass.states.async_set(LEKKASJE, "off")
    await hass.async_block_till_done()
    assert _liste(hass) == []


async def test_samme_feil_igjen_blinker_paa_nytt(hass, freezer, chime_kall, push_kall):
    hass.states.async_set(LEKKASJE, "on")
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje", prioritet="advarsel", alarm_id="vann", entitet=LEKKASJE)
    await _kvitter(hass, "vann")
    await _varsle(hass, "Vannlekkasje igjen", prioritet="advarsel", alarm_id="vann", entitet=LEKKASJE)
    rad = _liste(hass)[0]
    assert rad["status"] == "ny" and rad["antall"] == 2 and rad["melding"] == "Vannlekkasje igjen"


async def test_engangsvarsel_forsvinner_naar_kvittert(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Noen ringte på", prioritet="advarsel")
    await _varsle(hass, "Garasjen åpen", prioritet="advarsel", alarm_id="garasje")
    assert sorted(_status(hass).values()) == ["ny", "ny"]

    # Alarm tilbake til normal fra en automasjon.
    await hass.services.async_call(DOMAIN, "normal", {"alarm_id": "garasje"}, blocking=True)
    assert _status(hass)["garasje"] == "normal"

    # Kvitter alle (knappen i panelet og «Kvitter alarm»-knappen).
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.tts_soner_kvitter_alarm"}, blocking=True
    )
    assert _liste(hass) == []


async def test_kvitter_fra_push_kvitterer_i_lista(hass, freezer, chime_kall, push_kall):
    _mobiler(hass)
    hass.states.async_set(LEKKASJE, "on")
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje!", prioritet="alarm", kvittering=True,
                  alarm_id="vann", entitet=LEKKASJE)
    await _vent_paa_ko(hass)
    assert push_kall[KV][0].data["data"]["actions"][0]["action"] == "TTSSONER_KVITTER_vann"
    hass.bus.async_fire("mobile_app_notification_action", {"action": "TTSSONER_KVITTER_vann"})
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "off"
    assert _status(hass) == {"vann": "kvittert"}


async def test_kvitter_i_lista_stopper_gjentakelsen(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje!", prioritet="alarm", kvittering=True,
                  alarm_id="vann", gjenta_hvert=2)
    await _vent_paa_ko(hass)
    await _kvitter(hass, "vann")
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "off"
    assert _liste(hass) == []


async def test_utlopt_alarm_blir_staende_ukvittert(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Test", prioritet="alarm", kvittering=True, alarm_id="t",
                  gjenta_hvert=0, maks_varighet=3)
    freezer.tick(timedelta(minutes=3))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.tts_soner_aktiv_alarm").state == "off"
    assert _status(hass) == {"t": "ny"}


async def test_brannalarm_i_lista(hass, freezer, chime_kall, push_kall):
    hass.states.async_set("binary_sensor.royk_kjeller", "off")
    await _sett_opp(hass, freezer, "10:00:00", brann_sensorer=["binary_sensor.royk_kjeller"])
    hass.states.async_set("binary_sensor.royk_kjeller", "on")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert _status(hass) == {"brann": "ny"}

    hass.states.async_set("binary_sensor.royk_kjeller", "off")
    await hass.async_block_till_done()
    await _vent_paa_ko(hass)
    assert _status(hass) == {"brann": "normal"}

    hass.bus.async_fire("mobile_app_notification_action", {"action": "TTSSONER_KVITTER_brann"})
    await hass.async_block_till_done()
    assert _liste(hass) == []


async def test_lista_overlever_omstart(hass, freezer, chime_kall, push_kall):
    hass.states.async_set(LEKKASJE, "on")
    entry = await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje", prioritet="advarsel", alarm_id="vann", entitet=LEKKASJE)
    freezer.tick(timedelta(seconds=5))  # Lagres på disk etter et sekund.
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _status(hass) == {"vann": "ny"}

    # Entiteten følges fortsatt etter omstart.
    hass.states.async_set(LEKKASJE, "off")
    await hass.async_block_till_done()
    assert _status(hass) == {"vann": "normal"}


# --- Historikk ----------------------------------------------------------------------


def _historikk(hass: HomeAssistant) -> list[dict]:
    return hass.config_entries.async_entries(DOMAIN)[0].runtime_data.alarmliste.historikk()


async def test_historikk_naar_den_kom_ble_kvittert_og_gikk_over(hass, freezer, chime_kall, push_kall):
    hass.states.async_set(LEKKASJE, "on")
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje", prioritet="alarm", alarm_id="vann", entitet=LEKKASJE)
    await _vent_paa_ko(hass)
    freezer.tick(timedelta(minutes=3))
    await _kvitter(hass, "vann")
    assert _historikk(hass) == []  # Fortsatt aktiv.
    freezer.tick(timedelta(minutes=7))
    hass.states.async_set(LEKKASJE, "off")
    await hass.async_block_till_done()

    [h] = _historikk(hass)
    assert h["id"] == "vann" and h["prioritet"] == "alarm" and h["grunn"] == "normal"
    assert h["til_kvittert_sek"] == 180
    assert h["aktiv_sek"] == 600
    assert [e["hva"] for e in h["hendelser"]] == ["kom", "kvittert", "normal"]


async def test_historikk_gikk_over_for_kvittering(hass, freezer, chime_kall, push_kall):
    hass.states.async_set(LEKKASJE, "on")
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Vannlekkasje", prioritet="advarsel", alarm_id="vann", entitet=LEKKASJE)
    freezer.tick(timedelta(minutes=2))
    hass.states.async_set(LEKKASJE, "off")
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=30))
    await _kvitter(hass, "vann")

    [h] = _historikk(hass)
    assert h["aktiv_sek"] == 120 and h["til_kvittert_sek"] == 1920
    assert [e["hva"] for e in h["hendelser"]] == ["kom", "normal", "kvittert"]


async def test_historikk_engangsvarsel_og_kom_igjen(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00")
    await _varsle(hass, "Garasjen åpen", prioritet="advarsel", alarm_id="garasje")
    freezer.tick(timedelta(minutes=1))
    await _varsle(hass, "Garasjen åpen", prioritet="advarsel", alarm_id="garasje")
    freezer.tick(timedelta(minutes=4))
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.tts_soner_kvitter_alarm"}, blocking=True
    )
    [h] = _historikk(hass)
    assert h["antall"] == 2 and h["aktiv_sek"] == 300
    assert [e["hva"] for e in h["hendelser"]] == ["kom", "kom igjen", "kvittert"]


async def test_historikk_ryddes_etter_loggdagene(hass, freezer, chime_kall, push_kall):
    await _sett_opp(hass, freezer, "10:00:00", logg_dager=7)
    await _varsle(hass, "Gammel", prioritet="advarsel")
    await _kvitter(hass)
    assert len(_historikk(hass)) == 1
    freezer.tick(timedelta(days=8))
    await _varsle(hass, "Ny", prioritet="advarsel")
    await _kvitter(hass)
    assert [h["melding"] for h in _historikk(hass)] == ["Ny"]
