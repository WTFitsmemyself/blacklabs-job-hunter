"""Deterministic matching: hard requirements (gates) and quick sub-scores. These need no AI and run on every job."""
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.matching.countries import (SANCTIONED, canon, countries_in, region_words_in, regions_of_countries)

VERSION = "m3-1"
LEVELS = ["Junior", "Mid-level", "Senior", "Lead", "Staff", "Principal"]
WEIGHTS = {"skills": 0.35, "experience": 0.15, "seniority": 0.15, "industry": 0.15, "remote": 0.20}
STOP = {"and", "the", "of", "for", "to", "in", "a", "an", "with", "at", "remote", "lead", "senior", "sr", "junior", "jr", "staff", "principal",
        "mid", "level", "head", "ii", "iii", "i"}


@dataclass
class Ctx:
    terms: list[str]
    targets: list[str]
    years: float | None
    prefs: dict
    user_countries: set[str]
    user_regions: set[str]
    industries: list[str]


@dataclass
class RuleResult:
    score: int
    sub: dict[str, int]
    gate: str | None = None
    notes: list[str] = field(default_factory=list)


def toks(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9+#]+", s.lower().replace("ux/ui", "ux ui").replace("ui/ux", "ui ux")) if len(t) > 1 and t not in STOP}


def has_term(term: str, text: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def years_of_experience(experience: list[dict]) -> float | None:
    years = []
    for e in experience:
        m = re.search(r"\b(19|20)\d{2}\b", e.get("start") or "")
        if m:
            years.append(int(m.group(0)))
    if not years:
        return None
    return round(max(0.0, datetime.now(timezone.utc).year - min(years)), 1)


def build_ctx(profile: dict, prefs: dict) -> Ctx:
    terms = []
    for s in profile.get("skills", []):
        n = (s.get("name") or "").strip().lower()
        if n and n not in terms:
            terms.append(n)
    targets = list(prefs.get("titles") or [])
    if profile.get("headline"):
        targets.append(profile["headline"])
    targets += [e.get("title", "") for e in (profile.get("experience") or [])[:3] if e.get("title")]
    countries = {canon(c) for c in prefs.get("work_countries") or [] if c.strip()}
    return Ctx(terms=terms, targets=targets, years=years_of_experience(profile.get("experience") or []), prefs=prefs,
               user_countries=countries, user_regions=regions_of_countries(countries),
               industries=[i.strip().lower() for i in prefs.get("industries") or [] if i.strip()])


def eligibility(loc: str | None, regions: list[str], ctx: Ctx) -> tuple[str, str | None]:
    """Returns (status, note). status: ok, unknown, no."""
    if "Worldwide" in regions:
        return "ok", None
    if not ctx.user_countries:
        return "unknown", "Add the countries you can work from in your profile to check eligibility."
    if not loc:
        return "unknown", "The posting does not say where it is open. Confirm before applying."
    mentioned, words = countries_in(loc), region_words_in(loc)
    if mentioned & ctx.user_countries or words & ctx.user_regions:
        return "ok", None
    if mentioned or words:
        where = ", ".join(sorted(c.title() for c in mentioned)) or ", ".join(sorted(words))
        return "no", f"Open only to {where}"
    return "unknown", "The posting does not say where it is open. Confirm before applying."


def gate(job, ctx: Ctx) -> tuple[str | None, str, str | None]:
    """Returns (reason if rejected, eligibility status, eligibility note)."""
    loc = job.location_raw or ""
    excluded = {canon(c) for c in ctx.prefs.get("excluded_countries") or [] if c.strip()}
    hit = countries_in(loc) & excluded
    if hit:
        return f"Location includes {', '.join(sorted(c.title() for c in hit))}, which you excluded", "no", None
    status, note = eligibility(loc, job.remote_regions or [], ctx)
    if status == "no":
        return f"{note}, and you cannot work from there", status, note
    floor, cur = ctx.prefs.get("salary_min"), ctx.prefs.get("salary_currency")
    top = job.salary_max or job.salary_min
    if floor and top and job.salary_currency and job.salary_currency == cur and top < floor:
        return f"Pay tops out at {top:,} {cur}, below your minimum of {floor:,}", status, note
    types = ctx.prefs.get("employment_types") or []
    if types and job.employment_type and job.employment_type not in types:
        return f"Employment type is {job.employment_type}, not one you want", status, note
    wanted = [l for l in ctx.prefs.get("seniority") or [] if l in LEVELS]
    if wanted and job.seniority in LEVELS:
        dist = min(abs(LEVELS.index(job.seniority) - LEVELS.index(w)) for w in wanted)
        if dist >= 2:
            return f"{job.seniority} level, you are looking for {', '.join(wanted)}", status, note
    return None, status, note


def skills_score(job, ctx: Ctx) -> tuple[int, int]:
    text = f"{job.title} {' '.join(job.tags or [])} {job.description or ''}".lower()
    credit = 0.0
    for t in ctx.terms:
        if has_term(t, text):
            credit += 1
        elif len(t.split()) >= 3:
            parts = toks(t)
            if parts and len(parts & toks(text)) / len(parts) >= 0.75:
                credit += 0.7
    overlap = min(100.0, 100 * credit / min(max(len(ctx.terms), 1), 8)) if ctx.terms else 0.0
    jt = toks(job.title)
    title = 0.0
    for tgt in ctx.targets:
        tt = toks(tgt)
        if tt and jt:
            title = max(title, len(jt & tt) / min(len(jt), len(tt)))
    return round(0.6 * overlap + 0.4 * 100 * title), round(100 * title)


def experience_score(job, ctx: Ctx) -> int:
    need = None
    for m in re.finditer(r"(\d{1,2})\s*\+?\s*(?:to|-)?\s*(?:\d{1,2})?\s*\+?\s*years?", job.description or "", re.I):
        ctx_text = (job.description or "")[max(0, m.start() - 60): m.end() + 60].lower()
        if "experience" in ctx_text and int(m.group(1)) <= 15:
            need = max(need or 0, int(m.group(1)))
    if need is None or ctx.years is None:
        return 70
    return 100 if ctx.years >= need else max(20, round(100 - 15 * (need - ctx.years)))


def seniority_score(job, ctx: Ctx) -> int:
    wanted = [l for l in ctx.prefs.get("seniority") or [] if l in LEVELS]
    if not wanted or job.seniority not in LEVELS:
        return 70
    dist = min(abs(LEVELS.index(job.seniority) - LEVELS.index(w)) for w in wanted)
    return 100 if dist == 0 else 55 if dist == 1 else 20


def industry_score(job, ctx: Ctx) -> int:
    if not ctx.industries:
        return 60
    head = f"{job.title} {job.company_name} {' '.join(job.tags or [])}".lower()
    if any(has_term(i, head) for i in ctx.industries):
        return 100
    if any(has_term(i, (job.description or "").lower()) for i in ctx.industries):
        return 85
    return 35


def overall(sub: dict[str, int]) -> int:
    return round(sum(WEIGHTS[k] * sub[k] for k in WEIGHTS))


def score_job(job, ctx: Ctx) -> RuleResult:
    reason, status, note = gate(job, ctx)
    notes = [note] if note and status != "no" else []
    remote = {"ok": 100 if "Worldwide" in (job.remote_regions or []) else 90, "unknown": 60}.get(status, 0)
    if ctx.user_countries & SANCTIONED and re.search(r"\b(sanction|ofac|embargo|export control)", job.description or "", re.I):
        notes.append("Mentions sanctions or export restrictions. Check whether the company can hire in your country.")
        remote = min(remote, 50)
    skills, _ = skills_score(job, ctx)
    sub = {"skills": skills, "experience": experience_score(job, ctx), "seniority": seniority_score(job, ctx),
           "industry": industry_score(job, ctx), "remote": remote}
    return RuleResult(score=0 if reason else overall(sub), sub=sub, gate=reason, notes=notes)
