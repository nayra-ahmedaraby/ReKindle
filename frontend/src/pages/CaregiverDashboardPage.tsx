import { useEffect, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import {
  BookOpen,
  CalendarDays,
  LayoutDashboard,
  ListChecks,
  LogIn,
  LogOut,
  MessagesSquare,
  Monitor,
  RefreshCw,
  Settings,
  UserRound,
  Users,
} from "lucide-react";
import { ApiError, patientApi } from "../api/client";
import { ChatbotTab } from "../components/caregiver/ChatbotTab";
import { EventsTab } from "../components/caregiver/EventsTab";
import { FactsTab } from "../components/caregiver/FactsTab";
import { OverviewTab } from "../components/caregiver/OverviewTab";
import { PeopleTab } from "../components/caregiver/PeopleTab";
import { ScheduleTab } from "../components/caregiver/ScheduleTab";
import { SettingsTab } from "../components/caregiver/SettingsTab";
import { Alert, Button, Flame, Wordmark } from "../components/ui";
import { useAuth } from "../context/AuthContext";

export type TabKey = "overview" | "schedule" | "events" | "people" | "chat" | "facts" | "settings";

const TABS: Array<{ key: TabKey; label: string; short: string; hint: string; icon: typeof CalendarDays }> = [
  { key: "overview", label: "نظرة عامة", short: "الرئيسية", hint: "ملخّص اليوم في لمحة", icon: LayoutDashboard },
  { key: "schedule", label: "الجدول والتأكيدات", short: "الجدول", hint: "مواعيد أي يوم ومن ضغط «تم»", icon: CalendarDays },
  { key: "events", label: "الأدوية والمواعيد", short: "التذكيرات", hint: "إضافة وتعديل التذكيرات", icon: ListChecks },
  { key: "people", label: "الأشخاص والوجوه", short: "الأشخاص", hint: "المقرّبون وتسجيل الوجه بالرابط", icon: Users },
  { key: "chat", label: "المساعد الذكي", short: "المساعد", hint: "اسأل أو اطلب تذكيرًا جديدًا", icon: MessagesSquare },
  { key: "facts", label: "الحقائق المعتمدة", short: "الحقائق", hint: "ما يعرفه المساعد عن المريض", icon: BookOpen },
  { key: "settings", label: "الإعدادات", short: "الإعدادات", hint: "اسم المريض والإشعارات", icon: Settings },
];

export function CaregiverDashboardPage() {
  const { mode, caregiver, logout, refresh } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab") as TabKey | null;
  const activeTab: TabKey = TABS.some((t) => t.key === rawTab)
    ? (rawTab as TabKey)
    : "overview";
  const active = TABS.find((t) => t.key === activeTab)!;

  const [patientName, setPatientName] = useState<string | null>(null);
  const [eventsVersion, setEventsVersion] = useState(0);

  useEffect(() => {
    if (mode !== "authenticated" && mode !== "open") return;
    let alive = true;
    patientApi
      .get()
      .then((p) => {
        if (alive) setPatientName(p.name);
      })
      .catch((err) => {
        if (alive && err instanceof ApiError && err.status === 404) {
          setPatientName(null);
        }
      });
    return () => {
      alive = false;
    };
  }, [mode]);

  if (mode === "checking") {
    return (
      <div className="min-h-dvh flex flex-col items-center justify-center gap-5 bg-app text-ink-900">
        <span className="w-20 h-20 rounded-3xl bg-ink-900 inline-flex items-center justify-center shadow-lift">
          <Flame className="w-12 h-12" />
        </span>
        <p className="text-lg font-semibold" role="status">
          جاري التحقق من الاتصال والصلاحيات…
        </p>
      </div>
    );
  }

  if (mode === "required") {
    return <Navigate to="/login" replace state={{ from: "/caregiver" }} />;
  }

  const selectTab = (key: TabKey) => {
    setSearchParams({ tab: key });
    window.scrollTo({ top: 0 });
  };

  const account =
    mode === "authenticated" && caregiver ? (
      <div className="flex items-center gap-2">
        <span className="flex-1 min-w-0 inline-flex items-center gap-2 text-sm text-ink-100">
          <UserRound className="w-4 h-4 shrink-0" aria-hidden />
          <span dir="ltr" className="truncate">{caregiver.username}</span>
        </span>
        <button
          type="button"
          onClick={() => void logout()}
          className="inline-flex items-center gap-1.5 h-9 px-3 rounded-xl text-[13px] font-semibold bg-white/10 hover:bg-white/20 text-white transition"
        >
          <LogOut className="w-4 h-4" aria-hidden />
          <span>خروج</span>
        </button>
      </div>
    ) : (
      <Link
        to="/login"
        className="inline-flex items-center justify-center gap-2 h-10 w-full rounded-xl text-sm font-semibold bg-white/10 hover:bg-white/20 text-white transition"
      >
        <LogIn className="w-4 h-4" aria-hidden />
        <span>تسجيل الدخول</span>
      </Link>
    );

  return (
    <div className="min-h-dvh bg-app lg:pr-72">
      {/* Sidebar (desktop) */}
      <aside className="hidden lg:flex fixed inset-y-0 right-0 w-72 flex-col sky-night text-white px-4 py-6">
        <div className="px-2">
          <Wordmark light sub="لوحة مقدم الرعاية" />
        </div>

        {patientName && (
          <div className="mt-6 mx-1 rounded-2xl bg-white/8 ring-1 ring-white/10 px-4 py-3">
            <div className="text-xs text-ink-100/70">المريض</div>
            <div className="font-display font-bold text-lg text-white truncate">{patientName}</div>
          </div>
        )}

        <nav className="mt-6 flex-1 space-y-1 overflow-y-auto" aria-label="أقسام اللوحة">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => selectTab(tab.key)}
                aria-current={isActive ? "page" : undefined}
                className={`group relative w-full flex items-center gap-3 rounded-2xl px-4 py-3 text-[15px] font-semibold text-right transition ${
                  isActive
                    ? "bg-white text-ink-900 shadow-lift"
                    : "text-ink-100/85 hover:bg-white/10 hover:text-white"
                }`}
              >
                <Icon className={`w-5 h-5 shrink-0 ${isActive ? "text-ember-600" : ""}`} aria-hidden />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="space-y-3 px-1 pt-4 border-t border-white/10">
          <Link
            to="/patient"
            className="inline-flex items-center justify-center gap-2 h-11 w-full rounded-2xl text-sm font-semibold bg-ember-500 hover:bg-ember-400 text-ink-950 transition"
          >
            <Monitor className="w-4 h-4" aria-hidden />
            <span>فتح شاشة المريض</span>
          </Link>
          {account}
        </div>
      </aside>

      {/* Top bar (mobile and tablet) */}
      <header className="lg:hidden sticky top-0 z-30 sky-night text-white px-4 py-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="w-9 h-9 rounded-xl bg-white/10 ring-1 ring-white/15 inline-flex items-center justify-center shrink-0">
            <Flame className="w-6 h-6" />
          </span>
          <div className="min-w-0 leading-tight">
            <div className="font-display font-bold truncate">{active.label}</div>
            {patientName && <div className="text-xs text-ink-100/75 truncate">المريض: {patientName}</div>}
          </div>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <Link
            to="/patient"
            aria-label="فتح شاشة المريض"
            className="w-10 h-10 rounded-xl bg-white/10 hover:bg-white/20 inline-flex items-center justify-center"
          >
            <Monitor className="w-5 h-5" aria-hidden />
          </Link>
          {mode === "authenticated" && caregiver ? (
            <button
              type="button"
              onClick={() => void logout()}
              aria-label="تسجيل الخروج"
              className="w-10 h-10 rounded-xl bg-white/10 hover:bg-white/20 inline-flex items-center justify-center"
            >
              <LogOut className="w-5 h-5" aria-hidden />
            </button>
          ) : (
            <Link
              to="/login"
              aria-label="تسجيل الدخول"
              className="w-10 h-10 rounded-xl bg-white/10 hover:bg-white/20 inline-flex items-center justify-center"
            >
              <LogIn className="w-5 h-5" aria-hidden />
            </Link>
          )}
        </div>
      </header>

      {/* Content */}
      <main className="w-full max-w-5xl mx-auto px-4 sm:px-8 pt-6 lg:pt-10 pb-28 lg:pb-12">
        <div className="hidden lg:flex items-end justify-between gap-4 mb-7">
          <div>
            <h1 className="text-3xl font-bold text-ink-900">{active.label}</h1>
            <p className="text-muted mt-1">{active.hint}</p>
          </div>
        </div>

        {mode === "offline" && (
          <Alert
            tone="error"
            className="mb-6"
            action={
              <Button variant="danger" size="sm" icon={RefreshCw} onClick={() => void refresh()}>
                إعادة المحاولة
              </Button>
            }
          >
            تعذّر الاتصال بخادم Rekindle. تأكد من تشغيل الخادم على المنفذ 8000 ثم أعد المحاولة.
          </Alert>
        )}

        <div key={activeTab} className="animate-rise">
          {activeTab === "overview" && (
            <OverviewTab
              caregiverName={mode === "authenticated" && caregiver ? caregiver.username : null}
              key={`overview-${eventsVersion}`}
              patientName={patientName}
              onNavigate={selectTab}
            />
          )}
          {activeTab === "schedule" && <ScheduleTab key={`sched-${eventsVersion}`} />}
          {activeTab === "events" && (
            <EventsTab
              key={`events-${eventsVersion}`}
              onEventsChanged={() => setEventsVersion((v) => v + 1)}
            />
          )}
          {activeTab === "people" && <PeopleTab />}
          {activeTab === "chat" && (
            <ChatbotTab onEventAdded={() => setEventsVersion((v) => v + 1)} />
          )}
          {activeTab === "facts" && <FactsTab />}
          {activeTab === "settings" && (
            <SettingsTab onPatientNameUpdated={(name) => setPatientName(name)} />
          )}
        </div>
      </main>

      {/* Bottom navigation (mobile and tablet) */}
      <nav
        aria-label="أقسام اللوحة"
        className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-white/95 backdrop-blur border-t border-line pb-[env(safe-area-inset-bottom)]"
      >
        <div className="grid grid-cols-7 px-1">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => selectTab(tab.key)}
                aria-current={isActive ? "page" : undefined}
                className={`min-w-0 flex flex-col items-center gap-1 py-2.5 text-[10px] sm:text-xs font-semibold transition ${
                  isActive ? "text-ink-900" : "text-muted"
                }`}
              >
                <span
                  className={`inline-flex items-center justify-center w-10 sm:w-12 h-7 rounded-full transition ${
                    isActive ? "bg-ember-100 text-ember-700" : ""
                  }`}
                >
                  <Icon className="w-5 h-5" aria-hidden />
                </span>
                <span>{tab.short}</span>
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
}

