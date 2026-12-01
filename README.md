<p align="center">
  <img src="custom_components/quizrooms/brand/logo.png" alt="QuizRooms" width="320" />
</p>

<h1 align="center">QuizRooms for Home Assistant</h1>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Default-41BDF5.svg?style=for-the-badge" alt="HACS Default" /></a>
  <a href="https://github.com/modestpharaoh/hass-quiz-rooms/releases"><img src="https://img.shields.io/github/v/release/modestpharaoh/hass-quiz-rooms?style=for-the-badge&color=success" alt="GitHub Release" /></a>
  <a href="https://github.com/modestpharaoh/hass-quiz-rooms/blob/main/LICENSE"><img src="https://img.shields.io/github/license/modestpharaoh/hass-quiz-rooms?style=for-the-badge" alt="License" /></a>
  <a href="https://www.home-assistant.io/"><img src="https://img.shields.io/badge/Home%20Assistant-2024.12%2B-41BDF5.svg?style=for-the-badge&logo=home-assistant" alt="Home Assistant" /></a>
  <a href="https://buymeacoffee.com/modestpharaoh"><img src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Support-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black" alt="Buy Me a Coffee" /></a>
</p>

<p align="center">
  <strong>Local-first, multi-room confidence-wagering party trivia &amp; Early Learner Mode for Home Assistant</strong><br/>
  Zero external CDNs · Zero Python dependencies · 61 built-in packs (4,299 questions) · 24 Early Learner Packs · Full English &amp; Arabic/RTL · 16:9 Smart TV Studio · TV-Synced Smart-Home Stage Effects
</p>

---

## ⭐ Support & Star the Project

If **QuizRooms** brings fun to your family game nights, living room TV, or Home Assistant setup, please consider **giving this repository a ⭐ Star on GitHub**!

- ⭐ **Star [modestpharaoh/hass-quiz-rooms](https://github.com/modestpharaoh/hass-quiz-rooms)** — it helps other Home Assistant enthusiasts discover the project and motivates continued development and new trivia packs.
- ☕ **Support my work:** [Buy Me a Coffee](https://buymeacoffee.com/modestpharaoh) — if you'd like to support ongoing development and new packs.
- 💡 **Share ideas & custom packs** — open an [Issue](https://github.com/modestpharaoh/hass-quiz-rooms/issues) to suggest trivia pack themes, Smart TV improvements, or language additions.
- 🐛 **Report bugs** — include your Home Assistant version, device/TV browser, and steps to reproduce.

---

## Screenshots

The same local UI your household actually uses: a phone in hand, a 16:9 TV on the wall, and the Home Assistant sidebar. Captured from the shipped Play, TV, and Admin frontends.

<p align="center">
  <img src="docs/screenshots/tv-studio.png" alt="QuizRooms TV Studio following a live flag round, with answer tiles, a leaderboard, player lock-in status, and a join QR code" width="920" />
</p>
<p align="center"><sub><strong>TV Studio</strong> — follow the live round, leaderboard, and join QR on the living-room display</sub></p>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/tv-idle.png" alt="QuizRooms TV idle screen with a join QR code and featured pack covers, including Early Learner packs" width="100%" />
      <br /><sub><strong>Idle screen</strong> — scan to host, with party and Early Learner packs ready offline</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/tv-kids.png" alt="QuizRooms TV Studio in Early Learner mode showing three animal picture tiles and star scores" width="100%" />
      <br /><sub><strong>Early Learner on TV</strong> — picture tiles, relaxed pace, and star scores</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/screenshots/tv-finale.png" alt="QuizRooms TV finale podium with confetti, top-three scores, superlative awards, and the room leaderboard" width="920" />
</p>
<p align="center"><sub><strong>Finale</strong> — podium, awards, and the room QR still on screen</sub></p>

<p align="center"><strong>Play</strong> — lobby, confidence wager, and one-tap Early Learner on a phone</p>

<table>
  <tr>
    <td width="33%" align="center" valign="top">
      <img src="docs/screenshots/play-lobby.png" alt="QuizRooms phone lobby with a nickname, avatar, and public rooms in English, Arabic, and Early Learner mode" width="100%" />
      <br /><sub><strong>Open lobby</strong> — public rooms in English, Arabic, and Early Learner</sub>
    </td>
    <td width="33%" align="center" valign="top">
      <img src="docs/screenshots/play-question.png" alt="QuizRooms phone question with a flag, multiple-choice answers, confidence wager chips, and a lock-in button" width="100%" />
      <br /><sub><strong>Lock in</strong> — pick an answer and wager the points you still have</sub>
    </td>
    <td width="33%" align="center" valign="top">
      <img src="docs/screenshots/play-kids.png" alt="QuizRooms Early Learner phone question with large animal picture tiles, a Listen button, and star score" width="100%" />
      <br /><sub><strong>Early Learner</strong> — one tap, no timer, stars instead of wagers</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/screenshots/play-create.png" alt="QuizRooms create-room sheet filtered to Early Learner packs, with ages, Try Again, and a relaxed timer" width="720" />
</p>
<p align="center"><sub><strong>Create a room</strong> — filter to Early Learner, pick ages, and turn on Try Again</sub></p>

<p align="center"><strong>Admin</strong> — Home Assistant sidebar panel</p>

<p align="center">
  <img src="docs/screenshots/admin-live.png" alt="QuizRooms admin Live Rooms and TV tab with party and Early Learner rooms, stage arming, and smart TV launch buttons" width="780" />
</p>
<p align="center"><sub><strong>Live Rooms &amp; TV</strong> — stage arming, join QR, follow mode, and one-click launch on LG webOS and Samsung TVs</sub></p>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/admin-stage.png" alt="QuizRooms admin Stage Effects tab with an armed room, selected RGB lights, and a multilingual speaker announcer" width="100%" />
      <br /><sub><strong>Stage Effects</strong> — arm one room, then drive lights and a local TTS announcer</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/admin-schedule.png" alt="QuizRooms admin Access and Schedule tab with closing-soon status, daily playtime, and a weekly open-hours grid" width="100%" />
      <br /><sub><strong>Access &amp; Schedule</strong> — open hours, daily playtime, and a kids-only lockdown</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/screenshots/admin-packs.png" alt="QuizRooms admin Packs and Import tab with a drag-and-drop importer and built-in, custom, and Early Learner packs" width="780" />
</p>
<p align="center"><sub><strong>Packs &amp; Import</strong> — built-in library, Early Learner packs, and drag-and-drop custom packs</sub></p>

---

## Key Features

- **100% Local-First & Zero External Dependencies:** All HTML, CSS, JavaScript, QR code generation, Web Audio SFX, 208 vector flags, 169 country map silhouettes, 110 brand logos, 61 square pack covers, 20 studio SVG avatars, original science/anatomy/wildlife/landmark diagrams, 450+ custom Early Learner vector illustrations (1,071 SVGs total), and local Latin + Arabic + Monospace WOFF fonts are served directly by Home Assistant (`"requirements": []`).
- **🧸 Early Learner Mode:**
  - **24 dedicated bilingual Early Learner Packs (1,235 questions, ages 3–8)** covering English & Arabic alphabets, Arabic letter forms & Harakat (`بـ / ـبـ / ـب`, `بَ / بِ / بُ`), English phonics & rhyming words, counting `1–20` + visual addition & more/fewer comparisons (with **separate Arabic packs** for Eastern Arabic-Indic `١–٢٠` and Western `1–20` numerals), colors/mixing & 2D/3D shapes, animals & habitats, fruits & foods, **My Body & Five Senses**, **Vehicles & Things That Go**, **Weather, Seasons & Sky**, **Everyday Objects Around the House**, **Opposites & Actions**, and a **Bilingual Picture-Word Bridge (`عربي ↔ EN`)**.
  - **Gentle, accessible gameplay:** One-tap giant visual tiles (`large_glyph`, `color_swatch`, `image_grid` with zero `A/B/C/D` prefixes), **No-Timer relaxed play** (`timer_seconds: 0`), **Star (`⭐`) scoring** (`+1` / `0`, never negative) with joyful All-Star finale badges, **Gentle "Try Again" mode** (wrong taps softly wobble/dim and speak *"Good try! Tap another one!"* / *"محاولة جميلة! جرّب خياراً آخر!"* on both mobile browser speech synthesis and Stage Effects speakers), **Solo / Parent-Led Auto-Advance (3s)** on Reveal, built-in **🔊 Listen / Auto-Read** (`window.speechSynthesis` EN & AR), and a **Parent Check** exit prompt.
- **Strict LAN-Only Stealth Security & DoS Hardening (`NetworkGuard`):** Guest, TV, WebSocket, media, and unknown `/quizrooms/*` routes allow only RFC 1918 + IPv6 ULA/link-local + admin-configured CIDRs by default. External or non-whitelisted requests are stealth-redirected (`302 Found → /`) straight to Home Assistant's default Lovelace dashboard or login screen with an empty body and zero QuizRooms fingerprint (so external scanners cannot detect QuizRooms), with fail-closed reverse-proxy & tunnel protection (`X-Forwarded-For`, Cloudflare `CF-Connecting-IP`/`CF-Ray`, Nabu Casa `X-Hass-Source`), CSWSH `Origin` checks (blocking `Origin: null`), global/per-IP WebSocket caps + slow-consumer eviction, bounded JSON/multipart stream guards, validated/sandboxed SVG delivery (`CSP: default-src 'none'; sandbox`), and automatic memory pruning.
- **Multi-Room Confidence Wagering & Blind Final Bonus Round:**
  - Concurrent Public and Private rooms, rounds in multiples of `5` (`5–25`), configurable question timers (`20s / 30s / 45s / 60s`), difficulty filtering (`Random`, `Easy`, `Medium`, `Hard`), snapshot isolation, and automatic idle TTL cleanup (15 min lobbies / 2 hr games).
  - One-time confidence wager chips (`1..N`, defaulting to lowest remaining chip) with optional wrong-wager deduction toggle.
  - Optional **★ Final Bonus Question (`bonus_round`)**: a blind high-stakes wager phase (`±5`–`±15` pts for 5 rounds; `±5`–`±30` pts for 10–25 rounds) where players lock their wager *before* seeing the final question (`+Wager` if correct, `−Wager` if wrong).
- **Open-Ended Party Games & No Repeated Answers:** Supports `open_ended: true` packs (**أتوبيس كومبليت** & **Autobus Complete**) with automatic starting-letter checking (`starts_with`) and a host toggle to reject duplicate answers across players in the same round or reused from earlier rounds (including Arabic spelling/diacritic/article normalization).
- **Mobile Guest SPA (`/quizrooms/play`):**
  - Sticky bottom Lock-In bar for one-handed phone play (`env(safe-area-inset-bottom)`), optional haptic vibration (`navigator.vibrate`) paired with Web Audio SFX, smart wager risk hints (`Risking +7 / −7` or `+7 / 0`), tiered wager grouping for `N >= 15`, tap-again fast confirm, non-destructive Reconnecting banner preserving typed drafts, and confirmation-protected room closing.
  - Fast **Create Room** pack picker with search, language/mode filters (`All`, `EN`, `AR`, `🧸 Early Learner`, `Open-Ended`), age-range pills, per-language **🎲 Random Packs** picker, and a live Selected Packs chip strip.
- **Globally Unique Player Avatars:** Choose from 20 studio SVG characters reserved uniquely across all active rooms or upload a client-cropped custom profile photo.
- **16:9 TV Studio Dashboard (`/quizrooms/tv`) & Smart TV Launcher:**
  - Viewport-fit (`100vh`) layout tuned for 720p-CSS Smart TV browsers (LG webOS, Samsung Tizen), Full HD (1080p), and 4K displays, with Overview & Follow modes and one-click launch from the Admin Panel to connected LG webOS, Android TV / Google TV, and Samsung Smart TVs.
  - Native TV remote D-Pad `:focus-visible` rings & arrow-key / Back-button navigation, **Safe Zone (Overscan)** bezel-padding toggle, animated `+N`/`−N` score deltas & `▲`/`▼` rank arrows on Reveal, final-5s amber→coral urgency pulse + **"All Locked In!"** transition banner, and a rotating 1:1 square-cover **Featured Trivia Packs** showcase on the idle screen.
- **Home Assistant Event Bus & TV-Synced Smart-Home Stage Effects (LAN-Only):**
  - Emits native `quizrooms_phase_changed` (including a `T-5s` final countdown hook) and `quizrooms_finale` events for custom automations.
  - Built-in zero-YAML **Stage Director** in the Admin Panel syncs living-room RGB/dimmer lights (Teal → Amber 5s pulse → Green/Red reveal flash → Trophy Gold + automatic pre-game light restore) and a local multilingual TTS speaker announcer (**Auto**, **EN**, **AR**, **DE**, **FR**, **ES**, **PT** + independent Q&A Speech + optional predefined volume) **strictly for a specific active room explicitly armed by a Home Assistant admin** (`✨ Stage On` in Live Rooms or **Active Stage Room** in Stage tab, with configurable TV Overview lock/suspend and `30s` auto-return) — so unauthenticated guests can never drive household devices on their own, and everything is automatically locked and discarded whenever External Access is enabled.
- **Tabbed Admin Sidebar Panel & Hot Pack Importer:** Pinned KPI strip + 4 tabs (**Live Rooms & TV**, **Stage Effects**, **Access & Schedule**, **Packs & Import**), header version badge and global Open/Closed master switch, inline **Show Join QR** popovers on active rooms, Stage Effects dirty-state guard + Discard/Reset + Selected Lights chip summary, drag-and-drop `.json`/`.zip` pack importer (Zip Slip & Zip Bomb protected), and Installed Packs search, filter (`All / Built-in / Custom / Early Learner`), and expandable **Preview Questions** drawer.
- **Light / Dark / Auto Themes:** Zero-flash theme switcher with neutral charcoal dark-grey studio dark mode and white-framed scannable QR codes.

---

## Installation (HACS)

<p align="left">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=modestpharaoh&repository=hass-quiz-rooms&category=integration" target="_blank" rel="noreferrer noopener"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open a repository inside the Home Assistant Community Store." /></a>
  <a href="https://my.home-assistant.io/redirect/config_flow_start/?domain=quizrooms" target="_blank" rel="noreferrer noopener"><img src="https://my.home-assistant.io/badges/config_flow_start.svg" alt="Open your Home Assistant instance and start setting up a new integration." /></a>
</p>

1. Click **Open HACS Repository** above (or open **HACS → Integrations → Explore & Download Repositories** and search for **QuizRooms**).
   - *If using as a custom repository:* **HACS → Integrations → Menu (`⋮`) → Custom repositories** → add `https://github.com/modestpharaoh/hass-quiz-rooms` with category **Integration**.
2. Install **QuizRooms** and restart Home Assistant.
3. Click **Add Integration to Home Assistant** above (or go to **Settings → Devices & Services → Add Integration → QuizRooms**).
4. Optional: Click **Configure** on the QuizRooms integration card anytime to update network options dynamically (no restart required).

---

## Quick Start (Play in 60 Seconds)

1. **Open the TV Studio Dashboard:** From **Sidebar → QuizRooms → Live Rooms & TV**, click **Open Dashboard** on your connected Smart TV (or open `http://<YOUR_HA_IP>:8123/quizrooms/tv` on any TV or tablet browser).
2. **Scan to Host on Your Phone:** Scan the Join QR code on the TV (or open `http://<YOUR_HA_IP>:8123/quizrooms/play`), pick a nickname & avatar, and tap **Create Room**.
3. **Pick Packs & Rules:** Search or filter by language (`EN`, `AR`, `Open-Ended`), tap **🎲 Random EN/AR Packs** or hand-pick packs, choose rounds (`5–25`), timer (`20–60s`), difficulty, and optional **★ Final Bonus Question**, then tap **Create & Open Lobby**.
4. **Join & Play:** Everyone scans the room QR code on the TV, the TV switches to **Follow** mode (via remote click, Admin Panel, or service call), and the host taps **Start Game**!

---

## Configuration Options

Available during initial setup and anytime under **Settings → Devices & Services → QuizRooms → Configure** (applied live without restarting Home Assistant):

| Option Key | UI Label | Default | Description |
| --- | --- | --- | --- |
| `allow_external_access` | Allow External Access | `false` | When `false` (recommended), guest, TV, WebSocket, and unauthenticated media endpoints are restricted strictly to local/allowed networks. Set `true` only if you intentionally want remote players over WAN/reverse proxy (automatically disables Stage Effects & HA Events for home safety). |
| `allowed_subnets` | Additional Allowed IP Subnets (CIDR) | `[]` | Optional chip-based list of IPv4/IPv6 CIDR subnets (type one subnet like `100.64.0.0/10` and press Enter to add; click `×` on any chip to remove) allowed in addition to built-in RFC 1918, IPv6 ULA, and link-local ranges (handy for Tailscale/WireGuard VPNs or VLANs). |
| `custom_lan_base_url` | Custom LAN Base URL | `""` | Optional override URL (e.g., `http://192.168.1.50:8123`) used for QR codes and Smart TV dashboard launching when Home Assistant's detected internal URL differs from your preferred LAN address. |

---

## Device & Read-Only Entities

All **13 strictly read-only entities** (`5` `binary_sensor` + `8` `sensor`) are grouped under a single Home Assistant **Service Device** (`QuizRooms`) and push live state reactively without polling.

> **Security Guarantee (Zero Writable Entities):** QuizRooms intentionally exposes **zero writable Home Assistant entities** (`switch`, `button`, `number`, `select`). Every mutation and device control lives in **HA-Admin-only actions** (`async_register_admin_service`) and the **Admin Sidebar Panel**, so non-admin Home Assistant accounts (e.g., kids) can monitor status on dashboards without ever being able to lift schedules, grant bonus time, reset daily playtime, or trigger smart-home lights/speakers. Private room join codes and names are also redacted from all read-only entity states and attributes.

### Primary Status & Live Telemetry Entities
| Entity ID | Platform | State | Details & Attributes |
| --- | --- | --- | --- |
| `binary_sensor.quizrooms_open` | `binary_sensor` | `on` / `off` | Live effective open/closed status respecting master switch, weekly/HA schedule, daily playtime cap, and parent overrides. Attributes: `state_detail`, `reason`, `lockdown_scope`, `next_open_at`, `next_close_at`, `override_mode`, `override_until`, `daily_minutes_used`, `daily_limit_minutes`, `daily_minutes_remaining`, `today_windows`, `custom_closed_message`. |
| `binary_sensor.quizrooms_master_enabled` | `binary_sensor` | `on` / `off` | Global Master Access enabled state (`enabled`), independent of schedules or daily limits. |
| `binary_sensor.quizrooms_stage_active` | `binary_sensor` | `on` / `off` | `on` whenever a room is armed and actively driving Stage Effects (not suspended in Overview or External-locked). Ideal automation trigger! |
| `sensor.quizrooms_active_games` | `sensor` | Integer (`>= 0`) | `state_class: measurement`. Attributes: `max_rooms`, `public_room_count`, `private_room_count`, `room_codes` *(public only)*, `rooms` *(public only)*. |
| `sensor.quizrooms_active_players` | `sensor` | Integer (`>= 0`) | `state_class: measurement`. Connected players across rooms. Attributes: `by_room` *(public only)*. |
| `sensor.quizrooms_daily_playtime` | `sensor` | Integer (`min`) | Active gameplay minutes used today (`device_class: duration`, `state_class: total_increasing`, persisted across restarts). Attributes: `date`, `limit_minutes`, `bonus_minutes_today`, `remaining_minutes`, `games_played_today`. |
| `sensor.quizrooms_next_schedule_change` | `sensor` | Timestamp | Next scheduled open or close time (`device_class: timestamp`). Attributes: `next_action` (`open` \| `close`), `reason`, `state_detail`. |
| `sensor.quizrooms_stage_room` | `sensor` | `"None"`, `"Private"`, or public room code | Currently armed Stage Effects room (redacted as `"Private"` for private rooms). Attributes: `armed`, `is_private`, `room_name`, `phase`, `round`, `total_rounds`, `suspended`, `auto_return_at_ms`. |
| `sensor.quizrooms_tv_status` | `sensor` | `"overview"` \| `"follow"` | Live TV Dashboard display mode (`room_code`, `room_is_private`, `room_name`, `theme`, `stage_room_code` — private rooms redacted). |

### Diagnostic Entities (`EntityCategory.DIAGNOSTIC`)
| Entity ID | Platform | State | Details & Attributes |
| --- | --- | --- | --- |
| `binary_sensor.quizrooms_schedule_enabled` | `binary_sensor` | `on` / `off` | Automatic open-hours schedule enabled state; attributes expose `schedule_source`, `ha_schedule_entity`, `lockdown_scope`, `closing_policy`, `daily_limit_minutes`, and `weekly` windows. |
| `binary_sensor.quizrooms_stage_effects_enabled` | `binary_sensor` | `on` / `off` | Stage Effects master enabled state (`off` with `external_locked: true` when External Access is enabled); attributes expose presets and TV auto-return settings. |
| `sensor.quizrooms_max_rooms` | `sensor` | Integer (`1–50`) | Configured maximum concurrent rooms (`options["max_rooms"]`, default `5`). Attributes: `active_rooms`, `can_create_room`. |
| `sensor.quizrooms_installed_packs` | `sensor` | Integer (e.g. `61`) | Attributes: `builtin_count`, `custom_count`, `early_learner_count`, `total_questions`. |

---

## Home Assistant Actions (Services)

All **10 mutating / device-acting actions** require **HA Admin** privileges (or an internal automation/script context), enforced via `async_register_admin_service`. Only the **2 read-only query actions** (`get_active_rooms`, `get_packs`) are open to non-admin Home Assistant users:

### `quizrooms.configure_access` *(HA Admin Only)*
Update the global Master Kill Switch (`enabled`), schedule enforcement (`schedule_enabled`, `schedule_source`, `ha_schedule_entity`), `lockdown_scope`, `closing_policy`, `daily_limit_minutes`, `bonus_step_minutes`, `custom_closed_message`, or reset today's playtime counter (`reset_daily_playtime: true`).

```yaml
action: quizrooms.configure_access
data:
  enabled: false
```

### `quizrooms.set_day_schedule` *(HA Admin Only)*
Configure open hours (1–3 `{start, end}` `HH:MM` windows) and enabled state for a specific weekday (`mon`–`sun`) or preset group (`weekdays`, `weekend`, `all`).

```yaml
action: quizrooms.set_day_schedule
data:
  day: weekdays
  enabled: true
  windows:
    - start: "16:00"
      end: "18:30"
```

### `quizrooms.set_access_override` *(HA Admin Only)*
Grant temporary bonus open time (`open_for`; omitting `duration_minutes` uses `bonus_step_minutes`), temporarily lock QuizRooms (`close_for`, with optional `custom_message`), or clear an active override (`clear`) without modifying the weekly schedule.

```yaml
action: quizrooms.set_access_override
data:
  mode: open_for
  duration_minutes: 30
```

### `quizrooms.configure_stage` *(HA Admin Only · LAN-Only)*
Enable/disable Stage Effects, arm or disarm a Stage Room (`stage_room_code`: 4-char code or `"none"`), switch `light_preset` / `speaker_preset`, or configure TV Overview lock, suspend, and auto-return delay (`5–300s`).

```yaml
action: quizrooms.configure_stage
data:
  stage_room_code: "Q7KM"
```

### `quizrooms.trigger_stage_cue` *(HA Admin Only · LAN-Only)*
Fire an immediate Stage Effects light/speaker cue (`amber_countdown`, `reveal_green`, `reveal_red`, `test_speaker`, `restore_lights`) with optional `language` override.

### `quizrooms.control_room` *(HA Admin Only)*
Run a lifecycle action on an active room (`start`, `pause`, `resume`, `toggle_pause`, `next_step`, `play_again`, `close`) or end all active rooms at once (`close_all`, disarming Stage Effects & restoring lights) — ideal for physical Zigbee/BLE couch "Host Clicker" buttons.

```yaml
action: quizrooms.control_room
data:
  room_code: "{{ states('sensor.quizrooms_stage_room') }}"
  action: next_step
```

### `quizrooms.set_tv_display` *(HA Admin Only)*
Steer the TV Studio Dashboard (`mode: overview` or `follow` with `room_code`) and/or push a TV Studio `theme` override (`auto`, `light`, `dark`).

### `quizrooms.configure_server` *(HA Admin Only)*
Update persisted concurrent room capacity (`max_rooms`: `1–50`) and/or hot-reload built-in & custom packs from disk (`reload_packs: true`) off the event loop.

### `quizrooms.open_tv_dashboard` *(HA Admin Only)*
Open `/quizrooms/tv` on a connected supported Smart TV `media_player` (**LG webOS**, **Android TV / Google TV**, or **Samsung Smart TV**).

```yaml
action: quizrooms.open_tv_dashboard
data:
  entity_id: media_player.living_room_tv
```

### `quizrooms.create_room` *(HA Admin Only · Optional Response Action)*
Create a lobby from an automation, dashboard button, or Assist voice routine — optionally arming Stage Effects (`arm_stage: true`), following on TV (`follow_on_tv: true`), and launching a Smart TV (`tv_entity_id`), returning `{room_code, room_name, join_url, tv_url, stage_armed}`.

```yaml
action: quizrooms.create_room
data:
  pack_ids: ["kids_animals_en"]
  room_name: "Morning Animals"
  round_count: 5
  arm_stage: true
  tv_entity_id: media_player.living_room_tv
response_variable: game
```

### `quizrooms.get_active_rooms` *(Read-Only Response Action)*
Returns `{active_count, max_rooms, room_codes, stage_room_code, tv, rooms}` into a `response_variable` with optional `status`, `visibility`, and `kids_mode` filters (redacts all tokens, and redacts private rooms for non-admin callers).

### `quizrooms.get_packs` *(Read-Only Response Action)*
Returns `{count, pack_ids, packs}` into a `response_variable` with optional `language`, `audience` (`all` / `standard` / `kids`), and `open_ended` filters.

---

## Home Assistant Event Bus & Smart-Home Stage Effects (LAN-Only)

> **Security Note:** Native Home Assistant events (`quizrooms_phase_changed`, `quizrooms_finale`) and built-in Smart-Home Stage Effects are **strictly available in LAN-Only mode (`allow_external_access: false`)**. If External Access is enabled, all events and physical light/speaker triggers are automatically discarded so remote internet visitors cannot trigger lights or speaker announcements inside your home.

### Built-In Stage Director (Zero-YAML Admin Panel Setup)
Open **Sidebar → QuizRooms → Stage Effects** to pair your living-room devices with the game currently followed on your TV Dashboard:
- **Stage Lights (`light.*`):** Multi-select RGB bulbs/strips or dimmers (with instant search filter and a dedicated **Selected Lights** removable chip bar), pick a preset (**Studio Showdown**, **Subtle Cue**, or **Dramatic Pulse**), and enable **Restore pre-game light state** so lights pulse **Amber** in the final 5 seconds, flash **Emerald Green** / **Crimson Red** on reveal, shimmer **Gold** at Finale, and automatically return to their original pre-game brightness & color.
- **Local Multilingual Speaker Announcer (`media_player.*` + `tts.*`):** Announces round winners and the grand champion with configurable **Announcement Language** (**Auto** matching the pack language, or force **English**, **Arabic**, **German**, **French**, **Spanish**, or **Portuguese**), an independent **Read Questions & Answers Aloud** toggle (works separately from the Announcer Preset in both **Standard** and **Early Learner** modes, including spoken *"Good try! Tap another one!"* prompts), and optional **Predefined Announcement Volume** (`5%–100%` slider + quick presets, or disabled to follow your speaker's existing volume), plus nickname/text SSML sanitization and automatic `tts.speak` (with Piper voice/locale switching) / legacy `tts.*_say` detection.

### Native Home Assistant Events
| Event Type | Triggered When | Key Payload Fields |
| --- | --- | --- |
| `quizrooms_phase_changed` | Round starts (`round_start`), 5 seconds left (`final_countdown`), answer revealed (`round_reveal`), paused/resumed (`paused` / `resumed`), or rematch (`play_again`) | `room_code`, `room_name`, `is_tv_followed`, `phase`, `sub_event`, `round_number`, `total_rounds`, `language`, `timer` (`duration_seconds`, `remaining_seconds`), `round_result` (`any_correct`, `majority_correct`, `none_correct`, `round_winner`, `overall_leader`) |
| `quizrooms_finale` | Game reaches Grand Finale podium | `room_code`, `room_name`, `is_tv_followed`, `language`, `is_tie`, `winner`, `co_winners`, `podium` (top 3), `awards` |
| `quizrooms_availability_changed` | QuizRooms transitions between open, closing/grace, and closed | `open`, `state_detail`, `reason`, `lockdown_scope`, `next_open_at`, `next_close_at`, `daily_minutes_used`, `daily_limit_minutes` |
| `quizrooms_closing_soon` | Enters the configured closing-soon warning window (default 5 min before close or daily limit) | `minutes_remaining`, `reason`, `closes_at`, `active_rooms` |

### Example YAML Automation
```yaml
automation:
  - alias: "QuizRooms — Living Room TV Stage Lights & Announcer"
    mode: restart
    trigger:
      - platform: event
        event_type: quizrooms_phase_changed
        event_data:
          is_tv_followed: true
        id: phase
      - platform: event
        event_type: quizrooms_finale
        event_data:
          is_tv_followed: true
        id: finale
    action:
      - choose:
          - conditions:
              - condition: trigger
                id: phase
              - condition: template
                value_template: "{{ trigger.event.data.sub_event == 'final_countdown' }}"
            sequence:
              - action: light.turn_on
                target:
                  entity_id: light.living_room_rgb
                data:
                  rgb_color: [245, 158, 11]
                  brightness_pct: 95
                  flash: short
          - conditions:
              - condition: trigger
                id: phase
              - condition: template
                value_template: "{{ trigger.event.data.sub_event == 'round_reveal' }}"
            sequence:
              - action: light.turn_on
                target:
                  entity_id: light.living_room_rgb
                data:
                  rgb_color: "{{ [16, 185, 129] if trigger.event.data.round_result.any_correct else [239, 68, 68] }}"
                  brightness_pct: 100
          - conditions:
              - condition: trigger
                id: finale
              - condition: template
                value_template: "{{ trigger.event.data.winner is not none }}"
            sequence:
              - action: tts.speak
                target:
                  entity_id: tts.piper
                data:
                  media_player_entity_id: media_player.living_room_speaker
                  message: "Congratulations to {{ trigger.event.data.winner.name }} for winning with {{ trigger.event.data.winner.score }} points!"
```

---

## Endpoints

| Endpoint | Access Policy | Purpose |
| --- | --- | --- |
| `/quizrooms/play` | LAN-only (no HA login) | Guest Open Lobby & Mobile Player App |
| `/quizrooms/tv` | LAN-only (no HA login) | 16:9 Studio TV Dashboard (Overview & Follow modes) |
| `/quizrooms/ws` | LAN-only | Multiplexed WebSocket (`?role=lobby\|room\|tv`) |
| `/quizrooms/media/{opaque_id}` | LAN or Authenticated HA User | Sandboxed pack images & covers (`CSP: default-src 'none'; sandbox`) |
| `/quizrooms/avatar/{kind}/{id}` | LAN or Authenticated HA User | Sandboxed preset SVG avatars & uploaded player photos |
| Sidebar → **QuizRooms** | HA Admin required | Tabbed Admin Monitor, Smart TV Launcher, Stage Director & Pack Importer |

---

## Built-In Trivia Packs (48 Packs · 3,348 Questions)

Every built-in pack includes a custom `160×160` square SVG cover and per-question `easy` / `medium` / `hard` difficulty tags (`29` English + `19` Arabic/RTL packs — including **11 Early Learner Packs**):

### 🧸 Early Learner Packs (11 Packs · 284 Questions)

Isolated under the **🧸 Early Learner** filter in Create Room and Admin Panel, automatically enabling Early Learner Mode defaults (one-tap visual tiles, Star `⭐` scoring, No-Timer relaxed pace, Gentle Try Again with spoken encouragement, optional 3s Auto-Advance, and browser Read Aloud):

| Pack | Language | Visual Style | Highlights |
| --- | --- | --- | --- |
| **ABC Letters** | EN | `large_glyph` & `image_grid` | 32 questions: A–Z letter recognition, uppercase-to-picture matching & phonetic starter cues |
| **الحروف العربية** | AR (RTL) | `large_glyph` & `image_grid` | 34 questions: Arabic letters (`أ`–`ي`) with picture matching, sounds & big RTL letter tiles |
| **Numbers & Counting 1–10** | EN | Visual Counting & `large_glyph` | 24 questions: count bundled apples, stars, ducks, balls & cars from `1` to `10` |
| **الأرقام والعد ١–١٠** | AR (RTL) | Visual Counting & `large_glyph` | 24 Arabic counting questions using **Eastern Arabic-Indic numerals (`١ ٢ ٣ ٤ ٥ ٦ ٧ ٨ ٩ ١٠`)** |
| **الأرقام والعد 1–10** | AR (RTL) | Visual Counting & `large_glyph` | 24 Arabic counting questions using **Western digits (`1 2 3 4 5 6 7 8 9 10`)** |
| **Colors & Shapes** | EN | `color_swatch` & `image_grid` | 25 questions: big color swatches (Red, Blue, Yellow, Green, Orange, Purple, Pink) & shapes (Circle, Square, Triangle, Star, Heart) |
| **الألوان والأشكال** | AR (RTL) | `color_swatch` & `image_grid` | 25 Arabic color swatch & shape recognition questions |
| **Friendly Animals & Sounds** | EN | `image_grid` | 24 questions: tap the matching animal picture from its sound or clue (Cat, Dog, Duck, Cow, Lion, Elephant, Frog, Bee & more) |
| **الحيوانات وأصواتها** | AR (RTL) | `image_grid` | 24 Arabic animal picture & sound matching questions |
| **Yummy Fruits & Food** | EN | `image_grid` | 24 questions: recognize Apple, Banana, Strawberry, Watermelon, Orange, Grapes, Carrot, Milk, Bread & more |
| **الفواكه والطعام** | AR (RTL) | `image_grid` | 24 Arabic fruits & healthy snacks visual matching questions |

### 🎉 Party & General Knowledge Packs (37 Packs · 3,064 Questions)

| Pack | Language | Mode | Highlights |
| --- | --- | --- | --- |
| **World General Geography** | EN | MC & Free-Text | 330 original questions on rivers, mountains, deserts, oceans, straits, islands, borders & landmarks |
| **FIFA World Cup Trivia** | EN | MC & Free-Text | 235 original questions on champions, finals (1930–2022), hosts, stadiums, Golden Boot winners, records & 2026 |
| **Space & Astronomy / الفضاء والفلك** | EN & AR (RTL) | MC & Free-Text | 36 EN + 36 AR questions on planets, moons, constellations, telescopes & missions with local SVG diagrams |
| **World Cuisines & Signature Dishes / مطابخ وأطباق العالم** | EN & AR (RTL) | MC & Free-Text | 36 EN + 36 AR questions on iconic dishes, spices, street foods & culinary origins |
| **Human Body & Medicine / جسم الإنسان والطب** | EN & AR (RTL) | MC & Free-Text | 36 EN + 36 AR questions on organs, bones, blood types & medical breakthroughs with vector anatomy SVGs |
| **Wildlife & Animal Kingdom / عالم الحيوان والطبيعة** | EN & AR (RTL) | MC & Free-Text | 36 EN + 36 AR questions on habitats, animal records & collective nouns with local wildlife silhouettes |
| **Inventions & Great Discoveries / الاختراعات والاكتشافات** | EN & AR (RTL) | MC & Free-Text | 36 EN + 36 AR questions on historic inventors, everyday technologies & accidental breakthroughs |
| **World Currencies & Timezones** | EN | MC & Free-Text | 40 original questions on world currencies, symbols & extreme global timezone facts |
| **Iconic World Landmarks & Wonders / معالم وعجائب العالم** | EN & AR (RTL) | MC & Free-Text | 36 EN + 36 AR questions on ancient wonders, UNESCO sites, bridges & mosques with vector silhouettes |
| **Sports & Olympic Records / الرياضة والأولمبياد** | EN & AR (RTL) | MC & Free-Text | 36 EN + 36 AR questions on Olympic history, football, tennis, rules & athletic records |
| **Mental Math, Logic & Riddles / ألغاز ومنطق ورياضيات ذهنية** | EN & AR (RTL) | MC & Free-Text | 36 EN + 36 AR fast-paced sequences, geometry puzzles & classic lateral-thinking riddles |
| **أمثال وبلاغة عربية (Arabic Proverbs & Eloquence)** | AR (RTL) | MC & Free-Text | 36 Arabic questions on completing classic proverbs, classical vocabulary, roots & rhetoric |
| **World Countries & Global Flags** | EN | MC & Free-Text | 208 questions featuring locally bundled vector flags (197 countries + EU, UN, Arab League, NATO, Olympics, AU, ASEAN, GCC & more) |
| **Guess the Country on the Map** | EN | MC & Free-Text | 168 questions featuring locally bundled country map silhouette SVGs (derived from Public Domain Natural Earth 1:50m vectors) |
| **Famous World Logos** | EN | MC & Free-Text | 110 locally bundled vector brand/app/gaming/auto/smart-home logo SVGs (via CC0 Simple Icons) |
| **World Countries & Capitals** | EN | MC & Free-Text | 196 world countries & capitals with Arabic/local aliases |
| **World Populations (2026)** | EN | MC & Free-Text | 90 countries with 2026 demographic estimates |
| **Official Languages of the World** | EN | MC & Free-Text | 105 countries & their official national languages |
| **أتوبيس كومبليت** | AR (RTL) | Open-Ended Only | 336 random Arabic rounds (14 categories × 24 letters) |
| **Autobus Complete (English)** | EN | Open-Ended Only | 336 random English rounds (14 categories × 24 letters) |
| **General Knowledge Studio** | EN | MC & Free-Text | 28 curated questions including custom visual SVGs |
| **معلومات عامة عربية** | AR (RTL) | MC & Free-Text | 18 general knowledge questions in Arabic |
| **General Technology** | EN | MC & Free-Text | 36 questions on computing, networking, security & smart homes |
| **التكنولوجيا والمعلوماتية** | AR (RTL) | MC & Free-Text | 36 Arabic technology & computing questions |
| **معلومات عامة عن العالم العربي** | AR (RTL) | MC & Free-Text | 36 Arabic questions on Arab world geography, landmarks & heritage |
| **Europe & Western World GK** | EN | MC & Free-Text | 36 questions on European & Western geography, history & culture |
| **Africa General Knowledge** | EN | MC & Free-Text | 36 questions on African geography, wildlife, kingdoms & heritage |
| **Asia General Knowledge** | EN | MC & Free-Text | 36 questions on Asian peaks, rivers, Silk Road cities & culture |
| **South America General Knowledge** | EN | MC & Free-Text | 36 questions on the Andes, Amazon, Patagonia & landmarks |

---

## Troubleshooting & Tips

- **QR Codes point to the wrong IP or external domain:** Set **Custom LAN Base URL** (e.g., `http://192.168.1.50:8123`) under **Settings → Devices & Services → QuizRooms → Configure**.
- **TV edges slightly clipped on an older TV:** Click **Safe Zone: Off → On** in the top-right header of `/quizrooms/tv` (accessible via TV remote D-Pad) to enable overscan-safe bezel margins.
- **Guests on a guest VLAN / Tailscale get redirected back to Home Assistant's login/dashboard (`/`):** By design, non-whitelisted IPs are stealth-redirected to `/` with zero QuizRooms fingerprint. Add their subnet CIDR (e.g., `192.168.50.0/24` or `100.64.0.0/10`) as a chip under **Additional Allowed IP Subnets (CIDR)** in Configure.
- **Stage Effects show "Disabled while External Access is enabled":** By design, smart-home light/speaker effects and HA events run strictly in LAN-Only mode (`allow_external_access: false`).

---

## Documentation

- **[Changelog](CHANGELOG.md)** — Release history and HACS-compatible release notes.
- **[Architecture & Design](docs/ARCHITECTURE.md)** — Backend architecture, state machines (including Blind Final Bonus Round), WebSocket flows, security model, non-blocking async design, Stage Director, and Smart TV launcher diagrams.
- **[Access Control, Weekly Schedule & Kids Screen-Time Governance](docs/ACCESS_CONTROL_AND_SCHEDULING.md)** — Master kill switch, per-day multi-window scheduling, HA `schedule.*` helper integration, daily playtime budgets, graceful closing policy, and `423 Locked`/WS enforcement matrix.
- **[Home Assistant Entities, Actions & Automation Guide](docs/HOME_ASSISTANT_INTEGRATION.md)** — Zero-writable-entity security model, complete 13 read-only entity / 12 action (10 HA Admin + 2 Read-Only) / 4 event reference, and ready-to-use YAML automation cookbook.
- **[Frontend UI & Design System](docs/FRONTEND_DESIGN.md)** — Mobile Player SPA, 16:9 Studio TV Dashboard (Full HD / webOS / Tizen / 4K), 4-Tab Admin Sidebar Panel, Closed Screens, theming, and RTL layout architecture.
- **[Custom Pack Authoring Guide](docs/PACK_AUTHORING.md)** — Complete `pack.json` schema, `.zip` media packaging, `open_ended` & `difficulty` examples, and security limits.
- **[Third-Party Open-Source Licenses](docs/THIRD_PARTY_LICENSES.md)** — Attribution and full license notices for bundled open-source flags, maps, logos, and local WOFF fonts.

---

## Running Tests

```bash
pytest -v
```

---

## License

**QuizRooms** source code, original trivia packs, studio SVG avatars, pack covers, and brand artwork are licensed under the **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)**.

Bundled third-party open-source assets (flag SVGs, country map silhouettes, brand logo glyphs, and local WOFF fonts) remain under their own respective licenses (`MIT`, `CC0 1.0`, `Ubuntu Font Licence 1.0`, `DejaVu / Bitstream Vera`, and `SIL OFL 1.1`) as separate aggregate assets and are not relicensed under AGPL-3.0. See [docs/THIRD_PARTY_LICENSES.md](docs/THIRD_PARTY_LICENSES.md) for full notices and license texts.

---

## Credits & Acknowledgments

- **Created & Maintained by:** [@modestpharaoh](https://github.com/modestpharaoh)
- **Built for:** The [Home Assistant](https://www.home-assistant.io/) & [HACS](https://hacs.xyz/) open-source smart-home community.
- **Bundled Open-Source Assets (100% Local & Offline):**
  - **[flag-icons](https://github.com/lipis/flag-icons)** (MIT License) — world country flag SVGs.
  - **[Natural Earth](https://www.naturalearthdata.com/)** (Public Domain / CC0) — 1:50m country boundary vectors used to generate map silhouette SVGs.
  - **[Simple Icons](https://simpleicons.org/)** (CC0 1.0 Universal) — brand vector glyphs used in the Famous World Logos trivia pack.
  - **[Ubuntu Font Family](https://ubuntu.com/legal/font-licence)** (UFL 1.0), **[DejaVu Fonts / Bitstream Vera](https://dejavu-fonts.github.io/)** (DejaVu License), and **[Google Noto Sans Mono](https://fonts.google.com/noto)** (SIL OFL 1.1) — local offline Latin, Arabic, and tabular monospace typography.
  - See [docs/THIRD_PARTY_LICENSES.md](docs/THIRD_PARTY_LICENSES.md) for full license texts and notices.

If you enjoy **QuizRooms**, don't forget to **⭐ star the repo** on GitHub!

---

## ☕ Support My Work

If **QuizRooms** brings fun to your home, consider supporting ongoing development and new trivia packs:

<a href="https://buymeacoffee.com/modestpharaoh" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" height="45" /></a>
