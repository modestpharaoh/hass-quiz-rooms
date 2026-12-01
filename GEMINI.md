# Gemini / Antigravity Project Guide

Follow all repository engineering rules, Home Assistant async invariants, security constraints, Smart TV compatibility requirements, and verification commands in `AGENTS.md` (plus `docs/ARCHITECTURE.md` and `docs/FRONTEND_DESIGN.md`).

## Key Reminders
- **Zero external dependencies / CDNs** (`manifest.json` `"requirements": []`, no missing `.woff2` font URLs in `theme.css`).
- **Zero blocking filesystem I/O inside `async def`** — always offload via `coordinator.async_run_in_executor(...)`.
- **LAN-only security, zero writable entities, admin services & Stage Effects kill switch:** Never insert middleware into `hass.http.app.middlewares`; enforce `_check_network_guard(...)` in every unauthenticated view, keep `PLATFORMS = ("binary_sensor", "sensor")` strictly read-only (zero writable entities, with private room codes/names redacted on sensors), keep all 10 mutating/device-acting HA services registered with `async_register_admin_service`, keep `StageDirector` & HA events strictly disabled when `allow_external_access` is `True`, and never leak answers during `question` or `bonus_wager`.
- **Smart TV & low-end mobile performance:** All SVGs (1,071+) must be strictly valid XML with explicit `width` and `height` attributes for LG webOS TV compatibility; keep `/tv` viewport-fit (`100vh`) with Overscan Safe Zone & D-Pad focus rings, and preserve persistent DOM shells, 8–10 Hz GPU `transform: scaleX()` timers, `qrcode.js` LRU caching, and `data-tv-perf="lite"` / `data-mobile-perf="lite"` across `tv.js` and `play.js`.
- **Version sync:** Keep SemVer (`X.Y.Z`) synced across `manifest.json`, `const.py`, `play.html`, and `tv.html` together (plus `pyproject.toml` and `CHANGELOG.md`).
- **Verify** with `pytest -v` (87 offline tests) and `node --check` on modified frontend JS files.
