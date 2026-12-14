"use client";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/shell/PageHeader";
import { BarChart, FunnelBars } from "@/components/charts/BarChart";
import { api } from "@/lib/api";
import type { Analytics } from "@/lib/api";

const SYMBOL: Record<string, string> = { USD: "$", EUR: "€", GBP: "£" };
const pct = (v: number | null) => (v == null ? "—" : `${v}%`);

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="dock-card p-5">
      <p className="text-xs text-muted">{label}</p>
      <p className="tnum mt-2 text-3xl font-light">{value}</p>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </div>
  );
}

export default function AnalyticsPage() {
  const [a, setA] = useState<Analytics | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { api<Analytics>("/analytics/summary").then(setA).catch(() => setFailed(true)); }, []);
  const f = a?.funnel;
  return (
    <>
      <PageHeader title="Analytics" blurb="How your search is going, based only on what actually happened." />
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 md:pl-28 md:pr-10">
        {failed && <p role="alert" className="text-sm text-red-400">Could not load analytics.</p>}
        {a && f && (
          <>
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <Tile label="Jobs discovered" value={f.discovered.toLocaleString("en-US")} />
              <Tile label="Strong matches" value={f.matching.toLocaleString("en-US")} note="Score 70 or more, no hard requirement broken" />
              <Tile label="Applications sent" value={String(f.sent)} />
              <Tile label="Offers" value={String(f.offers)} />
              <Tile label="Response rate" value={pct(a.response_rate)} note={f.sent ? `${f.responded} of ${f.sent} sent` : "Appears after your first application"} />
              <Tile label="Interview rate" value={pct(a.interview_rate)} note={f.sent ? `${f.interviews} of ${f.sent} sent` : undefined} />
              <Tile label="Rejections" value={String(f.rejected)} />
              <Tile label="Prepared" value={String(f.prepared)} note="Applications with a CV and draft" />
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <section className="dock-card p-6"><h2 className="mb-4 text-lg font-light">Funnel</h2>
                <FunnelBars rows={[{ label: "Discovered", value: f.discovered }, { label: "Strong matches", value: f.matching }, { label: "Prepared", value: f.prepared },
                  { label: "Sent", value: f.sent }, { label: "Responded", value: f.responded }, { label: "Interviews", value: f.interviews }, { label: "Offers", value: f.offers }]} /></section>
              <section className="dock-card p-6"><h2 className="mb-4 text-lg font-light">Applications sent per week</h2>
                <BarChart label="Applications sent per week, last 12 weeks" data={a.weekly.map((w) => ({ label: w.label, value: w.sent }))} /></section>
              <section className="dock-card p-6"><h2 className="mb-4 text-lg font-light">New jobs found per week</h2>
                <BarChart label="New jobs found per week, last 12 weeks" data={a.weekly.map((w) => ({ label: w.label, value: w.discovered }))} /></section>
              <section className="dock-card p-6"><h2 className="mb-4 text-lg font-light">Applications sent per month</h2>
                <BarChart label="Applications sent per month, last 6 months" data={a.monthly.map((m) => ({ label: m.label, value: m.sent }))} /></section>
            </div>

            <div className="grid gap-6 lg:grid-cols-3">
              <section className="dock-card p-6 lg:col-span-2"><h2 className="mb-1 text-lg font-light">Sources that got replies</h2>
                <p className="mb-4 text-xs text-muted">With few applications these percentages move a lot. Treat them as hints.</p>
                {a.sources.length === 0 ? <p className="text-sm text-muted">Appears after your first application.</p> : (
                  <table className="w-full text-sm"><thead className="text-left text-xs text-muted"><tr><th className="pb-2 font-normal">Source</th><th className="pb-2 font-normal">Sent</th><th className="pb-2 font-normal">Replies</th><th className="pb-2 font-normal">Rate</th></tr></thead>
                    <tbody>{a.sources.map((s) => <tr key={s.key} className="border-t border-line"><td className="py-2">{s.name}</td><td className="tnum">{s.sent}</td><td className="tnum">{s.responses}</td><td className="tnum">{s.rate}%</td></tr>)}</tbody></table>
                )}
                {a.tags_on_responses.length > 0 && (
                  <div className="mt-5"><p className="mb-2 text-xs text-muted">Tags on jobs that replied. Sources do not give an industry, so these tags stand in.</p>
                    <div className="flex flex-wrap gap-2">{a.tags_on_responses.map((t) => <span key={t.tag} className="rounded-full border border-line px-3 py-1 text-xs">{t.tag} <span className="tnum text-muted">{t.count}</span></span>)}</div></div>
                )}
              </section>
              <section className="dock-card p-6"><h2 className="mb-1 text-lg font-light">Average listed salary</h2>
                <p className="mb-4 text-xs text-muted">Only jobs that state a yearly figure.</p>
                {a.salaries.length === 0 ? <p className="text-sm text-muted">No salary data yet.</p> : (
                  <ul className="space-y-3">{a.salaries.map((s) => (
                    <li key={s.currency} className="flex items-baseline justify-between"><span className="tnum text-2xl font-light">{SYMBOL[s.currency] ?? `${s.currency} `}{s.average.toLocaleString("en-US")}</span><span className="text-xs text-muted">{s.jobs} jobs</span></li>))}</ul>
                )}
              </section>
            </div>
          </>
        )}
      </div>
    </>
  );
}
