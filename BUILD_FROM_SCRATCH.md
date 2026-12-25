# ShiftFlow — Complete Build-From-Scratch Specification

This document is a complete, self-contained blueprint to recreate **ShiftFlow** (a zero-dependency Shift Allocation Scheduler with a Fair Turn-Queue Engine and Week 1 Excel/CSV/JSON importer) from scratch using only **Python 3.10+ stdlib** and **vanilla HTML/CSS/ES Modules**.

---

## 1. Product Overview & Hard Constraints

- **Purpose:** Allocate week-wise shifts (`A` = Morning, `B` = Afternoon, `C` = Night) fairly across any team size (`N ≥ 4`), guarantee strict rotational turns without consecutive `A→A` or `C→C` repeats, allow manual overrides with automatic forward recalculation, and import Week 1 rosters from Excel/CSV/JSON.
- **Hard Technical Constraints:**
  - **Backend:** Python 3.10+ standard library only (`http.server`, `json`, `csv`, `io`, `zipfile`, `xml.etree.ElementTree`, `base64`, `threading`, `datetime`, `itertools`, `uuid`, `re`). Zero `pip` packages.
  - **Storage:** Thread-safe in-memory `StateStore` (`threading.RLock`). **No database.** Restarting the server resets state to seeded demo data.
  - **Frontend:** Vanilla HTML5, CSS3, and native ES Modules (`<script type="module">`). **No Node.js, no build step, no external CDNs, no frameworks.**
  - **Week-Wise Rule:** Every employee holds **one single shift code** for the entire Monday–Friday work week (`Sat` and `Sun` are off).

---

## 2. Project Directory Tree

```text
shift-scheduler/
├── backend/
│   ├── __init__.py          # Package marker
│   ├── models.py            # Constants, shift codes, presets, date/interval math, validators
│   ├── rotation.py          # Stateful Fair Turn-Queue Engine, cascade overrides, matrix, Excel CSV export
│   ├── scheduler.py         # Conflict engine, candidate scoring, MRV auto-allocator, weekly CSV export
│   ├── importer.py          # Zero-dependency .xlsx / .csv / .tsv / .json Week 1 importer & CSV template
│   └── store.py             # Thread-safe in-memory StateStore (CRUD, presets, import/export, manual_week_locks)
├── static/
│   ├── index.html           # SPA shell with topbar tabs, modal root, toast container
│   ├── css/
│   │   └── styles.css       # Responsive SaaS design system, shift badges, matrix, dropzone
│   └── js/
│       ├── api.js           # REST client wrapper + escapeHtml + date/hour formatters
│       ├── app.js           # Central state controller, tab routing, events, toasts
│       ├── rotationView.js  # Week-wise Rotation Matrix (Weekly Summary & Daily Excel Grid)
│       ├── rosterView.js    # Weekly Roster (By Employee & By Shift Slot views, quick A|B|C switcher)
│       ├── teamView.js      # Employee CRUD, phases, Mon-Sun availability grid, time-off dates
│       ├── templatesView.js # Reusable shift templates & global scheduler rules
│       ├── analyticsView.js # KPIs, fairness bars, daily coverage stacked bars, role/cost breakdown
│       └── modals.js        # Modals: Import W1, Set Week Shift, Employee, Shift (live candidates), Template
├── tests/
│   └── test_scheduler.py    # 12 unit & live HTTP integration tests
├── server.py                # ThreadingHTTPServer REST API + static file server (PORT/HOST aware)
├── run.ps1                  # Windows PowerShell launcher
├── requirements.txt         # Comment noting zero third-party dependencies
├── Procfile                 # web: python server.py
├── render.yaml              # One-click free Render.com deployment blueprint
├── .gitignore               # Python, venv, env, OS, and *.zip ignores
├── README.md                # User docs, API table, Git push & free deploy instructions
└── BUILD_FROM_SCRATCH.md    # This specification
```

---

## 3. Data Models, Constants & Presets (`backend/models.py`)

### 3.1 Shift Codes (`SHIFT_CODE_DEFS`)

| Code | Name | Period | Start | End | Duration | Notes |
| :---: | :--- | :--- | :---: | :---: | :---: | :--- |
| `A` | Morning | `Morning` | `06:00` | `14:00` | 8h | Fixed quota: `targetACount` (default `2`/week) |
| `B` | Afternoon | `Afternoon` | `14:00` | `22:00` | 8h | All remaining employees (`N - A - C`) |
| `C` | Night | `Night` | `22:00` | `06:00` | 8h | Overnight; ends next calendar day (`+1 day`) |

### 3.2 Roles & Week Constants

- `ROLES = ["Shift Operations", "Shift Lead", "Operations Specialist", "Support Associate", "Field Technician"]`
- `PERIODS = ["Morning", "Afternoon", "Night"]`
- `DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]`
- `DEFAULT_ANCHOR_WEEK = "2026-01-05"` (Monday, Week 1 of 2026)

### 3.3 Rotation Presets (`ROTATION_PRESETS`)

| Preset ID | Mode | Auto-Scale | Unique A/C | Targets | Description |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `dynamic_2a_2c` *(default)* | Turn Queue | Yes | Yes | `2A, 2C` | Exact `2×A`, `2×C`, rest `B` every week; strict FIFO rounds |
| `dynamic_fair_ac` | Turn Queue | Yes | Yes | `1A, 1C` | `1×A`, `1×C`, rest `B` per week (`N`-week full round) |
| `excel_dynamic` | Modulo | Yes | Yes | `1A, 1C` | Dynamic `C→A→B…B` scaled to `N` employees |
| `dynamic_no_repeat` | Modulo | Yes | No | `1A, 2C` | Strict no consecutive identical shifts (even `B`) |
| `no_repeat_4w` | Modulo | No | No | `1A, 1C` | Fixed 4-week `B→C→B→A` (W5 repeats W1) |
| `balanced_3w` | Modulo | No | No | `2A, 2C` | Fixed 3-week `B→C→A` equal share |
| `excel_5w` | Modulo | No | Yes | `1A, 1C` | Fixed 5-week Excel `C→A→B→B→B` for 5 staff |

### 3.4 Core Entity Schemas

- **Employee:**
  ```json
  {
    "id": "emp_raj",
    "name": "Raj",
    "role": "Shift Operations",
    "email": "raj@shiftflow.local",
    "maxWeeklyHours": 40,
    "hourlyRate": 28,
    "preferredShift": "Afternoon",
    "rotationOffset": 1,
    "inRotation": true,
    "availability": {
      "0": ["Morning", "Afternoon", "Night"],
      "1": ["Morning", "Afternoon", "Night"],
      "2": ["Morning", "Afternoon", "Night"],
      "3": ["Morning", "Afternoon", "Night"],
      "4": ["Morning", "Afternoon", "Night"],
      "5": [],
      "6": []
    },
    "timeOffDates": []
  }
  ```
- **Template:** `{ id, name, role, startTime, endTime, requiredCount, days: [0..4] }`
- **Shift:** `{ id, templateId, shiftCode ("A"|"B"|"C"|null), title, date ("YYYY-MM-DD"), role, startTime ("HH:MM"), endTime ("HH:MM"), employeeId (str|null), notes }`
- **Settings:**
  ```json
  {
    "minRestHours": 10,
    "allowOvertimeFallback": false,
    "rotationAnchorWeek": "2026-01-05",
    "rotationPreset": "dynamic_2a_2c",
    "rotationCycle": ["A", "C", "A", "C", "B"],
    "autoScaleCycle": true,
    "uniqueTurnAC": true,
    "targetACount": 2,
    "targetCCount": 2,
    "noConsecutiveSameShift": false,
    "weekWiseShifts": true,
    "workDays": [0, 1, 2, 3, 4]
  }
  ```
- **Seeded Demo Team (5 employees):** `Sibi` (offset 0), `Raj` (1), `Rahil` (2), `Ritwick` (3), `Dino` (4).
- **Overnight Interval Math:** For `shift_interval(shift)`, parse `start_dt = date + startTime` and `end_dt = date + endTime`; if `end_dt <= start_dt`, add `timedelta(days=1)`. `shift_duration_hours` returns `(end_dt - start_dt) / 3600` rounded to 2 decimals.

---

## 4. Stateful Fair Turn-Queue Engine (`backend/rotation.py`)

### 4.1 Invariants (for any `N ≥ 4` with `2A / 2C / rest B`)

1. **Exact Weekly Coverage:** Every week assigns `target_a` × `A`, `target_c` × `C`, and `N - target_a - target_c` × `B`. (Edge caps: `N=1 → 1A/0C`, `N=2 or 3 → 1A/1C`.)
2. **Symmetrical Fair Turn Queues:** Separate running counters for morning (`count_a`, `last_a`) and night (`count_c`, `last_c`). Nobody repeats `A` (or `C`) until every other employee completes their turn in the current round (`roundWeeks = ceil(N / target_a)`).
3. **Fairness Spread ≤ 1:** At every week `W ∈ 1..52`, `max(count_a) - min(count_a) ≤ 1` and `max(count_c) - min(count_c) ≤ 1`.
4. **Even-`N` Exact Rounds:** Whenever `N` is even and `target_a == target_c == 2`, every block of `N / 2` weeks gives every employee **exactly `1×A` and `1×C`**.
5. **Zero Consecutive Repeats:** No employee ever gets `A → A` or `C → C` across adjacent weeks.
6. **Strict FIFO Rotational Order:** Once everyone finishes a round, longest-waiting employees (`last_a` / `last_c` oldest first) go next — so Round 2 repeats Round 1 in exact order (e.g., for `N=8`, `W5==W1, W6==W2, W7==W3, W8==W4`).

### 4.2 Joint `(set_A, set_C)` Combination Solver

Inside `generate_turn_queue_schedule(num_weeks, employees, settings, manual_locks)`:

- Sort `rot_employees` by `(rotationOffset, name)`.
- For each week `w = 1..num_weeks`:
  1. Apply any explicit `manual_locks[w][eid] = code` first.
  2. Compute `need_a = max(0, target_a - locked_a)` and `need_c = max(0, target_c - locked_c)`.
  3. For `len(unassigned) <= 14` and `need_a + need_c <= 6`, iterate over all disjoint pairs `(sa, sc)` from `combinations(unassigned, need_a)` × `combinations(remaining, need_c)` and **minimize** this exact lexicographic tuple:
     ```python
     (gap_over, consec, unfair, strand_risk, wait, both_due, flip, tie)
     ```
     Where:
     - `gap_over`: total amount by which `(max(new_ca) - min(new_ca))` or `(max(new_cc) - min(new_cc))` exceeds `1`.
     - `consec`: count of `eid in sa` with `last_shift[eid] == "A"` plus `eid in sc` with `last_shift[eid] == "C"`.
     - `unfair`: `sum(count_a[eid] - min_ca for eid in sa) + sum(count_c[eid] - min_cc for eid in sc)`.
     - `strand_risk`: `1` if `rem_a_due <= target_a and rem_c_due <= target_c and union_due < rem_a_due + rem_c_due`, else `0` (prevents stranding an employee who needs both `A` and `C` on the final week of a round).
     - `wait`: `sum(last_a[eid] for eid in sa) + sum(last_c[eid] for eid in sc)` — **strictly ranked BEFORE `both_due` and `flip` so FIFO rotational order is preserved!**
     - `both_due`: count of employees still tied at both `min(new_ca)` and `min(new_cc)`.
     - `flip`: direct `A↔C` adjacent-week transitions.
     - `tie`: sorted `order_idx` tuple for `sa` + `sc`.
  4. For large teams (`len(unassigned) > 14` or `need_a + need_c > 6`), use a fast greedy fallback sorted by `(count, is_same_as_last, -other_count, is_other_last, last_week, order_idx)`.
  5. Assign all remaining unassigned employees to `B`.
  6. Update `count_a`, `last_a`, `count_c`, `last_c`, and `last_shift`.

### 4.3 Manual Override & Cascading Recalculation (`cascade_week_shift_change`)

Critical anti-ping-pong rules:

1. Compute `pre_sched` up to `w_num` before applying the edit. If `cur_week_map[e_id] == code`, return a no-op dict.
2. **Clear future locks strictly after `w_num`** (`k > w_num`) so all future weeks recalculate cleanly.
3. **Never lock auto-swapped partners.** Record **only** the employee the user explicitly clicked in `manual_locks[w_num]`, refreshing its recency via Python `dict` insertion order (`w_lock.pop(e_id, None); w_lock[e_id] = code`).
4. **Enforce quota feasibility among explicit locks only:**
   - Compute `pre_before_stats` from Weeks `1..w_num - 1` (or `{}` when `w_num == 1`).
   - If `code in ("A", "C")` and `len(locked_on_code) + 1 > target_cnt`: sort `locked_on_code` by `(-pre_before_stats[eid][count_key], lock_keys.index(eid))` — evicting anyone already ahead/repeating on that shift first, then the oldest explicit pin — and pop `excess` victims from `w_lock`.
   - If `code == "B"` and `len(locked_on_b) + 1 > N - target_a - target_c`: pop the oldest `excess` entries from `w_lock`.
5. Save `manual_locks[w_num] = w_lock` (or delete key if empty).
6. Re-run `generate_turn_queue_schedule` to get `post_week_map`; populate `swappedWith` by diffing `cur_week_map` vs `post_week_map` for all `other != e_id`.
7. Re-materialize shifts through `max(12, w_num + N, furthest_existing_rotation_week)` (capped at `52`).

> **Why this matters:** When shrinking a team or overriding `W4` (e.g., `Bala` repeating `C` vs `Harish` and `John` needing `C`), auto-swaps never pollute `manual_locks`, and explicit repeat pins are evicted before newer pins — completely eliminating ping-pong traps.

---

## 5. Conflict Engine & MRV Auto-Allocator (`backend/scheduler.py`)

`analyze_week(week_start, all_shifts, employees, settings)` checks target week plus a 1-day buffer on each side (for overnight rest across week boundaries) and emits structured conflicts:

| Type | Severity | Trigger |
| :--- | :---: | :--- |
| `ROLE_MISMATCH` | `error` | `emp.role != shift.role` |
| `TIME_OFF` | `error` | `shift.date in emp.timeOffDates` |
| `UNAVAILABLE` | `error` | Shift period not in `emp.availability[weekday]` |
| `DOUBLE_BOOKING` | `error` | Overlapping intervals for the same employee |
| `MIXED_WEEK_SHIFT` | `error` | Employee holds >1 distinct shift code within Mon–Fri |
| `CONSECUTIVE_SAME_SHIFT` | `error` | Same shift as previous week when `noConsecutiveSameShift=True` |
| `DUPLICATE_TURN_SHIFT` | `error` | More than `targetACount` / `targetCCount` on `A` / `C` in the week |
| `EARLY_TURN_REPEAT` | `error` | Repeated `A` or `C` within the current round window |
| `INSUFFICIENT_REST` | `warning` | Rest gap between adjacent shifts `< minRestHours` |
| `OVERTIME` | `warning` | Weekly hours exceed `maxWeeklyHours` |
| `UNASSIGNED` | `info` | Shift has `employeeId = None` |

`auto_allocate_week` uses Most-Restricted-Variable (`MRV`) ordering (shifts with fewest valid candidates first), fairness scoring (fewest hours first, preferred shift bonus), and optional overtime fallback.

---

## 6. Zero-Dependency Week 1 File Importer (`backend/importer.py`)

- **Auto-detection:** `.xlsx` (extension or `PK\x03\x04` magic bytes), `.json` (extension or leading `{`/`[`), else `.csv`/`.tsv`/`.txt`. Rejects legacy `.xls` with a clear message telling users to save as `.xlsx` or `.csv`.
- **Excel `.xlsx` Parser (`parse_xlsx_rows`):**
  - Uses `zipfile.ZipFile` + `xml.etree.ElementTree`, stripping `{namespace}` prefixes for Excel / LibreOffice / Google Sheets compatibility.
  - Reads `xl/sharedStrings.xml` (`<si>` → concatenate all `<t>` text) and `xl/worksheets/sheet1.xml` (or first matching `sheet*.xml`).
  - Maps Excel column references (`A..Z`, `AA..`) to exact 0-based indices so blank columns never shift values. Supports `t="s"`, `t="inlineStr"`, `t="b"`, and raw `<v>`.
- **CSV / TSV Parser (`parse_csv_rows`):**
  - Decodes `utf-8-sig` (fallback `latin-1`), sniffs delimiter among `,\t;` (fallback `,`).
- **Shift Normalization:** `A` / `Morning` / `M` → `"A"`, `B` / `Afternoon` / `General` → `"B"`, `C` / `Night` / `N` → `"C"` (including prefixed forms like `"A · Morning"`).
- **Supported Layouts:**
  1. **Excel Daily Grid (e.g. `Shift.xlsx`):** `Name` + `Monday…Sunday` (reads only the first 5 weekday columns for Week 1; skips legend rows like `A | Morning`, `B | Afternoon`, `C | Night` and `Coverage Check`/`Total` rows).
  2. **Simple Table:** `Name, W1` (+ optional `Role, Email, MaxWeeklyHours, HourlyRate`).
  3. **Headerless 2-Column:** `Name, ShiftCode`.
  4. **JSON:** ShiftFlow exported JSON (`{employees, shifts}` — infers W1 from earliest week) or array of `{name, shift}`.
- **Import Modes (`StateStore.import_week1_data`):**
  - `replace`: clears `manual_week_locks` and `shifts`, creates employees in imported row order (`rotationOffset = idx`), pins imported `A` and `C` up to quota in `manual_week_locks[1]` (warnings emitted if > quota), and auto-fills any remaining `A`/`C` slot fairly via Turn-Queue.
  - `merge`: matches existing employees case-insensitively (updates metadata) or appends new staff, clears future locks `> 1`, updates W1 pins (`B` unpins), trims oldest excess pins, normalizes unique offsets, and re-syncs 12+ weeks.
- **Template Generator:** `build_week1_template_csv()` returns a 10-employee CSV (`Name,W1,Role,MaxWeeklyHours,HourlyRate`) with `2×A`, `2×C`, `6×B`.

---

## 7. Complete REST API Contract (`server.py`)

- Built with `ThreadingHTTPServer` (`allow_reuse_address = True`), serves `static/` with `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- JSON body limit: **10 MB** (supports base64-encoded `.xlsx` uploads).
- Host/Port binding: reads `PORT` env var (CLI arg overrides), defaults `HOST` to `0.0.0.0` when `PORT` is set or `127.0.0.1` locally.

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Health check (`{"status":"ok","storage":"in-memory"}`) |
| `GET` | `/api/state?weekStart=YYYY-MM-DD` | Full state + week analysis |
| `GET` | `/api/rotation/matrix?startWeek=1&weeks=12` | Multi-week rotation matrix & coverage |
| `POST` | `/api/rotation/apply` | Materialize rotation across `startWeek..+numWeeks` |
| `POST` | `/api/rotation/preset` | Switch active rotation preset |
| `POST` | `/api/schedule/assign-week-shift` | Manual week shift change (`cascadeFuture=True`) |
| `GET` | `/api/import/template-csv` | Download `shiftflow-week1-template.csv` |
| `POST` | `/api/import/week1` | Import `{filename, contentBase64|contentText, mode, anchorWeek}` |
| `GET`/`POST` | `/api/employees` | List / create employees (auto-rescales rotation) |
| `PUT`/`DELETE` | `/api/employees/<id>` | Update / delete employee (cleans locks, re-syncs) |
| `GET`/`POST` | `/api/templates` | List / create shift templates |
| `PUT`/`DELETE` | `/api/templates/<id>` | Update / delete template |
| `POST` | `/api/shifts` | Create shift |
| `PUT`/`DELETE` | `/api/shifts/<id>` | Update / delete shift |
| `POST` | `/api/shifts/candidates` | Rank candidates live for a shift |
| `POST` | `/api/schedule/auto-allocate` | MRV auto-allocate (`open` or `all`) |
| `POST` | `/api/schedule/generate-week` | Idempotently create missing shifts from templates |
| `POST` | `/api/schedule/clear-assignments` | Clear assignments in target week |
| `PUT` | `/api/settings` | Update scheduler rules |
| `POST` | `/api/reset` | Reset in-memory state to 5-employee demo data |
| `GET` | `/api/export/rotation-csv?startWeek=1&weeks=12` | Download Excel-layout rotation CSV |
| `GET` | `/api/export/csv?weekStart=YYYY-MM-DD` | Download weekly roster CSV |
| `GET` | `/api/export/json?weekStart=YYYY-MM-DD` | Download full JSON snapshot |

---

## 8. Frontend UI & UX Specification (`static/`)

- **Topbar:** Brand logo + `In-Memory · No DB` pill, 5 navigation tabs (`Rotation Matrix`, `Weekly Roster`, `Team & Availability`, `Templates & Rules`, `Analytics`), `Export CSV`, `Export JSON`, `Reset Demo`. Responsive `@media (max-width: 1280px)` collapses padding/pill so nothing clips on laptop widths.
- **Rotation Matrix (`rotationView.js`):**
  - Header actions: **Import W1 (CSV / Excel)**, **Export Excel CSV**, **Apply W{start}–W{end} to Calendar**.
  - Toolbar: Pattern preset selector, prev/next week nav, `Week 1` jump, span buttons (`W1–W{full}`, `12W`, `52W`), layout toggle (`Weekly Summary` / `Daily Excel Grid`).
  - Status strip: `Fair Turn Queue · 2×A & 2×C / Week · Rest B`, team count + round length badge, `A`/`B`/`C`/`Off` legend.
  - Summary cells: clickable badges opening `Set Week Shift` modal; shows **blue dot** for explicit manual override, **red dot** for repeat violation, **amber dot** for mixed week; highlights `W5`; bottom `Coverage Check` row (`2A/{N-4}B/2C`).
- **Weekly Roster (`rosterView.js`):** `By Employee` (with inline `A | B | C` week switcher, hours progress bar, time-off/unavail shading) and `By Shift Slot` views, conflict drawer, MRV auto-allocate buttons.
- **Team & Availability (`teamView.js`):** Employee cards/table, role filter, add/edit/delete, phase offset selector, Mon–Sun × M/A/N toggle grid, time-off dates.
- **Templates & Rules (`templatesView.js`):** Template CRUD, generate week button, `minRestHours` and `allowOvertimeFallback` settings.
- **Analytics (`analyticsView.js`):** KPI cards, employee workload fairness bars, daily stacked coverage chart, role/cost breakdown.
- **Modals (`modals.js`):** `openImportWeek1Modal` (drag-and-drop file picker, `replace`/`merge` radio, anchor Monday input, sample CSV download), `openWeekShiftModal` (shows swap preview sorted alphabetically to match backend tie-break), `openEmployeeModal`, `openShiftModal` (live candidate rankings), `openTemplateModal`.
- **Helpers (`api.js`):** `formatWeekRange` formats date ranges safely with explicit UTC fields (`{ month: "short", day: "numeric", timeZone: "UTC" }`, never passing `month: undefined`).

---

## 9. Step-by-Step Build Order & Verification Suite

1. Create `backend/__init__.py` and `backend/models.py` (constants, presets, interval math, validators).
2. Create `backend/rotation.py` (Turn-Queue engine, joint solver, explicit-only lock cascade, matrix, Excel CSV export).
3. Create `backend/scheduler.py` (conflict checks, candidate scorer, MRV allocator, weekly CSV export).
4. Create `backend/importer.py` (`.xlsx`/`.csv`/`.tsv`/`.json` parser, template CSV generator).
5. Create `backend/store.py` (thread-safe `StateStore` with `_sync_dynamic_rotation` scanning furthest materialized rotation week so shrinking team size never leaves stale future shifts).
6. Create `server.py` (REST API, 10 MB body limit, static MIME types, `PORT`/`HOST` auto-binding).
7. Create `static/` (`index.html`, `css/styles.css`, and the 8 ES modules in `static/js/`).
8. Create `tests/test_scheduler.py` covering all **12 required tests**:
   - `test_turn_queue_fairness_even_and_odd_n_4_to_10` (`N = 4..12` across 52 weeks: exact `2A/(N-4)B/2C`, 0 consecutive repeats, spread ≤ 1, exact even rounds).
   - `test_ritwick_and_bala_w1_a_wait_for_all_others` (`N = 6` symmetrical `A` and `C` rounds).
   - `test_manual_change_recalculates_fairly_without_consecutive_repeats` (cascading edits at W2 & W4).
   - `test_strict_fifo_rotational_order_after_manual_w2_override` (`N = 8`, `W5==W1..W12==W8`, 0 red dots).
   - `test_no_auto_swap_lock_pollution_john_and_harish_w4_c` (`N = 10`, W1–W3 pinned, `Bala=C` evicted cleanly when `Harish=C` & `John=C` are set in W4 — zero ping-pong, zero repeat flags).
   - `test_other_presets_still_work` (`dynamic_fair_ac`, `excel_5w`).
   - `test_overnight_shift_interval_and_duration` & `test_all_conflict_types_detected`.
   - `test_http_add_employees_and_manual_cascade` & `test_static_assets_served` (case-insensitive `Content-Type` header lookup).
   - `test_import_week1_xlsx_csv_json_and_template` & `test_import_real_user_shift_xlsx_if_present`.

Run verification:
```powershell
python -m compileall -q backend server.py tests
python -m unittest discover -s tests -v
```

---

## 10. Packaging, Git & Free Deployment

### Deploy Config Files
- **`.gitignore`:** `__pycache__/`, `*.py[cod]`, `*$py.class`, `.venv/`, `venv/`, `env/`, `.env`, `.DS_Store`, `Thumbs.db`, `*.zip`, `*.log`
- **`requirements.txt`:** `# Zero third-party dependencies — Python 3.10+ standard library only`
- **`Procfile`:** `web: python server.py`
- **`render.yaml`:**
  ```yaml
  services:
    - type: web
      name: shiftflow
      runtime: python
      plan: free
      buildCommand: ""
      startCommand: python server.py
      healthCheckPath: /api/health
  ```

### Push to GitHub
```powershell
git init
git add .
git commit -m "Initial commit: ShiftFlow scheduler with Week 1 import"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

### Deploy Free on Render.com
1. Sign in at [render.com](https://render.com) with GitHub.
2. Click **New +** → **Blueprint** (or **Web Service**) and select the repo.
3. Render reads `render.yaml` (`plan: free`, `startCommand: python server.py`, health check `/api/health`) and deploys to `https://<app>.onrender.com`.
4. Note: Render free tier sleeps after ~15 min idle and resets in-memory state on wake/redeploy — export CSV/JSON to back up and re-import with **Import W1 (CSV / Excel)**.

---

## 11. Copy-Paste AI Rebuild Prompt

> Build the complete **ShiftFlow** Shift Allocation Scheduler web app following `BUILD_FROM_SCRATCH.md` exactly:
> - Use **Python 3.10+ standard library only** (zero `pip` packages, in-memory `StateStore`, no database) and **vanilla HTML/CSS/ES Modules** (zero Node.js, no CDNs).
> - Implement the **Stateful Fair Turn-Queue Engine** (`2×A`, `2×C`, rest `B` per week for any `N ≥ 4`) with the exact joint `(set_A, set_C)` scoring tuple `(gap_over, consec, unfair, strand_risk, wait, both_due, flip, tie)` so nobody repeats `A`/`C` before all others finish and Round 2 repeats Round 1 in strict FIFO order.
> - In `cascade_week_shift_change`, **never lock auto-swapped partners**; track only explicit user pins ordered by recency, evict ahead/repeating pins then oldest pins when over quota, clear locks strictly after `w_num`, and recalculate forward through week 52.
> - Implement the zero-dependency **Week 1 importer** supporting `.xlsx` (stdlib `zipfile` + XML), `.csv`/`.tsv`, and `.json` (`replace` and `merge` modes) plus `/api/import/template-csv`.
> - Build all 5 UI views (`Rotation Matrix`, `Weekly Roster`, `Team & Availability`, `Templates & Rules`, `Analytics`), all 5 modals, deployment files (`render.yaml`, `Procfile`, `requirements.txt`, `.gitignore`), and all 12 unit + live HTTP tests in `tests/test_scheduler.py`. Verify `compileall` and `unittest` pass `12/12 OK`.
