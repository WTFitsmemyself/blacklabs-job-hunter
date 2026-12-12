import { MatchGauge, matchLabel } from "@/components/ui/MatchGauge";
import type { Match } from "@/lib/api";

const ROWS: [keyof Match, string][] = [
  ["skills", "Skills"], ["experience", "Experience"], ["seniority", "Seniority"], ["industry", "Industry"], ["remote", "Remote eligibility"],
];

export function MatchBreakdown({ match }: { match: Match | null }) {
  if (!match) {
    return <p className="mt-8 rounded-2xl border border-line p-4 text-sm text-muted">This job has not been scored yet. Scoring needs your profile and runs after each sync.</p>;
  }
  return (
    <section aria-label="Match breakdown" className="mt-8 rounded-3xl border border-line p-5">
      <div className="flex items-center gap-5">
        <MatchGauge size={96} value={match.gate_failed ? null : match.score} label={match.gate_failed ? "Not a fit" : matchLabel(match.score)} />
        <div>
          <p className="text-sm font-medium">{match.method === "ai" ? "AI-reviewed" : "Quick score from your profile"}</p>
          {match.gate_failed ? <p className="mt-1 text-sm text-muted">Ruled out: {match.gate_failed}.</p>
            : match.summary ? <p className="mt-1 text-sm text-muted">{match.summary}</p>
            : <p className="mt-1 text-sm text-muted">Based on keyword overlap with your skills and your preferences. An AI review adds the reasoning.</p>}
        </div>
      </div>
      <dl className="mt-5 space-y-3">
        {ROWS.map(([k, label]) => (
          <div key={k}>
            <div className="flex justify-between text-xs"><dt>{label}</dt><dd className="tnum text-muted">{match[k] as number}%</dd></div>
            <div className="mt-1 h-1.5 rounded-full bg-white/10"><div className="h-1.5 rounded-full bg-lime" style={{ width: `${match[k] as number}%` }} /></div>
          </div>
        ))}
      </dl>
      {[["Why it fits", match.strengths], ["Gaps", match.gaps]].map(([title, items]) => (items as Match["strengths"]).length > 0 && (
        <div key={title as string} className="mt-5">
          <h3 className="text-sm font-medium">{title as string}</h3>
          <ul className="mt-2 space-y-2 text-sm">
            {(items as Match["strengths"]).map((it, i) => (
              <li key={i}>{it.point}{it.evidence && <span className="block text-xs italic text-muted">&ldquo;{it.evidence}&rdquo;</span>}</li>
            ))}
          </ul>
        </div>
      ))}
      {match.notes.length > 0 && (
        <ul className="mt-5 space-y-1 text-xs text-amber-400">{match.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
      )}
    </section>
  );
}
