"use client";
import { useState } from "react";
import { GlassCard, Delta } from "@/components/ui/GlassCard";
import { Segmented } from "@/components/ui/Segmented";
import { Sparkbars } from "@/components/ui/Sparkbars";
import type { Overview } from "@/lib/api";

const fmt = (n: number | null) => (n == null ? "—" : n.toLocaleString("en-US").replace(/,/g, " "));

export function JobsOnlineCard({ data }: { data: Overview["jobs_by_seniority"] }) {
  const [level, setLevel] = useState<"junior" | "mid" | "senior">("senior");
  const total = [data.junior, data.mid, data.senior].reduce<number>((a, b) => a + (b ?? 0), 0);
  const pct = (n: number | null) => (n == null || total === 0 ? null : Math.round((n / total) * 100));
  const cols: [string, number | null][] = [["junior", data.junior], ["mid", data.mid], ["senior", data.senior]];
  return (
    <GlassCard title="Jobs online" href="/discover" className="w-full">
      <div className="mb-5 grid grid-cols-3 gap-2 tnum">
        {cols.map(([k, v]) => (
          <div key={k} className={`text-[30px] font-light ${k === level ? "" : "opacity-70"}`}>
            {fmt(v)}
            {pct(v) != null && <sup className="ml-1 text-[11px] text-white/60">{pct(v)}%</sup>}
          </div>
        ))}
      </div>
      <Segmented value={level} onChange={setLevel}
        options={[{ value: "junior", label: "Junior" }, { value: "mid", label: "Mid" }, { value: "senior", label: "Senior" }]} />
    </GlassCard>
  );
}

export function ResponseIndexCard({ data }: { data: Overview["response_index"] }) {
  return (
    <GlassCard title="Response index" href="/analytics" className="w-full">
      <div className="tnum text-[34px] font-light">{data.value == null ? "—" : data.value.toFixed(2)}</div>
      <div className="mt-3 flex justify-between text-xs text-white/70"><span>{data.offers == null ? "Sent" : `${data.offers} sent`}</span><span>{data.responses == null ? "Replies" : `${data.responses} replies`}</span></div>
      <div className="mt-2 h-2 rounded-full bg-white/20">
        <div className="h-2 rounded-full bg-white" style={{ width: `${Math.min(100, (data.value ?? 0) * 100)}%` }} />
      </div>
    </GlassCard>
  );
}

export function VacanciesCard({ data }: { data: Overview["vacancies"] }) {
  return (
    <GlassCard title="Vacancies" href="/discover" className="w-full">
      <div className="flex items-end justify-between gap-3">
        <div className="tnum text-[34px] font-light">{fmt(data.total)}<Delta value={data.delta} /></div>
        <Sparkbars values={data.daily} />
      </div>
    </GlassCard>
  );
}
