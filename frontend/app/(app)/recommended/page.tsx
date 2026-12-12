"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Sparkles } from "lucide-react";
import { PageHeader } from "@/components/shell/PageHeader";
import { FilterSelect } from "@/components/ui/Chip";
import { JobCard } from "@/components/jobs/JobCard";
import { JobDrawer } from "@/components/jobs/JobDrawer";
import { api } from "@/lib/api";
import type { Job, JobsResponse, MatchStatus } from "@/lib/api";
import { useJobState } from "@/lib/useJobActions";

const MIN: Record<string, number> = { "Any fit": 0, "50% and up": 50, "70% and up": 70, "85% and up": 85 };

export default function Recommended() {
  const [status, setStatus] = useState<MatchStatus | null>(null);
  const [min, setMin] = useState("50% and up");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<JobsResponse | null>(null);
  const [open, setOpen] = useState<Job | null>(null);
  const [tick, setTick] = useState(0);

  const loadStatus = useCallback(() => api<MatchStatus>("/matches/status").then(setStatus).catch(() => {}), []);
  useEffect(() => { loadStatus(); }, [loadStatus, tick]);
  useEffect(() => {
    if (!status?.running) return;
    const t = setInterval(() => { loadStatus(); setTick((n) => n + 1); }, 3000);
    return () => clearInterval(t);
  }, [status?.running, loadStatus]);
  useEffect(() => { setPage(1); }, [min]);
  useEffect(() => {
    let live = true;
    const p = new URLSearchParams({ matched: "true", sort: "match", min_score: String(MIN[min]), page: String(page), page_size: "10" });
    api<JobsResponse>(`/jobs?${p}`).then((d) => live && setData(d)).catch(() => {});
    return () => { live = false; };
  }, [min, page, tick]);

  const onChange = useCallback((job: Job, state: Job["state"]) => {
    setData((d) => d && { ...d, items: d.items.flatMap((x) => (x.id !== job.id ? [x] : state === "dismissed" ? [] : [{ ...x, state }])) });
    setOpen((o) => (o && o.id === job.id ? { ...o, state } : o));
  }, []);
  const setState = useJobState(onChange);

  async function review() {
    await api("/matches/recompute?ai_limit=30", { method: "POST" });
    setStatus((s) => s && { ...s, running: true });
    setTimeout(() => setTick((n) => n + 1), 1500);
  }

  return (
    <>
      <PageHeader title="Recommended Jobs" blurb="Jobs ranked by how well they match your resume and preferences." />
      <div className="mx-auto max-w-5xl space-y-5 px-4 py-8 md:pl-28 md:pr-10">
        {status && !status.profile_ready && (
          <div className="dock-card p-6">
            <h2 className="text-lg font-light">Set up your profile first</h2>
            <p className="mt-1 text-sm text-muted">Jobs are scored against your resume. Upload it and check the extracted fields.</p>
            <Link href="/profile" className="pill-lime mt-4 inline-block px-5 py-2.5 text-sm font-medium">Open My Profile</Link>
          </div>
        )}
        {status?.profile_ready && !status.countries_set && (
          <div role="note" className="rounded-3xl border border-amber-400/40 p-5 text-sm">
            Add the countries you can legally work from in <Link href="/profile" className="underline">Job preferences</Link>. Until then,
            jobs limited to certain countries cannot be ruled out, and eligibility scores stay at a neutral level.
          </div>
        )}
        {status?.profile_ready && (
          <div className="dock-card flex flex-wrap items-center justify-between gap-4 p-5">
            <p className="text-sm tnum">
              {status.running ? "Scoring…" : <>Scored <b>{status.scored}</b> of {status.jobs} jobs · <b>{status.fits}</b> fit · {status.rejected} ruled out · {status.ai_reviewed} AI-reviewed</>}
            </p>
            <div className="flex items-center gap-3">
              {status.ai_enabled && status.ai_pending > 0 && (
                <button onClick={review} disabled={status.running} className="pill-lime inline-flex items-center gap-2 px-5 py-2.5 text-sm font-medium disabled:opacity-50">
                  <Sparkles size={14} /> Review {Math.min(30, status.ai_pending)} more with AI
                </button>
              )}
              <FilterSelect label="Minimum match" value={min} onChange={setMin} options={Object.keys(MIN)} />
            </div>
            {status.ai_error && <p className="w-full text-xs text-muted">AI review paused: {status.ai_error}. Quick scores are shown meanwhile.</p>}
          </div>
        )}
        {data && data.total === 0 && status?.profile_ready && (
          <p className="dock-card p-8 text-sm text-muted">
            {status.jobs === 0 ? <>No jobs yet. Run a sync from <Link href="/settings" className="underline">Settings</Link>.</> : "No jobs reach this match level yet. Lower the minimum, or widen your preferences."}
          </p>
        )}
        <div className="space-y-4">{data?.items.map((j) => <JobCard key={j.id} job={j} onOpen={setOpen} onState={setState} withGauge />)}</div>
        {data && data.pages > 1 && (
          <div className="flex items-center justify-center gap-4 pt-2">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page" className="pill grid h-11 w-11 place-items-center disabled:opacity-40"><ChevronLeft size={16} /></button>
            <span className="tnum text-sm text-muted">Page {page} of {data.pages}</span>
            <button disabled={page >= data.pages} onClick={() => setPage(page + 1)} aria-label="Next page" className="pill grid h-11 w-11 place-items-center disabled:opacity-40"><ChevronRight size={16} /></button>
          </div>
        )}
      </div>
      {open && <JobDrawer job={open} onClose={() => setOpen(null)} onState={setState} />}
    </>
  );
}
