"use client";
import { RefreshCw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { PageHeader } from "@/components/shell/PageHeader";
import { SyncAllButton, syncSources, useSources } from "@/components/jobs/SourceSync";
import { SendingCard } from "@/components/settings/SendingCard";
import { StatusBadge } from "@/components/ui/StatusDot";
import { api, ApiError, apiJson } from "@/lib/api";
import type { Board, Integration, SourceInfo } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const PROVIDERS = [
  { value: "greenhouse", label: "Greenhouse", hint: "boards.greenhouse.io/NAME" },
  { value: "lever", label: "Lever", hint: "jobs.lever.co/NAME" },
  { value: "ashby", label: "Ashby", hint: "jobs.ashbyhq.com/NAME" },
] as const;

function SourceRow({ s, onSync }: { s: SourceInfo; onSync: (key: string) => void }) {
  const wait = s.next_allowed_at && new Date(s.next_allowed_at).getTime() > Date.now();
  const nothingToSync = s.kind === "boards" && s.status === "disconnected" && s.job_count === 0 && s.detail.startsWith("No company");
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-6 py-4">
      <div className="min-w-0">
        <p><a href={s.home} target="_blank" rel="noopener noreferrer" className="hover:underline">{s.name}</a></p>
        <p className="text-xs text-muted">
          {s.detail}{s.last_success_at ? ` · synced ${timeAgo(s.last_success_at)}` : ""} · <span className="tnum">{s.job_count}</span> jobs
        </p>
      </div>
      <div className="flex items-center gap-4">
        <StatusBadge status={s.status} />
        <button onClick={() => onSync(s.key)} disabled={s.running || !!wait || nothingToSync} aria-label={`Sync ${s.name}`}
          title={wait ? "Sources ask us not to sync too often" : undefined}
          className="pill inline-flex items-center gap-2 px-4 py-2 text-sm disabled:opacity-40">
          <RefreshCw size={13} className={s.running ? "animate-spin" : ""} /> {s.running ? "Syncing" : "Sync"}
        </button>
      </div>
    </li>
  );
}

function Boards({ onChanged }: { onChanged: () => void }) {
  const [boards, setBoards] = useState<Board[]>([]);
  const [provider, setProvider] = useState<Board["provider"]>("greenhouse");
  const [token, setToken] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => api<Board[]>("/boards").then(setBoards).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const b = await apiJson<Board>("/boards", "POST", { provider, token: token.trim(), company_name: name.trim() || null });
      setToken(""); setName(""); await load(); onChanged();
      await syncSources([b.provider]); setTimeout(onChanged, 1500);
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setError(status === 400 ? "That board was not found. Check the name in the company's careers page URL." : status === 409 ? "That board is already added." : status === 422 ? "Use only letters, numbers, dots, dashes and underscores." : "Could not add the board.");
    } finally { setBusy(false); }
  }
  async function remove(id: number) {
    if (!confirm("Remove this board and its jobs?")) return;
    await api(`/boards/${id}`, { method: "DELETE" }); await load(); onChanged();
  }
  const input = "rounded-full border border-line bg-transparent px-4 py-2.5 text-sm placeholder:text-muted focus:border-lime focus:outline-none";
  return (
    <section>
      <h2 className="mb-1 text-lg font-light">Company career boards</h2>
      <p className="mb-3 text-sm text-muted">Add companies you want to follow. The name is the last part of their careers page address, for example the word after <code>jobs.lever.co/</code>.</p>
      <form onSubmit={add} className="dock-card flex flex-wrap items-end gap-3 p-6">
        <label className="text-xs text-muted">Provider
          <select value={provider} onChange={(e) => setProvider(e.target.value as Board["provider"])} className={`${input} mt-1 block`}>
            {PROVIDERS.map((p) => <option key={p.value} value={p.value} className="bg-surface">{p.label}</option>)}
          </select>
        </label>
        <label className="text-xs text-muted">Board name
          <input required value={token} onChange={(e) => setToken(e.target.value)} placeholder={PROVIDERS.find((p) => p.value === provider)!.hint} className={`${input} mt-1 block`} />
        </label>
        <label className="text-xs text-muted">Company name (optional)
          <input value={name} onChange={(e) => setName(e.target.value)} className={`${input} mt-1 block`} />
        </label>
        <button disabled={busy} className="pill-lime px-5 py-2.5 text-sm font-medium disabled:opacity-50">{busy ? "Checking…" : "Add board"}</button>
        {error && <p role="alert" className="w-full text-sm text-red-400">{error}</p>}
      </form>
      {boards.length > 0 && (
        <ul className="dock-card mt-3 divide-y divide-[var(--line)]">
          {boards.map((b) => (
            <li key={b.id} className="flex items-center justify-between px-6 py-3 text-sm">
              <span>{b.company_name} <span className="text-muted">· {b.provider}/{b.token}</span></span>
              <button aria-label={`Remove ${b.company_name}`} onClick={() => remove(b.id)} className="text-muted hover:text-fg"><Trash2 size={14} /></button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function SettingsPage() {
  const { data, error, loading } = useApi<{ items: Integration[] }>("/integrations/status");
  const { sources, reload } = useSources();
  const groups = Array.from(new Set(data?.items.map((i) => i.group) ?? [])).filter((g) => g !== "job sources");
  async function syncOne(key: string) { await syncSources([key]); reload(); setTimeout(reload, 1500); }
  return (
    <>
      <PageHeader title="Settings" blurb="Every connection is shown as it really is: connected, disconnected or unavailable." />
      <div className="space-y-8 px-4 py-10 md:pl-28 md:pr-10">
        <section>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-light">Job sources</h2>
            <SyncAllButton sources={sources} onDone={reload} />
          </div>
          <ul className="dock-card divide-y divide-[var(--line)]">
            {sources?.map((s) => <SourceRow key={s.key} s={s} onSync={syncOne} />)}
            {!sources && <li className="px-6 py-4 text-sm text-muted">Loading…</li>}
          </ul>
          <p className="mt-2 text-xs text-muted">Jobs are read from each provider&apos;s public API or feed, at the pace they allow. Scheduled syncs also run in the background.</p>
        </section>
        <Boards onChanged={reload} />
        <SendingCard onChanged={() => {}} />
        {loading && <p className="text-muted">Checking connections…</p>}
        {error && <p className="text-muted">Could not load connection status.</p>}
        {groups.map((g) => (
          <section key={g}>
            <h2 className="mb-3 text-lg font-light capitalize">{g}</h2>
            <ul className="dock-card divide-y divide-[var(--line)]">
              {data!.items.filter((i) => i.group === g).map((i) => (
                <li key={i.key} className="flex flex-wrap items-center justify-between gap-3 px-6 py-4">
                  <div><p>{i.name}</p><p className="text-xs text-muted">{i.detail}</p></div>
                  <StatusBadge status={i.status} />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}
