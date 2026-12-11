"use client";
import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { SourceInfo } from "@/lib/api";

export function useSources() {
  const [sources, setSources] = useState<SourceInfo[] | null>(null);
  const reload = useCallback(async () => {
    try { setSources(await api<SourceInfo[]>("/sources")); } catch { /* keep the last list */ }
  }, []);
  useEffect(() => { reload(); }, [reload]);
  useEffect(() => {
    if (!sources?.some((s) => s.running)) return;
    const t = setInterval(reload, 3000);
    return () => clearInterval(t);
  }, [sources, reload]);
  return { sources, reload };
}

export async function syncSources(keys: string[]): Promise<string[]> {
  const notes: string[] = [];
  for (const key of keys) {
    try { await api(`/sources/${key}/sync`, { method: "POST" }); }
    catch (e) { if (e instanceof ApiError && e.status !== 429) notes.push(`${key}: could not start`); }
  }
  return notes;
}

export function SyncAllButton({ sources, onDone, label = "Sync all sources" }: { sources: SourceInfo[] | null; onDone: () => void; label?: string }) {
  const [busy, setBusy] = useState(false);
  const feeds = (sources ?? []).filter((s) => s.kind === "feed" || s.job_count > 0 || s.status !== "disconnected").map((s) => s.key);
  async function run() {
    setBusy(true);
    await syncSources(feeds);
    onDone();
    setTimeout(() => { setBusy(false); onDone(); }, 1500);
  }
  return (
    <button onClick={run} disabled={busy || !sources} className="pill-lime inline-flex items-center gap-2 px-5 py-2.5 text-sm font-medium disabled:opacity-50">
      <RefreshCw size={14} className={busy ? "animate-spin" : ""} /> {busy ? "Starting…" : label}
    </button>
  );
}
