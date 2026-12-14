import json
import re

from app import llm
from app.matching.rules import years_of_experience

SYSTEM = (
    "You write a short, human, specific job application email for the candidate. Use only facts that appear in the candidate "
    "profile or the job posting. Do not invent numbers, employers, skills or claims. Avoid stock phrases like 'I am writing to "
    "express my interest'. Plain text only: no markdown, no emojis, no placeholders. 90 to 140 words. Name the role and the "
    "company, give one or two concrete reasons you fit, say the CV is attached, include the portfolio link if given, and sign "
    "with the candidate's name. Reply with one JSON object: {\"subject\": \"...\", \"body\": \"...\"}."
)


def shingles(text: str, n: int = 3) -> set[tuple]:
    w = re.findall(r"[a-z0-9']+", text.lower())
    return {tuple(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def similarity(a: str, b: str) -> float:
    sa, sb = shingles(a), shingles(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def years(profile: dict) -> int | None:
    y = years_of_experience(profile.get("experience") or [])
    return int(y) if y is not None else None


def portfolio_link(profile: dict) -> str | None:
    return profile.get("portfolio_url") or next((p["url"] for p in profile.get("portfolio", []) if p.get("url")), None)


def template(profile: dict, job, contact_name: str | None) -> dict:
    """Plain factual fallback used when no AI answer is available. It is labelled as a template in the app."""
    y = years(profile)
    me = profile.get("full_name") or ""
    who = f"Hello {contact_name}," if contact_name else "Hello,"
    intro = f"I'm applying for the {job.title} role at {job.company_name}. I work as a {profile.get('headline') or 'designer'}" + (f" and have about {y} years of experience." if y else ".")
    link = portfolio_link(profile)
    body = f"{who}\n\n{intro} My CV is attached" + (f", and my portfolio is at {link}." if link else ".") + f"\n\nThank you for your time.\n{me}"
    return {"subject": f"{job.title} application - {me}".strip(" -"), "body": body}


def problems(out: dict, profile: dict, job, extra_text: str) -> list[str]:
    body, subject = str(out.get("body") or ""), str(out.get("subject") or "")
    bad = []
    if not subject.strip() or not body.strip():
        return ["empty subject or body"]
    if job.company_name.lower() not in (subject + body).lower():
        bad.append("does not name the company")
    if "attach" not in body.lower():
        bad.append("does not say the CV is attached")
    if re.search(r"[\[\{<][^\]\}>]{0,30}[\]\}>]", body):
        bad.append("contains a placeholder")
    if len(body.split()) > 190:
        bad.append("too long")
    allowed = set(re.findall(r"\d+(?:[.,]\d+)?", json.dumps(profile) + (job.description or "") + job.title + extra_text))
    if not set(re.findall(r"\d+(?:[.,]\d+)?", body)) <= allowed:
        bad.append("uses a number that is not in the profile or the posting")
    name = profile.get("full_name")
    if name and name.split()[0].lower() not in body.lower():
        bad.append("is not signed with the candidate's name")
    return bad


async def generate(profile: dict, job, contact_name: str | None, strengths: list[str], tailored: dict, previous: list[str]) -> tuple[dict, str]:
    """Returns (email, generated_by). generated_by is 'ai' or 'template'."""
    bullets = [b for x in tailored.get("experience", [])[:2] for b in x.get("bullets", [])[:2]]
    facts = (f"Name: {profile.get('full_name')}\nHeadline: {profile.get('headline')}\nAbout {years(profile)} years of experience\n"
             f"Top skills: {', '.join(tailored.get('skills', [])[:10])}\nRecent achievements: {' | '.join(bullets)}\nPortfolio: {portfolio_link(profile) or 'none'}")
    ctx = (f"Candidate facts:\n{facts}\n\nJob: {job.title} at {job.company_name}\nLocation: {job.location_raw or 'not stated'}\n"
           f"Greet: {contact_name or 'no name known, start with Hello,'}\nWhy it fits (from review): {'; '.join(strengths) or 'not available'}\n\n"
           f"Posting:\n{(job.description or '')[:3500]}")
    if previous:
        ctx += "\n\nDo not start like these earlier emails:\n" + "\n".join(f"- {p[:90]}" for p in previous[:5])
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": ctx}]
    try:
        for attempt in range(2):
            out = await llm.chat_json(messages, attempts=2)
            bad = problems(out, profile, job, facts)
            if not bad and all(similarity(out["body"], p) < 0.5 for p in previous):
                return {"subject": str(out["subject"]).strip()[:200], "body": str(out["body"]).strip()}, "ai"
            hint = "; ".join(bad) or "too similar to an earlier email: change the opening and structure"
            messages = messages + [{"role": "assistant", "content": json.dumps(out)}, {"role": "user", "content": f"Fix this and reply with JSON only: {hint}."}]
    except (llm.LLMUnavailable, llm.LLMBadOutput):
        pass
    return template(profile, job, contact_name), "template"


def followup_template(profile: dict, job, contact_name: str | None, sent_on: str) -> dict:
    me = profile.get("full_name") or ""
    who = f"Hello {contact_name}," if contact_name else "Hello,"
    body = (f"{who}\n\nI wanted to follow up on my application for the {job.title} role at {job.company_name}, which I sent on {sent_on}. "
            f"I'm still very interested and happy to share anything else that would help.\n\nThank you,\n{me}")
    return {"body": body}


async def generate_followup(profile: dict, job, contact_name: str | None, sent_on: str, n: int, original_body: str) -> tuple[dict, str]:
    ctx = (f"Candidate: {profile.get('full_name')}, {profile.get('headline')}\nJob: {job.title} at {job.company_name}\n"
           f"The application email was sent on {sent_on} and has had no reply. This is follow-up number {n}.\n"
           f"Greet: {contact_name or 'no name known, start with Hello,'}\n\nOriginal email:\n{original_body[:1500]}")
    system = ("You write a short, polite, human follow-up to an unanswered job application. 40 to 80 words. Name the role. Add no new claims, "
              "numbers or requests beyond asking whether they need anything more. Plain text, no markdown, no placeholders. Sign with the "
              "candidate's name. Reply with one JSON object: {\"body\": \"...\"}.")
    try:
        out = await llm.chat_json([{"role": "system", "content": system}, {"role": "user", "content": ctx}], attempts=2)
        body = str(out.get("body") or "").strip()
        allowed = set(re.findall(r"\d+(?:[.,]\d+)?", sent_on + json.dumps(profile) + job.title))
        first = (profile.get("full_name") or "x").split()[0].lower()
        ok = (body and len(body.split()) <= 110 and (job.title.lower() in body.lower() or job.company_name.lower() in body.lower())
              and set(re.findall(r"\d+(?:[.,]\d+)?", body)) <= allowed and first in body.lower() and not re.search(r"[\[\{<][^\]\}>]{0,30}[\]\}>]", body))
        if ok:
            return {"body": body}, "ai"
    except (llm.LLMUnavailable, llm.LLMBadOutput):
        pass
    return followup_template(profile, job, contact_name, sent_on), "template"
