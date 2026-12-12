"""Tailored CV: reorders and selects what is already in your profile. It never adds employers, skills or numbers."""
import json
import re
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer
import reportlab
from xml.sax.saxutils import escape

from app import llm
from app.matching.rules import toks

FONT_DIR = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Body", str(FONT_DIR / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("Body-Bold", str(FONT_DIR / "VeraBd.ttf")))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold")

SYSTEM = (
    "You tailor a candidate's CV to one job by choosing and ordering content that already exists. Never add skills, employers, "
    "dates or numbers. Reply with one JSON object and nothing else."
)
SCHEMA = """{"skills_first": ["up to 12 skill names copied exactly from the candidate list, most relevant first"],
 "experience": [{"index": 0, "bullets": [0, 2, 1]}],
 "summary": "two or three sentences that use only facts from the profile, or empty to keep the original"}
Include every role index. In bullets, list the indexes to keep in the order to show (at most 4 per role, 2 for older roles)."""


def numbers_in(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", text))


def profile_text(profile: dict) -> str:
    return json.dumps(profile, ensure_ascii=False)


def rules_selection(profile: dict, job) -> dict:
    """No AI needed: put skills the job mentions first and keep the bullets that overlap with the posting most."""
    jt = toks(f"{job.title} {' '.join(job.tags or [])} {job.description or ''}")
    skills = [s["name"] for s in profile.get("skills", [])]
    skills_first = sorted(skills, key=lambda n: -len(toks(n) & jt))[:12]
    exp = []
    for i, e in enumerate(profile.get("experience", [])):
        bullets = e.get("bullets") or []
        order = sorted(range(len(bullets)), key=lambda b: (-len(toks(bullets[b]) & jt), b))[: 4 if i < 3 else 2]
        exp.append({"index": i, "bullets": order})
    return {"skills_first": skills_first, "experience": exp, "summary": "", "method": "rules"}


async def ai_selection(profile: dict, job) -> dict:
    slim = {"headline": profile.get("headline"), "summary": profile.get("summary"),
            "skills": [s["name"] for s in profile.get("skills", [])],
            "experience": [{"index": i, "title": e.get("title"), "company": e.get("company"), "bullets": [{"i": b, "text": t} for b, t in enumerate(e.get("bullets") or [])]}
                           for i, e in enumerate(profile.get("experience", []))]}
    user = f"Candidate:\n{json.dumps(slim, ensure_ascii=False)}\n\nJob: {job.title} at {job.company_name}\n{(job.description or '')[:5000]}\n\nSchema:\n{SCHEMA}"
    raw = await llm.chat_json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], attempts=2)
    return validate_selection(raw, profile)


def validate_selection(raw: dict, profile: dict) -> dict:
    """Throws away anything that is not already in the profile."""
    known = {s["name"].lower(): s["name"] for s in profile.get("skills", [])}
    skills_first = []
    for n in raw.get("skills_first") or []:
        k = str(n).strip().lower()
        if k in known and known[k] not in skills_first:
            skills_first.append(known[k])
    exp_in = {e["index"]: e for e in raw.get("experience") or [] if isinstance(e, dict) and isinstance(e.get("index"), int)}
    exp = []
    for i, e in enumerate(profile.get("experience", [])):
        n = len(e.get("bullets") or [])
        chosen = [b for b in (exp_in.get(i, {}).get("bullets") or []) if isinstance(b, int) and 0 <= b < n]
        chosen = list(dict.fromkeys(chosen))[:4]
        exp.append({"index": i, "bullets": chosen if chosen else list(range(min(n, 3)))})
    summary = str(raw.get("summary") or "").strip()
    if summary and not numbers_in(summary) <= numbers_in(profile_text(profile)):
        summary = ""  # an invented figure: keep the original summary instead
    return {"skills_first": skills_first[:12], "experience": exp, "summary": summary[:600], "method": "ai"}


def build_content(profile: dict, sel: dict) -> tuple[dict, dict]:
    skills_all = [s["name"] for s in profile.get("skills", [])]
    first = sel["skills_first"]
    ordered = first + [s for s in skills_all if s not in first]
    exp, dropped = [], 0
    for item in sel["experience"]:
        e = profile["experience"][item["index"]]
        bullets = e.get("bullets") or []
        keep = [bullets[b] for b in item["bullets"]]
        dropped += len(bullets) - len(keep)
        exp.append({**e, "bullets": keep})
    content = {
        "full_name": profile.get("full_name"), "headline": profile.get("headline"), "email": profile.get("email"), "phone": profile.get("phone"),
        "location": profile.get("location"), "linkedin_url": profile.get("linkedin_url"), "portfolio_url": profile.get("portfolio_url"),
        "summary": sel["summary"] or profile.get("summary"), "skills": ordered, "experience": exp,
        "education": profile.get("education", []), "certifications": profile.get("certifications", []),
        "languages": profile.get("languages", []), "portfolio": profile.get("portfolio", [])[:6],
    }
    changes = {"method": sel["method"], "skills_moved_up": len(first), "bullets_left_out": dropped, "summary_rewritten": bool(sel["summary"])}
    return content, changes


async def tailor(profile: dict, job) -> tuple[dict, dict]:
    try:
        sel = await ai_selection(profile, job)
    except (llm.LLMUnavailable, llm.LLMBadOutput):
        sel = rules_selection(profile, job)
    return build_content(profile, sel)


def render_pdf(content: dict, path: Path) -> None:
    """Single column, real text, standard headings: friendly to applicant tracking systems."""
    base = ParagraphStyle("b", fontName="Body", fontSize=9.2, leading=12.6)
    h = ParagraphStyle("h", parent=base, fontName="Body-Bold", fontSize=10, spaceBefore=9, spaceAfter=3)
    name = ParagraphStyle("n", parent=base, fontName="Body-Bold", fontSize=18, leading=22)
    small = ParagraphStyle("s", parent=base, fontSize=8.6, textColor="#444444")
    e = lambda t: escape(str(t or ""))  # noqa: E731
    link = lambda u, label=None: f'<link href="{escape(u, {chr(34): "&quot;"})}" color="#1a4f9c">{e(label or u)}</link>'  # noqa: E731
    story = [Paragraph(e(content.get("full_name")), name)]
    if content.get("headline"):
        story.append(Paragraph(e(content["headline"]), base))
    parts = [e(content.get(k)) for k in ("location", "phone", "email") if content.get(k)]
    for k, label in (("linkedin_url", "LinkedIn"), ("portfolio_url", "Portfolio")):
        if content.get(k):
            parts.append(link(content[k], content[k].replace("https://", "").replace("http://", "").rstrip("/")))
    story.append(Paragraph(" | ".join(parts), small))
    if content.get("summary"):
        story += [Paragraph("PROFILE", h), Paragraph(e(content["summary"]), base)]
    if content.get("skills"):
        story += [Paragraph("SKILLS", h), Paragraph(e(" | ".join(content["skills"])), base)]
    if content.get("experience"):
        story.append(Paragraph("EXPERIENCE", h))
        for x in content["experience"]:
            dates = " - ".join(d for d in (x.get("start"), x.get("end")) if d)
            story.append(Paragraph(f"<b>{e(x.get('title'))}</b>, {e(x.get('company'))}" + (f" ({e(dates)})" if dates else ""), base))
            if x.get("bullets"):
                story.append(ListFlowable([ListItem(Paragraph(e(b), base), leftIndent=10) for b in x["bullets"]], bulletType="bullet", start="-", leftIndent=10, bulletFontName="Body"))
            story.append(Spacer(1, 3))
    if content.get("education"):
        story.append(Paragraph("EDUCATION", h))
        for x in content["education"]:
            story.append(Paragraph(e(", ".join(v for v in (x.get("degree"), x.get("school"), x.get("year")) if v)), base))
    if content.get("certifications"):
        story += [Paragraph("CERTIFICATIONS", h), Paragraph(e(" | ".join(", ".join(v for v in (c.get("name"), c.get("issuer")) if v) for c in content["certifications"])), base)]
    if content.get("languages"):
        story += [Paragraph("LANGUAGES", h), Paragraph(e(" | ".join(" ".join(v for v in (l.get("name"), f"({l['level']})" if l.get("level") else None) if v) for l in content["languages"])), base)]
    if content.get("portfolio"):
        story.append(Paragraph("SELECTED WORK", h))
        for p in content["portfolio"]:
            story.append(Paragraph(e(p.get("title")) + (f": {link(p['url'])}" if p.get("url") else ""), base))
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=14 * mm,
                      title=f"{content.get('full_name') or 'CV'} - CV", author=content.get("full_name") or "").build(story)
