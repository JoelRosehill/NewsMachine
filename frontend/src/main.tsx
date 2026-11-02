import { lazy, StrictMode, Suspense, useMemo } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, RouterProvider } from "react-router-dom";
import { api } from "./api";
import { Folio, Loading, Shell } from "./components/Shell";
import { syncLang, t, useLang } from "./lib/i18n";
import { listenForInstallPrompt } from "./lib/install";
import { registerServiceWorker } from "./lib/push";
import Archive from "./pages/Archive";
import Briefings from "./pages/Briefings";
import ReportPage from "./pages/ReportPage";
import RunInspector from "./pages/RunInspector";
import Settings from "./pages/Settings";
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

const routes = [
  {
    element: <Shell />,
    children: [
      { path: "/", element: <Briefings /> },
      { path: "/reports/:id", element: <ReportPage /> },
      { path: "/reports/:id/map", element: <Suspense fallback={<Loading />}><MapPage /></Suspense> },
      { path: "/archive", element: <Archive /> },
      { path: "/topics", element: <TopicList /> },
      { path: "/topics/new", element: <TopicEditor /> },
      { path: "/topics/:id", element: <TopicDetail /> },
      { path: "/topics/:id/edit", element: <TopicEditor /> },
      { path: "/runs/:id", element: <RunInspector /> },
      { path: "/setup", element: <Setup /> },
      { path: "/settings", element: <Settings /> },
      { path: "*", element: <NotFound /> },
    ],
  },
];

// Switching language rebuilds the app, so every page reloads its text (and reports) in the new language.
function App() {
  const lang = useLang();
  const router = useMemo(() => createBrowserRouter(routes), [lang]); // eslint-disable-line react-hooks/exhaustive-deps
  return <RouterProvider key={lang} router={router} />;
}

listenForInstallPrompt();
registerServiceWorker();
api.authStatus().then((s) => syncLang(s.language, api.setLanguage)).catch(() => undefined);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
