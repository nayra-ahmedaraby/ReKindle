import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  Camera,
  Check,
  Copy,
  ExternalLink,
  Link2,
  Plus,
  RefreshCw,
  Trash2,
  UserCheck,
  UserPlus,
  Users,
} from "lucide-react";
import { ApiError, peopleApi } from "../../api/client";
import type { PersonOut } from "../../types/api";
import { formatDateArabic, formatTimeArabic } from "../../utils/time";

export function PeopleTab() {
  const [people, setPeople] = useState<PersonOut[]>([]);
  const [deviceUrl, setDeviceUrl] = useState<string>("/face/");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [relation, setRelation] = useState("");
  const [note, setNote] = useState("");
  const [creating, setCreating] = useState(false);

  const [invites, setInvites] = useState<Record<number, { url: string; expiresAt: string }>>({});
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<{
    id: number;
    kind: "face" | "person";
  } | null>(null);

  const loadPeople = useCallback(async () => {
    setError(null);
    try {
      const list = await peopleApi.list();
      setPeople(list);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "تعذّر تحميل قائمة الأشخاص (تأكد من تشغيل نسخة الباك إند الكاملة)."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPeople();
    peopleApi
      .deviceLink()
      .then((res) => setDeviceUrl(res.url))
      .catch(() => {
        setDeviceUrl("/face/");
      });
  }, [loadPeople]);

  // Refresh face registration badges every 15s unless a one-time invite link is shown
  useEffect(() => {
    if (Object.keys(invites).length > 0) return;
    const id = window.setInterval(() => {
      void loadPeople();
    }, 15_000);
    return () => window.clearInterval(id);
  }, [invites, loadPeople]);

  const handleAdd = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !relation.trim()) return;
    setCreating(true);
    setError(null);
    try {
      await peopleApi.create({
        name: name.trim(),
        relation: relation.trim(),
        note: note.trim() ? note.trim() : null,
      });
      setName("");
      setRelation("");
      setNote("");
      await loadPeople();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر إضافة الشخص.");
    } finally {
      setCreating(false);
    }
  };

  const handleCreateInvite = async (personId: number) => {
    setError(null);
    try {
      const inv = await peopleApi.createInvite(personId);
      setInvites((prev) => ({
        ...prev,
        [personId]: { url: inv.url, expiresAt: inv.expires_at },
      }));
      setPeople((prev) =>
        prev.map((p) =>
          p.id === personId && !p.face_registered
            ? { ...p, invite_pending: true }
            : p
        )
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر إنشاء رابط التسجيل.");
    }
  };

  const handleCopy = async (key: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 2000);
    } catch {
      setError("تعذّر النسخ التلقائي — حدّد الرابط وانسخه يدويًا.");
    }
  };

  const handleDeleteFace = async (personId: number) => {
    setError(null);
    try {
      await peopleApi.removeFace(personId);
      setConfirmAction(null);
      await loadPeople();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر مسح بيانات الوجه.");
    }
  };

  const handleDeletePerson = async (personId: number) => {
    setError(null);
    try {
      await peopleApi.remove(personId);
      setConfirmAction(null);
      setInvites((prev) => {
        const next = { ...prev };
        delete next[personId];
        return next;
      });
      await loadPeople();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر حذف الشخص.");
    }
  };

  return (
    <div className="space-y-6">
      {/* Add Person Card */}
      <form
        onSubmit={handleAdd}
        className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4"
      >
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-lg font-extrabold text-[#0f3d4c] flex items-center gap-2">
            <Users className="w-5 h-5" />
            <span>الأشخاص المقربون والتعرّف على الوجه</span>
          </h2>
          <button
            type="button"
            onClick={() => void loadPeople()}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900 bg-slate-100 rounded-xl px-3 py-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>تحديث الحالة</span>
          </button>
        </div>

        <p className="text-sm text-slate-500 leading-relaxed">
          أضف الشخص ثم أنشئ له «رابط تسجيل الوجه» وأرسله إليه ليفتح الكاميرا على
          هاتفه لمدة 10 ثوانٍ. يعمل الرابط مرة واحدة وينتهي بعد 48 ساعة.
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <input
            type="text"
            required
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="الاسم (مثال: أحمد)"
            className="rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
          />
          <input
            type="text"
            required
            maxLength={50}
            value={relation}
            onChange={(e) => setRelation(e.target.value)}
            placeholder="صلة القرابة (ابن، بنت، جار...)"
            className="rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
          />
          <input
            type="text"
            maxLength={500}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="ملاحظة اختيارية للمساعد الذكي"
            className="rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
          />
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={creating || !name.trim() || !relation.trim()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#0f3d4c] hover:bg-[#145063] disabled:opacity-50 text-white font-bold px-5 py-2.5 text-sm"
          >
            <Plus className="w-4 h-4" />
            <span>{creating ? "جاري الإضافة..." : "إضافة شخص"}</span>
          </button>
        </div>
      </form>

      {error && (
        <div className="rounded-2xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Patient Camera Device Link */}
      <section className="bg-teal-50/80 rounded-2xl border border-teal-200 p-4 sm:p-5 space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h3 className="font-extrabold text-[#0f3d4c] flex items-center gap-2 text-base">
            <Camera className="w-5 h-5" />
            <span>رابط كاميرا التعرّف على الوجه (جهاز المريض)</span>
          </h3>
          <a
            href={deviceUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#0f3d4c] hover:bg-[#145063] text-white text-xs font-bold px-3.5 py-2"
          >
            <ExternalLink className="w-3.5 h-3.5" />
            <span>فتح شاشة التعرّف</span>
          </a>
        </div>
        <p className="text-xs sm:text-sm text-teal-900">
          افتح هذا الرابط على جهاز المريض لتشغيل الكاميرا والتعرّف على الأشخاص
          المسجّلين محليًا على الجهاز:
        </p>
        <div className="flex items-center gap-2">
          <input
            type="text"
            readOnly
            dir="ltr"
            value={deviceUrl}
            className="flex-1 rounded-xl border border-teal-200 bg-white px-3 py-2 text-xs sm:text-sm text-slate-700"
          />
          <button
            type="button"
            onClick={() => void handleCopy("device", deviceUrl)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-white border border-teal-300 hover:bg-teal-100 text-teal-900 text-xs font-bold px-3.5 py-2"
          >
            {copiedKey === "device" ? (
              <>
                <Check className="w-4 h-4 text-emerald-700" />
                <span>تم النسخ</span>
              </>
            ) : (
              <>
                <Copy className="w-4 h-4" />
                <span>نسخ</span>
              </>
            )}
          </button>
        </div>
      </section>

      {/* People List */}
      {loading ? (
        <div className="space-y-3">
          {[1, 2].map((n) => (
            <div key={n} className="h-24 rounded-2xl bg-white border border-slate-200 animate-pulse" />
          ))}
        </div>
      ) : people.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center text-slate-500">
          لا يوجد أشخاص مسجّلون بعد.
        </div>
      ) : (
        <div className="grid gap-3.5">
          {people.map((p) => {
            const invite = invites[p.id];
            return (
              <div
                key={p.id}
                className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-extrabold text-slate-900 text-base">
                        {p.name}
                      </span>
                      <span className="text-sm text-slate-500">· {p.relation}</span>
                      {p.face_registered ? (
                        <span className="inline-flex items-center gap-1 text-xs font-bold px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900">
                          <UserCheck className="w-3.5 h-3.5" />
                          <span>الوجه مسجّل ✓</span>
                        </span>
                      ) : p.invite_pending ? (
                        <span className="inline-flex items-center gap-1 text-xs font-bold px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-900">
                          <UserPlus className="w-3.5 h-3.5" />
                          <span>بانتظار التسجيل</span>
                        </span>
                      ) : (
                        <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700">
                          الوجه غير مسجّل
                        </span>
                      )}
                    </div>
                    {p.note && <p className="text-xs text-slate-600">{p.note}</p>}
                    {p.face_registered_at && (
                      <p className="text-[11px] text-slate-400">
                        تاريخ تسجيل الوجه: {formatDateArabic(p.face_registered_at.slice(0, 10))}{" "}
                        {formatTimeArabic(p.face_registered_at)}
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => void handleCreateInvite(p.id)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-[#0f3d4c] hover:bg-[#145063] text-white text-xs font-bold px-3.5 py-2"
                    >
                      <Link2 className="w-3.5 h-3.5" />
                      <span>
                        {p.face_registered ? "رابط إعادة التسجيل" : "رابط التسجيل"}
                      </span>
                    </button>

                    {p.face_registered &&
                      (confirmAction?.id === p.id && confirmAction.kind === "face" ? (
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => void handleDeleteFace(p.id)}
                            className="rounded-xl bg-amber-600 text-white text-xs font-bold px-3 py-1.5"
                          >
                            تأكيد مسح الوجه
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmAction(null)}
                            className="rounded-xl border border-slate-300 text-xs px-2.5 py-1.5"
                          >
                            إلغاء
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmAction({ id: p.id, kind: "face" })}
                          className="rounded-xl border border-slate-300 text-slate-700 hover:bg-slate-50 text-xs font-semibold px-3 py-2"
                        >
                          مسح الوجه
                        </button>
                      ))}

                    {confirmAction?.id === p.id && confirmAction.kind === "person" ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => void handleDeletePerson(p.id)}
                          className="rounded-xl bg-red-600 text-white text-xs font-bold px-3 py-1.5"
                        >
                          تأكيد الحذف
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmAction(null)}
                          className="rounded-xl border border-slate-300 text-xs px-2.5 py-1.5"
                        >
                          إلغاء
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmAction({ id: p.id, kind: "person" })}
                        className="inline-flex items-center gap-1 rounded-xl border border-red-200 bg-red-50 text-red-700 hover:bg-red-100 text-xs font-semibold px-3 py-2"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        <span>حذف</span>
                      </button>
                    )}
                  </div>
                </div>

                {/* One-time Invite Link Box */}
                {invite && (
                  <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 space-y-2">
                    <div className="text-xs font-bold text-amber-900">
                      يظهر هذا الرابط مرة واحدة فقط — انسخه وأرسله إلى {p.name}:
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        readOnly
                        dir="ltr"
                        value={invite.url}
                        className="flex-1 rounded-lg border border-amber-300 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                      />
                      <button
                        type="button"
                        onClick={() => void handleCopy(`invite-${p.id}`, invite.url)}
                        className="inline-flex items-center gap-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold px-3 py-1.5"
                      >
                        {copiedKey === `invite-${p.id}` ? (
                          <>
                            <Check className="w-3.5 h-3.5" />
                            <span>تم النسخ</span>
                          </>
                        ) : (
                          <>
                            <Copy className="w-3.5 h-3.5" />
                            <span>نسخ</span>
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
