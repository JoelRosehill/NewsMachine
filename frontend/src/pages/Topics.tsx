import { ArrowLeft, Copy, Eye, EyeOff, Pause, Play, Plus, RefreshCw, UserX, Zap } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Topic, type TopicInput } from "../api";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { dateTime, duration, money, plural, relative, weekdayName } from "../lib/format";
import { t } from "../lib/i18n";
import { useLoad } from "../lib/useLoad";
import { schedule } from "./Briefings";

const RUN_STATUS: Record<string, string> = { queued: "Waiting to start", running: "Researching now", succeeded: "Finished", failed: "Failed" };
const runStatus = (s: string) => t(RUN_STATUS[s] ?? s);
const trigger = (tr: string) => (tr === "manual" ? t("Started by hand") : tr === "catchup" ? t("Caught up after downtime") : t("Scheduled"));

export function TopicList() {
  const { data: topics, error, reload } = useLoad(() => api.topics(), [], 15000);
  return (
    <>
      <Folio left={t("Topics")} right={topics ? plural(topics.length, "topic") : undefined} />
      <main className="page">
        <Link className="btn primary" to="/topics/new"><Plus size={18} aria-hidden="true" />{t("New topic")}</Link>
        {error ? <ErrorNote error={error} retry={reload} /> : !topics ? <Loading /> : !topics.length ? (
          <div className="empty">
            <h2>{t("No topics yet.")}</h2>
            <p>{t("A topic is a subject to follow: what to research, and when the report should arrive.")}</p>
          </div>
        ) : (
          <ul className="list" style={{ marginTop: "1rem", borderTop: "1px solid var(--rule)" }}>
            {topics.map((tp) => (
              <li className="list-item" key={tp.id}>
                <h3><Link to={`/topics/${tp.id}`}>{tp.name}</Link></h3>
                <p className="byline" style={{ marginTop: "0.3rem" }}>
                  {tp.active ? <>{schedule(tp)} · {t("next {when}", { when: relative(tp.next_send_at) })}</> : <b>{t("Paused")}</b>}
                  {tp.last_run && <> · {runStatus(tp.last_run.status)}</>}
                  {tp.shared && <> · {t("Shared with guests")}</>}
                </p>
                <p className="serif-small">{tp.instructions}</p>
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
    const [topic, runs, stories, reports, meta, guestLink] = await Promise.all([
      api.topic(id), api.runs({ topic_id: id, limit: 10 }), api.stories(id), api.reports({ topic_id: id, limit: 5 }),
      api.meta(), api.topicGuestLink(id),
    ]);
    return { topic, runs, stories, reports, meta, guestLink };
  }, [id], 10000);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  if (error) return <><Folio left={t("Topic")} /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!data) return <><Folio left={t("Topic")} /><div className="page"><Loading /></div></>;
  const { topic, runs, stories, reports, meta, guestLink } = data;
  const guestUrl = (meta.public_url || window.location.origin).replace(/\/$/, "") + guestLink.url;

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setActionError(null);
    try { await fn(); await reload(); } catch (err) { setActionError((err as Error).message); }
    setBusy(false);
  };
  const runNow = () => act(async () => { const run = await api.runTopic(topic.id); navigate(`/runs/${run.id}`); });
  const remove = () => {
    if (!window.confirm(t("Delete “{name}” and all its reports?", { name: topic.name }))) return;
    act(async () => { await api.deleteTopic(topic.id); navigate("/topics"); });
  };
  const copyGuestUrl = async () => {
    try { await navigator.clipboard.writeText(guestUrl); setCopied(true); } catch { window.prompt(t("Guest link"), guestUrl); }
  };
  const rotateGuestLink = () => {
    if (!window.confirm(t("Make a new link? The guest link stops working for people who already have it."))) return;
    act(async () => { await api.rotateTopicGuestLink(topic.id); setCopied(false); });
  };
  const revokeGuests = () => {
    if (!window.confirm(t("Sign out everyone who came in through this link? They’ll need a new one."))) return;
    act(() => api.revokeTopicGuests(topic.id));
  };
  const active = runs.find((r) => r.status === "running" || r.status === "queued");

  return (
    <>
      <Folio left={<Link to="/topics"><ArrowLeft size={14} aria-hidden="true" />{t("Topics")}</Link>} right={topic.active ? t("Active") : t("Paused")} />
      <main className="page">
        <h1 className="headline">{topic.name}</h1>
        <p className="byline">
          {t("{schedule}, {zone} time", { schedule: schedule(topic), zone: topic.timezone.replace(/_/g, " ") })}
          {topic.active && topic.next_send_at && <> · {t("next report {when}", { when: relative(topic.next_send_at) })}</>}
        </p>
        <p className="lead" style={{ whiteSpace: "pre-wrap" }}>{topic.instructions}</p>
        <div className="actions">
          {active ? <Link className="btn primary" to={`/runs/${active.id}`}>{t("Follow the research")}</Link>
            : <button className="btn primary" onClick={runNow} disabled={busy}><Zap size={16} aria-hidden="true" />{t("Research now")}</button>}
          <Link className="btn" to={`/topics/${topic.id}/edit`}>{t("Edit")}</Link>
          <button className="btn" disabled={busy} onClick={() => act(() => api.updateTopic(topic.id, { active: !topic.active }))}>
            {topic.active ? <><Pause size={16} aria-hidden="true" />{t("Pause")}</> : <><Play size={16} aria-hidden="true" />{t("Resume")}</>}
          </button>
        </div>
        {actionError && <p className="error-note" role="alert">{actionError}</p>}

        <SectionHead aside={guestLink.url ? plural(guestLink.guests, "guest") : undefined}>{t("Guest link")}</SectionHead>
        {guestLink.url ? (
          <>
            <p className="guest-link"><code>{guestUrl}</code></p>
            <div className="toolbar" style={{ marginTop: "0.6rem" }}>
              <button className="text-btn" onClick={copyGuestUrl}>
                <Copy size={15} aria-hidden="true" />{copied ? t("Copied") : t("Copy link")}
              </button>
              <button className="text-btn" disabled={busy} onClick={rotateGuestLink}>
                <RefreshCw size={15} aria-hidden="true" />{t("New link")}
              </button>
              {guestLink.guests > 0 && (
                <button className="text-btn red" disabled={busy} onClick={revokeGuests}>
                  <UserX size={15} aria-hidden="true" />{t("Sign out guests")}
                </button>
              )}
            </div>
          </>
        ) : (
          <p className="note" style={{ marginTop: "0.6rem" }}>{t("This topic has no guest link yet. Show it to guests to make one.")}</p>
        )}
        <div className="toolbar" style={{ marginTop: "0.6rem" }}>
          <button className="text-btn" disabled={busy} aria-pressed={topic.shared}
            onClick={() => act(() => api.updateTopic(topic.id, { shared: !topic.shared }))}>
            {topic.shared ? <><EyeOff size={15} aria-hidden="true" />{t("Stop showing to guests")}</>
              : <><Eye size={15} aria-hidden="true" />{t("Show to guests")}</>}
          </button>
        </div>
        <p className="note" style={{ marginTop: "0.6rem" }}>
          {topic.shared ? t("Guests can read this topic’s reports. They can’t see the instructions or change anything.")
            : t("Only you can see this topic. Show it to guests to let people with the guest link read its reports.")}
        </p>

        <SectionHead aside={<Link to={`/archive?topic=${topic.id}`}>{t("All")}</Link>}>{t("Recent reports")}</SectionHead>
        {!reports.length ? <p className="note">{t("No reports yet.")}</p> : (
          <ul className="list">
            {reports.map((r) => (
              <li className="list-item" key={r.id} style={{ padding: "0.7rem 0" }}>
                <h3 style={{ fontSize: "1.0625rem" }}>
                  {!r.read_at && <span className="unread-dot" aria-label={t("Unread")} />}
                  <Link to={`/reports/${r.id}`}>{r.title}</Link>
                </h3>
                <p className="byline" style={{ marginTop: "0.2rem" }}>{dateTime(r.created_at)}</p>
              </li>
            ))}
          </ul>
        )}

        <SectionHead aside={plural(stories.length, "story", "stories")}>{t("Stories followed")}</SectionHead>
        {!stories.length ? <p className="note">{t("Stories are tracked from the first report on, so later reports skip what you already know unless it changes.")}</p> : (
          <ul className="list">
            {stories.map((s) => (
              <li className="list-item" key={s.id} style={{ padding: "0.75rem 0" }}>
                <h3 style={{ fontSize: "1.0625rem" }}>{s.title}</h3>
                <p className="byline" style={{ marginTop: "0.25rem" }}>
                  {t("First seen {when}", { when: dateTime(s.first_seen_at) })} · {t("in {reports}", { reports: plural(s.report_count, "report") })}
                  {s.history.length > 0 && <> · {s.history.map((h, i) => (
                    <span key={i}>{i > 0 && ", "}<Link to={`/reports/${h.report_id}`}>{h.status === "update" ? t("update") : t("first report")}</Link></span>
                  ))}</>}
                </p>
              </li>
            ))}
          </ul>
        )}

        <SectionHead>{t("Research runs")}</SectionHead>
        {!runs.length ? <p className="note">{t("No runs yet.")}</p> : (
          <ul className="list">
            {runs.map((r) => (
              <li className="list-item" key={r.id} style={{ padding: "0.7rem 0" }}>
                <p style={{ font: "600 0.9375rem/1.4 var(--sans)" }}>
                  <Link to={`/runs/${r.id}`}>{dateTime(r.created_at)}</Link>
                  <span className={r.status === "failed" ? "status-new" : "muted"}> · {runStatus(r.status)}</span>
                </p>
                <p className="byline" style={{ marginTop: "0.15rem" }}>
                  {trigger(r.trigger)}
                  {r.started_at && <> · {duration(r.started_at, r.finished_at)}</>}
                  {r.cost_usd > 0 && <> · {money(r.cost_usd)}</>}
                </p>
              </li>
            ))}
          </ul>
        )}

        <div className="toolbar" style={{ borderTop: "1px solid var(--rule)", marginTop: "2.4rem", paddingTop: "0.6rem" }}>
          <button className="text-btn red" onClick={remove} disabled={busy}>{t("Delete topic")}</button>
        </div>
      </main>
    </>
  );
}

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
    api.topic(editing).then((tp: Topic) => {
      setForm({ name: tp.name, instructions: tp.instructions, cadence: tp.cadence, weekday: tp.weekday, send_time: tp.send_time, timezone: tp.timezone });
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
      <Folio left={<Link to={editing ? `/topics/${editing}` : "/topics"}><ArrowLeft size={14} aria-hidden="true" />{editing ? t("Topic") : t("Topics")}</Link>}
        right={editing ? t("Edit") : t("New topic")} />
      <main className="page">
        <h1 className="headline">{editing ? t("Edit topic") : t("New topic")}</h1>
        {!loaded ? <Loading /> : (
          <form onSubmit={submit}>
            <label className="field">
              <span>{t("Name")}</span>
              <input className="input" required maxLength={120} value={form.name} onChange={(e) => set("name", e.target.value)}
                placeholder={t("Korean Peninsula")} />
            </label>
            <label className="field">
              <span>{t("What should it research?")}</span>
              <textarea className="textarea" required maxLength={8000} value={form.instructions}
                onChange={(e) => set("instructions", e.target.value)}
                placeholder={t("Military, nuclear and diplomatic developments involving North and South Korea, and how China, Russia, Japan and the US react.")} />
              <small>{t("Name the countries, actors and angles you care about. The research reads outlets from every region either way.")}</small>
            </label>
            <div className="field">
              <span>{t("How often")}</span>
              <div className="segmented" role="group" aria-label={t("How often")}>
                <button type="button" aria-pressed={form.cadence === "daily"} onClick={() => set("cadence", "daily")}>{t("Every day")}</button>
                <button type="button" aria-pressed={form.cadence === "weekly"} onClick={() => setForm({ ...form, cadence: "weekly", weekday: form.weekday ?? 0 })}>{t("Every week")}</button>
                <button type="button" aria-pressed={form.cadence === "manual"} onClick={() => set("cadence", "manual")}>{t("By hand")}</button>
              </div>
              <small>{form.cadence === "manual"
                ? t("Nothing runs on its own. Press Research now on the topic’s page whenever you want a report; it covers the latest day’s news.")
                : t("A weekly report covers the past seven days and skips what earlier reports already told you.")}</small>
            </div>
            {form.cadence !== "manual" && <div className="row-2">
              {form.cadence === "weekly" && (
                <label className="field">
                  <span>{t("Day")}</span>
                  <select className="select" value={form.weekday ?? 0} onChange={(e) => set("weekday", Number(e.target.value))}>
                    {[0, 1, 2, 3, 4, 5, 6].map((i) => <option key={i} value={i}>{weekdayName(i)}</option>)}
                  </select>
                </label>
              )}
              <label className="field">
                <span>{t("Report arrives at")}</span>
                <input className="input" type="time" required value={form.send_time} onChange={(e) => set("send_time", e.target.value)} />
              </label>
            </div>}
            {form.cadence !== "manual" && (
            <label className="field">
              <span>{t("Time zone")}</span>
              <input className="input" required value={form.timezone} onChange={(e) => set("timezone", e.target.value)} placeholder="Europe/Riga" />
              <small>{t("Research starts {n} minutes before; if it takes longer, the report arrives when it’s done.", { n: meta?.lead_minutes ?? 30 })}</small>
            </label>
            )}
            {error && <p className="error-note" role="alert">{error}</p>}
            <div className="actions">
              <button className="btn primary" type="submit" disabled={saving}>{saving ? t("Saving…") : editing ? t("Save changes") : t("Add topic")}</button>
              <Link className="btn" to={editing ? `/topics/${editing}` : "/topics"}>{t("Cancel")}</Link>
            </div>
          </form>
        )}
      </main>
    </>
  );
}
