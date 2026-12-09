import { useRef, useState, type FormEvent } from "react";
import { Bot, Check, RotateCcw, Send, Sparkles, X } from "lucide-react";
import { ApiError, chatApi, eventsApi } from "../../api/client";
import type { ChatOut, ChatStatus, ChatTurn, EventIn } from "../../types/api";
import {
  formatDateArabic,
  formatDaysOfWeek,
  formatTimeArabic,
  RECURRENCE_LABELS,
} from "../../utils/time";
import { EventTypeBadge } from "../EventTypeBadge";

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

const STATUS_BADGE: Record<ChatStatus, { label: string; cls: string }> = {
  answered: { label: "إجابة من السجلات", cls: "bg-emerald-100 text-emerald-900" },
  no_info: { label: "لا توجد معلومة", cls: "bg-slate-200 text-slate-800" },
  refused: { label: "تنبيه طبي", cls: "bg-amber-100 text-amber-900" },
  clarify: { label: "يحتاج توضيح", cls: "bg-sky-100 text-sky-900" },
  proposal: { label: "اقتراح تذكير", cls: "bg-teal-100 text-teal-900" },
};

const QUICK_PROMPTS = [
  "إيه الأدوية اللي عليه النهارده؟",
  "هل أخد الدوا النهارده؟",
  "إيه أقرب موعد دكتور جاي؟",
  "فكّر المريض بدواء السكر النهارده الساعة 9 مساءً",
];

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
    <div className="bg-white rounded-2xl border border-slate-200 flex flex-col h-[72vh] min-h-[480px] overflow-hidden">
      {/* Header */}
      <div className="px-4 sm:px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/70">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-[#0f3d4c] text-amber-300 flex items-center justify-center">
            <Bot className="w-5 h-5" />
          </div>
          <div>
            <h2 className="font-extrabold text-sm sm:text-base text-[#0f3d4c]">
              المساعد الذكي لمقدم الرعاية
            </h2>
            <p className="text-xs text-slate-500">
              يجيب من السجلات المعتمدة فقط، ويمكنه اقتراح تذكير جديد قبل حفظه
            </p>
          </div>
        </div>

        {messages.length > 0 && (
          <button
            type="button"
            onClick={() => {
              setMessages([]);
              setError(null);
            }}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900 bg-white border border-slate-300 rounded-xl px-3 py-1.5"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>محادثة جديدة</span>
          </button>
        )}
      </div>

      {/* Messages area */}
      <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4 bg-[#faf8f5]/60">
        {messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center max-w-lg mx-auto space-y-4">
            <Sparkles className="w-10 h-10 text-[#0f3d4c]/60" />
            <div className="space-y-1">
              <p className="font-bold text-slate-800">
                اسأل عن المواعيد أو الأدوية أو الأشخاص المسجّلين
              </p>
              <p className="text-sm text-slate-500">
                أو اكتب طلبًا لإضافة تذكير جديد وسيعرض لك للموافقة قبل الحفظ.
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-2">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => void sendQuestion(prompt)}
                  className="text-xs sm:text-sm bg-white hover:bg-teal-50 border border-slate-200 hover:border-teal-300 text-slate-700 rounded-2xl px-3.5 py-2 transition"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            if (msg.role === "user") {
              return (
                <div key={msg.id} className="flex justify-start">
                  <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-[#0f3d4c] text-white px-4 py-3 text-sm sm:text-base leading-relaxed shadow-sm">
                    {msg.content}
                  </div>
                </div>
              );
            }

            const badge = msg.status ? STATUS_BADGE[msg.status] : null;
            return (
              <div key={msg.id} className="flex justify-end">
                <div className="max-w-[90%] sm:max-w-[80%] rounded-2xl rounded-tl-sm bg-white border border-slate-200 px-4 py-3.5 space-y-3 shadow-sm">
                  {badge && (
                    <span
                      className={`inline-block text-[11px] font-bold px-2.5 py-0.5 rounded-full ${badge.cls}`}
                    >
                      {badge.label}
                    </span>
                  )}

                  <p className="text-sm sm:text-base text-slate-800 whitespace-pre-line leading-relaxed">
                    {msg.content}
                  </p>

                  {msg.sources && msg.sources.length > 0 && (
                    <div className="pt-2 border-t border-slate-100 space-y-1">
                      <div className="text-xs font-bold text-slate-500">المصادر:</div>
                      <div className="flex flex-wrap gap-1.5">
                        {msg.sources.map((src) => (
                          <span
                            key={`${src.type}-${src.id}`}
                            className="text-xs bg-slate-100 text-slate-700 px-2.5 py-1 rounded-lg"
                          >
                            {src.label}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {msg.status === "proposal" && msg.proposedEvent && (
                    <div className="rounded-xl border border-teal-200 bg-teal-50/70 p-3.5 space-y-3">
                      <div className="flex items-center justify-between flex-wrap gap-2">
                        <EventTypeBadge type={msg.proposedEvent.type} />
                        <span className="text-xs font-semibold text-teal-900">
                          {RECURRENCE_LABELS[msg.proposedEvent.recurrence]}
                        </span>
                      </div>

                      <div className="text-sm space-y-1 text-slate-800">
                        <div>
                          <span className="font-bold">العنوان: </span>
                          {msg.proposedEvent.title}
                        </div>
                        <div>
                          <span className="font-bold">رسالة المريض: </span>
                          {msg.proposedEvent.message}
                        </div>
                        <div>
                          <span className="font-bold">الموعد: </span>
                          {formatDateArabic(msg.proposedEvent.start_date)} —{" "}
                          {formatTimeArabic(msg.proposedEvent.time_of_day)}
                        </div>
                        {msg.proposedEvent.days_of_week && (
                          <div>
                            <span className="font-bold">الأيام: </span>
                            {formatDaysOfWeek(msg.proposedEvent.days_of_week)}
                          </div>
                        )}
                      </div>

                      {msg.proposalError && (
                        <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-2.5 py-1.5">
                          {msg.proposalError}
                        </div>
                      )}

                      {msg.proposalState === "pending" && (
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              void confirmProposal(msg.id, msg.proposedEvent!)
                            }
                            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs sm:text-sm font-bold px-4 py-2"
                          >
                            <Check className="w-4 h-4" />
                            <span>تأكيد الإضافة</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => cancelProposal(msg.id)}
                            className="inline-flex items-center gap-1.5 rounded-xl bg-white border border-slate-300 text-slate-700 hover:bg-slate-50 text-xs sm:text-sm font-semibold px-3.5 py-2"
                          >
                            <X className="w-4 h-4" />
                            <span>إلغاء</span>
                          </button>
                        </div>
                      )}

                      {msg.proposalState === "confirmed" && (
                        <div className="text-xs sm:text-sm font-bold text-emerald-800">
                          ✓ تمت إضافة التذكير وحفظه (رقم #{msg.savedEventId})
                        </div>
                      )}

                      {msg.proposalState === "cancelled" && (
                        <div className="text-xs text-slate-500">
                          تم إلغاء الاقتراح ولم يتم حفظ أي شيء.
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}

        {sending && (
          <div className="flex justify-end">
            <div className="rounded-2xl bg-white border border-slate-200 px-4 py-3 text-sm text-slate-500 animate-pulse">
              جاري البحث في السجلات...
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="px-4 py-2 bg-red-50 border-t border-red-200 text-xs sm:text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Input form */}
      <form
        onSubmit={handleSubmit}
        className="p-3 sm:p-4 border-t border-slate-200 bg-white flex items-center gap-2.5"
      >
        <input
          type="text"
          maxLength={1000}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="اكتب سؤالك أو اطلب إضافة تذكير..."
          className="flex-1 rounded-xl border border-slate-300 px-4 py-2.5 text-sm sm:text-base focus:outline-none focus:ring-2 focus:ring-[#0f3d4c]"
        />
        <button
          type="submit"
          disabled={sending || !question.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-[#0f3d4c] hover:bg-[#145063] disabled:opacity-50 text-white font-bold px-4 py-2.5 text-sm transition"
        >
          <Send className="w-4 h-4" />
          <span>إرسال</span>
        </button>
      </form>
    </div>
  );
}
