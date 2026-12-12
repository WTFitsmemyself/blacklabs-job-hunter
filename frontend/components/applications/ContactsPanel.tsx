"use client";
import { Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, apiJson } from "@/lib/api";
import type { Contact, Job } from "@/lib/api";

export const CONTACT_STATUS: Record<Contact["status"], string> = {
  published: "Published on the posting. Mail domain checked.",
  unchecked: "Published on the posting. Mail domain could not be checked.",
  user_provided: "Added by you.",
};

export function ContactsPanel({ job }: { job: Job }) {
  const router = useRouter();
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [picked, setPicked] = useState<number | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    api<Contact[]>(`/jobs/${job.id}/contacts`).then((c) => { setContacts(c); setPicked(c[0]?.id ?? null); }).catch(() => {});
  }, [job.id]);

  async function find() {
    setBusy(true); setNote(null);
    try {
      const r = await api<{ new: number; items: Contact[] }>(`/jobs/${job.id}/contacts/discover`, { method: "POST" });
      setContacts(r.items);
      setPicked((p) => p ?? r.items[0]?.id ?? null);
      setNote(r.items.length ? `Found ${r.items.length} public address${r.items.length > 1 ? "es" : ""}.` : "No public recruiter email found on this posting. You can add one yourself, or apply on the original posting.");
    } catch { setNote("The search failed. Try again."); } finally { setBusy(false); }
  }
  async function add(e: React.FormEvent) {
    e.preventDefault();
    try {
      const c = await apiJson<Contact>(`/jobs/${job.id}/contacts`, "POST", { email, name: name || null });
      setContacts((x) => [...x, c]); setPicked(c.id); setEmail(""); setName(""); setAdding(false); setNote(null);
    } catch (err) { setNote(err instanceof ApiError ? err.message : "Could not add the contact"); }
  }
  async function remove(id: number) {
    await api(`/contacts/${id}`, { method: "DELETE" });
    setContacts((x) => x.filter((c) => c.id !== id));
    setPicked((p) => (p === id ? null : p));
  }
  async function prepare() {
    setBusy(true);
    try {
      const r = await apiJson<{ id: number }>("/applications", "POST", { job_id: job.id, contact_id: picked });
      router.push(`/email-center?open=${r.id}`);
    } catch (err) { setNote(err instanceof ApiError ? err.message : "Could not start the application"); setBusy(false); }
  }
  const input = "rounded-full border border-line bg-transparent px-4 py-2 text-sm focus:border-lime focus:outline-none";
  return (
    <section aria-label="Apply" className="mt-8 rounded-3xl border border-line p-5">
      <h3 className="text-lg font-light">Apply</h3>
      <p className="mt-1 text-xs text-muted">Contacts come only from the posting or a public company page. Nothing is guessed. Nothing is sent without your approval.</p>
      {contacts.length > 0 && (
        <ul className="mt-4 space-y-2" role="radiogroup" aria-label="Recipient">
          {contacts.map((c) => (
            <li key={c.id} className="flex items-start gap-3 rounded-2xl border border-line p-3 text-sm">
              <input type="radio" name="contact" checked={picked === c.id} onChange={() => setPicked(c.id)} className="mt-1 accent-[var(--lime)]" aria-label={`Use ${c.email}`} />
              <div className="min-w-0 flex-1">
                <p className="truncate">{c.name ? `${c.name} · ` : ""}{c.email} <span className="text-xs text-muted">({c.kind === "careers" ? "careers address" : c.kind === "person" ? "named inbox" : "added by you"})</span></p>
                <p className="text-xs text-muted">{CONTACT_STATUS[c.status]} {c.source_url && c.source_type !== "user" && <a href={c.source_url} target="_blank" rel="noopener noreferrer" className="underline">Source</a>}</p>
              </div>
              <button aria-label={`Remove ${c.email}`} onClick={() => remove(c.id)} className="text-muted hover:text-fg"><Trash2 size={14} /></button>
            </li>
          ))}
        </ul>
      )}
      {note && <p role="status" className="mt-3 text-sm text-muted">{note}</p>}
      <div className="mt-4 flex flex-wrap gap-3">
        <button onClick={find} disabled={busy} className="pill px-5 py-2.5 text-sm disabled:opacity-50">{busy ? "Working…" : "Find public contacts"}</button>
        <button onClick={() => setAdding((v) => !v)} className="pill px-5 py-2.5 text-sm">Add an address</button>
        <button onClick={prepare} disabled={busy} className="pill-lime px-5 py-2.5 text-sm font-medium disabled:opacity-50">
          {picked ? "Prepare application" : "Prepare application without email"}
        </button>
      </div>
      {adding && (
        <form onSubmit={add} className="mt-4 flex flex-wrap gap-3">
          <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Recruiter email" aria-label="Recruiter email" className={input} />
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name (optional)" aria-label="Recruiter name" className={input} />
          <button className="pill px-5 py-2 text-sm">Save</button>
        </form>
      )}
    </section>
  );
}
