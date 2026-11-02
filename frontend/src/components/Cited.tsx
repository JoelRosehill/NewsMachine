import { Fragment } from "react";
import type { Source } from "../api";

/** Renders model text whose citations look like "E44" or "(E3, E78)" as numbered source links. */
export function Cited({ text, sources }: { text: string; sources: Map<number, Source> }) {
  const parts = text.split(/(\(?\bE\d+(?:\s*,\s*E\d+)*\)?)/g);
  return (
    <>
      {parts.map((part, i) => {
        const ids = part.match(/E(\d+)/g);
        if (!ids || !/^\(?\bE\d+/.test(part)) return <Fragment key={i}>{part}</Fragment>;
        const found = ids.map((id) => sources.get(Number(id.slice(1)))).filter((s): s is Source => !!s);
        if (!found.length) return null;
        return (
          <sup className="cite" key={i}>
            {found.map((s, j) => (
              <Fragment key={s.n}>
                {j > 0 && ","}
                <a href={s.url} target="_blank" rel="noreferrer noopener" title={`${s.outlet}: ${s.title}`}>{s.n}</a>
              </Fragment>
            ))}
          </sup>
        );
      })}
    </>
  );
}

export const sourceIndex = (sources: Source[] = []) => new Map(sources.map((s) => [s.evidence_id, s]));

/** Split "1) … 2) …" lists the model writes inline into separate items. */
export const splitNumbered = (text: string) => text.split(/\s*(?=\b\d\)\s)/).map((t) => t.trim()).filter(Boolean);
