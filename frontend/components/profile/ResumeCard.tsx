"use client";
import { Download, FileText, RefreshCw, Star, Trash2, UploadCloud } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiBase } from "@/lib/api";
import type { ResumeItem } from "@/lib/api";
import { Section, ghostBtn } from "./fields";

const STATUS: Record<ResumeItem["status"], string> = {
  pending: "Waiting to be read", parsing: "Reading your resume with AI…", parsed: "Read", failed: "Could not be read",
};

export function ResumeCard({ profileSourceId, onApplied }: { profileSourceId: number | null; onApplied: () => void }) {
  const [items, setItems] = useState<ResumeItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try { setItems(await api<ResumeItem[]>("/resumes")); } catch { setError("Could not load resumes"); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const working = items.some((i) => i.status === "pending" || i.status === "parsing");
  useEffect(() => {
    if (!working) return;
    const t = setInterval(() => { load().then(onApplied); }, 3000);
    return () => clearInterval(t);
  }, [working, load, onApplied]);

  async function upload(file: File | undefined) {
    if (!file) return;
    setBusy(true); setError(null);
    try {
      const fd = new FormData(); fd.append("file", file);
      const res = await fetch(`${apiBase}/api/v1/resumes`, { method: "POST", body: fd, credentials: "include" });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? "Upload failed");
      await load();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function act(path: string, method = "POST") {
    setError(null);
    try { await api(path, { method }); } catch { setError("That did not work. Try again."); }
    await load(); onApplied();
  }

  return (
    <Section title="Resume" hint="Your master resume is the source of truth. Everything below is read from it, and you can edit every field.">
      <div
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files[0]); }}
        className={`flex flex-col items-center gap-3 rounded-3xl border border-dashed p-8 text-center ${drag ? "border-lime bg-lime/5" : "border-line"}`}>
        <UploadCloud size={28} className="text-muted" aria-hidden />
        <p className="text-sm">Drop your resume PDF here, or</p>
        <button onClick={() => input.current?.click()} disabled={busy} className="pill-lime px-5 py-2.5 text-sm font-medium disabled:opacity-50">
          {busy ? "Uploading…" : "Choose a PDF"}
        </button>
        <input ref={input} type="file" accept="application/pdf" hidden onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
        <p className="text-xs text-muted">Text PDFs up to 5 MB. Scanned images are not supported yet.</p>
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-red-400">{error}</p>}
      <ul className="mt-5 space-y-3">
        {items.map((r) => (
          <li key={r.id} className="rounded-3xl border border-line p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex min-w-0 items-center gap-3">
                <FileText size={18} className="shrink-0 text-muted" aria-hidden />
                <div className="min-w-0">
                  <p className="truncate text-sm">{r.filename} {r.is_primary && <span className="ml-2 rounded-full bg-lime px-2 py-0.5 text-[11px] text-limeink">Master</span>}</p>
                  <p className={`text-xs ${r.status === "failed" ? "text-red-400" : "text-muted"}`}>{r.status === "failed" && r.error ? r.error : STATUS[r.status]}</p>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {r.status === "parsed" && profileSourceId !== r.id && (
                  <button className={ghostBtn} onClick={() => { if (confirm("Replace your profile fields with this resume? Your edits will be overwritten.")) act(`/profile/apply-resume/${r.id}`); }}>Use for profile</button>
                )}
                {!r.is_primary && <button className={ghostBtn} onClick={() => act(`/resumes/${r.id}/primary`)} aria-label="Make master"><Star size={14} /></button>}
                {(r.status === "failed" || r.status === "parsed") && <button className={ghostBtn} onClick={() => act(`/resumes/${r.id}/reparse`)} aria-label="Read again"><RefreshCw size={14} /></button>}
                <a className={ghostBtn} href={`${apiBase}/api/v1/resumes/${r.id}/file`} aria-label="Download"><Download size={14} /></a>
                <button className={ghostBtn} onClick={() => { if (confirm("Delete this resume?")) act(`/resumes/${r.id}`, "DELETE"); }} aria-label="Delete"><Trash2 size={14} /></button>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </Section>
  );
}
