"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, SlidersHorizontal } from "lucide-react";
import { FilterSelect } from "@/components/ui/Chip";
import { JobCard } from "@/components/jobs/JobCard";
import { JobDrawer } from "@/components/jobs/JobDrawer";
import { MatchGauge } from "@/components/ui/MatchGauge";
import { api } from "@/lib/api";
import type { Job, JobsResponse } from "@/lib/api";
import { useJobState } from "@/lib/useJobActions";

const DATE: Record<string, number | null> = { "This week": 7, "Today": 1, "Last 3 days": 3, "This month": 30, "Any time": null };
const REMOTE = ["Remote", "Remote worldwide", "Remote Europe", "Remote North America", "Remote Middle East", "Remote Asia"];
const SALARY: Record<string, number | null> = { "Any salary": null, "$60k+": 60000, "$90k+": 90000, "$130k+": 130000 };
const TYPE = ["Any type", "Full-time", "Part-time", "Contract", "Freelance", "Internship"];
const LEVEL = ["Any level", "Senior", "Lead", "Staff", "Principal", "Mid-level", "Junior"];

export function JobDock() {
  const [date, setDate] = useState("This week");
  const [remote, setRemote] = useState("Remote");
  const [salary, setSalary] = useState("Any salary");
  const [type, setType] = useState("Any type");
  const [level, setLevel] = useState("Any level");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<JobsResponse | null>(null);
  const [open, setOpen] = useState<Job | null>(null);

  useEffect(() => { setPage(1); }, [date, remote, salary, type, level]);
  useEffect(() => {
    const p = new URLSearchParams({ page: String(page), page_size: "3", sort: "match", hide_rejected: "true" });
    if (DATE[date]) p.set("posted_within_days", String(DATE[date]));
    if (remote !== "Remote") p.set("region", remote.replace("Remote ", "").replace(/^worldwide$/, "Worldwide"));
    if (SALARY[salary]) p.set("salary_min", String(SALARY[salary]));
    if (type !== "Any type") p.set("employment_type", type);
    if (level !== "Any level") p.set("seniority", level);
    let live = true;
    api<JobsResponse>(`/jobs?${p}`).then((d) => live && setData(d)).catch(() => {});
    return () => { live = false; };
  }, [date, remote, salary, type, level, page]);

  const onChange = useCallback((job: Job, state: Job["state"]) => {
    setData((d) => d && { ...d, items: d.items.flatMap((x) => (x.id !== job.id ? [x] : state === "dismissed" ? [] : [{ ...x, state }])) });
    setOpen((o) => (o && o.id === job.id ? { ...o, state } : o));
  }, []);
  const setState = useJobState(onChange);
  const pad = (n: number) => String(n).padStart(2, "0");

  return (
    <section className="bg-bg px-4 pb-10 pt-6 md:px-10" aria-label="Jobs">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <FilterSelect label="Date posted" value={date} onChange={setDate} options={Object.keys(DATE)} />
          <FilterSelect label="Remote scope" value={remote} onChange={setRemote} options={REMOTE} />
          <FilterSelect label="Salary" value={salary} onChange={setSalary} options={Object.keys(SALARY)} />
          <FilterSelect label="Employment type" value={type} onChange={setType} options={TYPE} />
          <FilterSelect label="Seniority" value={level} onChange={setLevel} options={LEVEL} />
          <Link href="/discover" aria-label="All filters" className="grid h-11 w-11 place-items-center rounded-full bg-fg text-bg"><SlidersHorizontal size={16} /></Link>
        </div>
        <div className="flex items-center gap-3 text-muted">
          <button disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous jobs" className="pill grid h-11 w-11 place-items-center disabled:opacity-40"><ChevronLeft size={16} /></button>
          <span className="tnum text-2xl font-light text-fg">{pad(data?.total ? page : 0)} <span className="text-sm text-muted">/ {pad(data?.pages && data.total ? data.pages : 0)}</span></span>
          <button disabled={!data || page >= data.pages} onClick={() => setPage(page + 1)} aria-label="Next jobs" className="pill grid h-11 w-11 place-items-center disabled:opacity-40"><ChevronRight size={16} /></button>
        </div>
      </div>

      {data && data.total > 0 ? (
        <div className="grid gap-4 xl:grid-cols-3">
          {data.items.map((j) => <JobCard key={j.id} job={j} onOpen={setOpen} onState={setState} withGauge />)}
        </div>
      ) : (
        <div className="dock-card flex flex-col items-start gap-6 p-6 md:flex-row md:items-center md:justify-between md:p-8">
          <div className="max-w-xl">
            <h3 className="text-xl font-light">{data ? "No jobs for these filters" : "Loading jobs…"}</h3>
            <p className="mt-2 text-sm text-muted">
              {data ? "Widen the filters, or run a sync to pull the latest jobs from your sources." : "Fetching the latest matches."}
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Link href="/discover" className="pill-lime px-5 py-2.5 text-sm font-medium">Open Discover</Link>
              <Link href="/settings" className="pill px-5 py-2.5 text-sm">Sources and boards</Link>
            </div>
          </div>
          <MatchGauge value={null} />
        </div>
      )}
      {open && <JobDrawer job={open} onClose={() => setOpen(null)} onState={setState} />}
    </section>
  );
}
