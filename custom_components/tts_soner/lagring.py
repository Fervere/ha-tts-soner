"""Data som skal overleve omstart: nattkø, varsellogg og aktive alarmer."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, LOGG_MAKS
from .logic import PRIORITET_INFO, PRIORITETER


def ny_id() -> str:
    return uuid4().hex[:10]


def na_iso() -> str:
    return dt_util.now().isoformat(timespec="seconds")


class _Lagret:
    """Liten hjelper rundt Home Assistants Store."""

    def __init__(self, hass: HomeAssistant, navn: str) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{navn}")
        self.data: dict[str, Any] = {}

    async def async_last(self) -> None:
        self.data = dict(await self._store.async_load() or {})

    async def async_slett_fil(self) -> None:
        await self._store.async_remove()

    @callback
    def lagre(self) -> None:
        self._store.async_delay_save(lambda: self.data, 1)


class NattKo(_Lagret):
    """Meldinger som venter til ingen sover."""

    def __init__(self, hass: HomeAssistant, entry_id: str, navn: str = "nattko") -> None:
        super().__init__(hass, f"{entry_id}.{navn}")

    @property
    def elementer(self) -> list[dict[str, str]]:
        return self.data.setdefault("elementer", [])

    @callback
    def legg_til(self, melding: str, prioritet: str) -> None:
        if prioritet not in PRIORITETER:
            prioritet = PRIORITET_INFO
        self.elementer.append(
            {"uid": ny_id(), "melding": melding, "prioritet": prioritet, "tid": na_iso()}
        )
        self.lagre()

    @callback
    def fjern(self, uids: list[str]) -> None:
        self.data["elementer"] = [e for e in self.elementer if e["uid"] not in uids]
        self.lagre()

    @callback
    def ta_alle(self) -> list[dict[str, str]]:
        alle = self.elementer
        self.data["elementer"] = []
        self.lagre()
        return alle


class VarselLogg(_Lagret):
    """Alle varsler i et antall dager. Nyeste først."""

    def __init__(self, hass: HomeAssistant, entry_id: str, dager: int) -> None:
        super().__init__(hass, f"{entry_id}.logg")
        self.dager = dager

    @property
    def elementer(self) -> list[dict[str, Any]]:
        return self.data.setdefault("elementer", [])

    @property
    def sist_varslet(self) -> datetime | None:
        if verdi := self.data.get("sist_varslet"):
            return dt_util.parse_datetime(verdi)
        return None

    @callback
    def merk_sendt(self) -> None:
        self.data["sist_varslet"] = na_iso()
        self.lagre()

    @callback
    def legg_til(self, element: dict[str, Any]) -> None:
        self.elementer.insert(0, element)
        self.rydd()
        self.lagre()

    @callback
    def slett(self, ider: list[str]) -> int:
        """Slett varsler fra loggen. Gir antall som ble slettet."""
        for_ = len(self.elementer)
        fjern = set(ider)
        self.data["elementer"] = [e for e in self.elementer if e.get("id") not in fjern]
        slettet = for_ - len(self.elementer)
        if slettet:
            self.lagre()
        return slettet

    @callback
    def rydd(self) -> None:
        """Fjern det som er eldre enn grensen."""
        # Lista er sortert nyeste først, så det gamle ligger bakerst: se bare
        # på slutten i stedet for å lese tiden på alle (opptil LOGG_MAKS).
        grense = dt_util.now() - timedelta(days=self.dager)
        elementer = self.elementer
        for_ = len(elementer)
        del elementer[LOGG_MAKS:]
        while elementer and (
            (t := dt_util.parse_datetime(elementer[-1]["tid"])) is not None and t < grense
        ):
            elementer.pop()
        if len(elementer) != for_:
            self.lagre()

    def finn(self, varsel_id: str) -> dict[str, Any] | None:
        return next((e for e in self.elementer if e.get("id") == varsel_id), None)

    @callback
    def legg_til_hendelse(self, varsel_id: str, hendelse: dict[str, Any]) -> None:
        if element := self.finn(varsel_id):
            element.setdefault("hendelser", []).append({"tid": na_iso(), **hendelse})
            self.lagre()

    def sok(
        self,
        prioriteter: list[str] | None = None,
        antall: int = 50,
        siden: datetime | None = None,
        til: datetime | None = None,
        tekst: str | None = None,
    ) -> list[dict[str, Any]]:
        """Filtrer loggen."""
        ut: list[dict[str, Any]] = []
        tekst = (tekst or "").lower().strip()
        for e in self.elementer:
            tid = dt_util.parse_datetime(e["tid"])
            if tid is None:
                continue
            if til and tid >= til:
                continue
            if siden and tid < siden:
                break  # Lista er sortert nyeste først.
            if prioriteter and e.get("prioritet") not in prioriteter:
                continue
            if tekst and tekst not in e.get("melding", "").lower():
                continue
            ut.append(e)
            if len(ut) >= antall:
                break
        return ut


class EnhetsvaktLager(_Lagret):
    """Enhetsvakten: når hver feil startet, hva som er varslet og hva som er rapportert."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        super().__init__(hass, f"{entry_id}.enhetsvakt")

    @property
    def siden(self) -> dict[str, str]:
        """entity_id -> når feilen startet (iso). Overlever omstart."""
        return self.data.setdefault("siden", {})

    @property
    def varslet(self) -> dict[str, dict[str, Any]]:
        """Gruppenøkkel -> push som er sendt straks og skal fjernes når feilen er borte."""
        return self.data.setdefault("varslet", {})

    @property
    def rapportert(self) -> list[str]:
        """entity_id-er som allerede har vært med i en samlemelding."""
        return self.data.setdefault("rapportert", [])

    @property
    def sist_samle(self) -> str | None:
        return self.data.get("sist_samle")

    @sist_samle.setter
    def sist_samle(self, verdi: str | None) -> None:
        self.data["sist_samle"] = verdi


class AktiveAlarmer(_Lagret):
    """Alarmer som venter på kvittering."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        super().__init__(hass, f"{entry_id}.alarmer")

    @property
    def alarmer(self) -> dict[str, dict[str, Any]]:
        return self.data.setdefault("alarmer", {})

    @callback
    def sett(self, alarm_id: str, alarm: dict[str, Any]) -> None:
        self.alarmer[alarm_id] = alarm
        self.lagre()

    @callback
    def fjern(self, alarm_id: str) -> dict[str, Any] | None:
        alarm = self.alarmer.pop(alarm_id, None)
        self.lagre()
        return alarm
