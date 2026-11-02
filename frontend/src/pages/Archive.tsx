import { Pin, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type ReportSummary } from "../api";
import { ErrorNote, Folio, Loading } from "../components/Shell";
import { dayKey, displayTitle, plural, time } from "../lib/format";
import { t } from "../lib/i18n";
import { useLoad } from "../lib/useLoad";

const PAGE = 30;
type Filter = "all" | "unread" | "pinned";

export default function Archive() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const filter = (params.get("show") as Filter) ?? "all";
  const topicId = params.get("topic") ? Number(params.get("topic")) : undefined;
  const [draft, setDraft] = useState(q);
  const [extra, setExtra] = useState<ReportSummary[]>([]);
  const [more, setMore] = useState(true);

  const query = { q, topic_id: topicId, unread: filter === "unread" ? true : undefined, pinned: filter === "pinned" ? true : undefined };
  const { data: topics } = useLoad(() => api.topics(), []);
  const { data: first, error, reload } = useLoad(() => api.reports({ ...query, limit: PAGE }), [q, filter, topicId]);

  useEffect(() => { setExtra([]); setMore(true); }, [q, filter, topicId]);
  useEffect(() => { setDraft(q); }, [q]);

  const set = (key: string, value: string | undefined) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    setParams(next, { replace: true });
  };

  const loadMore = async () => {
    const page = await api.reports({ ...query, limit: PAGE, offset: (first?.length ?? 0) + extra.length });
    setExtra([...extra, ...page]);
    setMore(page.length === PAGE);
  };

  const reports = [...(first ?? []), ...extra];
  const days: [string, ReportSummary[]][] = [];
  for (const r of reports) {
    const key = dayKey(r.created_at);
    const last = days[days.length - 1];
    if (last && last[0] === key) last[1].push(r); else days.push([key, [r]]);
  }

  return (
    <>
      <Folio left={t("Archive")} right={first ? plural(reports.length, "report") : undefined} />
      <main className="page">
        <form role="search" onSubmit={(e) => { e.preventDefault(); set("q", draft.trim() || undefined); }}
          style={{ display: "flex", gap: "0.5rem" }}>
          <label style={{ flex: 1, position: "relative" }}>
            <Search size={18} aria-hidden="true" style={{ position: "absolute", left: "0.7rem", top: "0.85rem", color: "var(--ink-3)" }} />
            <input className="input" type="search" value={draft} onChange={(e) => setDraft(e.target.value)}
              placeholder={t("Search reports")} aria-label={t("Search reports")} style={{ paddingLeft: "2.3rem" }} />
          </label>
          <button className="btn" type="submit">{t("Search")}</button>
        </form>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.6rem", alignItems: "center", marginTop: "0.8rem" }}>
          <div className="segmented" role="group" aria-label={t("Show")}>
            {(["all", "unread", "pinned"] as Filter[]).map((f) => (
              <button key={f} aria-pressed={filter === f} onClick={() => set("show", f === "all" ? undefined : f)}>
                {f === "all" ? t("All") : f === "unread" ? t("Unread") : t("Pinned")}
              </button>
            ))}
          </div>
          {topics && topics.length > 1 && (
            <select className="select" style={{ width: "auto", minHeight: "2.4rem" }} value={topicId ?? ""}
              onChange={(e) => set("topic", e.target.value || undefined)} aria-label={t("Topic")}>
              <option value="">{t("All topics")}</option>
              {topics.map((tp) => <option key={tp.id} value={tp.id}>{tp.name}</option>)}
            </select>
          )}
        </div>

        {error ? <ErrorNote error={error} retry={reload} /> : !first ? <Loading /> : !reports.length ? (
          <div className="empty">
            <h2>{q ? t("Nothing matches “{q}”.", { q }) : filter === "unread" ? t("You’re all caught up.") : filter === "pinned" ? t("No pinned reports.") : t("No reports yet.")}</h2>
            <p>{q ? t("Try fewer words, or search all topics.") : filter === "pinned" ? t("Pin a report to keep it at hand here.") : t("Reports appear here after each research run.")}</p>
          </div>
        ) : (
          <>
            {days.map(([day, list]) => (
              <section key={day}>
                <h2 className="day-head">{day}</h2>
                <ul className="list">
                  {list.map((r) => (
                    <li className="list-item" key={r.id}>
                      <h3>
                        {!r.read_at && <span className="unread-dot" aria-label={t("Unread")} />}
                        <Link to={`/reports/${r.id}`}>{displayTitle(r.title, r.topic_name)}</Link>
                        {r.pinned && <Pin size={14} aria-label={t("Pinned")} style={{ display: "inline", marginLeft: "0.4rem", color: "var(--red-ink)" }} />}
                      </h3>
                      <p className="byline" style={{ marginTop: "0.3rem" }}>
                        <b>{r.topic_name}</b> · {time(r.created_at)} · {plural(r.story_count, "story", "stories")} ·{" "}
                        {t("{countries} scanned", { countries: plural(r.country_count, "country", "countries") })}
                      </p>
                      <p className="serif-small">{r.tldr}</p>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
            {more && reports.length >= PAGE && (
              <div className="actions"><button className="btn" onClick={loadMore}>{t("Older reports")}</button></div>
            )}
          </>
        )}
      </main>
    </>
  );
}
