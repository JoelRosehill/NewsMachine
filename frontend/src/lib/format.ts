import { getLang, locale, t } from "./i18n";

export { plural } from "./i18n";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export const weekdayName = (i: number | null) => (i == null ? "" : t(WEEKDAYS[i]));
/** "Mondays" / "Pirmdienās": for "every week on …". */
export const weekdaysName = (i: number | null) => (i == null ? "" : t(`${WEEKDAYS[i]}s`));

export function folioDate(iso?: string | null) {
  const d = iso ? new Date(iso) : new Date();
  return d.toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" });
}

export function longDate(iso: string) {
  return new Date(iso).toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

export function time(iso: string | null | undefined) {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
}

export function dateTime(iso: string | null | undefined) {
  if (!iso) return "";
  const d = new Date(iso);
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return d.toLocaleString(locale(), {
    day: "numeric", month: "short", year: sameYear ? undefined : "numeric", hour: "2-digit", minute: "2-digit",
  });
}

export function relative(iso: string | null | undefined) {
  if (!iso) return "";
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 0) {
    const m = Math.round(-s / 60);
    if (m < 60) return t("in {n} min", { n: m });
    const h = Math.round(m / 60);
    return h < 36 ? t("in {n} h", { n: h }) : t("on {date}", { date: dateTime(iso) });
  }
  if (s < 60) return t("just now");
  const m = Math.round(s / 60);
  if (m < 60) return t("{n} min ago", { n: m });
  const h = Math.round(m / 60);
  if (h < 24) return t("{n} h ago", { n: h });
  return dateTime(iso);
}

export function duration(fromIso: string | null, toIso?: string | null) {
  if (!fromIso) return "";
  const ms = (toIso ? new Date(toIso) : new Date()).getTime() - new Date(fromIso).getTime();
  const min = Math.max(0, Math.round(ms / 60000));
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`;
}

export function compact(n: number) {
  const k = getLang() === "lv" ? " tūkst." : "K";
  const m = getLang() === "lv" ? " milj." : "M";
  const num = (v: number, digits: number) => v.toLocaleString(locale(), { maximumFractionDigits: digits });
  if (n >= 1e6) return `${num(n / 1e6, n >= 1e7 ? 0 : 1)}${m}`;
  if (n >= 1e3) return `${Math.round(n / 1e3)}${k}`;
  return String(n);
}

/** Report titles often repeat the topic ("Korean Peninsula Brief: …"); the folio and byline already carry it. */
export function displayTitle(title: string, topic: string) {
  const escaped = topic.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const stripped = title.replace(new RegExp(`^${escaped}\\s*(brief(ing)?|report|update)?\\s*[:–—-]\\s*`, "i"), "");
  return stripped ? stripped.charAt(0).toUpperCase() + stripped.slice(1) : title;
}

export function dayKey(iso: string) {
  const text = new Date(iso).toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" });
  return text.charAt(0).toUpperCase() + text.slice(1);  // Latvian writes weekdays in lower case
}

export const money = (usd: number) =>
  getLang() === "lv" ? `${usd.toLocaleString("lv-LV", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`
    : `$${usd.toFixed(2)}`;
