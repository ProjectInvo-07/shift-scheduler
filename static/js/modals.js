/**
 * Reusable Modals:
 *  - Shift Modal (Create / Edit / Delete + Live Smart Candidate Picker)
 *  - Employee Modal (Create / Edit + Availability Matrix + Time-Off dates)
 *  - Template Modal (Create / Edit + Active Days checkboxes)
 */

import {
  DAY_LABELS,
  PERIODS,
  api,
  escapeHtml,
  roleClass,
  shiftDurationHours,
} from "./api.js";

function closeModal(root) {
  root.innerHTML = "";
  root.onkeydown = null;
}

function bindBackdropAndEsc(root, onClose) {
  const backdrop = root.querySelector(".modal-backdrop");
  if (!backdrop) return;
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) onClose();
  });
  const onKey = (e) => {
    if (e.key === "Escape") {
      document.removeEventListener("keydown", onKey);
      onClose();
    }
  };
  document.addEventListener("keydown", onKey);
  root.querySelectorAll("[data-close-modal]").forEach((btn) =>
    btn.addEventListener("click", () => {
      document.removeEventListener("keydown", onKey);
      onClose();
    })
  );
  return () => document.removeEventListener("keydown", onKey);
}

/* ---------- SHIFT MODAL (with Live Candidate Picker) ---------- */

export function openShiftModal({ root, state, shift = null, defaults = {}, onSave, onDelete }) {
  const isEdit = Boolean(shift);
  const initial = {
    title: shift?.title ?? defaults.title ?? "",
    date: shift?.date ?? defaults.date ?? state.weekStart,
    role: shift?.role ?? defaults.role ?? state.roles[0],
    startTime: shift?.startTime ?? defaults.startTime ?? "14:00",
    endTime: shift?.endTime ?? defaults.endTime ?? "22:00",
    shiftCode: shift?.shiftCode ?? defaults.shiftCode ?? "",
    employeeId: shift ? shift.employeeId || "" : defaults.employeeId || "",
    notes: shift?.notes ?? "",
  };

  let selectedEmployeeId = initial.employeeId;
  let fetchSeq = 0;

  root.innerHTML = `
    <div class="modal-backdrop">
      <div class="modal modal-lg" role="dialog" aria-modal="true" aria-label="${isEdit ? "Edit Shift" : "Add Shift"}">
        <div class="modal-header">
          <h3 class="modal-title">${isEdit ? "Edit Shift &amp; Allocation" : "Add New Shift"}</h3>
          <button type="button" class="btn btn-icon btn-ghost" data-close-modal aria-label="Close">✕</button>
        </div>

        <form id="shift-form" class="modal-body">
          <div id="shift-form-error" class="form-error" style="display:none;"></div>

          <div class="form-grid">
            <div class="form-field">
              <label class="form-label" for="sf-code">Shift Code (Preset)</label>
              <select id="sf-code" class="select">
                <option value="" ${initial.shiftCode === "" ? "selected" : ""}>Custom</option>
                <option value="A" ${initial.shiftCode === "A" ? "selected" : ""}>A — Morning (06:00–14:00)</option>
                <option value="B" ${initial.shiftCode === "B" ? "selected" : ""}>B — Afternoon (14:00–22:00)</option>
                <option value="C" ${initial.shiftCode === "C" ? "selected" : ""}>C — Night (22:00–06:00)</option>
              </select>
            </div>

            <div class="form-field">
              <label class="form-label" for="sf-title">Shift Title</label>
              <input id="sf-title" class="input" type="text" required placeholder="e.g. B · Afternoon Shift" value="${escapeHtml(initial.title)}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="sf-date">Date</label>
              <input id="sf-date" class="input" type="date" required value="${escapeHtml(initial.date)}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="sf-role">Role Required</label>
              <select id="sf-role" class="select">
                ${state.roles
                  .map(
                    (r) =>
                      `<option value="${escapeHtml(r)}" ${r === initial.role ? "selected" : ""}>${escapeHtml(r)}</option>`
                  )
                  .join("")}
              </select>
            </div>

            <div class="form-field">
              <label class="form-label" for="sf-start">Start Time</label>
              <input id="sf-start" class="input" type="time" required value="${escapeHtml(initial.startTime)}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="sf-end">End Time <span style="font-weight:400;color:var(--muted);" id="sf-dur-hint"></span></label>
              <input id="sf-end" class="input" type="time" required value="${escapeHtml(initial.endTime)}" />
            </div>

            <div class="form-field full">
              <label class="form-label" for="sf-notes">Notes (optional)</label>
              <input id="sf-notes" class="input" type="text" placeholder="Handover instructions, site notes…" value="${escapeHtml(initial.notes)}" />
            </div>

            ${
              isEdit && state.settings?.autoScaleCycle !== false
                ? `<div class="form-field full">
                     <label class="checkbox-row">
                       <input id="sf-cascade-week" type="checkbox" checked />
                       <span>Apply Shift Code (A/B/C) to the full week &amp; <strong>auto-recalculate all following weeks</strong></span>
                     </label>
                   </div>`
                : ""
            }
          </div>

          <div class="candidate-section">
            <div class="candidate-head">
              <span>Smart Candidate Picker</span>
              <span id="sf-cand-status" style="font-weight:500;color:var(--muted);">Evaluating…</span>
            </div>
            <div id="sf-cand-list" class="candidate-list">
              <div class="empty-box" style="padding:18px;">Loading candidates…</div>
            </div>
          </div>
        </form>

        <div class="modal-footer">
          <div style="display:flex;gap:8px;">
            ${
              isEdit
                ? `<button type="button" class="btn btn-danger-outline btn-sm" id="sf-delete">Delete</button>`
                : ""
            }
            ${
              isEdit && shift.employeeId
                ? `<button type="button" class="btn btn-outline btn-sm" id="sf-unassign">Unassign</button>`
                : ""
            }
          </div>
          <div style="display:flex;gap:8px;">
            <button type="button" class="btn btn-outline btn-sm" data-close-modal>Cancel</button>
            <button type="submit" form="shift-form" class="btn btn-primary btn-sm" id="sf-save">${isEdit ? "Save Changes" : "Create Shift"}</button>
          </div>
        </div>
      </div>
    </div>
  `;

  const cleanup = bindBackdropAndEsc(root, () => closeModal(root));

  const form = root.querySelector("#shift-form");
  const errBox = root.querySelector("#shift-form-error");
  const dateEl = root.querySelector("#sf-date");
  const roleEl = root.querySelector("#sf-role");
  const startEl = root.querySelector("#sf-start");
  const endEl = root.querySelector("#sf-end");
  const codeEl = root.querySelector("#sf-code");
  const titleEl = root.querySelector("#sf-title");
  const durHint = root.querySelector("#sf-dur-hint");
  const candStatus = root.querySelector("#sf-cand-status");
  const candList = root.querySelector("#sf-cand-list");

  const CODE_PRESETS = {
    A: { title: "A · Morning Shift", startTime: "06:00", endTime: "14:00" },
    B: { title: "B · Afternoon Shift", startTime: "14:00", endTime: "22:00" },
    C: { title: "C · Night Shift", startTime: "22:00", endTime: "06:00" },
  };
  codeEl.addEventListener("change", () => {
    const preset = CODE_PRESETS[codeEl.value];
    if (preset) {
      titleEl.value = preset.title;
      startEl.value = preset.startTime;
      endEl.value = preset.endTime;
      refreshCandidates();
    }
  });

  function updateDurHint() {
    if (startEl.value && endEl.value) {
      const h = shiftDurationHours({ startTime: startEl.value, endTime: endEl.value });
      const overnight = endEl.value <= startEl.value ? " · overnight" : "";
      durHint.textContent = `(${h}h${overnight})`;
    } else {
      durHint.textContent = "";
    }
  }

  function renderCandidateOption(c) {
    const selected = selectedEmployeeId === c.employeeId;
    const badges = [];
    if (c.eligible) badges.push(`<span class="pill pill-success">Eligible</span>`);
    if (c.preferredMatch && c.eligible) badges.push(`<span class="pill pill-info">Preferred</span>`);
    for (const h of c.hardIssues) {
      badges.push(`<span class="pill pill-error">${escapeHtml(h)}</span>`);
    }
    for (const w of c.warnings) {
      badges.push(`<span class="pill pill-warning">${escapeHtml(w)}</span>`);
    }
    return `
      <label class="candidate-option ${selected ? "selected" : ""}">
        <div class="candidate-left">
          <input type="radio" name="sf-assignee" value="${escapeHtml(c.employeeId)}" ${selected ? "checked" : ""} />
          <div>
            <div class="candidate-name">${escapeHtml(c.name)} <span class="role-badge ${roleClass(c.role)}" style="margin-left:4px;">${escapeHtml(c.role)}</span></div>
            <div class="candidate-tags">${badges.join("")}</div>
          </div>
        </div>
        <div class="candidate-right">
          <div><strong>${c.projectedHours}h</strong> / ${c.maxWeeklyHours}h</div>
          <div>${c.currentWeekHours}h → +${c.shiftHours}h</div>
        </div>
      </label>
    `;
  }

  async function refreshCandidates() {
    updateDurHint();
    if (!dateEl.value || !startEl.value || !endEl.value || !roleEl.value) return;
    const mySeq = ++fetchSeq;
    candStatus.textContent = "Evaluating…";
    try {
      const res = await api.evaluateCandidates({
        date: dateEl.value,
        role: roleEl.value,
        startTime: startEl.value,
        endTime: endEl.value,
        excludeShiftId: shift?.id || null,
      });
      if (mySeq !== fetchSeq) return;
      const cands = res.candidates || [];
      const eligible = cands.filter((c) => c.eligible);
      const others = cands.filter((c) => !c.eligible);

      candStatus.textContent = `${eligible.length} eligible · ${others.length} with conflicts`;

      const unassignedRow = `
        <label class="candidate-option ${selectedEmployeeId === "" ? "selected" : ""}">
          <div class="candidate-left">
            <input type="radio" name="sf-assignee" value="" ${selectedEmployeeId === "" ? "checked" : ""} />
            <div>
              <div class="candidate-name">Unassigned (Open Shift)</div>
              <div class="candidate-tags"><span class="pill pill-warning">Can be filled later via Auto-Allocate</span></div>
            </div>
          </div>
        </label>
      `;

      let html = unassignedRow;
      if (eligible.length > 0) {
        html += `<div class="candidate-group-label">Recommended / Eligible (${eligible.length})</div>`;
        html += eligible.map(renderCandidateOption).join("");
      }
      if (others.length > 0) {
        html += `<div class="candidate-group-label">Unavailable / Has Conflicts (override allowed)</div>`;
        html += others.map(renderCandidateOption).join("");
      }
      candList.innerHTML = html;

      candList.querySelectorAll('input[name="sf-assignee"]').forEach((radio) => {
        radio.addEventListener("change", () => {
          selectedEmployeeId = radio.value;
          candList.querySelectorAll(".candidate-option").forEach((lbl) => lbl.classList.remove("selected"));
          radio.closest(".candidate-option")?.classList.add("selected");
        });
      });
    } catch (err) {
      if (mySeq !== fetchSeq) return;
      candStatus.textContent = "Error";
      candList.innerHTML = `<div class="empty-box" style="padding:16px;color:var(--error);">${escapeHtml(err.message)}</div>`;
    }
  }

  [dateEl, roleEl, startEl, endEl].forEach((el) =>
    el.addEventListener("change", refreshCandidates)
  );
  refreshCandidates();

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.style.display = "none";
    const saveBtn = root.querySelector("#sf-save");
    saveBtn.disabled = true;
    try {
      const cascadeChk = root.querySelector("#sf-cascade-week");
      const payload = {
        title: titleEl.value.trim(),
        date: dateEl.value,
        role: roleEl.value,
        startTime: startEl.value,
        endTime: endEl.value,
        shiftCode: codeEl.value || null,
        notes: root.querySelector("#sf-notes").value.trim(),
        employeeId: selectedEmployeeId || null,
        _cascadeWeek: Boolean(cascadeChk?.checked && codeEl.value && selectedEmployeeId),
      };
      await onSave(payload, shift?.id || null);
      cleanup?.();
      closeModal(root);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.style.display = "block";
      saveBtn.disabled = false;
    }
  });

  const unassignBtn = root.querySelector("#sf-unassign");
  if (unassignBtn) {
    unassignBtn.addEventListener("click", async () => {
      try {
        await onSave({ employeeId: null }, shift.id);
        cleanup?.();
        closeModal(root);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.style.display = "block";
      }
    });
  }

  const deleteBtn = root.querySelector("#sf-delete");
  if (deleteBtn) {
    deleteBtn.addEventListener("click", async () => {
      try {
        await onDelete(shift.id);
        cleanup?.();
        closeModal(root);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.style.display = "block";
      }
    });
  }
}

/* ---------- EMPLOYEE MODAL ---------- */

export function openEmployeeModal({ root, state, employee = null, onSave, onDelete }) {
  const isEdit = Boolean(employee);
  const avail = {};
  for (let i = 0; i < 7; i++) {
    const k = String(i);
    if (employee?.availability?.[k]) {
      avail[k] = new Set(employee.availability[k]);
    } else if (!isEdit) {
      avail[k] = new Set(i < 5 ? ["Morning", "Afternoon"] : []);
    } else {
      avail[k] = new Set();
    }
  }
  const timeOff = new Set(employee?.timeOffDates || []);

  root.innerHTML = `
    <div class="modal-backdrop">
      <div class="modal modal-lg" role="dialog" aria-modal="true" aria-label="${isEdit ? "Edit Employee" : "Add Employee"}">
        <div class="modal-header">
          <h3 class="modal-title">${isEdit ? "Edit Employee" : "Add Employee"}</h3>
          <button type="button" class="btn btn-icon btn-ghost" data-close-modal aria-label="Close">✕</button>
        </div>

        <form id="emp-form" class="modal-body">
          <div id="emp-form-error" class="form-error" style="display:none;"></div>

          <div class="form-grid">
            <div class="form-field">
              <label class="form-label" for="ef-name">Full Name</label>
              <input id="ef-name" class="input" type="text" required value="${escapeHtml(employee?.name || "")}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="ef-role">Role</label>
              <select id="ef-role" class="select">
                ${state.roles
                  .map(
                    (r) => `<option value="${escapeHtml(r)}" ${r === (employee?.role || state.roles[0]) ? "selected" : ""}>${escapeHtml(r)}</option>`
                  )
                  .join("")}
              </select>
            </div>

            <div class="form-field">
              <label class="form-label" for="ef-email">Email</label>
              <input id="ef-email" class="input" type="email" placeholder="name@company.local" value="${escapeHtml(employee?.email || "")}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="ef-pref">Preferred Shift</label>
              <select id="ef-pref" class="select">
                ${PERIODS.map(
                  (p) => `<option value="${p}" ${p === (employee?.preferredShift || "Morning") ? "selected" : ""}>${p}</option>`
                ).join("")}
              </select>
            </div>

            <div class="form-field">
              <label class="form-label" for="ef-maxh">Max Weekly Hours</label>
              <input id="ef-maxh" class="input" type="number" min="1" max="84" step="1" required value="${escapeHtml(employee?.maxWeeklyHours ?? 40)}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="ef-rate">Hourly Rate ($)</label>
              <input id="ef-rate" class="input" type="number" min="0" max="1000" step="0.5" required value="${escapeHtml(employee?.hourlyRate ?? 28)}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="ef-rot-offset">Rotation Phase (Week 1 Shift)</label>
              <select id="ef-rot-offset" class="select">
                ${!isEdit ? `<option value="" selected>Auto — Next Unique Slot (Phase ${state.employees.filter((e) => e.inRotation !== false).length})</option>` : ""}
                ${(() => {
                  const rotCount = state.employees.filter((e) => e.inRotation !== false).length;
                  const cycleLen = Math.max(rotCount + (isEdit ? 0 : 1), state.settings?.rotationCycle?.length || 5);
                  const baseCycle = (() => {
                    if (state.settings?.autoScaleCycle === false) {
                      return state.settings?.rotationCycle || ["A", "B", "C", "B", "B"];
                    }
                    const preset = state.settings?.rotationPreset || "dynamic_2a_2c";
                    if (preset === "excel_dynamic") {
                      return cycleLen === 1
                        ? ["A"]
                        : cycleLen === 2
                          ? ["C", "A"]
                          : ["C", "A", ...Array(Math.max(0, cycleLen - 2)).fill("B")];
                    }
                    if (preset === "dynamic_no_repeat") {
                      return cycleLen === 1
                        ? ["A"]
                        : cycleLen === 2
                          ? ["A", "B"]
                          : ["A", ...Array.from({ length: Math.max(0, cycleLen - 1) }, (_, i) => (i % 2 === 0 ? "B" : "C"))];
                    }
                    if (preset === "dynamic_fair_ac") {
                      if (cycleLen === 1) return ["A"];
                      if (cycleLen === 2) return ["A", "C"];
                      const arr = Array(cycleLen).fill("B");
                      arr[0] = "A";
                      arr[Math.floor(cycleLen / 2)] = "C";
                      return arr;
                    }
                    // dynamic_2a_2c (Fair Turn-Queue): slots 0..tA-1 = A, tA..tA+tC-1 = C, rest = B
                    if (cycleLen === 1) return ["A"];
                    if (cycleLen === 2) return ["A", "C"];
                    if (cycleLen === 3) return ["A", "C", "B"];
                    const tA = Math.min(cycleLen, Math.max(1, Number(state.settings?.targetACount ?? 2)));
                    const tC = Math.min(Math.max(0, cycleLen - tA), Math.max(1, Number(state.settings?.targetCCount ?? 2)));
                    const arr = Array(cycleLen).fill("B");
                    for (let i = 0; i < tA; i++) arr[i] = "A";
                    for (let i = 0; i < tC; i++) arr[tA + i] = "C";
                    return arr;
                  })();
                  const shiftNames = { A: "Morning", B: "Afternoon", C: "Night" };
                  const ownerByPhase = new Map();
                  for (const e of state.employees) {
                    if (e.inRotation !== false && e.id !== employee?.id) {
                      ownerByPhase.set(Number(e.rotationOffset ?? 0), e.name);
                    }
                  }
                  const totalOpts = state.settings?.autoScaleCycle !== false ? cycleLen : baseCycle.length;
                  return Array.from({ length: totalOpts }, (_, idx) => {
                    const code = baseCycle[idx % baseCycle.length] || "B";
                    const owner = ownerByPhase.get(idx);
                    const swapHint = owner ? ` [swap with ${owner}]` : " [open]";
                    const isSelected = isEdit && Number(employee?.rotationOffset ?? 0) === idx;
                    return `<option value="${idx}" ${isSelected ? "selected" : ""}>Phase ${idx} → W1: ${code} (${shiftNames[code]})${swapHint}</option>`;
                  }).join("");
                })()}
              </select>
              <span style="font-size:11px;color:var(--muted);">Unique phases guarantee no two employees share the same cycle slot. Choosing an occupied phase cleanly swaps positions.</span>
            </div>

            <div class="form-field" style="justify-content:center;">
              <label class="checkbox-row" style="margin-top:14px;">
                <input id="ef-in-rot" type="checkbox" ${employee?.inRotation !== false ? "checked" : ""} />
                <span>Include in cyclic rotation</span>
              </label>
            </div>
          </div>

          <div class="form-field">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <label class="form-label">Weekly Availability Matrix</label>
              <div style="display:flex;gap:6px;">
                <button type="button" class="btn btn-xs btn-outline" id="ef-weekdays">Weekdays M+A</button>
                <button type="button" class="btn btn-xs btn-outline" id="ef-all-on">All On</button>
                <button type="button" class="btn btn-xs btn-ghost" id="ef-clear-avail">Clear</button>
              </div>
            </div>
            <table class="avail-matrix">
              <thead>
                <tr>
                  <th style="width:92px;">Period</th>
                  ${DAY_LABELS.map((d) => `<th>${d}</th>`).join("")}
                </tr>
              </thead>
              <tbody id="ef-matrix-body"></tbody>
            </table>
          </div>

          <div class="form-field">
            <label class="form-label">Time-Off Dates</label>
            <div class="timeoff-row">
              <input id="ef-timeoff-input" class="input" type="date" value="${escapeHtml(state.weekStart)}" />
              <button type="button" class="btn btn-outline btn-sm" id="ef-add-timeoff">Add Date</button>
            </div>
            <div id="ef-timeoff-tags" class="chip-list" style="margin-top:6px;"></div>
          </div>
        </form>

        <div class="modal-footer">
          <div>
            ${
              isEdit
                ? `<button type="button" class="btn btn-danger-outline btn-sm" id="ef-delete">Delete Employee</button>`
                : ""
            }
          </div>
          <div style="display:flex;gap:8px;">
            <button type="button" class="btn btn-outline btn-sm" data-close-modal>Cancel</button>
            <button type="submit" form="emp-form" class="btn btn-primary btn-sm" id="ef-save">${isEdit ? "Save Changes" : "Add Employee"}</button>
          </div>
        </div>
      </div>
    </div>
  `;

  const cleanup = bindBackdropAndEsc(root, () => closeModal(root));
  const matrixBody = root.querySelector("#ef-matrix-body");
  const tagsBox = root.querySelector("#ef-timeoff-tags");
  const errBox = root.querySelector("#emp-form-error");

  function renderMatrix() {
    matrixBody.innerHTML = PERIODS.map(
      (p) => `
        <tr>
          <th style="text-align:left;padding-left:10px;">${p}</th>
          ${DAY_LABELS.map((_, idx) => {
            const on = avail[String(idx)].has(p);
            return `<td><button type="button" class="avail-toggle ${on ? "on" : ""}" data-day="${idx}" data-period="${p}">${on ? "Yes" : "—"}</button></td>`;
          }).join("")}
        </tr>
      `
    ).join("");
    matrixBody.querySelectorAll(".avail-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const k = btn.dataset.day;
        const p = btn.dataset.period;
        if (avail[k].has(p)) avail[k].delete(p);
        else avail[k].add(p);
        renderMatrix();
      });
    });
  }

  function renderTimeOff() {
    const sorted = Array.from(timeOff).sort();
    if (sorted.length === 0) {
      tagsBox.innerHTML = `<span style="font-size:12px;color:var(--muted);">No time-off dates added.</span>`;
      return;
    }
    tagsBox.innerHTML = sorted
      .map(
        (d) => `<span class="tag-removable">${escapeHtml(d)} <button type="button" data-remove-date="${escapeHtml(d)}" aria-label="Remove ${escapeHtml(d)}">×</button></span>`
      )
      .join("");
    tagsBox.querySelectorAll("[data-remove-date]").forEach((btn) => {
      btn.addEventListener("click", () => {
        timeOff.delete(btn.dataset.removeDate);
        renderTimeOff();
      });
    });
  }

  renderMatrix();
  renderTimeOff();

  root.querySelector("#ef-weekdays").addEventListener("click", () => {
    for (let i = 0; i < 7; i++) {
      avail[String(i)] = new Set(i < 5 ? ["Morning", "Afternoon"] : []);
    }
    renderMatrix();
  });
  root.querySelector("#ef-all-on").addEventListener("click", () => {
    for (let i = 0; i < 7; i++) avail[String(i)] = new Set(PERIODS);
    renderMatrix();
  });
  root.querySelector("#ef-clear-avail").addEventListener("click", () => {
    for (let i = 0; i < 7; i++) avail[String(i)] = new Set();
    renderMatrix();
  });
  root.querySelector("#ef-add-timeoff").addEventListener("click", () => {
    const val = root.querySelector("#ef-timeoff-input").value;
    if (val) {
      timeOff.add(val);
      renderTimeOff();
    }
  });

  root.querySelector("#emp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.style.display = "none";
    const saveBtn = root.querySelector("#ef-save");
    saveBtn.disabled = true;
    try {
      const normalizedAvail = {};
      for (let i = 0; i < 7; i++) {
        normalizedAvail[String(i)] = PERIODS.filter((p) => avail[String(i)].has(p));
      }
      const rawPhase = root.querySelector("#ef-rot-offset").value;
      const payload = {
        name: root.querySelector("#ef-name").value.trim(),
        role: root.querySelector("#ef-role").value,
        email: root.querySelector("#ef-email").value.trim(),
        preferredShift: root.querySelector("#ef-pref").value,
        maxWeeklyHours: Number(root.querySelector("#ef-maxh").value),
        hourlyRate: Number(root.querySelector("#ef-rate").value),
        rotationOffset: rawPhase === "" ? null : Number(rawPhase),
        inRotation: root.querySelector("#ef-in-rot").checked,
        availability: normalizedAvail,
        timeOffDates: Array.from(timeOff).sort(),
      };
      await onSave(payload, employee?.id || null);
      cleanup?.();
      closeModal(root);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.style.display = "block";
      saveBtn.disabled = false;
    }
  });

  const delBtn = root.querySelector("#ef-delete");
  if (delBtn) {
    delBtn.addEventListener("click", async () => {
      if (!confirm(`Delete ${employee.name}? Any shifts assigned to them will become Open.`)) return;
      try {
        await onDelete(employee.id);
        cleanup?.();
        closeModal(root);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.style.display = "block";
      }
    });
  }
}

/* ---------- TEMPLATE MODAL ---------- */

export function openTemplateModal({ root, state, template = null, onSave, onDelete }) {
  const isEdit = Boolean(template);
  const activeDays = new Set(template?.days || [0, 1, 2, 3, 4]);

  root.innerHTML = `
    <div class="modal-backdrop">
      <div class="modal" role="dialog" aria-modal="true" aria-label="${isEdit ? "Edit Template" : "New Template"}">
        <div class="modal-header">
          <h3 class="modal-title">${isEdit ? "Edit Shift Template" : "New Shift Template"}</h3>
          <button type="button" class="btn btn-icon btn-ghost" data-close-modal aria-label="Close">✕</button>
        </div>

        <form id="tpl-form" class="modal-body">
          <div id="tpl-form-error" class="form-error" style="display:none;"></div>

          <div class="form-grid">
            <div class="form-field full">
              <label class="form-label" for="tf-name">Template Name</label>
              <input id="tf-name" class="input" type="text" required placeholder="e.g. Evening Support Desk" value="${escapeHtml(template?.name || "")}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="tf-role">Role</label>
              <select id="tf-role" class="select">
                ${state.roles
                  .map(
                    (r) => `<option value="${escapeHtml(r)}" ${r === (template?.role || state.roles[0]) ? "selected" : ""}>${escapeHtml(r)}</option>`
                  )
                  .join("")}
              </select>
            </div>

            <div class="form-field">
              <label class="form-label" for="tf-count">Required Staff per Day</label>
              <input id="tf-count" class="input" type="number" min="1" max="20" required value="${escapeHtml(template?.requiredCount ?? 1)}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="tf-start">Start Time</label>
              <input id="tf-start" class="input" type="time" required value="${escapeHtml(template?.startTime || "09:00")}" />
            </div>

            <div class="form-field">
              <label class="form-label" for="tf-end">End Time</label>
              <input id="tf-end" class="input" type="time" required value="${escapeHtml(template?.endTime || "17:00")}" />
            </div>

            <div class="form-field full">
              <label class="form-label">Active Days</label>
              <div class="day-checks">
                ${DAY_LABELS.map(
                  (d, idx) => `
                    <label class="day-check">
                      <input type="checkbox" name="tf-day" value="${idx}" ${activeDays.has(idx) ? "checked" : ""} />
                      ${d}
                    </label>
                  `
                ).join("")}
              </div>
            </div>
          </div>
        </form>

        <div class="modal-footer">
          <div>
            ${
              isEdit
                ? `<button type="button" class="btn btn-danger-outline btn-sm" id="tf-delete">Delete Template</button>`
                : ""
            }
          </div>
          <div style="display:flex;gap:8px;">
            <button type="button" class="btn btn-outline btn-sm" data-close-modal>Cancel</button>
            <button type="submit" form="tpl-form" class="btn btn-primary btn-sm" id="tf-save">${isEdit ? "Save Changes" : "Create Template"}</button>
          </div>
        </div>
      </div>
    </div>
  `;

  const cleanup = bindBackdropAndEsc(root, () => closeModal(root));
  const errBox = root.querySelector("#tpl-form-error");

  root.querySelector("#tpl-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.style.display = "none";
    const saveBtn = root.querySelector("#tf-save");
    saveBtn.disabled = true;
    try {
      const days = Array.from(root.querySelectorAll('input[name="tf-day"]:checked')).map((el) =>
        Number(el.value)
      );
      const payload = {
        name: root.querySelector("#tf-name").value.trim(),
        role: root.querySelector("#tf-role").value,
        requiredCount: Number(root.querySelector("#tf-count").value),
        startTime: root.querySelector("#tf-start").value,
        endTime: root.querySelector("#tf-end").value,
        days,
      };
      await onSave(payload, template?.id || null);
      cleanup?.();
      closeModal(root);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.style.display = "block";
      saveBtn.disabled = false;
    }
  });

  const delBtn = root.querySelector("#tf-delete");
  if (delBtn) {
    delBtn.addEventListener("click", async () => {
      if (!confirm(`Delete template "${template.name}"?`)) return;
      try {
        await onDelete(template.id);
        cleanup?.();
        closeModal(root);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.style.display = "block";
      }
    });
  }
}

/* ---------- WEEK SHIFT MODAL (Set one shift A/B/C for entire week) ---------- */

export function openWeekShiftModal({
  root,
  employee,
  weekNumber,
  weekStart,
  currentCode,
  prevCode,
  noRepeat = true,
  uniqueTurnAC = false,
  weekHolders = {},
  targetCounts = { A: 2, C: 2 },
  onSelect,
}) {
  const options = [
    { code: "A", name: "Morning", time: "06:00–14:00" },
    { code: "B", name: "Afternoon", time: "14:00–22:00" },
    { code: "C", name: "Night", time: "22:00–06:00" },
  ];

  root.innerHTML = `
    <div class="modal-backdrop">
      <div class="modal" style="max-width:460px;" role="dialog" aria-modal="true" aria-label="Set Week Shift">
        <div class="modal-header">
          <h3 class="modal-title">${escapeHtml(employee.name)} — Week ${weekNumber}</h3>
          <button type="button" class="btn btn-icon btn-ghost" data-close-modal aria-label="Close">✕</button>
        </div>
        <div class="modal-body">
          <div style="font-size:12.5px;color:var(--muted);">
            Week starting <strong>${escapeHtml(weekStart)}</strong> (Mon–Fri, Sat–Sun off).
            <br /><span style="color:var(--primary);font-weight:600;">Changing this week swaps phases &amp; auto-recalculates Week ${weekNumber} and all following weeks.</span>
            ${
              prevCode
                ? `<br />Previous week shift: <span class="code-badge shift-code-${escapeHtml(prevCode)}">${escapeHtml(prevCode)}</span>${
                    noRepeat
                      ? ` · Recommended: <strong>${options
                          .filter((o) => o.code !== prevCode)
                          .map((o) => o.code)
                          .join(" or ")}</strong>`
                      : ""
                  }`
                : ""
            }
          </div>

          <div class="week-shift-options">
            ${options
              .map((o) => {
                const isCur = currentCode === o.code;
                const holderList = !isCur
                  ? Array.isArray(weekHolders[o.code])
                    ? weekHolders[o.code]
                    : weekHolders[o.code]
                      ? [weekHolders[o.code]]
                      : []
                  : [];
                const willSwap = holderList.length > 0;
                const swapName = willSwap ? holderList[0] : null;
                const swapTarget = currentCode && currentCode !== o.code ? currentCode : "B";
                const isRepeat =
                  !isCur &&
                  ((noRepeat && prevCode === o.code) ||
                    (uniqueTurnAC && (o.code === "A" || o.code === "C") && prevCode === o.code));
                const subText = willSwap
                  ? `${o.time} · Swaps ${escapeHtml(swapName)} → ${swapTarget} &amp; recalculates W${weekNumber}+`
                  : `${o.time} · Mon–Fri (40h)`;
                const pillCls = isCur
                  ? "pill-info"
                  : isRepeat
                    ? "pill-error"
                    : willSwap
                      ? "pill-warning"
                      : "pill-success";
                const pillText = isCur
                  ? "Current"
                  : willSwap
                    ? `Swap w/ ${swapName}`
                    : isRepeat
                      ? "Repeat"
                      : "Allowed";
                return `
                  <button type="button" class="week-opt-btn ${isCur ? "selected" : ""} ${isRepeat && !willSwap ? "repeat-warn" : ""}" data-pick-code="${o.code}">
                    <div style="display:flex;align-items:center;gap:10px;">
                      <span class="code-badge shift-code-${o.code}">${o.code}</span>
                      <div style="text-align:left;">
                        <div style="font-weight:700;font-size:13.5px;">${o.name} Shift</div>
                        <div style="font-size:11.5px;color:var(--muted);">${subText}</div>
                      </div>
                    </div>
                    <span class="pill ${pillCls}">${escapeHtml(pillText)}</span>
                  </button>
                `;
              })
              .join("")}
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-ghost btn-sm" style="color:var(--error);" id="ws-clear">Clear Week</button>
          <button type="button" class="btn btn-outline btn-sm" data-close-modal>Cancel</button>
        </div>
      </div>
    </div>
  `;

  const cleanup = bindBackdropAndEsc(root, () => closeModal(root));

  root.querySelectorAll("[data-pick-code]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await onSelect(btn.dataset.pickCode);
      cleanup?.();
      closeModal(root);
    });
  });

  root.querySelector("#ws-clear").addEventListener("click", async () => {
    await onSelect(null);
    cleanup?.();
    closeModal(root);
  });
}

export function openImportWeek1Modal({ root, anchorWeek, onImport }) {
  let selectedFile = null;

  root.innerHTML = `
    <div class="modal-backdrop">
      <div class="modal" style="max-width:520px;" role="dialog" aria-modal="true" aria-label="Import Week 1 Schedule">
        <div class="modal-header">
          <h3 class="modal-title">Import Week 1 (CSV / Excel / JSON)</h3>
          <button type="button" class="btn btn-icon btn-ghost" data-close-modal aria-label="Close">✕</button>
        </div>
        <div class="modal-body">
          <label class="import-dropzone" id="imp-dropzone" for="imp-file">
            <input type="file" id="imp-file" accept=".xlsx,.csv,.tsv,.json,.txt" style="display:none;" />
            <div style="font-weight:700;font-size:13.5px;color:var(--text);" id="imp-file-label">
              Click to choose a file or drag &amp; drop here
            </div>
            <div style="font-size:12px;color:var(--muted);margin-top:4px;">
              Supports <strong>.xlsx</strong> (Excel), <strong>.csv / .tsv</strong>, and <strong>.json</strong> exports
            </div>
          </label>

          <div style="display:flex;flex-direction:column;gap:8px;margin-top:14px;">
            <label style="font-size:12px;font-weight:600;color:var(--text-secondary);">Import Mode</label>
            <label style="display:flex;align-items:center;gap:8px;font-size:13px;cursor:pointer;">
              <input type="radio" name="imp-mode" value="replace" checked />
              <span><strong>Replace current team</strong> with imported Week 1</span>
            </label>
            <label style="display:flex;align-items:center;gap:8px;font-size:13px;cursor:pointer;">
              <input type="radio" name="imp-mode" value="merge" />
              <span><strong>Merge / add</strong> into current team</span>
            </label>
          </div>

          <div class="form-group" style="margin-top:12px;">
            <label class="form-label" for="imp-anchor">Week 1 Start Date (Monday)</label>
            <input type="date" class="input" id="imp-anchor" value="${escapeHtml(anchorWeek || "2026-01-05")}" />
          </div>

          <div style="margin-top:12px;padding:10px 12px;border-radius:var(--radius-sm);background:var(--surface-subtle);border:1px solid var(--border);font-size:12px;color:var(--text-secondary);line-height:1.45;">
            <strong>Supported formats:</strong><br />
            • <strong>Excel daily grid</strong> (e.g. <code>Shift.xlsx</code>): <code>Name</code> + <code>Monday…Sunday</code><br />
            • <strong>Simple table</strong>: <code>Name, W1</code> (+ optional <code>Role, MaxWeeklyHours, HourlyRate</code>)<br />
            • <strong>ShiftFlow JSON</strong> exported from the topbar
            <div style="margin-top:6px;">
              <a href="/api/import/template-csv" download style="color:var(--primary);font-weight:600;text-decoration:none;">
                Download Sample CSV Template
              </a>
            </div>
          </div>

          <div id="imp-error" style="display:none;margin-top:10px;padding:8px 10px;border-radius:var(--radius-sm);background:#fef2f2;border:1px solid #fecaca;color:var(--error);font-size:12.5px;"></div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline btn-sm" data-close-modal>Cancel</button>
          <button type="button" class="btn btn-primary btn-sm" id="imp-submit" disabled>Import &amp; Build Rotation</button>
        </div>
      </div>
    </div>
  `;

  const cleanup = bindBackdropAndEsc(root, () => closeModal(root));
  const dropzone = root.querySelector("#imp-dropzone");
  const fileInput = root.querySelector("#imp-file");
  const fileLabel = root.querySelector("#imp-file-label");
  const submitBtn = root.querySelector("#imp-submit");
  const errBox = root.querySelector("#imp-error");

  function setFile(file) {
    errBox.style.display = "none";
    selectedFile = file || null;
    if (selectedFile) {
      fileLabel.textContent = `Selected: ${selectedFile.name} (${Math.max(1, Math.round(selectedFile.size / 1024))} KB)`;
      submitBtn.disabled = false;
    } else {
      fileLabel.textContent = "Click to choose a file or drag & drop here";
      submitBtn.disabled = true;
    }
  }

  fileInput.addEventListener("change", () => setFile(fileInput.files?.[0]));

  ["dragenter", "dragover"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.remove("dragover");
    });
  });
  dropzone.addEventListener("drop", (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (file) setFile(file);
  });

  submitBtn.addEventListener("click", () => {
    if (!selectedFile) return;
    errBox.style.display = "none";
    submitBtn.disabled = true;
    submitBtn.textContent = "Importing…";

    const mode = root.querySelector('input[name="imp-mode"]:checked')?.value || "replace";
    const chosenAnchor = root.querySelector("#imp-anchor")?.value || "";
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const resultStr = String(reader.result || "");
        const base64 = resultStr.includes(",") ? resultStr.split(",", 2)[1] : resultStr;
        await onImport({
          filename: selectedFile.name,
          contentBase64: base64,
          mode,
          anchorWeek: chosenAnchor || undefined,
        });
        cleanup?.();
        closeModal(root);
      } catch (err) {
        errBox.textContent = err?.message || "Failed to import file.";
        errBox.style.display = "block";
        submitBtn.disabled = false;
        submitBtn.textContent = "Import & Build Rotation";
      }
    };
    reader.onerror = () => {
      errBox.textContent = "Could not read selected file.";
      errBox.style.display = "block";
      submitBtn.disabled = false;
      submitBtn.textContent = "Import & Build Rotation";
    };
    reader.readAsDataURL(selectedFile);
  });
}
