/**
 * Team & Availability View — employee directory, weekly hours,
 * Mon–Sun M/A/N availability strip, and time-off pills.
 */

import {
  DAY_LABELS,
  escapeHtml,
  formatCurrency,
  initials,
  roleClass,
} from "./api.js";

function shortPeriods(periods) {
  if (!periods || periods.length === 0) return "OFF";
  return periods.map((p) => p[0]).join("");
}

export function renderTeamView(state, ui) {
  const { employees, roles, analysis, settings } = state;
  const stats = analysis.employeeStats || {};
  const cycle = settings?.rotationCycle || ["C", "A", "B", "B", "B"];
  const roleFilter = ui.teamRoleFilter || "ALL";
  const filtered = employees.filter((e) => roleFilter === "ALL" || e.role === roleFilter);

  const rows = filtered
    .map((emp) => {
      const st = stats[emp.id] || {
        scheduledHours: 0,
        maxWeeklyHours: emp.maxWeeklyHours,
        utilizationPct: 0,
        isOvertime: false,
      };
      const rc = roleClass(emp.role);
      const offset = Number(emp.rotationOffset ?? 0);
      const w1Code = cycle[offset % cycle.length] || "B";
      const inRot = emp.inRotation !== false;
      const rotHtml = inRot
        ? `<div style="display:flex;align-items:center;gap:6px;">
             <span class="code-badge shift-code-${escapeHtml(w1Code)}">${escapeHtml(w1Code)}</span>
             <span style="font-size:11.5px;color:var(--muted);">Phase ${offset}</span>
           </div>`
        : `<span class="pill pill-muted">Excluded</span>`;

      const availHtml = DAY_LABELS.map((lbl, idx) => {
        const periods = emp.availability?.[String(idx)] || [];
        const isOff = periods.length === 0;
        return `
          <div class="avail-day-chip ${isOff ? "off" : ""}" title="${lbl}: ${isOff ? "Unavailable" : periods.join(", ")}">
            <span class="d-lbl">${lbl[0]}</span>
            <span class="d-p">${shortPeriods(periods)}</span>
          </div>
        `;
      }).join("");

      const offDates = emp.timeOffDates || [];
      const timeOffHtml =
        offDates.length === 0
          ? `<span style="color:var(--muted-light);font-size:12px;">None</span>`
          : `<div class="chip-list">${offDates
              .map((d) => `<span class="pill pill-error">${escapeHtml(d)}</span>`)
              .join("")}</div>`;

      return `
        <tr>
          <td>
            <div class="emp-cell-top">
              <div class="avatar ${rc}">${escapeHtml(initials(emp.name))}</div>
              <div>
                <div class="emp-name">${escapeHtml(emp.name)}</div>
                <div style="font-size:11.5px;color:var(--muted);">${escapeHtml(emp.email || "—")}</div>
              </div>
            </div>
          </td>
          <td><span class="role-badge ${rc}">${escapeHtml(emp.role)}</span></td>
          <td>${rotHtml}</td>
          <td>
            <div style="font-weight:600;color:${st.isOvertime ? "var(--error)" : "var(--text)"};">${st.scheduledHours}h / ${emp.maxWeeklyHours}h</div>
            <div style="font-size:11.5px;color:var(--muted);">${st.utilizationPct}% · Pref: ${escapeHtml(emp.preferredShift)}</div>
          </td>
          <td>${escapeHtml(formatCurrency(emp.hourlyRate))}/hr</td>
          <td><div class="avail-strip">${availHtml}</div></td>
          <td>${timeOffHtml}</td>
          <td style="text-align:right;white-space:nowrap;">
            <button type="button" class="btn btn-outline btn-xs" data-action="edit-employee" data-emp-id="${escapeHtml(emp.id)}">Edit</button>
            <button type="button" class="btn btn-ghost btn-xs" style="color:var(--error);" data-action="delete-employee" data-emp-id="${escapeHtml(emp.id)}">Delete</button>
          </td>
        </tr>
      `;
    })
    .join("");

  return `
    <div class="section-header">
      <div>
        <h2 class="section-title">Team &amp; Availability</h2>
        <p class="section-sub">Manage rotation starting phases (Week 1 shift code), roles, hour caps, availability, and time-off dates.</p>
      </div>
      <div class="toolbar-group">
        <select class="select" id="team-role-filter" aria-label="Filter team by role">
          <option value="ALL" ${roleFilter === "ALL" ? "selected" : ""}>All Roles (${employees.length})</option>
          ${roles
            .map(
              (r) => `<option value="${escapeHtml(r)}" ${roleFilter === r ? "selected" : ""}>${escapeHtml(r)}</option>`
            )
            .join("")}
        </select>
        <button type="button" class="btn btn-primary btn-sm" data-action="add-employee">+ Add Employee</button>
      </div>
    </div>

    <section class="card table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Employee</th>
            <th>Role</th>
            <th>Rotation (W1)</th>
            <th>This Week / Cap</th>
            <th>Rate</th>
            <th>Availability (Mon–Sun)</th>
            <th>Time Off</th>
            <th style="text-align:right;">Actions</th>
          </tr>
        </thead>
        <tbody>
          ${rows || `<tr><td colspan="8"><div class="empty-box">No employees found.</div></td></tr>`}
        </tbody>
      </table>
    </section>
  `;
}
