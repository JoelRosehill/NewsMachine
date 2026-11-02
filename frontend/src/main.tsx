import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, RouterProvider } from "react-router-dom";
import { Folio, Loading, Shell } from "./components/Shell";
import { registerServiceWorker } from "./lib/push";
import Archive from "./pages/Archive";
import Briefings from "./pages/Briefings";
import ReportPage from "./pages/ReportPage";
import RunInspector from "./pages/RunInspector";
import Settings from "./pages/Settings";
import { TopicDetail, TopicEditor, TopicList } from "./pages/Topics";
import "./styles.css";

// The map pulls in MapLibre and the world outline; load it only when someone opens a map.
const MapPage = lazy(() => import("./pages/MapPage"));

function NotFound() {
  return (
    <>
      <Folio left="Not found" />
      <main className="page">
        <div className="empty">
          <h2>There’s nothing at this address.</h2>
          <p>The report may have been deleted.</p>
          <div className="actions"><Link className="btn" to="/">Back to the briefings</Link></div>
        </div>
      </main>
    </>
  );
}

const router = createBrowserRouter([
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
      { path: "/settings", element: <Settings /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

registerServiceWorker();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
