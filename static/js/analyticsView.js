/**
 * Analytics View — workload fairness bars, daily coverage stacked chart,
 * and role coverage & labor cost breakdown.
 */

import {
  escapeHtml,
  formatCurrency,
  formatShortDate,
  roleClass,
} from "./api.js";

export function renderAnalyticsView(state) {
  const { employees, analysis } = state;
  const { summary, employeeStats, dailyCoverage, roleCoverage } = analysis;

  const sortedEmps = [...employees].sort((a, b) => {
    const ua = employeeStats[a.id]?.utilizationPct || 0;
    const ub = employeeStats[b.id]?.utilizationPct || 0;
    return ub - ua;
  });

  const maxDailyTotal = Math.max(1, ...dailyCoverage.map((d) => d.total));

  const workloadRows = sortedEmps
    .map((emp) => {
      const st = employeeStats[emp.id] || {
        scheduledHours: 0,
        maxWeeklyHours: emp.maxWeeklyHours,
        utilizationPct: 0,
        shiftCount: 0,
        estimatedCost: 0,
        isOvertime: false,
      };
      const pct = Math.min(100, st.utilizationPct);
      const cls = st.isOvertime ? "over" : st.utilizationPct >= 88 ? "high" : "";
      return `
        <div class="workload-row">
          <div>
            <div style="font-weight:600;font-size:13px;">${escapeHtml(emp.name)}</div>
            <div style="font-size:11px;color:var(--muted);">${st.shiftCount} shift${st.shiftCount === 1 ? "" : "s"} · ${escapeHtml(formatCurrency(st.estimatedCost))}</div>
          </div>
          <div class="workload-bar-bg" title="${st.utilizationPct}% utilized">
            <div class="workload-bar-fill ${cls}" style="width:${pct}%"></div>
          </div>
          <div style="text-align:right;font-size:12px;">
            <strong style="color:${st.isOvertime ? "var(--error)" : "var(--text)"};">${st.scheduledHours}h</strong>
            <span style="color:var(--muted);">/ ${st.maxWeeklyHours}h</span>
          </div>
        </div>
      `;
    })
    .join("");

  const dailyCols = dailyCoverage
    .map((d) => {
      const totalPx = Math.round((d.total / maxDailyTotal) * 140);
      const assignedPx = d.total > 0 ? Math.round((d.assigned / d.total) * totalPx) : 0;
      const openPx = Math.max(0, totalPx - assignedPx);
      return `
        <div class="daily-col" title="${d.dayLabel} (${d.date}): ${d.assigned} assigned, ${d.open} open, ${d.hours}h total">
          <span class="daily-count">${d.assigned}/${d.total}</span>
          <div class="daily-stack" style="height:${Math.max(4, totalPx)}px;">
            ${openPx > 0 ? `<div class="daily-seg-open" style="height:${openPx}px;"></div>` : ""}
            ${assignedPx > 0 ? `<div class="daily-seg-assigned" style="height:${assignedPx}px;"></div>` : ""}
          </div>
          <span class="daily-label">${d.dayLabel}</span>
          <span class="daily-hours">${formatShortDate(d.date)} · ${d.hours}h</span>
        </div>
      `;
    })
    .join("");

  const roleRows = roleCoverage
    .map((r) => {
      const rc = roleClass(r.role);
      const fillCls = r.fillRatePct >= 95 ? "success" : r.fillRatePct >= 75 ? "" : "warning";
      return `
        <div class="role-break-row">
          <div class="role-break-head">
            <span class="role-badge ${rc}">${escapeHtml(r.role)}</span>
            <span style="color:var(--text-secondary);">
              <strong>${r.assigned}/${r.total}</strong> filled (${r.fillRatePct}%) · <strong>${escapeHtml(formatCurrency(r.estimatedCost))}</strong>
            </span>
          </div>
          <div class="kpi-bar" style="height:8px;margin-top:0;">
            <div class="kpi-bar-fill ${fillCls}" style="width:${r.fillRatePct}%"></div>
          </div>
        </div>
      `;
    })
    .join("");

  const overallUtil =
    summary.totalTargetHours > 0
      ? Math.round((summary.totalScheduledHours / summary.totalTargetHours) * 1000) / 10
      : 0;

  return `
    <div class="section-header">
      <div>
        <h2 class="section-title">Coverage &amp; Workload Analytics</h2>
        <p class="section-sub">Live breakdown for the week of <strong>${escapeHtml(state.weekStart)}</strong>.</p>
      </div>
    </div>

    <section class="kpi-grid">
      <div class="kpi-card">
        <span class="kpi-label">Coverage Rate</span>
        <span class="kpi-value">${summary.fillRatePct}%</span>
        <span class="kpi-sub">${summary.assignedShifts} assigned · ${summary.openShifts} open</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Team Utilization</span>
        <span class="kpi-value">${overallUtil}%</span>
        <span class="kpi-sub">${summary.totalScheduledHours}h / ${summary.totalTargetHours}h cap</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Estimated Cost</span>
        <span class="kpi-value">${escapeHtml(formatCurrency(summary.estimatedLaborCost))}</span>
        <span class="kpi-sub">Assigned shifts this week</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Hard Errors</span>
        <span class="kpi-value" style="color:${summary.errorCount > 0 ? "var(--error)" : "var(--success)"};">${summary.errorCount}</span>
        <span class="kpi-sub">Overlap, role, time-off, avail</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Soft Warnings</span>
        <span class="kpi-value" style="color:${summary.warningCount > 0 ? "var(--warning)" : "var(--success)"};">${summary.warningCount}</span>
        <span class="kpi-sub">Rest gap &amp; overtime</span>
      </div>
    </section>

    <div class="analytics-grid">
      <section class="card panel-pad">
        <h3 class="panel-title">Employee Workload &amp; Fairness</h3>
        <p class="panel-desc">Scheduled hours compared against each employee's weekly maximum.</p>
        <div class="workload-list">${workloadRows || `<div class="empty-box">No employees yet.</div>`}</div>
      </section>

      <section class="card panel-pad">
        <h3 class="panel-title">Daily Shift Coverage (Mon–Sun)</h3>
        <p class="panel-desc">Assigned vs. open shift slots across the week.</p>
        <div class="daily-chart">${dailyCols}</div>
        <div class="chart-legend">
          <span><span class="legend-dot" style="background:var(--primary);"></span>Assigned</span>
          <span><span class="legend-dot" style="background:#f59e0b;"></span>Open</span>
        </div>
      </section>
    </div>

    <section class="card panel-pad">
      <h3 class="panel-title">Role Coverage &amp; Labor Cost Breakdown</h3>
      <p class="panel-desc">Fill rate and estimated payroll cost grouped by role.</p>
      <div class="role-breakdown-list">${roleRows}</div>
    </section>
  `;
}
