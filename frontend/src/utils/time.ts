import type { EventType, Recurrence } from "../types/api";

export const CAIRO_TIMEZONE = "Africa/Cairo";

/**
 * Python `date.weekday()` uses Monday=0 ... Sunday=6.
 * Displayed in Arabic week order (Saturday first).
 */
export const WEEKDAYS_AR: Array<{ value: number; label: string; short: string }> = [
  { value: 5, label: "السبت", short: "سبت" },
  { value: 6, label: "الأحد", short: "أحد" },
  { value: 0, label: "الإثنين", short: "إثنين" },
  { value: 1, label: "الثلاثاء", short: "ثلاثاء" },
  { value: 2, label: "الأربعاء", short: "أربعاء" },
  { value: 3, label: "الخميس", short: "خميس" },
  { value: 4, label: "الجمعة", short: "جمعة" },
];

export const EVENT_TYPE_META: Record<
  EventType,
  { label: string; badgeClass: string; cardBorder: string; accentBg: string }
> = {
  medication: {
    label: "دواء",
    badgeClass: "bg-emerald-100 text-emerald-900 border-emerald-200",
    cardBorder: "border-emerald-200",
    accentBg: "bg-emerald-600",
  },
  appointment: {
    label: "موعد طبي",
    badgeClass: "bg-sky-100 text-sky-900 border-sky-200",
    cardBorder: "border-sky-200",
    accentBg: "bg-sky-600",
  },
  activity: {
    label: "نشاط",
    badgeClass: "bg-amber-100 text-amber-900 border-amber-200",
    cardBorder: "border-amber-200",
    accentBg: "bg-amber-600",
  },
};

export const RECURRENCE_LABELS: Record<Recurrence, string> = {
  none: "مرة واحدة",
  daily: "يوميًا",
  weekly: "أسبوعيًا",
};

export function getEventTypeMeta(type: string) {
  if (type === "medication" || type === "appointment" || type === "activity") {
    return EVENT_TYPE_META[type];
  }
  return {
    label: type,
    badgeClass: "bg-slate-100 text-slate-800 border-slate-200",
    cardBorder: "border-slate-200",
    accentBg: "bg-slate-600",
  };
}

/**
 * Returns YYYY-MM-DD in Cairo time regardless of the browser's local timezone.
 */
export function getCairoTodayIso(date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: CAIRO_TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const year = parts.find((p) => p.type === "year")?.value ?? "2026";
  const month = parts.find((p) => p.type === "month")?.value ?? "01";
  const day = parts.find((p) => p.type === "day")?.value ?? "01";
  return `${year}-${month}-${day}`;
}

export function formatCairoClock(date = new Date()): {
  timeText: string;
  dateText: string;
} {
  const timeText = new Intl.DateTimeFormat("ar-EG", {
    timeZone: CAIRO_TIMEZONE,
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(date);

  const dateText = new Intl.DateTimeFormat("ar-EG", {
    timeZone: CAIRO_TIMEZONE,
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
  }).format(date);

  return { timeText, dateText };
}

/**
 * Formats a naive Cairo ISO string like "2026-12-08T20:00:00" or "20:00:00" into "8:00 م".
 */
export function formatTimeArabic(isoOrTime: string): string {
  const match = isoOrTime.match(/(\d{2}):(\d{2})/);
  if (!match) return isoOrTime;
  const hour24 = Number(match[1]);
  const minute = match[2];
  const period = hour24 >= 12 ? "م" : "ص";
  const hour12 = hour24 % 12 === 0 ? 12 : hour24 % 12;
  return `${hour12}:${minute} ${period}`;
}

export function formatDateArabic(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  if (!y || !m || !d) return isoDate;
  const utc = new Date(Date.UTC(y, m - 1, d, 12, 0, 0));
  return new Intl.DateTimeFormat("ar-EG", {
    timeZone: CAIRO_TIMEZONE,
    weekday: "short",
    year: "numeric",
    month: "short",
    day: "numeric",
  }).format(utc);
}

/**
 * Converts a naive Cairo ISO datetime "YYYY-MM-DDTHH:MM:SS" to UTC epoch ms
 * using the current Cairo offset, for comparing against Date.now().
 */
export function parseCairoNaiveMs(naiveIso: string): number {
  const match = naiveIso.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?/);
  if (!match) return Date.parse(naiveIso);
  const [, y, mo, d, h, mi, s = "0"] = match;
  // Determine Cairo offset at roughly that date
  const probe = new Date(Date.UTC(Number(y), Number(mo) - 1, Number(d), Number(h), Number(mi), Number(s)));
  const cairoParts = new Intl.DateTimeFormat("en-US", {
    timeZone: CAIRO_TIMEZONE,
    timeZoneName: "shortOffset",
  }).formatToParts(probe);
  const offsetStr = cairoParts.find((p) => p.type === "timeZoneName")?.value ?? "GMT+2";
  const offsetMatch = offsetStr.match(/GMT([+-]\d+)(?::(\d+))?/);
  const offsetHours = offsetMatch ? Number(offsetMatch[1]) : 2;
  const offsetMins = offsetMatch && offsetMatch[2] ? Number(offsetMatch[2]) : 0;
  const totalOffsetMs = (offsetHours * 60 + (offsetHours >= 0 ? offsetMins : -offsetMins)) * 60_000;
  return probe.getTime() - totalOffsetMs;
}

export function formatDaysOfWeek(daysCsv: string | null): string {
  if (!daysCsv) return "";
  const set = new Set(daysCsv.split(",").map((s) => Number(s.trim())));
  return WEEKDAYS_AR.filter((d) => set.has(d.value))
    .map((d) => d.label)
    .join("، ");
}
