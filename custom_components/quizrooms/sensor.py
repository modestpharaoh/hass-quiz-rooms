"""Read-only sensor entities for QuizRooms games, players, playtime, TV, stage, and diagnostics."""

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

from .const import AUDIENCE_KIDS, DOMAIN, THEME_AUTO, VISIBILITY_PUBLIC
from .coordinator import QuizRoomsCoordinator, build_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up QuizRooms read-only sensor entities."""
    coordinator: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
    async_add_entities(
        [
            QuizRoomsActiveGamesSensor(coordinator, entry),
            QuizRoomsActivePlayersSensor(coordinator, entry),
            QuizRoomsDailyPlaytimeSensor(coordinator, entry),
            QuizRoomsNextScheduleChangeSensor(coordinator, entry),
            QuizRoomsStageRoomSensor(coordinator, entry),
            QuizRoomsTVStatusSensor(coordinator, entry),
            QuizRoomsMaxRoomsSensor(coordinator, entry),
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
    """Reports total active rooms plus public room summaries (private room codes are redacted)."""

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
        all_rooms = self._coordinator.engine.serialize_admin_rooms()
        public_rooms = [r for r in all_rooms if r.get("visibility") == VISIBILITY_PUBLIC]
        return {
            "max_rooms": self._coordinator.engine.max_rooms,
            "public_room_count": len(public_rooms),
            "private_room_count": len(all_rooms) - len(public_rooms),
            "room_codes": [r["code"] for r in public_rooms],
            "rooms": public_rooms,
        }


class QuizRoomsActivePlayersSensor(_QuizRoomsBaseSensor):
    """Reports total connected players across all rooms (per-room map hides private room codes)."""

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
            if room.settings.visibility == VISIBILITY_PUBLIC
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


class QuizRoomsStageRoomSensor(_QuizRoomsBaseSensor):
    """Read-only status of the currently armed Stage Room (masks private room join codes)."""

    _attr_translation_key = "stage_room"
    _attr_icon = "mdi:auto-fix"
    _attr_state_class = None

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_stage_room_state"
        self.entity_id = "sensor.quizrooms_stage_room"

    @property
    def native_value(self) -> str:
        code = self._coordinator.stage_room_code
        if not code:
            return "None"
        room = self._coordinator.engine.get_room(code)
        if room is not None and room.settings.visibility != VISIBILITY_PUBLIC:
            return "Private"
        return code

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        code = self._coordinator.stage_room_code
        room = self._coordinator.engine.get_room(code) if code else None
        is_private = bool(room is not None and room.settings.visibility != VISIBILITY_PUBLIC)
        cfg = self._coordinator.stage_director.config
        suspended = bool(
            code and cfg.suspend_on_tv_overview and not self._coordinator.is_room_tv_followed(code)
        )
        return {
            "armed": bool(code),
            "is_private": is_private,
            "room_name": None if (room is None or is_private) else room.settings.room_name,
            "phase": room.phase if room is not None else None,
            "round": (room.current_index + 1) if (room is not None and room.current_index >= 0) else 0,
            "total_rounds": len(room.questions) if room is not None else 0,
            "suspended": suspended,
            "auto_return_at_ms": (
                int(self._coordinator._stage_auto_return_at * 1000)
                if self._coordinator._stage_auto_return_at is not None
                else None
            ),
        }


class QuizRoomsTVStatusSensor(_QuizRoomsBaseSensor):
    """Read-only TV Dashboard mode, theme, and followed room status (redacts private rooms)."""

    _attr_translation_key = "tv_status"
    _attr_icon = "mdi:television-play"
    _attr_state_class = None

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_tv_status"
        self.entity_id = "sensor.quizrooms_tv_status"

    @property
    def native_value(self) -> str:
        return str(self._coordinator.tv_state.mode)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        code = self._coordinator.tv_state.room_code
        room = self._coordinator.engine.get_room(code) if code else None
        room_is_private = bool(room is not None and room.settings.visibility != VISIBILITY_PUBLIC)
        stage_code = self._coordinator.stage_room_code
        stage_room = self._coordinator.engine.get_room(stage_code) if stage_code else None
        stage_is_private = bool(
            stage_room is not None and stage_room.settings.visibility != VISIBILITY_PUBLIC
        )
        return {
            "room_code": None if room_is_private else code,
            "room_is_private": room_is_private,
            "room_name": None if (room is None or room_is_private) else room.settings.room_name,
            "theme": self._coordinator.tv_state.theme or THEME_AUTO,
            "stage_room_code": None if stage_is_private else stage_code,
        }


class QuizRoomsMaxRoomsSensor(_QuizRoomsBaseSensor):
    """Read-only diagnostic sensor reporting configured maximum concurrent rooms."""

    _attr_translation_key = "max_rooms"
    _attr_icon = "mdi:door-open"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_max_rooms_state"
        self.entity_id = "sensor.quizrooms_max_rooms"

    @property
    def native_value(self) -> int:
        return int(self._coordinator.engine.max_rooms)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "active_rooms": self._coordinator.engine.active_room_count,
            "can_create_room": self._coordinator.engine.active_room_count < self._coordinator.engine.max_rooms,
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
