"""AI review of one job against the candidate. The model sees the job text and a trimmed profile (no name or contact details).
Evidence quotes must appear in the job text, otherwise they are dropped."""
import re

from app import llm
from app.matching.rules import WEIGHTS

SYSTEM = (
    "You compare one job posting with one candidate. Judge only from the text given. Do not assume skills the candidate "
    "does not list. Reply with one JSON object and nothing else."
)
SCHEMA = """{"skills": 0-100, "experience": 0-100, "seniority": 0-100, "industry": 0-100,
 "summary": "one or two plain sentences on why this job does or does not fit",
 "strengths": [{"point": "short", "evidence": "words copied exactly from the job text"}],
 "gaps": [{"point": "short", "evidence": "words copied exactly from the job text, or empty"}]}
At most 3 strengths and 3 gaps."""


def candidate_text(profile: dict, prefs: dict, years: float | None) -> str:
    skills = ", ".join(s["name"] for s in profile.get("skills", [])[:30])
    exp = "\n".join(
        f"- {e.get('title')} at {e.get('company')} ({e.get('start') or '?'} to {e.get('end') or '?'}): " + " ".join((e.get("bullets") or [])[:2])
        for e in (profile.get("experience") or [])[:5])
    return (f"Headline: {profile.get('headline') or ''}\nAbout {years if years is not None else 'unknown'} years of experience\n"
            f"Skills and tools: {skills}\nRecent roles:\n{exp}\n"
            f"Wants: titles {prefs.get('titles') or 'any'}; seniority {prefs.get('seniority') or 'any'}; industries {prefs.get('industries') or 'any'}")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip()


def clean_items(items, job_text: str) -> list[dict]:
    out = []
    for it in (items or [])[:3]:
        if not isinstance(it, dict) or not str(it.get("point", "")).strip():
            continue
        ev = str(it.get("evidence") or "").strip()
        out.append({"point": str(it["point"]).strip()[:200], "evidence": ev[:200] if ev and norm(ev) in job_text else None})
    return out


async def judge(job, profile: dict, prefs: dict, years: float | None) -> dict:
    desc = (job.description or "")[:6000]
    user = (f"Candidate:\n{candidate_text(profile, prefs, years)}\n\nJob:\nTitle: {job.title}\nCompany: {job.company_name}\n"
            f"Location: {job.location_raw or 'not stated'}\nLevel: {job.seniority or 'not stated'}\n\n{desc}\n\nSchema:\n{SCHEMA}")
    raw = await llm.chat_json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], attempts=2)
    subs = {}
    for k in ("skills", "experience", "seniority", "industry"):
        try:
            subs[k] = max(0, min(100, int(round(float(raw[k])))))
        except (KeyError, TypeError, ValueError):
            raise llm.LLMBadOutput(f"Missing score for {k}")
    text = norm(f"{job.title} {desc}")
    return {"sub": subs, "summary": str(raw.get("summary") or "")[:400], "strengths": clean_items(raw.get("strengths"), text),
            "gaps": clean_items(raw.get("gaps"), text)}
