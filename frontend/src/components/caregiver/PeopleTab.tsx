import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  Check,
  ExternalLink,
  Hourglass,
  Link2,
  MessageCircle,
  MessageCircleHeart,
  Pencil,
  Plus,
  RefreshCw,
  ScanFace,
  Send,
  ShieldCheck,
  Smartphone,
  Trash2,
  UserCheck,
  UserPlus,
  Users,
} from "lucide-react";
import { ApiError, peopleApi } from "../../api/client";
import type { PersonOut } from "../../types/api";
import { formatDateArabic, formatTimeArabic } from "../../utils/time";
import {
  Alert,
  Badge,
  Button,
  Card,
  ConfirmButton,
  CopyField,
  EmptyState,
  Field,
  IconButton,
  Modal,
  SkeletonList,
  buttonClass,
  useToast,
} from "../ui";

const STEPS = [
  { icon: UserPlus, title: "أضف الشخص", text: "الاسم وصلة القرابة" },
  { icon: Send, title: "ابعت له الرابط", text: "يعمل مرة واحدة، 48 ساعة" },
  { icon: ScanFace, title: "يسجّل وجهه", text: "10 ثوانٍ على هاتفه" },
];

/** Initial letter on a soft colour that stays the same for the same person. */
function Avatar({ person }: { person: PersonOut }) {
  const palettes = [
    "bg-ink-100 text-ink-900",
    "bg-ember-100 text-ember-700",
    "bg-sage-100 text-sage-800",
    "bg-sky-100 text-sky-800",
  ];
  const ring = person.face_registered
    ? "ring-sage-500"
    : person.invite_pending
      ? "ring-ember-400"
      : "ring-line-2";
  return (
    <span
      aria-hidden
      className={`shrink-0 w-14 h-14 rounded-full inline-flex items-center justify-center font-display text-2xl font-bold ring-[3px] ring-offset-2 ring-offset-white ${ring} ${palettes[person.id % palettes.length]}`}
    >
      {person.name.trim().replace(/^ال/, "").charAt(0) || "؟"}
    </span>
  );
}

async function shareInvite(name: string, url: string) {
  const text = `أهلًا ${name}، ده رابط تسجيل وشّك في Rekindle (بياخد 10 ثواني من موبايلك):`;
  if (navigator.share) {
    try {
      await navigator.share({ text, url });
      return;
    } catch {
      // the share sheet was closed: fall through to WhatsApp
    }
  }
  window.open(`https://wa.me/?text=${encodeURIComponent(`${text}\n${url}`)}`, "_blank", "noopener");
}

export function PeopleTab() {
  const [people, setPeople] = useState<PersonOut[]>([]);
  const [deviceUrl, setDeviceUrl] = useState<string>("/face/");
  const [faceReady, setFaceReady] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [relation, setRelation] = useState("");
  const [note, setNote] = useState("");
  const [line, setLine] = useState("");
  const [lineEdit, setLineEdit] = useState<{ person: PersonOut; value: string } | null>(null);
  const [lineSaving, setLineSaving] = useState(false);
  const [creating, setCreating] = useState(false);

  const [invites, setInvites] = useState<Record<number, { url: string; expiresAt: string }>>({});
  const [showAdd, setShowAdd] = useState(false);
  const toast = useToast();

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
      .then((res) => {
        setDeviceUrl(res.url);
        setFaceReady(res.face_ready !== false);
      })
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
        patient_line: line.trim() ? line.trim() : null,
      });
      setLine("");
      setName("");
      setRelation("");
      setNote("");
      setShowAdd(false);
      toast("تمت إضافة الشخص. أنشئ له رابط التسجيل الآن.");
      await loadPeople();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر إضافة الشخص.");
    } finally {
      setCreating(false);
    }
  };

  const handleSaveLine = async () => {
    if (!lineEdit) return;
    setLineSaving(true);
    setError(null);
    try {
      await peopleApi.setLine(lineEdit.person.id, lineEdit.value.trim());
      setLineEdit(null);
      toast(lineEdit.value.trim() ? "تم حفظ الجملة. تصل لجهاز المريض خلال دقيقة." : "تم حذف الجملة");
      await loadPeople();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر حفظ الجملة.");
    } finally {
      setLineSaving(false);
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

  const handleDeleteFace = async (personId: number) => {
    setError(null);
    try {
      await peopleApi.removeFace(personId);
      toast("تم مسح بيانات الوجه");
      await loadPeople();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر مسح بيانات الوجه.");
    }
  };

  const handleDeletePerson = async (personId: number) => {
    setError(null);
    try {
      await peopleApi.remove(personId);
      toast("تم حذف الشخص وبيانات وجهه");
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

  const registered = people.filter((p) => p.face_registered).length;

  return (
    <div className="space-y-6">
      {/* How it works + add */}
      <Card className="p-5 sm:p-6">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-5">
          <ol className="flex-1 grid sm:grid-cols-3 gap-3">
            {STEPS.map(({ icon: Icon, title, text }, i) => (
              <li key={title} className="flex items-center gap-3 rounded-2xl bg-paper px-4 py-3">
                <span className="relative shrink-0 w-11 h-11 rounded-2xl bg-ink-900 text-ember-300 inline-flex items-center justify-center">
                  <Icon className="w-5 h-5" aria-hidden />
                  <span className="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-ember-500 text-ink-950 text-[11px] font-bold inline-flex items-center justify-center tabular-nums">
                    {i + 1}
                  </span>
                </span>
                <span className="min-w-0">
                  <span className="block font-semibold text-ink-900">{title}</span>
                  <span className="block text-xs text-muted">{text}</span>
                </span>
              </li>
            ))}
          </ol>
          <Button icon={Plus} size="lg" onClick={() => setShowAdd(true)} className="shrink-0">
            شخص جديد
          </Button>
        </div>
        <p className="mt-4 flex items-start gap-2 text-sm text-muted leading-relaxed">
          <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5 text-sage-600" aria-hidden />
          <span>
            الفيديو يُحلَّل على هاتف الشخص ولا يُرسَل. ما يُحفظ: أرقام تصف الوجه وصورة صغيرة واحدة،
            وتُحذف بحذف الشخص.
          </span>
        </p>
      </Card>

      {!faceReady && (
        <Alert tone="error">
          ملفات التعرّف على الوجوه غير موجودة على الخادم، فروابط التسجيل وشاشة التعرّف لن تعمل الآن. من مجلد{" "}
          <code dir="ltr">backend</code> شغّل: <code dir="ltr">python -m scripts.get_face_models</code> (التفاصيل في{" "}
          <code dir="ltr">RUN_ALL.md</code>).
        </Alert>
      )}
      {error && <Alert tone="error">{error}</Alert>}

      <Modal
        open={showAdd}
        onClose={() => setShowAdd(false)}
        title="شخص جديد"
        footer={
          <>
            <Button variant="ghost" onClick={() => setShowAdd(false)}>
              إلغاء
            </Button>
            <Button
              type="submit"
              form="person-form"
              icon={Plus}
              loading={creating}
              disabled={!name.trim() || !relation.trim()}
            >
              إضافة
            </Button>
          </>
        }
      >
        <form id="person-form" onSubmit={handleAdd} className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <Field label="الاسم">
              {(id) => (
                <input
                  id={id}
                  type="text"
                  required
                  maxLength={100}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="مثال: أحمد"
                  className="field"
                />
              )}
            </Field>
            <Field label="صلة القرابة" hint="تظهر للمريض بجوار الاسم">
              {(id) => (
                <input
                  id={id}
                  type="text"
                  required
                  maxLength={50}
                  list="relations"
                  value={relation}
                  onChange={(e) => setRelation(e.target.value)}
                  placeholder="ابن، بنت، جار…"
                  className="field"
                />
              )}
            </Field>
            <datalist id="relations">
              {["ابن", "بنت", "زوجة", "زوج", "أخ", "أخت", "حفيد", "حفيدة", "جار", "صديق", "دكتور"].map((r) => (
                <option key={r} value={r} />
              ))}
            </datalist>
          </div>
          <Field
            label="ما يقرأه المريض عند رؤية هذا الشخص"
            hint="اختياري. اكتبها للمريض نفسه: «بنتك، ساكنة في الإسكندرية وبتكلمك كل يوم»"
          >
            {(id) => (
              <input
                id={id}
                type="text"
                maxLength={200}
                value={line}
                onChange={(e) => setLine(e.target.value)}
                className="field"
              />
            )}
          </Field>
          <Field label="ملاحظة للمساعد الذكي" hint="اختياري. مثال: بيزوره كل جمعة">
            {(id) => (
              <input
                id={id}
                type="text"
                maxLength={500}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                className="field"
              />
            )}
          </Field>
        </form>
      </Modal>

      <Modal
        open={lineEdit !== null}
        onClose={() => setLineEdit(null)}
        title={lineEdit ? `ما يقرأه المريض عند رؤية ${lineEdit.person.name}` : ""}
        footer={
          <>
            <Button variant="ghost" onClick={() => setLineEdit(null)}>
              إلغاء
            </Button>
            <Button icon={Check} loading={lineSaving} onClick={() => void handleSaveLine()}>
              حفظ
            </Button>
          </>
        }
      >
        {lineEdit && (
          <div className="space-y-4">
            <Field
              label="الجملة"
              hint="اكتبها للمريض نفسه، قصيرة ولطيفة. اتركها فارغة لحذفها."
            >
              {(id) => (
                <input
                  id={id}
                  type="text"
                  autoFocus
                  maxLength={200}
                  value={lineEdit.value}
                  onChange={(e) => setLineEdit({ ...lineEdit, value: e.target.value })}
                  placeholder="بنتك، ساكنة في الإسكندرية وبتكلمك كل يوم"
                  className="field"
                />
              )}
            </Field>
            <div>
              <p className="text-xs text-muted mb-1.5">كما تظهر على شاشة التعرّف</p>
              <div className="rounded-2xl bg-sage-600 text-white px-5 py-4">
                <p className="font-display text-xl font-bold">
                  {lineEdit.person.name} · {lineEdit.person.relation}
                </p>
                {lineEdit.value.trim() && <p className="mt-1 leading-relaxed">{lineEdit.value.trim()}</p>}
              </div>
            </div>
          </div>
        )}
      </Modal>

      {/* People */}
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-bold text-ink-900 flex items-center gap-2.5">
          <Users className="w-5 h-5" aria-hidden />
          <span>المقرّبون</span>
          {people.length > 0 && (
            <Badge tone="sage" className="tabular-nums">
              {registered} من {people.length} مسجّل
            </Badge>
          )}
        </h2>
        <IconButton icon={RefreshCw} label="تحديث الحالة" onClick={() => void loadPeople()} />
      </div>

      {loading ? (
        <SkeletonList count={2} className="h-28" />
      ) : people.length === 0 ? (
        <EmptyState
          icon={Users}
          title="لا يوجد أشخاص بعد"
          text="أضف أول شخص مقرّب ليتعرّف عليه جهاز المريض، وليعرفه المساعد الذكي."
          action={
            <Button icon={Plus} onClick={() => setShowAdd(true)}>
              شخص جديد
            </Button>
          }
        />
      ) : (
        <div className="grid md:grid-cols-2 gap-4">
          {people.map((p) => {
            const invite = invites[p.id];
            return (
              <Card key={p.id} as="article" className={`p-5 flex flex-col gap-4 ${invite ? "md:col-span-2" : ""}`}>
                <div className="flex items-center gap-4">
                  <Avatar person={p} />
                  <div className="flex-1 min-w-0">
                    <h3 className="font-bold text-ink-900 text-lg leading-snug truncate">{p.name}</h3>
                    <p className="text-sm text-muted">{p.relation}</p>
                  </div>
                  {p.face_registered ? (
                    <Badge tone="sage" icon={UserCheck}>الوجه مسجّل</Badge>
                  ) : p.invite_pending ? (
                    <Badge tone="ember" icon={Hourglass}>بانتظار التسجيل</Badge>
                  ) : (
                    <Badge>الوجه غير مسجّل</Badge>
                  )}
                </div>

                {(p.note || p.face_registered_at) && (
                  <div className="text-sm text-muted space-y-1">
                    {p.note && <p className="leading-relaxed">{p.note}</p>}
                    {p.face_registered_at && (
                      <p className="text-xs">
                        سُجّل الوجه {formatDateArabic(p.face_registered_at.slice(0, 10))}،{" "}
                        {formatTimeArabic(p.face_registered_at)}
                      </p>
                    )}
                  </div>
                )}

                {/* What the patient reads when this person is recognised */}
                <button
                  type="button"
                  onClick={() => setLineEdit({ person: p, value: p.patient_line ?? "" })}
                  className={`w-full text-right rounded-2xl px-4 py-3 text-sm transition flex items-start gap-2.5 ${
                    p.patient_line
                      ? "bg-ember-50 hover:bg-ember-100 text-ink-900"
                      : "border border-dashed border-line-2 text-muted hover:bg-ink-50"
                  }`}
                >
                  <MessageCircleHeart className="w-4 h-4 mt-0.5 shrink-0 text-ember-600" aria-hidden />
                  <span className="flex-1 min-w-0">
                    {p.patient_line ? (
                      <>
                        <span className="block text-xs text-ember-700 font-semibold">يقرأ المريض عند رؤيته</span>
                        <span className="block leading-relaxed">{p.patient_line}</span>
                      </>
                    ) : (
                      "أضف جملة يقرأها المريض عند رؤيته"
                    )}
                  </span>
                  <Pencil className="w-3.5 h-3.5 mt-1 shrink-0 text-muted" aria-hidden />
                </button>

                {/* One-time invite link */}
                {invite && (
                  <div className="rounded-2xl bg-ember-50 border border-ember-100 p-4 space-y-3 animate-pop">
                    <div className="font-semibold text-ember-700 text-sm">
                      يظهر هذا الرابط مرة واحدة فقط. انسخه أو ابعته لـ{p.name} الآن:
                    </div>
                    <CopyField value={invite.url} label={`رابط تسجيل ${p.name}`} tone="ember" />
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="text-xs text-ember-700">
                        صالح حتى {formatDateArabic(invite.expiresAt.slice(0, 10))}،{" "}
                        {formatTimeArabic(invite.expiresAt)}
                      </span>
                      <Button
                        variant="success"
                        size="sm"
                        icon={MessageCircle}
                        onClick={() => void shareInvite(p.name, invite.url)}
                      >
                        إرسال عبر واتساب
                      </Button>
                    </div>
                  </div>
                )}

                <div className="flex items-center justify-between gap-2 flex-wrap pt-3 border-t border-line mt-auto">
                  <Button
                    variant={p.face_registered ? "outline" : "primary"}
                    size="sm"
                    icon={Link2}
                    onClick={() => void handleCreateInvite(p.id)}
                  >
                    {p.face_registered ? "رابط إعادة التسجيل" : invite ? "رابط جديد" : "رابط التسجيل"}
                  </Button>
                  <div className="flex items-center gap-2">
                    {p.face_registered && (
                      <ConfirmButton
                        label="مسح الوجه"
                        confirmLabel="تأكيد المسح"
                        variant="ghost"
                        onConfirm={() => handleDeleteFace(p.id)}
                      />
                    )}
                    <ConfirmButton
                      label="حذف"
                      confirmLabel="تأكيد الحذف"
                      icon={Trash2}
                      onConfirm={() => handleDeletePerson(p.id)}
                    />
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {/* Patient device */}
      <section className="sky-night relative overflow-hidden rounded-[2rem] text-white p-6 sm:p-7 shadow-lift">
        <div aria-hidden className="pointer-events-none absolute -bottom-24 -left-16 w-80 h-80 rounded-full bg-ember-500/20 blur-3xl" />
        <div className="relative space-y-4">
          <div className="flex items-start justify-between gap-4 flex-wrap">
            <div className="flex items-center gap-3.5">
              <span className="shrink-0 w-12 h-12 rounded-2xl bg-white/10 ring-1 ring-white/15 text-ember-300 inline-flex items-center justify-center">
                <Smartphone className="w-6 h-6" aria-hidden />
              </span>
              <div>
                <h2 className="text-xl font-bold">جهاز المريض</h2>
                <p className="text-sm text-ink-100/85 mt-0.5">
                  افتح هذا الرابط على جهاز المريض: يتعرّف على المسجّلين، والتعرّف يتم على الجهاز نفسه.
                </p>
              </div>
            </div>
            <a
              href={deviceUrl}
              target="_blank"
              rel="noreferrer"
              className={buttonClass("ember", "md")}
            >
              <ExternalLink className="w-4 h-4" aria-hidden />
              <span>فتح شاشة التعرّف</span>
            </a>
          </div>
          <CopyField value={deviceUrl} label="رابط جهاز المريض" tone="ember" />
        </div>
      </section>
    </div>
  );
}
