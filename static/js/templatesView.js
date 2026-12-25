/**
 * Templates & Scheduler Rules View.
 */

import {
  DAY_LABELS,
  escapeHtml,
  roleClass,
  shiftDurationHours,
} from "./api.js";

export function renderTemplatesView(state) {
  const { templates, settings } = state;

  const cards = templates
    .map((tpl) => {
      const dur = shiftDurationHours(tpl);
      const rc = roleClass(tpl.role);
      const activeSet = new Set(tpl.days || []);
      return `
        <div class="template-card">
          <div class="template-card-head">
            <div>
              <div class="template-card-title">${escapeHtml(tpl.name)}</div>
              <span class="role-badge ${rc}">${escapeHtml(tpl.role)}</span>
            </div>
            <div style="display:flex;gap:4px;">
              <button type="button" class="btn btn-outline btn-xs" data-action="edit-template" data-tpl-id="${escapeHtml(tpl.id)}">Edit</button>
              <button type="button" class="btn btn-ghost btn-xs" style="color:var(--error);" data-action="delete-template" data-tpl-id="${escapeHtml(tpl.id)}">×</button>
            </div>
          </div>

          <div class="template-meta">
            <span><strong>${escapeHtml(tpl.startTime)}–${escapeHtml(tpl.endTime)}</strong> (${dur}h)</span>
            <span>·</span>
            <span>${tpl.requiredCount} staff / day</span>
          </div>

          <div class="day-dots">
            ${DAY_LABELS.map(
              (d, idx) => `<span class="day-dot ${activeSet.has(idx) ? "active" : ""}">${d[0]}</span>`
            ).join("")}
          </div>
        </div>
      `;
    })
    .join("");

  return `
    <div class="section-header">
      <div>
        <h2 class="section-title">Templates &amp; Scheduler Rules</h2>
        <p class="section-sub">Define recurring shift templates and configure auto-allocation constraints.</p>
      </div>
      <div class="toolbar-group">
        <button type="button" class="btn btn-outline btn-sm" data-action="generate-week">Generate Current Week</button>
        <button type="button" class="btn btn-primary btn-sm" data-action="add-template">+ New Template</button>
      </div>
    </div>

    <div class="two-col-layout">
      <section class="card panel-pad">
        <h3 class="panel-title">Allocation Rules</h3>
        <p class="panel-desc">Applied across conflict detection, candidate scoring, and the auto-allocator.</p>
        <form id="settings-form" style="display:flex;flex-direction:column;gap:14px;">
          <div class="form-field">
            <label class="form-label" for="rule-anchor-week">Rotation Week 1 Anchor (Monday)</label>
            <input id="rule-anchor-week" class="input" type="date" value="${escapeHtml(settings.rotationAnchorWeek || "2026-01-05")}" />
            <span style="font-size:11.5px;color:var(--muted);">Starting Monday of Week 1 for cyclic rotation calculations.</span>
          </div>

          <label class="checkbox-row">
            <input id="rule-auto-scale" type="checkbox" ${settings.autoScaleCycle !== false ? "checked" : ""} />
            <span>Auto-scale cycle to team size (N employees → repeats on Week N+1)</span>
          </label>
          <span style="font-size:11.5px;color:var(--muted);margin-top:-8px;">Prevents new employees from colliding on the same shift turn (e.g., 8 employees → Leon's W1 A repeats at W9).</span>

          <div class="form-field">
            <label class="form-label" for="rule-rot-cycle">Rotation Cycle (comma-separated A/B/C)</label>
            <input id="rule-rot-cycle" class="input" type="text" value="${escapeHtml((settings.rotationCycle || ["A", "B", "C", "B", "C"]).join(", "))}" ${settings.autoScaleCycle !== false ? "disabled" : ""} />
            <span style="font-size:11.5px;color:var(--muted);">${settings.autoScaleCycle !== false ? "Managed automatically by Auto-Scale (uncheck above to edit manually)." : "Manual cycle: cycle[(offset + weekIndex) % len]."}</span>
          </div>

          <label class="checkbox-row">
            <input id="rule-week-wise" type="checkbox" ${settings.weekWiseShifts !== false ? "checked" : ""} />
            <span>Week-wise shifts (one shift A/B/C per employee Mon–Fri)</span>
          </label>

          <label class="checkbox-row">
            <input id="rule-unique-ac" type="checkbox" ${settings.uniqueTurnAC ? "checked" : ""} />
            <span>Fixed A &amp; C counts per week (rest on B) with auto-swap</span>
          </label>
          <div class="form-grid" style="margin-top:-4px;">
            <div class="form-field">
              <label class="form-label" for="rule-target-a">Staff on A (Morning) / wk</label>
              <input id="rule-target-a" class="input" type="number" min="1" max="10" value="${escapeHtml(settings.targetACount ?? 2)}" />
            </div>
            <div class="form-field">
              <label class="form-label" for="rule-target-c">Staff on C (Night) / wk</label>
              <input id="rule-target-c" class="input" type="number" min="1" max="10" value="${escapeHtml(settings.targetCCount ?? 2)}" />
            </div>
          </div>

          <label class="checkbox-row">
            <input id="rule-no-repeat" type="checkbox" ${settings.noConsecutiveSameShift ? "checked" : ""} />
            <span>Forbid consecutive identical shifts across weeks (including B)</span>
          </label>
          <span style="font-size:11.5px;color:var(--muted);margin-top:-8px;">If enabled, flags an error when an employee has the same shift code two weeks in a row (e.g., B → B).</span>

          <div class="form-field">
            <label class="form-label" for="rule-min-rest">Minimum Rest Between Shifts (hours)</label>
            <input id="rule-min-rest" class="input" type="number" min="0" max="24" step="0.5" value="${escapeHtml(settings.minRestHours ?? 10)}" />
            <span style="font-size:11.5px;color:var(--muted);">Flags a warning if an employee has less rest between consecutive shifts (including overnight).</span>
          </div>

          <label class="checkbox-row">
            <input id="rule-ot-fallback" type="checkbox" ${settings.allowOvertimeFallback ? "checked" : ""} />
            <span>Allow overtime fallback when auto-allocating</span>
          </label>
          <span style="font-size:11.5px;color:var(--muted);margin-top:-8px;">If enabled, the allocator may exceed an employee's weekly hour cap only when no strictly eligible employee is available.</span>

          <button type="submit" class="btn btn-primary btn-sm" style="align-self:flex-start;">Save Rules</button>
        </form>
      </section>

      <section class="card panel-pad">
        <h3 class="panel-title">Recurring Shift Templates (${templates.length})</h3>
        <p class="panel-desc">Clicking <strong>Generate Current Week</strong> creates missing open slots for each template's active days without duplicating existing shifts.</p>
        ${
          templates.length === 0
            ? `<div class="empty-box">No templates configured yet. Click "+ New Template" to create one.</div>`
            : `<div class="template-grid">${cards}</div>`
        }
      </section>
    </div>
  `;
}
