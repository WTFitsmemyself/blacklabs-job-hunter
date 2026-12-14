"use client";
import { useEffect, useState } from "react";
import { api, apiBase, apiJson } from "@/lib/api";
import type { SendStatus } from "@/lib/api";

export function SendingCard({ onChanged }: { onChanged: () => void }) {
  const [s, setS] = useState<SendStatus | null>(null);
  const [enabled, setEnabled] = useState(false), [cap, setCap] = useState(10), [delay, setDelay] = useState(60), [days, setDays] = useState(7);
  const [note, setNote] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  useEffect(() => {
    api<SendStatus>("/send/status").then((x) => { setS(x); setEnabled(x.enabled); setCap(x.daily_cap); setDelay(x.delay_seconds); setDays(x.follow_up_days); }).catch(() => {});
    const g = new URLSearchParams(window.location.search).get("gmail");
    if (g) setBanner(g === "connected" ? "Gmail connected." : g === "incomplete" ? "Google did not grant sending access. Allow it on the consent screen and try again." : "Gmail was not connected.");
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    try { setS(await apiJson<SendStatus>("/send/settings", "PUT", { sending_enabled: enabled, daily_send_cap: cap, send_delay_seconds: delay, follow_up_days: days })); setNote("Saved"); onChanged(); }
    catch { setNote("Could not save"); }
  }
  async function disconnect() {
    if (!confirm("Disconnect Gmail? Sending stops until you connect again.")) return;
    await api("/gmail/disconnect", { method: "POST" });
    setS(await api<SendStatus>("/send/status")); onChanged();
  }
  const num = "w-24 rounded-full border border-line bg-transparent px-4 py-2 text-sm focus:border-lime focus:outline-none";
  return (
    <section>
      <h2 className="mb-3 text-lg font-light">Sending applications</h2>
      <div className="dock-card space-y-6 p-6">
        {banner && <p role="status" className="text-sm">{banner}</p>}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p>Gmail</p>
            <p className="text-xs text-muted">{s?.gmail_connected ? `Connected as ${s.gmail_email}. Only permission to send is requested.` : "Not connected. Applications are sent from your own Gmail account."}</p>
          </div>
          {s?.gmail_connected
            ? <button onClick={disconnect} className="pill px-5 py-2.5 text-sm">Disconnect</button>
            : <a href={`${apiBase}/api/v1/gmail/connect`} className="pill-lime px-5 py-2.5 text-sm font-medium">Connect Gmail</a>}
        </div>
        {s?.gmail_connected && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
            <div>
              <p>Reply detection</p>
              <p className="max-w-xl text-xs text-muted">{s.replies_enabled
                ? "On. Checks your sent threads for replies every hour, from message headers and Gmail's short preview. It cannot read the text of your emails."
                : "Off. Turning it on shows when a recruiter replied and moves the application to Responded. Google will ask for a separate, read-only permission for headers. It cannot read the text of your emails."}</p>
            </div>
            <a href={`${apiBase}/api/v1/gmail/connect${s.replies_enabled ? "" : "?replies=true"}`} className="pill px-5 py-2.5 text-sm">{s.replies_enabled ? "Turn off" : "Turn on"}</a>
          </div>
        )}
        <form onSubmit={save} className="space-y-4 border-t border-line pt-5">
          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} className="mt-1 accent-[var(--lime)]" />
            <span>Allow sending<span className="block text-xs text-muted">Off by default. Even when on, each email needs your approval and a final confirmation.</span></span>
          </label>
          <div className="flex flex-wrap gap-6 text-sm">
            <label>Daily limit<input type="number" min={1} max={50} value={cap} onChange={(e) => setCap(Math.max(1, Math.min(50, Number(e.target.value) || 1)))} className={`${num} ml-3`} /></label>
            <label>Follow up after (days)<input type="number" min={1} max={60} value={days} onChange={(e) => setDays(Math.max(1, Math.min(60, Number(e.target.value) || 1)))} className={`${num} ml-3`} /></label>
            <label>Seconds between sends<input type="number" min={0} max={3600} value={delay} onChange={(e) => setDelay(Math.max(0, Math.min(3600, Number(e.target.value) || 0)))} className={`${num} ml-3`} /></label>
          </div>
          <p className="text-xs text-muted">{s ? `Today: ${s.sent_today} sent, ${s.remaining} left. The count resets at midnight UTC.` : ""}</p>
          <div className="flex items-center gap-4"><button className="pill-lime px-5 py-2.5 text-sm font-medium">Save</button><span role="status" className="text-sm text-muted">{note}</span></div>
        </form>
      </div>
    </section>
  );
}
