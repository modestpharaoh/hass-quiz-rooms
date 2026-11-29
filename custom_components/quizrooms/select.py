"""Select entities for QuizRooms Stage Room, TV Follow, TV Theme, and Stage Presets."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .access_schedule import AccessScheduleError
from .const import (
    ALLOWED_CLOSING_POLICIES,
    ALLOWED_LIGHT_PRESETS,
    ALLOWED_LOCKDOWN_SCOPES,
    ALLOWED_SCHEDULE_SOURCES,
    ALLOWED_SPEAKER_PRESETS,
    ALLOWED_THEMES,
    DOMAIN,
    THEME_AUTO,
    TV_MODE_FOLLOW,
    TV_MODE_OVERVIEW,
)
from .coordinator import QuizRoomsCoordinator, build_device_info
from .engine import EngineError
from .stage_effects import StageEffectError

OPTION_NONE = "None"
OPTION_OVERVIEW = "Overview"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up QuizRooms select entities."""
    coordinator: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
    async_add_entities(
        [
            QuizRoomsStageRoomSelect(coordinator, entry),
            QuizRoomsTVFollowedRoomSelect(coordinator, entry),
            QuizRoomsTVThemeSelect(coordinator, entry),
            QuizRoomsAccessConfigSelect(
                coordinator,
                entry,
                config_key="schedule_source",
                allowed_options=list(ALLOWED_SCHEDULE_SOURCES),
                translation_key="schedule_source",
                unique_suffix="schedule_source",
                entity_id="select.quizrooms_schedule_source",
                icon="mdi:calendar-sync-outline",
            ),
            QuizRoomsAccessConfigSelect(
                coordinator,
                entry,
                config_key="closing_policy",
                allowed_options=list(ALLOWED_CLOSING_POLICIES),
                translation_key="closing_policy",
                unique_suffix="closing_policy",
                entity_id="select.quizrooms_closing_policy",
                icon="mdi:flag-checkered",
            ),
            QuizRoomsAccessConfigSelect(
                coordinator,
                entry,
                config_key="lockdown_scope",
                allowed_options=list(ALLOWED_LOCKDOWN_SCOPES),
                translation_key="lockdown_scope",
                unique_suffix="lockdown_scope",
                entity_id="select.quizrooms_lockdown_scope",
                icon="mdi:account-child-outline",
            ),
            QuizRoomsStagePresetSelect(
                coordinator,
                entry,
                config_key="light_preset",
                allowed_options=list(ALLOWED_LIGHT_PRESETS),
                translation_key="stage_light_preset",
                unique_suffix="stage_light_preset",
                entity_id="select.quizrooms_stage_light_preset",
                icon="mdi:palette-outline",
            ),
            QuizRoomsStagePresetSelect(
                coordinator,
                entry,
                config_key="speaker_preset",
                allowed_options=list(ALLOWED_SPEAKER_PRESETS),
                translation_key="stage_speaker_preset",
                unique_suffix="stage_speaker_preset",
                entity_id="select.quizrooms_stage_speaker_preset",
                icon="mdi:bullhorn-outline",
            ),
        ]
    )


class _QuizRoomsBaseSelect(SelectEntity):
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


class QuizRoomsStageRoomSelect(_QuizRoomsBaseSelect):
    """Select which active room is armed for Smart-Home Stage Effects ('None' to disarm)."""

    _attr_translation_key = "stage_room"
    _attr_icon = "mdi:auto-fix"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_stage_room"
        self.entity_id = "select.quizrooms_stage_room"

    @property
    def available(self) -> bool:
        return (
            self._coordinator.is_stage_events_allowed()
            and self._coordinator.stage_director.config.enabled
        )

    @property
    def options(self) -> list[str]:
        codes = list(self._coordinator.engine.rooms.keys())
        armed = self._coordinator.stage_room_code
        if armed and armed not in codes:
            codes.insert(0, armed)
        return [OPTION_NONE, *codes]

    @property
    def current_option(self) -> str:
        return self._coordinator.stage_room_code or OPTION_NONE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        code = self._coordinator.stage_room_code
        room = self._coordinator.engine.get_room(code) if code else None
        cfg = self._coordinator.stage_director.config
        suspended = bool(
            code and cfg.suspend_on_tv_overview and not self._coordinator.is_room_tv_followed(code)
        )
        return {
            "room_name": room.settings.room_name if room is not None else None,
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

    async def async_select_option(self, option: str) -> None:
        clean = (option or "").strip()
        target = None if clean.lower() in ("", "none") else clean
        try:
            await self._coordinator.async_set_stage_room(target)
        except (StageEffectError, EngineError) as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()


class QuizRoomsTVFollowedRoomSelect(_QuizRoomsBaseSelect):
    """Select whether the TV Dashboard shows Overview or follows a specific active room."""

    _attr_translation_key = "tv_followed_room"
    _attr_icon = "mdi:television-play"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_tv_followed_room"
        self.entity_id = "select.quizrooms_tv_followed_room"

    @property
    def options(self) -> list[str]:
        codes = list(self._coordinator.engine.rooms.keys())
        cur = self._coordinator.tv_state.room_code
        if cur and cur not in codes:
            codes.insert(0, cur)
        return [OPTION_OVERVIEW, *codes]

    @property
    def current_option(self) -> str:
        if (
            self._coordinator.tv_state.mode == TV_MODE_FOLLOW
            and self._coordinator.tv_state.room_code
        ):
            return self._coordinator.tv_state.room_code
        return OPTION_OVERVIEW

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        code = self._coordinator.tv_state.room_code
        room = self._coordinator.engine.get_room(code) if code else None
        return {
            "mode": self._coordinator.tv_state.mode,
            "room_code": code,
            "room_name": room.settings.room_name if room is not None else None,
            "theme": self._coordinator.tv_state.theme or THEME_AUTO,
            "stage_room_code": self._coordinator.stage_room_code,
        }

    async def async_select_option(self, option: str) -> None:
        clean = (option or "").strip()
        try:
            if clean.lower() in ("", "overview"):
                await self._coordinator.async_set_tv_mode(mode=TV_MODE_OVERVIEW, is_admin=True)
            else:
                await self._coordinator.async_set_tv_mode(
                    mode=TV_MODE_FOLLOW, room_code=clean, is_admin=True
                )
        except EngineError as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()


class QuizRoomsTVThemeSelect(_QuizRoomsBaseSelect):
    """Configuration select pushing Auto / Light / Dark theme to TV Studio dashboards."""

    _attr_translation_key = "tv_theme"
    _attr_icon = "mdi:theme-light-dark"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_tv_theme"
        self._attr_options = list(ALLOWED_THEMES)
        self.entity_id = "select.quizrooms_tv_theme"

    @property
    def current_option(self) -> str:
        return self._coordinator.tv_state.theme or THEME_AUTO

    async def async_select_option(self, option: str) -> None:
        try:
            await self._coordinator.async_set_tv_mode(
                mode=self._coordinator.tv_state.mode,
                room_code=self._coordinator.tv_state.room_code,
                theme=option,
                is_admin=True,
            )
        except EngineError as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()


class QuizRoomsAccessConfigSelect(_QuizRoomsBaseSelect):
    """Configuration select bound to an AccessScheduleConfig enum setting."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: QuizRoomsCoordinator,
        entry: ConfigEntry,
        *,
        config_key: str,
        allowed_options: list[str],
        translation_key: str,
        unique_suffix: str,
        entity_id: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator, entry)
        self._config_key = config_key
        self._attr_options = list(allowed_options)
        self._attr_translation_key = translation_key
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_icon = icon
        self.entity_id = entity_id

    @property
    def current_option(self) -> str:
        return str(
            getattr(self._coordinator.access_schedule.config, self._config_key, self._attr_options[0])
        )

    async def async_select_option(self, option: str) -> None:
        if option not in self._attr_options:
            raise HomeAssistantError(f"Invalid option '{option}'.")
        try:
            await self._coordinator.async_update_access_schedule({self._config_key: option})
        except AccessScheduleError as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()


class QuizRoomsStagePresetSelect(_QuizRoomsBaseSelect):
    """Configuration select for Stage Effects light or speaker preset (strictly LAN-only)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: QuizRoomsCoordinator,
        entry: ConfigEntry,
        *,
        config_key: str,
        allowed_options: list[str],
        translation_key: str,
        unique_suffix: str,
        entity_id: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator, entry)
        self._config_key = config_key
        self._attr_options = list(allowed_options)
        self._attr_translation_key = translation_key
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_icon = icon
        self.entity_id = entity_id

    @property
    def available(self) -> bool:
        return self._coordinator.is_stage_events_allowed()

    @property
    def current_option(self) -> str:
        return str(getattr(self._coordinator.stage_director.config, self._config_key, self._attr_options[0]))

    async def async_select_option(self, option: str) -> None:
        if not self._coordinator.is_stage_events_allowed():
            raise HomeAssistantError(
                "Smart-Home Stage Effects are disabled while External Access is enabled."
            )
        if option not in self._attr_options:
            raise HomeAssistantError(f"Invalid preset '{option}'.")
        cfg = self._coordinator.stage_director.config.to_dict()
        cfg[self._config_key] = option
        try:
            await self._coordinator.async_update_stage_config(cfg)
        except StageEffectError as err:
            raise HomeAssistantError(err.message) from err
        self.async_write_ha_state()
