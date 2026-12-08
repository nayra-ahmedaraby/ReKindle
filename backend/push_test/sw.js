// Service worker for the push test page. The real frontend writes its own.
self.addEventListener("push", (event) => {
  const data = event.data ? event.data.json() : { title: "Rekindle", body: "" };
  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      tag: String(data.event_id),
      data: { event_id: data.event_id, due_at: data.due_at },
      actions: data.event_id && data.due_at ? [{ action: "done", title: "تم ✓" }] : [],
    })
  );
});

// The "تم" button on the notification: tell the server the patient confirmed this reminder
self.addEventListener("notificationclick", (event) => {
  const info = event.notification.data || {};
  event.notification.close();
  if (event.action === "done" && info.event_id && info.due_at) {
    event.waitUntil(fetch("/reminders/ack", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event_id: info.event_id, due_at: info.due_at }),
    }));
  } else {
    event.waitUntil(self.clients.openWindow("/push-test/"));
  }
});
