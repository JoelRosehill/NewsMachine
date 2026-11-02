import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { api, type ReportSummary, type Topic } from "../api";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { displayTitle, folioDate, plural, relative, time, weekdayName } from "../lib/format";
import { useLoad } from "../lib/useLoad";

export function schedule(t: Topic) {
  return t.cadence === "daily" ? `Daily at ${t.send_time}` : `${weekdayName(t.weekday)}s at ${t.send_time}`;
}

export default function Briefings() {
  const { data, error, reload } = useLoad(async () => {
    const [topics, reports, meta] = await Promise.all([api.topics(), api.reports({ limit: 60 }), api.meta()]);
    return { topics, reports, meta };
  }, [], 15000);

  if (error) return <><Folio left="Press review" right={folioDate()} /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!data) return <><Folio left="Press review" right={folioDate()} /><div className="page"><Loading /></div></>;

  const { topics, reports, meta } = data;
  const latest = new Map<number, ReportSummary>();
  for (const r of reports) if (!latest.has(r.topic_id)) latest.set(r.topic_id, r);
  const front = topics.map((t) => ({ topic: t, report: latest.get(t.id) })).filter((x) => x.report)
    .sort((a, b) => b.report!.created_at.localeCompare(a.report!.created_at));
  const [lead, ...rest] = front;
  const working = topics.filter((t) => t.last_run && (t.last_run.status === "running" || t.last_run.status === "queued"));
  const waiting = topics.filter((t) => !latest.has(t.id));
  const stageLabel = (id: string | null) => meta.stages.find((s) => s.id === id)?.label ?? "Queued";
  const stageIndex = (id: string | null) => Math.max(0, meta.stages.findIndex((s) => s.id === id)) + 1;

  return (
    <>
      <Folio left="Press review" right={folioDate()} />
      <main className="page">
        {!topics.length && (
          <div className="empty">
            <h2>Nothing on the desk yet.</h2>
            <p>Add a topic and NewsMachine will research it across the world’s press before your chosen time, then send you
              the report.</p>
            <div className="actions"><Link className="btn primary" to="/topics/new">Add a topic</Link></div>
          </div>
        )}

        {lead && <LeadStory topic={lead.topic} report={lead.report!} />}

        {working.length > 0 && (
          <>
            <SectionHead>On the desk</SectionHead>
            <ul className="list">
              {working.map((t) => (
                <li className="list-item" key={t.id}>
                  <h3><Link to={`/runs/${t.last_run!.id}`}>{t.name}</Link></h3>
                  <p className="byline" style={{ marginTop: "0.3rem" }}>
                    <span className="live-dot" aria-hidden="true" />
                    {t.last_run!.status === "queued" ? "Waiting to start" :
                      `${stageLabel(t.last_run!.stage)}, step ${stageIndex(t.last_run!.stage)} of ${meta.stages.length}`}
                    {" · "}<Link to={`/runs/${t.last_run!.id}`}>Follow the research</Link>
                  </p>
                </li>
              ))}
            </ul>
          </>
        )}

        {rest.length > 0 && (
          <>
            <SectionHead>Other briefings</SectionHead>
            <ul className="list">
              {rest.map(({ topic, report }) => (
                <li className="list-item" key={topic.id}>
                  <h3>
                    {!report!.read_at && <span className="unread-dot" aria-label="Unread" />}
                    <Link to={`/reports/${report!.id}`}>{displayTitle(report!.title, topic.name)}</Link>
                  </h3>
                  <p className="byline" style={{ marginTop: "0.3rem" }}><b>{topic.name}</b> · {relative(report!.created_at)}</p>
                  <p className="serif-small">{report!.tldr}</p>
                </li>
              ))}
            </ul>
          </>
        )}

        {waiting.length > 0 && (
          <>
            <SectionHead>First reports coming</SectionHead>
            <ul className="list">
              {waiting.map((t) => (
                <li className="list-item" key={t.id}>
                  <h3><Link to={`/topics/${t.id}`}>{t.name}</Link></h3>
                  <p className="byline" style={{ marginTop: "0.3rem" }}>
                    {t.active ? `${schedule(t)} · next ${relative(t.next_send_at)}` : "Paused"}
                  </p>
                </li>
              ))}
            </ul>
          </>
        )}
      </main>
    </>
  );
}

function LeadStory({ topic, report }: { topic: Topic; report: ReportSummary }) {
  return (
    <article>
      <h1 className="headline">
        <Link to={`/reports/${report.id}`}>{displayTitle(report.title, topic.name)}</Link>
      </h1>
      <p className="byline">
        <b>{topic.name}</b> · filed {time(report.created_at)}, {relative(report.created_at)}
        {!report.read_at && <> · <span className="status-new">Unread</span></>}
        <br />
        {plural(report.story_count, "story", "stories")} · {plural(report.source_count, "source")} ·{" "}
        {plural(report.country_count, "country", "countries")} scanned
      </p>
      <p className="lead">{report.tldr}</p>
      <Link className="line-link" to={`/reports/${report.id}`}>
        Read the briefing<ArrowRight size={18} aria-hidden="true" />
      </Link>
    </article>
  );
}
