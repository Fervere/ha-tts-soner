"""Statistikk over avspillinger: hvor ofte, hvor raskt, og hva som feiler."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import STAT_MAKS
from .lagring import _Lagret
from .logic import PRIORITETER


class Avspillinger(_Lagret):
    """Én rad per avspilling, nyeste først."""

    def __init__(self, hass: HomeAssistant, entry_id: str, dager: int) -> None:
        super().__init__(hass, f"{entry_id}.statistikk")
        self.dager = dager

    @property
    def elementer(self) -> list[dict[str, Any]]:
        return self.data.setdefault("elementer", [])

    @callback
    def legg_til(self, element: dict[str, Any]) -> None:
        elementer = self.elementer
        elementer.insert(0, element)
        # Nyeste først, så det gamle ligger bakerst: se bare på slutten i stedet
        # for å lese tiden på alle (opptil STAT_MAKS) ved hver avspilling.
        del elementer[STAT_MAKS:]
        grense = dt_util.now() - timedelta(days=self.dager)
        while elementer and (
            (t := dt_util.parse_datetime(elementer[-1]["tid"])) is not None and t < grense
        ):
            elementer.pop()
        self.lagre()

    @callback
    def nullstill(self) -> None:
        self.data["elementer"] = []
        self.lagre()


def _tid(element: dict[str, Any]) -> datetime | None:
    t = dt_util.parse_datetime(element.get("tid") or "")
    return dt_util.as_local(t) if t else None


def _avrund(verdi: float | None) -> float | None:
    return None if verdi is None else round(verdi, 2)


def _persentil(verdier: list[float], andel: float) -> float | None:
    if not verdier:
        return None
    sortert = sorted(verdier)
    indeks = min(len(sortert) - 1, max(0, round(andel * (len(sortert) - 1))))
    return sortert[indeks]


def _tall(verdier: list[float]) -> dict[str, float | None]:
    return {
        "median": _avrund(median(verdier)) if verdier else None,
        "p90": _avrund(_persentil(verdier, 0.9)),
        "maks": _avrund(max(verdier)) if verdier else None,
    }


def oppsummer(
    avspillinger: list[dict[str, Any]],
    varsler: list[dict[str, Any]],
    dager: int,
    navn: dict[str, str] | None = None,
    na: datetime | None = None,
    prioriteter: list[str] | None = None,
) -> dict[str, Any]:
    """Regn ut alt Statistikk-fanen viser for de siste `dager` dagene."""
    navn = navn or {}
    na = dt_util.as_local(na or dt_util.now())
    forste: date = na.date() - timedelta(days=dager - 1)

    def i_perioden(e: dict[str, Any]) -> datetime | None:
        t = _tid(e)
        return t if t and t.date() >= forste else None

    alle = [(t, e) for e in avspillinger if (t := i_perioden(e))]
    valgte = set(prioriteter or PRIORITETER)
    spill = [(t, e) for t, e in alle if (e.get("prioritet") or "info") in valgte]
    meld = [
        (t, e) for e in varsler
        if (t := i_perioden(e)) and (e.get("prioritet") or "info") in valgte
    ]

    # Sammenligning av prioritetene (alltid alle, uansett filter).
    sammenlign = []
    for p in PRIORITETER:
        rader = [e for _t, e in alle if (e.get("prioritet") or "info") == p]
        motorer_brukt: dict[str, int] = {}
        for e in rader:
            motorer_brukt[e.get("motor") or "?"] = motorer_brukt.get(e.get("motor") or "?", 0) + 1
        sammenlign.append({
            "prioritet": p,
            "antall": len(rader),
            "totalt": _tall([float(e["totalt_s"]) for e in rader if e.get("totalt_s") is not None]),
            "generering": _tall([float(e["generering_s"]) for e in rader if e.get("generering_s") is not None]),
            "motorer": sorted(motorer_brukt.items(), key=lambda m: -m[1]),
            "reserve": sum(1 for e in rader if e.get("reserve")),
        })

    per_dag: dict[date, dict[str, Any]] = {
        forste + timedelta(days=i): {"dato": (forste + timedelta(days=i)).isoformat(),
                                     "info": 0, "advarsel": 0, "alarm": 0,
                                     "varsler": 0, "push": 0}
        for i in range(dager)
    }
    per_time = [0] * 24
    per_prio = {p: 0 for p in PRIORITETER}
    for t, e in spill:
        p = e.get("prioritet") if e.get("prioritet") in PRIORITETER else "info"
        per_prio[p] += 1
        if t.date() in per_dag:
            per_dag[t.date()][p] += 1
        per_time[t.hour] += 1
    for t, e in meld:
        if t.date() in per_dag:
            per_dag[t.date()]["varsler"] += 1
            if e.get("push"):
                per_dag[t.date()]["push"] += 1

    # Per høyttaler: tid fra Chime TTS ble bedt om å spille til høyttaleren startet.
    hoyttalere: dict[str, dict[str, Any]] = {}
    for _t, e in spill:
        for entity_id, sek in (e.get("hoyttalere") or {}).items():
            h = hoyttalere.setdefault(entity_id, {"tider": [], "antall": 0, "ikke_startet": 0})
            h["antall"] += 1
            if sek is None:
                h["ikke_startet"] += 1
            else:
                h["tider"].append(float(sek))
    hoyttaler_liste = sorted(
        (
            {
                "entity_id": entity_id,
                "navn": navn.get(entity_id, entity_id),
                "antall": h["antall"],
                "startet": h["antall"] - h["ikke_startet"],
                "ikke_startet": h["ikke_startet"],
                **_tall(h["tider"]),
            }
            for entity_id, h in hoyttalere.items()
        ),
        key=lambda h: (-h["antall"], h["navn"]),
    )

    # Per stemmemotor: hvor lang tid talen tok å lage.
    motorer: dict[str, dict[str, Any]] = {}
    for _t, e in spill:
        m = motorer.setdefault(e.get("motor") or "?", {"tider": [], "antall": 0, "feil": 0})
        m["antall"] += 1
        if e.get("generering_s") is not None:
            m["tider"].append(float(e["generering_s"]))
    for _t, e in spill:
        # Feil og treghet hos hovedmotoren telles på den, selv om reserven spilte.
        if (hoved := e.get("hovedmotor")) and (
            e.get("reserve") in ("feil", "treg") or (e.get("hoved_feil") and e.get("motor") == hoved)
        ):
            m = motorer.setdefault(hoved, {"tider": [], "antall": 0, "feil": 0})
            m["feil"] += 1
        if e.get("reserve_feil") and (reservemotor := e.get("reservemotor")):
            m = motorer.setdefault(reservemotor, {"tider": [], "antall": 0, "feil": 0})
            m["feil"] += 1
    motor_liste = sorted(
        (
            {"motor": motor, "antall": m["antall"], "feil": m["feil"], **_tall(m["tider"])}
            for motor, m in motorer.items()
        ),
        key=lambda m: -m["antall"],
    )

    reserve = {"feil": 0, "treg": 0, "haster": 0, "reserve_feilet": 0}
    for _t, e in spill:
        if e.get("reserve") in reserve:
            reserve[e["reserve"]] += 1
        if e.get("reserve_feil"):
            reserve["reserve_feilet"] += 1

    totalt = [float(e["totalt_s"]) for _t, e in spill if e.get("totalt_s") is not None]
    generering = [float(e["generering_s"]) for _t, e in spill if e.get("generering_s") is not None]
    ko = [float(e["ko_s"]) for _t, e in spill if e.get("ko_s") is not None]
    ikke_startet = sum(
        1 for _t, e in spill if e.get("hoyttalere") and all(v is None for v in e["hoyttalere"].values())
    )
    feilet = sum(1 for _t, e in spill if e.get("chime_feil"))

    return {
        "dager": dager,
        "prioriteter": sorted(valgte, key=PRIORITETER.index),
        "per_prioritet_tall": sammenlign,
        "antall": len(spill),
        "varsler": len(meld),
        "per_prioritet": per_prio,
        "per_dag": list(per_dag.values()),
        "per_time": per_time,
        "totalt": _tall(totalt),
        "generering": _tall(generering),
        "ko": _tall(ko),
        "ikke_startet": ikke_startet,
        "feilet": feilet,
        "reserve": reserve,
        "hoyttalere": hoyttaler_liste,
        "motorer": motor_liste,
        "siste": [
            {**e, "navn": {k: navn.get(k, k) for k in (e.get("hoyttalere") or {})}}
            for _t, e in spill[:25]
        ],
        "forste_maling": avspillinger[-1]["tid"] if avspillinger else None,
    }
