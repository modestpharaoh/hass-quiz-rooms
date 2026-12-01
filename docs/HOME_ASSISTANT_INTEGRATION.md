# QuizRooms — Home Assistant Native Entities, Actions & Automation Guide

This document is the canonical design and reference guide for QuizRooms' **Home Assistant integration surface** (**13 strictly read-only entities** across `binary_sensor` and `sensor`, **12 actions** — 10 HA Admin Only + 2 Read-Only — and **4 LAN-only Event Bus events**, as of **`v2.0.0`**).

---

## 1. Security-First Architecture Philosophy (Zero Writable Entities)

Home Assistant allows **every authenticated user** (including non-admin family/kid accounts) to call `switch.turn_on`, `button.press`, `number.set_value`, and `select.select_option` on any regular entity. To guarantee that non-admin accounts can **never** lift parental schedules, grant themselves bonus playtime, reset daily timers, disarm lockdowns, or drive smart-home lights/speakers, QuizRooms (`v2.0.0+`) enforces a clean split:

1. **Live State, Status & Diagnostics → Strictly Read-Only Entities (`binary_sensor` & `sensor`)**
   - All **13 entities** (`5` `binary_sensor` + `8` `sensor`) are strictly read-only and attach to the single **`QuizRooms`** Home Assistant Service Device (`DeviceEntryType.SERVICE`, `configuration_url="homeassistant://quizrooms"`) via `build_device_info(entry.entry_id)`.
   - Zero polling: entities subscribe to `coordinator.add_entity_listener(self.async_write_ha_state)` on `async_added_to_hass()`, unsubscribe cleanly in `async_will_remove_from_hass()`, and `coordinator.async_shutdown()` clears all remaining listener references.
   - **Private Room Privacy:** Because all HA users can read entity states via `/api/states`, all `private` room join codes and room names are redacted from read-only sensor states and attributes (aggregate counts and `"Private"` placeholders are shown instead).
2. **All Mutations & Device Controls → HA-Admin-Only Actions (`async_register_admin_service`)**
   - All **10 mutating or device-acting actions** are registered via `homeassistant.helpers.service.async_register_admin_service`, so non-admin HA users immediately receive `Unauthorized`, while HA Admins, the **QuizRooms Admin Sidebar Panel**, and Home Assistant **Automations / Scripts** (which execute with internal admin context) retain full programmatic control.
   - The **2 read-only query actions** (`get_active_rooms`, `get_packs`) remain available to all authenticated HA users (with private rooms redacted for non-admin callers).
3. **Reactive Lifecycle Signals → LAN-Only HA Event Bus**
   - All 4 events (`quizrooms_phase_changed`, `quizrooms_finale`, `quizrooms_availability_changed`, `quizrooms_closing_soon`) are strictly gated behind `coordinator.is_stage_events_allowed()` (`allow_external_access == False`) so internet visitors can never trigger home automations.

> **Upgrading from `v1.x`:** QuizRooms `v2.0.0` automatically migrates any previously stored `number.quizrooms_max_rooms` value into `ConfigEntry.options["max_rooms"]` and cleans up retired `switch`/`button`/`number`/`select` Entity Registry entries on startup. See the migration table in [CHANGELOG.md](../CHANGELOG.md).

---

## 2. Complete Read-Only Entity Surface (13 Entities)

### 2.1 Primary Status & Live Telemetry Entities (9 Entities)

| Platform | Entity ID | State | Attributes & Privacy Notes |
| --- | --- | --- | --- |
| `binary_sensor` | **`binary_sensor.quizrooms_open`** | `on` / `off` | Live effective open/closed status respecting master switch, schedule, daily playtime cap, and parent overrides. Attributes: `state_detail`, `reason`, `lockdown_scope`, `closing_policy`, `next_open_at`, `next_close_at`, `override_mode`, `override_until`, `daily_minutes_used`, `daily_limit_minutes`, `daily_minutes_remaining`, `today_windows`, `custom_closed_message`. |
| `binary_sensor` | **`binary_sensor.quizrooms_master_enabled`** | `on` / `off` | Reflects the global Master Access toggle (`enabled`), independent of active schedules or daily limits. Attributes: `override_mode`, `override_until`. |
| `binary_sensor` | **`binary_sensor.quizrooms_stage_active`** | `on` / `off` | `on` only when a room is armed, Stage Effects are enabled & LAN-only, and not suspended in Overview. Attributes: `stage_room_code` *(redacted as `None` if private)*, `stage_room_is_private`, `stage_room_name` *(redacted as `None` if private)*, `phase`, `suspended`, `external_locked`. |
| `sensor` | **`sensor.quizrooms_active_games`** | Integer (`>= 0`) | `state_class: measurement`. Total active rooms. Attributes: `max_rooms`, `public_room_count`, `private_room_count`, `room_codes` *(public rooms only)*, `rooms` *(public rooms only)*. |
| `sensor` | **`sensor.quizrooms_active_players`** | Integer (`>= 0`) | `state_class: measurement`. Connected players across all rooms. Attributes: `by_room` *(public rooms only)*. |
| `sensor` | **`sensor.quizrooms_daily_playtime`** | Integer (`min`) | Active gameplay minutes used today (`device_class: duration`, `state_class: total_increasing`, persisted across restarts via HA `Store`). Attributes: `date`, `limit_minutes`, `bonus_minutes_today`, `remaining_minutes`, `games_played_today`. |
| `sensor` | **`sensor.quizrooms_next_schedule_change`** | ISO Timestamp | Next scheduled open or close transition (`device_class: timestamp`). Attributes: `next_action` (`open` \| `close`), `reason`, `state_detail`. |
| `sensor` | **`sensor.quizrooms_stage_room`** | `"None"`, `"Private"`, or public room code | Currently armed Stage Effects room (returns `"Private"` if the armed room is private). Attributes: `armed`, `is_private`, `room_name` *(redacted if private)*, `phase`, `round`, `total_rounds`, `suspended`, `auto_return_at_ms`. |
| `sensor` | **`sensor.quizrooms_tv_status`** | `"overview"` \| `"follow"` | Live TV Dashboard display mode. Attributes: `room_code` *(redacted if private)*, `room_is_private`, `room_name` *(redacted if private)*, `theme`, `stage_room_code` *(redacted if private)*. |

### 2.2 Diagnostic Entities (`EntityCategory.DIAGNOSTIC` — 4 Entities)

| Platform | Entity ID | State | Attributes |
| --- | --- | --- | --- |
| `binary_sensor` | **`binary_sensor.quizrooms_schedule_enabled`** | `on` / `off` | Schedule enforcement status. Attributes: `schedule_source`, `ha_schedule_entity`, `closing_policy`, `lockdown_scope`, `daily_limit_minutes`, `closing_warning_minutes`, `grace_max_minutes`, `bonus_step_minutes`, `weekly`. |
| `binary_sensor` | **`binary_sensor.quizrooms_stage_effects_enabled`** | `on` / `off` | Stage Effects master enabled state (`off` with `external_locked: true` when `allow_external_access` is `true`). Attributes: `light_preset`, `speaker_preset`, `allow_tv_overview_while_staged`, `suspend_on_tv_overview`, `auto_return_enabled`, `auto_return_seconds`, `external_locked`. |
| `sensor` | **`sensor.quizrooms_max_rooms`** | Integer (`1–50`) | Configured maximum concurrent rooms (`options["max_rooms"]`, default `5`). Attributes: `active_rooms`, `can_create_room`. |
| `sensor` | **`sensor.quizrooms_installed_packs`** | Integer (e.g. `61`) | `builtin_count`, `custom_count`, `early_learner_count`, `total_questions`. |

---

## 3. Custom Actions / Services Reference (12 Actions)

> **Authorization Model:** All **10 mutating / device-acting actions** are registered with Home Assistant's `async_register_admin_service`, requiring an **HA Admin** user (or an internal automation/script context) so non-admin accounts cannot lift parental schedules, change settings, or drive smart-home devices. The **2 read-only query actions** (`get_active_rooms`, `get_packs`) remain available to any authenticated HA user.

| Action | Access | Response Mode | Parameters | Purpose & Security Notes |
| --- | --- | --- | --- | --- |
| **`quizrooms.configure_access`** | **HA Admin** | None | Optional: `enabled`, `schedule_enabled`, `schedule_source`, `ha_schedule_entity`, `lockdown_scope`, `closing_policy`, `daily_limit_minutes`, `bonus_step_minutes`, `closing_warning_minutes`, `grace_max_minutes`, `custom_closed_message`, `reset_daily_playtime` | Master Kill Switch, schedule settings, daily playtime budget, and daily counter reset. |
| **`quizrooms.set_day_schedule`** | **HA Admin** | None | `day` (`mon`..`sun` \| `weekdays` \| `weekend` \| `all`), optional `enabled`, optional `windows` (`[{start, end}]`, max 3) | Programmatically update per-day open windows (e.g., school holiday automations). |
| **`quizrooms.set_access_override`** | **HA Admin** | None | `mode` (`open_for` \| `close_for` \| `clear`), optional `duration_minutes` (`5–720`, defaults to `bonus_step_minutes` for `open_for`), optional `custom_message` (max 160 chars) | Grant temporary bonus open time, temporarily lock QuizRooms, or clear an active override. |
| **`quizrooms.configure_stage`** | **HA Admin** | None | Optional: `enabled`, `stage_room_code` (4-char code or `"none"`), `light_preset`, `speaker_preset`, `allow_tv_overview_while_staged`, `suspend_on_tv_overview`, `auto_return_enabled`, `auto_return_seconds` | Arm/disarm Stage Effects room, toggle Stage Effects, or switch presets & TV auto-return behavior (LAN-only; raises `HomeAssistantError` in External Access mode). |
| **`quizrooms.trigger_stage_cue`** | **HA Admin** | None | `effect` (`amber_countdown` \| `reveal_green` \| `reveal_red` \| `test_speaker` \| `restore_lights`), optional `language` | Fire an immediate Stage Effects light/speaker cue or restore pre-game lights (strictly LAN-only). |
| **`quizrooms.control_room`** | **HA Admin** | None | `action` (`start` \| `pause` \| `resume` \| `toggle_pause` \| `next_step` \| `play_again` \| `close` \| `close_all`), `room_code` *(required for all actions except `close_all`)*, optional `reason` | Unified lifecycle command for a single room (ideal for Zigbee/BLE couch clickers) or one-tap **End Game Night** (`action: close_all`). |
| **`quizrooms.set_tv_display`** | **HA Admin** | None | Optional: `mode` (`overview` \| `follow`), `room_code` *(required when `mode: follow`)*, `theme` (`auto` \| `light` \| `dark`) | Steer the TV Studio Dashboard (`is_admin=True`) and push TV theme overrides in Scenes/Automations. |
| **`quizrooms.configure_server`** | **HA Admin** | None | Optional: `max_rooms` (`1–50`), `reload_packs` (`bool`) | Update persisted concurrent room capacity (`options["max_rooms"]`) or hot-reload packs from disk off the event loop. |
| **`quizrooms.open_tv_dashboard`** | **HA Admin** | None | `entity_id` (`media_player`), optional `url` | Launch `/quizrooms/tv` on connected LG webOS, Android TV / Google TV, or Samsung Smart TVs. |
| **`quizrooms.create_room`** | **HA Admin** | `SupportsResponse.OPTIONAL` | `pack_ids`, optional `room_name`, `host_nickname`, `round_count`, `timer_seconds`, `difficulty`, `visibility`, `kids_mode`, `kids_try_again`, `kids_auto_advance`, `bonus_round`, `arm_stage`, `follow_on_tv`, `tv_entity_id`, `bypass_schedule` (default `false`) | One-tap automated room launcher returning `{room_code, room_name, join_url, tv_url, stage_armed}` (never returns `host_token`). Respects access schedule unless `bypass_schedule: true`. |
| **`quizrooms.get_active_rooms`** | Any HA User (Read-Only) | `SupportsResponse.ONLY` | Optional filters: `status`, `visibility`, `kids_mode` | Returns `{active_count, max_rooms, room_codes, stage_room_code, tv, rooms}` (redacts `host_token`/`session_token` for all callers, and redacts private rooms for non-admin users). |
| **`quizrooms.get_packs`** | Any HA User (Read-Only) | `SupportsResponse.ONLY` | Optional filters: `language`, `audience` (`all`/`standard`/`kids`), `open_ended` | Returns `{count, pack_ids, packs}`. |

---

## 4. Home Assistant Event Bus Reference (4 LAN-Only Events)

All events require `allow_external_access: false`:

| Event Type | Triggered When | Key Payload Fields |
| --- | --- | --- |
| `quizrooms_phase_changed` | Round start, T-5s `final_countdown`, `round_reveal`, `try_again` (throttled), `paused`/`resumed`, `play_again` | `room_code`, `room_name`, `is_stage_room`, `is_tv_followed`, `phase`, `sub_event`, `round_number`, `total_rounds`, `language`, `timer`, `round_result` |
| `quizrooms_finale` | Room reaches Grand Finale podium | `room_code`, `room_name`, `is_stage_room`, `is_tv_followed`, `language`, `is_tie`, `winner`, `co_winners`, `podium`, `awards` |
| `quizrooms_availability_changed` | Effective availability transitions (`open` / `closing_soon` / `grace_finishing` / `closed`) | `open`, `state_detail`, `reason`, `lockdown_scope`, `next_open_at`, `next_close_at`, `daily_minutes_used`, `daily_limit_minutes` |
| `quizrooms_closing_soon` | Once per closing cycle upon entering `closing_warning_minutes` before close or daily limit | `minutes_remaining`, `reason`, `closes_at`, `active_rooms` |

---

## 5. Automation Cookbook

### 5.1 Living Room Cinema Mode When a Staged Game Starts
```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.quizrooms_stage_active
    to: "on"
actions:
  - action: cover.close_cover
    target:
      entity_id: cover.living_room_blinds
```

### 5.2 Auto-Arm a Single Lobby Room When Players Gather
```yaml
triggers:
  - trigger: state
    entity_id: sensor.quizrooms_active_games
    to: "1"
conditions:
  - condition: state
    entity_id: binary_sensor.quizrooms_stage_effects_enabled
    state: "on"
actions:
  - action: quizrooms.get_active_rooms
    data: { status: lobby }
    response_variable: active
  - if:
      - condition: template
        value_template: "{{ active.room_codes | length == 1 }}"
    then:
      - action: quizrooms.configure_stage
        data:
          stage_room_code: "{{ active.room_codes[0] }}"
```

### 5.3 Physical Zigbee Button as a Couch "Host Clicker"
```yaml
triggers:
  - trigger: event
    event_type: zha_event
    event_data: { command: single }
conditions:
  - condition: not
    conditions:
      - condition: state
        entity_id: sensor.quizrooms_stage_room
        state:
          - "None"
          - "Private"
actions:
  - action: quizrooms.control_room
    data:
      room_code: "{{ states('sensor.quizrooms_stage_room') }}"
      action: next_step
```

### 5.4 Spoken "5 Minutes Left" Warning Announcement
```yaml
triggers:
  - trigger: event
    event_type: quizrooms_closing_soon
actions:
  - action: tts.speak
    target:
      entity_id: tts.piper
    data:
      media_player_entity_id: media_player.living_room_speaker
      message: "Five minutes left in QuizRooms! Finish up your current game."
```

### 5.5 NFC Tag Parent Reward Pass (`+30 min` Bonus Time)
```yaml
triggers:
  - trigger: tag
    tag_id: kids-bonus-quiz-pass
actions:
  - action: quizrooms.set_access_override
    data:
      mode: open_for
      duration_minutes: 30
```

### 5.6 School-Holiday Schedule Adjustment (Workday Sensor)
```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.workday_sensor
    to: "off"
actions:
  - action: quizrooms.set_day_schedule
    data:
      day: weekdays
      enabled: true
      windows:
        - start: "10:00"
          end: "12:00"
        - start: "16:00"
          end: "19:00"
```

### 5.7 Bedtime Routine — Instant Lockdown & End Game Night
```yaml
actions:
  - action: quizrooms.configure_access
    data:
      enabled: false
```

### 5.8 One-Tap End Game Night (Close All Rooms & Restore Lights)
```yaml
actions:
  - action: quizrooms.control_room
    data:
      action: close_all
```
