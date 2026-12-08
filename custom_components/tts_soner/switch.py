"""Brytere: hovedbryter, baby sover, gjester, testmodus og én per høyttaler."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import TtsSonerConfigEntry
from .const import DOMAIN
from .entity import TtsSonerEntitet
from .logic import ROLLE_BABY, ROLLE_FELLES, ROLLE_GJEST
from .manager import TtsSonerManager

KONTROLLER: list[tuple[str, str, str]] = [
    # (felt i Tilstand, navn, ikon)
    ("varsler_pa", "Høyttalervarsler", "mdi:bullhorn"),
    ("baby_sover", "Baby sover", "mdi:baby-face-outline"),
    ("gjester", "Gjester", "mdi:account-group"),
    ("testmodus", "Testmodus", "mdi:test-tube"),
]

ROLLENAVN = {ROLLE_FELLES: "felles", ROLLE_BABY: "babyrom", ROLLE_GJEST: "gjesterom"}
HOYTTALER_PREFIKS = "hoyttaler_"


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
    async_add_entities(entiteter)

    # Rydd bort brytere for høyttalere som er fjernet fra oppsettet.
    gyldige = {
        f"{entry.entry_id}_{HOYTTALER_PREFIKS}{e}" for e, _ in hoyttalere
    }
    register = er.async_get(hass)
    for oppforing in er.async_entries_for_config_entry(register, entry.entry_id):
        if (
            oppforing.domain == "switch"
            and oppforing.platform == DOMAIN
            and oppforing.unique_id.startswith(f"{entry.entry_id}_{HOYTTALER_PREFIKS}")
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

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (siste := await self.async_get_last_state()) and siste.state in (
            STATE_ON,
            STATE_OFF,
        ):
            setattr(self.manager.tilstand, self._felt, siste.state == STATE_ON)
            self.manager.oppdatert()

    @property
    def is_on(self) -> bool:
        return bool(getattr(self.manager.tilstand, self._felt))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._sett(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._sett(False)

    def _sett(self, verdi: bool) -> None:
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
