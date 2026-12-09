self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let data = { title: "Rekindle", body: "" };
  try {
    if (event.data) {
      data = event.data.json();
    }
  } catch {
    data = { title: "Rekindle", body: event.data ? event.data.text() : "" };
  }

  const options = {
    body: data.body || "",
    icon: "/icon.svg",
    badge: "/icon.svg",
    tag: data.event_id ? `rekindle-${data.event_id}` : "rekindle-reminder",
    renotify: true,
    requireInteraction: true,
    data: {
      event_id: data.event_id ?? null,
      due_at: data.due_at ?? null,
      type: data.type ?? null,
    },
    actions:
      data.event_id && data.due_at ? [{ action: "done", title: "تم ✓" }] : [],
  };

  event.waitUntil(
    self.registration.showNotification(data.title || "Rekindle", options)
  );
});

self.addEventListener("notificationclick", (event) => {
  const info = event.notification.data || {};
  event.notification.close();

  if (event.action === "done" && info.event_id && info.due_at) {
    event.waitUntil(
      fetch("/reminders/ack", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_id: info.event_id,
          due_at: info.due_at,
        }),
      }).catch(() => undefined)
    );
    return;
  }

  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then((clients) => {
        for (const client of clients) {
          if ("focus" in client) {
            return client.focus();
          }
        }
        return self.clients.openWindow("/patient");
      })
  );
});
