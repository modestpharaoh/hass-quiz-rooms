"""Sensor entities for active QuizRooms games, players, daily playtime, schedule, and packs."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import AUDIENCE_KIDS, DOMAIN
from .coordinator import QuizRoomsCoordinator, build_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up QuizRooms sensor entities."""
    coordinator: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
    async_add_entities(
        [
            QuizRoomsActiveGamesSensor(coordinator, entry),
            QuizRoomsActivePlayersSensor(coordinator, entry),
            QuizRoomsDailyPlaytimeSensor(coordinator, entry),
            QuizRoomsNextScheduleChangeSensor(coordinator, entry),
            QuizRoomsInstalledPacksSensor(coordinator, entry),
        ]
    )


class _QuizRoomsBaseSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._attr_device_info = build_device_info(entry.entry_id)
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._coordinator.add_entity_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None


class QuizRoomsActiveGamesSensor(_QuizRoomsBaseSensor):
    """Reports count of active rooms plus room codes and statuses in attributes."""

    _attr_translation_key = "active_games"
    _attr_icon = "mdi:gamepad-variant"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_active_games"
        self.entity_id = "sensor.quizrooms_active_games"

    @property
    def native_value(self) -> int:
        return self._coordinator.engine.active_room_count

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rooms = self._coordinator.engine.serialize_admin_rooms()
        return {
            "max_rooms": self._coordinator.engine.max_rooms,
            "room_codes": [r["code"] for r in rooms],
            "rooms": rooms,
        }


class QuizRoomsActivePlayersSensor(_QuizRoomsBaseSensor):
    """Reports total connected players across all active QuizRooms rooms."""

    _attr_translation_key = "active_players"
    _attr_icon = "mdi:account-group"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_active_players"
        self.entity_id = "sensor.quizrooms_active_players"

    @property
    def native_value(self) -> int:
        return self._coordinator.engine.active_player_count

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        by_room = {
            code: sum(1 for p in room.players.values() if p.connected)
            for code, room in self._coordinator.engine.rooms.items()
        }
        return {"by_room": by_room}


class QuizRoomsDailyPlaytimeSensor(_QuizRoomsBaseSensor):
    """Reports active QuizRooms gameplay minutes used today."""

    _attr_translation_key = "daily_playtime"
    _attr_icon = "mdi:timer-sand"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "min"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_daily_playtime"
        self.entity_id = "sensor.quizrooms_daily_playtime"

    @property
    def native_value(self) -> int:
        return int(self._coordinator.get_availability().daily_minutes_used)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snap = self._coordinator.get_availability()
        return {
            "date": self._coordinator.access_schedule.runtime.date,
            "limit_minutes": snap.daily_limit_minutes,
            "bonus_minutes_today": snap.bonus_minutes_today,
            "remaining_minutes": snap.daily_minutes_remaining,
            "games_played_today": snap.games_played_today,
        }


class QuizRoomsNextScheduleChangeSensor(_QuizRoomsBaseSensor):
    """Timestamp of the next scheduled open or close transition."""

    _attr_translation_key = "next_schedule_change"
    _attr_icon = "mdi:clock-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_state_class = None

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_next_schedule_change"
        self.entity_id = "sensor.quizrooms_next_schedule_change"

    @property
    def native_value(self) -> datetime | None:
        next_dt, _action = self._coordinator.get_availability().next_schedule_change
        return next_dt

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snap = self._coordinator.get_availability()
        _next_dt, action = snap.next_schedule_change
        return {
            "next_action": action,
            "reason": snap.reason,
            "state_detail": snap.state_detail,
        }


class QuizRoomsInstalledPacksSensor(_QuizRoomsBaseSensor):
    """Diagnostic sensor reporting installed trivia packs and total questions."""

    _attr_translation_key = "installed_packs"
    _attr_icon = "mdi:bookshelf"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_installed_packs"
        self.entity_id = "sensor.quizrooms_installed_packs"

    @property
    def native_value(self) -> int:
        return len(self._coordinator.pack_registry.list_packs())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        packs = self._coordinator.pack_registry.list_packs()
        builtin_count = sum(1 for p in packs if p.is_builtin)
        early_learner_count = sum(1 for p in packs if p.audience == AUDIENCE_KIDS)
        total_questions = sum(len(p.questions) for p in packs)
        return {
            "builtin_count": builtin_count,
            "custom_count": len(packs) - builtin_count,
            "early_learner_count": early_learner_count,
            "total_questions": total_questions,
        }
