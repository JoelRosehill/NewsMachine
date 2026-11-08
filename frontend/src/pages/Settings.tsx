import { Bell, BellOff, LogOut, Send, Smartphone } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type GuestTopic } from "../api";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { dateTime, money, plural, relative } from "../lib/format";
import { setLang, t, useLang, type Lang } from "../lib/i18n";
import { platform } from "../lib/install";
import { currentEndpoint, disablePush, enablePush, isIOS, isStandalone, pushState, setTopicNotify, type PushState } from "../lib/push";
import { useLoad } from "../lib/useLoad";

const LANGUAGES: { id: Lang; label: string }[] = [{ id: "en", label: "English" }, { id: "lv", label: "Latviešu" }];

export function pushMessage(state: PushState, publicUrl: string): string {
  switch (state) {
    case "needs-https":
      return publicUrl ? t("Notifications need the secure address. Open {url} instead.", { url: publicUrl })
        : t("Notifications need HTTPS. Run scripts\\https.ps1 on the server first.");
    case "install-first":
      return t("On iPhone, notifications come through the home-screen app. The setup guide shows how to add it.");
    case "unsupported":
      return t("This browser can’t receive push notifications.");
    case "denied":
      return isIOS ? t("Notifications are blocked. Allow them in iOS Settings, Notifications, NewsMachine.")
        : t("Notifications are blocked for this site. Allow them in the browser’s site settings.");
    case "off":
      return t("Off on this device. When a report is ready you’ll see it only when you open the app.");
    case "on":
      return t("On for this device. You’ll be told when each report is ready.");
  }
}

export default function Settings() {
  const lang = useLang();
  const { data, error, reload } = useLoad(async () => {
    const [meta, devices, subs, log, code, state, endpoint, costs] = await Promise.all([
      api.meta(), api.devices(), api.pushSubscriptions(), api.notifications(15), api.pairingCode(),
      pushState().catch((): PushState => "unsupported"), currentEndpoint().catch(() => null), api.costs(),
    ]);
    return { meta, devices, subs, log, code: code.code, state, endpoint, costs };
  }, [], 15000);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  if (error) return <><Folio left={t("Settings")} /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!data) return <><Folio left={t("Settings")} /><div className="page"><Loading /></div></>;
  const { meta, devices, subs, log, code, endpoint, costs } = data;
  const mine = subs.find((s) => s.endpoint === endpoint);
  // Subscribed in this browser but unknown to the server (e.g. after a reset): treat as off.
  const state: PushState = data.state === "on" && !mine ? "off" : data.state;

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setActionError(null);
    try { await fn(); await reload(); } catch (err) { setActionError((err as Error).message); }
    setBusy(false);
  };

  return (
    <>
      <Folio left={t("Settings")} right={`v${meta.version}`} />
      <main className="page">
        <h1 className="headline">{t("Settings")}</h1>

        <SectionHead>{t("Language")}</SectionHead>
        <div className="segmented" role="group" aria-label={t("Language")}>
          {LANGUAGES.map((l) => (
            <button key={l.id} lang={l.id} aria-pressed={lang === l.id} onClick={() => setLang(l.id, api.setLanguage)}>{l.label}</button>
          ))}
        </div>
        <p className="note" style={{ marginTop: "0.7rem" }}>
          {lang === "lv"
            ? t("Reports are translated into Latvian by DeepSeek as soon as they are written, and kept. Older reports are translated the first time you open them. Notifications on this device come in Latvian too.")
            : t("Choose Latviešu to read the app and the reports in Latvian on this device.")}
        </p>

        <SectionHead>{t("Notifications")}</SectionHead>
        <p>{pushMessage(state, meta.public_url)}</p>
        <div className="actions">
          {state === "off" && <button className="btn primary" disabled={busy} onClick={() => act(enablePush)}><Bell size={16} aria-hidden="true" />{t("Turn on notifications")}</button>}
          {state === "on" && <button className="btn" disabled={busy} onClick={() => act(() => disablePush(mine?.id))}><BellOff size={16} aria-hidden="true" />{t("Turn off")}</button>}
          {subs.length > 0 && (
            <button className="btn" disabled={busy} onClick={() => act(async () => { await api.sendTest(); setSent(true); })}>
              <Send size={16} aria-hidden="true" />{sent ? t("Test sent") : t("Send a test")}
            </button>
          )}
          {platform !== "desktop" && !isStandalone && (
            <Link className="btn" to="/setup"><Smartphone size={16} aria-hidden="true" />{t("Setup guide")}</Link>
          )}
        </div>
        {actionError && <p className="error-note" role="alert">{actionError}</p>}
        <p className="note" style={{ marginTop: "0.9rem" }}>
          {subs.length ? t("Delivering to {devices}.", { devices: subs.map((s) => s.device_label + (s.last_error ? ` (${t("last attempt failed")})` : "")).join(", ") })
            : t("No device receives notifications yet.")}
        </p>
        {log.length > 0 && (
          <ul className="events" style={{ marginTop: "0.8rem" }}>
            {log.map((n) => {
              const counts: Record<string, number> = {};
              n.deliveries.forEach((d) => { counts[d.status] = (counts[d.status] ?? 0) + 1; });
              const problem = n.deliveries.find((d) => d.error && d.status !== "sent");
              const summary = !n.dispatched_at ? t("scheduled for {when}", { when: dateTime(n.deliver_at) })
                : !n.deliveries.length ? t("no device had notifications on")
                : [counts.sent && t("delivered to {n}", { n: counts.sent }), counts.pending && t("{n} retrying", { n: counts.pending }),
                   counts.failed && t("{n} failed", { n: counts.failed }), counts.expired && t("{n} unsubscribed", { n: counts.expired })].filter(Boolean).join(", ");
              return (
                <li key={n.id} title={problem ? `${problem.device_label}: ${problem.status_code ?? ""} ${problem.error}` : undefined}>
                  <time>{relative(n.dispatched_at ?? n.deliver_at).replace(/ ago$/, "")}</time>
                  <span><a href={n.url}>{n.title}</a> <span className={counts.failed ? "status-new" : "muted"}>· {summary}</span></span>
                </li>
              );
            })}
          </ul>
        )}

        <SectionHead aside={plural(devices.length, "device")}>{t("Devices")}</SectionHead>
        <ul className="list">
          {devices.map((d) => (
            <li key={d.id} className="list-item" style={{ display: "flex", justifyContent: "space-between", gap: "1rem", alignItems: "center", padding: "0.75rem 0" }}>
              <span>
                <b style={{ font: "700 0.9375rem/1.3 var(--sans)" }}>{d.label}</b>{d.current && <span className="label status-new" style={{ marginLeft: "0.5rem" }}>{t("This device")}</span>}
                <span className="byline" style={{ display: "block", marginTop: "0.15rem" }}>
                  {d.role === "guest" && <>{t("Guest")} · </>}{t("Last seen {when}", { when: relative(d.last_seen_at) })}{d.last_ip ? ` · ${d.last_ip}` : ""}{d.language === "lv" ? " · LV" : ""}
                </span>
              </span>
              {!d.current && (
                <button className="text-btn red" disabled={busy}
                  onClick={() => window.confirm(t("Sign out “{name}”? It will need a new code.", { name: d.label })) && act(() => api.revokeDevice(d.id))}>
                  {t("Sign out")}
                </button>
              )}
            </li>
          ))}
        </ul>
        <p style={{ marginTop: "1rem" }}>
          {t("To add a device, open this site on it and enter")} <b style={{ font: "800 1.125rem/1 var(--sans)", letterSpacing: "0.18em" }}>{code}</b>.
        </p>
        <p className="note" style={{ marginTop: "0.4rem" }}>
          {t("Each code works once; a new one appears here and in access-code.txt on the server. On a phone, the setup guide signs in the home-screen app for you.")}
        </p>

        <SectionHead>{t("Research")}</SectionHead>
        <dl className="facts">
          <dt>{t("Model")}</dt><dd>{meta.deepseek_model}{meta.deepseek_configured ? "" : ` (${t("API key missing")})`}</dd>
          <dt>{t("Spent")}</dt><dd>{t("{week} this week, {month} in 30 days", { week: money(costs.last_7d), month: money(costs.last_30d) })}
            {costs.average_per_report_30d != null && <> ({t("about {cost} a report", { cost: money(costs.average_per_report_30d) })})</>}</dd>
          <dt>{t("Starts")}</dt><dd>{t("{n} minutes before each report time", { n: meta.lead_minutes })}</dd>
          <dt>{t("Breadth")}</dt><dd>{t("at least {countries} countries and {outlets} outlets per run", { countries: meta.depth.countries, outlets: meta.depth.outlets })}</dd>
          <dt>{t("Depth")}</dt><dd>{t("up to {stories} stories, {sources}+ outlets read per story", { stories: meta.depth.stories, sources: meta.depth.sources_per_story })}</dd>
          <dt>Tor</dt><dd>{!meta.tor_installed ? t("not installed") : meta.tor.length ? meta.tor.map((x) => `${x.name} ${x.running ? t("running") : t("stopped")}`).join(", ") : t("installed, starts when a state outlet needs it")}</dd>
          <dt>{t("Address")}</dt><dd>{meta.public_url || t("no public HTTPS address set")}</dd>
        </dl>

        <div className="toolbar" style={{ borderTop: "1px solid var(--rule)", marginTop: "2.4rem", paddingTop: "0.6rem" }}>
          <button className="text-btn red" onClick={() => window.confirm(t("Sign out this device? You’ll need a new code to get back in.")) &&
            api.logout().then(() => window.location.replace("/unlock"))}><LogOut size={15} aria-hidden="true" />{t("Sign out this device")}</button>
        </div>
      </main>
    </>
  );
}

/** What a guest gets under Settings: the language, notifications for their topics, and signing out. */
export function GuestSettings() {
  const lang = useLang();
  const { data, error, reload } = useLoad(async () => {
    const [meta, subs, state, endpoint, topics] = await Promise.all([
      api.meta(), api.pushSubscriptions(), pushState().catch((): PushState => "unsupported"),
      currentEndpoint().catch(() => null), api.guestTopics(),
    ]);
    return { meta, subs, state, endpoint, topics };
  }, [], 15000);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  if (error) return <><Folio left={t("Settings")} /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!data) return <><Folio left={t("Settings")} /><div className="page"><Loading /></div></>;
  const { meta, subs, state: rawState, endpoint, topics } = data;
  const mine = subs.find((s) => s.endpoint === endpoint);
  // Subscribed in this browser but unknown to the server (e.g. after a reset): treat as off.
  const state: PushState = rawState === "on" && !mine ? "off" : rawState;

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setActionError(null);
    try { await fn(); await reload(); } catch (err) { setActionError((err as Error).message); }
    setBusy(false);
  };
  const toggleTopic = (topic: GuestTopic) => act(() => setTopicNotify(topic.id, !topic.notify));

  return (
    <>
      <Folio left={t("Settings")} />
      <main className="page">
        <h1 className="headline">{t("Settings")}</h1>
        <SectionHead>{t("Language")}</SectionHead>
        <div className="segmented" role="group" aria-label={t("Language")}>
          {LANGUAGES.map((l) => (
            <button key={l.id} lang={l.id} aria-pressed={lang === l.id} onClick={() => setLang(l.id, api.setLanguage)}>{l.label}</button>
          ))}
        </div>
        <p className="note" style={{ marginTop: "1.2rem" }}>{t("You’re reading as a guest: the reports shared with you, nothing else.")}</p>
        {platform !== "desktop" && !isStandalone && (
          <div className="actions">
            <Link className="btn" to="/setup"><Smartphone size={16} aria-hidden="true" />{t("Setup guide")}</Link>
          </div>
        )}

        <SectionHead>{t("Notifications")}</SectionHead>
        <p>{pushMessage(state, meta.public_url)}</p>
        <div className="actions">
          {state === "off" && <button className="btn primary" disabled={busy} onClick={() => act(enablePush)}><Bell size={16} aria-hidden="true" />{t("Turn on notifications")}</button>}
          {state === "on" && <button className="btn" disabled={busy} onClick={() => act(() => disablePush(mine?.id))}><BellOff size={16} aria-hidden="true" />{t("Turn off")}</button>}
        </div>
        {actionError && <p className="error-note" role="alert">{actionError}</p>}
        {topics.length > 0 && (
          <>
            <p className="note" style={{ marginTop: "1rem" }}>{t("Choose the topics you want to hear about.")}</p>
            <ul className="list">
              {topics.map((topic) => (
                <li className="list-item guest-topic" key={topic.id}>
                  <span className="guest-topic-name">{topic.name}</span>
                  <button type="button" className="bell-btn" aria-pressed={topic.notify} disabled={busy}
                    onClick={() => toggleTopic(topic)}>
                    {topic.notify ? <Bell size={15} aria-hidden="true" /> : <BellOff size={15} aria-hidden="true" />}
                    {topic.notify ? t("Notifications on") : t("Notify me")}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}

        <div className="toolbar" style={{ borderTop: "1px solid var(--rule)", marginTop: "2.4rem", paddingTop: "0.6rem" }}>
          <button className="text-btn red" onClick={() => api.logout().then(() => window.location.replace("/unlock"))}>
            <LogOut size={15} aria-hidden="true" />{t("Sign out this device")}
          </button>
        </div>
      </main>
    </>
  );
}
