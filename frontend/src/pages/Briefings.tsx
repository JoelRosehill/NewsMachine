import { ArrowRight, Bell, BellOff, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import { api, type GuestTopic, type ReportSummary, type Topic } from "../api";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { displayTitle, folioDate, plural, relative, time, weekdaysName } from "../lib/format";
import { t } from "../lib/i18n";
import { platform } from "../lib/install";
import { isGuest } from "../lib/role";
import { isStandalone, setTopicNotify } from "../lib/push";
import { useLoad } from "../lib/useLoad";

export function schedule(topic: Topic) {
  if (topic.cadence === "manual") return t("Only when you start it");
  return topic.cadence === "daily" ? t("Daily at {time}", { time: topic.send_time })
    : t("{days} at {time}", { days: weekdaysName(topic.weekday), time: topic.send_time });
}

export function stageLabel(stages: { id: string; label: string }[], id: string | null) {
  const label = stages.find((s) => s.id === id)?.label;
  return label ? t(label) : t("Queued");
}

export default function Briefings() {
  const [params] = useSearchParams();
  const { data, error, reload } = useLoad(async () => {
    const [topics, reports, meta, guestTopics] = await Promise.all([
      api.topics(), api.reports({ limit: 60 }), api.meta(),
      isGuest() ? api.guestTopics().catch((): GuestTopic[] => []) : Promise.resolve<GuestTopic[]>([]),
    ]);
    return { topics, reports, meta, guestTopics };
  }, [], 15000);
  const [overrides, setOverrides] = useState<Record<number, boolean>>({});
  const [bellBusy, setBellBusy] = useState<number | null>(null);
  const [bellError, setBellError] = useState<string | null>(null);

  // The home-screen app was just signed in by a setup link: carry on with the guide's last step.
  if (params.get("welcome")) return <Navigate to="/setup?step=notify" replace />;

  const folio = t("Press review");
  if (error) return <><Folio left={folio} right={folioDate()} /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!data) return <><Folio left={folio} right={folioDate()} /><div className="page"><Loading /></div></>;

  const { topics, reports, meta, guestTopics } = data;
  const latest = new Map<number, ReportSummary>();
  for (const r of reports) if (!latest.has(r.topic_id)) latest.set(r.topic_id, r);
  const front = topics.map((tp) => ({ topic: tp, report: latest.get(tp.id) })).filter((x) => x.report)
    .sort((a, b) => b.report!.created_at.localeCompare(a.report!.created_at));
  const [lead, ...rest] = front;
  const working = topics.filter((tp) => tp.last_run && (tp.last_run.status === "running" || tp.last_run.status === "queued"));
  const waiting = topics.filter((tp) => !latest.has(tp.id));
  const stageIndex = (id: string | null) => Math.max(0, meta.stages.findIndex((s) => s.id === id)) + 1;
  const guest = isGuest();
  const guestNotify = new Map(guestTopics.map((tp) => [tp.id, tp.notify]));
  const notifyOn = (id: number) => overrides[id] ?? guestNotify.get(id) ?? false;
  const toggleBell = async (id: number) => {
    const on = notifyOn(id);
    setBellBusy(id);
    setBellError(null);
    try {
      await setTopicNotify(id, !on);
      setOverrides((prev) => ({ ...prev, [id]: !on }));
    } catch (err) {
      setBellError((err as Error).message);
    }
    setBellBusy(null);
  };
  const bellFor = (topic: Topic) => guest
    ? <TopicBell notify={notifyOn(topic.id)} busy={bellBusy === topic.id} onToggle={() => toggleBell(topic.id)} />
    : null;

  return (
    <>
      <Folio left={folio} right={folioDate()} />
      <main className="page">
        <SetupCard />
        {!topics.length && guest && (
          <div className="empty">
            <h2>{t("Nothing shared yet.")}</h2>
            <p>{t("Reports appear here once they are shared with guests.")}</p>
          </div>
        )}
        {!topics.length && !guest && (
          <div className="empty">
            <h2>{t("Nothing on the desk yet.")}</h2>
            <p>{t("Add a topic and NewsMachine will research it across the world’s press before your chosen time, then send you the report.")}</p>
            <div className="actions"><Link className="btn primary" to="/topics/new">{t("Add a topic")}</Link></div>
          </div>
        )}

        {lead && <LeadStory topic={lead.topic} report={lead.report!} bell={bellFor(lead.topic)} />}
        {guest && topics.length > 0 && (
          <p className="note guest-notify-note">{t("Notifications arrive when a new briefing is ready: tap the bell beside a topic.")}</p>
        )}
        {guest && bellError && <p className="error-note" role="alert">{bellError}</p>}

        {working.length > 0 && (
          <>
            <SectionHead>{t("On the desk")}</SectionHead>
            <ul className="list">
              {working.map((tp) => (
                <li className="list-item" key={tp.id}>
                  <h3>{guest ? tp.name : <Link to={`/runs/${tp.last_run!.id}`}>{tp.name}</Link>}</h3>
                  <p className="byline" style={{ marginTop: "0.3rem" }}>
                    <span className="live-dot" aria-hidden="true" />
                    {tp.last_run!.status === "queued" ? t("Waiting to start") :
                      t("{stage}, step {n} of {total}", { stage: stageLabel(meta.stages, tp.last_run!.stage),
                        n: stageIndex(tp.last_run!.stage), total: meta.stages.length })}
                    {guest && <> · {bellFor(tp)}</>}
                    {!guest && <>{" · "}<Link to={`/runs/${tp.last_run!.id}`}>{t("Follow the research")}</Link></>}
                  </p>
                </li>
              ))}
            </ul>
          </>
        )}

        {rest.length > 0 && (
          <>
            <SectionHead>{t("Other briefings")}</SectionHead>
            <ul className="list">
              {rest.map(({ topic, report }) => (
                <li className="list-item" key={topic.id}>
                  <h3>
                    {!report!.read_at && !guest && <span className="unread-dot" aria-label={t("Unread")} />}
                    <Link to={`/reports/${report!.id}`}>{displayTitle(report!.title, topic.name)}</Link>
                  </h3>
                  <p className="byline" style={{ marginTop: "0.3rem" }}><b>{topic.name}</b>{guest && <> · {bellFor(topic)}</>} · {relative(report!.created_at)}</p>
                  <p className="serif-small">{report!.tldr}</p>
                </li>
              ))}
            </ul>
          </>
        )}

        {waiting.length > 0 && (
          <>
            <SectionHead>{t("First reports coming")}</SectionHead>
            <ul className="list">
              {waiting.map((tp) => (
                <li className="list-item" key={tp.id}>
                  <h3>{guest ? tp.name : <Link to={`/topics/${tp.id}`}>{tp.name}</Link>}</h3>
                  <p className="byline" style={{ marginTop: "0.3rem" }}>
                    {tp.active ? `${schedule(tp)} · ${t("next {when}", { when: relative(tp.next_send_at) })}` : t("Paused")}
                    {guest && <> · {bellFor(tp)}</>}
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

const DISMISSED = "nm-setup-dismissed";

/** A quiet per-topic bell: it opts this guest in, and turns notifications on when they are still off. */
function TopicBell({ notify, busy, onToggle }: { notify: boolean; busy: boolean; onToggle: () => void }) {
  return (
    <button type="button" className="bell-btn" aria-pressed={notify} disabled={busy}
      onClick={(event) => { event.stopPropagation(); onToggle(); }}>
      {notify ? <Bell size={14} aria-hidden="true" /> : <BellOff size={14} aria-hidden="true" />}
      {notify ? t("Notifications on") : t("Notify me")}
    </button>
  );
}

/** On a phone that hasn't got the home-screen app (or hasn't allowed notifications in it yet): one quiet line
 *  pointing to the setup guide. */
function SetupCard() {
  const [hidden, setHidden] = useState(() => {
    try { return localStorage.getItem(DISMISSED) === "1"; } catch { return false; }
  });
  const needsApp = platform !== "desktop" && !isStandalone;
  const needsAlerts = isStandalone && "Notification" in window && Notification.permission === "default";
  if (hidden || !(needsApp || needsAlerts)) return null;
  const dismiss = () => {
    try { localStorage.setItem(DISMISSED, "1"); } catch { /* shown again next time */ }
    setHidden(true);
  };
  return (
    <aside className="setup-card">
      <Link to="/setup">
        <b>{needsApp ? t("Get the app on your home screen") : t("Turn on notifications")}</b>
        <span>{needsApp ? t("Two taps, then you’re told when each report is ready.") : t("So you hear when each report is ready.")}</span>
      </Link>
      <ArrowRight size={18} aria-hidden="true" />
      <button className="icon-btn" onClick={dismiss} aria-label={t("Not now")}><X size={18} /></button>
    </aside>
  );
}

function LeadStory({ topic, report, bell }: { topic: Topic; report: ReportSummary; bell?: ReactNode }) {
  return (
    <article>
      <h1 className="headline">
        <Link to={`/reports/${report.id}`}>{displayTitle(report.title, topic.name)}</Link>
      </h1>
      <p className="byline">
        <b>{topic.name}</b>{bell && <> · {bell}</>} · {t("filed {time}, {when}", { time: time(report.created_at), when: relative(report.created_at) })}
        {!report.read_at && !isGuest() && <> · <span className="status-new">{t("Unread")}</span></>}
        <br />
        {plural(report.story_count, "story", "stories")} · {plural(report.source_count, "source")} ·{" "}
        {t("{countries} scanned", { countries: plural(report.country_count, "country", "countries") })}
      </p>
      <p className="lead">{report.tldr}</p>
      <Link className="line-link" to={`/reports/${report.id}`}>
        {t("Read the briefing")}<ArrowRight size={18} aria-hidden="true" />
      </Link>
    </article>
  );
}
