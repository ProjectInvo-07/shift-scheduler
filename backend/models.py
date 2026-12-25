"""Domain constants, shift code definitions, date/time helpers, and payload validators."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import re

ROLES: list[str] = [
    "Shift Operations",
    "Shift Lead",
    "Operations Specialist",
    "Support Associate",
    "Field Technician",
]

PERIODS: list[str] = ["Morning", "Afternoon", "Night"]

DAY_LABELS: list[str] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAY_FULL_LABELS: list[str] = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

SHIFT_CODE_DEFS: dict[str, dict] = {
    "A": {
        "code": "A",
        "name": "Morning",
        "startTime": "06:00",
        "endTime": "14:00",
        "period": "Morning",
    },
    "B": {
        "code": "B",
        "name": "Afternoon",
        "startTime": "14:00",
        "endTime": "22:00",
        "period": "Afternoon",
    },
    "C": {
        "code": "C",
        "name": "Night",
        "startTime": "22:00",
        "endTime": "06:00",
        "period": "Night",
    },
}

DEFAULT_ROTATION_CYCLE: list[str] = ["A", "C", "A", "C", "B"]
DEFAULT_ANCHOR_WEEK: str = "2026-01-05"  # Monday, Week 1 of 2026

ROTATION_PRESETS: dict[str, dict] = {
    "dynamic_2a_2c": {
        "id": "dynamic_2a_2c",
        "name": "Dynamic 2A & 2C + Rest B (Auto N-Week)",
        "description": "No matter how many employees (N ≥ 4) are added, allocates exactly 2×A (Morning), 2×C (Night), and the rest B (Afternoon) every week with evenly spaced turns.",
        "cycle": ["A", "C", "A", "C", "B"],
        "dynamic": True,
        "dynamicMode": "fixed_2a_2c",
        "autoScaleCycle": True,
        "uniqueTurnAC": True,
        "targetACount": 2,
        "targetCCount": 2,
        "noConsecutiveSameShift": False,
        "weekWiseShifts": True,
        "offsets": {
            "Sibi": 0,     # W1: A
            "Rahil": 1,    # W1: C
            "Raj": 2,      # W1: A
            "Ritwick": 3,  # W1: C
            "Dino": 4,     # W1: B
        },
    },
    "dynamic_fair_ac": {
        "id": "dynamic_fair_ac",
        "name": "Dynamic 1A & 1C + Rest B (Auto N-Week)",
        "description": "Both A (Morning) and C (Night) rotate 1 employee per week across all N employees (next turn W{N+1}). Remaining N-2 staff work B (Afternoon).",
        "cycle": ["A", "B", "C", "B", "B"],
        "dynamic": True,
        "dynamicMode": "fair_ac",
        "autoScaleCycle": True,
        "uniqueTurnAC": True,
        "targetACount": 1,
        "targetCCount": 1,
        "noConsecutiveSameShift": False,
        "weekWiseShifts": True,
        "offsets": {
            "Sibi": 0,     # W1: A
            "Raj": 1,      # W1: B
            "Rahil": 2,    # W1: C
            "Ritwick": 3,  # W1: B
            "Dino": 4,     # W1: B
        },
    },
    "excel_dynamic": {
        "id": "excel_dynamic",
        "name": "Dynamic Excel (Auto N-Week, C→A→B…)",
        "description": "Scales Excel's C→A→B…B pattern to N employees. Everyone gets A once and C once every N weeks (e.g., 8 employees → next turn W9).",
        "cycle": ["C", "A", "B", "B", "B"],
        "dynamic": True,
        "dynamicMode": "excel",
        "autoScaleCycle": True,
        "uniqueTurnAC": True,
        "targetACount": 1,
        "targetCCount": 1,
        "noConsecutiveSameShift": False,
        "weekWiseShifts": True,
        "offsets": {
            "Rahil": 0,    # W1: C
            "Sibi": 1,     # W1: A
            "Ritwick": 2,  # W1: B
            "Raj": 3,      # W1: B
            "Dino": 4,     # W1: B
        },
    },
    "dynamic_no_repeat": {
        "id": "dynamic_no_repeat",
        "name": "Dynamic Strict No-Repeat (Auto N-Week)",
        "description": "No consecutive identical shifts even for B. Exactly 1 employee gets A per week (next turn W{N+1}); B and C alternate.",
        "cycle": ["A", "B", "C", "B", "C"],
        "dynamic": True,
        "dynamicMode": "no_repeat",
        "autoScaleCycle": True,
        "uniqueTurnAC": False,
        "targetACount": 1,
        "targetCCount": 2,
        "noConsecutiveSameShift": True,
        "weekWiseShifts": True,
        "offsets": {
            "Sibi": 0,
            "Raj": 1,
            "Rahil": 2,
            "Ritwick": 3,
            "Dino": 4,
        },
    },
    "no_repeat_4w": {
        "id": "no_repeat_4w",
        "name": "Fixed 4W No-Repeat (B→C→B→A)",
        "description": "Fixed 4-week cycle with no consecutive repeats. Week 5 repeats Week 1.",
        "cycle": ["B", "C", "B", "A"],
        "dynamic": False,
        "autoScaleCycle": False,
        "uniqueTurnAC": False,
        "targetACount": 1,
        "targetCCount": 1,
        "noConsecutiveSameShift": True,
        "weekWiseShifts": True,
        "offsets": {
            "Raj": 0,
            "Ritwick": 2,
            "Sibi": 3,
            "Rahil": 1,
            "Dino": 0,
        },
    },
    "balanced_3w": {
        "id": "balanced_3w",
        "name": "Fixed 3W Balanced (B→C→A)",
        "description": "Strict A/B/C rotation with zero consecutive repeats and equal share of Morning, Afternoon, and Night shifts.",
        "cycle": ["B", "C", "A"],
        "dynamic": False,
        "autoScaleCycle": False,
        "uniqueTurnAC": False,
        "targetACount": 2,
        "targetCCount": 2,
        "noConsecutiveSameShift": True,
        "weekWiseShifts": True,
        "offsets": {
            "Raj": 0,
            "Ritwick": 0,
            "Sibi": 2,
            "Rahil": 1,
            "Dino": 2,
        },
    },
    "excel_5w": {
        "id": "excel_5w",
        "name": "Fixed 5W Excel (C→A→B→B→B)",
        "description": "Original Excel 5-week pattern guaranteeing exact 1A / 3B / 1C staffing every week for 5 employees.",
        "cycle": ["C", "A", "B", "B", "B"],
        "dynamic": False,
        "autoScaleCycle": False,
        "uniqueTurnAC": True,
        "targetACount": 1,
        "targetCCount": 1,
        "noConsecutiveSameShift": False,
        "weekWiseShifts": True,
        "offsets": {
            "Raj": 3,
            "Ritwick": 2,
            "Sibi": 1,
            "Rahil": 0,
            "Dino": 4,
        },
    },
}

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date(date_str: str) -> date:
    """Parse an ISO date string (YYYY-MM-DD) into a date object."""
    if not isinstance(date_str, str) or not _DATE_RE.match(date_str.strip()):
        raise ValueError(f"Invalid date '{date_str}'. Expected YYYY-MM-DD.")
    try:
        return datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date '{date_str}'.") from exc


def parse_time(time_str: str) -> time:
    """Parse a 24-hour time string (HH:MM) into a time object."""
    if not isinstance(time_str, str) or not _TIME_RE.match(time_str.strip()):
        raise ValueError(f"Invalid time '{time_str}'. Expected HH:MM (00:00–23:59).")
    hh, mm = time_str.strip().split(":")
    return time(int(hh), int(mm))


def monday_of_week(d: date) -> date:
    """Return the Monday date of the week containing d."""
    return d - timedelta(days=d.weekday())


def week_dates(week_start_str: str) -> list[str]:
    """Return 7 ISO date strings (Mon–Sun) starting at week_start_str."""
    start = monday_of_week(parse_date(week_start_str))
    return [(start + timedelta(days=i)).isoformat() for i in range(7)]


def shift_interval(shift: dict) -> tuple[datetime, datetime]:
    """Return (start_dt, end_dt) for a shift, handling overnight spans cleanly."""
    d = parse_date(shift["date"])
    t_start = parse_time(shift["startTime"])
    t_end = parse_time(shift["endTime"])
    start_dt = datetime.combine(d, t_start)
    end_dt = datetime.combine(d, t_end)
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    return start_dt, end_dt


def shift_duration_hours(shift: dict) -> float:
    """Return shift duration in hours rounded to 2 decimals."""
    start_dt, end_dt = shift_interval(shift)
    return round((end_dt - start_dt).total_seconds() / 3600.0, 2)


def shift_period(start_time: str) -> str:
    """Map shift start HH:MM to Morning / Afternoon / Night period."""
    t = parse_time(start_time)
    if 5 <= t.hour <= 11:
        return "Morning"
    if 12 <= t.hour <= 17:
        return "Afternoon"
    return "Night"


def normalize_availability(raw: dict | None) -> dict[str, list[str]]:
    """Normalize availability mapping keyed by weekday '0'..'6' (Mon..Sun)."""
    result: dict[str, list[str]] = {}
    source = raw if isinstance(raw, dict) else {}
    for i in range(7):
        key = str(i)
        items = source.get(key, [])
        if not isinstance(items, list):
            items = []
        valid = [p for p in PERIODS if p in items]
        result[key] = valid
    return result


def validate_employee_payload(payload: dict, partial: bool = False) -> dict:
    """Validate and normalize employee fields from an API request."""
    if not isinstance(payload, dict):
        raise ValueError("Employee payload must be a JSON object.")

    out: dict = {}

    if not partial or "name" in payload:
        name = str(payload.get("name", "")).strip()
        if not name:
            raise ValueError("Employee name is required.")
        out["name"] = name

    if not partial or "role" in payload:
        role = str(payload.get("role", "")).strip()
        if role not in ROLES:
            raise ValueError(f"Invalid role '{role}'. Must be one of: {', '.join(ROLES)}.")
        out["role"] = role

    if not partial or "email" in payload:
        email = str(payload.get("email", "")).strip()
        out["email"] = email

    if not partial or "maxWeeklyHours" in payload:
        try:
            max_hours = float(payload.get("maxWeeklyHours", 40))
        except (TypeError, ValueError) as exc:
            raise ValueError("maxWeeklyHours must be a valid number.") from exc
        if max_hours <= 0 or max_hours > 84:
            raise ValueError("maxWeeklyHours must be between 1 and 84.")
        out["maxWeeklyHours"] = round(max_hours, 2)

    if not partial or "hourlyRate" in payload:
        try:
            rate = float(payload.get("hourlyRate", 28))
        except (TypeError, ValueError) as exc:
            raise ValueError("hourlyRate must be a valid number.") from exc
        if rate < 0 or rate > 1000:
            raise ValueError("hourlyRate must be between 0 and 1000.")
        out["hourlyRate"] = round(rate, 2)

    if not partial or "preferredShift" in payload:
        pref = str(payload.get("preferredShift", "Morning")).strip()
        if pref and pref not in PERIODS:
            raise ValueError(f"preferredShift must be one of: {', '.join(PERIODS)}.")
        out["preferredShift"] = pref or "Morning"

    if "rotationOffset" in payload:
        val = payload.get("rotationOffset")
        if val is None or val == "":
            out["rotationOffset"] = 0
        else:
            try:
                off = int(val)
            except (TypeError, ValueError) as exc:
                raise ValueError("rotationOffset must be a non-negative integer.") from exc
            if off < 0 or off > 100:
                raise ValueError("rotationOffset must be between 0 and 100.")
            out["rotationOffset"] = off
    elif not partial:
        out["rotationOffset"] = None  # Store defaults to len(employees)

    if "inRotation" in payload or not partial:
        out["inRotation"] = bool(payload.get("inRotation", True))

    if not partial or "availability" in payload:
        if "availability" in payload:
            out["availability"] = normalize_availability(payload.get("availability"))
        elif not partial:
            # Default to Mon–Fri all 3 shifts (supports rotation), Sat–Sun off
            out["availability"] = {
                str(i): (["Morning", "Afternoon", "Night"] if i < 5 else []) for i in range(7)
            }

    if not partial or "timeOffDates" in payload:
        raw_dates = payload.get("timeOffDates", [])
        if not isinstance(raw_dates, list):
            raise ValueError("timeOffDates must be a list of YYYY-MM-DD strings.")
        cleaned = sorted({parse_date(d).isoformat() for d in raw_dates if str(d).strip()})
        out["timeOffDates"] = cleaned

    return out


def validate_template_payload(payload: dict, partial: bool = False) -> dict:
    """Validate and normalize shift template fields from an API request."""
    if not isinstance(payload, dict):
        raise ValueError("Template payload must be a JSON object.")

    out: dict = {}

    if not partial or "name" in payload:
        name = str(payload.get("name", "")).strip()
        if not name:
            raise ValueError("Template name is required.")
        out["name"] = name

    if not partial or "role" in payload:
        role = str(payload.get("role", "")).strip()
        if role not in ROLES:
            raise ValueError(f"Invalid role '{role}'. Must be one of: {', '.join(ROLES)}.")
        out["role"] = role

    if not partial or "startTime" in payload:
        t = str(payload.get("startTime", "")).strip()
        parse_time(t)
        out["startTime"] = t

    if not partial or "endTime" in payload:
        t = str(payload.get("endTime", "")).strip()
        parse_time(t)
        out["endTime"] = t

    if not partial or "requiredCount" in payload:
        try:
            cnt = int(payload.get("requiredCount", 1))
        except (TypeError, ValueError) as exc:
            raise ValueError("requiredCount must be an integer.") from exc
        if cnt < 1 or cnt > 20:
            raise ValueError("requiredCount must be between 1 and 20.")
        out["requiredCount"] = cnt

    if not partial or "days" in payload:
        raw_days = payload.get("days", [0, 1, 2, 3, 4])
        if not isinstance(raw_days, list):
            raise ValueError("days must be a list of weekday indices 0..6.")
        valid_days: list[int] = []
        for d in raw_days:
            try:
                di = int(d)
            except (TypeError, ValueError) as exc:
                raise ValueError("Each day index must be an integer between 0 and 6.") from exc
            if 0 <= di <= 6 and di not in valid_days:
                valid_days.append(di)
        valid_days.sort()
        if not valid_days:
            raise ValueError("Select at least one active day for the template.")
        out["days"] = valid_days

    return out


def validate_shift_payload(payload: dict, partial: bool = False) -> dict:
    """Validate and normalize shift fields from an API request."""
    if not isinstance(payload, dict):
        raise ValueError("Shift payload must be a JSON object.")

    out: dict = {}

    if not partial or "title" in payload:
        title = str(payload.get("title", "")).strip()
        if not title:
            raise ValueError("Shift title is required.")
        out["title"] = title

    if not partial or "date" in payload:
        out["date"] = parse_date(str(payload.get("date", ""))).isoformat()

    if not partial or "role" in payload:
        role = str(payload.get("role", "")).strip()
        if role not in ROLES:
            raise ValueError(f"Invalid role '{role}'. Must be one of: {', '.join(ROLES)}.")
        out["role"] = role

    if not partial or "startTime" in payload:
        t = str(payload.get("startTime", "")).strip()
        parse_time(t)
        out["startTime"] = t

    if not partial or "endTime" in payload:
        t = str(payload.get("endTime", "")).strip()
        parse_time(t)
        out["endTime"] = t

    if "shiftCode" in payload:
        sc = payload.get("shiftCode")
        if sc is None or str(sc).strip() == "":
            out["shiftCode"] = None
        else:
            sc_up = str(sc).strip().upper()
            if sc_up not in SHIFT_CODE_DEFS:
                raise ValueError("shiftCode must be one of: A, B, C.")
            out["shiftCode"] = sc_up
    elif not partial:
        out["shiftCode"] = None

    if "employeeId" in payload or not partial:
        emp_id = payload.get("employeeId")
        if emp_id is None or str(emp_id).strip() == "":
            out["employeeId"] = None
        else:
            out["employeeId"] = str(emp_id).strip()

    if "notes" in payload or not partial:
        out["notes"] = str(payload.get("notes", "")).strip()

    if "templateId" in payload:
        tpl_id = payload.get("templateId")
        out["templateId"] = str(tpl_id).strip() if tpl_id else None

    return out


def validate_settings_payload(payload: dict) -> dict:
    """Validate scheduler rule and rotation settings."""
    if not isinstance(payload, dict):
        raise ValueError("Settings payload must be a JSON object.")
    out: dict = {}
    if "minRestHours" in payload:
        try:
            rest = float(payload["minRestHours"])
        except (TypeError, ValueError) as exc:
            raise ValueError("minRestHours must be a valid number.") from exc
        if rest < 0 or rest > 24:
            raise ValueError("minRestHours must be between 0 and 24 hours.")
        out["minRestHours"] = round(rest, 1)
    if "allowOvertimeFallback" in payload:
        out["allowOvertimeFallback"] = bool(payload["allowOvertimeFallback"])
    if "noConsecutiveSameShift" in payload:
        out["noConsecutiveSameShift"] = bool(payload["noConsecutiveSameShift"])
    if "uniqueTurnAC" in payload:
        out["uniqueTurnAC"] = bool(payload["uniqueTurnAC"])
    for key in ("targetACount", "targetCCount"):
        if key in payload:
            try:
                val = int(payload[key])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{key} must be an integer.") from exc
            if val < 1 or val > 10:
                raise ValueError(f"{key} must be between 1 and 10.")
            out[key] = val
    if "weekWiseShifts" in payload:
        out["weekWiseShifts"] = bool(payload["weekWiseShifts"])
    if "autoScaleCycle" in payload:
        out["autoScaleCycle"] = bool(payload["autoScaleCycle"])
    if "rotationPreset" in payload:
        preset = str(payload["rotationPreset"]).strip()
        if preset:
            out["rotationPreset"] = preset
    if "rotationAnchorWeek" in payload:
        d = parse_date(str(payload["rotationAnchorWeek"]))
        out["rotationAnchorWeek"] = monday_of_week(d).isoformat()
    if "rotationCycle" in payload:
        raw_cycle = payload["rotationCycle"]
        if isinstance(raw_cycle, str):
            raw_cycle = [tok.strip().upper() for tok in raw_cycle.split(",") if tok.strip()]
        if not isinstance(raw_cycle, list) or not raw_cycle:
            raise ValueError("rotationCycle must be a non-empty list of shift codes (A, B, C).")
        cleaned_cycle: list[str] = []
        for item in raw_cycle:
            code = str(item).strip().upper()
            if code not in SHIFT_CODE_DEFS:
                raise ValueError(f"Invalid shift code '{item}' in rotationCycle. Use A, B, or C.")
            cleaned_cycle.append(code)
        out["rotationCycle"] = cleaned_cycle
    if "workDays" in payload:
        raw_days = payload["workDays"]
        if not isinstance(raw_days, list) or not raw_days:
            raise ValueError("workDays must be a non-empty list of weekday indices (0..6).")
        cleaned_days: list[int] = []
        for d in raw_days:
            di = int(d)
            if 0 <= di <= 6 and di not in cleaned_days:
                cleaned_days.append(di)
        cleaned_days.sort()
        if not cleaned_days:
            raise ValueError("Select at least one workday.")
        out["workDays"] = cleaned_days
    return out
