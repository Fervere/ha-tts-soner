"""Regelmotor for TTS-soner.

Ren Python uten Home Assistant-avhengigheter, slik at reglene kan testes alene.
Bestemmer hvilke høyttalere som spiller, med hvilket volum, og hvorfor.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import time

ROLLE_FELLES = "felles"
ROLLE_BABY = "baby"
ROLLE_GJEST = "gjest"
ROLLE_TEST = "test"

PRIORITET_INFO = "info"
PRIORITET_ADVARSEL = "advarsel"
PRIORITET_ALARM = "alarm"
PRIORITETER = [PRIORITET_INFO, PRIORITET_ADVARSEL, PRIORITET_ALARM]

MODUS_AV = "Av"
MODUS_TEST = "Test"
MODUS_ALARM = "Alarm"
MODUS_NATT = "Natt"
MODUS_BABY = "Baby sover"
MODUS_NORMAL = "Normal"


@dataclass
class Hoyttalere:
    """Hvilke høyttalere som har hvilken rolle (fra oppsettet)."""

    felles: list[str] = field(default_factory=list)
    babyrom: list[str] = field(default_factory=list)
    gjesterom: list[str] = field(default_factory=list)
    testhoyttaler: str | None = None

    def alle(self) -> list[tuple[str, str]]:
        """Alle høyttalere med rolle, i fast rekkefølge, uten duplikater."""
        sett: set[str] = set()
        ut: list[tuple[str, str]] = []
        for rolle, liste in (
            (ROLLE_FELLES, self.felles),
            (ROLLE_BABY, self.babyrom),
            (ROLLE_GJEST, self.gjesterom),
        ):
            for entity_id in liste:
                if entity_id not in sett:
                    sett.add(entity_id)
                    ut.append((entity_id, rolle))
        return ut


@dataclass
class Tilstand:
    """Det brukeren styrer fra brytere, tall og klokkeslett."""

    varsler_pa: bool = True
    baby_sover: bool = False
    gjester: bool = False
    testmodus: bool = False
    avslatt: set[str] = field(default_factory=set)
    volum: float = 40
    volum_baby: float = 25
    volum_natt: float = 25
    volum_alarm: float = 90
    volum_test: float = 20
    baby_fra: time = time(7, 0)
    baby_til: time = time(17, 0)
    dag_fra: time = time(7, 0)
    dag_til: time = time(21, 0)
    nattko_senest: time = time(12, 0)


@dataclass
class Detalj:
    """Hvorfor en høyttaler spiller eller ikke."""

    entity_id: str
    rolle: str
    spiller: bool
    grunn: str

    def som_dict(self) -> dict[str, object]:
        return {
            "entity_id": self.entity_id,
            "rolle": self.rolle,
            "spiller": self.spiller,
            "grunn": self.grunn,
        }


@dataclass
class Plan:
    """Resultatet: hvor og hvor høyt det skal spilles."""

    maal: list[str]
    volum: float
    modus: str
    detaljer: list[Detalj]
    grunn: str | None = None

    @property
    def volum_niva(self) -> float:
        """Volum som 0–1, slik Chime TTS vil ha det."""
        return round(max(0.0, min(100.0, self.volum)) / 100, 2)


def i_tidsrom(na: time, fra: time, til: time) -> bool:
    """Sant hvis `na` er i [fra, til). Takler tidsrom over midnatt."""
    if fra == til:
        return True
    if fra < til:
        return fra <= na < til
    return na >= fra or na < til


def _hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def lag_plan(
    hoyttalere: Hoyttalere,
    tilstand: Tilstand,
    na: time,
    prioritet: str = PRIORITET_INFO,
    tilgjengelig: Callable[[str], bool] = lambda _: True,
) -> Plan:
    """Regn ut hvilke høyttalere som skal spille, og med hvilket volum."""
    er_alarm = prioritet == PRIORITET_ALARM
    dagtid = i_tidsrom(na, tilstand.dag_fra, tilstand.dag_til)
    babytid = i_tidsrom(na, tilstand.baby_fra, tilstand.baby_til)
    detaljer: list[Detalj] = []

    # Testmodus: bare testhøyttaleren, lavt volum.
    if tilstand.testmodus and not er_alarm:
        test = hoyttalere.testhoyttaler
        for entity_id, rolle in hoyttalere.alle():
            if entity_id != test:
                detaljer.append(Detalj(entity_id, rolle, False, "testmodus"))
        if not test:
            return Plan([], tilstand.volum_test, MODUS_TEST, detaljer,
                        "Testmodus er på, men ingen testhøyttaler er valgt")
        if not tilgjengelig(test):
            detaljer.insert(0, Detalj(test, ROLLE_TEST, False, "utilgjengelig"))
            return Plan([], tilstand.volum_test, MODUS_TEST, detaljer,
                        "Testhøyttaleren er utilgjengelig")
        detaljer.insert(0, Detalj(test, ROLLE_TEST, True, "testmodus"))
        return Plan([test], tilstand.volum_test, MODUS_TEST, detaljer)

    if not tilstand.varsler_pa and not er_alarm:
        detaljer = [
            Detalj(e, r, False, "høyttalervarsler er av")
            for e, r in hoyttalere.alle()
        ]
        return Plan([], tilstand.volum, MODUS_AV, detaljer,
                    "Høyttalervarsler er av")

    maal: list[str] = []
    for entity_id, rolle in hoyttalere.alle():
        grunn: str | None = None
        if not tilgjengelig(entity_id):
            grunn = "utilgjengelig"
        elif er_alarm:
            grunn = None  # Alarm går ut overalt der høyttaleren svarer.
        elif entity_id in tilstand.avslatt:
            grunn = "slått av"
        elif rolle == ROLLE_BABY and tilstand.baby_sover:
            grunn = "baby sover"
        elif rolle == ROLLE_BABY and not babytid:
            grunn = (f"utenfor babytid "
                     f"({_hhmm(tilstand.baby_fra)}–{_hhmm(tilstand.baby_til)})")
        elif rolle == ROLLE_GJEST and tilstand.gjester:
            grunn = "gjester på besøk"
        elif rolle == ROLLE_GJEST and not dagtid:
            grunn = (f"utenfor dagtid "
                     f"({_hhmm(tilstand.dag_fra)}–{_hhmm(tilstand.dag_til)})")

        if grunn is None:
            maal.append(entity_id)
            detaljer.append(Detalj(entity_id, rolle, True,
                                   "alarm" if er_alarm else "ok"))
        else:
            detaljer.append(Detalj(entity_id, rolle, False, grunn))

    if er_alarm:
        volum, modus = tilstand.volum_alarm, MODUS_ALARM
    elif not dagtid:
        volum, modus = tilstand.volum_natt, MODUS_NATT
    elif tilstand.baby_sover:
        volum, modus = tilstand.volum_baby, MODUS_BABY
    else:
        volum, modus = tilstand.volum, MODUS_NORMAL

    grunn_tom = None if maal else "Ingen høyttalere er aktive nå"
    return Plan(maal, volum, modus, detaljer, grunn_tom)
