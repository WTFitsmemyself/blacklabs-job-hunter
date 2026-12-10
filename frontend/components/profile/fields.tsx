"use client";
import { X } from "lucide-react";
import { useState, type ReactNode } from "react";

const input = "w-full rounded-2xl border border-line bg-transparent px-4 py-2.5 text-sm text-fg placeholder:text-muted focus:border-lime focus:outline-none";

export function Section({ title, hint, action, children }: { title: string; hint?: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="dock-card p-6 md:p-8">
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-light">{title}</h2>
          {hint && <p className="mt-1 text-sm text-muted">{hint}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Field({ label, value, onChange, placeholder, type = "text" }: {
  label: string; value: string | number | null; onChange: (v: string) => void; placeholder?: string; type?: string;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs text-muted">{label}</span>
      <input type={type} value={value ?? ""} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} className={input} />
    </label>
  );
}

export function Area({ label, value, onChange, rows = 4 }: { label: string; value: string | null; onChange: (v: string) => void; rows?: number }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs text-muted">{label}</span>
      <textarea rows={rows} value={value ?? ""} onChange={(e) => onChange(e.target.value)} className={`${input} resize-y`} />
    </label>
  );
}

export function TagInput({ label, values, onChange, placeholder }: { label: string; values: string[]; onChange: (v: string[]) => void; placeholder?: string }) {
  const [draft, setDraft] = useState("");
  function add() {
    const v = draft.trim();
    if (v && !values.some((x) => x.toLowerCase() === v.toLowerCase())) onChange([...values, v]);
    setDraft("");
  }
  return (
    <div>
      <span className="mb-1.5 block text-xs text-muted">{label}</span>
      <div className="mb-2 flex flex-wrap gap-2">
        {values.map((v) => (
          <span key={v} className="inline-flex items-center gap-1.5 rounded-full border border-line py-1 pl-3 pr-1.5 text-xs">
            {v}
            <button type="button" aria-label={`Remove ${v}`} onClick={() => onChange(values.filter((x) => x !== v))}
              className="grid h-5 w-5 place-items-center rounded-full hover:bg-white/10"><X size={12} /></button>
          </span>
        ))}
      </div>
      <input value={draft} placeholder={placeholder ?? "Type and press Enter"} onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); } }} onBlur={add} className={input} />
    </div>
  );
}

export function ToggleChips({ label, options, values, onChange }: { label: string; options: string[]; values: string[]; onChange: (v: string[]) => void }) {
  return (
    <div>
      <span className="mb-2 block text-xs text-muted">{label}</span>
      <div className="flex flex-wrap gap-2">
        {options.map((o) => {
          const on = values.includes(o);
          return (
            <button key={o} type="button" aria-pressed={on} onClick={() => onChange(on ? values.filter((x) => x !== o) : [...values, o])}
              className={`rounded-full px-4 py-2 text-sm transition-colors ${on ? "bg-lime text-limeink" : "border border-line hover:bg-white/5"}`}>
              {o}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function SaveBar({ dirty, saving, onSave, message }: { dirty: boolean; saving: boolean; onSave: () => void; message: string | null }) {
  return (
    <div className="flex items-center gap-4">
      <button onClick={onSave} disabled={!dirty || saving} className="pill-lime px-6 py-2.5 text-sm font-medium disabled:opacity-40">
        {saving ? "Saving…" : "Save changes"}
      </button>
      <span role="status" className="text-sm text-muted">{message ?? (dirty ? "Unsaved changes" : "")}</span>
    </div>
  );
}

export const ghostBtn = "pill px-4 py-2 text-sm hover:bg-white/5";
