import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowRight, BellRing, Eye, EyeOff, LogIn, MessagesSquare, ScanFace } from "lucide-react";
import { ApiError } from "../api/client";
import { Alert, Button, Field, Wordmark } from "../components/ui";
import { useAuth } from "../context/AuthContext";

const PROMISES = [
  { icon: BellRing, text: "تذكيرات بالأدوية والمواعيد في وقتها، بزر «تم» واحد" },
  { icon: ScanFace, text: "تعرّف على الوجوه المألوفة، على الجهاز نفسه" },
  { icon: MessagesSquare, text: "مساعد يجاوب من السجلات المعتمدة فقط" },
];

export function LoginPage() {
  const { login, mode } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo =
    (location.state as { from?: string } | null)?.from || "/caregiver";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await login(username.trim(), password);
      navigate(redirectTo, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          setError("اسم المستخدم أو كلمة المرور غير صحيحة.");
        } else if (err.status === 429) {
          setError("محاولات دخول خاطئة كثيرة. يُرجى الانتظار عدة دقائق ثم المحاولة مجددًا.");
        } else if (err.status === 503) {
          setError(
            "تسجيل الدخول غير مهيأ على الخادم (AUTH_SECRET غير موجود في ملف .env)."
          );
        } else {
          setError(err.message);
        }
      } else {
        setError("تعذّر الاتصال بالخادم.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-dvh grid lg:grid-cols-[1.05fr_1fr] bg-app">
      {/* Brand panel */}
      <aside className="sky-night text-white relative overflow-hidden px-7 py-10 sm:px-12 lg:py-14 flex flex-col justify-between gap-10">
        <div
          aria-hidden
          className="pointer-events-none absolute -bottom-40 -left-24 w-[32rem] h-[32rem] rounded-full bg-ember-500/25 blur-3xl"
        />
        <div className="relative">
          <Wordmark light sub="رفيق الرعاية اليومي" />
        </div>
        <div className="relative space-y-8 max-w-lg">
          <h1 className="text-4xl sm:text-5xl font-bold leading-[1.25] text-balance">
            الوجوه والمواعيد
            <span className="text-ember-300"> ترجع قريبة</span> من تاني.
          </h1>
          <ul className="space-y-4">
            {PROMISES.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-4 text-lg text-ink-100">
                <span className="shrink-0 w-11 h-11 rounded-2xl bg-white/10 ring-1 ring-white/15 text-ember-300 inline-flex items-center justify-center">
                  <Icon className="w-5 h-5" aria-hidden />
                </span>
                <span>{text}</span>
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-sm text-ink-100/60 hidden lg:block">
          مشروع تخرّج · مبادرة رواد مصر الرقمية
        </p>
      </aside>

      {/* Form */}
      <main className="flex items-center justify-center px-5 py-10 sm:px-10">
        <div className="w-full max-w-md space-y-7 animate-rise">
          <div className="space-y-2">
            <h2 className="text-3xl font-bold text-ink-900">دخول مقدم الرعاية</h2>
            <p className="text-muted leading-relaxed">
              سجّل الدخول لإدارة المواعيد والأدوية والأشخاص والمساعد الذكي.
            </p>
          </div>

          {mode === "open" && (
            <Alert tone="info">
              وضع التطوير مفعّل (<code dir="ltr">AUTH_REQUIRED=false</code>): تقدر تدخل{" "}
              <Link to="/caregiver" className="font-bold underline underline-offset-4">
                اللوحة مباشرة
              </Link>{" "}
              بدون كلمة مرور.
            </Alert>
          )}

          {error && <Alert tone="error">{error}</Alert>}

          <form onSubmit={handleSubmit} className="space-y-5">
            <Field label="اسم المستخدم">
              {(id) => (
                <input
                  id={id}
                  type="text"
                  autoComplete="username"
                  required
                  dir="ltr"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="caregiver"
                  className="field !py-3 !text-base text-left"
                />
              )}
            </Field>

            <Field label="كلمة المرور">
              {(id) => (
                <div className="relative">
                  <input
                    id={id}
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    required
                    dir="ltr"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="field !py-3 !text-base text-left !pr-12"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? "إخفاء كلمة المرور" : "إظهار كلمة المرور"}
                    className="absolute inset-y-0 right-1.5 my-auto w-10 h-10 rounded-xl text-muted hover:text-ink-900 hover:bg-ink-50 inline-flex items-center justify-center"
                  >
                    {showPassword ? <EyeOff className="w-5 h-5" /> : <Eye className="w-5 h-5" />}
                  </button>
                </div>
              )}
            </Field>

            <Button type="submit" size="lg" icon={LogIn} loading={submitting} className="w-full">
              {submitting ? "جاري التحقق…" : "تسجيل الدخول"}
            </Button>
          </form>

          <Link
            to="/patient"
            className="inline-flex items-center gap-2 text-sm font-semibold text-ink-800 hover:bg-ink-50 px-3 py-2 -mx-3 rounded-xl transition"
          >
            <ArrowRight className="w-4 h-4" aria-hidden />
            <span>العودة لشاشة المريض</span>
          </Link>
        </div>
      </main>
    </div>
  );
}
