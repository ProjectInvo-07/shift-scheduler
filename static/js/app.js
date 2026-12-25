/**
 * ShiftFlow Application Controller.
 */

import { api, escapeHtml } from "./api.js";
import { renderRotationView } from "./rotationView.js";
import { renderRosterView } from "./rosterView.js";
import { renderTeamView } from "./teamView.js";
import { renderTemplatesView } from "./templatesView.js";
import { renderAnalyticsView } from "./analyticsView.js";
import {
  openEmployeeModal,
  openImportWeek1Modal,
  openShiftModal,
  openTemplateModal,
  openWeekShiftModal,
} from "./modals.js";

const appContent = document.getElementById("app-content");
const modalRoot = document.getElementById("modal-root");
const toastContainer = document.getElementById("toast-container");

let state = null;
let matrix = null;

const ui = {
  tab: "rotation",
  viewMode: "employee",
  roleFilter: "ALL",
  teamRoleFilter: "ALL",
  searchQuery: "",
  conflictsOpen: false,
  conflictFilter: "all",
  allocationBanner: null,
  rotStartWeek: 1,
  rotWeeks: 6,
  rotViewMode: "summary",
  busy: false,
};

function showToast(message, type = "default") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.innerHTML = `<span>${escapeHtml(message)}</span>`;
  toastContainer.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.2s ease";
    setTimeout(() => el.remove(), 220);
  }, 3400);
}

function addDaysIso(isoDate, deltaDays) {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays));
  return dt.toISOString().slice(0, 10);
}

function weekStartForNumber(anchorIso, weekNum) {
  return addDaysIso(anchorIso, (Number(weekNum) - 1) * 7);
}

function updateNavTabs() {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    const active = btn.dataset.tab === ui.tab;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
}

async function loadState(weekStart = state?.weekStart, refreshMatrix = true) {
  try {
    const promises = [api.getState(weekStart)];
    if (refreshMatrix) {
      promises.push(api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks));
    }
    const results = await Promise.all(promises);
    state = results[0];
    if (refreshMatrix) {
      matrix = results[1];
    }
    render();
  } catch (err) {
    appContent.innerHTML = `
      <div class="card empty-box">
        <h3 style="color:var(--error);margin-top:0;">Unable to load schedule</h3>
        <p>${escapeHtml(err.message)}</p>
        <button type="button" class="btn btn-primary btn-sm" id="btn-retry-load">Retry</button>
      </div>
    `;
    document.getElementById("btn-retry-load")?.addEventListener("click", () => loadState(weekStart, true));
  }
}

async function loadMatrixOnly() {
  try {
    matrix = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
    render();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function render() {
  if (!state) return;
  updateNavTabs();

  const hadSearchFocus = document.activeElement?.id === "roster-search";
  const searchCursor = hadSearchFocus ? document.activeElement.selectionStart : null;

  if (ui.tab === "rotation") {
    appContent.innerHTML = renderRotationView(state, matrix, ui);
  } else if (ui.tab === "roster") {
    appContent.innerHTML = renderRosterView(state, ui);
  } else if (ui.tab === "team") {
    appContent.innerHTML = renderTeamView(state, ui);
  } else if (ui.tab === "templates") {
    appContent.innerHTML = renderTemplatesView(state, ui);
  } else if (ui.tab === "analytics") {
    appContent.innerHTML = renderAnalyticsView(state, ui);
  }

  bindViewEvents();

  if (hadSearchFocus) {
    const inp = document.getElementById("roster-search");
    if (inp) {
      inp.focus();
      if (searchCursor !== null) inp.setSelectionRange(searchCursor, searchCursor);
    }
  }
}

async function runBusyAction(fn) {
  ui.busy = true;
  render();
  try {
    await fn();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    ui.busy = false;
    render();
  }
}

function handleAction(action, target) {
  if (!state) return;

  switch (action) {
    // --- Rotation Matrix Actions ---
    case "rot-prev":
      ui.rotStartWeek = Math.max(1, ui.rotStartWeek - (ui.rotWeeks >= 52 ? 12 : ui.rotWeeks));
      loadMatrixOnly();
      break;
    case "rot-next":
      ui.rotStartWeek = Math.min(52, ui.rotStartWeek + (ui.rotWeeks >= 52 ? 12 : ui.rotWeeks));
      loadMatrixOnly();
      break;
    case "rot-reset-w1":
      ui.rotStartWeek = 1;
      loadMatrixOnly();
      break;
    case "rot-span": {
      const weeks = Number(target.dataset.weeks);
      ui.rotWeeks = weeks;
      if (weeks > 12) ui.rotViewMode = "summary";
      loadMatrixOnly();
      break;
    }
    case "rot-mode":
      ui.rotViewMode = target.dataset.mode;
      render();
      break;
    case "jump-to-week": {
      const ws = target.dataset.weekStart;
      ui.tab = "roster";
      ui.allocationBanner = null;
      loadState(ws, false);
      break;
    }
    case "open-import-week1": {
      openImportWeek1Modal({
        root: modalRoot,
        anchorWeek: state.settings?.rotationAnchorWeek || state.weekStart,
        onImport: async (payload) => {
          const res = await api.importWeek1(payload);
          state = res.state;
          ui.rotStartWeek = 1;
          ui.rotWeeks = Math.max(ui.rotWeeks || 6, 12);
          matrix =
            ui.rotWeeks === 12 && res.matrix
              ? res.matrix
              : await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
          render();
          const info = res.result || {};
          const c = info.week1Counts || { A: 0, B: 0, C: 0 };
          const warnSuffix =
            info.warnings && info.warnings.length > 0
              ? ` (${info.warnings.length} note${info.warnings.length === 1 ? "" : "s"})`
              : "";
          showToast(
            `Imported ${info.importedCount} employees (${String(info.format || "").toUpperCase()}) · W1: ${c.A}A/${c.B}B/${c.C}C${warnSuffix}.`,
            info.warnings?.length ? "warning" : "success"
          );
        },
      });
      break;
    }
    case "edit-week-shift": {
      const empId = target.dataset.empId;
      const emp = state.employees.find((e) => e.id === empId);
      if (!emp) return;
      const ws = target.dataset.weekStart;
      const wn = Number(target.dataset.weekNum);
      const curCode = target.dataset.curCode;
      const prevCode = target.dataset.prevCode || null;
      const weekHolders = { A: [], B: [], C: [] };
      if (matrix?.rows) {
        for (const row of matrix.rows) {
          if (row.employeeId === empId) continue;
          const cell = row.weeks?.find((w) => w.weekNumber === wn);
          if (cell && weekHolders[cell.shiftCode]) {
            weekHolders[cell.shiftCode].push(row.name);
          }
        }
        weekHolders.A.sort();
        weekHolders.B.sort();
        weekHolders.C.sort();
      }
      openWeekShiftModal({
        root: modalRoot,
        employee: emp,
        weekNumber: wn,
        weekStart: ws,
        currentCode: curCode,
        prevCode,
        noRepeat: Boolean(state.settings?.noConsecutiveSameShift),
        uniqueTurnAC: Boolean(state.settings?.uniqueTurnAC),
        weekHolders,
        targetCounts: {
          A: state.settings?.targetACount ?? 2,
          C: state.settings?.targetCCount ?? 2,
        },
        onSelect: async (code) => {
          const res = await api.assignWeekShift({
            weekStart: ws,
            employeeId: empId,
            shiftCode: code,
            cascadeFuture: true,
          });
          state = res.state;
          matrix = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
          render();
          if (code) {
            const swaps = res.result?.swappedWith || [];
            const swapNote = swaps.length
              ? ` · Swapped ${swaps.map((s) => `${s.employeeName} → ${s.toCode}`).join(", ")}`
              : "";
            const cascadeNote = res.result?.cascadedFromWeek
              ? ` & recalculated W${res.result.cascadedFromWeek}+`
              : "";
            const repeated =
              (state.settings?.noConsecutiveSameShift && prevCode === code) ||
              (state.settings?.uniqueTurnAC && (code === "A" || code === "C") && prevCode === code);
            showToast(
              repeated
                ? `${emp.name} set to ${code} for W${wn}${swapNote}${cascadeNote} (Warning: repeats W${wn - 1}).`
                : `${emp.name} set to ${code} for W${wn}${swapNote}${cascadeNote}.`,
              repeated ? "warning" : "success"
            );
          } else {
            showToast(`Cleared Week ${wn} for ${emp.name}.`);
          }
        },
      });
      break;
    }
    case "quick-week-shift": {
      const empId = target.dataset.empId;
      const emp = state.employees.find((e) => e.id === empId);
      const code = target.dataset.code;
      if (!emp || !code) return;
      runBusyAction(async () => {
        const res = await api.assignWeekShift({
          weekStart: state.weekStart,
          employeeId: empId,
          shiftCode: code,
          cascadeFuture: true,
        });
        state = res.state;
        matrix = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
        const swaps = res.result?.swappedWith || [];
        const swapNote = swaps.length
          ? ` · Swapped ${swaps.map((s) => `${s.employeeName} → ${s.toCode}`).join(", ")}`
          : "";
        const cascadeNote = res.result?.cascadedFromWeek
          ? ` & recalculated W${res.result.cascadedFromWeek}+`
          : "";
        const hasErr = (state.analysis?.conflicts || []).some(
          (c) =>
            c.severity === "error" &&
            (c.employeeId === empId ||
              (c.type === "EARLY_TURN_REPEAT" && swaps.some((s) => s.employeeId === c.employeeId)))
        );
        showToast(
          `${emp.name} set to ${code} for W${state.weekNumber}${swapNote}${cascadeNote}.`,
          hasErr ? "warning" : "success"
        );
      });
      break;
    }
    case "apply-rotation-span":
      runBusyAction(async () => {
        const res = await api.applyRotation({
          startWeek: ui.rotStartWeek,
          numWeeks: ui.rotWeeks,
          overwrite: true,
        });
        state = res.state;
        matrix = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
        const endW = ui.rotStartWeek + ui.rotWeeks - 1;
        const offMsg =
          res.result.openTimeOffCount > 0
            ? ` (${res.result.openTimeOffCount} left open due to time off)`
            : "";
        showToast(
          `Applied rotation to Weeks ${ui.rotStartWeek}–${endW}: ${res.result.createdCount} shifts synced${offMsg}.`,
          "success"
        );
      });
      break;
    case "apply-rotation-current":
      runBusyAction(async () => {
        const wn = Math.max(1, state.weekNumber || 1);
        const res = await api.applyRotation({
          startWeek: wn,
          numWeeks: 1,
          overwrite: true,
          weekStart: state.weekStart,
        });
        state = res.state;
        matrix = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
        ui.allocationBanner = null;
        showToast(
          `Applied rotation to Week ${wn}: ${res.result.createdCount} shifts synced.`,
          "success"
        );
      });
      break;

    // --- Weekly Roster Actions ---
    case "prev-week":
      ui.allocationBanner = null;
      loadState(addDaysIso(state.weekStart, -7), false);
      break;
    case "next-week":
      ui.allocationBanner = null;
      loadState(addDaysIso(state.weekStart, 7), false);
      break;
    case "today-week":
      ui.allocationBanner = null;
      loadState(null, false);
      break;
    case "view-mode":
      ui.viewMode = target.dataset.mode;
      render();
      break;
    case "toggle-conflicts":
      ui.conflictsOpen = !ui.conflictsOpen;
      render();
      break;
    case "open-conflicts-info":
      ui.conflictsOpen = true;
      ui.conflictFilter = "info";
      render();
      break;
    case "conflict-filter":
      ui.conflictFilter = target.dataset.filter;
      render();
      break;
    case "dismiss-banner":
      ui.allocationBanner = null;
      render();
      break;

    case "auto-allocate-open":
      runBusyAction(async () => {
        const res = await api.autoAllocate(state.weekStart, "open");
        state = res.state;
        ui.allocationBanner = res.result;
        showToast(
          `Assigned ${res.result.assignedCount} open shift${res.result.assignedCount === 1 ? "" : "s"}.`,
          res.result.unfilledCount > 0 ? "warning" : "success"
        );
      });
      break;

    case "auto-allocate-all":
      if (!confirm("Re-allocate all shifts in this week from scratch using fairness rules?")) return;
      runBusyAction(async () => {
        const res = await api.autoAllocate(state.weekStart, "all");
        state = res.state;
        ui.allocationBanner = res.result;
        showToast(
          `Re-allocated week: ${res.result.assignedCount} filled, ${res.result.unfilledCount} open.`,
          res.result.unfilledCount > 0 ? "warning" : "success"
        );
      });
      break;

    case "generate-week":
      runBusyAction(async () => {
        const res = await api.generateWeek(state.weekStart);
        state = res.state;
        if (res.createdCount > 0) {
          showToast(`Created ${res.createdCount} open shift${res.createdCount === 1 ? "" : "s"} from templates.`, "success");
        } else {
          showToast("This week already matches all template requirements.");
        }
      });
      break;

    case "clear-assignments":
      if (!confirm("Unassign all employees from shifts in this week? (Shifts stay open.)")) return;
      runBusyAction(async () => {
        const res = await api.clearAssignments(state.weekStart);
        state = res.state;
        ui.allocationBanner = null;
        showToast(`Cleared ${res.clearedCount} assignment${res.clearedCount === 1 ? "" : "s"}.`);
      });
      break;

    case "add-shift":
      openShiftModal({
        root: modalRoot,
        state,
        defaults: {
          date: target.dataset.date || state.weekStart,
          employeeId: target.dataset.employeeId || "",
          role: target.dataset.role || state.roles[0],
          startTime: target.dataset.startTime || "14:00",
          endTime:
            target.dataset.startTime === "22:00"
              ? "06:00"
              : target.dataset.startTime === "06:00" || target.dataset.startTime === "08:00"
                ? "14:00"
                : "22:00",
          shiftCode:
            target.dataset.startTime === "22:00"
              ? "C"
              : target.dataset.startTime === "06:00" || target.dataset.startTime === "08:00"
                ? "A"
                : "B",
        },
        onSave: async (payload) => {
          await api.createShift(payload);
          await loadState(state.weekStart, false);
          showToast("Shift created.", "success");
        },
      });
      break;

    case "edit-shift": {
      const shift = state.shifts.find((s) => s.id === target.dataset.shiftId);
      if (!shift) return;
      openShiftModal({
        root: modalRoot,
        state,
        shift,
        onSave: async (payload, id) => {
          const shouldCascade = Boolean(payload._cascadeWeek);
          delete payload._cascadeWeek;
          if (shouldCascade && payload.shiftCode && payload.employeeId) {
            const res = await api.assignWeekShift({
              weekStart: payload.date,
              employeeId: payload.employeeId,
              shiftCode: payload.shiftCode,
              cascadeFuture: true,
            });
            state = res.state;
            matrix = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
            render();
            const swaps = res.result?.swappedWith || [];
            const swapNote = swaps.length
              ? ` · Swapped ${swaps.map((s) => `${s.employeeName} → ${s.toCode}`).join(", ")}`
              : "";
            showToast(
              `Updated ${payload.shiftCode} from W${res.result.weekNumber}+${swapNote}.`,
              "success"
            );
            return;
          }
          await api.updateShift(id, payload);
          await loadState(state.weekStart, true);
          showToast("Shift updated.", "success");
        },
        onDelete: async (id) => {
          await api.deleteShift(id);
          await loadState(state.weekStart, false);
          showToast("Shift deleted.");
        },
      });
      break;
    }

    case "add-employee":
      openEmployeeModal({
        root: modalRoot,
        state,
        onSave: async (payload) => {
          await api.createEmployee(payload);
          const m = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
          if (m.autoScaleCycle && ui.rotWeeks < m.nextRepeatWeek && m.nextRepeatWeek <= 52) {
            ui.rotWeeks = m.nextRepeatWeek;
          }
          await loadState(state.weekStart, true);
          showToast(
            m.autoScaleCycle
              ? `Employee added — cycle scaled to ${m.cycle.length} weeks (repeats at W${m.nextRepeatWeek}).`
              : "Employee added.",
            "success"
          );
        },
      });
      break;

    case "edit-employee": {
      const emp = state.employees.find((e) => e.id === target.dataset.empId);
      if (!emp) return;
      openEmployeeModal({
        root: modalRoot,
        state,
        employee: emp,
        onSave: async (payload, id) => {
          await api.updateEmployee(id, payload);
          await loadState(state.weekStart, true);
          showToast("Employee updated.", "success");
        },
        onDelete: async (id) => {
          await api.deleteEmployee(id);
          await loadState(state.weekStart, true);
          showToast("Employee removed.");
        },
      });
      break;
    }

    case "delete-employee": {
      const emp = state.employees.find((e) => e.id === target.dataset.empId);
      if (!emp) return;
      if (!confirm(`Delete ${emp.name}? Any shifts assigned to them will become Open.`)) return;
      runBusyAction(async () => {
        await api.deleteEmployee(emp.id);
        await loadState(state.weekStart, true);
        showToast(`Deleted ${emp.name}.`);
      });
      break;
    }

    case "add-template":
      openTemplateModal({
        root: modalRoot,
        state,
        onSave: async (payload) => {
          await api.createTemplate(payload);
          await loadState(state.weekStart, false);
          showToast("Template created.", "success");
        },
      });
      break;

    case "edit-template": {
      const tpl = state.templates.find((t) => t.id === target.dataset.tplId);
      if (!tpl) return;
      openTemplateModal({
        root: modalRoot,
        state,
        template: tpl,
        onSave: async (payload, id) => {
          await api.updateTemplate(id, payload);
          await loadState(state.weekStart, false);
          showToast("Template updated.", "success");
        },
        onDelete: async (id) => {
          await api.deleteTemplate(id);
          await loadState(state.weekStart, false);
          showToast("Template deleted.");
        },
      });
      break;
    }

    case "delete-template": {
      const tpl = state.templates.find((t) => t.id === target.dataset.tplId);
      if (!tpl) return;
      if (!confirm(`Delete template "${tpl.name}"?`)) return;
      runBusyAction(async () => {
        await api.deleteTemplate(tpl.id);
        await loadState(state.weekStart, false);
        showToast(`Deleted "${tpl.name}".`);
      });
      break;
    }

    default:
      break;
  }
}

function bindViewEvents() {
  appContent.querySelectorAll("[data-action]").forEach((el) => {
    el.addEventListener("click", () => handleAction(el.dataset.action, el));
  });

  const rotPreset = document.getElementById("rot-preset-select");
  if (rotPreset) {
    rotPreset.addEventListener("change", (e) => {
      const presetId = e.target.value;
      runBusyAction(async () => {
        const res = await api.applyRotationPreset(presetId, Math.max(6, Math.min(52, ui.rotWeeks)));
        state = res.state;
        matrix = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
        showToast(`Switched pattern to ${res.preset.name}.`, "success");
      });
    });
  }

  const weekJump = document.getElementById("roster-week-jump");
  if (weekJump) {
    weekJump.addEventListener("change", (e) => {
      const wn = Number(e.target.value);
      const anchor = state.settings?.rotationAnchorWeek || "2026-01-05";
      ui.allocationBanner = null;
      loadState(weekStartForNumber(anchor, wn), false);
    });
  }

  const roleFilter = document.getElementById("roster-role-filter");
  if (roleFilter) {
    roleFilter.addEventListener("change", (e) => {
      ui.roleFilter = e.target.value;
      render();
    });
  }

  const search = document.getElementById("roster-search");
  if (search) {
    search.addEventListener("input", (e) => {
      ui.searchQuery = e.target.value;
      render();
    });
  }

  const teamRoleFilter = document.getElementById("team-role-filter");
  if (teamRoleFilter) {
    teamRoleFilter.addEventListener("change", (e) => {
      ui.teamRoleFilter = e.target.value;
      render();
    });
  }

  const autoScaleChk = document.getElementById("rule-auto-scale");
  const rotCycleInput = document.getElementById("rule-rot-cycle");
  if (autoScaleChk && rotCycleInput) {
    autoScaleChk.addEventListener("change", () => {
      rotCycleInput.disabled = autoScaleChk.checked;
    });
  }

  const settingsForm = document.getElementById("settings-form");
  if (settingsForm) {
    settingsForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const rotationAnchorWeek = document.getElementById("rule-anchor-week").value;
        const autoScaleCycle = document.getElementById("rule-auto-scale").checked;
        const rotationCycle = document.getElementById("rule-rot-cycle").value;
        const weekWiseShifts = document.getElementById("rule-week-wise").checked;
        const uniqueTurnAC = document.getElementById("rule-unique-ac").checked;
        const targetACount = Number(document.getElementById("rule-target-a").value || 2);
        const targetCCount = Number(document.getElementById("rule-target-c").value || 2);
        const noConsecutiveSameShift = document.getElementById("rule-no-repeat").checked;
        const minRestHours = Number(document.getElementById("rule-min-rest").value);
        const allowOvertimeFallback = document.getElementById("rule-ot-fallback").checked;
        const payload = {
          rotationAnchorWeek,
          autoScaleCycle,
          weekWiseShifts,
          uniqueTurnAC,
          targetACount,
          targetCCount,
          noConsecutiveSameShift,
          minRestHours,
          allowOvertimeFallback,
        };
        if (!autoScaleCycle) {
          payload.rotationCycle = rotationCycle;
        }
        await api.updateSettings(payload);
        await loadState(rotationAnchorWeek, true);
        showToast("Scheduler & rotation rules saved.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }
}

// Top navbar events
document.querySelectorAll(".nav-tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    ui.tab = btn.dataset.tab;
    render();
  });
});

document.getElementById("btn-export-csv").addEventListener("click", () => {
  if (!state) return;
  window.location.href = `/api/export/csv?weekStart=${encodeURIComponent(state.weekStart)}`;
  showToast("Downloading weekly CSV roster…");
});

document.getElementById("btn-export-json").addEventListener("click", () => {
  if (!state) return;
  window.location.href = `/api/export/json?weekStart=${encodeURIComponent(state.weekStart)}`;
  showToast("Downloading JSON snapshot…");
});

document.getElementById("btn-reset-demo").addEventListener("click", async () => {
  if (!confirm("Reset all in-memory data back to the 5-week Excel rotation dataset?")) return;
  try {
    state = await api.resetDemo();
    ui.rotStartWeek = 1;
    ui.rotWeeks = 6;
    ui.rotViewMode = "summary";
    ui.allocationBanner = null;
    ui.conflictsOpen = false;
    matrix = await api.getRotationMatrix(ui.rotStartWeek, ui.rotWeeks);
    render();
    showToast("Rotation demo data restored.", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Boot
loadState();
