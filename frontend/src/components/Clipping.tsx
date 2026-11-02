import { ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";
import type { Perspective } from "../api";
import { countryName, ownershipClass, ownershipLabel, shortOutlet } from "../lib/world";

// The outlet's language field is the site's, not the headline's: a Korean headline on an "en" site still needs upright type.
const LATIN = /^[\p{Script=Latin}\p{P}\p{N}\p{S}\s]*$/u;
const headlineLang = (text: string, lang: string | null) => (LATIN.test(text) ? lang ?? "en" : lang && lang !== "en" ? lang : "und");

/** One outlet's take: its name set like a small masthead, a dateline, the framing summary and a link. */
export function Clipping({ p, showStory }: { p: Perspective; showStory?: boolean }) {
  return (
    <article className="clipping">
      <OutletLine name={p.outlet_name} country={p.country} ownership={p.ownership} />
      {showStory && <p className="label muted" style={{ marginTop: "0.55rem" }}>{p.story}</p>}
      {p.headline && p.headline !== p.outlet_name && (
        <p className="clipping-headline" lang={headlineLang(p.headline, p.language)}>“{p.headline}”</p>
      )}
      <p className="clipping-summary">{p.summary}</p>
      <a className="clipping-link" href={p.url} target="_blank" rel="noreferrer noopener">
        {p.domain}<ArrowUpRight size={14} aria-hidden="true" />
      </a>
    </article>
  );
}

export function OutletLine({ name, country, ownership, extra }: {
  name: string; country: string | null; ownership: string | null; extra?: ReactNode;
}) {
  return (
    <>
      <h4 className="masthead-name" style={{ margin: 0 }}>{shortOutlet(name)}</h4>
      <p className="dateline">
        <span>{countryName(country)}</span>
        <span aria-hidden="true">·</span>
        <span className={ownershipClass(ownership)}>{ownershipLabel(ownership)}</span>
        {extra}
      </p>
    </>
  );
}
