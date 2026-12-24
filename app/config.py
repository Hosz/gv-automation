"""Application paths, domain constants, and Excel column metadata."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "GV Support Desk"
APP_ID = "gv-support-desk"
APP_PUBLISHER = "Games Valley"
APP_SUBTITLE = "NOC & L1 Support"
APP_VERSION = "0.4.0"

GITHUB_REPO = "Hosz/gv-automation"
GITHUB_RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"
GITHUB_RAW_BASE_URL = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main"
WINDOWS_UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\GVSupportDesk"

IS_FROZEN = bool(getattr(sys, "frozen", False))


def _resolve_resource_dir() -> Path:
    if IS_FROZEN and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def _resolve_default_data_dir() -> Path:
    if not IS_FROZEN:
        return Path(__file__).resolve().parent.parent / "data"
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local_app) / "GVSupportDesk"
    xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(xdg_data) / "gv-support-desk"


# Resource directory (read-only bundled assets: SVGs, icons)
BASE_DIR = _resolve_resource_dir()
ASSETS_DIR = BASE_DIR / "app" / "ui" / "assets"

# Persistent writable user data directory (overrideable via GV_SUPPORT_DATA_DIR).
# In dev checkouts: ./data & ./sheet_sync; in frozen releases: OS user data folder.
_ENV_DATA_DIR = os.environ.get("GV_SUPPORT_DATA_DIR")
DATA_DIR = Path(_ENV_DATA_DIR) if _ENV_DATA_DIR else _resolve_default_data_dir()
DB_PATH = DATA_DIR / "gv_support.db"
MSAL_CACHE_PATH = DATA_DIR / "msal_token_cache.bin"
DEFAULT_WATCH_DIR = (
    DATA_DIR / "sheet_sync"
    if (IS_FROZEN or _ENV_DATA_DIR)
    else Path(__file__).resolve().parent.parent / "sheet_sync"
)
EXCEL_POLL_INTERVALS = [15, 30, 60, 120, 300]
# Keep Microsoft Graph Excel Online implementation intact, hidden in UI until Entra ID consent is needed
EXCEL_ONLINE_UI_ENABLED = False

# Excel Backlog Cases constants (matching Backlog Cases - 0.csv)
SHIFTS = ["19:00-03:00", "Other"]
CASE_TYPES = ["Live", "Practice"]
CASE_STATES = ["Closed", "In Progress", "Pending", "Open"]
OPEN_CASE_STATES = {"Open", "In Progress", "Pending"}

ACTIONS_TAKEN_OPTIONS = [
    "Solved by me",
    "Information only",
    "Escalated",
    "Waiting on provider",
    "Waiting on operator",
    "Solved by someone else",
]

ESCALATED_TO_OPTIONS = [
    "",
    "Provider",
    "Internal Team (Alex / Genimir / Pedro)",
]


def normalize_escalated_to(raw: str) -> str:
    """Strictly normalize Escalated To to one of Excel's 2 valid dropdown options or blank."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    if cleaned in ESCALATED_TO_OPTIONS:
        return cleaned
    low = cleaned.lower()
    if low in {"none", "n/a", "na", "-", "null", "no", "not escalated", "no escalation"}:
        return ""
    if any(
        tok in low
        for tok in (
            "internal",
            "alex",
            "genimir",
            "pedro",
            "dev",
            "compliance",
            "svetlana",
            "platform",
            "backoffice",
            "support team",
        )
    ):
        return "Internal Team (Alex / Genimir / Pedro)"
    return "Provider"

RECORDED_OPTIONS = ["Yes", "No"]
YES_NO_NA_OPTIONS = ["", "Yes", "No", "N/A"]
YES_NO_OPTIONS = ["", "Yes", "No"]
WHERE_ISSUE_SITS_OPTIONS = ["", "Operator", "Provider", "Games Valley", "Unclear"]

# Open-Case Follow-up (Columns AS-AZ)
PRIORITIES = ["Low", "Normal", "Urgent"]
WHY_UNRESOLVED_OPTIONS = [
    "Waiting on provider",
    "Waiting on internal team",
    "Waiting on operator",
]
OWNER_OPTIONS = [
    "Next shift",
    "Murilo Santos",
    "Bernardo Peixoto",
    "Murilo Marques",
    "Pedro",
    "Alex",
    "Genimir",
]
NEXT_ACTION_PRESETS = [
    "Follow up with the provider after 24 hours without a reply",
    "Reach out to someone on the internal team again after 24 hours without a response",
    "Wait for the operator answer",
    "Give feedback to the client when we get a response from the provider",
    "Follow up with Evolution within the next day to confirm availability",
]

# Column O (Current Ticket Situation) stages
SITUATION_STAGES = [
    ("Resolved", "Resolved"),
    ("Provider", "Provider"),
    ("Internal", "Internal"),
    ("Waiting Op", "Waiting Operator"),
    ("Pending", "Pending"),
]

# Scenario categories
SCENARIO_CATEGORIES = [
    "All",
    "Starred",
    "Round",
    "Launch",
    "Fraud",
    "Escalation",
    "General",
]

# Ticket ID quick prefixes
TICKET_PREFIXES = [
    "Teams - ",
    "Teams - Nova Code",
    "Teams - HOCO",
    "Teams - Slotgrator",
    "Teams - XLarge",
    "P-",
    "C-",
    "D-",
    "H-",
    "L-",
    "O-",
    "R-",
    "T-",
    "U-",
]

# Default operators & providers seeded from Backlog Cases - 0.csv
DEFAULT_OPERATORS = [
    "b2bworld",
    "NovagamesSoft",
    "Slotgrator",
    "TechBridge",
    "Xlsoft",
    "HOCO",
    "XLarge",
    "Up Gaming",
    "NuxGames",
    "Nova Code",
    "IGPIXEL",
    "GPK",
    "Groove",
    "Groove Argentina",
    "Easyrocket",
    "Kanggiten",
    "TechBridge Nuxgame",
    "TechBridge Nacional Bet (616282)",
    "TechBridge Evetabi",
    "TechBridge Ebet",
    "N/A",
]

DEFAULT_PROVIDERS = [
    "Evolution",
    "Ezugi",
    "Pragmatic",
    "Pragmatic RNG",
    "Playtech Live",
    "PlayTech",
    "Groove (1021)",
    "NetEnt",
    "Red Tiger",
    "NoLimit City (NLC)",
    "Big Time Gaming (BTG)",
    "Spinbyte",
    "Multiple",
    "N/A",
]

# Exact Excel header names for CSV/backup export and tooltips
MANDATORY_COLUMNS = [
    "Shift Date",
    "Case Date",
    "Shift",
    "Team member",
    "Ticket ID",
    "Type",
    "Case State",
    "Operator / Customer",
    "Issue summary (what was reported)",
    "Actions taken",
    "Reasoning (why you concluded this)",
    "Conclusion (reply sent or proposed)",
    "Escalated to",
    "Recorded in ticket and / or handover?",
    "Current ticket situation (Live + In Progress / Pending)",
    "Estimated resolution time",
]

OPTIONAL_COLUMNS = [
    "Provider",
    "Session or round ID included?",
    "Time in UTC included?",
    "Error text included?",
    "Operators affected (number)",
    "Scope checked? (other games, operators, Show Errors)",
    "Where the issue sits",
    "Money or balance involved?",
    "Amount in EUR (if money)",
    "Known outcome (solved cases only)",
]

FOLLOWUP_COLUMNS = [
    "Priority",
    "Escalate now?",
    "Why unresolved",
    "Next action",
    "Follow up with customer?",
    "Next update due",
    "Owner of next step",
    "Last updated",
]
