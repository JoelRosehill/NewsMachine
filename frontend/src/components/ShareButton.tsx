import { Check, Share2 } from "lucide-react";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { api } from "../api";
import { t } from "../lib/i18n";

interface ShareButtonProps {
  reportId: number;
  storyKey?: string | null;
  title: string;
  className?: string;
}

/** The public address of the server: the one in Settings when set, this origin otherwise. */
async function publicOrigin() {
  try {
    return (await api.meta()).public_url || window.location.origin;
  } catch {
    return window.location.origin;
  }
}

/** A small square share action. It never opens the story it sits on. */
export default function ShareButton({ reportId, storyKey = null, title, className }: ShareButtonProps) {
  const [status, setStatus] = useState<"copied" | "error" | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const show = (next: "copied" | "error") => {
    setStatus(next);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setStatus(null), 2000);
  };

  const share = async (event: MouseEvent<HTMLButtonElement>) => {
    // The story header is itself a disclosure; a share must never toggle it.
    event.preventDefault();
    event.stopPropagation();
    if (busy) return;
    setBusy(true);
    setStatus(null);
    try {
      const link = await api.shareReport(reportId, storyKey);
      const base = (await publicOrigin()).replace(/\/$/, "");
      const url = link.url.startsWith("http") ? link.url : `${base}${link.url.startsWith("/") ? "" : "/"}${link.url}`;
      if (navigator.share) {
        try {
          await navigator.share({ title, url });
        } catch (err) {
          if ((err as DOMException).name !== "AbortError") throw err;
        }
      } else {
        try {
          await navigator.clipboard.writeText(url);
          show("copied");
        } catch {
          window.prompt(t("Copy this link"), url);
        }
      }
    } catch {
      show("error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className={`share${className ? ` ${className}` : ""}`}>
      <button type="button" className="share-btn" aria-label={`${t("Share")}: ${title}`} title={t("Share")} disabled={busy} onClick={share}>
        {status === "copied" ? <Check size={18} aria-hidden="true" /> : <Share2 size={18} aria-hidden="true" />}
      </button>
      {status && (
        <span className={`share-note${status === "error" ? " error" : ""}`} role="status">
          {status === "copied" ? t("Link copied") : t("Couldn’t share")}
        </span>
      )}
    </span>
  );
}
