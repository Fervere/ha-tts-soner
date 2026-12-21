"""Brytere: hovedbryter, baby sover, gjester, testmodus, julemodus og én per høyttaler."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from . import TtsSonerConfigEntry
from .const import DOMAIN
from .entity import TtsSonerEntitet
from .logic import ROLLE_BABY, ROLLE_EKSTRA, ROLLE_FELLES, ROLLE_GJEST, ROLLE_SOVEROM
from .manager import TtsSonerManager, mottaker_navn

KONTROLLER: list[tuple[str, str, str]] = [
    # (felt i Tilstand, navn, ikon)
    ("varsler_pa", "Høyttalervarsler", "mdi:bullhorn"),
    ("baby_sover", "Baby sover", "mdi:baby-face-outline"),
    ("gjester", "Overnattingsgjester", "mdi:account-group"),
    ("sover_gjesterom", "Sover på gjesterommet", "mdi:bed-outline"),
    ("testmodus", "Testmodus", "mdi:test-tube"),
    ("julemodus", "Julemodus", "mdi:pine-tree"),
]

ROLLENAVN = {
    ROLLE_FELLES: "felles",
    ROLLE_SOVEROM: "soverom",
    ROLLE_BABY: "babyrom",
    ROLLE_GJEST: "gjesterom",
    ROLLE_EKSTRA: "ekstra",
}
HOYTTALER_PREFIKS = "hoyttaler_"
PUSH_PREFIKS = "push_"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    entiteter: list[SwitchEntity] = [
        KontrollBryter(manager, felt, navn, ikon) for felt, navn, ikon in KONTROLLER
    ]
    hoyttalere = manager.hoyttalere.alle()
    entiteter += [HoyttalerBryter(manager, e, rolle) for e, rolle in hoyttalere]
    entiteter += [PushBryter(manager, m) for m in manager.mottakere]
    async_add_entities(entiteter)

    # Rydd bort brytere for høyttalere og mottakere som er fjernet fra oppsettet.
    gyldige = {f"{entry.entry_id}_{HOYTTALER_PREFIKS}{e}" for e, _ in hoyttalere} | {
        f"{entry.entry_id}_{PUSH_PREFIKS}{m}" for m in manager.mottakere
    }
    prefikser = (
        f"{entry.entry_id}_{HOYTTALER_PREFIKS}",
        f"{entry.entry_id}_{PUSH_PREFIKS}",
    )
    register = er.async_get(hass)
    for oppforing in er.async_entries_for_config_entry(register, entry.entry_id):
        if (
            oppforing.domain == "switch"
            and oppforing.platform == DOMAIN
            and oppforing.unique_id.startswith(prefikser)
            and oppforing.unique_id not in gyldige
        ):
            register.async_remove(oppforing.entity_id)


class KontrollBryter(TtsSonerEntitet, SwitchEntity, RestoreEntity):
    """Bryter som styrer ett felt i reglene."""

    def __init__(
        self, manager: TtsSonerManager, felt: str, navn: str, ikon: str
    ) -> None:
        super().__init__(manager, felt)
        self._felt = felt
        self._attr_name = navn
        self._attr_icon = ikon

    def _automatisk(self) -> bool:
        """Styres feltet av sensorer eller en annen entitet?"""
        m = self.manager
        return (self._felt == "baby_sover" and bool(m.baby_sensorer)) or (
            self._felt == "gjester" and bool(m.gjester_entitet)
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.lytt(self.async_write_ha_state))
        if self._automatisk():
            # Sensorene bestemmer, ikke forrige tilstand. Unntak: Baby sover
            # som var låst på for hånd, er det fortsatt til låsen går ut.
            siste = await self.async_get_last_state()
            if (
                self._felt == "baby_sover"
                and siste is not None
                and siste.state == STATE_ON
                and (til := dt_util.parse_datetime(str(siste.attributes.get("laast_til") or "")))
            ):
                self.manager.gjenopprett_baby_las(til)
            return
        if (siste := await self.async_get_last_state()) and siste.state in (
            STATE_ON,
            STATE_OFF,
        ):
            setattr(self.manager.tilstand, self._felt, siste.state == STATE_ON)
            self.manager.oppdatert()

    @property
    def is_on(self) -> bool:
        return bool(getattr(self.manager.tilstand, self._felt))

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        m = self.manager
        if self._felt == "baby_sover" and m.baby_sensorer:
            return {
                "styres_av": m.baby_sensorer,
                "detektert": m.baby_detektert(),
                "endres": None if m.baby_last() else m.baby_venter,
                # Trykket på for hånd: sensorene får ikke slå den av før dette
                "laast_til": m.baby_last_til.isoformat(timespec="seconds")
                if m.baby_last()
                else None,
            }
        if self._felt == "gjester" and m.gjester_entitet:
            return {"styres_av": [m.gjester_entitet]}
        return None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._sett(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._sett(False)

    async def _sett(self, verdi: bool) -> None:
        if self._felt == "gjester":
            await self.manager.async_sett_gjester(verdi)
            return
        if self._felt == "baby_sover":
            self.manager.manuell_baby(verdi)
            return
        setattr(self.manager.tilstand, self._felt, verdi)
        self.async_write_ha_state()
        self.manager.oppdatert()


class HoyttalerBryter(TtsSonerEntitet, SwitchEntity, RestoreEntity):
    """Slå én høyttaler av eller på for TTS, uansett rolle."""

    _attr_icon = "mdi:speaker"

    def __init__(self, manager: TtsSonerManager, entity_id: str, rolle: str) -> None:
        super().__init__(manager, f"{HOYTTALER_PREFIKS}{entity_id}")
        self._hoyttaler = entity_id
        self._rolle = rolle
        self._attr_name = f"Høyttaler {manager.vennlig_navn(entity_id)}"
        self._attr_extra_state_attributes = {
            "media_player": entity_id,
            "rolle": ROLLENAVN.get(rolle, rolle),
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (siste := await self.async_get_last_state()) and siste.state == STATE_OFF:
            self.manager.tilstand.avslatt.add(self._hoyttaler)
            self.manager.oppdatert()

    @property
    def is_on(self) -> bool:
        return self._hoyttaler not in self.manager.tilstand.avslatt

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.manager.tilstand.avslatt.discard(self._hoyttaler)
        self.async_write_ha_state()
        self.manager.oppdatert()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.manager.tilstand.avslatt.add(self._hoyttaler)
        self.async_write_ha_state()
        self.manager.oppdatert()


class PushBryter(TtsSonerEntitet, SwitchEntity, RestoreEntity):
    """Slå push av eller på for én mottaker."""

    _attr_icon = "mdi:cellphone-message"

    def __init__(self, manager: TtsSonerManager, mottaker: str) -> None:
        super().__init__(manager, f"{PUSH_PREFIKS}{mottaker}")
        self._mottaker = mottaker
        self._attr_name = f"Push {mottaker_navn(mottaker)}"
        self._attr_extra_state_attributes = {"notify": f"notify.{mottaker}"}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (siste := await self.async_get_last_state()) and siste.state == STATE_OFF:
            self.manager.push_av.add(self._mottaker)

    @property
    def is_on(self) -> bool:
        return self._mottaker not in self.manager.push_av

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.manager.push_av.discard(self._mottaker)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.manager.push_av.add(self._mottaker)
        self.async_write_ha_state()
