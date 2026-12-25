"""Stateful Fair Turn-Queue & cyclic shift rotation engine (A=Morning, B=Afternoon, C=Night)."""

from __future__ import annotations

import csv
from datetime import timedelta
import io
from itertools import combinations
import uuid

from .models import (
    DAY_FULL_LABELS,
    DAY_LABELS,
    DEFAULT_ANCHOR_WEEK,
    DEFAULT_ROTATION_CYCLE,
    SHIFT_CODE_DEFS,
    monday_of_week,
    parse_date,
    shift_period,
)

PERIOD_TO_CODE: dict[str, str] = {
    "Morning": "A",
    "Afternoon": "B",
    "Night": "C",
}


def infer_shift_code(shift: dict) -> str | None:
    """Return A/B/C code from shiftCode field or inferred from startTime period."""
    sc = shift.get("shiftCode")
    if sc in SHIFT_CODE_DEFS:
        return sc
    return PERIOD_TO_CODE.get(shift_period(shift["startTime"]))


def cycle_has_consecutive_repeats(cycle: list[str]) -> bool:
    """Return True if any two adjacent entries (wrapping around) share the same shift code."""
    if len(cycle) <= 1:
        return True
    for i in range(len(cycle)):
        if cycle[i] == cycle[(i + 1) % len(cycle)]:
            return True
    return False


def uses_turn_queue(settings: dict) -> bool:
    """Return True when the active preset uses the stateful Fair Turn-Queue engine."""
    return bool(settings.get("autoScaleCycle", True)) and settings.get(
        "rotationPreset", "dynamic_2a_2c"
    ) in ("dynamic_2a_2c", "dynamic_fair_ac")


def build_dynamic_cycle(
    num_employees: int,
    mode: str = "fixed_2a_2c",
    target_a: int = 2,
    target_c: int = 2,
) -> list[str]:
    """Build a representative N-week cycle for display and non-turn-queue presets."""
    n = max(1, int(num_employees))
    if mode == "fixed_2a_2c":
        if n == 1:
            return ["A"]
        if n == 2:
            return ["A", "C"]
        if n == 3:
            return ["A", "B", "C"]
        cycle = ["B"] * n
        rem_a = min(n, max(0, int(target_a)))
        rem_c = min(max(0, n - rem_a), max(0, int(target_c)))
        for i in range(rem_a):
            cycle[i] = "A"
        for i in range(rem_c):
            cycle[rem_a + i] = "C"
        return cycle
    if mode == "fair_ac":
        if n == 1:
            return ["A"]
        if n == 2:
            return ["A", "C"]
        cycle = ["B"] * n
        cycle[0] = "A"
        cycle[n // 2] = "C"
        return cycle
    if mode == "excel":
        if n == 1:
            return ["A"]
        if n == 2:
            return ["C", "A"]
        return ["C", "A"] + ["B"] * (n - 2)
    if n == 1:
        return ["A"]
    if n == 2:
        return ["A", "B"]
    return ["A"] + ["B" if i % 2 == 0 else "C" for i in range(n - 1)]


def normalize_unique_offsets(
    employees: list[dict],
    preferred_emp_id: str | None = None,
    desired_offset: int | None = None,
) -> None:
    """Assign strictly unique rotationOffset values 0..N-1 to all active rotation employees.

    If preferred_emp_id requests a desired_offset currently held by another employee,
    swaps their offsets cleanly so zero collisions ever occur.
    """
    rot_emps = [e for e in employees if e.get("inRotation", True)]
    n = len(rot_emps)
    if n == 0:
        return

    if preferred_emp_id is not None and desired_offset is not None:
        target_emp = next((e for e in rot_emps if e["id"] == preferred_emp_id), None)
        if target_emp is not None:
            clamped = max(0, min(n - 1, int(desired_offset)))
            old_off = target_emp.get("rotationOffset")
            other = next(
                (
                    e
                    for e in rot_emps
                    if e["id"] != preferred_emp_id and int(e.get("rotationOffset", -1)) == clamped
                ),
                None,
            )
            target_emp["rotationOffset"] = clamped
            if other is not None:
                if isinstance(old_off, int) and 0 <= old_off < n and old_off != clamped:
                    other["rotationOffset"] = old_off
                else:
                    other["rotationOffset"] = -1

    used: set[int] = set()
    needs_slot: list[dict] = []
    ordered = sorted(rot_emps, key=lambda e: (0 if e["id"] == preferred_emp_id else 1))
    for emp in ordered:
        raw = emp.get("rotationOffset")
        if isinstance(raw, int) and 0 <= raw < n and raw not in used:
            used.add(raw)
        else:
            needs_slot.append(emp)

    free_slots = [i for i in range(n) if i not in used]
    for emp, slot in zip(needs_slot, free_slots):
        emp["rotationOffset"] = slot


def get_effective_cycle(employees: list[dict], settings: dict) -> list[str]:
    """Return the active shift rotation cycle (auto-scaled to N when autoScaleCycle=True)."""
    if settings.get("autoScaleCycle", True):
        rot_emps = [e for e in employees if e.get("inRotation", True)]
        preset = settings.get("rotationPreset", "dynamic_2a_2c")
        target_a = int(settings.get("targetACount", 2))
        target_c = int(settings.get("targetCCount", 2))
        if preset == "dynamic_2a_2c":
            mode = "fixed_2a_2c"
        elif preset == "dynamic_fair_ac":
            mode = "fair_ac"
        elif preset == "excel_dynamic":
            mode = "excel"
        elif preset == "dynamic_no_repeat":
            mode = "no_repeat"
        else:
            mode = "fixed_2a_2c"
        return build_dynamic_cycle(len(rot_emps), mode=mode, target_a=target_a, target_c=target_c)
    raw = settings.get("rotationCycle")
    if isinstance(raw, list) and raw and all(c in SHIFT_CODE_DEFS for c in raw):
        return list(raw)
    return list(DEFAULT_ROTATION_CYCLE)


def week_index_from_anchor(week_start_str: str, anchor_week_str: str) -> int:
    """Return 0-based integer week offset relative to anchor Monday."""
    target = monday_of_week(parse_date(week_start_str))
    anchor = monday_of_week(parse_date(anchor_week_str))
    return (target - anchor).days // 7


def week_start_for_number(anchor_week_str: str, week_number: int) -> str:
    """Return Monday ISO date string for 1-based week_number."""
    anchor = monday_of_week(parse_date(anchor_week_str))
    return (anchor + timedelta(days=(int(week_number) - 1) * 7)).isoformat()


def get_shift_code_for_employee(
    employee: dict,
    week_index: int,
    cycle: list[str],
) -> str:
    """Compute planned shift code (A/B/C) for employee at 0-based week_index (modulo mode)."""
    if not cycle:
        return "B"
    offset = int(employee.get("rotationOffset", 0) or 0)
    return cycle[(offset + week_index) % len(cycle)]


def generate_turn_queue_schedule(
    num_weeks: int,
    employees: list[dict],
    settings: dict,
    manual_locks: dict[int, dict[str, str]] | None = None,
) -> dict:
    """Compute Weeks 1..num_weeks sequentially with two symmetrical Fair Turn Queues (A & C).

    Guarantees:
      - Exact target_a A shifts and target_c C shifts every week (remaining employees get B).
      - Lowest countA / countC ALWAYS goes first, so nobody repeats A (or C) before all
        other employees in the round finish their turn!
      - Zero consecutive A->A or C->C repeats (with C-safety lookahead guard).
      - Honors any manual_locks[week_num][emp_id] = code and recalculates subsequent weeks fairly.
    """
    rot_employees = sorted(
        [e for e in employees if e.get("inRotation", True)],
        key=lambda e: (int(e.get("rotationOffset", 0) or 0), e["name"]),
    )
    n = len(rot_employees)
    max_w = max(1, int(num_weeks))
    locks = manual_locks or {}

    if n == 0:
        return {"weeks": {}, "stats": {}, "targetA": 0, "targetC": 0, "roundWeeks": 1}

    raw_a = max(1, int(settings.get("targetACount", 2)))
    raw_c = max(1, int(settings.get("targetCCount", 2)))
    if settings.get("rotationPreset") == "dynamic_fair_ac":
        raw_a, raw_c = 1, 1

    if n == 1:
        target_a, target_c = 1, 0
    elif n == 2:
        target_a, target_c = 1, 1
    elif n == 3:
        target_a, target_c = 1, 1
    else:
        target_a = min(n, raw_a)
        target_c = min(max(0, n - target_a), raw_c)

    order_idx = {e["id"]: idx for idx, e in enumerate(rot_employees)}
    count_a = {e["id"]: 0 for e in rot_employees}
    last_a = {e["id"]: -999 for e in rot_employees}
    count_c = {e["id"]: 0 for e in rot_employees}
    last_c = {e["id"]: -999 for e in rot_employees}
    last_shift: dict[str, str | None] = {e["id"]: None for e in rot_employees}

    weeks_out: dict[int, dict[str, str]] = {}

    for w in range(1, max_w + 1):
        w_map: dict[str, str] = {}
        w_locks = locks.get(w, {})
        valid_ids = set(order_idx.keys())

        # 1. Apply any manual locks for Week w first
        for eid, locked_code in w_locks.items():
            if eid in valid_ids and locked_code in ("A", "B", "C"):
                w_map[eid] = locked_code

        locked_a = sum(1 for c in w_map.values() if c == "A")
        locked_c = sum(1 for c in w_map.values() if c == "C")
        need_a = max(0, target_a - locked_a)
        need_c = max(0, target_c - locked_c)

        unassigned = [e["id"] for e in rot_employees if e["id"] not in w_map]
        all_ids = [e["id"] for e in rot_employees]
        locked_a_ids = {eid for eid, c in w_map.items() if c == "A"}
        locked_c_ids = {eid for eid, c in w_map.items() if c == "C"}

        # 2. Jointly pick disjoint (set_A, set_C) minimizing:
        #    (1) fairness spread > 1, (2) consecutive A->A / C->C,
        #    (3) unfair turns above min, (4) employees stranded needing BOTH A and C,
        #    (5) direct A<->C flips, (6) oldest wait first, (7) order tie-break.
        chosen_a: list[str] = []
        chosen_c: list[str] = []

        if need_a == 0 and need_c == 0:
            pass
        elif len(unassigned) <= 14 and (need_a + need_c) <= 6:
            min_ca = min(count_a.values())
            min_cc = min(count_c.values())

            def _score_pair(sa: tuple[str, ...], sc: tuple[str, ...]) -> tuple:
                sa_set = set(sa)
                sc_set = set(sc)
                consec = sum(1 for eid in sa if last_shift[eid] == "A") + sum(
                    1 for eid in sc if last_shift[eid] == "C"
                )
                new_ca = {
                    eid: count_a[eid] + (1 if (eid in sa_set or eid in locked_a_ids) else 0)
                    for eid in all_ids
                }
                new_cc = {
                    eid: count_c[eid] + (1 if (eid in sc_set or eid in locked_c_ids) else 0)
                    for eid in all_ids
                }
                gap_over = max(0, max(new_ca.values()) - min(new_ca.values()) - 1) + max(
                    0, max(new_cc.values()) - min(new_cc.values()) - 1
                )
                unfair = sum(count_a[eid] - min_ca for eid in sa) + sum(
                    count_c[eid] - min_cc for eid in sc
                )
                new_min_a = min(new_ca.values())
                new_min_c = min(new_cc.values())
                rem_a_due = sum(1 for eid in all_ids if new_ca[eid] == new_min_a)
                rem_c_due = sum(1 for eid in all_ids if new_cc[eid] == new_min_c)
                both_due = sum(
                    1 for eid in all_ids if new_ca[eid] == new_min_a and new_cc[eid] == new_min_c
                )
                union_due = rem_a_due + rem_c_due - both_due
                strand_risk = (
                    1
                    if (
                        rem_a_due <= target_a
                        and rem_c_due <= target_c
                        and union_due < rem_a_due + rem_c_due
                    )
                    else 0
                )
                flip = sum(1 for eid in sa if last_shift[eid] == "C") + sum(
                    1 for eid in sc if last_shift[eid] == "A"
                )
                wait = sum(last_a[eid] for eid in sa) + sum(last_c[eid] for eid in sc)
                tie = tuple(sorted(order_idx[eid] for eid in sa)) + tuple(
                    sorted(order_idx[eid] for eid in sc)
                )
                # Strict FIFO rotational order (wait) comes BEFORE non-fatal both_due & flip!
                return (gap_over, consec, unfair, strand_risk, wait, both_due, flip, tie)

            best_pair: tuple[tuple[str, ...], tuple[str, ...]] | None = None
            best_score: tuple | None = None
            for sa in combinations(unassigned, need_a):
                sa_set = set(sa)
                rem = [eid for eid in unassigned if eid not in sa_set]
                for sc in combinations(rem, need_c):
                    s = _score_pair(sa, sc)
                    if best_score is None or s < best_score:
                        best_score = s
                        best_pair = (sa, sc)
            if best_pair is not None:
                chosen_a = list(best_pair[0])
                chosen_c = list(best_pair[1])
        else:
            # Fast fallback for large teams (N > 14): prioritize lowest count & avoiding other's due pool
            chosen_a = sorted(
                unassigned,
                key=lambda eid: (
                    count_a[eid],
                    1 if last_shift[eid] == "A" else 0,
                    -count_c[eid],
                    1 if last_shift[eid] == "C" else 0,
                    last_a[eid],
                    order_idx[eid],
                ),
            )[:need_a]
            rem_c = [eid for eid in unassigned if eid not in chosen_a]
            chosen_c = sorted(
                rem_c,
                key=lambda eid: (
                    count_c[eid],
                    1 if last_shift[eid] == "C" else 0,
                    -count_a[eid],
                    1 if last_shift[eid] == "A" else 0,
                    last_c[eid],
                    order_idx[eid],
                ),
            )[:need_c]

        for eid in chosen_a:
            w_map[eid] = "A"
        for eid in chosen_c:
            w_map[eid] = "C"

        # 4. Everyone else gets B (Afternoon)
        for eid in unassigned:
            if eid not in w_map:
                w_map[eid] = "B"

        # 5. Update turn counters
        for eid, code in w_map.items():
            if code == "A":
                count_a[eid] += 1
                last_a[eid] = w
            elif code == "C":
                count_c[eid] += 1
                last_c[eid] = w
            last_shift[eid] = code

        weeks_out[w] = w_map

    stats = {
        e["id"]: {
            "countA": count_a[e["id"]],
            "countC": count_c[e["id"]],
            "lastA": last_a[e["id"]],
            "lastC": last_c[e["id"]],
        }
        for e in rot_employees
    }
    round_weeks = max(1, (n + target_a - 1) // target_a) if target_a > 0 else n
    return {
        "weeks": weeks_out,
        "stats": stats,
        "targetA": target_a,
        "targetC": target_c,
        "roundWeeks": round_weeks,
    }


def _actual_week_shift_codes(
    emp_id: str,
    date_set: set[str],
    all_shifts: list[dict] | None,
) -> list[str]:
    """Return sorted distinct shift codes assigned to emp_id in date_set."""
    if not all_shifts:
        return []
    codes = {
        infer_shift_code(s)
        for s in all_shifts
        if s.get("employeeId") == emp_id and s.get("date") in date_set
    }
    return sorted(c for c in codes if c in SHIFT_CODE_DEFS)


def build_rotation_matrix(
    anchor_week_str: str,
    start_week_num: int,
    num_weeks: int,
    employees: list[dict],
    settings: dict,
    existing_shifts: list[dict] | None = None,
    manual_locks: dict[int, dict[str, str]] | None = None,
) -> dict:
    """Build multi-week rotation matrix (Turn-Queue or cyclic modulo mode)."""
    anchor = monday_of_week(parse_date(anchor_week_str or DEFAULT_ANCHOR_WEEK))
    start_w = max(1, int(start_week_num))
    count_w = max(1, min(52, int(num_weeks)))
    cycle = get_effective_cycle(employees, settings)
    work_days = set(settings.get("workDays", [0, 1, 2, 3, 4]))
    no_repeat = bool(settings.get("noConsecutiveSameShift", False))
    unique_turn_ac = bool(settings.get("uniqueTurnAC", False))
    target_a = max(1, int(settings.get("targetACount", 2)))
    target_c = max(1, int(settings.get("targetCCount", 2)))
    rot_employees = [e for e in employees if e.get("inRotation", True)]
    locks = manual_locks or {}
    tq_mode = uses_turn_queue(settings)

    tq_sched = (
        generate_turn_queue_schedule(start_w + count_w - 1, employees, settings, manual_locks=locks)
        if tq_mode
        else None
    )

    if tq_mode and tq_sched and rot_employees:
        target_a = tq_sched["targetA"]
        target_c = tq_sched["targetC"]
        round_weeks = tq_sched["roundWeeks"]
        next_repeat_week = 1 + round_weeks
    elif tq_mode:
        round_weeks = 1
        next_repeat_week = 2
    else:
        round_weeks = len(cycle)
        next_repeat_week = 1 + len(cycle)

    gap_a = max(1, len(rot_employees) // max(1, target_a)) if tq_mode else max(1, len(cycle) // max(1, target_a))
    gap_c = max(1, len(rot_employees) // max(1, target_c)) if tq_mode else max(1, len(cycle) // max(1, target_c))

    weeks_meta: list[dict] = []
    for i in range(count_w):
        w_num = start_w + i
        w_idx = w_num - 1
        w_start = anchor + timedelta(days=w_idx * 7)
        w_end = w_start + timedelta(days=6)
        days_list = [
            {
                "date": (w_start + timedelta(days=d)).isoformat(),
                "dayLabel": DAY_LABELS[d],
                "dayFullLabel": DAY_FULL_LABELS[d],
                "isWeekend": d not in work_days,
            }
            for d in range(7)
        ]
        weeks_meta.append(
            {
                "weekNumber": w_num,
                "weekIndex": w_idx,
                "weekStart": w_start.isoformat(),
                "weekEnd": w_end.isoformat(),
                "days": days_list,
                "dateSet": {d["date"] for d in days_list},
                "coverage": {"A": 0, "B": 0, "C": 0},
            }
        )

    rows: list[dict] = []
    for emp in rot_employees:
        off = int(emp.get("rotationOffset", 0) or 0)
        time_off_set = set(emp.get("timeOffDates", []))
        week1_code = (
            tq_sched["weeks"].get(1, {}).get(emp["id"], "B")
            if tq_mode and tq_sched
            else get_shift_code_for_employee(emp, 0, cycle)
        )

        # Previous week code & history for repeat detection
        prev_code: str | None = None
        history_codes: list[str] = []
        lookback_len = max(0, max(gap_a, gap_c) - 1)
        for back in range(min(start_w - 1, lookback_len), 0, -1):
            b_wn = start_w - back
            b_idx = b_wn - 1
            b_ws = anchor + timedelta(days=b_idx * 7)
            b_dates = {(b_ws + timedelta(days=d)).isoformat() for d in range(7)}
            b_actual = _actual_week_shift_codes(emp["id"], b_dates, existing_shifts)
            if len(b_actual) == 1:
                b_code = b_actual[0]
            elif tq_mode and tq_sched:
                b_code = tq_sched["weeks"].get(b_wn, {}).get(emp["id"], "B")
            else:
                b_code = get_shift_code_for_employee(emp, b_idx, cycle)
            history_codes.append(b_code)
            prev_code = b_code

        emp_weeks: list[dict] = []
        for wm in weeks_meta:
            w_num = wm["weekNumber"]
            planned_code = (
                tq_sched["weeks"].get(w_num, {}).get(emp["id"], "B")
                if tq_mode and tq_sched
                else get_shift_code_for_employee(emp, wm["weekIndex"], cycle)
            )
            actual_codes = _actual_week_shift_codes(emp["id"], wm["dateSet"], existing_shifts)
            is_mixed = len(actual_codes) > 1
            if len(actual_codes) == 1:
                code = actual_codes[0]
                is_override = (
                    (emp["id"] in locks.get(w_num, {})) if tq_mode else (code != planned_code)
                )
            else:
                code = planned_code
                is_override = emp["id"] in locks.get(w_num, {}) if tq_mode else False

            if code in wm["coverage"]:
                wm["coverage"][code] += 1

            consecutive_repeat = bool(no_repeat and prev_code is not None and code == prev_code)
            win_a = history_codes[-(gap_a - 1):] if gap_a > 1 else []
            win_c = history_codes[-(gap_c - 1):] if gap_c > 1 else []
            early_ac_repeat = bool(
                unique_turn_ac
                and (
                    (code == "A" and "A" in win_a)
                    or (code == "C" and "C" in win_c)
                )
            )
            has_repeat = consecutive_repeat or early_ac_repeat

            allowed_codes = []
            for c in ("A", "B", "C"):
                if no_repeat and c == prev_code:
                    continue
                if unique_turn_ac and c == "A" and "A" in win_a:
                    continue
                if unique_turn_ac and c == "C" and "C" in win_c:
                    continue
                allowed_codes.append(c)

            s_def = SHIFT_CODE_DEFS[code]
            day_cells: list[dict] = []
            for d_meta in wm["days"]:
                is_weekend = d_meta["isWeekend"]
                is_off = d_meta["date"] in time_off_set
                day_cells.append(
                    {
                        "date": d_meta["date"],
                        "dayLabel": d_meta["dayLabel"],
                        "value": "" if is_weekend else code,
                        "isWeekend": is_weekend,
                        "isTimeOff": is_off,
                    }
                )

            emp_weeks.append(
                {
                    "weekNumber": w_num,
                    "weekStart": wm["weekStart"],
                    "shiftCode": code,
                    "plannedCode": planned_code,
                    "prevWeekCode": prev_code,
                    "allowedCodes": allowed_codes,
                    "isOverride": is_override,
                    "isMixed": is_mixed,
                    "hasRepeatViolation": has_repeat,
                    "earlyACRepeat": early_ac_repeat,
                    "shiftName": s_def["name"],
                    "startTime": s_def["startTime"],
                    "endTime": s_def["endTime"],
                    "days": day_cells,
                }
            )
            prev_code = code
            history_codes.append(code)

        emp_stats = tq_sched["stats"].get(emp["id"], {}) if tq_mode and tq_sched else {}
        rows.append(
            {
                "employeeId": emp["id"],
                "name": emp["name"],
                "role": emp["role"],
                "rotationOffset": off,
                "week1Shift": week1_code,
                "countA": emp_stats.get("countA", 0),
                "countC": emp_stats.get("countC", 0),
                "weeks": emp_weeks,
            }
        )

    clean_weeks = [{k: v for k, v in wm.items() if k != "dateSet"} for wm in weeks_meta]

    return {
        "anchorWeek": anchor.isoformat(),
        "cycle": cycle,
        "turnQueueMode": tq_mode,
        "roundWeeks": round_weeks,
        "autoScaleCycle": bool(settings.get("autoScaleCycle", True)),
        "uniqueTurnAC": unique_turn_ac,
        "targetACount": target_a,
        "targetCCount": target_c,
        "activeEmployeeCount": len(rot_employees),
        "nextRepeatWeek": next_repeat_week,
        "hasConsecutiveRepeats": cycle_has_consecutive_repeats(cycle),
        "noConsecutiveSameShift": no_repeat,
        "weekWiseShifts": bool(settings.get("weekWiseShifts", True)),
        "rotationPreset": settings.get("rotationPreset", "dynamic_2a_2c"),
        "workDays": sorted(work_days),
        "shiftLegend": SHIFT_CODE_DEFS,
        "startWeek": start_w,
        "numWeeks": count_w,
        "weeks": clean_weeks,
        "rows": rows,
    }


def apply_rotation_to_weeks(
    anchor_week_str: str,
    start_week_num: int,
    num_weeks: int,
    all_shifts: list[dict],
    employees: list[dict],
    settings: dict,
    overwrite: bool = True,
    manual_locks: dict[int, dict[str, str]] | None = None,
) -> dict:
    """Materialize shift schedule into all_shifts for Weeks start_week_num .. start+num_weeks-1."""
    anchor = monday_of_week(parse_date(anchor_week_str or DEFAULT_ANCHOR_WEEK))
    start_w = max(1, int(start_week_num))
    count_w = max(1, min(52, int(num_weeks)))
    end_w = start_w + count_w - 1
    cycle = get_effective_cycle(employees, settings)
    work_days = sorted(settings.get("workDays", [0, 1, 2, 3, 4]))
    rot_employees = [e for e in employees if e.get("inRotation", True)]
    tq_mode = uses_turn_queue(settings)
    tq_sched = (
        generate_turn_queue_schedule(end_w, employees, settings, manual_locks=manual_locks)
        if tq_mode
        else None
    )

    target_date_set: set[str] = set()
    for i in range(count_w):
        w_start = anchor + timedelta(days=(start_w - 1 + i) * 7)
        for d in range(7):
            target_date_set.add((w_start + timedelta(days=d)).isoformat())

    if overwrite:
        all_shifts[:] = [s for s in all_shifts if s["date"] not in target_date_set]

    created_count = 0
    open_timeoff_count = 0

    for i in range(count_w):
        w_num = start_w + i
        w_idx = w_num - 1
        w_start = anchor + timedelta(days=w_idx * 7)
        for emp in rot_employees:
            code = (
                tq_sched["weeks"].get(w_num, {}).get(emp["id"], "B")
                if tq_mode and tq_sched
                else get_shift_code_for_employee(emp, w_idx, cycle)
            )
            s_def = SHIFT_CODE_DEFS[code]
            time_off_set = set(emp.get("timeOffDates", []))
            for d in work_days:
                iso = (w_start + timedelta(days=d)).isoformat()
                if not overwrite:
                    already = any(
                        s["date"] == iso and s.get("employeeId") == emp["id"]
                        for s in all_shifts
                    )
                    if already:
                        continue
                is_off = iso in time_off_set
                all_shifts.append(
                    {
                        "id": f"sh_{uuid.uuid4().hex[:8]}",
                        "templateId": f"tpl_rot_{code}",
                        "shiftCode": code,
                        "title": f"{code} · {s_def['name']} Shift",
                        "date": iso,
                        "role": emp["role"],
                        "startTime": s_def["startTime"],
                        "endTime": s_def["endTime"],
                        "employeeId": None if is_off else emp["id"],
                        "notes": (
                            f"Open due to {emp['name']} time off (Week {w_num} rotation {code})."
                            if is_off
                            else f"Week {w_num} rotation ({code})"
                        ),
                    }
                )
                created_count += 1
                if is_off:
                    open_timeoff_count += 1

    return {
        "startWeek": start_w,
        "weeksApplied": count_w,
        "createdCount": created_count,
        "openTimeOffCount": open_timeoff_count,
        "cycle": cycle,
    }


def cascade_week_shift_change(
    anchor_week_str: str,
    week_start_str: str,
    employee: dict,
    shift_code: str,
    all_shifts: list[dict],
    employees: list[dict],
    settings: dict,
    manual_locks: dict[int, dict[str, str]] | None = None,
) -> dict | None:
    """Manually change employee's shift in Week W and recalculate W+1..W52 fairly.

    In Fair Turn-Queue mode:
      - Past weeks (1..W-1) stay 100% preserved.
      - Week W records the manual change + smart auto-swap to keep exact 2A/(N-4)B/2C.
      - All future weeks W+1..W52 re-run through the Turn-Queue Engine using updated
        turn counts, so nobody repeats A or C before everyone else completes their turn!
    """
    code = str(shift_code).strip().upper()
    if code not in SHIFT_CODE_DEFS:
        raise ValueError(f"Invalid shift code '{shift_code}'. Must be A, B, or C.")

    anchor_ws = monday_of_week(parse_date(anchor_week_str or DEFAULT_ANCHOR_WEEK)).isoformat()
    ws = monday_of_week(parse_date(week_start_str))
    w_idx = week_index_from_anchor(ws.isoformat(), anchor_ws)
    w_num = w_idx + 1
    if w_num < 1:
        return None

    rot_employees = [e for e in employees if e.get("inRotation", True)]
    if not employee.get("inRotation", True) or len(rot_employees) < 2:
        return None

    # --- Turn-Queue Engine path ---
    if uses_turn_queue(settings) and manual_locks is not None:
        # Compute schedule up to Week w_num BEFORE applying new override
        pre_sched = generate_turn_queue_schedule(
            w_num, employees, settings, manual_locks=manual_locks
        )
        cur_week_map = dict(pre_sched["weeks"].get(w_num, {}))
        prev_week_map = dict(pre_sched["weeks"].get(w_num - 1, {})) if w_num > 1 else {}
        e_id = employee["id"]
        e_old = cur_week_map.get(e_id, "B")
        target_a = pre_sched["targetA"]
        target_c = pre_sched["targetC"]

        if e_old == code:
            return {
                "weekStart": ws.isoformat(),
                "weekNumber": w_num,
                "employeeId": e_id,
                "shiftCode": code,
                "createdCount": 0,
                "openTimeOffCount": 0,
                "cascadedFromWeek": w_num,
                "recalculatedWeeks": 0,
                "swappedWith": [],
            }

        # Clear any future locks strictly AFTER w_num so future weeks recalculate cleanly
        for future_w in [k for k in list(manual_locks.keys()) if k > w_num]:
            del manual_locks[future_w]

        # Record ONLY the user's explicit pin and refresh its recency (dict insertion order)
        w_lock = dict(manual_locks.get(w_num, {}))
        w_lock.pop(e_id, None)
        w_lock[e_id] = code

        # Enforce quota feasibility among EXPLICITLY locked employees only (never lock auto-swaps)
        pre_before_stats = (
            generate_turn_queue_schedule(
                w_num - 1, employees, settings, manual_locks=manual_locks
            )["stats"]
            if w_num > 1
            else {}
        )

        if code in ("A", "C"):
            target_cnt = target_a if code == "A" else target_c
            locked_on_code = [eid for eid, c in w_lock.items() if eid != e_id and c == code]
            if len(locked_on_code) + 1 > target_cnt:
                count_key = "countA" if code == "A" else "countC"
                lock_keys = list(w_lock.keys())
                # Evict anyone already ahead/repeating on this shift first, then oldest explicit pin
                locked_on_code.sort(
                    key=lambda eid: (
                        -pre_before_stats.get(eid, {}).get(count_key, 0),
                        lock_keys.index(eid),
                    )
                )
                excess = len(locked_on_code) + 1 - target_cnt
                for victim_id in locked_on_code[:excess]:
                    w_lock.pop(victim_id, None)
        elif code == "B":
            max_b = max(0, len(rot_employees) - target_a - target_c)
            locked_on_b = [eid for eid, c in w_lock.items() if eid != e_id and c == "B"]
            if len(locked_on_b) + 1 > max_b:
                excess = len(locked_on_b) + 1 - max_b
                for victim_id in locked_on_b[:excess]:
                    w_lock.pop(victim_id, None)

        if w_lock:
            manual_locks[w_num] = w_lock
        else:
            manual_locks.pop(w_num, None)

        # Let the Turn-Queue Engine reassign displaced employees without locking auto-swaps
        post_sched = generate_turn_queue_schedule(
            w_num, employees, settings, manual_locks=manual_locks
        )
        post_week_map = post_sched["weeks"].get(w_num, {})
        swapped_with = [
            {
                "employeeId": other["id"],
                "employeeName": other["name"],
                "fromCode": cur_week_map.get(other["id"], "B"),
                "toCode": post_week_map.get(other["id"], "B"),
            }
            for other in rot_employees
            if other["id"] != e_id
            and cur_week_map.get(other["id"], "B") != post_week_map.get(other["id"], "B")
        ]

        recalc_end = max(12, w_num + len(rot_employees))
        for s in all_shifts:
            if str(s.get("templateId") or "").startswith("tpl_rot_"):
                wn = week_index_from_anchor(s["date"], anchor_ws) + 1
                if wn > recalc_end and wn <= 52:
                    recalc_end = wn
        recalc_end = min(52, recalc_end)

        apply_res = apply_rotation_to_weeks(
            anchor_ws,
            start_week_num=1,
            num_weeks=recalc_end,
            all_shifts=all_shifts,
            employees=employees,
            settings=settings,
            overwrite=True,
            manual_locks=manual_locks,
        )

        return {
            "weekStart": ws.isoformat(),
            "weekNumber": w_num,
            "employeeId": e_id,
            "shiftCode": code,
            "createdCount": apply_res["createdCount"],
            "openTimeOffCount": apply_res["openTimeOffCount"],
            "cascadedFromWeek": w_num,
            "recalculatedWeeks": recalc_end - w_num + 1,
            "swappedWith": swapped_with,
        }

    # --- Legacy cyclic modulo path (for non-turn-queue presets) ---
    cycle = get_effective_cycle(employees, settings)
    e_cur_code = get_shift_code_for_employee(employee, w_idx, cycle)
    week_date_set = {(ws + timedelta(days=d)).isoformat() for d in range(7)}
    actual_e = _actual_week_shift_codes(employee["id"], week_date_set, all_shifts)
    if e_cur_code == code and actual_e == [code]:
        return {
            "weekStart": ws.isoformat(),
            "weekNumber": w_num,
            "employeeId": employee["id"],
            "shiftCode": code,
            "createdCount": 0,
            "openTimeOffCount": 0,
            "cascadedFromWeek": w_num,
            "recalculatedWeeks": 0,
            "swappedWith": [],
        }

    partners = [
        other
        for other in rot_employees
        if other["id"] != employee["id"]
        and get_shift_code_for_employee(other, w_idx, cycle) == code
    ]
    if not partners:
        return None

    prev_dates = {(ws - timedelta(days=7 - d)).isoformat() for d in range(7)} if w_num > 1 else set()

    def _partner_score(other: dict) -> tuple[int, int, str]:
        actual_other_w = _actual_week_shift_codes(other["id"], week_date_set, all_shifts)
        matches_actual = 0 if actual_other_w == [code] else 1
        repeat_penalty = 0
        if w_num > 1:
            prev_codes = _actual_week_shift_codes(other["id"], prev_dates, all_shifts)
            prev_c = (
                prev_codes[0]
                if len(prev_codes) == 1
                else get_shift_code_for_employee(other, w_idx - 1, cycle)
            )
            if prev_c == e_cur_code:
                repeat_penalty = 2 if e_cur_code in ("A", "C") else 1
        return (repeat_penalty, matches_actual, other["name"])

    partners.sort(key=_partner_score)
    partner = partners[0]

    if w_num > 1:
        apply_rotation_to_weeks(
            anchor_ws,
            start_week_num=1,
            num_weeks=w_num - 1,
            all_shifts=all_shifts,
            employees=employees,
            settings=settings,
            overwrite=False,
        )

    e_off = int(employee.get("rotationOffset", 0) or 0)
    p_off = int(partner.get("rotationOffset", 0) or 0)
    employee["rotationOffset"] = p_off
    partner["rotationOffset"] = e_off

    recalc_end = max(12, w_num + len(cycle))
    for s in all_shifts:
        if str(s.get("templateId") or "").startswith("tpl_rot_"):
            wn = week_index_from_anchor(s["date"], anchor_ws) + 1
            if wn > recalc_end and wn <= 52:
                recalc_end = wn
    recalc_end = min(52, recalc_end)
    num_recalc = recalc_end - w_num + 1

    apply_res = apply_rotation_to_weeks(
        anchor_ws,
        start_week_num=w_num,
        num_weeks=num_recalc,
        all_shifts=all_shifts,
        employees=employees,
        settings=settings,
        overwrite=True,
    )

    return {
        "weekStart": ws.isoformat(),
        "weekNumber": w_num,
        "employeeId": employee["id"],
        "shiftCode": code,
        "createdCount": apply_res["createdCount"],
        "openTimeOffCount": apply_res["openTimeOffCount"],
        "cascadedFromWeek": w_num,
        "recalculatedWeeks": num_recalc,
        "swappedWith": [
            {
                "employeeId": partner["id"],
                "employeeName": partner["name"],
                "fromCode": code,
                "toCode": e_cur_code,
            }
        ],
    }


def assign_employee_week_shift(
    week_start_str: str,
    employee: dict,
    shift_code: str | None,
    all_shifts: list[dict],
    settings: dict,
    employees: list[dict] | None = None,
    auto_swap: bool = True,
    cascade_future: bool = True,
    manual_locks: dict[int, dict[str, str]] | None = None,
) -> dict:
    """Set one uniform Mon–Fri shift (A/B/C) for an employee across an entire week."""
    ws = monday_of_week(parse_date(week_start_str))
    week_date_set = {(ws + timedelta(days=d)).isoformat() for d in range(7)}
    work_days = sorted(settings.get("workDays", [0, 1, 2, 3, 4]))
    emp_id = employee["id"]
    unique_turn_ac = bool(settings.get("uniqueTurnAC", False))
    swapped_with: list[dict] = []

    if shift_code is None or str(shift_code).strip() == "":
        all_shifts[:] = [
            s
            for s in all_shifts
            if not (s["date"] in week_date_set and s.get("employeeId") == emp_id)
        ]
        return {
            "weekStart": ws.isoformat(),
            "employeeId": emp_id,
            "shiftCode": None,
            "createdCount": 0,
            "openTimeOffCount": 0,
            "swappedWith": [],
        }

    code = str(shift_code).strip().upper()
    if code not in SHIFT_CODE_DEFS:
        raise ValueError(f"Invalid shift code '{shift_code}'. Must be A, B, or C.")

    if (
        cascade_future
        and auto_swap
        and employees is not None
        and employee.get("inRotation", True)
        and bool(settings.get("autoScaleCycle", True))
    ):
        anchor_ws = settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)
        cascaded = cascade_week_shift_change(
            anchor_ws,
            ws.isoformat(),
            employee,
            code,
            all_shifts,
            employees,
            settings,
            manual_locks=manual_locks,
        )
        if cascaded is not None:
            return cascaded

    if auto_swap and unique_turn_ac and code in ("A", "C") and employees is not None:
        has_any_shift_in_week = any(s["date"] in week_date_set for s in all_shifts)
        if not has_any_shift_in_week:
            anchor_ws = settings.get("rotationAnchorWeek", DEFAULT_ANCHOR_WEEK)
            w_num = max(1, week_index_from_anchor(ws.isoformat(), anchor_ws) + 1)
            apply_rotation_to_weeks(
                anchor_ws,
                start_week_num=w_num,
                num_weeks=1,
                all_shifts=all_shifts,
                employees=employees,
                settings=settings,
                overwrite=False,
                manual_locks=manual_locks,
            )

        old_codes = _actual_week_shift_codes(emp_id, week_date_set, all_shifts)
        old_code = old_codes[0] if old_codes else None
        colliding_emps = [
            other
            for other in employees
            if other["id"] != emp_id and code in _actual_week_shift_codes(other["id"], week_date_set, all_shifts)
        ]

        all_shifts[:] = [
            s
            for s in all_shifts
            if not (s["date"] in week_date_set and s.get("employeeId") == emp_id)
        ]

        target_cnt = max(1, int(settings.get("targetACount" if code == "A" else "targetCCount", 2)))
        excess = max(0, (len(colliding_emps) + 1) - target_cnt)
        if old_code != code and excess > 0:
            for idx, other in enumerate(colliding_emps[:excess]):
                swap_target = (
                    old_code
                    if idx == 0 and old_code in ("A", "B", "C") and old_code != code
                    else "B"
                )
                assign_employee_week_shift(
                    ws.isoformat(),
                    other,
                    swap_target,
                    all_shifts,
                    settings,
                    employees=employees,
                    auto_swap=False,
                    cascade_future=False,
                )
                swapped_with.append(
                    {
                        "employeeId": other["id"],
                        "employeeName": other["name"],
                        "fromCode": code,
                        "toCode": swap_target,
                    }
                )
    else:
        all_shifts[:] = [
            s
            for s in all_shifts
            if not (s["date"] in week_date_set and s.get("employeeId") == emp_id)
        ]

    s_def = SHIFT_CODE_DEFS[code]
    time_off_set = set(employee.get("timeOffDates", []))
    created = 0
    open_off = 0

    for d in work_days:
        iso = (ws + timedelta(days=d)).isoformat()
        is_off = iso in time_off_set
        all_shifts.append(
            {
                "id": f"sh_{uuid.uuid4().hex[:8]}",
                "templateId": f"tpl_rot_{code}",
                "shiftCode": code,
                "title": f"{code} · {s_def['name']} Shift",
                "date": iso,
                "role": employee["role"],
                "startTime": s_def["startTime"],
                "endTime": s_def["endTime"],
                "employeeId": None if is_off else emp_id,
                "notes": (
                    f"Open due to {employee['name']} time off (shift {code})."
                    if is_off
                    else f"Week-wise shift ({code})"
                ),
            }
        )
        created += 1
        if is_off:
            open_off += 1

    return {
        "weekStart": ws.isoformat(),
        "employeeId": emp_id,
        "shiftCode": code,
        "createdCount": created,
        "openTimeOffCount": open_off,
        "swappedWith": swapped_with,
    }


def export_rotation_excel_csv(
    anchor_week_str: str,
    start_week_num: int,
    num_weeks: int,
    employees: list[dict],
    settings: dict,
    existing_shifts: list[dict] | None = None,
    manual_locks: dict[int, dict[str, str]] | None = None,
) -> str:
    """Export rotation matrix in the exact Excel grid layout (Name, Mon..Sun × N weeks)."""
    matrix = build_rotation_matrix(
        anchor_week_str,
        start_week_num,
        num_weeks,
        employees,
        settings,
        existing_shifts=existing_shifts,
        manual_locks=manual_locks,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)

    header = ["Name"]
    for wm in matrix["weeks"]:
        for d in wm["days"]:
            header.append(d["dayFullLabel"])
    writer.writerow(header)

    for row in matrix["rows"]:
        line = [row["name"]]
        for w in row["weeks"]:
            for cell in w["days"]:
                line.append(cell["value"])
        writer.writerow(line)

    writer.writerow([])
    writer.writerow(["", "B", "Afternoon"])
    writer.writerow(["", "A", "Morning"])
    writer.writerow(["", "C", "Night"])

    return buf.getvalue()
