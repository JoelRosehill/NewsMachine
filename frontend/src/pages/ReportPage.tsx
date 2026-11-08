import { ArrowLeft, Check, ChevronDown, Download, Languages, Map as MapIcon, Pin, PinOff, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Claim, type Perspective, type QualityCheck, type Report, type ReportStory, type SectionNote, type Source, type Translation } from "../api";
import { Cited, sourceIndex, splitNumbered } from "../components/Cited";
import { Clipping } from "../components/Clipping";
import ShareButton from "../components/ShareButton";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { dateTime, displayTitle, folioDate, plural } from "../lib/format";
import { t } from "../lib/i18n";
import { isGuest } from "../lib/role";
import { useLoad } from "../lib/useLoad";
import { CLAIM_STATUS, claimCount, claimLabel, regionName } from "../lib/world";

const translating = (tr: Translation | null | undefined) => !!tr && (tr.status === "pending" || tr.status === "running");

export default function ReportPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const [poll, setPoll] = useState<number | false>(false);
  const { data: report, error, reload, setData } = useLoad(() => api.report(id), [id], poll);

  useEffect(() => {
    if (report && !report.read_at && !isGuest()) api.updateReport(report.id, { read: true }).catch(() => undefined);
  }, [report?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  // While the report is being translated, fetch it again every few seconds: the text fills in as it arrives.
  useEffect(() => setPoll(translating(report?.translation) ? 4000 : false), [report?.translation?.status]);

  if (error) return <><Folio left={t("Report")} /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!report) return <><Folio left={t("Report")} /><div className="page"><Loading /></div></>;

  const patch = async (body: { pinned?: boolean; read?: boolean }) => {
    const updated = await api.updateReport(report.id, body);
    setData({ ...report, ...updated });
  };
  const remove = async () => {
    if (!window.confirm(t("Delete this report? Its map and sources go with it."))) return;
    await api.deleteReport(report.id);
    navigate("/archive");
  };

  return (
    <>
      <Folio left={isGuest() ? report.topic_name : <Link to={`/topics/${report.topic_id}`}>{report.topic_name}</Link>}
        right={folioDate(report.created_at)} />
      <main className={`page${report.perspectives.length ? " has-map-link" : ""}`}>
        <ReportView report={report} />
        <div className="toolbar" style={{ borderTop: "1px solid var(--rule)", marginTop: "2.4rem", paddingTop: "0.6rem" }}>
          {!isGuest() && <>
            <button className="text-btn" onClick={() => patch({ pinned: !report.pinned })}>
              {report.pinned ? <><PinOff size={15} />{t("Unpin")}</> : <><Pin size={15} />{t("Pin")}</>}
            </button>
            <button className="text-btn" onClick={() => patch({ read: false })}>{t("Mark unread")}</button>
          </>}
          <a className="text-btn" href={api.markdownUrl(report.id)}><Download size={15} />Markdown</a>
          {!isGuest() && <button className="text-btn red" onClick={remove}><Trash2 size={15} />{t("Delete")}</button>}
        </div>
        <Link className="text-btn" to="/archive" style={{ marginTop: "0.6rem" }}><ArrowLeft size={15} />{t("All reports")}</Link>
      </main>
    </>
  );
}

function TranslationNote({ tr }: { tr: Translation | null }) {
  if (!tr || tr.status === "done") return null;
  if (tr.status === "failed") {
    return <p className="note translation-note"><Languages size={15} aria-hidden="true" />{t("The translation didn’t work this time; showing the English original. It will be tried again later.")}</p>;
  }
  const pct = tr.total ? Math.round((100 * tr.done) / tr.total) : 0;
  return (
    <p className="note translation-note" role="status">
      <Languages size={15} aria-hidden="true" />
      {t("Translating into Latvian… {pct}%. The text fills in as you read.", { pct })}
    </p>
  );
}

function ReportView({ report }: { report: Report }) {
  const data = report.data;
  const sources = useMemo(() => sourceIndex(data.sources), [data.sources]);
  const stories = data.stories ?? [];
  const outletCount = new Set(report.perspectives.map((p) => p.outlet_name)).size;
  const paperCountries = new Set(report.perspectives.map((p) => p.country).filter(Boolean)).size;
  const views = data.perspectives ?? {};
  const [open, setOpen] = useState<Set<string>>(() => new Set(stories[0] ? [stories[0].key] : []));
  const toggle = useCallback((key: string) => setOpen((prev) => {
    const next = new Set(prev);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  }), []);
  const notes = useMemo(() => new Map((data.digest?.notes ?? []).map((n) => [n.id, n])), [data.digest]);
  const watch = data.digest?.watch ?? [];
  const newCount = stories.filter((s) => s.status === "new").length;
  const updateCount = stories.filter((s) => s.status === "update").length;

  return (
    <article>
      <div className="headline-row">
        <h1 className="headline">{displayTitle(report.title, report.topic_name)}</h1>
        {!isGuest() && <ShareButton reportId={report.id} title={report.title} />}
      </div>
      <p className="byline">
        {t("Filed {when}", { when: dateTime(report.created_at) })} · {plural(stories.length, "story", "stories")} ·{" "}
        {t("{papers} from {countries}", { papers: plural(outletCount, "paper"), countries: plural(paperCountries, "country", "countries") })}
        {report.pinned && <> · <b>{t("Pinned")}</b></>}
      </p>
      <TranslationNote tr={report.translation} />
      <p className="lead">{report.tldr}</p>
      {report.perspectives.length > 0 && (
        <Link className="line-link map-link" to={`/reports/${report.id}/map`}>
          {t("All {n} papers on the map", { n: outletCount })}<MapIcon size={18} aria-hidden="true" />
        </Link>
      )}
      <hr className="double-rule" />

      {stories.length === 0 ? (
        <p className="lead">{t("Nothing new since the last report.")}</p>
      ) : (
        <>
          <SectionHead aside={t("{new} new · {updated} updated", { new: newCount, updated: updateCount })}>
            {t("The stories")}
          </SectionHead>
          {stories.map((story) => (
            <StoryItem key={story.key} story={story} reportId={report.id} open={open.has(story.key)} onToggle={toggle} sources={sources}
              claims={(data.claims ?? []).filter((c) => c.story_key === story.key)}
              takes={report.perspectives.filter((p) => p.story === story.title)} />
          ))}
        </>
      )}

      <NoteGroup title={t("How the world sees it")} notes={notes} sources={sources}
        items={(views.regions ?? []).map((r) => ({ id: `R:${r.region}`, label: regionName(r.region), text: r.summary }))} />
      <NoteGroup title={t("Where the narratives clash")} notes={notes} sources={sources}
        items={splitNumbered(views.fault_lines ?? "").map((text, i) => ({ id: `F${i + 1}`, text }))} />
      <NoteGroup title={t("What nearly everyone agrees on")} notes={notes} sources={sources}
        items={views.consensus ? [{ id: "C", text: views.consensus }] : []} />
      <NoteGroup title={t("Blindspots")} notes={notes} sources={sources}
        items={(views.blindspots ?? []).map((b, i) => ({
          id: `B${i + 1}`, label: b.regions?.length ? b.regions.map(regionName).join(", ") : undefined, text: b.description,
        }))} />

      {watch.length > 0 && (
        <>
          <SectionHead>{t("What to watch")}</SectionHead>
          <ul className="watch">
            {watch.map((w, i) => <li key={i}><Cited text={w} sources={sources} /></li>)}
          </ul>
        </>
      )}

      {report.html && <FullReport html={report.html} sourceCount={data.sources?.length ?? 0} />}
      {report.quality.score != null && (
        <QualityChecks checks={report.quality.checks} passed={report.quality.passed!} total={report.quality.total!} />
      )}
    </article>
  );
}

function tally(claims: Claim[]) {
  const counts = new Map<string, number>();
  claims.forEach((c) => counts.set(c.status, (counts.get(c.status) ?? 0) + 1));
  return Object.keys(CLAIM_STATUS).filter((k) => counts.has(k)).map((k) => claimCount(k, counts.get(k)!));
}

function StoryItem({ story, reportId, open, onToggle, claims, takes, sources }: {
  story: ReportStory; reportId: number; open: boolean; onToggle: (key: string) => void; claims: Claim[]; takes: Perspective[];
  sources: Map<number, Source>;
}) {
  const bodyId = `story-body-${story.key}`;
  const counts = tally(claims);
  return (
    <section className="story" data-open={open} id={`story-${story.key}`}>
      <div className="story-head">
        <button className="story-toggle" aria-expanded={open} aria-controls={bodyId} onClick={() => onToggle(story.key)}>
          <h3><span className={`label status-${story.status} run-in`}>{story.status === "new" ? t("New") : t("Update")}</span>{story.title}</h3>
          <span className="story-meta">{plural(takes.length, "take")}{counts.length > 0 && <> · {counts.join(" · ")}</>}</span>
        </button>
        {!isGuest() && <ShareButton reportId={reportId} storyKey={story.key} title={story.title} />}
        {/* The chevron repeats the toggle for taps at the end of the row; the title button carries the state for readers. */}
        <button type="button" className="story-chev" tabIndex={-1} aria-hidden="true" onClick={() => onToggle(story.key)}>
          <ChevronDown className="chev" size={20} aria-hidden="true" />
        </button>
      </div>
      {open && (
        <div className="story-body" id={bodyId}>
          {/* The story itself, boxed: where it ends, the outlets' own reports begin. */}
          <div className="story-text">
            {story.status === "update" && story.what_changed && (
              <p className="changed"><b className="label" style={{ marginRight: "0.4rem" }}>{t("What changed")}</b>{story.what_changed}</p>
            )}
            <p><Cited text={story.text ?? story.summary} sources={sources} /></p>
          </div>
          {takes.length > 0 && (
            <Fold title={t("How {papers} reported it", { papers: plural(new Set(takes.map((p) => p.outlet_name)).size, "paper") })}>
              <Takes takes={takes} />
            </Fold>
          )}
          {claims.length > 0 && (
            <Fold title={`${t("Claims checked")} · ${claims.length}`} meta={counts.join(" · ")}>
              <Claims claims={claims} sources={sources} />
            </Fold>
          )}
        </div>
      )}
    </section>
  );
}

/** A secondary disclosure inside a story: closed until the reader asks for it. */
function Fold({ title, meta, children }: { title: string; meta?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="fold" data-open={open}>
      <button className="fold-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="fold-title">{title}</span>
        {meta && <span className="story-meta">{meta}</span>}
        <ChevronDown className="chev" size={18} aria-hidden="true" />
      </button>
      {open && <div className="fold-body">{children}</div>}
    </div>
  );
}

interface NoteItem { id: string; label?: string; text: string }

const firstSentence = (text: string) => {
  const plain = text.replace(/\s*\(?\bE\d+(?:\s*,\s*E\d+)*\)?/g, "");
  const end = plain.search(/[.!?](\s|$)/);
  const s = end > 0 ? plain.slice(0, end + 1) : plain;
  return s.length > 110 ? `${s.slice(0, 107).trimEnd()}…` : s;
};

/** One section below the stories: each item folded to its one-line gist, the ones worth reading today first. */
function NoteGroup({ title, items, notes, sources }: {
  title: string; items: NoteItem[]; notes: Map<string, SectionNote>; sources: Map<number, Source>;
}) {
  const sorted = useMemo(
    () => [...items].sort((a, b) => Number(!!notes.get(b.id)?.worth_reading) - Number(!!notes.get(a.id)?.worth_reading)),
    [items, notes]);
  if (!items.length) return null;
  const picked = items.filter((i) => notes.get(i.id)?.worth_reading).length;
  return (
    <>
      <SectionHead aside={picked ? t("{n} worth your time", { n: picked }) : undefined}>{title}</SectionHead>
      <div className="notes">
        {sorted.map((item) => <NoteRow key={item.id} item={item} note={notes.get(item.id)} sources={sources} />)}
      </div>
    </>
  );
}

function NoteRow({ item, note, sources }: { item: NoteItem; note?: SectionNote; sources: Map<number, Source> }) {
  const [open, setOpen] = useState(false);
  const picked = !!note?.worth_reading;
  const headline = note?.headline ?? (item.label ? null : firstSentence(item.text));
  return (
    <section className={`note-row${picked ? " picked" : ""}`} data-open={open}>
      <button className="note-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="note-head">
          {(item.label || picked) && (
            <span className="note-kicker">
              {picked && <span className="label status-new">{t("Worth your time")}</span>}
              {item.label && <span className="label">{item.label}</span>}
            </span>
          )}
          {headline && <span className="note-headline">{headline}</span>}
          {picked && note?.why && <span className="note-why">{note.why}</span>}
          {note?.changed && <span className="note-why"><b>{t("Changed")}:</b> {note.changed}</span>}
        </span>
        <ChevronDown className="chev" size={18} aria-hidden="true" />
      </button>
      {open && <p className="note-body"><Cited text={item.text} sources={sources} /></p>}
    </section>
  );
}

const FIRST_CLAIMS = 3;

function Claims({ claims, sources }: { claims: Claim[]; sources: Map<number, Source> }) {
  const [all, setAll] = useState(false);
  if (!claims.length) return null;
  const shown = all ? claims : claims.slice(0, FIRST_CLAIMS);
  return (
    <div>
      <ul className="claims">
        {shown.map((c, i) => (
          <li className="claim" key={i}>
            <span className={`label st-${c.status}`}>{claimLabel(c.status)}</span>
            {c.statement}
            <Cited text={c.evidence_ids.map((e) => `E${e}`).join(", ")} sources={sources} />
          </li>
        ))}
      </ul>
      {claims.length > FIRST_CLAIMS && !all && (
        <button className="text-btn more-btn" onClick={() => setAll(true)}>{t("{n} more claims", { n: claims.length - FIRST_CLAIMS })}</button>
      )}
    </div>
  );
}

const PER_REGION = 3;

function Takes({ takes }: { takes: Perspective[] }) {
  const groups = useMemo(() => {
    const by = new Map<string, Perspective[]>();
    for (const p of takes) {
      const key = p.region ?? "other";
      by.set(key, [...(by.get(key) ?? []), p]);
    }
    return [...by.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [takes]);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  if (!takes.length) return null;
  return (
    <>
      {groups.map(([region, list]) => {
        const all = expanded.has(region);
        const shown = all ? list : list.slice(0, PER_REGION);
        const name = regionName(region === "other" ? null : region);
        return (
          <div className="region-group" key={region}>
            <span className="label">{name} · {list.length}</span>
            {shown.map((p) => <Clipping key={p.id} p={p} />)}
            {list.length > PER_REGION && (
              <button className="text-btn more-btn" onClick={() => setExpanded(new Set(expanded).add(region))} hidden={all}>
                {t("{n} more from {region}", { n: list.length - PER_REGION, region: name })}
              </button>
            )}
          </div>
        );
      })}
    </>
  );
}

function QualityChecks({ checks, passed, total }: { checks: QualityCheck[]; passed: number; total: number }) {
  const [open, setOpen] = useState(false);
  return (
    <section className="story" data-open={open}>
      <button className="story-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <h3>{t("How deep the research went")}</h3>
        <span className="story-meta">{t("{passed} of {total} checks passed", { passed, total })}</span>
        <ChevronDown className="chev" size={20} aria-hidden="true" />
      </button>
      {open && (
        <ul className="checks story-body">
          {checks.map((c) => (
            <li key={c.name} className={c.ok ? "ok" : "miss"}>
              {c.ok ? <Check size={16} aria-label={t("Passed")} /> : <X size={16} aria-label={t("Missed")} />}
              <span><b>{c.name}</b> {c.detail}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function FullReport({ html, sourceCount }: { html: string; sourceCount: number }) {
  const [open, setOpen] = useState(false);
  return (
    <section className="story" data-open={open} style={{ marginTop: "2.4rem", borderTop: "1px solid var(--rule)" }}>
      <button className="story-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <h3>{t("The full report")}</h3>
        <span className="story-meta">{t("{sources}, numbered", { sources: plural(sourceCount, "source") })}</span>
        <ChevronDown className="chev" size={20} aria-hidden="true" />
      </button>
      {open && <div className="story-body report-body" dangerouslySetInnerHTML={{ __html: html }} />}
    </section>
  );
}
