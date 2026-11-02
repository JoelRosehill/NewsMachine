import type { ClaimStatus, Ownership } from "../api";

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

export const regionName = (key: string | null | undefined) => (key ? REGIONS[key] ?? key : "Other");

const displayNames = new Intl.DisplayNames(["en"], { type: "region" });
const SHORT: Record<string, string> = { KP: "North Korea", KR: "South Korea", RU: "Russia", US: "United States", GB: "United Kingdom" };

export function countryName(code: string | null | undefined) {
  if (!code) return "Unknown";
  const upper = code.toUpperCase();
  try {
    return SHORT[upper] ?? displayNames.of(upper) ?? upper;
  } catch {
    return upper;
  }
}

export const OWNERSHIP: Record<Ownership, string> = {
  state: "State",
  public: "Public",
  private: "Private",
  nonprofit: "Non-profit",
};

export const ownershipClass = (o: string | null | undefined) => `own own-${o && o in OWNERSHIP ? o : "unknown"}`;
export const ownershipLabel = (o: string | null | undefined) => (o && o in OWNERSHIP ? OWNERSHIP[o as Ownership] : "Unknown owner");

export const CLAIM_STATUS: Record<string, string> = {
  confirmed: "Confirmed",
  single_source: "Single source",
  contested: "Contested",
  state_media_only: "State media only",
  unverified: "Unverified",
};

export const claimLabel = (s: ClaimStatus) => CLAIM_STATUS[s] ?? s.replace(/_/g, " ");

// Strip the parenthetical part of long outlet names: "KCNA (Korean Central News Agency)" -> "KCNA".
export const shortOutlet = (name: string) => name.replace(/\s*\([^)]*\)\s*$/, "");
