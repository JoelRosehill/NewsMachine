// Installable-app and push notification helpers shared by the pages.

export const pwa = {
  isIOS: /iP(hone|ad|od)/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1),
  isStandalone: window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true,
  pushSupported: "serviceWorker" in navigator && "PushManager" in window && "Notification" in window,
};

let registration = null;

export async function registerServiceWorker() {
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return null;
  try {
    registration = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch (err) {
    console.warn("service worker registration failed", err);
  }
  return registration;
}

async function ready() {
  return registration ? navigator.serviceWorker.ready : registerServiceWorker().then(() => navigator.serviceWorker.ready);
}

// One of: unsupported-http | install-first | unsupported | denied | off | on
export async function pushState() {
  if (!window.isSecureContext) return "unsupported-http";
  if (!pwa.pushSupported) return pwa.isIOS && !pwa.isStandalone ? "install-first" : "unsupported";
  if (Notification.permission === "denied") return "denied";
  const reg = await ready();
  const sub = await reg.pushManager.getSubscription();
  return sub ? "on" : "off";
}

export async function currentEndpoint() {
  if (!pwa.pushSupported || !window.isSecureContext) return null;
  const sub = await (await ready()).pushManager.getSubscription();
  return sub ? sub.endpoint : null;
}

// Must run from a tap: iOS only shows the permission prompt for a user gesture.
export async function enablePush() {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("Notifications were not allowed.");
  const reg = await ready();
  const { public_key } = await (await fetch("/api/push/key")).json();
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: public_key });
  }
  const res = await fetch("/api/push/subscriptions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(sub.toJSON()),
  });
  if (!res.ok) throw new Error(`The server didn't save the subscription (${res.status}).`);
  return res.json();
}

export async function disablePush(serverId) {
  const sub = await (await ready()).pushManager.getSubscription();
  if (sub) await sub.unsubscribe();
  if (serverId) await fetch(`/api/push/subscriptions/${serverId}`, { method: "DELETE" });
}

registerServiceWorker();
