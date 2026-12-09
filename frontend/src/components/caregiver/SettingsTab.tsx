import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Bell, BellOff, Check, Send, Smartphone, User } from "lucide-react";
import { ApiError, patientApi, remindersApi } from "../../api/client";
import {
  getCurrentPushSubscription,
  isPushSupported,
  subscribeDeviceToPush,
  unsubscribeDeviceFromPush,
} from "../../utils/push";

export function SettingsTab({
  onPatientNameUpdated,
}: {
  onPatientNameUpdated?: (name: string) => void;
}) {
  const [name, setName] = useState("");
  const [nameLoading, setNameLoading] = useState(true);
  const [nameSaving, setNameSaving] = useState(false);
  const [nameFeedback, setNameFeedback] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);

  const [pushSupported] = useState(() => isPushSupported());
  const [isSubscribed, setIsSubscribed] = useState(false);
  const [pushBusy, setPushBusy] = useState(false);
  const [pushMessage, setPushMessage] = useState<string | null>(null);
  const [pushError, setPushError] = useState<string | null>(null);

  const loadSettings = useCallback(async () => {
    setNameLoading(true);
    try {
      const profile = await patientApi.get();
      setName(profile.name);
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 404)) {
        setNameError(
          err instanceof ApiError ? err.message : "تعذّر تحميل بيانات المريض."
        );
      }
    } finally {
      setNameLoading(false);
    }

    try {
      const sub = await getCurrentPushSubscription();
      setIsSubscribed(Boolean(sub));
    } catch {
      setIsSubscribed(false);
    }
  }, []);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const handleSaveName = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    setNameSaving(true);
    setNameFeedback(null);
    setNameError(null);
    try {
      const updated = await patientApi.set({ name: trimmed });
      setName(updated.name);
      onPatientNameUpdated?.(updated.name);
      setNameFeedback("تم حفظ اسم المريض بنجاح.");
    } catch (err) {
      setNameError(err instanceof ApiError ? err.message : "تعذّر حفظ الاسم.");
    } finally {
      setNameSaving(false);
    }
  };

  const handleSubscribe = async () => {
    setPushBusy(true);
    setPushMessage(null);
    setPushError(null);
    try {
      await subscribeDeviceToPush();
      setIsSubscribed(true);
      setPushMessage("تم تفعيل إشعارات المتصفح على هذا الجهاز بنجاح.");
    } catch (err) {
      setPushError(
        err instanceof Error ? err.message : "تعذّر الاشتراك في الإشعارات."
      );
    } finally {
      setPushBusy(false);
    }
  };

  const handleUnsubscribe = async () => {
    setPushBusy(true);
    setPushMessage(null);
    setPushError(null);
    try {
      await unsubscribeDeviceFromPush();
      setIsSubscribed(false);
      setPushMessage("تم إلغاء اشتراك هذا الجهاز في الإشعارات.");
    } catch (err) {
      setPushError(
        err instanceof Error ? err.message : "تعذّر إلغاء الاشتراك."
      );
    } finally {
      setPushBusy(false);
    }
  };

  const handleTestPush = async () => {
    setPushBusy(true);
    setPushMessage(null);
    setPushError(null);
    try {
      const res = await remindersApi.sendTest();
      if (res.sent) {
        setPushMessage(
          `تم إرسال إشعار تجريبي إلى ${res.subscriptions} جهاز مشترك.`
        );
      } else {
        setPushError(
          `لم يصل الإشعار (عدد الأجهزة المشتركة حاليًا: ${res.subscriptions}). تأكد من اشتراك جهاز المريض أولاً.`
        );
      }
    } catch (err) {
      setPushError(
        err instanceof ApiError ? err.message : "تعذّر إرسال الإشعار التجريبي."
      );
    } finally {
      setPushBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Patient Profile */}
      <form
        onSubmit={handleSaveName}
        className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4"
      >
        <h2 className="text-lg font-extrabold text-[#0f3d4c] flex items-center gap-2">
          <User className="w-5 h-5" />
          <span>بيانات المريض</span>
        </h2>
        <p className="text-sm text-slate-500">
          يظهر الاسم في شاشة المريض، كما يتعرف عليه المساعد الذكي عند الإشارة
          إليه في الأسئلة أو التذكيرات.
        </p>

        {nameError && (
          <div className="rounded-xl bg-red-50 border border-red-200 px-3.5 py-2.5 text-sm text-red-800">
            {nameError}
          </div>
        )}
        {nameFeedback && (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-3.5 py-2.5 text-sm text-emerald-800 flex items-center gap-2">
            <Check className="w-4 h-4" />
            <span>{nameFeedback}</span>
          </div>
        )}

        <div className="flex flex-col sm:flex-row gap-3">
          <input
            type="text"
            required
            maxLength={100}
            disabled={nameLoading}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="مثال: الحاج محمد"
            className="flex-1 rounded-xl border border-slate-300 px-4 py-2.5 text-sm sm:text-base"
          />
          <button
            type="submit"
            disabled={nameSaving || nameLoading || !name.trim()}
            className="rounded-xl bg-[#0f3d4c] hover:bg-[#145063] disabled:opacity-60 text-white font-bold px-5 py-2.5 text-sm"
          >
            {nameSaving ? "جاري الحفظ..." : "حفظ الاسم"}
          </button>
        </div>
      </form>

      {/* Web Push Controls */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-lg font-extrabold text-[#0f3d4c] flex items-center gap-2">
            <Smartphone className="w-5 h-5" />
            <span>إشعارات الويب (Web Push)</span>
          </h2>
          <span
            className={`text-xs font-bold px-3 py-1 rounded-full ${
              isSubscribed
                ? "bg-emerald-100 text-emerald-900"
                : "bg-slate-100 text-slate-700"
            }`}
          >
            {isSubscribed ? "هذا الجهاز مشترك ✓" : "هذا الجهاز غير مشترك"}
          </span>
        </div>

        <p className="text-sm text-slate-600 leading-relaxed">
          افتح هذه الصفحة على جهاز المريض واضغط «تفعيل الإشعارات» لتصله التنبيهات
          مباشرة. تعمل الإشعارات على <code className="bg-slate-100 px-1 rounded">localhost</code> أو
          عبر رابط <code className="bg-slate-100 px-1 rounded">HTTPS</code> (مثل{" "}
          <code className="bg-slate-100 px-1 rounded">cloudflared</code>). على أجهزة
          iPhone يجب إضافة الموقع إلى الشاشة الرئيسية أولاً.
        </p>

        {!pushSupported && (
          <div className="rounded-xl bg-amber-50 border border-amber-200 px-3.5 py-2.5 text-sm text-amber-900">
            المتصفح الحالي لا يدعم Web Push في هذا السياق. تبقى شاشة المريض تعمل
            بالتحديث التلقائي كل 30 ثانية كبديل مضمون.
          </div>
        )}

        {pushError && (
          <div className="rounded-xl bg-red-50 border border-red-200 px-3.5 py-2.5 text-sm text-red-800">
            {pushError}
          </div>
        )}

        {pushMessage && (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-3.5 py-2.5 text-sm text-emerald-800">
            {pushMessage}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3">
          {!isSubscribed ? (
            <button
              type="button"
              disabled={pushBusy || !pushSupported}
              onClick={() => void handleSubscribe()}
              className="inline-flex items-center gap-2 rounded-xl bg-[#0f3d4c] hover:bg-[#145063] disabled:opacity-50 text-white font-bold px-4 py-2.5 text-sm"
            >
              <Bell className="w-4 h-4" />
              <span>تفعيل الإشعارات على هذا الجهاز</span>
            </button>
          ) : (
            <button
              type="button"
              disabled={pushBusy}
              onClick={() => void handleUnsubscribe()}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-50 text-slate-700 font-semibold px-4 py-2.5 text-sm"
            >
              <BellOff className="w-4 h-4" />
              <span>إلغاء الاشتراك من هذا الجهاز</span>
            </button>
          )}

          <button
            type="button"
            disabled={pushBusy}
            onClick={() => void handleTestPush()}
            className="inline-flex items-center gap-2 rounded-xl bg-amber-500 hover:bg-amber-400 disabled:opacity-50 text-slate-950 font-bold px-4 py-2.5 text-sm"
          >
            <Send className="w-4 h-4" />
            <span>إرسال إشعار تجريبي</span>
          </button>
        </div>
      </section>
    </div>
  );
}
