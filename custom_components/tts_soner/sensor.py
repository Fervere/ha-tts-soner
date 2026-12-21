"""Sensorer: hvor TTS spilles akkurat nå og hvorfor, varselloggen og enhetsvakten."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)

from . import TtsSonerConfigEntry
from .const import EV_KATEGORIER
from .enhetsvakt import linje
from .entity import TtsSonerEntitet
from .logic import Plan
from .manager import TtsSonerManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities(
        [
            AktiveHoyttalere(manager),
            Modus(manager),
            SisteVarsel(manager),
            SistVarslet(manager),
            EnhetsvaktFeil(manager),
            Alarmliste(manager),
        ]
    )


def _svarer(tilstand: State | None) -> bool:
    return tilstand is not None and tilstand.state not in (
        STATE_UNAVAILABLE,
        STATE_UNKNOWN,
    )


class _PlanSensor(TtsSonerEntitet, SensorEntity):
    """Oppdateres når innstillinger, klokka eller høyttalere endrer seg."""

    def __init__(self, manager: TtsSonerManager, nokkel: str) -> None:
        super().__init__(manager, nokkel)
        self._plan: Plan = manager.plan()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.lytt(self._oppdater))
        self.async_on_remove(
            async_track_time_change(self.hass, self._hvert_minutt, second=0)
        )
        if self.manager.sovn_sensorer:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, self.manager.sovn_sensorer, self._sovn_endret
                )
            )
        if hoyttalere := self.manager.alle_entiteter():
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, hoyttalere, self._hoyttaler_endret
                )
            )
        self._oppdater()

    @callback
    def _hvert_minutt(self, _na: datetime) -> None:
        self._oppdater()

    @callback
    def _sovn_endret(self, _event: Event) -> None:
        self._oppdater()

    @callback
    def _hoyttaler_endret(self, event: Event) -> None:
        # Bare tilgjengelighet betyr noe for reglene, ikke hva som spilles.
        if _svarer(event.data.get("old_state")) != _svarer(event.data.get("new_state")):
            self._oppdater()

    @callback
    def _oppdater(self) -> None:
        self._plan = self.manager.plan()
        if self.hass is not None:
            self.async_write_ha_state()


class AktiveHoyttalere(_PlanSensor):
    """Antall høyttalere som får en vanlig info-melding nå."""

    _attr_name = "Aktive høyttalere"
    _attr_icon = "mdi:speaker-multiple"
    _attr_native_unit_of_measurement = "høyttalere"
    _unrecorded_attributes = frozenset({"detaljer", "volum"})

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "aktive_hoyttalere")

    @property
    def native_value(self) -> int:
        return len(self._plan.maal)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        deling = self.manager.gruppe_deling(self._plan)
        return {
            "aktive": self._plan.maal,
            "grupper": [g for g, _ms in deling[0]] if deling else [],
            "via_gruppe": {m: g for g, ms in deling[0] for m in ms} if deling else {},
            "aktive_navn": [self.manager.vennlig_navn(e) for e in self._plan.maal],
            "volum": {e: round(v) for e, v in self._plan.volumer.items()},
            "modus": self._plan.modus,
            "grunn": self._plan.grunn,
            "sover": self.manager.sover(),
            "sovende": self.manager.sovende(),
            "i_nattko": len(self.manager.nattko.elementer),
            "i_gjesterom_ko": len(self.manager.gjesteko.elementer),
            "i_ko": self.manager.antall_i_ko,
            "spiller_na": self.manager.spiller_na,
            "detaljer": [
                {**d.som_dict(), "navn": self.manager.vennlig_navn(d.entity_id)}
                for d in self._plan.detaljer
            ],
        }


class Modus(_PlanSensor):
    """Normal, Baby sover, Natt, Test eller Av."""

    _attr_name = "Modus"
    _attr_icon = "mdi:account-voice"

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "modus")

    @property
    def native_value(self) -> str:
        return self._plan.modus


def _kort(element: dict[str, Any] | None) -> str | None:
    """«HH:MM - melding», som i de gamle input_text-minnene."""
    if not element:
        return None
    return f"{element['tid'][11:16]} - {element['melding']}"[:255]


class _LoggSensor(TtsSonerEntitet, SensorEntity):
    """Oppdateres når et varsel sendes."""

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.lytt(self.async_write_ha_state))


class SisteVarsel(_LoggSensor):
    """Siste lagrede varsel, med historikk som attributt."""

    _attr_name = "Siste varsel"
    _attr_icon = "mdi:message-text-clock"
    _unrecorded_attributes = frozenset({"historikk"})

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "siste_varsel")

    @property
    def native_value(self) -> str | None:
        elementer = self.manager.logg.elementer
        return _kort(elementer[0] if elementer else None)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        elementer = self.manager.logg.elementer
        siste = elementer[0] if elementer else {}
        return {
            "forrige": _kort(elementer[1] if len(elementer) > 1 else None),
            "melding": siste.get("melding"),
            "prioritet": siste.get("prioritet"),
            "tid": siste.get("tid"),
            "historikk": elementer[:20],
        }


class SistVarslet(_LoggSensor):
    """Når siste varsel ble sendt (også de som ikke lagres i loggen)."""

    _attr_name = "Sist varslet"
    _attr_icon = "mdi:clock-check-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "sist_varslet")

    @property
    def native_value(self) -> datetime | None:
        return self.manager.logg.sist_varslet


class EnhetsvaktFeil(_LoggSensor):
    """Antall enheter med feil akkurat nå, med lista som attributter."""

    _attr_name = "Enhetsvakt"
    _attr_icon = "mdi:shield-check-outline"
    _attr_native_unit_of_measurement = "feil"
    _unrecorded_attributes = frozenset(EV_KATEGORIER)

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "enhetsvakt")

    @property
    def native_value(self) -> int:
        return sum(self.manager.enhetsvakt.antall().values())

    @property
    def icon(self) -> str:
        return "mdi:shield-alert-outline" if self.native_value else "mdi:shield-check-outline"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        vakt = self.manager.enhetsvakt
        ut: dict[str, Any] = {
            "pa": vakt.oppsett.pa,
            "antall": vakt.antall(),
            "neste_samlemelding": vakt.neste_samlemelding(),
        }
        for kategori in EV_KATEGORIER:
            ut[kategori] = [
                linje(g).removeprefix("• ")
                for g in vakt.grupper
                if g.kategori == kategori and vakt.oppsett.modus[kategori] != "av"
            ]
        return ut


class Alarmliste(_LoggSensor):
    """Antall rader i alarmlista som ikke er kvittert, med lista som attributt."""

    _attr_name = "Alarmliste"
    _attr_native_unit_of_measurement = "ukvittert"
    _unrecorded_attributes = frozenset({"rader"})

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "alarmliste")

    @property
    def native_value(self) -> int:
        return self.manager.alarmliste.antall_ukvitterte

    @property
    def icon(self) -> str:
        return "mdi:bell-alert" if self.native_value else "mdi:bell-check-outline"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        liste = self.manager.alarmliste
        return {
            "antall": liste.antall(),
            "rader": [
                {
                    "id": r["id"],
                    "status": r["status"],
                    "prioritet": r["prioritet"],
                    "melding": r["melding"],
                    "start": r["start"],
                }
                for r in liste.liste()
            ],
        }
