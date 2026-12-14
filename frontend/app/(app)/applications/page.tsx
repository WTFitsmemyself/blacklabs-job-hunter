"use client";
import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { PageHeader } from "@/components/shell/PageHeader";
import { ApplicationDrawer, STAGE } from "@/components/applications/ApplicationDrawer";
import { api } from "@/lib/api";
import type { AppListItem, ReplyStatus } from "@/lib/api";
import { timeAgo } from "@/lib/format";

const TABS: { key: string; label: string; test: (a: AppListItem) => boolean }[] = [
  { key: "all", label: "All", test: () => true },
  { key: "prepared", label: "Prepared", test: (a) => a.status === "draft" },
  { key: "ready", label: "Ready to send", test: (a) => a.status === "approved" },
  { key: "sent", label: "Sent", test: (a) => a.status === "sent" || a.status === "applied_manually" },
  { key: "due", label: "Follow-up due", test: (a) => a.follow_up_due },
  { key: "responded", label: "Responded", test: (a) => a.status === "responded" },
  { key: "interview", label: "Interview", test: (a) => a.status === "interview" },
  { key: "offer", label: "Offer", test: (a) => a.status === "offer" },
  { key: "rejected", label: "Rejected", test: (a) => a.status === "rejected" || a.status === "withdrawn" },
];

export default function Applications() {
  const [items, setItems] = useState<AppListItem[] | null>(null);
  const [tab, setTab] = useState("all");
  const [open, setOpen] = useState<number | null>(null);
  const [rs, setRs] = useState<ReplyStatus | null>(null);
  const [checking, setChecking] = useState(false);

  const load = useCallback(() => api<AppListItem[]>("/applications").then(setItems).catch(() => setItems([])), []);
  const loadRs = useCallback(() => api<ReplyStatus>("/replies/status").then(setRs).catch(() => {}), []);
  useEffect(() => { load(); loadRs(); }, [load, loadRs]);

  async function check() {
    setChecking(true);
    await api("/replies/sync", { method: "POST" }).catch(() => {});
    setTimeout(() => { load(); loadRs(); setChecking(false); }, 3000);
  }
  const counts = useMemo(() => Object.fromEntries(TABS.map((t) => [t.key, (items ?? []).filter(t.test).length])), [items]);
  const shown = (items ?? []).filter(TABS.find((t) => t.key === tab)!.test);

  return (
    <>
      <PageHeader title="Applications" blurb="Every application from first draft to offer, with follow-ups and replies." />
      <div className="mx-auto max-w-6xl space-y-5 px-4 py-8 md:pl-28 md:pr-10">
        <div className="dock-card flex flex-wrap items-center justify-between gap-4 p-5 text-sm">
          {!rs?.gmail_connected ? <p className="text-muted">Connect Gmail in <Link href="/settings" className="underline">Settings</Link> to send applications.</p>
            : !rs.enabled ? <p className="text-muted">Reply detection is off. <Link href="/settings" className="underline">Turn it on in Settings</Link>. It reads message headers only, never the text of your emails.</p>
            : <p className="text-muted">{rs.last_checked_at ? `Last checked ${timeAgo(rs.last_checked_at)}.` : "Not checked yet."} Replies are also checked every hour.</p>}
          {rs?.enabled && <button onClick={check} disabled={checking} className="pill inline-flex items-center gap-2 px-5 py-2.5 disabled:opacity-50"><RefreshCw size={14} className={checking ? "animate-spin" : ""} />Check for replies</button>}
        </div>

        <div role="tablist" className="flex flex-wrap gap-2">
          {TABS.map((t) => (
            <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
              className={`rounded-full px-4 py-2 text-sm ${tab === t.key ? "bg-fg text-bg" : "border border-line"}`}>
              {t.label} <span className="tnum opacity-60">{counts[t.key]}</span>
            </button>
          ))}
        </div>

        {items && items.length === 0 && (
          <p className="dock-card p-8 text-sm text-muted">No applications yet. Open a job in Discover or Recommended Jobs and choose &ldquo;Prepare application&rdquo;.</p>
        )}
        {items && items.length > 0 && shown.length === 0 && <p className="dock-card p-8 text-sm text-muted">Nothing in this stage.</p>}
        <ul className="space-y-3">
          {shown.map((a) => (
            <li key={a.id}>
              <button onClick={() => setOpen(a.id)} className="dock-card grid w-full gap-3 p-5 text-left sm:grid-cols-[1fr_auto] sm:items-center">
                <div className="min-w-0">
                  <p className="truncate text-lg font-light">{a.job_title}</p>
                  <p className="truncate text-sm text-muted">{a.company_name}{a.to_email ? ` · ${a.to_email}` : a.apply_mode === "manual" ? " · manual application" : ""}</p>
                  <p className="mt-2 text-xs text-muted">
                    {a.sent_at ? `Sent ${timeAgo(a.sent_at)}` : "Not sent"}
                    {a.follow_up_at && (a.status === "sent" || a.status === "applied_manually") && ` · follow-up ${new Date(a.follow_up_at).toLocaleDateString()}`}
                    {a.followups_sent > 0 && ` · ${a.followups_sent} follow-up${a.followups_sent > 1 ? "s" : ""} sent`}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 sm:justify-end">
                  {a.match != null && <span className="tnum rounded-full border border-line px-3 py-1 text-xs">{a.match}% match</span>}
                  {a.bounced && <span className="rounded-full border border-red-400/60 px-3 py-1 text-xs text-red-400">Bounced</span>}
                  {a.unseen_replies > 0 && <span className="rounded-full bg-lime px-3 py-1 text-xs text-limeink">New reply</span>}
                  {a.follow_up_due && <span className="rounded-full border border-amber-400/60 px-3 py-1 text-xs text-amber-400">Follow-up due</span>}
                  <span className={`rounded-full px-3 py-1 text-xs ${a.status === "offer" ? "bg-lime text-limeink" : "border border-line"}`}>{STAGE[a.status]}</span>
                </div>
              </button>
            </li>
          ))}
        </ul>
      </div>
      {open && <ApplicationDrawer id={open} onClose={() => setOpen(null)} onChanged={() => { load(); loadRs(); }} />}
    </>
  );
}
