"use client";
import { X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, apiJson } from "@/lib/api";
import type { AppDetail, AppStatus, FollowUpItem } from "@/lib/api";
import { timeAgo } from "@/lib/format";

export const STAGE: Record<AppStatus, string> = {
  draft: "Prepared", approved: "Ready to send", sent: "Sent", applied_manually: "Applied by hand", responded: "Responded",
  interview: "Interview", offer: "Offer", rejected: "Rejected", withdrawn: "Withdrawn",
};
const OUTCOMES: AppStatus[] = ["responded", "interview", "offer", "rejected", "withdrawn"];
const SUGGEST: Record<string, [AppStatus, string]> = {
  interview: ["interview", "Looks like an interview request."], rejection: ["rejected", "Looks like a rejection."], offer: ["offer", "Looks like an offer."],
};
const input = "w-full rounded-2xl border border-line bg-transparent px-4 py-2.5 text-sm text-fg focus:border-lime focus:outline-none";

export function ApplicationDrawer({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const [d, setD] = useState<AppDetail | null>(null);
  const [timeline, setTimeline] = useState<{ at: string; text: string }[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [fu, setFu] = useState<{ subject: string; body: string }>({ subject: "", body: "" });
  const fuKey = useRef("");
  const [confirmSend, setConfirmSend] = useState<FollowUpItem | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  const load = useCallback(async () => {
    const x = await api<AppDetail>(`/applications/${id}`);
    setD(x);
    const f = x.followups.find((v) => !v.sent_at);
    const key = f ? `${f.id}|${f.subject}|${f.body}` : "";
    if (key !== fuKey.current) { fuKey.current = key; setFu({ subject: f?.subject ?? "", body: f?.body ?? "" }); }
    setTimeline(await api(`/applications/${id}/timeline`));
  }, [id]);
  useEffect(() => { setD(null); fuKey.current = ""; load().catch(() => setMsg("Could not load this application")); }, [load]);
  useEffect(() => {
    closeRef.current?.focus();
    const k = (e: KeyboardEvent) => e.key === "Escape" && !confirmSend && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose, confirmSend]);
  const writing = d?.followups.some((f) => f.status === "writing");
  useEffect(() => {
    if (!writing) return;
    const t = setInterval(() => { load(); }, 2000);
    return () => clearInterval(t);
  }, [writing, load]);

  async function act(fn: () => Promise<unknown>, ok?: string) {
    setMsg(null);
    try { await fn(); if (ok) setMsg(ok); await load(); onChanged(); }
    catch (e) { setMsg(e instanceof ApiError ? e.message : "That did not work. Try again."); }
  }
  const setStatus = (status: AppStatus) => act(() => apiJson(`/applications/${id}`, "PATCH", { status }));
  const open = d?.followups.find((f) => !f.sent_at);
  const fuDirty = !!open && (fu.subject !== open.subject || fu.body !== open.body);

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60" onClick={onClose}>
      <aside role="dialog" aria-modal="true" aria-label="Application details" onClick={(e) => e.stopPropagation()} className="h-full w-full max-w-2xl overflow-y-auto bg-surface p-6 md:p-8">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-2xl font-light">{d?.job.title ?? "Loading…"}</h2>
            {d && <p className="text-sm text-muted">{d.job.company_name} · {STAGE[d.status]}</p>}
          </div>
          <button ref={closeRef} onClick={onClose} aria-label="Close" className="grid h-10 w-10 shrink-0 place-items-center rounded-full border border-line"><X size={16} /></button>
        </div>
        {d && (
          <div className="mt-6 space-y-7">
            <div className="flex flex-wrap items-center gap-3">
              <label className="text-sm">Status
                <select value={d.status} onChange={(e) => setStatus(e.target.value as AppStatus)} className="pill ml-3 bg-transparent px-4 py-2 text-sm">
                  {(Object.keys(STAGE) as AppStatus[]).filter((s) => s === d.status || OUTCOMES.includes(s) || (s === "applied_manually" && !d.draft?.sent_at)).map((s) => (
                    <option key={s} value={s} className="bg-surface">{STAGE[s]}</option>))}
                </select>
              </label>
              <Link href={`/email-center?open=${id}`} className="pill px-4 py-2 text-sm">Open email</Link>
              <a href={d.job.apply_url} target="_blank" rel="noopener noreferrer" className="pill px-4 py-2 text-sm">Original posting</a>
            </div>
            {msg && <p role="status" className="text-sm text-amber-400">{msg}</p>}

            {d.replies.length > 0 && (
              <section aria-label="Replies">
                <h3 className="mb-2 text-lg font-light">Replies</h3>
                <p className="mb-2 text-xs text-muted">Read from message headers and Gmail&apos;s short preview only. Hints are guesses, so you decide.</p>
                <ul className="space-y-3">
                  {d.replies.map((r) => (
                    <li key={r.id} className="rounded-2xl border border-line p-4 text-sm">
                      <p className="flex justify-between gap-3"><span className="truncate">{r.from}</span><span className="shrink-0 text-xs text-muted">{timeAgo(r.at)}{r.kind !== "reply" ? ` · ${r.kind === "auto" ? "automatic" : "bounce"}` : ""}</span></p>
                      <p className="mt-1 text-muted">{r.snippet}</p>
                      {r.suggestion && SUGGEST[r.suggestion][0] !== d.status && (
                        <p className="mt-2 flex flex-wrap items-center gap-3 text-xs"><span>{SUGGEST[r.suggestion][1]}</span>
                          <button onClick={() => setStatus(SUGGEST[r.suggestion!][0])} className="pill-lime px-3 py-1.5 font-medium">Mark as {STAGE[SUGGEST[r.suggestion][0]].toLowerCase()}</button></p>
                      )}
                    </li>
                  ))}
                </ul>
                {d.replies.some((r) => !r.seen) && <button onClick={() => act(() => api(`/applications/${id}/replies/seen`, { method: "POST" }))} className="mt-2 text-xs underline">Mark replies as read</button>}
              </section>
            )}

            <section aria-label="Follow-up">
              <h3 className="mb-2 text-lg font-light">Follow-up</h3>
              {d.draft?.send_error?.startsWith("Delivery failed") && <p className="mb-2 text-sm text-red-400">{d.draft.send_error} Fix the address in Email Center.</p>}
              {d.followups.filter((f) => f.sent_at).map((f) => <p key={f.id} className="mb-2 text-sm text-muted">Follow-up {f.n} sent {timeAgo(f.sent_at!)}.</p>)}
              {!open && (d.follow_up.can_create ? (
                <div>
                  <p className="mb-3 text-sm text-muted">{d.follow_up.due ? "No reply yet. A short follow-up is due." : "You can write a short follow-up."}</p>
                  <button onClick={() => act(() => api(`/applications/${id}/follow-up`, { method: "POST" }))} className="pill-lime px-5 py-2.5 text-sm font-medium">Write follow-up</button>
                </div>
              ) : <p className="text-sm text-muted">{d.follow_up.reason}</p>)}
              {open?.status === "writing" && <p className="text-sm text-muted">Writing a draft…</p>}
              {open?.status === "failed" && <p className="text-sm text-red-400">{open.send_error} <button onClick={() => act(() => api(`/applications/${id}/follow-up`, { method: "POST" }))} className="underline">Try again</button></p>}
              {open?.status === "draft" && (
                <div className="space-y-3">
                  {open.generated_by === "template" && <p className="text-xs text-amber-400">The AI was not available, so this is a plain template.</p>}
                  <input aria-label="Follow-up subject" value={fu.subject} onChange={(e) => setFu({ ...fu, subject: e.target.value })} className={input} />
                  <textarea aria-label="Follow-up message" rows={8} value={fu.body} onChange={(e) => setFu({ ...fu, body: e.target.value })} className={`${input} resize-y`} />
                  <p className="text-xs text-muted">Goes to {d.draft?.to_email} in the same thread, with no attachment. Today: {d.send.sent_today} of {d.send.daily_cap} sent.</p>
                  <div className="flex flex-wrap gap-3">
                    <button disabled={!fuDirty} onClick={() => act(() => apiJson(`/followups/${open.id}`, "PUT", fu), "Saved. Approve again before sending.")} className="pill px-5 py-2.5 text-sm disabled:opacity-40">Save</button>
                    <button disabled={fuDirty || open.approved} onClick={() => act(() => api(`/followups/${open.id}/approve`, { method: "POST" }), "Approved.")} className="pill px-5 py-2.5 text-sm disabled:opacity-40">{open.approved ? "Approved" : "Approve"}</button>
                    <button disabled={!open.approved || fuDirty || !d.send.enabled || !d.send.gmail_connected} onClick={() => setConfirmSend(open)} className="pill-lime px-5 py-2.5 text-sm font-medium disabled:opacity-40">Send</button>
                    <button onClick={() => act(() => api(`/followups/${open.id}`, { method: "DELETE" }))} className="text-sm text-muted underline">Discard</button>
                  </div>
                  {!d.send.enabled && <p className="text-xs text-muted">Sending is switched off. <Link href="/settings" className="underline">Settings</Link></p>}
                </div>
              )}
            </section>

            <section>
              <h3 className="mb-2 text-lg font-light">Notes and reminder</h3>
              <textarea aria-label="Notes" rows={3} defaultValue={d.notes ?? ""} onBlur={(e) => e.target.value !== (d.notes ?? "") && act(() => apiJson(`/applications/${id}`, "PATCH", { notes: e.target.value || null }))} className={`${input} resize-y`} />
              <label className="mt-3 block text-sm">Follow-up date
                <input type="date" defaultValue={d.follow_up_at?.slice(0, 10) ?? ""} onChange={(e) => act(() => apiJson(`/applications/${id}`, "PATCH", { follow_up_at: e.target.value ? `${e.target.value}T09:00:00Z` : null }))} className="pill ml-3 bg-transparent px-4 py-2 text-sm" />
              </label>
            </section>

            <section aria-label="History">
              <h3 className="mb-2 text-lg font-light">History</h3>
              {timeline.length === 0 ? <p className="text-sm text-muted">Nothing yet.</p> : (
                <ol className="space-y-2 text-sm">{timeline.map((t, i) => <li key={i} className="flex justify-between gap-4"><span>{t.text}</span><span className="shrink-0 text-xs text-muted">{timeAgo(t.at)}</span></li>)}</ol>
              )}
            </section>
          </div>
        )}
      </aside>
      {confirmSend && d && (
        <div className="fixed inset-0 z-[60] grid place-items-center bg-black/60 p-4" onClick={(e) => { e.stopPropagation(); setConfirmSend(null); }}>
          <div role="alertdialog" aria-modal="true" aria-label="Confirm send" onClick={(e) => e.stopPropagation()} className="dock-card w-full max-w-md p-6">
            <h3 className="text-xl font-light">Send this follow-up?</h3>
            <p className="mt-3 text-sm">To <b>{d.draft?.to_email}</b>, in the original thread. This cannot be undone.</p>
            <div className="mt-5 flex gap-3">
              <button autoFocus onClick={() => setConfirmSend(null)} className="pill px-5 py-2.5 text-sm">Cancel</button>
              <button onClick={() => { const f = confirmSend; setConfirmSend(null); act(() => api(`/followups/${f.id}/send`, { method: "POST" }), "Sent."); }} className="pill-lime px-5 py-2.5 text-sm font-medium">Send now</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
