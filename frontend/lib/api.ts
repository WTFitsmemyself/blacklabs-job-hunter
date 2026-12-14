const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/v1${path}`, { credentials: "include", ...init });
  } catch {
    throw new ApiError(0, "The API is not reachable");
  }
  if (!res.ok) {
    let message = res.statusText, code: string | undefined;
    try {
      const body = await res.json();
      const d = body?.detail;
      if (typeof d === "string") message = d;
      else if (d && typeof d === "object" && !Array.isArray(d)) { message = d.message ?? message; code = d.code; }
    } catch {}
    throw new ApiError(res.status, message, code);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const apiBase = BASE;

export type Status = "connected" | "disconnected" | "unavailable";
export type Integration = { key: string; name: string; group: string; status: Status; detail: string };
export type User = { email: string; name: string | null; picture: string | null; provider: string };
export type Overview = {
  has_data: boolean;
  jobs_by_seniority: { junior: number | null; mid: number | null; senior: number | null };
  vacancies: { total: number | null; delta: number | null; daily: number[] };
  response_index: { value: number | null; offers: number | null; responses: number | null };
  salary_trend: { label: string; you: number; market: number }[];
};

export type Skill = { name: string; kind: "skill" | "tool" };
export type Experience = { title: string; company: string; start: string | null; end: string | null; bullets: string[] };
export type Education = { degree: string; school: string; year: string | null };
export type Certification = { name: string; issuer: string | null };
export type Language = { name: string; level: string | null };
export type PortfolioItem = { title: string; url: string | null };
export type ProfileData = {
  full_name: string | null; headline: string | null; email: string | null; phone: string | null; location: string | null;
  summary: string | null; linkedin_url: string | null; portfolio_url: string | null;
  skills: Skill[]; experience: Experience[]; education: Education[]; certifications: Certification[];
  languages: Language[]; portfolio: PortfolioItem[];
};
export type ProfileResponse = { exists: boolean; source_resume_id: number | null; data: ProfileData };
export type PreferencesData = {
  titles: string[]; seniority: string[]; employment_types: string[]; remote_scopes: string[]; industries: string[];
  salary_min: number | null; salary_currency: string; work_countries: string[]; excluded_countries: string[];
};
export type ResumeItem = {
  id: number; filename: string; status: "pending" | "parsing" | "parsed" | "failed"; error: string | null;
  is_primary: boolean; size: number; created_at: string | null; parsed: boolean;
};

export async function apiJson<T>(path: string, method: string, body: unknown): Promise<T> {
  return api<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export type Job = {
  id: number; title: string; company_name: string; company_logo: string | null; url: string; apply_url: string;
  location_raw: string | null; remote_type: string; remote_regions: string[]; employment_type: string | null; seniority: string | null;
  salary_min: number | null; salary_max: number | null; salary_currency: string | null; tags: string[];
  posted_at: string; posted_known: boolean; source: string; source_name: string; source_home: string | null;
  state: "saved" | "dismissed" | null; snippet: string; description?: string; match: Match | null;
};
export type JobsResponse = { items: Job[]; total: number; page: number; pages: number };
export type SourceInfo = {
  key: string; name: string; home: string; kind: "feed" | "boards"; status: Status; detail: string; job_count: number;
  last_new_count: number; last_success_at: string | null; min_interval_minutes: number; next_allowed_at: string | null; running: boolean;
};
export type Board = { id: number; provider: "greenhouse" | "lever" | "ashby"; token: string; company_name: string };

export type MatchEvidence = { point: string; evidence: string | null };
export type Match = {
  score: number; method: "rules" | "ai"; gate_failed: string | null; skills: number; experience: number; seniority: number;
  industry: number; remote: number; summary: string | null; strengths: MatchEvidence[]; gaps: MatchEvidence[]; notes: string[];
};
export type MatchStatus = {
  profile_ready: boolean; countries_set: boolean; ai_enabled: boolean; jobs: number; scored: number; fits: number; rejected: number;
  ai_reviewed: number; ai_pending: number; running: boolean; ai_error: string | null; last_run: string | null;
};

export type Contact = {
  id: number; job_id: number; company_name: string; name: string | null; role: string | null; email: string; kind: "careers" | "person" | "manual";
  source_url: string | null; source_type: "posting" | "page" | "user"; status: "published" | "unchecked" | "user_provided"; job_title?: string;
};
export type SendStatus = {
  enabled: boolean; daily_cap: number; sent_today: number; remaining: number; delay_seconds: number; next_allowed_at: string | null;
  gmail_connected: boolean; gmail_email: string | null; follow_up_days: number; replies_enabled: boolean;
};
export type AppStatus = "draft" | "approved" | "sent" | "applied_manually" | "responded" | "interview" | "offer" | "rejected" | "withdrawn";
export type AppListItem = {
  id: number; status: AppStatus; prep_status: "pending" | "working" | "ready" | "failed"; apply_mode: "email" | "manual";
  job_id: number; job_title: string; company_name: string; to_email: string | null; sent_at: string | null; match: number | null;
  follow_up_at: string | null; follow_up_due: boolean; unseen_replies: number; followups_sent: number; bounced: boolean; updated_at: string | null;
};
export type ReplyItem = { id: number; from: string; at: string; snippet: string; kind: "reply" | "auto" | "bounce"; suggestion: "interview" | "rejection" | "offer" | null; seen: boolean };
export type FollowUpItem = { id: number; n: number; status: "writing" | "draft" | "sent" | "failed"; subject: string; body: string; generated_by: string; approved: boolean; sent_at: string | null; send_error: string | null };
export type ReplyStatus = { enabled: boolean; gmail_connected: boolean; last_checked_at: string | null; unseen: number };
export type Analytics = {
  funnel: { discovered: number; matching: number; prepared: number; sent: number; responded: number; interviews: number; offers: number; rejected: number };
  response_rate: number | null; interview_rate: number | null;
  salaries: { currency: string; average: number; jobs: number }[];
  sources: { key: string; name: string; sent: number; responses: number; rate: number }[];
  tags_on_responses: { tag: string; count: number }[];
  weekly: { label: string; sent: number; discovered: number }[]; monthly: { label: string; sent: number }[];
};
export type AppDetail = {
  id: number; status: AppListItem["status"]; apply_mode: "email" | "manual"; prep_status: AppListItem["prep_status"]; prep_error: string | null;
  response_at: string | null; follow_up_at: string | null; replies: ReplyItem[]; followups: FollowUpItem[];
  follow_up: { can_create: boolean; due: boolean; reason: string | null; ready_at?: string };
  attach: "tailored" | "master"; notes: string | null; contact_id: number | null; contacts: Contact[];
  job: { id: number; title: string; company_name: string; url: string; apply_url: string; source_name: string };
  draft: { to_email: string | null; subject: string; body: string; generated_by: "ai" | "template" | "user"; sent_at: string | null; approved: boolean; approval_outdated: boolean; send_error: string | null } | null;
  cv: { changes: { method: "ai" | "rules"; skills_moved_up: number; bullets_left_out: number; summary_rewritten: boolean } } | null;
  warnings: string[]; send: SendStatus;
};
