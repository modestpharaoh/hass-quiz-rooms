# QuizRooms Architecture & Design

This document describes the end-to-end backend, networking, security, real-time messaging, and gameplay engine architecture of the **QuizRooms** Home Assistant custom integration (`custom_components/quizrooms`).

---

## 1. Design Principles

1. **Local-First & Zero External Dependencies:** No external CDNs, no cloud APIs, no telemetry, and no third-party Python `requirements` in `manifest.json`. Every HTML page, stylesheet, JavaScript module, QR generator, Web Audio synthesizer, local WOFF font file, avatar, pack cover, flag, map silhouette, logo, early-learning illustration, and diagram SVG (1,071 SVGs across 61 built-in packs / 4,299 questions) is served locally by Home Assistant.
2. **Defense-in-Depth LAN Isolation:** Guest phones and Smart TVs join without Home Assistant credentials, so every unauthenticated route is strictly protected by a fail-closed `NetworkGuard` allowing only RFC 1918 / IPv6 ULA / link-local / admin-configured CIDRs by default.
3. **Strict Home Assistant Async Compliance:** Zero blocking filesystem I/O inside any `async def` coroutine. Disk scans, pack loading, ZIP imports, asset reads, and media pinning are offloaded via `hass.async_add_executor_job`.
4. **Snapshot Isolation:** Running games snapshot their selected questions and pin referenced media bytes in memory on `start_game`, preventing mid-game pack edits or deletions from disrupting live rooms.
5. **Multi-Room Concurrency & Self-Healing Cleanup:** Multiple independent public/private rooms run concurrently up to the configured `max_rooms` limit (`sensor.quizrooms_max_rooms`, updated via `quizrooms.configure_server`), with automatic idle TTL expiration (15 min lobbies, 2 hr active/finished rooms).

---

## 2. High-Level System Architecture

```mermaid
flowchart TD
    subgraph HA["Home Assistant Core"]
        CF["ConfigFlow & OptionsFlow\n(config_flow.py)"]
        INIT["Integration Entrypoint\n(__init__.py)"]
        DEV["Service Device: QuizRooms"]
        NUM["13 Read-Only HA Entities\nbinary_sensor (5) | sensor (8)"]
        SVC["HA Actions (12: 10 Admin-Only + 2 Read-Only)\nconfigure_access | set_day_schedule | set_access_override\nconfigure_stage | trigger_stage_cue | control_room\nset_tv_display | configure_server | open_tv_dashboard\ncreate_room | get_active_rooms | get_packs"]
        BUS["HA Event Bus (LAN-Only)\nquizrooms_phase_changed | quizrooms_finale\nquizrooms_availability_changed | quizrooms_closing_soon"]
        ER["Entity Registry & States"]
    end

    subgraph CORE["QuizRooms Runtime Core"]
        COORD["QuizRoomsCoordinator\n(coordinator.py)"]
        ENG["QuizEngine\n(engine.py + models.py)"]
        NORM["Arabic/Latin Normalizer\n(normalization.py)"]
        PACKS["PackRegistry & Importer\n(packs.py)"]
        AVT["AvatarStore\n(avatars.py)"]
        NG["NetworkGuard\n(network_guard.py)"]
        SCHED["AccessScheduleManager\n(access_schedule.py)"]
        TVL["Smart TV Launcher\n(tv_launcher.py)"]
        STAGE["StageDirector\n(stage_effects.py)"]
    end

    subgraph HTTP["HTTP Views & WebSocket Hub (views.py)"]
        PUB["LAN-Guarded Guest & TV Views\n/play | /tv | /ws | /assets | /media | /avatar"]
        ADM["HA Admin Views & Panel\n/admin-panel.js (+ qrcode.js) | /api/admin/*"]
    end

    subgraph CLIENTS["Clients & Devices"]
        PHONE["Guest Phones\n(/quizrooms/play)"]
        TVUI["16:9 Studio TV Dashboard\n(/quizrooms/tv)"]
        PANEL["HA Admin Sidebar Panel\n(<quizrooms-admin-panel>)"]
        SMARTTV["Connected Smart TVs\n(webOS | Android TV | Samsung)"]
        SMARTFX["Stage Lights & TTS Speakers\n(light.* | media_player.* | tts.*)"]
    end

    CF --> INIT
    INIT --> COORD
    INIT --> SVC
    DEV --- NUM
    COORD --> ENG
    COORD --> PACKS
    COORD --> AVT
    COORD --> NG
    COORD --> BUS
    COORD --> STAGE
    COORD --> NUM
    ENG --> NORM
    ENG --> PACKS
    ENG --> AVT
    TVL --> ER
    TVL --> SMARTTV
    STAGE --> SMARTFX
    SVC --> COORD
    SVC --> TVL

    PUB --> NG
    PUB --> COORD
    ADM --> COORD
    ADM --> TVL

    PHONE <-->|HTTP + WS| PUB
    TVUI <-->|HTTP + WS| PUB
    PANEL <-->|fetchWithAuth + callService| ADM
```

---

## 3. Module Responsibilities

| Module | File | Responsibility |
| --- | --- | --- |
| **Entrypoint** | `custom_components/quizrooms/__init__.py` | Sets up `QuizRoomsCoordinator`, migrates/cleans up retired `v1.x` writable entities (`_async_cleanup_retired_entities`), registers HTTP/WS views once, registers custom sidebar icon (`quizrooms:logo`) and Admin Sidebar Panel (`?v=VERSION&k=TOKEN`), registers **10 HA-Admin-only actions** (`configure_access`, `set_day_schedule`, `set_access_override`, `configure_stage`, `trigger_stage_cue`, `control_room`, `set_tv_display`, `configure_server`, `open_tv_dashboard`, `create_room`) + **2 read-only query actions** (`get_active_rooms`, `get_packs`), binds dynamic `OptionsFlow` listener, and forwards the 2 read-only entity platforms (`binary_sensor`, `sensor`). |
| **Coordinator** | `custom_components/quizrooms/coordinator.py` | Owns live runtime state, multiplexed WebSocket client registry (`set[WSClient]`), per-room question countdown `asyncio.Task` timers, tracked auto-reveal, Early Learner auto-advance (`3.2s`), Stage Overview auto-return, precision schedule boundary & active-playtime accrual tasks (cancelled cleanly on shutdown), 60-second TTL cleanup loop, `TVState` & `stage_room_code` synchronization, availability transition enforcement, entity change callbacks, and executor offloading (`async_run_in_executor`). |
| **Access & Schedule Manager** | `custom_components/quizrooms/access_schedule.py` | Evaluates global access switch, temporary parent overrides (`open_until` / `closed_until`), daily active playtime budget (persisted via HA async `Store` `quizrooms.access_runtime`), per-day weekly multi-window schedules (1–3 windows/day with overlap merging & `24:00` end), optional Home Assistant `schedule.*` helper integration, graceful closing (`finish_current_game` vs `close_immediately`), and `all` vs `kids_only` lockdown scope enforcement (`HTTP 423 Locked` & WS `quizrooms_closed`). |
| **Game Engine** | `custom_components/quizrooms/engine.py` | Pure domain engine: room creation, 1-room-per-browser enforcement, globally unique preset avatar reservation, difficulty filtering, question snapshotting (including lockstep shuffling of `choices`, `choice_media_ids`, and `choice_colors`), 1–N one-time confidence wager pool, blind Final Bonus Round (`PHASE_BONUS_WAGER`), **Early Learner Mode** (`kids_mode`, `wager_mode="none"`, untimed `timer_seconds=0`, Star `+1`/`0` scoring, server-side `try_again` without answer leakage, and joyful All-Star finale awards), answer evaluation, duplicate-answer rejection, host overrides, leaderboards, finale awards, and anti-leakage state serialization with redacted public player IDs (`plr_<12-hex>`). |
| **Data Models** | `custom_components/quizrooms/models.py` | Typed dataclasses (`Pack`, `Question`, `SnapshotQuestion`, `MediaAsset`, `RoomSettings`, `Room`, `Player`, `PlayerSubmission`). |
| **Pack Registry & Importer** | `custom_components/quizrooms/packs.py` | Loads built-in (`packs/`, 61 packs / 4,299 questions including 24 Early Learner packs / 1,235 questions) and custom (`<config>/quizrooms/packs/`) packs, maps question media, per-choice `choice_images`, and covers to salted opaque SHA-256 IDs, pins active room media bytes (including `choice_media_ids`) in memory (pruned immediately on Finale, room close, and shutdown), and securely validates/extracts `.json` and `.zip` uploads. |
| **Normalization** | `custom_components/quizrooms/normalization.py` | Latin + Arabic text normalization (Tashkeel/Tatweel stripping, Alef/Teh Marbuta/Alef Maksura folding, Eastern Arabic/Persian digit conversion, article stripping), Levenshtein + `SequenceMatcher` fuzzy matching, canonical duplicate keys, and Arabic-aware `starts_with` prefix matching. |
| **Avatars** | `custom_components/quizrooms/avatars.py` | Serves 20 bundled studio SVG avatars and validates/stores in-memory custom user photo uploads (bounded body check, magic-byte check for PNG/JPEG/WebP/GIF, max 256 KB, SVG rejected on user upload). |
| **Network Guard** | `custom_components/quizrooms/network_guard.py` | Strict fail-closed LAN access policy with trusted reverse-proxy `X-Forwarded-For` walking, Cloudflare Tunnel (`CF-Connecting-IP`) / Nabu Casa (`X-Hass-Source`) remote detection, and custom CIDR whitelist support. |
| **Smart TV Launcher** | `custom_components/quizrooms/tv_launcher.py` | Discovers connected supported Smart TV `media_player` entities via HA Entity Registry (`webostv`, `androidtv`, `androidtv_remote`, `samsungtv`, `samsungtv_smart`, `samsungtv_tizen`) and dispatches native URL-open commands with fallbacks. |
| **Event Bus & Stage Director** | `custom_components/quizrooms/stage_effects.py` | Builds privacy-safe `quizrooms_phase_changed` & `quizrooms_finale` event payloads, discovers connected `light.*` / `media_player.*` / `tts.*` entities, runs non-blocking RGB/dimmer light presets with pre-game scene snapshot & restoration, and dispatches sanitized multilingual TTS announcements (`auto`, `en`, `ar`, `de`, `fr`, `es`, `pt` + independent `speaker_read_qa` + Piper voice/locale mapping & optional predefined volume) — strictly gated on LAN-Only mode and explicit admin room arming (`stage_room_code`). |
| **HTTP & WS Views** | `custom_components/quizrooms/views.py` | Implements all `HomeAssistantView` endpoints, CSWSH-guarded WebSocket routing (`WSClient`) with per-socket flood rate limiting, capability-token protected sidebar JS assets, immutable 1-year `Cache-Control` for `?v=` versioned static assets, strict sandbox CSP headers for media/avatars, bundled `qrcode.js` + `admin-panel.js` delivery, and Admin APIs (`/api/admin/state`, `/api/admin/stage`, `/api/admin/packs/import`, `/api/admin/packs/{id}/preview`, `/api/admin/open_tv`, etc.). |
| **HA Entities** | `binary_sensor.py`, `sensor.py` | Exposes **13 strictly read-only** reactive push entities (`5` `binary_sensor` + `8` `sensor`) grouped under a single `QuizRooms` `DeviceEntryType.SERVICE` device (`binary_sensor.quizrooms_open`, `master_enabled`, `schedule_enabled`, `stage_active`, `stage_effects_enabled`; `sensor.quizrooms_active_games`, `active_players`, `daily_playtime`, `next_schedule_change`, `stage_room`, `tv_status`, `max_rooms`, `installed_packs`) with private-room redaction across all entity states and attributes. |

---

## 4. Game Room State Machine & Scoring Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Lobby: create_room\n(room_code, host_token)

    Lobby --> Lobby: join_room / update_settings / update_avatar
    Lobby --> Question: start_game\n(snapshot questions + optional bonus question,\nfilter difficulty, pin media, init 1..N wager chips)
    Lobby --> Closed: close_room / 15m idle TTL

    Question --> Question: submit_answer (lock answer + wager chip)\npause_room / resume_room
    Question --> Reveal: timer expires OR\nall connected players locked in (+0.7s beat) OR\nhost Reveal Now

    Reveal --> Reveal: override_answer\n(Host/Admin approve or mark wrong\nfor Free-Text / Open-Ended / Duplicate)
    Reveal --> Question: next_step (more regular rounds remaining)
    Reveal --> BonusWager: next_step (regular rounds done & bonus_round=true)
    BonusWager --> BonusWager: submit_bonus_wager (blind ±5..±15 or ±5..±30)
    BonusWager --> Question: all connected players wagered OR\nhost Reveal Bonus Question
    Reveal --> Finale: next_step (last round / bonus complete)

    Finale --> Lobby: play_again\n(reset scores, wagers, bonus_wagers, used_answers;\nkeep players & room code)
    Finale --> Closed: close_room / 2h idle TTL
    Question --> Closed: close_room / 2h idle TTL
    BonusWager --> Closed: close_room / 2h idle TTL
    Reveal --> Closed: close_room / 2h idle TTL
    Closed --> [*]
```

### Confidence Wagering, Blind Bonus Round, Early Learner Mode & Scoring Rules
- **Rounds & Timers:** Regular rounds in multiples of `5` from `5` to `25` (`5, 10, 15, 20, 25`), capped automatically for small custom packs. Question timers support `0` (`No Timer / Relaxed`, used by default in Early Learner Mode), `20`, `30`, `45`, and `60` seconds (`ALLOWED_TIMERS`). When `timer_seconds == 0`, `question_ends_at` is `None` and no countdown task is scheduled.
- **One-Time Confidence Wager Pool (`1..N`):** Each player starts with chips `1` through `N` (where `N = regular_rounds`). Each chip can be spent **once** per game. If omitted or if the timer expires unanswered, the player's **lowest available** chip is automatically consumed.
- **Early Learner Mode (`kids_mode`, `kids_try_again`, `kids_auto_advance`):**
  - Enabling `kids_mode=True` automatically normalizes room settings to `answer_mode="multiple_choice"`, `wager_mode="none"`, `deduct_wrong_wager=False`, `unique_answers_only=False`, `bonus_round=False`, and defaults `timer_seconds=0` (relaxed untimed pace; optional timers still selectable).
  - **Star Scoring (`+1` / `0`):** Correct answers award `+1` Star (`⭐`); wrong or timed-out answers score `0` (never negative). At Finale, `build_awards()` issues joyful All-Star badges so every learner is celebrated.
  - **Server-Side Gentle "Try Again" (`kids_try_again=True`):** When a player taps an incorrect tile, `QuizEngine.submit_answer()` returns `sub.outcome == "try_again"` without recording a locked submission or leaking `correct_answer`. `QuizRoomsWebSocketView` replies directly to that socket with `{"type": "try_again", "code", "answer", "language", "rtl", "message"}` (triggering a gentle wobble/dim, soft marimba nudge, and spoken `"Good try! Tap another one!"` / `"محاولة جميلة! جرّب خياراً آخر!"` via browser speech synthesis) and emits a LAN-only `sub_event="try_again"` phase event so an enabled Stage Effects speaker can also speak the encouragement cue (cooldown-throttled to `2.0s` per room).
  - **Solo / Parent-Led Auto-Advance (`kids_auto_advance=True`):** Upon entering `PHASE_REVEAL`, `coordinator.schedule_kids_auto_advance()` schedules a tracked `3.2s` `asyncio.Task` (cancelled cleanly on pause, manual host advance, or room close) to advance smoothly to the next round or Finale without needing a parent to tap **Next** every round.
  - **Rich Choice Payloads & Pinning:** Choice tiles support `choice_style` (`default`, `large_glyph`, `color_swatch`, `image_grid`), `choice_images` (resolved to opaque `choice_media_ids` and pinned alongside `media_id` during `async_start_game`), `choice_colors` (`#RRGGBB`), `spoken_prompt`, and `reveal_message`. When shuffling choices in `start_game()`, `choices`, `choice_media_ids`, and `choice_colors` are permuted in strict lockstep.
  - **Independent Stage Effects Q&A Speech (`speaker_read_qa`):** Under **Local Speaker Announcer (Multilingual)**, `speaker_read_qa` is an independent boolean toggle separate from `speaker_preset` that works in **both Standard and Early Learner modes** — reading `spoken_prompt` / `prompt` on `round_start`, the localized correct answer or `reveal_message` on `round_reveal` (combining cleanly with round-winner announcements when active), and localized `"Good try! Tap another one!"` cues on `try_again`.
- **Deduction Toggle (`deduct_wrong_wager`):** Default `true`. Correct answers award `+wager`; wrong, duplicate, or timed-out answers score `-wager` when enabled or `0` when disabled.
- **Blind Final Bonus Question (`bonus_round` / `PHASE_BONUS_WAGER`):**
  - When enabled by the host (and an extra unused question exists), an extra `is_bonus=True` question is appended to `room.questions`.
  - After the final regular Reveal, `next_step` enters `PHASE_BONUS_WAGER` where players choose a blind high-stakes wager *before* seeing the bonus question: `5, 10, 15` (for `<= 5` regular rounds) or `5, 10, 15, 20, 25, 30` (for `10–25` regular rounds).
  - Security & fairness guards: boolean values are rejected in wager validation, players cannot re-submit/change their blind wager once locked, and late joiners arriving after the bonus question is already revealed are pinned to the minimum bonus stake (`5`).
  - Bonus scoring always awards `+wager` for correct and `-wager` for wrong/timeout (even if `deduct_wrong_wager` is disabled for regular rounds) and never consumes regular `1..N` chips.
- **No Repeated Answers (`unique_answers_only`):** Auto-enabled for `open_ended: true` packs (toggleable by host). During `reveal_current_question`:
  1. Each submission is mapped to `canonical_duplicate_key(answer)` (normalized + article-stripped so e.g. `القاهرة` and `قاهره` collide).
  2. Any key submitted by **2+ players in the same round** or found in `room.used_answers` from **earlier rounds** is scored as `outcome = "duplicate"` (incorrect) with an explanatory `duplicate_reason`.
  3. All non-empty canonical keys from the round are appended to `room.used_answers`.
  4. The Host or HA Admin may still override any Free-Text / Open-Ended / Duplicate submission during Reveal.

---

## 5. Real-Time WebSocket & TV Synchronization Flow

```mermaid
sequenceDiagram
    participant Host as Host Phone (/play)
    participant Guest as Guest Phone (/play)
    participant WS as QuizRoomsWebSocketView (/ws)
    participant Coord as QuizRoomsCoordinator
    participant Eng as QuizEngine
    participant TV as TV Dashboard (/tv)

    TV->>WS: Connect ?role=tv (Origin validated)
    WS-->>TV: hello {lobby, packs, tv, room, lan_base_url}

    Host->>WS: create_room {pack_ids, rounds, timer_seconds, difficulty, bonus_round, unique_answers_only}
    WS->>Eng: create_room(...)
    Eng-->>WS: (room, session_token, host_token)
    WS-->>Host: room_created {code, host_token, room}
    WS->>Coord: broadcast_lobby_and_tv()
    Coord-->>TV: lobby_update {lobby, avatars} (Overview TVs only; packs omitted unless reloaded)

    TV->>WS: tv_set_mode {mode: "follow", room_code}
    Note over TV,WS: Falls back to POST /api/public/tv_mode if WS is reconnecting
    WS->>Coord: async_set_tv_mode("follow", code)
    Coord-->>TV: tv_mode_changed {tv, room}

    Guest->>WS: join_room {code, nickname, avatar}
    WS->>Eng: join_room(...)
    Coord-->>Host: room_state
    Coord-->>Guest: room_state
    Coord-->>TV: room_state

    Host->>WS: start_game {code, host_token}
    Coord->>Eng: start_game(..., pin_media=False)
    Coord->>Coord: async_run_in_executor(pin_media_for_room)
    Coord->>Coord: schedule_room_timer(code)
    Coord-->>Host: room_state (phase: question, NO answers leaked)
    Coord-->>Guest: room_state (phase: question)
    Coord-->>TV: room_state (phase: question)

    Host->>WS: submit_answer {answer, wager}
    Guest->>WS: submit_answer {answer, wager}
    Note over WS,Coord: All connected players locked in -> 0.7s dramatic beat (tracked task, cancelled on pause)
    Coord->>Eng: reveal_current_question(code)
    Coord-->>Host: room_state (phase: reveal, outcomes, scores)
    Coord-->>Guest: room_state (phase: reveal)
    Coord-->>TV: room_state (phase: reveal)
```

### Real-Time Payload & Client Performance Architecture
- **Lean `lobby_update` Broadcasts (`broadcast_lobby_and_tv(include_packs=False)`):** Routine room lifecycle events (`create_room`, `join_room`, `leave_room`, `start_game`, `reveal`, `pause`, `close_room`, `subscribe_lobby`) broadcast only lightweight `lobby` and `avatars` state, omitting the ~25 KB `packs` summary array (which is sent once on `hello` / `bootstrap` and re-sent with `include_packs=True` only on pack import, delete, or `quizrooms.configure_server` with `reload_packs: true`). Furthermore, `role == "tv"` sockets currently in `TV_MODE_FOLLOW` are skipped during `lobby_update` broadcasts so Smart TV CPUs never parse discarded lobby JSON mid-game.
- **WS-First Client Hydration & Fast Resume:** `/quizrooms/play` hydrates directly from the WebSocket `hello` snapshot (triggering `GET /quizrooms/api/public/bootstrap` only as an `800ms` fallback if WS setup lags) and listens to `visibilitychange` + `online` events (with a half-open NAT `ping` check) for instant wake-up after mobile screen lock. `/quizrooms/tv` uses `2.0s` HTTP fallback polling while disconnected and surfaces an `"HTTP Sync (WS Offline)"` badge after repeated WS failures.
- **Immutable Versioned Asset Caching:** `QuizRoomsAssetsView` serves `?v=<VERSION>` static CSS, JS, SVG, and `.woff` font requests with `Cache-Control: public, max-age=31536000, immutable` (falling back to `public, max-age=3600` when unversioned) so repeat mobile and Smart TV sessions load instantaneously from local cache.

---

## 6. Security & Network Guard Architecture

```mermaid
flowchart LR
    REQ["Incoming HTTP / WS Request"] --> AUTH{"Authenticated HA User\n(hass_user present)?"}

    AUTH -->|Yes on Admin API| ADMIN{"user.is_admin?"}
    ADMIN -->|Yes| ALLOW_ADMIN["Allow Admin API"]
    ADMIN -->|No| DENY_403A["403 admin_required"]

    AUTH -->|Yes on /media or /avatar| ALLOW_MEDIA["Allow Remote Admin\nPack Covers & Avatars"]

    AUTH -->|No (Unauthenticated Guest / TV)| EXT{"allow_external_access\nenabled in Options?"}
    EXT -->|Yes| ALLOW_PUB["Allow Request"]
    EXT -->|No (Default LAN-Only)| PROXY["Inspect peer IP,\ntrusted_proxies, X-Forwarded-For,\nCF-Connecting-IP, X-Hass-Source"]

    PROXY --> TUNNEL{"Cloudflare Tunnel /\nNabu Casa / Untrusted Proxy?"}
    TUNNEL -->|Yes| DENY_302["302 Found -> /\n(Stealth Redirect to HA Lovelace / Login,\nZero QuizRooms Fingerprint)"]
    TUNNEL -->|No| CIDR{"Client IP in RFC 1918 /\nIPv6 ULA / Link-Local /\nallowed_subnets?"}
    CIDR -->|Yes| ALLOW_LAN["Allow LAN Request"]
    CIDR -->|No| DENY_302
```

### Additional Security & DoS/Leak Controls
- **Zero Writable HA Entities & Admin-Only HA Services (`async_register_admin_service`):** QuizRooms registers only strictly read-only entity platforms (`PLATFORMS = ("binary_sensor", "sensor")`, automatically migrating & cleaning up retired `v1.x` writable entities on upgrade via `_async_cleanup_retired_entities`) and redacts `private` room join codes/names from all read-only sensor states and attributes. All **10 mutating or device-acting HA services** (`configure_access`, `set_day_schedule`, `set_access_override`, `configure_stage`, `trigger_stage_cue`, `control_room`, `set_tv_display`, `configure_server`, `open_tv_dashboard`, `create_room`) are registered with `homeassistant.helpers.service.async_register_admin_service` so non-admin Home Assistant users receive `Unauthorized`; only the 2 read-only query services (`get_active_rooms`, `get_packs`) remain open to non-admin users (with private rooms redacted for non-admin callers).
- **View-Level `NetworkGuard` Enforcement (No HA HTTP Middleware Mutation):** QuizRooms never inserts middleware into `hass.http.app.middlewares`. Every unauthenticated `HomeAssistantView` (plus `QuizRoomsCatchAllView` for `/quizrooms/{tail:.+}`) enforces `_check_network_guard(...)` directly after Home Assistant's own `auth_middleware` has run, ensuring remote authenticated HA users' `/media` and `/avatar` exemption always works and never conflicts with Home Assistant's middleware chain.
- **Stealth External Redirection & Anti-Fingerprinting (`QuizRoomsCatchAllView`):** When `allow_external_access` is `False` (default), any external or non-whitelisted request to `/quizrooms/play`, `/quizrooms/tv`, `/quizrooms/ws`, `/quizrooms/assets/*`, `/quizrooms/media/*`, `/quizrooms/avatar/*`, `/quizrooms/api/public/*`, or any arbitrary probe `/quizrooms/<anything>` receives a generic **`302 Found` → `Location: /`** with an empty body and `Cache-Control: no-store` — sending browsers directly to Home Assistant's default Lovelace dashboard or login screen with zero QuizRooms branding, headers, or error strings that scanners could fingerprint. Enabling `allow_external_access` requires acknowledging a dedicated red HA security warning confirmation step (`confirm_external`).
- **Fail-Closed Cloud & Tunnel Guard:** `NetworkGuard` explicitly blocks Nabu Casa (`X-Hass-Source`), Cloudflare Tunnel (`CF-Connecting-IP`, `CF-Ray`), `True-Client-IP`, `X-Real-IP`, and malformed proxy IP headers even when relayed over `127.0.0.1` loopback.
- **WebSocket CSWSH, Connection Caps, Slow-Consumer Eviction & Room Binding:** `/quizrooms/ws` enforces same-origin `Origin` validation (including rejecting sandboxed-iframe `Origin: null`), enforces global (`250`) and per-IP (`40`) socket caps (`429 ws_limit_reached`), applies a `4.0s` send timeout on broadcasts so stalled mobile sockets (`TCP ZeroWindow`) are evicted and closed without stalling timers, and binds each room socket strictly to its `(room_code, session_token)` pair.
- **Bounded Request Streams & Host Header Sanitization:** All JSON POST endpoints enforce a `64 KB` stream limit (`413 payload_too_large`), multipart uploads bound total stream bytes and part counts across all fields, and `resolve_lan_base_url()` validates host/URL syntax to block `Host` header QR poisoning and shell/URL injection.
- **Session Token Redaction & Preset Avatar Anti-Hoarding:** `serialize_room_state()` redacts other players' raw `session_token`s to `plr_<12-hex>`, synchronizes avatars per `session_token` across rooms so one browser cannot hoard multiple preset avatars, and removes non-host guests who leave an unstarted Lobby.
- **Sandboxed Media, Validated Custom SVGs & Bounded Memory:** `/quizrooms/media/{opaque_id}` and `/quizrooms/avatar/{kind}/{id}` serve assets with `Content-Security-Policy: default-src 'none'; sandbox` and `X-Content-Type-Options: nosniff`. Custom `.svg` files in ZIP packs are XML-validated to reject `<!DOCTYPE`/`<!ENTITY`, `<script>`, `<foreignObject>`, and `on*=` handlers. Custom avatars (`<= 100` LRU) and pinned room media are pruned automatically on room close, pack reload/delete, entry reload, and shutdown.
- **Hardened ZIP Pack Importer & Schema Bounds:** Rejects Zip Slip (`..`, absolute paths, Windows backslashes), UNIX symbolic links (`stat.S_IFLNK`), disallowed file extensions, archives exceeding 500 entries / 25 MB upload / 50 MB streamed uncompressed bytes, and excessive question/alias counts that could stall fuzzy matching on the event loop.
- **Anti-Leakage Serialization:** `serialize_room_state()` never sends upcoming questions or the active question's correct answer while `phase == "question"` or `phase == "bonus_wager"`.

---

## 7. Non-Blocking Async Execution Model

Home Assistant's event loop monitors synchronous filesystem calls via `homeassistant.util.loop`. QuizRooms adheres strictly to non-blocking execution:
- `QuizRoomsCoordinator.from_hass(...)` initializes with `load_packs=False`, and `await coordinator.async_initialize()` loads built-in and custom packs inside `hass.async_add_executor_job`.
- All views serving files from disk (`play.html`, `tv.html`, `admin-panel.js` + `qrcode.js`, `sidebar-icon.js`, `/assets/*`, `/media/*`, `/avatar/preset/*`) execute filesystem reads via `coordinator.async_run_in_executor(...)`.
- `async_start_game` offloads `pack_registry.pin_media_for_room(...)` to the executor thread pool, and room closure / shutdown prunes pinned media cleanly.
- Pack import (`POST /api/admin/packs/import`), delete (`DELETE /api/admin/packs/{id}`), and `quizrooms.configure_server` (`reload_packs: true`) run entirely in executor threads.

---

## 8. Smart TV Launcher Flow

```mermaid
flowchart TD
    ADMIN["Admin clicks 'Open Dashboard'\nor calls quizrooms.open_tv_dashboard"] --> DISC["tv_launcher.py\nQuery HA Entity Registry + States"]
    DISC --> FILTER["Filter strictly to:\n• domain == media_player\n• disabled_by is None\n• state not in (unavailable, unknown)\n• platform in SUPPORTED_TV_PLATFORMS"]

    FILTER --> WEBOS["webostv\n-> webostv.command\nsystem.launcher/open {target: url}"]
    FILTER --> ADB["androidtv\n-> androidtv.adb_command\nam start -a VIEW -d url"]
    FILTER --> AREM["androidtv_remote\n-> media_player.play_media (url)\nfallback -> sibling remote.turn_on (activity)"]
    FILTER --> SSMART["samsungtv_smart / samsungtv_tizen\n-> play_media (browser)\nfallback -> play_media (url)\nfallback -> play_media (app: org.tizen.browser)"]
    FILTER --> SSSTD["samsungtv\n-> play_media (url)\nfallback -> play_media (app: org.tizen.browser)"]
```

---

## 9. Home Assistant Event Bus & TV-Synced Smart-Home Stage Effects

QuizRooms integrates directly with Home Assistant's native Event Bus and smart-home devices (`light.*`, `media_player.*`, `tts.*`) to turn the living room into a synchronized game-show studio.

```mermaid
flowchart TD
    TRANS["Room Lifecycle Transition\n(start_game | T-5s warning | reveal | pause | finale)"] --> GATE{"LAN-Only Security Gate\nallow_external_access == False?"}
    GATE -- "False (External Access Enabled)" --> DROP["Discard Event & Effects\n(Cancel warnings & restore lights)"]
    GATE -- "True (LAN-Only Mode)" --> BUS["hass.bus.async_fire\n• quizrooms_phase_changed\n• quizrooms_finale"]
    BUS --> SCOPE{"Stage Effects Enabled AND\nis_stage_room (Admin-Armed)\nAND (is_tv_followed OR !suspend_on_tv_overview)?"}
    SCOPE -- "No" --> DONE["Event available to YAML Automations only\n(Zero HA device calls for unarmed rooms)"]
    SCOPE -- "Yes" --> SNAP["Capture Pre-Game Light Snapshot\n(state, brightness, rgb/color_temp)"]
    SNAP --> LIGHTS["Non-Blocking Light Choreography\n• Round Start: Studio Teal\n• T-5s Warning: Amber Pulse\n• Reveal: Emerald Green / Crimson Red\n• Finale: Gold Shimmer -> Auto Restore"]
    SNAP --> TTS["Sanitized Multilingual TTS Announcer\n(Auto / EN / AR / DE / FR / ES / PT)\ntts.speak (+ Piper locale) -> fallback tts.*_say"]
```

### Security & Reliability Invariants
1. **Strict LAN-Only Kill Switch (`allow_external_access == False`):** If External Access is enabled in Options, `coordinator.is_stage_events_allowed()` returns `False`, immediately disarming any active Stage Room, discarding all `quizrooms_phase_changed` / `quizrooms_finale` bus emissions and built-in light/speaker calls, cancelling active countdown & auto-return timers, restoring any snapshotted lights, and locking the Admin Panel Stage Effects UI (`409 stage_effects_disabled_external_mode`).
2. **Explicit Admin-Armed Stage Room (`stage_room_code`) — Zero Unauthenticated Device Control:** Built-in Stage Effects **never** trigger automatically for arbitrary guest rooms or simply because a guest switched the TV to follow a room. An authenticated Home Assistant administrator must explicitly arm a specific active room via `POST /quizrooms/api/admin/stage` (`action: "set_room"` — accessible from **Live Rooms & TV → ✨ Stage On** or **Stage Effects → Active Stage Room**), which sets `coordinator.stage_room_code` and automatically switches the TV to follow that room. When no room is armed, unauthenticated LAN users can still view public rooms on `/quizrooms/tv` with **zero** physical Home Assistant service calls. Every HA Event Bus payload carries both `"is_stage_room": true | false` and `"is_tv_followed": true | false`.
3. **Scoped TV Follow, Optional Overview Lock & Auto-Return While Staged:**
   - While a room is armed (`stage_room_code` is set), `POST /quizrooms/api/public/tv_mode` and WS `tv_set_mode` (`is_admin=False`) **refuse** `mode="follow"` for any other room with **`403 Forbidden`** (and `/quizrooms/tv` hides Follow on non-staged rooms).
   - **`allow_tv_overview_while_staged`** (default `true`): When `false`, public `mode="overview"` requests are also rejected with `403` and `/quizrooms/tv` hides the **All Rooms** button & disables Back/Escape remote keys so the TV stays locked to the staged room unless an HA Admin changes it.
   - **`suspend_on_tv_overview`** (default `true`, shown when Overview is allowed): Switching the TV to Overview cancels active pulses/TTS, restores lights, and suspends Stage Effects until returning to the staged room.
   - **`auto_return_enabled`** (default `true`) & **`auto_return_seconds`** (default `30`, `5–300`s): Schedules a tracked `_stage_auto_return_task` whenever the TV moves to Overview while a room is staged, automatically switching the TV back to follow `stage_room_code` after the configured delay. Disarming, room close/TTL expiry, Stage disable, or shutdown cleanly cancels `_stage_auto_return_task`, clears `stage_room_code`, and restores lights.
4. **Privacy & Anti-Cheat Payloads:** Event payloads expose non-secret `public_player_id` (`plr_<12-hex>`) rather than raw `session_token`s, and never include `correct_answer` during `phase == "question"`.
5. **TTS Nickname Sanitization, Multilingual Override & Optional Predefined Volume:** `sanitize_tts_name()` strips XML/SSML tags, URLs, and punctuation abuse before calling `tts.speak` (with Piper voice/locale mapping, `google_translate` discovery, and automatic legacy `tts.<provider>_say` fallback). Announcement language defaults to `auto` (matching the pack's language) or can be forced to `en`, `ar`, `de`, `fr`, `es`, or `pt`. When `speaker_volume_enabled` is enabled, `StageDirector` calls `media_player.volume_set` to `speaker_volume` (`0.05`–`1.0`) right before announcing; when disabled, it leaves the speaker's current volume untouched. All `hass.services.async_call(..., blocking=False)` calls run in tracked background tasks with `3.0s` timeouts so offline devices never stall game timers.
6. **Pre-Game Light Scene Snapshot & Non-RGB Degradation:** Before modifying any selected `light.*` entity, `StageDirector` captures its initial `state`, `brightness`, and color attributes (`rgb_color` / `hs_color` / `xy_color` / `color_temp_kelvin`) and restores them after the Finale, on room close/expiry, on disarm, or on Overview suspend. White-only dimmers gracefully receive `brightness_pct` without `rgb_color`.

### Native HA Events Emitted (LAN-Only Mode)
- **`quizrooms_phase_changed`**: Emitted with `sub_event` in `round_start`, `final_countdown` (scheduled via `_warning_timers[code]` at `T-5s`), `round_reveal` (includes `round_result` with `any_correct`, `majority_correct`, `all_correct`, `none_correct`, `round_winner`, `round_top_scorers`, `overall_leader`), `paused`, `resumed`, and `play_again`.
- **`quizrooms_finale`**: Emitted on transition to `phase == "finale"` with `winner`, `co_winners`, `is_tie`, `podium` (top 3), and `awards`.
- **`quizrooms_availability_changed`**: Emitted when effective availability transitions (`open` / `closing_soon` / `grace_finishing` / `closed`).
- **`quizrooms_closing_soon`**: Emitted once per closing cycle upon entering the configured warning window before schedule close or daily playtime cap.

---

## 10. Related Design Documents

- **[Global Access Control, Weekly Schedule & Kids Screen-Time Governance](ACCESS_CONTROL_AND_SCHEDULING.md)** — Deep dive into `access_schedule.py`, evaluation precedence, `ConfigEntry.options` + HA `Store` persistence, precision boundary scheduling, `423 Locked`/WS enforcement matrix, and Closed Screen UX.
- **[Home Assistant Native Entities, Actions & Automation Guide](HOME_ASSISTANT_INTEGRATION.md)** — Zero-duplication design philosophy, complete 36-entity / 8-action / 4-event reference, and YAML automation cookbook.
- **[Frontend UI & Design System](FRONTEND_DESIGN.md)** — Mobile SPA, 16:9 Studio TV Dashboard, and 4-tab Admin Sidebar Panel architecture.
- **[Pack Authoring & Importer Guide](PACK_AUTHORING.md)** — `pack.json` schema and hardened ZIP importer rules.
