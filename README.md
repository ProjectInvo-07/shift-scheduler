# ShiftFlow — Shift Allocation Scheduler

A zero-dependency, full-stack **Shift Allocation Scheduler** built with Python 3 (stdlib REST API, in-memory store — **no database required**) and a modern modular HTML/CSS/ES-Module frontend.

## Key Features

- **Fair Turn-Queue Rotation Engine (`2×A & 2×C`, rest `B`)**
  - Every week allocates **2 × `A` (Morning `06:00–14:00`)**, **2 × `C` (Night `22:00–06:00`)**, and **`N − 4` × `B` (Afternoon `14:00–22:00`)** for the full Mon–Fri week (Sat & Sun off).
  - Symmetrical FIFO turn queues guarantee nobody repeats `A` or `C` until every other employee completes their turn in the current round, with **zero consecutive `A→A` or `C→C` repeats**.
  - Clicking any cell in the Rotation Matrix pins **only** your explicit choice (auto-swaps are never locked), evicts over-quota/oldest locks cleanly, and recalculates all future weeks automatically.
- **Week 1 File Import (`.xlsx`, `.csv`, `.tsv`, `.json`)**
  - Click **Import W1 (CSV / Excel)** on the Rotation Matrix to upload:
    - **Excel daily grid** (e.g. `Shift.xlsx`: `Name` + `Monday…Sunday` columns)
    - **Simple table** (`Name, W1` + optional `Role, MaxWeeklyHours, HourlyRate`)
    - **ShiftFlow JSON** export
  - Choose **Replace current team** or **Merge / add** into the existing team.
  - Zero external libraries needed — `.xlsx` is parsed directly with Python stdlib `zipfile` + `xml.etree.ElementTree`.
- **Interactive Weekly Roster, Team, Templates & Analytics**
  - Manage employees, phases, availability, time off, templates, conflict checks, CSV/JSON exports, and Reset Demo.

## Project Structure

```text
shift-scheduler/
├── backend/
│   ├── __init__.py
│   ├── importer.py      # Zero-dependency .xlsx / .csv / .tsv / .json Week 1 importer
│   ├── models.py        # Constants, shift codes, overnight interval helpers & validators
│   ├── rotation.py      # Stateful Fair Turn-Queue Engine & cascade recalculation
│   ├── scheduler.py     # Conflict detection, candidate scoring, MRV allocator, CSV export
│   └── store.py         # Thread-safe in-memory store with seeded demo data
├── static/
│   ├── index.html       # SPA shell (zero external CDNs)
│   ├── css/
│   │   └── styles.css   # Modern responsive SaaS design system
│   └── js/
│       ├── api.js       # REST API client + helpers
│       ├── app.js       # Central controller & routing
│       ├── rotationView.js
│       ├── rosterView.js
│       ├── teamView.js
│       ├── templatesView.js
│       ├── analyticsView.js
│       └── modals.js    # Import W1, Week Shift, Shift, Employee & Template modals
├── tests/
│   └── test_scheduler.py # Unit + live HTTP integration tests
├── server.py            # ThreadingHTTPServer REST API + static server (reads PORT/HOST)
├── run.ps1              # PowerShell local launcher
├── requirements.txt     # Zero third-party dependencies
├── Procfile             # PaaS start command
├── render.yaml          # One-click free Render deployment blueprint
└── README.md
```

## Quick Start (Local)

From PowerShell:

```powershell
cd C:\Users\Rahil\.gemini\antigravity\scratch\shift-scheduler
.\run.ps1
```

Or run directly with Python 3.10+:

```powershell
python server.py 8000
```

Then open **http://127.0.0.1:8000**.

> **Note:** State is kept strictly in memory (no DB). Restarting the server resets data to the default demo team. Use **Export Excel CSV / Export JSON** to save snapshots and **Import W1 (CSV / Excel)** to load them back anytime.

## REST API Summary

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Health check |
| `GET` | `/api/state?weekStart=YYYY-MM-DD` | Full state + conflict/coverage analysis for a week |
| `GET` | `/api/rotation/matrix?startWeek=1&weeks=12` | Multi-week rotation matrix |
| `POST` | `/api/rotation/apply` | Materialize rotation into shifts |
| `POST` | `/api/rotation/preset` | Switch rotation preset |
| `POST` | `/api/schedule/assign-week-shift` | Manually change an employee's shift & cascade forward |
| `GET` | `/api/import/template-csv` | Download sample Week 1 CSV template |
| `POST` | `/api/import/week1` | Import Week 1 schedule from `.xlsx`, `.csv`, `.tsv`, or `.json` |
| `GET` / `POST` | `/api/employees` | List / create employees |
| `PUT` / `DELETE` | `/api/employees/<id>` | Update / delete employee |
| `GET` / `POST` | `/api/templates` | List / create shift templates |
| `PUT` / `DELETE` | `/api/templates/<id>` | Update / delete template |
| `POST` | `/api/shifts` | Create a shift |
| `PUT` / `DELETE` | `/api/shifts/<id>` | Update / delete a shift |
| `POST` | `/api/shifts/candidates` | Rank employees live for a shift |
| `POST` | `/api/schedule/auto-allocate` | Auto-allocate open or all shifts in a week |
| `POST` | `/api/schedule/generate-week` | Generate missing shifts from templates (idempotent) |
| `POST` | `/api/schedule/clear-assignments` | Clear assignments for a week |
| `PUT` | `/api/settings` | Update scheduler rules |
| `POST` | `/api/reset` | Reset demo data |
| `GET` | `/api/export/rotation-csv?startWeek=1&weeks=12` | Export Excel-compatible rotation CSV |
| `GET` | `/api/export/csv?weekStart=YYYY-MM-DD` | Download weekly roster CSV |
| `GET` | `/api/export/json?weekStart=YYYY-MM-DD` | Download full week snapshot as JSON |

## Running Tests

```powershell
python -m unittest discover -s tests -v
```

## Push to GitHub

```powershell
cd C:\Users\Rahil\.gemini\antigravity\scratch\shift-scheduler
git init
git add .
git commit -m "Initial commit: ShiftFlow scheduler with Week 1 import"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

## Deploy Free

### Option 1: Render.com (Recommended — uses `render.yaml`)
1. Push the repository to GitHub.
2. Go to [render.com](https://render.com) → **New +** → **Blueprint** (or **Web Service**).
3. Connect your GitHub repo (`render.yaml` auto-configures `runtime: python`, `plan: free`, `startCommand: python server.py`, health check `/api/health`).
4. Click **Deploy** — Render gives you a free `https://<app>.onrender.com` URL. *(Free tier sleeps after 15 min idle and resets in-memory data when waking/redeploying.)*

### Option 2: PythonAnywhere (Always-on free subdomain)
1. Upload/clone the repo on [pythonanywhere.com](https://www.pythonanywhere.com).
2. Configure a WSGI app wrapping `server.py` (or run `server.py` on a paid/always-on task).

### Option 3: Railway / Fly.io
- `Procfile` (`web: python server.py`) and automatic `PORT` / `0.0.0.0` binding are already configured in `server.py`.
