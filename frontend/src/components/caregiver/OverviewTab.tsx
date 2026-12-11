import { useCallback, useEffect, useState } from "react";
import {
  AlarmClockCheck,
  ArrowLeft,
  BellRing,
  CalendarDays,
  CheckCircle2,
  Hourglass,
  MessagesSquare,
  Plus,
  ScanFace,
  Sparkles,
  UserPlus,
} from "lucide-react";
import { factsApi, peopleApi, remindersApi, scheduleApi } from "../../api/client";
import type { TabKey } from "../../pages/CaregiverDashboardPage";
import type { ConfirmationOut, OccurrenceOut, PersonOut } from "../../types/api";
import {
  formatDateArabic,
  formatTimeArabic,
  getCairoTodayIso,
  getDayPeriod,
  getEventTypeMeta,
  parseCairoNaiveMs,
  relativeArabic,
} from "../../utils/time";
import { EventTypeTile } from "../EventTypeBadge";
import { Badge, Button, Card, Skeleton } from "../ui";

const REFRESH_MS = 30_000;

function Stat({
  icon: Icon,
  value,
  label,
  tone,
  onClick,
}: {
  icon: typeof BellRing;
  value: string;
  label: string;
  tone: "ink" | "sage" | "ember" | "sky";
  onClick: () => void;
}) {
  const tile = {
    ink: "bg-ink-50 text-ink-800",
    sage: "bg-sage-100 text-sage-700",
    ember: "bg-ember-100 text-ember-600",
    sky: "bg-sky-100 text-sky-700",
  }[tone];
  return (
    <button
      type="button"
      onClick={onClick}
      className="group text-right bg-white rounded-3xl border border-line shadow-card p-5 hover:shadow-lift hover:-translate-y-0.5 transition"
    >
      <span className={`w-11 h-11 rounded-2xl inline-flex items-center justify-center ${tile}`}>
        <Icon className="w-5 h-5" aria-hidden />
      </span>
      <div className="mt-4 font-display text-4xl font-bold text-ink-900 tabular-nums leading-none">
        {value}
      </div>
      <div className="mt-2 text-sm text-muted">{label}</div>
    </button>
  );
}

export function OverviewTab({
  patientName,
  caregiverName,
  onNavigate,
}: {
  patientName: string | null;
  caregiverName?: string | null;
  onNavigate: (tab: TabKey) => void;
}) {
  const [schedule, setSchedule] = useState<OccurrenceOut[]>([]);
  const [confirmations, setConfirmations] = useState<ConfirmationOut[]>([]);
  const [people, setPeople] = useState<PersonOut[] | null>(null);
  const [factCount, setFactCount] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [now, setNow] = useState(() => Date.now());

  const load = useCallback(async () => {
    const today = getCairoTodayIso();
    // Each part is independent: one failing endpoint must not blank the page
    const [sched, confs, ppl, facts] = await Promise.allSettled([
      scheduleApi.forDay(today),
      remindersApi.confirmations(today),
      peopleApi.list(),
      factsApi.list(),
    ]);
    if (sched.status === "fulfilled") setSchedule(sched.value);
    if (confs.status === "fulfilled") setConfirmations(confs.value);
    setPeople(ppl.status === "fulfilled" ? ppl.value : null);
    setFactCount(facts.status === "fulfilled" ? facts.value.length : null);
    setNow(Date.now());
    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
    const id = window.setInterval(() => void load(), REFRESH_MS);
    return () => window.clearInterval(id);
  }, [load]);

  const done = confirmations.filter((c) => c.done_at).length;
  const waiting = confirmations.filter((c) => !c.done_at);
  const next = schedule.find((o) => parseCairoNaiveMs(o.due_at) >= now) ?? null;
  const faces = people ? people.filter((p) => p.face_registered).length : 0;
  const period = getDayPeriod(new Date(now));

  if (loading) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-36" />
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[0, 1, 2, 3].map((n) => (
            <Skeleton key={n} className="h-36" />
          ))}
        </div>
        <Skeleton className="h-48" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Hero: who, when, what is next */}
      <section className="sky-night relative overflow-hidden rounded-[2rem] text-white p-6 sm:p-8 shadow-lift">
        <div
          aria-hidden
          className="pointer-events-none absolute -top-24 -left-20 w-96 h-96 rounded-full bg-ember-500/25 blur-3xl"
        />
        <div className="relative flex flex-col lg:flex-row lg:items-center justify-between gap-6">
          <div className="space-y-2">
            <p className="text-ink-100/80">{formatDateArabic(getCairoTodayIso())}</p>
            <h2 className="text-3xl sm:text-4xl font-bold leading-snug text-balance">
              {period.greeting}
              {caregiverName && (
                <>
                  {" "}يا <span dir="auto" className="text-ember-300">{caregiverName}</span>
                </>
              )}
            </h2>
            <p className="text-lg text-ink-100/90">
              {patientName ? (
                <>
                  ده ملخّص يوم <span dir="auto" className="font-semibold text-white">{patientName}</span> النهارده
                </>
              ) : (
                "ده ملخّص يوم المريض النهارده"
              )}
            </p>
          </div>

          {next ? (
            <button
              type="button"
              onClick={() => onNavigate("schedule")}
              className="text-right flex items-center gap-4 rounded-3xl bg-white/10 hover:bg-white/15 ring-1 ring-white/15 px-5 py-4 transition lg:min-w-[20rem]"
            >
              <span className="shrink-0 w-12 h-12 rounded-2xl bg-ember-500 text-ink-950 inline-flex items-center justify-center">
                <BellRing className="w-6 h-6" aria-hidden />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm text-ember-300 font-semibold">
                  القادم · {relativeArabic(parseCairoNaiveMs(next.due_at), now)}
                </span>
                <span className="block font-display text-xl font-bold truncate">{next.title}</span>
              </span>
              <span className="font-display text-xl font-bold tabular-nums whitespace-nowrap">
                {formatTimeArabic(next.due_at)}
              </span>
            </button>
          ) : (
            <div className="flex items-center gap-3 rounded-3xl bg-white/10 ring-1 ring-white/15 px-5 py-4">
              <CheckCircle2 className="w-6 h-6 text-sage-500" aria-hidden />
              <span className="font-semibold">
                {schedule.length ? "لا توجد مواعيد أخرى اليوم" : "لا توجد مواعيد مسجّلة اليوم"}
              </span>
            </div>
          )}
        </div>
      </section>

      {/* Four numbers, each a door to its section */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Stat
          icon={CalendarDays}
          tone="ink"
          value={String(schedule.length)}
          label="مواعيد وأدوية اليوم"
          onClick={() => onNavigate("schedule")}
        />
        <Stat
          icon={AlarmClockCheck}
          tone="sage"
          value={`${done}/${confirmations.length}`}
          label="ضغط «تم» من المستحق"
          onClick={() => onNavigate("schedule")}
        />
        <Stat
          icon={Hourglass}
          tone="ember"
          value={String(waiting.length)}
          label="بانتظار «تم»"
          onClick={() => onNavigate("schedule")}
        />
        <Stat
          icon={ScanFace}
          tone="sky"
          value={people ? `${faces}/${people.length}` : "—"}
          label="وجوه مسجّلة"
          onClick={() => onNavigate("people")}
        />
      </div>

      <div className="grid lg:grid-cols-[1.35fr_1fr] gap-6 items-start">
        {/* Needs attention */}
        <Card className="p-5 sm:p-6">
          <div className="flex items-center justify-between gap-3 mb-4">
            <h3 className="text-lg font-bold text-ink-900">يحتاج انتباهك</h3>
            <Button variant="ghost" size="sm" onClick={() => onNavigate("schedule")}>
              الجدول كاملًا
            </Button>
          </div>

          {waiting.length === 0 ? (
            <div className="flex items-center gap-3 rounded-2xl bg-sage-50 text-sage-800 px-4 py-4">
              <CheckCircle2 className="w-6 h-6 shrink-0" aria-hidden />
              <span className="font-medium">
                {confirmations.length
                  ? "كل التذكيرات المستحقة حتى الآن اتضغط عليها «تم»."
                  : "لم يحن وقت أي تذكير بعد اليوم."}
              </span>
            </div>
          ) : (
            <ul className="space-y-2.5">
              {waiting.map((c) => (
                <li
                  key={`${c.event_id}-${c.due_at}`}
                  className="flex items-center gap-3.5 rounded-2xl bg-ember-50 border border-ember-100 px-4 py-3"
                >
                  <EventTypeTile type={c.type} size="sm" />
                  <div className="flex-1 min-w-0">
                    <div className="font-semibold text-ink-900 truncate">{c.title}</div>
                    <div className="text-sm text-ember-700">
                      لم يضغط «تم» · {relativeArabic(parseCairoNaiveMs(c.due_at), now)}
                    </div>
                  </div>
                  <span className="font-display font-bold text-ink-900 tabular-nums whitespace-nowrap">
                    {formatTimeArabic(c.due_at)}
                  </span>
                </li>
              ))}
            </ul>
          )}

          {schedule.length > 0 && (
            <>
              <h4 className="mt-6 mb-3 text-sm font-semibold text-muted">باقي اليوم</h4>
              <ul className="divide-y divide-line">
                {schedule
                  .filter((o) => parseCairoNaiveMs(o.due_at) >= now)
                  .slice(0, 4)
                  .map((o) => (
                    <li key={`${o.event_id}-${o.due_at}`} className="flex items-center gap-3 py-2.5">
                      <span className={`w-2 h-2 rounded-full ${getEventTypeMeta(o.type).accentBg}`} aria-hidden />
                      <span className="flex-1 min-w-0 truncate text-ink-900">{o.title}</span>
                      <Badge>{getEventTypeMeta(o.type).label}</Badge>
                      <span className="text-sm font-semibold text-ink-800 tabular-nums w-20 text-left">
                        {formatTimeArabic(o.due_at)}
                      </span>
                    </li>
                  ))}
                {schedule.every((o) => parseCairoNaiveMs(o.due_at) < now) && (
                  <li className="py-2.5 text-sm text-muted">انتهت مواعيد اليوم.</li>
                )}
              </ul>
            </>
          )}
        </Card>

        {/* Shortcuts */}
        <Card className="p-5 sm:p-6">
          <h3 className="text-lg font-bold text-ink-900 mb-4">اختصارات</h3>
          <div className="space-y-2.5">
            {(
              [
                { tab: "events", icon: Plus, title: "تذكير جديد", text: "دواء، موعد أو نشاط" },
                { tab: "chat", icon: MessagesSquare, title: "اسأل المساعد", text: "أو اطلب منه يضيف تذكير" },
                { tab: "people", icon: UserPlus, title: "شخص جديد", text: "وابعت له رابط تسجيل الوجه" },
                {
                  tab: "facts",
                  icon: Sparkles,
                  title: "الحقائق المعتمدة",
                  text: factCount === null ? "ما يعرفه المساعد عن المريض" : `${factCount} حقيقة نشطة`,
                },
              ] as const
            ).map(({ tab, icon: Icon, title, text }) => (
              <button
                key={tab}
                type="button"
                onClick={() => onNavigate(tab)}
                className="group w-full text-right flex items-center gap-3.5 rounded-2xl border border-line hover:border-ink-300 hover:bg-ink-50 px-4 py-3 transition"
              >
                <span className="shrink-0 w-10 h-10 rounded-xl bg-ink-900 text-ember-300 inline-flex items-center justify-center">
                  <Icon className="w-5 h-5" aria-hidden />
                </span>
                <span className="flex-1 min-w-0">
                  <span className="block font-semibold text-ink-900">{title}</span>
                  <span className="block text-sm text-muted truncate">{text}</span>
                </span>
                <ArrowLeft className="w-4 h-4 text-muted transition group-hover:-translate-x-1" aria-hidden />
              </button>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
