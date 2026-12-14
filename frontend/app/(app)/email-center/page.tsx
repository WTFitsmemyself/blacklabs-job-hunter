"use client";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/shell/PageHeader";
import { ApplicationEditor } from "@/components/applications/ApplicationEditor";
import { api } from "@/lib/api";
import type { AppListItem } from "@/lib/api";
import { timeAgo } from "@/lib/format";

const LABEL: Record<string, string> = { draft: "Draft", approved: "Approved", sent: "Sent", applied_manually: "Applied by hand", responded: "Responded", interview: "Interview", offer: "Offer", rejected: "Rejected", withdrawn: "Withdrawn" };

function EmailCenter() {
  const router = useRouter();
  const params = useSearchParams();
  const open = Number(params.get("open")) || null;
  const [items, setItems] = useState<AppListItem[] | null>(null);
  const load = useCallback(() => api<AppListItem[]>("/applications").then(setItems).catch(() => setItems([])), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (!open && items?.length) router.replace(`/email-center?open=${items[0].id}`); }, [open, items, router]);

  return (
    <>
      <PageHeader title="Email Center" blurb="Review, edit and approve every application before it goes out." />
      <div className="mx-auto grid max-w-6xl gap-6 px-4 py-8 md:pl-28 md:pr-10 lg:grid-cols-[300px_1fr]">
        <nav aria-label="Applications" className="space-y-2">
          {items && items.length === 0 && (
            <p className="dock-card p-5 text-sm text-muted">No applications yet. Open a job in Discover or Recommended Jobs and choose &ldquo;Prepare application&rdquo;.</p>
          )}
          {items?.map((a) => (
            <button key={a.id} onClick={() => router.replace(`/email-center?open=${a.id}`)} aria-current={open === a.id}
              className={`dock-card block w-full p-4 text-left ${open === a.id ? "!border-lime" : ""}`}>
              <p className="truncate text-sm">{a.job_title}</p>
              <p className="truncate text-xs text-muted">{a.company_name}</p>
              <p className="mt-2 text-xs"><span className={`rounded-full px-2 py-0.5 ${a.sent_at ? "bg-lime text-limeink" : "border border-line"}`}>
                {a.prep_status === "working" || a.prep_status === "pending" ? "Preparing" : a.prep_status === "failed" ? "Needs attention" : LABEL[a.status]}</span>
                {a.apply_mode === "manual" && a.status !== "applied_manually" && <span className="ml-2 text-muted">manual</span>}
                {a.sent_at && <span className="ml-2 text-muted">{timeAgo(a.sent_at)}</span>}</p>
            </button>
          ))}
        </nav>
        <div>{open ? <ApplicationEditor key={open} id={open} onChanged={load} /> : null}</div>
      </div>
    </>
  );
}

export default function Page() {
  return <Suspense fallback={null}><EmailCenter /></Suspense>;
}
