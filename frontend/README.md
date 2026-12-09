# Rekindle Frontend (Arabic RTL)

واجهة الويب الخاصة بتطبيق **Rekindle** مبنية باستخدام **React + Vite + Tailwind CSS + TypeScript** باللغة العربية (`RTL`).

## المسارات (Routes)

- `/` و `/patient`: **شاشة المريض** — عرض جدول اليوم بتوقيت القاهرة، واستقبال التذكيرات بملء الشاشة كل 30 ثانية مع زر **«تم ✓»** (`POST /reminders/ack`).
- `/caregiver`: **لوحة مقدم الرعاية** — الجدول اليومي وسجل تأكيدات «تم»، إدارة الأدوية والمواعيد، المساعد الذكي (Chatbot) مع تأكيد اقتراحات التذكيرات، إدارة الحقائق المعتمدة، تعديل اسم المريض، وإعدادات إشعارات Web Push.
- `/login`: **تسجيل دخول مقدم الرعاية** (`POST /auth/login`). يتم الانتقال إليها تلقائيًا عند تفعيل `AUTH_REQUIRED=true` في الخادم الخلفي.

## التشغيل محليًا

1. تأكد من تشغيل الخادم الخلفي (`ReKindle/backend`) على `http://127.0.0.1:8000`:
   ```bash
   uvicorn app.main:app --reload
   ```
2. شغّل الواجهة الأمامية من هذا المجلد:
   ```bash
   npm install
   npm run dev
   ```
3. افتح `http://localhost:5173`.

> يقوم `vite.config.ts` بتمرير طلبات `/auth`, `/events`, `/schedule`, `/push`, `/reminders`, `/facts`, `/chat`, `/patient` تلقائيًا إلى `http://127.0.0.1:8000` (أو قيمة `VITE_BACKEND_PROXY_TARGET`).

## التجربة على الهاتف عبر `cloudflared` (لـ Web Push)

يكفي نفق واحد على منفذ الواجهة `5173` لأن Vite يمرر طلبات الـ API للخادم الخلفي على نفس النطاق الآمن `HTTPS`:

```bash
cloudflared tunnel --url http://localhost:5173
```

## البناء للإنتاج

```bash
npm run build
```
