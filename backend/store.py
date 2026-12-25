"""Thread-safe in-memory state store (no database) with dynamic N-week unique-phase rotation."""

from __future__ import annotations

import copy
from datetime import date
import threading
import uuid

from .models import (
    DEFAULT_ANCHOR_WEEK,
    ROLES,
    ROTATION_PRESETS,
    SHIFT_CODE_DEFS,
    monday_of_week,
    parse_date,
    validate_employee_payload,
    validate_settings_payload,
    validate_shift_payload,
    validate_template_payload,
    week_dates,
)
from .importer import build_week1_template_csv, extract_week1_entries
from .rotation import (
    apply_rotation_to_weeks,
    assign_employee_week_shift,
    build_rotation_matrix,
    export_rotation_excel_csv,
    get_effective_cycle,
    normalize_unique_offsets,
    week_index_from_anchor,
    week_start_for_number,
)
from .scheduler import (
    analyze_week,
    auto_allocate_week,
    evaluate_candidates as _evaluate_candidates,
    export_week_csv,
)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _mon_fri_full_avail() -> dict[str, list[str]]:
    return {
        str(i): (["Morning", "Afternoon", "Night"] if i < 5 else [])
        for i in range(7)
    }


class StateStore:
    """In-memory store holding employees, shift templates, shifts, and dynamic rotation rules."""

    def __init__(self, reference_date: date | None = None) -> None:
        self._lock = threading.RLock()
        self._reference_date = reference_date
        self.employees: list[dict] = []
        self.templates: list[dict] = []
        self.shifts: list[dict] = []
        self.settings: dict = {}
        self.manual_week_locks: dict[int, dict[str, str]] = {}
        self.reset_demo_data()

    def _base_monday(self) -> date:
        if self._reference_date is not None:
            return monday_of_week(self._reference_date)
        return monday_of_week(parse_date(self.settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)))

    def _sync_dynamic_rotation(self, min_weeks: int = 12) -> None:
        """Recompute cycle length = N active employees and re-materialize weeks."""
        if not self.settings.get("autoScaleCycle", True):
            return
        cycle = get_effective_cycle(self.employees, self.settings)
        self.settings["rotationCycle"] = cycle
        anchor_ws = self.settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)
        rot_count = sum(1 for e in self.employees if e.get("inRotation", True))
        span = max(min_weeks, rot_count + 1)
        for s in self.shifts:
            if str(s.get("templateId") or "").startswith("tpl_rot_"):
                wn = week_index_from_anchor(s["date"], anchor_ws) + 1
                if wn > span and wn <= 52:
                    span = wn
        apply_rotation_to_weeks(
            anchor_ws,
            start_week_num=1,
            num_weeks=span,
            all_shifts=self.shifts,
            employees=self.employees,
            settings=self.settings,
            overwrite=True,
            manual_locks=self.manual_week_locks,
        )

    def reset_demo_data(self) -> dict:
        """Reset in-memory state to dynamic N-week no-repeat rotation (starts with 5 employees)."""
        with self._lock:
            anchor_ws = (
                monday_of_week(self._reference_date).isoformat()
                if self._reference_date is not None
                else DEFAULT_ANCHOR_WEEK
            )
            preset = ROTATION_PRESETS["dynamic_2a_2c"]

            self.manual_week_locks = {}
            self.settings = {
                "minRestHours": 10,
                "allowOvertimeFallback": False,
                "rotationAnchorWeek": anchor_ws,
                "rotationPreset": preset["id"],
                "rotationCycle": list(preset["cycle"]),  # ["A", "A", "C", "C", "B"]
                "autoScaleCycle": True,
                "uniqueTurnAC": True,
                "targetACount": 2,
                "targetCCount": 2,
                "noConsecutiveSameShift": False,
                "weekWiseShifts": True,
                "workDays": [0, 1, 2, 3, 4],
            }

            # Initial Week 1 ordering for Fair Turn-Queue:
            #   0: Sibi (A), 1: Raj (A), 2: Rahil (C), 3: Ritwick (C), 4: Dino (B)
            self.employees = [
                {
                    "id": "emp_raj",
                    "name": "Raj",
                    "role": "Shift Operations",
                    "email": "raj@shiftflow.local",
                    "maxWeeklyHours": 40,
                    "hourlyRate": 28,
                    "preferredShift": "Afternoon",
                    "rotationOffset": 1,
                    "inRotation": True,
                    "availability": _mon_fri_full_avail(),
                    "timeOffDates": [],
                },
                {
                    "id": "emp_ritwick",
                    "name": "Ritwick",
                    "role": "Shift Operations",
                    "email": "ritwick@shiftflow.local",
                    "maxWeeklyHours": 40,
                    "hourlyRate": 28,
                    "preferredShift": "Afternoon",
                    "rotationOffset": 3,
                    "inRotation": True,
                    "availability": _mon_fri_full_avail(),
                    "timeOffDates": [],
                },
                {
                    "id": "emp_sibi",
                    "name": "Sibi",
                    "role": "Shift Operations",
                    "email": "sibi@shiftflow.local",
                    "maxWeeklyHours": 40,
                    "hourlyRate": 28,
                    "preferredShift": "Morning",
                    "rotationOffset": 0,
                    "inRotation": True,
                    "availability": _mon_fri_full_avail(),
                    "timeOffDates": [],
                },
                {
                    "id": "emp_rahil",
                    "name": "Rahil",
                    "role": "Shift Operations",
                    "email": "rahil@shiftflow.local",
                    "maxWeeklyHours": 40,
                    "hourlyRate": 28,
                    "preferredShift": "Night",
                    "rotationOffset": 2,
                    "inRotation": True,
                    "availability": _mon_fri_full_avail(),
                    "timeOffDates": [],
                },
                {
                    "id": "emp_dino",
                    "name": "Dino",
                    "role": "Shift Operations",
                    "email": "dino@shiftflow.local",
                    "maxWeeklyHours": 40,
                    "hourlyRate": 28,
                    "preferredShift": "Night",
                    "rotationOffset": 4,
                    "inRotation": True,
                    "availability": _mon_fri_full_avail(),
                    "timeOffDates": [],
                },
            ]

            self.templates = [
                {
                    "id": "tpl_rot_A",
                    "name": "A · Morning Shift",
                    "role": "Shift Operations",
                    "startTime": SHIFT_CODE_DEFS["A"]["startTime"],
                    "endTime": SHIFT_CODE_DEFS["A"]["endTime"],
                    "requiredCount": 2,
                    "days": [0, 1, 2, 3, 4],
                },
                {
                    "id": "tpl_rot_B",
                    "name": "B · Afternoon Shift",
                    "role": "Shift Operations",
                    "startTime": SHIFT_CODE_DEFS["B"]["startTime"],
                    "endTime": SHIFT_CODE_DEFS["B"]["endTime"],
                    "requiredCount": 1,
                    "days": [0, 1, 2, 3, 4],
                },
                {
                    "id": "tpl_rot_C",
                    "name": "C · Night Shift",
                    "role": "Shift Operations",
                    "startTime": SHIFT_CODE_DEFS["C"]["startTime"],
                    "endTime": SHIFT_CODE_DEFS["C"]["endTime"],
                    "requiredCount": 2,
                    "days": [0, 1, 2, 3, 4],
                },
            ]

            self.shifts = []
            self._sync_dynamic_rotation(min_weeks=6)
            return self.get_state(anchor_ws)

    def get_state(self, week_start_str: str | None = None) -> dict:
        """Return full app state plus analysis for the requested week."""
        with self._lock:
            ws = (
                monday_of_week(parse_date(week_start_str)).isoformat()
                if week_start_str
                else self._base_monday().isoformat()
            )
            anchor_ws = self.settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)
            week_num = week_index_from_anchor(ws, anchor_ws) + 1
            dates = set(week_dates(ws))
            week_shifts = [copy.deepcopy(s) for s in self.shifts if s["date"] in dates]
            week_shifts.sort(key=lambda s: (s["date"], s["startTime"], s["role"], s["title"]))

            analysis = analyze_week(ws, self.shifts, self.employees, self.settings)
            return {
                "weekStart": ws,
                "weekNumber": week_num,
                "roles": list(ROLES),
                "shiftLegend": copy.deepcopy(SHIFT_CODE_DEFS),
                "rotationPresets": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "description": p["description"],
                        "cycle": list(p["cycle"]),
                        "dynamic": bool(p.get("dynamic", False)),
                        "noConsecutiveSameShift": p["noConsecutiveSameShift"],
                    }
                    for p in ROTATION_PRESETS.values()
                ],
                "settings": copy.deepcopy(self.settings),
                "employees": copy.deepcopy(self.employees),
                "templates": copy.deepcopy(self.templates),
                "shifts": week_shifts,
                "analysis": analysis,
            }

    # --- Rotation ---

    def get_rotation_matrix(self, start_week: int = 1, num_weeks: int = 6) -> dict:
        with self._lock:
            anchor_ws = self.settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)
            return build_rotation_matrix(
                anchor_ws,
                start_week,
                num_weeks,
                self.employees,
                self.settings,
                existing_shifts=self.shifts,
                manual_locks=self.manual_week_locks,
            )

    def apply_rotation(
        self,
        start_week: int | None = None,
        num_weeks: int = 1,
        overwrite: bool = True,
        week_start_str: str | None = None,
    ) -> dict:
        with self._lock:
            anchor_ws = self.settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)
            if start_week is None:
                if week_start_str:
                    w_idx = week_index_from_anchor(week_start_str, anchor_ws)
                    start_w = max(1, w_idx + 1)
                else:
                    start_w = 1
            else:
                start_w = max(1, int(start_week))

            if overwrite:
                for wn in range(start_w, start_w + num_weeks):
                    self.manual_week_locks.pop(wn, None)

            res = apply_rotation_to_weeks(
                anchor_ws,
                start_week_num=start_w,
                num_weeks=num_weeks,
                all_shifts=self.shifts,
                employees=self.employees,
                settings=self.settings,
                overwrite=bool(overwrite),
                manual_locks=self.manual_week_locks,
            )
            ws = week_start_str or week_start_for_number(anchor_ws, start_w)
            return {
                "result": res,
                "state": self.get_state(ws),
                "matrix": self.get_rotation_matrix(start_w, max(6, min(52, num_weeks))),
            }

    def apply_rotation_preset(
        self,
        preset_id: str,
        apply_weeks: int = 6,
        week_start_str: str | None = None,
    ) -> dict:
        preset = ROTATION_PRESETS.get(preset_id)
        if not preset:
            raise ValueError(f"Unknown rotation preset '{preset_id}'.")
        with self._lock:
            self.manual_week_locks = {}
            is_dynamic = bool(preset.get("dynamic", False))
            self.settings["rotationPreset"] = preset["id"]
            self.settings["autoScaleCycle"] = is_dynamic
            self.settings["uniqueTurnAC"] = bool(preset.get("uniqueTurnAC", False))
            self.settings["targetACount"] = int(preset.get("targetACount", 2))
            self.settings["targetCCount"] = int(preset.get("targetCCount", 2))
            self.settings["noConsecutiveSameShift"] = bool(preset["noConsecutiveSameShift"])
            self.settings["weekWiseShifts"] = bool(preset["weekWiseShifts"])

            offsets = preset["offsets"]
            for idx, emp in enumerate(self.employees):
                if emp["name"] in offsets:
                    emp["rotationOffset"] = offsets[emp["name"]]
                elif is_dynamic:
                    emp["rotationOffset"] = idx
                else:
                    emp["rotationOffset"] = idx % len(preset["cycle"])

            if is_dynamic:
                normalize_unique_offsets(self.employees)
                self.settings["rotationCycle"] = get_effective_cycle(self.employees, self.settings)
            else:
                self.settings["rotationCycle"] = list(preset["cycle"])

            anchor_ws = self.settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)
            rot_count = sum(1 for e in self.employees if e.get("inRotation", True))
            count_w = max(int(apply_weeks), rot_count + 1 if is_dynamic else int(apply_weeks))
            count_w = max(1, min(52, count_w))

            res = apply_rotation_to_weeks(
                anchor_ws,
                start_week_num=1,
                num_weeks=count_w,
                all_shifts=self.shifts,
                employees=self.employees,
                settings=self.settings,
                overwrite=True,
            )
            ws = week_start_str or anchor_ws
            return {
                "preset": {
                    "id": preset["id"],
                    "name": preset["name"],
                    "cycle": list(self.settings["rotationCycle"]),
                    "autoScaleCycle": is_dynamic,
                },
                "result": res,
                "state": self.get_state(ws),
                "matrix": self.get_rotation_matrix(1, max(6, min(52, count_w))),
            }

    def assign_week_shift(
        self,
        week_start_str: str,
        employee_id: str,
        shift_code: str | None,
        auto_swap: bool = True,
        cascade_future: bool = True,
    ) -> dict:
        with self._lock:
            emp = next((e for e in self.employees if e["id"] == employee_id), None)
            if not emp:
                raise ValueError(f"Employee '{employee_id}' not found.")
            res = assign_employee_week_shift(
                week_start_str,
                emp,
                shift_code,
                self.shifts,
                self.settings,
                employees=self.employees,
                auto_swap=bool(auto_swap),
                cascade_future=bool(cascade_future),
                manual_locks=self.manual_week_locks,
            )
            return {
                "result": res,
                "state": self.get_state(res["weekStart"]),
            }

    def export_rotation_csv(self, start_week: int = 1, num_weeks: int = 6) -> tuple[int, int, str]:
        with self._lock:
            anchor_ws = self.settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)
            sw = max(1, int(start_week))
            nw = max(1, min(52, int(num_weeks)))
            csv_text = export_rotation_excel_csv(
                anchor_ws,
                sw,
                nw,
                self.employees,
                self.settings,
                existing_shifts=self.shifts,
                manual_locks=self.manual_week_locks,
            )
            return sw, sw + nw - 1, csv_text

    def get_week1_template_csv(self) -> str:
        return build_week1_template_csv()

    def import_week1_data(
        self,
        filename: str,
        raw_bytes: bytes,
        mode: str = "replace",
        anchor_week: str | None = None,
    ) -> dict:
        if mode not in ("replace", "merge"):
            raise ValueError("mode must be 'replace' or 'merge'.")
        parsed = extract_week1_entries(filename, raw_bytes)
        entries = parsed["entries"]
        warnings = list(parsed["warnings"])

        with self._lock:
            if anchor_week and str(anchor_week).strip():
                anchor_ws = monday_of_week(parse_date(str(anchor_week).strip())).isoformat()
                self.settings["rotationAnchorWeek"] = anchor_ws
            else:
                anchor_ws = self.settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)

            self.settings["autoScaleCycle"] = True
            self.settings["uniqueTurnAC"] = True
            self.settings["weekWiseShifts"] = True
            if self.settings.get("rotationPreset") not in ("dynamic_2a_2c", "dynamic_fair_ac"):
                self.settings["rotationPreset"] = "dynamic_2a_2c"

            target_a = max(1, int(self.settings.get("targetACount", 2)))
            target_c = max(1, int(self.settings.get("targetCCount", 2)))
            if self.settings.get("rotationPreset") == "dynamic_fair_ac":
                target_a, target_c = 1, 1

            added_count = 0
            updated_count = 0

            if mode == "replace":
                self.manual_week_locks = {}
                self.shifts = []
                self.employees = []
                w1_lock: dict[str, str] = {}
                pinned_a = 0
                pinned_c = 0
                for idx, entry in enumerate(entries):
                    emp_id = _new_id("emp")
                    emp = {
                        "id": emp_id,
                        "name": entry["name"],
                        "role": entry["role"],
                        "email": entry["email"],
                        "maxWeeklyHours": entry["maxWeeklyHours"],
                        "hourlyRate": entry["hourlyRate"],
                        "preferredShift": entry["preferredShift"],
                        "rotationOffset": idx,
                        "inRotation": True,
                        "availability": _mon_fri_full_avail(),
                        "timeOffDates": [],
                    }
                    self.employees.append(emp)
                    added_count += 1
                    code = entry["week1Shift"]
                    if code == "A":
                        if pinned_a < target_a:
                            w1_lock[emp_id] = "A"
                            pinned_a += 1
                        else:
                            warnings.append(
                                f"Week 1 has more than {target_a} 'A' shifts; '{entry['name']}' left unlocked for fair rotation."
                            )
                    elif code == "C":
                        if pinned_c < target_c:
                            w1_lock[emp_id] = "C"
                            pinned_c += 1
                        else:
                            warnings.append(
                                f"Week 1 has more than {target_c} 'C' shifts; '{entry['name']}' left unlocked for fair rotation."
                            )
                if w1_lock:
                    self.manual_week_locks[1] = w1_lock
            else:
                # Merge mode: update matching employees (case-insensitive) or append new ones
                for fw in [k for k in list(self.manual_week_locks.keys()) if k > 1]:
                    del self.manual_week_locks[fw]
                w1_lock = dict(self.manual_week_locks.get(1, {}))
                by_lower = {e["name"].strip().lower(): e for e in self.employees}
                for entry in entries:
                    key = entry["name"].strip().lower()
                    code = entry["week1Shift"]
                    if key in by_lower:
                        emp = by_lower[key]
                        emp["role"] = entry["role"]
                        emp["email"] = entry["email"]
                        emp["maxWeeklyHours"] = entry["maxWeeklyHours"]
                        emp["hourlyRate"] = entry["hourlyRate"]
                        emp["preferredShift"] = entry["preferredShift"]
                        emp["inRotation"] = True
                        updated_count += 1
                    else:
                        emp = {
                            "id": _new_id("emp"),
                            "name": entry["name"],
                            "role": entry["role"],
                            "email": entry["email"],
                            "maxWeeklyHours": entry["maxWeeklyHours"],
                            "hourlyRate": entry["hourlyRate"],
                            "preferredShift": entry["preferredShift"],
                            "rotationOffset": len(self.employees),
                            "inRotation": True,
                            "availability": _mon_fri_full_avail(),
                            "timeOffDates": [],
                        }
                        self.employees.append(emp)
                        by_lower[key] = emp
                        added_count += 1

                    emp_id = emp["id"]
                    if code in ("A", "C"):
                        w1_lock.pop(emp_id, None)
                        w1_lock[emp_id] = code
                        cap = target_a if code == "A" else target_c
                        on_code = [eid for eid, c in w1_lock.items() if eid != emp_id and c == code]
                        while len(on_code) + 1 > cap and on_code:
                            victim = on_code.pop(0)
                            w1_lock.pop(victim, None)
                    else:
                        w1_lock.pop(emp_id, None)

                if w1_lock:
                    self.manual_week_locks[1] = w1_lock
                else:
                    self.manual_week_locks.pop(1, None)
                normalize_unique_offsets(self.employees)

            self._sync_dynamic_rotation(min_weeks=12)
            matrix = self.get_rotation_matrix(1, 12)
            w1_counts = matrix["weeks"][0]["coverage"] if matrix.get("weeks") else {"A": 0, "B": 0, "C": 0}
            return {
                "result": {
                    "importedCount": len(entries),
                    "addedCount": added_count,
                    "updatedCount": updated_count,
                    "totalEmployees": len(self.employees),
                    "mode": mode,
                    "format": parsed["format"],
                    "week1Counts": w1_counts,
                    "warnings": warnings,
                },
                "state": self.get_state(anchor_ws),
                "matrix": matrix,
            }

    # --- Employees ---

    def list_employees(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self.employees)

    def create_employee(self, payload: dict) -> dict:
        data = validate_employee_payload(payload, partial=False)
        with self._lock:
            requested_offset = data.get("rotationOffset")
            rot_count_before = sum(1 for e in self.employees if e.get("inRotation", True))
            if requested_offset is None:
                data["rotationOffset"] = rot_count_before
            emp = {"id": _new_id("emp"), **data}
            self.employees.append(emp)

            if self.settings.get("autoScaleCycle", True):
                if requested_offset is not None and emp.get("inRotation", True):
                    normalize_unique_offsets(
                        self.employees,
                        preferred_emp_id=emp["id"],
                        desired_offset=int(requested_offset),
                    )
                else:
                    normalize_unique_offsets(self.employees)
                self._sync_dynamic_rotation()

            return copy.deepcopy(emp)

    def update_employee(self, emp_id: str, payload: dict) -> dict | None:
        data = validate_employee_payload(payload, partial=True)
        with self._lock:
            for emp in self.employees:
                if emp["id"] == emp_id:
                    rot_changed = (
                        "rotationOffset" in data and data["rotationOffset"] != emp.get("rotationOffset")
                    ) or (
                        "inRotation" in data and data["inRotation"] != emp.get("inRotation")
                    )
                    emp.update(data)
                    if rot_changed and self.settings.get("autoScaleCycle", True):
                        if "rotationOffset" in data and emp.get("inRotation", True):
                            normalize_unique_offsets(
                                self.employees,
                                preferred_emp_id=emp["id"],
                                desired_offset=int(data["rotationOffset"]),
                            )
                        else:
                            normalize_unique_offsets(self.employees)
                        self._sync_dynamic_rotation()
                    return copy.deepcopy(emp)
            return None

    def delete_employee(self, emp_id: str) -> bool:
        with self._lock:
            before = len(self.employees)
            self.employees = [e for e in self.employees if e["id"] != emp_id]
            if len(self.employees) == before:
                return False
            for s in self.shifts:
                if s.get("employeeId") == emp_id:
                    s["employeeId"] = None
            # Remove deleted employee from manual locks
            for wn in list(self.manual_week_locks.keys()):
                self.manual_week_locks[wn].pop(emp_id, None)
                if not self.manual_week_locks[wn]:
                    del self.manual_week_locks[wn]
            if self.settings.get("autoScaleCycle", True):
                normalize_unique_offsets(self.employees)
                self._sync_dynamic_rotation()
            return True

    # --- Templates ---

    def list_templates(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self.templates)

    def create_template(self, payload: dict) -> dict:
        data = validate_template_payload(payload, partial=False)
        with self._lock:
            tpl = {"id": _new_id("tpl"), **data}
            self.templates.append(tpl)
            return copy.deepcopy(tpl)

    def update_template(self, tpl_id: str, payload: dict) -> dict | None:
        data = validate_template_payload(payload, partial=True)
        with self._lock:
            for tpl in self.templates:
                if tpl["id"] == tpl_id:
                    tpl.update(data)
                    return copy.deepcopy(tpl)
            return None

    def delete_template(self, tpl_id: str) -> bool:
        with self._lock:
            before = len(self.templates)
            self.templates = [t for t in self.templates if t["id"] != tpl_id]
            return len(self.templates) < before

    # --- Shifts ---

    def create_shift(self, payload: dict) -> dict:
        data = validate_shift_payload(payload, partial=False)
        with self._lock:
            if data.get("employeeId") is not None:
                if not any(e["id"] == data["employeeId"] for e in self.employees):
                    raise ValueError(f"Employee '{data['employeeId']}' not found.")
            shift = {"id": _new_id("sh"), **data}
            self.shifts.append(shift)
            return copy.deepcopy(shift)

    def update_shift(self, shift_id: str, payload: dict) -> dict | None:
        data = validate_shift_payload(payload, partial=True)
        with self._lock:
            if "employeeId" in data and data["employeeId"] is not None:
                if not any(e["id"] == data["employeeId"] for e in self.employees):
                    raise ValueError(f"Employee '{data['employeeId']}' not found.")
            for s in self.shifts:
                if s["id"] == shift_id:
                    s.update(data)
                    return copy.deepcopy(s)
            return None

    def delete_shift(self, shift_id: str) -> bool:
        with self._lock:
            before = len(self.shifts)
            self.shifts = [s for s in self.shifts if s["id"] != shift_id]
            return len(self.shifts) < before

    # --- Scheduling & Analysis ---

    def evaluate_candidates(self, payload: dict) -> list[dict]:
        if not isinstance(payload, dict):
            raise ValueError("Candidate request payload must be a JSON object.")
        date_str = parse_date(str(payload.get("date", ""))).isoformat()
        role = str(payload.get("role", "")).strip()
        if role not in ROLES:
            raise ValueError(f"Invalid role '{role}'.")
        start_time = str(payload.get("startTime", "")).strip()
        end_time = str(payload.get("endTime", "")).strip()
        exclude_id = payload.get("excludeShiftId")
        shift_data = {
            "date": date_str,
            "role": role,
            "startTime": start_time,
            "endTime": end_time,
        }
        validate_shift_payload({**shift_data, "title": "Candidate Check"}, partial=False)
        with self._lock:
            return _evaluate_candidates(
                shift_data,
                self.shifts,
                self.employees,
                self.settings,
                exclude_shift_id=str(exclude_id) if exclude_id else None,
            )

    def auto_allocate(
        self,
        week_start_str: str | None = None,
        scope: str = "open",
        allow_overtime_fallback: bool | None = None,
    ) -> dict:
        if scope not in ("open", "all"):
            raise ValueError("scope must be 'open' or 'all'.")
        with self._lock:
            ws = (
                monday_of_week(parse_date(week_start_str)).isoformat()
                if week_start_str
                else self._base_monday().isoformat()
            )
            result = auto_allocate_week(
                ws,
                self.shifts,
                self.employees,
                self.settings,
                scope=scope,
                allow_overtime_fallback=allow_overtime_fallback,
            )
            return {
                "result": result,
                "state": self.get_state(ws),
            }

    def generate_week_from_templates(self, week_start_str: str | None = None) -> dict:
        with self._lock:
            ws = (
                monday_of_week(parse_date(week_start_str)).isoformat()
                if week_start_str
                else self._base_monday().isoformat()
            )
            wd = week_dates(ws)
            created_count = 0
            for tpl in self.templates:
                req = int(tpl.get("requiredCount", 1))
                code = None
                for k in SHIFT_CODE_DEFS:
                    if tpl["id"] == f"tpl_rot_{k}" or tpl["name"].startswith(f"{k} ·"):
                        code = k
                        break
                for day_idx in tpl.get("days", []):
                    target_date = wd[day_idx]
                    existing_count = sum(
                        1
                        for s in self.shifts
                        if s.get("date") == target_date and s.get("templateId") == tpl["id"]
                    )
                    to_create = max(0, req - existing_count)
                    for _ in range(to_create):
                        self.shifts.append(
                            {
                                "id": _new_id("sh"),
                                "templateId": tpl["id"],
                                "shiftCode": code,
                                "title": tpl["name"],
                                "date": target_date,
                                "role": tpl["role"],
                                "startTime": tpl["startTime"],
                                "endTime": tpl["endTime"],
                                "employeeId": None,
                                "notes": "",
                            }
                        )
                        created_count += 1
            return {
                "createdCount": created_count,
                "state": self.get_state(ws),
            }

    def clear_week_assignments(self, week_start_str: str | None = None) -> dict:
        with self._lock:
            ws = (
                monday_of_week(parse_date(week_start_str)).isoformat()
                if week_start_str
                else self._base_monday().isoformat()
            )
            date_set = set(week_dates(ws))
            cleared = 0
            for s in self.shifts:
                if s["date"] in date_set and s.get("employeeId") is not None:
                    s["employeeId"] = None
                    cleared += 1
            return {
                "clearedCount": cleared,
                "state": self.get_state(ws),
            }

    def update_settings(self, payload: dict) -> dict:
        data = validate_settings_payload(payload)
        with self._lock:
            # If user manually changed rotationCycle without explicitly keeping autoScaleCycle on, switch to manual
            if "rotationCycle" in data and "autoScaleCycle" not in data:
                data["autoScaleCycle"] = False
            self.settings.update(data)
            if self.settings.get("autoScaleCycle", True):
                normalize_unique_offsets(self.employees)
                self._sync_dynamic_rotation()
            return copy.deepcopy(self.settings)

    def export_csv(self, week_start_str: str | None = None) -> tuple[str, str]:
        with self._lock:
            ws = (
                monday_of_week(parse_date(week_start_str)).isoformat()
                if week_start_str
                else self._base_monday().isoformat()
            )
            return ws, export_week_csv(ws, self.shifts, self.employees)

    def export_json(self, week_start_str: str | None = None) -> tuple[str, dict]:
        state = self.get_state(week_start_str)
        return state["weekStart"], state
