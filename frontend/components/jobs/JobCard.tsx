"use client";
import { Check, ExternalLink, Heart, X } from "lucide-react";
import { Chip } from "@/components/ui/Chip";
import { MatchGauge, matchLabel } from "@/components/ui/MatchGauge";
import type { Job } from "@/lib/api";
import { jobChips, timeAgo } from "@/lib/format";

type Props = {
  job: Job; onOpen: (j: Job) => void; onState: (j: Job, s: "saved" | "dismissed" | "none") => void; withGauge?: boolean;
};

export function CompanyMark({ job, size = 44 }: { job: Pick<Job, "company_logo" | "company_name">; size?: number }) {
  return job.company_logo ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={job.company_logo} alt="" width={size} height={size} referrerPolicy="no-referrer" loading="lazy"
      className="shrink-0 rounded-xl bg-white object-contain" style={{ width: size, height: size }} />
  ) : (
    <span className="grid shrink-0 place-items-center rounded-xl bg-white text-lg font-semibold text-[#10140a]" style={{ width: size, height: size }} aria-hidden>
      {(job.company_name || "?").slice(0, 1).toUpperCase()}
    </span>
  );
}

export function MatchBadge({ job }: { job: Job }) {
  const m = job.match;
  if (!m) return <p className="mt-3 text-xs text-muted">Not scored yet</p>;
  if (m.gate_failed) return <p className="mt-3 text-xs text-muted">Not a fit: {m.gate_failed}</p>;
  return (
    <p className="mt-3 text-xs">
      <span className="rounded-full bg-lime px-2.5 py-1 font-medium text-limeink tnum">{m.score}% match</span>
      <span className="ml-2 text-muted">{m.method === "ai" ? "AI-reviewed" : "Quick score"}</span>
    </p>
  );
}

export function JobCard({ job, onOpen, onState, withGauge }: Props) {
  const saved = job.state === "saved";
  return (
    <article className="dock-card flex flex-col gap-4 p-6 sm:flex-row sm:justify-between">
      <div className="min-w-0 flex-1">
        <div className="flex items-start gap-3">
          <CompanyMark job={job} />
          <div className="min-w-0">
            <button onClick={() => onOpen(job)} className="block max-w-full truncate text-left text-xl font-light hover:underline">{job.title}</button>
            <p className="truncate text-sm text-muted">
              {job.company_name} <span aria-hidden>·</span> {job.posted_known ? timeAgo(job.posted_at) : `found ${timeAgo(job.posted_at)}`}
            </p>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">{jobChips(job).map((c, i) => <Chip key={i}>{c}</Chip>)}</div>
        {!withGauge && <MatchBadge job={job} />}
        <p className="mt-4 text-xs text-muted">
          via <a href={job.source_home ?? job.url} target="_blank" rel="noopener noreferrer" className="underline">{job.source_name}</a>
        </p>
      </div>
      <div className="flex items-center gap-4 sm:flex-col sm:justify-between">
        {withGauge && (
          <MatchGauge size={108} value={job.match && !job.match.gate_failed ? job.match.score : null}
            label={!job.match ? "Not scored" : job.match.gate_failed ? "Not a fit" : matchLabel(job.match.score)} />
        )}
        <div className="flex items-center gap-2">
          <button aria-label={saved ? "Remove from saved" : "Save job"} aria-pressed={saved} onClick={() => onState(job, saved ? "none" : "saved")}
            className={`grid h-11 w-11 place-items-center rounded-full ${saved ? "bg-lime text-limeink" : "border border-line hover:bg-white/5"}`}>
            <Heart size={16} fill={saved ? "currentColor" : "none"} />
          </button>
          <button aria-label="Dismiss job" onClick={() => onState(job, "dismissed")} className="grid h-11 w-11 place-items-center rounded-full border border-line hover:bg-white/5"><X size={16} /></button>
          <button aria-label="Open details" onClick={() => onOpen(job)} className="grid h-11 w-11 place-items-center rounded-full border border-line hover:bg-white/5"><Check size={16} /></button>
          <a aria-label="Open original posting" href={job.apply_url} target="_blank" rel="noopener noreferrer" className="grid h-11 w-11 place-items-center rounded-full border border-line hover:bg-white/5"><ExternalLink size={16} /></a>
        </div>
      </div>
    </article>
  );
}
