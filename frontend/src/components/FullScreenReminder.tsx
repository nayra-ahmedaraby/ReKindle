import { useEffect, useState } from "react";
import { BellRing, Check, Clock } from "lucide-react";
import type { ActiveReminderOut } from "../types/api";
import { formatTimeArabic, getEventTypeMeta, parseCairoNaiveMs } from "../utils/time";
import { EventTypeIcon } from "./EventTypeBadge";

interface FullScreenReminderProps {
  reminder: ActiveReminderOut;
  onAcknowledge: (reminder: ActiveReminderOut) => Promise<void>;
  onExpired: () => void;
}

function playGentleChime() {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    const notes = [523.25, 659.25, 783.99];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.001, now + idx * 0.16);
      gain.gain.exponentialRampToValueAtTime(0.14, now + idx * 0.16 + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.16 + 0.55);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.16);
      osc.stop(now + idx * 0.16 + 0.6);
    });
  } catch {
    // Autoplay may be blocked by the browser before interaction
  }
}

export function FullScreenReminder({
  reminder,
  onAcknowledge,
  onExpired,
}: FullScreenReminderProps) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [secondsLeft, setSecondsLeft] = useState<number>(() =>
    Math.max(0, Math.round((parseCairoNaiveMs(reminder.expires_at) - Date.now()) / 1000))
  );

  useEffect(() => {
    playGentleChime();
  }, [reminder.event_id, reminder.due_at]);

  useEffect(() => {
    const updateCountdown = () => {
      const remaining = Math.max(
        0,
        Math.round((parseCairoNaiveMs(reminder.expires_at) - Date.now()) / 1000)
      );
      setSecondsLeft(remaining);
      if (remaining <= 0) {
        onExpired();
      }
    };

    updateCountdown();
    const timer = window.setInterval(updateCountdown, 1000);
    return () => window.clearInterval(timer);
  }, [reminder.expires_at, onExpired]);

  const meta = getEventTypeMeta(reminder.type);
  const mins = Math.floor(secondsLeft / 60);
  const secs = String(secondsLeft % 60).padStart(2, "0");

  const handleDone = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await onAcknowledge(reminder);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذّر تسجيل التأكيد، حاول مرة أخرى");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="active-reminder-title"
      className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#0c2d38] text-white p-6 sm:p-10 text-center"
    >
      <div className="w-full max-w-2xl flex flex-col items-center gap-6 sm:gap-8">
        <div className="inline-flex items-center gap-3 px-5 py-2.5 rounded-full bg-white/15 backdrop-blur-sm text-amber-200 text-lg sm:text-xl font-semibold">
          <BellRing className="w-6 h-6 animate-bounce" />
          <span>تذكير الآن • {meta.label}</span>
        </div>

        <div className="w-24 h-24 sm:w-28 sm:h-28 rounded-3xl bg-white/10 border border-white/20 flex items-center justify-center text-amber-300 shadow-2xl">
          <EventTypeIcon type={reminder.type} className="w-12 h-12 sm:w-14 sm:h-14" />
        </div>

        <div className="space-y-4">
          <h1
            id="active-reminder-title"
            className="text-4xl sm:text-6xl font-extrabold tracking-tight leading-tight"
          >
            {reminder.title}
          </h1>
          <p className="text-2xl sm:text-4xl text-teal-100 font-medium leading-relaxed">
            {reminder.message}
          </p>
        </div>

        <div className="flex items-center gap-2 text-lg sm:text-xl text-teal-200/90">
          <Clock className="w-5 h-5" />
          <span>الموعد: {formatTimeArabic(reminder.due_at)}</span>
        </div>

        {error && (
          <div className="bg-red-500/20 border border-red-300/40 text-red-100 px-5 py-3 rounded-2xl text-lg">
            {error}
          </div>
        )}

        <button
          type="button"
          onClick={handleDone}
          disabled={submitting}
          className="mt-2 w-full sm:w-auto min-w-[240px] inline-flex items-center justify-center gap-3 px-12 py-5 rounded-3xl bg-emerald-500 hover:bg-emerald-400 active:scale-[0.98] disabled:opacity-60 text-slate-950 text-3xl sm:text-4xl font-extrabold shadow-xl transition"
        >
          <Check className="w-9 h-9 stroke-[3]" />
          <span>{submitting ? "جاري الحفظ..." : "تم ✓"}</span>
        </button>

        <p className="text-sm sm:text-base text-teal-200/70">
          سيختفي التنبيه تلقائيًا بعد {mins}:{secs}
        </p>
      </div>
    </div>
  );
}
