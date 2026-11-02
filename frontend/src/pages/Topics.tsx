import { ArrowLeft, Pause, Play, Plus, Zap } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Topic, type TopicInput } from "../api";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { dateTime, duration, plural, relative } from "../lib/format";
import { useLoad } from "../lib/useLoad";
import { schedule } from "./Briefings";

const RUN_STATUS: Record<string, string> = { queued: "Waiting to start", running: "Researching now", succeeded: "Finished", failed: "Failed" };

export function TopicList() {
  const { data: topics, error, reload } = useLoad(() => api.topics(), [], 15000);
  return (
    <>
      <Folio left="Topics" right={topics ? plural(topics.length, "topic") : undefined} />
      <main className="page">
        <Link className="btn primary" to="/topics/new"><Plus size={18} aria-hidden="true" />New topic</Link>
        {error ? <ErrorNote error={error} retry={reload} /> : !topics ? <Loading /> : !topics.length ? (
          <div className="empty">
            <h2>No topics yet.</h2>
            <p>A topic is a subject to follow: what to research, and when the report should arrive.</p>
          </div>
        ) : (
          <ul className="list" style={{ marginTop: "1rem", borderTop: "1px solid var(--rule)" }}>
            {topics.map((t) => (
              <li className="list-item" key={t.id}>
                <h3><Link to={`/topics/${t.id}`}>{t.name}</Link></h3>
                <p className="byline" style={{ marginTop: "0.3rem" }}>
                  {t.active ? <>{schedule(t)} · next {relative(t.next_send_at)}</> : <b>Paused</b>}
                  {t.last_run && <> · {RUN_STATUS[t.last_run.status]}</>}
                </p>
                <p className="serif-small">{t.instructions}</p>
              </li>
            ))}
          </ul>
        )}
      </main>
    </>
  );
}

export function TopicDetail() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const { data, error, reload } = useLoad(async () => {
    const [topic, runs, stories, reports] = await Promise.all([
      api.topic(id), api.runs({ topic_id: id, limit: 10 }), api.stories(id), api.reports({ topic_id: id, limit: 5 }),
    ]);
    return { topic, runs, stories, reports };
  }, [id], 10000);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  if (error) return <><Folio left="Topic" /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!data) return <><Folio left="Topic" /><div className="page"><Loading /></div></>;
  const { topic, runs, stories, reports } = data;

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setActionError(null);
    try { await fn(); await reload(); } catch (err) { setActionError((err as Error).message); }
    setBusy(false);
  };
  const runNow = () => act(async () => { const run = await api.runTopic(topic.id); navigate(`/runs/${run.id}`); });
  const remove = () => {
    if (!window.confirm(`Delete “${topic.name}” and all its reports?`)) return;
    act(async () => { await api.deleteTopic(topic.id); navigate("/topics"); });
  };
  const active = runs.find((r) => r.status === "running" || r.status === "queued");

  return (
    <>
      <Folio left={<Link to="/topics"><ArrowLeft size={14} aria-hidden="true" />Topics</Link>} right={topic.active ? "Active" : "Paused"} />
      <main className="page">
        <h1 className="headline">{topic.name}</h1>
        <p className="byline">
          {schedule(topic)}, {topic.timezone.replace(/_/g, " ")} time
          {topic.active && topic.next_send_at && <> · next report {relative(topic.next_send_at)}</>}
        </p>
        <p className="lead" style={{ whiteSpace: "pre-wrap" }}>{topic.instructions}</p>
        <div className="actions">
          {active ? <Link className="btn primary" to={`/runs/${active.id}`}>Follow the research</Link>
            : <button className="btn primary" onClick={runNow} disabled={busy}><Zap size={16} aria-hidden="true" />Research now</button>}
          <Link className="btn" to={`/topics/${topic.id}/edit`}>Edit</Link>
          <button className="btn" disabled={busy} onClick={() => act(() => api.updateTopic(topic.id, { active: !topic.active }))}>
            {topic.active ? <><Pause size={16} aria-hidden="true" />Pause</> : <><Play size={16} aria-hidden="true" />Resume</>}
          </button>
        </div>
        {actionError && <p className="error-note" role="alert">{actionError}</p>}

        <SectionHead aside={<Link to={`/archive?topic=${topic.id}`}>All</Link>}>Recent reports</SectionHead>
        {!reports.length ? <p className="note">No reports yet.</p> : (
          <ul className="list">
            {reports.map((r) => (
              <li className="list-item" key={r.id} style={{ padding: "0.7rem 0" }}>
                <h3 style={{ fontSize: "1.0625rem" }}>
                  {!r.read_at && <span className="unread-dot" aria-label="Unread" />}
                  <Link to={`/reports/${r.id}`}>{r.title}</Link>
                </h3>
                <p className="byline" style={{ marginTop: "0.2rem" }}>{dateTime(r.created_at)}</p>
              </li>
            ))}
          </ul>
        )}

        <SectionHead aside={plural(stories.length, "story", "stories")}>Stories followed</SectionHead>
        {!stories.length ? <p className="note">Stories are tracked from the first report on, so later reports skip what you already know unless it changes.</p> : (
          <ul className="list">
            {stories.map((s) => (
              <li className="list-item" key={s.id} style={{ padding: "0.75rem 0" }}>
                <h3 style={{ fontSize: "1.0625rem" }}>{s.title}</h3>
                <p className="byline" style={{ marginTop: "0.25rem" }}>
                  First seen {dateTime(s.first_seen_at)} · in {plural(s.report_count, "report")}
                  {s.history.length > 0 && <> · {s.history.map((h, i) => (
                    <span key={i}>{i > 0 && ", "}<Link to={`/reports/${h.report_id}`}>{h.status === "update" ? "update" : "first report"}</Link></span>
                  ))}</>}
                </p>
              </li>
            ))}
          </ul>
        )}

        <SectionHead>Research runs</SectionHead>
        {!runs.length ? <p className="note">No runs yet.</p> : (
          <ul className="list">
            {runs.map((r) => (
              <li className="list-item" key={r.id} style={{ padding: "0.7rem 0" }}>
                <p style={{ font: "600 0.9375rem/1.4 var(--sans)" }}>
                  <Link to={`/runs/${r.id}`}>{dateTime(r.created_at)}</Link>
                  <span className={r.status === "failed" ? "status-new" : "muted"}> · {RUN_STATUS[r.status]}</span>
                </p>
                <p className="byline" style={{ marginTop: "0.15rem" }}>
                  {r.trigger === "manual" ? "Started by hand" : r.trigger === "catchup" ? "Caught up after downtime" : "Scheduled"}
                  {r.started_at && <> · {duration(r.started_at, r.finished_at)}</>}
                  {r.cost_usd > 0 && <> · ${r.cost_usd.toFixed(2)}</>}
                </p>
              </li>
            ))}
          </ul>
        )}

        <div className="toolbar" style={{ borderTop: "1px solid var(--rule)", marginTop: "2.4rem", paddingTop: "0.6rem" }}>
          <button className="text-btn red" onClick={remove} disabled={busy}>Delete topic</button>
        </div>
      </main>
    </>
  );
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function TopicEditor() {
  const params = useParams();
  const editing = params.id ? Number(params.id) : null;
  const navigate = useNavigate();
  const { data: meta } = useLoad(() => api.meta(), []);
  const [form, setForm] = useState<TopicInput & { timezone: string }>({
    name: "", instructions: "", cadence: "daily", weekday: null, send_time: "08:00", timezone: "",
  });
  const [loaded, setLoaded] = useState(editing == null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (editing == null) return;
    api.topic(editing).then((t: Topic) => {
      setForm({ name: t.name, instructions: t.instructions, cadence: t.cadence, weekday: t.weekday, send_time: t.send_time, timezone: t.timezone });
      setLoaded(true);
    }).catch((err) => setError(err.message));
  }, [editing]);
  useEffect(() => {
    if (meta && !form.timezone) setForm((f) => ({ ...f, timezone: meta.default_timezone }));
  }, [meta]); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    const body = { ...form, weekday: form.cadence === "weekly" ? form.weekday ?? 0 : null };
    try {
      const topic = editing ? await api.updateTopic(editing, body) : await api.createTopic(body);
      navigate(`/topics/${topic.id}`);
    } catch (err) {
      setError((err as Error).message);
      setSaving(false);
    }
  };

  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm({ ...form, [key]: value });

  return (
    <>
      <Folio left={<Link to={editing ? `/topics/${editing}` : "/topics"}><ArrowLeft size={14} aria-hidden="true" />{editing ? "Topic" : "Topics"}</Link>}
        right={editing ? "Edit" : "New topic"} />
      <main className="page">
        <h1 className="headline">{editing ? "Edit topic" : "New topic"}</h1>
        {!loaded ? <Loading /> : (
          <form onSubmit={submit}>
            <label className="field">
              <span>Name</span>
              <input className="input" required maxLength={120} value={form.name} onChange={(e) => set("name", e.target.value)}
                placeholder="Korean Peninsula" />
            </label>
            <label className="field">
              <span>What should it research?</span>
              <textarea className="textarea" required maxLength={8000} value={form.instructions}
                onChange={(e) => set("instructions", e.target.value)}
                placeholder="Military, nuclear and diplomatic developments involving North and South Korea, and how China, Russia, Japan and the US react." />
              <small>Name the countries, actors and angles you care about. The research reads outlets from every region either way.</small>
            </label>
            <div className="field">
              <span>How often</span>
              <div className="segmented" role="group" aria-label="How often">
                <button type="button" aria-pressed={form.cadence === "daily"} onClick={() => set("cadence", "daily")}>Every day</button>
                <button type="button" aria-pressed={form.cadence === "weekly"} onClick={() => setForm({ ...form, cadence: "weekly", weekday: form.weekday ?? 0 })}>Every week</button>
              </div>
              <small>A weekly report covers the past seven days and skips what earlier reports already told you.</small>
            </div>
            <div className="row-2">
              {form.cadence === "weekly" && (
                <label className="field">
                  <span>Day</span>
                  <select className="select" value={form.weekday ?? 0} onChange={(e) => set("weekday", Number(e.target.value))}>
                    {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
                  </select>
                </label>
              )}
              <label className="field">
                <span>Report arrives at</span>
                <input className="input" type="time" required value={form.send_time} onChange={(e) => set("send_time", e.target.value)} />
              </label>
            </div>
            <label className="field">
              <span>Time zone</span>
              <input className="input" required value={form.timezone} onChange={(e) => set("timezone", e.target.value)} placeholder="Europe/Riga" />
              <small>Research starts {meta?.lead_minutes ?? 30} minutes before; if it takes longer, the report arrives when it’s done.</small>
            </label>
            {error && <p className="error-note" role="alert">{error}</p>}
            <div className="actions">
              <button className="btn primary" type="submit" disabled={saving}>{saving ? "Saving…" : editing ? "Save changes" : "Add topic"}</button>
              <Link className="btn" to={editing ? `/topics/${editing}` : "/topics"}>Cancel</Link>
            </div>
          </form>
        )}
      </main>
    </>
  );
}
