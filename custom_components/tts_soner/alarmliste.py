"""Alarmlista: advarsler og alarmer slik et alarmsystem på en båt eller en fabrikk viser dem.

Hver rad har to ting som kan endre seg: om feilen fortsatt er der (aktiv), og om
noen har kvittert. Det gir tre synlige tilstander:

- ny: aktiv og ikke kvittert. Blinker.
- normal: gått over av seg selv, men ikke kvittert. Lyseblå til noen kvitterer.
- kvittert: kvittert, men feilen er der fortsatt. Fast farge til den er borte.

Kvittert og ikke lenger aktiv betyr ferdig: raden forsvinner.

Varsler der vi ikke vet når feilen er borte (en engangshendelse fra en
automasjon), blinker til de kvitteres og forsvinner da.

Når en rad er ferdig, flyttes den til historikken: når den kom, når den ble
kvittert og av hvem, når den gikk over, og hvor lenge den var aktiv.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from .lagring import _Lagret, na_iso
from .logic import PRIORITET_ADVARSEL, PRIORITET_ALARM

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)

LISTE_PRIORITETER = (PRIORITET_ADVARSEL, PRIORITET_ALARM)
STATUS_NY = "ny"
STATUS_NORMAL = "normal"
STATUS_KVITTERT = "kvittert"
STANDARD_NORMAL = "off"
# Så mange rader beholdes. Blir det flere, fjernes de eldste som har gått over.
MAKS_RADER = 200
# Historikken: høyst så mange, og ikke eldre enn loggen (dager).
MAKS_HISTORIKK = 2000
STANDARD_HISTORIKK_DAGER = 90

KILDE_VARSLE = "varsle"
KILDE_BRANN = "brann"
KILDE_ENHETSVAKT = "enhetsvakt"


# --- Ren logikk (testes uten Home Assistant) ---------------------------------------


def status(rad: dict[str, Any]) -> str:
    """ny, normal eller kvittert."""
    if not rad.get("aktiv"):
        return STATUS_NORMAL
    return STATUS_KVITTERT if rad.get("kvittert") else STATUS_NY


def er_normal(tilstand: str | None, normal: str | None) -> bool | None:
    """Er entiteten i normal tilstand? None når vi ikke vet (utilgjengelig)."""
    if tilstand is None or tilstand in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    onsket = [t.strip().lower() for t in str(normal or STANDARD_NORMAL).split(",") if t.strip()]
    return tilstand.lower() in (onsket or [STANDARD_NORMAL])


def sorter(rader: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Nye først, så de som har gått over, så kvitterte. Alarm før advarsel, nyeste først."""
    rekke = {STATUS_NY: 0, STATUS_NORMAL: 1, STATUS_KVITTERT: 2}
    nyest_forst = sorted(rader, key=lambda r: r.get("sist") or r.get("start") or "", reverse=True)
    return sorted(
        nyest_forst,
        key=lambda r: (rekke[status(r)], 0 if r.get("prioritet") == PRIORITET_ALARM else 1),
    )


def _sekunder(fra: str | None, til: str | None) -> int | None:
    start = dt_util.parse_datetime(fra) if fra else None
    slutt = dt_util.parse_datetime(til) if til else None
    if start is None or slutt is None:
        return None
    return max(0, round((slutt - start).total_seconds()))


def historikkrad(rad: dict[str, Any], slutt: str, grunn: str) -> dict[str, Any]:
    """Det som huskes om en ferdig rad.

    Aktiv fram til den gikk over. Uten noe som sier når feilen er borte, regnes
    den som aktiv til den ble kvittert.
    """
    aktiv_til = rad.get("normal") or rad.get("kvittert") or slutt
    return {
        "id": rad["id"],
        "prioritet": rad.get("prioritet"),
        "melding": rad.get("melding"),
        "tittel": rad.get("tittel"),
        "kilde": rad.get("kilde"),
        "start": rad.get("start"),
        "kvittert": rad.get("kvittert"),
        "kvittert_av": rad.get("kvittert_av"),
        "normal": rad.get("normal"),
        "slutt": slutt,
        "antall": rad.get("antall", 1),
        "grunn": grunn,
        "aktiv_sek": _sekunder(rad.get("start"), aktiv_til),
        "til_kvittert_sek": _sekunder(rad.get("start"), rad.get("kvittert")),
        "hendelser": list(rad.get("hendelser") or []),
    }


class AlarmListe(_Lagret):
    """Radene i alarmlista og historikken. Overlever omstart."""

    def __init__(
        self, hass: HomeAssistant, entry_id: str, dager: int = STANDARD_HISTORIKK_DAGER
    ) -> None:
        super().__init__(hass, f"{entry_id}.alarmliste")
        self.hass = hass
        self.dager = dager
        self._lyttere: list[Callable[[], None]] = []
        self._folger: Callable[[], None] | None = None
        self._folger_sett: frozenset[str] = frozenset()
        self._entry: ConfigEntry | None = None

    @property
    def rader(self) -> dict[str, dict[str, Any]]:
        return self.data.setdefault("rader", {})

    def liste(self) -> list[dict[str, Any]]:
        return [{**r, "status": status(r)} for r in sorter(list(self.rader.values()))]

    @property
    def _historikk(self) -> list[dict[str, Any]]:
        return self.data.setdefault("historikk", [])

    def historikk(self, antall: int | None = None) -> list[dict[str, Any]]:
        """Ferdige rader, nyeste først."""
        return list(self._historikk[:antall] if antall else self._historikk)

    @callback
    def _avslutt(self, rad: dict[str, Any], grunn: str) -> None:
        """Raden er ferdig: flytt den til historikken."""
        self.rader.pop(rad["id"], None)
        self._historikk.insert(0, historikkrad(rad, na_iso(), grunn))
        self.rydd_historikk()

    @callback
    def rydd_historikk(self) -> None:
        grense = dt_util.now() - timedelta(days=self.dager)
        beholdt = [
            h for h in self._historikk[:MAKS_HISTORIKK]
            if (t := dt_util.parse_datetime(h.get("slutt") or "")) is None or t >= grense
        ]
        if len(beholdt) != len(self._historikk):
            self.data["historikk"] = beholdt
            self.lagre()

    @staticmethod
    def _hendelse(rad: dict[str, Any], hva: str, av: str | None = None) -> None:
        hendelse: dict[str, Any] = {"tid": na_iso(), "hva": hva}
        if av:
            hendelse["av"] = av
        rad.setdefault("hendelser", []).append(hendelse)

    @property
    def antall_ukvitterte(self) -> int:
        return sum(1 for r in self.rader.values() if not r.get("kvittert"))

    def antall(self) -> dict[str, int]:
        ut = {STATUS_NY: 0, STATUS_NORMAL: 0, STATUS_KVITTERT: 0}
        for r in self.rader.values():
            ut[status(r)] += 1
        return ut

    # --- Endringer -----------------------------------------------------------------

    @callback
    def meld(
        self,
        rad_id: str,
        *,
        prioritet: str,
        melding: str,
        tittel: str | None = None,
        kilde: str = KILDE_VARSLE,
        varsel_id: str | None = None,
        alarm_id: str | None = None,
        folges: bool = False,
        entitet: str | None = None,
        normal_tilstand: str | None = None,
        url: str | None = None,
    ) -> dict[str, Any]:
        """Ny feil, eller samme feil på nytt: aktiv og ukvittert igjen."""
        na = na_iso()
        gammel = self.rader.get(rad_id)
        rad: dict[str, Any] = {
            "id": rad_id,
            "prioritet": prioritet,
            "melding": melding,
            "tittel": tittel,
            "kilde": kilde,
            "varsel_id": varsel_id,
            "alarm_id": alarm_id,
            "folges": bool(folges or entitet),
            "entitet": entitet,
            "normal_tilstand": normal_tilstand if entitet else None,
            "url": url,
            "start": gammel["start"] if gammel else na,
            "sist": na,
            "antall": (gammel.get("antall", 1) + 1) if gammel else 1,
            "aktiv": True,
            "kvittert": None,
            "kvittert_av": None,
            "normal": None,
            "hendelser": list(gammel.get("hendelser") or []) if gammel else [],
        }
        self._hendelse(rad, "kom igjen" if gammel else "kom")
        # En høyere prioritet blir stående til raden er ferdig.
        if gammel and gammel.get("prioritet") == PRIORITET_ALARM:
            rad["prioritet"] = PRIORITET_ALARM
        self.rader[rad_id] = rad
        # Feilen er allerede borte når varselet kommer: rett til «normal».
        if entitet and self._entitet_normal(rad) is True:
            rad["aktiv"] = False
            rad["normal"] = na
            self._hendelse(rad, "normal")
        self._rydd()
        self._endret()
        return rad

    @callback
    def til_normal(self, rad_id: str) -> bool:
        """Feilen er borte. Kvittert fra før: ferdig. Ellers lyseblå til noen kvitterer."""
        rad = self.rader.get(rad_id)
        if rad is None or not rad.get("aktiv"):
            return False
        rad["normal"] = na_iso()
        self._hendelse(rad, "normal")
        if rad.get("kvittert"):
            self._avslutt(rad, "normal")
        else:
            rad["aktiv"] = False
        self._endret()
        return True

    def velg(self, rad_id: str | None) -> list[str]:
        """Radene som skal kvitteres: én, eller alle som ikke er kvittert."""
        if rad_id:
            return [rad_id] if rad_id in self.rader else []
        return [k for k, r in self.rader.items() if not r.get("kvittert")]

    @callback
    def kvitter(self, ider: list[str], av: str | None = None) -> list[str]:
        """Kvitter: borte (eller ukjent om borte) = ferdig. Fortsatt aktiv = fast farge."""
        kvittert: list[str] = []
        for rad_id in ider:
            rad = self.rader.get(rad_id)
            if rad is None or rad.get("kvittert"):
                continue
            kvittert.append(rad_id)
            rad["kvittert"] = na_iso()
            rad["kvittert_av"] = av
            self._hendelse(rad, "kvittert", av)
            if not rad.get("aktiv") or not rad.get("folges"):
                self._avslutt(rad, "kvittert")
        if kvittert:
            self._endret()
        return kvittert

    @callback
    def fjern(self, rad_id: str) -> bool:
        if (rad := self.rader.get(rad_id)) is None:
            return False
        self._avslutt(rad, "fjernet")
        self._endret()
        return True

    @callback
    def _rydd(self) -> None:
        if len(self.rader) <= MAKS_RADER:
            return
        # Først de som har gått over eller er kvittert, eldste først, så resten.
        rekke = sorted(
            self.rader.values(),
            key=lambda r: (status(r) == STATUS_NY, r.get("sist") or ""),
        )
        for rad in rekke[: len(self.rader) - MAKS_RADER]:
            self._avslutt(rad, "for mange")

    @callback
    def _endret(self) -> None:
        self.lagre()
        self._folg_entiteter()
        for lytter in list(self._lyttere):
            lytter()

    def lytt(self, tilbakekall: Callable[[], None]) -> Callable[[], None]:
        self._lyttere.append(tilbakekall)

        def _fjern() -> None:
            if tilbakekall in self._lyttere:
                self._lyttere.remove(tilbakekall)

        return _fjern

    # --- Følg entiteter som sier når feilen er borte -----------------------------

    async def async_start(self, entry: ConfigEntry) -> None:
        """Last lista og sjekk entitetene (de kan ha endret seg mens HA var av)."""
        await self.async_last()
        self.rydd_historikk()
        self._entry = entry
        entry.async_on_unload(self._stopp_folging)
        self._folg_entiteter()
        self.sjekk_entiteter()

    def _entitet_normal(self, rad: dict[str, Any]) -> bool | None:
        tilstand = self.hass.states.get(rad["entitet"])
        return er_normal(tilstand.state if tilstand else None, rad.get("normal_tilstand"))

    @callback
    def sjekk_entiteter(self) -> None:
        for rad_id, rad in list(self.rader.items()):
            if rad.get("aktiv") and rad.get("entitet") and self._entitet_normal(rad) is True:
                self.til_normal(rad_id)

    @callback
    def _folg_entiteter(self) -> None:
        if self._entry is None:
            return
        nye = frozenset(
            r["entitet"] for r in self.rader.values() if r.get("entitet") and r.get("aktiv")
        )
        if nye == self._folger_sett:
            return
        self._stopp_folging()
        self._folger_sett = nye
        if nye:
            self._folger = async_track_state_change_event(
                self.hass, list(nye), self._entitet_endret
            )

    @callback
    def _stopp_folging(self) -> None:
        if self._folger:
            self._folger()
            self._folger = None
        self._folger_sett = frozenset()

    @callback
    def _entitet_endret(self, event: Event) -> None:
        entity_id = event.data.get("entity_id")
        for rad_id, rad in list(self.rader.items()):
            if rad.get("entitet") == entity_id and rad.get("aktiv"):
                if self._entitet_normal(rad) is True:
                    self.til_normal(rad_id)
