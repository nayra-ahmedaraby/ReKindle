import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CalendarCheck,
  ChevronLeft,
  Lightbulb,
  Moon,
  ScanFace,
  Settings,
  Sun,
  Sunrise,
  Sunset,
  WifiOff,
} from "lucide-react";
import { ApiError, patientApi, rememberApi, remindersApi, scheduleApi } from "../api/client";
import { EventTypeTile } from "../components/EventTypeBadge";
import { FullScreenReminder } from "../components/FullScreenReminder";
import { Flame, Skeleton } from "../components/ui";
import type { ActiveReminderOut, OccurrenceOut, RememberOut } from "../types/api";
import {
  formatCairoClock,
  formatTimeArabic,
  getDayPeriod,
  getEventTypeMeta,
  parseCairoNaiveMs,
  relativeArabic,
  type DayPeriod,
} from "../utils/time";

const POLL_INTERVAL_MS = 30_000;

const SKY: Record<DayPeriod, { cls: string; icon: typeof Sun }> = {
  dawn: { cls: "sky-dawn", icon: Sunrise },
  day: { cls: "sky-day", icon: Sun },
  dusk: { cls: "sky-dusk", icon: Sunset },
  night: { cls: "sky-night", icon: Moon },
};

const REMEMBER_ROTATE_MS = 20_000;

export function PatientViewPage() {
  const [now, setNow] = useState(() => new Date());
  const [patientName, setPatientName] = useState<string | null>(null);
  const [schedule, setSchedule] = useState<OccurrenceOut[]>([]);
  const [activeReminders, setActiveReminders] = useState<ActiveReminderOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [connectionError, setConnectionError] = useState(false);
  const [remember, setRemember] = useState<RememberOut[]>([]);
  const [rememberIndex, setRememberIndex] = useState(0);

  // Live clock every second
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const fetchPatientData = useCallback(async () => {
    try {
      const [todayItems, activeItems] = await Promise.all([
        scheduleApi.today(),
        remindersApi.active(),
      ]);
      setSchedule(todayItems);
      setActiveReminders(activeItems);
      setConnectionError(false);
    } catch {
      setConnectionError(true);
    } finally {
      setLoading(false);
    }

    try {
      setRemember(await rememberApi.list());
    } catch {
      // An older backend has no "remember" card: the screen simply goes without it
    }

    try {
      const profile = await patientApi.get();
      setPatientName(profile.name);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setPatientName(null);
      }
    }
  }, []);

  useEffect(() => {
    void fetchPatientData();
    const id = window.setInterval(() => {
      void fetchPatientData();
    }, POLL_INTERVAL_MS);
    return () => window.clearInterval(id);
  }, [fetchPatientData]);

  // The "remember" card moves to the next fact on its own, slowly enough to read twice
  useEffect(() => {
    if (remember.length < 2) return;
    const id = window.setInterval(() => setRememberIndex((i) => i + 1), REMEMBER_ROTATE_MS);
    return () => window.clearInterval(id);
  }, [remember.length]);
  const rememberNow = remember.length ? remember[rememberIndex % remember.length] : null;

  const handleAcknowledge = useCallback(
    async (reminder: ActiveReminderOut) => {
      await remindersApi.ack({
        event_id: reminder.event_id,
        due_at: reminder.due_at,
      });
      setActiveReminders((prev) =>
        prev.filter(
          (item) =>
            !(item.event_id === reminder.event_id && item.due_at === reminder.due_at)
        )
      );
      void fetchPatientData();
    },
    [fetchPatientData]
  );

  const handleExpired = useCallback(() => {
    void fetchPatientData();
  }, [fetchPatientData]);

  const { timeText, dateText } = formatCairoClock(now);
  const [clockDigits, clockPeriod = ""] = timeText.split(/\s+/);
  const dayPeriod = getDayPeriod(now);
  const sky = SKY[dayPeriod.period];
  const SkyIcon = sky.icon;

  const latestActive =
    activeReminders.length > 0
      ? activeReminders[activeReminders.length - 1]
      : null;

  const nowMs = now.getTime();
  const nextUpcomingIndex = schedule.findIndex(
    (item) => parseCairoNaiveMs(item.due_at) >= nowMs
  );
  const next = nextUpcomingIndex >= 0 ? schedule[nextUpcomingIndex] : null;
  const doneCount = nextUpcomingIndex === -1 ? schedule.length : nextUpcomingIndex;

  return (
    <div className="min-h-dvh flex flex-col bg-app">
      {latestActive && (
        <FullScreenReminder
          reminder={latestActive}
          onAcknowledge={handleAcknowledge}
          onExpired={handleExpired}
        />
      )}

      {/* The sky changes with the time of day: one more cue for "when is it now?" */}
      <header className={`${sky.cls} text-white relative overflow-hidden transition-colors duration-1000`}>
        <div
          aria-hidden
          className="pointer-events-none absolute -top-24 -left-16 w-80 h-80 rounded-full bg-white/10 blur-3xl"
        />
        <div className="relative max-w-3xl mx-auto px-5 sm:px-8 pt-5 pb-24 sm:pb-28">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5 text-white/90">
              <Flame className="w-8 h-8" />
              <span dir="ltr" className="font-display font-bold tracking-tight">
                Rekindle
              </span>
            </div>
            <span className="inline-flex items-center gap-2 rounded-full bg-white/12 ring-1 ring-white/15 px-3.5 py-1.5 text-sm font-medium">
              <SkyIcon className="w-4 h-4 text-ember-300" aria-hidden />
              <span>{dayPeriod.label}</span>
            </span>
          </div>

          <div className="mt-8 sm:mt-10 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-6">
            <div className="space-y-2">
              <p className="text-lg sm:text-xl text-white/80">{dateText}</p>
              <h1 className="text-4xl sm:text-5xl font-bold leading-tight text-balance">
                {dayPeriod.greeting}
                {patientName ? ` يا ${patientName}` : ""}
              </h1>
            </div>

            <div
              className="flex items-baseline gap-2 sm:justify-end"
              aria-label={`الساعة الآن ${timeText}`}
            >
              <span className="font-display text-7xl sm:text-8xl font-bold tabular-nums leading-none tracking-tight">
                {clockDigits}
              </span>
              <span className="font-display text-3xl sm:text-4xl font-semibold text-ember-300">
                {clockPeriod}
              </span>
            </div>
          </div>
        </div>
      </header>

      <main className="flex-1 w-full max-w-3xl mx-auto px-4 sm:px-6 -mt-16 sm:-mt-20 pb-10 space-y-7">
        {connectionError && (
          <div
            role="status"
            className="flex items-center gap-3 rounded-3xl bg-ember-50 border border-ember-100 px-5 py-4 text-ember-700 text-lg shadow-card"
          >
            <WifiOff className="w-6 h-6 shrink-0" aria-hidden />
            <span>الاتصال مقطوع حاليًا. هنحاول تاني لوحدنا.</span>
          </div>
        )}

        {/* What comes next: the answer to the one question this screen exists for */}
        {loading ? (
          <Skeleton className="h-44 !bg-white shadow-card" />
        ) : next ? (
          <section
            aria-label="الموعد القادم"
            className="relative bg-white rounded-[2rem] shadow-lift border border-line p-6 sm:p-8 animate-rise overflow-hidden"
          >
            <span aria-hidden className={`absolute inset-y-0 right-0 w-2 ${getEventTypeMeta(next.type).accentBg}`} />
            <div className="flex items-center gap-2.5 text-ember-600 font-semibold text-lg">
              <span className="relative flex w-3 h-3">
                <span className="absolute inset-0 rounded-full bg-ember-500 animate-ping opacity-60" />
                <span className="relative rounded-full w-3 h-3 bg-ember-500" />
              </span>
              <span>القادم · {relativeArabic(parseCairoNaiveMs(next.due_at), nowMs)}</span>
            </div>
            <div className="mt-4 flex items-start gap-5">
              <EventTypeTile type={next.type} size="lg" />
              <div className="flex-1 min-w-0">
                <h2 className="text-3xl sm:text-4xl font-bold text-ink-900 leading-snug text-balance">
                  {next.title}
                </h2>
                <p className="mt-1.5 text-xl sm:text-2xl text-muted leading-relaxed">{next.message}</p>
              </div>
              <div className="hidden sm:block text-left shrink-0">
                <div className="font-display text-4xl font-bold text-ink-900 tabular-nums">
                  {formatTimeArabic(next.due_at)}
                </div>
              </div>
            </div>
            <div className="sm:hidden mt-4 font-display text-3xl font-bold text-ink-900 tabular-nums">
              {formatTimeArabic(next.due_at)}
            </div>
          </section>
        ) : schedule.length > 0 ? (
          <section className="bg-white rounded-[2rem] shadow-lift border border-line p-7 sm:p-9 flex items-center gap-5 animate-rise">
            <span className="shrink-0 w-16 h-16 rounded-3xl bg-sage-100 text-sage-700 inline-flex items-center justify-center">
              <CalendarCheck className="w-8 h-8" aria-hidden />
            </span>
            <div>
              <h2 className="text-2xl sm:text-3xl font-bold text-ink-900">خلصت مواعيد النهارده</h2>
              <p className="mt-1 text-lg sm:text-xl text-muted">مفيش حاجة تانية مطلوبة منك دلوقتي.</p>
            </div>
          </section>
        ) : (
          <section className="bg-white rounded-[2rem] shadow-lift border border-line p-7 sm:p-9 flex items-center gap-5 animate-rise">
            <span className="shrink-0 w-16 h-16 rounded-3xl bg-ink-50 text-ink-700 inline-flex items-center justify-center">
              <Sun className="w-8 h-8" aria-hidden />
            </span>
            <div>
              <h2 className="text-3xl font-bold text-ink-900">يوم هادي</h2>
              <p className="mt-1 text-lg sm:text-xl text-muted">مفيش مواعيد ولا أدوية متسجّلة النهارده.</p>
            </div>
          </section>
        )}

        {/* The whole day, as a line you can follow */}
        {!loading && schedule.length > 0 && (
          <section aria-labelledby="today-title">
            <div className="flex items-end justify-between gap-3 mb-4 px-1">
              <h2 id="today-title" className="text-2xl sm:text-3xl font-bold text-ink-900">
                يومك النهارده
              </h2>
              <span className="text-base sm:text-lg text-muted tabular-nums">
                مرّ {doneCount} من {schedule.length}
              </span>
            </div>
            <div
              className="h-2 rounded-full bg-paper-2 overflow-hidden mb-6"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={schedule.length}
              aria-valuenow={doneCount}
              aria-label="ما مرّ من مواعيد اليوم"
            >
              <div
                className="h-full rounded-full bg-ink-600 transition-[width] duration-700"
                style={{ width: `${(doneCount / schedule.length) * 100}%` }}
              />
            </div>

            <ol className="relative space-y-3">
              {/* the rail */}
              <span aria-hidden className="absolute top-12 bottom-12 right-[1.3rem] sm:right-[1.55rem] w-0.5 bg-line-2 rounded-full" />
              {schedule.map((item, idx) => {
                const isPast = nextUpcomingIndex === -1 || idx < nextUpcomingIndex;
                const isNext = idx === nextUpcomingIndex;
                const meta = getEventTypeMeta(item.type);
                return (
                  <li
                    key={`${item.event_id}-${item.due_at}`}
                    className="relative flex items-center gap-4 sm:gap-5 animate-rise"
                    style={{ animationDelay: `${Math.min(idx, 8) * 50}ms` }}
                  >
                    <span
                      className={`relative z-10 shrink-0 w-11 h-11 sm:w-13 sm:h-13 rounded-full inline-flex items-center justify-center ring-4 ring-paper ${
                        isPast
                          ? "bg-paper-2"
                          : isNext
                            ? "bg-ember-500 text-ink-950"
                            : "bg-white text-ink-700 border-2 border-line-2"
                      }`}
                    >
                      <span
                        className={`w-2.5 h-2.5 rounded-full ${
                          isPast ? "bg-line-2" : isNext ? "bg-ink-950" : meta.accentBg
                        }`}
                      />
                    </span>

                    <div
                      className={`flex-1 min-w-0 rounded-3xl border px-5 py-4 sm:px-6 sm:py-5 flex items-center justify-between gap-4 transition ${
                        isNext
                          ? "bg-white border-ember-300 shadow-card"
                          : isPast
                            ? "bg-white/50 border-line"
                            : "bg-white border-line shadow-card"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className={`text-sm font-semibold mb-0.5 ${isPast ? "text-muted" : "text-ink-700"}`}>
                          {meta.label}
                        </div>
                        <h3
                          className={`text-xl sm:text-2xl font-bold leading-snug ${
                            isPast ? "text-muted" : "text-ink-900"
                          }`}
                        >
                          {item.title}
                        </h3>
                        <p className={`text-base sm:text-lg leading-relaxed ${isPast ? "text-muted/80" : "text-muted"}`}>
                          {item.message}
                        </p>
                      </div>
                      <div
                        className={`shrink-0 font-display text-2xl sm:text-3xl font-bold tabular-nums ${
                          isPast ? "text-muted" : "text-ink-900"
                        }`}
                      >
                        {formatTimeArabic(item.due_at)}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>
          </section>
        )}

        {/* Remember: one fact at a time, from the ones the caregiver chose for the patient */}
        {rememberNow && (
          <section
            aria-label="افتكر"
            className="relative overflow-hidden rounded-[2rem] bg-ember-50 border border-ember-100 p-6 sm:p-7 shadow-card"
          >
            <div className="flex items-center gap-3">
              <span className="shrink-0 w-12 h-12 rounded-2xl bg-ember-500 text-white inline-flex items-center justify-center">
                <Lightbulb className="w-6 h-6" aria-hidden />
              </span>
              <h2 className="font-display text-2xl sm:text-3xl font-bold text-ink-900">افتكر</h2>
              {remember.length > 1 && (
                <span className="mr-auto flex items-center gap-1.5" aria-hidden>
                  {remember.map((f, i) => (
                    <span
                      key={f.id}
                      className={`h-2 rounded-full transition-all duration-500 ${
                        i === rememberIndex % remember.length ? "w-6 bg-ember-500" : "w-2 bg-ember-300"
                      }`}
                    />
                  ))}
                </span>
              )}
            </div>
            <p
              key={rememberNow.id}
              aria-live="polite"
              className="animate-fade mt-4 text-2xl sm:text-3xl font-semibold leading-relaxed text-ink-900 text-balance"
            >
              {rememberNow.text}
            </p>
          </section>
        )}

        {/* Who is this? One big door to the face recognition view */}
        <a
          href="/face/"
          className="group flex items-center gap-5 rounded-[2rem] bg-ink-900 hover:bg-ink-800 text-white p-6 sm:p-7 shadow-lift transition"
        >
          <span className="shrink-0 w-16 h-16 rounded-3xl bg-white/10 ring-1 ring-white/15 text-ember-300 inline-flex items-center justify-center">
            <ScanFace className="w-9 h-9" aria-hidden />
          </span>
          <span className="flex-1 min-w-0">
            <span className="block font-display text-xl sm:text-3xl font-bold">مين اللي قدامي؟</span>
            <span className="block text-base sm:text-lg text-ink-100/85 mt-0.5">
              افتح الكاميرا وهقولك اسمه وقرابته.
            </span>
          </span>
          <ChevronLeft className="w-8 h-8 text-ember-300 transition group-hover:-translate-x-1" aria-hidden />
        </a>
      </main>

      <footer className="px-5 py-5">
        <div className="max-w-3xl mx-auto flex items-center justify-between text-sm text-muted">
          <span>بيتحدّث لوحده كل 30 ثانية</span>
          <Link
            to="/caregiver"
            className="inline-flex items-center gap-1.5 font-semibold text-ink-800 hover:bg-ink-50 px-3 py-2 rounded-xl transition"
          >
            <Settings className="w-4 h-4" aria-hidden />
            <span>لوحة مقدم الرعاية</span>
          </Link>
        </div>
      </footer>
    </div>
  );
}
