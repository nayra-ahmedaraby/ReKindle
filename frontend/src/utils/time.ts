import type { EventType, Recurrence } from "../types/api";

export const CAIRO_TIMEZONE = "Africa/Cairo";
/** Arabic words, Latin digits: the clock, the dates and the times all read the same way. */
export const AR_LOCALE = "ar-EG-u-nu-latn";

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

export interface EventTypeMeta {
  label: string;
  /** Small pill: tinted background + dark text */
  badgeClass: string;
  /** Icon tile: tinted background + coloured icon */
  tileClass: string;
  /** Solid dot / rail colour */
  accentBg: string;
  cardBorder: string;
}

export const EVENT_TYPE_META: Record<EventType, EventTypeMeta> = {
  medication: {
    label: "دواء",
    badgeClass: "bg-sage-100 text-sage-800",
    tileClass: "bg-sage-100 text-sage-700",
    accentBg: "bg-sage-600",
    cardBorder: "border-sage-100",
  },
  appointment: {
    label: "موعد طبي",
    badgeClass: "bg-sky-100 text-sky-800",
    tileClass: "bg-sky-100 text-sky-700",
    accentBg: "bg-sky-700",
    cardBorder: "border-sky-100",
  },
  activity: {
    label: "نشاط",
    badgeClass: "bg-ember-100 text-ember-700",
    tileClass: "bg-ember-100 text-ember-600",
    accentBg: "bg-ember-500",
    cardBorder: "border-ember-100",
  },
};

export const RECURRENCE_LABELS: Record<Recurrence, string> = {
  none: "مرة واحدة",
  daily: "يوميًا",
  weekly: "أسبوعيًا",
};

export function getEventTypeMeta(type: string): EventTypeMeta {
  if (type === "medication" || type === "appointment" || type === "activity") {
    return EVENT_TYPE_META[type];
  }
  return {
    label: type,
    badgeClass: "bg-paper-2 text-text",
    tileClass: "bg-paper-2 text-muted",
    accentBg: "bg-muted",
    cardBorder: "border-line",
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
  const timeText = new Intl.DateTimeFormat(AR_LOCALE, {
    timeZone: CAIRO_TIMEZONE,
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(date);

  const dateText = new Intl.DateTimeFormat(AR_LOCALE, {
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
  return new Intl.DateTimeFormat(AR_LOCALE, {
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

/** Shifts a YYYY-MM-DD date by whole days. */
export function addDaysIso(isoDate: string, days: number): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days, 12));
  return dt.toISOString().slice(0, 10);
}

/** "الإثنين" + "8" for a day chip. */
export function dayChipParts(isoDate: string): { weekday: string; day: string } {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d, 12));
  return {
    weekday: new Intl.DateTimeFormat(AR_LOCALE, { timeZone: "UTC", weekday: "short" }).format(dt),
    day: String(d),
  };
}

export type DayPeriod = "dawn" | "day" | "dusk" | "night";

/** The part of the day in Cairo: drives the greeting and the sky behind the patient's clock. */
export function getDayPeriod(date = new Date()): {
  period: DayPeriod;
  greeting: string;
  label: string;
} {
  const hour = Number(
    new Intl.DateTimeFormat("en-GB", { timeZone: CAIRO_TIMEZONE, hour: "2-digit", hour12: false }).format(date)
  ) % 24;
  if (hour >= 5 && hour < 11) return { period: "dawn", greeting: "صباح الخير", label: "الصبح" };
  if (hour >= 11 && hour < 16) return { period: "day", greeting: "نهارك سعيد", label: "الظهر" };
  if (hour >= 16 && hour < 19) return { period: "dusk", greeting: "مساء الخير", label: "العصر" };
  return { period: "night", greeting: "مساء الخير", label: "بالليل" };
}

function plural(n: number, one: string, two: string, few: string, many: string): string {
  if (n === 1) return one;
  if (n === 2) return two;
  if (n >= 3 && n <= 10) return `${n} ${few}`;
  return `${n} ${many}`;
}

/** "بعد 20 دقيقة", "بعد ساعتين", "الآن", "من 5 دقائق". */
export function relativeArabic(targetMs: number, nowMs = Date.now()): string {
  const diffMin = Math.round((targetMs - nowMs) / 60_000);
  const abs = Math.abs(diffMin);
  if (abs < 1) return "الآن";
  let amount: string;
  if (abs < 60) {
    amount = plural(abs, "دقيقة", "دقيقتين", "دقائق", "دقيقة");
  } else {
    const hours = Math.floor(abs / 60);
    const mins = abs % 60;
    amount = plural(hours, "ساعة", "ساعتين", "ساعات", "ساعة");
    if (mins >= 10 && hours < 6) amount += ` و${mins} دقيقة`;
  }
  return diffMin > 0 ? `بعد ${amount}` : `من ${amount}`;
}

/** The current hour and minute in Cairo, as minutes since midnight. */
export function cairoMinutesNow(date = new Date()): number {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: CAIRO_TIMEZONE, hour: "2-digit", minute: "2-digit", hour12: false,
  }).formatToParts(date);
  const h = Number(parts.find((p) => p.type === "hour")?.value ?? 0) % 24;
  const m = Number(parts.find((p) => p.type === "minute")?.value ?? 0);
  return h * 60 + m;
}
