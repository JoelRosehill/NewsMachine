import { Archive, Newspaper, Settings, SquarePen } from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { t } from "../lib/i18n";
import { isGuest } from "../lib/role";

const NAV = [
  { to: "/", label: "Briefings", icon: Newspaper, end: true },
  { to: "/archive", label: "Archive", icon: Archive },
  { to: "/topics", label: "Topics", icon: SquarePen },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function Globe({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="7" fill="var(--ink)" />
      <circle cx="16" cy="16" r="8.5" fill="none" stroke="var(--paper)" strokeWidth="2" />
      <path d="M7.5 16h17M16 7.5c-3 2.4-3 14.6 0 17M16 7.5c3 2.4 3 14.6 0 17" fill="none" stroke="var(--paper)" strokeWidth="1.5" />
      <circle cx="23" cy="10" r="3" fill="var(--red)" />
    </svg>
  );
}

export function Shell() {
  const nav = isGuest() ? NAV.filter((n) => n.to !== "/topics") : NAV;
  return (
    <div className="shell">
      <header className="masthead">
        <NavLink to="/" className="wordmark"><Globe />NewsMachine</NavLink>
        <nav aria-label={t("Main")}>
          {nav.map(({ to, label, end }) => <NavLink key={to} to={to} end={end}>{t(label)}</NavLink>)}
        </nav>
      </header>
      <Outlet />
      <nav className="tabbar" aria-label={t("Main")}>
        {nav.map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end}>
            <Icon size={21} strokeWidth={1.75} aria-hidden="true" />
            {t(label)}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

export function Folio({ left, right, wide }: { left: ReactNode; right?: ReactNode; wide?: boolean }) {
  return (
    <div className="folio">
      <div className={`folio-inner${wide ? " wide" : ""}`}>
        <span>{left}</span>
        {right != null && <span>{right}</span>}
      </div>
    </div>
  );
}

export function SectionHead({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <h2 className="section-head">
      <span>{children}</span>
      {aside != null && <small>{aside}</small>}
    </h2>
  );
}

export function Loading() {
  return (
    <div className="skeleton" aria-busy="true" aria-label={t("Loading")}>
      <i /><i /><i style={{ width: "92%" }} /><i style={{ width: "70%" }} />
    </div>
  );
}

export function ErrorNote({ error, retry }: { error: string; retry?: () => void }) {
  return (
    <div className="empty" role="alert">
      <h2>{t("Couldn’t load this.")}</h2>
      <p>{error}</p>
      {retry && <div className="actions"><button className="btn" onClick={retry}>{t("Try again")}</button></div>}
    </div>
  );
}
