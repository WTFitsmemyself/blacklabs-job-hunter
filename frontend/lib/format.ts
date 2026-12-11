import type { Job } from "./api";

const SYMBOL: Record<string, string> = { USD: "$", EUR: "€", GBP: "£" };
const k = (n: number) => (n >= 1000 ? `${Math.round(n / 100) / 10}k`.replace(".0k", "k") : String(n));

export function salaryText(j: Pick<Job, "salary_min" | "salary_max" | "salary_currency">): string | null {
  const { salary_min: lo, salary_max: hi, salary_currency: cur } = j;
  if (!lo && !hi) return null;
  const sym = cur ? SYMBOL[cur] ?? `${cur} ` : "";
  const range = lo && hi && lo !== hi ? `${sym}${k(lo)} – ${k(hi)}` : `${sym}${k((hi || lo)!)}`;
  return `${range}/yr`;
}

export function timeAgo(iso: string): string {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${Math.max(1, mins)} min ago`;
  const h = Math.round(mins / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.round(h / 24);
  return d < 31 ? `${d} d ago` : `${Math.round(d / 30)} mo ago`;
}

export function jobChips(j: Job): string[] {
  const out: string[] = [];
  const s = salaryText(j);
  if (s) out.push(s);
  if (j.employment_type) out.push(j.employment_type);
  if (j.seniority) out.push(j.seniority);
  out.push(j.remote_regions.length ? j.remote_regions.join(", ") : j.location_raw || "Location not stated");
  out.push("Remote");
  return out;
}
