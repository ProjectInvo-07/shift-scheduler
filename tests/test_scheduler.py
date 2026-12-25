"""Unit and live HTTP integration tests for ShiftFlow Fair Turn-Queue Engine."""

from __future__ import annotations

from datetime import date, datetime
import json
import os
import sys
import threading
import unittest
from urllib import error as urllib_error
from urllib import request as urllib_request

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend.models import shift_duration_hours, shift_interval
from backend.scheduler import analyze_week
from backend.store import StateStore
from server import create_server


def _seed_five_employees(store: StateStore) -> None:
    """Seed the 5 test employees in phase order 0..4 so offsets match exactly."""
    specs = [
        ("Sibi", 0, "Morning"),
        ("Raj", 1, "Afternoon"),
        ("Rahil", 2, "Night"),
        ("Ritwick", 3, "Afternoon"),
        ("Dino", 4, "Night"),
    ]
    for name, off, pref in specs:
        store.create_employee(
            {
                "name": name,
                "role": "Shift Operations",
                "maxWeeklyHours": 40,
                "hourlyRate": 28,
                "preferredShift": pref,
                "rotationOffset": off,
            }
        )


class TestFairTurnQueueEngine(unittest.TestCase):
    def test_starts_empty_without_demo_data(self):
        store = StateStore(reference_date=date(2026, 1, 5))
        self.assertEqual(store.employees, [])
        self.assertEqual(store.shifts, [])
        st = store.get_state("2026-01-05")
        self.assertEqual(st["employees"], [])
        self.assertEqual(st["shifts"], [])
        self.assertEqual(st["analysis"]["summary"]["totalShifts"], 0)
        self.assertEqual(st["analysis"]["summary"]["errorCount"], 0)
        m = store.get_rotation_matrix(start_week=1, num_weeks=6)
        self.assertEqual(m["rows"], [])
        self.assertEqual(m["activeEmployeeCount"], 0)
        self.assertEqual(m["targetACount"], 2)
        self.assertEqual(m["targetCCount"], 2)

        # Adding an employee then clearing via reset_demo_data returns to empty
        store.create_employee({"name": "Alice", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})
        self.assertEqual(len(store.employees), 1)
        st2 = store.reset_demo_data()
        self.assertEqual(st2["employees"], [])
        self.assertEqual(st2["shifts"], [])

    def test_turn_queue_fairness_even_and_odd_n_4_to_10(self):
        store = StateStore(reference_date=date(2026, 1, 5))
        _seed_five_employees(store)

        for target_n in range(5, 13):
            while len(store.employees) < target_n:
                idx = len(store.employees) + 1
                store.create_employee(
                    {"name": f"Emp{idx}", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28}
                )
            self._assert_fair_52_weeks(store, target_n)

        # Also test shrinking back down to N = 4
        while len(store.employees) > 4:
            store.delete_employee(store.employees[-1]["id"])
        self._assert_fair_52_weeks(store, 4)

    def _assert_fair_52_weeks(self, store: StateStore, n: int):
        m = store.get_rotation_matrix(start_week=1, num_weeks=52)
        self.assertTrue(m["turnQueueMode"])
        self.assertEqual(m["activeEmployeeCount"], n)

        # 1. Exact 2A / (N-4)B / 2C every single week across all 52 weeks
        expected_cov = {"A": 2, "B": n - 4, "C": 2}
        for w in m["weeks"]:
            self.assertEqual(w["coverage"], expected_cov, f"N={n} W{w['weekNumber']} bad cov: {w['coverage']}")

        # 2. Zero consecutive A->A or C->C across all 52 weeks
        for row in m["rows"]:
            codes = [w["shiftCode"] for w in row["weeks"]]
            for i in range(len(codes) - 1):
                if codes[i] in ("A", "C"):
                    self.assertNotEqual(
                        codes[i],
                        codes[i + 1],
                        f"N={n} {row['name']} repeated {codes[i]} in W{i+1}-W{i+2}",
                    )

        # 3. Running fairness invariant at EVERY week 1..52: max(count) - min(count) <= 1
        ca = {r["employeeId"]: 0 for r in m["rows"]}
        cc = {r["employeeId"]: 0 for r in m["rows"]}
        for w_idx in range(52):
            for r in m["rows"]:
                c = r["weeks"][w_idx]["shiftCode"]
                if c == "A":
                    ca[r["employeeId"]] += 1
                elif c == "C":
                    cc[r["employeeId"]] += 1
            self.assertLessEqual(
                max(ca.values()) - min(ca.values()), 1, f"N={n} W{w_idx+1} A unfair: {ca}"
            )
            self.assertLessEqual(
                max(cc.values()) - min(cc.values()), 1, f"N={n} W{w_idx+1} C unfair: {cc}"
            )

        # 4. For EVEN N, EVERY round of (N // 2) weeks gives EVERY employee EXACTLY 1×A and 1×C
        if n % 2 == 0:
            round_len = n // 2
            for start in range(0, 52 - round_len + 1, round_len):
                for r in m["rows"]:
                    slice_codes = [r["weeks"][i]["shiftCode"] for i in range(start, start + round_len)]
                    self.assertEqual(slice_codes.count("A"), 1, f"N={n} {r['name']} round W{start+1}: {slice_codes}")
                    self.assertEqual(slice_codes.count("C"), 1, f"N={n} {r['name']} round W{start+1}: {slice_codes}")

        # 5. Materialized W1 has 0 errors, 0 warnings
        st = store.get_state("2026-01-05")
        self.assertEqual(st["analysis"]["summary"]["totalShifts"], n * 5)
        self.assertEqual(st["analysis"]["summary"]["errorCount"], 0)
        self.assertEqual(st["analysis"]["summary"]["warningCount"], 0)

    def test_ritwick_and_bala_w1_a_wait_for_all_others(self):
        store = StateStore(reference_date=date(2026, 1, 5))
        _seed_five_employees(store)
        ritwick = next(e for e in store.employees if e["name"] == "Ritwick")

        # Put Ritwick on phase 0 (A in W1) and add Bala on phase 1 (A in W1) -> N=6
        store.update_employee(ritwick["id"], {"rotationOffset": 0})
        bala = store.create_employee(
            {"name": "Bala", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28, "rotationOffset": 1}
        )

        m6 = store.get_rotation_matrix(start_week=1, num_weeks=12)
        by_name = {r["name"]: [w["shiftCode"] for w in r["weeks"]] for r in m6["rows"]}

        # W1 A pair = Ritwick & Bala
        w1_a = {name for name, codes in by_name.items() if codes[0] == "A"}
        self.assertEqual(w1_a, {"Ritwick", "Bala"})

        # W2 and W3: NEITHER Ritwick NOR Bala can have A; all 4 others MUST finish A first
        w2_a = {name for name, codes in by_name.items() if codes[1] == "A"}
        w3_a = {name for name, codes in by_name.items() if codes[2] == "A"}
        self.assertNotIn("Ritwick", w2_a | w3_a)
        self.assertNotIn("Bala", w2_a | w3_a)
        self.assertEqual(w2_a | w3_a, {"Raj", "Sibi", "Rahil", "Dino"})

        # W4: next round begins -> Ritwick & Bala return to A!
        w4_a = {name for name, codes in by_name.items() if codes[3] == "A"}
        self.assertEqual(w4_a, {"Ritwick", "Bala"})

        # Same symmetrical guarantee for W1's C pair
        w1_c = {name for name, codes in by_name.items() if codes[0] == "C"}
        w2_c = {name for name, codes in by_name.items() if codes[1] == "C"}
        w3_c = {name for name, codes in by_name.items() if codes[2] == "C"}
        self.assertEqual(len(w1_c), 2)
        self.assertTrue(w1_c.isdisjoint(w2_c | w3_c))
        self.assertEqual(w1_c | w2_c | w3_c, {"Ritwick", "Bala", "Raj", "Sibi", "Rahil", "Dino"})

        # Now add Leon & Kiran -> N=8!
        store.create_employee({"name": "Leon", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})
        store.create_employee({"name": "Kiran", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})
        self._assert_fair_52_weeks(store, 8)

    def test_manual_change_recalculates_fairly_without_consecutive_repeats(self):
        store = StateStore(reference_date=date(2026, 1, 5))
        _seed_five_employees(store)
        # Add Bala, Leon, Kiran -> N = 8 (even team: 4W rounds, 4 employees on B each week)
        store.create_employee({"name": "Bala", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28, "rotationOffset": 0})
        store.create_employee({"name": "Leon", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})
        store.create_employee({"name": "Kiran", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})

        m_before = store.get_rotation_matrix(start_week=1, num_weeks=12)
        w1_before = {r["employeeId"]: r["weeks"][0]["shiftCode"] for r in m_before["rows"]}

        # Find an employee on B in W2 who did NOT work A in W1, and manually move them to A in W2
        b_in_w2 = next(
            r for r in m_before["rows"] if r["weeks"][1]["shiftCode"] == "B" and r["weeks"][0]["shiftCode"] != "A"
        )
        res = store.assign_week_shift("2026-01-12", b_in_w2["employeeId"], "A", cascade_future=True)
        self.assertEqual(res["result"]["cascadedFromWeek"], 2)

        m_after = store.get_rotation_matrix(start_week=1, num_weeks=52)
        # 1. W1 MUST remain 100% unchanged
        for r in m_after["rows"]:
            self.assertEqual(r["weeks"][0]["shiftCode"], w1_before[r["employeeId"]])

        # 2. Target employee has A in W2
        target_row = next(r for r in m_after["rows"] if r["employeeId"] == b_in_w2["employeeId"])
        self.assertEqual(target_row["weeks"][1]["shiftCode"], "A")

        # 3. Every week W1..W52 has exact 2A/4B/2C and ZERO consecutive A->A or C->C
        for w in m_after["weeks"]:
            self.assertEqual(w["coverage"], {"A": 2, "B": 4, "C": 2})

        for r in m_after["rows"]:
            codes = [w["shiftCode"] for w in r["weeks"]]
            for i in range(len(codes) - 1):
                if codes[i] in ("A", "C"):
                    self.assertNotEqual(
                        codes[i],
                        codes[i + 1],
                        f"Post-manual-change repeat: {r['name']} had {codes[i]} in W{i+1}-W{i+2}",
                    )

        # 4. Also verify a second manual change in Week 4 (changing an A holder to B) keeps everything clean
        a_in_w4 = next(r for r in m_after["rows"] if r["weeks"][3]["shiftCode"] == "A")
        w1_w3_before = {
            r["employeeId"]: [r["weeks"][i]["shiftCode"] for i in range(3)]
            for r in m_after["rows"]
        }
        store.assign_week_shift("2026-01-26", a_in_w4["employeeId"], "B", cascade_future=True)
        m_after2 = store.get_rotation_matrix(start_week=1, num_weeks=52)
        for r in m_after2["rows"]:
            self.assertEqual(
                [r["weeks"][i]["shiftCode"] for i in range(3)],
                w1_w3_before[r["employeeId"]],
            )
            codes = [w["shiftCode"] for w in r["weeks"]]
            for i in range(len(codes) - 1):
                if codes[i] in ("A", "C"):
                    self.assertNotEqual(codes[i], codes[i + 1])
        for w in m_after2["weeks"]:
            self.assertEqual(w["coverage"], {"A": 2, "B": 4, "C": 2})

    def test_strict_fifo_rotational_order_after_manual_w2_override(self):
        """Reproduce the exact 8-employee screenshot scenario and verify FIFO order."""
        store = StateStore(reference_date=date(2026, 1, 5))
        _seed_five_employees(store)
        store.create_employee({"name": "Bala", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28, "rotationOffset": 0})
        store.create_employee({"name": "Leon", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})
        store.create_employee({"name": "Kiran", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})

        ritwick = next(e for e in store.employees if e["name"] == "Ritwick")
        # Override Ritwick's W2 -> A (exactly like the screenshot!)
        store.assign_week_shift("2026-01-12", ritwick["id"], "A", cascade_future=True)

        m = store.get_rotation_matrix(start_week=1, num_weeks=12)
        for row in m["rows"]:
            codes = [w["shiftCode"] for w in row["weeks"]]
            # Strict FIFO order: W5==W1, W6==W2, W7==W3, W8==W4, W9==W1, W10==W2, W11==W3, W12==W4
            for w_idx in range(4, 12):
                self.assertEqual(
                    codes[w_idx],
                    codes[w_idx - 4],
                    f"{row['name']} broke FIFO order at W{w_idx+1}: {codes}",
                )
            # ZERO red dots / repeat violations anywhere in W1..W12!
            for w in row["weeks"]:
                self.assertFalse(
                    w["hasRepeatViolation"],
                    f"Unexpected repeat flag on {row['name']} W{w['weekNumber']}",
                )

    def test_no_auto_swap_lock_pollution_john_and_harish_w4_c(self):
        """Ensure auto-swaps never pollute manual_week_locks and Bala W4=C cannot trap John/Harish."""
        store = StateStore(reference_date=date(2026, 1, 5))
        _seed_five_employees(store)
        for name in ("Bala", "Leon", "Kiran", "Harish", "John"):
            store.create_employee(
                {"name": name, "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28}
            )
        by_name = {e["name"]: e["id"] for e in store.employees}

        # Pin W1, W2, W3 explicitly
        w1_pins = [("Raj", "A"), ("Ritwick", "A"), ("Sibi", "C"), ("Rahil", "C")]
        for name, code in w1_pins:
            store.assign_week_shift("2026-01-05", by_name[name], code, cascade_future=True)
        self.assertLessEqual(set(store.manual_week_locks.get(1, {}).keys()), {by_name[n] for n, _ in w1_pins})

        w2_pins = [("Sibi", "A"), ("Rahil", "A"), ("Dino", "C"), ("Bala", "C")]
        for name, code in w2_pins:
            store.assign_week_shift("2026-01-12", by_name[name], code, cascade_future=True)
        self.assertLessEqual(set(store.manual_week_locks.get(2, {}).keys()), {by_name[n] for n, _ in w2_pins})

        w3_pins = [("Dino", "A"), ("Bala", "A"), ("Leon", "C"), ("Kiran", "C")]
        for name, code in w3_pins:
            store.assign_week_shift("2026-01-19", by_name[name], code, cascade_future=True)
        self.assertLessEqual(set(store.manual_week_locks.get(3, {}).keys()), {by_name[n] for n, _ in w3_pins})

        # First test: Harish -> C, then John -> C directly in W4
        store.assign_week_shift("2026-01-26", by_name["Harish"], "C", cascade_future=True)
        store.assign_week_shift("2026-01-26", by_name["John"], "C", cascade_future=True)
        self.assertEqual(set(store.manual_week_locks.get(4, {}).keys()), {by_name["Harish"], by_name["John"]})

        m1 = store.get_rotation_matrix(start_week=1, num_weeks=12)
        w4_map1 = {r["name"]: r["weeks"][3]["shiftCode"] for r in m1["rows"]}
        self.assertEqual(w4_map1["Harish"], "C")
        self.assertEqual(w4_map1["John"], "C")
        self.assertEqual(w4_map1["Bala"], "B")

        # Second test: explicitly pin Bala -> C (an early repeat, since Bala did C in W2),
        # then pin Harish -> C, then John -> C -> Bala must be evicted first, no ping-pong!
        store.assign_week_shift("2026-01-26", by_name["Bala"], "C", cascade_future=True)
        store.assign_week_shift("2026-01-26", by_name["Harish"], "C", cascade_future=True)
        store.assign_week_shift("2026-01-26", by_name["John"], "C", cascade_future=True)

        self.assertEqual(set(store.manual_week_locks.get(4, {}).keys()), {by_name["Harish"], by_name["John"]})
        self.assertNotIn(by_name["Bala"], store.manual_week_locks.get(4, {}))

        m2 = store.get_rotation_matrix(start_week=1, num_weeks=12)
        w4_map2 = {r["name"]: r["weeks"][3]["shiftCode"] for r in m2["rows"]}
        self.assertEqual(w4_map2["Harish"], "C")
        self.assertEqual(w4_map2["John"], "C")
        self.assertEqual(w4_map2["Bala"], "B")

        # Every week W1..W12 has exact 2A/6B/2C, zero consecutive A->A/C->C, zero repeat flags
        for w in m2["weeks"]:
            self.assertEqual(w["coverage"], {"A": 2, "B": 6, "C": 2}, f"W{w['weekNumber']} bad cov: {w['coverage']}")
        for row in m2["rows"]:
            codes = [w["shiftCode"] for w in row["weeks"]]
            for i in range(len(codes) - 1):
                if codes[i] in ("A", "C"):
                    self.assertNotEqual(
                        codes[i],
                        codes[i + 1],
                        f"{row['name']} repeated {codes[i]} in W{i+1}-W{i+2}: {codes}",
                    )
            for w in row["weeks"]:
                self.assertFalse(
                    w["hasRepeatViolation"],
                    f"Unexpected repeat flag on {row['name']} W{w['weekNumber']} ({w['shiftCode']})",
                )

    def test_other_presets_still_work(self):
        store = StateStore(reference_date=date(2026, 1, 5))
        _seed_five_employees(store)
        res_1 = store.apply_rotation_preset("dynamic_fair_ac", apply_weeks=6)
        self.assertEqual(res_1["matrix"]["weeks"][0]["coverage"], {"A": 1, "B": 3, "C": 1})

        res_5w = store.apply_rotation_preset("excel_5w", apply_weeks=6)
        expected_excel = {
            "Raj": ["B", "B", "C", "A", "B", "B"],
            "Ritwick": ["B", "B", "B", "C", "A", "B"],
            "Sibi": ["A", "B", "B", "B", "C", "A"],
            "Rahil": ["C", "A", "B", "B", "B", "C"],
            "Dino": ["B", "C", "A", "B", "B", "B"],
        }
        for row in res_5w["matrix"]["rows"]:
            self.assertEqual([w["shiftCode"] for w in row["weeks"]], expected_excel[row["name"]])


class TestModelsAndSchedulerUnit(unittest.TestCase):
    def test_overnight_shift_interval_and_duration(self):
        shift = {"id": "s1", "date": "2026-12-21", "startTime": "22:00", "endTime": "06:00"}
        start_dt, end_dt = shift_interval(shift)
        self.assertEqual(start_dt, datetime(2026, 12, 21, 22, 0))
        self.assertEqual(end_dt, datetime(2026, 12, 22, 6, 0))
        self.assertEqual(shift_duration_hours(shift), 8.0)

    def test_all_conflict_types_detected(self):
        week_start = "2026-12-21"
        settings = {"minRestHours": 10, "allowOvertimeFallback": False}
        employees = [
            {
                "id": "e1",
                "name": "Alex",
                "role": "Shift Lead",
                "maxWeeklyHours": 12,
                "hourlyRate": 30,
                "preferredShift": "Morning",
                "availability": {"0": ["Morning"], "1": ["Morning", "Afternoon"], "2": ["Morning", "Afternoon"], "3": ["Morning", "Afternoon"], "4": ["Morning", "Afternoon"], "5": ["Morning", "Afternoon"], "6": ["Morning", "Afternoon"]},
                "timeOffDates": ["2026-12-23"],
            }
        ]
        shifts = [
            {"id": "s1", "title": "AM 1", "date": "2026-12-21", "role": "Shift Lead", "startTime": "08:00", "endTime": "14:00", "employeeId": "e1"},
            {"id": "s2", "title": "AM Overlap", "date": "2026-12-21", "role": "Operations Specialist", "startTime": "12:00", "endTime": "16:00", "employeeId": "e1"},
            {"id": "s3", "title": "Wed Shift", "date": "2026-12-23", "role": "Shift Lead", "startTime": "09:00", "endTime": "13:00", "employeeId": "e1"},
            {"id": "s4", "title": "Night", "date": "2026-12-24", "role": "Shift Lead", "startTime": "22:00", "endTime": "06:00", "employeeId": "e1"},
            {"id": "s5", "title": "Early Fri", "date": "2026-12-25", "role": "Shift Lead", "startTime": "09:00", "endTime": "13:00", "employeeId": "e1"},
            {"id": "s6", "title": "Open Slot", "date": "2026-12-26", "role": "Shift Lead", "startTime": "09:00", "endTime": "13:00", "employeeId": None},
        ]
        types = {c["type"] for c in analyze_week(week_start, shifts, employees, settings)["conflicts"]}
        for expected_type in ("DOUBLE_BOOKING", "ROLE_MISMATCH", "UNAVAILABLE", "TIME_OFF", "INSUFFICIENT_REST", "OVERTIME", "UNASSIGNED"):
            self.assertIn(expected_type, types)


class TestHTTPServerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["SHIFTFLOW_QUIET"] = "1"
        cls.store = StateStore(reference_date=date(2026, 1, 5))
        cls.server = create_server(host="127.0.0.1", port=0, store=cls.store)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _req(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib_request.Request(self.base_url + path, data=data, headers=headers, method=method)
        opener = urllib_request.build_opener(urllib_request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib_error.HTTPError as err:
            return err.code, dict(err.headers), err.read()

    def test_http_add_employees_and_manual_cascade(self):
        self._req("POST", "/api/reset", {})
        status, _, raw = self._req("GET", "/api/employees")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw), [])
        for name, off in (("Sibi", 0), ("Raj", 1), ("Rahil", 2), ("Ritwick", 3), ("Dino", 4)):
            self._req("POST", "/api/employees", {"name": name, "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28, "rotationOffset": off})
        self._req("POST", "/api/employees", {"name": "Bala", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28, "rotationOffset": 0})
        self._req("POST", "/api/employees", {"name": "Leon", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})
        self._req("POST", "/api/employees", {"name": "Kiran", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28})

        status, _, raw = self._req("GET", "/api/rotation/matrix?startWeek=1&weeks=8")
        self.assertEqual(status, 200)
        m = json.loads(raw)
        self.assertTrue(m["turnQueueMode"])
        self.assertEqual(m["activeEmployeeCount"], 8)
        self.assertEqual(m["roundWeeks"], 4)
        for w in m["weeks"]:
            self.assertEqual(w["coverage"], {"A": 2, "B": 4, "C": 2})

        # Manual change at Week 2 -> cascades cleanly
        b_row = next(r for r in m["rows"] if r["weeks"][1]["shiftCode"] == "B")
        status, _, raw = self._req(
            "POST",
            "/api/schedule/assign-week-shift",
            {"weekStart": "2026-01-12", "employeeId": b_row["employeeId"], "shiftCode": "C", "cascadeFuture": True},
        )
        self.assertEqual(status, 200)
        payload = json.loads(raw)
        self.assertEqual(payload["result"]["cascadedFromWeek"], 2)

        status, _, raw = self._req("GET", "/api/rotation/matrix?startWeek=1&weeks=12")
        m2 = json.loads(raw)
        for w in m2["weeks"]:
            self.assertEqual(w["coverage"], {"A": 2, "B": 4, "C": 2})
        for r in m2["rows"]:
            codes = [w["shiftCode"] for w in r["weeks"]]
            for i in range(len(codes) - 1):
                if codes[i] in ("A", "C"):
                    self.assertNotEqual(codes[i], codes[i + 1])

    def test_static_assets_served(self):
        for path, expected_mime in (
            ("/", "text/html"),
            ("/css/styles.css", "text/css"),
            ("/js/api.js", "javascript"),
            ("/js/app.js", "javascript"),
            ("/js/rotationView.js", "javascript"),
            ("/js/rosterView.js", "javascript"),
            ("/js/teamView.js", "javascript"),
            ("/js/templatesView.js", "javascript"),
            ("/js/analyticsView.js", "javascript"),
            ("/js/modals.js", "javascript"),
        ):
            status, headers, raw = self._req("GET", path)
            self.assertEqual(status, 200)
            lower_headers = {k.lower(): v for k, v in headers.items()}
            self.assertIn(expected_mime, lower_headers.get("content-type", ""))
            self.assertGreater(len(raw), 50)

    def _build_synthetic_shift_xlsx(self) -> bytes:
        import io
        import zipfile

        buf = io.BytesIO()
        shared_strings = [
            "Name", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
            "Raj", "Ritwick", "Sibi", "Rahil", "Dino",
            "A", "B", "C", "Morning", "Afternoon", "Night",
        ]
        ss_idx = {s: i for i, s in enumerate(shared_strings)}
        ss_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">'
            + "".join(f"<si><t>{s}</t></si>" for s in shared_strings)
            + "</sst>"
        )

        def _row_xml(r_num: int, vals: list[tuple[str, str, str]]) -> str:
            # vals: list of (col_letter, type_attr, value)
            cells = []
            for col, t, val in vals:
                if t == "s":
                    cells.append(f'<c r="{col}{r_num}" t="s"><v>{ss_idx[val]}</v></c>')
                elif t == "inlineStr":
                    cells.append(f'<c r="{col}{r_num}" t="inlineStr"><is><t>{val}</t></is></c>')
                else:
                    cells.append(f'<c r="{col}{r_num}"><v>{val}</v></c>')
            return f'<row r="{r_num}">' + "".join(cells) + "</row>"

        rows = [
            _row_xml(1, [("A", "s", "Name"), ("B", "s", "Monday"), ("C", "s", "Tuesday"), ("D", "s", "Wednesday"), ("E", "s", "Thursday"), ("F", "s", "Friday"), ("G", "s", "Saturday"), ("H", "s", "Sunday"), ("I", "s", "Monday")]),
            _row_xml(2, [("A", "s", "Raj"), ("B", "s", "B"), ("C", "s", "B"), ("D", "s", "B"), ("E", "s", "B"), ("F", "s", "B"), ("I", "s", "B")]),
            _row_xml(3, [("A", "inlineStr", "Ritwick"), ("B", "inlineStr", "B"), ("C", "inlineStr", "B"), ("D", "inlineStr", "B"), ("E", "inlineStr", "B"), ("F", "inlineStr", "B")]),
            _row_xml(4, [("A", "s", "Sibi"), ("B", "s", "A"), ("C", "s", "A"), ("D", "s", "A"), ("E", "s", "A"), ("F", "s", "A")]),
            _row_xml(5, [("A", "s", "Rahil"), ("B", "s", "C"), ("C", "s", "C"), ("D", "s", "C"), ("E", "s", "C"), ("F", "s", "C")]),
            _row_xml(6, [("A", "s", "Dino"), ("B", "s", "B"), ("C", "s", "B"), ("D", "s", "B"), ("E", "s", "B"), ("F", "s", "B")]),
            # Legend rows that must be skipped cleanly
            _row_xml(12, [("B", "s", "B"), ("C", "s", "Afternoon")]),
            _row_xml(13, [("A", "s", "A"), ("B", "s", "Morning")]),
            _row_xml(14, [("A", "s", "C"), ("B", "s", "Night")]),
        ]
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>" + "".join(rows) + "</sheetData></worksheet>"
        )
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/sharedStrings.xml", ss_xml)
            zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
        return buf.getvalue()

    def test_import_week1_xlsx_csv_json_and_template(self):
        import base64

        # 1. Sample template CSV endpoint
        status, headers, raw = self._req("GET", "/api/import/template-csv")
        self.assertEqual(status, 200)
        lower_headers = {k.lower(): v for k, v in headers.items()}
        self.assertIn("text/csv", lower_headers.get("content-type", ""))
        self.assertIn(b"Name,W1,Role", raw)

        # 2. Import synthetic Shift.xlsx (sharedStrings + inlineStr + legend rows)
        xlsx_bytes = self._build_synthetic_shift_xlsx()
        status, _, raw = self._req(
            "POST",
            "/api/import/week1",
            {
                "filename": "Shift.xlsx",
                "contentBase64": base64.b64encode(xlsx_bytes).decode("ascii"),
                "mode": "replace",
            },
        )
        self.assertEqual(status, 200, raw.decode("utf-8", errors="ignore"))
        payload = json.loads(raw)
        self.assertEqual(payload["result"]["format"], "xlsx")
        self.assertEqual(payload["result"]["importedCount"], 5)
        w1_by_name = {r["name"]: r["weeks"][0]["shiftCode"] for r in payload["matrix"]["rows"]}
        self.assertEqual(set(w1_by_name.keys()), {"Raj", "Ritwick", "Sibi", "Rahil", "Dino"})
        self.assertEqual(w1_by_name["Sibi"], "A")
        self.assertEqual(w1_by_name["Rahil"], "C")
        self.assertEqual(payload["matrix"]["weeks"][0]["coverage"], {"A": 2, "B": 1, "C": 2})

        # 3. Import 10-employee Name, W1 CSV via contentBase64
        csv_text = (
            "Name,W1,Role,MaxWeeklyHours,HourlyRate\n"
            "Raj,A,Shift Operations,40,28\n"
            "Ritwick,A,Shift Operations,40,28\n"
            "Sibi,C,Shift Operations,40,28\n"
            "Rahil,C,Shift Operations,40,28\n"
            "Dino,B,Shift Operations,40,28\n"
            "Bala,B,Shift Operations,40,28\n"
            "Leon,B,Shift Operations,40,28\n"
            "Kiran,B,Shift Operations,40,28\n"
            "Harish,B,Shift Operations,40,28\n"
            "John,B,Shift Operations,40,28\n"
        )
        status, _, raw = self._req(
            "POST",
            "/api/import/week1",
            {
                "filename": "week1.csv",
                "contentBase64": base64.b64encode(csv_text.encode("utf-8")).decode("ascii"),
                "mode": "replace",
            },
        )
        self.assertEqual(status, 200, raw.decode("utf-8", errors="ignore"))
        p_csv = json.loads(raw)
        self.assertEqual(p_csv["result"]["format"], "csv")
        self.assertEqual(p_csv["result"]["totalEmployees"], 10)
        w1_csv = {r["name"]: r["weeks"][0]["shiftCode"] for r in p_csv["matrix"]["rows"]}
        self.assertEqual(w1_csv["Raj"], "A")
        self.assertEqual(w1_csv["Ritwick"], "A")
        self.assertEqual(w1_csv["Sibi"], "C")
        self.assertEqual(w1_csv["Rahil"], "C")
        for w in p_csv["matrix"]["weeks"]:
            self.assertEqual(w["coverage"], {"A": 2, "B": 6, "C": 2})
        for r in p_csv["matrix"]["rows"]:
            for w in r["weeks"]:
                self.assertFalse(w["hasRepeatViolation"], f"Repeat flag on {r['name']} W{w['weekNumber']}")

        # 4. Export JSON and re-import in merge mode adding 2 more employees
        status, _, exported_json = self._req("GET", "/api/export/json?weekStart=2026-01-05")
        self.assertEqual(status, 200)
        status, _, raw = self._req(
            "POST",
            "/api/import/week1",
            {
                "filename": "exported.json",
                "contentBase64": base64.b64encode(exported_json).decode("ascii"),
                "mode": "replace",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["result"]["totalEmployees"], 10)

        merge_csv = "Name,W1\nArun,B\nVikram,B\n"
        status, _, raw = self._req(
            "POST",
            "/api/import/week1",
            {"filename": "extra.csv", "contentText": merge_csv, "mode": "merge"},
        )
        self.assertEqual(status, 200)
        p_merge = json.loads(raw)
        self.assertEqual(p_merge["result"]["addedCount"], 2)
        self.assertEqual(p_merge["result"]["totalEmployees"], 12)
        self.assertEqual(p_merge["matrix"]["weeks"][0]["coverage"], {"A": 2, "B": 8, "C": 2})

    def test_import_real_user_shift_xlsx_if_present(self):
        real_path = r"C:\Users\Rahil\.gemini\antigravity\brain\3f02cdfe-5a5e-4154-8e4f-a204850afe64\.user_uploaded\media_1798206195017_b7245a55.xlsx"
        if not os.path.exists(real_path):
            return
        from backend.importer import extract_week1_entries

        with open(real_path, "rb") as fh:
            res = extract_week1_entries("Shift.xlsx", fh.read())
        self.assertEqual(res["format"], "xlsx")
        names = [e["name"] for e in res["entries"]]
        self.assertEqual(names, ["Raj", "Ritwick", "Sibi", "Rahil", "Dino"])
        by_name = {e["name"]: e["week1Shift"] for e in res["entries"]}
        self.assertEqual(by_name, {"Raj": "B", "Ritwick": "B", "Sibi": "A", "Rahil": "C", "Dino": "B"})

    def test_vercel_wsgi_app_entrypoint(self):
        import io
        import server as srv

        self.assertTrue(callable(srv.app))
        self.assertIs(srv.application, srv.app)

        def _call(method: str, path: str, query: str = "", body: bytes = b""):
            captured = {}

            def start_response(status, headers):
                captured["status"] = int(status.split(" ", 1)[0])
                captured["headers"] = {k.lower(): v for k, v in headers}

            environ = {
                "REQUEST_METHOD": method,
                "PATH_INFO": path,
                "QUERY_STRING": query,
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": io.BytesIO(body),
            }
            chunks = srv.app(environ, start_response)
            return captured["status"], captured["headers"], b"".join(chunks)

        # Static HTML, CSS, JS
        st, hdr, raw = _call("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("text/html", hdr["content-type"])
        self.assertIn(b"ShiftFlow", raw)

        st, hdr, raw = _call("GET", "/css/styles.css")
        self.assertEqual(st, 200)
        self.assertIn("text/css", hdr["content-type"])

        st, hdr, raw = _call("GET", "/js/app.js")
        self.assertEqual(st, 200)
        self.assertIn("javascript", hdr["content-type"])

        # Health, matrix, template CSV
        st, hdr, raw = _call("GET", "/api/health")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw), {"status": "ok", "storage": "in-memory"})

        st, hdr, raw = _call("GET", "/api/rotation/matrix", "startWeek=1&weeks=6")
        self.assertEqual(st, 200)
        self.assertIn("rows", json.loads(raw))

        st, hdr, raw = _call("GET", "/api/import/template-csv")
        self.assertEqual(st, 200)
        self.assertIn("text/csv", hdr["content-type"])

        # Create employee via POST (then reset so shared store stays clean)
        payload = json.dumps(
            {"name": "WsgiTestEmp", "role": "Shift Operations", "maxWeeklyHours": 40, "hourlyRate": 28}
        ).encode("utf-8")
        st, _, raw = _call("POST", "/api/employees", body=payload)
        self.assertEqual(st, 201)
        self.assertEqual(json.loads(raw)["name"], "WsgiTestEmp")
        _call("POST", "/api/reset")

        # Path traversal blocked
        st, _, _ = _call("GET", "/../server.py")
        self.assertEqual(st, 404)


if __name__ == "__main__":
    unittest.main()
