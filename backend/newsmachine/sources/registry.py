"""Loads the curated outlet registry and resolves arbitrary domains to outlets."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from newsmachine.sources.countries import REGIONS, country

REGISTRY_FILE = Path(__file__).with_name("outlets.yaml")
OWNERSHIP = ("public", "state", "private", "nonprofit")
RELIABILITY = ("high", "mixed", "low")


@dataclass(frozen=True)
class Outlet:
    id: str
    name: str
    domain: str
    country: str
    city: str
    lat: float
    lng: float
    lang: str
    ownership: str
    reliability: str
    wire: bool = False
    route: str = "auto"
    notes: str = ""
    feeds: tuple[str, ...] = ()
    listing: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()  # other domains the outlet publishes on

    @property
    def domains(self) -> tuple[str, ...]:
        return (host_of(self.domain), *(host_of(a) for a in self.aliases))

    @property
    def region(self) -> str:
        c = country(self.country)
        return c.region if c else "unknown"

    @property
    def country_name(self) -> str:
        c = country(self.country)
        return c.name if c else self.country

    def profile(self) -> dict:
        """Compact description handed to the model."""
        data = {
            "id": self.id, "name": self.name, "domain": self.domain,
            "country": self.country, "country_name": self.country_name,
            "region": REGIONS.get(self.region, self.region), "language": self.lang,
            "ownership": self.ownership, "reliability": self.reliability,
            "wire_service": self.wire, "needs_tor": self.route != "auto",
            "has_feed": bool(self.feeds or self.listing),
        }
        if self.notes:
            data["notes"] = self.notes
        return data


def host_of(url_or_domain: str) -> str:
    value = url_or_domain.strip().lower()
    host = urlsplit(value).hostname if "//" in value else value.split("/")[0]
    host = host or ""
    return host[4:] if host.startswith("www.") else host


@dataclass
class Registry:
    outlets: list[Outlet]
    by_id: dict[str, Outlet] = field(init=False)

    def __post_init__(self) -> None:
        self.by_id = {o.id: o for o in self.outlets}

    def get(self, outlet_id: str) -> Outlet | None:
        return self.by_id.get(outlet_id)

    def for_url(self, url_or_domain: str) -> Outlet | None:
        """The outlet whose registered domain is the host or a parent of it (longest match wins)."""
        host = host_of(url_or_domain)
        best: Outlet | None = None
        best_len = 0
        for outlet in self.outlets:
            for d in outlet.domains:
                if (host == d or host.endswith("." + d)) and len(d) > best_len:
                    best, best_len = outlet, len(d)
        return best

    def filter(self, *, countries: list[str] | None = None, regions: list[str] | None = None,
               ownership: list[str] | None = None, languages: list[str] | None = None) -> list[Outlet]:
        result = self.outlets
        if countries:
            wanted = {c.upper() for c in countries}
            result = [o for o in result if o.country in wanted]
        if regions:
            result = [o for o in result if o.region in regions]
        if ownership:
            result = [o for o in result if o.ownership in ownership]
        if languages:
            result = [o for o in result if o.lang in languages]
        return result


def load_registry(path: Path = REGISTRY_FILE) -> Registry:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    outlets = []
    seen: set[str] = set()
    for entry in raw["outlets"]:
        entry = dict(entry)
        entry["feeds"] = tuple(entry.get("feeds") or ())
        entry["listing"] = tuple(entry.get("listing") or ())
        entry["aliases"] = tuple(entry.get("aliases") or ())
        entry["country"] = str(entry["country"]).upper()
        entry["lang"] = str(entry["lang"])
        outlet = Outlet(**entry)
        if outlet.id in seen:
            raise ValueError(f"duplicate outlet id {outlet.id}")
        if outlet.ownership not in OWNERSHIP or outlet.reliability not in RELIABILITY:
            raise ValueError(f"bad ownership/reliability for {outlet.id}")
        if country(outlet.country) is None:
            raise ValueError(f"unknown country {outlet.country} for {outlet.id}")
        if not (outlet.route == "auto" or outlet.route == "tor" or outlet.route.startswith("tor:")):
            raise ValueError(f"bad route for {outlet.id}")
        seen.add(outlet.id)
        outlets.append(outlet)
    return Registry(outlets)


@lru_cache
def get_registry() -> Registry:
    return load_registry()
