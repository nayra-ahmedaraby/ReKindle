import { pushApi } from "../api/client";

function base64UrlToUint8Array(base64Url: string): Uint8Array<ArrayBuffer> {
  const padding = "=".repeat((4 - (base64Url.length % 4)) % 4);
  const base64 = (base64Url + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  const buffer = new ArrayBuffer(raw.length);
  const output = new Uint8Array(buffer);
  for (let i = 0; i < raw.length; i += 1) {
    output[i] = raw.charCodeAt(i);
  }
  return output;
}

export function isPushSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

export async function registerSw(): Promise<ServiceWorkerRegistration> {
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  return reg;
}

export async function getCurrentPushSubscription(): Promise<PushSubscription | null> {
  if (!isPushSupported()) return null;
  const reg = await navigator.serviceWorker.getRegistration("/sw.js");
  if (!reg) return null;
  return reg.pushManager.getSubscription();
}

export async function subscribeDeviceToPush(): Promise<PushSubscription> {
  if (!isPushSupported()) {
    throw new Error(
      "هذا المتصفح لا يدعم إشعارات الويب هنا (على iPhone يجب إضافة الصفحة للشاشة الرئيسية أولاً، واستخدام HTTPS)."
    );
  }

  const permission = await Notification.requestPermission();
  if (permission !== "granted") {
    throw new Error("لم يتم السماح بالإشعارات في المتصفح.");
  }

  const { public_key } = await pushApi.vapidPublicKey();
  const reg = await registerSw();

  let sub = await reg.pushManager.getSubscription();
  if (sub && !sameKey(sub, public_key)) {
    // Made with an older server key: the push service would refuse every message
    await sub.unsubscribe();
    sub = null;
  }
  if (!sub) {
    sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: base64UrlToUint8Array(public_key),
    });
  }

  await pushApi.subscribe(sub.toJSON());
  return sub;
}

function sameKey(sub: PushSubscription, publicKey: string): boolean {
  const current = sub.options.applicationServerKey;
  if (!current) return true;
  const a = new Uint8Array(current);
  const b = base64UrlToUint8Array(publicKey);
  return a.length === b.length && a.every((v, i) => v === b[i]);
}

/**
 * Is this device really subscribed? The browser remembering a subscription is not enough:
 * the server must know it too (a new database does not), and it must have been made with
 * the server's current key. Repairs what it can and returns the subscription, or null.
 */
export async function syncPushSubscription(): Promise<PushSubscription | null> {
  const sub = await getCurrentPushSubscription();
  if (!sub) return null;
  try {
    const { public_key } = await pushApi.vapidPublicKey();
    if (!sameKey(sub, public_key)) {
      await sub.unsubscribe();
      return null;
    }
    await pushApi.subscribe(sub.toJSON());
  } catch {
    // The server could not be asked right now: show what the browser knows
  }
  return sub;
}

export async function unsubscribeDeviceFromPush(): Promise<void> {
  if (!isPushSupported()) return;
  const reg = await navigator.serviceWorker.getRegistration("/sw.js");
  if (!reg) return;
  const sub = await reg.pushManager.getSubscription();
  if (!sub) return;

  try {
    await pushApi.unsubscribe(sub.endpoint);
  } finally {
    await sub.unsubscribe();
  }
}
