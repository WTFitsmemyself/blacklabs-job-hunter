"use client";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { PageHeader } from "@/components/shell/PageHeader";
import { FilterSelect } from "@/components/ui/Chip";
import { JobCard } from "@/components/jobs/JobCard";
import { JobDrawer } from "@/components/jobs/JobDrawer";
import { SyncAllButton, useSources } from "@/components/jobs/SourceSync";
import { api } from "@/lib/api";
import type { Job, JobsResponse } from "@/lib/api";
import { useJobState } from "@/lib/useJobActions";

const REGIONS = ["Any region", "Worldwide", "Europe", "North America", "Latin America", "Middle East", "Asia", "Africa", "Oceania"];
const TYPES = ["Any type", "Full-time", "Part-time", "Contract", "Freelance", "Internship"];
const LEVELS = ["Any level", "Junior", "Mid-level", "Senior", "Lead", "Staff", "Principal"];
const WHEN: Record<string, number | null> = { "Any time": null, "Today": 1, "Last 3 days": 3, "This week": 7, "This month": 30 };
const SALARY: Record<string, number | null> = { "Any salary": null, "$60k+": 60000, "$90k+": 90000, "$130k+": 130000 };
const TABS = [["", "All"], ["saved", "Saved"], ["dismissed", "Dismissed"]] as const;

function Discover() {
  const params = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [debouncedQ, setDebouncedQ] = useState(q);
  const [region, setRegion] = useState(REGIONS.includes(params.get("region") ?? "") ? params.get("region")! : "Any region");
  const [type, setType] = useState("Any type");
  const [level, setLevel] = useState("Any level");
  const [when, setWhen] = useState("Any time");
  const [salary, setSalary] = useState("Any salary");
  const [sort, setSort] = useState<"newest" | "salary" | "match">("newest");
  const [tab, setTab] = useState<"" | "saved" | "dismissed">("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<JobsResponse | null>(null);
  const [error, setError] = useState(false);
  const [open, setOpen] = useState<Job | null>(null);
  const { sources, reload } = useSources();

  useEffect(() => { const t = setTimeout(() => setDebouncedQ(q), 300); return () => clearTimeout(t); }, [q]);
  useEffect(() => { setQ(params.get("q") ?? ""); }, [params]);

  const query = useMemo(() => {
    const p = new URLSearchParams({ page: String(page), page_size: "15", sort });
    if (debouncedQ.trim()) p.set("q", debouncedQ.trim());
    if (region !== "Any region") p.set("region", region.startsWith("Remote") ? region.slice(7) : region);
    if (type !== "Any type") p.set("employment_type", type);
    if (level !== "Any level") p.set("seniority", level);
    if (WHEN[when]) p.set("posted_within_days", String(WHEN[when]));
    if (SALARY[salary]) p.set("salary_min", String(SALARY[salary]));
    if (tab) p.set("state", tab);
    return p.toString();
  }, [debouncedQ, region, type, level, when, salary, sort, tab, page]);

  useEffect(() => { setPage(1); }, [debouncedQ, region, type, level, when, salary, sort, tab]);
  useEffect(() => {
    let live = true;
    setError(false);
    api<JobsResponse>(`/jobs?${query}`).then((d) => live && setData(d)).catch(() => live && setError(true));
    return () => { live = false; };
  }, [query]);

  const onChange = useCallback((job: Job, state: Job["state"]) => {
    setData((d) => {
      if (!d) return d;
      const keep = tab === "" ? state !== "dismissed" : tab === state;
      return { ...d, items: d.items.flatMap((x) => (x.id !== job.id ? [x] : keep ? [{ ...x, state }] : [])), total: keep ? d.total : d.total - 1 };
    });
    setOpen((o) => (o && o.id === job.id ? { ...o, state } : o));
  }, [tab]);
  const setState = useJobState(onChange);
  const empty = data && data.total === 0;
  const anyJobs = (sources ?? []).some((s) => s.job_count > 0);

  return (
    <>
      <PageHeader title="Discover Jobs" blurb="Remote roles from every connected source, newest first." />
      <div className="mx-auto max-w-5xl space-y-5 px-4 py-8 md:pl-28 md:pr-10">
        <div className="flex flex-wrap items-center gap-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title, skill or company" aria-label="Search jobs"
            className="pill h-11 min-w-[220px] flex-1 bg-transparent px-5 text-sm placeholder:text-muted focus:border-lime focus:outline-none" />
          <FilterSelect label="Region" value={region} onChange={setRegion} options={REGIONS} />
          <FilterSelect label="Employment type" value={type} onChange={setType} options={TYPES} />
          <FilterSelect label="Seniority" value={level} onChange={setLevel} options={LEVELS} />
          <FilterSelect label="Date posted" value={when} onChange={setWhen} options={Object.keys(WHEN)} />
          <FilterSelect label="Salary" value={salary} onChange={setSalary} options={Object.keys(SALARY)} />
          <FilterSelect label="Sort" value={{ newest: "Newest", salary: "Highest salary", match: "Best match" }[sort]}
            onChange={(v) => setSort(v === "Newest" ? "newest" : v === "Best match" ? "match" : "salary")} options={["Newest", "Best match", "Highest salary"]} />
        </div>
        {salary !== "Any salary" && <p className="text-xs text-muted">Only jobs that list a salary are shown. Many postings do not.</p>}
        <div role="tablist" className="flex gap-2">
          {TABS.map(([v, label]) => (
            <button key={label} role="tab" aria-selected={tab === v} onClick={() => setTab(v)}
              className={`rounded-full px-4 py-2 text-sm ${tab === v ? "bg-fg text-bg" : "border border-line"}`}>{label}</button>
          ))}
          {data && <span className="ml-auto self-center text-sm text-muted tnum">{data.total} jobs</span>}
        </div>

        {error && <p role="alert" className="text-sm text-red-400">Could not load jobs. Check that the API is running.</p>}
        {empty && !anyJobs && tab === "" && (
          <div className="dock-card p-8">
            <h2 className="text-xl font-light">No jobs yet</h2>
            <p className="mt-2 max-w-xl text-sm text-muted">Run a first sync to pull jobs from the connected sources. Company boards (Greenhouse, Lever, Ashby) are added in Settings.</p>
            <div className="mt-5 flex flex-wrap gap-3">
              <SyncAllButton sources={sources} onDone={reload} label="Sync now" />
              <Link href="/settings" className="pill px-5 py-2.5 text-sm">Open Settings</Link>
            </div>
          </div>
        )}
        {empty && (anyJobs || tab !== "") && <p className="dock-card p-8 text-sm text-muted">Nothing matches these filters.</p>}
        <div className="space-y-4">
          {data?.items.map((j) => <JobCard key={j.id} job={j} onOpen={setOpen} onState={setState} />)}
        </div>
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

export default function Page() {
  return <Suspense fallback={null}><Discover /></Suspense>;
}
