"""Runtime coordinator connecting QuizEngine, WebSocket hub, timers, and HA entities."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
from typing import Any, Callable

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .access_schedule import (
    AccessDeniedError,
    AccessScheduleError,
    AccessScheduleManager,
    AvailabilitySnapshot,
)
from .avatars import AvatarStore, list_preset_catalog
from .const import (
    ACCESS_STATE_CLOSED,
    ACCESS_STATE_CLOSING_SOON,
    ACCESS_STATE_GRACE_FINISHING,
    ACCESS_STATE_OPEN,
    ALLOWED_THEMES,
    ALLOWED_TV_MODES,
    AUDIENCE_KIDS,
    CLEANUP_INTERVAL_SECONDS,
    CONF_ACCESS_SCHEDULE,
    CONF_ALLOW_EXTERNAL_ACCESS,
    CONF_ALLOWED_SUBNETS,
    CONF_CUSTOM_LAN_BASE_URL,
    CONF_MAX_ROOMS,
    CONF_STAGE_EFFECTS,
    COUNTDOWN_WARNING_SECONDS,
    CUSTOM_PACKS_REL_DIR,
    DEFAULT_ALLOW_EXTERNAL_ACCESS,
    DEFAULT_ALLOWED_SUBNETS,
    DEFAULT_CUSTOM_LAN_BASE_URL,
    DEFAULT_MAX_ROOMS,
    DOMAIN,
    EVENT_AVAILABILITY_CHANGED,
    EVENT_CLOSING_SOON,
    EVENT_FINALE,
    EVENT_PHASE_CHANGED,
    FINALE_GRACE_CELEBRATION_SECONDS,
    KIDS_AUTO_ADVANCE_DELAY_SECONDS,
    LOCKDOWN_SCOPE_ALL,
    LOCKDOWN_SCOPE_KIDS_ONLY,
    MAX_WS_CLIENTS,
    MAX_WS_CLIENTS_PER_IP,
    PHASE_FINALE,
    PHASE_LOBBY,
    PHASE_QUESTION,
    PHASE_REVEAL,
    ROOM_STATUS_IN_PROGRESS,
    ROOM_STATUS_LOBBY,
    SCHEDULE_SOURCE_HA,
    THEME_AUTO,
    TV_MODE_FOLLOW,
    TV_MODE_OVERVIEW,
    URL_PLAY,
    VERSION,
    VISIBILITY_PUBLIC,
    WS_SEND_TIMEOUT_SECONDS,
)
from .engine import EngineError, QuizEngine
from .network_guard import NetworkGuard
from .packs import PackRegistry
from .stage_effects import (
    StageDirector,
    StageEffectError,
    build_finale_payload,
    build_phase_changed_payload,
)
from .tv_launcher import is_safe_http_url

_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")


def build_device_info(entry_id: str) -> DeviceInfo:
    """Return shared Home Assistant Service DeviceInfo grouping all QuizRooms entities."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        name="QuizRooms",
        manufacturer="QuizRooms",
        model="Local-First Trivia Engine",
        sw_version=VERSION,
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=f"homeassistant://{DOMAIN}",
    )

_LOGGER = logging.getLogger(__name__)


@dataclass(eq=False)
class WSClient:
    """Represents a connected WebSocket client (lobby, room player, or TV display).

    Uses identity equality/hashing (eq=False) so live connections can be stored in sets.
    """

    ws: Any
    role: str  # "lobby" | "room" | "tv"
    room_code: str | None = None
    session_token: str | None = None
    client_ip: str | None = None
    msg_window_start: float = 0.0
    msg_window_count: int = 0


WS_RATE_WINDOW_SECONDS = 2.0
WS_MAX_MESSAGES_PER_WINDOW = 35
TRY_AGAIN_EVENT_COOLDOWN_SECONDS = 1.5


@dataclass
class TVState:
    """Current synchronized state of the TV dashboard."""

    mode: str = TV_MODE_OVERVIEW
    room_code: str | None = None
    theme: str | None = None  # None = let TV local preference decide; else auto/light/dark

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "room_code": self.room_code,
            "theme": self.theme,
        }


class QuizRoomsCoordinator:
    """Central runtime manager for QuizRooms inside Home Assistant."""

    def __init__(
        self,
        hass: Any,
        *,
        builtin_packs_dir: Path,
        custom_packs_dir: Path,
        frontend_dir: Path,
        options: dict[str, Any] | None = None,
        load_packs: bool = True,
        entry: Any | None = None,
        panel_asset_token: str | None = None,
    ) -> None:
        import secrets
        import time as _time

        self._mono = _time.monotonic
        self.hass = hass
        self._entry = entry
        self.panel_asset_token: str = panel_asset_token or secrets.token_urlsafe(24)
        self.frontend_dir = Path(frontend_dir)
        self.avatar_store = AvatarStore(self.frontend_dir)
        self.pack_registry = PackRegistry(builtin_packs_dir, custom_packs_dir)
        if load_packs:
            self.frontend_dir = self.frontend_dir.resolve()
            self.avatar_store.set_frontend_dir(self.frontend_dir)
            self.pack_registry.reload()

        self.engine = QuizEngine(self.pack_registry, max_rooms=DEFAULT_MAX_ROOMS)
        self.network_guard = NetworkGuard()
        self.stage_director = StageDirector(hass)
        self.access_schedule = AccessScheduleManager(hass, mono_fn=self._mono)
        self.custom_lan_base_url: str = DEFAULT_CUSTOM_LAN_BASE_URL
        self.tv_state = TVState()
        self.stage_room_code: str | None = None
        self._stage_auto_return_task: asyncio.Task[None] | None = None
        self._stage_auto_return_at: float | None = None
        self.stage_auto_return_override_seconds: float | None = None

        self._ws_clients: set[WSClient] = set()
        self._room_timers: dict[str, asyncio.Task[None]] = {}
        self._warning_timers: dict[str, asyncio.Task[None]] = {}
        self._last_try_again_event_at: dict[str, float] = {}
        self._cleanup_task: asyncio.Task[None] | None = None
        self._schedule_boundary_task: asyncio.Task[None] | None = None
        self._schedule_event_tasks: set[asyncio.Task[None]] = set()
        self._playtime_task: asyncio.Task[None] | None = None
        self._playtime_last_mono: float | None = None
        self._finale_close_task: asyncio.Task[None] | None = None
        self._ha_schedule_unsub: Callable[[], None] | None = None
        self._ha_schedule_tracked_entity: str = ""
        self._last_availability_sig: tuple[bool, str, str] | None = None
        self._availability_lock = asyncio.Lock()
        self._persisting_options: bool = False
        self._entity_listeners: list[Callable[[], None]] = []

        self.apply_options(options or {})

    @classmethod
    def from_hass(
        cls,
        hass: Any,
        options: dict[str, Any] | None = None,
        *,
        entry: Any | None = None,
    ) -> "QuizRoomsCoordinator":
        import secrets

        base_dir = Path(__file__).parent
        builtin_packs_dir = base_dir / "packs"
        frontend_dir = base_dir / "frontend"
        config_path = Path(hass.config.path(CUSTOM_PACKS_REL_DIR))
        domain_data = getattr(hass, "data", {}).setdefault(DOMAIN, {}) if hasattr(hass, "data") else {}
        token = domain_data.get("panel_asset_token")
        if not token:
            token = secrets.token_urlsafe(24)
            if isinstance(domain_data, dict):
                domain_data["panel_asset_token"] = token
        return cls(
            hass,
            builtin_packs_dir=builtin_packs_dir,
            custom_packs_dir=config_path,
            frontend_dir=frontend_dir,
            options=options,
            load_packs=False,
            entry=entry,
            panel_asset_token=token,
        )

    async def async_run_in_executor(self, func: Callable[..., Any], *args: Any) -> Any:
        """Run blocking filesystem or CPU work off the asyncio event loop."""
        executor_fn = getattr(self.hass, "async_add_executor_job", None)
        if callable(executor_fn):
            return await executor_fn(func, *args)
        return await asyncio.to_thread(func, *args)

    async def async_initialize(self) -> None:
        """Perform initial non-blocking filesystem resolution, pack loading, and runtime restore."""
        def _init_sync() -> None:
            self.frontend_dir = self.frontend_dir.resolve()
            self.avatar_store.set_frontend_dir(self.frontend_dir)
            self.pack_registry.reload()

        await self.async_run_in_executor(_init_sync)
        await self.access_schedule.async_load_runtime()

    def is_stage_events_allowed(self) -> bool:
        """Hard LAN-Only security gate: discard HA events & stage effects when external access is enabled."""
        return not bool(self.network_guard.allow_external_access)

    def is_room_tv_followed(self, code: str) -> bool:
        """Return True if the TV Dashboard is currently in Follow mode for `code`."""
        return self.tv_state.mode == TV_MODE_FOLLOW and self.tv_state.room_code == code

    def apply_options(self, options: dict[str, Any]) -> None:
        """Apply ConfigEntry / OptionsFlow settings dynamically without restart."""
        http_comp = getattr(self.hass, "http", None)
        trusted_proxies = getattr(http_comp, "trusted_proxies", []) or []
        use_xff = getattr(http_comp, "use_x_forwarded_for", True)

        self.network_guard.update(
            allow_external_access=options.get(
                CONF_ALLOW_EXTERNAL_ACCESS, DEFAULT_ALLOW_EXTERNAL_ACCESS
            ),
            allowed_subnets=options.get(CONF_ALLOWED_SUBNETS, DEFAULT_ALLOWED_SUBNETS),
            trusted_proxies=trusted_proxies,
            use_x_forwarded_for=use_xff,
        )
        raw_url = str(options.get(CONF_CUSTOM_LAN_BASE_URL, DEFAULT_CUSTOM_LAN_BASE_URL) or "").strip()
        self.custom_lan_base_url = raw_url.rstrip("/")

        if CONF_MAX_ROOMS in options and not self._persisting_options:
            raw_max = options.get(CONF_MAX_ROOMS)
            if not isinstance(raw_max, bool) and raw_max is not None:
                try:
                    self.engine.set_max_rooms(int(raw_max))
                except (TypeError, ValueError):
                    pass
        if CONF_STAGE_EFFECTS in options and not self._persisting_options:
            self.stage_director.update_config(options.get(CONF_STAGE_EFFECTS) or {})
        schedule_updated_externally = False
        if CONF_ACCESS_SCHEDULE in options and not self._persisting_options:
            self.access_schedule.update_config(options.get(CONF_ACCESS_SCHEDULE) or {}, strict=False)
            self._sync_ha_schedule_listener()
            schedule_updated_externally = True

        # Dynamic security revocation: if External Access is enabled at runtime, immediately
        # disarm stage room, cancel countdown warnings & stage pulses, and restore lights.
        if not self.is_stage_events_allowed():
            self.stage_room_code = None
            self._cancel_stage_auto_return()
            for task in list(self._warning_timers.values()):
                if not task.done():
                    task.cancel()
            self._warning_timers.clear()
            self.stage_director.cancel_active_effects()
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                pass
            else:
                self.stage_director.schedule_restore_lights(0.0)

        if schedule_updated_externally and self._cleanup_task is not None and not self._cleanup_task.done():
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                pass
            else:
                self._reschedule_boundary_timer()
                task = asyncio.create_task(self.async_enforce_availability_transition(broadcast=True))
                self._schedule_event_tasks.add(task)
                task.add_done_callback(self._schedule_event_tasks.discard)

        self.notify_entities()

    def is_room_stage_armed(self, code: str) -> bool:
        """Return True iff an HA Admin explicitly armed Stage Effects for this room."""
        return bool(self.stage_room_code and self.stage_room_code == code)

    def serialize_tv_state(self, *, redact_private: bool = False) -> dict[str, Any]:
        """Return synchronized TV state enriched with active Stage Room & auto-return metadata."""
        cfg = self.stage_director.config
        data = self.tv_state.to_dict()
        stage_code = self.stage_room_code
        if redact_private:
            cur_code = data.get("room_code")
            cur_room = self.engine.get_room(cur_code) if cur_code else None
            if cur_room is not None and cur_room.settings.visibility != VISIBILITY_PUBLIC:
                data["room_code"] = None
            st_room = self.engine.get_room(stage_code) if stage_code else None
            if st_room is not None and st_room.settings.visibility != VISIBILITY_PUBLIC:
                stage_code = None
        data["stage_room_code"] = stage_code
        data["stage_allow_overview"] = bool(cfg.allow_tv_overview_while_staged)
        data["stage_suspend_on_overview"] = bool(cfg.suspend_on_tv_overview)
        data["stage_auto_return_enabled"] = bool(cfg.auto_return_enabled)
        data["stage_auto_return_seconds"] = int(cfg.auto_return_seconds)
        data["stage_auto_return_at_ms"] = (
            int(self._stage_auto_return_at * 1000) if self._stage_auto_return_at is not None else None
        )
        return data

    def _cancel_stage_auto_return(self) -> None:
        try:
            current = asyncio.current_task()
        except RuntimeError:
            current = None
        task = self._stage_auto_return_task
        self._stage_auto_return_task = None
        self._stage_auto_return_at = None
        if task is not None and not task.done() and task is not current:
            task.cancel()

    def _schedule_stage_auto_return(self) -> None:
        self._cancel_stage_auto_return()
        cfg = self.stage_director.config
        if (
            not self.is_stage_events_allowed()
            or not cfg.enabled
            or not self.stage_room_code
            or not cfg.allow_tv_overview_while_staged
            or not cfg.auto_return_enabled
            or self.tv_state.mode != TV_MODE_OVERVIEW
        ):
            return
        delay = (
            float(self.stage_auto_return_override_seconds)
            if self.stage_auto_return_override_seconds is not None
            else float(max(5, int(cfg.auto_return_seconds)))
        )
        if delay <= 0:
            return
        target_code = self.stage_room_code
        self._stage_auto_return_at = self.engine._now() + delay
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            self._stage_auto_return_at = None
            return
        self._stage_auto_return_task = asyncio.create_task(
            self._stage_auto_return_worker(target_code, delay)
        )

    async def _stage_auto_return_worker(self, room_code: str, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
            if (
                self.stage_room_code == room_code
                and self.tv_state.mode == TV_MODE_OVERVIEW
                and self.stage_director.config.enabled
                and self.stage_director.config.auto_return_enabled
                and self.engine.get_room(room_code) is not None
            ):
                self._stage_auto_return_at = None
                self._stage_auto_return_task = None
                await self.async_set_tv_mode(
                    mode=TV_MODE_FOLLOW,
                    room_code=room_code,
                    is_admin=True,
                )
        except asyncio.CancelledError:
            return
        except Exception:
            _LOGGER.exception("Error in stage auto-return worker for room %s", room_code)
        finally:
            if self._stage_auto_return_task is asyncio.current_task():
                self._stage_auto_return_task = None
                self._stage_auto_return_at = None

    async def async_set_stage_room(self, room_code: str | None) -> dict[str, Any]:
        """Explicitly arm or disarm Stage Effects for a specific room (HA Admin only)."""
        if not self.is_stage_events_allowed():
            raise StageEffectError(
                "stage_effects_disabled_external_mode",
                "Smart-Home Stage Effects & HA Events are disabled while External Access is enabled.",
                status_code=409,
            )

        norm = (room_code or "").strip().upper() or None
        if norm is None:
            self.stage_room_code = None
            self._cancel_stage_auto_return()
            self.stage_director.cancel_active_effects()
            await self.stage_director.async_restore_lights()
            await self.broadcast_tv_mode()
            self.notify_entities()
            return {"stage_room_code": None, "tv": self.serialize_tv_state()}

        if not self.stage_director.config.enabled:
            raise StageEffectError(
                "stage_effects_disabled",
                "Enable Built-In Stage Effects in the Stage tab before arming a room.",
                status_code=409,
            )

        room = self.engine.get_room(norm)
        if room is None:
            raise StageEffectError(
                "room_not_found",
                f"Room '{norm}' was not found.",
                status_code=404,
            )

        if self.stage_room_code and self.stage_room_code != room.code:
            self.stage_director.cancel_active_effects()
            self.stage_director.schedule_restore_lights(0.0)

        self.stage_room_code = room.code
        self._cancel_stage_auto_return()
        tv_state = await self.async_set_tv_mode(
            mode=TV_MODE_FOLLOW,
            room_code=room.code,
            is_admin=True,
        )
        return {"stage_room_code": self.stage_room_code, "tv": tv_state}

    async def async_update_stage_config(self, raw_config: dict[str, Any]) -> dict[str, Any]:
        """Validate, apply, and persist Smart-Home Stage Effects settings from Admin Panel."""
        if not isinstance(raw_config, dict):
            raise StageEffectError("invalid_config", "Stage settings payload must be a JSON object.")

        if not self.is_stage_events_allowed() and bool(raw_config.get("enabled", False)):
            raise StageEffectError(
                "stage_effects_disabled_external_mode",
                "Smart-Home Stage Effects cannot be enabled while External Access is active.",
                status_code=409,
            )

        updated = self.stage_director.update_config(raw_config)
        if self.stage_room_code and self.engine.get_room(self.stage_room_code) is None:
            self.stage_room_code = None
            self._cancel_stage_auto_return()
        if not updated["enabled"]:
            self.stage_room_code = None
            self._cancel_stage_auto_return()
            self.stage_director.cancel_active_effects()
            await self.stage_director.async_restore_lights()
        elif self.stage_room_code and self.tv_state.mode == TV_MODE_OVERVIEW:
            if not self.stage_director.config.allow_tv_overview_while_staged:
                self._cancel_stage_auto_return()
                await self.async_set_tv_mode(
                    mode=TV_MODE_FOLLOW,
                    room_code=self.stage_room_code,
                    is_admin=True,
                )
            else:
                if self.stage_director.config.suspend_on_tv_overview:
                    self.stage_director.cancel_active_effects()
                    self.stage_director.schedule_restore_lights(0.0)
                self._schedule_stage_auto_return()

        # Persist inside ConfigEntry options so settings survive HA restarts
        if self._entry is not None:
            config_entries = getattr(self.hass, "config_entries", None)
            updater = getattr(config_entries, "async_update_entry", None) if config_entries else None
            if callable(updater):
                new_options = dict(getattr(self._entry, "options", {}) or {})
                new_options[CONF_STAGE_EFFECTS] = dict(updated)
                self._persisting_options = True
                try:
                    updater(self._entry, options=new_options)
                finally:
                    self._persisting_options = False

        await self.broadcast_tv_mode()
        self.notify_entities()
        return updated

    async def async_run_stage_test(self, effect: str, *, language: str | None = None) -> dict[str, Any]:
        """Run an admin test cue for lights/speaker (strictly blocked in External Access mode)."""
        if not self.is_stage_events_allowed():
            raise StageEffectError(
                "stage_effects_disabled_external_mode",
                "Smart-Home Stage Effects & HA Events are disabled while External Access is enabled.",
                status_code=409,
            )
        return await self.stage_director.async_run_test_effect(effect, language=language)

    def allow_ws_message(self, client: WSClient) -> tuple[bool, bool]:
        """Sliding-window per-socket flood guard. Returns (allowed, should_disconnect)."""
        now = self._mono()
        if (now - client.msg_window_start) >= WS_RATE_WINDOW_SECONDS:
            client.msg_window_start = now
            client.msg_window_count = 1
            return True, False
        client.msg_window_count += 1
        if client.msg_window_count <= WS_MAX_MESSAGES_PER_WINDOW:
            return True, False
        should_close = client.msg_window_count > (WS_MAX_MESSAGES_PER_WINDOW * 2)
        return False, should_close

    def emit_phase_changed(
        self,
        room: Any,
        *,
        sub_event: str,
        previous_phase: str | None = None,
        remaining_seconds: float | None = None,
    ) -> bool:
        """Fire `quizrooms_phase_changed` on HA Event Bus & drive StageDirector (LAN-Only)."""
        if not self.is_stage_events_allowed():
            return False

        if sub_event == "try_again":
            now_mono = self._mono()
            last_at = self._last_try_again_event_at.get(room.code, 0.0)
            if last_at > 0.0 and (now_mono - last_at) < TRY_AGAIN_EVENT_COOLDOWN_SECONDS:
                return False
            if len(self._last_try_again_event_at) >= 32:
                stale = [
                    k for k, ts in self._last_try_again_event_at.items() if (now_mono - ts) > 60.0
                ]
                for k in stale:
                    self._last_try_again_event_at.pop(k, None)
                while len(self._last_try_again_event_at) >= 64:
                    oldest_key = next(iter(self._last_try_again_event_at))
                    self._last_try_again_event_at.pop(oldest_key, None)
            self._last_try_again_event_at[room.code] = now_mono

        payload = build_phase_changed_payload(
            self.engine,
            room,
            sub_event=sub_event,
            previous_phase=previous_phase,
            is_tv_followed=self.is_room_tv_followed(room.code),
            is_stage_room=self.is_room_stage_armed(room.code),
            remaining_seconds=remaining_seconds,
        )
        bus = getattr(self.hass, "bus", None)
        if bus is not None and hasattr(bus, "async_fire"):
            try:
                bus.async_fire(EVENT_PHASE_CHANGED, payload)
            except Exception:
                _LOGGER.exception("Failed firing %s on HA Event Bus", EVENT_PHASE_CHANGED)

        self.stage_director.handle_phase_event(payload)
        return True

    def emit_finale(self, room: Any) -> bool:
        """Fire `quizrooms_finale` on HA Event Bus & drive StageDirector (LAN-Only)."""
        if not self.is_stage_events_allowed():
            return False

        payload = build_finale_payload(
            self.engine,
            room,
            is_tv_followed=self.is_room_tv_followed(room.code),
            is_stage_room=self.is_room_stage_armed(room.code),
        )
        bus = getattr(self.hass, "bus", None)
        if bus is not None and hasattr(bus, "async_fire"):
            try:
                bus.async_fire(EVENT_FINALE, payload)
            except Exception:
                _LOGGER.exception("Failed firing %s on HA Event Bus", EVENT_FINALE)

        self.stage_director.handle_finale_event(payload)
        return True

    def resolve_lan_base_url(self, request: Any | None = None) -> str:
        """Determine the best LAN base URL for QR codes (hardened against Host header injection)."""
        if self.custom_lan_base_url and is_safe_http_url(self.custom_lan_base_url):
            return self.custom_lan_base_url

        ha_config = getattr(self.hass, "config", None)
        internal_url = getattr(ha_config, "internal_url", None) if ha_config else None
        if internal_url:
            clean_int = str(internal_url).strip().rstrip("/")
            if is_safe_http_url(clean_int):
                return clean_int

        if request is not None:
            scheme = str(getattr(request, "scheme", "http") or "http").strip().lower()
            host = str(getattr(request, "host", "") or "").strip()
            if scheme in ("http", "https") and host and len(host) <= 255 and _SAFE_HOST_RE.fullmatch(host):
                candidate = f"{scheme}://{host}".rstrip("/")
                if is_safe_http_url(candidate):
                    return candidate

        external_url = getattr(ha_config, "external_url", None) if ha_config else None
        if external_url:
            clean_ext = str(external_url).strip().rstrip("/")
            if is_safe_http_url(clean_ext):
                return clean_ext
        return ""

    # --- Entity listener management ---

    def add_entity_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._entity_listeners.append(callback)

        def _remove() -> None:
            if callback in self._entity_listeners:
                self._entity_listeners.remove(callback)

        return _remove

    def notify_entities(self) -> None:
        for cb in list(self._entity_listeners):
            try:
                cb()
            except Exception:
                _LOGGER.exception("Error notifying QuizRooms entity listener")

    # --- Global Access Control, Weekly Schedule & Playtime Governance ---

    def _is_room_kids(self, room: Any) -> bool:
        if room is None:
            return False
        if bool(getattr(room.settings, "kids_mode", False)):
            return True
        for pid in getattr(room.settings, "pack_ids", ()) or ():
            pack = self.pack_registry.get_pack(pid)
            if pack is not None and pack.audience == AUDIENCE_KIDS:
                return True
        return False

    def has_in_progress_games(self, *, kids_only: bool = False) -> bool:
        for room in self.engine.rooms.values():
            if room.status != ROOM_STATUS_IN_PROGRESS:
                continue
            if kids_only and not self._is_room_kids(room):
                continue
            return True
        return False

    def has_running_unpaused_games(self, *, kids_only: bool = False) -> bool:
        for room in self.engine.rooms.values():
            if room.status != ROOM_STATUS_IN_PROGRESS or room.paused:
                continue
            if kids_only and not self._is_room_kids(room):
                continue
            return True
        return False

    def get_availability(self) -> AvailabilitySnapshot:
        kids_only = self.access_schedule.config.lockdown_scope == LOCKDOWN_SCOPE_KIDS_ONLY
        return self.access_schedule.evaluate(
            has_in_progress_games=self.has_in_progress_games(kids_only=kids_only)
        )

    def serialize_availability(self) -> dict[str, Any]:
        return self.get_availability().to_dict()

    def serialize_public_lobby_filtered(self) -> dict[str, Any]:
        """Return public lobby snapshot respecting active closed / grace-finishing rules."""
        snap = self.get_availability()
        lobby = self.engine.serialize_public_lobby()
        if snap.state_detail == ACCESS_STATE_CLOSED:
            if snap.lockdown_scope == LOCKDOWN_SCOPE_ALL:
                lobby["rooms"] = []
                lobby["active_rooms"] = 0
                lobby["can_create_room"] = False
            elif snap.lockdown_scope == LOCKDOWN_SCOPE_KIDS_ONLY:
                lobby["rooms"] = [r for r in lobby.get("rooms", []) if not r.get("kids_mode")]
        elif snap.state_detail == ACCESS_STATE_GRACE_FINISHING:
            if snap.lockdown_scope == LOCKDOWN_SCOPE_ALL:
                lobby["can_create_room"] = False
            elif snap.lockdown_scope == LOCKDOWN_SCOPE_KIDS_ONLY:
                lobby["rooms"] = [r for r in lobby.get("rooms", []) if not r.get("kids_mode")]
        return lobby

    def enforce_public_action(
        self,
        action: str,
        *,
        kids_mode: bool = False,
        pack_ids: list[str] | tuple[str, ...] | None = None,
        room_code: str | None = None,
        is_reconnect: bool = False,
    ) -> None:
        """Enforce access schedule server-side; raises AccessDeniedError (423) when blocked."""
        snap = self.get_availability()
        room = self.engine.get_room(room_code) if room_code else None
        effective_pids: list[str]
        if isinstance(pack_ids, str):
            effective_pids = [pack_ids] if pack_ids.strip() else []
        elif pack_ids is not None:
            effective_pids = [str(p) for p in pack_ids if p is not None]
        elif action == "update_settings" and room is not None:
            effective_pids = list(getattr(room.settings, "pack_ids", ()) or ())
        else:
            effective_pids = []

        if action == "create_room" and not effective_pids:
            all_packs = self.pack_registry.list_packs()
            if all_packs:
                effective_pids = [all_packs[0].pack_id]

        audiences: list[str] = []
        for pid in effective_pids:
            pack = self.pack_registry.get_pack(str(pid))
            if pack is not None:
                audiences.append(pack.audience)
        room_is_kids = self._is_room_kids(room) if room is not None else False
        room_in_progress = bool(room is not None and room.status == ROOM_STATUS_IN_PROGRESS)
        self.access_schedule.check_action_allowed(
            action,
            snap=snap,
            kids_mode=bool(kids_mode),
            pack_audiences=audiences,
            room_is_kids=room_is_kids,
            room_in_progress=room_in_progress,
            is_reconnect=is_reconnect,
        )

    def _persist_access_schedule_config(self) -> None:
        if self._entry is None:
            return
        config_entries = getattr(self.hass, "config_entries", None)
        updater = getattr(config_entries, "async_update_entry", None) if config_entries else None
        if callable(updater):
            new_options = dict(getattr(self._entry, "options", {}) or {})
            new_options[CONF_ACCESS_SCHEDULE] = self.access_schedule.config.to_dict()
            self._persisting_options = True
            try:
                updater(self._entry, options=new_options)
            finally:
                self._persisting_options = False

    def _unsub_ha_schedule_listener(self) -> None:
        unsub = self._ha_schedule_unsub
        self._ha_schedule_unsub = None
        self._ha_schedule_tracked_entity = ""
        if callable(unsub):
            try:
                unsub()
            except Exception:
                pass

    def _sync_ha_schedule_listener(self) -> None:
        cfg = self.access_schedule.config
        desired = (
            cfg.ha_schedule_entity
            if (cfg.schedule_enabled and cfg.schedule_source == SCHEDULE_SOURCE_HA and cfg.ha_schedule_entity)
            else ""
        )
        if desired == self._ha_schedule_tracked_entity:
            return
        self._unsub_ha_schedule_listener()
        if not desired:
            return
        try:
            from homeassistant.helpers.event import async_track_state_change_event

            def _on_schedule_state_change(_event: Any) -> None:
                try:
                    asyncio.get_running_loop()
                except RuntimeError:
                    return
                task = asyncio.create_task(self.async_enforce_availability_transition(broadcast=True))
                self._schedule_event_tasks.add(task)
                task.add_done_callback(self._schedule_event_tasks.discard)

            self._ha_schedule_unsub = async_track_state_change_event(
                self.hass, [desired], _on_schedule_state_change
            )
            self._ha_schedule_tracked_entity = desired
        except Exception:
            self._ha_schedule_unsub = None
            self._ha_schedule_tracked_entity = ""

    def _cancel_task_safe(self, task: asyncio.Task[None] | None) -> None:
        if task is None or task.done():
            return
        try:
            current = asyncio.current_task()
        except RuntimeError:
            current = None
        if task is not current:
            task.cancel()

    def _reschedule_boundary_timer(self, snap: AvailabilitySnapshot | None = None) -> None:
        self._cancel_task_safe(self._schedule_boundary_task)
        self._schedule_boundary_task = None
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        cur_snap = snap or self.get_availability()
        delay = self.access_schedule.next_boundary_delay_seconds(cur_snap)
        self._schedule_boundary_task = asyncio.create_task(
            self._schedule_boundary_worker(delay)
        )

    async def _schedule_boundary_worker(self, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
            await self.async_enforce_availability_transition(broadcast=True)
        except asyncio.CancelledError:
            return
        except Exception:
            _LOGGER.exception("Error in QuizRooms access schedule boundary worker")
        finally:
            if self._schedule_boundary_task is asyncio.current_task():
                self._schedule_boundary_task = None

    def _flush_elapsed_playtime(self) -> None:
        if self._playtime_last_mono is None:
            return
        now_m = self._mono()
        delta = max(0.0, now_m - self._playtime_last_mono)
        self._playtime_last_mono = now_m
        if delta > 0:
            self.access_schedule.record_playtime_seconds(delta)

    def _is_playtime_accruing(self) -> bool:
        kids_only = self.access_schedule.config.lockdown_scope == LOCKDOWN_SCOPE_KIDS_ONLY
        return self.has_running_unpaused_games(kids_only=kids_only)

    def _sync_playtime_tracker(self) -> None:
        """Run a lightweight 30s accrual ticker only while at least one unpaused room is in_progress."""
        running = self._is_playtime_accruing()
        if running:
            if self._playtime_last_mono is None:
                self._playtime_last_mono = self._mono()
            if self._playtime_task is None or self._playtime_task.done():
                try:
                    asyncio.get_running_loop()
                except RuntimeError:
                    return
                self._playtime_task = asyncio.create_task(self._playtime_loop())
        else:
            if self._playtime_last_mono is not None:
                self._flush_elapsed_playtime()
                self._playtime_last_mono = None
            self._cancel_task_safe(self._playtime_task)
            self._playtime_task = None

    async def _playtime_loop(self) -> None:
        try:
            while self._is_playtime_accruing():
                await asyncio.sleep(30.0)
                if not self._is_playtime_accruing():
                    break
                self._flush_elapsed_playtime()
                await self.access_schedule.async_save_runtime(force=False)
                await self.async_enforce_availability_transition(broadcast=False)
        except asyncio.CancelledError:
            return
        except Exception:
            _LOGGER.exception("Error in QuizRooms daily playtime tracker")
        finally:
            if self._playtime_task is asyncio.current_task():
                self._playtime_task = None

    def _schedule_finale_grace_close(self, delay: float = FINALE_GRACE_CELEBRATION_SECONDS) -> None:
        self._cancel_task_safe(self._finale_close_task)
        self._finale_close_task = None
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        self._finale_close_task = asyncio.create_task(self._finale_grace_close_worker(delay))

    async def _finale_grace_close_worker(self, delay: float) -> None:
        try:
            await asyncio.sleep(max(0.05, delay))
            await self.async_enforce_availability_transition(broadcast=True)
        except asyncio.CancelledError:
            return
        except Exception:
            _LOGGER.exception("Error in QuizRooms post-finale grace close worker")
        finally:
            if self._finale_close_task is asyncio.current_task():
                self._finale_close_task = None

    def _emit_availability_event(self, event_name: str, payload: dict[str, Any]) -> None:
        if not self.is_stage_events_allowed():
            return
        bus = getattr(self.hass, "bus", None)
        if bus is not None and hasattr(bus, "async_fire"):
            try:
                bus.async_fire(event_name, payload)
            except Exception:
                _LOGGER.exception("Failed firing %s on HA Event Bus", event_name)

    async def broadcast_availability_update(self, *, include_packs: bool = False) -> None:
        """Push live availability_update to all connected /play and /tv WebSocket clients."""
        snap = self.get_availability()
        avail_dict = snap.to_dict()
        lobby_dict = self.serialize_public_lobby_filtered()
        tv_full = self.serialize_tv_state(redact_private=False)
        tv_redacted = self.serialize_tv_state(redact_private=True)
        packs_summary = (
            [p.to_summary() for p in self.pack_registry.list_packs()] if include_packs else None
        )
        tasks = []
        for client in list(self._ws_clients):
            payload: dict[str, Any] = {
                "type": "availability_update",
                "availability": avail_dict,
                "lobby": lobby_dict,
                "tv": tv_full if client.role == "tv" else tv_redacted,
            }
            if packs_summary is not None:
                payload["packs"] = packs_summary
            tasks.append(self._safe_send(client, payload))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def async_enforce_availability_transition(self, *, broadcast: bool = True) -> AvailabilitySnapshot:
        """Re-evaluate access schedule, enforce lockdowns/grace closures, emit HA events, and push WS."""
        async with self._availability_lock:
            return await self._async_enforce_availability_transition_locked(broadcast=broadcast)

    async def _async_enforce_availability_transition_locked(
        self, *, broadcast: bool = True
    ) -> AvailabilitySnapshot:
        snap = self.get_availability()

        if self.access_schedule.should_fire_closing_soon(snap) and snap.next_close_at is not None:
            mins_rem = max(1, int(((snap.next_close_at - snap.server_now).total_seconds() + 59) // 60))
            self._emit_availability_event(
                EVENT_CLOSING_SOON,
                {
                    "minutes_remaining": mins_rem,
                    "reason": snap.closing_soon_reason or "schedule",
                    "closes_at": snap.next_close_at.isoformat(),
                    "active_rooms": self.engine.active_room_count,
                },
            )
            broadcast = True

        if snap.state_detail == ACCESS_STATE_GRACE_FINISHING:
            # Close idle lobby-only rooms matching scope immediately so no new games can start
            lobby_targets = [
                r.code
                for r in list(self.engine.rooms.values())
                if r.status == ROOM_STATUS_LOBBY
                and (snap.lockdown_scope == LOCKDOWN_SCOPE_ALL or self._is_room_kids(r))
            ]
            for code in lobby_targets:
                await self.async_close_room(
                    code,
                    is_admin=True,
                    reason=snap.custom_closed_message or "QuizRooms is closing now.",
                )
            # Re-evaluate in case closing lobbies left zero in-progress games
            snap = self.get_availability()

        if snap.state_detail == ACCESS_STATE_CLOSED:
            self._cancel_task_safe(self._finale_close_task)
            self._finale_close_task = None
            close_msg = snap.custom_closed_message or "QuizRooms is closed for now."
            if snap.lockdown_scope == LOCKDOWN_SCOPE_ALL:
                if self.engine.rooms or self.stage_room_code or self.tv_state.mode == TV_MODE_FOLLOW:
                    await self.async_close_all_rooms(reason=close_msg)
            elif snap.lockdown_scope == LOCKDOWN_SCOPE_KIDS_ONLY:
                kids_codes = [
                    r.code for r in list(self.engine.rooms.values()) if self._is_room_kids(r)
                ]
                for code in kids_codes:
                    await self.async_close_room(code, is_admin=True, reason=close_msg)
        elif snap.state_detail in (ACCESS_STATE_OPEN, ACCESS_STATE_CLOSING_SOON):
            self._cancel_task_safe(self._finale_close_task)
            self._finale_close_task = None

        sig = (snap.open, snap.state_detail, snap.reason)
        changed = self._last_availability_sig is not None and sig != self._last_availability_sig
        reopened = (
            self._last_availability_sig is not None
            and not self._last_availability_sig[0]
            and snap.open
        )
        self._last_availability_sig = sig

        if changed:
            self._emit_availability_event(
                EVENT_AVAILABILITY_CHANGED,
                {
                    "open": snap.open,
                    "state_detail": snap.state_detail,
                    "reason": snap.reason,
                    "lockdown_scope": snap.lockdown_scope,
                    "next_open_at": snap.next_open_at.isoformat() if snap.next_open_at else None,
                    "next_close_at": snap.next_close_at.isoformat() if snap.next_close_at else None,
                    "daily_minutes_used": snap.daily_minutes_used,
                    "daily_limit_minutes": snap.daily_limit_minutes,
                },
            )

        self._reschedule_boundary_timer(snap)
        self._sync_playtime_tracker()
        if broadcast or changed:
            await self.broadcast_availability_update(include_packs=reopened)
        self.notify_entities()
        return snap

    async def async_update_access_schedule(self, raw_config: dict[str, Any]) -> dict[str, Any]:
        """Validate, apply, persist, and enforce updated Access Schedule settings."""
        updated = self.access_schedule.update_config(raw_config, strict=True)
        self._persist_access_schedule_config()
        self._sync_ha_schedule_listener()
        snap = await self.async_enforce_availability_transition(broadcast=True)
        return {"config": updated, "availability": snap.to_dict()}

    async def async_set_day_schedule(
        self,
        day: str,
        *,
        enabled: bool | None = None,
        windows: Any = None,
    ) -> dict[str, Any]:
        updated = self.access_schedule.set_day_schedule(day, enabled=enabled, windows=windows)
        self._persist_access_schedule_config()
        snap = await self.async_enforce_availability_transition(broadcast=True)
        return {"config": updated, "availability": snap.to_dict()}

    async def async_set_access_override(
        self,
        *,
        mode: str,
        duration_minutes: int | None = None,
        custom_message: str | None = None,
        add_bonus_budget: bool = False,
    ) -> dict[str, Any]:
        runtime = self.access_schedule.set_override(
            mode=mode,
            duration_minutes=duration_minutes,
            custom_message=custom_message,
            add_bonus_budget=add_bonus_budget,
        )
        await self.access_schedule.async_save_runtime(force=True)
        snap = await self.async_enforce_availability_transition(broadcast=True)
        return {"runtime": runtime, "availability": snap.to_dict()}

    async def async_grant_bonus_time(self, minutes: int | None = None) -> dict[str, Any]:
        runtime = self.access_schedule.grant_bonus_time(minutes=minutes)
        await self.access_schedule.async_save_runtime(force=True)
        snap = await self.async_enforce_availability_transition(broadcast=True)
        return {"runtime": runtime, "availability": snap.to_dict()}

    async def async_reset_daily_playtime(self) -> dict[str, Any]:
        runtime = self.access_schedule.reset_daily_playtime()
        await self.access_schedule.async_save_runtime(force=True)
        snap = await self.async_enforce_availability_transition(broadcast=True)
        return {"runtime": runtime, "availability": snap.to_dict()}

    # --- Background lifecycle tasks ---

    def start_background_tasks(self) -> None:
        if self._cleanup_task is None or self._cleanup_task.done():
            self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        self._sync_ha_schedule_listener()
        snap = self.get_availability()
        self._last_availability_sig = (snap.open, snap.state_detail, snap.reason)
        self._reschedule_boundary_timer(snap)
        self._sync_playtime_tracker()

    async def async_shutdown(self) -> None:
        current = asyncio.current_task()
        to_await: list[asyncio.Task[Any]] = []

        def _collect_and_cancel(task: asyncio.Task[Any] | None) -> None:
            if task is not None and not task.done() and task is not current:
                task.cancel()
                to_await.append(task)

        _collect_and_cancel(self._cleanup_task)
        self._cleanup_task = None
        _collect_and_cancel(self._schedule_boundary_task)
        self._schedule_boundary_task = None
        for task in list(self._schedule_event_tasks):
            _collect_and_cancel(task)
        self._schedule_event_tasks.clear()
        _collect_and_cancel(self._playtime_task)
        self._playtime_task = None
        self._flush_elapsed_playtime()
        self._playtime_last_mono = None
        _collect_and_cancel(self._finale_close_task)
        self._finale_close_task = None
        self._unsub_ha_schedule_listener()
        await self.access_schedule.async_save_runtime(force=True)

        for task in list(self._room_timers.values()):
            _collect_and_cancel(task)
        self._room_timers.clear()

        for task in list(self._warning_timers.values()):
            _collect_and_cancel(task)
        self._warning_timers.clear()
        self._last_try_again_event_at.clear()
        self.stage_room_code = None
        _collect_and_cancel(self._stage_auto_return_task)
        self._stage_auto_return_task = None
        self._stage_auto_return_at = None

        if to_await:
            await asyncio.gather(*to_await, return_exceptions=True)

        await self.stage_director.async_shutdown()

        for client in list(self._ws_clients):
            try:
                await client.ws.close()
            except Exception:
                pass
        self._ws_clients.clear()
        self._entity_listeners.clear()
        self.pack_registry.prune_pinned_media(set())
        self.avatar_store.clear()

    def prune_unused_pinned_media(self) -> int:
        """Evict cached pinned media bytes not referenced by any active room."""
        active_ids: set[str] = set()
        for room in self.engine.rooms.values():
            active_ids.update(room.pinned_media.keys())
        return self.pack_registry.prune_pinned_media(active_ids)

    async def _cleanup_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
                expired = self.engine.cleanup_expired_rooms()
                if expired:
                    _LOGGER.info("Auto-expired %d inactive QuizRooms room(s): %s", len(expired), expired)
                    for code in expired:
                        self._cancel_room_timer(code)
                        was_staged = self.stage_room_code == code
                        was_followed = self.tv_state.room_code == code
                        if was_staged:
                            self.stage_room_code = None
                            self._cancel_stage_auto_return()
                        if was_followed:
                            self.tv_state.mode = TV_MODE_OVERVIEW
                            self.tv_state.room_code = None
                        if was_staged or was_followed:
                            self.stage_director.cancel_active_effects()
                            self.stage_director.schedule_restore_lights(0.0)
                            await self.broadcast_tv_mode()
                        await self.broadcast_room_closed(code, reason="Room expired due to inactivity.")
                    self.prune_unused_pinned_media()
                    self._sync_playtime_tracker()
                    await self.broadcast_lobby_and_tv()
                    self.notify_entities()
        except asyncio.CancelledError:
            return

    # --- Per-room question timer management ---

    def _cancel_room_timer(self, code: str) -> None:
        try:
            current = asyncio.current_task()
        except RuntimeError:
            current = None
        task = self._room_timers.pop(code, None)
        if task is not None and not task.done() and task is not current:
            task.cancel()
        warn_task = self._warning_timers.pop(code, None)
        if warn_task is not None and not warn_task.done() and warn_task is not current:
            warn_task.cancel()
        self._last_try_again_event_at.pop(code, None)

    def schedule_room_timer(self, code: str) -> None:
        """Schedule automatic reveal and T-5s countdown warning for the active question."""
        self._cancel_room_timer(code)
        room = self.engine.get_room(code)
        if room is None or room.phase != PHASE_QUESTION or room.paused or room.question_ends_at is None:
            return

        delay = max(0.05, room.question_ends_at - self.engine._now())
        self._room_timers[code] = asyncio.create_task(self._timer_worker(code, delay))

        # Schedule T-minus 5s warning event (LAN-only) if more than 5s remain & not already fired
        if (
            self.is_stage_events_allowed()
            and room.countdown_warning_fired_for_index != room.current_index
            and delay > (COUNTDOWN_WARNING_SECONDS + 0.05)
        ):
            warn_delay = delay - COUNTDOWN_WARNING_SECONDS
            self._warning_timers[code] = asyncio.create_task(
                self._countdown_warning_worker(code, room.current_index, warn_delay)
            )

    async def _countdown_warning_worker(
        self, code: str, expected_index: int, warn_delay: float
    ) -> None:
        try:
            await asyncio.sleep(warn_delay)
            room = self.engine.get_room(code)
            if (
                room is None
                or room.phase != PHASE_QUESTION
                or room.paused
                or room.current_index != expected_index
                or room.countdown_warning_fired_for_index == expected_index
            ):
                return
            room.countdown_warning_fired_for_index = expected_index
            self.emit_phase_changed(
                room,
                sub_event="final_countdown",
                previous_phase=PHASE_QUESTION,
                remaining_seconds=float(COUNTDOWN_WARNING_SECONDS),
            )
        except asyncio.CancelledError:
            return
        except Exception:
            _LOGGER.exception("Error in QuizRooms countdown warning worker for room %s", code)
        finally:
            if self._warning_timers.get(code) is asyncio.current_task():
                self._warning_timers.pop(code, None)

    def schedule_auto_reveal(self, code: str, expected_index: int, delay: float = 1.1) -> None:
        """Schedule a tracked short beat before auto-revealing when all players lock in."""
        self._cancel_room_timer(code)
        self._room_timers[code] = asyncio.create_task(
            self._auto_reveal_worker(code, expected_index, delay)
        )

    async def _auto_reveal_worker(self, code: str, expected_index: int, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
            room = self.engine.get_room(code)
            if (
                room is None
                or room.phase != PHASE_QUESTION
                or room.paused
                or room.current_index != expected_index
            ):
                return
            warn_task = self._warning_timers.pop(code, None)
            if warn_task is not None and not warn_task.done():
                warn_task.cancel()
            room, _summary = self.engine.reveal_current_question(code)
            await self.broadcast_room_state(code)
            await self.broadcast_lobby_and_tv()
            self.notify_entities()
            self.emit_phase_changed(room, sub_event="round_reveal", previous_phase=PHASE_QUESTION)
            if room.settings.kids_mode and room.settings.kids_auto_advance:
                self.schedule_kids_auto_advance(code, room.current_index)
        except asyncio.CancelledError:
            return
        except Exception:
            _LOGGER.exception("Error in QuizRooms auto-reveal worker for room %s", code)
        finally:
            if self._room_timers.get(code) is asyncio.current_task():
                self._room_timers.pop(code, None)

    def schedule_kids_auto_advance(
        self,
        code: str,
        expected_index: int,
        delay: float | None = None,
    ) -> None:
        """Schedule automatic Reveal -> Next Question/Finale advance in Kids Auto-Advance mode."""
        effective_delay = KIDS_AUTO_ADVANCE_DELAY_SECONDS if delay is None else delay
        self._cancel_room_timer(code)
        self._room_timers[code] = asyncio.create_task(
            self._kids_auto_advance_worker(code, expected_index, effective_delay)
        )

    async def _kids_auto_advance_worker(
        self, code: str, expected_index: int, delay: float
    ) -> None:
        try:
            await asyncio.sleep(delay)
            room = self.engine.get_room(code)
            if (
                room is None
                or room.phase != PHASE_REVEAL
                or room.paused
                or room.current_index != expected_index
                or not (room.settings.kids_mode and room.settings.kids_auto_advance)
            ):
                return
            await self.async_next_step(code, is_admin=True)
        except asyncio.CancelledError:
            return
        except Exception:
            _LOGGER.exception("Error in QuizRooms kids auto-advance worker for room %s", code)
        finally:
            if self._room_timers.get(code) is asyncio.current_task():
                self._room_timers.pop(code, None)

    async def _timer_worker(self, code: str, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
            room = self.engine.get_room(code)
            if room is None or room.phase != PHASE_QUESTION or room.paused:
                return
            warn_task = self._warning_timers.pop(code, None)
            if warn_task is not None and not warn_task.done():
                warn_task.cancel()
            room, _summary = self.engine.reveal_current_question(code)
            await self.broadcast_room_state(code)
            await self.broadcast_lobby_and_tv()
            self.notify_entities()
            self.emit_phase_changed(room, sub_event="round_reveal", previous_phase=PHASE_QUESTION)
            if room.settings.kids_mode and room.settings.kids_auto_advance:
                self.schedule_kids_auto_advance(code, room.current_index)
        except asyncio.CancelledError:
            return
        except Exception:
            _LOGGER.exception("Error in QuizRooms timer worker for room %s", code)
        finally:
            if self._room_timers.get(code) is asyncio.current_task():
                self._room_timers.pop(code, None)

    # --- WebSocket registration & broadcasting ---

    def can_accept_ws(self, client_ip: str | None = None) -> bool:
        """Return True if global and per-IP WebSocket connection caps allow a new socket."""
        if len(self._ws_clients) >= MAX_WS_CLIENTS:
            return False
        if client_ip:
            same_ip = sum(1 for c in self._ws_clients if c.client_ip == client_ip)
            if same_ip >= MAX_WS_CLIENTS_PER_IP:
                return False
        return True

    def register_ws(self, client: WSClient) -> None:
        self._ws_clients.add(client)

    async def unregister_ws(self, client: WSClient) -> None:
        self._ws_clients.discard(client)
        if client.role == "room" and client.room_code and client.session_token:
            # Only mark disconnected if no other active socket holds this session in this room
            still_connected = any(
                c.role == "room"
                and c.room_code == client.room_code
                and c.session_token == client.session_token
                for c in self._ws_clients
            )
            if not still_connected:
                room = self.engine.set_player_connected(
                    client.room_code, client.session_token, False
                )
                if room is not None:
                    await self.broadcast_room_state(client.room_code)
                    await self.broadcast_lobby_and_tv()
                    self.notify_entities()

    async def _safe_send(self, client: WSClient, payload: dict[str, Any]) -> None:
        try:
            await asyncio.wait_for(client.ws.send_json(payload), timeout=WS_SEND_TIMEOUT_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception:
            self._ws_clients.discard(client)
            close_fn = getattr(client.ws, "close", None)
            if callable(close_fn):
                try:
                    res = close_fn()
                    if asyncio.iscoroutine(res):
                        close_task = asyncio.create_task(res)
                        close_task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
                except Exception:
                    pass

    async def broadcast_room_state(self, code: str) -> None:
        """Push tailored room_state messages to players in room and TVs following it."""
        room = self.engine.get_room(code)
        if room is None:
            return

        tasks = []
        tv_state_payload = {
            "type": "room_state",
            "room": self.engine.serialize_room_state(room, for_session_token=None),
        }
        for client in list(self._ws_clients):
            if client.role == "room" and client.room_code == code:
                payload = {
                    "type": "room_state",
                    "room": self.engine.serialize_room_state(
                        room, for_session_token=client.session_token
                    ),
                }
                tasks.append(self._safe_send(client, payload))
            elif (
                client.role == "tv"
                and self.tv_state.mode == TV_MODE_FOLLOW
                and self.tv_state.room_code == code
            ):
                tasks.append(self._safe_send(client, tv_state_payload))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def broadcast_room_closed(self, code: str, *, reason: str = "Room closed.") -> None:
        """Notify all clients inside or following a closed room."""
        payload = {"type": "room_closed", "code": code, "reason": reason}
        tasks = []
        for client in list(self._ws_clients):
            if (client.role == "room" and client.room_code == code) or (
                client.role == "tv" and self.tv_state.room_code == code
            ):
                tasks.append(self._safe_send(client, payload))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def broadcast_lobby_and_tv(self, *, include_packs: bool = False) -> None:
        """Broadcast open public rooms, capacity, and live global avatar availability.

        To keep Smart TV browsers snappy, omits the ~25 KB pack catalog on routine room
        updates (sending it only when packs are imported, deleted, or reloaded) and skips
        pushing `lobby_update` to TV clients currently in Follow mode.
        """
        lobby_payload: dict[str, Any] = {
            "type": "lobby_update",
            "lobby": self.serialize_public_lobby_filtered(),
            "avatars": list_preset_catalog(self.engine.get_taken_preset_avatars()),
            "availability": self.serialize_availability(),
        }
        if include_packs:
            lobby_payload["packs"] = [p.to_summary() for p in self.pack_registry.list_packs()]

        tv_in_follow = self.tv_state.mode == TV_MODE_FOLLOW and bool(self.tv_state.room_code)
        tasks = [
            self._safe_send(client, lobby_payload)
            for client in list(self._ws_clients)
            if client.role == "lobby" or (client.role == "tv" and not tv_in_follow)
        ]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def broadcast_tv_mode(self) -> None:
        """Push TV mode/room/theme changes to all connected TV displays."""
        followed_room = (
            self.engine.get_room(self.tv_state.room_code)
            if self.tv_state.mode == TV_MODE_FOLLOW and self.tv_state.room_code
            else None
        )
        payload = {
            "type": "tv_mode_changed",
            "tv": self.serialize_tv_state(),
            "room": (
                self.engine.serialize_room_state(followed_room, for_session_token=None)
                if followed_room is not None
                else None
            ),
            "lobby": self.serialize_public_lobby_filtered(),
            "availability": self.serialize_availability(),
        }
        tasks = [
            self._safe_send(client, payload)
            for client in list(self._ws_clients)
            if client.role == "tv"
        ]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    # --- High-level coordinated actions (called by WS, Admin API, and HA services) ---

    async def async_set_max_rooms(self, value: int) -> int:
        new_val = self.engine.set_max_rooms(value)
        if self._entry is not None:
            config_entries = getattr(self.hass, "config_entries", None)
            updater = getattr(config_entries, "async_update_entry", None) if config_entries else None
            if callable(updater):
                new_options = dict(getattr(self._entry, "options", {}) or {})
                new_options[CONF_MAX_ROOMS] = int(new_val)
                self._persisting_options = True
                try:
                    updater(self._entry, options=new_options)
                finally:
                    self._persisting_options = False
        await self.broadcast_lobby_and_tv()
        self.notify_entities()
        return new_val

    async def async_set_tv_mode(
        self,
        *,
        mode: str,
        room_code: str | None = None,
        theme: str | None = None,
        is_admin: bool = False,
    ) -> dict[str, Any]:
        clean_mode = (mode or TV_MODE_OVERVIEW).strip().lower()
        if clean_mode not in ALLOWED_TV_MODES:
            raise EngineError("invalid_tv_mode", f"TV mode must be one of {ALLOWED_TV_MODES}.")

        target_code: str | None = None
        if clean_mode == TV_MODE_OVERVIEW:
            if (
                not is_admin
                and self.stage_room_code is not None
                and not self.stage_director.config.allow_tv_overview_while_staged
            ):
                raise EngineError(
                    "forbidden",
                    "Switching the TV to Overview is locked by the administrator while a Stage Room is active.",
                    status_code=403,
                )
        elif clean_mode == TV_MODE_FOLLOW:
            if not room_code:
                raise EngineError("missing_room_code", "room_code is required for Follow mode.")
            room = self.engine.get_room(room_code)
            if room is None:
                raise EngineError("room_not_found", f"Room '{room_code}' was not found.", status_code=404)
            if not is_admin and self.stage_room_code is not None and room.code != self.stage_room_code:
                raise EngineError(
                    "forbidden",
                    "While Stage Effects are armed on a room, only that room can be followed on TV.",
                    status_code=403,
                )
            if (
                not is_admin
                and room.settings.visibility != VISIBILITY_PUBLIC
                and room.code != self.stage_room_code
            ):
                raise EngineError(
                    "forbidden",
                    "Private rooms can only be followed on TV by a Home Assistant administrator.",
                    status_code=403,
                )
            target_code = room.code

        if theme is not None and theme != "":
            clean_theme = theme.strip().lower()
            if clean_theme not in ALLOWED_THEMES:
                raise EngineError("invalid_theme", f"Theme must be one of {ALLOWED_THEMES}.")
            self.tv_state.theme = clean_theme

        prev_mode = self.tv_state.mode
        prev_code = self.tv_state.room_code

        self.tv_state.mode = clean_mode
        self.tv_state.room_code = target_code
        if clean_mode == TV_MODE_FOLLOW:
            self._cancel_stage_auto_return()
            if prev_mode == TV_MODE_FOLLOW and target_code != prev_code and prev_code == self.stage_room_code:
                self.stage_director.cancel_active_effects()
                self.stage_director.schedule_restore_lights(0.0)
        else:
            if prev_mode == TV_MODE_FOLLOW:
                if (
                    self.stage_room_code is None
                    or prev_code != self.stage_room_code
                    or self.stage_director.config.suspend_on_tv_overview
                ):
                    self.stage_director.cancel_active_effects()
                    self.stage_director.schedule_restore_lights(0.0)
            if (
                self.stage_room_code is not None
                and (
                    prev_mode != TV_MODE_OVERVIEW
                    or self._stage_auto_return_task is None
                    or self._stage_auto_return_task.done()
                )
            ):
                self._schedule_stage_auto_return()
        await self.broadcast_tv_mode()
        self.notify_entities()
        return self.serialize_tv_state()

    async def async_close_all_rooms(
        self,
        *,
        reason: str = "All rooms closed via Home Assistant.",
    ) -> int:
        """Close all active rooms, disarm Stage Effects, reset TV to Overview, and restore lights."""
        codes = list(self.engine.rooms.keys())
        for code in codes:
            self._cancel_room_timer(code)
            try:
                self.engine.close_room(code, is_admin=True)
            except Exception:
                pass
        had_stage_or_follow = bool(self.stage_room_code or self.tv_state.mode == TV_MODE_FOLLOW)
        self.stage_room_code = None
        self._cancel_stage_auto_return()
        self.tv_state.mode = TV_MODE_OVERVIEW
        self.tv_state.room_code = None
        self.stage_director.cancel_active_effects()
        await self.stage_director.async_restore_lights()
        self.prune_unused_pinned_media()
        if had_stage_or_follow or codes:
            await self.broadcast_tv_mode()
        for code in codes:
            await self.broadcast_room_closed(code, reason=reason)
        await self.broadcast_lobby_and_tv()
        self._sync_playtime_tracker()
        self.notify_entities()
        return len(codes)

    async def async_close_room(
        self,
        code: str,
        *,
        host_token: str | None = None,
        is_admin: bool = False,
        reason: str = "Room was closed.",
    ) -> None:
        norm_code = (code or "").strip().upper()
        was_followed = self.tv_state.room_code == norm_code
        was_staged = self.stage_room_code == norm_code
        self.engine.close_room(norm_code, host_token=host_token, is_admin=is_admin)
        self._cancel_room_timer(norm_code)
        self.prune_unused_pinned_media()
        if was_staged:
            self.stage_room_code = None
            self._cancel_stage_auto_return()
        if was_followed:
            self.tv_state.mode = TV_MODE_OVERVIEW
            self.tv_state.room_code = None
        if was_followed or was_staged:
            self.stage_director.cancel_active_effects()
            self.stage_director.schedule_restore_lights(0.0)
            await self.broadcast_tv_mode()
        await self.broadcast_room_closed(norm_code, reason=reason)
        await self.broadcast_lobby_and_tv()
        self._sync_playtime_tracker()
        self.notify_entities()

    async def async_pause_room(
        self,
        code: str,
        *,
        paused: bool | None = None,
        host_token: str | None = None,
        is_admin: bool = False,
    ) -> None:
        room = self.engine.pause_room(
            code, paused=paused, host_token=host_token, is_admin=is_admin
        )
        if room.paused:
            self._cancel_room_timer(room.code)
        elif room.phase == PHASE_QUESTION:
            self.schedule_room_timer(room.code)
        self._sync_playtime_tracker()
        await self.broadcast_room_state(room.code)
        await self.broadcast_lobby_and_tv()
        self.notify_entities()
        self.emit_phase_changed(
            room,
            sub_event="paused" if room.paused else "resumed",
            previous_phase=room.phase,
        )

    async def async_start_game(
        self,
        code: str,
        *,
        host_token: str | None = None,
        is_admin: bool = False,
    ) -> Any:
        """Start a room and pin snapshot media bytes off the event loop."""
        room = self.engine.start_game(
            code, host_token=host_token, is_admin=is_admin, pin_media=False
        )
        needed_media = {q.media_id for q in room.questions if q.media_id}
        for q in room.questions:
            needed_media.update(mid for mid in q.choice_media_ids if mid)
        if needed_media:
            pinned = await self.async_run_in_executor(
                self.pack_registry.pin_media_for_room, needed_media
            )
            # Room could have been closed by an admin while pinning media off-thread
            if self.engine.get_room(room.code) is not room:
                self.prune_unused_pinned_media()
                return room
            room.pinned_media = pinned
        self.schedule_room_timer(room.code)
        if (
            self.access_schedule.config.lockdown_scope != LOCKDOWN_SCOPE_KIDS_ONLY
            or self._is_room_kids(room)
        ):
            self.access_schedule.record_game_started()
        self._sync_playtime_tracker()
        await self.broadcast_room_state(room.code)
        await self.broadcast_lobby_and_tv()
        self.notify_entities()
        self.emit_phase_changed(room, sub_event="round_start", previous_phase=PHASE_LOBBY)
        return room

    async def async_next_step(
        self,
        code: str,
        *,
        host_token: str | None = None,
        is_admin: bool = False,
    ) -> Any:
        """Advance Question -> Reveal, or Reveal -> Next Question / Finale, and emit HA events."""
        existing = self.engine.get_room(code)
        prev_phase = existing.phase if existing is not None else None
        room = self.engine.next_step(code, host_token=host_token, is_admin=is_admin)
        if room.phase == PHASE_QUESTION:
            self.schedule_room_timer(room.code)
        else:
            self._cancel_room_timer(room.code)
            if room.phase == PHASE_FINALE:
                self.prune_unused_pinned_media()
        await self.broadcast_room_state(room.code)
        await self.broadcast_lobby_and_tv()
        self.notify_entities()

        if room.phase == PHASE_REVEAL:
            self.emit_phase_changed(room, sub_event="round_reveal", previous_phase=prev_phase)
            if room.settings.kids_mode and room.settings.kids_auto_advance:
                self.schedule_kids_auto_advance(room.code, room.current_index)
        elif room.phase == PHASE_QUESTION:
            self.emit_phase_changed(room, sub_event="round_start", previous_phase=prev_phase)
        elif room.phase == PHASE_FINALE:
            self.emit_finale(room)
            self._sync_playtime_tracker()
            # If we were in grace_finishing waiting for the last game to reach finale,
            # give players a short celebration beat on the podium then close cleanly.
            kids_only = self.access_schedule.config.lockdown_scope == LOCKDOWN_SCOPE_KIDS_ONLY
            if (
                self.access_schedule._grace_deadline is not None
                and not self.has_in_progress_games(kids_only=kids_only)
            ):
                self._schedule_finale_grace_close()
        return room

    async def async_play_again(
        self,
        code: str,
        *,
        host_token: str | None = None,
        is_admin: bool = False,
    ) -> Any:
        """Reset a finished room back to Lobby, cancel timers, and notify HA Event Bus."""
        existing = self.engine.get_room(code)
        prev_phase = existing.phase if existing is not None else None
        room = self.engine.play_again(code, host_token=host_token, is_admin=is_admin)
        self._cancel_room_timer(room.code)
        self.prune_unused_pinned_media()
        await self.broadcast_room_state(room.code)
        await self.broadcast_lobby_and_tv()
        self.notify_entities()
        self.emit_phase_changed(room, sub_event="play_again", previous_phase=prev_phase)
        return room

    async def async_reload_packs(self) -> list[dict[str, Any]]:
        packs = await self.async_run_in_executor(self.pack_registry.reload)
        self.prune_unused_pinned_media()
        await self.broadcast_lobby_and_tv(include_packs=True)
        self.notify_entities()
        return [p.to_summary() for p in packs]
