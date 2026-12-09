import { useCallback, useEffect, useState } from "react";
import { CalendarDays, CheckCircle2, Clock, Info, RefreshCw } from "lucide-react";
import { ApiError, remindersApi, scheduleApi } from "../../api/client";
import type { ConfirmationOut, OccurrenceOut } from "../../types/api";
import {
  formatDateArabic,
  formatTimeArabic,
  getCairoTodayIso,
} from "../../utils/time";
import { EventTypeBadge } from "../EventTypeBadge";

export function ScheduleTab() {
  const [selectedDay, setSelectedDay] = useState<string>(() => getCairoTodayIso());
  const [schedule, setSchedule] = useState<OccurrenceOut[]>([]);
  const [confirmations, setConfirmations] = useState<ConfirmationOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDay = useCallback(async (dayIso: string) => {
    setLoading(true);
    setError(null);
    try {
      const [sched, confs] = await Promise.all([
        scheduleApi.forDay(dayIso),
        remindersApi.confirmations(dayIso),
      ]);
      setSchedule(sched);
      setConfirmations(confs);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر تحميل جدول اليوم.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDay(selectedDay);
  }, [selectedDay, loadDay]);

  const confirmationByKey = new Map(
    confirmations.map((c) => [`${c.event_id}::${c.due_at}`, c])
  );

  return (
    <div className="space-y-6">
      {/* Header & Date Picker */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-extrabold text-[#0f3d4c] flex items-center gap-2">
            <CalendarDays className="w-5 h-5" />
            <span>جدول اليوم وتأكيدات «تم»</span>
          </h2>
          <p className="text-sm text-slate-500 mt-0.5">
            {formatDateArabic(selectedDay)}
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <input
            type="date"
            value={selectedDay}
            onChange={(e) => setSelectedDay(e.target.value || getCairoTodayIso())}
            className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium focus:outline-none focus:ring-2 focus:ring-[#0f3d4c]"
          />
          <button
            type="button"
            onClick={() => setSelectedDay(getCairoTodayIso())}
            className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            اليوم
          </button>
          <button
            type="button"
            onClick={() => void loadDay(selectedDay)}
            title="تحديث"
            className="rounded-xl bg-slate-100 hover:bg-slate-200 p-2 text-slate-700"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Important disclaimer per backend rules */}
      <div className="flex items-start gap-2.5 rounded-2xl bg-sky-50 border border-sky-200 px-4 py-3 text-sm text-sky-900">
        <Info className="w-5 h-5 shrink-0 text-sky-700 mt-0.5" />
        <span>
          ملاحظة: حالة «تم» تعني أن المريض ضغط زر التأكيد على الشاشة في هذا الوقت فقط، ولا
          تُثبت تناول الدواء فعليًا.
        </span>
      </div>

      {error && (
        <div className="rounded-2xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Due confirmations summary */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
        <h3 className="font-bold text-slate-800 flex items-center gap-2">
          <CheckCircle2 className="w-5 h-5 text-emerald-700" />
          <span>سجل التأكيدات للمواعيد المستحقة ({confirmations.length})</span>
        </h3>

        {loading ? (
          <div className="h-20 rounded-xl bg-slate-100 animate-pulse" />
        ) : confirmations.length === 0 ? (
          <p className="text-sm text-slate-500 py-2">
            لا توجد تذكيرات مستحقة حتى الآن في هذا اليوم.
          </p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {confirmations.map((c) => (
              <li
                key={`${c.event_id}-${c.due_at}`}
                className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
              >
                <div className="flex items-center gap-2.5 flex-wrap">
                  <EventTypeBadge type={c.type} />
                  <span className="font-bold text-slate-900">{c.title}</span>
                  <span className="text-xs text-slate-500">
                    ({formatTimeArabic(c.due_at)})
                  </span>
                </div>

                {c.done_at ? (
                  <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-full px-3 py-1 self-start sm:self-center">
                    <CheckCircle2 className="w-4 h-4" />
                    <span>ضغط «تم» الساعة {formatTimeArabic(c.done_at)}</span>
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 text-sm font-medium text-amber-800 bg-amber-50 border border-amber-200 rounded-full px-3 py-1 self-start sm:self-center">
                    <Clock className="w-4 h-4" />
                    <span>لم يضغط «تم» حتى الآن</span>
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Full Day Schedule */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
        <h3 className="font-bold text-slate-800">
          كامل جدول اليوم ({schedule.length})
        </h3>

        {loading ? (
          <div className="h-24 rounded-xl bg-slate-100 animate-pulse" />
        ) : schedule.length === 0 ? (
          <p className="text-sm text-slate-500 py-2">
            لا توجد أحداث مجدولة في هذا اليوم.
          </p>
        ) : (
          <div className="grid gap-3">
            {schedule.map((item) => {
              const conf = confirmationByKey.get(`${item.event_id}::${item.due_at}`);
              return (
                <div
                  key={`${item.event_id}-${item.due_at}`}
                  className="rounded-xl border border-slate-200 p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <EventTypeBadge type={item.type} />
                      <span className="font-bold text-slate-900">{item.title}</span>
                    </div>
                    <p className="text-sm text-slate-600">{item.message}</p>
                  </div>

                  <div className="flex items-center gap-3 self-start sm:self-center">
                    {conf?.done_at && (
                      <span className="text-xs font-semibold text-emerald-700 bg-emerald-50 px-2.5 py-1 rounded-full">
                        تم ✓
                      </span>
                    )}
                    <span className="text-sm font-bold text-[#0f3d4c] bg-slate-100 rounded-xl px-3 py-1.5 tabular-nums">
                      {formatTimeArabic(item.due_at)}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
