"""Tester for regelmotoren. Kjøres uten Home Assistant: `pytest tests/test_logic.py`."""

import importlib.util
import sys
from datetime import time
from pathlib import Path

_STI = Path(__file__).parents[1] / "custom_components" / "tts_soner" / "logic.py"
_spec = importlib.util.spec_from_file_location("tts_soner_logic", _STI)
logic = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = logic  # dataclasses trenger modulen registrert
_spec.loader.exec_module(logic)

FELLES = ["media_player.kjokken", "media_player.stue"]
BABY = "media_player.soverom"
GJEST = "media_player.gjesterom"
EKSTRA = "media_player.verksted"
TEST = "media_player.respeaker"


def _h(**kw):
    return logic.Hoyttalere(
        felles=list(FELLES), babyrom=[BABY], gjesterom=[GJEST],
        ekstra=[EKSTRA], testhoyttalere=[TEST], **kw,
    )


def _plan(na, tilstand=None, prioritet="info", tilgjengelig=lambda _: True, **kw):
    return logic.lag_plan(_h(), tilstand or logic.Tilstand(), na,
                          prioritet, tilgjengelig, **kw)


def _grunn(plan):
    return {d.entity_id: d.grunn for d in plan.detaljer}


def test_formiddag_alle_spiller_med_volum_per_rolle():
    plan = _plan(time(10, 0))
    assert plan.maal == FELLES + [BABY, GJEST, EKSTRA]
    assert plan.modus == logic.MODUS_NORMAL
    assert plan.volumer == {
        "media_player.kjokken": 40, "media_player.stue": 40,
        BABY: 30, GJEST: 40, EKSTRA: 80,
    }
    niva = plan.volum_niva()
    assert niva[BABY] == 0.30 and niva[EKSTRA] == 0.80


def test_like_volum_gir_ett_tall_til_chime():
    t = logic.Tilstand(volum_babyrom=40, volum_ekstra=40)
    assert _plan(time(10, 0), t).volum_niva() == 0.40


def test_baby_sover_tar_ut_babyrom_og_setter_tak():
    plan = _plan(time(10, 0), logic.Tilstand(baby_sover=True))
    assert BABY not in plan.maal
    assert _grunn(plan)[BABY] == "baby sover"
    assert plan.modus == logic.MODUS_BABY
    assert plan.volumer["media_player.kjokken"] == 25
    assert plan.volumer[EKSTRA] == 80  # Verkstedet påvirkes ikke.


def test_kveld_uten_babyrom():
    plan = _plan(time(18, 0))
    assert plan.maal == FELLES + [GJEST, EKSTRA]


def test_natt_felles_og_gjesterom_med_nattvolum():
    plan = _plan(time(23, 0))
    assert plan.maal == FELLES + [GJEST, EKSTRA]
    assert plan.modus == logic.MODUS_NATT
    assert plan.volumer["media_player.stue"] == 25
    assert plan.volumer[GJEST] == 25


def test_gjesterom_folger_felles_volum():
    plan = _plan(time(10, 0), logic.Tilstand(volum_felles=55))
    assert plan.volumer[GJEST] == 55 == plan.volumer["media_player.stue"]
    plan = _plan(time(23, 0), logic.Tilstand(gjester=True))
    assert GJEST not in plan.maal
    assert _grunn(plan)[GJEST] == "gjester på besøk"


def test_alarm_om_natta_dempes_men_ikke_ekstra():
    t = logic.Tilstand(volum_alarm=90, volum_alarm_natt=40)
    dag = _plan(time(10, 0), t, "alarm")
    assert set(dag.volumer.values()) == {90}
    natt = _plan(time(23, 0), t, "alarm")
    assert natt.volumer[BABY] == 40 and natt.volumer["media_player.stue"] == 40
    assert natt.volumer[EKSTRA] == 90
    regler = _plan(time(23, 0), t, "alarm", alarm_modus=logic.ALARM_REGLER)
    assert regler.volumer["media_player.stue"] == 40 and regler.volumer[EKSTRA] == 90
    valgte = _plan(time(23, 0), t, "alarm", alarm_modus=logic.ALARM_VALGTE,
                   alarm_liste=[BABY, EKSTRA])
    assert valgte.volumer == {BABY: 40, EKSTRA: 90}
    # Standard 100 = ingen endring.
    assert set(_plan(time(23, 0), logic.Tilstand(), "alarm").volumer.values()) == {90}


def test_gjester_tar_ut_gjesterom():
    plan = _plan(time(10, 0), logic.Tilstand(gjester=True))
    assert GJEST not in plan.maal and BABY in plan.maal


def test_testmodus_bare_testhoyttaler_og_ekstra():
    plan = _plan(time(10, 0), logic.Tilstand(testmodus=True))
    assert plan.maal == [TEST, EKSTRA]
    assert plan.volumer[TEST] == 20


def test_varsler_av_stopper_soner_men_ikke_ekstra_eller_alarm():
    av = logic.Tilstand(varsler_pa=False, baby_sover=True)
    assert _plan(time(10, 0), av).maal == [EKSTRA]
    assert _plan(time(10, 0), av, ekstra=False).grunn == "Høyttalervarsler er av"
    alarm = _plan(time(10, 0), av, prioritet="alarm")
    assert alarm.maal == FELLES + [BABY, GJEST, EKSTRA]
    assert alarm.volum_niva() == 0.90


def test_bare_ekstra_eller_bare_soner():
    assert _plan(time(10, 0), soner=False).maal == [EKSTRA]
    assert EKSTRA not in _plan(time(10, 0), ekstra=False).maal


def test_avslatt_hoyttaler_og_utilgjengelig():
    t = logic.Tilstand(avslatt={"media_player.stue", EKSTRA})
    plan = _plan(time(10, 0), t, tilgjengelig=lambda e: e != GJEST)
    assert plan.maal == ["media_player.kjokken", BABY]
    g = _grunn(plan)
    assert g["media_player.stue"] == "slått av"
    assert g[EKSTRA] == "slått av"
    assert g[GJEST] == "utilgjengelig"


def test_tidsrom_over_midnatt():
    assert logic.i_tidsrom(time(23, 30), time(22, 0), time(6, 0))
    assert logic.i_tidsrom(time(5, 59), time(22, 0), time(6, 0))
    assert not logic.i_tidsrom(time(6, 0), time(22, 0), time(6, 0))


def test_samme_hoyttaler_i_to_roller_telles_en_gang():
    h = logic.Hoyttalere(felles=[BABY], babyrom=[BABY], ekstra=[BABY])
    assert h.alle() == [(BABY, logic.ROLLE_FELLES)]


def test_alarm_etter_reglene_bruker_alarmvolum():
    t = logic.Tilstand(baby_sover=True)
    plan = _plan(time(10, 0), t, prioritet="alarm", alarm_modus="regler")
    assert BABY not in plan.maal
    assert set(plan.volumer.values()) == {90}
    assert plan.modus == logic.MODUS_ALARM


def test_alarm_bare_valgte_og_av():
    plan = _plan(time(3, 0), prioritet="alarm", alarm_modus="valgte",
                 alarm_liste=[BABY, "media_player.kjokken"])
    assert plan.maal == [BABY, "media_player.kjokken"]
    assert _grunn(plan)[EKSTRA] == "ikke valgt for alarm"
    assert _plan(time(3, 0), prioritet="alarm", alarm_modus="av").maal == []


G_FELLES = "media_player.g_felles"
G_GJEST = "media_player.g_felles_gjest"
G_ALLE = "media_player.g_alle"
GRUPPER = {
    G_FELLES: FELLES,
    G_GJEST: [*FELLES, GJEST],
    G_ALLE: [*FELLES, GJEST, BABY],
}


def test_storste_gruppe_der_alle_spiller_brukes():
    # Formiddag: alle spiller, med ulikt volum per rolle -> gruppen med alle
    plan = _plan(time(10, 0))
    assert logic.del_med_grupper(plan, GRUPPER) == (
        [(G_ALLE, [*FELLES, GJEST, BABY])], [EKSTRA]
    )
    # Baby sover: babyrom dempes ikke, felles + gjesterom brukes
    plan = _plan(time(10, 0), logic.Tilstand(baby_sover=True))
    assert logic.del_med_grupper(plan, GRUPPER) == (
        [(G_GJEST, [*FELLES, GJEST])], [EKSTRA]
    )
    # Natt: felles + gjesterom (samme nattvolum)
    plan = _plan(time(23, 30))
    assert logic.del_med_grupper(plan, GRUPPER) == (
        [(G_GJEST, [*FELLES, GJEST])], [EKSTRA]
    )
    # Natt med gjester: bare felles
    plan = _plan(time(23, 30), logic.Tilstand(gjester=True))
    assert logic.del_med_grupper(plan, GRUPPER) == ([(G_FELLES, FELLES)], [EKSTRA])


def test_gruppe_med_utilgjengelig_men_ikke_slatt_av():
    gang = "media_player.gang"
    h = logic.Hoyttalere(felles=[*FELLES, gang], babyrom=[BABY], gjesterom=[GJEST],
                         ekstra=[EKSTRA], testhoyttalere=[TEST])
    grupper = {G_FELLES: [*FELLES, gang], "media_player.g_to": FELLES}
    # Utilgjengelig (dratt ut): den store gruppen brukes som vanlig
    plan = logic.lag_plan(h, logic.Tilstand(gjester=True), time(23, 30), "info", lambda e: e != gang)
    assert logic.del_med_grupper(plan, grupper) == ([(G_FELLES, FELLES)], [EKSTRA])
    # Slått av: en gruppe uten den
    av = logic.Tilstand(avslatt={gang}, gjester=True)
    plan = logic.lag_plan(h, av, time(23, 30), "info", lambda _: True)
    assert logic.del_med_grupper(plan, grupper) == (
        [("media_player.g_to", FELLES)], [EKSTRA]
    )
    # Slått av og ingen gruppe uten den: hver for seg
    assert logic.del_med_grupper(plan, {G_FELLES: [*FELLES, gang]}) == (
        [], [*FELLES, EKSTRA]
    )


def test_ingen_gruppe_med_hoyttaler_utenfor_tts_soner():
    plan = _plan(time(10, 0))
    assert logic.del_med_grupper(plan, {G_FELLES: FELLES[:1]})[0] == []
    assert logic.del_med_grupper(plan, {G_FELLES: [*FELLES, "media_player.x"]})[0] == []


def test_rens_tale_fjerner_emoji_punkter_og_linjeskift():
    assert logic.rens_tale("🔥 Brannalarm") == "Brannalarm"
    assert logic.rens_tale("⚠️ Ytterdøra er åpen") == "Ytterdøra er åpen"
    assert logic.rens_tale("Frakoblet:\n• Gym TV (Gym)\n• P1S: Aux fan") == (
        "Frakoblet. Gym TV (Gym). P1S: Aux fan"
    )
    assert logic.rens_tale("Vaskemaskin er ferdig.") == "Vaskemaskin er ferdig."


def test_taletekst_lange_meldinger_gir_tittelen():
    liste = "Frakoblet:\n" + "\n".join(f"• Enhet {i} (Hage): Batteri og 8 til" for i in range(20))
    assert logic.taletekst(liste, "🔌 Enhetsvakt: 20 nye feil") == "Enhetsvakt: 20 nye feil"
    # Uten tittel: hele setninger som får plass.
    kort = logic.taletekst(liste, None, maks=80)
    assert len(kort) <= 80 and kort.startswith("Frakoblet. Enhet 0")
    # Kort melding og egen tts_melding leses som før.
    assert logic.taletekst("Posten har kommet", "📬 Post") == "Posten har kommet"
    assert logic.taletekst(liste, "Tittel", "Mange feil, se mobilen") == "Mange feil, se mobilen"
    assert logic.taletekst(liste, "Tittel", maks=0).startswith("Frakoblet. Enhet 0")


def test_sover_pa_gjesterommet_stille_om_natta():
    tilstand = logic.Tilstand(sover_gjesterom=True)
    natt = _plan(time(23, 0), tilstand)
    assert GJEST not in natt.maal
    assert next(d for d in natt.detaljer if d.entity_id == GJEST).grunn.startswith("natt")
    assert set(FELLES) <= set(natt.maal)
    # På dagtid er det som felles, og alarm går ut uansett.
    assert GJEST in _plan(time(10, 0), tilstand).maal
    assert GJEST in _plan(time(23, 0), tilstand, prioritet="alarm").maal


SOV = "media_player.hovedsoverom"


def _plan_sov(na, tilstand=None, prioritet="info", **kw):
    h = _h()
    h.soverom = [SOV]
    return logic.lag_plan(h, tilstand or logic.Tilstand(), na, prioritet, lambda _: True, **kw)


def test_soverom_eget_volum_og_standard_natteregler():
    dag = _plan_sov(time(10, 0), logic.Tilstand(volum_soverom=20))
    assert dag.volumer[SOV] == 20
    natt = _plan_sov(time(23, 0))
    assert SOV not in natt.maal
    assert _grunn(natt)[SOV] == "natt: info er stille på soverommet"
    assert set(FELLES) <= set(natt.maal)  # info går fortsatt til fellesareal
    adv = _plan_sov(time(23, 0), prioritet="advarsel")
    assert SOV in adv.maal and adv.volumer[SOV] == 25  # nattvolum
    assert SOV in _plan_sov(time(23, 0), prioritet="alarm").maal


def test_soverom_er_natt_nar_noen_sover_pa_dagtid():
    plan = _plan_sov(time(14, 0), logic.Tilstand(sover_na=True))
    assert _grunn(plan)[SOV] == "noen sover"
    assert set(FELLES) <= set(plan.maal)


def test_natteregler_per_rom():
    regler = logic.les_natteregler({
        "natt_felles_info": "stille", "natt_soverom_advarsel": "stille",
        "natt_babyrom_advarsel": "spill", "natt_gjesterom_info": "tull",
    })
    assert regler["gjesterom"]["info"] == "spill"  # ugyldig verdi gir standard
    t = logic.Tilstand(natteregler=regler)
    info = _plan_sov(time(23, 0), t)
    assert not set(FELLES) & set(info.maal)
    adv = _plan_sov(time(23, 0), t, prioritet="advarsel")
    assert SOV not in adv.maal
    assert BABY in adv.maal and set(FELLES) <= set(adv.maal)
    # Alarm går alltid ut.
    assert {SOV, BABY, *FELLES} <= set(_plan_sov(time(23, 0), t, prioritet="alarm").maal)


def test_sover_pa_gjesterommet_folger_soverommets_regler():
    t = logic.Tilstand(sover_gjesterom=True)
    assert GJEST in _plan(time(23, 0), t, prioritet="advarsel").maal
    assert GJEST not in _plan(time(14, 0), logic.Tilstand(sover_gjesterom=True, sover_na=True)).maal


def test_info_volum_per_hoyttaler():
    t = logic.Tilstand(info_volum={"media_player.kjokken": 15, EKSTRA: 50})
    plan = _plan(time(10, 0), t)
    assert plan.volumer["media_player.kjokken"] == 15
    assert plan.volumer["media_player.stue"] == 40  # Uten eget info-volum: rollens.
    assert plan.volumer[EKSTRA] == 50


def test_info_volum_gjelder_ikke_advarsel():
    t = logic.Tilstand(info_volum={"media_player.kjokken": 15})
    assert _plan(time(10, 0), t, prioritet="advarsel").volumer["media_player.kjokken"] == 40


def test_info_volum_holdes_under_natt_og_babytak():
    t = logic.Tilstand(info_volum={"media_player.kjokken": 90})
    assert _plan(time(23, 0), t).volumer["media_player.kjokken"] == 25
    t = logic.Tilstand(info_volum={"media_player.kjokken": 90}, baby_sover=True)
    assert _plan(time(10, 0), t).volumer["media_player.kjokken"] == 25


def test_alarm_etter_reglene_ignorerer_testmodus():
    """En alarm skal ikke bare gå til testhøyttaleren fordi testmodus ble stående på."""
    t = logic.Tilstand(testmodus=True)
    plan = _plan(time(10, 0), t, "alarm", alarm_modus=logic.ALARM_REGLER)
    assert plan.maal == FELLES + [BABY, GJEST, EKSTRA]
    assert set(plan.volumer.values()) == {90}
    assert t.testmodus is True  # Tilstanden er ikke endret.
