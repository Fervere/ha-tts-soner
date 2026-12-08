"""Nattkøen som huskeliste: se, legg til eller slett meldinger som venter."""

from __future__ import annotations

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TtsSonerConfigEntry
from .entity import TtsSonerEntitet
from .logic import PRIORITET_INFO
from .manager import TtsSonerManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TtsSonerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([NattKoListe(entry.runtime_data)])


class NattKoListe(TtsSonerEntitet, TodoListEntity):
    """Meldinger som spilles når du står opp."""

    _attr_name = "Nattkø"
    _attr_icon = "mdi:playlist-clock"
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM | TodoListEntityFeature.DELETE_TODO_ITEM
    )

    def __init__(self, manager: TtsSonerManager) -> None:
        super().__init__(manager, "nattko")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.lytt(self._oppdater))

    @callback
    def _oppdater(self) -> None:
        self.async_write_ha_state()

    @property
    def todo_items(self) -> list[TodoItem]:
        return [
            TodoItem(
                uid=e["uid"],
                summary=e["melding"],
                description=f"{e['prioritet']} · {e['tid'][11:16]}",
                status=TodoItemStatus.NEEDS_ACTION,
            )
            for e in self.manager.nattko.elementer
        ]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        prioritet = (item.description or PRIORITET_INFO).split(" ")[0]
        self.manager.nattko.legg_til(item.summary or "", prioritet)
        self.manager.oppdatert()

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        self.manager.nattko.fjern(uids)
        self.manager.oppdatert()
