// Thin wrapper over the REST API (architecture Section C, interface I1).
export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function call(method, path, body) {
  const res = await fetch(`/v1${path}`, {
    method,
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : data.detail;
    throw new ApiError(res.status, detail || `Request failed (${res.status})`);
  }
  return data;
}

export const api = {
  get: (p) => call("GET", p),
  post: (p, b) => call("POST", p, b ?? {}),
};

export const LABELS = {
  reusable: "Reusable",
  adaptable: "Adaptable",
  conflict: "Conflict",
  unknown: "Unknown",
  no_bearing: "No bearing",
};

export const STATUS = {
  queued: "Waiting to start",
  running: "Checking",
  draft: "Draft",
  submitted: "With reviewer",
  approved: "Approved",
  rejected: "Sent back",
  superseded: "Replaced by a newer one",
  cancelled: "Cancelled",
  failed: "Could not finish",
};

// The answer for one requirement, in the words the analyst uses.
// Plain names on screen; the stored values stay reuse/adapt/conflict/unclear/gap.
export const VERDICT = { reuse: "Already runs", adapt: "Needs changes", conflict: "Clashes", unclear: "Ask the owner", gap: "Must build" };
export const VERDICT_HELP = {
  reuse: "A system that already runs does this and could be used as it is.",
  adapt: "A system that already runs does something close. It needs changes.",
  conflict: "A system that already runs works against this requirement (for example, after payment instead of before).",
  unclear: "The write-ups don't say enough to tell. Ask the system's owner.",
  gap: "None of the systems checked does this. Plan to build or buy it.",
};
export const VERDICT_ORDER = ["reuse", "adapt", "conflict", "unclear", "gap"];
export const LABEL_TO_VERDICT = { reusable: "reuse", adaptable: "adapt", conflict: "conflict", unknown: "unclear", no_bearing: "gap" };

// "Health-claims fraud leads (\"Company Allegheny Health\")" -> name and company
export function system(title) {
  const m = /^(.*?)\s*\("Company ([^"]*)"\)\s*$/.exec(title || "");
  return m ? { name: m[1], company: m[2] } : { name: title, company: "" };
}

export const maturity = (m) => (m ? m[0].toUpperCase() + m.slice(1) : "Status not stated");

export function when(ts) {
  if (!ts) return "";
  return new Date(ts).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

// A small coloured square with a system's initials, the same colour for the same system everywhere.
const MARKS = ["#c2571a", "#2e8a57", "#7a5cc4", "#b8860b", "#2f6fb5", "#b0446a", "#3d8a8a", "#8a6a3d"];
export function mark(name) {
  const words = (name || "?").replace(/[^A-Za-z0-9 -]/g, "").split(/[\s-]+/).filter(Boolean);
  const initials = ((words[0] || "?")[0] + (words[1] ? words[1][0] : "")).toUpperCase();
  let h = 0;
  for (const ch of name || "") h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return { initials, color: MARKS[h % MARKS.length] };
}
