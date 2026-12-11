import { useCallback, useEffect, useState } from "react";
import {
  CalendarOff,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Hourglass,
  RefreshCw,
} from "lucide-react";
import { ApiError, remindersApi, scheduleApi } from "../../api/client";
import type { ConfirmationOut, OccurrenceOut } from "../../types/api";
import {
  addDaysIso,
  dayChipParts,
  formatDateArabic,
  formatTimeArabic,
  getCairoTodayIso,
  getEventTypeMeta,
} from "../../utils/time";
import { EventTypeTile } from "../EventTypeBadge";
import { Alert, Badge, Button, Card, EmptyState, IconButton, SkeletonList } from "../ui";

export function ScheduleTab() {
  const today = getCairoTodayIso();
  const [selectedDay, setSelectedDay] = useState<string>(today);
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
  const doneCount = confirmations.filter((c) => c.done_at).length;
  const waitingCount = confirmations.length - doneCount;
  const week = Array.from({ length: 7 }, (_, i) => addDaysIso(selectedDay, i - 3));

  return (
    <div className="space-y-5">
      {/* Day picker: a week you can step through, plus a calendar for far dates */}
      <Card className="p-4 sm:p-5">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div>
            <h2 className="text-xl font-bold text-ink-900">{formatDateArabic(selectedDay)}</h2>
            <p className="text-sm text-muted mt-0.5">
              {selectedDay === today ? "اليوم" : selectedDay < today ? "يوم سابق" : "يوم قادم"}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {selectedDay !== today && (
              <Button variant="soft" size="sm" onClick={() => setSelectedDay(today)}>
                رجوع لليوم
              </Button>
            )}
            <input
              type="date"
              aria-label="اختيار تاريخ"
              value={selectedDay}
              onChange={(e) => setSelectedDay(e.target.value || today)}
              className="field !w-auto !py-2 !text-sm"
            />
            <IconButton
              icon={RefreshCw}
              label="تحديث"
              spin={loading}
              onClick={() => void loadDay(selectedDay)}
            />
          </div>
        </div>

        <div className="mt-4 flex items-center gap-1.5">
          <IconButton
            icon={ChevronRight}
            label="اليوم السابق"
            onClick={() => setSelectedDay(addDaysIso(selectedDay, -1))}
          />
          <div className="flex-1 min-w-0 grid grid-cols-7 gap-0.5 sm:gap-1.5">
            {week.map((iso) => {
              const { weekday, day } = dayChipParts(iso);
              const active = iso === selectedDay;
              const isToday = iso === today;
              return (
                <button
                  key={iso}
                  type="button"
                  onClick={() => setSelectedDay(iso)}
                  aria-pressed={active}
                  aria-label={formatDateArabic(iso)}
                  className={`relative min-w-0 flex flex-col items-center gap-0.5 rounded-2xl py-2 transition ${
                    active
                      ? "bg-ink-900 text-white shadow-card"
                      : "text-ink-900 hover:bg-ink-50"
                  }`}
                >
                  <span className={`text-[10px] sm:text-xs truncate max-w-full ${active ? "text-ink-100" : "text-muted"}`}>
                    {weekday}
                  </span>
                  <span className="font-display text-lg sm:text-xl font-bold tabular-nums">{day}</span>
                  {isToday && (
                    <span
                      className={`absolute bottom-1 w-1.5 h-1.5 rounded-full ${active ? "bg-ember-400" : "bg-ember-500"}`}
                      aria-hidden
                    />
                  )}
                </button>
              );
            })}
          </div>
          <IconButton
            icon={ChevronLeft}
            label="اليوم التالي"
            onClick={() => setSelectedDay(addDaysIso(selectedDay, 1))}
          />
        </div>
      </Card>

      {error && <Alert tone="error">{error}</Alert>}

      {/* Summary */}
      {!loading && schedule.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="ink" className="!text-sm !px-3.5 !py-1.5">
            {schedule.length} في الجدول
          </Badge>
          <Badge tone="sage" icon={CheckCircle2} className="!text-sm !px-3.5 !py-1.5">
            {doneCount} ضغط «تم»
          </Badge>
          {waitingCount > 0 && (
            <Badge tone="ember" icon={Hourglass} className="!text-sm !px-3.5 !py-1.5">
              {waitingCount} بانتظار «تم»
            </Badge>
          )}
        </div>
      )}

      {/* One timeline: every occurrence with what happened to it */}
      {loading ? (
        <SkeletonList count={4} className="h-20" />
      ) : schedule.length === 0 ? (
        <EmptyState
          icon={CalendarOff}
          title="لا توجد أحداث في هذا اليوم"
          text="أضف دواء أو موعدًا من قسم «الأدوية والمواعيد» وسيظهر هنا في يومه."
        />
      ) : (
        <ol className="relative space-y-2.5">
          <span aria-hidden className="absolute top-4 bottom-4 right-[4.95rem] sm:right-[5.95rem] w-0.5 bg-line-2 rounded-full" />
          {schedule.map((item) => {
            const conf = confirmationByKey.get(`${item.event_id}::${item.due_at}`);
            const state = conf ? (conf.done_at ? "done" : "waiting") : "upcoming";
            return (
              <li key={`${item.event_id}-${item.due_at}`} className="relative flex items-center gap-3 sm:gap-4">
                <span className="w-16 sm:w-20 shrink-0 text-left whitespace-nowrap font-display font-bold text-ink-900 tabular-nums text-sm sm:text-base">
                  {formatTimeArabic(item.due_at)}
                </span>
                <span
                  aria-hidden
                  className={`relative z-10 shrink-0 w-4 h-4 rounded-full ring-4 ring-paper ${
                    state === "done"
                      ? "bg-sage-500"
                      : state === "waiting"
                        ? "bg-ember-500"
                        : "bg-white border-2 border-line-2"
                  }`}
                />
                <Card as="div" className="flex-1 min-w-0 !rounded-2xl px-4 py-3 flex flex-wrap items-center gap-x-3.5 gap-y-2">
                  <EventTypeTile type={item.type} size="sm" />
                  <div className="flex-1 min-w-[9rem]">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold text-ink-900">{item.title}</span>
                      <span className="text-xs text-muted">{getEventTypeMeta(item.type).label}</span>
                    </div>
                    <p className="text-sm text-muted truncate">{item.message}</p>
                  </div>
                  {state === "done" && (
                    <Badge tone="sage" icon={CheckCircle2}>
                      ضغط «تم» {formatTimeArabic(conf!.done_at!)}
                    </Badge>
                  )}
                  {state === "waiting" && (
                    <Badge tone="ember" icon={Hourglass}>
                      لم يضغط «تم»
                    </Badge>
                  )}
                  {state === "upcoming" && (
                    <Badge icon={Clock} className="hidden sm:inline-flex">
                      لم يحن وقته
                    </Badge>
                  )}
                </Card>
              </li>
            );
          })}
        </ol>
      )}

      {/* Important disclaimer per backend rules */}
      <Alert tone="info">
        «تم» تعني أن المريض ضغط زر التأكيد على الشاشة في هذا الوقت فقط، ولا تُثبت تناول
        الدواء فعليًا.
      </Alert>
    </div>
  );
}
