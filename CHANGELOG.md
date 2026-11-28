# Changelog

All notable changes to **QuizRooms for Home Assistant** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.3.3] - 2026-11-28

Security, lockdown-preservation, and lifecycle timer hardening release.

### Fixed & Hardened
- **OptionsFlow Lockdown & Schedule Preservation (`config_flow.py`, `coordinator.py`):** Fixed `QuizRoomsOptionsFlow` overwriting `entry.options` without preserving `CONF_ACCESS_SCHEDULE`, ensuring saving network settings in **Settings → Devices & Services → QuizRooms → Configure** never resets `switch.quizrooms_enabled` lockdowns, weekly schedules, or daily playtime limits. Added re-entrancy guards and serialized `async_enforce_availability_transition` with an `asyncio.Lock`.
- **`kids_only` Lockdown Bypass Defenses (`coordinator.py`, `views.py`):** Hardened server-side `enforce_public_action` and public HTTP/WS views to block `kids_only` lockdown bypasses via omitted/empty `pack_ids` (when the default alphabetical pack is an Early Learner pack), partial or string `pack_ids` in `update_settings`, and public `tv_set_mode` / bootstrap attempts to follow `kids_mode` rooms while closed.
- **Paused-Game Playtime Fairness & Background Timer Cleanup (`coordinator.py`, `play.js`, `tv.js`, `admin-panel.js`):** Stopped accruing daily playtime budget while rooms are paused or after idle TTL room expiry (and scoped playtime accrual to Early Learner rooms when `lockdown_scope == "kids_only"`), tracked the TV fallback bootstrap interval and cleaned up all active frontend intervals/timeouts on `pagehide` (with BFCache `pageshow` recovery), replaced `CSS.escape` selector interpolations with direct property matching for legacy Smart TV Chromium safety, and cleared modal QR state on Admin Panel disconnect.

---

## [1.3.2] - 2026-11-28

Admin Panel Packs tab uniform card height polish.

### Improved
- **Uniform Admin Pack Card Heights (`admin-panel.js`):** Stretched 2-column pack rows (`align-items: stretch`), standardized 1-line title truncation, fixed 2-line description rhythm, and truncated long category/ID pills (`.pack-badge-trunc` with full hover tooltips and full unwrapping when expanded in **Preview**) so all collapsed pack cards share a clean, uniform height.

---

## [1.3.1] - 2026-11-28

UI polish release — pack age-range & category tags across all surfaces, dynamic Early Learner age filters, and a wide responsive 2-column Create New Room pack picker.

### Added & Improved
- **Pack Age-Range, Category, Choice-Style & Description Tags (`play.js`, `tv.js`, `admin-panel.js`, `engine.py`, `theme.css`, `play.css`):**
  - Displays localized **`Ages 3–6` / `أعمار 3–6`** amber pills, **`category`** tags, and **`description`** tooltips/subtitles on pack cards in **Create New Room** (`/quizrooms/play`), **Admin Panel → Packs & Import** (plus `choice_style` badges like `🖼️ Picture Grid` / `🎨 Color Swatches` / `🔤 Big Glyphs` and pack `version`/`author` in the Preview drawer), and the **TV Dashboard Idle Attract Gallery** (`/quizrooms/tv`).
  - Added `age_ranges` to serialized room payloads (`serialize_public_lobby`, `serialize_admin_rooms`, `serialize_room_state`) so **Open Lobby cards**, **Room Lobby headers**, **TV Overview room cards**, and **Admin Live Room cards** display age tags on active Early Learner rooms.
  - Added **dynamic Age Range sub-filter pills** (`All Ages`, `Ages 3–6`, `Ages 4–7`, `Ages 5–8`, plus any custom pack age ranges) whenever the **`🧸 Early Learner`** filter is selected in both Create Room (also respected by **🎲 Random Early Learner Packs**) and Admin Panel Packs, and added `age_range` + `description` to live pack search.
- **Wide 2-Column Create New Room Overlay (`play.css`, `play.js`):** Expanded Create New Room modal on wide screens (`>= 760px`, `max-width: 860px`) with a responsive **2-column pack checklist grid** (`>= 680px`) and taller scroll area while preserving compact single-column layout on mobile phones.

---

## [1.3.0] - 2026-11-27

Global Access Control, Per-Day Weekly Schedule, Kids Screen-Time Governance, Bilingual Closed Screens, and 18 new Home Assistant entities + 2 actions.

### Added
- **Global Master Access Switch & Persistent Admin Header Control (`access_schedule.py`, `switch.py`, `admin-panel.js`):** Added `switch.quizrooms_enabled` and an always-visible Open/Closed master toggle pill in the Admin Panel top header so parents and HA admins can immediately lock or unlock QuizRooms from any tab, dashboard, automation, or Assist voice command.
- **Weekly Open-Hours Schedule & Optional Home Assistant `schedule.*` Helper (`access_schedule.py`, `coordinator.py`, `admin-panel.js`):**
  - Built-in Monday–Sunday timetable supporting per-day enable/disable toggles, **1 to 3 time windows per day** (with automatic overlap merging and `24:00` midnight end support), and one-click Admin presets (*School Week*, *Weekends Only*, *Daily 15:00–19:00*, *Copy Mon → Weekdays*, *Copy Mon → All*).
  - Optional native Home Assistant `schedule.*` helper integration (`select.quizrooms_schedule_source` = `ha_schedule`) with automatic `async_track_state_change_event` subscription and clean teardown on reload/shutdown.
- **Kids Daily Playtime Budget & Quick Parent Passes (`access_schedule.py`, `number.py`, `sensor.py`, `button.py`):**
  - Optional daily active-playtime cap (`number.quizrooms_daily_time_limit`, `0–720` min; `0` = Unlimited) tracked only while games are `in_progress`, persisted via Home Assistant's async `Store` (`quizrooms.access_runtime`) so HA restarts cannot reset today's timer, and automatically reset at local midnight.
  - One-tap parent overrides via `button.quizrooms_grant_bonus_time` (`+15 min` bonus open pass + daily budget top-up), `button.quizrooms_reset_daily_playtime`, Admin quick buttons (`+15/+30/+60m Bonus`, `Lock 1/2 hrs`, `Clear Override`), and `quizrooms.set_access_override` / `quizrooms.set_day_schedule` actions.
- **Graceful Closing Policy & Optional Kids-Only Lockdown Scope (`access_schedule.py`, `coordinator.py`, `select.py`):**
  - Default **`finish_current_game`** policy displays a configurable *"Closing Soon"* warning banner (`closing_warning_minutes`, default `5` min) and emits LAN-only `quizrooms_closing_soon` / `quizrooms_availability_changed` events, closes idle lobbies at closing time, blocks new rooms/rematches while letting running games finish (bounded by `grace_max_minutes`, default `15` min), then cleanly closes and restores Stage Lights.
  - Optional **`lockdown_scope`** (`all` vs. `kids_only`) lets parents restrict scheduled/budget lockouts strictly to Early Learner / Kids Mode while keeping general adult trivia playable.
- **Bilingual Closed Screens & Auto-Wake (`play.html`, `play.js`, `tv.html`, `tv.js`, `theme.css`):** Dedicated `/quizrooms/play` and 16:9 `/quizrooms/tv` Closed Screens (EN + AR/RTL, neutral dark/light themes, Overscan Safe Zone & lite-TV compatible) showing closure reason, optional custom parent message, today's hours, and a live `1 Hz` countdown to next reopen — waking automatically via WebSocket `availability_update` when QuizRooms opens.
- **Hard Server-Side Enforcement & 18 New Entities (36 Total) + 2 Actions (8 Total):** Enforces closure with HTTP `423 Locked` and WebSocket `quizrooms_closed` / `quizrooms_closing` errors while redacting active rooms from `/api/public/bootstrap` and keeping Admin APIs (`/api/admin/schedule`, `/api/admin/schedule/override`) always accessible to HA admins. Fixed Admin Panel's Reload Packs button to call `button.press` on `button.quizrooms_reload_packs`.
- **Tests & Docs:** Added `tests/test_access_schedule.py` covering schedule boundaries, precedence, daily playtime persistence, graceful vs. immediate closing, `kids_only` scope, HTTP `423`/WS enforcement, XSS/input validation, and zero-leak shutdown (`80` offline tests total).

---

## [1.2.0] - 2026-11-27

HACS Default security review & Home Assistant native Entities/Actions release — explicit Admin-Armed Stage Room, scoped TV follow, configurable Overview lock & auto-return, 18 native HA entities, and 6 streamlined actions.

### Security & Changed
- **Explicit Admin-Armed Stage Room (`coordinator.py`, `stage_effects.py`, `views.py`, `admin-panel.js`):** Replaced the old `only_tv_followed_room` toggle with explicit per-room HA Admin arming (`stage_room_code` via authenticated `POST /quizrooms/api/admin/stage` `action="set_room"`). Unauthenticated LAN guests can still view public rooms on `/quizrooms/tv` with **zero** Home Assistant device calls (`light.*`, `media_player.*`, `tts.*`); Stage Effects only execute for the specific active room armed by an HA Admin (which automatically switches the TV to follow that room).
- **Admin Panel Stage Room Controls (`admin-panel.js`):** Added a **`✨ Stage On` / `✨ Stage Active`** toggle button and `✨ Stage Armed` badge on every active room card in **Live Rooms & TV**, plus a live **Active Stage Room** selector & **Disarm Stage** control in the **Stage Effects** tab.
- **Scoped TV Follow, Optional Overview Lock & Auto-Return (`coordinator.py`, `stage_effects.py`, `admin-panel.js`, `tv.js`):**
  - While a room is staged, public `/quizrooms/api/public/tv_mode` and WS `tv_set_mode` refuse switching to any other room (`403 Forbidden`), and `/quizrooms/tv` hides Follow on non-staged rooms.
  - Added **`Allow switching TV to Overview while a room is staged`** (default enabled; when unchecked, locks TV strictly to the staged room and hides **All Rooms** / Back key on `/quizrooms/tv`), plus conditional **`Suspend Stage Effects when TV switches to Overview`** (default enabled) and **`Auto-return TV to Staged Room`** (default enabled, `30s` default, configurable `5–300s` with a `1 Hz` countdown banner on `/quizrooms/tv`).
- **Expanded Native Home Assistant Entities & Streamlined Actions (`binary_sensor.py`, `switch.py`, `select.py`, `button.py`, `sensor.py`, `number.py`, `__init__.py`, `services.yaml`):**
  - Added **15 new native entities** (18 total under the single `QuizRooms` Service Device): `switch.quizrooms_stage_effects` (+ 3 `CONFIG` stage switches), `select.quizrooms_stage_room`, `select.quizrooms_tv_followed_room`, `select.quizrooms_tv_theme`, `select.quizrooms_stage_light_preset`, `select.quizrooms_stage_speaker_preset`, `binary_sensor.quizrooms_stage_active`, `number.quizrooms_stage_auto_return_seconds`, `button.quizrooms_restore_stage_lights`, `button.quizrooms_close_all_rooms`, `button.quizrooms_reload_packs`, and `sensor.quizrooms_installed_packs` (`DIAGNOSTIC`).
  - Consolidated legacy duplicate services (`tv_set_mode`, `pause_room`, `close_room`, `reload_packs`) into 6 clean, non-redundant Home Assistant actions: `quizrooms.control_room`, `quizrooms.open_tv_dashboard`, `quizrooms.trigger_stage_cue`, `quizrooms.get_active_rooms` (`SupportsResponse.ONLY`), `quizrooms.get_packs` (`SupportsResponse.ONLY`), and `quizrooms.create_room` (`SupportsResponse.OPTIONAL`).
- **Documentation & Tests:** Updated `docs/ARCHITECTURE.md`, `docs/FRONTEND_DESIGN.md`, `README.md`, and `AGENTS.md`, and added full security, entity-lifecycle, and service regression tests (`76` offline tests).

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
