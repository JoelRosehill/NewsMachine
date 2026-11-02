import { api } from "../api";

export const isIOS =
  /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
export const isStandalone =
  window.matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;
const pushSupported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

export type PushState = "needs-https" | "install-first" | "unsupported" | "denied" | "off" | "on";

export async function registerServiceWorker() {
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
  try {
    await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch (err) {
    console.warn("service worker registration failed", err);
  }
}

async function registration() {
  await registerServiceWorker();
  return navigator.serviceWorker.ready;
}

export async function pushState(): Promise<PushState> {
  if (!window.isSecureContext) return "needs-https";
  if (!pushSupported) return isIOS && !isStandalone ? "install-first" : "unsupported";
  if (Notification.permission === "denied") return "denied";
  const sub = await (await registration()).pushManager.getSubscription();
  return sub ? "on" : "off";
}

export async function currentEndpoint() {
  if (!pushSupported || !window.isSecureContext) return null;
  const sub = await (await registration()).pushManager.getSubscription();
  return sub?.endpoint ?? null;
}

// Must run from a tap: iOS only shows the permission prompt for a user gesture.
export async function enablePush() {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("Notifications were not allowed on this device.");
  const reg = await registration();
  const { public_key } = await api.pushKey();
  const sub = (await reg.pushManager.getSubscription()) ??
    (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: public_key }));
  return api.subscribe(sub.toJSON());
}

export async function disablePush(serverId?: number) {
  const sub = await (await registration()).pushManager.getSubscription();
  await sub?.unsubscribe();
  if (serverId) await api.unsubscribe(serverId);
}
