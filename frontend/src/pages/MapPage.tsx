import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import type { FeatureCollection } from "geojson";
import { ArrowLeft, ArrowUpRight, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import countries110 from "world-atlas/countries-110m.json";
import { api, type Ownership, type Perspective } from "../api";
import { OutletLine } from "../components/Clipping";
import { ErrorNote, Folio, Loading } from "../components/Shell";
import { plural } from "../lib/format";
import { t } from "../lib/i18n";
import { useLoad } from "../lib/useLoad";
import { countryName, ownershipName, regionName } from "../lib/world";

// MapLibre looks for its worker next to its own module, which bundling moves; point it at the copied file.
maplibregl.setWorkerUrl(workerUrl);

const OWNERS: Ownership[] = ["state", "public", "private", "nonprofit"];

interface Outlet {
  name: string;
  country: string | null;
  region: string | null;
  ownership: Ownership | null;
  lat: number | null;
  lng: number | null;
  takes: Perspective[];
}

interface Place {
  key: string;
  lat: number;
  lng: number;
  outlets: Outlet[];
}

function groupOutlets(takes: Perspective[]): Outlet[] {
  const by = new Map<string, Outlet>();
  for (const p of takes) {
    const o = by.get(p.outlet_name) ?? {
      name: p.outlet_name, country: p.country, region: p.region, ownership: p.ownership, lat: p.lat, lng: p.lng, takes: [],
    };
    o.takes.push(p);
    by.set(p.outlet_name, o);
  }
  return [...by.values()].sort((a, b) => b.takes.length - a.takes.length);
}

type Ring = number[][];

/** One pin per paper. Papers from the same country are spread out inside that country's outline, in a sunflower
 *  pattern around its point (biggest papers nearest the middle), instead of stacking on one spot. */
function groupPlaces(outlets: Outlet[]): Place[] {
  const byCountry = new Map<string, Outlet[]>();
  for (const o of outlets) {
    if (o.lat == null || o.lng == null) continue;
    const key = o.country ?? `${o.lat.toFixed(1)},${o.lng.toFixed(1)}`;
    byCountry.set(key, [...(byCountry.get(key) ?? []), o]);
  }
  const places: Place[] = [];
  for (const group of byCountry.values()) {
    const lat = group[0].lat!, lng = group[0].lng!;
    spread(lng, lat, group.length).forEach(([x, y], i) => {
      const o = group[i];
      places.push({ key: o.name, lat: y, lng: x > 180 ? x - 360 : x, outlets: [o] });
    });
  }
  return places;
}

function spread(lng: number, lat: number, n: number): number[][] {
  if (n === 1) return [[lng, lat]];
  const shape = shapeAt(lng, lat);
  const cos = Math.max(Math.cos((lat * Math.PI) / 180), 0.2);
  // Spacing so the papers fill most of the country, within sensible limits (degrees of latitude).
  const step = Math.min(Math.max(Math.sqrt(((shape ? ringArea(shape[0]) : 4) * 0.9) / n), 0.3), 3);
  const points: number[][] = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let k = 0; points.length < n && k < n * 40; k++) {
    const r = step * 0.6 * Math.sqrt(k);
    const p = [lng + (r * Math.cos(k * golden)) / cos, lat + r * Math.sin(k * golden)];
    if (!shape || inside(p, shape)) points.push(p);
  }
  // A country too small or oddly shaped for them all: the rest go round its point regardless of borders.
  for (let k = 1; points.length < n; k++) {
    const r = 0.3 * Math.sqrt(k);
    points.push([lng + (r * Math.cos(k * golden)) / cos, lat + r * Math.sin(k * golden)]);
  }
  return points;
}

let landCache: FeatureCollection | null = null;
function land() {
  if (!landCache) {
    const topo = countries110 as unknown as Topology<{ countries: GeometryCollection }>;
    landCache = withoutDatelineSeams(feature(topo, topo.objects.countries) as FeatureCollection);
  }
  return landCache;
}

/** The country polygon (outer ring and holes) that contains this point, if any. */
function shapeAt(lng: number, lat: number): Ring[] | null {
  for (const f of land().features) {
    const g = f.geometry;
    const polys = g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
    for (const poly of polys) {
      if (inside([lng, lat], poly) || inside([lng + 360, lat], poly)) return poly;
    }
  }
  return null;
}

function inRing([x, y]: number[], ring: Ring) {
  let hit = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

function inside(p: number[], poly: Ring[]) {
  const q = p[0] < 0 && poly[0].some(([x]) => x > 180) ? [p[0] + 360, p[1]] : p;
  return inRing(q, poly[0]) && !poly.slice(1).some((hole) => inRing(q, hole));
}

/** Area in square degrees of latitude (longitude shrunk by latitude). */
function ringArea(ring: Ring) {
  const cos = Math.cos((ring[0][1] * Math.PI) / 180);
  let a = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) a += (ring[j][0] - ring[i][0]) * (ring[j][1] + ring[i][1]);
  return Math.abs(a / 2) * cos;
}

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function placeName(place: Place) {
  const names = new Set(place.outlets.map((o) => countryName(o.country)));
  return [...names].join(" / ");
}

export default function MapPage() {
  const id = Number(useParams().id);
  const { data: report, error, reload } = useLoad(() => api.report(id), [id]);
  const [story, setStory] = useState("");
  const [region, setRegion] = useState("");
  const [owners, setOwners] = useState<Set<string>>(new Set([...OWNERS, "unknown"]));
  const [view, setView] = useState<"map" | "list">("map");
  const [selected, setSelected] = useState<string | null>(null);

  const takes = useMemo(() => (report?.perspectives ?? []).filter((p) =>
    (!story || p.story === story) && (!region || p.region === region) && owners.has(p.ownership ?? "unknown")),
  [report, story, region, owners]);
  const outlets = useMemo(() => groupOutlets(takes), [takes]);
  const places = useMemo(() => groupPlaces(outlets), [outlets]);
  const regions = useMemo(() => [...new Set((report?.perspectives ?? []).map((p) => p.region).filter(Boolean))] as string[], [report]);
  const selectedPlace = places.find((p) => p.key === selected) ?? null;

  if (error) return <><Folio left={t("The map")} /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!report) return <><Folio left={t("The map")} /><div className="page"><Loading /></div></>;

  const toggleOwner = (o: string) => {
    const next = new Set(owners);
    if (next.has(o)) next.delete(o); else next.add(o);
    setOwners(next);
  };

  return (
    <div className="map-page">
      <Folio wide left={<Link to={`/reports/${report.id}`}><ArrowLeft size={14} aria-hidden="true" />{report.topic_name}</Link>}
        right={plural(outlets.length, "paper")} />
      <div className="map-controls">
        <div style={{ display: "flex", gap: "0.5rem" }}>
          <label style={{ flex: 1 }}>
            <span className="sr-only" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>{t("Story")}</span>
            <select className="select" value={story} onChange={(e) => { setStory(e.target.value); setSelected(null); }}>
              <option value="">{t("All stories")}</option>
              {(report.data.stories ?? []).map((s) => <option key={s.key} value={s.title}>{s.title}</option>)}
            </select>
          </label>
          <div className="segmented" role="group" aria-label={t("View")}>
            <button aria-pressed={view === "map"} onClick={() => setView("map")}>{t("Map")}</button>
            <button aria-pressed={view === "list"} onClick={() => setView("list")}>{t("List")}</button>
          </div>
        </div>
        <div className="chips" role="group" aria-label={t("Region")}>
          <button className="chip" aria-pressed={!region} onClick={() => setRegion("")}>{t("Everywhere")}</button>
          {regions.map((r) => (
            <button key={r} className="chip" aria-pressed={region === r} onClick={() => { setRegion(region === r ? "" : r); setSelected(null); }}>
              {regionName(r)}
            </button>
          ))}
        </div>
      </div>
      <div className="map-wrap">
        {view === "map" ? (
          <>
            <WorldMap places={places} selected={selected} onSelect={setSelected} />
            <div className="legend" role="group" aria-label={t("Ownership")}>
              {OWNERS.map((o) => (
                <button key={o} aria-pressed={owners.has(o)} onClick={() => toggleOwner(o)} className={`own own-${o}`}>{ownershipName(o)}</button>
              ))}
            </div>
            {selectedPlace && (
              <aside className="sheet" aria-label={placeName(selectedPlace)}>
                <div className="sheet-head">
                  <h2>{placeName(selectedPlace)} <span className="muted" style={{ font: "500 0.875rem var(--sans)" }}>· {plural(selectedPlace.outlets.length, "paper")}</span></h2>
                  <button className="icon-btn" onClick={() => setSelected(null)} aria-label={t("Close")}><X size={20} /></button>
                </div>
                {selectedPlace.outlets.map((o) => <OutletTakes key={o.name} outlet={o} showStory={!story} />)}
              </aside>
            )}
          </>
        ) : (
          <div style={{ position: "absolute", inset: 0, overflowY: "auto" }}>
            <OutletList outlets={outlets} showStory={!story} />
          </div>
        )}
      </div>
    </div>
  );
}

function OutletTakes({ outlet, showStory }: { outlet: Outlet; showStory: boolean }) {
  return (
    <article className="clipping">
      <OutletLine name={outlet.name} country={outlet.country} ownership={outlet.ownership} />
      {outlet.takes.map((t) => (
        <div className="take" key={t.id}>
          {showStory && <p className="label">{t.story}</p>}
          <p className="clipping-summary">{t.summary}</p>
          <a className="clipping-link" href={t.url} target="_blank" rel="noreferrer noopener">{t.domain}<ArrowUpRight size={14} aria-hidden="true" /></a>
        </div>
      ))}
    </article>
  );
}

function OutletList({ outlets, showStory }: { outlets: Outlet[]; showStory: boolean }) {
  const byRegion = new Map<string, Outlet[]>();
  for (const o of outlets) byRegion.set(o.region ?? "other", [...(byRegion.get(o.region ?? "other") ?? []), o]);
  const groups = [...byRegion.entries()].sort((a, b) => b[1].length - a[1].length);
  return (
    <div className="page">
      {!outlets.length && <p className="note">{t("No papers match these filters.")}</p>}
      {groups.map(([region, list]) => (
        <section key={region} className="region-group">
          <span className="label">{regionName(region === "other" ? null : region)} · {list.length}</span>
          {list.map((o) => <OutletTakes key={o.name} outlet={o} showStory={showStory} />)}
        </section>
      ))}
    </div>
  );
}

function pinElement(place: Place, onSelect: (key: string) => void) {
  const el = document.createElement("button");
  const o = place.outlets[0];
  el.className = "pin pin-one";
  el.setAttribute("aria-label", `${o.name}, ${countryName(o.country)}`);
  el.title = o.name;
  el.style.background = cssVar(`--own-${o.ownership ?? "private"}`) || "#888";
  el.addEventListener("click", (e) => { e.stopPropagation(); onSelect(place.key); });
  return el;
}

/** Drop Antarctica and unwrap rings that cross the date line (Russia, Fiji, Alaska), which otherwise draw
 *  lines straight across the map. */
function withoutDatelineSeams(fc: FeatureCollection): FeatureCollection {
  const fixRing = (ring: number[][]) => {
    const crosses = ring.some(([x]) => x > 100) && ring.some(([x]) => x < -100);
    return crosses ? ring.map(([x, y]) => [x < 0 ? x + 360 : x, y]) : ring;
  };
  return {
    ...fc,
    features: fc.features.filter((f) => f.id !== "010").map((f) => {
      const g = f.geometry;
      if (g.type === "Polygon") return { ...f, geometry: { ...g, coordinates: g.coordinates.map(fixRing) } };
      if (g.type === "MultiPolygon") return { ...f, geometry: { ...g, coordinates: g.coordinates.map((poly) => poly.map(fixRing)) } };
      return f;
    }),
  };
}

function WorldMap({ places, selected, onSelect }: { places: Place[]; selected: string | null; onSelect: (k: string | null) => void }) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const markers = useRef<Map<string, { marker: maplibregl.Marker; el: HTMLElement }>>(new Map());
  const fitted = useRef(false);

  useEffect(() => {
    const m = new maplibregl.Map({
      container: container.current!,
      style: {
        version: 8,
        sources: { countries: { type: "geojson", data: land(), attribution: "Natural Earth" } },
        layers: [
          { id: "sea", type: "background", paint: { "background-color": cssVar("--paper") } },
          { id: "land", type: "fill", source: "countries", paint: { "fill-color": cssVar("--land") } },
          { id: "borders", type: "line", source: "countries", paint: { "line-color": cssVar("--land-line"), "line-width": 0.6 } },
        ],
      },
      center: [60, 30],
      zoom: 0.8,
      minZoom: 0.5,
      maxZoom: 7,
      renderWorldCopies: false,
      dragRotate: false,
      pitchWithRotate: false,
      attributionControl: { compact: true },
    });
    m.touchZoomRotate.disableRotation();
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.on("click", () => onSelect(null));
    map.current = m;
    return () => { m.remove(); map.current = null; markers.current.clear(); fitted.current = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = map.current;
    if (!m) return;
    for (const { marker } of markers.current.values()) marker.remove();
    markers.current.clear();
    for (const place of places) {
      const el = pinElement(place, onSelect);
      const marker = new maplibregl.Marker({ element: el }).setLngLat([place.lng, place.lat]).addTo(m);
      markers.current.set(place.key, { marker, el });
    }
    if (!fitted.current && places.length) {
      const bounds = new maplibregl.LngLatBounds();
      places.forEach((p) => bounds.extend([p.lng, p.lat]));
      m.fitBounds(bounds, { padding: 60, maxZoom: 4, duration: 0 });
      if (m.getZoom() <= m.getMinZoom() + 0.05) {
        // Too wide to fit (a phone can't show the whole world): centre on where the papers are instead.
        const weight = (p: Place) => p.outlets.length;
        const total = places.reduce((n, p) => n + weight(p), 0);
        const rad = Math.PI / 180;
        const x = places.reduce((n, p) => n + weight(p) * Math.cos(p.lng * rad), 0);
        const y = places.reduce((n, p) => n + weight(p) * Math.sin(p.lng * rad), 0);
        const lat = places.reduce((n, p) => n + weight(p) * p.lat, 0) / total;
        m.jumpTo({ center: [Math.atan2(y, x) / rad, lat], zoom: 1.3 });
      }
      fitted.current = true;
    }
  }, [places]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    for (const [key, { el }] of markers.current) el.setAttribute("aria-pressed", String(key === selected));
  }, [selected, places]);

  return <div ref={container} className="map" role="region" aria-label={t("World map of outlets")} />;
}
