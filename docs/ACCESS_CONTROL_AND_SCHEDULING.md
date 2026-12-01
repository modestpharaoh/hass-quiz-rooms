# QuizRooms — Global Access Control, Weekly Schedule & Kids Screen-Time Governance

This document describes the architecture, state machine, persistence model, enforcement matrix, and UI behavior of QuizRooms' **Access Control & Parental Scheduling** subsystem (`custom_components/quizrooms/access_schedule.py`, introduced in **`v1.5.0`**).

---

## 1. Design Goals

1. **Admin-Only Dual Control (Zero Writable Entities):** Every access rule, schedule window, daily timer reset, and quick override is controllable from both the **QuizRooms Admin Sidebar Panel** (persistent header toggle + **Access & Schedule** tab) and **HA-Admin-only actions** (`quizrooms.configure_access`, `quizrooms.set_day_schedule`, `quizrooms.set_access_override`) — while live status and diagnostics are exposed via **strictly read-only `binary_sensor` and `sensor` entities** so non-admin Home Assistant accounts can never bypass parental rules.
2. **Kids Screen-Time Safety:** Combines a global kill switch, per-day multi-window open hours (or a linked Home Assistant `schedule.*` helper), and an optional daily active-playtime budget persisted across Home Assistant restarts.
3. **Graceful Closing Experience:** Defaults to **`finish_current_game`** so closing time never abruptly cuts off a round mid-question — warning players ahead of time, blocking new games/rematches, letting active games reach the finale (within a configurable max grace cap), and then cleanly closing and restoring Stage Lights.
4. **Hard Server-Side Enforcement:** Closure is enforced in backend HTTP views (`423 Locked`), WebSocket handlers (`quizrooms_closed` / `quizrooms_closing`), and Home Assistant actions — never just as a client-side overlay.
5. **Friendly Bilingual UX & Auto-Wake:** When closed, `/quizrooms/play` and `/quizrooms/tv` display a calm, bilingual (**English & Arabic/RTL**) Closed Screen with the reason, optional custom parent message, today's hours, and a live `1 Hz` countdown to next reopen — waking back into the Lobby / TV Overview automatically over WebSocket when QuizRooms opens.

---

## 2. Deterministic Access Evaluation Precedence

`AccessScheduleManager.evaluate()` evaluates effective availability in strict top-to-bottom priority using Home Assistant's local timezone (`homeassistant.util.dt.now()`):

```mermaid
flowchart TD
    A["Request / Boundary Evaluation (Local HA Time)"] --> B{"Master Switch Enabled?<br/>(enabled == true)"}
    B -- No --> C["CLOSED<br/>reason: manual_disabled"]
    B -- Yes --> D{"Active Parent Override?<br/>(now < override_until)"}
    D -- "override == closed_until" --> E["CLOSED<br/>reason: override_closed"]
    D -- "override == open_until" --> F["OPEN / CLOSING_SOON<br/>reason: override_open"]
    D -- None --> G{"Daily Playtime Limit Reached?<br/>(limit > 0 && used >= limit + bonus)"}
    G -- Yes --> H{"Active In-Progress Games AND<br/>closing_policy == finish_current_game?"}
    G -- No --> I{"Schedule Enabled?"}
    I -- No --> J["OPEN<br/>reason: open"]
    I -- Yes --> K{"Inside Open Window?<br/>(weekly OR ha_schedule == on)"}
    K -- Yes --> L{"Within closing_warning_minutes<br/>of close or daily limit?"}
    L -- Yes --> M["CLOSING_SOON (still open)<br/>banner + quizrooms_closing_soon event"]
    L -- No --> J
    K -- No --> H
    H -- "Yes & now < grace_deadline" --> N["GRACE_FINISHING<br/>close idle lobbies; block new rooms/rematches;<br/>let active games finish"]
    H -- "No / grace expired" --> O["CLOSED<br/>reason: outside_schedule<br/>or daily_limit_reached"]
```

### Key Precedence Rules
- **Master Kill Switch (`enabled: false`) wins over everything**, including active bonus passes, open windows, and `finish_current_game` — immediately closing rooms, disarming Stage Effects, and restoring lights.
- **Temporary Parent Overrides (`override_open` / `override_closed`)** sit directly below the Master Switch:
  - `open_for` / `grant_bonus_time` opens QuizRooms temporarily (stacking cleanly when pressed repeatedly up to `720` min) and tops up today's daily budget (`bonus_minutes_today`).
  - `close_for` locks QuizRooms immediately until `override_until` with an optional custom closed message.
  - Expired overrides prune themselves automatically on the next evaluation.
- **Daily Playtime Limit (`daily_limit_minutes > 0`)**: When reached, `next_open_at` automatically searches starting from **tomorrow** (local midnight if schedule is off, or the next scheduled open window on/after tomorrow) so the Closed Screen never displays a misleading same-day time.
- **Lockdown Scope (`all` vs. `kids_only`)**:
  - `all` *(default)* closes the entire QuizRooms experience (`/play` and `/tv`).
  - `kids_only` restricts scheduled/budget lockouts strictly to Early Learner / Kids Mode rooms and `audience="kids"` packs, keeping general trivia playable after kids' bedtime.

---

## 3. Configuration & Runtime Persistence Model

### 3.1 Persisted Config (`ConfigEntry.options["access_schedule"]`)

Saved atomically alongside `stage_effects` via `hass.config_entries.async_update_entry(...)` (zero blocking disk I/O):

```json
{
  "enabled": true,
  "schedule_enabled": false,
  "schedule_source": "weekly",
  "ha_schedule_entity": "",
  "lockdown_scope": "all",
  "closing_policy": "finish_current_game",
  "closing_warning_minutes": 5,
  "grace_max_minutes": 15,
  "daily_limit_minutes": 0,
  "bonus_step_minutes": 15,
  "custom_closed_message": "",
  "weekly": {
    "mon": { "enabled": true,  "windows": [{ "start": "16:00", "end": "19:00" }] },
    "tue": { "enabled": true,  "windows": [{ "start": "16:00", "end": "19:00" }] },
    "wed": { "enabled": true,  "windows": [{ "start": "16:00", "end": "19:00" }] },
    "thu": { "enabled": true,  "windows": [{ "start": "16:00", "end": "19:00" }] },
    "fri": { "enabled": true,  "windows": [{ "start": "15:00", "end": "21:00" }] },
    "sat": { "enabled": true,  "windows": [{ "start": "10:00", "end": "21:00" }] },
    "sun": { "enabled": true,  "windows": [{ "start": "10:00", "end": "20:00" }] }
  }
}
```

**Validation & Sanitization Bounds:**
- Integer fields reject booleans (`isinstance(val, bool)`) and enforce strict ranges:
  - `daily_limit_minutes`: `0–720` (`0` = unlimited)
  - `closing_warning_minutes`: `0–30` (default `5`)
  - `grace_max_minutes`: `1–60` (default `15`)
  - `bonus_step_minutes`: `5–120` (default `15`)
  - Override `duration_minutes`: `5–720`
- Weekly windows: max **`3` windows/day**; `start` matches `00:00–23:59`; `end` matches `00:00–23:59` or `"24:00"` (midnight); `end > start`; overlapping/adjacent windows are automatically sorted and merged.
- `ha_schedule_entity`: empty string or strict `^schedule\.[a-z0-9_]{1,100}$`.
- `custom_closed_message`: control characters stripped, whitespace collapsed, clamped to `160` characters, and always rendered via `esc()` / `textContent` on all clients (XSS-safe).

### 3.2 Anti-Restart Runtime Persistence (`homeassistant.helpers.storage.Store`)

Daily playtime counters and active overrides are persisted via Home Assistant's async-native `Store(hass, version=1, key="quizrooms.access_runtime")`:

```json
{
  "date": "2026-11-27",
  "playtime_seconds": 2100.0,
  "bonus_minutes_today": 15,
  "games_played_today": 3,
  "override_mode": "none",
  "override_until_iso": null,
  "override_message": ""
}
```

- **Debounced Writes:** Flushed at most once every `60s` during active play, immediately on parent override/reset actions, and once during `coordinator.async_shutdown()`.
- **Local Midnight Rollover:** Whenever local `dt_util.now().date().isoformat() != runtime.date`, counters reset cleanly to `0`.

---

## 4. Event-Driven Precision Scheduler & Zero-Leak Lifecycle

QuizRooms avoids busy polling loops by computing the exact next state boundary:
- **`_schedule_boundary_task`:** Single tracked `asyncio.Task` sleeping until the earliest upcoming boundary (`next_open_at`, `next_close_at`, `closing_warning_minutes` lead time, `override_until`, `grace_deadline`, or local midnight), clamped to `[1.0s, 3600.0s]` so DST clock shifts are re-evaluated safely without drift.
- **`_playtime_task`:** Lightweight 30-second monotonic accrual loop that runs **only** while at least one unpaused room matching the active `lockdown_scope` has `status == "in_progress"`. Starts automatically in `async_start_game()`, flushes/pauses cleanly on `async_pause_room()`, and flushes/stops automatically when games finish, close, or expire.
- **`_finale_close_task`:** When the final active game reaches `PHASE_FINALE` during `grace_finishing`, gives players a `15s` podium celebration beat (`FINALE_GRACE_CELEBRATION_SECONDS`) before transitioning cleanly to `closed`.
- **`_ha_schedule_unsub` & `_schedule_event_tasks`:** When `schedule_source == "ha_schedule"`, subscribes via `async_track_state_change_event(hass, [ha_schedule_entity], ...)` and tracks any spawned transition tasks in a set with `add_done_callback(discard)`. Switching back to `weekly` or unloading immediately unsubscribes.
- **Shutdown Cleanup (`coordinator.async_shutdown()`):** Cancels `_schedule_boundary_task`, `_playtime_task`, `_finale_close_task`, and `_schedule_event_tasks`, unsubscribes `_ha_schedule_unsub`, and force-flushes `Store`.

---

## 5. Server-Side Enforcement Matrix & Protocol

### 5.1 Shared `availability` Payload

Included in `GET /quizrooms/api/public/bootstrap`, WS `hello`, WS `lobby_update`, WS `tv_mode_changed`, WS `availability_update`, and `GET /quizrooms/api/admin/state`:

```json
{
  "open": false,
  "state_detail": "closed",
  "reason": "outside_schedule",
  "lockdown_scope": "all",
  "closing_policy": "finish_current_game",
  "next_open_at": "2026-11-28T10:00:00+02:00",
  "next_open_at_ms": 1795852800000,
  "next_close_at": null,
  "next_close_at_ms": null,
  "next_change_at": "2026-11-28T10:00:00+02:00",
  "next_change_action": "open",
  "grace_deadline_ms": null,
  "override_mode": "none",
  "override_until": null,
  "override_until_ms": null,
  "daily_minutes_used": 45,
  "daily_limit_minutes": 60,
  "bonus_minutes_today": 0,
  "daily_minutes_remaining": 15,
  "games_played_today": 3,
  "today_windows": [{ "start": "16:00", "end": "19:00" }],
  "custom_closed_message": "Time for homework!",
  "closing_soon_reason": null,
  "server_time_ms": 1795816800000
}
```

### 5.2 Endpoint & Action Enforcement Matrix

| Endpoint / Action | `open` / `closing_soon` | `grace_finishing` (`all`) | `closed` (`all`) | `closed` (`kids_only`) |
| --- | --- | --- | --- | --- |
| `GET /quizrooms/play` & `/quizrooms/tv` | Serve SPA HTML | Serve SPA HTML | Serve SPA HTML *(renders Closed Screen)* | Serve SPA HTML |
| `GET /quizrooms/api/public/bootstrap` | Normal + `availability` | `can_create_room: false` + `availability` | `rooms: []`, `room: null`, `can_create_room: false` | Hides `kids_mode` rooms + `availability` |
| `POST /quizrooms/api/public/avatar` | Allowed | `423 Locked` | `423 Locked` (`quizrooms_closed`) | Allowed |
| `POST /quizrooms/api/public/tv_mode` | Allowed | Allowed | `423 Locked` (`quizrooms_closed`) | Blocked if following a `kids_mode` room (`423 Locked`) |
| `WS connect` (`lobby` / `tv` / `room`) | Allowed | Allowed | Allowed *(read-only so clients auto-wake on reopen)* | Allowed |
| `WS create_room` | Allowed | Error `quizrooms_closing` | Error `quizrooms_closed` | Blocked if `kids_mode=True` or any pack has `audience="kids"` |
| `WS join_room` | Allowed | Reconnects to running games allowed; new joins blocked | Error `quizrooms_closed` | Blocked for kids rooms |
| `WS start_game` / `play_again` | Allowed | Error `quizrooms_closing` | Error `quizrooms_closed` | Blocked for kids rooms |
| `WS submit_answer` / `next_step` / `submit_bonus_wager` | Allowed | Allowed for `in_progress` rooms | Error `quizrooms_closed` | Allowed for general rooms |
| `HA quizrooms.create_room` *(HA Admin)* | Allowed | Blocked unless `bypass_schedule: true` | Blocked unless `bypass_schedule: true` | Blocked for kids rooms unless `bypass_schedule: true` |
| `HA quizrooms.configure_access`, `set_day_schedule` & `set_access_override` *(HA Admin)* | **HA Admin Only** | **HA Admin Only** | **HA Admin Only** | **HA Admin Only** |
| `POST /quizrooms/api/admin/schedule` & `/override` | **Always Allowed (HA Admin)** | **Always Allowed (HA Admin)** | **Always Allowed (HA Admin)** | **Always Allowed (HA Admin)** |

---

## 6. Frontend UX Summary

- **Mobile/Tablet (`/quizrooms/play`) & 16:9 Studio TV (`/quizrooms/tv`):**
  - Renders a persistent, bilingual (`QuizRooms is Closed for Now` / `كويز رومز مغلق حالياً`) `#closed-screen` / `#tv-closed-screen` with a custom local inline SVG moon emblem (explicit `width`/`height`), reason pill, optional custom parent message, today's play hours strip, and a `1 Hz` live countdown to `next_open_at_ms`.
  - Pauses TV attract-carousel rotation while closed to save TV CPU/GPU, respects Overscan Safe Zone and `data-tv-perf="lite"` / `data-mobile-perf="lite"`, and auto-wakes back into the Lobby / Overview the instant `availability_update` reports `open: true`.
  - Displays a lightweight top `#availability-banner` during `closing_soon` (amber with `1 Hz` countdown), `grace_finishing` (coral), and `kids_only` lockdown (teal info pill).
- **Admin Sidebar Panel (`<quizrooms-admin-panel>`):**
  - Persistent **Open / Closed Master Toggle** pill in the top header bar (visible from all 4 tabs).
  - Dedicated **Access & Schedule** tab with Today's Playtime progress bar, quick parent override bar (`+15m / +30m / +60m Bonus`, `Lock 1 hr / 2 hrs`, `Clear Override`, `Reset Today's Timer`), built-in 7-day multi-window editor with one-click presets (*School Week*, *Weekends Only*, *Daily 15:00–19:00*, *Copy Mon → Weekdays/All*), auto-discovered HA `schedule.*` helper dropdown, daily limit preset chips, closing policy, lockdown scope, custom message, and dirty-state Save/Discard guards.

---

## 7. Security & LAN-Only Invariants

- **Strict Admin-Only Control Surface (Zero Writable Entities + Admin Services):** QuizRooms exposes **zero writable Home Assistant entities** (`PLATFORMS = ("binary_sensor", "sensor")`), so non-admin HA accounts (e.g., kids) cannot toggle schedules, reset daily playtime, or lift lockdowns from dashboards or Developer Tools. `/quizrooms/api/admin/schedule` and `/quizrooms/api/admin/schedule/override` enforce `requires_auth = True` + `_require_ha_admin(request)` (`403` for non-admin HA users), and all **10 mutating/device-acting HA services** (`configure_access`, `set_day_schedule`, `set_access_override`, `configure_stage`, `trigger_stage_cue`, `control_room`, `set_tv_display`, `configure_server`, `open_tv_dashboard`, `create_room`) are registered via `homeassistant.helpers.service.async_register_admin_service` (raising `Unauthorized` for non-admin users).
- **Stage Lights Restored on Lockdown:** Closing rooms due to Master Switch OFF, schedule close, or daily limit automatically disarms `stage_room_code`, cancels active stage pulses, and restores snapshotted lights.
- **LAN-Only Event Bus Gate:** `quizrooms_availability_changed` and `quizrooms_closing_soon` are strictly gated behind `coordinator.is_stage_events_allowed()` (`allow_external_access == False`).
- **Verified by Automated Tests:** Full coverage in `tests/test_access_schedule.py` (window math, precedence, midnight rollover, `Store` restart persistence, graceful vs. immediate close, `kids_only` scope, `423` HTTP & WS enforcement, HA `schedule.*` tracking, input/XSS hardening, and zero-leak unload).
