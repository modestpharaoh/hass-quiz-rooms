# Changelog

All notable changes to **QuizRooms for Home Assistant** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [2.0.0] - 2026-11-30

**Hard Admin-Only Security Boundary:** Retired all writable Home Assistant entities so non-admin Home Assistant accounts can never bypass parental schedules, lift locks, reset daily playtime, or drive smart-home devices — replacing them with strictly read-only status/diagnostic sensors and HA-Admin-only actions.

### Breaking Changes
- **Zero Writable Home Assistant Entities (`PLATFORMS = ("binary_sensor", "sensor")`):**
  - Removed all 29 writable Home Assistant entities (`switch.py`, `button.py`, `number.py`, `select.py`). Home Assistant permits any authenticated non-admin user to operate `switch.*`, `button.*`, `number.*`, and `select.*` entities; retiring them makes the *"non-admin accounts cannot lift parental schedules or control devices"* promise strictly enforceable at the backend.
  - On upgrade from `v1.x`, QuizRooms automatically migrates any previously saved `number.quizrooms_max_rooms` value into `ConfigEntry.options["max_rooms"]` and cleans up orphaned `switch`/`button`/`number`/`select` Entity Registry entries for the integration.
- **Migration Guide (`v1.6.0` → `v2.0.0`):**
  - **Access & Schedule Controls** (`switch.quizrooms_enabled`, `switch.quizrooms_schedule_enabled`, `switch.quizrooms_schedule_*`, `number.quizrooms_daily_time_limit`, `select.quizrooms_schedule_source`, `select.quizrooms_closing_policy`, `select.quizrooms_lockdown_scope`, `button.quizrooms_reset_daily_playtime`) → **`quizrooms.configure_access`** *(HA Admin Only)* & **`quizrooms.set_day_schedule`** *(HA Admin Only)*; read status via `binary_sensor.quizrooms_open`, `binary_sensor.quizrooms_master_enabled`, `binary_sensor.quizrooms_schedule_enabled`, `sensor.quizrooms_daily_playtime`, `sensor.quizrooms_next_schedule_change`.
  - **Grant Bonus Time** (`button.quizrooms_grant_bonus_time`) → **`quizrooms.set_access_override`** (`mode: open_for`; omitting `duration_minutes` uses `bonus_step_minutes`).
  - **Stage Effects Controls** (`switch.quizrooms_stage_effects`, `select.quizrooms_stage_room`, `select.quizrooms_stage_light_preset`, `select.quizrooms_stage_speaker_preset`, `switch.quizrooms_stage_*`, `number.quizrooms_stage_auto_return_seconds`) → **`quizrooms.configure_stage`** *(HA Admin Only, LAN-only)*; read status via `binary_sensor.quizrooms_stage_active`, `binary_sensor.quizrooms_stage_effects_enabled`, `sensor.quizrooms_stage_room`.
  - **Restore Stage Lights** (`button.quizrooms_restore_stage_lights`) → **`quizrooms.trigger_stage_cue`** (`effect: restore_lights`).
  - **TV Follow & Theme** (`select.quizrooms_tv_followed_room`, `select.quizrooms_tv_theme`) → **`quizrooms.set_tv_display`** *(HA Admin Only)*; read status via `sensor.quizrooms_tv_status`.
  - **Close All Rooms** (`button.quizrooms_close_all_rooms`) → **`quizrooms.control_room`** (`action: close_all`).
  - **Max Rooms & Reload Packs** (`number.quizrooms_max_rooms`, `button.quizrooms_reload_packs`) → **`quizrooms.configure_server`** *(HA Admin Only)*; read capacity via `sensor.quizrooms_max_rooms`.

### Added
- **13 Strictly Read-Only Home Assistant Entities (`binary_sensor.py`, `sensor.py`):**
  - **5 `binary_sensor` entities:** `binary_sensor.quizrooms_open`, `binary_sensor.quizrooms_master_enabled`, `binary_sensor.quizrooms_schedule_enabled` (`DIAGNOSTIC`), `binary_sensor.quizrooms_stage_active`, `binary_sensor.quizrooms_stage_effects_enabled` (`DIAGNOSTIC`).
  - **8 `sensor` entities:** `sensor.quizrooms_active_games`, `sensor.quizrooms_active_players`, `sensor.quizrooms_daily_playtime`, `sensor.quizrooms_next_schedule_change`, `sensor.quizrooms_stage_room`, `sensor.quizrooms_tv_status`, `sensor.quizrooms_max_rooms` (`DIAGNOSTIC`), `sensor.quizrooms_installed_packs` (`DIAGNOSTIC`).
- **4 New HA-Admin-Only Actions (`__init__.py`, `services.yaml`, `admin-panel.js`):**
  - Added `quizrooms.configure_access`, `quizrooms.configure_stage`, `quizrooms.set_tv_display`, and `quizrooms.configure_server`, plus `action: close_all` on `quizrooms.control_room` (10 HA-Admin-only actions + 2 read-only query actions = **12 actions total**).
  - Updated `<quizrooms-admin-panel>` to call `quizrooms.configure_server` for `max_rooms` updates and pack reloads, and persisted `max_rooms` in `ConfigEntry.options["max_rooms"]`.

### Security & Privacy
- **100% Admin-Gated Home Assistant Mutation Surface:** All 10 mutating or device-acting actions are registered with `homeassistant.helpers.service.async_register_admin_service`, and zero writable entities exist — preventing non-admin Home Assistant users from bypassing parental controls or actuating home devices.
- **Private Room Redaction Across Read-Only Entities:** Redacted `private` room join codes and room names from `sensor.quizrooms_active_games`, `sensor.quizrooms_active_players`, `sensor.quizrooms_stage_room`, `sensor.quizrooms_tv_status`, and `binary_sensor.quizrooms_stage_active` (exposing aggregate counts like `public_room_count` / `private_room_count` and `"Private"` labels instead).

---

## [1.6.0] - 2026-11-29

HACS Default security, reliability & memory-lifecycle release.

### Security & Fixed
- **Admin-Only Mutating Home Assistant Services (`__init__.py`):** Registered all 6 mutating / device-acting actions (`control_room`, `open_tv_dashboard`, `trigger_stage_cue`, `create_room`, `set_day_schedule`, `set_access_override`) via `homeassistant.helpers.service.async_register_admin_service` so non-admin HA accounts cannot lift parental schedules, bypass lockdowns, or drive smart-home devices; the 2 read-only query actions (`get_active_rooms`, `get_packs`) remain open to all HA users.
- **TV Dashboard Crash Fix in `kids_only` Lockdown (`views.py`):** Added the missing `LOCKDOWN_SCOPE_KIDS_ONLY` import in `views.py` that caused `GET /quizrooms/api/public/bootstrap` (`500`) and `/quizrooms/ws?role=tv` `hello` failures when following a room while `kids_only` lockdown was closed.
- **Dropped HA HTTP App Middleware Insertion & Reload Memory-Leak Fix (`__init__.py`, `network_guard.py`, `views.py`):** Removed `hass.http.app.middlewares.insert(0, ...)` and unused middleware helpers so Home Assistant's `auth_middleware` always runs before `QuizRoomsMediaView` and `QuizRoomsAvatarView`, bound router-registered views to `hass` instead of pinning the initial `QuizRoomsCoordinator` across reloads (stealth-redirecting public routes when unloaded), and redacted private room codes for non-admin `get_active_rooms` callers (`86` offline tests).

---

## [1.5.0] - 2026-11-28

Global Access Control & Weekly Parental Scheduling, Kids Daily Playtime Budget, 36 Native Home Assistant Entities & 8 Streamlined Actions, Explicit Admin-Armed Stage Rooms, and Pack Metadata UI Polish.

### Added
- **Global Access Control, Weekly Schedule & Kids Screen-Time Governance (`access_schedule.py`, `coordinator.py`, `admin-panel.js`):**
  - Global master switch (`switch.quizrooms_enabled`) + persistent Admin header Open/Closed toggle, built-in Monday–Sunday timetable (up to 3 windows/day + one-click presets), and optional native Home Assistant `schedule.*` helper linkage.
  - Kids daily active-playtime budget (`number.quizrooms_daily_time_limit`, `Store`-persisted across HA restarts with midnight reset, paused-game freeze, and `kids_only` scope isolation) plus one-tap parent overrides (`+15/+30/+60m Bonus`, timed locks, daily reset).
  - Graceful **`finish_current_game`** vs. **`close_immediately`** closing policies, optional **`kids_only`** lockdown scope, bilingual Closed Screens on `/quizrooms/play` and `/quizrooms/tv` with `1 Hz` reopen countdown & live WS auto-wake, and LAN-only `quizrooms_availability_changed` / `quizrooms_closing_soon` events.
- **36 Native Home Assistant Entities & 8 Streamlined Actions (`__init__.py`, `services.yaml`, entity platforms):**
  - Expanded the single `QuizRooms` Service Device to **36 native entities** across `switch`, `select`, `number`, `sensor`, `binary_sensor`, and `button` covering access/schedule governance, stage controls, TV follow/theme, and diagnostics.
  - Replaced legacy duplicate services (`tv_set_mode`, `pause_room`, `close_room`, `reload_packs`) with **8 unified actions**: `control_room`, `open_tv_dashboard`, `trigger_stage_cue`, `get_active_rooms` (`SupportsResponse.ONLY`), `get_packs` (`SupportsResponse.ONLY`), `create_room` (`SupportsResponse.OPTIONAL`), `set_day_schedule`, and `set_access_override`.
- **Explicit Admin-Armed Stage Room, Scoped TV Follow & Auto-Return (`coordinator.py`, `stage_effects.py`, `admin-panel.js`, `tv.js`):**
  - Replaced `only_tv_followed_room` with explicit per-room HA Admin Stage arming (`stage_room_code`), refusing public TV follow of non-staged rooms (`403 Forbidden`), with configurable TV Overview lock, suspend-on-Overview, and auto-return countdown (`5–300s`).

### Improved
- **Pack Metadata Tags, Early Learner Age Filters & Wide Create Room Picker (`play.js`, `play.css`, `tv.js`, `admin-panel.js`, `engine.py`):**
  - Surfaced localized `Ages X–Y` / `أعمار X–Y`, `category`, `choice_style`, and `description` tags across Create Room, Admin Packs, TV Idle Gallery, and live room cards, with dynamic Early Learner Age sub-filter pills.
  - Expanded Create New Room into a wide responsive 2-column pack grid (`>= 680px`) and standardized uniform collapsed pack card heights in the Admin Panel.

### Security & Fixed
- **Lockdown Enforcement, OptionsFlow Preservation & Lifecycle Hardening (`config_flow.py`, `coordinator.py`, `views.py`, `play.js`, `tv.js`):**
  - Enforced server-side `423 Locked` / WS `quizrooms_closed` guards across public HTTP/WS routes (blocking `kids_only` bypasses via default alphabetical pack fallback, partial/string `pack_ids`, and `tv_set_mode` follow), preserved `CONF_ACCESS_SCHEDULE` across `QuizRoomsOptionsFlow` network saves, serialized schedule transitions via `asyncio.Lock`, and cleaned up all frontend intervals/timeouts on `pagehide` with BFCache `pageshow` recovery (`84` offline tests).

---

## [1.1.0] - 2026-11-25

Early Learner Mode (24 bilingual visual packs, 1,235 questions), Smart TV & low-end mobile performance optimizations, independent Stage Q&A speech, and external-access stealth & security hardening.

### Added
- **🧸 Early Learner Mode & 24 Built-In Bilingual Visual Packs (1,235 Questions · 450+ Local SVGs):**
  - Added `kids_mode`, `kids_try_again` (gentle retry without locking or revealing answers), `kids_auto_advance` (`3.2s` Solo / Parent-Led Auto-Advance), untimed rounds (`timer_seconds: 0`), Star (`⭐`) scoring (`wager_mode: "none"`), joyful All-Star awards, and schema support for `choice_style` (`large_glyph`, `color_swatch`, `image_grid`), `choice_images`, `choice_colors`, `spoken_prompt` (with full Arabic Harakat/تشكيل), and `reveal_message`.
  - Added **24 Early Learner packs (ages 3–8)**: Alphabets (EN 68 Qs, AR 72 Qs), Numbers 1–20 + visual addition & more/fewer (EN, Eastern Arabic-Indic `١–٢٠`, Western Arabic `1–20` — 62 Qs each), Colors/Mixing & 2D/3D Shapes (EN & AR, 58 Qs each), Animals & Habitats (EN & AR, 58 Qs each), Fruits & Food (EN & AR, 56 Qs each), My Body & Five Senses (EN & AR, 40 Qs each), Vehicles & Things That Go (EN & AR, 40 Qs each), Weather, Seasons & Sky (EN & AR, 40 Qs each), Everyday Objects Around the House (EN & AR, 40 Qs each), Opposites & Actions (EN & AR, 45 Qs each), Bilingual Picture-Word Bridge `عربي ↔ EN` (50 Qs), Arabic Letter Positions & Harakat (55 Qs), and English Phonics & Rhyming Words (50 Qs) — bringing the catalog to **61 packs · 4,299 questions · 1,071 local SVGs**.
  - Added one-tap giant visual tiles, browser **🔊 Listen / Auto-Read** (`window.speechSynthesis` EN & AR including spoken `"Good try! Tap another one!"`), gentle marimba nudge SFX, and a Parent Guard exit modal.
- **Independent Stage Effects "Read Questions & Answers Aloud" (`speaker_read_qa`):** Separate toggle under **Local Speaker Announcer (Multilingual)** for both Standard and Early Learner modes to speak questions on `round_start`, answers/`reveal_message` on `round_reveal`, and localized Try Again encouragement.
- **Chip-Based Allowed IP Subnets & External Access Confirmation (`config_flow.py`):** Replaced comma-separated CIDR text input with HA's removable multi-chip `SelectSelector`, fixed clearing optional network fields (`suggested_value`), and added a red `⚠️ (NOT RECOMMENDED)` warning + mandatory confirmation step when enabling external access.

### Performance & UX
- **Smart TV (LG webOS / Samsung Tizen) & Low-End Mobile Optimization (`tv.js`, `play.js`, `qrcode.js`, `confetti.js`, `theme.css`):**
  - Replaced routine full-page `innerHTML` teardowns with persistent DOM shells, granular partial patching, and LRU-memoized QR SVGs (reducing Smart TV transition latency from 1–3s to ~100–250ms and preventing mobile keyboard/IME flicker).
  - Switched countdown bars to 8–10 Hz GPU-composited `transform: scaleX()`, removed heavy `backdrop-filter` / `background-attachment: fixed` on TV & mobile, added `data-tv-perf="lite"` / `data-mobile-perf="lite"`, `unicode-range` Arabic font subsetting, WS-first hydration with `visibilitychange` resume, lean `lobby_update` broadcasts, and `0.7s` auto-reveal beat.
- **Admin Panel & Create Room Polish (`admin-panel.js`, `play.js`):** Added live version badge in Admin header, non-wrapping 3-column mobile tab bar, responsive 2-column pack cards on wide screens, and hid **No Repeated Answers** when `Multiple Choice` is selected.

### Security & Fixed
- **Zero-Fingerprint Stealth Redirect & Capability-Token Sidebar Assets (`network_guard.py`, `views.py`, `__init__.py`):** Blocked external/non-whitelisted requests across all `/quizrooms/*` routes (including `/quizrooms/admin-panel.js` & `/quizrooms/sidebar-icon.js` without a valid `?k=` capability token, plus catch-all `/quizrooms/{tail:.+}`) now return a generic empty **`302 Found` → `Location: /`** so scanners see zero sign of QuizRooms while remote logged-in HA Admins keep full sidebar access.
- **Event-Loop DoS Protection & Memory-Lifecycle Fixes (`coordinator.py`, `views.py`, `engine.py`, `stage_effects.py`, `tv.js`, `play.js`):** Added per-socket WebSocket flood rate limiting, `1.5s` per-room throttling on `try_again` HA Event Bus emissions, immediate `pinned_media` eviction on `PHASE_FINALE`, bounded `StageDirector._last_try_again_tts_at` & `tv.js` `prevRanksByRoom`, `speechSynthesis` cleanup on `visibilitychange`/`pagehide`, strict `safeHexColor()` swatch validation, boolean/CIDR/URL input bounds, and fixed `pause_room()` on untimed (`timer_seconds=0`) rooms.

---

## [1.0.0] - 2026-11-24

Initial stable **v1.0.0** release of **QuizRooms** — a 100% local-first, zero-dependency, multi-room confidence-wagering party trivia integration for Home Assistant (HACS-installable).

### Added
- **Multi-Room Confidence-Wagering Trivia Engine:**
  - Concurrent Public and Private rooms up to `number.quizrooms_max_rooms` (`1–50`, persisted across restarts).
  - Rounds in multiples of `5` (`5–25`), configurable timers (`20s / 30s / 45s / 60s`), difficulty filtering (`Random`, `Easy`, `Medium`, `Hard`), one-time confidence wager chips (`1..N`), optional wrong-wager deduction toggle, snapshot isolation, and idle TTL auto-cleanup.
  - **Blind Final Bonus Question (`bonus_round`):** Optional high-stakes blind wager round (`±5–15` pts for 5 rounds; `±5–30` pts for 10–25 rounds) locked before revealing the final question.
  - **Open-Ended Party Mode & No Repeated Answers:** Automatic starting-letter validation (`starts_with`) and duplicate answer detection across players and rounds with full Arabic/RTL diacritic & article normalization.
- **37 Built-In Trivia Packs (3,064 Original Questions · 584 Local SVGs):**
  - 24 English and 13 Arabic/RTL packs spanning World Flags (208), Country Map Silhouettes (168), Famous Brand Logos (110), General Geography (330), FIFA World Cup (235), Capitals (196), Official Languages (105), World Populations (90), Currencies & Timezones (40), Space & Astronomy, World Cuisines, Human Body & Medicine, Wildlife & Animal Kingdom, Inventions & Discoveries, World Landmarks, Sports & Olympics, Mental Math & Riddles, Arabic Proverbs & Eloquence, Regional General Knowledge, Technology, plus **أتوبيس كومبليت** & **Autobus Complete** (336 open-ended rounds each).
  - Custom `160×160` square SVG covers and balanced `easy` / `medium` / `hard` tiers across all packs.
- **Mobile Guest SPA (`/quizrooms/play`):**
  - Sticky bottom Lock-In bar (`env(safe-area-inset-bottom)`), optional haptic vibration (`navigator.vibrate`) paired with Web Audio SFX, smart wager risk hints, tiered chip grouping for `N >= 15`, tap-again fast confirm, non-destructive Reconnecting banner preserving typed drafts, and confirmation-protected room closing.
  - Create Room pack picker with search, language/mode filter pills (`All`, `EN`, `AR`, `Open-Ended`), per-language **Random Packs** selector, and a live Selected Packs chip bar (`×` / Clear all).
  - 20 globally unique studio SVG player avatars plus client-cropped custom profile photo uploads.
- **16:9 Studio TV Dashboard (`/quizrooms/tv`) & Smart TV Launcher:**
  - Viewport-fit (`100vh`) scaling for 720p-CSS Smart TV browsers (LG webOS, Samsung Tizen), Full HD (1080p), and 4K displays, with Overview & Follow modes.
  - Native D-Pad / TV remote `:focus-visible` outlines, spatial arrow-key + Back/Return navigation, **Safe Zone (Overscan)** bezel-margin toggle, animated `+N`/`−N` score deltas & `▲`/`▼` rank arrows on Reveal, final-5s amber→coral urgency pulse, **"All Locked In!"** transition banner, and a rotating 1:1 square-cover **Featured Trivia Packs** idle gallery.
  - One-click **Open Dashboard** launcher (`quizrooms.open_tv_dashboard`) for connected LG webOS, Android TV / Google TV, and Samsung Smart TVs.
- **Home Assistant Event Bus & TV-Synced Smart-Home Stage Effects (LAN-Only):**
  - Native `quizrooms_phase_changed` (including `T-5s` countdown warning) and `quizrooms_finale` events.
  - Zero-YAML **Stage Director** syncing RGB/dimmer `light.*` choreography (with pre-game light state snapshot & restore) and multilingual TTS announcements (**Auto**, **EN**, **AR**, **DE**, **FR**, **ES**, **PT** + Piper voice/locale switching & optional predefined volume).
- **Tabbed Home Assistant Admin Sidebar Panel (`<quizrooms-admin-panel>`):**
  - Pinned KPI strip + 3 tabs (**Live Rooms & TV**, **Stage Effects**, **Packs & Import**), custom `quizrooms:logo` sidebar icon, inline offline **Show Join QR** popovers, Stage Effects dirty-state guard + Discard/Reset + Selected Lights chip summary, drag-and-drop `.json`/`.zip` hot pack importer, and Installed Packs search, filter, and expandable **Preview Questions** drawer.
- **Home Assistant Entities & Services:**
  - Grouped under a single `QuizRooms` Service Device: `number.quizrooms_max_rooms`, `sensor.quizrooms_active_games`, and `sensor.quizrooms_active_players`.
  - Services: `quizrooms.tv_set_mode`, `quizrooms.open_tv_dashboard`, `quizrooms.pause_room`, `quizrooms.close_room`, and `quizrooms.reload_packs`.

### Security & Reliability
- **Fail-Closed `NetworkGuard`:** Restricts guest, TV, WebSocket, and media routes to RFC 1918 / IPv6 ULA / link-local / admin-configured CIDRs by default, blocking untrusted `X-Forwarded-For`, Cloudflare Tunnel (`CF-Connecting-IP`, `CF-Ray`), and Nabu Casa (`X-Hass-Source`) remote relays.
- **LAN-Only Stage Kill Switch:** Automatically discards all HA Event Bus emissions and physical light/speaker effects whenever `allow_external_access` is enabled.
- **WebSocket & HTTP DoS Hardening:** CSWSH `Origin` validation (including blocking `Origin: null`), global (`250`) and per-IP (`40`) socket caps, `4.0s` slow-consumer send timeout & eviction, `64 KB` bounded JSON POST reads, bounded multipart stream & part-count guards, strict cross-room socket isolation, and Host-header URL sanitization.
- **Sandboxed Media & Hardened ZIP Importer:** Opaque SHA-256 media IDs, `Content-Security-Policy: default-src 'none'; sandbox`, `X-Content-Type-Options: nosniff`, Zip Slip / symlink / streaming Zip Bomb defenses, schema complexity caps, and XML/XSS validation for uploaded custom SVGs.
- **Strict Non-Blocking Async I/O & Memory Pruning:** All filesystem reads/writes run off the Home Assistant event loop via executor jobs; pinned room media, custom avatars, timers, and background tasks are pruned cleanly on room close, pack reload/delete, entry reload, and shutdown.
