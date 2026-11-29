"""Binary sensor entity (binary_sensor.quizrooms_stage_active) for QuizRooms."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import QuizRoomsCoordinator, build_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up QuizRooms binary sensor entities."""
    coordinator: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
    async_add_entities(
        [
            QuizRoomsOpenBinarySensor(coordinator, entry),
            QuizRoomsStageActiveBinarySensor(coordinator, entry),
        ]
    )


class QuizRoomsOpenBinarySensor(BinarySensorEntity):
    """Effective live open/closed availability of QuizRooms (respecting switch, schedule, limit & overrides)."""

    _attr_has_entity_name = True
    _attr_translation_key = "quizrooms_open"
    _attr_icon = "mdi:door-open"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._attr_unique_id = f"{entry.entry_id}_open"
        self._attr_device_info = build_device_info(entry.entry_id)
        self.entity_id = "binary_sensor.quizrooms_open"
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._coordinator.add_entity_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @property
    def is_on(self) -> bool:
        return bool(self._coordinator.get_availability().open)

    @property
    def icon(self) -> str:
        return "mdi:door-open" if self.is_on else "mdi:door-closed-lock"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snap = self._coordinator.get_availability()
        data = snap.to_dict()
        return {
            "state_detail": data["state_detail"],
            "reason": data["reason"],
            "lockdown_scope": data["lockdown_scope"],
            "closing_policy": data["closing_policy"],
            "next_open_at": data["next_open_at"],
            "next_close_at": data["next_close_at"],
            "override_mode": data["override_mode"],
            "override_until": data["override_until"],
            "daily_minutes_used": data["daily_minutes_used"],
            "daily_limit_minutes": data["daily_limit_minutes"],
            "daily_minutes_remaining": data["daily_minutes_remaining"],
            "today_windows": data["today_windows"],
            "custom_closed_message": data["custom_closed_message"],
        }


class QuizRoomsStageActiveBinarySensor(BinarySensorEntity):
    """True when an HA Admin has armed a live room for Stage Effects and it is actively driving effects."""

    _attr_has_entity_name = True
    _attr_translation_key = "stage_active"
    _attr_icon = "mdi:spotlight-beam"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._attr_unique_id = f"{entry.entry_id}_stage_active"
        self._attr_device_info = build_device_info(entry.entry_id)
        self.entity_id = "binary_sensor.quizrooms_stage_active"
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._coordinator.add_entity_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    def _is_suspended_in_overview(self) -> bool:
        code = self._coordinator.stage_room_code
        if not code:
            return False
        cfg = self._coordinator.stage_director.config
        return bool(cfg.suspend_on_tv_overview and not self._coordinator.is_room_tv_followed(code))

    @property
    def is_on(self) -> bool:
        if not self._coordinator.is_stage_events_allowed():
            return False
        cfg = self._coordinator.stage_director.config
        if not cfg.enabled or not self._coordinator.stage_room_code:
            return False
        if self._coordinator.engine.get_room(self._coordinator.stage_room_code) is None:
            return False
        return not self._is_suspended_in_overview()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        code = self._coordinator.stage_room_code
        room = self._coordinator.engine.get_room(code) if code else None
        return {
            "stage_room_code": code,
            "stage_room_name": room.settings.room_name if room is not None else None,
            "phase": room.phase if room is not None else None,
            "suspended": self._is_suspended_in_overview(),
            "external_locked": not self._coordinator.is_stage_events_allowed(),
        }
