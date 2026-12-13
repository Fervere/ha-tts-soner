"""Volum-glidebrytere."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TtsSonerConfigEntry
from .const import CONF_MAKS_VOLUM
from .entity import TtsSonerEntitet
from .manager import TtsSonerManager

VOLUM: list[tuple[str, str, str]] = [
    # (felt i Tilstand, navn, ikon)
    ("volum_felles", "Volum felles", "mdi:volume-high"),
    ("volum_soverom", "Volum soverom", "mdi:bed"),
    ("volum_babyrom", "Volum babyrom", "mdi:baby-face-outline"),
    ("volum_ekstra", "Volum ekstra", "mdi:speaker-wireless"),
    ("volum_natt", "Volum natt (maks)", "mdi:weather-night"),
    ("volum_baby_sover", "Volum når baby sover (maks)", "mdi:volume-low"),
    ("volum_alarm", "Volum alarm", "mdi:alarm-light"),
    ("volum_alarm_natt", "Volum alarm om natta (maks)", "mdi:alarm-snooze"),
    ("volum_test", "Volum test", "mdi:test-tube"),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    # Gjesterommet bruker felles-volumet nå (fra 0.12.0): fjern den gamle entiteten.
    register = er.async_get(hass)
    if gammel := register.async_get_entity_id(
        "number", entry.domain, f"{entry.entry_id}_volum_gjesterom"
    ):
        register.async_remove(gammel)
    async_add_entities(VolumTall(manager, f, n, i) for f, n, i in VOLUM)


class VolumTall(TtsSonerEntitet, RestoreNumber):
    """Volum i prosent for én situasjon."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 5
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self, manager: TtsSonerManager, felt: str, navn: str, ikon: str
    ) -> None:
        super().__init__(manager, felt)
        self._felt = felt
        self._attr_name = navn
        self._attr_icon = ikon

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (siste := await self.async_get_last_number_data()) and (
            siste.native_value is not None
        ):
            setattr(self.manager.tilstand, self._felt, self._innenfor(siste.native_value))
            self.manager.oppdatert()
        elif getattr(self.manager.tilstand, self._felt) > self._maks:
            setattr(self.manager.tilstand, self._felt, float(self._maks))
            self.manager.oppdatert()

    @property
    def _maks(self) -> float:
        """Grensen fra Innstillinger → Volumgrenser (100 = ingen)."""
        nokkel = CONF_MAKS_VOLUM.get(self._felt)
        try:
            maks = float(self.manager.oppsett.get(nokkel, 100)) if nokkel else 100.0
        except (TypeError, ValueError):
            maks = 100.0
        return max(0.0, min(100.0, maks))

    def _innenfor(self, verdi: float) -> float:
        return min(float(verdi), self._maks)

    @property
    def extra_state_attributes(self) -> dict[str, float] | None:
        return {"maks": self._maks} if self._felt in CONF_MAKS_VOLUM else None

    @property
    def native_value(self) -> float:
        return float(getattr(self.manager.tilstand, self._felt))

    async def async_set_native_value(self, value: float) -> None:
        setattr(self.manager.tilstand, self._felt, self._innenfor(value))
        self.async_write_ha_state()
        self.manager.oppdatert()
