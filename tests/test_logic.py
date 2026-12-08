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
TEST = "media_player.respeaker"


def _h(**kw):
    return logic.Hoyttalere(
        felles=list(FELLES), babyrom=[BABY], gjesterom=[GJEST],
        testhoyttaler=TEST, **kw,
    )


def _plan(na, tilstand=None, prioritet="info", tilgjengelig=lambda _: True):
    return logic.lag_plan(_h(), tilstand or logic.Tilstand(), na,
                          prioritet, tilgjengelig)


def test_formiddag_alle_spiller():
    plan = _plan(time(10, 0))
    assert plan.maal == FELLES + [BABY, GJEST]
    assert plan.modus == logic.MODUS_NORMAL
    assert plan.volum_niva == 0.40


def test_baby_sover_tar_ut_babyrom_og_senker_volum():
    plan = _plan(time(10, 0), logic.Tilstand(baby_sover=True))
    assert BABY not in plan.maal
    assert GJEST in plan.maal
    assert plan.modus == logic.MODUS_BABY
    assert plan.volum == 25
    grunn = {d.entity_id: d.grunn for d in plan.detaljer}
    assert grunn[BABY] == "baby sover"


def test_kveld_uten_babyrom():
    plan = _plan(time(18, 0))
    assert plan.maal == FELLES + [GJEST]
    assert plan.modus == logic.MODUS_NORMAL


def test_natt_bare_felles():
    plan = _plan(time(23, 0))
    assert plan.maal == FELLES
    assert plan.modus == logic.MODUS_NATT
    assert plan.volum == 25


def test_gjester_tar_ut_gjesterom():
    plan = _plan(time(10, 0), logic.Tilstand(gjester=True))
    assert GJEST not in plan.maal
    assert BABY in plan.maal


def test_testmodus_bare_testhoyttaler():
    plan = _plan(time(10, 0), logic.Tilstand(testmodus=True))
    assert plan.maal == [TEST]
    assert plan.volum_niva == 0.20


def test_varsler_av_stopper_alt_unntatt_alarm():
    av = logic.Tilstand(varsler_pa=False, baby_sover=True)
    assert _plan(time(10, 0), av).maal == []
    alarm = _plan(time(10, 0), av, prioritet="alarm")
    assert alarm.maal == FELLES + [BABY, GJEST]
    assert alarm.volum == 90


def test_avslatt_hoyttaler_og_utilgjengelig():
    t = logic.Tilstand(avslatt={"media_player.stue"})
    plan = _plan(time(10, 0), t, tilgjengelig=lambda e: e != GJEST)
    assert plan.maal == ["media_player.kjokken", BABY]
    grunn = {d.entity_id: d.grunn for d in plan.detaljer}
    assert grunn["media_player.stue"] == "slått av"
    assert grunn[GJEST] == "utilgjengelig"


def test_tidsrom_over_midnatt():
    assert logic.i_tidsrom(time(23, 30), time(22, 0), time(6, 0))
    assert logic.i_tidsrom(time(5, 59), time(22, 0), time(6, 0))
    assert not logic.i_tidsrom(time(6, 0), time(22, 0), time(6, 0))


def test_samme_hoyttaler_i_to_roller_telles_en_gang():
    h = logic.Hoyttalere(felles=[BABY], babyrom=[BABY])
    assert h.alle() == [(BABY, logic.ROLLE_FELLES)]
