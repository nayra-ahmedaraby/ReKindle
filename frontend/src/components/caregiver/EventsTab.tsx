import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Edit3, Plus, Trash2, X } from "lucide-react";
import { ApiError, eventsApi } from "../../api/client";
import type { EventIn, EventOut, EventType, Recurrence } from "../../types/api";
import {
  formatDateArabic,
  formatDaysOfWeek,
  formatTimeArabic,
  getCairoTodayIso,
  RECURRENCE_LABELS,
  WEEKDAYS_AR,
} from "../../utils/time";
import { EventTypeBadge } from "../EventTypeBadge";

interface EventFormState {
  type: EventType;
  title: string;
  message: string;
  start_date: string;
  time_of_day: string;
  recurrence: Recurrence;
  selectedDays: number[];
  end_date: string;
}

function emptyForm(): EventFormState {
  return {
    type: "medication",
    title: "",
    message: "",
    start_date: getCairoTodayIso(),
    time_of_day: "20:00",
    recurrence: "daily",
    selectedDays: [],
    end_date: "",
  };
}

function formFromEvent(ev: EventOut): EventFormState {
  return {
    type: (ev.type as EventType) || "medication",
    title: ev.title,
    message: ev.message,
    start_date: ev.start_date,
    time_of_day: ev.time_of_day.slice(0, 5),
    recurrence: (ev.recurrence as Recurrence) || "none",
    selectedDays: ev.days_of_week
      ? ev.days_of_week
          .split(",")
          .map((d) => Number(d.trim()))
          .filter((n) => !Number.isNaN(n))
      : [],
    end_date: ev.end_date || "",
  };
}

export function EventsTab({
  onEventsChanged,
}: {
  onEventsChanged?: () => void;
}) {
  const [events, setEvents] = useState<EventOut[]>([]);
  const [filterType, setFilterType] = useState<"all" | EventType>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [editingId, setEditingId] = useState<number | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<EventFormState>(() => emptyForm());
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);

  const loadEvents = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await eventsApi.list();
      setEvents(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر تحميل الأحداث.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadEvents();
  }, [loadEvents]);

  const openCreate = () => {
    setEditingId(null);
    setForm(emptyForm());
    setFormError(null);
    setShowForm(true);
  };

  const openEdit = (ev: EventOut) => {
    setEditingId(ev.id);
    setForm(formFromEvent(ev));
    setFormError(null);
    setShowForm(true);
  };

  const toggleDay = (dayValue: number) => {
    setForm((prev) => {
      const exists = prev.selectedDays.includes(dayValue);
      return {
        ...prev,
        selectedDays: exists
          ? prev.selectedDays.filter((d) => d !== dayValue)
          : [...prev.selectedDays, dayValue],
      };
    });
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (form.recurrence === "weekly" && form.selectedDays.length === 0) {
      setFormError("اختر يومًا واحدًا على الأقل للتكرار الأسبوعي.");
      return;
    }
    if (form.end_date && form.end_date < form.start_date) {
      setFormError("تاريخ الانتهاء لا يمكن أن يكون قبل تاريخ البداية.");
      return;
    }

    const payload: EventIn = {
      type: form.type,
      title: form.title.trim(),
      message: form.message.trim(),
      start_date: form.start_date,
      time_of_day: form.time_of_day,
      recurrence: form.recurrence,
      days_of_week:
        form.recurrence === "weekly"
          ? [...form.selectedDays].sort((a, b) => a - b).join(",")
          : null,
      end_date: form.end_date.trim() ? form.end_date.trim() : null,
    };

    setSaving(true);
    try {
      if (editingId !== null) {
        await eventsApi.update(editingId, payload);
      } else {
        await eventsApi.create(payload);
      }
      setShowForm(false);
      await loadEvents();
      onEventsChanged?.();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "تعذّر حفظ التذكير.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await eventsApi.remove(id);
      setConfirmDeleteId(null);
      await loadEvents();
      onEventsChanged?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر حذف التذكير.");
    }
  };

  const visibleEvents =
    filterType === "all" ? events : events.filter((e) => e.type === filterType);

  return (
    <div className="space-y-5">
      {/* Toolbar */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              ["all", "الكل"],
              ["medication", "الأدوية"],
              ["appointment", "المواعيد"],
              ["activity", "الأنشطة"],
            ] as const
          ).map(([val, label]) => (
            <button
              key={val}
              type="button"
              onClick={() => setFilterType(val)}
              className={`px-3.5 py-1.5 rounded-xl text-sm font-semibold transition ${
                filterType === val
                  ? "bg-[#0f3d4c] text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={openCreate}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#0f3d4c] hover:bg-[#145063] text-white font-bold px-4 py-2.5 text-sm transition"
        >
          <Plus className="w-4 h-4" />
          <span>إضافة دواء أو موعد</span>
        </button>
      </div>

      {error && (
        <div className="rounded-2xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Add / Edit Form */}
      {showForm && (
        <form
          onSubmit={handleSubmit}
          className="bg-white rounded-2xl border-2 border-[#0f3d4c]/25 p-5 space-y-4 shadow-sm"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-extrabold text-[#0f3d4c]">
              {editingId !== null ? "تعديل التذكير" : "إضافة تذكير جديد"}
            </h3>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          {formError && (
            <div className="rounded-xl bg-red-50 border border-red-200 px-3.5 py-2.5 text-sm text-red-800">
              {formError}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-1">
                النوع
              </label>
              <select
                value={form.type}
                onChange={(e) =>
                  setForm((p) => ({ ...p, type: e.target.value as EventType }))
                }
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="medication">دواء</option>
                <option value="appointment">موعد طبي</option>
                <option value="activity">نشاط</option>
              </select>
            </div>

            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-1">
                التكرار
              </label>
              <select
                value={form.recurrence}
                onChange={(e) =>
                  setForm((p) => ({
                    ...p,
                    recurrence: e.target.value as Recurrence,
                  }))
                }
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="none">مرة واحدة</option>
                <option value="daily">يوميًا</option>
                <option value="weekly">أسبوعيًا</option>
              </select>
            </div>

            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-1">
                العنوان
              </label>
              <input
                type="text"
                required
                maxLength={100}
                value={form.title}
                onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
                placeholder="مثال: دواء الضغط"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-1">
                النص الذي يظهر للمريض
              </label>
              <input
                type="text"
                required
                maxLength={200}
                value={form.message}
                onChange={(e) =>
                  setForm((p) => ({ ...p, message: e.target.value }))
                }
                placeholder="مثال: وقت دواء الضغط"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-1">
                تاريخ البداية
              </label>
              <input
                type="date"
                required
                value={form.start_date}
                onChange={(e) =>
                  setForm((p) => ({ ...p, start_date: e.target.value }))
                }
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-1">
                الوقت (بتوقيت القاهرة)
              </label>
              <input
                type="time"
                required
                value={form.time_of_day}
                onChange={(e) =>
                  setForm((p) => ({ ...p, time_of_day: e.target.value }))
                }
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            {form.recurrence !== "none" && (
              <div>
                <label className="block text-sm font-semibold text-slate-700 mb-1">
                  تاريخ الانتهاء (اختياري)
                </label>
                <input
                  type="date"
                  value={form.end_date}
                  onChange={(e) =>
                    setForm((p) => ({ ...p, end_date: e.target.value }))
                  }
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            )}
          </div>

          {form.recurrence === "weekly" && (
            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-2">
                أيام الأسبوع
              </label>
              <div className="flex flex-wrap gap-2">
                {WEEKDAYS_AR.map((day) => {
                  const active = form.selectedDays.includes(day.value);
                  return (
                    <button
                      key={day.value}
                      type="button"
                      onClick={() => toggleDay(day.value)}
                      className={`px-3 py-1.5 rounded-xl text-sm font-semibold border transition ${
                        active
                          ? "bg-[#0f3d4c] text-white border-[#0f3d4c]"
                          : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
                      }`}
                    >
                      {day.label}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              إلغاء
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-xl bg-[#0f3d4c] hover:bg-[#145063] disabled:opacity-60 text-white px-5 py-2 text-sm font-bold"
            >
              {saving ? "جاري الحفظ..." : editingId !== null ? "حفظ التعديلات" : "إضافة"}
            </button>
          </div>
        </form>
      )}

      {/* Events List */}
      {loading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((n) => (
            <div key={n} className="h-24 rounded-2xl bg-white border border-slate-200 animate-pulse" />
          ))}
        </div>
      ) : visibleEvents.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center text-slate-500">
          لا توجد تذكيرات مطابقة حاليًا.
        </div>
      ) : (
        <div className="grid gap-3">
          {visibleEvents.map((ev) => (
            <div
              key={ev.id}
              className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
            >
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <EventTypeBadge type={ev.type} />
                  <h4 className="font-extrabold text-slate-900 text-base">
                    {ev.title}
                  </h4>
                  <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700">
                    {RECURRENCE_LABELS[ev.recurrence as Recurrence] ?? ev.recurrence}
                  </span>
                </div>

                <p className="text-sm text-slate-600">{ev.message}</p>

                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                  <span>الساعة: {formatTimeArabic(ev.time_of_day)}</span>
                  <span>من: {formatDateArabic(ev.start_date)}</span>
                  {ev.end_date && <span>إلى: {formatDateArabic(ev.end_date)}</span>}
                  {ev.recurrence === "weekly" && ev.days_of_week && (
                    <span>الأيام: {formatDaysOfWeek(ev.days_of_week)}</span>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-2 self-end sm:self-center">
                <button
                  type="button"
                  onClick={() => openEdit(ev)}
                  className="inline-flex items-center gap-1 rounded-xl border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <Edit3 className="w-3.5 h-3.5" />
                  <span>تعديل</span>
                </button>

                {confirmDeleteId === ev.id ? (
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => void handleDelete(ev.id)}
                      className="rounded-xl bg-red-600 hover:bg-red-700 text-white px-3 py-1.5 text-xs font-bold"
                    >
                      تأكيد الحذف
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(null)}
                      className="rounded-xl border border-slate-300 px-2.5 py-1.5 text-xs text-slate-600"
                    >
                      إلغاء
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setConfirmDeleteId(ev.id)}
                    className="inline-flex items-center gap-1 rounded-xl border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-100"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>حذف</span>
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
