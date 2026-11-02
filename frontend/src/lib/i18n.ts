// The app's two languages. English text is the key; lv.ts holds the Latvian for each string.
// Reports themselves are translated on the server (DeepSeek) and fetched with ?lang=.
import { useSyncExternalStore } from "react";
import { LV, LV_NOUNS } from "./lv";

export type Lang = "en" | "lv";
// Latvian is the default; English only when chosen on this device. (Renamed from "nm-lang" when Latvian became
// the default, so earlier choices start over in Latvian.)
const STORAGE_KEY = "nm-language";

function stored(): Lang | null {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v === "lv" || v === "en" ? v : null;
  } catch {
    return null;
  }
}

let current: Lang = stored() ?? "lv";
const listeners = new Set<() => void>();
document.documentElement.lang = current;

export const getLang = () => current;
export const locale = () => (current === "lv" ? "lv-LV" : "en-GB");

/** Switch language here; `save` also stores it on the server for this device (notifications, early translation). */
export function setLang(lang: Lang, save: (lang: Lang) => Promise<unknown> = async () => undefined) {
  try { localStorage.setItem(STORAGE_KEY, lang); } catch { /* private mode: this visit only */ }
  if (lang !== current) {
    current = lang;
    document.documentElement.lang = lang;
    listeners.forEach((fn) => fn());
  }
  return save(lang).catch(() => undefined);
}

/** On start: a choice made on this device wins; otherwise take the device's language from the server
 *  (a home-screen app paired from Safari starts with Safari's language). */
export function syncLang(server: Lang | null, save: (lang: Lang) => Promise<unknown>) {
  const local = stored();
  if (local && server && local !== server) save(local).catch(() => undefined);
  else if (!local && server && server !== current) setLang(server);
}

export function useLang(): Lang {
  return useSyncExternalStore((fn) => { listeners.add(fn); return () => listeners.delete(fn); }, () => current);
}

/** Translate an English UI string; `{name}` placeholders are filled from `vars`. */
export function t(en: string, vars?: Record<string, string | number>): string {
  const text = current === "lv" ? LV[en] ?? en : en;
  return vars ? text.replace(/\{(\w+)\}/g, (_, k: string) => String(vars[k] ?? "")) : text;
}

const lvRule = (n: number) => (n === 0 ? 2 : n % 10 === 1 && n % 100 !== 11 ? 0 : 1);

/** "3 stories" / "3 stāsti": the noun in the right form for the number (Latvian: 1/21 stāsts, 2 stāsti, 0 stāstu). */
export function plural(n: number, one: string, many = one + "s") {
  if (current === "lv") {
    const forms = LV_NOUNS[one];
    if (forms) return `${n} ${forms[lvRule(n)] ?? forms[1]}`;
  }
  return `${n} ${n === 1 ? one : many}`;
}
