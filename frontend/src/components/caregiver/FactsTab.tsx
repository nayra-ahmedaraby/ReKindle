import { useCallback, useEffect, useState, type FormEvent } from "react";
import { BookOpen, Check, Eye, EyeOff, Pencil, Plus, PowerOff, Quote, Search, Sparkles } from "lucide-react";
import { ApiError, factsApi } from "../../api/client";
import type { FactOut } from "../../types/api";
import {
  Alert,
  Badge,
  Button,
  Card,
  ConfirmButton,
  EmptyState,
  Modal,
  SectionTitle,
  SkeletonList,
  useToast,
} from "../ui";

const MAX_FACT_CHARS = 500;
const MAX_ACTIVE_FACTS = 100;

const EXAMPLES = [
  "يحب شرب الشاي بالنعناع بعد العصر.",
  "عنده حساسية من البنسلين.",
  "كان مدرّس لغة عربية 30 سنة.",
];

export function FactsTab() {
  const [facts, setFacts] = useState<FactOut[]>([]);
  const [newText, setNewText] = useState("");
  const [newShow, setNewShow] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const toast = useToast();

  // The wording the patient reads: reviewed by the caregiver before the fact is shown
  const [wording, setWording] = useState<{ fact: FactOut; value: string } | null>(null);
  const [wordingBusy, setWordingBusy] = useState<"suggest" | "save" | null>(null);
  const [wordingError, setWordingError] = useState<string | null>(null);

  const openWording = (fact: FactOut) => {
    setWordingError(null);
    setWording({ fact, value: fact.patient_text ?? "" });
  };

  const handleSuggest = async () => {
    if (!wording) return;
    setWordingBusy("suggest");
    setWordingError(null);
    try {
      const res = await factsApi.rephrase(wording.fact.text);
      setWording({ ...wording, value: res.patient_text });
    } catch {
      setWordingError("المساعد غير متاح الآن. اكتب الصيغة بنفسك.");
    } finally {
      setWordingBusy(null);
    }
  };

  const handleSaveWording = async () => {
    if (!wording || !wording.value.trim()) return;
    setWordingBusy("save");
    setWordingError(null);
    try {
      await factsApi.update(wording.fact.id, {
        text: wording.fact.text,
        show_to_patient: true,
        patient_text: wording.value.trim(),
      });
      setWording(null);
      toast("هتظهر للمريض في كارت «افتكر»");
      await loadFacts();
    } catch (err) {
      setWordingError(err instanceof ApiError ? err.message : "تعذّر حفظ الصيغة.");
    } finally {
      setWordingBusy(null);
    }
  };

  const loadFacts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await factsApi.list();
      setFacts(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر تحميل الحقائق.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadFacts();
  }, [loadFacts]);

  const handleAdd = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = newText.trim();
    if (!trimmed) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await factsApi.create({ text: trimmed });
      setNewText("");
      toast("تمت إضافة الحقيقة");
      await loadFacts();
      if (newShow) openWording(created);
      setNewShow(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر إضافة الحقيقة.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveEdit = async (id: number) => {
    const trimmed = editText.trim();
    if (!trimmed) return;
    setError(null);
    try {
      const updated = await factsApi.update(id, { text: trimmed });
      setEditingId(null);
      toast("تم تحديث الحقيقة");
      await loadFacts();
      // The patient's wording was written for the old text: have it looked at again
      if (updated.show_to_patient) openWording(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر تحديث الحقيقة.");
    }
  };

  const handleToggleShow = async (fact: FactOut) => {
    if (!fact.show_to_patient) {
      openWording(fact);      // switched on only after the wording is reviewed and saved
      return;
    }
    setError(null);
    try {
      await factsApi.update(fact.id, { text: fact.text, show_to_patient: false });
      toast("اتشالت من شاشة المريض");
      await loadFacts();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر تحديث الحقيقة.");
    }
  };

  const handleDeactivate = async (id: number) => {
    setError(null);
    try {
      await factsApi.deactivate(id);
      toast("تم تعطيل الحقيقة");
      await loadFacts();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر تعطيل الحقيقة.");
    }
  };

  const q = query.trim();
  const visible = q ? facts.filter((f) => f.text.includes(q)) : facts;
  const full = facts.length >= MAX_ACTIVE_FACTS;
  const shownCount = facts.filter((f) => f.show_to_patient).length;

  return (
    <div className="space-y-5">
      {/* Add */}
      <Card as="form" className="p-5 sm:p-6 space-y-4" >
        <SectionTitle
          icon={BookOpen}
          title="ما يعرفه المساعد عن المريض"
          hint="المساعد يجيب من كل الحقائق. والحقائق التي تفعّل لها «تظهر للمريض» تُعرض له واحدة واحدة في كارت «افتكر» على شاشته."
          action={
            <Badge tone={full ? "clay" : "ink"} className="tabular-nums">
              {facts.length} / {MAX_ACTIVE_FACTS} نشطة · {shownCount} تظهر للمريض
            </Badge>
          }
        />

        <div className="relative">
          <textarea
            rows={3}
            aria-label="حقيقة جديدة"
            maxLength={MAX_FACT_CHARS}
            value={newText}
            onChange={(e) => setNewText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void handleAdd(e);
            }}
            placeholder="مثال: يحب شرب الشاي بالنعناع بعد العصر."
            className="field resize-none !pb-8 leading-relaxed"
          />
          <span className="absolute bottom-2.5 left-3.5 text-xs text-muted tabular-nums">
            {newText.length} / {MAX_FACT_CHARS}
          </span>
        </div>

        <label className="flex items-start gap-3 rounded-2xl bg-ink-50/70 px-4 py-3 cursor-pointer">
          <input
            type="checkbox"
            checked={newShow}
            onChange={(e) => setNewShow(e.target.checked)}
            className="mt-1 w-5 h-5 accent-ember-600"
          />
          <span className="text-sm leading-relaxed">
            <span className="block font-semibold text-ink-900">تظهر للمريض في كارت «افتكر»</span>
            <span className="block text-muted">
              بعد الإضافة ستراجع الصيغة التي يقرأها المريض («بنتك منى…» بدل «بنته منى…»). اتركها مطفأة
              للمعلومات الطبية والحساسة.
            </span>
          </span>
        </label>

        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div className="flex flex-wrap gap-1.5">
            {!newText &&
              EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => setNewText(ex)}
                  className="text-xs text-ink-800 bg-ink-50 hover:bg-ink-100 rounded-full px-3 py-1.5 transition"
                >
                  {ex}
                </button>
              ))}
          </div>
          <Button
            icon={Plus}
            loading={submitting}
            disabled={!newText.trim() || full}
            onClick={(e) => void handleAdd(e)}
          >
            إضافة حقيقة
          </Button>
        </div>
      </Card>

      {error && <Alert tone="error">{error}</Alert>}

      <Modal
        open={wording !== null}
        onClose={() => setWording(null)}
        title="الصيغة التي يقرأها المريض"
        footer={
          <>
            <Button variant="ghost" onClick={() => setWording(null)}>
              إلغاء
            </Button>
            <Button
              icon={Check}
              loading={wordingBusy === "save"}
              disabled={!wording?.value.trim() || wordingBusy !== null}
              onClick={() => void handleSaveWording()}
            >
              حفظ وإظهار للمريض
            </Button>
          </>
        }
      >
        {wording && (
          <div className="space-y-4">
            <div className="rounded-2xl bg-ink-50/70 px-4 py-3">
              <p className="text-xs text-muted mb-0.5">كما كتبتها أنت (للمساعد)</p>
              <p className="text-ink-900 leading-relaxed">{wording.fact.text}</p>
            </div>
            <div>
              <div className="flex items-center justify-between gap-3 mb-1.5">
                <label htmlFor="patient-wording" className="text-sm font-semibold text-ink-900">
                  كما يقرأها المريض
                </label>
                <Button
                  variant="soft"
                  size="sm"
                  icon={Sparkles}
                  loading={wordingBusy === "suggest"}
                  disabled={wordingBusy !== null}
                  onClick={() => void handleSuggest()}
                >
                  اقترح صيغة
                </Button>
              </div>
              <textarea
                id="patient-wording"
                rows={3}
                autoFocus
                maxLength={MAX_FACT_CHARS}
                value={wording.value}
                onChange={(e) => setWording({ ...wording, value: e.target.value })}
                placeholder="اكتبها للمريض نفسه: «بنتك منى ساكنة في الإسكندرية»"
                className="field resize-none leading-relaxed"
              />
              <p className="text-xs text-muted mt-1.5">
                راجع الاقتراح قبل الحفظ: هذه الجملة تظهر للمريض كما هي.
              </p>
            </div>
            {wordingError && <Alert tone="error">{wordingError}</Alert>}
          </div>
        )}
      </Modal>

      {facts.length > 4 && (
        <div className="relative">
          <Search className="absolute right-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-muted pointer-events-none" aria-hidden />
          <input
            type="search"
            aria-label="بحث في الحقائق"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="بحث في الحقائق…"
            className="field !pr-10"
          />
        </div>
      )}

      {/* List */}
      {loading ? (
        <SkeletonList count={3} className="h-20" />
      ) : facts.length === 0 ? (
        <EmptyState
          icon={Quote}
          title="لا توجد حقائق معتمدة بعد"
          text="بدونها سيجيب المساعد بأنه لا يملك المعلومة عند السؤال عن حياة المريض."
        />
      ) : visible.length === 0 ? (
        <EmptyState icon={Search} title="لا توجد نتائج مطابقة" />
      ) : (
        <ul className="space-y-3">
          {visible.map((fact) => (
            <Card key={fact.id} as="li" className="p-4 sm:p-5">
              {editingId === fact.id ? (
                <div className="space-y-3">
                  <textarea
                    rows={3}
                    autoFocus
                    aria-label="تعديل الحقيقة"
                    maxLength={MAX_FACT_CHARS}
                    value={editText}
                    onChange={(e) => setEditText(e.target.value)}
                    className="field resize-none leading-relaxed"
                  />
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs text-muted tabular-nums">
                      {editText.length} / {MAX_FACT_CHARS}
                    </span>
                    <div className="flex items-center gap-2">
                      <Button variant="ghost" size="sm" onClick={() => setEditingId(null)}>
                        إلغاء
                      </Button>
                      <Button
                        variant="success"
                        size="sm"
                        icon={Check}
                        disabled={!editText.trim()}
                        onClick={() => void handleSaveEdit(fact.id)}
                      >
                        حفظ
                      </Button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                  <div className="flex-1 min-w-0 flex items-start gap-3">
                    <Quote className="w-5 h-5 shrink-0 text-ember-400 mt-1 -scale-x-100" aria-hidden />
                    <div className="min-w-0">
                      <p className="text-ink-900 leading-relaxed">{fact.text}</p>
                      {fact.show_to_patient && (
                        <button
                          type="button"
                          onClick={() => openWording(fact)}
                          className="mt-1.5 text-right text-sm rounded-xl bg-ember-50 hover:bg-ember-100 px-3 py-1.5 transition"
                        >
                          <span className="text-ember-700 font-semibold">يقرأ المريض: </span>
                          <span className="text-ink-900">{fact.patient_text || fact.text}</span>
                          <Pencil className="inline w-3.5 h-3.5 mr-2 text-muted" aria-hidden />
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 flex-wrap justify-end shrink-0 self-end sm:self-center">
                    {fact.show_to_patient !== undefined && (
                      <button
                        type="button"
                        aria-pressed={fact.show_to_patient}
                        onClick={() => void handleToggleShow(fact)}
                        className={`inline-flex items-center gap-1.5 h-9 px-3 rounded-xl text-sm font-semibold transition ${
                          fact.show_to_patient
                            ? "bg-ember-100 text-ember-700 hover:bg-ember-50"
                            : "bg-ink-50 text-muted hover:bg-ink-100"
                        }`}
                      >
                        {fact.show_to_patient ? (
                          <Eye className="w-4 h-4" aria-hidden />
                        ) : (
                          <EyeOff className="w-4 h-4" aria-hidden />
                        )}
                        <span>{fact.show_to_patient ? "تظهر للمريض" : "للمساعد فقط"}</span>
                      </button>
                    )}
                    <Button
                      variant="outline"
                      size="sm"
                      icon={Pencil}
                      onClick={() => {
                        setEditingId(fact.id);
                        setEditText(fact.text);
                      }}
                    >
                      تعديل
                    </Button>
                    <ConfirmButton
                      label="تعطيل"
                      confirmLabel="تأكيد التعطيل"
                      icon={PowerOff}
                      variant="soft"
                      onConfirm={() => handleDeactivate(fact.id)}
                    />
                  </div>
                </div>
              )}
            </Card>
          ))}
        </ul>
      )}
    </div>
  );
}
