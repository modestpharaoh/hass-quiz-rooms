"""Home Assistant integration entrypoint for QuizRooms."""

from __future__ import annotations

from collections.abc import Mapping
import logging
import secrets
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, panel_custom
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_admin_service
import homeassistant.core as ha_core

from .access_schedule import AccessDeniedError, AccessScheduleError
from .const import (
    ALLOWED_CLOSING_POLICIES,
    ALLOWED_LIGHT_PRESETS,
    ALLOWED_LOCKDOWN_SCOPES,
    ALLOWED_ROOM_CONTROL_ACTIONS,
    ALLOWED_ROOM_DIFFICULTIES,
    ALLOWED_SCHEDULE_SOURCES,
    ALLOWED_SPEAKER_LANGUAGES,
    ALLOWED_SPEAKER_PRESETS,
    ALLOWED_STAGE_CUES,
    ALLOWED_THEMES,
    ALLOWED_TIMERS,
    ALLOWED_TV_MODES,
    ALLOWED_VISIBILITIES,
    AUDIENCE_KIDS,
    CONF_MAX_ROOMS,
    DOMAIN,
    MAX_MAX_ROOMS,
    MIN_MAX_ROOMS,
    PLATFORMS,
    RETIRED_ENTITY_DOMAINS,
    SERVICE_CONFIGURE_ACCESS,
    SERVICE_CONFIGURE_SERVER,
    SERVICE_CONFIGURE_STAGE,
    SERVICE_CONTROL_ROOM,
    SERVICE_CREATE_ROOM,
    SERVICE_GET_ACTIVE_ROOMS,
    SERVICE_GET_PACKS,
    SERVICE_OPEN_TV_DASHBOARD,
    SERVICE_SET_ACCESS_OVERRIDE,
    SERVICE_SET_DAY_SCHEDULE,
    SERVICE_SET_TV_DISPLAY,
    SERVICE_TRIGGER_STAGE_CUE,
    TV_MODE_FOLLOW,
    TV_MODE_OVERVIEW,
    URL_ADMIN_PANEL_JS,
    URL_PLAY,
    URL_SIDEBAR_ICON_JS,
    URL_TV,
    VERSION,
    WEEKDAY_KEYS,
)
from .coordinator import QuizRoomsCoordinator
from .engine import EngineError
from .stage_effects import StageEffectError
from .tv_launcher import TVLaunchError, async_open_tv_dashboard_on_player
from .views import register_views

_LOGGER = logging.getLogger(__name__)
_SUPPORTS_RESPONSE = getattr(ha_core, "SupportsResponse", None)
_VOL_INVALID = getattr(vol, "Invalid", ValueError)


def _coerce_non_bool_int(val: Any) -> int:
    """Coerce int, whole float (HA NumberSelector), or numeric str (HA SelectSelector), rejecting bool."""
    if isinstance(val, bool):
        raise _VOL_INVALID("Boolean value is not a valid integer.")
    if isinstance(val, float):
        if not val.is_integer():
            raise _VOL_INVALID("Expected whole integer value.")
        return int(val)
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        try:
            return int(val.strip())
        except ValueError as err:
            raise _VOL_INVALID("Expected integer value.") from err
    raise _VOL_INVALID("Expected integer value.")


def _coerce_bool(val: Any) -> bool:
    """Strictly coerce boolean service inputs so string 'false' never evaluates to True."""
    if isinstance(val, bool):
        return val
    if isinstance(val, int) and val in (0, 1):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "on", "yes", "1"):
            return True
        if low in ("false", "off", "no", "0"):
            return False
    raise _VOL_INVALID("Expected boolean value.")


def _vol_all(*validators: Any) -> Any:
    all_fn = getattr(vol, "All", None)
    return all_fn(*validators) if callable(all_fn) else validators


SCHEMA_CONFIGURE_ACCESS = vol.Schema(
    {
        vol.Optional("enabled"): _coerce_bool,
        vol.Optional("schedule_enabled"): _coerce_bool,
        vol.Optional("schedule_source"): vol.In(ALLOWED_SCHEDULE_SOURCES),
        vol.Optional("ha_schedule_entity"): str,
        vol.Optional("daily_limit_minutes"): _coerce_non_bool_int,
        vol.Optional("closing_policy"): vol.In(ALLOWED_CLOSING_POLICIES),
        vol.Optional("lockdown_scope"): vol.In(ALLOWED_LOCKDOWN_SCOPES),
        vol.Optional("closing_warning_minutes"): _coerce_non_bool_int,
        vol.Optional("grace_max_minutes"): _coerce_non_bool_int,
        vol.Optional("bonus_step_minutes"): _coerce_non_bool_int,
        vol.Optional("custom_closed_message"): str,
        vol.Optional("reset_daily_playtime"): _coerce_bool,
    }
)
SCHEMA_SET_DAY_SCHEDULE = vol.Schema(
    {
        vol.Required("day"): vol.In((*WEEKDAY_KEYS, "weekdays", "weekend", "all")),
        vol.Optional("enabled"): _coerce_bool,
        vol.Optional("windows"): list,
    }
)
SCHEMA_SET_ACCESS_OVERRIDE = vol.Schema(
    {
        vol.Required("mode"): vol.In(("open_for", "close_for", "clear")),
        vol.Optional("duration_minutes"): _coerce_non_bool_int,
        vol.Optional("custom_message"): str,
    }
)
SCHEMA_CONFIGURE_STAGE = vol.Schema(
    {
        vol.Optional("enabled"): _coerce_bool,
        vol.Optional("stage_room_code"): str,
        vol.Optional("light_preset"): vol.In(ALLOWED_LIGHT_PRESETS),
        vol.Optional("speaker_preset"): vol.In(ALLOWED_SPEAKER_PRESETS),
        vol.Optional("allow_tv_overview_while_staged"): _coerce_bool,
        vol.Optional("suspend_on_tv_overview"): _coerce_bool,
        vol.Optional("auto_return_enabled"): _coerce_bool,
        vol.Optional("auto_return_seconds"): _coerce_non_bool_int,
    }
)
SCHEMA_TRIGGER_STAGE_CUE = vol.Schema(
    {
        vol.Required("effect"): vol.In(ALLOWED_STAGE_CUES),
        vol.Optional("language"): vol.In(ALLOWED_SPEAKER_LANGUAGES),
    }
)
SCHEMA_CONTROL_ROOM = vol.Schema(
    {
        vol.Required("action"): vol.In(ALLOWED_ROOM_CONTROL_ACTIONS),
        vol.Optional("room_code"): str,
        vol.Optional("reason"): str,
    }
)
SCHEMA_SET_TV_DISPLAY = vol.Schema(
    {
        vol.Optional("mode"): vol.In(ALLOWED_TV_MODES),
        vol.Optional("room_code"): str,
        vol.Optional("theme"): vol.In(ALLOWED_THEMES),
    }
)
SCHEMA_CONFIGURE_SERVER = vol.Schema(
    {
        vol.Optional("max_rooms"): _coerce_non_bool_int,
        vol.Optional("reload_packs"): _coerce_bool,
    }
)
SCHEMA_OPEN_TV_DASHBOARD = vol.Schema(
    {
        vol.Required("entity_id"): str,
        vol.Optional("url"): str,
    }
)
SCHEMA_GET_ACTIVE_ROOMS = vol.Schema(
    {
        vol.Optional("status"): vol.In(("all", "lobby", "in_progress", "finished")),
        vol.Optional("visibility"): vol.In(("all", "public", "private")),
        vol.Optional("kids_mode"): _coerce_bool,
    }
)
SCHEMA_GET_PACKS = vol.Schema(
    {
        vol.Optional("language"): str,
        vol.Optional("audience"): vol.In(("all", "standard", "kids")),
        vol.Optional("open_ended"): _coerce_bool,
    }
)
SCHEMA_CREATE_ROOM = vol.Schema(
    {
        vol.Required("pack_ids"): vol.Any([str], str),
        vol.Optional("room_name"): str,
        vol.Optional("host_nickname", default="Home Assistant"): str,
        vol.Optional("round_count"): _coerce_non_bool_int,
        vol.Optional("timer_seconds"): _vol_all(_coerce_non_bool_int, vol.In(ALLOWED_TIMERS)),
        vol.Optional("difficulty"): vol.In(ALLOWED_ROOM_DIFFICULTIES),
        vol.Optional("visibility"): vol.In(ALLOWED_VISIBILITIES),
        vol.Optional("kids_mode"): _coerce_bool,
        vol.Optional("kids_try_again"): _coerce_bool,
        vol.Optional("kids_auto_advance"): _coerce_bool,
        vol.Optional("bonus_round"): _coerce_bool,
        vol.Optional("arm_stage", default=False): _coerce_bool,
        vol.Optional("follow_on_tv", default=False): _coerce_bool,
        vol.Optional("tv_entity_id"): str,
        vol.Optional("bypass_schedule", default=False): _coerce_bool,
    }
)

ALL_REGISTERED_SERVICES: tuple[str, ...] = (
    SERVICE_CONFIGURE_ACCESS,
    SERVICE_SET_DAY_SCHEDULE,
    SERVICE_SET_ACCESS_OVERRIDE,
    SERVICE_CONFIGURE_STAGE,
    SERVICE_TRIGGER_STAGE_CUE,
    SERVICE_CONTROL_ROOM,
    SERVICE_SET_TV_DISPLAY,
    SERVICE_CONFIGURE_SERVER,
    SERVICE_OPEN_TV_DASHBOARD,
    SERVICE_CREATE_ROOM,
    SERVICE_GET_ACTIVE_ROOMS,
    SERVICE_GET_PACKS,
)


async def _async_cleanup_retired_entities(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: QuizRoomsCoordinator
) -> None:
    """Remove retired writable v1.x entities from the Entity Registry on upgrade to v2.0+."""
    # Migrate any previously saved number.quizrooms_max_rooms value once (from live state on hot
    # reload or RestoreStateData across HA restart) if CONF_MAX_ROOMS is not yet in entry.options.
    if CONF_MAX_ROOMS not in (getattr(entry, "options", None) or {}):
        states = getattr(hass, "states", None)
        old_max_state = states.get("number.quizrooms_max_rooms") if states is not None else None
        raw_val = getattr(old_max_state, "state", None) if old_max_state is not None else None
        if raw_val in (None, "", "unknown", "unavailable"):
            try:
                from homeassistant.helpers import restore_state as rs

                rs_get = getattr(getattr(rs, "RestoreStateData", None), "async_get_instance", None)
                if callable(rs_get):
                    rs_data = await rs_get(hass)
                    last_states = getattr(rs_data, "last_states", None)
                    if isinstance(last_states, Mapping):
                        stored = last_states.get("number.quizrooms_max_rooms")
                        st_obj = getattr(stored, "state", stored)
                        raw_val = getattr(st_obj, "state", None)
            except Exception:  # pragma: no cover - defensive across HA versions
                raw_val = None
        if raw_val not in (None, "", "unknown", "unavailable") and not isinstance(raw_val, bool):
            try:
                migrated = max(MIN_MAX_ROOMS, min(MAX_MAX_ROOMS, int(round(float(str(raw_val))))))
                await coordinator.async_set_max_rooms(migrated)
            except (TypeError, ValueError):
                pass

    get_reg = getattr(er, "async_get", None)
    if not callable(get_reg):
        return
    try:
        ent_reg = get_reg(hass)
    except Exception:  # pragma: no cover - defensive across HA versions
        return
    remove_fn = getattr(ent_reg, "async_remove", None)
    if not callable(remove_fn):
        return

    entry_id = getattr(entry, "entry_id", None)
    to_remove: list[str] = []
    entries_for_entry = getattr(er, "async_entries_for_config_entry", None)
    if callable(entries_for_entry) and entry_id is not None:
        try:
            reg_entries = list(entries_for_entry(ent_reg, entry_id))
        except Exception:
            reg_entries = []
        for reg_entry in reg_entries:
            entity_id = str(getattr(reg_entry, "entity_id", "") or "")
            if not entity_id:
                continue
            domain = str(getattr(reg_entry, "domain", "") or entity_id.split(".", 1)[0]).lower()
            if domain in RETIRED_ENTITY_DOMAINS:
                to_remove.append(entity_id)
    else:
        entities = getattr(ent_reg, "entities", None)
        if isinstance(entities, Mapping):
            for entity_id, reg_entry in list(entities.items()):
                if getattr(reg_entry, "config_entry_id", None) != entry_id:
                    continue
                domain = str(getattr(reg_entry, "domain", "") or str(entity_id).split(".", 1)[0]).lower()
                if domain in RETIRED_ENTITY_DOMAINS:
                    to_remove.append(str(entity_id))

    for entity_id in to_remove:
        try:
            remove_fn(entity_id)
        except Exception:  # pragma: no cover - defensive
            _LOGGER.debug("Could not remove retired QuizRooms entity %s", entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up QuizRooms from a config entry."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    prev_coordinator: QuizRoomsCoordinator | None = domain_data.get("coordinator")
    if prev_coordinator is not None:
        await prev_coordinator.async_shutdown()

    coordinator = QuizRoomsCoordinator.from_hass(hass, options=dict(entry.options), entry=entry)
    await coordinator.async_initialize()
    domain_data["coordinator"] = coordinator
    domain_data["entry_id"] = entry.entry_id

    await _async_cleanup_retired_entities(hass, entry, coordinator)

    # Register HTTP views & WebSocket endpoint once (views dynamically resolve live coordinator
    # and enforce NetworkGuard / HA auth directly after Home Assistant's own auth middleware).
    if not domain_data.get("views_registered"):
        register_views(hass, coordinator)
        domain_data["views_registered"] = True

    # Register custom HA sidebar icon module (quizrooms:logo) once with capability token
    if not domain_data.get("sidebar_icon_registered"):
        add_extra_js = getattr(frontend, "add_extra_js_url", None)
        if callable(add_extra_js):
            add_extra_js(
                hass,
                f"{URL_SIDEBAR_ICON_JS}?v={VERSION}&k={coordinator.panel_asset_token}",
            )
        domain_data["sidebar_icon_registered"] = True

    # Register HA Admin Sidebar Panel (clean up any stale registration on reload)
    if DOMAIN in (hass.data.get("frontend_panels") or {}):
        try:
            frontend.async_remove_panel(hass, DOMAIN)
        except Exception:  # pragma: no cover - defensive across HA versions
            pass

    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="quizrooms-admin-panel",
        frontend_url_path=DOMAIN,
        sidebar_title="QuizRooms",
        sidebar_icon="quizrooms:logo",
        module_url=f"{URL_ADMIN_PANEL_JS}?v={VERSION}&k={coordinator.panel_asset_token}",
        require_admin=True,
        config={"domain": DOMAIN},
    )

    # Register streamlined HA Actions (Services):
    # - All 10 mutating / device-acting services require HA Admin via async_register_admin_service.
    # - Only the 2 read-only query services (get_active_rooms, get_packs) allow non-admin users.
    def _register_admin_service(
        service_name: str, handler: Any, schema: vol.Schema, supports_response: Any = None
    ) -> None:
        if supports_response is not None:
            try:
                async_register_admin_service(
                    hass,
                    DOMAIN,
                    service_name,
                    handler,
                    schema=schema,
                    supports_response=supports_response,
                )
                return
            except TypeError:
                pass
        async_register_admin_service(hass, DOMAIN, service_name, handler, schema=schema)

    def _register_public_service(
        service_name: str, handler: Any, schema: vol.Schema, supports_response: Any = None
    ) -> None:
        if supports_response is not None:
            try:
                hass.services.async_register(
                    DOMAIN,
                    service_name,
                    handler,
                    schema=schema,
                    supports_response=supports_response,
                )
                return
            except TypeError:
                pass
        hass.services.async_register(DOMAIN, service_name, handler, schema=schema)

    async def handle_configure_access(call: ServiceCall) -> None:
        try:
            int_fields = (
                "daily_limit_minutes",
                "closing_warning_minutes",
                "grace_max_minutes",
                "bonus_step_minutes",
            )
            bool_fields = ("enabled", "schedule_enabled")
            config_keys = (
                *bool_fields,
                "schedule_source",
                "ha_schedule_entity",
                "closing_policy",
                "lockdown_scope",
                "custom_closed_message",
                *int_fields,
            )
            updates: dict[str, Any] = {}
            for key in config_keys:
                if key in call.data and call.data[key] is not None:
                    val = call.data[key]
                    if key in int_fields:
                        val = _coerce_non_bool_int(val)
                    elif key in bool_fields:
                        val = _coerce_bool(val)
                    updates[key] = val

            raw_reset = call.data.get("reset_daily_playtime")
            reset_playtime = _coerce_bool(raw_reset) if raw_reset is not None else False
            if not updates and not reset_playtime:
                raise HomeAssistantError("Provide at least one access setting or reset_daily_playtime: true.")
            if updates:
                await coordinator.async_update_access_schedule(updates)
            if reset_playtime:
                await coordinator.async_reset_daily_playtime()
        except (AccessScheduleError, ValueError) as err:
            msg = getattr(err, "message", None) or str(err)
            raise HomeAssistantError(msg) from err

    async def handle_set_day_schedule(call: ServiceCall) -> None:
        try:
            raw_enabled = call.data.get("enabled")
            enabled_val = _coerce_bool(raw_enabled) if raw_enabled is not None else None
            await coordinator.async_set_day_schedule(
                str(call.data["day"]),
                enabled=enabled_val,
                windows=call.data.get("windows"),
            )
        except (AccessScheduleError, ValueError) as err:
            msg = getattr(err, "message", None) or str(err)
            raise HomeAssistantError(msg) from err

    async def handle_set_access_override(call: ServiceCall) -> None:
        mode = str(call.data["mode"]).strip().lower()
        raw_dur = call.data.get("duration_minutes")
        try:
            dur = _coerce_non_bool_int(raw_dur) if raw_dur is not None else None
            if mode == "open_for" and dur is None:
                dur = coordinator.access_schedule.config.bonus_step_minutes
            await coordinator.async_set_access_override(
                mode=mode,
                duration_minutes=dur,
                custom_message=call.data.get("custom_message"),
                add_bonus_budget=(mode == "open_for"),
            )
        except (AccessScheduleError, ValueError) as err:
            msg = getattr(err, "message", None) or str(err)
            raise HomeAssistantError(msg) from err

    async def handle_configure_stage(call: ServiceCall) -> None:
        if not coordinator.is_stage_events_allowed():
            raise HomeAssistantError(
                "Smart-Home Stage Effects & HA Events are disabled while External Access is enabled."
            )
        try:
            bool_fields = (
                "enabled",
                "allow_tv_overview_while_staged",
                "suspend_on_tv_overview",
                "auto_return_enabled",
            )
            cfg_fields = (
                *bool_fields,
                "light_preset",
                "speaker_preset",
                "auto_return_seconds",
            )
            has_cfg_update = any(k in call.data and call.data[k] is not None for k in cfg_fields)
            has_room_update = "stage_room_code" in call.data and call.data["stage_room_code"] is not None
            if not has_cfg_update and not has_room_update:
                raise HomeAssistantError("Provide at least one Stage Effects setting or stage_room_code.")

            cfg = coordinator.stage_director.config.to_dict()
            if has_cfg_update:
                for key in cfg_fields:
                    if key in call.data and call.data[key] is not None:
                        val = call.data[key]
                        if key in bool_fields:
                            val = _coerce_bool(val)
                        elif key == "auto_return_seconds":
                            secs = _coerce_non_bool_int(val)
                            if secs < 5 or secs > 300:
                                raise HomeAssistantError("auto_return_seconds must be between 5 and 300.")
                            val = secs
                        elif key == "light_preset":
                            val = str(val).strip().lower()
                            if val not in ALLOWED_LIGHT_PRESETS:
                                raise HomeAssistantError(f"light_preset must be one of {ALLOWED_LIGHT_PRESETS}.")
                        elif key == "speaker_preset":
                            val = str(val).strip().lower()
                            if val not in ALLOWED_SPEAKER_PRESETS:
                                raise HomeAssistantError(f"speaker_preset must be one of {ALLOWED_SPEAKER_PRESETS}.")
                        cfg[key] = val

            target_code: str | None = None
            if has_room_update:
                raw_code = str(call.data["stage_room_code"]).strip()
                target_code = None if raw_code.lower() in ("", "none") else raw_code.upper()
                # Pre-validate before persisting cfg so invalid calls fail atomically
                if target_code is not None:
                    if not bool(cfg.get("enabled", False)):
                        raise StageEffectError(
                            "stage_effects_disabled",
                            "Enable Built-In Stage Effects before arming a room.",
                            status_code=409,
                        )
                    if coordinator.engine.get_room(target_code) is None:
                        raise StageEffectError(
                            "room_not_found",
                            f"Room '{target_code}' was not found.",
                            status_code=404,
                        )

            if has_cfg_update:
                await coordinator.async_update_stage_config(cfg)

            if has_room_update:
                await coordinator.async_set_stage_room(target_code)
        except (StageEffectError, EngineError, ValueError) as err:
            msg = getattr(err, "message", None) or str(err)
            raise HomeAssistantError(msg) from err

    async def handle_trigger_stage_cue(call: ServiceCall) -> None:
        try:
            await coordinator.async_run_stage_test(
                str(call.data["effect"]),
                language=call.data.get("language"),
            )
        except StageEffectError as err:
            raise HomeAssistantError(err.message) from err

    async def handle_control_room(call: ServiceCall) -> None:
        action = str(call.data["action"]).strip().lower()
        code = str(call.data.get("room_code") or "").strip().upper()
        try:
            if action == "close_all":
                reason = str(call.data.get("reason") or "All rooms closed via Home Assistant.")
                await coordinator.async_close_all_rooms(reason=reason)
                return
            if not code:
                raise HomeAssistantError(f"'room_code' is required for action '{action}'.")
            if action == "start":
                await coordinator.async_start_game(code, is_admin=True)
            elif action == "pause":
                await coordinator.async_pause_room(code, paused=True, is_admin=True)
            elif action == "resume":
                await coordinator.async_pause_room(code, paused=False, is_admin=True)
            elif action == "toggle_pause":
                await coordinator.async_pause_room(code, paused=None, is_admin=True)
            elif action == "next_step":
                await coordinator.async_next_step(code, is_admin=True)
            elif action == "play_again":
                await coordinator.async_play_again(code, is_admin=True)
            elif action == "close":
                reason = str(call.data.get("reason") or "Room closed via Home Assistant.")
                await coordinator.async_close_room(code, is_admin=True, reason=reason)
            else:
                raise HomeAssistantError(f"Unsupported room control action '{action}'.")
        except EngineError as err:
            raise HomeAssistantError(err.message) from err

    async def handle_set_tv_display(call: ServiceCall) -> None:
        raw_mode = call.data.get("mode")
        raw_code = call.data.get("room_code")
        raw_theme = call.data.get("theme")
        if raw_mode is None and raw_code is None and raw_theme is None:
            raise HomeAssistantError("Provide at least one of mode, room_code, or theme.")

        if raw_mode is not None:
            effective_mode = str(raw_mode)
            effective_code = raw_code
        elif raw_code is not None:
            cleaned_code = str(raw_code).strip()
            if cleaned_code.lower() in ("", "none", "overview"):
                effective_mode = TV_MODE_OVERVIEW
                effective_code = None
            else:
                effective_mode = TV_MODE_FOLLOW
                effective_code = cleaned_code
        else:
            # Theme-only update (e.g., HA Scene): keep live follow target if still valid, else overview
            cur_code = coordinator.tv_state.room_code
            if (
                coordinator.tv_state.mode == TV_MODE_FOLLOW
                and cur_code
                and coordinator.engine.get_room(cur_code) is not None
            ):
                effective_mode = TV_MODE_FOLLOW
                effective_code = cur_code
            else:
                effective_mode = TV_MODE_OVERVIEW
                effective_code = None

        try:
            await coordinator.async_set_tv_mode(
                mode=effective_mode,
                room_code=effective_code,
                theme=raw_theme,
                is_admin=True,
            )
        except EngineError as err:
            raise HomeAssistantError(err.message) from err

    async def handle_configure_server(call: ServiceCall) -> None:
        raw_max = call.data.get("max_rooms")
        raw_reload = call.data.get("reload_packs")
        try:
            reload_packs = _coerce_bool(raw_reload) if raw_reload is not None else False
            if raw_max is None and not reload_packs:
                raise HomeAssistantError("Provide max_rooms and/or reload_packs: true.")
            if raw_max is not None:
                val = _coerce_non_bool_int(raw_max)
                if val < MIN_MAX_ROOMS or val > MAX_MAX_ROOMS:
                    raise HomeAssistantError(
                        f"max_rooms must be between {MIN_MAX_ROOMS} and {MAX_MAX_ROOMS}."
                    )
                await coordinator.async_set_max_rooms(val)
            if reload_packs:
                await coordinator.async_reload_packs()
        except (EngineError, ValueError) as err:
            msg = getattr(err, "message", None) or str(err)
            raise HomeAssistantError(msg) from err

    async def handle_open_tv_dashboard(call: ServiceCall) -> None:
        target_url = call.data.get("url") or f"{coordinator.resolve_lan_base_url()}{URL_TV}"
        try:
            await async_open_tv_dashboard_on_player(
                hass,
                entity_id=call.data["entity_id"],
                tv_url=target_url,
            )
        except TVLaunchError as err:
            raise HomeAssistantError(err.message) from err

    async def handle_get_active_rooms(call: ServiceCall) -> dict[str, Any]:
        is_caller_admin = True
        ctx = getattr(call, "context", None)
        user_id = getattr(ctx, "user_id", None) if ctx is not None else None
        if user_id is not None:
            auth = getattr(hass, "auth", None)
            user = (
                await auth.async_get_user(user_id)
                if (auth is not None and hasattr(auth, "async_get_user"))
                else None
            )
            is_caller_admin = bool(user is not None and getattr(user, "is_admin", False))

        status_filter = str(call.data.get("status") or "all").strip().lower()
        vis_filter = str(call.data.get("visibility") or "all").strip().lower()
        raw_kids_filter = call.data.get("kids_mode")
        try:
            kids_filter = _coerce_bool(raw_kids_filter) if raw_kids_filter is not None else None
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        armed_code = coordinator.stage_room_code
        tv_followed_code = (
            coordinator.tv_state.room_code
            if coordinator.tv_state.mode == TV_MODE_FOLLOW
            else None
        )
        all_admin_rooms = coordinator.engine.serialize_admin_rooms()
        private_codes = {r["code"] for r in all_admin_rooms if r.get("visibility") != "public"}
        rooms_out: list[dict[str, Any]] = []
        for r in all_admin_rooms:
            if not is_caller_admin and r.get("visibility") != "public":
                continue
            if status_filter != "all" and r.get("status") != status_filter:
                continue
            if vis_filter != "all" and r.get("visibility") != vis_filter:
                continue
            if kids_filter is not None and bool(r.get("kids_mode")) != bool(kids_filter):
                continue
            entry_dict = dict(r)
            entry_dict["stage_active"] = bool(armed_code and r.get("code") == armed_code)
            entry_dict["is_tv_followed"] = bool(tv_followed_code and r.get("code") == tv_followed_code)
            rooms_out.append(entry_dict)

        tv_dict = coordinator.serialize_tv_state()
        visible_armed_code = armed_code
        if not is_caller_admin:
            if visible_armed_code in private_codes:
                visible_armed_code = None
                tv_dict["stage_room_code"] = None
            if tv_dict.get("room_code") in private_codes:
                tv_dict["room_code"] = None

        return {
            "active_count": len(rooms_out),
            "max_rooms": coordinator.engine.max_rooms,
            "room_codes": [r["code"] for r in rooms_out],
            "stage_room_code": visible_armed_code,
            "tv": tv_dict,
            "rooms": rooms_out,
        }

    async def handle_get_packs(call: ServiceCall) -> dict[str, Any]:
        lang_filter = str(call.data.get("language") or "").strip().lower()
        aud_filter = str(call.data.get("audience") or "all").strip().lower()
        raw_open_filter = call.data.get("open_ended")
        try:
            open_filter = _coerce_bool(raw_open_filter) if raw_open_filter is not None else None
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        packs_out: list[dict[str, Any]] = []
        for pack in coordinator.pack_registry.list_packs():
            if lang_filter and pack.language.lower() != lang_filter:
                continue
            if aud_filter == "kids" and pack.audience != AUDIENCE_KIDS:
                continue
            if aud_filter == "standard" and pack.audience == AUDIENCE_KIDS:
                continue
            if open_filter is not None and bool(pack.open_ended) != bool(open_filter):
                continue
            packs_out.append(
                {
                    "pack_id": pack.pack_id,
                    "title": pack.title,
                    "language": pack.language,
                    "audience": pack.audience,
                    "age_range": pack.age_range,
                    "question_count": len(pack.questions),
                    "open_ended": pack.open_ended,
                    "is_builtin": pack.is_builtin,
                }
            )
        return {
            "count": len(packs_out),
            "pack_ids": [p["pack_id"] for p in packs_out],
            "packs": packs_out,
        }

    async def handle_create_room(call: ServiceCall) -> dict[str, Any]:
        raw_packs = call.data["pack_ids"]
        pack_ids = [raw_packs] if isinstance(raw_packs, str) else list(raw_packs)
        host_sess = f"ha_svc_{secrets.token_hex(8)}"
        raw_rounds = call.data.get("round_count")
        raw_timer = call.data.get("timer_seconds")
        try:
            round_count = _coerce_non_bool_int(raw_rounds) if raw_rounds is not None else None
            timer_seconds = _coerce_non_bool_int(raw_timer) if raw_timer is not None else None
            if timer_seconds is not None and timer_seconds not in ALLOWED_TIMERS:
                raise HomeAssistantError(f"timer_seconds must be one of {ALLOWED_TIMERS}.")
            kids_mode_opt = _coerce_bool(call.data["kids_mode"]) if call.data.get("kids_mode") is not None else None
            kids_try_opt = _coerce_bool(call.data["kids_try_again"]) if call.data.get("kids_try_again") is not None else None
            kids_auto_opt = _coerce_bool(call.data["kids_auto_advance"]) if call.data.get("kids_auto_advance") is not None else None
            bonus_opt = _coerce_bool(call.data["bonus_round"]) if call.data.get("bonus_round") is not None else None
            bypass_sched = _coerce_bool(call.data["bypass_schedule"]) if call.data.get("bypass_schedule") is not None else False
            arm_stage_opt = _coerce_bool(call.data["arm_stage"]) if call.data.get("arm_stage") is not None else False
            follow_tv_opt = _coerce_bool(call.data["follow_on_tv"]) if call.data.get("follow_on_tv") is not None else False
            if arm_stage_opt:
                if not coordinator.is_stage_events_allowed():
                    raise StageEffectError(
                        "stage_effects_disabled_external_mode",
                        "Smart-Home Stage Effects & HA Events are disabled while External Access is enabled.",
                        status_code=409,
                    )
                if not coordinator.stage_director.config.enabled:
                    raise StageEffectError(
                        "stage_effects_disabled",
                        "Enable Built-In Stage Effects before arming a room.",
                        status_code=409,
                    )
            if not bypass_sched:
                coordinator.enforce_public_action(
                    "create_room",
                    kids_mode=bool(kids_mode_opt),
                    pack_ids=pack_ids,
                )
            room, _sess, _host_tok = coordinator.engine.create_room(
                host_session_token=host_sess,
                host_nickname=str(call.data.get("host_nickname") or "Home Assistant"),
                room_name=call.data.get("room_name"),
                pack_ids=pack_ids,
                round_count=round_count,
                timer_seconds=timer_seconds,
                difficulty=call.data.get("difficulty"),
                visibility=call.data.get("visibility"),
                kids_mode=kids_mode_opt,
                kids_try_again=kids_try_opt,
                kids_auto_advance=kids_auto_opt,
                bonus_round=bonus_opt,
            )
            stage_armed = False
            if arm_stage_opt:
                await coordinator.async_set_stage_room(room.code)
                stage_armed = True
            elif follow_tv_opt:
                await coordinator.async_set_tv_mode(
                    mode=TV_MODE_FOLLOW, room_code=room.code, is_admin=True
                )

            base_url = coordinator.resolve_lan_base_url()
            tv_url = f"{base_url}{URL_TV}" if base_url else URL_TV
            join_url = f"{base_url}{URL_PLAY}?code={room.code}" if base_url else f"{URL_PLAY}?code={room.code}"

            tv_entity_id = call.data.get("tv_entity_id")
            if tv_entity_id:
                await async_open_tv_dashboard_on_player(
                    hass, entity_id=str(tv_entity_id), tv_url=tv_url
                )

            await coordinator.broadcast_lobby_and_tv()
            coordinator.notify_entities()
            return {
                "room_code": room.code,
                "room_name": room.settings.room_name,
                "join_url": join_url,
                "tv_url": tv_url,
                "stage_armed": stage_armed,
            }
        except (AccessDeniedError, EngineError, StageEffectError, TVLaunchError, ValueError) as err:
            msg = getattr(err, "message", None) or str(err)
            raise HomeAssistantError(msg) from err

    sr_only = getattr(_SUPPORTS_RESPONSE, "ONLY", None)
    sr_optional = getattr(_SUPPORTS_RESPONSE, "OPTIONAL", None)

    _register_admin_service(SERVICE_CONFIGURE_ACCESS, handle_configure_access, SCHEMA_CONFIGURE_ACCESS)
    _register_admin_service(SERVICE_SET_DAY_SCHEDULE, handle_set_day_schedule, SCHEMA_SET_DAY_SCHEDULE)
    _register_admin_service(SERVICE_SET_ACCESS_OVERRIDE, handle_set_access_override, SCHEMA_SET_ACCESS_OVERRIDE)
    _register_admin_service(SERVICE_CONFIGURE_STAGE, handle_configure_stage, SCHEMA_CONFIGURE_STAGE)
    _register_admin_service(SERVICE_TRIGGER_STAGE_CUE, handle_trigger_stage_cue, SCHEMA_TRIGGER_STAGE_CUE)
    _register_admin_service(SERVICE_CONTROL_ROOM, handle_control_room, SCHEMA_CONTROL_ROOM)
    _register_admin_service(SERVICE_SET_TV_DISPLAY, handle_set_tv_display, SCHEMA_SET_TV_DISPLAY)
    _register_admin_service(SERVICE_CONFIGURE_SERVER, handle_configure_server, SCHEMA_CONFIGURE_SERVER)
    _register_admin_service(SERVICE_OPEN_TV_DASHBOARD, handle_open_tv_dashboard, SCHEMA_OPEN_TV_DASHBOARD)
    _register_admin_service(SERVICE_CREATE_ROOM, handle_create_room, SCHEMA_CREATE_ROOM, sr_optional)
    _register_public_service(SERVICE_GET_ACTIVE_ROOMS, handle_get_active_rooms, SCHEMA_GET_ACTIVE_ROOMS, sr_only)
    _register_public_service(SERVICE_GET_PACKS, handle_get_packs, SCHEMA_GET_PACKS, sr_only)

    # Dynamic OptionsFlow update listener (no restart required)
    async def _async_options_updated(hass_inst: HomeAssistant, updated_entry: ConfigEntry) -> None:
        coordinator.apply_options(dict(updated_entry.options))
        _LOGGER.info("QuizRooms network & runtime options updated dynamically.")

    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, list(PLATFORMS))
    coordinator.start_background_tasks()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a QuizRooms config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, list(PLATFORMS))
    if not unload_ok:
        return False

    domain_data: dict[str, Any] = hass.data.get(DOMAIN, {})
    coordinator: QuizRoomsCoordinator | None = domain_data.pop("coordinator", None)
    if coordinator is not None:
        await coordinator.async_shutdown()

    for service in ALL_REGISTERED_SERVICES:
        if hass.services.has_service(DOMAIN, service):
            hass.services.async_remove(DOMAIN, service)

    try:
        frontend.async_remove_panel(hass, DOMAIN)
    except Exception:  # pragma: no cover - defensive across HA versions
        pass

    return True
