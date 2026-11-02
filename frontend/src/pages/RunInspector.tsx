import { ArrowLeft, ArrowRight, Check, Circle, CircleDot, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type RunEvent } from "../api";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { compact, dateTime, duration, time } from "../lib/format";
import { useLoad } from "../lib/useLoad";

export default function RunInspector() {
  const id = Number(useParams().id);
  const { data: meta } = useLoad(() => api.meta(), []);
  const { data: run, error, reload } = useLoad(() => api.run(id), [id], 4000);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [showTools, setShowTools] = useState(false);
  const lastId = useRef(0);
  const live = run?.status === "running" || run?.status === "queued";

  useEffect(() => { setEvents([]); lastId.current = 0; }, [id]);
  useEffect(() => {
    let stop = false;
    const pull = async () => {
      try {
        const fresh = await api.runEvents(id, lastId.current);
        if (stop || !fresh.length) return;
        lastId.current = fresh[fresh.length - 1].id;
        setEvents((prev) => [...prev, ...fresh]);
      } catch { /* the run poll shows errors */ }
    };
    pull();
    if (!live) return () => { stop = true; };
    const timer = window.setInterval(pull, 3000);
    return () => { stop = true; window.clearInterval(timer); };
  }, [id, live]);

  if (error) return <><Folio left="Research" /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!run || !meta) return <><Folio left="Research" /><div className="page"><Loading /></div></>;

  const started = new Map(run.stages.map((s) => [s.stage, s]));
  const currentIdx = meta.stages.findIndex((s) => s.id === run.stage);
  const visible = events.filter((e) => showTools || e.kind !== "tool").slice().reverse();
  const toolCount = run.stages.reduce((n, s) => n + s.tool_calls, 0);
  const status = run.status === "running" ? "Researching" : run.status === "queued" ? "Waiting to start"
    : run.status === "succeeded" ? "Finished" : "Failed";

  return (
    <>
      <Folio left={<Link to={`/topics/${run.topic_id}`}><ArrowLeft size={14} aria-hidden="true" />{run.topic_name}</Link>} right="Research run" />
      <main className="page">
        <h1 className="headline">{status}{live && <span className="live-dot" aria-hidden="true" style={{ marginLeft: "0.6rem", verticalAlign: "0.3em" }} />}</h1>
        <p className="byline">
          {run.trigger === "manual" ? "Started by hand" : run.trigger === "catchup" ? "Caught up after downtime" : `For the ${time(run.slot_at)} report`}
          {run.started_at && <> · began {dateTime(run.started_at)} · {duration(run.started_at, run.finished_at)}{live ? " so far" : ""}</>}
          {run.attempts > 1 && <> · attempt {run.attempts}</>}
        </p>
        {run.report_id && (
          <Link className="line-link" to={`/reports/${run.report_id}`}>Read the report<ArrowRight size={18} aria-hidden="true" /></Link>
        )}
        {run.error && <p className="changed" style={{ color: "var(--red-ink)" }}>{run.error}</p>}
        {live && <p className="note" style={{ marginTop: "0.8rem" }}>Depth over speed: a run reads hundreds of articles and usually takes 30 to 60 minutes. You’ll be notified when the report is ready.</p>}

        <SectionHead aside={`${toolCount} tool calls`}>Stages</SectionHead>
        <ol className="stages">
          {meta.stages.map((s, i) => {
            const stat = started.get(s.id);
            const state = run.status === "succeeded" || (currentIdx >= 0 && i < currentIdx) ? "done"
              : i === currentIdx && live ? "current" : stat ? "done" : "pending";
            const Mark = state === "done" ? Check : state === "current" ? CircleDot : Circle;
            return (
              <li key={s.id} className={`stage ${state}`}>
                <Mark className={`mark${state === "current" ? " pulse" : ""}`} size={16} aria-hidden="true" />
                <span>{s.label}{stat && stat.tool_calls > 0 && <span className="n"> · {stat.tool_calls} calls</span>}</span>
                <time>{stat ? time(stat.started_at) : ""}</time>
              </li>
            );
          })}
        </ol>

        <SectionHead>Cost</SectionHead>
        <p style={{ font: "500 0.9375rem/1.5 var(--sans)", fontVariantNumeric: "tabular-nums lining-nums" }}>
          {compact(run.tokens_in)} tokens read ({compact(run.tokens_cached)} from cache) · {compact(run.tokens_out)} written ·{" "}
          <b>${run.cost_usd.toFixed(2)}</b>
        </p>

        <SectionHead aside={
          <button className="text-btn" onClick={() => setShowTools(!showTools)} style={{ padding: 0 }}>
            {showTools ? "Hide tool calls" : "Show tool calls"}
          </button>
        }>Log</SectionHead>
        {!visible.length ? <p className="note">Nothing logged yet.</p> : (
          <ol className="events" reversed>
            {visible.map((e) => (
              <li key={e.id} className={e.kind}>
                <time>{time(e.created_at)}</time>
                <span>
                  {e.kind === "warning" && <TriangleAlert size={14} aria-hidden="true" style={{ display: "inline", marginRight: "0.3rem", verticalAlign: "-2px" }} />}
                  {e.kind === "stage" ? <b>{e.title}</b> : e.title}
                </span>
              </li>
            ))}
          </ol>
        )}
      </main>
    </>
  );
}
