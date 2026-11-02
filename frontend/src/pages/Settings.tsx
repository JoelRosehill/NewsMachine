import { Bell, BellOff, LogOut, Send } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { ErrorNote, Folio, Loading, SectionHead } from "../components/Shell";
import { dateTime, plural, relative } from "../lib/format";
import { currentEndpoint, disablePush, enablePush, isIOS, pushState, type PushState } from "../lib/push";
import { useLoad } from "../lib/useLoad";

export default function Settings() {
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

  if (error) return <><Folio left="Settings" /><div className="page"><ErrorNote error={error} retry={reload} /></div></>;
  if (!data) return <><Folio left="Settings" /><div className="page"><Loading /></div></>;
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

  const pushMessage: Record<PushState, string> = {
    "needs-https": meta.public_url ? `Notifications need the secure address. Open ${meta.public_url} instead.`
      : "Notifications need HTTPS. Run scripts\\https.ps1 on the server first.",
    "install-first": "On iPhone, notifications come through the home-screen app. In Safari tap Share, then Add to Home Screen, open NewsMachine from the home screen and turn them on there.",
    unsupported: "This browser can’t receive push notifications.",
    denied: isIOS ? "Notifications are blocked. Allow them in iOS Settings, Notifications, NewsMachine."
      : "Notifications are blocked for this site. Allow them in the browser’s site settings.",
    off: "Off on this device. When a report is ready you’ll see it only when you open the app.",
    on: "On for this device. You’ll be told when each report is ready.",
  };

  return (
    <>
      <Folio left="Settings" right={`v${meta.version}`} />
      <main className="page">
        <h1 className="headline">Settings</h1>

        <SectionHead>Notifications</SectionHead>
        <p>{pushMessage[state]}</p>
        <div className="actions">
          {state === "off" && <button className="btn primary" disabled={busy} onClick={() => act(enablePush)}><Bell size={16} aria-hidden="true" />Turn on notifications</button>}
          {state === "on" && <button className="btn" disabled={busy} onClick={() => act(() => disablePush(mine?.id))}><BellOff size={16} aria-hidden="true" />Turn off</button>}
          {subs.length > 0 && (
            <button className="btn" disabled={busy} onClick={() => act(async () => { await api.sendTest(); setSent(true); })}>
              <Send size={16} aria-hidden="true" />{sent ? "Test sent" : "Send a test"}
            </button>
          )}
        </div>
        {actionError && <p className="error-note" role="alert">{actionError}</p>}
        <p className="note" style={{ marginTop: "0.9rem" }}>
          {subs.length ? `Delivering to ${subs.map((s) => s.device_label + (s.last_error ? " (last attempt failed)" : "")).join(", ")}.`
            : "No device receives notifications yet."}
        </p>
        {log.length > 0 && (
          <ul className="events" style={{ marginTop: "0.8rem" }}>
            {log.map((n) => {
              const counts: Record<string, number> = {};
              n.deliveries.forEach((d) => { counts[d.status] = (counts[d.status] ?? 0) + 1; });
              const problem = n.deliveries.find((d) => d.error && d.status !== "sent");
              const summary = !n.dispatched_at ? `scheduled for ${dateTime(n.deliver_at)}`
                : !n.deliveries.length ? "no device had notifications on"
                : [counts.sent && `delivered to ${counts.sent}`, counts.pending && `${counts.pending} retrying`,
                   counts.failed && `${counts.failed} failed`, counts.expired && `${counts.expired} unsubscribed`].filter(Boolean).join(", ");
              return (
                <li key={n.id} title={problem ? `${problem.device_label}: ${problem.status_code ?? ""} ${problem.error}` : undefined}>
                  <time>{relative(n.dispatched_at ?? n.deliver_at).replace(" ago", "")}</time>
                  <span><a href={n.url}>{n.title}</a> <span className={counts.failed ? "status-new" : "muted"}>· {summary}</span></span>
                </li>
              );
            })}
          </ul>
        )}

        <SectionHead aside={plural(devices.length, "device")}>Devices</SectionHead>
        <ul className="list">
          {devices.map((d) => (
            <li key={d.id} className="list-item" style={{ display: "flex", justifyContent: "space-between", gap: "1rem", alignItems: "center", padding: "0.75rem 0" }}>
              <span>
                <b style={{ font: "700 0.9375rem/1.3 var(--sans)" }}>{d.label}</b>{d.current && <span className="label status-new" style={{ marginLeft: "0.5rem" }}>This device</span>}
                <span className="byline" style={{ display: "block", marginTop: "0.15rem" }}>Last seen {relative(d.last_seen_at)}{d.last_ip ? ` · ${d.last_ip}` : ""}</span>
              </span>
              {!d.current && (
                <button className="text-btn red" disabled={busy}
                  onClick={() => window.confirm(`Sign out “${d.label}”? It will need a new code.`) && act(() => api.revokeDevice(d.id))}>
                  Sign out
                </button>
              )}
            </li>
          ))}
        </ul>
        <p style={{ marginTop: "1rem" }}>
          To add a device, open this site on it and enter <b style={{ font: "800 1.125rem/1 var(--sans)", letterSpacing: "0.18em" }}>{code}</b>.
        </p>
        <p className="note" style={{ marginTop: "0.4rem" }}>
          Each code works once; a new one appears here and in access-code.txt on the server. On iPhone the home-screen app keeps its own sign-in, so it may ask for a code once too.
        </p>

        <SectionHead>Research</SectionHead>
        <dl className="facts">
          <dt>Model</dt><dd>{meta.deepseek_model}{meta.deepseek_configured ? "" : " (API key missing)"}</dd>
          <dt>Spent</dt><dd>${costs.last_7d.toFixed(2)} this week, ${costs.last_30d.toFixed(2)} in 30 days
            {costs.average_per_report_30d != null && <> (about ${costs.average_per_report_30d.toFixed(2)} a report)</>}</dd>
          <dt>Starts</dt><dd>{meta.lead_minutes} minutes before each report time</dd>
          <dt>Breadth</dt><dd>at least {meta.depth.countries} countries and {meta.depth.outlets} outlets per run</dd>
          <dt>Depth</dt><dd>up to {meta.depth.stories} stories, {meta.depth.sources_per_story}+ outlets read per story</dd>
          <dt>Tor</dt><dd>{!meta.tor_installed ? "not installed" : meta.tor.length ? meta.tor.map((t) => `${t.name} ${t.running ? "running" : "stopped"}`).join(", ") : "installed, starts when a state outlet needs it"}</dd>
          <dt>Address</dt><dd>{meta.public_url || "no public HTTPS address set"}</dd>
        </dl>

        <div className="toolbar" style={{ borderTop: "1px solid var(--rule)", marginTop: "2.4rem", paddingTop: "0.6rem" }}>
          <button className="text-btn red" onClick={() => window.confirm("Sign out this device? You’ll need a new code to get back in.") &&
            api.logout().then(() => window.location.replace("/unlock"))}><LogOut size={15} aria-hidden="true" />Sign out this device</button>
        </div>
      </main>
    </>
  );
}
