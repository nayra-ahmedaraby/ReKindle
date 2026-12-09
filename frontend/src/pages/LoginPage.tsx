import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowRight, Lock, LogIn } from "lucide-react";
import { ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function LoginPage() {
  const { login, mode } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo =
    (location.state as { from?: string } | null)?.from || "/caregiver";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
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
    <div className="min-h-screen flex flex-col items-center justify-center bg-[#faf8f5] px-4 py-10">
      <div className="w-full max-w-md bg-white rounded-3xl border border-slate-200 shadow-lg p-7 sm:p-9 space-y-6">
        <div className="text-center space-y-2">
          <div className="mx-auto w-14 h-14 rounded-2xl bg-[#0f3d4c] text-amber-300 flex items-center justify-center shadow-sm">
            <Lock className="w-7 h-7" />
          </div>
          <h1 className="text-2xl font-extrabold text-[#0f3d4c]">
            دخول مقدم الرعاية
          </h1>
          <p className="text-sm text-slate-600">
            سجّل الدخول لإدارة المواعيد والأدوية والحقائق والمساعد الذكي.
          </p>
        </div>

        {mode === "open" && (
          <div className="rounded-2xl bg-teal-50 border border-teal-200 p-3.5 text-sm text-teal-900">
            وضع التطوير مفعّل حاليًا (`AUTH_REQUIRED=false`). يمكنك الدخول مباشرة{" "}
            <Link to="/caregiver" className="font-bold underline">
              للوحة مقدم الرعاية
            </Link>{" "}
            بدون كلمة مرور.
          </div>
        )}

        {error && (
          <div className="rounded-2xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-800">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="username"
              className="block text-sm font-semibold text-slate-700 mb-1.5"
            >
              اسم المستخدم
            </label>
            <input
              id="username"
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="caregiver"
              className="w-full rounded-xl border border-slate-300 px-4 py-2.5 text-base focus:outline-none focus:ring-2 focus:ring-[#0f3d4c]"
            />
          </div>

          <div>
            <label
              htmlFor="password"
              className="block text-sm font-semibold text-slate-700 mb-1.5"
            >
              كلمة المرور
            </label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full rounded-xl border border-slate-300 px-4 py-2.5 text-base focus:outline-none focus:ring-2 focus:ring-[#0f3d4c]"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-[#0f3d4c] hover:bg-[#145063] disabled:opacity-60 text-white font-bold py-3 transition"
          >
            <LogIn className="w-5 h-5" />
            <span>{submitting ? "جاري التحقق..." : "تسجيل الدخول"}</span>
          </button>
        </form>

        <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-sm">
          <Link
            to="/patient"
            className="inline-flex items-center gap-1.5 text-slate-600 hover:text-[#0f3d4c] font-medium"
          >
            <ArrowRight className="w-4 h-4" />
            <span>العودة لشاشة المريض</span>
          </Link>
        </div>
      </div>
    </div>
  );
}
