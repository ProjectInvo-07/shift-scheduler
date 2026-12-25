/**
 * REST API client + shared formatting/escaping helpers for ShiftFlow.
 */

export const DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const PERIODS = ["Morning", "Afternoon", "Night"];

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function roleClass(role) {
  return "role-" + String(role || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

export function initials(name) {
  return String(name || "?")
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("") || "?";
}

export function formatShortDate(isoDate) {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

export function formatWeekRange(weekStartIso) {
  const [y, m, d] = weekStartIso.split("-").map(Number);
  const start = new Date(Date.UTC(y, m - 1, d));
  const end = new Date(Date.UTC(y, m - 1, d + 6));
  const s = start.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
  const sameMonth = start.getUTCMonth() === end.getUTCMonth();
  const e = sameMonth
    ? `${end.getUTCDate()}, ${end.getUTCFullYear()}`
    : end.toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
        timeZone: "UTC",
      });
  return `${s} – ${e}`;
}

export function shiftPeriod(startTime) {
  const hour = Number(String(startTime || "00:00").split(":")[0]);
  if (hour >= 5 && hour <= 11) return "Morning";
  if (hour >= 12 && hour <= 17) return "Afternoon";
  return "Night";
}

export function shiftDurationHours(shift) {
  const [sh, sm] = String(shift.startTime || "00:00").split(":").map(Number);
  const [eh, em] = String(shift.endTime || "00:00").split(":").map(Number);
  let mins = eh * 60 + em - (sh * 60 + sm);
  if (mins <= 0) mins += 24 * 60;
  return Math.round((mins / 60) * 100) / 100;
}

export function formatCurrency(amount) {
  return "$" + Number(amount || 0).toLocaleString("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  });
}

async function request(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let data = null;
  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await res.json();
  } else {
    data = await res.text();
  }
  if (!res.ok) {
    const msg = (data && typeof data === "object" && data.error) || `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data;
}

export const api = {
  getState(weekStart) {
    const q = weekStart ? `?weekStart=${encodeURIComponent(weekStart)}` : "";
    return request(`/api/state${q}`);
  },
  createEmployee(payload) {
    return request("/api/employees", { method: "POST", body: JSON.stringify(payload) });
  },
  updateEmployee(id, payload) {
    return request(`/api/employees/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },
  deleteEmployee(id) {
    return request(`/api/employees/${encodeURIComponent(id)}`, { method: "DELETE" });
  },
  createTemplate(payload) {
    return request("/api/templates", { method: "POST", body: JSON.stringify(payload) });
  },
  updateTemplate(id, payload) {
    return request(`/api/templates/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },
  deleteTemplate(id) {
    return request(`/api/templates/${encodeURIComponent(id)}`, { method: "DELETE" });
  },
  createShift(payload) {
    return request("/api/shifts", { method: "POST", body: JSON.stringify(payload) });
  },
  updateShift(id, payload) {
    return request(`/api/shifts/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },
  deleteShift(id) {
    return request(`/api/shifts/${encodeURIComponent(id)}`, { method: "DELETE" });
  },
  evaluateCandidates(payload) {
    return request("/api/shifts/candidates", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  autoAllocate(weekStart, scope = "open", allowOvertimeFallback = undefined) {
    const body = { weekStart, scope };
    if (typeof allowOvertimeFallback === "boolean") {
      body.allowOvertimeFallback = allowOvertimeFallback;
    }
    return request("/api/schedule/auto-allocate", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
  generateWeek(weekStart) {
    return request("/api/schedule/generate-week", {
      method: "POST",
      body: JSON.stringify({ weekStart }),
    });
  },
  clearAssignments(weekStart) {
    return request("/api/schedule/clear-assignments", {
      method: "POST",
      body: JSON.stringify({ weekStart }),
    });
  },
  updateSettings(payload) {
    return request("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
  },
  resetDemo() {
    return request("/api/reset", { method: "POST" });
  },
  getRotationMatrix(startWeek = 1, weeks = 6) {
    return request(
      `/api/rotation/matrix?startWeek=${encodeURIComponent(startWeek)}&weeks=${encodeURIComponent(weeks)}`
    );
  },
  applyRotation(payload) {
    return request("/api/rotation/apply", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  applyRotationPreset(presetId, applyWeeks = 6) {
    return request("/api/rotation/preset", {
      method: "POST",
      body: JSON.stringify({ presetId, applyWeeks }),
    });
  },
  assignWeekShift(payload) {
    return request("/api/schedule/assign-week-shift", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  importWeek1(payload) {
    return request("/api/import/week1", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
