"""Read-only binary sensor entities for QuizRooms availability, schedule, and Stage Effects."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, VISIBILITY_PUBLIC
from .coordinator import QuizRoomsCoordinator, build_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up QuizRooms read-only binary sensor entities."""
    coordinator: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
    async_add_entities(
        [
            QuizRoomsOpenBinarySensor(coordinator, entry),
            QuizRoomsMasterEnabledBinarySensor(coordinator, entry),
            QuizRoomsScheduleEnabledBinarySensor(coordinator, entry),
            QuizRoomsStageActiveBinarySensor(coordinator, entry),
            QuizRoomsStageEffectsEnabledBinarySensor(coordinator, entry),
        ]
    )


class _QuizRoomsBaseBinarySensor(BinarySensorEntity):
    _attr_has_entity_name = True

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


class QuizRoomsOpenBinarySensor(_QuizRoomsBaseBinarySensor):
    """Effective live open/closed availability of QuizRooms (respecting switch, schedule, limit & overrides)."""

    _attr_translation_key = "quizrooms_open"
    _attr_icon = "mdi:door-open"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_open"
        self.entity_id = "binary_sensor.quizrooms_open"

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


class QuizRoomsMasterEnabledBinarySensor(_QuizRoomsBaseBinarySensor):
    """Read-only mirror of the global master QuizRooms enabled switch (admin-controlled)."""

    _attr_translation_key = "master_enabled"
    _attr_icon = "mdi:power"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_master_enabled"
        self.entity_id = "binary_sensor.quizrooms_master_enabled"

    @property
    def is_on(self) -> bool:
        return bool(self._coordinator.access_schedule.config.enabled)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snap = self._coordinator.get_availability()
        return {
            "override_mode": snap.override_mode,
            "override_until": snap.override_until.isoformat() if snap.override_until else None,
        }


class QuizRoomsScheduleEnabledBinarySensor(_QuizRoomsBaseBinarySensor):
    """Read-only status & timetable attributes for QuizRooms automatic scheduling (admin-controlled)."""

    _attr_translation_key = "schedule_enabled"
    _attr_icon = "mdi:calendar-clock"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_schedule_enabled_state"
        self.entity_id = "binary_sensor.quizrooms_schedule_enabled"

    @property
    def is_on(self) -> bool:
        return bool(self._coordinator.access_schedule.config.schedule_enabled)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        cfg = self._coordinator.access_schedule.config
        return {
            "schedule_source": cfg.schedule_source,
            "ha_schedule_entity": cfg.ha_schedule_entity,
            "closing_policy": cfg.closing_policy,
            "lockdown_scope": cfg.lockdown_scope,
            "daily_limit_minutes": cfg.daily_limit_minutes,
            "closing_warning_minutes": cfg.closing_warning_minutes,
            "grace_max_minutes": cfg.grace_max_minutes,
            "bonus_step_minutes": cfg.bonus_step_minutes,
            "weekly": {
                day_key: {
                    "enabled": bool(day_cfg.enabled),
                    "windows": [f"{w.start}-{w.end}" for w in day_cfg.windows],
                }
                for day_key, day_cfg in cfg.weekly.items()
            },
        }


class QuizRoomsStageActiveBinarySensor(_QuizRoomsBaseBinarySensor):
    """True when an HA Admin has armed a live room for Stage Effects and it is actively driving effects."""

    _attr_translation_key = "stage_active"
    _attr_icon = "mdi:spotlight-beam"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_stage_active"
        self.entity_id = "binary_sensor.quizrooms_stage_active"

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
        is_private = bool(room is not None and room.settings.visibility != VISIBILITY_PUBLIC)
        return {
            "stage_room_code": None if is_private else code,
            "stage_room_is_private": is_private,
            "stage_room_name": (
                None if (room is None or is_private) else room.settings.room_name
            ),
            "phase": room.phase if room is not None else None,
            "suspended": self._is_suspended_in_overview(),
            "external_locked": not self._coordinator.is_stage_events_allowed(),
        }


class QuizRoomsStageEffectsEnabledBinarySensor(_QuizRoomsBaseBinarySensor):
    """Read-only status & presets for built-in Smart-Home Stage Effects (LAN-only, admin-controlled)."""

    _attr_translation_key = "stage_effects_enabled"
    _attr_icon = "mdi:theater"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_stage_effects_enabled"
        self.entity_id = "binary_sensor.quizrooms_stage_effects_enabled"

    @property
    def is_on(self) -> bool:
        return bool(
            self._coordinator.is_stage_events_allowed()
            and self._coordinator.stage_director.config.enabled
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        cfg = self._coordinator.stage_director.config
        return {
            "light_preset": cfg.light_preset,
            "speaker_preset": cfg.speaker_preset,
            "allow_tv_overview_while_staged": bool(cfg.allow_tv_overview_while_staged),
            "suspend_on_tv_overview": bool(cfg.suspend_on_tv_overview),
            "auto_return_enabled": bool(cfg.auto_return_enabled),
            "auto_return_seconds": int(cfg.auto_return_seconds),
            "external_locked": not self._coordinator.is_stage_events_allowed(),
        }
