import { ArrowLeft, ArrowRight, Check, Circle, CircleDot, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type RunEvent } from "../api";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { compact, dateTime, duration, money, time } from "../lib/format";
import { t } from "../lib/i18n";
import { useLoad } from "../lib/useLoad";

/** Stage headings in the log are fixed phrases; tool calls and details stay as the research wrote them. */
function eventTitle(e: RunEvent) {
  if (e.kind !== "stage") return e.title;
  const reading = e.title.match(/^Reading sources for (\d+) stories$/);
  return reading ? t("Reading sources for {n} stories", { n: reading[1] }) : t(e.title);
}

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

  if (error) return <><Folio left={t("Research")} /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!run || !meta) return <><Folio left={t("Research")} /><div className="page"><Loading /></div></>;

  const started = new Map(run.stages.map((s) => [s.stage, s]));
  const currentIdx = meta.stages.findIndex((s) => s.id === run.stage);
  const visible = events.filter((e) => showTools || e.kind !== "tool").slice().reverse();
  const toolCount = run.stages.reduce((n, s) => n + s.tool_calls, 0);
  const status = run.status === "running" ? t("Researching") : run.status === "queued" ? t("Waiting to start")
    : run.status === "succeeded" ? t("Finished") : t("Failed");

  return (
    <>
      <Folio left={<Link to={`/topics/${run.topic_id}`}><ArrowLeft size={14} aria-hidden="true" />{run.topic_name}</Link>} right={t("Research run")} />
      <main className="page">
        <h1 className="headline">{status}{live && <span className="live-dot" aria-hidden="true" style={{ marginLeft: "0.6rem", verticalAlign: "0.3em" }} />}</h1>
        <p className="byline">
          {run.trigger === "manual" ? t("Started by hand") : run.trigger === "catchup" ? t("Caught up after downtime") : t("For the {time} report", { time: time(run.slot_at) })}
          {run.started_at && <> · {t("began {when}", { when: dateTime(run.started_at) })} · {duration(run.started_at, run.finished_at)}{live ? ` ${t("so far")}` : ""}</>}
          {run.attempts > 1 && <> · {t("attempt {n}", { n: run.attempts })}</>}
        </p>
        {run.report_id && (
          <Link className="line-link" to={`/reports/${run.report_id}`}>{t("Read the report")}<ArrowRight size={18} aria-hidden="true" /></Link>
        )}
        {run.error && <p className="changed" style={{ color: "var(--red-ink)" }}>{run.error}</p>}
        {live && <p className="note" style={{ marginTop: "0.8rem" }}>{t("Depth over speed: a run reads hundreds of articles and usually takes 30 to 60 minutes. You’ll be notified when the report is ready.")}</p>}

        <SectionHead aside={t("{n} tool calls", { n: toolCount })}>{t("Stages")}</SectionHead>
        <ol className="stages">
          {meta.stages.map((s, i) => {
            const stat = started.get(s.id);
            const state = run.status === "succeeded" || (currentIdx >= 0 && i < currentIdx) ? "done"
              : i === currentIdx && live ? "current" : stat ? "done" : "pending";
            const Mark = state === "done" ? Check : state === "current" ? CircleDot : Circle;
            return (
              <li key={s.id} className={`stage ${state}`}>
                <Mark className={`mark${state === "current" ? " pulse" : ""}`} size={16} aria-hidden="true" />
                <span>{t(s.label)}{stat && stat.tool_calls > 0 && <span className="n"> · {t("{n} calls", { n: stat.tool_calls })}</span>}</span>
                <time>{stat ? time(stat.started_at) : ""}</time>
              </li>
            );
          })}
        </ol>

        <SectionHead>{t("Cost")}</SectionHead>
        <p style={{ font: "500 0.9375rem/1.5 var(--sans)", fontVariantNumeric: "tabular-nums lining-nums" }}>
          {t("{read} tokens read ({cached} from cache) · {written} written", {
            read: compact(run.tokens_in), cached: compact(run.tokens_cached), written: compact(run.tokens_out) })} ·{" "}
          <b>{money(run.cost_usd)}</b>
        </p>

        <SectionHead aside={
          <button className="text-btn" onClick={() => setShowTools(!showTools)} style={{ padding: 0 }}>
            {showTools ? t("Hide tool calls") : t("Show tool calls")}
          </button>
        }>{t("Log")}</SectionHead>
        {!visible.length ? <p className="note">{t("Nothing logged yet.")}</p> : (
          <ol className="events" reversed>
            {visible.map((e) => (
              <li key={e.id} className={e.kind}>
                <time>{time(e.created_at)}</time>
                <span>
                  {e.kind === "warning" && <TriangleAlert size={14} aria-hidden="true" style={{ display: "inline", marginRight: "0.3rem", verticalAlign: "-2px" }} />}
                  {e.kind === "stage" ? <b>{eventTitle(e)}</b> : e.title}
                </span>
              </li>
            ))}
          </ol>
        )}
      </main>
    </>
  );
}
