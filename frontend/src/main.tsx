import { lazy, StrictMode, Suspense, useMemo, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, RouterProvider } from "react-router-dom";
import { api } from "./api";
import { Folio, Loading, Shell } from "./components/Shell";
import { syncLang, t, useLang } from "./lib/i18n";
import { isGuest, setRole } from "./lib/role";
import { listenForInstallPrompt } from "./lib/install";
import { registerServiceWorker } from "./lib/push";
import Archive from "./pages/Archive";
import Briefings from "./pages/Briefings";
import ReportPage from "./pages/ReportPage";
import RunInspector from "./pages/RunInspector";
import Settings, { GuestSettings } from "./pages/Settings";
import Setup from "./pages/Setup";
import { TopicDetail, TopicEditor, TopicList } from "./pages/Topics";
import "./styles.css";

// The map pulls in MapLibre and the world outline; load it only when someone opens a map.
const MapPage = lazy(() => import("./pages/MapPage"));

function NotFound() {
  return (
    <>
      <Folio left={t("Not found")} />
      <main className="page">
        <div className="empty">
          <h2>{t("There’s nothing at this address.")}</h2>
          <p>{t("The report may have been deleted.")}</p>
          <div className="actions"><Link className="btn" to="/">{t("Back to the briefings")}</Link></div>
        </div>
      </main>
    </>
  );
}

// Pages a guest can't use show "not found" (the server refuses their data anyway).
const owner = (element: ReactElement) => (isGuest() ? <NotFound /> : element);

const routes = () => [
  {
    element: <Shell />,
    children: [
      { path: "/", element: <Briefings /> },
      { path: "/reports/:id", element: <ReportPage /> },
      { path: "/reports/:id/map", element: <Suspense fallback={<Loading />}><MapPage /></Suspense> },
      { path: "/archive", element: <Archive /> },
      { path: "/topics", element: owner(<TopicList />) },
      { path: "/topics/new", element: owner(<TopicEditor />) },
      { path: "/topics/:id", element: owner(<TopicDetail />) },
      { path: "/topics/:id/edit", element: owner(<TopicEditor />) },
      { path: "/runs/:id", element: owner(<RunInspector />) },
      { path: "/setup", element: owner(<Setup />) },
      { path: "/settings", element: isGuest() ? <GuestSettings /> : <Settings /> },
      { path: "*", element: <NotFound /> },
    ],
  },
];

// Switching language rebuilds the app, so every page reloads its text (and reports) in the new language.
function App() {
  const lang = useLang();
  const router = useMemo(() => createBrowserRouter(routes()), [lang]); // eslint-disable-line react-hooks/exhaustive-deps
  return <RouterProvider key={lang} router={router} />;
}

listenForInstallPrompt();
registerServiceWorker();
api.authStatus()
  .then((s) => { setRole(s.role); syncLang(s.language, api.setLanguage); })
  .catch(() => undefined)
  .finally(() => createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  ));
