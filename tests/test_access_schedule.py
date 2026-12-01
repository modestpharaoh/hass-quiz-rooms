"""Comprehensive unit, security, HTTP/WS enforcement, and memory-leak tests for Access Schedule."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.quizrooms import async_setup_entry, async_unload_entry
from custom_components.quizrooms.config_flow import QuizRoomsOptionsFlow
from custom_components.quizrooms.access_schedule import (
    AccessDeniedError,
    AccessScheduleError,
    AccessScheduleManager,
    discover_ha_schedules,
    sanitize_closed_message,
)
from custom_components.quizrooms.const import (
    ACCESS_STATE_CLOSED,
    ACCESS_STATE_CLOSING_SOON,
    ACCESS_STATE_GRACE_FINISHING,
    ACCESS_STATE_OPEN,
    CONF_ACCESS_SCHEDULE,
    CONF_ALLOWED_SUBNETS,
    CONF_ALLOW_EXTERNAL_ACCESS,
    CONF_CUSTOM_LAN_BASE_URL,
    CONF_STAGE_EFFECTS,
    DOMAIN,
    EVENT_AVAILABILITY_CHANGED,
    EVENT_CLOSING_SOON,
    LOCKDOWN_SCOPE_KIDS_ONLY,
    SERVICE_CONFIGURE_ACCESS,
    SERVICE_CREATE_ROOM,
    SERVICE_SET_ACCESS_OVERRIDE,
    SERVICE_SET_DAY_SCHEDULE,
    TV_MODE_OVERVIEW,
)
from custom_components.quizrooms.coordinator import QuizRoomsCoordinator, WSClient
from custom_components.quizrooms.views import (
    QuizRoomsAdminScheduleOverrideView,
    QuizRoomsAdminScheduleView,
    QuizRoomsAdminStateView,
    QuizRoomsPublicAvatarUploadView,
    QuizRoomsPublicBootstrapView,
    QuizRoomsPublicTVModeView,
    QuizRoomsWebSocketView,
)
from tests.conftest import FakeRequest
from tests.test_ha_entities_and_services import (
    _FakeEntry,
    _FakeHass,
    _FakeState,
    _collect_all_entities,
)


class _MutableClock:
    def __init__(self, dt: datetime) -> None:
        self.current = dt

    def __call__(self) -> datetime:
        return self.current

    def advance(self, **kwargs: Any) -> datetime:
        self.current = self.current + timedelta(**kwargs)
        return self.current


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.closed = False

    async def send_json(self, payload: dict[str, Any]) -> None:
        self.sent.append(payload)

    async def close(self) -> None:
        self.closed = True


class _FakeJsonRequest(FakeRequest):
    def __init__(self, payload: dict[str, Any], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._raw = json.dumps(payload).encode("utf-8")
        self.content_type = "application/json"
        self.content_length = len(self._raw)

    async def read(self) -> bytes:
        return self._raw

    @property
    def content(self) -> Any:
        raw = self._raw

        class _Reader:
            def __init__(self) -> None:
                self._done = False

            async def iter_chunked(self, _n: int):
                if not self._done:
                    self._done = True
                    yield raw

        return _Reader()


def test_weekly_schedule_windows_precedence_and_midnight_rollover() -> None:
    """Verify multi-window merging, week wrap-around, precedence rules, and daily budget rollover."""
    tz = timezone(timedelta(hours=2))
    # Monday 2026-11-30 15:56 (4 minutes before 16:00 open)
    clock = _MutableClock(datetime(2026, 11, 30, 15, 56, tzinfo=tz))
    mgr = AccessScheduleManager(None, now_fn=clock)

    # Default out-of-the-box: enabled=True, schedule_enabled=False -> Open
    snap = mgr.evaluate()
    assert snap.open is True
    assert snap.state_detail == ACCESS_STATE_OPEN

    # Enable weekly schedule with 2 windows on Monday (overlapping windows merge cleanly), Tuesday disabled
    mgr.update_config(
        {
            "schedule_enabled": True,
            "closing_warning_minutes": 5,
            "weekly": {
                "mon": {
                    "enabled": True,
                    "windows": [
                        {"start": "16:00", "end": "17:30"},
                        {"start": "17:00", "end": "18:00"},  # overlaps -> merges to 16:00-18:00
                        {"start": "20:00", "end": "24:00"},
                    ],
                },
                "tue": {"enabled": False, "windows": [{"start": "16:00", "end": "19:00"}]},
                "wed": {"enabled": True, "windows": [{"start": "16:00", "end": "18:00"}]},
            },
        }
    )
    assert len(mgr.config.weekly["mon"].windows) == 2
    assert mgr.config.weekly["mon"].windows[0].start == "16:00"
    assert mgr.config.weekly["mon"].windows[0].end == "18:00"

    # At Mon 15:56 -> closed, reopens today at 16:00
    snap = mgr.evaluate()
    assert snap.open is False
    assert snap.reason == "outside_schedule"
    assert snap.next_open_at == datetime(2026, 11, 30, 16, 0, tzinfo=tz)

    # At Mon 16:30 -> open, closes at 18:00
    clock.current = datetime(2026, 11, 30, 16, 30, tzinfo=tz)
    snap = mgr.evaluate()
    assert snap.open is True
    assert snap.state_detail == ACCESS_STATE_OPEN
    assert snap.next_close_at == datetime(2026, 11, 30, 18, 0, tzinfo=tz)

    # At Mon 17:56 (4m left, warning=5m) -> closing_soon (still open!)
    clock.current = datetime(2026, 11, 30, 17, 56, tzinfo=tz)
    snap = mgr.evaluate()
    assert snap.open is True
    assert snap.state_detail == ACCESS_STATE_CLOSING_SOON
    assert mgr.should_fire_closing_soon(snap) is True
    assert mgr.should_fire_closing_soon(snap) is False  # fired only once per cycle

    # At Tue 10:00 (Tuesday locked all day) -> closed, skips Tuesday and reopens Wed 16:00
    clock.current = datetime(2026, 12, 1, 10, 0, tzinfo=tz)
    snap = mgr.evaluate()
    assert snap.open is False
    assert snap.next_open_at == datetime(2026, 12, 2, 16, 0, tzinfo=tz)

    # Parent grants +30m bonus pass on locked Tuesday -> opens immediately (override_open)
    mgr.grant_bonus_time(minutes=30)
    snap = mgr.evaluate()
    assert snap.open is True
    assert snap.reason == "override_open"
    assert snap.override_until == datetime(2026, 12, 1, 10, 30, tzinfo=tz)

    # Master Switch OFF has highest precedence — overrides even active bonus pass!
    mgr.update_config({"enabled": False})
    snap = mgr.evaluate()
    assert snap.open is False
    assert snap.reason == "manual_disabled"

    # Re-enable Master Switch -> bonus pass resumes until 10:30, then auto-expires at 10:31
    mgr.update_config({"enabled": True})
    assert mgr.evaluate().open is True
    clock.advance(minutes=31)
    snap = mgr.evaluate()
    assert snap.open is False
    assert snap.override_mode == "none"

    # Daily playtime limit + midnight rollover
    clock.current = datetime(2026, 12, 2, 16, 10, tzinfo=tz)  # Wed inside open window
    mgr.update_config({"daily_limit_minutes": 30})
    mgr.record_playtime_seconds(30 * 60)
    snap = mgr.evaluate()
    assert snap.open is False
    assert snap.reason == "daily_limit_reached"
    # Reopens on Thursday's window (never today since daily budget is exhausted)
    assert snap.next_open_at is not None and snap.next_open_at.date() == datetime(2026, 12, 3, tzinfo=tz).date()

    # Rollover to Thursday -> daily playtime resets automatically to 0
    clock.current = datetime(2026, 12, 3, 16, 15, tzinfo=tz)
    snap = mgr.evaluate()
    assert snap.open is True
    assert snap.daily_minutes_used == 0


def test_graceful_closing_finish_current_game_vs_immediate_and_kids_only_scope(tmp_path: Path) -> None:
    """Verify finish_current_game grace period, lobby cleanup, immediate close, and kids_only scope."""
    hass = _FakeHass(tmp_path)
    fired_events: list[tuple[str, dict[str, Any]]] = []
    hass.bus = SimpleNamespace(async_fire=lambda name, data: fired_events.append((name, dict(data))))

    tz = timezone.utc
    clock = _MutableClock(datetime(2026, 11, 30, 17, 56, tzinfo=tz))  # Mon 17:56

    async def run() -> None:
        entry = _FakeEntry()
        assert await async_setup_entry(hass, entry) is True
        coord: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
        coord.access_schedule._now_fn = clock

        # Configure Mon open 16:00-18:00 with finish_current_game + 5m warning + 15m grace
        await coord.async_update_access_schedule(
            {
                "schedule_enabled": True,
                "closing_policy": "finish_current_game",
                "closing_warning_minutes": 5,
                "grace_max_minutes": 15,
                "weekly": {"mon": {"enabled": True, "windows": [{"start": "16:00", "end": "18:00"}]}},
            }
        )
        # Should have fired quizrooms_closing_soon once
        assert any(ev == EVENT_CLOSING_SOON for ev, _ in fired_events)

        # Create 2 rooms: one started (in_progress), one still in lobby
        r_active, _s1, ht1 = coord.engine.create_room(
            host_session_token="h1", host_nickname="Host1", pack_ids=["general_knowledge_en"], round_count=5
        )
        r_lobby, _s2, _ht2 = coord.engine.create_room(
            host_session_token="h2", host_nickname="Host2", pack_ids=["general_knowledge_en"], round_count=5
        )
        await coord.async_start_game(r_active.code, host_token=ht1)
        assert coord.access_schedule.runtime.games_played_today == 1

        # Advance to 18:01 (past close) -> enters grace_finishing:
        # idle lobby room is closed immediately, active game continues!
        clock.current = datetime(2026, 11, 30, 18, 1, tzinfo=tz)
        snap = await coord.async_enforce_availability_transition(broadcast=True)
        assert snap.state_detail == ACCESS_STATE_GRACE_FINISHING
        assert coord.engine.get_room(r_lobby.code) is None
        assert coord.engine.get_room(r_active.code) is not None

        # During grace_finishing: creating new room or rematch is blocked, but answering in active room works
        with pytest.raises(AccessDeniedError) as exc:
            coord.enforce_public_action("create_room", pack_ids=["general_knowledge_en"])
        assert exc.value.code == "quizrooms_closing"
        coord.enforce_public_action("submit_answer", room_code=r_active.code)

        # Advance past 15m grace deadline (18:17) -> hard-closes active game & transitions to closed
        clock.current = datetime(2026, 11, 30, 18, 17, tzinfo=tz)
        snap = await coord.async_enforce_availability_transition(broadcast=True)
        assert snap.state_detail == ACCESS_STATE_CLOSED
        assert coord.engine.active_room_count == 0
        assert any(ev == EVENT_AVAILABILITY_CHANGED and not payload["open"] for ev, payload in fired_events)

        # Switch lockdown_scope to kids_only -> general trivia is allowed, Kids Mode & kids packs are blocked!
        await coord.async_update_access_schedule({"lockdown_scope": LOCKDOWN_SCOPE_KIDS_ONLY})
        coord.enforce_public_action("create_room", kids_mode=False, pack_ids=["general_knowledge_en"])
        with pytest.raises(AccessDeniedError) as exc_kids:
            coord.enforce_public_action("create_room", kids_mode=True, pack_ids=["general_knowledge_en"])
        assert exc_kids.value.code == "quizrooms_closed"
        with pytest.raises(AccessDeniedError):
            coord.enforce_public_action("create_room", kids_mode=False, pack_ids=["kids_animals_en"])

        # Security check: LAN-only event invariant — External Access suppresses availability events
        fired_events.clear()
        coord.apply_options({CONF_ALLOW_EXTERNAL_ACCESS: True})
        await coord.async_update_access_schedule({"enabled": False})
        assert fired_events == []

        await async_unload_entry(hass, entry)

    asyncio.run(run())


def test_http_ws_enforcement_admin_apis_and_ha_schedule_persistence(tmp_path: Path) -> None:
    """Verify 423 Locked HTTP/WS blocks, zero room leakage, Admin auth, HA schedule.* tracking, and Store persistence."""
    tz = timezone.utc
    states = {
        "schedule.kids_quiz_hours": _FakeState(
            "schedule.kids_quiz_hours",
            "off",
            {
                "friendly_name": "Kids Quiz Hours",
                "next_event": datetime(2026, 12, 1, 16, 0, tzinfo=tz).isoformat(),
            },
        ),
    }
    hass = _FakeHass(tmp_path, states=states)

    async def run() -> None:
        entry = _FakeEntry()
        assert await async_setup_entry(hass, entry) is True
        coord: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
        assert len(discover_ha_schedules(hass)) == 1

        # Create a room & arm Stage while open
        await coord.async_update_stage_config({"enabled": True})
        room, _s, _ht = coord.engine.create_room(
            host_session_token="h1", host_nickname="Host", pack_ids=["general_knowledge_en"]
        )
        await coord.async_set_stage_room(room.code)

        # Attach a fake WS client to observe availability_update broadcasts & WS command blocks
        ws = _FakeWS()
        client = WSClient(ws=ws, role="lobby", client_ip="192.168.1.50")
        coord.register_ws(client)

        # Switch to HA schedule.* helper (currently "off") -> closes room, disarms Stage, broadcasts availability_update
        await coord.async_update_access_schedule(
            {
                "schedule_enabled": True,
                "schedule_source": "ha_schedule",
                "ha_schedule_entity": "schedule.kids_quiz_hours",
                "custom_closed_message": "<b>Homework\x00\n time!</b>",
            }
        )
        assert coord.engine.active_room_count == 0
        assert coord.stage_room_code is None
        assert coord.tv_state.mode == TV_MODE_OVERVIEW
        assert len(hass.data.get("_state_change_listeners", [])) == 1
        assert any(m.get("type") == "availability_update" and not m["availability"]["open"] for m in ws.sent)
        assert "\x00" not in coord.access_schedule.config.custom_closed_message

        # Public bootstrap returns availability and zero rooms
        boot_resp = await QuizRoomsPublicBootstrapView(coord).get(FakeRequest(path="/quizrooms/api/public/bootstrap"))
        assert boot_resp.status == 200
        boot_data = json.loads(boot_resp.text)
        assert boot_data["availability"]["open"] is False
        assert boot_data["lobby"]["rooms"] == []
        assert boot_data["lobby"]["can_create_room"] is False

        # Public avatar upload and public TV mode return HTTP 423 Locked when closed
        av_resp = await QuizRoomsPublicAvatarUploadView(coord).post(FakeRequest(path="/quizrooms/api/public/avatar"))
        assert av_resp.status == 423
        tv_resp = await QuizRoomsPublicTVModeView(coord).post(
            _FakeJsonRequest({"mode": "overview"}, path="/quizrooms/api/public/tv_mode")
        )
        assert tv_resp.status == 423

        # WebSocket mutating commands are blocked with quizrooms_closed
        ws_view = QuizRoomsWebSocketView(coord)
        ws.sent.clear()
        await ws_view._handle_message(
            client,
            json.dumps({"type": "create_room", "nickname": "Kid", "pack_ids": ["general_knowledge_en"]}),
        )
        assert ws.sent[-1]["type"] == "error"
        assert ws.sent[-1]["code"] == "quizrooms_closed"
        assert coord.engine.active_room_count == 0

        # HA Service create_room respects closed state unless bypass_schedule=True
        with pytest.raises(HomeAssistantError):
            await hass.services.invoke(SERVICE_CREATE_ROOM, {"pack_ids": ["general_knowledge_en"]})
        bypassed = await hass.services.invoke(
            SERVICE_CREATE_ROOM, {"pack_ids": ["general_knowledge_en"], "bypass_schedule": True}
        )
        assert bypassed["room_code"]

        # Admin Schedule API rejects non-admin users (403) and accepts HA Admins
        non_admin_user = SimpleNamespace(is_admin=False)
        admin_user = SimpleNamespace(is_admin=True)
        sched_view = QuizRoomsAdminScheduleView(coord)
        denied = await sched_view.post(
            _FakeJsonRequest({"enabled": True}, path="/quizrooms/api/admin/schedule", hass_user=non_admin_user)
        )
        assert denied.status == 403

        # Admin state exposes access_schedule + discovered ha_schedules
        st_resp = await QuizRoomsAdminStateView(coord).get(
            FakeRequest(path="/quizrooms/api/admin/state", hass_user=admin_user)
        )
        assert st_resp.status == 200
        st_data = json.loads(st_resp.text)
        assert "access_schedule" in st_data
        assert len(st_data["access_schedule"]["ha_schedules"]) == 1

        # Admin override grants +30m bonus -> reopens & persists runtime into Store
        ov_view = QuizRoomsAdminScheduleOverrideView(coord)
        ov_resp = await ov_view.post(
            _FakeJsonRequest(
                {"action": "grant_bonus", "minutes": 30},
                path="/quizrooms/api/admin/schedule/override",
                hass_user=admin_user,
            )
        )
        assert ov_resp.status == 200
        assert coord.get_availability().open is True

        # Record 20m playtime, unload (flushes Store), and reload -> playtime survives restart!
        coord.access_schedule.record_playtime_seconds(20 * 60)
        assert await async_unload_entry(hass, entry) is True
        # Zero leaked HA schedule listeners or background tasks after unload!
        assert hass.data.get("_state_change_listeners", []) == []
        assert coord._schedule_boundary_task is None
        assert coord._playtime_task is None
        assert coord._finale_close_task is None
        assert coord._ha_schedule_unsub is None

        # Re-setup on same hass (with persisted options & Store)
        assert await async_setup_entry(hass, entry) is True
        coord2: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
        assert coord2.access_schedule.runtime.playtime_seconds >= 1200.0
        assert coord2.access_schedule.runtime.bonus_minutes_today == 30
        assert await async_unload_entry(hass, entry) is True

    asyncio.run(run())


def test_access_entities_services_and_input_validation_hardening(tmp_path: Path) -> None:
    """Verify read-only access sensors, admin-only configure_access/set_day_schedule/set_access_override, and strict input validation."""
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        assert await async_setup_entry(hass, entry) is True
        coord: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
        ents = await _collect_all_entities(hass, entry)

        bs_open = ents["binary_sensor.quizrooms_open"]
        bs_master = ents["binary_sensor.quizrooms_master_enabled"]
        bs_sched = ents["binary_sensor.quizrooms_schedule_enabled"]
        sens_playtime = ents["sensor.quizrooms_daily_playtime"]
        sens_next = ents["sensor.quizrooms_next_schedule_change"]

        assert bs_master.is_on is True
        assert bs_open.is_on is True
        assert bs_sched.is_on is False
        assert sens_playtime.native_value == 0

        # Toggle master OFF via admin action -> binary_sensor.quizrooms_open & master_enabled turn OFF
        await hass.services.invoke(SERVICE_CONFIGURE_ACCESS, {"enabled": False})
        assert bs_master.is_on is False
        assert bs_open.is_on is False
        assert bs_open.extra_state_attributes["reason"] == "manual_disabled"
        await hass.services.invoke(SERVICE_CONFIGURE_ACCESS, {"enabled": True})
        assert bs_master.is_on is True
        assert bs_open.is_on is True

        # Tune schedule config via admin actions and verify read-only sensors reflect updates
        await hass.services.invoke(
            SERVICE_CONFIGURE_ACCESS,
            {
                "schedule_enabled": True,
                "daily_limit_minutes": 45,
                "closing_policy": "close_immediately",
                "lockdown_scope": "kids_only",
                "schedule_source": "weekly",
            },
        )
        await hass.services.invoke(SERVICE_SET_DAY_SCHEDULE, {"day": "mon", "enabled": False})
        assert bs_sched.is_on is True
        assert bs_sched.extra_state_attributes["weekly"]["mon"]["enabled"] is False
        assert bs_sched.extra_state_attributes["daily_limit_minutes"] == 45
        assert bs_sched.extra_state_attributes["closing_policy"] == "close_immediately"
        assert bs_sched.extra_state_attributes["lockdown_scope"] == "kids_only"
        assert sens_next.extra_state_attributes["state_detail"] in (
            ACCESS_STATE_OPEN,
            ACCESS_STATE_CLOSING_SOON,
            ACCESS_STATE_CLOSED,
        )

        # Grant default-step bonus time & reset playtime via admin actions
        coord.access_schedule.record_playtime_seconds(12 * 60)
        assert sens_playtime.native_value == 12
        await hass.services.invoke(SERVICE_SET_ACCESS_OVERRIDE, {"mode": "open_for"})
        assert coord.access_schedule.runtime.bonus_minutes_today == 15
        await hass.services.invoke(SERVICE_CONFIGURE_ACCESS, {"reset_daily_playtime": True})
        assert sens_playtime.native_value == 0
        assert coord.access_schedule.runtime.bonus_minutes_today == 0

        # Services: set_day_schedule & set_access_override
        await hass.services.invoke(
            SERVICE_SET_DAY_SCHEDULE,
            {
                "day": "weekdays",
                "enabled": True,
                "windows": [{"start": "16:30", "end": "18:30"}],
            },
        )
        assert coord.access_schedule.config.weekly["mon"].enabled is True
        assert coord.access_schedule.config.weekly["fri"].windows[0].start == "16:30"

        await hass.services.invoke(
            SERVICE_SET_ACCESS_OVERRIDE,
            {"mode": "close_for", "duration_minutes": 60, "custom_message": "Dinner time!"},
        )
        assert bs_open.is_on is False
        assert bs_open.extra_state_attributes["custom_closed_message"] == "Dinner time!"
        await hass.services.invoke(SERVICE_SET_ACCESS_OVERRIDE, {"mode": "clear"})

        # Strict validation hardening: reject bools as ints, invalid HH:MM, >3 windows, invalid HA entity
        with pytest.raises(AccessScheduleError):
            coord.access_schedule.update_config({"daily_limit_minutes": True})
        with pytest.raises(AccessScheduleError):
            coord.access_schedule.update_config({"ha_schedule_entity": "light.living_room"})
        with pytest.raises(AccessScheduleError):
            coord.access_schedule.set_day_schedule("mon", windows=[{"start": "19:00", "end": "18:00"}])
        with pytest.raises(AccessScheduleError):
            coord.access_schedule.set_day_schedule(
                "mon",
                windows=[
                    {"start": "08:00", "end": "09:00"},
                    {"start": "10:00", "end": "11:00"},
                    {"start": "12:00", "end": "13:00"},
                    {"start": "14:00", "end": "15:00"},
                ],
            )
        assert len(sanitize_closed_message("A" * 500)) == 160

        assert await async_unload_entry(hass, entry) is True

    asyncio.run(run())


def test_options_flow_preserves_access_schedule_and_lockdown(tmp_path: Path) -> None:
    """Ensure saving HA Configure (OptionsFlow) never erases CONF_ACCESS_SCHEDULE or unlocks QuizRooms."""
    hass = _FakeHass(tmp_path)
    locked_schedule = {
        "enabled": False,
        "schedule_enabled": True,
        "daily_limit_minutes": 45,
        "custom_closed_message": "Bedtime lockdown!",
    }
    stage_cfg = {"enabled": True, "speaker_volume": 0.4}
    entry = _FakeEntry(
        options={
            CONF_ALLOW_EXTERNAL_ACCESS: False,
            CONF_ALLOWED_SUBNETS: "192.168.1.0/24",
            CONF_CUSTOM_LAN_BASE_URL: "",
            CONF_ACCESS_SCHEDULE: dict(locked_schedule),
            CONF_STAGE_EFFECTS: dict(stage_cfg),
        }
    )

    async def run() -> None:
        assert await async_setup_entry(hass, entry) is True
        coord: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
        assert coord.get_availability().open is False
        assert coord.get_availability().reason == "manual_disabled"

        flow = QuizRoomsOptionsFlow(entry)
        flow.async_create_entry = lambda *, title, data: {  # type: ignore[attr-defined]
            "type": "create_entry",
            "title": title,
            "data": data,
        }
        res = await flow.async_step_init(
            {
                CONF_ALLOW_EXTERNAL_ACCESS: False,
                CONF_ALLOWED_SUBNETS: ["10.99.0.0/24"],
                CONF_CUSTOM_LAN_BASE_URL: "http://192.168.1.50:8123/",
            }
        )
        assert res["type"] == "create_entry"
        saved_opts = res["data"]
        assert saved_opts[CONF_CUSTOM_LAN_BASE_URL] == "http://192.168.1.50:8123"
        assert saved_opts[CONF_ACCESS_SCHEDULE]["enabled"] is False
        assert saved_opts[CONF_ACCESS_SCHEDULE]["daily_limit_minutes"] == 45
        assert saved_opts[CONF_ACCESS_SCHEDULE]["custom_closed_message"] == "Bedtime lockdown!"
        assert saved_opts[CONF_STAGE_EFFECTS]["enabled"] is True

        coord.apply_options(saved_opts)
        snap = coord.get_availability()
        assert snap.open is False
        assert snap.reason == "manual_disabled"
        assert snap.custom_closed_message == "Bedtime lockdown!"

        assert await async_unload_entry(hass, entry) is True

    asyncio.run(run())


def test_kids_only_lockdown_bypass_vectors_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Block kids_only bypasses via omitted pack_ids, partial/string update_settings, and tv_set_mode,
    and verify TV bootstrap + WS hello succeed when following a room during kids_only lockdown."""
    import custom_components.quizrooms.views as views_mod

    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()
    clock = _MutableClock(datetime(2026, 11, 23, 21, 0, tzinfo=timezone.utc))  # Monday 21:00 (closed)

    async def run() -> None:
        assert await async_setup_entry(hass, entry) is True
        coord: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
        coord.access_schedule._now_fn = clock
        await coord.async_update_access_schedule(
            {
                "enabled": True,
                "schedule_enabled": True,
                "schedule_source": "weekly",
                "lockdown_scope": LOCKDOWN_SCOPE_KIDS_ONLY,
                "closing_policy": "close_immediately",
                "weekly": {
                    "mon": {"enabled": True, "windows": [{"start": "15:00", "end": "18:00"}]},
                },
            }
        )
        assert coord.get_availability().state_detail == ACCESS_STATE_CLOSED

        ws_view = QuizRoomsWebSocketView(coord)
        fake_ws = _FakeWS()
        client = WSClient(ws=fake_ws, role="lobby", client_ip="192.168.1.25")

        # Vector A: omitted/empty pack_ids when alphabetical default pack[0] ('ABC Letters') is kids
        first_pack = coord.pack_registry.list_packs()[0]
        assert first_pack.audience == "kids"
        await ws_view._handle_message(client, json.dumps({"type": "create_room", "nickname": "Sneaky"}))
        assert fake_ws.sent[-1]["type"] == "error"
        assert fake_ws.sent[-1]["code"] == "quizrooms_closed"

        # General trivia room creation still succeeds under kids_only lockdown
        await ws_view._handle_message(
            client,
            json.dumps(
                {
                    "type": "create_room",
                    "nickname": "AdultHost",
                    "pack_ids": ["general_knowledge_en"],
                    "kids_mode": False,
                }
            ),
        )
        created = fake_ws.sent[-1]
        assert created["type"] == "room_created"
        gen_code = created["code"]
        host_token = created["host_token"]

        # Vector B: update_settings switching general room to kids pack (list or bare string) without kids_mode=True
        for payload_packs in (["kids_animals_en"], "kids_animals_en"):
            await ws_view._handle_message(
                client,
                json.dumps(
                    {
                        "type": "update_settings",
                        "code": gen_code,
                        "host_token": host_token,
                        "pack_ids": payload_packs,
                    }
                ),
            )
            assert fake_ws.sent[-1]["type"] == "error"
            assert fake_ws.sent[-1]["code"] == "quizrooms_closed"

        # Vector C: if a kids room exists (e.g. created by admin with bypass_schedule=True),
        # public tv_set_mode cannot switch TV to follow it while kids_only lockdown is active,
        # whereas following the general room and returning to overview remain allowed.
        kids_res = await hass.services.invoke(
            SERVICE_CREATE_ROOM,
            {
                "pack_ids": ["kids_animals_en"],
                "kids_mode": True,
                "bypass_schedule": True,
            },
        )
        kids_code = kids_res["room_code"]

        tv_view = QuizRoomsPublicTVModeView(coord)
        resp_gen = await tv_view.post(
            _FakeJsonRequest({"mode": "follow", "room_code": gen_code}, remote="192.168.1.30")
        )
        assert resp_gen.status == 200

        resp_kids = await tv_view.post(
            _FakeJsonRequest({"mode": "follow", "room_code": kids_code}, remote="192.168.1.30")
        )
        assert resp_kids.status == 423

        tv_ws = _FakeWS()
        tv_client = WSClient(ws=tv_ws, role="tv", client_ip="192.168.1.30")
        await ws_view._handle_message(
            tv_client,
            json.dumps({"type": "tv_set_mode", "mode": "follow", "room_code": kids_code}),
        )
        assert tv_ws.sent[-1]["type"] == "error"
        assert tv_ws.sent[-1]["code"] == "quizrooms_closed"

        # Vector D (Regression for missing LOCKDOWN_SCOPE_KIDS_ONLY import in views.py):
        # GET /api/public/bootstrap and WS /ws?role=tv hello must succeed cleanly (no NameError 500)
        # when TV is following either a general room or an admin-followed kids room during kids_only lockdown.
        class _FakeHandshakeWS:
            last_sent: list[dict[str, Any]] = []

            def __init__(self, **_kwargs: Any) -> None:
                self.sent: list[dict[str, Any]] = []
                _FakeHandshakeWS.last_sent = self.sent

            async def prepare(self, _request: Any) -> None:
                return None

            async def send_json(self, payload: dict[str, Any]) -> None:
                self.sent.append(payload)

            async def close(self) -> None:
                return None

            def __aiter__(self) -> Any:
                return self

            async def __anext__(self) -> Any:
                raise StopAsyncIteration

        monkeypatch.setattr(views_mod.web, "WebSocketResponse", _FakeHandshakeWS)

        boot_view = QuizRoomsPublicBootstrapView(coord)
        # 1. TV currently follows general room (gen_code) -> bootstrap & WS hello return gen_code
        boot_gen = await boot_view.get(FakeRequest(path="/quizrooms/api/public/bootstrap", remote="192.168.1.30"))
        assert boot_gen.status == 200
        boot_gen_data = json.loads(boot_gen.text or "{}")
        assert boot_gen_data["room"] is not None
        assert boot_gen_data["room"]["code"] == gen_code

        ws_req = FakeRequest(
            path="/quizrooms/ws",
            remote="192.168.1.30",
            host="192.168.1.10:8123",
            headers={"Origin": "http://192.168.1.10:8123"},
            query={"role": "tv"},
        )
        await ws_view.get(ws_req)
        assert _FakeHandshakeWS.last_sent and _FakeHandshakeWS.last_sent[0]["type"] == "hello"
        assert _FakeHandshakeWS.last_sent[0]["room"]["code"] == gen_code
        assert len(coord._ws_clients) == 0

        # 2. TV follows kids room (admin-set) during kids_only lockdown -> bootstrap & WS hello return room=None
        await coord.async_set_tv_mode(mode="follow", room_code=kids_code, is_admin=True)
        boot_kids = await boot_view.get(FakeRequest(path="/quizrooms/api/public/bootstrap", remote="192.168.1.30"))
        assert boot_kids.status == 200
        boot_kids_data = json.loads(boot_kids.text or "{}")
        assert boot_kids_data["room"] is None

        await ws_view.get(ws_req)
        assert _FakeHandshakeWS.last_sent and _FakeHandshakeWS.last_sent[0]["type"] == "hello"
        assert _FakeHandshakeWS.last_sent[0]["room"] is None
        assert len(coord._ws_clients) == 0

        assert await async_unload_entry(hass, entry) is True

    asyncio.run(run())


def test_paused_games_and_kids_only_scope_do_not_burn_playtime_budget(tmp_path: Path) -> None:
    """Ensure paused games stop accruing playtime while paused, and adult rooms don't burn kids_only budget."""
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()
    mono_val = [1000.0]

    async def run() -> None:
        assert await async_setup_entry(hass, entry) is True
        coord: QuizRoomsCoordinator = hass.data[DOMAIN]["coordinator"]
        coord._mono = lambda: mono_val[0]
        coord.access_schedule._mono_fn = coord._mono

        room, _sess, host_tok = coord.engine.create_room(
            host_session_token="s_pause_1",
            host_nickname="Host",
            pack_ids=["kids_animals_en"],
            kids_mode=True,
        )
        await coord.async_start_game(room.code, host_token=host_tok)
        assert coord._playtime_task is not None
        assert coord._playtime_last_mono == pytest.approx(1000.0)

        # Play 120s then pause: 120s flushed, tracker stopped
        mono_val[0] = 1120.0
        await coord.async_pause_room(room.code, paused=True, host_token=host_tok)
        assert coord.access_schedule.runtime.playtime_seconds == pytest.approx(120.0)
        assert coord._playtime_task is None
        assert coord._playtime_last_mono is None

        # Stay paused for 30 minutes (1800s), then resume -> zero budget burned while paused!
        mono_val[0] = 2920.0
        await coord.async_pause_room(room.code, paused=False, host_token=host_tok)
        assert coord.access_schedule.runtime.playtime_seconds == pytest.approx(120.0)
        assert coord._playtime_task is not None
        assert coord._playtime_last_mono == pytest.approx(2920.0)

        # Play 60s more then close -> total 180s
        mono_val[0] = 2980.0
        await coord.async_close_room(room.code, is_admin=True)
        assert coord.access_schedule.runtime.playtime_seconds == pytest.approx(180.0)
        assert coord._playtime_task is None

        # Under kids_only scope, starting a general adult room must NOT start playtime tracker
        await coord.async_update_access_schedule({"lockdown_scope": LOCKDOWN_SCOPE_KIDS_ONLY})
        adult_room, _s2, adult_host = coord.engine.create_room(
            host_session_token="s_adult_1",
            host_nickname="Adult",
            pack_ids=["general_knowledge_en"],
            kids_mode=False,
        )
        games_before = coord.access_schedule.runtime.games_played_today
        await coord.async_start_game(adult_room.code, host_token=adult_host)
        assert coord._playtime_task is None
        assert coord.access_schedule.runtime.games_played_today == games_before

        assert await async_unload_entry(hass, entry) is True

    asyncio.run(run())
