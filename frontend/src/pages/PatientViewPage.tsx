import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bell, Camera, Clock, Settings, Sun, WifiOff } from "lucide-react";
import { ApiError, patientApi, remindersApi, scheduleApi } from "../api/client";
import { EventTypeBadge } from "../components/EventTypeBadge";
import { FullScreenReminder } from "../components/FullScreenReminder";
import type { ActiveReminderOut, OccurrenceOut } from "../types/api";
import {
  formatCairoClock,
  formatTimeArabic,
  getEventTypeMeta,
  parseCairoNaiveMs,
} from "../utils/time";

const POLL_INTERVAL_MS = 30_000;

export function PatientViewPage() {
  const [now, setNow] = useState(() => new Date());
  const [patientName, setPatientName] = useState<string | null>(null);
  const [schedule, setSchedule] = useState<OccurrenceOut[]>([]);
  const [activeReminders, setActiveReminders] = useState<ActiveReminderOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [connectionError, setConnectionError] = useState(false);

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
  const latestActive =
    activeReminders.length > 0
      ? activeReminders[activeReminders.length - 1]
      : null;

  const nowMs = now.getTime();
  const nextUpcomingIndex = schedule.findIndex(
    (item) => parseCairoNaiveMs(item.due_at) >= nowMs
  );

  return (
    <div className="min-h-screen flex flex-col bg-[#faf8f5] text-[#172530]">
      {latestActive && (
        <FullScreenReminder
          reminder={latestActive}
          onAcknowledge={handleAcknowledge}
          onExpired={handleExpired}
        />
      )}

      {/* Calm, high-contrast header with Cairo clock */}
      <header className="bg-[#0f3d4c] text-white px-5 py-7 sm:px-8 sm:py-9 shadow-md">
        <div className="max-w-3xl mx-auto flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div className="space-y-1.5">
            <div className="inline-flex items-center gap-2 text-amber-200 text-base sm:text-lg font-semibold">
              <Sun className="w-5 h-5" />
              <span>{dateText}</span>
            </div>
            <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
              {patientName ? `أهلاً بك يا ${patientName}` : "جدول اليوم"}
            </h1>
          </div>

          <div className="bg-white/10 border border-white/15 rounded-3xl px-6 py-3.5 text-center sm:text-left">
            <div className="text-3xl sm:text-4xl font-extrabold tabular-nums">
              {timeText}
            </div>
            <div className="text-xs sm:text-sm text-teal-100/80 mt-0.5">
              توقيت القاهرة
            </div>
          </div>
        </div>
      </header>

      {/* Main display-only daily schedule */}
      <main className="flex-1 w-full max-w-3xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
        {connectionError && (
          <div className="mb-6 flex items-center gap-3 rounded-2xl border border-amber-300 bg-amber-50 px-5 py-4 text-amber-950 text-lg">
            <WifiOff className="w-6 h-6 shrink-0 text-amber-700" />
            <span>لا يمكن الاتصال بالخادم حاليًا. ستتم إعادة المحاولة تلقائيًا.</span>
          </div>
        )}

        <div className="flex items-center justify-between flex-wrap gap-3 mb-5">
          <h2 className="text-2xl sm:text-3xl font-bold text-[#0f3d4c]">
            مواعيد وأدوية اليوم
          </h2>
          <div className="flex items-center gap-2.5 flex-wrap">
            <a
              href="/face/"
              className="inline-flex items-center gap-2 rounded-2xl bg-[#0f3d4c] hover:bg-[#145063] text-white font-bold px-4 py-2 text-sm sm:text-base shadow-sm transition"
            >
              <Camera className="w-5 h-5" />
              <span>التعرّف على الأشخاص</span>
            </a>
            <span className="inline-flex items-center gap-1.5 text-sm text-slate-600 bg-white border border-slate-200 rounded-full px-3.5 py-1.5">
              <Bell className="w-4 h-4 text-teal-700" />
              <span>التحديث تلقائي</span>
            </span>
          </div>
        </div>

        {loading ? (
          <div className="space-y-4">
            {[1, 2, 3].map((n) => (
              <div
                key={n}
                className="h-28 rounded-3xl bg-white border border-slate-200 animate-pulse"
              />
            ))}
          </div>
        ) : schedule.length === 0 ? (
          <div className="rounded-3xl bg-white border border-slate-200 p-10 text-center shadow-sm">
            <p className="text-2xl font-bold text-slate-700">
              لا توجد مواعيد أو أدوية مسجّلة لليوم
            </p>
            <p className="mt-2 text-lg text-slate-500">
              ستظهر هنا المواعيد والأدوية بمجرد إضافتها من لوحة مقدم الرعاية.
            </p>
          </div>
        ) : (
          <ul className="space-y-4">
            {schedule.map((item, idx) => {
              const dueMs = parseCairoNaiveMs(item.due_at);
              const isPast = dueMs < nowMs;
              const isNext = idx === nextUpcomingIndex;
              const meta = getEventTypeMeta(item.type);

              return (
                <li
                  key={`${item.event_id}-${item.due_at}`}
                  className={`rounded-3xl border-2 p-5 sm:p-6 transition shadow-sm ${
                    isNext
                      ? "bg-white border-[#0f3d4c] ring-4 ring-teal-900/10"
                      : isPast
                        ? "bg-white/70 border-slate-200 opacity-75"
                        : `bg-white ${meta.cardBorder}`
                  }`}
                >
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <EventTypeBadge type={item.type} />
                        {isNext && (
                          <span className="px-3 py-1 rounded-full text-xs font-bold bg-[#0f3d4c] text-white">
                            القادم
                          </span>
                        )}
                      </div>
                      <h3 className="text-2xl sm:text-3xl font-extrabold text-slate-900">
                        {item.title}
                      </h3>
                      <p className="text-lg sm:text-xl text-slate-600">
                        {item.message}
                      </p>
                    </div>

                    <div className="shrink-0 flex items-center gap-2 self-start sm:self-center bg-[#f3f6f8] border border-slate-200 rounded-2xl px-4 py-3 text-[#0f3d4c]">
                      <Clock className="w-6 h-6" />
                      <span className="text-2xl sm:text-3xl font-extrabold tabular-nums">
                        {formatTimeArabic(item.due_at)}
                      </span>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </main>

      {/* Subtle footer for caregiver navigation */}
      <footer className="border-t border-slate-200/80 bg-white/70 px-5 py-4">
        <div className="max-w-3xl mx-auto flex items-center justify-between text-sm text-slate-500">
          <span>Rekindle — شاشة المريض</span>
          <Link
            to="/caregiver"
            className="inline-flex items-center gap-1.5 text-slate-600 hover:text-[#0f3d4c] font-semibold px-3 py-1.5 rounded-xl hover:bg-slate-100 transition"
          >
            <Settings className="w-4 h-4" />
            <span>لوحة مقدم الرعاية</span>
          </Link>
        </div>
      </footer>
    </div>
  );
}
