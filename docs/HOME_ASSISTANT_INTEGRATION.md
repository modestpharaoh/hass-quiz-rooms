# QuizRooms — Home Assistant Native Entities, Actions & Automation Guide

This document is the canonical design and reference guide for QuizRooms' **Home Assistant integration surface** (**36 native entities** across 6 platforms, **8 streamlined actions**, and **4 LAN-only Event Bus events**, as of **`v1.5.0`**).

---

## 1. Zero-Duplication Architecture Philosophy

Every Home Assistant capability in QuizRooms has **one canonical home** to avoid overlapping entities and redundant services:

1. **Stateful Toggles, Pickers, Counters & One-Shot Triggers → Native Entities**
   - Exposed across 6 platforms (`switch`, `binary_sensor`, `sensor`, `select`, `number`, `button`).
   - All **36 entities** attach to the single **`QuizRooms`** Home Assistant Service Device (`DeviceEntryType.SERVICE`, `configuration_url="homeassistant://quizrooms"`) via `build_device_info(entry.entry_id)`.
   - Zero polling: entities subscribe to `coordinator.add_entity_listener(self.async_write_ha_state)` on `async_added_to_hass()`, unsubscribe cleanly in `async_will_remove_from_hass()`, and `coordinator.async_shutdown()` clears all remaining listener references.
   - Works natively with Home Assistant Dashboards, Scenes, Automations, and Assist voice control.
2. **Parameterized Commands & Structured Queries → Minimal Custom Actions**
   - Only operations that genuinely require structured arguments or return a `response_variable` (`SupportsResponse.ONLY` / `OPTIONAL`) exist as `quizrooms.*` actions.
   - Legacy single-purpose duplicate services (`tv_set_mode`, `pause_room`, `close_room`, `reload_packs`) were consolidated into native entities and unified actions in `v1.5.0`.
3. **Reactive Lifecycle Signals → LAN-Only HA Event Bus**
   - All 4 events (`quizrooms_phase_changed`, `quizrooms_finale`, `quizrooms_availability_changed`, `quizrooms_closing_soon`) are strictly gated behind `coordinator.is_stage_events_allowed()` (`allow_external_access == False`) so internet visitors can never trigger home automations.

---

## 2. Complete Native Entity Surface (36 Entities)

### 2.1 Primary Controls & Status (Main Device Section — 13 Entities)

| Platform | Entity ID | State / Options | Attributes & Behavior |
| --- | --- | --- | --- |
| `switch` | **`switch.quizrooms_enabled`** | `on` / `off` | **Global Master Kill Switch.** Turning `off` immediately locks `/play` & `/tv`, closes active rooms, disarms Stage Effects & restores lights, and displays the bilingual Closed Screen. |
| `binary_sensor` | **`binary_sensor.quizrooms_open`** | `on` / `off` | Live effective open/closed status respecting master switch, schedule, daily playtime cap, and parent overrides. Attributes: `state_detail`, `reason`, `lockdown_scope`, `closing_policy`, `next_open_at`, `next_close_at`, `override_mode`, `override_until`, `daily_minutes_used`, `daily_limit_minutes`, `daily_minutes_remaining`, `today_windows`, `custom_closed_message`. |
| `sensor` | **`sensor.quizrooms_daily_playtime`** | Integer (`min`) | Active gameplay minutes used today (`device_class: duration`, `state_class: total_increasing`, persisted across restarts via HA `Store`). Attributes: `date`, `limit_minutes`, `bonus_minutes_today`, `remaining_minutes`, `games_played_today`. |
| `sensor` | **`sensor.quizrooms_next_schedule_change`** | ISO Timestamp | Next scheduled open or close transition (`device_class: timestamp`). Attributes: `next_action` (`open` \| `close`), `reason`, `state_detail`. |
| `button` | **`button.quizrooms_grant_bonus_time`** | Press | One-tap parent pass granting `+15 min` (configurable `bonus_step_minutes`) temporary open override & daily budget top-up. |
| `switch` | **`switch.quizrooms_stage_effects`** | `on` / `off` | Enables/disables built-in Stage Effects. `unavailable` when `allow_external_access` is `true`; turning `off` disarms any armed room, cancels auto-return, and restores lights. |
| `select` | **`select.quizrooms_stage_room`** | `["None"] + [active room codes]` | Selecting a room code arms Stage Effects & auto-follows on TV; selecting `"None"` disarms & restores lights. `unavailable` when Stage Effects are off or External Access is on. Attributes: `room_name`, `phase`, `round`, `total_rounds`, `suspended`, `auto_return_at_ms`. |
| `select` | **`select.quizrooms_tv_followed_room`** | `["Overview"] + [active room codes]` | Displays & steers TV Follow mode (`is_admin=True`). Attributes: `mode`, `room_code`, `room_name`, `theme`, `stage_room_code`. |
| `binary_sensor` | **`binary_sensor.quizrooms_stage_active`** | `on` / `off` | `on` only when a room is armed, Stage Effects are enabled & LAN-only, and not suspended in Overview. Attributes: `stage_room_code`, `stage_room_name`, `phase`, `suspended`, `external_locked`. |
| `sensor` | **`sensor.quizrooms_active_games`** | Integer (`>= 0`) | `state_class: measurement`. Attributes: `max_rooms`, `room_codes`, `rooms`. |
| `sensor` | **`sensor.quizrooms_active_players`** | Integer (`>= 0`) | `state_class: measurement`. Connected players across all rooms. Attributes: `by_room`. |
| `button` | **`button.quizrooms_restore_stage_lights`** | Press | Immediately restores snapshotted pre-game lights (`unavailable` in External Access mode). |
| `button` | **`button.quizrooms_close_all_rooms`** | Press | One-tap **"End Game Night"** — closes all active rooms, disarms Stage Effects, resets TV to Overview, and restores lights. |

### 2.2 Configuration Entities (`EntityCategory.CONFIG` — 22 Entities)

| Platform | Entity ID | Values / Range | Purpose |
| --- | --- | --- | --- |
| `number` | **`number.quizrooms_max_rooms`** | `1–50` (default `5`) | Max concurrent rooms (persisted via `RestoreEntity`; graceful mid-game lowering). |
| `number` | **`number.quizrooms_daily_time_limit`** | `0–720` min (step `5`, default `0`) | Daily active gameplay limit in minutes (`0` = Unlimited). |
| `number` | **`number.quizrooms_stage_auto_return_seconds`** | `5–300` s (step `5`, default `30`) | Delay before auto-returning TV to the staged room from Overview (LAN-only). |
| `switch` | **`switch.quizrooms_schedule_enabled`** | `on` / `off` | Enable/disable automatic open-hours schedule enforcement without erasing saved weekday windows. |
| `switch` *(x7)* | **`switch.quizrooms_schedule_monday`** … **`switch.quizrooms_schedule_sunday`** | `on` / `off` | Per-weekday enable/lock toggles for the built-in weekly schedule. Attributes expose `day`, `windows` (`["16:00-19:00"]`), and `window_ranges`. |
| `select` | **`select.quizrooms_schedule_source`** | `weekly` \| `ha_schedule` | Switch between QuizRooms' built-in Mon–Sun multi-window schedule and a linked HA `schedule.*` helper. |
| `select` | **`select.quizrooms_closing_policy`** | `finish_current_game` \| `close_immediately` | Choose whether active games finish cleanly or close immediately at closing time. |
| `select` | **`select.quizrooms_lockdown_scope`** | `all` \| `kids_only` | Lock all of QuizRooms or restrict scheduled/budget lockouts strictly to Early Learner / Kids Mode. |
| `select` | **`select.quizrooms_tv_theme`** | `auto` \| `light` \| `dark` | Push TV Studio theme override (works in HA Scenes). |
| `select` | **`select.quizrooms_stage_light_preset`** | `off` \| `studio_showdown` \| `subtle_cue` \| `dramatic_pulse` | Switch light choreography style per Scene (LAN-only). |
| `select` | **`select.quizrooms_stage_speaker_preset`** | `off` \| `finale_only` \| `winner_and_finale` \| `full_show_host` | Switch speaker announcer verbosity per Scene (LAN-only). |
| `switch` | **`switch.quizrooms_stage_allow_tv_overview`** | `on` / `off` | Allow/lock switching TV to Overview while a room is staged (LAN-only). |
| `switch` | **`switch.quizrooms_stage_suspend_on_overview`** | `on` / `off` | Suspend Stage Effects when TV switches to Overview (LAN-only). |
| `switch` | **`switch.quizrooms_stage_auto_return`** | `on` / `off` | Enable/disable auto-returning TV to the staged room from Overview (LAN-only). |
| `button` | **`button.quizrooms_reset_daily_playtime`** | Press | Reset today's accrued playtime, bonus minutes, and game counter back to `0`. |
| `button` | **`button.quizrooms_reload_packs`** | Press | Reload built-in & custom packs from disk off the event loop without disrupting active games. |

> **Design Note — Why Per-Day `switch` Entities + `set_day_schedule` Action Instead of 14+ `time.*` Entities?**  
> Home Assistant's `time` platform only holds a single `HH:MM` timestamp and cannot model multiple open windows per day (e.g., after homework + after dinner). Combining 7 clean `CONFIG` weekday switches + `quizrooms.set_day_schedule` + optional `schedule.*` helper support gives full HA automation control without flooding the Device page with 14–42 `time.*` entities.

### 2.3 Diagnostic Entity (`EntityCategory.DIAGNOSTIC` — 1 Entity)

| Platform | Entity ID | State | Attributes |
| --- | --- | --- | --- |
| `sensor` | **`sensor.quizrooms_installed_packs`** | Integer (e.g. `61`) | `builtin_count`, `custom_count`, `early_learner_count`, `total_questions`. |

---

## 3. Custom Actions / Services Reference (8 Actions)

> **Authorization Model:** All **6 mutating / device-acting actions** (`control_room`, `open_tv_dashboard`, `trigger_stage_cue`, `create_room`, `set_day_schedule`, `set_access_override`) are registered with Home Assistant's `async_register_admin_service`, requiring an **HA Admin** user (or an internal automation/script context) so non-admin accounts cannot lift parental schedules, bypass lockdowns, or drive smart-home devices. The **2 read-only query actions** (`get_active_rooms`, `get_packs`) remain available to any authenticated HA user.

| Action | Access | Response Mode | Parameters | Purpose & Security Notes |
| --- | --- | --- | --- | --- |
| **`quizrooms.control_room`** | **HA Admin** | None | `room_code`, `action` (`start` \| `pause` \| `resume` \| `toggle_pause` \| `next_step` \| `play_again` \| `close`), optional `reason` | Unified lifecycle command for active rooms (ideal for physical Zigbee/BLE couch clickers). |
| **`quizrooms.open_tv_dashboard`** | **HA Admin** | None | `entity_id` (`media_player`), optional `url` | Launch `/quizrooms/tv` on connected LG webOS, Android TV / Google TV, or Samsung Smart TVs. |
| **`quizrooms.trigger_stage_cue`** | **HA Admin** | None | `effect` (`amber_countdown` \| `reveal_green` \| `reveal_red` \| `test_speaker` \| `restore_lights`), optional `language` | Fire an immediate Stage Effects cue (strictly blocked with `HomeAssistantError` in External Access mode). |
| **`quizrooms.get_active_rooms`** | Any HA User (Read-Only) | `SupportsResponse.ONLY` | Optional filters: `status`, `visibility`, `kids_mode` | Returns `{active_count, max_rooms, room_codes, stage_room_code, tv, rooms}` (redacted — zero `host_token` or `session_token` leakage). |
| **`quizrooms.get_packs`** | Any HA User (Read-Only) | `SupportsResponse.ONLY` | Optional filters: `language`, `audience` (`all`/`standard`/`kids`), `open_ended` | Returns `{count, pack_ids, packs}`. |
| **`quizrooms.create_room`** | **HA Admin** | `SupportsResponse.OPTIONAL` | `pack_ids`, optional `room_name`, `host_nickname`, `round_count`, `timer_seconds`, `difficulty`, `visibility`, `kids_mode`, `kids_try_again`, `kids_auto_advance`, `bonus_round`, `arm_stage`, `follow_on_tv`, `tv_entity_id`, `bypass_schedule` (default `false`) | One-tap automated room launcher returning `{room_code, room_name, join_url, tv_url, stage_armed}` (never returns `host_token`). Respects access schedule unless `bypass_schedule: true`. |
| **`quizrooms.set_day_schedule`** | **HA Admin** | None | `day` (`mon`..`sun` \| `weekdays` \| `weekend` \| `all`), optional `enabled`, optional `windows` (`[{start, end}]`, max 3) | Programmatically update per-day open windows (e.g., school holiday automations). |
| **`quizrooms.set_access_override`** | **HA Admin** | None | `mode` (`open_for` \| `close_for` \| `clear`), optional `duration_minutes` (`5–720`), optional `custom_message` (max 160 chars) | Grant temporary bonus open time, temporarily lock QuizRooms, or clear an active override. |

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
    entity_id: switch.quizrooms_stage_effects
    state: "on"
actions:
  - action: quizrooms.get_active_rooms
    data: { status: lobby }
    response_variable: active
  - if:
      - condition: template
        value_template: "{{ active.room_codes | length == 1 }}"
    then:
      - action: select.select_option
        target:
          entity_id: select.quizrooms_stage_room
        data:
          option: "{{ active.room_codes[0] }}"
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
        entity_id: select.quizrooms_stage_room
        state: "None"
actions:
  - action: quizrooms.control_room
    data:
      room_code: "{{ states('select.quizrooms_stage_room') }}"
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

### 5.7 Bedtime Routine — Instant Lockdown
```yaml
actions:
  - action: switch.turn_off
    target:
      entity_id: switch.quizrooms_enabled
```
