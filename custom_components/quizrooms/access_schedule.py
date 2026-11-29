"""Global access switch, weekly open-hours schedule, and kids screen-time governance."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
import logging
import re
import time as _time
from typing import Any, Callable

from .const import (
    ACCESS_STATE_CLOSED,
    ACCESS_STATE_CLOSING_SOON,
    ACCESS_STATE_GRACE_FINISHING,
    ACCESS_STATE_OPEN,
    ALLOWED_CLOSING_POLICIES,
    ALLOWED_LOCKDOWN_SCOPES,
    ALLOWED_OVERRIDE_MODES,
    ALLOWED_SCHEDULE_SOURCES,
    AUDIENCE_KIDS,
    CLOSING_POLICY_FINISH_GAME,
    CLOSING_POLICY_IMMEDIATE,
    DEFAULT_BONUS_STEP_MINUTES,
    DEFAULT_CLOSING_WARNING_MINUTES,
    DEFAULT_GRACE_MAX_MINUTES,
    LOCKDOWN_SCOPE_ALL,
    LOCKDOWN_SCOPE_KIDS_ONLY,
    MAX_BONUS_STEP_MINUTES,
    MAX_CLOSING_WARNING_MINUTES,
    MAX_CUSTOM_CLOSED_MESSAGE_LEN,
    MAX_DAILY_LIMIT_MINUTES,
    MAX_GRACE_MAX_MINUTES,
    MAX_OVERRIDE_DURATION_MINUTES,
    MAX_WINDOWS_PER_DAY,
    MIN_BONUS_STEP_MINUTES,
    MIN_GRACE_MAX_MINUTES,
    MIN_OVERRIDE_DURATION_MINUTES,
    OVERRIDE_CLOSED_UNTIL,
    OVERRIDE_NONE,
    OVERRIDE_OPEN_UNTIL,
    SCHEDULE_SOURCE_HA,
    SCHEDULE_SOURCE_WEEKLY,
    WEEKDAY_KEYS,
)

_LOGGER = logging.getLogger(__name__)

_TIME_START_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_TIME_END_RE = re.compile(r"^(?:([01]\d|2[0-3]):([0-5]\d)|24:00)$")
_HA_SCHEDULE_ENTITY_RE = re.compile(r"^schedule\.[a-z0-9_]{1,100}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")

RUNTIME_STORAGE_KEY = "quizrooms.access_runtime"
RUNTIME_STORAGE_VERSION = 1
RUNTIME_SAVE_DEBOUNCE_SECONDS = 60.0


class AccessScheduleError(Exception):
    """Raised when access schedule configuration or override input is invalid."""

    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code

    def to_dict(self) -> dict[str, Any]:
        return {"error": self.code, "message": self.message}


class AccessDeniedError(Exception):
    """Raised when a public action is blocked because QuizRooms is closed or closing."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 423,
        availability: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.availability = availability

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.availability is not None:
            payload["availability"] = self.availability
        return payload


def _default_local_now() -> datetime:
    """Return timezone-aware local datetime using Home Assistant's configured timezone."""
    try:
        from homeassistant.util import dt as dt_util

        now_fn = getattr(dt_util, "now", None)
        if callable(now_fn):
            dt = now_fn()
            if isinstance(dt, datetime):
                return dt
    except Exception:
        pass
    return datetime.now().astimezone()


def _parse_iso_dt(raw: Any, fallback_tz: Any) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=fallback_tz)
        return dt.astimezone(fallback_tz)
    except (ValueError, TypeError):
        return None


def _require_int(raw: Any, field_name: str, *, min_val: int, max_val: int) -> int:
    if isinstance(raw, bool):
        raise AccessScheduleError(
            "invalid_config",
            f"Field '{field_name}' must be an integer, not a boolean.",
        )
    try:
        if isinstance(raw, float):
            if not raw.is_integer():
                raise ValueError("non-integer float")
            val = int(raw)
        else:
            val = int(raw)
    except (TypeError, ValueError) as err:
        raise AccessScheduleError(
            "invalid_config",
            f"Field '{field_name}' must be an integer between {min_val} and {max_val}.",
        ) from err
    if val < min_val or val > max_val:
        raise AccessScheduleError(
            "invalid_config",
            f"Field '{field_name}' must be between {min_val} and {max_val}.",
        )
    return val


def sanitize_closed_message(raw: Any) -> str:
    """Strip control chars, collapse whitespace, and clamp custom closed message safely."""
    if raw is None:
        return ""
    text = _CONTROL_CHARS_RE.sub(" ", str(raw))
    text = " ".join(text.split()).strip()
    if len(text) > MAX_CUSTOM_CLOSED_MESSAGE_LEN:
        text = text[:MAX_CUSTOM_CLOSED_MESSAGE_LEN].rstrip()
    return text


def _time_to_minutes(hhmm: str, *, allow_24: bool) -> int:
    if not isinstance(hhmm, str):
        raise AccessScheduleError("invalid_time", "Time value must be a string in HH:MM format.")
    clean = hhmm.strip()
    if allow_24 and clean == "24:00":
        return 1440
    m = _TIME_START_RE.match(clean)
    if not m:
        raise AccessScheduleError(
            "invalid_time",
            f"Invalid time '{hhmm}'. Expected HH:MM (00:00 to {'24:00' if allow_24 else '23:59'}).",
        )
    return int(m.group(1)) * 60 + int(m.group(2))


def _minutes_to_time(total_minutes: int) -> str:
    if total_minutes >= 1440:
        return "24:00"
    hh, mm = divmod(max(0, total_minutes), 60)
    return f"{hh:02d}:{mm:02d}"


@dataclass(frozen=True)
class TimeWindow:
    """Single daily open time window [start, end) in HH:MM."""

    start: str
    end: str

    @property
    def start_minutes(self) -> int:
        return _time_to_minutes(self.start, allow_24=False)

    @property
    def end_minutes(self) -> int:
        return _time_to_minutes(self.end, allow_24=True)

    def to_dict(self) -> dict[str, str]:
        return {"start": self.start, "end": self.end}


@dataclass
class DaySchedule:
    """Per-weekday enable toggle and 0..3 open time windows."""

    enabled: bool = True
    windows: list[TimeWindow] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "windows": [w.to_dict() for w in self.windows],
        }


def default_weekly_schedule() -> dict[str, DaySchedule]:
    return {
        "mon": DaySchedule(True, [TimeWindow("16:00", "19:00")]),
        "tue": DaySchedule(True, [TimeWindow("16:00", "19:00")]),
        "wed": DaySchedule(True, [TimeWindow("16:00", "19:00")]),
        "thu": DaySchedule(True, [TimeWindow("16:00", "19:00")]),
        "fri": DaySchedule(True, [TimeWindow("15:00", "21:00")]),
        "sat": DaySchedule(True, [TimeWindow("10:00", "21:00")]),
        "sun": DaySchedule(True, [TimeWindow("10:00", "20:00")]),
    }


def validate_windows(raw_windows: Any, *, day_label: str = "day") -> list[TimeWindow]:
    """Validate, sort, and merge overlapping time windows for a single weekday."""
    if raw_windows is None:
        return []
    if not isinstance(raw_windows, list):
        raise AccessScheduleError(
            "invalid_windows", f"Windows for '{day_label}' must be a list of {{start, end}} objects."
        )
    if len(raw_windows) > MAX_WINDOWS_PER_DAY:
        raise AccessScheduleError(
            "too_many_windows",
            f"At most {MAX_WINDOWS_PER_DAY} time windows are allowed per day ({day_label}).",
        )
    parsed: list[tuple[int, int]] = []
    for item in raw_windows:
        if not isinstance(item, dict):
            raise AccessScheduleError(
                "invalid_windows", f"Each window for '{day_label}' must be an object with start and end."
            )
        start_m = _time_to_minutes(str(item.get("start") or ""), allow_24=False)
        end_m = _time_to_minutes(str(item.get("end") or ""), allow_24=True)
        if end_m <= start_m:
            raise AccessScheduleError(
                "invalid_window_range",
                f"Window end ({item.get('end')}) must be after start ({item.get('start')}) on {day_label}.",
            )
        parsed.append((start_m, end_m))

    if not parsed:
        return []

    parsed.sort(key=lambda pair: (pair[0], pair[1]))
    merged: list[tuple[int, int]] = [parsed[0]]
    for start_m, end_m in parsed[1:]:
        prev_s, prev_e = merged[-1]
        if start_m <= prev_e:
            merged[-1] = (prev_s, max(prev_e, end_m))
        else:
            merged.append((start_m, end_m))

    return [TimeWindow(_minutes_to_time(s), _minutes_to_time(e)) for s, e in merged]


@dataclass
class AccessScheduleConfig:
    """Validated, persisted configuration for global access control and weekly schedules."""

    enabled: bool = True
    schedule_enabled: bool = False
    schedule_source: str = SCHEDULE_SOURCE_WEEKLY
    ha_schedule_entity: str = ""
    lockdown_scope: str = LOCKDOWN_SCOPE_ALL
    closing_policy: str = CLOSING_POLICY_FINISH_GAME
    closing_warning_minutes: int = DEFAULT_CLOSING_WARNING_MINUTES
    grace_max_minutes: int = DEFAULT_GRACE_MAX_MINUTES
    daily_limit_minutes: int = 0
    bonus_step_minutes: int = DEFAULT_BONUS_STEP_MINUTES
    custom_closed_message: str = ""
    weekly: dict[str, DaySchedule] = field(default_factory=default_weekly_schedule)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "schedule_enabled": bool(self.schedule_enabled),
            "schedule_source": self.schedule_source,
            "ha_schedule_entity": self.ha_schedule_entity,
            "lockdown_scope": self.lockdown_scope,
            "closing_policy": self.closing_policy,
            "closing_warning_minutes": int(self.closing_warning_minutes),
            "grace_max_minutes": int(self.grace_max_minutes),
            "daily_limit_minutes": int(self.daily_limit_minutes),
            "bonus_step_minutes": int(self.bonus_step_minutes),
            "custom_closed_message": self.custom_closed_message,
            "weekly": {day: self.weekly[day].to_dict() for day in WEEKDAY_KEYS},
        }

    @classmethod
    def from_raw(
        cls,
        raw: dict[str, Any] | None,
        *,
        base: "AccessScheduleConfig | None" = None,
        strict: bool = True,
    ) -> "AccessScheduleConfig":
        """Build a validated AccessScheduleConfig from raw dict (merging over `base` if provided)."""
        cur = base if base is not None else cls()
        if not raw:
            return cls(
                enabled=cur.enabled,
                schedule_enabled=cur.schedule_enabled,
                schedule_source=cur.schedule_source,
                ha_schedule_entity=cur.ha_schedule_entity,
                lockdown_scope=cur.lockdown_scope,
                closing_policy=cur.closing_policy,
                closing_warning_minutes=cur.closing_warning_minutes,
                grace_max_minutes=cur.grace_max_minutes,
                daily_limit_minutes=cur.daily_limit_minutes,
                bonus_step_minutes=cur.bonus_step_minutes,
                custom_closed_message=cur.custom_closed_message,
                weekly={
                    d: DaySchedule(cur.weekly[d].enabled, list(cur.weekly[d].windows))
                    for d in WEEKDAY_KEYS
                },
            )
        if not isinstance(raw, dict):
            if strict:
                raise AccessScheduleError("invalid_config", "Schedule payload must be a JSON object.")
            return cls.from_raw(None, base=cur, strict=False)

        def _bool(key: str, default: bool) -> bool:
            if key not in raw:
                return default
            val = raw[key]
            if isinstance(val, bool):
                return val
            if strict:
                raise AccessScheduleError("invalid_config", f"Field '{key}' must be a boolean.")
            return bool(val)

        enabled = _bool("enabled", cur.enabled)
        schedule_enabled = _bool("schedule_enabled", cur.schedule_enabled)

        schedule_source = str(raw.get("schedule_source", cur.schedule_source) or SCHEDULE_SOURCE_WEEKLY).strip().lower()
        if schedule_source not in ALLOWED_SCHEDULE_SOURCES:
            if strict:
                raise AccessScheduleError(
                    "invalid_config",
                    f"schedule_source must be one of {ALLOWED_SCHEDULE_SOURCES}.",
                )
            schedule_source = SCHEDULE_SOURCE_WEEKLY

        ha_entity = str(raw.get("ha_schedule_entity", cur.ha_schedule_entity) or "").strip().lower()
        if ha_entity and not _HA_SCHEDULE_ENTITY_RE.fullmatch(ha_entity):
            if strict:
                raise AccessScheduleError(
                    "invalid_config",
                    "ha_schedule_entity must be a valid Home Assistant 'schedule.<name>' entity ID.",
                )
            ha_entity = ""

        lockdown_scope = str(raw.get("lockdown_scope", cur.lockdown_scope) or LOCKDOWN_SCOPE_ALL).strip().lower()
        if lockdown_scope not in ALLOWED_LOCKDOWN_SCOPES:
            if strict:
                raise AccessScheduleError(
                    "invalid_config",
                    f"lockdown_scope must be one of {ALLOWED_LOCKDOWN_SCOPES}.",
                )
            lockdown_scope = LOCKDOWN_SCOPE_ALL

        closing_policy = str(raw.get("closing_policy", cur.closing_policy) or CLOSING_POLICY_FINISH_GAME).strip().lower()
        if closing_policy not in ALLOWED_CLOSING_POLICIES:
            if strict:
                raise AccessScheduleError(
                    "invalid_config",
                    f"closing_policy must be one of {ALLOWED_CLOSING_POLICIES}.",
                )
            closing_policy = CLOSING_POLICY_FINISH_GAME

        def _int_field(key: str, default: int, lo: int, hi: int) -> int:
            if key not in raw or raw[key] is None:
                return default
            try:
                return _require_int(raw[key], key, min_val=lo, max_val=hi)
            except AccessScheduleError:
                if strict:
                    raise
                return default

        closing_warning_minutes = _int_field(
            "closing_warning_minutes", cur.closing_warning_minutes, 0, MAX_CLOSING_WARNING_MINUTES
        )
        grace_max_minutes = _int_field(
            "grace_max_minutes", cur.grace_max_minutes, MIN_GRACE_MAX_MINUTES, MAX_GRACE_MAX_MINUTES
        )
        daily_limit_minutes = _int_field(
            "daily_limit_minutes", cur.daily_limit_minutes, 0, MAX_DAILY_LIMIT_MINUTES
        )
        bonus_step_minutes = _int_field(
            "bonus_step_minutes", cur.bonus_step_minutes, MIN_BONUS_STEP_MINUTES, MAX_BONUS_STEP_MINUTES
        )

        custom_closed_message = (
            sanitize_closed_message(raw["custom_closed_message"])
            if "custom_closed_message" in raw
            else cur.custom_closed_message
        )

        weekly: dict[str, DaySchedule] = {
            d: DaySchedule(cur.weekly[d].enabled, list(cur.weekly[d].windows))
            for d in WEEKDAY_KEYS
        }
        raw_weekly = raw.get("weekly")
        if raw_weekly is not None:
            if not isinstance(raw_weekly, dict):
                if strict:
                    raise AccessScheduleError("invalid_config", "'weekly' must be an object keyed by mon..sun.")
            else:
                for day_key, day_val in raw_weekly.items():
                    norm_day = str(day_key).strip().lower()
                    if norm_day not in WEEKDAY_KEYS:
                        if strict:
                            raise AccessScheduleError(
                                "invalid_day",
                                f"Unknown weekday key '{day_key}'. Expected one of {WEEKDAY_KEYS}.",
                            )
                        continue
                    if not isinstance(day_val, dict):
                        if strict:
                            raise AccessScheduleError(
                                "invalid_config", f"Schedule for '{norm_day}' must be an object."
                            )
                        continue
                    day_en = day_val.get("enabled", weekly[norm_day].enabled)
                    if not isinstance(day_en, bool):
                        if strict:
                            raise AccessScheduleError(
                                "invalid_config", f"'{norm_day}.enabled' must be a boolean."
                            )
                        day_en = bool(day_en)
                    if "windows" in day_val:
                        try:
                            wins = validate_windows(day_val.get("windows"), day_label=norm_day)
                        except AccessScheduleError:
                            if strict:
                                raise
                            wins = list(weekly[norm_day].windows)
                    else:
                        wins = list(weekly[norm_day].windows)
                    weekly[norm_day] = DaySchedule(enabled=day_en, windows=wins)

        return cls(
            enabled=enabled,
            schedule_enabled=schedule_enabled,
            schedule_source=schedule_source,
            ha_schedule_entity=ha_entity,
            lockdown_scope=lockdown_scope,
            closing_policy=closing_policy,
            closing_warning_minutes=closing_warning_minutes,
            grace_max_minutes=grace_max_minutes,
            daily_limit_minutes=daily_limit_minutes,
            bonus_step_minutes=bonus_step_minutes,
            custom_closed_message=custom_closed_message,
            weekly=weekly,
        )


@dataclass
class AccessRuntimeState:
    """Persisted daily playtime counters & active temporary parent override."""

    date: str = ""
    playtime_seconds: float = 0.0
    bonus_minutes_today: int = 0
    games_played_today: int = 0
    override_mode: str = OVERRIDE_NONE
    override_until_iso: str | None = None
    override_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "playtime_seconds": round(float(self.playtime_seconds), 2),
            "bonus_minutes_today": int(self.bonus_minutes_today),
            "games_played_today": int(self.games_played_today),
            "override_mode": self.override_mode,
            "override_until_iso": self.override_until_iso,
            "override_message": self.override_message,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AccessRuntimeState":
        if not isinstance(raw, dict):
            return cls()
        mode = str(raw.get("override_mode") or OVERRIDE_NONE).strip().lower()
        if mode not in ALLOWED_OVERRIDE_MODES:
            mode = OVERRIDE_NONE
        try:
            play_sec = max(0.0, float(raw.get("playtime_seconds", 0.0)))
        except (TypeError, ValueError):
            play_sec = 0.0
        try:
            bonus = max(0, int(raw.get("bonus_minutes_today", 0)))
        except (TypeError, ValueError):
            bonus = 0
        try:
            games = max(0, int(raw.get("games_played_today", 0)))
        except (TypeError, ValueError):
            games = 0
        until_raw = raw.get("override_until_iso")
        until_iso = str(until_raw).strip() if isinstance(until_raw, str) and until_raw.strip() else None
        return cls(
            date=str(raw.get("date") or "").strip(),
            playtime_seconds=play_sec,
            bonus_minutes_today=bonus,
            games_played_today=games,
            override_mode=mode,
            override_until_iso=until_iso,
            override_message=sanitize_closed_message(raw.get("override_message")),
        )


@dataclass
class AvailabilitySnapshot:
    """Point-in-time evaluation result pushed to HA entities, /play, /tv, and Admin Panel."""

    open: bool
    state_detail: str  # open | closing_soon | grace_finishing | closed
    reason: str  # open | manual_disabled | outside_schedule | daily_limit_reached | override_open | override_closed
    lockdown_scope: str
    closing_policy: str
    next_open_at: datetime | None
    next_close_at: datetime | None
    grace_deadline_at: datetime | None
    override_mode: str
    override_until: datetime | None
    daily_minutes_used: int
    daily_limit_minutes: int
    bonus_minutes_today: int
    daily_minutes_remaining: int | None
    games_played_today: int
    today_windows: list[dict[str, str]]
    custom_closed_message: str
    server_now: datetime
    closing_soon_reason: str | None = None

    @property
    def next_schedule_change(self) -> tuple[datetime | None, str | None]:
        """Return (next_change_dt, 'open' | 'close' | None)."""
        if self.state_detail in (ACCESS_STATE_OPEN, ACCESS_STATE_CLOSING_SOON):
            return self.next_close_at, ("close" if self.next_close_at is not None else None)
        if self.state_detail == ACCESS_STATE_GRACE_FINISHING:
            return self.grace_deadline_at, ("close" if self.grace_deadline_at is not None else None)
        return self.next_open_at, ("open" if self.next_open_at is not None else None)

    def to_dict(self) -> dict[str, Any]:
        next_change_dt, next_action = self.next_schedule_change
        return {
            "open": bool(self.open),
            "state_detail": self.state_detail,
            "reason": self.reason,
            "lockdown_scope": self.lockdown_scope,
            "closing_policy": self.closing_policy,
            "next_open_at": self.next_open_at.isoformat() if self.next_open_at else None,
            "next_open_at_ms": int(self.next_open_at.timestamp() * 1000) if self.next_open_at else None,
            "next_close_at": self.next_close_at.isoformat() if self.next_close_at else None,
            "next_close_at_ms": int(self.next_close_at.timestamp() * 1000) if self.next_close_at else None,
            "next_change_at": next_change_dt.isoformat() if next_change_dt else None,
            "next_change_action": next_action,
            "grace_deadline_ms": (
                int(self.grace_deadline_at.timestamp() * 1000) if self.grace_deadline_at else None
            ),
            "override_mode": self.override_mode,
            "override_until": self.override_until.isoformat() if self.override_until else None,
            "override_until_ms": (
                int(self.override_until.timestamp() * 1000) if self.override_until else None
            ),
            "daily_minutes_used": int(self.daily_minutes_used),
            "daily_limit_minutes": int(self.daily_limit_minutes),
            "bonus_minutes_today": int(self.bonus_minutes_today),
            "daily_minutes_remaining": self.daily_minutes_remaining,
            "games_played_today": int(self.games_played_today),
            "today_windows": list(self.today_windows),
            "custom_closed_message": self.custom_closed_message,
            "closing_soon_reason": self.closing_soon_reason,
            "server_time_ms": int(self.server_now.timestamp() * 1000),
        }


def discover_ha_schedules(hass: Any) -> list[dict[str, Any]]:
    """Discover native Home Assistant `schedule.*` helper entities for Admin UI picker."""
    states = getattr(hass, "states", None)
    if states is None:
        return []
    raw_states: list[Any] = []
    async_all = getattr(states, "async_all", None)
    if callable(async_all):
        try:
            raw_states = list(async_all("schedule"))
        except TypeError:
            raw_states = [
                st for st in async_all() if str(getattr(st, "entity_id", "")).startswith("schedule.")
            ]
    found: list[dict[str, Any]] = []
    for st in raw_states:
        eid = str(getattr(st, "entity_id", "") or "").strip().lower()
        if not _HA_SCHEDULE_ENTITY_RE.fullmatch(eid):
            continue
        attrs = getattr(st, "attributes", {}) or {}
        next_ev = attrs.get("next_event")
        if isinstance(next_ev, datetime):
            next_ev = next_ev.isoformat()
        found.append(
            {
                "entity_id": eid,
                "name": str(attrs.get("friendly_name") or eid),
                "state": str(getattr(st, "state", "unknown") or "unknown"),
                "next_event": str(next_ev) if next_ev else None,
            }
        )
    found.sort(key=lambda item: item["name"].lower())
    return found


def _local_dt_for_date_minutes(day_date: date, minutes: int, tzinfo: Any) -> datetime:
    """Build a timezone-aware local datetime for (day_date, minutes 0..1440)."""
    if minutes >= 1440:
        next_d = day_date + timedelta(days=1)
        return datetime.combine(next_d, time(0, 0), tzinfo=tzinfo)
    hh, mm = divmod(minutes, 60)
    return datetime.combine(day_date, time(hh, mm), tzinfo=tzinfo)


class AccessScheduleManager:
    """Manages global access switch, weekly/HA schedule evaluation, daily playtime & overrides."""

    def __init__(
        self,
        hass: Any,
        *,
        now_fn: Callable[[], datetime] | None = None,
        mono_fn: Callable[[], float] | None = None,
    ) -> None:
        self.hass = hass
        self._now_fn = now_fn or _default_local_now
        self._mono_fn = mono_fn or _time.monotonic
        self.config = AccessScheduleConfig()
        self.runtime = AccessRuntimeState(date=self._now_fn().date().isoformat())
        self._store: Any | None = None
        self._last_saved_mono: float = 0.0
        self._runtime_dirty: bool = False
        self._grace_deadline: datetime | None = None
        self._last_closing_soon_key: str = ""
        self._init_store()

    def _init_store(self) -> None:
        try:
            from homeassistant.helpers.storage import Store

            if self.hass is not None and hasattr(self.hass, "config"):
                self._store = Store(self.hass, RUNTIME_STORAGE_VERSION, RUNTIME_STORAGE_KEY)
        except Exception:
            self._store = None

    def now(self) -> datetime:
        return self._now_fn()

    async def async_load_runtime(self) -> None:
        """Load persisted daily playtime & active overrides without blocking the event loop."""
        if self._store is None:
            self._rollover_if_new_day(self.now())
            return
        try:
            loaded = await self._store.async_load()
            if isinstance(loaded, dict):
                self.runtime = AccessRuntimeState.from_dict(loaded)
        except Exception:
            _LOGGER.exception("Failed loading QuizRooms access runtime state; starting fresh")
        self._rollover_if_new_day(self.now())

    async def async_save_runtime(self, *, force: bool = False) -> None:
        """Persist runtime playtime/override state via HA Store (debounced unless forced)."""
        if self._store is None:
            self._runtime_dirty = False
            return
        if not force and not self._runtime_dirty:
            return
        now_m = self._mono_fn()
        if not force and (now_m - self._last_saved_mono) < RUNTIME_SAVE_DEBOUNCE_SECONDS:
            return
        try:
            await self._store.async_save(self.runtime.to_dict())
            self._last_saved_mono = now_m
            self._runtime_dirty = False
        except Exception:
            _LOGGER.exception("Failed saving QuizRooms access runtime state")

    def _rollover_if_new_day(self, now_dt: datetime) -> bool:
        today_str = now_dt.date().isoformat()
        if self.runtime.date != today_str:
            self.runtime.date = today_str
            self.runtime.playtime_seconds = 0.0
            self.runtime.bonus_minutes_today = 0
            self.runtime.games_played_today = 0
            self._last_closing_soon_key = ""
            self._runtime_dirty = True
            return True
        return False

    def _prune_expired_override(self, now_dt: datetime) -> bool:
        if self.runtime.override_mode == OVERRIDE_NONE:
            return False
        until = _parse_iso_dt(self.runtime.override_until_iso, now_dt.tzinfo)
        if until is None or now_dt >= until:
            self.runtime.override_mode = OVERRIDE_NONE
            self.runtime.override_until_iso = None
            self.runtime.override_message = ""
            self._runtime_dirty = True
            return True
        return False

    def update_config(self, raw: dict[str, Any] | None, *, strict: bool = True) -> dict[str, Any]:
        """Validate and apply new configuration (merges partial dicts cleanly)."""
        self.config = AccessScheduleConfig.from_raw(raw, base=self.config, strict=strict)
        if not self.config.enabled or self.config.closing_policy == CLOSING_POLICY_IMMEDIATE:
            self._grace_deadline = None
        return self.config.to_dict()

    def set_day_schedule(
        self,
        day: str,
        *,
        enabled: bool | None = None,
        windows: Any = None,
    ) -> dict[str, Any]:
        """Update one weekday or a preset group (weekdays/weekend/all)."""
        clean_day = str(day or "").strip().lower()
        if clean_day == "weekdays":
            targets = ("mon", "tue", "wed", "thu", "fri")
        elif clean_day == "weekend":
            targets = ("sat", "sun")
        elif clean_day == "all":
            targets = WEEKDAY_KEYS
        elif clean_day in WEEKDAY_KEYS:
            targets = (clean_day,)
        else:
            raise AccessScheduleError(
                "invalid_day",
                f"Invalid day '{day}'. Expected mon..sun, weekdays, weekend, or all.",
            )

        if enabled is not None and not isinstance(enabled, bool):
            raise AccessScheduleError("invalid_config", "'enabled' must be a boolean.")

        parsed_windows = (
            validate_windows(windows, day_label=clean_day) if windows is not None else None
        )

        new_weekly = {
            d: DaySchedule(self.config.weekly[d].enabled, list(self.config.weekly[d].windows))
            for d in WEEKDAY_KEYS
        }
        for target in targets:
            cur_day = new_weekly[target]
            new_weekly[target] = DaySchedule(
                enabled=cur_day.enabled if enabled is None else enabled,
                windows=list(cur_day.windows) if parsed_windows is None else list(parsed_windows),
            )
        self.config.weekly = new_weekly
        return self.config.to_dict()

    def set_override(
        self,
        *,
        mode: str,
        duration_minutes: int | None = None,
        custom_message: str | None = None,
        add_bonus_budget: bool = False,
    ) -> dict[str, Any]:
        """Activate a temporary open/closed parent override or clear an existing one."""
        now_dt = self.now()
        self._rollover_if_new_day(now_dt)
        clean_mode = str(mode or "").strip().lower()
        if clean_mode in ("clear", "none"):
            self.runtime.override_mode = OVERRIDE_NONE
            self.runtime.override_until_iso = None
            self.runtime.override_message = ""
            self._runtime_dirty = True
            return self.runtime.to_dict()

        if clean_mode in ("open_for", OVERRIDE_OPEN_UNTIL):
            target_mode = OVERRIDE_OPEN_UNTIL
        elif clean_mode in ("close_for", OVERRIDE_CLOSED_UNTIL):
            target_mode = OVERRIDE_CLOSED_UNTIL
        else:
            raise AccessScheduleError(
                "invalid_override_mode",
                "Override mode must be 'open_for', 'close_for', or 'clear'.",
            )

        dur = _require_int(
            duration_minutes if duration_minutes is not None else self.config.bonus_step_minutes,
            "duration_minutes",
            min_val=MIN_OVERRIDE_DURATION_MINUTES,
            max_val=MAX_OVERRIDE_DURATION_MINUTES,
        )

        # If extending an existing open_until override, stack cleanly from max(now, current_until)
        base_dt = now_dt
        if target_mode == OVERRIDE_OPEN_UNTIL and self.runtime.override_mode == OVERRIDE_OPEN_UNTIL:
            cur_until = _parse_iso_dt(self.runtime.override_until_iso, now_dt.tzinfo)
            if cur_until is not None and cur_until > now_dt:
                base_dt = cur_until
                max_cap = now_dt + timedelta(minutes=MAX_OVERRIDE_DURATION_MINUTES)
                new_until = min(max_cap, base_dt + timedelta(minutes=dur))
            else:
                new_until = now_dt + timedelta(minutes=dur)
        else:
            new_until = now_dt + timedelta(minutes=dur)

        self.runtime.override_mode = target_mode
        self.runtime.override_until_iso = new_until.isoformat()
        self.runtime.override_message = (
            sanitize_closed_message(custom_message) if custom_message is not None else ""
        )
        if target_mode == OVERRIDE_OPEN_UNTIL:
            self._grace_deadline = None
            if add_bonus_budget:
                self.runtime.bonus_minutes_today = min(
                    MAX_DAILY_LIMIT_MINUTES, self.runtime.bonus_minutes_today + dur
                )
        elif target_mode == OVERRIDE_CLOSED_UNTIL:
            self._grace_deadline = None

        self._runtime_dirty = True
        return self.runtime.to_dict()

    def grant_bonus_time(self, minutes: int | None = None) -> dict[str, Any]:
        """Grant a parent bonus pass: temporarily opens QuizRooms AND adds daily budget minutes."""
        step = minutes if minutes is not None else self.config.bonus_step_minutes
        return self.set_override(
            mode="open_for",
            duration_minutes=step,
            add_bonus_budget=True,
        )

    def reset_daily_playtime(self) -> dict[str, Any]:
        """Reset today's accrued playtime, bonus minutes, and game counter back to zero."""
        now_dt = self.now()
        self.runtime.date = now_dt.date().isoformat()
        self.runtime.playtime_seconds = 0.0
        self.runtime.bonus_minutes_today = 0
        self.runtime.games_played_today = 0
        self._grace_deadline = None
        self._last_closing_soon_key = ""
        self._runtime_dirty = True
        return self.runtime.to_dict()

    def record_playtime_seconds(self, elapsed_seconds: float) -> None:
        """Accrue active gameplay seconds for today's playtime budget."""
        if elapsed_seconds <= 0:
            return
        now_dt = self.now()
        self._rollover_if_new_day(now_dt)
        self.runtime.playtime_seconds += float(elapsed_seconds)
        self._runtime_dirty = True

    def record_game_started(self) -> None:
        now_dt = self.now()
        self._rollover_if_new_day(now_dt)
        self.runtime.games_played_today += 1
        self._runtime_dirty = True

    def clear_grace_deadline(self) -> None:
        self._grace_deadline = None

    def _compute_weekly_state(
        self, now_dt: datetime, *, search_from_tomorrow: bool = False
    ) -> tuple[bool, datetime | None, datetime | None, list[dict[str, str]]]:
        """Return (is_open_now, current_window_end, next_open_dt, today_windows)."""
        tz = now_dt.tzinfo
        today_date = now_dt.date()
        today_key = WEEKDAY_KEYS[today_date.weekday()]
        today_day = self.config.weekly[today_key]
        today_windows = [w.to_dict() for w in today_day.windows] if today_day.enabled else []

        is_open_now = False
        current_end: datetime | None = None
        if not search_from_tomorrow and today_day.enabled:
            for win in today_day.windows:
                start_dt = _local_dt_for_date_minutes(today_date, win.start_minutes, tz)
                end_dt = _local_dt_for_date_minutes(today_date, win.end_minutes, tz)
                if start_dt <= now_dt < end_dt:
                    is_open_now = True
                    current_end = end_dt
                    break

        # Find next opening datetime strictly after now_dt (or starting tomorrow if daily limit hit)
        next_open: datetime | None = None
        start_offset = 1 if search_from_tomorrow else 0
        for offset in range(start_offset, 8):
            cand_date = today_date + timedelta(days=offset)
            day_cfg = self.config.weekly[WEEKDAY_KEYS[cand_date.weekday()]]
            if not day_cfg.enabled or not day_cfg.windows:
                continue
            for win in day_cfg.windows:
                start_dt = _local_dt_for_date_minutes(cand_date, win.start_minutes, tz)
                if start_dt > now_dt:
                    next_open = start_dt
                    break
            if next_open is not None:
                break

        return is_open_now, current_end, next_open, today_windows

    def _compute_ha_schedule_state(
        self, now_dt: datetime
    ) -> tuple[bool, datetime | None, datetime | None]:
        """Inspect linked Home Assistant `schedule.*` entity state & next_event attribute."""
        eid = self.config.ha_schedule_entity
        states = getattr(self.hass, "states", None)
        st = states.get(eid) if (eid and states is not None and hasattr(states, "get")) else None
        if st is None:
            # Fail-safe open if linked HA schedule entity is missing/unconfigured rather than bricking
            return True, None, None
        raw_state = str(getattr(st, "state", "") or "").strip().lower()
        is_open = raw_state == "on"
        attrs = getattr(st, "attributes", {}) or {}
        next_ev = attrs.get("next_event")
        next_dt: datetime | None = None
        if isinstance(next_ev, datetime):
            next_dt = next_ev.astimezone(now_dt.tzinfo) if next_ev.tzinfo else next_ev.replace(tzinfo=now_dt.tzinfo)
        elif isinstance(next_ev, str):
            next_dt = _parse_iso_dt(next_ev, now_dt.tzinfo)
        if next_dt is not None and next_dt <= now_dt:
            next_dt = None
        if is_open:
            return True, next_dt, None
        return False, None, next_dt

    def evaluate(
        self,
        *,
        now_dt: datetime | None = None,
        has_in_progress_games: bool = False,
    ) -> AvailabilitySnapshot:
        """Evaluate effective availability right now using deterministic precedence rules."""
        now = now_dt or self.now()
        self._rollover_if_new_day(now)
        self._prune_expired_override(now)

        cfg = self.config
        rt = self.runtime
        tz = now.tzinfo

        used_minutes = int(rt.playtime_seconds // 60)
        limit_min = int(cfg.daily_limit_minutes)
        bonus_min = int(rt.bonus_minutes_today)
        effective_budget_sec = (limit_min + bonus_min) * 60 if limit_min > 0 else 0
        remaining_sec = max(0.0, effective_budget_sec - rt.playtime_seconds) if limit_min > 0 else None
        remaining_min = int((remaining_sec + 59) // 60) if remaining_sec is not None else None
        daily_limit_hit = bool(limit_min > 0 and rt.playtime_seconds >= effective_budget_sec)

        today_key = WEEKDAY_KEYS[now.date().weekday()]
        today_cfg = cfg.weekly[today_key]
        today_windows = [w.to_dict() for w in today_cfg.windows] if (cfg.schedule_enabled and cfg.schedule_source == SCHEDULE_SOURCE_WEEKLY and today_cfg.enabled) else []

        override_until = (
            _parse_iso_dt(rt.override_until_iso, tz)
            if rt.override_mode != OVERRIDE_NONE
            else None
        )
        effective_message = rt.override_message or cfg.custom_closed_message

        # Helper to build snapshot cleanly
        def _snap(
            *,
            is_open: bool,
            detail: str,
            reason: str,
            next_open: datetime | None = None,
            next_close: datetime | None = None,
            grace_at: datetime | None = None,
            closing_soon_reason: str | None = None,
        ) -> AvailabilitySnapshot:
            return AvailabilitySnapshot(
                open=is_open,
                state_detail=detail,
                reason=reason,
                lockdown_scope=cfg.lockdown_scope,
                closing_policy=cfg.closing_policy,
                next_open_at=next_open,
                next_close_at=next_close,
                grace_deadline_at=grace_at,
                override_mode=rt.override_mode,
                override_until=override_until,
                daily_minutes_used=used_minutes,
                daily_limit_minutes=limit_min,
                bonus_minutes_today=bonus_min,
                daily_minutes_remaining=remaining_min,
                games_played_today=rt.games_played_today,
                today_windows=today_windows,
                custom_closed_message=effective_message,
                server_now=now,
                closing_soon_reason=closing_soon_reason,
            )

        # 1. Global Master Kill Switch (highest priority, immediate lockdown)
        if not cfg.enabled:
            self._grace_deadline = None
            return _snap(is_open=False, detail=ACCESS_STATE_CLOSED, reason="manual_disabled")

        # 2. Active Temporary Parent Override
        if rt.override_mode == OVERRIDE_CLOSED_UNTIL and override_until is not None:
            self._grace_deadline = None
            return _snap(
                is_open=False,
                detail=ACCESS_STATE_CLOSED,
                reason="override_closed",
                next_open=override_until,
            )

        if rt.override_mode == OVERRIDE_OPEN_UNTIL and override_until is not None:
            self._grace_deadline = None
            warn_sec = cfg.closing_warning_minutes * 60
            secs_left = (override_until - now).total_seconds()
            if warn_sec > 0 and 0 < secs_left <= warn_sec:
                return _snap(
                    is_open=True,
                    detail=ACCESS_STATE_CLOSING_SOON,
                    reason="override_open",
                    next_close=override_until,
                    closing_soon_reason="override",
                )
            return _snap(
                is_open=True,
                detail=ACCESS_STATE_OPEN,
                reason="override_open",
                next_close=override_until,
            )

        # 3. Determine schedule open/close state
        sched_open = True
        sched_close_dt: datetime | None = None
        sched_next_open_dt: datetime | None = None
        if cfg.schedule_enabled:
            if cfg.schedule_source == SCHEDULE_SOURCE_HA and cfg.ha_schedule_entity:
                sched_open, sched_close_dt, sched_next_open_dt = self._compute_ha_schedule_state(now)
            else:
                sched_open, sched_close_dt, sched_next_open_dt, today_windows = (
                    self._compute_weekly_state(now, search_from_tomorrow=False)
                )

        # 4. Daily Playtime Budget Check (or Outside Schedule)
        close_reason: str | None = None
        next_open_dt: datetime | None = None
        if daily_limit_hit:
            close_reason = "daily_limit_reached"
            if cfg.schedule_enabled and cfg.schedule_source == SCHEDULE_SOURCE_WEEKLY:
                _, _, next_open_dt, _ = self._compute_weekly_state(now, search_from_tomorrow=True)
            else:
                # Reopens at local midnight tomorrow
                next_open_dt = _local_dt_for_date_minutes(now.date(), 1440, tz)
        elif not sched_open:
            close_reason = "outside_schedule"
            next_open_dt = sched_next_open_dt

        if close_reason is not None:
            if (
                cfg.closing_policy == CLOSING_POLICY_FINISH_GAME
                and has_in_progress_games
            ):
                if self._grace_deadline is None:
                    self._grace_deadline = now + timedelta(minutes=cfg.grace_max_minutes)
                if now < self._grace_deadline:
                    return _snap(
                        is_open=False,
                        detail=ACCESS_STATE_GRACE_FINISHING,
                        reason=close_reason,
                        next_open=next_open_dt,
                        grace_at=self._grace_deadline,
                    )
            self._grace_deadline = None
            return _snap(
                is_open=False,
                detail=ACCESS_STATE_CLOSED,
                reason=close_reason,
                next_open=next_open_dt,
            )

        # 5. Currently OPEN — clear any stale grace deadline and check closing-soon warning
        self._grace_deadline = None
        effective_close_dt = sched_close_dt
        soon_reason: str | None = "schedule" if sched_close_dt is not None else None

        if remaining_sec is not None and has_in_progress_games:
            budget_close_dt = now + timedelta(seconds=remaining_sec)
            if effective_close_dt is None or budget_close_dt < effective_close_dt:
                effective_close_dt = budget_close_dt
                soon_reason = "daily_limit"

        warn_sec = cfg.closing_warning_minutes * 60
        if (
            warn_sec > 0
            and effective_close_dt is not None
            and 0 < (effective_close_dt - now).total_seconds() <= warn_sec
        ):
            return _snap(
                is_open=True,
                detail=ACCESS_STATE_CLOSING_SOON,
                reason="open",
                next_close=effective_close_dt,
                closing_soon_reason=soon_reason,
            )

        return _snap(
            is_open=True,
            detail=ACCESS_STATE_OPEN,
            reason="open",
            next_close=effective_close_dt,
        )

    def should_fire_closing_soon(self, snap: AvailabilitySnapshot) -> bool:
        """Return True once per closing cycle when entering the closing_soon window."""
        if snap.state_detail != ACCESS_STATE_CLOSING_SOON or snap.next_close_at is None:
            if snap.state_detail == ACCESS_STATE_OPEN:
                self._last_closing_soon_key = ""
            return False
        key = f"{snap.closing_soon_reason}:{int(snap.next_close_at.timestamp() // 60)}"
        if key == self._last_closing_soon_key:
            return False
        self._last_closing_soon_key = key
        return True

    def next_boundary_delay_seconds(
        self,
        snap: AvailabilitySnapshot,
        *,
        max_sleep: float = 3600.0,
    ) -> float:
        """Compute exact seconds until the next schedule, warning, grace, override, or midnight boundary."""
        now = snap.server_now
        candidates: list[datetime] = []

        # Local midnight rollover
        midnight_dt = _local_dt_for_date_minutes(now.date(), 1440, now.tzinfo)
        if midnight_dt > now:
            candidates.append(midnight_dt)

        for dt in (snap.next_open_at, snap.next_close_at, snap.grace_deadline_at, snap.override_until):
            if dt is not None and dt > now:
                candidates.append(dt)

        # Warning boundary before next_close_at
        if (
            snap.state_detail == ACCESS_STATE_OPEN
            and snap.next_close_at is not None
            and self.config.closing_warning_minutes > 0
        ):
            warn_dt = snap.next_close_at - timedelta(minutes=self.config.closing_warning_minutes)
            if warn_dt > now:
                candidates.append(warn_dt)

        if not candidates:
            return max_sleep

        earliest = min(candidates)
        delay = (earliest - now).total_seconds()
        # Add small 0.25s cushion so boundary evaluation lands strictly past the threshold
        return max(1.0, min(max_sleep, delay + 0.25))

    def check_action_allowed(
        self,
        action: str,
        *,
        snap: AvailabilitySnapshot,
        kids_mode: bool = False,
        pack_audiences: tuple[str, ...] | list[str] = (),
        room_is_kids: bool = False,
        room_in_progress: bool = False,
        is_reconnect: bool = False,
    ) -> None:
        """Enforce availability rules server-side; raises AccessDeniedError (HTTP 423) if blocked."""
        if snap.state_detail in (ACCESS_STATE_OPEN, ACCESS_STATE_CLOSING_SOON):
            return

        # Scope check: in kids_only mode, general trivia actions remain open
        if snap.lockdown_scope == LOCKDOWN_SCOPE_KIDS_ONLY:
            targets_kids = bool(
                kids_mode
                or room_is_kids
                or (pack_audiences and any(a == AUDIENCE_KIDS for a in pack_audiences))
            )
            if not targets_kids:
                return

        if snap.state_detail == ACCESS_STATE_GRACE_FINISHING:
            # Allow ongoing gameplay & reconnects in already-running rooms; block new rooms/starts/rematches
            if action in ("submit_answer", "submit_bonus_wager", "next_step", "override_answer", "pause_room"):
                if room_in_progress:
                    return
            if action == "join_room" and room_in_progress and is_reconnect:
                return
            if action == "tv_set_mode":
                return
            raise AccessDeniedError(
                "quizrooms_closing",
                "QuizRooms is closing shortly — finishing current games, no new games can start.",
                status_code=423,
                availability=snap.to_dict(),
            )

        # Fully closed
        msg = snap.custom_closed_message or "QuizRooms is closed for now."
        raise AccessDeniedError(
            "quizrooms_closed",
            msg,
            status_code=423,
            availability=snap.to_dict(),
        )
