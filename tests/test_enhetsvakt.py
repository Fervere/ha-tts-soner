"""Tester enhetsvakten: ren logikk og inne i en (test-)Home Assistant."""

from datetime import datetime, time, timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tts_soner.const import DOMAIN
from custom_components.tts_soner.enhetsvakt import (
    Funn,
    Oppsett,
    entitetstype,
    grupper,
    hoyeste_prioritet,
    kort_navn,
    linje,
    samlemelding,
    straksmelding,
    vurder,
)

KV = "mobile_app_kv"
SARAH = "mobile_app_sarah"
OSLO = dt_util.get_time_zone("Europe/Oslo")
NA = datetime(2026, 12, 8, 10, 0, tzinfo=OSLO)


# --- Ren logikk ------------------------------------------------------------------


def test_entitetstype():
    assert entitetstype("binary_sensor", "smoke", "mqtt", None) == "sikkerhet"
    assert entitetstype("lock", None, "zwave_js", None) == "sikkerhet"
    assert entitetstype("binary_sensor", "problem", "brother", None) == "problem"
    assert entitetstype("sensor", "enum", "uptime_kuma", "status") == "tjeneste"
    assert entitetstype("sensor", None, "uptime_kuma", "response_time") == "vanlig"
    assert entitetstype("sensor", "temperature", "mqtt", None) == "vanlig"
    # Ting som ikke sier noe om at utstyr virker, og våre egne.
    assert entitetstype("button", None, "mqtt", None) is None
    assert entitetstype("sensor", None, DOMAIN, None) is None
    # Effektstyring varsler selv om avvik og samlesensorer gjennom TTS-soner.
    assert entitetstype("binary_sensor", "problem", "effektstyring", None) is None
    assert entitetstype("sensor", "power", "effektstyring", None) == "vanlig"


def test_vurder():
    assert vurder("sikkerhet", "unavailable") == "sikkerhet"
    assert vurder("sikkerhet", "off") is None
    assert vurder("problem", "on") == "problem"
    assert vurder("problem", "off") is None
    assert vurder("problem", "unavailable") == "frakoblet"
    assert vurder("tjeneste", "down") == "tjeneste"
    assert vurder("tjeneste", "pending") is None
    assert vurder("vanlig", "unavailable") == "frakoblet"
    assert vurder("vanlig", "unknown") is None
    assert vurder(None, "unavailable") is None


def _funn(entity_id, kategori, navn, enhet=None, enhet_id=None, rom=None, minutter=0):
    return Funn(entity_id, kategori, navn, "unavailable", NA - timedelta(minutes=minutter),
                enhet_id, enhet, rom)


def test_kort_navn():
    assert kort_navn("Tekniskrom støvsuger Margot Problem", "Tekniskrom støvsuger Margot") == "Problem"
    assert kort_navn("Røyk", "Brannmelder") == "Røyk"
    assert kort_navn("Brannmelder", "Brannmelder") == "Brannmelder"


def test_grupper_per_enhet_og_kategori():
    funn = [
        _funn("binary_sensor.b_royk", "sikkerhet", "Brannmelder Røyk", "Brannmelder", "d1", "Stue"),
        _funn("binary_sensor.b_test", "sikkerhet", "Brannmelder Test", "Brannmelder", "d1", "Stue"),
        _funn("sensor.temp", "frakoblet", "Temp ute", None, None, "Ute"),
        _funn("sensor.immich_status", "tjeneste", "Immich Status", "Immich", "d2"),
    ]
    g = grupper(funn)
    assert [x.kategori for x in g] == ["sikkerhet", "tjeneste", "frakoblet"]
    assert g[0].entiteter == ["binary_sensor.b_royk", "binary_sensor.b_test"]
    assert linje(g[0]) == "• Brannmelder (Stue): Røyk, Test"
    assert linje(g[2]) == "• Temp ute (Ute)"


def test_straksmelding():
    [g] = grupper([_funn("binary_sensor.b_royk", "sikkerhet", "Brannmelder Røyk",
                         "Brannmelder", "d1", "Stue")])
    assert straksmelding(g) == ("🛡️ Svarer ikke: Brannmelder", "Stue: Røyk har ikke kontakt.")
    [t] = grupper([_funn("sensor.immich_status", "tjeneste", "Immich Status", "Immich", "d2")])
    t.detalj = "https://immich.example"
    assert straksmelding(t) == (
        "🔴 Nede: Immich", "Uptime Kuma får ikke svar fra Immich (https://immich.example).",
    )


def test_samlemelding_kutter_lange_lister():
    funn = [_funn(f"sensor.s{i}", "frakoblet", f"Sensor {i}", f"Enhet {i:02}", f"d{i}")
            for i in range(20)]
    tittel, tekst = samlemelding(grupper(funn), fortsatt=3, maks_linjer=5)
    assert tittel == "🔌 Enhetsvakt: 20 nye feil"
    assert tekst.startswith("Frakoblet:\n• Enhet 00: Sensor 0")
    assert "… og 15 til. Se Varsling → Enhetsvakt." in tekst
    assert tekst.endswith("Fortsatt nede fra før: 3.")


def test_oppsett_og_prioritet():
    o = Oppsett.fra({})
    assert o.pa is False
    assert o.modus == {"sikkerhet": "straks", "problem": "straks",
                       "tjeneste": "straks", "frakoblet": "daglig"}
    assert o.samle_tid == time(18, 0)
    o = Oppsett.fra({"ev_pa": True, "ev_mottakere": ["notify.mobile_app_kv"],
                     "ev_samle_tid": "07:30", "ev_problem_modus": "tull",
                     "ev_frakoblet_vent": "x"})
    assert o.mottakere == ["mobile_app_kv"]
    assert o.samle_tid == time(7, 30)
    assert o.modus["problem"] == "straks"
    assert o.vent["frakoblet"] == 60
    assert hoyeste_prioritet(["info", "alarm", "advarsel"]) == "alarm"


# --- I Home Assistant ----------------------------------------------------------------


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def push_kall(hass: HomeAssistant) -> dict[str, list[ServiceCall]]:
    kall: dict[str, list[ServiceCall]] = {KV: [], SARAH: []}
    for navn in kall:
        async def _send(call: ServiceCall, navn=navn) -> None:
            kall[navn].append(call)

        hass.services.async_register("notify", navn, _send)
    return kall


def _lag_entitet(hass, kilde, entity_id, tilstand, *, enhet=None, rom=None,
                 klasse=None, plattform="test", oversettelse=None, navn=None):
    enhet_id = None
    if enhet:
        omrade = ar.async_get(hass).async_get_or_create(rom) if rom else None
        e = dr.async_get(hass).async_get_or_create(
            config_entry_id=kilde.entry_id, identifiers={("test", enhet)}, name=enhet,
        )
        if omrade:
            dr.async_get(hass).async_update_device(e.id, area_id=omrade.id)
        enhet_id = e.id
    domene, objekt = entity_id.split(".", 1)
    er.async_get(hass).async_get_or_create(
        domene, plattform, entity_id, suggested_object_id=objekt,
        config_entry=kilde, device_id=enhet_id, original_device_class=klasse,
        translation_key=oversettelse, original_name=navn,
    )
    hass.states.async_set(entity_id, tilstand, {"friendly_name": f"{enhet} {navn}" if enhet else navn})
    return enhet_id


async def _sett_opp(hass: HomeAssistant, freezer: FrozenDateTimeFactory, ekte_klokke=False, **endre):
    await hass.config.async_set_time_zone("Europe/Oslo")
    if not ekte_klokke:
        freezer.move_to(NA)
    kilde = MockConfigEntry(domain="test")
    kilde.add_to_hass(hass)
    enheter = {
        "royk": _lag_entitet(hass, kilde, "binary_sensor.brannmelder_royk", "unavailable",
                             enhet="Brannmelder", rom="Stue", klasse="smoke", navn="Røyk"),
        "skriver": _lag_entitet(hass, kilde, "binary_sensor.skriver_papirstopp", "on",
                                enhet="Skriver", klasse="problem", navn="Papirstopp"),
        "immich": _lag_entitet(hass, kilde, "sensor.immich_status", "down", enhet="Immich",
                               plattform="uptime_kuma", oversettelse="status", navn="Status"),
        "termometer": _lag_entitet(hass, kilde, "sensor.termometer_temp", "unavailable",
                                   enhet="Termometer", rom="Ute", navn="Temperatur"),
    }
    er.async_get(hass).async_get_or_create(
        "sensor", "uptime_kuma", "url", suggested_object_id="immich_monitored_url",
        config_entry=kilde, device_id=enheter["immich"],
    )
    hass.states.async_set("sensor.immich_monitored_url", "https://immich.example")
    hass.states.async_set("sensor.uten_register", "unavailable")
    entry = MockConfigEntry(
        domain=DOMAIN, title="TTS-soner", data={},
        options={
            "felles": ["media_player.kjokken"], "mottakere": [KV, SARAH],
            "ev_pa": True, "ev_mottakere": [KV],
            "ev_sikkerhet_vent": 0, "ev_problem_vent": 0, "ev_tjeneste_vent": 0,
            "ev_frakoblet_vent": 0, **endre,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry, enheter


async def _ferdig(hass, entry):
    """Vent til enhetsvakten er ferdig med det den holder på med."""
    await hass.async_block_till_done()
    async with entry.runtime_data.enhetsvakt._las:  # noqa: SLF001
        pass
    await hass.async_block_till_done()


async def _sjekk(hass, entry):
    await _ferdig(hass, entry)
    await entry.runtime_data.enhetsvakt.async_sjekk()
    await hass.async_block_till_done()


def _tittel(kall):
    return [k.data["title"] for k in kall if k.data["message"] != "clear_notification"]


async def test_straks_varsler_bare_valgte_mottakere_og_fjernes_naar_rettet(hass, freezer, push_kall):
    entry, _ = await _sett_opp(hass, freezer)
    await _sjekk(hass, entry)
    assert sorted(_tittel(push_kall[KV])) == [
        "⚠️ Problem: Skriver", "🔴 Nede: Immich", "🛡️ Svarer ikke: Brannmelder",
    ]
    assert push_kall[SARAH] == []
    tjeneste = next(k for k in push_kall[KV] if k.data["title"] == "🔴 Nede: Immich")
    assert tjeneste.data["message"] == "Uptime Kuma får ikke svar fra Immich (https://immich.example)."
    knapper = [a["title"] for a in tjeneste.data["data"]["actions"]]
    assert knapper == ["Åpne enheten", "Ignorer"]
    assert tjeneste.data["data"]["clickAction"].startswith("/config/devices/device/")
    # Ingen høyttaler: info og varsle_tts av.
    assert not hass.services.has_service("chime_tts", "say")

    # Neste sjekk sender ikke det samme på nytt.
    push_kall[KV].clear()
    await _sjekk(hass, entry)
    assert push_kall[KV] == []

    # Røykvarsleren er tilbake: varselet fjernes fra telefonen.
    hass.states.async_set("binary_sensor.brannmelder_royk", "off")
    await _sjekk(hass, entry)
    [fjern] = push_kall[KV]
    assert fjern.data["message"] == "clear_notification"
    assert fjern.data["data"]["tag"].startswith("tts_soner_ev_sikkerhet")

    status = entry.runtime_data.enhetsvakt.status()
    assert {g["kategori"] for g in status["grupper"]} == {"problem", "tjeneste", "frakoblet"}
    assert hass.states.get("sensor.tts_soner_enhetsvakt").state == "3"


async def test_samlemelding_bare_nye_og_paa_valgt_tid(hass, freezer, push_kall):
    entry, _ = await _sett_opp(hass, freezer, ev_samle_tid="10:05:00")
    await _sjekk(hass, entry)
    push_kall[KV].clear()

    freezer.move_to(NA.replace(minute=5, second=30))
    async_fire_time_changed(hass, NA.replace(minute=5, second=30))
    await _ferdig(hass, entry)
    [samle] = push_kall[KV]
    assert samle.data["title"] == "🔌 Enhetsvakt: 1 ny feil"
    assert samle.data["message"] == "Frakoblet:\n• Termometer (Ute): Temperatur"

    # Det samme rapporteres ikke igjen, men kan sendes med alt.
    svar = await hass.services.async_call(DOMAIN, "enhetsvakt_samlemelding", {},
                                          blocking=True, return_response=True)
    assert svar == {"sendt": False, "nye": 0, "fortsatt": 1}
    svar = await hass.services.async_call(DOMAIN, "enhetsvakt_samlemelding", {"alle": True},
                                          blocking=True, return_response=True)
    assert svar["sendt"] is True


async def test_ignorer_fra_knappen_fjerner_varselet(hass, freezer, push_kall):
    entry, _ = await _sett_opp(hass, freezer)
    await _sjekk(hass, entry)
    skriver = next(k for k in push_kall[KV] if k.data["title"] == "⚠️ Problem: Skriver")
    ignorer = skriver.data["data"]["actions"][1]["action"]
    push_kall[KV].clear()

    hass.bus.async_fire("mobile_app_notification_action", {"action": ignorer})
    await _ferdig(hass, entry)
    assert entry.options["ev_unntak"] == ["binary_sensor.skriver_papirstopp"]
    await _sjekk(hass, entry)
    [fjern] = push_kall[KV]
    assert fjern.data["message"] == "clear_notification"
    assert "binary_sensor.skriver_papirstopp" in entry.runtime_data.enhetsvakt.status()["ignorert"]
    # Endringen ble brukt uten at integrasjonen ble lastet på nytt.
    assert entry.state is ConfigEntryState.LOADED


async def test_av_sender_ingenting_og_kategori_av(hass, freezer, push_kall):
    entry, _ = await _sett_opp(hass, freezer, ev_pa=False)
    await _sjekk(hass, entry)
    assert push_kall[KV] == []
    assert entry.runtime_data.enhetsvakt.status()["pa"] is False

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "ev_pa": True, "ev_problem_modus": "av",
                        "ev_tjeneste_modus": "daglig"},
    )
    await hass.async_block_till_done()
    await _sjekk(hass, entry)
    assert _tittel(push_kall[KV]) == ["🛡️ Svarer ikke: Brannmelder"]


async def test_venter_til_feilen_har_vart_og_etter_oppstart(hass, freezer, push_kall):
    entry, _ = await _sett_opp(hass, freezer, ev_sikkerhet_vent=5, ev_problem_modus="av",
                               ev_tjeneste_modus="av")
    vakt = entry.runtime_data.enhetsvakt
    await _sjekk(hass, entry)
    assert push_kall[KV] == []
    freezer.tick(timedelta(minutes=5))
    vakt.oppstart_til = dt_util.now() + timedelta(minutes=10)
    await _sjekk(hass, entry)
    assert push_kall[KV] == []
    vakt.oppstart_til = dt_util.now()
    await _sjekk(hass, entry)
    assert _tittel(push_kall[KV]) == ["🛡️ Svarer ikke: Brannmelder"]


async def test_siden_viser_enhetsvakten_og_lagrer_uten_omlasting(hass, freezer, push_kall, hass_ws_client):
    # Ekte klokke: innloggingen til websocket sjekker tiden.
    entry, _ = await _sett_opp(hass, freezer, ekte_klokke=True, ev_pa=False)
    await _sjekk(hass, entry)
    klient = await hass_ws_client(hass)
    await klient.send_json({"id": 1, "type": f"{DOMAIN}/info"})
    svar = (await klient.receive_json())["result"]["entry"]
    assert len(svar["watch"]["grupper"]) == 4
    assert svar["values"]["ev_frakoblet_modus"] == "daglig"
    assert "enhetsvakt" in [s["name"] for s in svar["sections"]]
    manager = entry.runtime_data

    await klient.send_json({"id": 2, "type": f"{DOMAIN}/lagre", "endringer": {
        "ev_pa": True, "ev_mottakere": ["notify.mobile_app_sarah"], "ev_samle_tid": "07:15",
        "ev_unntak": ["sensor.termometer_temp"],
    }})
    assert (await klient.receive_json())["success"]
    await hass.async_block_till_done()
    assert entry.runtime_data is manager  # Ikke lastet på nytt.
    assert entry.options["ev_mottakere"] == [SARAH]
    assert manager.enhetsvakt.oppsett.samle_tid == time(7, 15)
    await _sjekk(hass, entry)
    assert push_kall[KV] == []
    assert len(push_kall[SARAH]) == 3
    assert all(g["kategori"] != "frakoblet" for g in manager.enhetsvakt.status()["grupper"])


# --- Forbedringer: mindre støy, ignorering, flomvern, mottakere ----------------------


async def test_frakoblet_bare_naar_hele_enheten_er_nede(hass, freezer, push_kall):
    entry, enheter = await _sett_opp(hass, freezer, ev_frakoblet_modus="straks")
    # Samme integrasjon som brannmelderen, så batteriet havner på samme enhet.
    brannmelder = dr.async_get(hass).async_get(enheter["royk"])
    # Home Assistant 2026.10+: én integrasjon per enhet (config_entry_id).
    kilde_id = getattr(brannmelder, "config_entry_id", None) or next(iter(brannmelder.config_entries))
    kilde = hass.config_entries.async_get_entry(kilde_id)
    # Støvsuger: et rom finnes ikke (utilgjengelig), men støvsugeren virker.
    _lag_entitet(hass, kilde, "sensor.pablo_rom_5", "unavailable", enhet="Pablo", navn="Rom 5")
    _lag_entitet(hass, kilde, "sensor.pablo_batteri", "88", enhet="Pablo", navn="Batteri")
    # Brannmelderen: røyk regnes som sikkerhet, batteriet skal ikke også gi «frakoblet».
    _lag_entitet(hass, kilde, "sensor.brannmelder_batteri", "unavailable", enhet="Brannmelder",
                 navn="Batteri")
    # Uten enhet: tas bare med når bryteren er på.
    _lag_entitet(hass, kilde, "sensor.malsensor", "unavailable", navn="Malsensor")
    await _sjekk(hass, entry)
    vakt = entry.runtime_data.enhetsvakt
    assert {g.tittel_navn: g.kategori for g in vakt.grupper} == {
        "Brannmelder": "sikkerhet", "Skriver": "problem", "Immich": "tjeneste",
        "Termometer": "frakoblet",
    }
    hass.config_entries.async_update_entry(entry, options={**entry.options, "ev_uten_enhet": True})
    await _sjekk(hass, entry)
    assert "Malsensor" in {g.tittel_navn for g in vakt.grupper}


async def test_ignorer_enhet_rom_og_integrasjon(hass, freezer, push_kall):
    entry, enheter = await _sett_opp(hass, freezer)
    await _sjekk(hass, entry)
    rom = ar.async_get(hass).async_get_area_by_name("Stue")
    svar = await hass.services.async_call(
        DOMAIN, "enhetsvakt_ignorer",
        {"device_id": [enheter["skriver"]], "area_id": [rom.id], "integrasjon": ["uptime_kuma"]},
        blocking=True, return_response=True,
    )
    assert set(svar["ignorert"]) == {"ev_unntak_enheter", "ev_unntak_omrader", "ev_unntak_integrasjoner"}
    push_kall[KV].clear()
    await _sjekk(hass, entry)
    vakt = entry.runtime_data.enhetsvakt
    assert [g.tittel_navn for g in vakt.grupper] == ["Termometer"]
    # Varslene om det som nå er ignorert, fjernes fra telefonen.
    assert sorted(k.data["message"] for k in push_kall[KV]) == ["clear_notification"] * 3
    status = vakt.status()
    assert [e["navn"] for e in status["ignorert_enheter"]] == ["Skriver"]
    assert [a["navn"] for a in status["ignorert_omrader"]] == ["Stue"]
    assert [i["id"] for i in status["ignorert_integrasjoner"]] == ["uptime_kuma"]
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "enhetsvakt_ignorer", {}, blocking=True)


async def test_mange_nye_feil_gir_ett_varsel(hass, freezer, push_kall):
    entry, _ = await _sett_opp(hass, freezer, ev_frakoblet_modus="straks",
                               ev_sikkerhet_modus="av", ev_problem_modus="av",
                               ev_tjeneste_modus="av")
    kilde = MockConfigEntry(domain="test")
    kilde.add_to_hass(hass)
    for i in range(4):
        _lag_entitet(hass, kilde, f"sensor.lampe_{i}", "unavailable", enhet=f"Lampe {i}", navn="Lys")
    await _sjekk(hass, entry)
    [samlet] = push_kall[KV]
    assert samlet.data["title"] == "🔌 Frakoblet: 5 nye"
    assert samlet.data["message"] == (
        "Mange feil på en gang (frakoblet utstyr):\n• Termometer (Ute): Temperatur\n"
        "• Lampe 0: Lys\n• Lampe 1: Lys\n• Lampe 2: Lys\n• Lampe 3: Lys"
    )

    # Det felles varselet blir stående til alle er rettet.
    push_kall[KV].clear()
    for i in range(4):
        hass.states.async_set(f"sensor.lampe_{i}", "on")
    await _sjekk(hass, entry)
    assert push_kall[KV] == []
    hass.states.async_set("sensor.termometer_temp", "3")
    await _sjekk(hass, entry)
    [fjern] = push_kall[KV]
    assert fjern.data["message"] == "clear_notification"
    assert fjern.data["data"]["tag"] == "tts_soner_ev_mange_frakoblet"


async def test_mottakere_er_paakrevd(hass, freezer, push_kall, hass_ws_client):
    entry, _ = await _sett_opp(hass, freezer, ekte_klokke=True, ev_pa=False, ev_mottakere=[])
    klient = await hass_ws_client(hass)
    await klient.send_json({"id": 1, "type": f"{DOMAIN}/lagre", "endringer": {"ev_pa": True}})
    svar = await klient.receive_json()
    assert not svar["success"]
    assert "mottaker" in svar["error"]["message"]
    # Slått på uten mottakere (eldre oppsett): sender ingenting, heller ikke til alle.
    hass.config_entries.async_update_entry(entry, options={**entry.options, "ev_pa": True})
    await _sjekk(hass, entry)
    assert push_kall[KV] == [] and push_kall[SARAH] == []
    assert entry.runtime_data.enhetsvakt.status()["mangler_mottakere"] is True
    svar = await hass.services.async_call(DOMAIN, "enhetsvakt_samlemelding", {"alle": True},
                                          blocking=True, return_response=True)
    assert svar["sendt"] is False


async def test_bare_administrator_kan_lagre(hass, freezer, push_kall, hass_ws_client, hass_read_only_access_token):
    entry, _ = await _sett_opp(hass, freezer, ekte_klokke=True)
    klient = await hass_ws_client(hass, hass_read_only_access_token)
    await klient.send_json({"id": 1, "type": f"{DOMAIN}/lagre", "endringer": {"ev_pa": False}})
    svar = await klient.receive_json()
    assert not svar["success"] and svar["error"]["code"] == "unauthorized"
    await klient.send_json({"id": 2, "type": f"{DOMAIN}/statistikk", "nullstill": True})
    svar = await klient.receive_json()
    assert not svar["success"] and svar["error"]["code"] == "unauthorized"
    await klient.send_json({"id": 3, "type": f"{DOMAIN}/info"})
    assert (await klient.receive_json())["success"]
    assert entry.options["ev_pa"] is True



async def test_lagres_ikke_i_loggen_som_standard(hass, freezer, push_kall):
    entry, _ = await _sett_opp(hass, freezer)
    await _sjekk(hass, entry)
    manager = entry.runtime_data
    assert len(_tittel(push_kall[KV])) == 3
    assert manager.logg.elementer == []
    assert hass.states.get("sensor.tts_soner_siste_varsel").attributes["historikk"] == []

    hass.config_entries.async_update_entry(entry, options={**entry.options, "ev_lagre": True})
    hass.states.async_set("binary_sensor.skriver_papirstopp", "off")
    await _sjekk(hass, entry)
    hass.states.async_set("binary_sensor.skriver_papirstopp", "on")
    await _sjekk(hass, entry)
    assert [e["tittel"] for e in manager.logg.elementer] == ["⚠️ Problem: Skriver"]


async def test_slett_varsler_fra_loggen(hass, freezer, push_kall, hass_ws_client, hass_read_only_access_token):
    entry, _ = await _sett_opp(hass, freezer, ekte_klokke=True, ev_pa=False)
    for tekst in ("En", "To", "Tre"):
        await hass.services.async_call(DOMAIN, "varsle", {"message": tekst}, blocking=True)
    logg = entry.runtime_data.logg
    ider = {e["melding"]: e["id"] for e in logg.elementer}
    vanlig = await hass_ws_client(hass, hass_read_only_access_token)
    await vanlig.send_json({"id": 1, "type": f"{DOMAIN}/slett_varsler", "ider": [ider["En"]]})
    assert (await vanlig.receive_json())["error"]["code"] == "unauthorized"
    klient = await hass_ws_client(hass)
    await klient.send_json({"id": 1, "type": f"{DOMAIN}/slett_varsler", "ider": [ider["En"], ider["Tre"], "finnes-ikke"]})
    svar = await klient.receive_json()
    assert svar["result"] == {"slettet": 2}
    assert [e["melding"] for e in logg.elementer] == ["To"]
    assert hass.states.get("sensor.tts_soner_siste_varsel").attributes["melding"] == "To"


async def test_advarsel_fra_enhetsvakten_i_alarmlista(hass, freezer, push_kall):
    entry, _ = await _sett_opp(hass, freezer)
    await _sjekk(hass, entry)
    liste = entry.runtime_data.alarmliste
    [rad] = liste.liste()  # Sikkerhet er advarsel som standard; resten er info.
    assert rad["kilde"] == "enhetsvakt" and rad["status"] == "ny"

    # Røykvarsleren er tilbake: lyseblå til noen kvitterer.
    hass.states.async_set("binary_sensor.brannmelder_royk", "off")
    await _sjekk(hass, entry)
    assert [r["status"] for r in liste.liste()] == ["normal"]
    await hass.services.async_call(DOMAIN, "kvitter", {"alarm_id": rad["id"]}, blocking=True)
    assert liste.liste() == []


async def test_feil_som_er_varslet_for_kommer_i_alarmlista_uten_ny_push(hass, freezer, push_kall):
    # Varslet som info før (slik det var før alarmlista), så endres prioriteten.
    entry, _ = await _sett_opp(hass, freezer, ev_sikkerhet_prioritet="info")
    await _sjekk(hass, entry)
    assert entry.runtime_data.alarmliste.liste() == []
    push_kall[KV].clear()

    entry.runtime_data.enhetsvakt.oppsett.prioritet["sikkerhet"] = "advarsel"
    await _sjekk(hass, entry)
    [rad] = entry.runtime_data.alarmliste.liste()
    assert rad["status"] == "ny" and rad["tittel"].startswith("🛡️ Svarer ikke")
    assert push_kall[KV] == []  # Ingen ny push.
