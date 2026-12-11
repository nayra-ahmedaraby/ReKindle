import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  BookOpen,
  CalendarDays,
  Check,
  CheckCircle2,
  Clock,
  HelpCircle,
  MessagesSquare,
  Repeat,
  RotateCcw,
  SendHorizontal,
  ShieldAlert,
  Sparkles,
  UserRound,
  Users,
  X,
} from "lucide-react";
import { ApiError, chatApi, eventsApi } from "../../api/client";
import type { ChatOut, ChatStatus, ChatTurn, EventIn } from "../../types/api";
import {
  formatDateArabic,
  formatDaysOfWeek,
  formatTimeArabic,
  RECURRENCE_LABELS,
} from "../../utils/time";
import { EventTypeTile } from "../EventTypeBadge";
import { Alert, Badge, Button, Flame, type Tone } from "../ui";

interface UiMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  status?: ChatStatus;
  sources?: ChatOut["sources"];
  proposedEvent?: EventIn | null;
  proposalState?: "pending" | "confirmed" | "cancelled";
  savedEventId?: number;
  proposalError?: string;
}

const STATUS_BADGE: Record<ChatStatus, { label: string; tone: Tone; icon: typeof Check }> = {
  answered: { label: "من السجلات", tone: "sage", icon: CheckCircle2 },
  no_info: { label: "لا توجد معلومة", tone: "neutral", icon: HelpCircle },
  refused: { label: "تنبيه طبي", tone: "ember", icon: ShieldAlert },
  clarify: { label: "يحتاج توضيح", tone: "sky", icon: HelpCircle },
  proposal: { label: "اقتراح تذكير", tone: "ink", icon: Sparkles },
};

const SOURCE_ICON = { event: CalendarDays, fact: BookOpen, person: Users, patient: UserRound } as const;

const QUICK_PROMPTS = [
  { text: "إيه الأدوية اللي عليه النهارده؟", icon: CalendarDays },
  { text: "هل أخد الدوا النهارده؟", icon: CheckCircle2 },
  { text: "إيه أقرب موعد دكتور جاي؟", icon: Clock },
  { text: "فكّر المريض بدواء السكر النهارده الساعة 9 مساءً", icon: Sparkles },
];

function AssistantAvatar() {
  return (
    <span className="shrink-0 w-9 h-9 rounded-xl bg-ink-900 inline-flex items-center justify-center">
      <Flame className="w-6 h-6" />
    </span>
  );
}

export function ChatbotTab({
  onEventAdded,
}: {
  onEventAdded?: () => void;
}) {
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nextIdRef = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Keep the newest message in view
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  const sendQuestion = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || sending) return;

    setError(null);
    const userMsg: UiMessage = {
      id: nextIdRef.current++,
      role: "user",
      content: trimmed,
    };

    const historyTurns: ChatTurn[] = messages.slice(-8).map((m) => ({
      role: m.role,
      content: m.content.slice(0, 2000),
      status: m.role === "assistant" ? (m.status ?? null) : null,
    }));

    const lastAssistant = [...messages]
      .reverse()
      .find((m) => m.role === "assistant");
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    const previousQuestion =
      lastAssistant?.status === "clarify" && lastUser ? lastUser.content : null;

    setMessages((prev) => [...prev, userMsg]);
    setQuestion("");
    setSending(true);

    try {
      const res = await chatApi.ask({
        question: trimmed,
        history: historyTurns,
        previous_question: previousQuestion,
      });

      const assistantMsg: UiMessage = {
        id: nextIdRef.current++,
        role: "assistant",
        content: res.answer,
        status: res.status,
        sources: res.sources,
        proposedEvent: res.proposed_event,
        proposalState: res.status === "proposal" ? "pending" : undefined,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          setError("تم الوصول لحد الطلبات المؤقت للنموذج الذكي، حاول بعد دقيقة.");
        } else if (err.status === 503) {
          setError("مفتاح الذكاء الاصطناعي غير مضاف في الخادم (LLM_API_KEY).");
        } else {
          setError(err.message);
        }
      } else {
        setError("تعذّر الاتصال بالمساعد الذكي.");
      }
    } finally {
      setSending(false);
      inputRef.current?.focus();
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendQuestion(question);
  };

  const confirmProposal = async (msgId: number, event: EventIn) => {
    setMessages((prev) =>
      prev.map((m) => (m.id === msgId ? { ...m, proposalError: undefined } : m))
    );
    try {
      const saved = await eventsApi.create(event);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId
            ? { ...m, proposalState: "confirmed", savedEventId: saved.id }
            : m
        )
      );
      onEventAdded?.();
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId
            ? {
                ...m,
                proposalError:
                  err instanceof ApiError ? err.message : "تعذّر حفظ التذكير.",
              }
            : m
        )
      );
    }
  };

  const cancelProposal = (msgId: number) => {
    setMessages((prev) =>
      prev.map((m) =>
        m.id === msgId ? { ...m, proposalState: "cancelled" } : m
      )
    );
  };

  return (
    <div className="bg-white rounded-[2rem] border border-line shadow-card flex flex-col h-[calc(100dvh-11.5rem)] lg:h-[calc(100dvh-12.5rem)] min-h-[30rem] overflow-hidden">
      {/* Header */}
      <div className="px-4 sm:px-6 py-3.5 border-b border-line flex items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <AssistantAvatar />
          <div className="min-w-0">
            <h2 className="font-bold text-ink-900 leading-tight">مساعد Rekindle</h2>
            <p className="text-xs text-muted truncate">
              يجيب من السجلات المعتمدة فقط، ولا يحفظ أي تذكير قبل موافقتك
            </p>
          </div>
        </div>

        {messages.length > 0 && (
          <Button
            variant="soft"
            size="sm"
            icon={RotateCcw}
            onClick={() => {
              setMessages([]);
              setError(null);
            }}
          >
            محادثة جديدة
          </Button>
        )}
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-5 space-y-5 bg-paper/50" aria-live="polite">
        {messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center max-w-xl mx-auto gap-6 animate-rise">
            <span className="w-16 h-16 rounded-3xl bg-ink-900 inline-flex items-center justify-center shadow-lift">
              <Flame className="w-11 h-11" />
            </span>
            <div className="space-y-1.5">
              <p className="font-display text-2xl font-bold text-ink-900">أقدر أساعدك في إيه؟</p>
              <p className="text-muted leading-relaxed">
                اسأل عن المواعيد، الأدوية أو الأشخاص المسجّلين، أو اطلب تذكيرًا جديدًا بكلامك العادي.
              </p>
            </div>
            <div className="grid sm:grid-cols-2 gap-2.5 w-full">
              {QUICK_PROMPTS.map(({ text, icon: Icon }) => (
                <button
                  key={text}
                  type="button"
                  onClick={() => void sendQuestion(text)}
                  className="group text-right flex items-center gap-3 bg-white hover:bg-ink-50 border border-line hover:border-ink-300 rounded-2xl px-4 py-3 text-sm text-ink-900 transition"
                >
                  <span className="shrink-0 w-8 h-8 rounded-xl bg-ember-50 text-ember-600 inline-flex items-center justify-center">
                    <Icon className="w-4 h-4" aria-hidden />
                  </span>
                  <span className="leading-relaxed">{text}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            if (msg.role === "user") {
              return (
                <div key={msg.id} className="flex justify-start animate-rise">
                  <div className="max-w-[85%] sm:max-w-[70%] rounded-3xl rounded-tr-lg bg-ink-900 text-white px-5 py-3 leading-relaxed whitespace-pre-line shadow-card">
                    {msg.content}
                  </div>
                </div>
              );
            }

            const badge = msg.status ? STATUS_BADGE[msg.status] : null;
            return (
              <div key={msg.id} className="flex justify-end items-start gap-2.5 animate-rise">
                <div className="max-w-[88%] sm:max-w-[75%] rounded-3xl rounded-tl-lg bg-white border border-line px-5 py-4 space-y-3 shadow-card">
                  {badge && (
                    <Badge tone={badge.tone} icon={badge.icon}>
                      {badge.label}
                    </Badge>
                  )}

                  <p className="text-ink-900 whitespace-pre-line leading-relaxed">{msg.content}</p>

                  {msg.sources && msg.sources.length > 0 && (
                    <div className="pt-3 border-t border-line">
                      <div className="text-xs font-semibold text-muted mb-1.5">المصادر</div>
                      <div className="flex flex-wrap gap-1.5">
                        {msg.sources.map((src) => {
                          const Icon = SOURCE_ICON[src.type] ?? BookOpen;
                          return (
                            <span
                              key={`${src.type}-${src.id}`}
                              className="inline-flex items-center gap-1.5 text-xs bg-paper-2 text-ink-900 px-2.5 py-1.5 rounded-xl"
                            >
                              <Icon className="w-3.5 h-3.5 text-ink-700" aria-hidden />
                              <span>{src.label}</span>
                            </span>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {msg.status === "proposal" && msg.proposedEvent && (
                    <div
                      className={`rounded-2xl border p-4 space-y-3 ${
                        msg.proposalState === "confirmed"
                          ? "bg-sage-50 border-sage-100"
                          : msg.proposalState === "cancelled"
                            ? "bg-paper border-line opacity-70"
                            : "bg-ember-50 border-ember-100"
                      }`}
                    >
                      <div className="flex items-start gap-3.5">
                        <EventTypeTile type={msg.proposedEvent.type} />
                        <div className="flex-1 min-w-0">
                          <div className="font-bold text-ink-900 text-lg leading-snug">
                            {msg.proposedEvent.title}
                          </div>
                          <div className="text-sm text-muted">«{msg.proposedEvent.message}»</div>
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge tone="ink" icon={Clock}>
                          {formatDateArabic(msg.proposedEvent.start_date)} ·{" "}
                          {formatTimeArabic(msg.proposedEvent.time_of_day)}
                        </Badge>
                        <Badge tone="ink" icon={Repeat}>
                          {RECURRENCE_LABELS[msg.proposedEvent.recurrence]}
                          {msg.proposedEvent.days_of_week
                            ? ` · ${formatDaysOfWeek(msg.proposedEvent.days_of_week)}`
                            : ""}
                        </Badge>
                      </div>

                      {msg.proposalError && <Alert tone="error">{msg.proposalError}</Alert>}

                      {msg.proposalState === "pending" && (
                        <div className="flex items-center gap-2 pt-1">
                          <Button
                            variant="success"
                            icon={Check}
                            onClick={() => void confirmProposal(msg.id, msg.proposedEvent!)}
                          >
                            تأكيد الإضافة
                          </Button>
                          <Button variant="outline" icon={X} onClick={() => cancelProposal(msg.id)}>
                            إلغاء
                          </Button>
                        </div>
                      )}

                      {msg.proposalState === "confirmed" && (
                        <div className="flex items-center gap-2 text-sm font-semibold text-sage-800">
                          <CheckCircle2 className="w-5 h-5" aria-hidden />
                          <span>تمت إضافة التذكير (رقم #{msg.savedEventId})</span>
                        </div>
                      )}

                      {msg.proposalState === "cancelled" && (
                        <div className="text-sm text-muted">أُلغي الاقتراح ولم يُحفظ أي شيء.</div>
                      )}
                    </div>
                  )}
                </div>
                <AssistantAvatar />
              </div>
            );
          })
        )}

        {sending && (
          <div className="flex justify-end items-center gap-2.5 animate-fade" role="status" aria-label="المساعد يبحث في السجلات">
            <div className="rounded-3xl rounded-tl-lg bg-white border border-line px-5 py-4 flex items-center gap-1.5 shadow-card">
              {[0, 1, 2].map((i) => (
                <span
                  key={i}
                  className="w-2 h-2 rounded-full bg-ink-700 animate-dot"
                  style={{ animationDelay: `${i * 0.18}s` }}
                />
              ))}
            </div>
            <AssistantAvatar />
          </div>
        )}
        <div ref={endRef} />
      </div>

      {error && (
        <div className="px-4 sm:px-6 pt-3">
          <Alert tone="error">{error}</Alert>
        </div>
      )}

      {/* Composer */}
      <form onSubmit={handleSubmit} className="p-3 sm:p-4 border-t border-line bg-white">
        <div className="flex items-end gap-2 rounded-3xl border-[1.5px] border-line-2 focus-within:border-ink-700 focus-within:shadow-[0_0_0_4px_rgb(30_96_118/0.14)] bg-white pr-4 pl-2 py-2 transition">
          <MessagesSquare className="w-5 h-5 text-muted shrink-0 mb-2.5" aria-hidden />
          <textarea
            ref={inputRef}
            rows={1}
            maxLength={1000}
            aria-label="رسالتك للمساعد"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void sendQuestion(question);
              }
            }}
            placeholder="اكتب سؤالك أو اطلب إضافة تذكير…"
            className="flex-1 resize-none bg-transparent py-2 leading-relaxed max-h-32 focus:outline-none placeholder:text-[#94a0a6] [field-sizing:content]"
          />
          <button
            type="submit"
            disabled={sending || !question.trim()}
            aria-label="إرسال"
            className="shrink-0 w-11 h-11 rounded-2xl bg-ink-900 hover:bg-ink-800 disabled:opacity-40 text-white inline-flex items-center justify-center transition active:scale-95"
          >
            <SendHorizontal className="w-5 h-5 -scale-x-100" aria-hidden />
          </button>
        </div>
      </form>
    </div>
  );
}
