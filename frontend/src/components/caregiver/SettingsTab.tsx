import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Bell, BellOff, BellRing, Send, UserRound } from "lucide-react";
import { ApiError, patientApi, remindersApi } from "../../api/client";
import {
  isPushSupported,
  subscribeDeviceToPush,
  syncPushSubscription,
  unsubscribeDeviceFromPush,
} from "../../utils/push";
import { Alert, Badge, Button, Card, Field, SectionTitle, useToast } from "../ui";

export function SettingsTab({
  onPatientNameUpdated,
}: {
  onPatientNameUpdated?: (name: string) => void;
}) {
  const [name, setName] = useState("");
  const [nameLoading, setNameLoading] = useState(true);
  const [nameSaving, setNameSaving] = useState(false);
  const toast = useToast();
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
      const sub = await syncPushSubscription();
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
    setNameError(null);
    try {
      const updated = await patientApi.set({ name: trimmed });
      setName(updated.name);
      onPatientNameUpdated?.(updated.name);
      toast("تم حفظ اسم المريض");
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
          `تم إرسال إشعار تجريبي إلى ${res.subscriptions} جهاز مشترك. لو لم يظهر: تأكد أن إشعارات المتصفح مسموحة في إعدادات النظام وأن وضع «عدم الإزعاج» مغلق.`
        );
      } else if (res.problem === "key_file_missing") {
        setPushError(
          "الخادم لا يجد ملف المفتاح private_key.pem في مجلد backend. انسخه بجوار ملف .env ثم أعد تشغيل الخادم."
        );
      } else if (res.problem === "send_failed") {
        setPushError(
          "خدمة الإشعارات رفضت الرسالة. غالبًا تغيّرت مفاتيح الخادم بعد الاشتراك: ألغِ الاشتراك ثم فعّل الإشعارات من جديد."
        );
      } else {
        setPushError(
          "لا يوجد أي جهاز مشترك. اضغط «تفعيل الإشعارات» على جهاز المريض أولاً (كل عنوان تفتح منه الموقع له اشتراك مستقل)."
        );
      }
    } catch (err) {
      setPushError(
        err instanceof ApiError && err.status === 503
          ? "مفاتيح الإشعارات (VAPID) غير مضبوطة في ملف .env على الخادم."
          : err instanceof ApiError
            ? err.message
            : "تعذّر إرسال الإشعار التجريبي."
      );
    } finally {
      setPushBusy(false);
    }
  };

  return (
    <div className="grid lg:grid-cols-2 gap-6 items-start">
      {/* Patient profile */}
      <Card as="form" className="p-5 sm:p-6 space-y-5">
        <SectionTitle
          icon={UserRound}
          title="بيانات المريض"
          hint="يظهر الاسم في تحية شاشة المريض، ويفهمه المساعد عند ذكره في الأسئلة والتذكيرات."
        />

        {nameError && <Alert tone="error">{nameError}</Alert>}

        <Field label="اسم المريض">
          {(id) => (
            <input
              id={id}
              type="text"
              required
              maxLength={100}
              disabled={nameLoading}
              value={name}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void handleSaveName(e);
              }}
              placeholder="مثال: الحاج محمد"
              className="field !py-3 !text-base"
            />
          )}
        </Field>

        {name.trim() && (
          <div className="sky-dawn rounded-2xl text-white px-5 py-4">
            <div className="text-xs text-white/75">كما سيظهر للمريض</div>
            <div className="font-display text-2xl font-bold mt-0.5">صباح الخير يا {name.trim()}</div>
          </div>
        )}

        <div className="flex justify-end">
          <Button
            loading={nameSaving}
            disabled={nameLoading || !name.trim()}
            onClick={(e) => void handleSaveName(e)}
          >
            حفظ الاسم
          </Button>
        </div>
      </Card>

      {/* Web Push */}
      <Card className="p-5 sm:p-6 space-y-5">
        <SectionTitle
          icon={BellRing}
          title="إشعارات هذا الجهاز"
          hint="افتح هذه الصفحة على جهاز المريض وفعّل الإشعارات، لتصله التذكيرات حتى والصفحة مغلقة."
          action={
            <Badge tone={isSubscribed ? "sage" : "neutral"} icon={isSubscribed ? Bell : BellOff}>
              {isSubscribed ? "مشترك" : "غير مشترك"}
            </Badge>
          }
        />

        {!pushSupported && (
          <Alert tone="warning">
            هذا المتصفح لا يدعم إشعارات الويب هنا. شاشة المريض تظل تعمل بالتحديث التلقائي كل 30
            ثانية كبديل مضمون.
          </Alert>
        )}
        {pushError && <Alert tone="error">{pushError}</Alert>}
        {pushMessage && <Alert tone="success">{pushMessage}</Alert>}

        <div className="flex flex-wrap items-center gap-2.5">
          {!isSubscribed ? (
            <Button
              icon={Bell}
              disabled={pushBusy || !pushSupported}
              onClick={() => void handleSubscribe()}
            >
              تفعيل الإشعارات
            </Button>
          ) : (
            <Button variant="outline" icon={BellOff} disabled={pushBusy} onClick={() => void handleUnsubscribe()}>
              إلغاء الاشتراك
            </Button>
          )}
          <Button variant="ember" icon={Send} disabled={pushBusy} onClick={() => void handleTestPush()}>
            إشعار تجريبي
          </Button>
        </div>

        <ul className="text-sm text-muted space-y-1.5 leading-relaxed list-disc pr-5">
          <li>
            تعمل الإشعارات على <code dir="ltr" className="bg-paper-2 px-1.5 py-0.5 rounded-md text-ink-900">localhost</code>{" "}
            أو عبر رابط <code dir="ltr" className="bg-paper-2 px-1.5 py-0.5 rounded-md text-ink-900">HTTPS</code>.
          </li>
          <li>على iPhone: أضف الموقع إلى الشاشة الرئيسية أولًا.</li>
        </ul>
      </Card>
    </div>
  );
}
