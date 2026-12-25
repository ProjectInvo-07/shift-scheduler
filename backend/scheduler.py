"""Conflict detection, candidate scoring, MRV auto-allocator, and CSV export."""

from __future__ import annotations

import csv
from datetime import timedelta
import io

from .models import (
    DAY_LABELS,
    ROLES,
    monday_of_week,
    parse_date,
    shift_duration_hours,
    shift_interval,
    shift_period,
    week_dates,
)


def _shifts_overlap(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and b_start < a_end


def _rest_gap_hours(a_start, a_end, b_start, b_end) -> float | None:
    """Return gap in hours between two non-overlapping intervals, or None if overlapping."""
    if _shifts_overlap(a_start, a_end, b_start, b_end):
        return None
    if a_end <= b_start:
        return (b_start - a_end).total_seconds() / 3600.0
    return (a_start - b_end).total_seconds() / 3600.0


def analyze_week(
    week_start_str: str,
    all_shifts: list[dict],
    employees: list[dict],
    settings: dict,
) -> dict:
    """Analyze a target week for conflicts, workload, coverage, and cost."""
    start_date = monday_of_week(parse_date(week_start_str))
    dates = [(start_date + timedelta(days=i)).isoformat() for i in range(7)]
    date_set = set(dates)
    context_dates = {
        (start_date - timedelta(days=1)).isoformat(),
        *dates,
        (start_date + timedelta(days=7)).isoformat(),
    }

    min_rest = float(settings.get("minRestHours", 10))
    week_wise_rule = bool(settings.get("weekWiseShifts", True))
    no_repeat_rule = bool(settings.get("noConsecutiveSameShift", True))
    unique_turn_ac = bool(settings.get("uniqueTurnAC", False))
    emp_map = {e["id"]: e for e in employees}

    prev_week_dates = {(start_date - timedelta(days=7 - i)).isoformat() for i in range(7)}
    period_to_code = {"Morning": "A", "Afternoon": "B", "Night": "C"}
    code_to_name = {"A": "Morning", "B": "Afternoon", "C": "Night"}
    rot_team_size = max(1, sum(1 for e in employees if e.get("inRotation", True)))

    week_shifts = [s for s in all_shifts if s["date"] in date_set]
    prev_week_shifts = [s for s in all_shifts if s["date"] in prev_week_dates]
    context_shifts = [s for s in all_shifts if s["date"] in context_dates]

    conflicts: list[dict] = []
    # Map employee_id -> list of (shift, start_dt, end_dt, duration) for context window
    emp_context_intervals: dict[str, list[tuple[dict, object, object, float]]] = {}

    emp_hours: dict[str, float] = {e["id"]: 0.0 for e in employees}
    emp_count: dict[str, int] = {e["id"]: 0 for e in employees}

    for s in context_shifts:
        emp_id = s.get("employeeId")
        if not emp_id or emp_id not in emp_map:
            continue
        start_dt, end_dt = shift_interval(s)
        dur = round((end_dt - start_dt).total_seconds() / 3600.0, 2)
        emp_context_intervals.setdefault(emp_id, []).append((s, start_dt, end_dt, dur))

    # Per-shift checks for target week shifts
    for s in week_shifts:
        emp_id = s.get("employeeId")
        dur = shift_duration_hours(s)
        if not emp_id or emp_id not in emp_map:
            conflicts.append(
                {
                    "type": "UNASSIGNED",
                    "severity": "info",
                    "shiftId": s["id"],
                    "shiftIds": [s["id"]],
                    "employeeId": None,
                    "date": s["date"],
                    "message": f"Open shift: {s['title']} ({s['role']}, {s['startTime']}–{s['endTime']}).",
                }
            )
            continue

        emp = emp_map[emp_id]
        emp_hours[emp_id] = round(emp_hours[emp_id] + dur, 2)
        emp_count[emp_id] += 1

        if emp["role"] != s["role"]:
            conflicts.append(
                {
                    "type": "ROLE_MISMATCH",
                    "severity": "error",
                    "shiftId": s["id"],
                    "shiftIds": [s["id"]],
                    "employeeId": emp_id,
                    "date": s["date"],
                    "message": f"{emp['name']} ({emp['role']}) is assigned to a {s['role']} shift on {s['date']}.",
                }
            )

        if s["date"] in emp.get("timeOffDates", []):
            conflicts.append(
                {
                    "type": "TIME_OFF",
                    "severity": "error",
                    "shiftId": s["id"],
                    "shiftIds": [s["id"]],
                    "employeeId": emp_id,
                    "date": s["date"],
                    "message": f"{emp['name']} has time off requested on {s['date']}.",
                }
            )

        weekday_key = str(parse_date(s["date"]).weekday())
        period = shift_period(s["startTime"])
        allowed_periods = emp.get("availability", {}).get(weekday_key, [])
        if period not in allowed_periods:
            day_label = DAY_LABELS[int(weekday_key)]
            conflicts.append(
                {
                    "type": "UNAVAILABLE",
                    "severity": "error",
                    "shiftId": s["id"],
                    "shiftIds": [s["id"]],
                    "employeeId": emp_id,
                    "date": s["date"],
                    "message": f"{emp['name']} is unavailable for {period} shifts on {day_label} ({s['date']}).",
                }
            )

    # Pairwise overlap & rest checks per employee across context window
    seen_pairs: set[tuple[str, str, str]] = set()
    for emp_id, items in emp_context_intervals.items():
        emp = emp_map[emp_id]
        items_sorted = sorted(items, key=lambda item: (item[1], item[0]["id"]))
        for i in range(len(items_sorted)):
            s1, st1, en1, _ = items_sorted[i]
            for j in range(i + 1, len(items_sorted)):
                s2, st2, en2, _ = items_sorted[j]
                if s1["date"] not in date_set and s2["date"] not in date_set:
                    continue
                pair_ids = tuple(sorted((s1["id"], s2["id"])))
                primary_shift = s1 if s1["date"] in date_set else s2
                if _shifts_overlap(st1, en1, st2, en2):
                    key = ("DOUBLE_BOOKING", pair_ids[0], pair_ids[1])
                    if key not in seen_pairs:
                        seen_pairs.add(key)
                        conflicts.append(
                            {
                                "type": "DOUBLE_BOOKING",
                                "severity": "error",
                                "shiftId": primary_shift["id"],
                                "shiftIds": [s1["id"], s2["id"]],
                                "employeeId": emp_id,
                                "date": primary_shift["date"],
                                "message": (
                                    f"{emp['name']} is double-booked: "
                                    f"{s1['date']} {s1['startTime']}–{s1['endTime']} overlaps "
                                    f"{s2['date']} {s2['startTime']}–{s2['endTime']}."
                                ),
                            }
                        )
                else:
                    gap = _rest_gap_hours(st1, en1, st2, en2)
                    if gap is not None and gap < min_rest:
                        key = ("INSUFFICIENT_REST", pair_ids[0], pair_ids[1])
                        if key not in seen_pairs:
                            seen_pairs.add(key)
                            conflicts.append(
                                {
                                    "type": "INSUFFICIENT_REST",
                                    "severity": "warning",
                                    "shiftId": primary_shift["id"],
                                    "shiftIds": [s1["id"], s2["id"]],
                                    "employeeId": emp_id,
                                    "date": primary_shift["date"],
                                    "message": (
                                        f"{emp['name']} has only {gap:.1f}h rest between "
                                        f"{s1['date']} {s1['startTime']}–{s1['endTime']} and "
                                        f"{s2['date']} {s2['startTime']}–{s2['endTime']} "
                                        f"(min {min_rest:g}h)."
                                    ),
                                }
                            )

    # Employee stats & overtime warnings
    employee_stats: dict[str, dict] = {}
    total_scheduled_hours = 0.0
    total_target_hours = 0.0
    total_labor_cost = 0.0

    for emp in employees:
        eid = emp["id"]
        sched_h = round(emp_hours.get(eid, 0.0), 2)
        max_h = float(emp.get("maxWeeklyHours", 40))
        rate = float(emp.get("hourlyRate", 0))
        cost = round(sched_h * rate, 2)
        util_pct = round((sched_h / max_h) * 100.0, 1) if max_h > 0 else 0.0
        is_ot = sched_h > max_h + 1e-6

        # Week-wise & consecutive-week shift code checks
        emp_week_shifts = [s for s in week_shifts if s.get("employeeId") == eid]
        emp_prev_shifts = [s for s in prev_week_shifts if s.get("employeeId") == eid]

        def _code_of(sh: dict) -> str:
            sc = sh.get("shiftCode")
            if sc in ("A", "B", "C"):
                return sc
            return period_to_code.get(shift_period(sh["startTime"]), "?")

        cur_codes = sorted({_code_of(s) for s in emp_week_shifts})
        prev_codes = sorted({_code_of(s) for s in emp_prev_shifts})
        cur_primary = cur_codes[0] if len(cur_codes) == 1 else (cur_codes[0] if cur_codes else None)
        prev_primary = prev_codes[0] if len(prev_codes) == 1 else (prev_codes[0] if prev_codes else None)

        employee_stats[eid] = {
            "scheduledHours": sched_h,
            "maxWeeklyHours": max_h,
            "utilizationPct": util_pct,
            "shiftCount": emp_count.get(eid, 0),
            "estimatedCost": cost,
            "isOvertime": is_ot,
            "weekShiftCode": cur_primary,
            "weekShiftCodes": cur_codes,
            "prevWeekShiftCode": prev_primary,
        }

        total_scheduled_hours += sched_h
        total_target_hours += max_h
        total_labor_cost += cost

        if week_wise_rule and len(cur_codes) > 1:
            conflicts.append(
                {
                    "type": "MIXED_WEEK_SHIFT",
                    "severity": "warning",
                    "shiftId": emp_week_shifts[0]["id"],
                    "shiftIds": [s["id"] for s in emp_week_shifts],
                    "employeeId": eid,
                    "date": emp_week_shifts[0]["date"],
                    "message": (
                        f"{emp['name']} has mixed shifts ({', '.join(cur_codes)}) in this week — "
                        "each employee should hold one shift for the entire week."
                    ),
                }
            )

        if no_repeat_rule and cur_primary in ("A", "B", "C") and prev_primary == cur_primary:
            others = [c for c in ("A", "B", "C") if c != prev_primary]
            conflicts.append(
                {
                    "type": "CONSECUTIVE_SAME_SHIFT",
                    "severity": "error",
                    "shiftId": emp_week_shifts[0]["id"],
                    "shiftIds": [s["id"] for s in emp_week_shifts],
                    "employeeId": eid,
                    "date": emp_week_shifts[0]["date"],
                    "message": (
                        f"{emp['name']} has shift {cur_primary} two weeks in a row — "
                        f"must switch to {others[0]} or {others[1]}."
                    ),
                }
            )

        if is_ot:
            first_sid = emp_week_shifts[0]["id"] if emp_week_shifts else None
            first_date = emp_week_shifts[0]["date"] if emp_week_shifts else dates[0]
            conflicts.append(
                {
                    "type": "OVERTIME",
                    "severity": "warning",
                    "shiftId": first_sid,
                    "shiftIds": [s["id"] for s in emp_week_shifts],
                    "employeeId": eid,
                    "date": first_date,
                    "message": (
                        f"{emp['name']} is scheduled for {sched_h:g}h, exceeding "
                        f"weekly cap of {max_h:g}h (+{sched_h - max_h:.1f}h overtime)."
                    ),
                }
            )

    # Symmetrical target-count & spacing checks for BOTH A (Morning) and C (Night)
    if unique_turn_ac:
        target_a = max(1, int(settings.get("targetACount", 2)))
        target_c = max(1, int(settings.get("targetCCount", 2)))
        for turn_code, target_cnt in (("A", target_a), ("C", target_c)):
            holders = [
                emp
                for emp in employees
                if employee_stats.get(emp["id"], {}).get("weekShiftCode") == turn_code
            ]
            if len(holders) > target_cnt:
                names = ", ".join(e["name"] for e in holders)
                holder_ids = {e["id"] for e in holders}
                involved_shifts = [s["id"] for s in week_shifts if s.get("employeeId") in holder_ids]
                conflicts.append(
                    {
                        "type": "DUPLICATE_TURN_SHIFT",
                        "severity": "error",
                        "shiftId": involved_shifts[0] if involved_shifts else None,
                        "shiftIds": involved_shifts,
                        "employeeId": holders[0]["id"],
                        "date": dates[0],
                        "message": (
                            f"{len(holders)} employees assigned to {turn_code} ({code_to_name[turn_code]}) "
                            f"in this week ({names}) — max {target_cnt} per week."
                        ),
                    }
                )

            # Check past (min_gap - 1) weeks for early repeat of turn_code (A or C)
            min_gap = max(1, rot_team_size // target_cnt)
            if min_gap > 1:
                for emp in holders:
                    eid = emp["id"]
                    for back_w in range(1, min_gap):
                        bw_start = start_date - timedelta(days=back_w * 7)
                        bw_dates = {(bw_start + timedelta(days=d)).isoformat() for d in range(7)}
                        had_turn = False
                        for s in all_shifts:
                            if s.get("employeeId") != eid or s.get("date") not in bw_dates:
                                continue
                            sc = s.get("shiftCode")
                            if sc not in ("A", "B", "C"):
                                sc = period_to_code.get(shift_period(s["startTime"]), "?")
                            if sc == turn_code:
                                had_turn = True
                                break
                        if had_turn:
                            emp_ws = [s["id"] for s in week_shifts if s.get("employeeId") == eid]
                            conflicts.append(
                                {
                                    "type": "EARLY_TURN_REPEAT",
                                    "severity": "error",
                                    "shiftId": emp_ws[0] if emp_ws else None,
                                    "shiftIds": emp_ws,
                                    "employeeId": eid,
                                    "date": dates[0],
                                    "message": (
                                        f"{emp['name']} worked {turn_code} ({code_to_name[turn_code]}) "
                                        f"{back_w} week{'s' if back_w != 1 else ''} ago — wait at least "
                                        f"{min_gap} weeks between {turn_code} turns."
                                    ),
                                }
                            )
                            break

    # Sort conflicts: error -> warning -> info, then by date
    severity_rank = {"error": 0, "warning": 1, "info": 2}
    conflicts.sort(key=lambda c: (severity_rank.get(c["severity"], 9), c["date"], c["type"]))

    # Daily coverage
    daily_coverage: list[dict] = []
    for idx, d in enumerate(dates):
        day_shifts = [s for s in week_shifts if s["date"] == d]
        assigned = sum(1 for s in day_shifts if s.get("employeeId") in emp_map)
        total = len(day_shifts)
        hours = round(sum(shift_duration_hours(s) for s in day_shifts), 2)
        daily_coverage.append(
            {
                "date": d,
                "dayLabel": DAY_LABELS[idx],
                "total": total,
                "assigned": assigned,
                "open": total - assigned,
                "hours": hours,
            }
        )

    # Role coverage
    role_order = list(ROLES)
    for s in week_shifts:
        if s["role"] not in role_order:
            role_order.append(s["role"])

    role_coverage: list[dict] = []
    for role in role_order:
        r_shifts = [s for s in week_shifts if s["role"] == role]
        total = len(r_shifts)
        assigned = 0
        r_cost = 0.0
        for s in r_shifts:
            eid = s.get("employeeId")
            if eid in emp_map:
                assigned += 1
                r_cost += shift_duration_hours(s) * float(emp_map[eid].get("hourlyRate", 0))
        fill_pct = round((assigned / total) * 100.0, 1) if total > 0 else 100.0
        role_coverage.append(
            {
                "role": role,
                "total": total,
                "assigned": assigned,
                "open": total - assigned,
                "fillRatePct": fill_pct,
                "estimatedCost": round(r_cost, 2),
            }
        )

    total_shifts = len(week_shifts)
    assigned_shifts = sum(1 for s in week_shifts if s.get("employeeId") in emp_map)
    open_shifts = total_shifts - assigned_shifts
    fill_rate = round((assigned_shifts / total_shifts) * 100.0, 1) if total_shifts > 0 else 100.0
    error_count = sum(1 for c in conflicts if c["severity"] == "error")
    warning_count = sum(1 for c in conflicts if c["severity"] == "warning")

    return {
        "weekStart": start_date.isoformat(),
        "weekDates": dates,
        "conflicts": conflicts,
        "employeeStats": employee_stats,
        "dailyCoverage": daily_coverage,
        "roleCoverage": role_coverage,
        "summary": {
            "totalShifts": total_shifts,
            "assignedShifts": assigned_shifts,
            "openShifts": open_shifts,
            "fillRatePct": fill_rate,
            "totalScheduledHours": round(total_scheduled_hours, 2),
            "totalTargetHours": round(total_target_hours, 2),
            "estimatedLaborCost": round(total_labor_cost, 2),
            "errorCount": error_count,
            "warningCount": warning_count,
        },
    }


def evaluate_candidates(
    shift_data: dict,
    all_shifts: list[dict],
    employees: list[dict],
    settings: dict,
    exclude_shift_id: str | None = None,
) -> list[dict]:
    """Evaluate and score every employee for a given shift."""
    target_date = parse_date(shift_data["date"])
    target_week_dates = set(week_dates(target_date.isoformat()))
    target_start, target_end = shift_interval(shift_data)
    dur = round((target_end - target_start).total_seconds() / 3600.0, 2)
    target_period = shift_period(shift_data["startTime"])
    weekday_key = str(target_date.weekday())
    min_rest = float(settings.get("minRestHours", 10))
    target_role = shift_data["role"]

    results: list[dict] = []

    for emp in employees:
        eid = emp["id"]
        hard_issues: list[str] = []
        warnings: list[str] = []
        current_week_hours = 0.0
        same_day_count = 0
        min_gap_found: float | None = None

        if emp["role"] != target_role:
            hard_issues.append(f"Role mismatch ({emp['role']})")

        if shift_data["date"] in emp.get("timeOffDates", []):
            hard_issues.append("Requested time off")

        allowed_periods = emp.get("availability", {}).get(weekday_key, [])
        if target_period not in allowed_periods:
            hard_issues.append(f"Unavailable {target_period}")

        for s in all_shifts:
            if exclude_shift_id and s.get("id") == exclude_shift_id:
                continue
            if s.get("employeeId") != eid:
                continue
            s_start, s_end = shift_interval(s)
            s_dur = (s_end - s_start).total_seconds() / 3600.0
            if s["date"] in target_week_dates:
                current_week_hours += s_dur
            if s["date"] == shift_data["date"]:
                same_day_count += 1

            if _shifts_overlap(target_start, target_end, s_start, s_end):
                hard_issues.append(
                    f"Overlaps {s['date']} {s['startTime']}–{s['endTime']}"
                )
            else:
                gap = _rest_gap_hours(target_start, target_end, s_start, s_end)
                if gap is not None and gap < min_rest:
                    if min_gap_found is None or gap < min_gap_found:
                        min_gap_found = gap

        if min_gap_found is not None:
            warnings.append(f"Only {min_gap_found:.1f}h rest (min {min_rest:g}h)")

        current_week_hours = round(current_week_hours, 2)
        projected_hours = round(current_week_hours + dur, 2)
        max_h = float(emp.get("maxWeeklyHours", 40))

        exceeds_cap = projected_hours > max_h + 1e-6
        if exceeds_cap:
            warnings.append(f"Overtime: {projected_hours:g}h / {max_h:g}h cap")

        # Hard-constraint eligibility (role, time-off, availability, no overlap)
        no_hard = len(hard_issues) == 0
        no_rest_violation = min_gap_found is None
        eligible = no_hard and no_rest_violation and not exceeds_cap
        eligible_with_overtime = no_hard and no_rest_violation

        preferred_match = emp.get("preferredShift") == target_period
        util_ratio = (current_week_hours / max_h) if max_h > 0 else 1.0
        score = (100.0 - util_ratio * 100.0)
        if preferred_match:
            score += 12.0
        if same_day_count > 0:
            score -= 8.0 * same_day_count
        if exceeds_cap:
            score -= 30.0 + (projected_hours - max_h) * 3.0
        if min_gap_found is not None:
            score -= 25.0
        score = round(score, 1)

        results.append(
            {
                "employeeId": eid,
                "name": emp["name"],
                "role": emp["role"],
                "hourlyRate": emp.get("hourlyRate", 0),
                "preferredShift": emp.get("preferredShift", ""),
                "currentWeekHours": current_week_hours,
                "maxWeeklyHours": max_h,
                "projectedHours": projected_hours,
                "shiftHours": dur,
                "preferredMatch": preferred_match,
                "eligible": eligible,
                "eligibleWithOvertime": eligible_with_overtime,
                "score": score,
                "hardIssues": hard_issues,
                "warnings": warnings,
            }
        )

    # Sort: eligible first, then eligibleWithOvertime, then rest; higher score wins
    results.sort(
        key=lambda c: (
            0 if c["eligible"] else (1 if c["eligibleWithOvertime"] else 2),
            -c["score"],
            c["name"],
        )
    )
    return results


def _summarize_unfilled_reason(candidates: list[dict]) -> str:
    """Build a concise explanation for why no candidate could fill a shift."""
    role_mismatch = 0
    time_off_or_unavail = 0
    overlap = 0
    rest_issue = 0
    hour_cap = 0

    for c in candidates:
        issues = c["hardIssues"]
        warns = c["warnings"]
        if any("Role mismatch" in i for i in issues):
            role_mismatch += 1
            continue
        if any("time off" in i.lower() or "unavailable" in i.lower() for i in issues):
            time_off_or_unavail += 1
        elif any("Overlaps" in i for i in issues):
            overlap += 1
        elif any("rest" in w.lower() for w in warns):
            rest_issue += 1
        elif any("Overtime" in w for w in warns):
            hour_cap += 1

    parts: list[str] = []
    if len(candidates) - role_mismatch == 0:
        return "No employees match this role."
    if time_off_or_unavail:
        parts.append(f"{time_off_or_unavail} unavailable/time off")
    if overlap:
        parts.append(f"{overlap} double-booked")
    if rest_issue:
        parts.append(f"{rest_issue} rest rule")
    if hour_cap:
        parts.append(f"{hour_cap} at hour cap")
    if not parts:
        return "No eligible employee found."
    return "All matching staff blocked (" + ", ".join(parts) + ")."


def auto_allocate_week(
    week_start_str: str,
    all_shifts: list[dict],
    employees: list[dict],
    settings: dict,
    scope: str = "open",
    allow_overtime_fallback: bool | None = None,
) -> dict:
    """Assign open shifts (or all shifts in the week) using MRV + fairness scoring."""
    dates = set(week_dates(week_start_str))
    use_ot_fallback = (
        bool(settings.get("allowOvertimeFallback", False))
        if allow_overtime_fallback is None
        else bool(allow_overtime_fallback)
    )

    if scope == "all":
        for s in all_shifts:
            if s["date"] in dates:
                s["employeeId"] = None

    emp_map = {e["id"]: e for e in employees}
    remaining = [s for s in all_shifts if s["date"] in dates and not s.get("employeeId")]

    assignments: list[dict] = []
    unfilled: list[dict] = []

    while remaining:
        # Evaluate candidates for every remaining shift (Most-Constrained-First / MRV)
        evaluated: list[tuple[int, int, str, str, str, dict, list[dict]]] = []
        for s in remaining:
            cands = evaluate_candidates(
                s, all_shifts, employees, settings, exclude_shift_id=s["id"]
            )
            strict_count = sum(1 for c in cands if c["eligible"])
            ot_count = sum(1 for c in cands if c["eligibleWithOvertime"])
            # Prefer shifts that have at least one strict candidate, fewest first
            bucket = 0 if strict_count > 0 else (1 if (use_ot_fallback and ot_count > 0) else 2)
            constraint_count = strict_count if bucket == 0 else (ot_count if bucket == 1 else 0)
            evaluated.append(
                (bucket, constraint_count, s["date"], s["startTime"], s["id"], s, cands)
            )

        evaluated.sort(key=lambda item: (item[0], item[1], item[2], item[3], item[4]))
        bucket, _, _, _, _, chosen_shift, chosen_cands = evaluated[0]
        remaining.remove(chosen_shift)

        selected: dict | None = None
        used_ot = False
        if bucket == 0:
            selected = next(c for c in chosen_cands if c["eligible"])
        elif bucket == 1 and use_ot_fallback:
            selected = next(c for c in chosen_cands if c["eligibleWithOvertime"])
            used_ot = True

        if selected is not None:
            chosen_shift["employeeId"] = selected["employeeId"]
            assignments.append(
                {
                    "shiftId": chosen_shift["id"],
                    "title": chosen_shift["title"],
                    "date": chosen_shift["date"],
                    "startTime": chosen_shift["startTime"],
                    "endTime": chosen_shift["endTime"],
                    "role": chosen_shift["role"],
                    "employeeId": selected["employeeId"],
                    "employeeName": emp_map[selected["employeeId"]]["name"],
                    "score": selected["score"],
                    "usedOvertimeFallback": used_ot,
                }
            )
        else:
            unfilled.append(
                {
                    "shiftId": chosen_shift["id"],
                    "title": chosen_shift["title"],
                    "date": chosen_shift["date"],
                    "startTime": chosen_shift["startTime"],
                    "endTime": chosen_shift["endTime"],
                    "role": chosen_shift["role"],
                    "reason": _summarize_unfilled_reason(chosen_cands),
                }
            )

    return {
        "scope": scope,
        "assignedCount": len(assignments),
        "unfilledCount": len(unfilled),
        "assignments": assignments,
        "unfilled": unfilled,
    }


def export_week_csv(
    week_start_str: str,
    all_shifts: list[dict],
    employees: list[dict],
) -> str:
    """Export target week schedule to CSV string."""
    dates = set(week_dates(week_start_str))
    emp_map = {e["id"]: e for e in employees}
    week_shifts = [s for s in all_shifts if s["date"] in dates]
    week_shifts.sort(key=lambda s: (s["date"], s["startTime"], s["role"], s["title"]))

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Date",
            "Day",
            "Shift Title",
            "Role",
            "Start Time",
            "End Time",
            "Duration (h)",
            "Status",
            "Assigned Employee",
            "Hourly Rate",
            "Est. Cost",
            "Notes",
        ]
    )

    for s in week_shifts:
        d = parse_date(s["date"])
        day_label = DAY_LABELS[d.weekday()]
        dur = shift_duration_hours(s)
        emp_id = s.get("employeeId")
        emp = emp_map.get(emp_id) if emp_id else None
        if emp:
            status = "Assigned"
            emp_name = emp["name"]
            rate = float(emp.get("hourlyRate", 0))
            cost = round(dur * rate, 2)
        else:
            status = "Open"
            emp_name = ""
            rate = ""
            cost = ""
        writer.writerow(
            [
                s["date"],
                day_label,
                s["title"],
                s["role"],
                s["startTime"],
                s["endTime"],
                f"{dur:.2f}",
                status,
                emp_name,
                f"{rate:.2f}" if isinstance(rate, float) else "",
                f"{cost:.2f}" if isinstance(cost, float) else "",
                s.get("notes", ""),
            ]
        )

    return buf.getvalue()
