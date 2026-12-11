/* Rekindle's shared building blocks. Every screen is made of these, so spacing,
   radius, colour and focus behave the same everywhere. */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from "react";
import { AlertTriangle, Check, CheckCircle2, Copy, Info, Loader2, X, XCircle } from "lucide-react";

type Icon = typeof Check;

/* ------------------------------------------------------------------ Button */

type ButtonVariant = "primary" | "ember" | "soft" | "outline" | "ghost" | "danger" | "dangerSoft" | "success";
type ButtonSize = "sm" | "md" | "lg";

const BUTTON_VARIANT: Record<ButtonVariant, string> = {
  primary: "bg-ink-900 text-white hover:bg-ink-800 shadow-sm",
  ember: "bg-ember-500 text-ink-950 hover:bg-ember-400 shadow-sm",
  soft: "bg-ink-50 text-ink-900 hover:bg-ink-100",
  outline: "bg-white text-ink-900 border-[1.5px] border-line-2 hover:border-ink-300 hover:bg-ink-50",
  ghost: "text-ink-800 hover:bg-ink-50",
  danger: "bg-clay-600 text-white hover:bg-clay-700 shadow-sm",
  dangerSoft: "bg-clay-50 text-clay-700 hover:bg-clay-100",
  success: "bg-sage-600 text-white hover:bg-sage-700 shadow-sm",
};

const BUTTON_SIZE: Record<ButtonSize, string> = {
  sm: "h-9 px-3 text-[13px] gap-1.5 rounded-xl",
  md: "h-11 px-4 text-sm gap-2 rounded-2xl",
  lg: "h-13 px-6 text-base gap-2.5 rounded-2xl",
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: Icon;
  loading?: boolean;
}

export function buttonClass(variant: ButtonVariant = "primary", size: ButtonSize = "md", extra = "") {
  return `inline-flex items-center justify-center font-semibold whitespace-nowrap select-none transition active:scale-[0.98] disabled:opacity-50 disabled:pointer-events-none ${BUTTON_VARIANT[variant]} ${BUTTON_SIZE[size]} ${extra}`;
}

export function Button({
  variant = "primary",
  size = "md",
  icon: IconCmp,
  loading = false,
  className = "",
  children,
  disabled,
  type = "button",
  ...rest
}: ButtonProps) {
  const iconSize = size === "lg" ? "w-5 h-5" : "w-4 h-4";
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={buttonClass(variant, size, className)}
      {...rest}
    >
      {loading ? (
        <Loader2 className={`${iconSize} animate-spin`} aria-hidden />
      ) : (
        IconCmp && <IconCmp className={iconSize} aria-hidden />
      )}
      {children && <span>{children}</span>}
    </button>
  );
}

export function IconButton({
  icon: IconCmp,
  label,
  className = "",
  spin = false,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { icon: Icon; label: string; spin?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex items-center justify-center w-10 h-10 rounded-xl text-ink-800 hover:bg-ink-50 transition disabled:opacity-50 ${className}`}
      {...rest}
    >
      <IconCmp className={`w-[18px] h-[18px] ${spin ? "animate-spin" : ""}`} aria-hidden />
    </button>
  );
}

/* -------------------------------------------------------------------- Card */

export function Card({
  children,
  className = "",
  as: Tag = "section",
}: {
  children: ReactNode;
  className?: string;
  as?: "section" | "div" | "li" | "form" | "article";
}) {
  return (
    <Tag className={`bg-white rounded-3xl border border-line shadow-card ${className}`}>
      {children}
    </Tag>
  );
}

export function SectionTitle({
  icon: IconCmp,
  title,
  hint,
  action,
}: {
  icon?: Icon;
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-3 flex-wrap">
      <div className="flex items-center gap-3 min-w-0">
        {IconCmp && (
          <span className="shrink-0 w-10 h-10 rounded-2xl bg-ink-50 text-ink-800 inline-flex items-center justify-center">
            <IconCmp className="w-5 h-5" aria-hidden />
          </span>
        )}
        <div className="min-w-0">
          <h2 className="text-lg font-bold text-ink-900 leading-snug">{title}</h2>
          {hint && <p className="text-sm text-muted mt-0.5 leading-relaxed">{hint}</p>}
        </div>
      </div>
      {action && <div className="flex items-center gap-2 flex-wrap">{action}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------- Badge */

export type Tone = "neutral" | "ink" | "ember" | "sage" | "sky" | "clay";

const TONE_SOFT: Record<Tone, string> = {
  neutral: "bg-paper-2 text-text",
  ink: "bg-ink-50 text-ink-900",
  ember: "bg-ember-100 text-ember-700",
  sage: "bg-sage-100 text-sage-800",
  sky: "bg-sky-100 text-sky-800",
  clay: "bg-clay-100 text-clay-800",
};

export function Badge({
  tone = "neutral",
  icon: IconCmp,
  children,
  className = "",
}: {
  tone?: Tone;
  icon?: Icon;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold whitespace-nowrap ${TONE_SOFT[tone]} ${className}`}
    >
      {IconCmp && <IconCmp className="w-3.5 h-3.5" aria-hidden />}
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------- Alert */

const ALERT: Record<"info" | "success" | "warning" | "error", { cls: string; icon: Icon }> = {
  info: { cls: "bg-sky-50 border-sky-100 text-sky-800", icon: Info },
  success: { cls: "bg-sage-50 border-sage-100 text-sage-800", icon: CheckCircle2 },
  warning: { cls: "bg-ember-50 border-ember-100 text-ember-700", icon: AlertTriangle },
  error: { cls: "bg-clay-50 border-clay-100 text-clay-800", icon: XCircle },
};

export function Alert({
  tone = "info",
  children,
  action,
  className = "",
}: {
  tone?: keyof typeof ALERT;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  const { cls, icon: IconCmp } = ALERT[tone];
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm leading-relaxed animate-fade ${cls} ${className}`}
    >
      <IconCmp className="w-5 h-5 shrink-0 mt-0.5" aria-hidden />
      <div className="flex-1 min-w-0">{children}</div>
      {action}
    </div>
  );
}

/* ------------------------------------------------------------------- Field */

export function Field({
  label,
  hint,
  children,
  className = "",
}: {
  label: string;
  hint?: string;
  children: (id: string) => ReactNode;
  className?: string;
}) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="block text-sm font-semibold text-ink-900 mb-1.5">
        {label}
      </label>
      {children(id)}
      {hint && <p className="mt-1.5 text-xs text-muted">{hint}</p>}
    </div>
  );
}

/** A row of mutually exclusive choices: easier to hit than a dropdown. */
export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
  size = "md",
}: {
  value: T;
  onChange: (value: T) => void;
  options: Array<{ value: T; label: string; icon?: Icon }>;
  label: string;
  size?: "sm" | "md";
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex flex-wrap gap-1 rounded-2xl bg-paper-2 p-1 max-w-full"
    >
      {options.map((opt) => {
        const active = opt.value === value;
        const IconCmp = opt.icon;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(opt.value)}
            className={`inline-flex items-center gap-1.5 rounded-xl font-semibold transition ${
              size === "sm" ? "h-8 px-3 text-[13px]" : "h-10 px-4 text-sm"
            } ${
              active
                ? "bg-white text-ink-900 shadow-sm ring-1 ring-line"
                : "text-muted hover:text-ink-900"
            }`}
          >
            {IconCmp && <IconCmp className="w-4 h-4" aria-hidden />}
            <span>{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}

/* --------------------------------------------------------- Empty, Skeleton */

export function EmptyState({
  icon: IconCmp,
  title,
  text,
  action,
}: {
  icon: Icon;
  title: string;
  text?: string;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-3xl border-2 border-dashed border-line-2 bg-white/60 px-6 py-12 text-center animate-fade">
      <span className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-ember-50 text-ember-600 inline-flex items-center justify-center">
        <IconCmp className="w-7 h-7" aria-hidden />
      </span>
      <p className="font-display text-lg font-bold text-ink-900">{title}</p>
      {text && <p className="mt-1.5 text-sm text-muted max-w-md mx-auto leading-relaxed">{text}</p>}
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  );
}

export function Skeleton({ className = "h-20" }: { className?: string }) {
  return <div className={`rounded-3xl bg-paper-2 animate-pulse ${className}`} aria-hidden />;
}

export function SkeletonList({ count = 3, className = "h-20" }: { count?: number; className?: string }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="جاري التحميل">
      {Array.from({ length: count }, (_, i) => (
        <Skeleton key={i} className={className} />
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------- Modal */

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const titleId = useId();
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    // Move focus into the dialog (first field, else the panel itself)
    const first = panelRef.current?.querySelector<HTMLElement>("input, select, textarea");
    (first ?? panelRef.current)?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
      previous?.focus?.();
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center sm:p-6">
      <div
        className="absolute inset-0 bg-ink-950/55 backdrop-blur-[2px] animate-fade"
        onClick={onClose}
        aria-hidden
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={`relative w-full ${wide ? "sm:max-w-3xl" : "sm:max-w-xl"} max-h-[92dvh] flex flex-col bg-white rounded-t-[2rem] sm:rounded-[2rem] shadow-lift animate-sheet outline-none`}
      >
        <div className="flex items-center justify-between gap-3 px-5 sm:px-7 pt-5 pb-3">
          <h2 id={titleId} className="text-xl font-bold text-ink-900">
            {title}
          </h2>
          <IconButton icon={X} label="إغلاق" onClick={onClose} />
        </div>
        <div className="flex-1 overflow-y-auto px-5 sm:px-7 pb-5">{children}</div>
        {footer && (
          <div className="flex items-center justify-end gap-2 flex-wrap px-5 sm:px-7 py-4 border-t border-line bg-paper/60 rounded-b-[2rem]">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------- Two-step confirm */

/** A destructive button that asks once more in place, so nothing is deleted by a slip. */
export function ConfirmButton({
  label,
  confirmLabel,
  icon,
  variant = "dangerSoft",
  confirmVariant = "danger",
  onConfirm,
}: {
  label: string;
  confirmLabel: string;
  icon?: Icon;
  variant?: ButtonVariant;
  confirmVariant?: ButtonVariant;
  onConfirm: () => Promise<void> | void;
}) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!asking) return;
    const id = window.setTimeout(() => setAsking(false), 6000);
    return () => window.clearTimeout(id);
  }, [asking]);

  if (!asking) {
    return (
      <Button variant={variant} size="sm" icon={icon} onClick={() => setAsking(true)}>
        {label}
      </Button>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 animate-fade">
      <Button
        variant={confirmVariant}
        size="sm"
        loading={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await onConfirm();
          } finally {
            setBusy(false);
            setAsking(false);
          }
        }}
      >
        {confirmLabel}
      </Button>
      <Button variant="ghost" size="sm" onClick={() => setAsking(false)}>
        إلغاء
      </Button>
    </span>
  );
}

/* -------------------------------------------------------------- Copy field */

export function CopyField({ value, label, tone = "ink" }: { value: string; label: string; tone?: "ink" | "ember" }) {
  const [copied, setCopied] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      inputRef.current?.select();
      document.execCommand?.("copy");
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="flex items-stretch gap-2">
      <input
        ref={inputRef}
        type="text"
        readOnly
        dir="ltr"
        aria-label={label}
        value={value}
        onFocus={(e) => e.currentTarget.select()}
        className="field !py-2 !text-[13px] font-mono text-ink-800 text-left"
      />
      <Button
        variant={copied ? "success" : tone === "ember" ? "ember" : "primary"}
        size="md"
        icon={copied ? Check : Copy}
        onClick={() => void copy()}
        className="shrink-0"
      >
        {copied ? "تم النسخ" : "نسخ"}
      </Button>
    </div>
  );
}

/* ------------------------------------------------------------------ Toasts */

interface Toast {
  id: number;
  tone: "success" | "error" | "info";
  text: string;
}

const ToastContext = createContext<(text: string, tone?: Toast["tone"]) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(1);

  const push = useCallback((text: string, tone: Toast["tone"] = "success") => {
    const id = nextId.current++;
    setToasts((prev) => [...prev.slice(-2), { id, tone, text }]);
    window.setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 3800);
  }, []);

  return (
    <ToastContext.Provider value={push}>
      {children}
      <div
        className="fixed z-[60] bottom-24 lg:bottom-6 inset-x-0 flex flex-col items-center gap-2 px-4 pointer-events-none"
        aria-live="polite"
      >
        {toasts.map((t) => {
          const IconCmp = t.tone === "success" ? CheckCircle2 : t.tone === "error" ? XCircle : Info;
          return (
            <div
              key={t.id}
              className="pointer-events-auto flex items-center gap-2.5 rounded-2xl bg-ink-950 text-white pl-5 pr-4 py-3 text-sm font-medium shadow-lift animate-pop max-w-md"
            >
              <IconCmp
                className={`w-5 h-5 shrink-0 ${
                  t.tone === "success" ? "text-sage-500" : t.tone === "error" ? "text-clay-600" : "text-ember-400"
                }`}
                aria-hidden
              />
              <span>{t.text}</span>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}

/* ------------------------------------------------------------------- Logo */

/** The Rekindle mark: a head in profile with a flame where memory lives. */
export function Flame({ className = "w-8 h-8" }: { className?: string }) {
  return (
    <svg viewBox="6 4 54 58" className={className} fill="none" aria-hidden>
      <path d="M30 8c12 0 20 9 20 20 0 1.400-.1 2.700-.4 4l5.600 8.300c.6 1-.1 2.200-1.200 2.200H50v5c0 3-2.200 5-5 5h-5v5.500H20V47.500C14 43.500 10 36.500 10 28 10 17 18 8 30 8Z" fill="#FFF6EA" />
      <g transform="translate(19 12.500) scale(0.460)">
        <path
          d="M26 4C28 16 42 22 42 40c0 12-8 20-18 20S6 52 6 41c0-8 4-13 8-18 1 5 3 7 6 8-1-10 1-20 6-27Z"
          fill="url(#rk-flame)"
          className="animate-flicker"
          style={{ transformBox: "fill-box", transformOrigin: "50% 100%" }}
        />
      </g>
      <defs>
        <linearGradient id="rk-flame" x1="24" y1="4" x2="24" y2="60" gradientUnits="userSpaceOnUse">
          <stop stopColor="#FFD08A" />
          <stop offset="1" stopColor="#E8702A" />
        </linearGradient>
      </defs>
    </svg>
  );
}

export function Wordmark({ light = false, sub }: { light?: boolean; sub?: string }) {
  return (
    <div className="flex items-center gap-3">
      <span
        className={`w-11 h-11 rounded-2xl inline-flex items-center justify-center ${
          light ? "bg-white/10 ring-1 ring-white/15" : "bg-ink-900"
        }`}
      >
        <Flame className="w-8 h-8" />
      </span>
      <div className="leading-tight">
        <div
          dir="ltr"
          className={`font-display text-xl font-bold tracking-tight ${light ? "text-white" : "text-ink-900"}`}
        >
          Rekindle
        </div>
        {sub && <div className={`text-xs ${light ? "text-ink-100/80" : "text-muted"}`}>{sub}</div>}
      </div>
    </div>
  );
}
