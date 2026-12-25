"""Zero-dependency Week 1 schedule importer (.xlsx, .csv, .tsv, .json) using Python stdlib only."""

from __future__ import annotations

import csv
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile

from .models import ROLES, SHIFT_CODE_DEFS

_SHIFT_ALIAS_MAP: dict[str, str] = {
    "a": "A",
    "m": "A",
    "morning": "A",
    "b": "B",
    "g": "B",
    "general": "B",
    "afternoon": "B",
    "c": "C",
    "n": "C",
    "night": "C",
}

_WEEKDAY_HEADERS = {
    "monday",
    "mon",
    "tuesday",
    "tue",
    "tues",
    "wednesday",
    "wed",
    "thursday",
    "thu",
    "thur",
    "thurs",
    "friday",
    "fri",
}

_WEEKEND_HEADERS = {"saturday", "sat", "sunday", "sun"}

_NAME_HEADERS = {"name", "employee", "employee name", "emp", "emp name", "staff", "staff name", "member"}
_W1_HEADERS = {
    "w1",
    "week 1",
    "week1",
    "week 1 shift",
    "w1 shift",
    "shift",
    "shift code",
    "code",
    "initial shift",
    "starting shift",
}
_ROLE_HEADERS = {"role", "position", "department", "team"}
_EMAIL_HEADERS = {"email", "mail"}
_HOURS_HEADERS = {"maxweeklyhours", "max weekly hours", "max hours", "maxhours", "weekly hours", "hours"}
_RATE_HEADERS = {"hourlyrate", "hourly rate", "rate", "pay rate", "payrate"}

_SKIP_NAME_TOKENS = {
    "coverage check",
    "coverage",
    "total",
    "totals",
    "summary",
    "legend",
    "name",
    "employee",
}


def _local_tag(tag: str) -> str:
    """Strip XML namespace prefix {uri} from an ElementTree tag."""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _col_ref_to_index(cell_ref: str) -> int:
    """Convert an Excel cell reference like 'AA12' to 0-based column index."""
    match = re.match(r"([A-Za-z]+)", cell_ref or "")
    if not match:
        return 0
    idx = 0
    for ch in match.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def normalize_shift_code(val: str | None) -> str | None:
    """Normalize A/Morning/M -> 'A', B/Afternoon/General -> 'B', C/Night/N -> 'C'."""
    if val is None:
        return None
    text = str(val).strip()
    if not text:
        return None
    low = text.lower()
    if low in _SHIFT_ALIAS_MAP:
        return _SHIFT_ALIAS_MAP[low]
    # Handle prefixes like "A · Morning", "A - Morning", "A (Morning)"
    first_token = re.split(r"[\s·\-:(,/]+", low, maxsplit=1)[0]
    if first_token in _SHIFT_ALIAS_MAP:
        return _SHIFT_ALIAS_MAP[first_token]
    return None


def _clean_role(raw: str | None) -> str:
    text = str(raw or "").strip()
    if not text:
        return "Shift Operations"
    for r in ROLES:
        if r.lower() == text.lower():
            return r
    return "Shift Operations"


def _parse_float(raw: str | None, default: float, min_val: float, max_val: float) -> float:
    text = str(raw or "").strip().replace("$", "").replace(",", "")
    if not text:
        return default
    try:
        val = float(text)
    except ValueError:
        return default
    return max(min_val, min(max_val, val))


def _slug_email(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", ".", name.strip().lower()).strip(".") or "employee"
    return f"{slug}@shiftflow.local"


def parse_xlsx_rows(raw_bytes: bytes) -> list[list[str]]:
    """Parse the first worksheet of an .xlsx workbook using stdlib zipfile + ElementTree."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid Excel (.xlsx) file. Please upload a valid .xlsx workbook.") from exc

    with zf:
        names = zf.namelist()
        shared_strings: list[str] = []
        ss_path = next((n for n in names if n.lower() == "xl/sharedstrings.xml"), None)
        if ss_path:
            ss_root = ET.fromstring(zf.read(ss_path))
            for elem in ss_root:
                if _local_tag(elem.tag) == "si":
                    parts: list[str] = []
                    for sub in elem.iter():
                        if _local_tag(sub.tag) == "t" and sub.text is not None:
                            parts.append(sub.text)
                    shared_strings.append("".join(parts))

        sheet_path = next((n for n in names if n.lower() == "xl/worksheets/sheet1.xml"), None)
        if not sheet_path:
            sheet_candidates = sorted(
                n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n, re.IGNORECASE)
            )
            if sheet_candidates:
                sheet_path = sheet_candidates[0]
        if not sheet_path:
            raise ValueError("No worksheet found inside the uploaded .xlsx file.")

        ws_root = ET.fromstring(zf.read(sheet_path))
        rows: list[list[str]] = []
        for elem in ws_root.iter():
            if _local_tag(elem.tag) != "row":
                continue
            row_cells: dict[int, str] = {}
            next_idx = 0
            for cell in elem:
                if _local_tag(cell.tag) != "c":
                    continue
                ref = cell.attrib.get("r", "")
                col_idx = _col_ref_to_index(ref) if ref else next_idx
                next_idx = col_idx + 1
                ctype = cell.attrib.get("t", "")

                value_text = ""
                if ctype == "inlineStr":
                    parts = [
                        sub.text for sub in cell.iter() if _local_tag(sub.tag) == "t" and sub.text is not None
                    ]
                    value_text = "".join(parts)
                else:
                    v_node = next((sub for sub in cell if _local_tag(sub.tag) == "v"), None)
                    raw_val = v_node.text if (v_node is not None and v_node.text is not None) else ""
                    if ctype == "s" and raw_val.strip() != "":
                        try:
                            s_idx = int(float(raw_val))
                            value_text = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                        except ValueError:
                            value_text = raw_val
                    elif ctype == "b":
                        value_text = "TRUE" if raw_val.strip() == "1" else "FALSE"
                    else:
                        value_text = raw_val

                row_cells[col_idx] = str(value_text).strip()

            if row_cells:
                max_col = max(row_cells.keys())
                rows.append([row_cells.get(i, "") for i in range(max_col + 1)])
            else:
                rows.append([])
        return rows


def parse_csv_rows(raw_bytes: bytes) -> list[list[str]]:
    """Decode and parse CSV/TSV bytes using stdlib csv."""
    text: str
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")

    sample = text[:4096]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        delimiter = dialect.delimiter
    except csv.Error:
        if sample.count("\t") > sample.count(","):
            delimiter = "\t"
        elif sample.count(";") > sample.count(","):
            delimiter = ";"

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [[cell.strip() for cell in row] for row in reader]


def _get_cell(row: list[str], idx: int | None) -> str:
    if idx is None or idx < 0 or idx >= len(row):
        return ""
    return str(row[idx] or "").strip()


def _is_legend_or_skip_row(name: str, second_col: str) -> bool:
    if not name:
        return True
    low = name.strip().lower()
    if low in _SKIP_NAME_TOKENS:
        return True
    # Excel legend rows like "A | Morning", "B | Afternoon", "C | Night"
    if low in ("a", "b", "c") and second_col.strip().lower() in ("morning", "afternoon", "night", "general"):
        return True
    return False


def _extract_from_json(raw_bytes: bytes) -> dict:
    try:
        data = json.loads(raw_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid JSON file.") from exc

    warnings: list[str] = []
    raw_entries: list[dict] = []

    if isinstance(data, list):
        items = data
        shifts = []
    elif isinstance(data, dict):
        items = data.get("employees") if isinstance(data.get("employees"), list) else []
        shifts = data.get("shifts") if isinstance(data.get("shifts"), list) else []
        if not items and isinstance(data.get("rows"), list):
            items = data.get("rows")
    else:
        raise ValueError("JSON root must be an object or array of employees.")

    # Infer Week 1 shift codes from earliest week in ShiftFlow JSON export shifts
    earliest_week_code: dict[str, str] = {}
    if shifts:
        dated = [s for s in shifts if isinstance(s, dict) and s.get("date") and s.get("employeeId")]
        if dated:
            min_date = min(str(s["date"]) for s in dated)
            # Pick all shifts within first 7 days of min_date
            from datetime import date, timedelta

            try:
                start_d = date.fromisoformat(min_date[:10])
                w1_end = (start_d + timedelta(days=6)).isoformat()
                for s in dated:
                    s_date = str(s["date"])[:10]
                    if min_date[:10] <= s_date <= w1_end:
                        eid = str(s["employeeId"])
                        if eid in earliest_week_code:
                            continue
                        code = normalize_shift_code(s.get("shiftCode"))
                        if not code and s.get("startTime"):
                            hour = int(str(s["startTime"]).split(":")[0])
                            code = "A" if 5 <= hour <= 11 else "B" if 12 <= hour <= 17 else "C"
                        if code:
                            earliest_week_code[eid] = code
            except ValueError:
                pass

    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("employee") or item.get("employeeName") or "").strip()
        if not name:
            continue
        key = name.lower()
        if key in seen:
            warnings.append(f"Skipped duplicate employee '{name}'.")
            continue
        seen.add(key)

        emp_id = str(item.get("id") or "")
        raw_shift = (
            item.get("shiftCode")
            or item.get("shift")
            or item.get("w1")
            or item.get("W1")
            or item.get("week1Shift")
            or earliest_week_code.get(emp_id)
        )
        code = normalize_shift_code(raw_shift)
        if code is None:
            code = "B"
            if raw_shift:
                warnings.append(f"Unknown shift '{raw_shift}' for '{name}'; defaulted to B.")

        raw_entries.append(
            {
                "name": name,
                "week1Shift": code,
                "role": _clean_role(item.get("role")),
                "email": str(item.get("email") or _slug_email(name)).strip() or _slug_email(name),
                "maxWeeklyHours": _parse_float(item.get("maxWeeklyHours"), 40.0, 1.0, 80.0),
                "hourlyRate": _parse_float(item.get("hourlyRate"), 28.0, 0.0, 500.0),
                "preferredShift": str(item.get("preferredShift") or SHIFT_CODE_DEFS[code]["name"]),
            }
        )

    if not raw_entries:
        raise ValueError("No valid employees found in JSON file.")
    return {"format": "json", "entries": raw_entries, "warnings": warnings}


def _extract_from_rows(rows: list[list[str]], fmt: str) -> dict:
    non_empty = [r for r in rows if any(str(c).strip() for c in r)]
    if not non_empty:
        raise ValueError("The uploaded file is empty.")

    warnings: list[str] = []
    header_idx: int | None = None
    name_col: int | None = None
    w1_col: int | None = None
    weekday_cols: list[int] = []
    role_col: int | None = None
    email_col: int | None = None
    hours_col: int | None = None
    rate_col: int | None = None

    # Find header row within first 10 non-empty rows
    for r_idx, row in enumerate(non_empty[:10]):
        norm = [re.sub(r"\s+", " ", c.strip().lower()) for c in row]
        cand_name = next((i for i, h in enumerate(norm) if h in _NAME_HEADERS), None)
        cand_w1 = next((i for i, h in enumerate(norm) if h in _W1_HEADERS), None)
        cand_wd: list[int] = []
        for i, h in enumerate(norm):
            if h in _WEEKDAY_HEADERS:
                cand_wd.append(i)
            elif h in _WEEKEND_HEADERS and cand_wd:
                # Stop collecting weekday columns after the first Week 1 Mon-Fri block
                break
            elif len(cand_wd) >= 5:
                break

        if cand_name is not None and (cand_w1 is not None or cand_wd):
            header_idx = r_idx
            name_col = cand_name
            w1_col = cand_w1
            weekday_cols = cand_wd[:5]
            role_col = next((i for i, h in enumerate(norm) if h in _ROLE_HEADERS), None)
            email_col = next((i for i, h in enumerate(norm) if h in _EMAIL_HEADERS), None)
            hours_col = next((i for i, h in enumerate(norm) if h in _HOURS_HEADERS), None)
            rate_col = next((i for i, h in enumerate(norm) if h in _RATE_HEADERS), None)
            break

    # Headerless fallback: row 0 col 0 is employee name and col 1 normalizes to A/B/C
    if header_idx is None:
        first = non_empty[0]
        if len(first) >= 2 and normalize_shift_code(first[1]) in ("A", "B", "C") and first[0].strip().lower() not in _NAME_HEADERS:
            data_rows = non_empty
            name_col = 0
            w1_col = 1
            warnings.append("No header row detected — imported columns as Name and Week 1 shift.")
        else:
            raise ValueError(
                "Could not find Name and Week 1 shift columns. Use either 'Name, W1' or Excel Mon–Sun daily layout."
            )
    else:
        data_rows = non_empty[header_idx + 1 :]

    entries: list[dict] = []
    seen: set[str] = set()

    for row in data_rows:
        name = _get_cell(row, name_col)
        second = _get_cell(row, (name_col or 0) + 1)
        if _is_legend_or_skip_row(name, second):
            continue

        key = name.lower()
        if key in seen:
            warnings.append(f"Skipped duplicate employee '{name}'.")
            continue
        seen.add(key)

        code: str | None = None
        if w1_col is not None:
            raw_code = _get_cell(row, w1_col)
            code = normalize_shift_code(raw_code)
            if code is None and raw_code:
                warnings.append(f"Unrecognized shift '{raw_code}' for '{name}'; defaulted to B.")
        elif weekday_cols:
            day_codes = [normalize_shift_code(_get_cell(row, ci)) for ci in weekday_cols]
            valid_codes = [c for c in day_codes if c in ("A", "B", "C")]
            if valid_codes:
                # Most common weekday shift (preserving first occurrence on tie)
                counts: dict[str, int] = {}
                for c in valid_codes:
                    counts[c] = counts.get(c, 0) + 1
                code = max(valid_codes, key=lambda c: counts[c])
                if len(set(valid_codes)) > 1:
                    warnings.append(
                        f"'{name}' had mixed Week 1 shifts ({','.join(valid_codes)}); used '{code}'."
                    )

        if code is None:
            code = "B"

        raw_email = _get_cell(row, email_col)
        entries.append(
            {
                "name": name,
                "week1Shift": code,
                "role": _clean_role(_get_cell(row, role_col)),
                "email": raw_email or _slug_email(name),
                "maxWeeklyHours": _parse_float(_get_cell(row, hours_col), 40.0, 1.0, 80.0),
                "hourlyRate": _parse_float(_get_cell(row, rate_col), 28.0, 0.0, 500.0),
                "preferredShift": SHIFT_CODE_DEFS[code]["name"],
            }
        )

    if not entries:
        raise ValueError("No valid employee rows found in the uploaded file.")

    return {"format": fmt, "entries": entries, "warnings": warnings}


def extract_week1_entries(filename: str, raw_bytes: bytes) -> dict:
    """Auto-detect .xlsx, .json, or .csv/.tsv bytes and extract Week 1 employee entries."""
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")

    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    stripped = raw_bytes.lstrip()

    if ext == "xlsx" or raw_bytes[:4] == b"PK\x03\x04":
        rows = parse_xlsx_rows(raw_bytes)
        return _extract_from_rows(rows, "xlsx")
    if ext == "xls":
        raise ValueError(
            "Legacy .xls binary format is not supported without Excel libraries. Please save as .xlsx or .csv and re-upload."
        )
    if ext == "json" or (stripped[:1] in (b"{", b"[")):
        return _extract_from_json(raw_bytes)

    rows = parse_csv_rows(raw_bytes)
    return _extract_from_rows(rows, "csv")


def build_week1_template_csv() -> str:
    """Return a ready-to-edit Week 1 CSV template with 10 sample employees (2A / 6B / 2C)."""
    sample = [
        ("Raj", "A", "Shift Operations", 40, 28),
        ("Ritwick", "A", "Shift Operations", 40, 28),
        ("Sibi", "C", "Shift Operations", 40, 28),
        ("Rahil", "C", "Shift Operations", 40, 28),
        ("Dino", "B", "Shift Operations", 40, 28),
        ("Bala", "B", "Shift Operations", 40, 28),
        ("Leon", "B", "Shift Operations", 40, 28),
        ("Kiran", "B", "Shift Operations", 40, 28),
        ("Harish", "B", "Shift Operations", 40, 28),
        ("John", "B", "Shift Operations", 40, 28),
    ]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Name", "W1", "Role", "MaxWeeklyHours", "HourlyRate"])
    for row in sample:
        writer.writerow(row)
    return buf.getvalue()
