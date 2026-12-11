// A relative records their own face on their own phone, from a link the caregiver sent.
// The video never leaves this phone: frames are turned into embeddings here and dropped.
// What is sent, once, at the end: 5-8 embeddings and one 112x112 picture of the person.

import { BlazeFace, hasWebGL } from "./detector.js";
import { Embedder } from "./embedder.js";
import { FrameProcessor } from "./pipeline.js";
import { selectFromObservations, usable, EnrollmentError, ENROLL_CFG } from "./enroll.js";
import * as Q from "./quality.js";
import { bytesToB64 } from "./sync.js";

const $ = (id) => document.getElementById(id);
const FPS = 10, SECONDS = 11;
// The preview is mirrored, so "your right" is what the person sees on the right of the screen.
const SCRIPT = [[0, "بصّ للكاميرا"], [2.5, "لفّ وشّك ببطء ناحية الشمال"], [4.5, "لفّ وشّك ببطء ناحية اليمين"],
  [6.5, "ارفع راسك لفوق شوية"], [8.0, "نزّل راسك لتحت شوية"], [9.5, "ارجع للنص"]];
const HINTS = { small: "قرّب شوية", blurry: "اثبت", dark: "محتاجين نور أكتر", bright: "النور قوي: ابعد عنه",
  yaw: "ارجع بوشّك ناحية الكاميرا", pitch: "اعدل راسك", roll: "اعدل راسك", low_conf: "بصّ للكاميرا" };
const ERRORS = [
  [/clear frames/, "الصورة مش واضحة كفاية. سجّل تاني في نور أحسن، وبصّ للكاميرا واتحرّك ببطء."],
  [/more than one person/, "شكل فيه أكتر من شخص في الفيديو. سجّل تاني لوحدك."],
  [/do not look like one person/, "التسجيل مش ثابت على شخص واحد. سجّل تاني."],
];

const token = new URLSearchParams(location.search).get("t") || "";
const api = (path) => new URL(`../../face-api/invites/${encodeURIComponent(token)}${path}`, import.meta.url);
const state = { detector: null, embedder: null, stream: null, modelVersion: null, busy: false, closed: false };
window.__rekindleEnroll = { ready: false, done: false, error: null };   // test hook: flags only

const setStatus = (s) => { $("status").textContent = s; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function finish(text, ok, canRetry) {
  $("camera").hidden = true;
  $("result").hidden = false;
  $("resultText").textContent = text;
  $("resultText").className = ok ? "ok" : "bad";
  $("retry").hidden = !canRetry;
  state.closed = ok || !canRetry;          // saved, or the link cannot be used any more
  if (state.closed) $("intro").hidden = true;
  window.__rekindleEnroll.done = ok;
  window.__rekindleEnroll.error = ok ? null : text;
}

async function detail(res) {
  const d = await res.json().catch(() => ({}));
  return typeof d.detail === "string" ? d.detail : "";
}

async function init() {
  if (!token) return finish("اللينك ناقص. اطلب لينك جديد.", false, false);
  let info;
  try {
    const res = await fetch(api(""), { cache: "no-store" });
    if (res.status === 410) return finish("اللينك ده اتستخدم قبل كده أو انتهى. اطلب لينك جديد.", false, false);
    if (!res.ok) return finish("اللينك ده مش صحيح. اطلب لينك جديد.", false, false);
    info = await res.json();
  } catch { return finish("مفيش اتصال بالسيرفر. جرّب تاني.", false, false); }

  $("who").textContent = `أهلًا ${info.person_name}`;
  $("why").textContent = info.patient_name
    ? `${info.patient_name} بيستخدم نظارة Rekindle اللي بتفكّره بالناس اللي يعرفهم. سجّل وشّك عشان النظارة تقوله إنك ${info.person_name} (${info.relation}).`
    : `سجّل وشّك عشان نظارة Rekindle تتعرّف عليك (${info.relation}).`;
  $("intro").hidden = false;

  if (!navigator.mediaDevices?.getUserMedia)
    return finish("المتصفح ده مش بيسمح بالكاميرا هنا. افتح اللينك في Chrome أو Safari (ولازم يبدأ بـ https).", false, false);
  if (!hasWebGL())
    return finish("المتصفح ده قافل WebGL، والتعرّف على الوش محتاجه. افتح اللينك في Chrome أو Safari عادي (مش وضع توفير البيانات).", false, false);
  try {
    setStatus("جاري تحميل النموذج على موبايلك…");
    [state.detector, state.embedder] = await Promise.all([BlazeFace.create(), Embedder.create()]);
    state.modelVersion = state.embedder.modelVersion;
    if (state.modelVersion !== info.model_version) throw new Error("model mismatch");
    setStatus("جاهز");
    $("consent").onchange = () => { $("start").disabled = !$("consent").checked || state.busy; };
    $("start").disabled = !$("consent").checked;
    window.__rekindleEnroll.ready = true;
  } catch (e) {
    console.error(e);
    finish("النموذج ما اتحمّلش. اقفل الصفحة وافتح اللينك تاني.", false, false);
  }
}

function stopCamera() {
  if (state.stream) state.stream.getTracks().forEach((t) => t.stop());
  state.stream = null;
  $("video").srcObject = null;
}

async function record() {
  if (state.busy || !$("consent").checked) return;
  state.busy = true;
  $("start").disabled = true;
  $("result").hidden = true;
  const obs = [];
  try {
    try {
      state.stream = await navigator.mediaDevices.getUserMedia({
        audio: false, video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } },
      });
    } catch { throw new EnrollmentError("محتاجين إذن الكاميرا. اسمح بيها وجرّب تاني."); }
    const v = $("video");
    v.srcObject = state.stream;
    $("intro").hidden = true;                 // the camera takes the whole screen while recording
    $("camera").hidden = false;
    await v.play();
    const canvas = new OffscreenCanvas(v.videoWidth, v.videoHeight);
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const proc = new FrameProcessor(state.detector, state.embedder, ENROLL_CFG.gate, { keepCrop: true });
    const t0 = performance.now();
    let t;
    while ((t = (performance.now() - t0) / 1000) < SECONDS) {
      $("prompt").textContent = SCRIPT.filter(([s]) => t >= s).pop()[1];
      const f0 = performance.now();
      ctx.drawImage(v, 0, 0);
      const o = await proc.process(ctx.getImageData(0, 0, canvas.width, canvas.height), t);
      const ok = usable(o);
      if (!ok) o.crop = null;
      obs.push(o);
      $("ring").classList.toggle("ok", ok);
      const reasons = o.quality ? Q.check(o.quality, ENROLL_CFG.gate) : ["no_face"];
      $("hint").textContent = ok ? "تمام" : (HINTS[reasons[0]] || "بصّ للكاميرا");
      await sleep(Math.max(0, 1000 / FPS - (performance.now() - f0)));
    }
    ctx.clearRect(0, 0, canvas.width, canvas.height);        // drop the last frame
    stopCamera();
    $("camera").hidden = true;

    const { embeddings, thumbIndex } = selectFromObservations(obs);
    const flat = new Float32Array(embeddings.length * embeddings[0].length);
    embeddings.forEach((e, i) => flat.set(e, i * e.length));
    setStatus("جاري الحفظ…");
    let res;
    try {
      res = await fetch(api("/profile"), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model_version: state.modelVersion, consent: true,
          embeddings: bytesToB64(new Uint8Array(flat.buffer)),
          thumbnail: bytesToB64(obs[thumbIndex].crop),
        }),
      });
    } catch { throw new EnrollmentError("مفيش اتصال بالسيرفر، فالتسجيل ما اتحفظش. جرّب تاني."); }
    if (res.status === 409) {
      const d = await detail(res);
      return finish(/another name/.test(d) ? "الوش ده متسجّل قبل كده باسم تاني. كلّم اللي بعتلك اللينك."
                                           : "الصفحة قديمة. اقفلها وافتح اللينك تاني.", false, false);
    }
    if (res.status === 410 || res.status === 404)
      return finish("اللينك ده اتستخدم قبل كده أو انتهى. اطلب لينك جديد.", false, false);
    if (!res.ok) throw new EnrollmentError("السيرفر رفض التسجيل. جرّب تاني.");
    setStatus("تم");
    finish("تم التسجيل ✓ شكرًا. تقدر تقفل الصفحة.", true, false);
  } catch (e) {
    if (!(e instanceof EnrollmentError)) console.error(e);
    const known = ERRORS.find(([re]) => re.test(e.message));
    finish(known ? known[1] : (e instanceof EnrollmentError ? e.message : "حصلت مشكلة. جرّب تاني."), false, true);
    setStatus("جاهز");
  } finally {
    for (const o of obs) { o.crop = null; o.emb = null; }    // nothing of the recording is kept
    obs.length = 0;
    stopCamera();
    $("camera").hidden = true;
    state.busy = false;
    if (!state.closed) $("intro").hidden = false;
    $("start").disabled = state.closed || !$("consent").checked;
  }
}

$("start").onclick = record;
$("retry").onclick = record;
document.addEventListener("visibilitychange", () => { if (document.hidden) stopCamera(); });
init();
