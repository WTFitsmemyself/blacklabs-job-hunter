"use client";
import { useEffect, useRef, useState } from "react";
import { apiJson } from "@/lib/api";
import type { PreferencesData } from "@/lib/api";
import { Field, Section, SaveBar, TagInput, ToggleChips } from "./fields";

const blank: PreferencesData = {
  titles: [], seniority: [], employment_types: [], remote_scopes: [], industries: [],
  salary_min: null, salary_currency: "USD", work_countries: [], excluded_countries: [],
};
const SENIORITY = ["Junior", "Mid-level", "Senior", "Lead", "Staff", "Principal"];
const TYPES = ["Full-time", "Part-time", "Contract", "Freelance", "Internship"];
const SCOPES = ["Remote worldwide", "Remote Europe", "Remote Middle East", "Remote North America", "Remote Asia"];

export function PreferencesForm({ remote }: { remote: PreferencesData | null }) {
  const [d, setD] = useState<PreferencesData>(blank);
  const saved = useRef(JSON.stringify(blank));
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { if (remote) { setD(remote); saved.current = JSON.stringify(remote); } }, [remote]);
  const dirty = JSON.stringify(d) !== saved.current;
  const set = <K extends keyof PreferencesData>(k: K, v: PreferencesData[K]) => { setD((s) => ({ ...s, [k]: v })); setMsg(null); };

  async function save() {
    setSaving(true);
    try { const r = await apiJson<PreferencesData>("/preferences", "PUT", d); saved.current = JSON.stringify(r); setMsg("Saved"); }
    catch { setMsg("Could not save. Try again."); } finally { setSaving(false); }
  }
  return (
    <Section title="Job preferences" hint="These act as hard requirements when jobs are matched in M3." action={<SaveBar dirty={dirty} saving={saving} onSave={save} message={msg} />}>
      <div className="space-y-6">
        <TagInput label="Job titles you want" values={d.titles} onChange={(v) => set("titles", v)} placeholder="e.g. Senior Product Designer" />
        <ToggleChips label="Seniority" options={SENIORITY} values={d.seniority} onChange={(v) => set("seniority", v)} />
        <ToggleChips label="Employment type" options={TYPES} values={d.employment_types} onChange={(v) => set("employment_types", v)} />
        <ToggleChips label="Remote scope" options={SCOPES} values={d.remote_scopes} onChange={(v) => set("remote_scopes", v)} />
        <div className="grid gap-4 md:grid-cols-[1fr_140px]">
          <Field label="Minimum yearly salary" type="number" value={d.salary_min} onChange={(v) => set("salary_min", v ? Math.max(0, Number(v)) : null)} />
          <Field label="Currency" value={d.salary_currency} onChange={(v) => set("salary_currency", v.toUpperCase().slice(0, 3))} />
        </div>
        <TagInput label="Industries" values={d.industries} onChange={(v) => set("industries", v)} placeholder="e.g. Fintech, Crypto" />
        <div className="grid gap-5 md:grid-cols-2">
          <TagInput label="Countries you can legally work from" values={d.work_countries} onChange={(v) => set("work_countries", v)} />
          <TagInput label="Countries to exclude" values={d.excluded_countries} onChange={(v) => set("excluded_countries", v)} />
        </div>
      </div>
    </Section>
  );
}
