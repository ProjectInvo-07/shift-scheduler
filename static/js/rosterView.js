/**
 * Roster View — toolbar, KPIs, allocation banner, conflicts panel,
 * By-Employee grid, and By-Shift-Slot grid.
 */

import {
  DAY_LABELS,
  PERIODS,
  escapeHtml,
  formatCurrency,
  formatShortDate,
  formatWeekRange,
  initials,
  roleClass,
  shiftDurationHours,
  shiftPeriod,
} from "./api.js";

function buildShiftConflictMap(conflicts) {
  const map = new Map();
  for (const c of conflicts || []) {
    if (c.severity === "info") continue;
    const ids = c.shiftIds?.length ? c.shiftIds : c.shiftId ? [c.shiftId] : [];
    for (const sid of ids) {
      const prev = map.get(sid);
      if (!prev || (c.severity === "error" && prev.severity !== "error")) {
        map.set(sid, { severity: c.severity, messages: [c.message] });
      } else {
        prev.messages.push(c.message);
      }
    }
  }
  return map;
}

function getTodayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function renderShiftCard(shift, empMap, conflictMap, showEmployeeName = false) {
  const isOpen = !shift.employeeId || !empMap.has(shift.employeeId);
  const rc = roleClass(shift.role);
  const codeCls = shift.shiftCode ? `code-${shift.shiftCode}` : rc;
  const codeBadge = shift.shiftCode
    ? `<span class="code-badge shift-code-${escapeHtml(shift.shiftCode)}" style="min-width:19px;height:17px;font-size:10px;padding:0 4px;">${escapeHtml(shift.shiftCode)}</span>`
    : "";
  const dur = shiftDurationHours(shift);
  const period = shiftPeriod(shift.startTime);
  const conf = conflictMap.get(shift.id);
  const tooltip = conf ? conf.messages.join(" • ") : `${shift.title} · ${dur}h`;
  const dotHtml = conf
    ? `<span class="conflict-dot ${conf.severity}" title="${escapeHtml(tooltip)}"></span>`
    : "";

  if (isOpen) {
    return `
      <button type="button" class="shift-card open-slot" data-action="edit-shift" data-shift-id="${escapeHtml(shift.id)}" title="${escapeHtml(tooltip)}">
        <div class="shift-card-top">
          <span class="shift-time">${escapeHtml(shift.startTime)}–${escapeHtml(shift.endTime)}</span>
          <span class="pill pill-warning" style="padding:0 5px;font-size:9.5px;">Open</span>
        </div>
        <div class="shift-title">${escapeHtml(shift.title)}</div>
        <div class="shift-sub">
          <span>${codeBadge || escapeHtml(shift.role)}</span>
          <span>${dur}h</span>
        </div>
      </button>
    `;
  }

  const emp = empMap.get(shift.employeeId);
  return `
    <button type="button" class="shift-card ${codeCls}" data-action="edit-shift" data-shift-id="${escapeHtml(shift.id)}" title="${escapeHtml(tooltip)}">
      <div class="shift-card-top">
        <span class="shift-time">${escapeHtml(shift.startTime)}–${escapeHtml(shift.endTime)}</span>
        <span style="display:flex;align-items:center;gap:4px;">${codeBadge}${dotHtml}</span>
      </div>
      <div class="shift-title">${escapeHtml(shift.title)}</div>
      <div class="shift-sub">
        <span>${showEmployeeName ? escapeHtml(emp.name) : escapeHtml(period)}</span>
        <span>${dur}h</span>
      </div>
    </button>
  `;
}

function renderAllocationBanner(banner) {
  if (!banner) return "";
  const hasUnfilled = banner.unfilledCount > 0;
  const cls = hasUnfilled ? "banner-warning" : "banner-success";
  const scopeLabel = banner.scope === "all" ? "Re-allocated week" : "Auto-allocated open shifts";
  const unfilledList = hasUnfilled
    ? `<ul class="banner-unfilled">
        ${banner.unfilled
          .slice(0, 6)
          .map(
            (u) =>
              `<li><strong>${escapeHtml(u.date)} ${escapeHtml(u.startTime)}–${escapeHtml(u.endTime)}</strong> ${escapeHtml(u.title)} (${escapeHtml(u.role)}): ${escapeHtml(u.reason)}</li>`
          )
          .join("")}
        ${banner.unfilled.length > 6 ? `<li>…and ${banner.unfilled.length - 6} more.</li>` : ""}
      </ul>`
    : "";

  return `
    <div class="banner ${cls}">
      <div class="banner-head">
        <span class="banner-title">
          ${scopeLabel}: assigned <strong>${banner.assignedCount}</strong> shift${banner.assignedCount === 1 ? "" : "s"}${
            hasUnfilled ? `, <strong>${banner.unfilledCount}</strong> left open` : " — all slots filled cleanly!"
          }
        </span>
        <button type="button" class="btn btn-xs btn-ghost" data-action="dismiss-banner">Dismiss</button>
      </div>
      ${unfilledList}
    </div>
  `;
}

function renderConflictsPanel(analysis, ui) {
  if (!ui.conflictsOpen) return "";
  const all = analysis.conflicts || [];
  const filter = ui.conflictFilter || "all";
  const filtered = filter === "all" ? all : all.filter((c) => c.severity === filter);
  const errorCnt = all.filter((c) => c.severity === "error").length;
  const warnCnt = all.filter((c) => c.severity === "warning").length;
  const infoCnt = all.filter((c) => c.severity === "info").length;

  return `
    <section class="card conflicts-panel">
      <div class="conflicts-header">
        <div class="toolbar-group">
          <strong style="font-size:13.5px;">Conflicts &amp; Alerts</strong>
          <div class="segmented">
            <button type="button" class="${filter === "all" ? "active" : ""}" data-action="conflict-filter" data-filter="all">All (${all.length})</button>
            <button type="button" class="${filter === "error" ? "active" : ""}" data-action="conflict-filter" data-filter="error">Errors (${errorCnt})</button>
            <button type="button" class="${filter === "warning" ? "active" : ""}" data-action="conflict-filter" data-filter="warning">Warnings (${warnCnt})</button>
            <button type="button" class="${filter === "info" ? "active" : ""}" data-action="conflict-filter" data-filter="info">Open (${infoCnt})</button>
          </div>
        </div>
        <button type="button" class="btn btn-xs btn-outline" data-action="toggle-conflicts">Hide</button>
      </div>
      ${
        filtered.length === 0
          ? `<div class="empty-box" style="padding:20px;">No alerts in this category.</div>`
          : `<div class="conflicts-list">
              ${filtered
                .map((c) => {
                  const pillCls =
                    c.severity === "error"
                      ? "pill-error"
                      : c.severity === "warning"
                        ? "pill-warning"
                        : "pill-info";
                  const label = c.type.replaceAll("_", " ");
                  return `
                    <div class="conflict-row">
                      <div class="conflict-meta">
                        <span class="pill ${pillCls}">${escapeHtml(label)}</span>
                        <span class="conflict-msg">${escapeHtml(c.message)}</span>
                      </div>
                      ${
                        c.shiftId
                          ? `<button type="button" class="btn btn-xs btn-outline" data-action="edit-shift" data-shift-id="${escapeHtml(c.shiftId)}">Inspect / Fix</button>`
                          : ""
                      }
                    </div>
                  `;
                })
                .join("")}
            </div>`
      }
    </section>
  `;
}

export function renderRosterView(state, ui) {
  const { analysis, employees, shifts, roles } = state;
  const { summary, weekDates, dailyCoverage, employeeStats, conflicts } = analysis;
  const empMap = new Map(employees.map((e) => [e.id, e]));
  const conflictMap = buildShiftConflictMap(conflicts);
  const todayIso = getTodayIso();

  const roleFilter = ui.roleFilter || "ALL";
  const search = (ui.searchQuery || "").trim().toLowerCase();

  const filteredShifts = shifts.filter((s) => roleFilter === "ALL" || s.role === roleFilter);
  const filteredEmployees = employees.filter((e) => {
    if (roleFilter !== "ALL" && e.role !== roleFilter) return false;
    if (search && !e.name.toLowerCase().includes(search) && !e.role.toLowerCase().includes(search)) {
      return false;
    }
    return true;
  });

  const openShiftsByDate = new Map();
  for (const d of weekDates) openShiftsByDate.set(d, []);
  for (const s of filteredShifts) {
    if (!s.employeeId || !empMap.has(s.employeeId)) {
      openShiftsByDate.get(s.date)?.push(s);
    }
  }

  const totalAlerts = summary.errorCount + summary.warningCount;
  const fillClass =
    summary.fillRatePct >= 95 ? "success" : summary.fillRatePct >= 75 ? "" : "warning";

  const workDaysSet = new Set(state.settings?.workDays || [0, 1, 2, 3, 4]);
  const dayHeaders = weekDates
    .map((d, i) => {
      const cov = dailyCoverage[i];
      const isToday = d === todayIso;
      const isWeekend = !workDaysSet.has(i);
      const cls = [isToday ? "today-col" : "", isWeekend ? "weekend-col" : ""].filter(Boolean).join(" ");
      return `
        <th class="${cls}">
          <div class="day-head">
            <span class="day-head-name">${DAY_LABELS[i]}</span>
            <span class="day-head-date">${formatShortDate(d)}</span>
          </div>
          <div class="day-head-meta">${isWeekend && cov.total === 0 ? "Weekend · Off" : `${cov.assigned}/${cov.total} filled · ${cov.hours}h`}</div>
        </th>
      `;
    })
    .join("");

  let gridHtml = "";

  if (ui.viewMode === "slot") {
    const rows = PERIODS.map((period) => {
      const periodRange =
        period === "Morning" ? "05:00 – 11:59" : period === "Afternoon" ? "12:00 – 17:59" : "18:00 – 04:59";
      const cells = weekDates
        .map((d) => {
          const dayPeriodShifts = filteredShifts.filter(
            (s) => s.date === d && shiftPeriod(s.startTime) === period
          );
          const defaultTime =
            period === "Morning" ? "08:00" : period === "Afternoon" ? "14:00" : "22:00";
          return `
            <td>
              <div class="cell-inner">
                ${dayPeriodShifts
                  .map((s) => renderShiftCard(s, empMap, conflictMap, true))
                  .join("")}
                <button type="button" class="cell-add-btn" title="Add ${period} shift on ${d}" data-action="add-shift" data-date="${d}" data-start-time="${defaultTime}">+</button>
              </div>
            </td>
          `;
        })
        .join("");
      return `
        <tr>
          <td class="sticky-col">
            <div class="period-cell">
              <span class="period-title">${period} Shifts</span>
              <span class="period-sub">${periodRange}</span>
            </div>
          </td>
          ${cells}
        </tr>
      `;
    }).join("");

    gridHtml = `
      <table class="roster-table">
        <thead>
          <tr>
            <th class="sticky-col">Shift Window</th>
            ${dayHeaders}
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    `;
  } else {
    // By Employee grid
    const openRowCells = weekDates
      .map((d) => {
        const list = openShiftsByDate.get(d) || [];
        return `
          <td>
            <div class="cell-inner">
              ${list.map((s) => renderShiftCard(s, empMap, conflictMap, false)).join("")}
              <button type="button" class="cell-add-btn" title="Add open shift on ${d}" data-action="add-shift" data-date="${d}">+</button>
            </div>
          </td>
        `;
      })
      .join("");

    const openTotalCount = Array.from(openShiftsByDate.values()).reduce(
      (sum, arr) => sum + arr.length,
      0
    );

    const openRow = `
      <tr class="open-row">
        <td class="sticky-col">
          <div class="emp-cell">
            <div class="emp-cell-top">
              <div class="avatar" style="background:#fef3c7;color:#92400e;">!</div>
              <div class="emp-info">
                <div class="emp-name">Open / Unassigned</div>
                <span class="pill ${openTotalCount > 0 ? "pill-warning" : "pill-success"}">${openTotalCount} slot${openTotalCount === 1 ? "" : "s"}</span>
              </div>
            </div>
          </div>
        </td>
        ${openRowCells}
      </tr>
    `;

    const empRows = filteredEmployees
      .map((emp) => {
        const stat = employeeStats[emp.id] || {
          scheduledHours: 0,
          maxWeeklyHours: emp.maxWeeklyHours,
          utilizationPct: 0,
          isOvertime: false,
          weekShiftCode: null,
          prevWeekShiftCode: null,
        };
        const barPct = Math.min(100, stat.utilizationPct);
        const barCls = stat.isOvertime ? "over" : stat.utilizationPct >= 88 ? "high" : "";
        const rc = roleClass(emp.role);
        const noRepeat = Boolean(state.settings?.noConsecutiveSameShift);
        const uniqueTurnAC = Boolean(state.settings?.uniqueTurnAC);
        const prevCode = stat.prevWeekShiftCode;
        const curCode = stat.weekShiftCode;

        const weekSwitcherHtml = `
          <div class="week-shift-switcher">
            <span class="wss-label">${prevCode ? `Prev: <strong>${escapeHtml(prevCode)}</strong>` : "Week:"}</span>
            <div class="wss-btns">
              ${["A", "B", "C"]
                .map((code) => {
                  const isActive = curCode === code && (stat.weekShiftCodes?.length || 1) === 1;
                  const targetCnt = code === "A" ? (state.settings?.targetACount ?? 2) : (state.settings?.targetCCount ?? 2);
                  const otherHolders =
                    !isActive && uniqueTurnAC && (code === "A" || code === "C")
                      ? employees.filter(
                          (other) =>
                            other.id !== emp.id &&
                            employeeStats[other.id]?.weekShiftCode === code
                        )
                      : [];
                  const otherHolder = otherHolders.length >= targetCnt ? otherHolders[0] : null;
                  const swapTarget = curCode && curCode !== code ? curCode : "B";
                  const isBlocked =
                    (noRepeat && prevCode === code) ||
                    (uniqueTurnAC && (code === "A" || code === "C") && prevCode === code);
                  const tip = otherHolder
                    ? `Set ${emp.name} to ${code} from W${state.weekNumber ?? 1} onward (swaps ${otherHolder.name} → ${swapTarget} & recalculates future weeks)`
                    : isBlocked
                      ? `Same ${code} turn as last week — wait for full cycle before repeating ${code}`
                      : `Set ${emp.name} to ${code} from W${state.weekNumber ?? 1} onward & recalculate following weeks`;
                  return `<button type="button" class="wss-btn ${isActive ? `active shift-code-${code}` : ""} ${isBlocked ? "blocked" : ""}" data-action="quick-week-shift" data-emp-id="${escapeHtml(emp.id)}" data-code="${code}" title="${escapeHtml(tip)}">${code}</button>`;
                })
                .join("")}
            </div>
          </div>
        `;

        const cells = weekDates
          .map((d, dayIdx) => {
            const isOff = (emp.timeOffDates || []).includes(d);
            const availPeriods = emp.availability?.[String(dayIdx)] || [];
            const isUnavail = !isOff && availPeriods.length === 0;
            const empDayShifts = filteredShifts.filter(
              (s) => s.date === d && s.employeeId === emp.id
            );

            const isWeekend = !workDaysSet.has(dayIdx);
            const tdCls = isOff ? "cell-timeoff" : isWeekend ? "weekend-cell" : isUnavail ? "cell-unavail" : "";
            return `
              <td class="${tdCls}">
                <div class="cell-inner">
                  ${isOff ? `<span class="cell-tag cell-tag-off">Time Off</span>` : ""}
                  ${isWeekend && empDayShifts.length === 0 ? `<span class="cell-tag cell-tag-unavail">Off</span>` : ""}
                  ${!isWeekend && isUnavail && empDayShifts.length === 0 ? `<span class="cell-tag cell-tag-unavail">Off</span>` : ""}
                  ${empDayShifts.map((s) => renderShiftCard(s, empMap, conflictMap, false)).join("")}
                  <button type="button" class="cell-add-btn" title="Assign shift to ${escapeHtml(emp.name)} on ${d}" data-action="add-shift" data-date="${d}" data-employee-id="${escapeHtml(emp.id)}" data-role="${escapeHtml(emp.role)}">+</button>
                </div>
              </td>
            `;
          })
          .join("");

        return `
          <tr>
            <td class="sticky-col">
              <div class="emp-cell">
                <div class="emp-cell-top">
                  <div class="avatar ${rc}">${escapeHtml(initials(emp.name))}</div>
                  <div class="emp-info">
                    <div class="emp-name" title="${escapeHtml(emp.name)}">${escapeHtml(emp.name)}</div>
                    <span class="role-badge ${rc}">${escapeHtml(emp.role)}</span>
                  </div>
                </div>
                ${weekSwitcherHtml}
                <div class="hours-bar-wrap">
                  <div class="hours-meta">
                    <span><strong class="${stat.isOvertime ? "overtime" : ""}">${stat.scheduledHours}h</strong> / ${stat.maxWeeklyHours}h</span>
                    <span>${stat.utilizationPct}%</span>
                  </div>
                  <div class="hours-track">
                    <div class="hours-fill ${barCls}" style="width:${barPct}%"></div>
                  </div>
                </div>
              </div>
            </td>
            ${cells}
          </tr>
        `;
      })
      .join("");

    const emptyRow =
      filteredEmployees.length === 0
        ? `<tr><td colspan="8"><div class="empty-box">No employees match the current filter.</div></td></tr>`
        : "";

    gridHtml = `
      <table class="roster-table">
        <thead>
          <tr>
            <th class="sticky-col">Team Member</th>
            ${dayHeaders}
          </tr>
        </thead>
        <tbody>
          ${openRow}
          ${empRows}
          ${emptyRow}
        </tbody>
      </table>
    `;
  }

  return `
    <section class="card toolbar">
      <div class="toolbar-group">
        <div class="week-nav">
          <button type="button" data-action="prev-week" title="Previous week">‹</button>
          <span class="week-label" style="display:inline-flex;align-items:center;justify-content:center;gap:6px;">
            <span class="week-num-pill">W${state.weekNumber ?? 1}</span>
            <span>${escapeHtml(formatWeekRange(state.weekStart))}</span>
          </span>
          <button type="button" data-action="next-week" title="Next week">›</button>
        </div>
        <select class="select week-jump-select" id="roster-week-jump" aria-label="Jump to week number" title="Jump to Week 1–52">
          ${Array.from({ length: 52 }, (_, i) => i + 1)
            .map(
              (wn) =>
                `<option value="${wn}" ${wn === state.weekNumber ? "selected" : ""}>Week ${wn}</option>`
            )
            .join("")}
        </select>
        <button type="button" class="btn btn-outline btn-sm" data-action="today-week">Week 1</button>

        <div class="segmented" role="group" aria-label="Roster view mode">
          <button type="button" class="${ui.viewMode === "employee" ? "active" : ""}" data-action="view-mode" data-mode="employee">By Employee</button>
          <button type="button" class="${ui.viewMode === "slot" ? "active" : ""}" data-action="view-mode" data-mode="slot">By Shift Slot</button>
        </div>

        <select class="select" id="roster-role-filter" aria-label="Filter by role">
          <option value="ALL" ${roleFilter === "ALL" ? "selected" : ""}>All Roles</option>
          ${roles
            .map(
              (r) => `<option value="${escapeHtml(r)}" ${roleFilter === r ? "selected" : ""}>${escapeHtml(r)}</option>`
            )
            .join("")}
        </select>

        ${
          ui.viewMode === "employee"
            ? `<input type="search" class="input input-search" id="roster-search" placeholder="Search employee…" value="${escapeHtml(ui.searchQuery || "")}" />`
            : ""
        }
      </div>

      <div class="toolbar-group">
        <button type="button" class="btn btn-primary btn-sm" data-action="apply-rotation-current" ${ui.busy ? "disabled" : ""} title="Apply cyclic shift rotation to Week ${state.weekNumber ?? 1}">
          Apply Rotation (W${state.weekNumber ?? 1})
        </button>
        <button type="button" class="btn btn-soft btn-sm" data-action="auto-allocate-open" ${ui.busy ? "disabled" : ""}>
          Auto-Allocate Open
        </button>
        <button type="button" class="btn btn-outline btn-sm" data-action="add-shift">
          + Add Shift
        </button>
        <button type="button" class="btn btn-ghost btn-sm" data-action="clear-assignments" ${ui.busy ? "disabled" : ""}>
          Clear
        </button>
      </div>
    </section>

    <section class="kpi-grid">
      <div class="kpi-card">
        <span class="kpi-label">Fill Rate</span>
        <span class="kpi-value">${summary.fillRatePct}%</span>
        <span class="kpi-sub">${summary.assignedShifts} of ${summary.totalShifts} shifts filled</span>
        <div class="kpi-bar"><div class="kpi-bar-fill ${fillClass}" style="width:${summary.fillRatePct}%"></div></div>
      </div>

      <div class="kpi-card clickable" data-action="open-conflicts-info" title="View open shifts">
        <span class="kpi-label">Open Shifts</span>
        <span class="kpi-value" style="color:${summary.openShifts > 0 ? "var(--warning)" : "var(--success)"};">${summary.openShifts}</span>
        <span class="kpi-sub">${summary.openShifts > 0 ? "Click to review unfilled slots" : "All shifts staffed"}</span>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">Scheduled Hours</span>
        <span class="kpi-value">${summary.totalScheduledHours}h</span>
        <span class="kpi-sub">Target capacity: ${summary.totalTargetHours}h</span>
      </div>

      <div class="kpi-card clickable" data-action="toggle-conflicts" title="Toggle conflicts panel">
        <span class="kpi-label">Active Alerts</span>
        <span class="kpi-value" style="color:${summary.errorCount > 0 ? "var(--error)" : summary.warningCount > 0 ? "var(--warning)" : "var(--success)"};">${totalAlerts}</span>
        <span class="kpi-sub">${summary.errorCount} error${summary.errorCount === 1 ? "" : "s"} · ${summary.warningCount} warning${summary.warningCount === 1 ? "" : "s"}</span>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">Est. Labor Cost</span>
        <span class="kpi-value">${escapeHtml(formatCurrency(summary.estimatedLaborCost))}</span>
        <span class="kpi-sub">Based on assigned hours &amp; rates</span>
      </div>
    </section>

    ${renderAllocationBanner(ui.allocationBanner)}
    ${renderConflictsPanel(analysis, ui)}

    <section class="card roster-scroll">
      ${gridHtml}
    </section>
  `;
}
