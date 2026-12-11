import asyncio
import re
from pathlib import Path

import fitz  # PyMuPDF
from pydantic import ValidationError

from app import llm
from app.schemas import ProfileData

SCHEMA_HINT = """{
  "full_name": string|null, "headline": string|null, "email": string|null, "phone": string|null,
  "location": string|null, "summary": string|null,
  "skills": [{"name": string, "kind": "skill" | "tool"}],
  "experience": [{"title": string, "company": string, "start": string|null, "end": string|null, "bullets": [string]}],
  "education": [{"degree": string, "school": string, "year": string|null}],
  "certifications": [{"name": string, "issuer": string|null}],
  "languages": [{"name": string, "level": string|null}]
}"""

SYSTEM = (
    "You extract structured data from a resume. Use only what the resume text states. "
    "If something is missing, use null or an empty list. Never invent employers, dates, skills or numbers. "
    "Keep bullets as written. Put software and technologies in tools and everything else in skills. "
    "Reply with one JSON object that matches the schema and nothing else."
)

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def extract_pdf(path: Path) -> tuple[str, list[tuple[str, str]]]:
    """Return (text, [(anchor_text, uri)]) from the PDF."""
    doc = fitz.open(path)
    text_parts, links = [], []
    for page in doc:
        text_parts.append(page.get_text())
        words = page.get_text("words")
        for link in page.get_links():
            uri = link.get("uri")
            if not uri:
                continue
            rect = fitz.Rect(link["from"])
            # Only words whose centre sits inside the link box, so neighbouring text is not pulled in.
            inside = [w for w in words if rect.contains(fitz.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))]
            anchor = " ".join(w[4] for w in inside)
            links.append((anchor, uri))
    doc.close()
    return "\n".join(text_parts).strip(), links


def title_for_url(text: str, url: str) -> str | None:
    """CVs often print 'Project name: https://...'. Use the words before the URL as the title."""
    for line in text.splitlines():
        if url in line:
            prefix = line.split(url)[0].rstrip(" :-–—").strip()
            if prefix:
                return prefix
    return None


def links_to_profile(links: list[tuple[str, str]], text: str = "") -> dict:
    out: dict = {"linkedin_url": None, "portfolio_url": None, "portfolio": []}
    m = re.search(r"linkedin\.com/in/[\w\-%]+", text)
    if m:
        out["linkedin_url"] = "https://www." + m.group(0)
    for anchor, uri in links:
        low = uri.lower()
        if low.startswith("mailto:"):
            continue
        if "linkedin.com" in low:
            out["linkedin_url"] = uri
        elif anchor.strip().lower() == "portfolio":
            out["portfolio_url"] = out["portfolio_url"] or uri
        elif anchor:
            title = anchor
            if anchor.lower().startswith("http"):
                title = title_for_url(text, uri) or uri.split("//")[-1].split("/")[0]
            out["portfolio"].append({"title": title, "url": uri})
    return out


async def parse_resume_file(path: Path) -> tuple[str, dict]:
    text, links = await asyncio.to_thread(extract_pdf, path)
    if len(text) < 200:
        raise ValueError("This PDF has no readable text. Scanned PDFs are not supported yet. Export a text PDF and upload again.")
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Schema:\n{SCHEMA_HINT}\n\nResume text:\n{text[:14000]}"},
    ]
    last: Exception | None = None
    for _ in range(2):
        raw = await llm.chat_json(messages)
        try:
            data = ProfileData.model_validate(
                {k: v for k, v in raw.items() if k in ProfileData.model_fields}
            ).model_dump()
            break
        except ValidationError as exc:
            last = exc
            messages = messages + [{"role": "user", "content": "That did not match the schema. Fix it and reply with JSON only."}]
    else:
        raise llm.LLMBadOutput("The model's answer did not match the expected fields") from last

    # Deterministic fields beat model guesses.
    m = EMAIL.search(text)
    if m:
        data["email"] = m.group(0)
    data.update({k: v for k, v in links_to_profile(links, text).items() if v})
    return text, data
