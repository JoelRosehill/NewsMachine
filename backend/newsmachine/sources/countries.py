"""Country reference data: ISO code → name, map region, and GDELT's spelling.

GDELT reports `sourcecountry` as an English name ("United States") and accepts the same name
with spaces removed in queries (`sourcecountry:unitedstates`).
"""

from __future__ import annotations

from dataclasses import dataclass

REGIONS = {
    "north_america": "North America",
    "latin_america": "Latin America",
    "western_europe": "Western Europe",
    "eastern_europe": "Central & Eastern Europe",
    "russia_central_asia": "Russia & Central Asia",
    "middle_east": "Middle East & North Africa",
    "africa": "Sub-Saharan Africa",
    "south_asia": "South Asia",
    "east_asia": "East Asia",
    "southeast_asia": "Southeast Asia",
    "oceania": "Oceania",
}


@dataclass(frozen=True)
class Country:
    code: str
    name: str
    region: str
    gdelt: str  # GDELT's English name

    @property
    def gdelt_query(self) -> str:
        return self.gdelt.lower().replace(" ", "")


_RAW = [
    # code, name, region, gdelt name (None = same as name)
    ("US", "United States", "north_america", None),
    ("CA", "Canada", "north_america", None),
    ("MX", "Mexico", "latin_america", None),
    ("BR", "Brazil", "latin_america", None),
    ("AR", "Argentina", "latin_america", None),
    ("CO", "Colombia", "latin_america", None),
    ("CL", "Chile", "latin_america", None),
    ("PE", "Peru", "latin_america", None),
    ("UY", "Uruguay", "latin_america", None),
    ("VE", "Venezuela", "latin_america", None),
    ("CU", "Cuba", "latin_america", None),
    ("EC", "Ecuador", "latin_america", None),
    ("BO", "Bolivia", "latin_america", None),
    ("GB", "United Kingdom", "western_europe", None),
    ("IE", "Ireland", "western_europe", None),
    ("FR", "France", "western_europe", None),
    ("DE", "Germany", "western_europe", None),
    ("CH", "Switzerland", "western_europe", None),
    ("AT", "Austria", "western_europe", None),
    ("ES", "Spain", "western_europe", None),
    ("PT", "Portugal", "western_europe", None),
    ("IT", "Italy", "western_europe", None),
    ("NL", "Netherlands", "western_europe", None),
    ("BE", "Belgium", "western_europe", None),
    ("LU", "Luxembourg", "western_europe", None),
    ("VA", "Vatican City", "western_europe", "Vatican City"),
    ("DK", "Denmark", "western_europe", None),
    ("SE", "Sweden", "western_europe", None),
    ("NO", "Norway", "western_europe", None),
    ("FI", "Finland", "western_europe", None),
    ("IS", "Iceland", "western_europe", None),
    ("GR", "Greece", "western_europe", None),
    ("CY", "Cyprus", "western_europe", None),
    ("MT", "Malta", "western_europe", None),
    ("LV", "Latvia", "eastern_europe", None),
    ("EE", "Estonia", "eastern_europe", None),
    ("LT", "Lithuania", "eastern_europe", None),
    ("PL", "Poland", "eastern_europe", None),
    ("CZ", "Czechia", "eastern_europe", "Czech Republic"),
    ("SK", "Slovakia", "eastern_europe", None),
    ("HU", "Hungary", "eastern_europe", None),
    ("RO", "Romania", "eastern_europe", None),
    ("BG", "Bulgaria", "eastern_europe", None),
    ("RS", "Serbia", "eastern_europe", None),
    ("HR", "Croatia", "eastern_europe", None),
    ("SI", "Slovenia", "eastern_europe", None),
    ("BA", "Bosnia and Herzegovina", "eastern_europe", None),
    ("MD", "Moldova", "eastern_europe", None),
    ("UA", "Ukraine", "eastern_europe", None),
    ("BY", "Belarus", "eastern_europe", None),
    ("GE", "Georgia", "eastern_europe", None),
    ("AM", "Armenia", "eastern_europe", None),
    ("AZ", "Azerbaijan", "eastern_europe", None),
    ("RU", "Russia", "russia_central_asia", None),
    ("KZ", "Kazakhstan", "russia_central_asia", None),
    ("UZ", "Uzbekistan", "russia_central_asia", None),
    ("KG", "Kyrgyzstan", "russia_central_asia", None),
    ("TJ", "Tajikistan", "russia_central_asia", None),
    ("TM", "Turkmenistan", "russia_central_asia", None),
    ("TR", "Turkey", "middle_east", None),
    ("IL", "Israel", "middle_east", None),
    ("PS", "Palestine", "middle_east", "Occupied Palestinian Territory"),
    ("LB", "Lebanon", "middle_east", None),
    ("SY", "Syria", "middle_east", None),
    ("JO", "Jordan", "middle_east", None),
    ("IQ", "Iraq", "middle_east", None),
    ("IR", "Iran", "middle_east", None),
    ("SA", "Saudi Arabia", "middle_east", None),
    ("AE", "United Arab Emirates", "middle_east", None),
    ("QA", "Qatar", "middle_east", None),
    ("KW", "Kuwait", "middle_east", None),
    ("BH", "Bahrain", "middle_east", None),
    ("OM", "Oman", "middle_east", None),
    ("YE", "Yemen", "middle_east", None),
    ("EG", "Egypt", "middle_east", None),
    ("LY", "Libya", "middle_east", None),
    ("TN", "Tunisia", "middle_east", None),
    ("DZ", "Algeria", "middle_east", None),
    ("MA", "Morocco", "middle_east", None),
    ("NG", "Nigeria", "africa", None),
    ("ZA", "South Africa", "africa", None),
    ("KE", "Kenya", "africa", None),
    ("ET", "Ethiopia", "africa", None),
    ("GH", "Ghana", "africa", None),
    ("CG", "Republic of the Congo", "africa", "Congo"),
    ("CD", "DR Congo", "africa", "Democratic Republic of the Congo"),
    ("SN", "Senegal", "africa", None),
    ("TZ", "Tanzania", "africa", None),
    ("UG", "Uganda", "africa", None),
    ("ZW", "Zimbabwe", "africa", None),
    ("SD", "Sudan", "africa", None),
    ("SO", "Somalia", "africa", None),
    ("IN", "India", "south_asia", None),
    ("PK", "Pakistan", "south_asia", None),
    ("BD", "Bangladesh", "south_asia", None),
    ("NP", "Nepal", "south_asia", None),
    ("LK", "Sri Lanka", "south_asia", None),
    ("AF", "Afghanistan", "south_asia", None),
    ("CN", "China", "east_asia", None),
    ("HK", "Hong Kong", "east_asia", None),
    ("TW", "Taiwan", "east_asia", None),
    ("JP", "Japan", "east_asia", None),
    ("KR", "South Korea", "east_asia", None),
    ("KP", "North Korea", "east_asia", None),
    ("MN", "Mongolia", "east_asia", None),
    ("SG", "Singapore", "southeast_asia", None),
    ("MY", "Malaysia", "southeast_asia", None),
    ("ID", "Indonesia", "southeast_asia", None),
    ("TH", "Thailand", "southeast_asia", None),
    ("VN", "Vietnam", "southeast_asia", None),
    ("PH", "Philippines", "southeast_asia", None),
    ("MM", "Myanmar", "southeast_asia", "Burma"),
    ("KH", "Cambodia", "southeast_asia", None),
    ("AU", "Australia", "oceania", None),
    ("NZ", "New Zealand", "oceania", None),
]

COUNTRIES: dict[str, Country] = {
    code: Country(code, name, region, gdelt or name) for code, name, region, gdelt in _RAW
}
_BY_NAME: dict[str, Country] = {}
for _c in COUNTRIES.values():
    _BY_NAME[_c.name.lower()] = _c
    _BY_NAME[_c.gdelt.lower()] = _c


# Capital coordinates: where unregistered outlets are pinned on the map.
CAPITALS: dict[str, tuple[float, float]] = {
    "US": (38.90, -77.04), "CA": (45.42, -75.70), "MX": (19.43, -99.13), "BR": (-15.79, -47.88),
    "AR": (-34.60, -58.38), "CO": (4.71, -74.07), "CL": (-33.45, -70.67), "PE": (-12.05, -77.04),
    "UY": (-34.90, -56.16), "VE": (10.48, -66.90), "CU": (23.11, -82.37), "EC": (-0.18, -78.47),
    "BO": (-16.49, -68.12), "GB": (51.51, -0.13), "IE": (53.35, -6.26), "FR": (48.86, 2.35),
    "DE": (52.52, 13.40), "CH": (46.95, 7.45), "AT": (48.21, 16.37), "ES": (40.42, -3.70),
    "PT": (38.72, -9.14), "IT": (41.90, 12.50), "NL": (52.37, 4.90), "BE": (50.85, 4.35),
    "LU": (49.61, 6.13), "VA": (41.90, 12.45), "DK": (55.68, 12.57), "SE": (59.33, 18.07),
    "NO": (59.91, 10.75), "FI": (60.17, 24.94), "IS": (64.15, -21.94), "GR": (37.98, 23.73),
    "CY": (35.17, 33.36), "MT": (35.90, 14.51), "LV": (56.95, 24.11), "EE": (59.44, 24.75),
    "LT": (54.69, 25.28), "PL": (52.23, 21.01), "CZ": (50.08, 14.44), "SK": (48.15, 17.11),
    "HU": (47.50, 19.04), "RO": (44.43, 26.10), "BG": (42.70, 23.32), "RS": (44.79, 20.45),
    "HR": (45.81, 15.98), "SI": (46.06, 14.51), "BA": (43.86, 18.41), "MD": (47.01, 28.86),
    "UA": (50.45, 30.52), "BY": (53.90, 27.56), "GE": (41.72, 44.79), "AM": (40.18, 44.51),
    "AZ": (40.41, 49.87), "RU": (55.76, 37.62), "KZ": (51.17, 71.45), "UZ": (41.30, 69.24),
    "KG": (42.87, 74.59), "TJ": (38.56, 68.79), "TM": (37.96, 58.33), "TR": (39.93, 32.86),
    "IL": (31.77, 35.21), "PS": (31.90, 35.20), "LB": (33.89, 35.50), "SY": (33.51, 36.28),
    "JO": (31.95, 35.93), "IQ": (33.31, 44.37), "IR": (35.69, 51.39), "SA": (24.71, 46.68),
    "AE": (24.45, 54.38), "QA": (25.29, 51.53), "KW": (29.38, 47.99), "BH": (26.23, 50.59),
    "OM": (23.59, 58.41), "YE": (15.37, 44.19), "EG": (30.04, 31.24), "LY": (32.89, 13.19),
    "TN": (36.81, 10.18), "DZ": (36.75, 3.06), "MA": (34.02, -6.84), "NG": (9.08, 7.40),
    "ZA": (-25.75, 28.19), "KE": (-1.29, 36.82), "ET": (9.03, 38.74), "GH": (5.60, -0.19),
    "CG": (-4.26, 15.24), "CD": (-4.32, 15.31), "SN": (14.72, -17.47), "TZ": (-6.16, 35.75),
    "UG": (0.35, 32.58), "ZW": (-17.83, 31.05), "SD": (15.50, 32.56), "SO": (2.05, 45.32),
    "IN": (28.61, 77.21), "PK": (33.68, 73.05), "BD": (23.81, 90.41), "NP": (27.72, 85.32),
    "LK": (6.93, 79.86), "AF": (34.56, 69.21), "CN": (39.90, 116.40), "HK": (22.32, 114.17),
    "TW": (25.03, 121.57), "JP": (35.68, 139.69), "KR": (37.57, 126.98), "KP": (39.04, 125.76),
    "MN": (47.89, 106.91), "SG": (1.35, 103.82), "MY": (3.14, 101.69), "ID": (-6.21, 106.85),
    "TH": (13.76, 100.50), "VN": (21.03, 105.85), "PH": (14.60, 120.98), "MM": (19.76, 96.08),
    "KH": (11.56, 104.93), "AU": (-35.28, 149.13), "NZ": (-41.29, 174.78),
}


def country(code: str | None) -> Country | None:
    return COUNTRIES.get((code or "").upper())


# ccTLDs used as generic domains worldwide; they say nothing about where an outlet is based.
_GENERIC_TLDS = {"io", "co", "tv", "me", "ai", "ly", "fm", "to", "cc", "ws", "gg", "am", "la"}
_TLD_ALIASES = {"uk": "GB"}


def country_from_domain(host: str | None) -> Country | None:
    """Best guess at an outlet's country from its domain (yna.co.kr → KR). None for .com etc."""
    labels = (host or "").lower().rstrip(".").split(".")
    if len(labels) < 2:
        return None
    tld = labels[-1]
    if tld in _GENERIC_TLDS:
        return None
    return country(_TLD_ALIASES.get(tld, tld.upper()))


def country_by_name(name: str | None) -> Country | None:
    return _BY_NAME.get((name or "").strip().lower())


# GDELT `sourcelang:` names for ISO 639-1 codes.
GDELT_LANGUAGES = {
    "en": "english", "ru": "russian", "zh": "chinese", "ko": "korean", "ja": "japanese",
    "ar": "arabic", "fa": "persian", "tr": "turkish", "he": "hebrew", "es": "spanish",
    "pt": "portuguese", "fr": "french", "de": "german", "it": "italian", "nl": "dutch",
    "pl": "polish", "uk": "ukrainian", "lv": "latvian", "lt": "lithuanian", "et": "estonian",
    "hi": "hindi", "ur": "urdu", "bn": "bengali", "id": "indonesian", "vi": "vietnamese",
    "th": "thai", "sv": "swedish", "no": "norwegian", "fi": "finnish", "hu": "hungarian",
    "ro": "romanian", "cs": "czech", "el": "greek", "sr": "serbian", "ka": "georgian",
}
LANGUAGE_BY_GDELT = {v: k for k, v in GDELT_LANGUAGES.items()}
