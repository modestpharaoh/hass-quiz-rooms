"""Unit, security, and memory-leak tests for all QuizRooms HA entities and streamlined actions."""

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
from custom_components.quizrooms.button import async_setup_entry as setup_buttons
from custom_components.quizrooms.const import (
    CONF_ALLOW_EXTERNAL_ACCESS,
    DOMAIN,
    PHASE_FINALE,
    PHASE_LOBBY,
    PHASE_QUESTION,
    PHASE_REVEAL,
    SERVICE_CONTROL_ROOM,
    SERVICE_CREATE_ROOM,
    SERVICE_GET_ACTIVE_ROOMS,
    SERVICE_GET_PACKS,
    SERVICE_OPEN_TV_DASHBOARD,
    SERVICE_SET_ACCESS_OVERRIDE,
    SERVICE_SET_DAY_SCHEDULE,
    SERVICE_TRIGGER_STAGE_CUE,
    TV_MODE_FOLLOW,
    TV_MODE_OVERVIEW,
)
from custom_components.quizrooms.number import async_setup_entry as setup_numbers
from custom_components.quizrooms.select import async_setup_entry as setup_selects
from custom_components.quizrooms.sensor import async_setup_entry as setup_sensors
from custom_components.quizrooms.switch import async_setup_entry as setup_switches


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
    for setup_fn in (
        setup_numbers,
        setup_sensors,
        setup_binary_sensors,
        setup_switches,
        setup_selects,
        setup_buttons,
    ):
        await setup_fn(hass, entry, entities.extend)
    return {e.entity_id: e for e in entities}


def test_all_entities_grouped_under_service_device_and_clean_listener_lifecycle(tmp_path: Path) -> None:
    """Every entity attaches to the single QuizRooms Service Device and leaks zero listeners on unload."""
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        assert await async_setup_entry(hass, entry) is True
        coord = hass.data[DOMAIN]["coordinator"]
        ents = await _collect_all_entities(hass, entry)
        assert len(ents) == 36

        for eid, ent in ents.items():
            info = ent.device_info
            assert info is not None, f"{eid} missing device_info"
            assert info["identifiers"] == {(DOMAIN, entry.entry_id)}
            assert info["entry_type"] == DeviceEntryType.SERVICE
            await ent.async_added_to_hass()

        assert len(coord._entity_listeners) == 36

        for ent in ents.values():
            await ent.async_will_remove_from_hass()
        assert len(coord._entity_listeners) == 0

        # Also verify shutdown clears any remaining listeners cleanly
        await ents["binary_sensor.quizrooms_stage_active"].async_added_to_hass()
        assert len(coord._entity_listeners) == 1
        assert await async_unload_entry(hass, entry) is True
        assert len(coord._entity_listeners) == 0

    asyncio.run(run())


def test_stage_switches_selects_binary_sensor_number_and_external_lock(tmp_path: Path) -> None:
    """Switches, selects, binary_sensor, and auto-return number drive Stage Effects and lock down in External mode."""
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

        sw_stage = ents["switch.quizrooms_stage_effects"]
        sw_allow_ov = ents["switch.quizrooms_stage_allow_tv_overview"]
        sw_suspend = ents["switch.quizrooms_stage_suspend_on_overview"]
        sw_auto_ret = ents["switch.quizrooms_stage_auto_return"]
        sel_stage_room = ents["select.quizrooms_stage_room"]
        sel_tv_room = ents["select.quizrooms_tv_followed_room"]
        sel_tv_theme = ents["select.quizrooms_tv_theme"]
        sel_light_preset = ents["select.quizrooms_stage_light_preset"]
        sel_speaker_preset = ents["select.quizrooms_stage_speaker_preset"]
        num_auto_ret = ents["number.quizrooms_stage_auto_return_seconds"]
        bs_stage_active = ents["binary_sensor.quizrooms_stage_active"]
        sens_packs = ents["sensor.quizrooms_installed_packs"]

        assert sens_packs.native_value == 61
        assert sens_packs.extra_state_attributes["early_learner_count"] == 24
        assert sw_stage.is_on is False
        assert sel_stage_room.available is False
        assert bs_stage_active.is_on is False

        # Enable Stage Effects via native switch
        await sw_stage.async_turn_on()
        assert sw_stage.is_on is True
        assert sel_stage_room.available is True

        # Create a room -> appears dynamically in both select dropdowns
        room, _s, _ht = coord.engine.create_room(
            host_session_token="h1", host_nickname="Host", pack_ids=["general_knowledge_en"]
        )
        assert room.code in sel_stage_room.options
        assert room.code in sel_tv_room.options

        # Arm room via select.quizrooms_stage_room -> auto-follows on TV & binary_sensor turns ON
        await sel_stage_room.async_select_option(room.code)
        assert sel_stage_room.current_option == room.code
        assert sel_tv_room.current_option == room.code
        assert bs_stage_active.is_on is True
        assert bs_stage_active.extra_state_attributes["suspended"] is False

        # Move TV to Overview via select.quizrooms_tv_followed_room -> suspends binary_sensor
        await sel_tv_room.async_select_option("Overview")
        assert sel_tv_room.current_option == "Overview"
        assert bs_stage_active.is_on is False
        assert bs_stage_active.extra_state_attributes["suspended"] is True

        # Turn off suspend_on_tv_overview -> binary_sensor turns back ON even in Overview
        await sw_suspend.async_turn_off()
        assert bs_stage_active.is_on is True

        # Tune config switches, presets, theme, and auto-return seconds
        await sw_allow_ov.async_turn_off()
        assert coord.tv_state.mode == TV_MODE_FOLLOW and coord.tv_state.room_code == room.code
        await sw_auto_ret.async_turn_off()
        assert coord.stage_director.config.auto_return_enabled is False
        await num_auto_ret.async_set_native_value(45.0)
        assert coord.stage_director.config.auto_return_seconds == 45
        await sel_tv_theme.async_select_option("dark")
        assert coord.tv_state.theme == "dark"
        await sel_light_preset.async_select_option("subtle_cue")
        assert coord.stage_director.config.light_preset == "subtle_cue"
        await sel_speaker_preset.async_select_option("full_show_host")
        assert coord.stage_director.config.speaker_preset == "full_show_host"

        # Disarm via selecting "None"
        await sel_stage_room.async_select_option("None")
        assert coord.stage_room_code is None
        assert bs_stage_active.is_on is False

        # Security invariant: External Access locks ALL Stage entities and rejects mutations
        coord.apply_options({CONF_ALLOW_EXTERNAL_ACCESS: True})
        assert sw_stage.available is False
        assert sel_stage_room.available is False
        assert sel_light_preset.available is False
        assert num_auto_ret.available is False
        assert bs_stage_active.is_on is False
        assert bs_stage_active.extra_state_attributes["external_locked"] is True

        with pytest.raises(HomeAssistantError):
            await sw_stage.async_turn_on()
        with pytest.raises(HomeAssistantError):
            await num_auto_ret.async_set_native_value(20.0)
        with pytest.raises(HomeAssistantError):
            await sel_light_preset.async_select_option("dramatic_pulse")

        await async_unload_entry(hass, entry)

    asyncio.run(run())


def test_buttons_close_all_rooms_evicts_media_and_reload_packs_off_loop(tmp_path: Path) -> None:
    """Button entities close all rooms (evicting pinned media RAM), restore lights, and reload packs."""
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        await async_setup_entry(hass, entry)
        coord = hass.data[DOMAIN]["coordinator"]
        ents = await _collect_all_entities(hass, entry)

        btn_close_all = ents["button.quizrooms_close_all_rooms"]
        btn_reload = ents["button.quizrooms_reload_packs"]
        btn_restore = ents["button.quizrooms_restore_stage_lights"]

        await coord.async_update_stage_config({"enabled": True})
        r1, _, ht1 = coord.engine.create_room(
            host_session_token="h1", host_nickname="H1", pack_ids=["countries_flags"], round_count=5
        )
        r2, _, _ = coord.engine.create_room(
            host_session_token="h2", host_nickname="H2", pack_ids=["general_knowledge_en"], round_count=5
        )
        await coord.async_start_game(r1.code, host_token=ht1)
        await coord.async_set_stage_room(r1.code)
        assert len(coord.pack_registry._pinned_media) == 5

        # Close All Rooms button clears rooms, disarms stage, resets TV, and frees pinned media RAM
        await btn_close_all.async_press()
        assert coord.engine.active_room_count == 0
        assert coord.stage_room_code is None
        assert coord.tv_state.mode == TV_MODE_OVERVIEW
        assert len(coord.pack_registry._pinned_media) == 0

        await btn_reload.async_press()
        await btn_restore.async_press()

        # External Access blocks restore_stage_lights button
        coord.apply_options({CONF_ALLOW_EXTERNAL_ACCESS: True})
        assert btn_restore.available is False
        with pytest.raises(HomeAssistantError):
            await btn_restore.async_press()

        await async_unload_entry(hass, entry)

    asyncio.run(run())


def test_streamlined_services_create_query_control_cue_and_unload(tmp_path: Path) -> None:
    """Verify create_room, get_active_rooms, get_packs, control_room, trigger_stage_cue, and clean unload."""
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        await async_setup_entry(hass, entry)
        coord = hass.data[DOMAIN]["coordinator"]

        # Only the 8 streamlined services are registered (zero legacy duplicates)
        registered_names = {svc for dom, svc in hass.services.registered if dom == DOMAIN}
        assert registered_names == {
            SERVICE_CONTROL_ROOM,
            SERVICE_OPEN_TV_DASHBOARD,
            SERVICE_TRIGGER_STAGE_CUE,
            SERVICE_GET_ACTIVE_ROOMS,
            SERVICE_GET_PACKS,
            SERVICE_CREATE_ROOM,
            SERVICE_SET_DAY_SCHEDULE,
            SERVICE_SET_ACCESS_OVERRIDE,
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

        # 6. Clean unload removes all 8 services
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
        SERVICE_CONTROL_ROOM,
        SERVICE_OPEN_TV_DASHBOARD,
        SERVICE_TRIGGER_STAGE_CUE,
        SERVICE_GET_ACTIVE_ROOMS,
        SERVICE_GET_PACKS,
        SERVICE_CREATE_ROOM,
        SERVICE_SET_DAY_SCHEDULE,
        SERVICE_SET_ACCESS_OVERRIDE,
    }

    # Pure-stdlib checks (runs in minimal CI without PyYAML):
    top_level_services = set(re.findall(r"^([a-z0-9_]+):\s*$", services_text, flags=re.MULTILINE))
    assert top_level_services == expected_services
    for lineno, line in enumerate(services_text.splitlines(), start=1):
        m = re.match(r"^\s+value:\s*(.+?)\s*$", line)
        if m:
            raw_val = m.group(1)
            # Hassfest requires SelectSelector option values to parse as YAML strings, not int/float/bool/null
            assert not re.fullmatch(r"-?\d+(?:\.\d+)?", raw_val), (
                f"services.yaml:{lineno}: unquoted numeric select value {raw_val!r} fails Hassfest"
            )
            assert raw_val.lower() not in {"true", "false", "yes", "no", "on", "off", "null", "~"}, (
                f"services.yaml:{lineno}: unquoted boolean/null select value {raw_val!r} fails Hassfest"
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
                            # Hassfest strictly requires SelectSelector option values to be str!
                            assert isinstance(opt.get("value"), str), (
                                f"Hassfest requires str at {ctx}.selector.select.options[{idx}].value, "
                                f"got {type(opt.get('value')).__name__}: {opt.get('value')!r}"
                            )
                        else:
                            assert isinstance(opt, str), f"{ctx}[{idx}]"

    # Also verify runtime HA UI payload types: SelectSelector sends str ("30" / "0")
    # and NumberSelector sends float (10.0 / 30.0)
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
            SERVICE_SET_ACCESS_OVERRIDE,
            {"mode": "open_for", "duration_minutes": 30.0},
        )
        assert coord.access_schedule.runtime.bonus_minutes_today == 30

        with pytest.raises(HomeAssistantError):
            await hass.services.invoke(
                SERVICE_CREATE_ROOM,
                {"pack_ids": ["general_knowledge_en"], "timer_seconds": True},
            )

        assert await async_unload_entry(hass, entry) is True

    asyncio.run(run())


def test_admin_only_services_reject_non_admin_users(tmp_path: Path) -> None:
    """All 6 mutating/device-acting services require HA Admin; 2 read-only queries allow any user."""
    hass = _FakeHass(tmp_path)
    entry = _FakeEntry()

    async def run() -> None:
        assert await async_setup_entry(hass, entry) is True
        coord = hass.data[DOMAIN]["coordinator"]

        expected_admin = {
            (DOMAIN, SERVICE_CONTROL_ROOM),
            (DOMAIN, SERVICE_OPEN_TV_DASHBOARD),
            (DOMAIN, SERVICE_TRIGGER_STAGE_CUE),
            (DOMAIN, SERVICE_CREATE_ROOM),
            (DOMAIN, SERVICE_SET_DAY_SCHEDULE),
            (DOMAIN, SERVICE_SET_ACCESS_OVERRIDE),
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

        # Non-admin account is rejected with Unauthorized on every mutating/device-acting service
        mutating_calls = [
            (SERVICE_SET_ACCESS_OVERRIDE, {"mode": "open_for", "duration_minutes": 60}),
            (SERVICE_SET_DAY_SCHEDULE, {"day": "mon", "enabled": True, "windows": [{"start": "00:00", "end": "24:00"}]}),
            (SERVICE_CREATE_ROOM, {"pack_ids": ["kids_animals_en"], "bypass_schedule": True}),
            (SERVICE_CONTROL_ROOM, {"room_code": "ABCD", "action": "close"}),
            (SERVICE_OPEN_TV_DASHBOARD, {"entity_id": "media_player.living_room_tv"}),
            (SERVICE_TRIGGER_STAGE_CUE, {"effect": "amber_countdown"}),
        ]
        for svc_name, payload in mutating_calls:
            with pytest.raises(Unauthorized):
                await hass.services.invoke(svc_name, payload, context=kid_ctx)

        # Parental lockdown and room count remain completely intact after non-admin attempts
        assert coord.get_availability().open is False
        assert coord.engine.active_room_count == 0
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
