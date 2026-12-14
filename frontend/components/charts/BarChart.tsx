export function BarChart({ data, label, height = 140 }: { data: { label: string; value: number }[]; label: string; height?: number }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  const W = 480, pad = 22, bw = (W - pad) / data.length;
  const total = data.reduce((a, d) => a + d.value, 0);
  const step = data.length > 8 ? 2 : 1;
  return (
    <svg viewBox={`0 0 ${W} ${height + 24}`} className="w-full" role="img" aria-label={`${label}. Total ${total}.`}>
      <line x1={pad} x2={W} y1={height} y2={height} stroke="var(--line)" />
      {data.map((d, i) => {
        const h = d.value === 0 ? 0 : Math.max(3, (d.value / max) * (height - 18));
        const x = pad + i * bw + bw * 0.18;
        return (
          <g key={i}>
            <rect x={x} y={height - h} width={bw * 0.64} height={h} rx={4} fill="var(--lime)"><title>{`${d.label}: ${d.value}`}</title></rect>
            {d.value > 0 && <text x={x + bw * 0.32} y={height - h - 4} textAnchor="middle" fontSize="10" fill="var(--fg)">{d.value}</text>}
            {i % step === 0 && <text x={x + bw * 0.32} y={height + 14} textAnchor="middle" fontSize="9" fill="var(--muted)">{d.label}</text>}
          </g>
        );
      })}
    </svg>
  );
}

export function FunnelBars({ rows }: { rows: { label: string; value: number }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="space-y-3">
      {rows.map((r) => (
        <li key={r.label}>
          <div className="flex justify-between text-sm"><span>{r.label}</span><span className="tnum text-muted">{r.value.toLocaleString("en-US")}</span></div>
          <div className="mt-1 h-2 rounded-full bg-white/10"><div className="h-2 rounded-full bg-lime" style={{ width: `${Math.max(r.value ? 2 : 0, (r.value / max) * 100)}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}
