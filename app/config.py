"""Application paths, domain constants, and Excel column metadata."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "GV Support Desk"
APP_SUBTITLE = "NOC & L1 Support"
APP_VERSION = "0.1.0"

# Store user SQLite database inside project-local ./data directory by default
# (overrideable via GV_SUPPORT_DATA_DIR for testing or custom installations).
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("GV_SUPPORT_DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = DATA_DIR / "gv_support.db"
DEFAULT_WATCH_DIR = BASE_DIR / "sheet_sync"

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
    "Evolution",
    "Internal Team (Alex / Genimir / Pedro)",
    "Genimir",
    "Pedro",
    "Alex",
    "Development Team",
    "Compliance (Svetlana)",
]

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
