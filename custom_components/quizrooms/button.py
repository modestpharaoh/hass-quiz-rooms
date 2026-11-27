"""Button entities for one-tap QuizRooms actions (restore lights, close all rooms, reload packs)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .access_schedule import AccessScheduleError
from .const import DOMAIN
from .coordinator import QuizRoomsCoordinator, build_device_info
from .stage_effects import StageEffectError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up QuizRooms button entities."""
    coordinator: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
    async_add_entities(
        [
            QuizRoomsGrantBonusTimeButton(coordinator, entry),
            QuizRoomsRestoreStageLightsButton(coordinator, entry),
            QuizRoomsCloseAllRoomsButton(coordinator, entry),
            QuizRoomsResetDailyPlaytimeButton(coordinator, entry),
            QuizRoomsReloadPacksButton(coordinator, entry),
        ]
    )


class _QuizRoomsBaseButton(ButtonEntity):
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


class QuizRoomsGrantBonusTimeButton(_QuizRoomsBaseButton):
    """One-tap parent pass granting temporary bonus open time and daily budget minutes."""

    _attr_translation_key = "grant_bonus_time"
    _attr_icon = "mdi:timer-plus-outline"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_grant_bonus_time"
        self.entity_id = "button.quizrooms_grant_bonus_time"

    async def async_press(self) -> None:
        try:
            await self._coordinator.async_grant_bonus_time()
        except AccessScheduleError as err:
            raise HomeAssistantError(err.message) from err


class QuizRoomsResetDailyPlaytimeButton(_QuizRoomsBaseButton):
    """Reset today's accrued QuizRooms playtime counter back to 0 minutes."""

    _attr_translation_key = "reset_daily_playtime"
    _attr_icon = "mdi:timer-refresh-outline"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_reset_daily_playtime"
        self.entity_id = "button.quizrooms_reset_daily_playtime"

    async def async_press(self) -> None:
        await self._coordinator.async_reset_daily_playtime()


class QuizRoomsRestoreStageLightsButton(_QuizRoomsBaseButton):
    """Restore snapshotted living-room lights immediately (LAN-only)."""

    _attr_translation_key = "restore_stage_lights"
    _attr_icon = "mdi:lightbulb-auto-outline"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_restore_stage_lights"
        self.entity_id = "button.quizrooms_restore_stage_lights"

    @property
    def available(self) -> bool:
        return self._coordinator.is_stage_events_allowed()

    async def async_press(self) -> None:
        try:
            await self._coordinator.async_run_stage_test("restore_lights")
        except StageEffectError as err:
            raise HomeAssistantError(err.message) from err


class QuizRoomsCloseAllRoomsButton(_QuizRoomsBaseButton):
    """Close all active rooms, disarm Stage Effects, reset TV to Overview, and restore lights."""

    _attr_translation_key = "close_all_rooms"
    _attr_icon = "mdi:door-closed-lock"

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_close_all_rooms"
        self.entity_id = "button.quizrooms_close_all_rooms"

    async def async_press(self) -> None:
        await self._coordinator.async_close_all_rooms(
            reason="All rooms closed via Home Assistant."
        )


class QuizRoomsReloadPacksButton(_QuizRoomsBaseButton):
    """Reload built-in and custom trivia packs from disk off the event loop."""

    _attr_translation_key = "reload_packs"
    _attr_icon = "mdi:book-refresh-outline"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: QuizRoomsCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_reload_packs"
        self.entity_id = "button.quizrooms_reload_packs"

    async def async_press(self) -> None:
        await self._coordinator.async_reload_packs()
