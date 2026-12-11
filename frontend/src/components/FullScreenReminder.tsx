import { useEffect, useState } from "react";
import { BellRing, Check, Clock, Loader2 } from "lucide-react";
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
  const totalSeconds = Math.max(
    1,
    Math.round((parseCairoNaiveMs(reminder.expires_at) - parseCairoNaiveMs(reminder.due_at)) / 1000)
  );
  const remainingShare = Math.min(1, secondsLeft / totalSeconds);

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
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="active-reminder-title"
      aria-describedby="active-reminder-message"
      className="fixed inset-0 z-50 flex flex-col sky-night text-white overflow-y-auto animate-fade"
    >
      {/* Warm glow behind the icon: the one thing on screen that moves */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 h-[60%] bg-[radial-gradient(40rem_26rem_at_50%_30%,rgb(242_162_87/0.22),transparent_70%)]"
      />

      <div className="relative flex-1 flex flex-col items-center justify-center text-center px-6 py-10 sm:px-10">
        <div className="w-full max-w-2xl flex flex-col items-center gap-7 sm:gap-9 animate-rise">
          <div className="inline-flex items-center gap-2.5 px-5 py-2.5 rounded-full bg-white/10 ring-1 ring-white/15 text-ember-300 text-lg sm:text-xl font-semibold">
            <BellRing className="w-6 h-6" aria-hidden />
            <span>تذكير الآن · {meta.label}</span>
          </div>

          <div className="relative w-32 h-32 sm:w-40 sm:h-40 flex items-center justify-center">
            <span aria-hidden className="absolute inset-0 rounded-full bg-ember-400/40 animate-ring" />
            <span aria-hidden className="absolute inset-0 rounded-full bg-ember-400/30 animate-ring [animation-delay:0.8s]" />
            <span aria-hidden className="absolute inset-0 rounded-full bg-ember-400/20 animate-ring [animation-delay:1.6s]" />
            <span className="relative w-full h-full rounded-full bg-gradient-to-b from-ember-300 to-ember-500 text-ink-950 flex items-center justify-center shadow-[0_20px_60px_-10px_rgb(232_131_58/0.7)]">
              <EventTypeIcon type={reminder.type} className="w-16 h-16 sm:w-20 sm:h-20" />
            </span>
          </div>

          <div className="space-y-4">
            <h1
              id="active-reminder-title"
              className="text-5xl sm:text-7xl font-bold leading-[1.15] text-balance"
            >
              {reminder.title}
            </h1>
            <p
              id="active-reminder-message"
              className="text-2xl sm:text-4xl text-ink-100 font-medium leading-relaxed text-balance"
            >
              {reminder.message}
            </p>
          </div>

          <div className="inline-flex items-center gap-2.5 text-xl sm:text-2xl text-ink-100/90 tabular-nums">
            <Clock className="w-6 h-6" aria-hidden />
            <span>الموعد {formatTimeArabic(reminder.due_at)}</span>
          </div>

          {error && (
            <div role="alert" className="bg-clay-600/25 ring-1 ring-clay-100/40 text-clay-50 px-5 py-3 rounded-2xl text-lg">
              {error}
            </div>
          )}

          <button
            type="button"
            onClick={handleDone}
            disabled={submitting}
            autoFocus
            className="w-full sm:w-auto sm:min-w-[22rem] inline-flex items-center justify-center gap-4 px-12 py-6 sm:py-7 rounded-[2rem] bg-sage-500 hover:bg-sage-600 active:scale-[0.98] disabled:opacity-70 text-white text-4xl sm:text-5xl font-display font-bold shadow-[0_18px_50px_-12px_rgb(79_163_124/0.8)] transition focus-visible:outline-white"
          >
            {submitting ? (
              <Loader2 className="w-10 h-10 animate-spin" aria-hidden />
            ) : (
              <Check className="w-11 h-11 stroke-[3]" aria-hidden />
            )}
            <span>{submitting ? "لحظة…" : "تم"}</span>
          </button>
        </div>
      </div>

      {/* Time left: a bar that drains, with the exact time beside it */}
      <div className="relative px-6 pb-7 sm:px-10">
        <div className="max-w-2xl mx-auto flex items-center gap-4 text-ink-100/75 text-sm sm:text-base">
          <div className="flex-1 h-1.5 rounded-full bg-white/10 overflow-hidden" aria-hidden>
            <div
              className="h-full rounded-full bg-ember-400 transition-[width] duration-1000 ease-linear"
              style={{ width: `${remainingShare * 100}%` }}
            />
          </div>
          <span className="tabular-nums whitespace-nowrap">
            يختفي بعد {mins}:{secs}
          </span>
        </div>
      </div>
    </div>
  );
}
