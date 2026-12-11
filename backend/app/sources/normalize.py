"""Rule-based normalization. Nothing here guesses: when a field cannot be read with confidence it stays empty."""
import hashlib
import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


@dataclass
class NormalizedJob:
    source: str
    external_id: str
    title: str
    company_name: str
    url: str
    apply_url: str | None = None
    company_logo: str | None = None
    description: str = ""
    location_raw: str | None = None
    remote_type: str = "unknown"
    remote_regions: list[str] = field(default_factory=list)
    employment_type: str | None = None
    seniority: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    tags: list[str] = field(default_factory=list)
    posted_at: datetime | None = None
    board: str | None = None


def html_to_text(raw: str | None) -> str:
    if not raw:
        return ""
    s = raw
    if "&lt;" in s and "<" not in s:  # Greenhouse sends escaped HTML
        s = html.unescape(s)
    s = re.sub(r"(?is)<(script|style).*?</\1>", "", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h[1-6]>|</tr>|</ul>|</ol>", "\n", s)
    s = re.sub(r"(?i)<li[^>]*>", "\n• ", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v\u00a0]+", " ", s)
    s = re.sub(r"\n[ ]+", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def parse_dt(value) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            v = float(value)
            return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, tz=timezone.utc)
        s = str(value).strip()
        if s.isdigit():
            return parse_dt(int(s))
        if re.match(r"^\d{4}-\d{2}-\d{2}", s):
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        else:
            d = parsedate_to_datetime(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


_REGION_PATTERNS: list[tuple[str, str]] = [
    ("Worldwide", r"\b(worldwide|world[- ]wide|anywhere|global(ly)?|any location|everywhere)\b"),
    ("Europe", r"\b(europe|european|eu|emea|uk|united kingdom|germany|france|spain|portugal|netherlands|poland|ireland|italy|sweden|switzerland|austria|belgium|denmark|norway|finland)\b"),
    ("North America", r"\b(north america|americas|usa|u\.s\.a?\.?|us|united states|canada)\b"),
    ("Latin America", r"\b(latam|latin america|americas|brazil|mexico|argentina|colombia)\b"),
    ("Middle East", r"\b(middle east|mena|uae|dubai|saudi arabia|qatar)\b|\bemea\b"),
    ("Asia", r"\b(asia|apac|india|japan|singapore|philippines|vietnam)\b"),
    ("Africa", r"\b(africa|emea)\b"),
    ("Oceania", r"\b(oceania|australia|new zealand|anz)\b"),
]


def detect_regions(text: str | None) -> list[str]:
    if not text:
        return []
    low = text.lower()
    out = [name for name, pat in _REGION_PATTERNS if re.search(pat, low)]
    return out


def detect_seniority(title: str) -> str | None:
    t = title.lower()
    if re.search(r"\b(intern|internship|trainee|working student)\b", t):
        return "Junior"
    if re.search(r"\b(junior|jr\.?|entry[- ]level|associate)\b", t):
        return "Junior"
    if re.search(r"\b(principal)\b", t):
        return "Principal"
    if re.search(r"\b(staff)\b", t):
        return "Staff"
    if re.search(r"\b(lead|head of|director|vp|manager)\b", t):
        return "Lead"
    if re.search(r"\b(senior|sr\.?)\b", t):
        return "Senior"
    if re.search(r"\b(mid|mid-level|middle|intermediate)\b", t):
        return "Mid-level"
    return None


def norm_employment(text: str | None) -> str | None:
    if not text:
        return None
    t = re.sub(r"[^a-z]", "", text.lower())
    if "parttime" in t:
        return "Part-time"
    if "fulltime" in t:
        return "Full-time"
    if "intern" in t:
        return "Internship"
    if "freelance" in t:
        return "Freelance"
    if "contract" in t:
        return "Contract"
    return None


_CUR = {"$": "USD", "€": "EUR", "£": "GBP"}


def parse_salary_text(text: str | None) -> tuple[int | None, int | None, str | None]:
    """Yearly salary only. Hourly or unclear text returns nothing rather than a guess."""
    if not text:
        return None, None, None
    low = text.lower()
    if re.search(r"/\s*h(ou)?r|per hour|hourly|/\s*day|per day|/\s*month|per month", low):
        return None, None, None
    nums = []
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?", text):
        v = float(m.group(1).replace(",", ""))
        if m.group(2):
            v *= 1000
        nums.append(int(v))
    nums = [n for n in nums if 10_000 <= n <= 1_000_000][:2]
    if not nums:
        return None, None, None
    cur = next((c for sym, c in _CUR.items() if sym in text), None)
    if not cur:
        m = re.search(r"\b(USD|EUR|GBP|CAD|AUD|CHF)\b", text.upper())
        cur = m.group(1) if m else None
    return min(nums), max(nums), cur


def canonical_hash(company: str, title: str) -> str:
    norm = lambda s: re.sub(r"[^a-z0-9]+", "", re.sub(r"\b(remote|hybrid)\b", "", s.lower()))  # noqa: E731
    return hashlib.sha1(f"{norm(company)}|{norm(title)}".encode()).hexdigest()


def remote_type_from(text: str | None, default: str = "unknown") -> str:
    if not text:
        return default
    low = text.lower()
    if "hybrid" in low:
        return "hybrid"
    if "remote" in low or "anywhere" in low or "worldwide" in low:
        return "remote"
    if re.search(r"on[- ]?site|in[- ]office|office", low):
        return "onsite"
    return default
