import { useEffect, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import {
  BookOpen,
  Bot,
  CalendarDays,
  ListChecks,
  LogIn,
  LogOut,
  Monitor,
  RefreshCw,
  Settings,
  Users,
} from "lucide-react";
import { ApiError, patientApi } from "../api/client";
import { ChatbotTab } from "../components/caregiver/ChatbotTab";
import { EventsTab } from "../components/caregiver/EventsTab";
import { FactsTab } from "../components/caregiver/FactsTab";
import { PeopleTab } from "../components/caregiver/PeopleTab";
import { ScheduleTab } from "../components/caregiver/ScheduleTab";
import { SettingsTab } from "../components/caregiver/SettingsTab";
import { useAuth } from "../context/AuthContext";

type TabKey = "schedule" | "events" | "people" | "chat" | "facts" | "settings";

const TABS: Array<{ key: TabKey; label: string; icon: typeof CalendarDays }> = [
  { key: "schedule", label: "الجدول والتأكيدات", icon: CalendarDays },
  { key: "events", label: "الأحداث والأدوية", icon: ListChecks },
  { key: "people", label: "الأشخاص والوجه", icon: Users },
  { key: "chat", label: "المساعد الذكي", icon: Bot },
  { key: "facts", label: "الحقائق المعتمدة", icon: BookOpen },
  { key: "settings", label: "الإعدادات والإشعارات", icon: Settings },
];

export function CaregiverDashboardPage() {
  const { mode, caregiver, logout, refresh } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab") as TabKey | null;
  const activeTab: TabKey = TABS.some((t) => t.key === rawTab)
    ? (rawTab as TabKey)
    : "schedule";

  const [patientName, setPatientName] = useState<string | null>(null);
  const [eventsVersion, setEventsVersion] = useState(0);

  useEffect(() => {
    if (mode !== "authenticated" && mode !== "open") return;
    let active = true;
    patientApi
      .get()
      .then((p) => {
        if (active) setPatientName(p.name);
      })
      .catch((err) => {
        if (active && err instanceof ApiError && err.status === 404) {
          setPatientName(null);
        }
      });
    return () => {
      active = false;
    };
  }, [mode]);

  if (mode === "checking") {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#faf8f5] text-[#0f3d4c]">
        <div className="flex items-center gap-3 text-lg font-bold">
          <RefreshCw className="w-5 h-5 animate-spin" />
          <span>جاري التحقق من الاتصال والصلاحيات...</span>
        </div>
      </div>
    );
  }

  if (mode === "required") {
    return <Navigate to="/login" replace state={{ from: "/caregiver" }} />;
  }

  const selectTab = (key: TabKey) => {
    setSearchParams({ tab: key });
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#faf8f5] text-[#172530]">
      {/* Top Navbar */}
      <header className="bg-[#0f3d4c] text-white border-b border-white/10">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <img
              src="/icon.svg"
              alt="Rekindle"
              className="w-10 h-10 rounded-xl border border-white/15"
            />
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-extrabold">Rekindle — لوحة مقدم الرعاية</h1>
                {patientName && (
                  <span className="text-xs font-bold bg-white/15 text-amber-200 px-2.5 py-0.5 rounded-full">
                    المريض: {patientName}
                  </span>
                )}
              </div>
              <p className="text-xs text-teal-100/80">
                إدارة المواعيد والأدوية والحقائق والمساعد الذكي
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              to="/patient"
              className="inline-flex items-center gap-1.5 rounded-xl bg-white/10 hover:bg-white/20 px-3.5 py-2 text-xs sm:text-sm font-bold transition"
            >
              <Monitor className="w-4 h-4" />
              <span>شاشة المريض</span>
            </Link>

            {mode === "authenticated" && caregiver ? (
              <div className="flex items-center gap-2">
                <span className="text-xs bg-white/10 px-3 py-2 rounded-xl text-teal-100">
                  {caregiver.username}
                </span>
                <button
                  type="button"
                  onClick={() => void logout()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 px-3.5 py-2 text-xs sm:text-sm font-bold transition"
                >
                  <LogOut className="w-4 h-4" />
                  <span>تسجيل الخروج</span>
                </button>
              </div>
            ) : (
              <Link
                to="/login"
                className="inline-flex items-center gap-1.5 rounded-xl bg-white text-[#0f3d4c] hover:bg-teal-50 px-3.5 py-2 text-xs sm:text-sm font-bold transition"
              >
                <LogIn className="w-4 h-4" />
                <span>تسجيل الدخول</span>
              </Link>
            )}
          </div>
        </div>

        {/* Navigation Tabs */}
        <nav className="max-w-6xl mx-auto px-4 sm:px-6 flex items-center gap-1.5 overflow-x-auto pb-0">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => selectTab(tab.key)}
                className={`inline-flex items-center gap-2 px-4 py-3 text-sm font-bold whitespace-nowrap border-b-2 transition ${
                  active
                    ? "border-amber-300 text-amber-200 bg-white/10 rounded-t-xl"
                    : "border-transparent text-teal-100/80 hover:text-white hover:bg-white/5 rounded-t-xl"
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>
      </header>

      {/* Main Content */}
      <main className="flex-1 w-full max-w-6xl mx-auto px-4 sm:px-6 py-6">
        {mode === "offline" && (
          <div className="mb-6 rounded-2xl bg-red-50 border border-red-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-sm text-red-900">
            <span>
              تعذّر الاتصال بخادم Rekindle الخلفي. تأكد من تشغيل الخادم على المنفذ
              8000 ثم أعد المحاولة.
            </span>
            <button
              type="button"
              onClick={() => void refresh()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 hover:bg-red-700 text-white font-bold px-4 py-2 text-xs self-start sm:self-center"
            >
              <RefreshCw className="w-4 h-4" />
              <span>إعادة المحاولة</span>
            </button>
          </div>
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
      </main>
    </div>
  );
}
