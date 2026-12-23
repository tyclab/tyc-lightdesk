"""Per room of the tables, three entities: its light state, its holder and its sent record.

They are made from the tables at setup and again at each reload, which adds the entities of a new room and removes
those of a room that is gone. Each writes its state when the engine's winners, waits or sends change.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import DATA, DOMAIN
from .engine import SIGNAL, SIGNAL_ROOMS, Lightdesk


async def _async_remove_entity(hass: HomeAssistant, entity: RoomEntity) -> None:
    await entity.async_remove(force_remove=True)
    registry = er.async_get(hass)
    if entity.unique_id and (entry_id := registry.async_get_entity_id("sensor", DOMAIN, entity.unique_id)):
        registry.async_remove(entry_id)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    if discovery_info is None:
        return
    desk = hass.data[DATA]
    rooms: dict[str, list[RoomEntity]] = {}

    @callback
    def sync() -> None:
        for room in [room for room in rooms if room not in desk.tables.rooms]:
            for entity in rooms.pop(room):
                hass.async_create_task(_async_remove_entity(hass, entity), f"tyc_lightdesk remove {entity.entity_id}")
        new = []
        for room in desk.tables.rooms:
            if room not in rooms:
                rooms[room] = [LightState(desk, room), Holder(desk, room), Sent(desk, room)]
                new.extend(rooms[room])
        if new:
            async_add_entities(new)

    sync()
    async_dispatcher_connect(hass, SIGNAL_ROOMS, sync)


class RoomEntity(SensorEntity):
    _attr_should_poll = False
    KIND = ""

    def __init__(self, desk: Lightdesk, room: str) -> None:
        self.desk = desk
        self.room = room
        self._attr_unique_id = f"{DOMAIN}_{room}_{self.KIND}"
        self.entity_id = f"sensor.{room}_light_{self.KIND}"
        self._attr_name = f"{room} light {self.KIND}"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL, self.async_write_ha_state))


class LightState(RoomEntity):
    """The first of the room's light states that holds: the one value a rule reads."""

    KIND = "state"

    @property
    def native_value(self) -> str | None:
        return self.desk.light_state(self.room)


class Holder(RoomEntity):
    """Who holds the room's lamps: its state names the winning sources; its attributes the winner per lamp, what
    waits and why, the looks that are gone, each winning source with its looks, and each hold with its start and end."""

    KIND = "holder"

    @property
    def native_value(self) -> str:
        holder = self.desk.holder(self.room)
        sources = dict.fromkeys(winner["source"] for winner in holder["lamps"].values() if winner)
        return ", ".join(sources)[:255] or "none"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.desk.holder_attributes(self.room)


class Sent(RoomEntity):
    """The time of the last send to the room's lamps; per target its last send, time, answer and why."""

    KIND = "sent"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        return max((record.time for record in self.desk.room_sent.get(self.room, {}).values()), default=None)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.desk.sent_attributes(self.room)
