"use client";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { apiJson } from "@/lib/api";
import type { ProfileData, ProfileResponse } from "@/lib/api";
import { Area, Field, Section, TagInput, SaveBar, ghostBtn } from "./fields";

const blank: ProfileData = {
  full_name: null, headline: null, email: null, phone: null, location: null, summary: null, linkedin_url: null, portfolio_url: null,
  skills: [], experience: [], education: [], certifications: [], languages: [], portfolio: [],
};

export function ProfileForm({ remote, version }: { remote: ProfileResponse | null; version: number }) {
  const [d, setD] = useState<ProfileData>(blank);
  const saved = useRef(JSON.stringify(blank));
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!remote) return;
    setD(remote.data); saved.current = JSON.stringify(remote.data);
  }, [remote, version]);

  const dirty = JSON.stringify(d) !== saved.current;
  const set = <K extends keyof ProfileData>(k: K, v: ProfileData[K]) => { setD((s) => ({ ...s, [k]: v })); setMsg(null); };
  const text = (k: keyof ProfileData) => (v: string) => set(k, (v || null) as never);

  async function save() {
    setSaving(true);
    try {
      const r = await apiJson<ProfileResponse>("/profile", "PUT", d);
      saved.current = JSON.stringify(r.data); setMsg("Saved");
    } catch { setMsg("Could not save. Try again."); } finally { setSaving(false); }
  }
  const upd = <T,>(list: T[], i: number, patch: Partial<T>) => list.map((x, j) => (j === i ? { ...x, ...patch } : x));

  if (!remote) return null;
  if (!remote.exists && !dirty) {
    return (
      <Section title="Your profile" hint="Upload a resume and your profile fills in automatically. You can also start from scratch by typing below.">
        <button className={ghostBtn} onClick={() => set("full_name", "")}>Start from scratch</button>
      </Section>
    );
  }
  return (
    <div className="space-y-6">
      <Section title="About you" action={<SaveBar dirty={dirty} saving={saving} onSave={save} message={msg} />}>
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Full name" value={d.full_name} onChange={text("full_name")} />
          <Field label="Headline" value={d.headline} onChange={text("headline")} />
          <Field label="Email" value={d.email} onChange={text("email")} type="email" />
          <Field label="Phone" value={d.phone} onChange={text("phone")} />
          <Field label="Location" value={d.location} onChange={text("location")} />
          <Field label="LinkedIn" value={d.linkedin_url} onChange={text("linkedin_url")} />
          <Field label="Portfolio" value={d.portfolio_url} onChange={text("portfolio_url")} />
        </div>
        <div className="mt-4"><Area label="Summary" value={d.summary} onChange={text("summary")} /></div>
      </Section>

      <Section title="Skills and tools">
        <div className="grid gap-5 md:grid-cols-2">
          <TagInput label="Skills" values={d.skills.filter((s) => s.kind === "skill").map((s) => s.name)}
            onChange={(v) => set("skills", [...d.skills.filter((s) => s.kind === "tool"), ...v.map((name) => ({ name, kind: "skill" as const }))])} />
          <TagInput label="Tools" values={d.skills.filter((s) => s.kind === "tool").map((s) => s.name)}
            onChange={(v) => set("skills", [...d.skills.filter((s) => s.kind === "skill"), ...v.map((name) => ({ name, kind: "tool" as const }))])} />
        </div>
      </Section>

      <Section title="Experience" action={<button className={ghostBtn} onClick={() => set("experience", [...d.experience, { title: "", company: "", start: null, end: null, bullets: [] }])}><Plus size={14} className="mr-1 inline" />Add</button>}>
        <div className="space-y-5">
          {d.experience.map((x, i) => (
            <div key={i} className="rounded-3xl border border-line p-5">
              <div className="grid gap-4 md:grid-cols-4">
                <div className="md:col-span-2"><Field label="Title" value={x.title} onChange={(v) => set("experience", upd(d.experience, i, { title: v }))} /></div>
                <Field label="Start" value={x.start} onChange={(v) => set("experience", upd(d.experience, i, { start: v || null }))} />
                <Field label="End" value={x.end} onChange={(v) => set("experience", upd(d.experience, i, { end: v || null }))} />
                <div className="md:col-span-4"><Field label="Company" value={x.company} onChange={(v) => set("experience", upd(d.experience, i, { company: v }))} /></div>
              </div>
              <div className="mt-4">
                <Area label="Achievements (one per line)" rows={4} value={x.bullets.join("\n")}
                  onChange={(v) => set("experience", upd(d.experience, i, { bullets: v.split("\n") }))} />
              </div>
              <button className="mt-3 text-xs text-muted hover:text-fg" onClick={() => set("experience", d.experience.filter((_, j) => j !== i))}>
                <Trash2 size={12} className="mr-1 inline" />Remove
              </button>
            </div>
          ))}
          {d.experience.length === 0 && <p className="text-sm text-muted">No experience yet.</p>}
        </div>
      </Section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Education" action={<button className={ghostBtn} onClick={() => set("education", [...d.education, { degree: "", school: "", year: null }])}><Plus size={14} className="mr-1 inline" />Add</button>}>
          <div className="space-y-4">
            {d.education.map((x, i) => (
              <div key={i} className="grid gap-3 rounded-3xl border border-line p-4">
                <Field label="Degree" value={x.degree} onChange={(v) => set("education", upd(d.education, i, { degree: v }))} />
                <Field label="School" value={x.school} onChange={(v) => set("education", upd(d.education, i, { school: v }))} />
                <Field label="Year" value={x.year} onChange={(v) => set("education", upd(d.education, i, { year: v || null }))} />
                <button className="text-left text-xs text-muted hover:text-fg" onClick={() => set("education", d.education.filter((_, j) => j !== i))}>Remove</button>
              </div>
            ))}
          </div>
        </Section>
        <Section title="Certifications" action={<button className={ghostBtn} onClick={() => set("certifications", [...d.certifications, { name: "", issuer: null }])}><Plus size={14} className="mr-1 inline" />Add</button>}>
          <div className="space-y-4">
            {d.certifications.map((x, i) => (
              <div key={i} className="grid gap-3 rounded-3xl border border-line p-4">
                <Field label="Name" value={x.name} onChange={(v) => set("certifications", upd(d.certifications, i, { name: v }))} />
                <Field label="Issuer" value={x.issuer} onChange={(v) => set("certifications", upd(d.certifications, i, { issuer: v || null }))} />
                <button className="text-left text-xs text-muted hover:text-fg" onClick={() => set("certifications", d.certifications.filter((_, j) => j !== i))}>Remove</button>
              </div>
            ))}
          </div>
        </Section>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Languages" action={<button className={ghostBtn} onClick={() => set("languages", [...d.languages, { name: "", level: null }])}><Plus size={14} className="mr-1 inline" />Add</button>}>
          <div className="space-y-3">
            {d.languages.map((x, i) => (
              <div key={i} className="flex items-end gap-3">
                <div className="flex-1"><Field label="Language" value={x.name} onChange={(v) => set("languages", upd(d.languages, i, { name: v }))} /></div>
                <div className="flex-1"><Field label="Level" value={x.level} onChange={(v) => set("languages", upd(d.languages, i, { level: v || null }))} /></div>
                <button aria-label="Remove language" className="pb-3 text-muted hover:text-fg" onClick={() => set("languages", d.languages.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
              </div>
            ))}
          </div>
        </Section>
        <Section title="Portfolio projects" action={<button className={ghostBtn} onClick={() => set("portfolio", [...d.portfolio, { title: "", url: null }])}><Plus size={14} className="mr-1 inline" />Add</button>}>
          <div className="space-y-3">
            {d.portfolio.map((x, i) => (
              <div key={i} className="flex items-end gap-3">
                <div className="flex-1"><Field label="Title" value={x.title} onChange={(v) => set("portfolio", upd(d.portfolio, i, { title: v }))} /></div>
                <div className="flex-1"><Field label="Link" value={x.url} onChange={(v) => set("portfolio", upd(d.portfolio, i, { url: v || null }))} /></div>
                <button aria-label="Remove project" className="pb-3 text-muted hover:text-fg" onClick={() => set("portfolio", d.portfolio.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
              </div>
            ))}
          </div>
        </Section>
      </div>
    </div>
  );
}
