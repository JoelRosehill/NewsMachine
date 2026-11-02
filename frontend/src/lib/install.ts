// Adding NewsMachine to the home screen. Android Chrome offers a real install prompt (captured here, shown from a
// button); iPhone has none, so the setup guide shows the Share → Add to Home Screen steps instead.
import { useSyncExternalStore } from "react";
import { isIOS, isStandalone } from "./push";

interface InstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

let deferred: InstallPromptEvent | null = null;
let installed = isStandalone;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((fn) => fn());

/** Must run at startup: Chrome fires the event once, early. */
export function listenForInstallPrompt() {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault(); // keep it for our button instead of Chrome's mini bar
    deferred = e as InstallPromptEvent;
    notify();
  });
  window.addEventListener("appinstalled", () => {
    deferred = null;
    installed = true;
    notify();
  });
}

export const isAndroid = /Android/i.test(navigator.userAgent);
/** iPhone/iPad, but not in Safari: other browsers there can't add web apps with notifications on older iOS. */
export const isIOSOtherBrowser = isIOS && /CriOS|FxiOS|EdgiOS|OPiOS|GSA\//.test(navigator.userAgent);

export type Platform = "ios" | "ios-other" | "android" | "desktop";
export const platform: Platform = isIOS ? (isIOSOtherBrowser ? "ios-other" : "ios") : isAndroid ? "android" : "desktop";

export function useInstall() {
  const snapshot = useSyncExternalStore(
    (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
    () => `${deferred ? 1 : 0}${installed ? 1 : 0}`,
  );
  return {
    canPrompt: snapshot[0] === "1",
    installed: snapshot[1] === "1",
    prompt: async () => {
      if (!deferred) return false;
      await deferred.prompt();
      const { outcome } = await deferred.userChoice;
      deferred = null;
      notify();
      return outcome === "accepted";
    },
  };
}

/** Point the page's manifest at a one-time sign-in link, so the iPhone home-screen app (which has its own
 *  cookies) is signed in on first launch. Also put the link in the address, for iOS versions that start the
 *  app at the page it was added from. */
export function setManifestPairing(token: string | null) {
  const link = document.querySelector<HTMLLinkElement>('link[rel="manifest"]');
  if (!link) return;
  link.href = token ? `/manifest.webmanifest?pair=${encodeURIComponent(token)}` : "/manifest.webmanifest";
}
