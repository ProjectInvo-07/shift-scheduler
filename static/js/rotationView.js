/**
 * Rotation Matrix View — week-wise shift allocation with No-Repeat rule,
 * Preset Selector (No-Repeat 4W / Balanced 3W / Excel 5W),
 * interactive Weekly Summary cells (click to override week shift),
 * and Daily Excel Grid view.
 */

import { escapeHtml, formatShortDate, initials, roleClass } from "./api.js";

function renderCycleLegend(matrix) {
  const {
    cycle,
    shiftLegend,
    hasConsecutiveRepeats,
    noConsecutiveSameShift,
    uniqueTurnAC,
    turnQueueMode,
    roundWeeks,
    targetACount,
    targetCCount,
    autoScaleCycle,
    activeEmployeeCount,
    nextRepeatWeek,
  } = matrix;
  const tA = targetACount ?? 2;
  const tC = targetCCount ?? 2;

  const leftStripHtml = turnQueueMode
    ? `<span class="pill pill-success">Fair Turn Queue · ${tA}×A &amp; ${tC}×C / Week · Rest B</span>
       <span class="pill pill-info">${activeEmployeeCount} Employee${activeEmployeeCount === 1 ? "" : "s"} · Full A/C Round: ${roundWeeks}W (Next Round: W${nextRepeatWeek})</span>`
    : `<span style="font-size:12px;font-weight:700;color:var(--text-secondary);">Active ${cycle.length}-Week Cycle:</span>
       <div class="cycle-strip">
         ${cycle
           .map((code, idx) => {
             const def = shiftLegend[code] || { name: code };
             return `<span class="code-badge shift-code-${escapeHtml(code)}" title="Step ${idx + 1}: ${escapeHtml(def.name)}">${escapeHtml(code)}</span>`;
           })
           .join(`<span class="cycle-arrow">→</span>`)}
         <span class="cycle-arrow">↻</span>
       </div>
       ${
         autoScaleCycle
           ? `<span class="pill pill-info">Auto-Scales to ${activeEmployeeCount} Employee${activeEmployeeCount === 1 ? "" : "s"} · Next Repeat: W${nextRepeatWeek}</span>`
           : `<span class="pill pill-muted">Fixed ${cycle.length}W · Next Repeat: W${nextRepeatWeek}</span>`
       }
       ${
         uniqueTurnAC
           ? `<span class="pill pill-success">${tA}×A &amp; ${tC}×C / Week · Rest B</span>`
           : noConsecutiveSameShift && !hasConsecutiveRepeats
             ? `<span class="pill pill-success">No Consecutive Repeats</span>`
             : hasConsecutiveRepeats
               ? `<span class="pill pill-warning">Allows Repeat Weeks</span>`
               : `<span class="pill pill-info">Week-Wise Active</span>`
       }`;

  return `
    <div class="rotation-rule-bar">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
        ${leftStripHtml}
      </div>

      <div class="legend-strip">
        <span class="legend-item"><span class="code-badge shift-code-A">A</span> Morning (06:00–14:00)</span>
        <span class="legend-item"><span class="code-badge shift-code-B">B</span> Afternoon (14:00–22:00)</span>
        <span class="legend-item"><span class="code-badge shift-code-C">C</span> Night (22:00–06:00)</span>
        <span class="legend-item"><span class="code-badge" style="background:#e9edf3;color:#64748b;border-color:#cbd5e1;">Off</span> Sat &amp; Sun</span>
      </div>
    </div>
  `;
}

function renderSummaryTable(matrix) {
  const { weeks, rows, shiftLegend } = matrix;

  const headCols = weeks
    .map((w) => {
      const isW5 = w.weekNumber === 5;
      return `
        <th class="rot-cell-summary ${isW5 ? "highlight-w5" : ""}">
          <button type="button" class="week-link" data-action="jump-to-week" data-week-start="${escapeHtml(w.weekStart)}" title="Open Week ${w.weekNumber} in Weekly Roster">
            W${w.weekNumber}
          </button>
          <span class="rot-sub-date">${formatShortDate(w.weekStart)}</span>
        </th>
      `;
    })
    .join("");

  const bodyRows = rows
    .map((row) => {
      const rc = roleClass(row.role);
      const cells = row.weeks
        .map((w) => {
          const isW5 = w.weekNumber === 5;
          const prevLabel = w.prevWeekCode ? `Prev: ${w.prevWeekCode} → Allowed: ${w.allowedCodes.join(" or ")}` : "Click to set week shift";
          const title = `${row.name} — Week ${w.weekNumber}: ${w.shiftCode} (${w.shiftName}, Mon–Fri) · ${prevLabel}`;
          const cls = [
            "rot-cell-summary",
            "rot-cell-clickable",
            isW5 ? "highlight-w5" : "",
            w.hasRepeatViolation ? "rot-cell-repeat" : "",
          ]
            .filter(Boolean)
            .join(" ");
          const indicator = w.hasRepeatViolation
            ? `<span class="rot-dot error" title="${escapeHtml(w.earlyACRepeat ? "Repeated A/C before full round completed" : "Same shift as previous week!")}"></span>`
            : w.isMixed
              ? `<span class="rot-dot warning" title="Mixed shifts within week"></span>`
              : w.isOverride
                ? `<span class="rot-dot info" title="Manual override (planned: ${w.plannedCode})"></span>`
                : "";
          return `
            <td class="${cls}"
                data-action="edit-week-shift"
                data-emp-id="${escapeHtml(row.employeeId)}"
                data-week-start="${escapeHtml(w.weekStart)}"
                data-week-num="${w.weekNumber}"
                data-cur-code="${escapeHtml(w.shiftCode)}"
                data-prev-code="${escapeHtml(w.prevWeekCode || "")}"
                title="${escapeHtml(title)}">
              <div class="rot-summary-inner">
                <span class="code-badge shift-code-${escapeHtml(w.shiftCode)}">${escapeHtml(w.shiftCode)}</span>
                ${indicator}
              </div>
            </td>
          `;
        })
        .join("");

      return `
        <tr>
          <td class="sticky-name">
            <div class="emp-cell-top">
              <div class="avatar ${rc}" style="width:28px;height:28px;font-size:11px;">${escapeHtml(initials(row.name))}</div>
              <div>
                <div class="emp-name">${escapeHtml(row.name)}</div>
                <div style="font-size:10.5px;color:var(--muted);">Phase ${row.rotationOffset} · W1: ${escapeHtml(row.week1Shift)}</div>
              </div>
            </div>
          </td>
          ${cells}
        </tr>
      `;
    })
    .join("");

  const covCells = weeks
    .map((w) => {
      const c = w.coverage;
      const tip = `A: ${shiftLegend.A.name} (${c.A}), B: ${shiftLegend.B.name} (${c.B}), C: ${shiftLegend.C.name} (${c.C})`;
      return `<td title="${escapeHtml(tip)}">${c.A}A/${c.B}B/${c.C}C</td>`;
    })
    .join("");

  return `
    <table class="rotation-table">
      <thead>
        <tr>
          <th class="sticky-name">Name</th>
          ${headCols}
        </tr>
      </thead>
      <tbody>
        ${bodyRows || `<tr><td colspan="${weeks.length + 1}"><div class="empty-box">No employees in rotation.</div></td></tr>`}
        <tr class="rot-cov-row">
          <td class="sticky-name" style="background:var(--surface-subtle);">Coverage Check</td>
          ${covCells}
        </tr>
      </tbody>
    </table>
  `;
}

function renderDailyExcelTable(matrix) {
  const { weeks, rows } = matrix;

  const topGroupHeaders = weeks
    .map((w) => {
      return `
        <th colspan="7" class="week-group-head">
          <button type="button" class="week-link" data-action="jump-to-week" data-week-start="${escapeHtml(w.weekStart)}" title="Open Week ${w.weekNumber} in Weekly Roster">
            Week ${w.weekNumber}
          </button>
          <span style="font-weight:500;color:var(--muted);margin-left:6px;font-size:11px;">
            ${formatShortDate(w.weekStart)} – ${formatShortDate(w.weekEnd)}
          </span>
        </th>
      `;
    })
    .join("");

  const dayHeaders = weeks
    .map((w) =>
      w.days
        .map((d, idx) => {
          const cls = [
            "rot-cell-daily",
            d.isWeekend ? "weekend-col" : "",
            idx === 6 ? "week-end-border" : "",
          ]
            .filter(Boolean)
            .join(" ");
          return `<th class="${cls}" title="${escapeHtml(d.dayFullLabel)} (${d.date})">${d.dayLabel.slice(0, 3)}</th>`;
        })
        .join("")
    )
    .join("");

  const bodyRows = rows
    .map((row) => {
      const cells = row.weeks
        .map((w) =>
          w.days
            .map((cell, idx) => {
              const cls = [
                "rot-cell-daily",
                cell.isWeekend ? "weekend-cell" : "",
                idx === 6 ? "week-end-border" : "",
              ]
                .filter(Boolean)
                .join(" ");
              if (cell.isWeekend) {
                return `<td class="${cls}" title="${cell.date}: Weekend Off"></td>`;
              }
              if (cell.isTimeOff) {
                return `<td class="${cls}" title="${escapeHtml(row.name)} — ${cell.date}: Time Off"><span class="code-badge" style="background:#fef2f2;color:#dc2626;border-color:#fecaca;">OFF</span></td>`;
              }
              return `<td class="${cls}" title="${escapeHtml(row.name)} — W${w.weekNumber} ${cell.date}: ${cell.value} (${w.shiftName})"><span class="code-badge shift-code-${escapeHtml(cell.value)}">${escapeHtml(cell.value)}</span></td>`;
            })
            .join("")
        )
        .join("");

      return `
        <tr>
          <td class="sticky-name">
            <div style="font-weight:700;font-size:13px;">${escapeHtml(row.name)}</div>
            <div style="font-size:10.5px;color:var(--muted);">Phase ${row.rotationOffset}</div>
          </td>
          ${cells}
        </tr>
      `;
    })
    .join("");

  return `
    <table class="rotation-table">
      <thead>
        <tr>
          <th class="sticky-name" rowspan="2">Name</th>
          ${topGroupHeaders}
        </tr>
        <tr>
          ${dayHeaders}
        </tr>
      </thead>
      <tbody>
        ${bodyRows || `<tr><td colspan="${weeks.length * 7 + 1}"><div class="empty-box">No employees in rotation.</div></td></tr>`}
      </tbody>
    </table>
  `;
}

export function renderRotationView(state, matrix, ui) {
  if (!matrix) {
    return `<div class="card empty-box">Loading rotation matrix…</div>`;
  }

  const startW = ui.rotStartWeek || 1;
  const span = ui.rotWeeks || 6;
  const mode = ui.rotViewMode || "summary";
  const effectiveMode = span > 12 ? "summary" : mode;
  const endW = startW + span - 1;
  const presets = state.rotationPresets || [];
  const activePreset = state.settings?.rotationPreset || matrix.rotationPreset || "no_repeat_4w";

  const fullCycleSpan = matrix.turnQueueMode
    ? Math.max(6, Math.min(12, (matrix.roundWeeks || 3) * 2))
    : (matrix.cycle?.length || 5) + 1;
  return `
    <div class="section-header">
      <div>
        <h2 class="section-title">Week-Wise Shift Rotation Matrix</h2>
        <p class="section-sub">
          Every week allocates <strong>${matrix.targetACount ?? 2}×A (Morning)</strong>, <strong>${matrix.targetCCount ?? 2}×C (Night)</strong>, and the rest <strong>B (Afternoon)</strong>. Nobody repeats A or C until all other employees complete their turn (next round starts <strong>W${matrix.nextRepeatWeek}</strong>).
        </p>
      </div>
      <div class="toolbar-group">
        <button type="button" class="btn btn-outline btn-sm" data-action="open-import-week1" ${ui.busy ? "disabled" : ""}>
          Import W1 (CSV / Excel)
        </button>
        <a class="btn btn-outline btn-sm" href="/api/export/rotation-csv?startWeek=${startW}&weeks=${span}" download style="text-decoration:none;">
          Export Excel CSV
        </a>
        <button type="button" class="btn btn-primary btn-sm" data-action="apply-rotation-span" ${ui.busy ? "disabled" : ""}>
          Apply W${startW}–W${endW} to Calendar
        </button>
      </div>
    </div>

    <section class="card toolbar">
      <div class="toolbar-group">
        <label style="font-size:12px;font-weight:600;color:var(--muted);" for="rot-preset-select">Pattern:</label>
        <select class="select" id="rot-preset-select" aria-label="Rotation pattern preset">
          ${presets
            .map(
              (p) =>
                `<option value="${escapeHtml(p.id)}" ${p.id === activePreset ? "selected" : ""}>${escapeHtml(p.name)}</option>`
            )
            .join("")}
        </select>

        <div class="week-nav">
          <button type="button" data-action="rot-prev" title="Previous span" ${startW <= 1 ? "disabled" : ""}>‹</button>
          <span class="week-label" style="min-width:120px;">Weeks ${startW} – ${endW}</span>
          <button type="button" data-action="rot-next" title="Next span">›</button>
        </div>
        <button type="button" class="btn btn-outline btn-sm" data-action="rot-reset-w1">Week 1</button>

        <div class="segmented" role="group" aria-label="Rotation span">
          <button type="button" class="${span === fullCycleSpan ? "active" : ""}" data-action="rot-span" data-weeks="${fullCycleSpan}" title="Show full cycle + repeat week">W1–W${fullCycleSpan}</button>
          <button type="button" class="${span === 12 ? "active" : ""}" data-action="rot-span" data-weeks="12">12W</button>
          <button type="button" class="${span === 52 ? "active" : ""}" data-action="rot-span" data-weeks="52">52W</button>
        </div>
      </div>

      <div class="toolbar-group">
        <div class="segmented" role="group" aria-label="Matrix layout">
          <button type="button" class="${effectiveMode === "summary" ? "active" : ""}" data-action="rot-mode" data-mode="summary">Weekly Summary</button>
          <button type="button" class="${effectiveMode === "daily" ? "active" : ""}" data-action="rot-mode" data-mode="daily" ${span > 12 ? "disabled title='Daily grid available for 6 or 12 weeks'" : ""}>Daily Excel Grid</button>
        </div>
      </div>
    </section>

    ${renderCycleLegend(matrix)}

    <section class="card rotation-scroll">
      ${
        !matrix.rows || matrix.rows.length === 0
          ? `<div class="empty-box" style="padding:48px 24px;">
               <h3 style="margin:0 0 8px;color:var(--text);font-size:17px;">No employees added yet</h3>
               <p style="margin:0 auto 18px;max-width:440px;font-size:13.5px;color:var(--muted);">
                 Import your Week 1 schedule from Excel/CSV/JSON or add employees manually to generate the rotation.
               </p>
               <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;margin-bottom:14px;">
                 <button type="button" class="btn btn-primary btn-sm" data-action="open-import-week1" ${ui.busy ? "disabled" : ""}>Import W1 (CSV / Excel)</button>
                 <button type="button" class="btn btn-outline btn-sm" data-action="add-employee" ${ui.busy ? "disabled" : ""}>+ Add Employee</button>
               </div>
               <a href="/api/import/template-csv" download style="font-size:12.5px;color:var(--primary);font-weight:600;text-decoration:none;">
                 Download Sample CSV Template
               </a>
             </div>`
          : effectiveMode === "daily"
            ? renderDailyExcelTable(matrix)
            : renderSummaryTable(matrix)
      }
    </section>
  `;
}
