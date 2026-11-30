export function rupees(paise) {
  if (paise === null || paise === undefined) return "—";
  const value = paise / 100;
  return `₹${value.toLocaleString("en-IN", { minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2 })}`;
}

export function dateTime(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function relative(value) {
  if (!value) return "—";
  const diff = (new Date(value).getTime() - Date.now()) / 60000;
  const abs = Math.abs(diff);
  const fmt = new Intl.RelativeTimeFormat("en-IN", { numeric: "auto" });
  if (abs < 60) return fmt.format(Math.round(diff), "minute");
  if (abs < 60 * 48) return fmt.format(Math.round(diff / 60), "hour");
  return fmt.format(Math.round(diff / 1440), "day");
}

export function label(value) {
  if (!value) return "—";
  return String(value)
    .replace(/_/g, " ")
    .replace(/\b(otp|pdf|pan|ip)\b/gi, (w) => w.toUpperCase())
    .replace(/^\w/, (c) => c.toUpperCase());
}

// Badge colours by meaning, shared by every status field.
const GOOD = [
  "paid",
  "captured",
  "generated",
  "processed",
  "delivered",
  "read",
  "sent",
  "closed_paid",
  "active",
];
const WARN = [
  "pending",
  "awaiting_payment",
  "otp_sent",
  "queued",
  "requested",
  "approved",
  "open",
  "partially_refunded",
  "unpaid",
];
// In-flight or informational: work is moving, nothing is wrong.
const INFO = [
  "fetching",
  "processing",
  "in_progress",
  "scheduled",
  "consented",
  "otp_verified",
  "received",
  "draft",
];
const BAD = [
  "failed",
  "no_hit",
  "rejected",
  "escalated",
  "cancelled",
  "expired",
  "closed_lost",
  "refunded",
  "fail",
];

export function tone(value) {
  if (GOOD.includes(value)) return "green";
  if (BAD.includes(value)) return "red";
  if (WARN.includes(value)) return "amber";
  if (INFO.includes(value)) return "blue";
  return "slate";
}

// Report products offered on WhatsApp (`report_type` on a report request).
export const REPORT_TYPES = {
  cibil: { short: "CIBIL", long: "TransUnion CIBIL" },
  crif: { short: "CRIF", long: "CRIF High Mark" },
};

// Customer's chosen chat language (`language` on a customer).
export const LANGUAGES = {
  en: "English",
  hi: "हिंदी · Hindi",
  pa: "ਪੰਜਾਬੀ · Punjabi",
  te: "తెలుగు · Telugu",
  ta: "தமிழ் · Tamil",
};

export function initials(text) {
  const parts = String(text || "")
    .replace(/@.*/, "")
    .split(/[\s._-]+/)
    .filter(Boolean);
  return ((parts[0]?.[0] || "?") + (parts[1]?.[0] || "")).toUpperCase();
}
