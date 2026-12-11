import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  CalendarDays,
  CalendarRange,
  Clock,
  Eye,
  HeartHandshake,
  ListChecks,
  Pencil,
  Pill,
  Plus,
  Repeat,
  Search,
  Trash2,
} from "lucide-react";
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
import { EventTypeIcon, EventTypeTile } from "../EventTypeBadge";
import {
  Alert,
  Badge,
  Button,
  Card,
  ConfirmButton,
  EmptyState,
  Field,
  Modal,
  Segmented,
  SkeletonList,
  useToast,
} from "../ui";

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
  const [query, setQuery] = useState("");
  const toast = useToast();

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
      toast(editingId !== null ? "تم حفظ التعديلات" : "تمت إضافة التذكير");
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
      toast("تم حذف التذكير");
      await loadEvents();
      onEventsChanged?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "تعذّر حذف التذكير.");
    }
  };

  const q = query.trim();
  const visibleEvents = events
    .filter((e) => filterType === "all" || e.type === filterType)
    .filter((e) => !q || e.title.includes(q) || e.message.includes(q))
    .sort((a, b) => a.time_of_day.localeCompare(b.time_of_day));
  const countOf = (t: EventType) => events.filter((e) => e.type === t).length;

  return (
    <div className="space-y-5">
      {/* Toolbar */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <Segmented
          label="تصفية حسب النوع"
          value={filterType}
          onChange={setFilterType}
          options={[
            { value: "all", label: `الكل ${events.length}` },
            { value: "medication", label: `الأدوية ${countOf("medication")}`, icon: Pill },
            { value: "appointment", label: `المواعيد ${countOf("appointment")}`, icon: CalendarDays },
            { value: "activity", label: `الأنشطة ${countOf("activity")}`, icon: HeartHandshake },
          ]}
        />
        <div className="flex items-center gap-2">
          <div className="relative flex-1 lg:w-56">
            <Search className="absolute right-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-muted pointer-events-none" aria-hidden />
            <input
              type="search"
              aria-label="بحث في التذكيرات"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="بحث…"
              className="field !pr-10"
            />
          </div>
          <Button icon={Plus} onClick={openCreate} className="shrink-0">
            تذكير جديد
          </Button>
        </div>
      </div>

      {error && <Alert tone="error">{error}</Alert>}

      {/* Add / Edit form, in a sheet */}
      <Modal
        open={showForm}
        onClose={() => setShowForm(false)}
        title={editingId !== null ? "تعديل التذكير" : "تذكير جديد"}
        wide
        footer={
          <>
            <Button variant="ghost" onClick={() => setShowForm(false)}>
              إلغاء
            </Button>
            <Button type="submit" form="event-form" loading={saving}>
              {editingId !== null ? "حفظ التعديلات" : "إضافة التذكير"}
            </Button>
          </>
        }
      >
        <form id="event-form" onSubmit={handleSubmit} className="space-y-5">
          {formError && <Alert tone="error">{formError}</Alert>}

          <div>
            <div className="text-sm font-semibold text-ink-900 mb-1.5">النوع</div>
            <Segmented
              label="نوع التذكير"
              value={form.type}
              onChange={(type) => setForm((p) => ({ ...p, type }))}
              options={[
                { value: "medication", label: "دواء", icon: Pill },
                { value: "appointment", label: "موعد طبي", icon: CalendarDays },
                { value: "activity", label: "نشاط", icon: HeartHandshake },
              ]}
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="العنوان" hint="يظهر لك في اللوحة وفي إجابات المساعد">
              {(id) => (
                <input
                  id={id}
                  type="text"
                  required
                  maxLength={100}
                  value={form.title}
                  onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
                  placeholder="مثال: دواء الضغط"
                  className="field"
                />
              )}
            </Field>
            <Field label="النص الذي يظهر للمريض" hint="جملة قصيرة وواضحة">
              {(id) => (
                <input
                  id={id}
                  type="text"
                  required
                  maxLength={200}
                  value={form.message}
                  onChange={(e) => setForm((p) => ({ ...p, message: e.target.value }))}
                  placeholder="مثال: وقت دواء الضغط"
                  className="field"
                />
              )}
            </Field>
          </div>

          <div>
            <div className="text-sm font-semibold text-ink-900 mb-1.5">التكرار</div>
            <Segmented
              label="التكرار"
              value={form.recurrence}
              onChange={(recurrence) => setForm((p) => ({ ...p, recurrence }))}
              options={[
                { value: "none", label: "مرة واحدة" },
                { value: "daily", label: "يوميًا" },
                { value: "weekly", label: "أسبوعيًا" },
              ]}
            />
          </div>

          {form.recurrence === "weekly" && (
            <div className="animate-fade">
              <div className="text-sm font-semibold text-ink-900 mb-2">أيام الأسبوع</div>
              <div className="flex flex-wrap gap-2">
                {WEEKDAYS_AR.map((day) => {
                  const active = form.selectedDays.includes(day.value);
                  return (
                    <button
                      key={day.value}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleDay(day.value)}
                      className={`h-10 px-4 rounded-full text-sm font-semibold border-[1.5px] transition ${
                        active
                          ? "bg-ink-900 text-white border-ink-900"
                          : "bg-white text-ink-900 border-line-2 hover:border-ink-300"
                      }`}
                    >
                      {day.label}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Field label={form.recurrence === "none" ? "التاريخ" : "تاريخ البداية"}>
              {(id) => (
                <input
                  id={id}
                  type="date"
                  required
                  value={form.start_date}
                  onChange={(e) => setForm((p) => ({ ...p, start_date: e.target.value }))}
                  className="field"
                />
              )}
            </Field>
            <Field label="الوقت" hint="بتوقيت القاهرة">
              {(id) => (
                <input
                  id={id}
                  type="time"
                  required
                  value={form.time_of_day}
                  onChange={(e) => setForm((p) => ({ ...p, time_of_day: e.target.value }))}
                  className="field"
                />
              )}
            </Field>
            {form.recurrence !== "none" && (
              <Field label="تاريخ الانتهاء" hint="اختياري">
                {(id) => (
                  <input
                    id={id}
                    type="date"
                    value={form.end_date}
                    onChange={(e) => setForm((p) => ({ ...p, end_date: e.target.value }))}
                    className="field"
                  />
                )}
              </Field>
            )}
          </div>

          {/* What the patient will see */}
          <div>
            <div className="flex items-center gap-1.5 text-sm font-semibold text-ink-900 mb-1.5">
              <Eye className="w-4 h-4" aria-hidden />
              <span>كما سيراه المريض</span>
            </div>
            <div className="sky-night rounded-3xl text-white text-center px-5 py-6">
              <span className="mx-auto w-14 h-14 rounded-full bg-gradient-to-b from-ember-300 to-ember-500 text-ink-950 inline-flex items-center justify-center">
                <EventTypeIcon type={form.type} className="w-7 h-7" />
              </span>
              <div className="mt-3 font-display text-2xl font-bold text-balance">
                {form.title.trim() || "العنوان"}
              </div>
              <div className="mt-1 text-ink-100 text-balance">
                {form.message.trim() || "النص الذي يظهر للمريض"}
              </div>
              <div className="mt-3 inline-flex items-center gap-1.5 text-sm text-ink-100/80 tabular-nums">
                <Clock className="w-4 h-4" aria-hidden />
                <span>{formatTimeArabic(form.time_of_day)}</span>
              </div>
            </div>
          </div>
        </form>
      </Modal>

      {/* Events list */}
      {loading ? (
        <SkeletonList count={3} className="h-28" />
      ) : events.length === 0 ? (
        <EmptyState
          icon={ListChecks}
          title="لا توجد تذكيرات بعد"
          text="أضف أول دواء أو موعد، وسيظهر للمريض في وقته مع زر «تم»."
          action={
            <Button icon={Plus} onClick={openCreate}>
              تذكير جديد
            </Button>
          }
        />
      ) : visibleEvents.length === 0 ? (
        <EmptyState icon={Search} title="لا توجد نتائج مطابقة" text="جرّب نوعًا آخر أو كلمة بحث مختلفة." />
      ) : (
        <div className="grid md:grid-cols-2 gap-4">
          {visibleEvents.map((ev) => (
            <Card key={ev.id} as="article" className="p-5 flex flex-col gap-4 hover:shadow-lift transition">
              <div className="flex items-start gap-4">
                <EventTypeTile type={ev.type} />
                <div className="flex-1 min-w-0">
                  <h3 className="font-bold text-ink-900 text-lg leading-snug">{ev.title}</h3>
                  <p className="text-sm text-muted leading-relaxed">{ev.message}</p>
                </div>
                <span className="font-display text-xl font-bold text-ink-900 tabular-nums whitespace-nowrap">
                  {formatTimeArabic(ev.time_of_day)}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="ink" icon={Repeat}>
                  {RECURRENCE_LABELS[ev.recurrence as Recurrence] ?? ev.recurrence}
                  {ev.recurrence === "weekly" && ev.days_of_week
                    ? ` · ${formatDaysOfWeek(ev.days_of_week)}`
                    : ""}
                </Badge>
                <Badge icon={CalendarRange}>
                  {ev.recurrence === "none" ? "" : "من "}
                  {formatDateArabic(ev.start_date)}
                  {ev.end_date ? ` إلى ${formatDateArabic(ev.end_date)}` : ""}
                </Badge>
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-line mt-auto">
                <Button variant="outline" size="sm" icon={Pencil} onClick={() => openEdit(ev)}>
                  تعديل
                </Button>
                <ConfirmButton
                  label="حذف"
                  confirmLabel="تأكيد الحذف"
                  icon={Trash2}
                  onConfirm={() => handleDelete(ev.id)}
                />
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
