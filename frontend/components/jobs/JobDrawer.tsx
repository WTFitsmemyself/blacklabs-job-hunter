"use client";
import { ExternalLink, Heart, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Chip } from "@/components/ui/Chip";
import { api } from "@/lib/api";
import type { Job } from "@/lib/api";
import { jobChips, timeAgo } from "@/lib/format";
import { CompanyMark } from "./JobCard";
import { MatchBreakdown } from "./MatchBreakdown";
import { ContactsPanel } from "@/components/applications/ContactsPanel";

export function JobDrawer({ job, onClose, onState }: { job: Job; onClose: () => void; onState: (j: Job, s: "saved" | "dismissed" | "none") => void }) {
  const [full, setFull] = useState<Job | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    setFull(null);
    api<Job>(`/jobs/${job.id}`).then(setFull).catch(() => {});
  }, [job.id]);
  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const j = full ?? job;
  const saved = job.state === "saved";
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60" onClick={onClose}>
      <aside role="dialog" aria-modal="true" aria-label={job.title} onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-2xl flex-col overflow-y-auto bg-surface p-6 shadow-2xl md:p-8">
        <div className="flex items-start justify-between gap-4">
          <div className="flex min-w-0 items-start gap-3">
            <CompanyMark job={j} size={52} />
            <div className="min-w-0">
              <h2 className="text-2xl font-light">{j.title}</h2>
              <p className="text-sm text-muted">{j.company_name} · {j.posted_known ? timeAgo(j.posted_at) : `found ${timeAgo(j.posted_at)}`}</p>
            </div>
          </div>
          <button ref={closeRef} aria-label="Close" onClick={onClose} className="grid h-10 w-10 shrink-0 place-items-center rounded-full border border-line"><X size={16} /></button>
        </div>
        <div className="mt-5 flex flex-wrap gap-2">{jobChips(j).map((c, i) => <Chip key={i}>{c}</Chip>)}</div>
        <div className="mt-6 flex flex-wrap gap-3">
          <a href={j.apply_url} target="_blank" rel="noopener noreferrer" className="pill-lime inline-flex items-center gap-2 px-5 py-2.5 text-sm font-medium">
            Open original posting <ExternalLink size={14} />
          </a>
          <button onClick={() => onState(job, saved ? "none" : "saved")} aria-pressed={saved} className="pill inline-flex items-center gap-2 px-5 py-2.5 text-sm">
            <Heart size={14} fill={saved ? "currentColor" : "none"} /> {saved ? "Saved" : "Save"}
          </button>
          <button onClick={() => { onState(job, "dismissed"); onClose(); }} className="pill px-5 py-2.5 text-sm">Dismiss</button>
        </div>
        <MatchBreakdown match={j.match} />
        <ContactsPanel job={job} />
        <div className="mt-8 whitespace-pre-wrap text-sm leading-relaxed">
          {full ? full.description || "This posting has no description." : <span className="text-muted">Loading description…</span>}
        </div>
        <p className="mt-8 border-t border-line pt-4 text-xs text-muted">
          Listing from <a className="underline" href={j.source_home ?? j.url} target="_blank" rel="noopener noreferrer">{j.source_name}</a>.
          Details can change on the original posting.
        </p>
      </aside>
    </div>
  );
}
