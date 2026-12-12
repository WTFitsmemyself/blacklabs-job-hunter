"use client";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/shell/PageHeader";
import { CONTACT_STATUS } from "@/components/applications/ContactsPanel";
import { api } from "@/lib/api";
import type { Contact } from "@/lib/api";

export default function Recruiters() {
  const [items, setItems] = useState<Contact[] | null>(null);
  useEffect(() => { api<Contact[]>("/contacts").then(setItems).catch(() => setItems([])); }, []);
  return (
    <>
      <PageHeader title="Recruiters" blurb="Public contacts found for jobs, each with the page it came from." />
      <div className="mx-auto max-w-5xl px-4 py-8 md:pl-28 md:pr-10">
        {items && items.length === 0 && (
          <p className="dock-card p-8 text-sm text-muted">No contacts yet. Open a job and choose &ldquo;Find public contacts&rdquo;. Many postings do not list a recruiter email. For those, apply on the original posting.</p>
        )}
        <ul className="space-y-3">
          {items?.map((c) => (
            <li key={c.id} className="dock-card flex flex-wrap items-center justify-between gap-3 p-5">
              <div className="min-w-0">
                <p className="truncate">{c.name ? `${c.name} · ` : ""}{c.email}</p>
                <p className="truncate text-xs text-muted">{c.company_name} · {c.job_title}</p>
                <p className="text-xs text-muted">{CONTACT_STATUS[c.status]} {c.source_url && c.source_type !== "user" && <a href={c.source_url} target="_blank" rel="noopener noreferrer" className="underline">Source</a>}</p>
              </div>
              <span className="rounded-full border border-line px-3 py-1 text-xs">{c.kind === "careers" ? "Careers address" : c.kind === "person" ? "Named inbox" : "Added by you"}</span>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}
