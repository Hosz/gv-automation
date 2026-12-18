"""Template variable extraction, live substitution, Column O builder, BRT/UTC converter, Step 0 builder."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

BRT_TZ = timezone(timedelta(hours=-3))
UTC_TZ = timezone.utc

_PLACEHOLDER_RE = re.compile(r"\[([^\[\]\n]{1,64})\]")


def extract_placeholders(*texts: str) -> list[str]:
    """Return unique `[Placeholder]` token names in order of first appearance."""
    seen: set[str] = set()
    ordered: list[str] = []
    for text in texts:
        for match in _PLACEHOLDER_RE.finditer(text or ""):
            name = match.group(1).strip()
            if name and name not in seen:
                seen.add(name)
                ordered.append(name)
    return ordered


def render_template(template: str, variables: dict[str, str]) -> str:
    """Replace `[Name]` tokens whose mapped value is non-empty, preserving unfilled tokens."""
    if not template:
        return ""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        val = (variables.get(key) or "").strip()
        return val if val else match.group(0)

    return _PLACEHOLDER_RE.sub(_replace, template)


def build_column_o_situation(
    operator_msg_time: str,
    stage: str,
    action_time: str,
    escalated_to: str = "",
) -> str:
    """Build standardized dual-timestamp Column O string.

    Examples:
      - `Operator (21:18) > Team > Resolved (21:24)`
      - `Operator (21:18) > Team > Provider (21:26)`
      - `Operator (21:18) > Team > Internal (21:25)`
      - `Operator (21:18) > Team > Waiting Operator (21:22)`
    """
    op_t = operator_msg_time.strip()
    act_t = action_time.strip()
    stg = stage.strip() or "Resolved"

    if stg == "Internal" and escalated_to.strip() and "Internal" not in escalated_to:
        stage_label = f"Internal ({escalated_to.strip()})"
    elif stg == "Provider" and escalated_to.strip() and escalated_to.strip().lower() not in {"provider", ""}:
        stage_label = f"Provider ({escalated_to.strip()})"
    else:
        stage_label = stg

    left = f"Operator ({op_t})" if op_t else "Operator"
    right = f"{stage_label} ({act_t})" if act_t else stage_label
    return f"{left} > Team > {right}"


def now_brt() -> datetime:
    """Return current datetime in Brazil time (UTC-3)."""
    return datetime.now(BRT_TZ)


def now_utc() -> datetime:
    """Return current datetime in UTC."""
    return datetime.now(UTC_TZ)


def current_shift_date_str(now: datetime | None = None) -> str:
    """Return DD/MM/YYYY for the active shift (between 00:00 and 05:59 BRT, stays on previous night's shift date if desired or today)."""
    dt = now or now_brt()
    return dt.strftime("%d/%m/%Y")


def current_hhmm_brt(now: datetime | None = None) -> str:
    dt = now or now_brt()
    return dt.strftime("%H:%M")


def current_last_updated_brt(now: datetime | None = None) -> str:
    """Matches CSV convention: `BR HH:MM - DD/MM/YYYY`."""
    dt = now or now_brt()
    return f"BR {dt.strftime('%H:%M')} - {dt.strftime('%d/%m/%Y')}"


def convert_brt_to_utc(time_str: str, base_date: datetime | None = None) -> str:
    """Convert `HH:MM` (or `DD/MM/YYYY HH:MM`) in BRT (UTC-3) to UTC formatted string."""
    raw = time_str.strip()
    ref = base_date or now_brt()
    dt_brt: datetime | None = None

    for fmt in ("%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M", "%H:%M"):
        try:
            parsed = datetime.strptime(raw, fmt)
            if fmt == "%H:%M":
                dt_brt = ref.replace(
                    hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0
                )
            else:
                dt_brt = parsed.replace(tzinfo=BRT_TZ)
            break
        except ValueError:
            continue

    if dt_brt is None:
        return "Invalid time format (use HH:MM or DD/MM/YYYY HH:MM)"

    dt_utc = dt_brt.astimezone(UTC_TZ)
    return f"{dt_utc.strftime('%H:%M')} UTC ({dt_utc.strftime('%d/%m/%Y')})"


def convert_utc_to_brt(time_str: str, base_date: datetime | None = None) -> str:
    """Convert `HH:MM` (or `DD/MM/YYYY HH:MM`) in UTC to BRT (UTC-3) formatted string."""
    raw = time_str.strip()
    ref = (base_date or now_utc()).astimezone(UTC_TZ)
    dt_utc: datetime | None = None

    for fmt in ("%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M", "%H:%M"):
        try:
            parsed = datetime.strptime(raw, fmt)
            if fmt == "%H:%M":
                dt_utc = ref.replace(
                    hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0
                )
            else:
                dt_utc = parsed.replace(tzinfo=UTC_TZ)
            break
        except ValueError:
            continue

    if dt_utc is None:
        return "Invalid time format (use HH:MM or DD/MM/YYYY HH:MM)"

    dt_brt = dt_utc.astimezone(BRT_TZ)
    return f"{dt_brt.strftime('%H:%M')} BRT ({dt_brt.strftime('%d/%m/%Y')})"


def build_step0_first_reply(missing_items: list[str], client_name: str = "Team") -> str:
    """Generate Onboarding Guide Template 1 requesting all checked missing details in one message."""
    greeting = f"Hello {client_name.strip() or 'Team'}!"
    if not missing_items:
        return (
            f"{greeting}\n"
            "Thank you for reaching out.\n\n"
            "I understand this affects your players, and I'm looking into it now. "
            "I'll update you as soon as I have findings.\n\n"
            "Please let us know if you need any further assistance!\n"
            "Best regards."
        )
    if len(missing_items) == 1:
        items_phrase = missing_items[0]
    else:
        items_phrase = ", ".join(missing_items[:-1]) + f", and {missing_items[-1]}"

    return (
        f"{greeting}\n"
        "Thank you for reaching out.\n\n"
        "I understand this affects your players, and I'm looking into it now. "
        f"To investigate quickly, could you please send me: {items_phrase}?\n\n"
        "Please let us know if you need any further assistance!\n"
        "Best regards."
    )
