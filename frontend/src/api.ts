// Typed access to the NewsMachine API. Every request carries the device cookie; a 401 means the device is locked.
import { getLang, type Lang } from "./lib/i18n";
import type { Role } from "./lib/role";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: init.body ? { "Content-Type": "application/json", ...init.headers } : init.headers,
  });
  if (res.status === 401 && !path.startsWith("/api/auth/")) {
    window.location.replace("/unlock");
    throw new ApiError(401, "Locked");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = Array.isArray(body.detail)
      ? body.detail.map((d: { msg: string }) => d.msg).join("; ")
      : body.detail;
    throw new ApiError(res.status, detail || `Request failed (${res.status})`);
  }
  return (res.status === 204 ? null : res.json()) as Promise<T>;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  body: body === undefined ? undefined : JSON.stringify(body),
});

// ---- types (mirror backend/newsmachine/api/*) ----

export type Cadence = "daily" | "weekly" | "manual";
export type RunStatus = "queued" | "running" | "succeeded" | "failed";

export interface RunSummary {
  id: number;
  status: RunStatus;
  stage: string | null;
  trigger: string;
  created_at: string;
  finished_at: string | null;
}

export interface Topic {
  id: number;
  name: string;
  instructions: string;
  cadence: Cadence;
  weekday: number | null;
  send_time: string;
  timezone: string;
  active: boolean;
  /** Guests (people who came in through the guest link) see this topic's reports. */
  shared: boolean;
  next_send_at: string | null;
  last_run: RunSummary | null;
}

export type TopicInput = Pick<Topic, "name" | "instructions" | "cadence" | "weekday" | "send_time"> &
  Partial<Pick<Topic, "timezone" | "active" | "shared">>;

export interface ReportSummary {
  id: number;
  run_id: number;
  topic_id: number;
  topic_name: string;
  title: string;
  tldr: string;
  created_at: string;
  read_at: string | null;
  pinned: boolean;
  story_count: number;
  source_count: number;
  country_count: number;
}

export type Ownership = "public" | "private" | "state" | "nonprofit";

export interface Perspective {
  id: number;
  story: string;
  outlet_id: string | null;
  outlet_name: string;
  domain: string;
  country: string | null;
  region: string | null;
  lat: number | null;
  lng: number | null;
  ownership: Ownership | null;
  reliability: "high" | "mixed" | "low" | null;
  language: string | null;
  url: string;
  headline: string;
  summary: string;
  stance: string;
}

export interface ReportStory {
  key: string;
  title: string;
  status: "new" | "update";
  summary: string;
  /** The researched story text (reports from 0.7 on); older reports have only the early summary. */
  text?: string;
  what_changed?: string | null;
  importance?: number;
}

export interface SectionNote {
  id: string;
  headline: string;
  worth_reading: boolean;
  why?: string | null;
  changed?: string | null;
}

export type ClaimStatus = "confirmed" | "single_source" | "contested" | "state_media_only" | "unverified" | string;

export interface Claim {
  story_key: string;
  statement: string;
  status: ClaimStatus;
  evidence_ids: number[];
  explanation?: string;
}

export interface Source {
  n: number;
  evidence_id: number;
  url: string;
  title: string;
  outlet: string;
  outlet_id?: string | null;
  country?: string | null;
  ownership?: Ownership | null;
  reliability?: string | null;
  route?: string;
}

export interface ReportData {
  stories?: ReportStory[];
  covered?: { title: string; reason?: string }[];
  claims?: Claim[];
  perspectives?: {
    regions?: { region: string; summary: string; outlets?: string[] }[];
    blindspots?: { regions?: string[]; description: string }[];
    consensus?: string;
    fault_lines?: string;
  };
  digest?: { notes?: SectionNote[]; watch?: string[] };
  sources?: Source[];
  coverage?: {
    candidates?: number;
    evidence?: number;
    countries?: Record<string, number>;
    outlets?: number;
    ownership?: Record<string, number>;
    regions?: Record<string, number>;
  };
  [key: string]: unknown;
}

export interface QualityCheck {
  name: string;
  ok: boolean;
  detail: string;
}

export interface Translation {
  language: Lang;
  status: "pending" | "running" | "done" | "failed";
  done: number;
  total: number;
  error: string | null;
}

export interface Report extends ReportSummary {
  markdown: string;
  html: string;
  data: ReportData;
  perspectives: Perspective[];
  quality: { score: number | null; passed?: number; total?: number; checks: QualityCheck[] };
  translation: Translation | null;
}

export interface Costs {
  last_24h: number;
  last_7d: number;
  last_30d: number;
  runs_30d: number;
  average_per_report_30d: number | null;
}

export interface StageStat {
  stage: string;
  started_at: string;
  events: number;
  tool_calls: number;
}

export interface Run extends RunSummary {
  topic_id: number;
  topic_name: string;
  slot_at: string | null;
  attempts: number;
  error: string | null;
  started_at: string | null;
  heartbeat_at: string | null;
  tokens_in: number;
  tokens_cached: number;
  tokens_out: number;
  cost_usd: number;
  report_id: number | null;
}

export interface RunDetail extends Run {
  stages: StageStat[];
}

export interface RunEvent {
  id: number;
  stage: string;
  kind: "stage" | "tool" | "model" | "info" | "warning";
  title: string;
  payload: Record<string, unknown> | null;
  created_at: string;
}

export interface StoryThread {
  id: number;
  title: string;
  summary: string;
  first_seen_at: string;
  last_reported_at: string;
  last_report_id: number | null;
  report_count: number;
  history: { report_id: number; date?: string; status: string; what_changed?: string | null }[];
}

export interface Meta {
  version: string;
  default_timezone: string;
  lead_minutes: number;
  deepseek_configured: boolean;
  deepseek_model: string;
  tor_installed: boolean;
  tor: { name: string; exit_country: string | null; running: boolean; socks_port: number; error: string | null }[];
  public_url: string;
  stages: { id: string; label: string }[];
  depth: { countries: number; outlets: number; stories: number; sources_per_story: number };
}

export interface Device {
  id: number;
  label: string;
  created_at: string;
  last_seen_at: string;
  last_ip: string | null;
  current: boolean;
  language: Lang;
  role: Role;
}

/** Owner's guest link for one topic: how many guests came in through it and whether the topic is shown. */
export interface TopicGuestLink {
  url: string;
  guests: number;
  shared: boolean;
}

/** A topic a guest can see, and whether that guest wants a push when its next briefing is ready. */
export interface GuestTopic {
  id: number;
  name: string;
  notify: boolean;
}

/** A public share link for a report, or for one story inside it. */
export interface ShareLink {
  url: string;
  token: string;
}

export interface Pairing {
  token: string;
  url: string;
  expires_at: string;
}

export interface PushSubscription {
  id: number;
  device_id: number;
  device_label: string;
  endpoint: string;
  created_at: string;
  last_success_at: string | null;
  last_error: string | null;
  current_device: boolean;
}

export interface NotificationLog {
  id: number;
  kind: "report" | "failure" | "test";
  title: string;
  body: string;
  url: string;
  deliver_at: string;
  dispatched_at: string | null;
  deliveries: {
    device_label: string;
    status: "pending" | "sent" | "failed" | "expired";
    attempts: number;
    status_code: number | null;
    error: string | null;
    sent_at: string | null;
  }[];
}

export interface ReportQuery {
  topic_id?: number;
  pinned?: boolean;
  unread?: boolean;
  q?: string;
  since?: string;
  until?: string;
  limit?: number;
  offset?: number;
}

const qs = (params: object) => {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined && v !== "" && v !== null);
  return entries.length ? "?" + new URLSearchParams(entries.map(([k, v]) => [k, String(v)])).toString() : "";
};

export const api = {
  meta: () => request<Meta>("/api/meta"),
  costs: () => request<Costs>("/api/costs"),
  topics: () => request<Topic[]>("/api/topics"),
  topic: (id: number) => request<Topic>(`/api/topics/${id}`),
  createTopic: (body: TopicInput) => request<Topic>("/api/topics", json("POST", body)),
  updateTopic: (id: number, body: Partial<TopicInput>) => request<Topic>(`/api/topics/${id}`, json("PATCH", body)),
  deleteTopic: (id: number) => request<null>(`/api/topics/${id}`, json("DELETE")),
  runTopic: (id: number) => request<Run>(`/api/topics/${id}/run`, json("POST")),
  // Report text comes in the app's language (the server translates it on first request and keeps it).
  stories: (topicId: number) => request<StoryThread[]>(`/api/topics/${topicId}/stories${qs({ lang: getLang() })}`),

  reports: (query: ReportQuery = {}) => request<ReportSummary[]>(`/api/reports${qs({ ...query, lang: getLang() })}`),
  report: (id: number) => request<Report>(`/api/reports/${id}${qs({ lang: getLang() })}`),
  updateReport: (id: number, body: { pinned?: boolean; read?: boolean }) =>
    request<ReportSummary>(`/api/reports/${id}${qs({ lang: getLang() })}`, json("PATCH", body)),
  deleteReport: (id: number) => request<null>(`/api/reports/${id}`, json("DELETE")),
  shareReport: (reportId: number, storyKey: string | null = null) =>
    request<ShareLink>(`/api/reports/${reportId}/share`, json("POST", { story_key: storyKey })),
  markdownUrl: (id: number) => `/api/reports/${id}/markdown${qs({ lang: getLang() })}`,

  runs: (query: { topic_id?: number; limit?: number } = {}) => request<Run[]>(`/api/runs${qs(query)}`),
  run: (id: number) => request<RunDetail>(`/api/runs/${id}`),
  runEvents: (id: number, after = 0) => request<RunEvent[]>(`/api/runs/${id}/events?after=${after}`),

  devices: () => request<Device[]>("/api/devices"),
  revokeDevice: (id: number) => request<null>(`/api/devices/${id}`, json("DELETE")),
  pairingCode: () => request<{ code: string }>("/api/auth/code"),
  pair: () => request<Pairing>("/api/auth/pair", json("POST")),
  authStatus: () => request<{ authenticated: boolean; language: Lang | null; role: Role | null }>("/api/auth/status"),
  topicGuestLink: (id: number) => request<TopicGuestLink>(`/api/topics/${id}/guest-link`),
  rotateTopicGuestLink: (id: number) => request<TopicGuestLink>(`/api/topics/${id}/guest-link`, json("POST")),
  revokeTopicGuests: (id: number) => request<null>(`/api/topics/${id}/guests`, json("DELETE")),
  guestTopics: () => request<GuestTopic[]>("/api/guests/topics"),
  setGuestNotify: (id: number, notify: boolean) =>
    request<null>(`/api/guests/topics/${id}/notify`, json("PUT", { notify })),
  setLanguage: (language: Lang) => request<null>("/api/devices/current/language", json("PUT", { language })),
  logout: () => request<null>("/api/auth/logout", json("POST")),

  pushKey: () => request<{ public_key: string }>("/api/push/key"),
  pushSubscriptions: () => request<PushSubscription[]>("/api/push/subscriptions"),
  subscribe: (sub: PushSubscriptionJSON) => request<PushSubscription>("/api/push/subscriptions", json("POST", sub)),
  unsubscribe: (id: number) => request<null>(`/api/push/subscriptions/${id}`, json("DELETE")),
  sendTest: () => request<{ id: number }>("/api/push/test", json("POST")),
  notifications: (limit = 30) => request<NotificationLog[]>(`/api/notifications?limit=${limit}`),
};
