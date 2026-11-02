import type { ClaimStatus, Ownership } from "../api";
import { getLang, t } from "./i18n";

// Same keys as backend/newsmachine/sources/countries.py REGIONS.
export const REGIONS: Record<string, string> = {
  north_america: "North America",
  latin_america: "Latin America",
  western_europe: "Western Europe",
  eastern_europe: "Central & Eastern Europe",
  russia_central_asia: "Russia & Central Asia",
  middle_east: "Middle East & North Africa",
  africa: "Sub-Saharan Africa",
  south_asia: "South Asia",
  east_asia: "East Asia",
  southeast_asia: "Southeast Asia",
  oceania: "Oceania",
};

export const regionName = (key: string | null | undefined) => (key ? t(REGIONS[key] ?? key) : t("Other"));

const displayNames = { en: new Intl.DisplayNames(["en"], { type: "region" }), lv: new Intl.DisplayNames(["lv"], { type: "region" }) };
const SHORT: Record<string, Record<string, string>> = {
  en: { KP: "North Korea", KR: "South Korea", RU: "Russia", US: "United States", GB: "United Kingdom" },
  lv: { KP: "Ziemeļkoreja", KR: "Dienvidkoreja", RU: "Krievija", US: "ASV", GB: "Lielbritānija", CN: "Ķīna", TW: "Taivāna" },
};

export function countryName(code: string | null | undefined) {
  if (!code) return t("Unknown");
  const upper = code.toUpperCase();
  const lang = getLang();
  try {
    return SHORT[lang][upper] ?? displayNames[lang].of(upper) ?? upper;
  } catch {
    return upper;
  }
}

const OWNERSHIP_EN: Record<Ownership, string> = {
  state: "State",
  public: "Public",
  private: "Private",
  nonprofit: "Non-profit",
};

export const ownershipName = (o: Ownership) => t(OWNERSHIP_EN[o]);
export const ownershipClass = (o: string | null | undefined) => `own own-${o && o in OWNERSHIP_EN ? o : "unknown"}`;
export const ownershipLabel = (o: string | null | undefined) =>
  (o && o in OWNERSHIP_EN ? ownershipName(o as Ownership) : t("Unknown owner"));

export const CLAIM_STATUS: Record<string, string> = {
  confirmed: "Confirmed",
  single_source: "Single source",
  contested: "Contested",
  state_media_only: "State media only",
  unverified: "Unverified",
};

export const claimLabel = (s: ClaimStatus) => (CLAIM_STATUS[s] ? t(CLAIM_STATUS[s]) : s.replace(/_/g, " "));

// Counts read differently from labels in Latvian ("apstiprināti: 7", not "7 apstiprināts").
const CLAIM_COUNT: Record<string, string> = {
  confirmed: "{n} confirmed",
  single_source: "{n} single source",
  contested: "{n} contested",
  state_media_only: "{n} state media only",
  unverified: "{n} unverified",
};

export const claimCount = (s: ClaimStatus, n: number) => (CLAIM_COUNT[s] ? t(CLAIM_COUNT[s], { n }) : `${n} ${s.replace(/_/g, " ")}`);

// Strip the parenthetical part of long outlet names: "KCNA (Korean Central News Agency)" -> "KCNA".
export const shortOutlet = (name: string) => name.replace(/\s*\([^)]*\)\s*$/, "");
