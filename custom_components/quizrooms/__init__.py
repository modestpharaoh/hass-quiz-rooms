"""Home Assistant integration entrypoint for QuizRooms."""

from __future__ import annotations

import logging
import secrets
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, panel_custom
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.service import async_register_admin_service
import homeassistant.core as ha_core

from .access_schedule import AccessDeniedError, AccessScheduleError
from .const import (
    ALLOWED_ROOM_CONTROL_ACTIONS,
    ALLOWED_ROOM_DIFFICULTIES,
    ALLOWED_SPEAKER_LANGUAGES,
    ALLOWED_STAGE_CUES,
    ALLOWED_TIMERS,
    ALLOWED_VISIBILITIES,
    AUDIENCE_KIDS,
    DOMAIN,
    PLATFORMS,
    SERVICE_CONTROL_ROOM,
    SERVICE_CREATE_ROOM,
    SERVICE_GET_ACTIVE_ROOMS,
    SERVICE_GET_PACKS,
    SERVICE_OPEN_TV_DASHBOARD,
    SERVICE_SET_ACCESS_OVERRIDE,
    SERVICE_SET_DAY_SCHEDULE,
    SERVICE_TRIGGER_STAGE_CUE,
    TV_MODE_FOLLOW,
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


def _vol_all(*validators: Any) -> Any:
    all_fn = getattr(vol, "All", None)
    return all_fn(*validators) if callable(all_fn) else validators

SCHEMA_CONTROL_ROOM = vol.Schema(
    {
        vol.Required("room_code"): str,
        vol.Required("action"): vol.In(ALLOWED_ROOM_CONTROL_ACTIONS),
        vol.Optional("reason"): str,
    }
)
SCHEMA_OPEN_TV_DASHBOARD = vol.Schema(
    {
        vol.Required("entity_id"): str,
        vol.Optional("url"): str,
    }
)
SCHEMA_TRIGGER_STAGE_CUE = vol.Schema(
    {
        vol.Required("effect"): vol.In(ALLOWED_STAGE_CUES),
        vol.Optional("language"): vol.In(ALLOWED_SPEAKER_LANGUAGES),
    }
)
SCHEMA_GET_ACTIVE_ROOMS = vol.Schema(
    {
        vol.Optional("status"): vol.In(("all", "lobby", "in_progress", "finished")),
        vol.Optional("visibility"): vol.In(("all", "public", "private")),
        vol.Optional("kids_mode"): bool,
    }
)
SCHEMA_GET_PACKS = vol.Schema(
    {
        vol.Optional("language"): str,
        vol.Optional("audience"): vol.In(("all", "standard", "kids")),
        vol.Optional("open_ended"): bool,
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
        vol.Optional("kids_mode"): bool,
        vol.Optional("kids_try_again"): bool,
        vol.Optional("kids_auto_advance"): bool,
        vol.Optional("bonus_round"): bool,
        vol.Optional("arm_stage", default=False): bool,
        vol.Optional("follow_on_tv", default=False): bool,
        vol.Optional("tv_entity_id"): str,
        vol.Optional("bypass_schedule", default=False): bool,
    }
)
SCHEMA_SET_DAY_SCHEDULE = vol.Schema(
    {
        vol.Required("day"): vol.In((*WEEKDAY_KEYS, "weekdays", "weekend", "all")),
        vol.Optional("enabled"): bool,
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
    # - Mutating / device-acting services require HA Admin via async_register_admin_service.
    # - Read-only query services (get_active_rooms, get_packs) remain available to any HA user.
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

    async def handle_control_room(call: ServiceCall) -> None:
        code = str(call.data["room_code"]).strip().upper()
        action = str(call.data["action"]).strip().lower()
        try:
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

    async def handle_trigger_stage_cue(call: ServiceCall) -> None:
        try:
            await coordinator.async_run_stage_test(
                str(call.data["effect"]),
                language=call.data.get("language"),
            )
        except StageEffectError as err:
            raise HomeAssistantError(err.message) from err

    async def handle_get_active_rooms(call: ServiceCall) -> dict[str, Any]:
        is_caller_admin = True
        ctx = getattr(call, "context", None)
        user_id = getattr(ctx, "user_id", None) if ctx is not None else None
        if user_id is not None:
            auth = getattr(hass, "auth", None)
            user = await auth.async_get_user(user_id) if (auth is not None and hasattr(auth, "async_get_user")) else None
            is_caller_admin = bool(user is not None and getattr(user, "is_admin", False))

        status_filter = str(call.data.get("status") or "all").strip().lower()
        vis_filter = str(call.data.get("visibility") or "all").strip().lower()
        kids_filter = call.data.get("kids_mode")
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
        open_filter = call.data.get("open_ended")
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
            if not bool(call.data.get("bypass_schedule", False)):
                coordinator.enforce_public_action(
                    "create_room",
                    kids_mode=bool(call.data.get("kids_mode", False)),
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
                kids_mode=call.data.get("kids_mode"),
                kids_try_again=call.data.get("kids_try_again"),
                kids_auto_advance=call.data.get("kids_auto_advance"),
                bonus_round=call.data.get("bonus_round"),
            )
            stage_armed = False
            if bool(call.data.get("arm_stage", False)):
                await coordinator.async_set_stage_room(room.code)
                stage_armed = True
            elif bool(call.data.get("follow_on_tv", False)):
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

    async def handle_set_day_schedule(call: ServiceCall) -> None:
        try:
            await coordinator.async_set_day_schedule(
                str(call.data["day"]),
                enabled=call.data.get("enabled"),
                windows=call.data.get("windows"),
            )
        except AccessScheduleError as err:
            raise HomeAssistantError(err.message) from err

    async def handle_set_access_override(call: ServiceCall) -> None:
        mode = str(call.data["mode"]).strip().lower()
        raw_dur = call.data.get("duration_minutes")
        try:
            dur = _coerce_non_bool_int(raw_dur) if raw_dur is not None else None
            await coordinator.async_set_access_override(
                mode=mode,
                duration_minutes=dur,
                custom_message=call.data.get("custom_message"),
                add_bonus_budget=(mode == "open_for"),
            )
        except (AccessScheduleError, ValueError) as err:
            msg = getattr(err, "message", None) or str(err)
            raise HomeAssistantError(msg) from err

    sr_only = getattr(_SUPPORTS_RESPONSE, "ONLY", None)
    sr_optional = getattr(_SUPPORTS_RESPONSE, "OPTIONAL", None)

    _register_admin_service(SERVICE_CONTROL_ROOM, handle_control_room, SCHEMA_CONTROL_ROOM)
    _register_admin_service(SERVICE_OPEN_TV_DASHBOARD, handle_open_tv_dashboard, SCHEMA_OPEN_TV_DASHBOARD)
    _register_admin_service(SERVICE_TRIGGER_STAGE_CUE, handle_trigger_stage_cue, SCHEMA_TRIGGER_STAGE_CUE)
    _register_public_service(SERVICE_GET_ACTIVE_ROOMS, handle_get_active_rooms, SCHEMA_GET_ACTIVE_ROOMS, sr_only)
    _register_public_service(SERVICE_GET_PACKS, handle_get_packs, SCHEMA_GET_PACKS, sr_only)
    _register_admin_service(SERVICE_CREATE_ROOM, handle_create_room, SCHEMA_CREATE_ROOM, sr_optional)
    _register_admin_service(SERVICE_SET_DAY_SCHEDULE, handle_set_day_schedule, SCHEMA_SET_DAY_SCHEDULE)
    _register_admin_service(SERVICE_SET_ACCESS_OVERRIDE, handle_set_access_override, SCHEMA_SET_ACCESS_OVERRIDE)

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

    for service in (
        SERVICE_CONTROL_ROOM,
        SERVICE_OPEN_TV_DASHBOARD,
        SERVICE_TRIGGER_STAGE_CUE,
        SERVICE_GET_ACTIVE_ROOMS,
        SERVICE_GET_PACKS,
        SERVICE_CREATE_ROOM,
        SERVICE_SET_DAY_SCHEDULE,
        SERVICE_SET_ACCESS_OVERRIDE,
    ):
        if hass.services.has_service(DOMAIN, service):
            hass.services.async_remove(DOMAIN, service)

    try:
        frontend.async_remove_panel(hass, DOMAIN)
    except Exception:  # pragma: no cover - defensive across HA versions
        pass

    return True
