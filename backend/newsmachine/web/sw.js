// NewsMachine service worker: shows push notifications and opens the report when one is tapped.
// No offline caching: reports are always read fresh from the server.

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { body: event.data ? event.data.text() : "" };
  }
  // iOS revokes push permission from apps that receive a push without showing a notification,
  // so always show one.
  event.waitUntil(
    self.registration.showNotification(data.title || "NewsMachine", {
      body: data.body || "",
      tag: data.tag,
      icon: "/icons/icon-192.png",
      // Android: the small status-bar icon (a white silhouette) and a timestamp; iOS ignores both.
      badge: "/icons/badge-96.png",
      timestamp: Date.now(),
      data: { url: data.url || "/" },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(event.notification.data?.url || "/", self.location.origin).href;
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const client of windows) {
      if ("focus" in client) {
        await client.focus();
        if ("navigate" in client) await client.navigate(target);
        return;
      }
    }
    await self.clients.openWindow(target);
  })());
});

// Browsers may rotate a subscription; register the new one so delivery keeps working.
self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil((async () => {
    const { public_key } = await (await fetch("/api/push/key", { credentials: "same-origin" })).json();
    const sub = await self.registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: public_key,
    });
    await fetch("/api/push/subscriptions", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sub.toJSON()),
    });
  })());
});
