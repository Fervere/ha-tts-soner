"""Regelmotor for TTS-soner.

Ren Python uten Home Assistant-avhengigheter, slik at reglene kan testes alene.
Bestemmer hvilke høyttalere som spiller, med hvilket volum, og hvorfor.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import time

ROLLE_FELLES = "felles"
ROLLE_SOVEROM = "soverom"
ROLLE_BABY = "baby"  # vises som «Barnerom»
ROLLE_GJEST = "gjest"
ROLLE_EKSTRA = "ekstra"
ROLLE_TEST = "test"

PRIORITET_INFO = "info"
PRIORITET_ADVARSEL = "advarsel"
PRIORITET_ALARM = "alarm"
PRIORITETER = [PRIORITET_INFO, PRIORITET_ADVARSEL, PRIORITET_ALARM]

ALARM_ALLE = "alle"
ALARM_REGLER = "regler"
ALARM_VALGTE = "valgte"
ALARM_AV = "av"
ALARM_MODUSER = [ALARM_ALLE, ALARM_REGLER, ALARM_VALGTE, ALARM_AV]

MODUS_AV = "Av"
MODUS_TEST = "Test"
MODUS_ALARM = "Alarm"
MODUS_NATT = "Natt"
MODUS_BABY = "Baby sover"
MODUS_NORMAL = "Normal"

# Gjesterommet var stille fordi noen sover der. Meldingen spilles der om morgenen.
GRUNN_SOVER_GJESTEROM = "natt: noen sover på gjesterommet"

# Natteregler: hva hvert rom spiller om natta (info og advarsel; alarm går alltid ut).
NATT_SPILL = "spill"  # med nattvolum
NATT_STILLE = "stille"
NATT_ROLLER = ("felles", "soverom", "babyrom", "gjesterom")
NATT_PRIORITETER = ("info", "advarsel")
NATT_STANDARD: dict[str, dict[str, str]] = {
    "felles": {"info": NATT_SPILL, "advarsel": NATT_SPILL},
    "soverom": {"info": NATT_STILLE, "advarsel": NATT_SPILL},
    "babyrom": {"info": NATT_STILLE, "advarsel": NATT_STILLE},
    "gjesterom": {"info": NATT_SPILL, "advarsel": NATT_SPILL},
}
# Rollen i reglene -> navnet i oppsettet og på siden
ROLLE_NOKKEL = {"felles": "felles", "soverom": "soverom", "baby": "babyrom", "gjest": "gjesterom"}
ROMNAVN = {"felles": "fellesrommet", "soverom": "soverommet", "baby": "barnerommet", "gjest": "gjesterommet"}


def natt_nokkel(rom: str, prioritet: str) -> str:
    """Oppsettnøkkelen, f.eks. «natt_soverom_info»."""
    return f"natt_{rom}_{prioritet}"


NATT_NOKLER = tuple(natt_nokkel(r, p) for r in NATT_ROLLER for p in NATT_PRIORITETER)


def les_natteregler(oppsett: dict) -> dict[str, dict[str, str]]:
    """Nattereglene fra oppsettet, med standard der ingenting er valgt."""
    ut: dict[str, dict[str, str]] = {}
    for rom, standard in NATT_STANDARD.items():
        ut[rom] = {}
        for prioritet in NATT_PRIORITETER:
            verdi = oppsett.get(natt_nokkel(rom, prioritet))
            ut[rom][prioritet] = verdi if verdi in (NATT_SPILL, NATT_STILLE) else standard[prioritet]
    return ut


@dataclass
class Hoyttalere:
    """Hvilke høyttalere som har hvilken rolle (fra oppsettet)."""

    felles: list[str] = field(default_factory=list)
    soverom: list[str] = field(default_factory=list)
    babyrom: list[str] = field(default_factory=list)
    gjesterom: list[str] = field(default_factory=list)
    ekstra: list[str] = field(default_factory=list)
    testhoyttalere: list[str] = field(default_factory=list)

    def soner(self) -> list[tuple[str, str]]:
        """Høyttalerne som følger sonereglene, i fast rekkefølge, uten duplikater."""
        sett: set[str] = set()
        ut: list[tuple[str, str]] = []
        for rolle, liste in (
            (ROLLE_FELLES, self.felles),
            (ROLLE_SOVEROM, self.soverom),
            (ROLLE_BABY, self.babyrom),
            (ROLLE_GJEST, self.gjesterom),
        ):
            for entity_id in liste:
                if entity_id not in sett:
                    sett.add(entity_id)
                    ut.append((entity_id, rolle))
        return ut

    def alle(self) -> list[tuple[str, str]]:
        """Sonehøyttalere pluss ekstra-høyttalere."""
        ut = self.soner()
        sett = {e for e, _ in ut}
        ut += [(e, ROLLE_EKSTRA) for e in self.ekstra if e not in sett]
        return ut


@dataclass
class Tilstand:
    """Det brukeren styrer fra brytere, tall og klokkeslett."""

    varsler_pa: bool = True
    baby_sover: bool = False
    gjester: bool = False
    # Noen sover selv på gjesterommet: stille om natta, som et soverom
    sover_gjesterom: bool = False
    # Noen sover nå (søvnsensorene): da er det natt på soverommet, også på dagtid
    sover_na: bool = False
    natteregler: dict[str, dict[str, str]] = field(
        default_factory=lambda: {r: dict(p) for r, p in NATT_STANDARD.items()}
    )
    testmodus: bool = False
    # Meldingene skrives om til noe julete av en språkmodell før de leses opp
    julemodus: bool = False
    avslatt: set[str] = field(default_factory=set)
    # Volum per rolle (prosent)
    volum_felles: float = 40
    volum_soverom: float = 30
    volum_babyrom: float = 30
    volum_ekstra: float = 80
    # Tak i spesielle situasjoner, og faste volum for alarm og test
    volum_natt: float = 25
    volum_baby_sover: float = 25
    volum_alarm: float = 90
    volum_alarm_natt: float = 100  # tak for alarm utenfor dagtid (100 = som alarm)
    volum_test: float = 20
    # Eget volum for info per høyttaler (entity_id -> prosent). Ellers rollevolumet.
    info_volum: dict[str, float] = field(default_factory=dict)
    baby_fra: time = time(7, 0)
    baby_til: time = time(17, 0)
    dag_fra: time = time(7, 0)
    dag_til: time = time(21, 0)
    nattko_senest: time = time(12, 0)

    def rollevolum(self, rolle: str) -> float:
        return {
            ROLLE_FELLES: self.volum_felles,
            ROLLE_SOVEROM: self.volum_soverom,
            ROLLE_BABY: self.volum_babyrom,
            ROLLE_GJEST: self.volum_felles,  # gjesterommet følger felles
            ROLLE_EKSTRA: self.volum_ekstra,
        }.get(rolle, self.volum_felles)

    def natt_spiller(self, rolle: str, prioritet: str) -> bool:
        """Spiller rommet denne prioriteten om natta? Alarm går alltid ut."""
        if prioritet not in NATT_PRIORITETER:
            return True
        rom = ROLLE_NOKKEL.get(rolle, "felles")
        regel = self.natteregler.get(rom) or NATT_STANDARD[rom]
        return regel.get(prioritet, NATT_STANDARD[rom][prioritet]) == NATT_SPILL

    def alarmvolum(self, rolle: str, dagtid: bool) -> float:
        """Alarmvolum. Om natta høyst «Alarm om natta» på sonehøyttalerne."""
        if dagtid or rolle == ROLLE_EKSTRA:
            return self.volum_alarm
        return min(self.volum_alarm, self.volum_alarm_natt)


@dataclass
class Detalj:
    """Hvorfor en høyttaler spiller eller ikke, og hvor høyt."""

    entity_id: str
    rolle: str
    spiller: bool
    grunn: str
    volum: float | None = None

    def som_dict(self) -> dict[str, object]:
        ut: dict[str, object] = {
            "entity_id": self.entity_id,
            "rolle": self.rolle,
            "spiller": self.spiller,
            "grunn": self.grunn,
        }
        if self.volum is not None:
            ut["volum"] = round(self.volum)
        return ut


@dataclass
class Plan:
    """Resultatet: hvor og hvor høyt det skal spilles."""

    maal: list[str]
    volumer: dict[str, float]
    modus: str
    detaljer: list[Detalj]
    grunn: str | None = None

    @property
    def volum(self) -> float:
        """Høyeste volum i planen (til visning)."""
        return max(self.volumer.values(), default=0.0)

    def volum_niva(self) -> float | dict[str, float]:
        """Volum som 0–1 slik Chime TTS vil ha det: ett tall hvis alle er like,
        ellers ett per høyttaler."""
        nivaer = {
            e: round(max(0.0, min(100.0, v)) / 100, 2)
            for e, v in self.volumer.items()
            if e in self.maal
        }
        unike = set(nivaer.values())
        if len(unike) <= 1:
            return next(iter(unike), 0.0)
        return nivaer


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
    soner: bool = True,
    ekstra: bool = True,
    alarm_modus: str = ALARM_ALLE,
    alarm_liste: list[str] | None = None,
    dagtid: bool | None = None,
) -> Plan:
    """Regn ut hvilke høyttalere som skal spille, og med hvilket volum.

    `soner` styrer felles/babyrom/gjesterom, `ekstra` styrer ekstra-høyttalerne
    (som får alle meldinger med en gang, uansett søvn og tid).

    For alarm bestemmer `alarm_modus` hvor den spilles:
    alle høyttalere, etter de vanlige reglene, bare `alarm_liste`, eller ingen.
    """
    if prioritet == PRIORITET_ALARM and alarm_modus != ALARM_ALLE:
        return _alarm_plan(
            hoyttalere, tilstand, na, tilgjengelig, soner, ekstra,
            alarm_modus, alarm_liste or [], dagtid,
        )
    er_alarm = prioritet == PRIORITET_ALARM
    if dagtid is None:
        dagtid = i_tidsrom(na, tilstand.dag_fra, tilstand.dag_til)
    babytid = i_tidsrom(na, tilstand.baby_fra, tilstand.baby_til)
    detaljer: list[Detalj] = []
    maal: list[str] = []
    volumer: dict[str, float] = {}

    if er_alarm:
        modus = MODUS_ALARM
    elif tilstand.testmodus:
        modus = MODUS_TEST
    elif not tilstand.varsler_pa:
        modus = MODUS_AV
    elif not dagtid:
        modus = MODUS_NATT
    elif tilstand.baby_sover:
        modus = MODUS_BABY
    else:
        modus = MODUS_NORMAL

    def _spill(entity_id: str, rolle: str, volum: float, grunn: str) -> None:
        if entity_id in volumer:
            return
        maal.append(entity_id)
        volumer[entity_id] = volum
        detaljer.append(Detalj(entity_id, rolle, True, grunn, volum))

    def _ikke(entity_id: str, rolle: str, grunn: str) -> None:
        detaljer.append(Detalj(entity_id, rolle, False, grunn))

    # --- Sonehøyttalere -------------------------------------------------------
    if soner and tilstand.testmodus and not er_alarm:
        test = hoyttalere.testhoyttalere
        roller = dict(hoyttalere.soner())
        for entity_id in test:
            rolle = roller.get(entity_id, ROLLE_TEST)
            if tilgjengelig(entity_id):
                _spill(entity_id, rolle, tilstand.volum_test, "med i testen")
            else:
                _ikke(entity_id, rolle, "utilgjengelig")
        for entity_id, rolle in hoyttalere.soner():
            if entity_id not in test:
                _ikke(entity_id, rolle, "ikke med i testen")
    elif soner:
        for entity_id, rolle in hoyttalere.soner():
            grunn: str | None = None
            if not tilgjengelig(entity_id):
                grunn = "utilgjengelig"
            elif er_alarm:
                grunn = None  # Alarm går ut overalt der høyttaleren svarer.
            elif not tilstand.varsler_pa:
                grunn = "høyttalervarsler er av"
            elif entity_id in tilstand.avslatt:
                grunn = "slått av"
            elif rolle == ROLLE_BABY and tilstand.baby_sover:
                grunn = "baby sover"
            elif rolle == ROLLE_GJEST and tilstand.gjester:
                grunn = "gjester på besøk"

            # Natt for rommet: soverom (og gjesterom når dere sover der) er natt når
            # noen sover, også på dagtid. Barnerom følger babytiden.
            regelrolle = rolle
            if rolle == ROLLE_GJEST and tilstand.sover_gjesterom:
                regelrolle = ROLLE_SOVEROM
            if regelrolle == ROLLE_BABY:
                natt = not babytid
            elif regelrolle == ROLLE_SOVEROM:
                natt = not dagtid or tilstand.sover_na
            else:
                natt = not dagtid
            if grunn is None and not er_alarm and natt and not tilstand.natt_spiller(
                regelrolle, prioritet
            ):
                if rolle == ROLLE_BABY:
                    grunn = (f"utenfor babytid "
                             f"({_hhmm(tilstand.baby_fra)}–{_hhmm(tilstand.baby_til)})")
                elif rolle == ROLLE_GJEST and tilstand.sover_gjesterom:
                    grunn = GRUNN_SOVER_GJESTEROM
                elif regelrolle == ROLLE_SOVEROM and dagtid:
                    grunn = "noen sover"
                else:
                    grunn = f"natt: {prioritet} er stille på {ROMNAVN[regelrolle]}"

            if grunn is not None:
                _ikke(entity_id, rolle, grunn)
                continue
            if er_alarm:
                _spill(entity_id, rolle, tilstand.alarmvolum(rolle, dagtid), "alarm")
                continue
            volum = tilstand.rollevolum(rolle)
            if prioritet == PRIORITET_INFO and entity_id in tilstand.info_volum:
                volum = tilstand.info_volum[entity_id]
            if natt or not dagtid:
                volum = min(volum, tilstand.volum_natt)
            elif tilstand.baby_sover:
                volum = min(volum, tilstand.volum_baby_sover)
            _spill(entity_id, rolle, volum, "ok")

    # --- Ekstra-høyttalere (f.eks. verksted) ---------------------------------
    sone_ider = {e for e, _ in hoyttalere.soner()}
    for entity_id in hoyttalere.ekstra:
        if entity_id in sone_ider:
            continue
        if not ekstra:
            continue
        if not tilgjengelig(entity_id):
            _ikke(entity_id, ROLLE_EKSTRA, "utilgjengelig")
        elif er_alarm:
            _spill(entity_id, ROLLE_EKSTRA, tilstand.volum_alarm, "alarm")
        elif entity_id in tilstand.avslatt:
            _ikke(entity_id, ROLLE_EKSTRA, "slått av")
        else:
            volum = tilstand.volum_ekstra
            if prioritet == PRIORITET_INFO and entity_id in tilstand.info_volum:
                volum = tilstand.info_volum[entity_id]
            _spill(entity_id, ROLLE_EKSTRA, volum, "ok")

    grunn_tom: str | None = None
    if not maal:
        if soner and tilstand.testmodus and not er_alarm and not hoyttalere.testhoyttalere:
            grunn_tom = "Testmodus er på, men ingen høyttalere er valgt for testen"
        elif soner and tilstand.testmodus and not er_alarm:
            grunn_tom = "Testmodus er på, men ingen av testhøyttalerne svarer"
        elif soner and not tilstand.varsler_pa and not er_alarm:
            grunn_tom = "Høyttalervarsler er av"
        else:
            grunn_tom = "Ingen høyttalere er aktive nå"
    return Plan(maal, volumer, modus, detaljer, grunn_tom)


def _alarm_plan(
    hoyttalere: Hoyttalere,
    tilstand: Tilstand,
    na: time,
    tilgjengelig: Callable[[str], bool],
    soner: bool,
    ekstra: bool,
    alarm_modus: str,
    alarm_liste: list[str],
    dagtid: bool | None = None,
) -> Plan:
    """Alarm som ikke skal ut på alle høyttalere."""
    if alarm_modus == ALARM_AV:
        detaljer = [Detalj(e, r, False, "alarm på høyttalere er av")
                    for e, r in hoyttalere.alle()]
        return Plan([], {}, MODUS_ALARM, detaljer, "Alarm på høyttalere er av")

    if dagtid is None:
        dagtid = i_tidsrom(na, tilstand.dag_fra, tilstand.dag_til)

    if alarm_modus == ALARM_REGLER:
        # Som en vanlig melding, men med alarmvolum. Testmodus gjelder ikke:
        # en alarm skal aldri bare gå til testhøyttaleren fordi testen ble stående på.
        vanlig = lag_plan(hoyttalere, replace(tilstand, testmodus=False), na, PRIORITET_ADVARSEL,
                          tilgjengelig, soner=soner, ekstra=ekstra, dagtid=dagtid)
        volumer: dict[str, float] = {}
        for d in vanlig.detaljer:
            if d.spiller:
                d.volum, d.grunn = tilstand.alarmvolum(d.rolle, dagtid), "alarm (etter reglene)"
                volumer[d.entity_id] = d.volum
        return Plan(vanlig.maal, volumer, MODUS_ALARM, vanlig.detaljer, vanlig.grunn)

    # ALARM_VALGTE: bare høyttalerne i lista, uansett rolle.
    roller = dict(hoyttalere.alle())
    maal: list[str] = []
    detaljer: list[Detalj] = []
    for entity_id in alarm_liste:
        rolle = roller.get(entity_id, ROLLE_EKSTRA)
        if entity_id in maal:
            continue
        if tilgjengelig(entity_id):
            maal.append(entity_id)
            detaljer.append(Detalj(entity_id, rolle, True, "alarm (valgt)",
                                   tilstand.alarmvolum(rolle, dagtid)))
        else:
            detaljer.append(Detalj(entity_id, rolle, False, "utilgjengelig"))
    for entity_id, rolle in hoyttalere.alle():
        if entity_id not in alarm_liste:
            detaljer.append(Detalj(entity_id, rolle, False, "ikke valgt for alarm"))
    volumer = {d.entity_id: d.volum for d in detaljer if d.spiller}
    grunn = None if maal else "Ingen av alarmhøyttalerne svarer"
    return Plan(maal, volumer, MODUS_ALARM, detaljer, grunn)


# En utilgjengelig høyttaler (f.eks. dratt ut av kontakten) spiller ikke uansett,
# så den hindrer ikke gruppen. Alle andre grunner gjør det.
GRUPPE_UTILGJENGELIG = "utilgjengelig"


def del_med_grupper(
    plan: Plan, grupper: dict[str, list[str]]
) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """Velg grupper for planen: ([(gruppe, medlemmer som spiller)], resten).

    En gruppe kan brukes når hvert medlem skal spille eller er utilgjengelig.
    Er et medlem slått av eller ute på grunn av reglene (baby sover, gjester,
    natt), brukes ikke gruppen, for den spiller på alle sine høyttalere. Flest
    spillende først. Volumet settes på hvert medlem, så de trenger ikke ha
    samme volum.
    """
    grunner = {d.entity_id: d.grunn for d in plan.detaljer if not d.spiller}
    kandidater = []
    for gruppe, medlemmer in grupper.items():
        medlemmer = [m for m in dict.fromkeys(medlemmer) if m != gruppe]
        if len(medlemmer) < 2 or gruppe in plan.maal:
            continue
        kandidater.append((gruppe, medlemmer))
    rest = list(plan.maal)
    brukt: set[str] = set()
    valgt: list[tuple[str, list[str]]] = []
    while True:
        beste = None
        for gruppe, medlemmer in kandidater:
            if any(m in brukt for m in medlemmer):
                continue
            spiller = [m for m in medlemmer if m in rest]
            if len(spiller) < 2 or any(
                grunner.get(m) != GRUPPE_UTILGJENGELIG
                for m in medlemmer
                if m not in rest
            ):
                continue
            if beste is None or len(spiller) > len(beste[1]):
                beste = (gruppe, spiller, medlemmer)
        if beste is None:
            return valgt, rest
        gruppe, spiller, medlemmer = beste
        valgt.append((gruppe, spiller))
        brukt.update(medlemmer)
        rest = [e for e in rest if e not in spiller]


# --- Taletekst ---------------------------------------------------------------------

# Meldinger lengre enn dette leses ikke opp i sin helhet: da leses tittelen, eller
# det som får plass. 0 = ingen grense.
STANDARD_TALE_MAKS = 250

_USYNLIG = {"️", "‍", "⃣"}
_PUNKTER = {"•", "◦", "▪", "‣", "·", "–", "—", "…"}


def rens_tale(tekst: str | None) -> str:
    """Tekst som kan leses opp: uten emoji, punkttegn og linjeskift.

    Hver linje blir en egen setning, så en liste leses med pauser i stedet for
    å bli lest som én lang setning.
    """
    setninger: list[str] = []
    for linje in str(tekst or "").splitlines():
        tegn = [
            " " if c in _PUNKTER else c
            for c in linje
            if c not in _USYNLIG and unicodedata.category(c) not in ("So", "Cs", "Co")
        ]
        linje = " ".join("".join(tegn).split()).strip(" :;,")
        if not linje:
            continue
        if setninger and setninger[-1][-1] not in ".!?":
            setninger[-1] += "."
        setninger.append(linje)
    return " ".join(setninger)


def _kort(tekst: str, maks: int) -> str:
    """Hele setninger som får plass innen maks tegn, ellers kuttet ved et ord."""
    if len(tekst) <= maks:
        return tekst
    ut = ""
    for setning in tekst.replace("! ", "!\n").replace("? ", "?\n").replace(". ", ".\n").splitlines():
        if len(ut) + len(setning) + 1 > maks:
            break
        ut = f"{ut} {setning}".strip()
    if ut:
        return ut
    return tekst[:maks].rsplit(" ", 1)[0].rstrip(" ,;:") + "."


def taletekst(
    melding: str,
    tittel: str | None = None,
    tts_melding: str | None = None,
    maks: int = STANDARD_TALE_MAKS,
) -> str:
    """Det som leses opp for et varsel.

    En egen tts_melding brukes som den er (bare renset). Ellers leses meldingen,
    men er den lengre enn maks tegn, leses tittelen i stedet, eller så mye av
    meldingen som får plass. Lange lister hører hjemme på telefonen.
    """
    if (tts_melding or "").strip():
        return rens_tale(tts_melding)
    tekst = rens_tale(melding)
    if maks <= 0 or len(tekst) <= maks:
        return tekst
    if (overskrift := rens_tale(tittel)):
        return overskrift
    return _kort(tekst, maks)
