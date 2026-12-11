// Starts the page named in <html data-entry="...">. If the page's code cannot load (the
// runtime files in vendor/ or the models were never put on this server), it says so
// instead of staying on "loading" for ever.
const entry = document.documentElement.dataset.entry;
const arabic = document.documentElement.lang === "ar";

import(`./${entry}.js`).catch((error) => {
  console.error(error);
  const status = document.getElementById("status");
  if (status) status.textContent = arabic ? "الصفحة مش جاهزة" : "Not ready";
  const box = document.createElement("div");
  box.setAttribute("role", "alert");
  box.style.cssText =
    "margin:24px auto;max-width:560px;padding:20px 22px;border-radius:16px;background:#3a1d1d;" +
    "color:#ffe9e4;font:16px/1.7 system-ui,sans-serif";
  const text = arabic
    ? ["ملفات التعرّف على الوجوه ناقصة على السيرفر، فالصفحة مش هتشتغل دلوقتي.",
       "بلّغ اللي بعتلك الرابط. الرابط نفسه لسه سليم وهيشتغل بعد التصليح."]
    : ["The face recognition files are missing on this server, so this page cannot start.",
       "Tell whoever runs the server."];
  for (const line of text) {
    const p = document.createElement("p");
    p.style.margin = "0 0 8px";
    p.textContent = line;
    box.append(p);
  }
  const fix = document.createElement("p");
  fix.dir = "ltr";
  fix.style.cssText = "margin:10px 0 0;font:13px/1.6 ui-monospace,monospace;opacity:.85;text-align:left";
  fix.textContent = "Fix (in backend/): python -m scripts.get_face_models  ·  see RUN_ALL.md";
  box.append(fix);
  (document.querySelector("main") || document.body).prepend(box);
});
