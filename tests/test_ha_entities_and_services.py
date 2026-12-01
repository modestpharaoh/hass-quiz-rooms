"""Unit, security, privacy, and memory-leak tests for all QuizRooms read-only entities and HA actions."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.device_registry import DeviceEntryType

from custom_components.quizrooms import async_setup_entry, async_unload_entry
from custom_components.quizrooms.binary_sensor import async_setup_entry as setup_binary_sensors
from custom_components.quizrooms.const import (
    CONF_ALLOW_EXTERNAL_ACCESS,
    CONF_MAX_ROOMS,
    DOMAIN,
    PHASE_FINALE,
    PHASE_LOBBY,
    PHASE_QUESTION,
    PHASE_REVEAL,
    PLATFORMS,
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
)
from custom_components.quizrooms.sensor import async_setup_entry as setup_sensors


class _FakeState:
    def __init__(self, entity_id: str, state: str, attributes: dict[str, Any] | None = None) -> None:
        self.entity_id = entity_id
        self.state = state
        self.attributes = attributes or {}


class _FakeStates:
    def __init__(self, states: dict[str, _FakeState] | None = None) -> None:
        self._states = states or {}

    def get(self, entity_id: str) -> _FakeState | None:
        return self._states.get(entity_id)

    def async_all(self) -> list[_FakeState]:
        return list(self._states.values())


class _FakeServices:
    def __init__(self) -> None:
        self.registered: dict[tuple[str, str], Any] = {}
        self.admin_services: set[tuple[str, str]] = set()
        self.supports_response: dict[tuple[str, str], Any] = {}
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def async_register(
        self,
        domain: str,
        service: str,
        handler: Any,
        schema: Any = None,
        supports_response: Any = None,
    ) -> None:
        self.registered[(domain, service)] = (handler, schema)
        self.supports_response[(domain, service)] = supports_response

    def has_service(self, domain: str, service: str) -> bool:
        return (domain, service) in self.registered

    def async_remove(self, domain: str, service: str) -> None:
        self.registered.pop((domain, service), None)
        self.admin_services.discard((domain, service))
        self.supports_response.pop((domain, service), None)

    async def async_call(
        self, domain: str, service: str, data: dict[str, Any], *, blocking: bool = False
    ) -> None:
        self.calls.append((domain, service, dict(data)))

    async def invoke(
        self,
        service: str,
        data: dict[str, Any] | None = None,
        *,
        context: Any | None = None,
    ) -> Any:
        handler, schema = self.registered[(DOMAIN, service)]
        validated = schema(data or {}) if callable(schema) else dict(data or {})
        return await handler(SimpleNamespace(data=validated, context=context))


class _FakeAuth:
    def __init__(self) -> None:
        self._users: dict[str, Any] = {
            "admin_user": SimpleNamespace(id="admin_user", is_admin=True),
            "kid_user": SimpleNamespace(id="kid_user", is_admin=False),
        }

    async def async_get_user(self, user_id: str) -> Any | None:
        return self._users.get(user_id)


class _FakeConfigEntries:
    def __init__(self) -> None:
        self.updated_options: dict[str, Any] | None = None

    async def async_forward_entry_setups(self, entry: Any, platforms: list[str]) -> bool:
        return True

    async def async_unload_platforms(self, entry: Any, platforms: list[str]) -> bool:
        return True

    def async_update_entry(self, entry: Any, *, options: dict[str, Any] | None = None) -> None:
        if options is not None:
            entry.options = dict(options)
            self.updated_options = dict(options)


class _FakeHass:
    def __init__(self, root: Path, states: dict[str, _FakeState] | None = None) -> None:
        self.data: dict[str, Any] = {}
        self.config = SimpleNamespace(
            internal_url="http://192.168.1.50:8123",
            external_url=None,
            path=lambda *parts: str(root.joinpath(*parts)),
        )
        self.states = _FakeStates(states)
        self.services = _FakeServices()
        self.auth = _FakeAuth()
        self.config_entries = _FakeConfigEntries()
        self.bus = SimpleNamespace(async_fire=lambda _e, _d: None)
        self.http = SimpleNamespace(
            trusted_proxies=[],
            use_x_forwarded_for=True,
            app=SimpleNamespace(frozen=True, middlewares=SimpleNamespace(frozen=True)),
            register_view=lambda _v: None,
        )

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return await asyncio.to_thread(func, *args)


class _FakeEntry:
    def __init__(self, options: dict[str, Any] | None = None) -> None:
        self.entry_id = "qr_entities_entry"
        self.options: dict[str, Any] = dict(options or {})

    def add_update_listener(self, _cb: Any) -> Any:
        return lambda: None

    def async_on_unload(self, _cb: Any) -> None:
        return None


async def _collect_all_entities(hass: _FakeHass, entry: _FakeEntry) -> dict[str, Any]:
    entities: list[Any] = []
    for setup_fn in (setup_binary_sensors, setup_sensors):
        await setup_fn(hass, entry, entities.extend)
    return {e.entity_id: e for e in entities}


def test_all_entities_read_only_grouped_under_service_device_and_clean_listener_lifecycle(tmp_path: Path) -> None:
    """Only read-only binary_sensor/sensor entities exist; all attach to QuizRooms device with zero leaks."""
    assert PLATFORMS == ("binary_sensor", "sensor")
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        assert await async_setup_entry(hass, entry) is True
        coord = hass.data[DOMAIN]["coordinator"]
        ents = await _collect_all_entities(hass, entry)
        assert len(ents) == 13
        for eid in ents:
            assert eid.startswith(("binary_sensor.", "sensor.")), f"Unexpected writable entity: {eid}"

        for eid, ent in ents.items():
            info = ent.device_info
            assert info is not None, f"{eid} missing device_info"
            assert info["identifiers"] == {(DOMAIN, entry.entry_id)}
            assert info["entry_type"] == DeviceEntryType.SERVICE
            await ent.async_added_to_hass()

        assert len(coord._entity_listeners) == 13

        for ent in ents.values():
            await ent.async_will_remove_from_hass()
        assert len(coord._entity_listeners) == 0

        # Shutdown also clears any remaining listeners cleanly
        await ents["binary_sensor.quizrooms_stage_active"].async_added_to_hass()
        assert len(coord._entity_listeners) == 1
        assert await async_unload_entry(hass, entry) is True
        assert len(coord._entity_listeners) == 0

    asyncio.run(run())


def test_stage_and_tv_admin_actions_sensors_privacy_and_external_lock(tmp_path: Path) -> None:
    """Admin-only configure_stage & set_tv_display update read-only sensors, redact private rooms, and lock in External mode."""
    states = {
        "light.living_rgb": _FakeState(
            "light.living_rgb",
            "on",
            {"friendly_name": "Living RGB", "supported_color_modes": ["rgb"], "brightness": 180},
        ),
    }
    hass = _FakeHass(tmp_path, states=states)
    entry = _FakeEntry(options={CONF_ALLOW_EXTERNAL_ACCESS: False})

    async def run() -> None:
        await async_setup_entry(hass, entry)
        coord = hass.data[DOMAIN]["coordinator"]
        ents = await _collect_all_entities(hass, entry)

        bs_stage_enabled = ents["binary_sensor.quizrooms_stage_effects_enabled"]
        bs_stage_active = ents["binary_sensor.quizrooms_stage_active"]
        sens_stage_room = ents["sensor.quizrooms_stage_room"]
        sens_tv = ents["sensor.quizrooms_tv_status"]
        sens_packs = ents["sensor.quizrooms_installed_packs"]

        assert sens_packs.native_value == 61
        assert sens_packs.extra_state_attributes["early_learner_count"] == 24
        assert bs_stage_enabled.is_on is False
        assert bs_stage_active.is_on is False
        assert sens_stage_room.native_value == "None"
        assert sens_tv.native_value == TV_MODE_OVERVIEW

        # Create public & private rooms
        pub_room, _s, _ht = coord.engine.create_room(
            host_session_token="h1",
            host_nickname="Host",
            pack_ids=["general_knowledge_en"],
            visibility="public",
        )
        priv_room, _s2, _ht2 = coord.engine.create_room(
            host_session_token="h2",
            host_nickname="SecretHost",
            pack_ids=["general_knowledge_en"],
            room_name="Secret Family Room",
            visibility="private",
        )

        # Enable Stage Effects & arm public room via admin action
        await hass.services.invoke(
            SERVICE_CONFIGURE_STAGE,
            {
                "enabled": True,
                "stage_room_code": pub_room.code,
                "light_preset": "subtle_cue",
                "speaker_preset": "full_show_host",
                "auto_return_seconds": 45.0,
            },
        )
        assert bs_stage_enabled.is_on is True
        assert bs_stage_enabled.extra_state_attributes["light_preset"] == "subtle_cue"
        assert bs_stage_enabled.extra_state_attributes["speaker_preset"] == "full_show_host"
        assert bs_stage_enabled.extra_state_attributes["auto_return_seconds"] == 45
        assert sens_stage_room.native_value == pub_room.code
        assert bs_stage_active.is_on is True
        assert sens_tv.native_value == TV_MODE_FOLLOW
        assert sens_tv.extra_state_attributes["room_code"] == pub_room.code

        # Switch TV to Overview + Dark theme via set_tv_display -> suspends stage_active
        await hass.services.invoke(
            SERVICE_SET_TV_DISPLAY,
            {"mode": "overview", "theme": "dark"},
        )
        assert sens_tv.native_value == TV_MODE_OVERVIEW
        assert sens_tv.extra_state_attributes["theme"] == "dark"
        assert bs_stage_active.is_on is False
        assert bs_stage_active.extra_state_attributes["suspended"] is True

        # Turn off suspend_on_tv_overview -> stage_active turns back ON even in Overview
        await hass.services.invoke(
            SERVICE_CONFIGURE_STAGE,
            {"suspend_on_tv_overview": False, "allow_tv_overview_while_staged": False},
        )
        assert bs_stage_active.is_on is True
        assert coord.tv_state.mode == TV_MODE_FOLLOW and coord.tv_state.room_code == pub_room.code

        # Privacy check: arming & following a PRIVATE room MUST NOT leak its join code or name on read-only sensors!
        await hass.services.invoke(
            SERVICE_CONFIGURE_STAGE,
            {"stage_room_code": priv_room.code},
        )
        assert sens_stage_room.native_value == "Private"
        assert sens_stage_room.extra_state_attributes["is_private"] is True
        assert sens_stage_room.extra_state_attributes["room_name"] is None
        assert bs_stage_active.is_on is True
        assert bs_stage_active.extra_state_attributes["stage_room_code"] is None
        assert bs_stage_active.extra_state_attributes["stage_room_is_private"] is True
        assert bs_stage_active.extra_state_attributes["stage_room_name"] is None
        assert sens_tv.native_value == TV_MODE_FOLLOW
        assert sens_tv.extra_state_attributes["room_code"] is None
        assert sens_tv.extra_state_attributes["room_is_private"] is True
        assert sens_tv.extra_state_attributes["room_name"] is None
        assert sens_tv.extra_state_attributes["stage_room_code"] is None

        # Disarm via stage_room_code: "none"
        await hass.services.invoke(SERVICE_CONFIGURE_STAGE, {"stage_room_code": "none"})
        assert coord.stage_room_code is None
        assert sens_stage_room.native_value == "None"
        assert bs_stage_active.is_on is False

        # Security invariant: External Access locks Stage sensors and rejects configure_stage
        coord.apply_options({CONF_ALLOW_EXTERNAL_ACCESS: True})
        assert bs_stage_enabled.is_on is False
        assert bs_stage_enabled.extra_state_attributes["external_locked"] is True
        assert bs_stage_active.is_on is False
        with pytest.raises(HomeAssistantError):
            await hass.services.invoke(SERVICE_CONFIGURE_STAGE, {"enabled": True})

        await async_unload_entry(hass, entry)

    asyncio.run(run())


def test_server_actions_close_all_evicts_media_and_cleans_up_retired_v1_entities(tmp_path: Path) -> None:
    """control_room close_all frees media RAM, configure_server persists max_rooms, and upgrade removes v1 entities."""
    states = {
        "number.quizrooms_max_rooms": _FakeState("number.quizrooms_max_rooms", "14"),
    }
    hass = _FakeHass(tmp_path, states=states)
    entry = _FakeEntry()

    # Simulate an existing v1.x Entity Registry containing retired writable entities + a live sensor
    removed_ids: list[str] = []

    class _FakeEntityRegistry:
        def __init__(self) -> None:
            self.entities: dict[str, Any] = {
                "switch.quizrooms_enabled": SimpleNamespace(config_entry_id=entry.entry_id, domain="switch"),
                "button.quizrooms_grant_bonus_time": SimpleNamespace(config_entry_id=entry.entry_id, domain="button"),
                "number.quizrooms_max_rooms": SimpleNamespace(config_entry_id=entry.entry_id, domain="number"),
                "select.quizrooms_stage_room": SimpleNamespace(config_entry_id=entry.entry_id, domain="select"),
                "sensor.quizrooms_active_games": SimpleNamespace(config_entry_id=entry.entry_id, domain="sensor"),
                "switch.other_integration": SimpleNamespace(config_entry_id="other_entry", domain="switch"),
            }

        def async_get(self, entity_id: str) -> Any:
            return self.entities.get(entity_id)

        def async_remove(self, entity_id: str) -> None:
            removed_ids.append(entity_id)
            self.entities.pop(entity_id, None)

    fake_reg = _FakeEntityRegistry()
    hass.data["entity_registry"] = fake_reg

    async def run() -> None:
        await async_setup_entry(hass, entry)
        coord = hass.data[DOMAIN]["coordinator"]
        ents = await _collect_all_entities(hass, entry)

        # Upgrade migration: old number.quizrooms_max_rooms=14 was migrated to entry.options & retired entities removed
        assert coord.engine.max_rooms == 14
        assert entry.options[CONF_MAX_ROOMS] == 14
        assert ents["sensor.quizrooms_max_rooms"].native_value == 14
        assert set(removed_ids) == {
            "switch.quizrooms_enabled",
            "button.quizrooms_grant_bonus_time",
            "number.quizrooms_max_rooms",
            "select.quizrooms_stage_room",
        }
        assert "sensor.quizrooms_active_games" in fake_reg.entities
        assert "switch.other_integration" in fake_reg.entities

        # configure_server updates max_rooms (persisted) and reloads packs off the event loop
        await hass.services.invoke(SERVICE_CONFIGURE_SERVER, {"max_rooms": 8.0, "reload_packs": True})
        assert coord.engine.max_rooms == 8
        assert entry.options[CONF_MAX_ROOMS] == 8
        assert ents["sensor.quizrooms_max_rooms"].native_value == 8

        # control_room action=close_all clears rooms, disarms stage, resets TV, and frees pinned media RAM
        await coord.async_update_stage_config({"enabled": True})
        r1, _, ht1 = coord.engine.create_room(
            host_session_token="h1", host_nickname="H1", pack_ids=["countries_flags"], round_count=5
        )
        coord.engine.create_room(
            host_session_token="h2", host_nickname="H2", pack_ids=["general_knowledge_en"], round_count=5
        )
        await coord.async_start_game(r1.code, host_token=ht1)
        await coord.async_set_stage_room(r1.code)
        assert len(coord.pack_registry._pinned_media) == 5

        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"action": "close_all"})
        assert coord.engine.active_room_count == 0
        assert coord.stage_room_code is None
        assert coord.tv_state.mode == TV_MODE_OVERVIEW
        assert len(coord.pack_registry._pinned_media) == 0

        await async_unload_entry(hass, entry)

    asyncio.run(run())


def test_streamlined_services_create_query_control_cue_and_unload(tmp_path: Path) -> None:
    """Verify all 12 actions, room lifecycle, trigger_stage_cue, and clean unload."""
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        await async_setup_entry(hass, entry)
        coord = hass.data[DOMAIN]["coordinator"]

        registered_names = {svc for dom, svc in hass.services.registered if dom == DOMAIN}
        assert registered_names == {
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
        }

        # 1. get_packs filters accurately
        kids_packs = await hass.services.invoke(SERVICE_GET_PACKS, {"audience": "kids"})
        assert kids_packs["count"] == 24
        ar_open = await hass.services.invoke(SERVICE_GET_PACKS, {"language": "ar", "open_ended": True})
        assert ar_open["count"] >= 1

        # 2. create_room creates room, arms Stage + follows TV, and NEVER leaks host_token or session_token
        await coord.async_update_stage_config({"enabled": True})
        created = await hass.services.invoke(
            SERVICE_CREATE_ROOM,
            {
                "pack_ids": ["kids_animals_en"],
                "room_name": "Kids Morning Quiz",
                "round_count": 5,
                "arm_stage": True,
            },
        )
        code = created["room_code"]
        assert created["stage_armed"] is True
        assert "host_token" not in created
        assert "session_token" not in created
        assert f"/quizrooms/play?code={code}" in created["join_url"]
        assert coord.stage_room_code == code
        assert coord.tv_state.mode == TV_MODE_FOLLOW and coord.tv_state.room_code == code

        # 3. get_active_rooms filters and redacts session tokens
        active_kids = await hass.services.invoke(
            SERVICE_GET_ACTIVE_ROOMS, {"status": "lobby", "kids_mode": True}
        )
        assert active_kids["active_count"] == 1
        assert active_kids["room_codes"] == [code]
        assert active_kids["stage_room_code"] == code
        room_info = active_kids["rooms"][0]
        assert room_info["stage_active"] is True
        assert room_info["is_tv_followed"] is True
        assert "host_token" not in room_info
        for p in room_info["players"]:
            assert "session_token" not in p

        # 4. control_room drives full lifecycle: start -> pause -> resume -> next_step -> finale -> play_again -> close
        room = coord.engine.get_room(code)
        assert room is not None
        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "start"})
        assert room.phase == PHASE_QUESTION
        room.questions = room.questions[:1]

        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "pause"})
        assert room.paused is True
        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "resume"})
        assert room.paused is False
        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "toggle_pause"})
        assert room.paused is True
        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "toggle_pause"})
        assert room.paused is False

        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "next_step"})
        assert room.phase == PHASE_REVEAL
        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "next_step"})
        assert room.phase == PHASE_FINALE
        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "play_again"})
        assert room.phase == PHASE_LOBBY
        await hass.services.invoke(SERVICE_CONTROL_ROOM, {"room_code": code, "action": "close"})
        assert coord.engine.get_room(code) is None
        assert coord.stage_room_code is None

        # 5. trigger_stage_cue works in LAN mode and blocks in External mode
        await hass.services.invoke(SERVICE_TRIGGER_STAGE_CUE, {"effect": "restore_lights"})
        coord.apply_options({CONF_ALLOW_EXTERNAL_ACCESS: True})
        with pytest.raises(HomeAssistantError):
            await hass.services.invoke(SERVICE_TRIGGER_STAGE_CUE, {"effect": "amber_countdown"})

        # 6. Clean unload removes all 12 services
        assert await async_unload_entry(hass, entry) is True
        assert [svc for dom, svc in hass.services.registered if dom == DOMAIN] == []

    asyncio.run(run())


def test_services_yaml_hassfest_schema_and_selector_coercion(tmp_path: Path) -> None:
    """Validate services.yaml against Hassfest selector rules and verify UI string/float coercion."""
    import re
    from tests.conftest import REPO_ROOT

    services_path = REPO_ROOT / "custom_components" / "quizrooms" / "services.yaml"
    services_text = services_path.read_text(encoding="utf-8")
    expected_services = {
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
    }

    # Pure-stdlib checks (runs in minimal CI without PyYAML):
    top_level_services = set(re.findall(r"^([a-z0-9_]+):\s*$", services_text, flags=re.MULTILINE))
    assert top_level_services == expected_services
    for lineno, line in enumerate(services_text.splitlines(), start=1):
        m = re.match(r"^\s+(?:-\s+)?(value|label):\s*(.+?)\s*$", line)
        if m:
            field_key, raw_val = m.group(1), m.group(2)
            assert not re.fullmatch(r"-?\d+(?:\.\d+)?", raw_val), (
                f"services.yaml:{lineno}: unquoted numeric select {field_key} {raw_val!r} fails Hassfest"
            )
            assert raw_val.lower() not in {"true", "false", "yes", "no", "on", "off", "null", "~"}, (
                f"services.yaml:{lineno}: unquoted boolean/null select {field_key} {raw_val!r} fails Hassfest"
            )

    try:
        import yaml  # type: ignore[import-not-found]
    except ImportError:
        yaml = None

    if yaml is not None:
        raw = yaml.safe_load(services_text)
        assert isinstance(raw, dict)
        assert set(raw.keys()) == expected_services

        allowed_selectors = {"text", "select", "boolean", "number", "entity", "object"}
        for svc_name, svc_def in raw.items():
            assert isinstance(svc_def.get("name"), str) and svc_def["name"].strip(), svc_name
            assert isinstance(svc_def.get("description"), str) and svc_def["description"].strip(), svc_name
            fields = svc_def.get("fields")
            assert isinstance(fields, dict) and fields, svc_name
            for field_name, field_def in fields.items():
                ctx = f"{svc_name}.fields.{field_name}"
                assert isinstance(field_def.get("name"), str) and field_def["name"].strip(), ctx
                assert isinstance(field_def.get("description"), str) and field_def["description"].strip(), ctx
                selector = field_def.get("selector")
                assert isinstance(selector, dict) and len(selector) == 1, ctx
                sel_type, sel_cfg = next(iter(selector.items()))
                assert sel_type in allowed_selectors, f"Unknown selector '{sel_type}' at {ctx}"
                if sel_type == "select":
                    assert isinstance(sel_cfg, dict), ctx
                    options = sel_cfg.get("options")
                    assert isinstance(options, list) and options, ctx
                    for idx, opt in enumerate(options):
                        if isinstance(opt, dict):
                            assert isinstance(opt.get("label"), str) and opt["label"].strip(), f"{ctx}[{idx}].label"
                            assert isinstance(opt.get("value"), str), (
                                f"Hassfest requires str at {ctx}.selector.select.options[{idx}].value, "
                                f"got {type(opt.get('value')).__name__}: {opt.get('value')!r}"
                            )
                        else:
                            assert isinstance(opt, str), f"{ctx}[{idx}]"

    # Verify runtime HA UI payload types: SelectSelector sends str ("30" / "0")
    # and NumberSelector sends float (10.0 / 30.0 / 45.0)
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        await async_setup_entry(hass, entry)
        coord = hass.data[DOMAIN]["coordinator"]

        created = await hass.services.invoke(
            SERVICE_CREATE_ROOM,
            {
                "pack_ids": ["general_knowledge_en"],
                "round_count": 10.0,
                "timer_seconds": "30",
            },
        )
        room = coord.engine.get_room(created["room_code"])
        assert room is not None
        assert room.settings.round_count == 10
        assert room.settings.timer_seconds == 30

        created_untimed = await hass.services.invoke(
            SERVICE_CREATE_ROOM,
            {
                "pack_ids": ["kids_animals_en"],
                "kids_mode": True,
                "round_count": 5.0,
                "timer_seconds": "0",
            },
        )
        kids_room = coord.engine.get_room(created_untimed["room_code"])
        assert kids_room is not None
        assert kids_room.settings.timer_seconds == 0

        await hass.services.invoke(
            SERVICE_CONFIGURE_ACCESS,
            {"daily_limit_minutes": 45.0, "bonus_step_minutes": 20.0},
        )
        assert coord.access_schedule.config.daily_limit_minutes == 45
        assert coord.access_schedule.config.bonus_step_minutes == 20

        await hass.services.invoke(
            SERVICE_SET_ACCESS_OVERRIDE,
            {"mode": "open_for", "duration_minutes": 30.0},
        )
        assert coord.access_schedule.runtime.bonus_minutes_today == 30

        with pytest.raises(HomeAssistantError):
            await hass.services.invoke(
                SERVICE_CREATE_ROOM,
                {"pack_ids": ["general_knowledge_en"], "timer_seconds": True},
            )
        with pytest.raises(HomeAssistantError):
            await hass.services.invoke(
                SERVICE_CONFIGURE_SERVER,
                {"max_rooms": True},
            )

        assert await async_unload_entry(hass, entry) is True

    asyncio.run(run())


def test_admin_only_services_reject_non_admin_users(tmp_path: Path) -> None:
    """All 10 mutating/device-acting services require HA Admin; 2 read-only queries allow any user."""
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        assert await async_setup_entry(hass, entry) is True
        coord = hass.data[DOMAIN]["coordinator"]

        expected_admin = {
            (DOMAIN, SERVICE_CONFIGURE_ACCESS),
            (DOMAIN, SERVICE_SET_DAY_SCHEDULE),
            (DOMAIN, SERVICE_SET_ACCESS_OVERRIDE),
            (DOMAIN, SERVICE_CONFIGURE_STAGE),
            (DOMAIN, SERVICE_TRIGGER_STAGE_CUE),
            (DOMAIN, SERVICE_CONTROL_ROOM),
            (DOMAIN, SERVICE_SET_TV_DISPLAY),
            (DOMAIN, SERVICE_CONFIGURE_SERVER),
            (DOMAIN, SERVICE_OPEN_TV_DASHBOARD),
            (DOMAIN, SERVICE_CREATE_ROOM),
        }
        assert hass.services.admin_services == expected_admin
        assert (DOMAIN, SERVICE_GET_ACTIVE_ROOMS) not in hass.services.admin_services
        assert (DOMAIN, SERVICE_GET_PACKS) not in hass.services.admin_services

        # Lock QuizRooms via parent admin so we can verify a child's non-admin account cannot unlock it
        admin_ctx = SimpleNamespace(user_id="admin_user")
        kid_ctx = SimpleNamespace(user_id="kid_user")

        await hass.services.invoke(
            SERVICE_SET_ACCESS_OVERRIDE,
            {"mode": "close_for", "duration_minutes": 60, "custom_message": "Homework time"},
            context=admin_ctx,
        )
        assert coord.get_availability().open is False

        # Non-admin account is rejected with Unauthorized on EVERY mutating/device-acting service (all 10)
        mutating_calls = [
            (SERVICE_CONFIGURE_ACCESS, {"enabled": True, "schedule_enabled": False, "daily_limit_minutes": 0}),
            (SERVICE_SET_ACCESS_OVERRIDE, {"mode": "open_for", "duration_minutes": 60}),
            (SERVICE_SET_DAY_SCHEDULE, {"day": "mon", "enabled": True, "windows": [{"start": "00:00", "end": "24:00"}]}),
            (SERVICE_CONFIGURE_STAGE, {"enabled": True}),
            (SERVICE_TRIGGER_STAGE_CUE, {"effect": "amber_countdown"}),
            (SERVICE_CONTROL_ROOM, {"action": "close_all"}),
            (SERVICE_SET_TV_DISPLAY, {"mode": "overview", "theme": "dark"}),
            (SERVICE_CONFIGURE_SERVER, {"max_rooms": 50, "reload_packs": True}),
            (SERVICE_CREATE_ROOM, {"pack_ids": ["kids_animals_en"], "bypass_schedule": True}),
            (SERVICE_OPEN_TV_DASHBOARD, {"entity_id": "media_player.living_room_tv"}),
        ]
        assert len(mutating_calls) == 10
        for svc_name, payload in mutating_calls:
            with pytest.raises(Unauthorized):
                await hass.services.invoke(svc_name, payload, context=kid_ctx)

        # Parental lockdown, max_rooms, and room count remain completely intact after non-admin attempts
        assert coord.get_availability().open is False
        assert coord.engine.active_room_count == 0
        assert coord.engine.max_rooms == 5
        assert hass.services.calls == []

        # Read-only query services remain accessible to non-admin users
        active = await hass.services.invoke(SERVICE_GET_ACTIVE_ROOMS, {}, context=kid_ctx)
        assert active["active_count"] == 0
        packs = await hass.services.invoke(SERVICE_GET_PACKS, {"audience": "kids"}, context=kid_ctx)
        assert packs["count"] == 24

        # Admin user and internal automations (user_id=None) succeed
        await hass.services.invoke(SERVICE_SET_ACCESS_OVERRIDE, {"mode": "clear"}, context=admin_ctx)
        assert coord.get_availability().open is True
        pub_created = await hass.services.invoke(
            SERVICE_CREATE_ROOM,
            {"pack_ids": ["general_knowledge_en"], "visibility": "public"},
            context=SimpleNamespace(user_id=None),
        )
        priv_created = await hass.services.invoke(
            SERVICE_CREATE_ROOM,
            {"pack_ids": ["general_knowledge_en"], "visibility": "private"},
            context=admin_ctx,
        )
        assert pub_created["room_code"] and priv_created["room_code"]

        # Privacy check: non-admin get_active_rooms sees only public rooms (never private join codes),
        # whereas admin and automation contexts see both public and private rooms.
        kid_rooms = await hass.services.invoke(SERVICE_GET_ACTIVE_ROOMS, {}, context=kid_ctx)
        assert kid_rooms["room_codes"] == [pub_created["room_code"]]
        admin_rooms = await hass.services.invoke(SERVICE_GET_ACTIVE_ROOMS, {}, context=admin_ctx)
        assert set(admin_rooms["room_codes"]) == {pub_created["room_code"], priv_created["room_code"]}
        auto_rooms = await hass.services.invoke(
            SERVICE_GET_ACTIVE_ROOMS, {}, context=SimpleNamespace(user_id=None)
        )
        assert set(auto_rooms["room_codes"]) == {pub_created["room_code"], priv_created["room_code"]}

        assert await async_unload_entry(hass, entry) is True
        assert hass.services.admin_services == set()

    asyncio.run(run())


def test_v2_audit_regressions_entity_registry_userdict_tv_display_bool_coercion_and_ws_privacy(
    tmp_path: Path,
) -> None:
    """Verify HA Core UserDict EntityRegistry + RestoreStateData migration, atomic stage/room guards,
    set_tv_display edge cases, strict _coerce_bool('false'), pack sensor notifications, and WS privacy."""
    from collections import UserDict
    import json
    from homeassistant.helpers import restore_state as rs
    from custom_components.quizrooms.coordinator import WSClient
    from custom_components.quizrooms.packs import sample_pack_template
    from custom_components.quizrooms.views import (
        QuizRoomsAdminPackDeleteView,
        QuizRoomsAdminPackImportView,
    )

    hass = _FakeHass(tmp_path)  # Note: hass.states has NO number.quizrooms_max_rooms (post-restart)
    entry = _FakeEntry()
    removed_ids: list[str] = []

    class _HAStyleEntityRegistryItems(UserDict):
        """Mimics Home Assistant Core EntityRegistryItems (UserDict, NOT a dict subclass)."""

    class _HAStyleEntityRegistry:
        def __init__(self) -> None:
            self.entities = _HAStyleEntityRegistryItems(
                {
                    "switch.quizrooms_enabled": SimpleNamespace(
                        entity_id="switch.quizrooms_enabled",
                        config_entry_id=entry.entry_id,
                        domain="switch",
                    ),
                    "select.quizrooms_tv_theme": SimpleNamespace(
                        entity_id="select.quizrooms_tv_theme",
                        config_entry_id=entry.entry_id,
                        domain="select",
                    ),
                    "sensor.quizrooms_open": SimpleNamespace(
                        entity_id="sensor.quizrooms_open",
                        config_entry_id=entry.entry_id,
                        domain="sensor",
                    ),
                }
            )

        def async_remove(self, entity_id: str) -> None:
            removed_ids.append(entity_id)
            self.entities.pop(entity_id, None)

    assert not isinstance(_HAStyleEntityRegistryItems(), dict)
    hass.data["entity_registry"] = _HAStyleEntityRegistry()

    class _FakeRestoreStateData:
        last_states = {
            "number.quizrooms_max_rooms": SimpleNamespace(state=SimpleNamespace(state="19")),
        }

        @classmethod
        async def async_get_instance(cls, _hass: Any) -> "_FakeRestoreStateData":
            return cls()

    setattr(rs, "RestoreStateData", _FakeRestoreStateData)

    async def run() -> None:
        try:
            assert await async_setup_entry(hass, entry) is True
            coord = hass.data[DOMAIN]["coordinator"]
            ents = await _collect_all_entities(hass, entry)

            # 1. UserDict EntityRegistry cleaned up & RestoreStateData migrated max_rooms=19 across restart
            assert coord.engine.max_rooms == 19
            assert entry.options[CONF_MAX_ROOMS] == 19
            assert set(removed_ids) == {"switch.quizrooms_enabled", "select.quizrooms_tv_theme"}

            # 2. Strict _coerce_bool: string "false" must NEVER evaluate to True!
            coord.access_schedule.record_playtime_seconds(10 * 60)
            await hass.services.invoke(
                SERVICE_CONFIGURE_ACCESS,
                {"enabled": "false", "reset_daily_playtime": "false"},
            )
            assert coord.access_schedule.config.enabled is False
            assert ents["sensor.quizrooms_daily_playtime"].native_value == 10
            # While closed, bypass_schedule="false" must still be blocked (NOT bypassed!)
            with pytest.raises(HomeAssistantError):
                await hass.services.invoke(
                    SERVICE_CREATE_ROOM,
                    {"pack_ids": ["general_knowledge_en"], "bypass_schedule": "false"},
                )
            with pytest.raises(HomeAssistantError):
                await hass.services.invoke(SERVICE_CONFIGURE_ACCESS, {"enabled": "not_a_bool"})
            await hass.services.invoke(SERVICE_CONFIGURE_ACCESS, {"enabled": "true"})

            # 3. Atomic configure_stage & create_room(arm_stage=True) preconditions
            assert coord.stage_director.config.enabled is False
            with pytest.raises(HomeAssistantError):
                await hass.services.invoke(
                    SERVICE_CREATE_ROOM,
                    {"pack_ids": ["general_knowledge_en"], "arm_stage": True},
                )
            # Zero orphaned lobby rooms created when arm_stage precondition fails
            assert coord.engine.active_room_count == 0

            with pytest.raises(HomeAssistantError):
                await hass.services.invoke(
                    SERVICE_CONFIGURE_STAGE,
                    {"enabled": True, "stage_room_code": "ZZZZ"},
                )
            # Atomic failure: enabled remained False and was NOT persisted to entry.options
            assert coord.stage_director.config.enabled is False
            assert "stage_effects" not in entry.options

            # 4. set_tv_display room_code-only switches to follow; theme-only preserves auto-return timer
            priv_room, _, _ = coord.engine.create_room(
                host_session_token="priv_h",
                host_nickname="Host",
                pack_ids=["general_knowledge_en"],
                visibility="private",
            )
            await hass.services.invoke(SERVICE_SET_TV_DISPLAY, {"room_code": priv_room.code})
            assert coord.tv_state.mode == "follow" and coord.tv_state.room_code == priv_room.code

            await hass.services.invoke(
                SERVICE_CONFIGURE_STAGE,
                {"enabled": True, "stage_room_code": priv_room.code, "auto_return_seconds": 60},
            )
            await hass.services.invoke(SERVICE_SET_TV_DISPLAY, {"mode": "overview"})
            existing_auto_task = coord._stage_auto_return_task
            assert existing_auto_task is not None and not existing_auto_task.done()

            # Theme-only update must NOT cancel/reset the active auto-return task!
            await hass.services.invoke(SERVICE_SET_TV_DISPLAY, {"theme": "dark"})
            assert coord.tv_state.theme == "dark"
            assert coord._stage_auto_return_task is existing_auto_task

            # 5. WS privacy: lobby/room sockets have private TV/Stage room codes redacted, TV socket keeps them
            sent_lobby: list[dict[str, Any]] = []
            sent_tv: list[dict[str, Any]] = []

            class _MockWS:
                def __init__(self, sink: list[dict[str, Any]]) -> None:
                    self._sink = sink

                async def send_json(self, payload: dict[str, Any]) -> None:
                    self._sink.append(payload)

                async def close(self) -> None:
                    return None

            c_lobby = WSClient(ws=_MockWS(sent_lobby), role="lobby", client_ip="192.168.1.10")
            c_tv = WSClient(ws=_MockWS(sent_tv), role="tv", client_ip="192.168.1.20")
            coord.register_ws(c_lobby)
            coord.register_ws(c_tv)
            await coord.broadcast_availability_update()
            assert sent_lobby[-1]["tv"]["stage_room_code"] is None
            assert sent_tv[-1]["tv"]["stage_room_code"] == priv_room.code
            await coord.unregister_ws(c_lobby)
            await coord.unregister_ws(c_tv)

            # 6. Admin pack import & delete immediately notify sensor.quizrooms_installed_packs
            packs_sensor = ents["sensor.quizrooms_installed_packs"]
            initial_packs = packs_sensor.native_value
            write_calls = 0

            def _track_write() -> None:
                nonlocal write_calls
                write_calls += 1

            packs_sensor.async_write_ha_state = _track_write  # type: ignore[method-assign]
            await packs_sensor.async_will_remove_from_hass()
            await packs_sensor.async_added_to_hass()

            sample = sample_pack_template()
            sample["pack_id"] = "audit_temp_pack"
            admin_user = SimpleNamespace(is_admin=True)

            class _RawUploadReq:
                content_type = "application/json"
                content_length = None
                headers = {"X-Pack-Filename": "pack.json"}
                query: dict[str, str] = {}

                def __init__(self, raw: bytes) -> None:
                    self._raw = raw

                def get(self, key: str, default: Any = None) -> Any:
                    return admin_user if key == "hass_user" else default

                async def read(self) -> bytes:
                    return self._raw

            imp_resp = await QuizRoomsAdminPackImportView(coord).post(
                _RawUploadReq(json.dumps(sample).encode("utf-8"))
            )
            assert imp_resp.status == 201
            assert packs_sensor.native_value == initial_packs + 1
            assert write_calls >= 1

            before_del = write_calls
            del_resp = await QuizRoomsAdminPackDeleteView(coord).delete(
                _RawUploadReq(b""), "audit_temp_pack"
            )
            assert del_resp.status == 200
            assert packs_sensor.native_value == initial_packs
            assert write_calls > before_del

            await packs_sensor.async_will_remove_from_hass()
            assert await async_unload_entry(hass, entry) is True
        finally:
            if hasattr(rs, "RestoreStateData"):
                delattr(rs, "RestoreStateData")

    asyncio.run(run())
