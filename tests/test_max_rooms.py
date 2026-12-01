"""Tests for max_rooms enforcement, option persistence, and read-only sensors."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.quizrooms.const import CONF_MAX_ROOMS
from custom_components.quizrooms.coordinator import QuizRoomsCoordinator
from custom_components.quizrooms.engine import EngineError, QuizEngine
from custom_components.quizrooms.sensor import (
    QuizRoomsActiveGamesSensor,
    QuizRoomsActivePlayersSensor,
    QuizRoomsMaxRoomsSensor,
)
from tests.conftest import REPO_ROOT


def test_max_rooms_enforcement_and_graceful_mid_game_lowering(pack_registry, fake_clock) -> None:
    engine = QuizEngine(pack_registry, max_rooms=4, clock=fake_clock)

    created = []
    for i in range(4):
        room, sess, host_tok = engine.create_room(
            host_session_token=f"host_sess_{i}",
            host_nickname=f"Host {i}",
            pack_ids=["general_knowledge_en"],
            round_count=5,
        )
        created.append((room, sess, host_tok))

    assert engine.active_room_count == 4

    # 5th room is blocked when at capacity
    with pytest.raises(EngineError) as exc_info:
        engine.create_room(
            host_session_token="host_sess_4",
            host_nickname="Host 4",
            pack_ids=["general_knowledge_en"],
        )
    assert exc_info.value.code == "room_limit_reached"

    # Start two rooms mid-game
    engine.start_game(created[0][0].code, host_token=created[0][2])
    engine.start_game(created[1][0].code, host_token=created[1][2])

    # Lower max_rooms from 4 down to 2 mid-game!
    engine.set_max_rooms(2)
    assert engine.max_rooms == 2

    # Critical invariant: ALL 4 existing rooms survive and remain playable!
    assert engine.active_room_count == 4
    for room, _sess, _ht in created:
        assert engine.get_room(room.code) is not None

    # Active game can still accept answers cleanly
    r0, s0, _ = created[0]
    first_choice = r0.questions[0].choices[0]
    engine.submit_answer(r0.code, session_token=s0, answer=first_choice, wager=5)

    # Creating a new room is blocked while active_rooms (4) >= max_rooms (2)
    with pytest.raises(EngineError) as exc_info:
        engine.create_room(host_session_token="new_host", host_nickname="New")
    assert exc_info.value.code == "room_limit_reached"
    assert engine.serialize_public_lobby()["can_create_room"] is False

    # Close 2 rooms -> active_rooms is now 2 (still >= max_rooms 2), so still blocked
    engine.close_room(created[2][0].code, host_token=created[2][2])
    engine.close_room(created[3][0].code, host_token=created[3][2])
    assert engine.active_room_count == 2
    with pytest.raises(EngineError) as exc_info:
        engine.create_room(host_session_token="new_host", host_nickname="New")
    assert exc_info.value.code == "room_limit_reached"

    # Close 1 more -> active_rooms is 1 (< 2) -> creating a room now succeeds!
    engine.close_room(created[1][0].code, host_token=created[1][2])
    assert engine.active_room_count == 1
    new_room, _, _ = engine.create_room(host_session_token="new_host", host_nickname="New")
    assert new_room.code in engine.rooms


def test_max_rooms_option_persistence_and_privacy_safe_sensors(tmp_path: Path) -> None:
    fake_hass = SimpleNamespace(http=SimpleNamespace(trusted_proxies=[], use_x_forwarded_for=True))
    coord = QuizRoomsCoordinator(
        fake_hass,
        builtin_packs_dir=REPO_ROOT / "custom_components" / "quizrooms" / "packs",
        custom_packs_dir=tmp_path / "custom",
        frontend_dir=REPO_ROOT / "custom_components" / "quizrooms" / "frontend",
        options={CONF_MAX_ROOMS: 12},
    )
    entry = SimpleNamespace(entry_id="test_entry_1")
    max_sensor = QuizRoomsMaxRoomsSensor(coord, entry)
    games_sensor = QuizRoomsActiveGamesSensor(coord, entry)
    players_sensor = QuizRoomsActivePlayersSensor(coord, entry)

    assert coord.engine.max_rooms == 12
    assert max_sensor.native_value == 12

    async def run() -> None:
        await coord.async_set_max_rooms(3)
        assert coord.engine.max_rooms == 3
        assert max_sensor.native_value == 3

        pub_room, _s1, _ht = coord.engine.create_room(
            host_session_token="h1",
            host_nickname="Alice",
            pack_ids=["general_knowledge_en"],
            visibility="public",
        )
        coord.engine.join_room(pub_room.code, session_token="p2", nickname="Bob")

        priv_room, _s3, _ht2 = coord.engine.create_room(
            host_session_token="h2",
            host_nickname="SecretHost",
            pack_ids=["general_knowledge_en"],
            visibility="private",
        )

        # Total counts include both public and private rooms, while room_codes/rooms/by_room redact private rooms
        assert games_sensor.native_value == 2
        assert games_sensor.extra_state_attributes["public_room_count"] == 1
        assert games_sensor.extra_state_attributes["private_room_count"] == 1
        assert games_sensor.extra_state_attributes["room_codes"] == [pub_room.code]
        assert priv_room.code not in games_sensor.extra_state_attributes["room_codes"]

        assert players_sensor.native_value == 3
        assert players_sensor.extra_state_attributes["by_room"] == {pub_room.code: 2}
        assert priv_room.code not in players_sensor.extra_state_attributes["by_room"]

    asyncio.run(run())
