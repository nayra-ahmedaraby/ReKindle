import { useCallback, useEffect, useState, type FormEvent } from "react";
import { BookOpen, Check, Edit3, Plus, PowerOff, X } from "lucide-react";
import { ApiError, factsApi } from "../../api/client";
import type { FactOut } from "../../types/api";

const MAX_FACT_CHARS = 500;
const MAX_ACTIVE_FACTS = 100;

export function FactsTab() {
  const [facts, setFacts] = useState<FactOut[]>([]);
  const [newText, setNewText] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const [confirmDeactivateId, setConfirmDeactivateId] = useState<number | null>(null);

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
      await factsApi.create({ text: trimmed });
      setNewText("");
      await loadFacts();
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
      await factsApi.update(id, { text: trimmed });
      setEditingId(null);
      await loadFacts();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر تحديث الحقيقة.");
    }
  };

  const handleDeactivate = async (id: number) => {
    setError(null);
    try {
      await factsApi.deactivate(id);
      setConfirmDeactivateId(null);
      await loadFacts();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر تعطيل الحقيقة.");
    }
  };

  return (
    <div className="space-y-5">
      {/* Add Fact Card */}
      <form
        onSubmit={handleAdd}
        className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3"
      >
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-lg font-extrabold text-[#0f3d4c] flex items-center gap-2">
            <BookOpen className="w-5 h-5" />
            <span>الحقائق المعتمدة للمساعد الذكي</span>
          </h2>
          <span className="text-xs font-bold px-3 py-1 rounded-full bg-slate-100 text-slate-700">
            {facts.length} / {MAX_ACTIVE_FACTS} نشطة
          </span>
        </div>

        <p className="text-sm text-slate-500">
          يعتمد المساعد الذكي على هذه الحقائق عند الإجابة عن أسئلة الأسرة حول حياة
          المريض وتفضيلاته.
        </p>

        <textarea
          rows={2}
          maxLength={MAX_FACT_CHARS}
          value={newText}
          onChange={(e) => setNewText(e.target.value)}
          placeholder="مثال: يحب شرب الشاي بالنعناع بعد العصر."
          className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f3d4c]"
        />

        <div className="flex items-center justify-between">
          <span className="text-xs text-slate-500 tabular-nums">
            {newText.length} / {MAX_FACT_CHARS} حرف
          </span>
          <button
            type="submit"
            disabled={
              submitting || !newText.trim() || facts.length >= MAX_ACTIVE_FACTS
            }
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#0f3d4c] hover:bg-[#145063] disabled:opacity-50 text-white text-sm font-bold px-4 py-2 transition"
          >
            <Plus className="w-4 h-4" />
            <span>{submitting ? "جاري الحفظ..." : "إضافة حقيقة"}</span>
          </button>
        </div>
      </form>

      {error && (
        <div className="rounded-2xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Facts list */}
      {loading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((n) => (
            <div key={n} className="h-16 rounded-2xl bg-white border border-slate-200 animate-pulse" />
          ))}
        </div>
      ) : facts.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center text-slate-500">
          لا توجد حقائق معتمدة مضافة بعد.
        </div>
      ) : (
        <ul className="space-y-3">
          {facts.map((fact) => (
            <li
              key={fact.id}
              className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3"
            >
              {editingId === fact.id ? (
                <div className="space-y-2.5">
                  <textarea
                    rows={2}
                    maxLength={MAX_FACT_CHARS}
                    value={editText}
                    onChange={(e) => setEditText(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                  />
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-500">
                      {editText.length} / {MAX_FACT_CHARS}
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void handleSaveEdit(fact.id)}
                        className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold px-3.5 py-1.5"
                      >
                        <Check className="w-3.5 h-3.5" />
                        <span>حفظ</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="inline-flex items-center gap-1 rounded-xl border border-slate-300 text-slate-700 text-xs font-semibold px-3 py-1.5"
                      >
                        <X className="w-3.5 h-3.5" />
                        <span>إلغاء</span>
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <p className="text-sm sm:text-base text-slate-800 leading-relaxed">
                    {fact.text}
                  </p>

                  <div className="flex items-center gap-2 shrink-0 self-end sm:self-center">
                    <button
                      type="button"
                      onClick={() => {
                        setEditingId(fact.id);
                        setEditText(fact.text);
                      }}
                      className="inline-flex items-center gap-1 rounded-xl border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Edit3 className="w-3.5 h-3.5" />
                      <span>تعديل</span>
                    </button>

                    {confirmDeactivateId === fact.id ? (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => void handleDeactivate(fact.id)}
                          className="rounded-xl bg-red-600 hover:bg-red-700 text-white px-3 py-1.5 text-xs font-bold"
                        >
                          تأكيد التعطيل
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeactivateId(null)}
                          className="rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs text-slate-600"
                        >
                          إلغاء
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmDeactivateId(fact.id)}
                        className="inline-flex items-center gap-1 rounded-xl border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
                      >
                        <PowerOff className="w-3.5 h-3.5" />
                        <span>تعطيل</span>
                      </button>
                    )}
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
