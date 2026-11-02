import { ArrowLeft, Check, ChevronDown, Download, Map as MapIcon, Pin, PinOff, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Claim, type Perspective, type QualityCheck, type Report, type ReportStory, type Source } from "../api";
import { Cited, sourceIndex, splitNumbered } from "../components/Cited";
import { Clipping } from "../components/Clipping";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { dateTime, displayTitle, folioDate, plural } from "../lib/format";
import { useLoad } from "../lib/useLoad";
import { CLAIM_STATUS, claimLabel, regionName } from "../lib/world";

export default function ReportPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const { data: report, error, reload, setData } = useLoad(() => api.report(id), [id]);

  useEffect(() => {
    if (report && !report.read_at) api.updateReport(report.id, { read: true }).catch(() => undefined);
  }, [report?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <><Folio left="Report" /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!report) return <><Folio left="Report" /><div className="page"><Loading /></div></>;

  const patch = async (body: { pinned?: boolean; read?: boolean }) => {
    const updated = await api.updateReport(report.id, body);
    setData({ ...report, ...updated });
  };
  const remove = async () => {
    if (!window.confirm("Delete this report? Its map and sources go with it.")) return;
    await api.deleteReport(report.id);
    navigate("/archive");
  };

  return (
    <>
      <Folio left={<Link to={`/topics/${report.topic_id}`}>{report.topic_name}</Link>} right={folioDate(report.created_at)} />
      <main className={`page${report.perspectives.length ? " has-map-link" : ""}`}>
        <ReportView report={report} />
        <div className="toolbar" style={{ borderTop: "1px solid var(--rule)", marginTop: "2.4rem", paddingTop: "0.6rem" }}>
          <button className="text-btn" onClick={() => patch({ pinned: !report.pinned })}>
            {report.pinned ? <><PinOff size={15} />Unpin</> : <><Pin size={15} />Pin</>}
          </button>
          <button className="text-btn" onClick={() => patch({ read: false })}>Mark unread</button>
          <a className="text-btn" href={api.markdownUrl(report.id)}><Download size={15} />Markdown</a>
          <button className="text-btn red" onClick={remove}><Trash2 size={15} />Delete</button>
        </div>
        <Link className="text-btn" to="/archive" style={{ marginTop: "0.6rem" }}><ArrowLeft size={15} />All reports</Link>
      </main>
    </>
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
  const jump = (key: string) => {
    setOpen((prev) => new Set(prev).add(key));
    requestAnimationFrame(() => document.getElementById(`story-${key}`)?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }));
  };

  return (
    <article>
      <h1 className="headline">{displayTitle(report.title, report.topic_name)}</h1>
      <p className="byline">
        Filed {dateTime(report.created_at)} · {plural(stories.length, "story", "stories")} ·{" "}
        {plural(outletCount, "paper")} from {plural(paperCountries, "country", "countries")}
        {report.pinned && <> · <b>Pinned</b></>}
      </p>
      <p className="lead">{report.tldr}</p>
      {report.perspectives.length > 0 && (
        <Link className="line-link map-link" to={`/reports/${report.id}/map`}>
          All {outletCount} papers on the map<MapIcon size={18} aria-hidden="true" />
        </Link>
      )}
      <hr className="double-rule" />
      {stories.length > 1 && (
        <ol className="story-index" aria-label="Stories in this report">
          {stories.map((s) => (
            <li key={s.key}>
              <a href={`#story-${s.key}`} onClick={(e) => { e.preventDefault(); jump(s.key); }}>
                <span className={`label status-${s.status}`}>{s.status === "new" ? "New" : "Update"}</span>
                {s.title}
              </a>
            </li>
          ))}
        </ol>
      )}

      {stories.length === 0 ? (
        <p className="lead">Nothing new since the last report.</p>
      ) : (
        <>
          <SectionHead aside={`${stories.filter((s) => s.status === "new").length} new · ${stories.filter((s) => s.status === "update").length} updated`}>
            The stories
          </SectionHead>
          {stories.map((story) => (
            <StoryItem key={story.key} story={story} open={open.has(story.key)} onToggle={toggle} sources={sources}
              claims={(data.claims ?? []).filter((c) => c.story_key === story.key)}
              takes={report.perspectives.filter((p) => p.story === story.title)} />
          ))}
        </>
      )}

      {views.regions && views.regions.length > 0 && (
        <>
          <SectionHead>How the world sees it</SectionHead>
          {views.regions.map((r) => (
            <section key={r.region} style={{ marginBottom: "1.2rem" }}>
              <h3 className="label" style={{ marginBottom: "0.35rem" }}>{regionName(r.region)}</h3>
              <p><Cited text={r.summary} sources={sources} /></p>
            </section>
          ))}
        </>
      )}

      {views.fault_lines && (
        <>
          <SectionHead>Where the narratives clash</SectionHead>
          <div className="prose">
            {splitNumbered(views.fault_lines).map((t, i) => <p key={i}><Cited text={t} sources={sources} /></p>)}
          </div>
        </>
      )}

      {views.consensus && (
        <>
          <SectionHead>What nearly everyone agrees on</SectionHead>
          <p><Cited text={views.consensus} sources={sources} /></p>
        </>
      )}

      {views.blindspots && views.blindspots.length > 0 && (
        <>
          <SectionHead>Blindspots</SectionHead>
          <div className="prose">
            {views.blindspots.map((b, i) => (
              <p key={i}>{b.regions?.[0] && <b className="label" style={{ marginRight: "0.4rem" }}>{b.regions.map(regionName).join(", ")}</b>}
                <Cited text={b.description} sources={sources} /></p>
            ))}
          </div>
        </>
      )}

      <FullReport html={report.html} sourceCount={data.sources?.length ?? 0} />
      {report.quality.score != null && (
        <QualityChecks checks={report.quality.checks} passed={report.quality.passed!} total={report.quality.total!} />
      )}
    </article>
  );
}

function tally(claims: Claim[]) {
  const counts = new Map<string, number>();
  claims.forEach((c) => counts.set(c.status, (counts.get(c.status) ?? 0) + 1));
  return Object.keys(CLAIM_STATUS).filter((k) => counts.has(k)).map((k) => `${counts.get(k)} ${claimLabel(k).toLowerCase()}`);
}

function StoryItem({ story, open, onToggle, claims, takes, sources }: {
  story: ReportStory; open: boolean; onToggle: (key: string) => void; claims: Claim[]; takes: Perspective[];
  sources: Map<number, Source>;
}) {
  const bodyId = `story-body-${story.key}`;
  const counts = tally(claims);
  return (
    <section className="story" data-open={open} id={`story-${story.key}`}>
      <button className="story-toggle" aria-expanded={open} aria-controls={bodyId} onClick={() => onToggle(story.key)}>
        <h3><span className={`label status-${story.status} run-in`}>{story.status === "new" ? "New" : "Update"}</span>{story.title}</h3>
        <span className="story-meta">{plural(takes.length, "take")}{counts.length > 0 && <> · {counts.join(" · ")}</>}</span>
        <ChevronDown className="chev" size={20} aria-hidden="true" />
      </button>
      {open && (
        <div className="story-body" id={bodyId}>
          <p>{story.summary}</p>
          {story.status === "update" && story.what_changed && (
            <p className="changed"><b className="label" style={{ marginRight: "0.4rem" }}>What changed</b>{story.what_changed}</p>
          )}
          <Claims claims={claims} sources={sources} />
          <Takes takes={takes} />
        </div>
      )}
    </section>
  );
}

const FIRST_CLAIMS = 3;

function Claims({ claims, sources }: { claims: Claim[]; sources: Map<number, Source> }) {
  const [all, setAll] = useState(false);
  if (!claims.length) return null;
  const shown = all ? claims : claims.slice(0, FIRST_CLAIMS);
  return (
    <div className="region-group">
      <span className="label">Claims checked · {claims.length}</span>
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
        <button className="text-btn more-btn" onClick={() => setAll(true)}>{claims.length - FIRST_CLAIMS} more claims</button>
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
        return (
          <div className="region-group" key={region}>
            <span className="label">{regionName(region === "other" ? null : region)} · {list.length}</span>
            {shown.map((p) => <Clipping key={p.id} p={p} />)}
            {list.length > PER_REGION && (
              <button className="text-btn more-btn" onClick={() => setExpanded(new Set(expanded).add(region))} hidden={all}>
                {list.length - PER_REGION} more from {regionName(region === "other" ? null : region)}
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
        <h3>How deep the research went</h3>
        <span className="story-meta">{passed} of {total} checks passed</span>
        <ChevronDown className="chev" size={20} aria-hidden="true" />
      </button>
      {open && (
        <ul className="checks story-body">
          {checks.map((c) => (
            <li key={c.name} className={c.ok ? "ok" : "miss"}>
              {c.ok ? <Check size={16} aria-label="Passed" /> : <X size={16} aria-label="Missed" />}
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
        <h3>The full report</h3>
        <span className="story-meta">{plural(sourceCount, "source")}, numbered</span>
        <ChevronDown className="chev" size={20} aria-hidden="true" />
      </button>
      {open && <div className="story-body report-body" dangerouslySetInnerHTML={{ __html: html }} />}
    </section>
  );
}
