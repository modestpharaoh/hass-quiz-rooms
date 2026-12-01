"""Constants for the QuizRooms Home Assistant integration."""

from __future__ import annotations

DOMAIN = "quizrooms"
VERSION = "2.0.0"

# Config & Options keys
CONF_ALLOW_EXTERNAL_ACCESS = "allow_external_access"
CONF_ALLOWED_SUBNETS = "allowed_subnets"
CONF_CUSTOM_LAN_BASE_URL = "custom_lan_base_url"
CONF_STAGE_EFFECTS = "stage_effects"
CONF_ACCESS_SCHEDULE = "access_schedule"
CONF_MAX_ROOMS = "max_rooms"

DEFAULT_ALLOW_EXTERNAL_ACCESS = False
DEFAULT_ALLOWED_SUBNETS = ""
DEFAULT_CUSTOM_LAN_BASE_URL = ""

# Home Assistant Event Bus & Smart-Home Stage Effects (strictly LAN-only)
EVENT_PHASE_CHANGED = "quizrooms_phase_changed"
EVENT_FINALE = "quizrooms_finale"
EVENT_AVAILABILITY_CHANGED = "quizrooms_availability_changed"
EVENT_CLOSING_SOON = "quizrooms_closing_soon"
COUNTDOWN_WARNING_SECONDS = 5

# Global Access Control, Weekly Schedule & Kids Screen-Time Governance
SCHEDULE_SOURCE_WEEKLY = "weekly"
SCHEDULE_SOURCE_HA = "ha_schedule"
ALLOWED_SCHEDULE_SOURCES = (SCHEDULE_SOURCE_WEEKLY, SCHEDULE_SOURCE_HA)

CLOSING_POLICY_FINISH_GAME = "finish_current_game"
CLOSING_POLICY_IMMEDIATE = "close_immediately"
ALLOWED_CLOSING_POLICIES = (CLOSING_POLICY_FINISH_GAME, CLOSING_POLICY_IMMEDIATE)

LOCKDOWN_SCOPE_ALL = "all"
LOCKDOWN_SCOPE_KIDS_ONLY = "kids_only"
ALLOWED_LOCKDOWN_SCOPES = (LOCKDOWN_SCOPE_ALL, LOCKDOWN_SCOPE_KIDS_ONLY)

WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_FULL_NAMES: dict[str, str] = {
    "mon": "monday",
    "tue": "tuesday",
    "wed": "wednesday",
    "thu": "thursday",
    "fri": "friday",
    "sat": "saturday",
    "sun": "sunday",
}

OVERRIDE_NONE = "none"
OVERRIDE_OPEN_UNTIL = "open_until"
OVERRIDE_CLOSED_UNTIL = "closed_until"
ALLOWED_OVERRIDE_MODES = (OVERRIDE_NONE, OVERRIDE_OPEN_UNTIL, OVERRIDE_CLOSED_UNTIL)

ACCESS_STATE_OPEN = "open"
ACCESS_STATE_CLOSING_SOON = "closing_soon"
ACCESS_STATE_GRACE_FINISHING = "grace_finishing"
ACCESS_STATE_CLOSED = "closed"

MAX_WINDOWS_PER_DAY = 3
MAX_DAILY_LIMIT_MINUTES = 720
MAX_CLOSING_WARNING_MINUTES = 30
DEFAULT_CLOSING_WARNING_MINUTES = 5
MIN_GRACE_MAX_MINUTES = 1
MAX_GRACE_MAX_MINUTES = 60
DEFAULT_GRACE_MAX_MINUTES = 15
MIN_BONUS_STEP_MINUTES = 5
MAX_BONUS_STEP_MINUTES = 120
DEFAULT_BONUS_STEP_MINUTES = 15
MAX_CUSTOM_CLOSED_MESSAGE_LEN = 160
MIN_OVERRIDE_DURATION_MINUTES = 5
MAX_OVERRIDE_DURATION_MINUTES = 720
FINALE_GRACE_CELEBRATION_SECONDS = 15.0

LIGHT_PRESET_OFF = "off"
LIGHT_PRESET_STUDIO = "studio_showdown"
LIGHT_PRESET_SUBTLE = "subtle_cue"
LIGHT_PRESET_DRAMATIC = "dramatic_pulse"
ALLOWED_LIGHT_PRESETS = (
    LIGHT_PRESET_OFF,
    LIGHT_PRESET_STUDIO,
    LIGHT_PRESET_SUBTLE,
    LIGHT_PRESET_DRAMATIC,
)

REVEAL_RULE_ANY = "any_correct"
REVEAL_RULE_MAJORITY = "majority_correct"
REVEAL_RULE_ALL = "all_correct"
ALLOWED_REVEAL_RULES = (
    REVEAL_RULE_ANY,
    REVEAL_RULE_MAJORITY,
    REVEAL_RULE_ALL,
)

SPEAKER_PRESET_OFF = "off"
SPEAKER_PRESET_WINNER_FINALE = "winner_and_finale"
SPEAKER_PRESET_FINALE_ONLY = "finale_only"
SPEAKER_PRESET_FULL_HOST = "full_show_host"
ALLOWED_SPEAKER_PRESETS = (
    SPEAKER_PRESET_OFF,
    SPEAKER_PRESET_WINNER_FINALE,
    SPEAKER_PRESET_FINALE_ONLY,
    SPEAKER_PRESET_FULL_HOST,
)

SPEAKER_LANG_AUTO = "auto"
SPEAKER_LANG_EN = "en"
SPEAKER_LANG_AR = "ar"
SPEAKER_LANG_DE = "de"
SPEAKER_LANG_FR = "fr"
SPEAKER_LANG_ES = "es"
SPEAKER_LANG_PT = "pt"
ALLOWED_SPEAKER_LANGUAGES = (
    SPEAKER_LANG_AUTO,
    SPEAKER_LANG_EN,
    SPEAKER_LANG_AR,
    SPEAKER_LANG_DE,
    SPEAKER_LANG_FR,
    SPEAKER_LANG_ES,
    SPEAKER_LANG_PT,
)
DEFAULT_SPEAKER_VOLUME = 0.6

# Room limits, network bounds & DoS guards
DEFAULT_MAX_ROOMS = 5
MIN_MAX_ROOMS = 1
MAX_MAX_ROOMS = 50
MAX_PLAYERS_PER_ROOM = 50
MAX_WS_CLIENTS = 250
MAX_WS_CLIENTS_PER_IP = 40
WS_SEND_TIMEOUT_SECONDS = 4.0
MAX_WS_MESSAGE_BYTES = 64 * 1024  # 64 KB max WebSocket frame size
MAX_JSON_BODY_BYTES = 64 * 1024   # 64 KB max JSON POST body
MAX_MULTIPART_PARTS = 8
MAX_ANSWER_LENGTH = 200
MAX_SESSION_TOKEN_LENGTH = 128

# Pack schema complexity bounds (prevents algorithmic DoS on event loop)
MAX_QUESTIONS_PER_PACK = 5000
MAX_CHOICES_PER_QUESTION = 12
MAX_ALIASES_PER_QUESTION = 50
MAX_PROMPT_LENGTH = 1000
MAX_EXPLANATION_LENGTH = 2000

ALLOWED_ROUND_COUNTS = (5, 10, 15, 20, 25)
DEFAULT_ROUND_COUNT = 10
MIN_ROUND_COUNT = 5
MAX_ROUND_COUNT = 25
ROUND_COUNT_STEP = 5

ALLOWED_TIMERS = (0, 20, 30, 45, 60)
DEFAULT_TIMER_SECONDS = 30
KIDS_AUTO_ADVANCE_DELAY_SECONDS = 3.2

# Pack audiences & visual choice styles (Early Learning / Kids Mode support)
AUDIENCE_GENERAL = "general"
AUDIENCE_KIDS = "kids"
ALLOWED_PACK_AUDIENCES = (AUDIENCE_GENERAL, AUDIENCE_KIDS)

CHOICE_STYLE_DEFAULT = "default"
CHOICE_STYLE_LARGE_GLYPH = "large_glyph"
CHOICE_STYLE_COLOR_SWATCH = "color_swatch"
CHOICE_STYLE_IMAGE_GRID = "image_grid"
ALLOWED_CHOICE_STYLES = (
    CHOICE_STYLE_DEFAULT,
    CHOICE_STYLE_LARGE_GLYPH,
    CHOICE_STYLE_COLOR_SWATCH,
    CHOICE_STYLE_IMAGE_GRID,
)

# Difficulty levels
DIFFICULTY_EASY = "easy"
DIFFICULTY_MEDIUM = "medium"
DIFFICULTY_HARD = "hard"
DIFFICULTY_RANDOM = "random"
ALLOWED_QUESTION_DIFFICULTIES = (DIFFICULTY_EASY, DIFFICULTY_MEDIUM, DIFFICULTY_HARD)
ALLOWED_ROOM_DIFFICULTIES = (
    DIFFICULTY_RANDOM,
    DIFFICULTY_EASY,
    DIFFICULTY_MEDIUM,
    DIFFICULTY_HARD,
)
DEFAULT_DIFFICULTY = DIFFICULTY_RANDOM

# Answer & Wager modes
ANSWER_MODE_MULTIPLE_CHOICE = "multiple_choice"
ANSWER_MODE_FREE_TEXT = "free_text"
ALLOWED_ANSWER_MODES = (ANSWER_MODE_MULTIPLE_CHOICE, ANSWER_MODE_FREE_TEXT)

WAGER_MODE_FREE = "free_1_to_10"
WAGER_MODE_POOL = "pool"
WAGER_MODE_NONE = "none"
ALLOWED_WAGER_MODES = (WAGER_MODE_FREE, WAGER_MODE_POOL, WAGER_MODE_NONE)
MIN_WAGER = 1
MAX_WAGER = 25
BONUS_WAGER_OPTIONS = (5, 10, 15, 20, 25, 30)
DEFAULT_BONUS_ROUND = False

# Visibility
VISIBILITY_PUBLIC = "public"
VISIBILITY_PRIVATE = "private"
ALLOWED_VISIBILITIES = (VISIBILITY_PUBLIC, VISIBILITY_PRIVATE)

# Room lifecycle statuses & phases
ROOM_STATUS_LOBBY = "lobby"
ROOM_STATUS_IN_PROGRESS = "in_progress"
ROOM_STATUS_FINISHED = "finished"

PHASE_LOBBY = "lobby"
PHASE_QUESTION = "question"
PHASE_BONUS_WAGER = "bonus_wager"
PHASE_REVEAL = "reveal"
PHASE_FINALE = "finale"

# TTL / auto-expiry timeouts (seconds)
LOBBY_IDLE_TIMEOUT_SECONDS = 15 * 60       # 15 minutes
ACTIVE_ROOM_IDLE_TIMEOUT_SECONDS = 2 * 3600  # 2 hours
CLEANUP_INTERVAL_SECONDS = 60

# TV modes & themes
TV_MODE_OVERVIEW = "overview"
TV_MODE_FOLLOW = "follow"
ALLOWED_TV_MODES = (TV_MODE_OVERVIEW, TV_MODE_FOLLOW)

THEME_AUTO = "auto"
THEME_LIGHT = "light"
THEME_DARK = "dark"
ALLOWED_THEMES = (THEME_AUTO, THEME_LIGHT, THEME_DARK)

# Services (Home Assistant Actions)
SERVICE_CONFIGURE_ACCESS = "configure_access"
SERVICE_SET_DAY_SCHEDULE = "set_day_schedule"
SERVICE_SET_ACCESS_OVERRIDE = "set_access_override"
SERVICE_CONFIGURE_STAGE = "configure_stage"
SERVICE_TRIGGER_STAGE_CUE = "trigger_stage_cue"
SERVICE_CONTROL_ROOM = "control_room"
SERVICE_SET_TV_DISPLAY = "set_tv_display"
SERVICE_CONFIGURE_SERVER = "configure_server"
SERVICE_CREATE_ROOM = "create_room"
SERVICE_OPEN_TV_DASHBOARD = "open_tv_dashboard"
SERVICE_GET_ACTIVE_ROOMS = "get_active_rooms"
SERVICE_GET_PACKS = "get_packs"

ALLOWED_ROOM_CONTROL_ACTIONS = (
    "start",
    "pause",
    "resume",
    "toggle_pause",
    "next_step",
    "play_again",
    "close",
    "close_all",
)
ALLOWED_STAGE_CUES = (
    "amber_countdown",
    "reveal_green",
    "reveal_red",
    "test_speaker",
    "restore_lights",
)

# Pack importer limits & media allowlist
MAX_UPLOAD_BYTES = 25 * 1024 * 1024        # 25 MB
MAX_UNCOMPRESSED_ZIP_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_ZIP_FILES = 500
ALLOWED_MEDIA_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"})

MEDIA_CONTENT_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}

# HTTP URL prefixes
URL_PREFIX = "/quizrooms"
URL_PLAY = "/quizrooms/play"
URL_TV = "/quizrooms/tv"
URL_WS = "/quizrooms/ws"
URL_MEDIA = "/quizrooms/media"
URL_AVATAR = "/quizrooms/avatar"
URL_ASSETS = "/quizrooms/assets"
URL_ADMIN_PANEL_JS = "/quizrooms/admin-panel.js"
URL_SIDEBAR_ICON_JS = "/quizrooms/sidebar-icon.js"
URL_API_PUBLIC = "/quizrooms/api/public"
URL_API_ADMIN = "/quizrooms/api/admin"

# Custom packs storage directory relative to HA config dir
CUSTOM_PACKS_REL_DIR = "quizrooms/packs"

# Safe room code alphabet (avoids ambiguous 0/O, 1/I/L)
ROOM_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 4

# Entity platforms (strictly read-only observability; all mutating controls use admin-only services)
PLATFORMS = ("binary_sensor", "sensor")
RETIRED_ENTITY_DOMAINS = ("switch", "button", "number", "select")
