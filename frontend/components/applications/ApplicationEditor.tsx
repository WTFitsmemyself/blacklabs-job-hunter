"use client";
import { ExternalLink, FileText } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiBase, ApiError, apiJson } from "@/lib/api";
import type { AppDetail } from "@/lib/api";

const input = "w-full rounded-2xl border border-line bg-transparent px-4 py-2.5 text-sm text-fg placeholder:text-muted focus:border-lime focus:outline-none";
const wait = (iso: string) => new Date(iso).toISOString().slice(11, 16);

export function ApplicationEditor({ id, onChanged }: { id: number; onChanged: () => void }) {
  const [d, setD] = useState<AppDetail | null>(null);
  const [to, setTo] = useState(""), [subject, setSubject] = useState(""), [body, setBody] = useState("");
  const saved = useRef("");
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<null | { ack: boolean; note?: string }>(null);

  const apply = useCallback((x: AppDetail) => {
    setD(x);
    const dr = x.draft;
    const key = JSON.stringify([dr?.to_email ?? "", dr?.subject ?? "", dr?.body ?? ""]);
    if (key !== saved.current) {
      setTo(dr?.to_email ?? ""); setSubject(dr?.subject ?? ""); setBody(dr?.body ?? ""); saved.current = key;
    }
  }, []);
  const load = useCallback(() => api<AppDetail>(`/applications/${id}`).then(apply).catch(() => setMsg({ kind: "error", text: "Could not load this application" })), [id, apply]);

  useEffect(() => { setD(null); setMsg(null); saved.current = ""; load(); }, [id, load]);
  const preparing = d?.prep_status === "pending" || d?.prep_status === "working";
  useEffect(() => {
    if (!preparing) return;
    const t = setInterval(() => { load().then(onChanged); }, 2000);
    return () => clearInterval(t);
  }, [preparing, load, onChanged]);

  const dirty = d?.draft ? JSON.stringify([to, subject, body]) !== saved.current : false;
  const sent = d?.status === "sent";

  async function run<T>(fn: () => Promise<T>, ok?: string) {
    setBusy(true); setMsg(null);
    try { const r = await fn(); if (ok) setMsg({ kind: "ok", text: ok }); return r; }
    catch (e) { setMsg({ kind: "error", text: e instanceof ApiError ? e.message : "That did not work. Try again." }); throw e; }
    finally { setBusy(false); }
  }
  async function save() {
    const r = await run(() => apiJson<AppDetail>(`/applications/${id}/draft`, "PUT", { to_email: to.trim() || null, subject, body }), "Saved. Approve again before sending.").catch(() => null);
    if (r) { saved.current = JSON.stringify([to.trim(), subject, body]); apply(r); onChanged(); }
  }
  async function post(path: string, ok?: string, payload?: object) {
    const r = await run(() => api<AppDetail>(path, { method: "POST", ...(payload ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) } : {}) }), ok).catch((e) => e as ApiError);
    if (r instanceof ApiError) { if (r.code === "duplicate_company") setConfirm({ ack: true, note: r.message }); return; }
    apply(r); onChanged();
  }
  async function regenerate() {
    if (!confirm_("Regenerate the CV and email? Your edits to the message will be replaced.")) return;
    await run(() => api(`/applications/${id}/regenerate`, { method: "POST" })).catch(() => null);
    load(); onChanged();
  }
  const confirm_ = (t: string) => window.confirm(t);
  async function patch(payload: object) {
    const r = await run(() => apiJson<AppDetail>(`/applications/${id}`, "PATCH", payload)).catch(() => null);
    if (r) { apply(r); onChanged(); }
  }

  if (!d) return <p className="text-muted">Loading…</p>;
  if (preparing) return <div className="dock-card p-8"><h2 className="text-xl font-light">Preparing your application…</h2><p className="mt-2 text-sm text-muted">Tailoring your CV and writing a first draft. This can take a minute when the AI is busy.</p></div>;
  if (d.prep_status === "failed") {
    return (
      <div className="dock-card p-8">
        <h2 className="text-xl font-light">Could not prepare this application</h2>
        <p role="alert" className="mt-2 text-sm text-red-400">{d.prep_error}</p>
        <div className="mt-4 flex gap-3">
          <button onClick={regenerate} className="pill-lime px-5 py-2.5 text-sm font-medium">Try again</button>
          <Link href="/profile" className="pill px-5 py-2.5 text-sm">Open My Profile</Link>
        </div>
      </div>
    );
  }
  const s = d.send, dr = d.draft;
  const canSend = !!dr?.approved && !dirty && !sent && s.enabled && s.gmail_connected && d.apply_mode === "email";
  const words = body.trim() ? body.trim().split(/\s+/).length : 0;
  return (
    <div className="space-y-5">
      <header className="dock-card p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-2xl font-light">{d.job.title}</h2>
            <p className="text-sm text-muted">{d.job.company_name} · via {d.job.source_name}</p>
          </div>
          <a href={d.job.apply_url} target="_blank" rel="noopener noreferrer" className="pill inline-flex items-center gap-2 px-4 py-2 text-sm">Original posting <ExternalLink size={13} /></a>
        </div>
        {d.warnings.map((w, i) => <p key={i} role="note" className="mt-3 text-sm text-amber-400">{w}</p>)}
      </header>

      <section className="dock-card space-y-4 p-6" aria-label="Email">
        {d.apply_mode === "manual" && <p className="text-sm text-muted">No recipient is set, so this is a message to copy and use on the posting&apos;s own apply form.</p>}
        <label className="block"><span className="mb-1.5 block text-xs text-muted">To</span>
          <input value={to} onChange={(e) => setTo(e.target.value)} disabled={sent} list="contacts" placeholder="recruiter@company.com" className={input} />
          <datalist id="contacts">{d.contacts.map((c) => <option key={c.id} value={c.email} />)}</datalist>
        </label>
        <label className="block"><span className="mb-1.5 block text-xs text-muted">Subject</span>
          <input value={subject} onChange={(e) => setSubject(e.target.value)} disabled={sent} className={input} /></label>
        <label className="block"><span className="mb-1.5 flex justify-between text-xs text-muted"><span>Message {dr?.generated_by === "ai" ? "(written by AI, edit freely)" : dr?.generated_by === "template" ? "(plain template)" : "(edited by you)"}</span><span className="tnum">{words} words</span></span>
          <textarea value={body} onChange={(e) => setBody(e.target.value)} disabled={sent} rows={12} className={`${input} resize-y leading-relaxed`} /></label>

        <div className="rounded-2xl border border-line p-4 text-sm">
          <p className="mb-2 text-xs text-muted">Attachment</p>
          <div className="flex flex-wrap gap-5">
            {(["tailored", "master"] as const).map((v) => (
              <label key={v} className="flex items-center gap-2"><input type="radio" name="attach" checked={d.attach === v} disabled={sent} onChange={() => patch({ attach: v })} className="accent-[var(--lime)]" />
                {v === "tailored" ? "CV tailored to this job" : "My master resume"}</label>
            ))}
          </div>
          {d.attach === "tailored" && d.cv && (
            <p className="mt-3 text-xs text-muted">
              {d.cv.changes.method === "ai" ? "Chosen by AI" : "Chosen by rules"} from your profile: {d.cv.changes.skills_moved_up} skills moved up, {d.cv.changes.bullets_left_out} bullets left out
              {d.cv.changes.summary_rewritten ? ", summary reworded" : ""}. Nothing new is added.{" "}
              <a href={`${apiBase}/api/v1/applications/${id}/cv.pdf`} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 underline"><FileText size={12} />Preview PDF</a>
            </p>
          )}
        </div>

        {msg && <p role={msg.kind === "error" ? "alert" : "status"} className={`text-sm ${msg.kind === "error" ? "text-red-400" : "text-muted"}`}>{msg.text}</p>}
        {dr?.send_error && !sent && <p role="alert" className="text-sm text-red-400">{dr.send_error}</p>}
        {dr?.approval_outdated && <p className="text-sm text-amber-400">You changed something after approving. Approve again to send.</p>}

        {sent ? <p className="text-sm">Sent {dr?.sent_at ? new Date(dr.sent_at).toLocaleString() : ""}.</p> : (
          <div className="flex flex-wrap gap-3">
            <button onClick={save} disabled={!dirty || busy} className="pill px-5 py-2.5 text-sm disabled:opacity-40">Save changes</button>
            <button onClick={regenerate} disabled={busy} className="pill px-5 py-2.5 text-sm disabled:opacity-40">Regenerate</button>
            {d.apply_mode === "email" ? (
              <>
                <button onClick={() => post(`/applications/${id}/send-test`, "Test sent to your own inbox.")} disabled={busy || dirty || !s.gmail_connected} className="pill px-5 py-2.5 text-sm disabled:opacity-40">Send test to myself</button>
                <button onClick={() => post(`/applications/${id}/approve`, "Approved. You can send it now.")} disabled={busy || dirty || !!dr?.approved} className="pill px-5 py-2.5 text-sm disabled:opacity-40">{dr?.approved ? "Approved" : "Approve"}</button>
                <button onClick={() => setConfirm({ ack: false })} disabled={busy || !canSend} className="pill-lime px-5 py-2.5 text-sm font-medium disabled:opacity-40">Send</button>
              </>
            ) : (
              <>
                <button onClick={() => navigator.clipboard.writeText(`${subject}\n\n${body}`).then(() => setMsg({ kind: "ok", text: "Copied." }))} className="pill px-5 py-2.5 text-sm">Copy message</button>
                <button onClick={() => patch({ status: "applied_manually" })} disabled={d.status === "applied_manually"} className="pill-lime px-5 py-2.5 text-sm font-medium disabled:opacity-50">{d.status === "applied_manually" ? "Marked as applied" : "Mark as applied"}</button>
              </>
            )}
          </div>
        )}
        {d.apply_mode === "email" && !sent && (
          <p className="text-xs text-muted">
            {!s.gmail_connected ? <>Gmail is not connected. <Link href="/settings" className="underline">Connect it in Settings</Link>.</> : !s.enabled ? <>Sending is switched off. <Link href="/settings" className="underline">Turn it on in Settings</Link> when you are ready.</>
              : <>Today: {s.sent_today} of {s.daily_cap} sent{s.next_allowed_at ? `. Next send allowed at ${wait(s.next_allowed_at)} UTC` : ""}. Sending as {s.gmail_email}.</>}
          </p>
        )}
      </section>

      {confirm && dr && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" onClick={() => setConfirm(null)}>
          <div role="alertdialog" aria-modal="true" aria-label="Confirm send" onClick={(e) => e.stopPropagation()} className="dock-card w-full max-w-md p-6">
            <h3 className="text-xl font-light">Send this application?</h3>
            <p className="mt-3 text-sm">To <b>{dr.to_email}</b> from {s.gmail_email}, with {d.attach === "tailored" ? "your tailored CV" : "your master resume"} attached.</p>
            {confirm.note && <p className="mt-3 text-sm text-amber-400">{confirm.note}</p>}
            <p className="mt-3 text-xs text-muted">This cannot be undone.</p>
            <div className="mt-5 flex gap-3">
              <button autoFocus onClick={() => setConfirm(null)} className="pill px-5 py-2.5 text-sm">Cancel</button>
              <button onClick={() => { const ack = confirm.ack; setConfirm(null); post(`/applications/${id}/send`, "Sent.", { acknowledge_company_duplicate: ack }); }} className="pill-lime px-5 py-2.5 text-sm font-medium">
                {confirm.ack ? "Send anyway" : "Send now"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
