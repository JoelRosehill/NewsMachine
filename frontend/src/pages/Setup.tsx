import { ArrowRight, Bell, Check, Copy, Download, EllipsisVertical, Send, Share, SquarePlus } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Folio, SectionHead } from "../components/Shell";
import { setLang, t, useLang, type Lang } from "../lib/i18n";
import { platform, setManifestPairing, useInstall } from "../lib/install";
import { enablePush, isStandalone, pushState, type PushState } from "../lib/push";
import { isGuest } from "../lib/role";
import { useLoad } from "../lib/useLoad";
import { pushMessage } from "./Settings";

const RENEW_LINK = 25 * 60 * 1000; // the server's sign-in links last 30 minutes

/** The setup guide: get NewsMachine onto the home screen and turn on notifications, with the steps for the phone
 *  in hand (iPhone Safari, Android Chrome, or a computer that should hand over to a phone). */
export default function Setup() {
  const { data: meta } = useLoad(() => api.meta(), []);
  const install = useInstall();
  const [push, setPush] = useState<PushState | null>(null);
  const [code, setCode] = useState<string | null>(null);
  const [linkReady, setLinkReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [tested, setTested] = useState(false);
  const guest = isGuest(); // came in through a topic's link: no access code to show, and the link is the way back

  useEffect(() => { pushState().then(setPush).catch(() => setPush("unsupported")); }, []);
  useEffect(() => { if (!guest) api.pairingCode().then((c) => setCode(c.code)).catch(() => undefined); }, [guest]);

  // iPhone Safari: the home-screen app keeps its own cookies, so give it a one-time sign-in link as its start
  // address. The page loads once with the link in its address, so the server writes it into the page's manifest
  // tag (whichever of the two iOS uses as the start address, it carries the link); renewed while the page is open.
  useEffect(() => {
    if (platform !== "ios" || isStandalone) return;
    let stop = false;
    const fresh = async () => {
      const pairing = await api.pair();
      const url = new URL(window.location.href);
      url.searchParams.set("pair", pairing.token);
      return { token: pairing.token, url };
    };
    if (!new URLSearchParams(window.location.search).get("pair")) {
      fresh().then(({ url }) => { if (!stop) window.location.replace(url); }).catch(() => undefined);
      return () => { stop = true; };
    }
    setLinkReady(true);
    const timer = window.setInterval(() => {
      fresh().then(({ token, url }) => {
        if (stop) return;
        setManifestPairing(token);
        window.history.replaceState(window.history.state, "", url);
      }).catch(() => undefined);
    }, RENEW_LINK);
    return () => { stop = true; window.clearInterval(timer); };
  }, []);

  const turnOn = async () => {
    setBusy(true);
    setProblem(null);
    try {
      await enablePush();
      setPush("on");
    } catch (err) {
      setProblem((err as Error).message);
      setPush(await pushState().catch((): PushState => "unsupported"));
    }
    setBusy(false);
  };
  const test = async () => {
    setBusy(true);
    try { await api.sendTest(); setTested(true); } catch (err) { setProblem((err as Error).message); }
    setBusy(false);
  };

  const inApp = isStandalone || install.installed;
  const alertsOn = push === "on";
  const notifyStep = (
    <NotifyStep push={push} busy={busy} tested={tested} onTurnOn={turnOn} onTest={test} problem={problem}
      publicUrl={meta?.public_url ?? ""} />
  );

  return (
    <>
      <Folio left={t("Setup")} right={<LanguageSwitch />} />
      <main className="page">
        <h1 className="headline">{t("NewsMachine on your phone")}</h1>
        <p className="lead">{guest
          ? t("Put the app on your home screen so the briefings shared with you are one tap away. Notifications are optional.")
          : t("Put the app on your home screen and turn on notifications: you’ll be told the moment each report is ready.")}</p>

        {platform === "desktop" && !inApp ? (
          guest ? <GuestHandover /> : <DesktopHandover publicUrl={meta?.public_url ?? window.location.origin} code={code} />
        ) : (
          <ol className="steps">
            {platform === "ios" && (
              <>
                <Step n={1} done={inApp} title={t("Add it to your home screen")}>
                  {!inApp && (
                    <ul className="how">
                      <li><Share size={18} aria-hidden="true" /><span>{t("Tap the Share button in Safari’s toolbar (at the bottom on iPhone, top right on iPad). If you only see ••• , tap that first.")}</span></li>
                      <li><SquarePlus size={18} aria-hidden="true" /><span>{t("Scroll down and tap Add to Home Screen, then Add.")}</span></li>
                    </ul>
                  )}
                </Step>
                <Step n={2} done={inApp} title={t("Open NewsMachine from your home screen")}>
                  {!inApp && (
                    guest ? <p>{t("It signs itself in the first time you open it. If it asks for a code, remove it from the home screen, open the link you were sent in Safari and add it again.")}</p> : (
                      <p>{linkReady ? t("It signs itself in the first time you open it.") : t("It will ask for a code once.")}
                        {code && <> {t("If it asks, enter")} <b className="code">{code}</b>.</>}</p>
                    )
                  )}
                </Step>
                <Step n={3} done={alertsOn} current={inApp} title={t("Switch on notifications")}>
                  {inApp ? notifyStep : <p className="muted">{t("This step happens in the home-screen app; this page opens there by itself.")}</p>}
                </Step>
              </>
            )}

            {platform === "ios-other" && (
              <Step n={1} title={t("Open this page in Safari")}>
                {guest ? <p>{t("On iPhone, apps are added to the home screen from Safari. Open the link you were sent in Safari, then come back to this guide.")}</p> : (
                  <>
                    <p>{t("On iPhone, apps with notifications are added from Safari. Copy the address and paste it into Safari.")}</p>
                    <CopyAddress />
                  </>
                )}
              </Step>
            )}

            {platform === "android" && (
              <>
                <Step n={1} done={inApp} title={t("Install the app")}>
                  {!inApp && (install.canPrompt ? (
                    <div className="actions" style={{ marginTop: "0.6rem" }}>
                      <button className="btn primary" onClick={() => install.prompt()}><Download size={16} aria-hidden="true" />{t("Install NewsMachine")}</button>
                    </div>
                  ) : (
                    <ul className="how">
                      <li><EllipsisVertical size={18} aria-hidden="true" /><span>{t("Tap the menu ⋮ at the top right of Chrome.")}</span></li>
                      <li><SquarePlus size={18} aria-hidden="true" /><span>{t("Tap Install app (or Add to Home screen), then Install.")}</span></li>
                    </ul>
                  ))}
                </Step>
                <Step n={2} done={alertsOn} current title={t("Switch on notifications")}>{notifyStep}</Step>
              </>
            )}

            {platform === "desktop" && inApp && <Step n={1} done={alertsOn} current title={t("Switch on notifications")}>{notifyStep}</Step>}
          </ol>
        )}

        {alertsOn && (inApp || platform === "android") && (
          <section className="set">
            <h2>{t("You’re set.")}</h2>
            <p>{guest ? t("Tap the bell beside a topic on the briefings page to hear when its next briefing is ready.")
              : t("Each report arrives at the time its topic is set for. The notification just says it’s ready; tap it to read.")}</p>
            <Link className="line-link" to="/">{t("Go to the briefings")}<ArrowRight size={18} aria-hidden="true" /></Link>
          </section>
        )}

        {platform === "ios" && !inApp && <p className="note" style={{ marginTop: "2rem" }}>{t("Needs iOS 16.4 or later.")}</p>}
      </main>
    </>
  );
}

function Step({ n, title, done, current, children }: { n: number; title: string; done?: boolean; current?: boolean; children?: ReactNode }) {
  return (
    <li className={`step${done ? " done" : current ? " current" : ""}`}>
      <span className="step-n" aria-hidden="true">{done ? <Check size={18} /> : n}</span>
      <div>
        <h3>{title}{done && <span className="sr-only"> ({t("done")})</span>}</h3>
        {children}
      </div>
    </li>
  );
}

function NotifyStep({ push, busy, tested, onTurnOn, onTest, problem, publicUrl }: {
  push: PushState | null; busy: boolean; tested: boolean; onTurnOn: () => void; onTest: () => void; problem: string | null; publicUrl: string;
}) {
  if (push == null) return null;
  return (
    <>
      {push === "off" && (
        <>
          <p>{t("Your phone will ask once; choose Allow.")}</p>
          <div className="actions" style={{ marginTop: "0.6rem" }}>
            <button className="btn primary" disabled={busy} onClick={onTurnOn}><Bell size={16} aria-hidden="true" />{t("Turn on notifications")}</button>
          </div>
        </>
      )}
      {push === "on" && (
        <>
          <p>{t("Notifications are on for this phone.")}</p>
          <div className="actions" style={{ marginTop: "0.6rem" }}>
            <button className="btn" disabled={busy || tested} onClick={onTest}><Send size={16} aria-hidden="true" />{tested ? t("Test sent: check your notifications") : t("Send a test")}</button>
          </div>
        </>
      )}
      {push !== "off" && push !== "on" && <p>{pushMessage(push, publicUrl)}</p>}
      {problem && <p className="error-note" role="alert">{problem}</p>}
    </>
  );
}

function DesktopHandover({ publicUrl, code }: { publicUrl: string; code: string | null }) {
  return (
    <>
      <SectionHead>{t("On your phone")}</SectionHead>
      <ol className="steps">
        <Step n={1} title={t("Open this address in Safari (iPhone) or Chrome (Android)")}>
          <p className="address">{publicUrl}</p>
          <CopyAddress value={publicUrl} />
        </Step>
        <Step n={2} title={t("Enter the code")}>
          {code ? <p><b className="code">{code}</b></p> : null}
          <p className="muted">{t("Each code works once; a fresh one appears here after it’s used.")}</p>
        </Step>
        <Step n={3} title={t("Open Settings, then the setup guide")}>
          <p className="muted">{t("It walks you through the home screen and notifications for that phone.")}</p>
        </Step>
      </ol>
    </>
  );
}

function GuestHandover() {
  return (
    <>
      <SectionHead>{t("On your phone")}</SectionHead>
      <ol className="steps">
        <Step n={1} title={t("Open the link you were sent")}>
          <p className="muted">{t("Use Safari on iPhone or Chrome on Android. No code is needed.")}</p>
        </Step>
        <Step n={2} title={t("Open Settings, then the setup guide")}>
          <p className="muted">{t("It shows the steps for that phone.")}</p>
        </Step>
      </ol>
    </>
  );
}

function CopyAddress({ value = window.location.origin + "/setup" }: { value?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="actions" style={{ marginTop: "0.6rem" }}>
      <button className="btn" onClick={() => navigator.clipboard.writeText(value).then(() => setCopied(true)).catch(() => undefined)}>
        {copied ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}{copied ? t("Copied") : t("Copy the address")}
      </button>
    </div>
  );
}

function LanguageSwitch() {
  const lang = useLang();
  const other: Lang = lang === "en" ? "lv" : "en";
  return (
    <button className="folio-switch" lang={other} onClick={() => setLang(other, api.setLanguage)}>
      {other === "lv" ? "Latviešu" : "English"}
    </button>
  );
}
