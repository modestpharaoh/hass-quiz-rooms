"""Switch entities for QuizRooms global access, weekly schedule, and Stage Effects."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .access_schedule import AccessScheduleError
from .const import DOMAIN, WEEKDAY_FULL_NAMES, WEEKDAY_KEYS
from .coordinator import QuizRoomsCoordinator, build_device_info
from .stage_effects import StageEffectError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up QuizRooms switch entities."""
    coordinator: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
    entities: list[SwitchEntity] = [
        QuizRoomsAccessConfigSwitch(
            coordinator,
            entry,
            config_key="enabled",
            translation_key="quizrooms_enabled",
            unique_suffix="enabled",
            entity_id="switch.quizrooms_enabled",
            icon="mdi:power",
            entity_category=None,
        ),
        QuizRoomsAccessConfigSwitch(
            coordinator,
            entry,
            config_key="schedule_enabled",
            translation_key="schedule_enabled",
            unique_suffix="schedule_enabled",
            entity_id="switch.quizrooms_schedule_enabled",
            icon="mdi:calendar-clock",
            entity_category=EntityCategory.CONFIG,
        ),
        QuizRoomsStageConfigSwitch(
            coordinator,
            entry,
            config_key="enabled",
            translation_key="stage_effects",
            unique_suffix="stage_effects",
            entity_id="switch.quizrooms_stage_effects",
            icon="mdi:theater",
            entity_category=None,
        ),
        QuizRoomsStageConfigSwitch(
            coordinator,
            entry,
            config_key="allow_tv_overview_while_staged",
            translation_key="stage_allow_tv_overview",
            unique_suffix="stage_allow_tv_overview",
            entity_id="switch.quizrooms_stage_allow_tv_overview",
            icon="mdi:television-guide",
            entity_category=EntityCategory.CONFIG,
        ),
        QuizRoomsStageConfigSwitch(
            coordinator,
            entry,
            config_key="suspend_on_tv_overview",
            translation_key="stage_suspend_on_overview",
            unique_suffix="stage_suspend_on_overview",
            entity_id="switch.quizrooms_stage_suspend_on_overview",
            icon="mdi:pause-circle-outline",
            entity_category=EntityCategory.CONFIG,
        ),
        QuizRoomsStageConfigSwitch(
            coordinator,
            entry,
            config_key="auto_return_enabled",
            translation_key="stage_auto_return",
            unique_suffix="stage_auto_return",
            entity_id="switch.quizrooms_stage_auto_return",
            icon="mdi:timer-refresh-outline",
            entity_category=EntityCategory.CONFIG,
        ),
    ]
    for day_key in WEEKDAY_KEYS:
        entities.append(QuizRoomsWeekdayScheduleSwitch(coordinator, entry, day_key))
    async_add_entities(entities)


class QuizRoomsAccessConfigSwitch(SwitchEntity):
    """Switch bound to a top-level boolean AccessScheduleConfig setting."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: QuizRoomsCoordinator,
        entry: ConfigEntry,
        *,
        config_key: str,
        translation_key: str,
        unique_suffix: str,
        entity_id: str,
        icon: str,
        entity_category: EntityCategory | None,
    ) -> None:
        self._coordinator = coordinator
        self._config_key = config_key
        self._attr_translation_key = translation_key
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_device_info = build_device_info(entry.entry_id)
        self._attr_icon = icon
        self._attr_entity_category = entity_category
        self.entity_id = entity_id
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._coordinator.add_entity_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @property
    def is_on(self) -> bool:
        return bool(getattr(self._coordinator.access_schedule.config, self._config_key, False))

    async def _set_value(self, enabled: bool) -> None:
        try:
            await self._coordinator.async_update_access_schedule({self._config_key: bool(enabled)})
        except AccessScheduleError as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set_value(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set_value(False)


class QuizRoomsWeekdayScheduleSwitch(SwitchEntity):
    """Per-weekday enable/disable toggle for the built-in QuizRooms weekly schedule."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:calendar-today"

    def __init__(
        self,
        coordinator: QuizRoomsCoordinator,
        entry: ConfigEntry,
        day_key: str,
    ) -> None:
        full_name = WEEKDAY_FULL_NAMES[day_key]
        self._coordinator = coordinator
        self._day_key = day_key
        self._attr_translation_key = f"schedule_{full_name}"
        self._attr_unique_id = f"{entry.entry_id}_schedule_{full_name}"
        self._attr_device_info = build_device_info(entry.entry_id)
        self.entity_id = f"switch.quizrooms_schedule_{full_name}"
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._coordinator.add_entity_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @property
    def is_on(self) -> bool:
        day_cfg = self._coordinator.access_schedule.config.weekly[self._day_key]
        return bool(day_cfg.enabled)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        day_cfg = self._coordinator.access_schedule.config.weekly[self._day_key]
        return {
            "day": self._day_key,
            "windows": [f"{w.start}-{w.end}" for w in day_cfg.windows],
            "window_ranges": [w.to_dict() for w in day_cfg.windows],
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        try:
            await self._coordinator.async_set_day_schedule(self._day_key, enabled=True)
        except AccessScheduleError as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        try:
            await self._coordinator.async_set_day_schedule(self._day_key, enabled=False)
        except AccessScheduleError as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()


class QuizRoomsStageConfigSwitch(SwitchEntity):
    """Switch bound to a boolean StageEffectsConfig setting (strictly LAN-only)."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: QuizRoomsCoordinator,
        entry: ConfigEntry,
        *,
        config_key: str,
        translation_key: str,
        unique_suffix: str,
        entity_id: str,
        icon: str,
        entity_category: EntityCategory | None,
    ) -> None:
        self._coordinator = coordinator
        self._config_key = config_key
        self._attr_translation_key = translation_key
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_device_info = build_device_info(entry.entry_id)
        self._attr_icon = icon
        self._attr_entity_category = entity_category
        self.entity_id = entity_id
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._coordinator.add_entity_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @property
    def available(self) -> bool:
        return self._coordinator.is_stage_events_allowed()

    @property
    def is_on(self) -> bool:
        return bool(getattr(self._coordinator.stage_director.config, self._config_key, False))

    async def _set_value(self, enabled: bool) -> None:
        if not self._coordinator.is_stage_events_allowed():
            raise HomeAssistantError(
                "Smart-Home Stage Effects are disabled while External Access is enabled."
            )
        cfg = self._coordinator.stage_director.config.to_dict()
        cfg[self._config_key] = bool(enabled)
        try:
            await self._coordinator.async_update_stage_config(cfg)
        except StageEffectError as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set_value(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set_value(False)
