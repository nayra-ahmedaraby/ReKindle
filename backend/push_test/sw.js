// Service worker for the push test page. The real frontend writes its own.
self.addEventListener("push", (event) => {
  const data = event.data ? event.data.json() : { title: "Rekindle", body: "" };
  event.waitUntil(
    self.registration.showNotification(data.title, { body: data.body, tag: String(data.event_id) })
  );
});
