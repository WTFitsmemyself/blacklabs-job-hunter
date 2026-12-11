"""One parser per source. Parsers take already-fetched data and return NormalizedJob lists, so they can be tested
without the network. Fetch functions use only each provider's public API or feed."""
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from app.config import settings
from app.sources.normalize import (NormalizedJob, detect_regions, detect_seniority, html_to_text, norm_employment,
                                   parse_dt, parse_salary_text, remote_type_from)


class SourceError(Exception):
    pass


def client() -> httpx.AsyncClient:
    contact = f" ({settings.contact_email})" if settings.contact_email else ""
    return httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": f"BlackLabsJobHunter/0.3{contact}"})


async def get(c: httpx.AsyncClient, url: str, **kw) -> httpx.Response:
    last = "no response"
    for attempt in range(3):
        try:
            r = await c.get(url, **kw)
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        else:
            if r.status_code == 200:
                return r
            if r.status_code in (404, 401, 403, 429):
                raise SourceError(f"{url.split('/')[2]} answered {r.status_code}")
            last = f"answered {r.status_code}"
        import asyncio
        await asyncio.sleep(2 * (attempt + 1))
    raise SourceError(f"{url.split('/')[2]} {last}")


# ---------- parsers ----------

def parse_remotive(payload: dict) -> list[NormalizedJob]:
    out = []
    for j in payload.get("jobs", []):
        lo, hi, cur = parse_salary_text(j.get("salary"))
        loc = j.get("candidate_required_location")
        out.append(NormalizedJob(
            source="remotive", external_id=str(j["id"]), title=j["title"], company_name=j.get("company_name", ""),
            company_logo=j.get("company_logo"), url=j["url"], apply_url=j["url"], description=html_to_text(j.get("description")),
            location_raw=loc, remote_type="remote", remote_regions=detect_regions(loc),
            employment_type=norm_employment(j.get("job_type")), seniority=detect_seniority(j["title"]),
            salary_min=lo, salary_max=hi, salary_currency=cur, tags=list(j.get("tags") or []), posted_at=parse_dt(j.get("publication_date"))))
    return out


def parse_remoteok(payload: list) -> list[NormalizedJob]:
    out = []
    for j in payload:
        if not isinstance(j, dict) or not j.get("id") or not j.get("position"):
            continue  # first element is a legal notice
        loc = j.get("location")
        lo, hi = j.get("salary_min") or None, j.get("salary_max") or None
        out.append(NormalizedJob(
            source="remoteok", external_id=str(j["id"]), title=j["position"], company_name=j.get("company", ""),
            company_logo=j.get("company_logo") or j.get("logo"), url=j.get("url") or f"https://remoteok.com/remote-jobs/{j.get('slug', '')}",
            apply_url=j.get("apply_url") or j.get("url"), description=html_to_text(j.get("description")), location_raw=loc,
            remote_type="remote", remote_regions=detect_regions(loc), seniority=detect_seniority(j["position"]),
            salary_min=lo, salary_max=hi, salary_currency="USD" if (lo or hi) else None, tags=list(j.get("tags") or []),
            posted_at=parse_dt(j.get("epoch") or j.get("date"))))
    return out


def parse_wwr(xml_text: str) -> list[NormalizedJob]:
    root = ET.fromstring(xml_text)
    out = []
    for it in root.iter("item"):
        g = lambda tag: (it.findtext(tag) or "").strip()  # noqa: E731
        raw_title = g("title")
        company, _, title = raw_title.partition(":")
        if not title:
            company, title = "", raw_title
        link, guid = g("link"), g("guid") or g("link")
        region = g("region")
        out.append(NormalizedJob(
            source="weworkremotely", external_id=guid, title=title.strip(), company_name=company.strip(), url=link, apply_url=link,
            description=html_to_text(g("description")), location_raw=region or None, remote_type="remote",
            remote_regions=detect_regions(region), employment_type=norm_employment(g("type")),
            seniority=detect_seniority(title), tags=[t for t in [g("category"), g("skills")] if t], posted_at=parse_dt(g("pubDate"))))
    return out


def parse_workingnomads(payload: list) -> list[NormalizedJob]:
    out = []
    for j in payload:
        url = j.get("url")
        if not url or not j.get("title"):
            continue
        loc = j.get("location")
        tags = j.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        out.append(NormalizedJob(
            source="workingnomads", external_id=url, title=j["title"], company_name=j.get("company_name", ""), url=url, apply_url=url,
            description=html_to_text(j.get("description")), location_raw=loc, remote_type="remote", remote_regions=detect_regions(loc),
            seniority=detect_seniority(j["title"]), tags=tags, posted_at=parse_dt(j.get("pub_date"))))
    return out


def parse_himalayas(payload: dict) -> list[NormalizedJob]:
    out = []
    for j in payload.get("jobs", []):
        link = j.get("applicationLink") or j.get("guid")
        if not link or not j.get("title"):
            continue
        restrictions = j.get("locationRestrictions") or []
        loc = ", ".join(restrictions) if restrictions else None
        seniority_list = j.get("seniority") or []
        out.append(NormalizedJob(
            source="himalayas", external_id=str(j.get("guid") or link), title=j["title"], company_name=j.get("companyName", ""),
            company_logo=j.get("companyLogo"), url=j.get("guid") or link, apply_url=link, description=html_to_text(j.get("description") or j.get("excerpt")),
            location_raw=loc or "Worldwide", remote_type="remote", remote_regions=detect_regions(loc) if loc else ["Worldwide"],
            employment_type=norm_employment(j.get("employmentType")),
            seniority=(seniority_list[0].title() if seniority_list else detect_seniority(j["title"])),
            salary_min=j.get("minSalary") or None, salary_max=j.get("maxSalary") or None,
            salary_currency=(j.get("currency") if j.get("minSalary") or j.get("maxSalary") else None),
            tags=list(j.get("categories") or []), posted_at=parse_dt(j.get("pubDate"))))
    return out


def parse_greenhouse(payload: dict, token: str, company: str) -> list[NormalizedJob]:
    out = []
    for j in payload.get("jobs", []):
        loc = (j.get("location") or {}).get("name")
        rtype = remote_type_from(loc, "onsite")
        out.append(NormalizedJob(
            source="greenhouse", external_id=f"{token}:{j['id']}", board=token, title=j["title"], company_name=company,
            url=j["absolute_url"], apply_url=j["absolute_url"], description=html_to_text(j.get("content")), location_raw=loc,
            remote_type=rtype, remote_regions=detect_regions(loc) if rtype == "remote" else [], seniority=detect_seniority(j["title"]),
            tags=[d.get("name") for d in j.get("departments") or [] if d.get("name")], posted_at=parse_dt(j.get("first_published") or j.get("updated_at"))))
    return out


def parse_lever(payload: list, token: str, company: str) -> list[NormalizedJob]:
    out = []
    for j in payload:
        cats = j.get("categories") or {}
        loc = cats.get("location")
        wt = (j.get("workplaceType") or "").lower()
        rtype = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite"}.get(wt) or remote_type_from(loc, "unknown")
        sal = j.get("salaryRange") or {}
        yearly = (sal.get("interval") or "").lower() in ("per-year-salary", "yearly", "year")
        out.append(NormalizedJob(
            source="lever", external_id=f"{token}:{j['id']}", board=token, title=j["text"], company_name=company,
            url=j["hostedUrl"], apply_url=j.get("applyUrl") or j["hostedUrl"], description=(j.get("descriptionPlain") or html_to_text(j.get("description"))),
            location_raw=loc, remote_type=rtype, remote_regions=detect_regions(loc) if rtype == "remote" else [],
            employment_type=norm_employment(cats.get("commitment")), seniority=detect_seniority(j["text"]),
            salary_min=int(sal["min"]) if yearly and sal.get("min") else None, salary_max=int(sal["max"]) if yearly and sal.get("max") else None,
            salary_currency=sal.get("currency") if yearly else None, tags=[t for t in [cats.get("team"), cats.get("department")] if t],
            posted_at=parse_dt(j.get("createdAt"))))
    return out


def parse_ashby(payload: dict, token: str, company: str) -> list[NormalizedJob]:
    out = []
    for j in payload.get("jobs", []):
        if j.get("isListed") is False:
            continue
        loc = j.get("location")
        wt = (j.get("workplaceType") or "").lower()
        rtype = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}.get(wt) or ("remote" if j.get("isRemote") else remote_type_from(loc, "unknown"))
        lo = hi = cur = None
        for comp in (j.get("compensation") or {}).get("summaryComponents") or []:
            if comp.get("compensationType") == "Salary" and "YEAR" in str(comp.get("interval", "")).upper():
                lo, hi, cur = comp.get("minValue"), comp.get("maxValue"), comp.get("currencyCode")
        out.append(NormalizedJob(
            source="ashby", external_id=f"{token}:{j['id']}", board=token, title=j["title"], company_name=company,
            url=j.get("jobUrl") or j.get("applyUrl"), apply_url=j.get("applyUrl") or j.get("jobUrl"),
            description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")), location_raw=loc, remote_type=rtype,
            remote_regions=detect_regions(loc) if rtype == "remote" else [], employment_type=norm_employment(j.get("employmentType")),
            seniority=detect_seniority(j["title"]), salary_min=int(lo) if lo else None, salary_max=int(hi) if hi else None,
            salary_currency=cur if (lo or hi) else None, tags=[t for t in [j.get("department"), j.get("team")] if t],
            posted_at=parse_dt(j.get("publishedAt"))))
    return out


# ---------- fetchers ----------

async def fetch_remotive(c: httpx.AsyncClient) -> list[NormalizedJob]:
    jobs: dict[str, NormalizedJob] = {}
    for category in ("design", "product"):
        r = await get(c, "https://remotive.com/api/remote-jobs", params={"category": category})
        for j in parse_remotive(r.json()):
            jobs[j.external_id] = j
    return list(jobs.values())


async def fetch_remoteok(c: httpx.AsyncClient) -> list[NormalizedJob]:
    return parse_remoteok((await get(c, "https://remoteok.com/api")).json())


async def fetch_wwr(c: httpx.AsyncClient) -> list[NormalizedJob]:
    jobs: dict[str, NormalizedJob] = {}
    for feed in ("categories/remote-design-jobs.rss", "categories/remote-product-jobs.rss", "remote-jobs.rss"):
        r = await get(c, f"https://weworkremotely.com/{feed}")
        for j in parse_wwr(r.text):
            jobs[j.external_id] = j
    return list(jobs.values())


async def fetch_workingnomads(c: httpx.AsyncClient) -> list[NormalizedJob]:
    return parse_workingnomads((await get(c, "https://www.workingnomads.com/api/exposed_jobs/")).json())


async def fetch_himalayas(c: httpx.AsyncClient) -> list[NormalizedJob]:
    out: list[NormalizedJob] = []
    for page in range(5):  # at most 100 jobs per sync, to stay polite
        batch = parse_himalayas((await get(c, "https://himalayas.app/jobs/api", params={"limit": 20, "offset": page * 20})).json())
        out += batch
        if len(batch) < 20:
            break
    return out


async def board_name(c: httpx.AsyncClient, provider: str, token: str) -> str | None:
    """Confirms a board exists (raises SourceError if not) and returns the company name when the provider offers one."""
    if provider == "greenhouse":
        r = await get(c, f"https://boards-api.greenhouse.io/v1/boards/{token}")
        return r.json().get("name")
    if provider == "lever":
        await get(c, f"https://api.lever.co/v0/postings/{token}", params={"mode": "json", "limit": 1})
    elif provider == "ashby":
        await get(c, f"https://api.ashbyhq.com/posting-api/job-board/{token}")
    return None


async def fetch_board(c: httpx.AsyncClient, provider: str, token: str, company: str) -> list[NormalizedJob]:
    if provider == "greenhouse":
        return parse_greenhouse((await get(c, f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"})).json(), token, company)
    if provider == "lever":
        return parse_lever((await get(c, f"https://api.lever.co/v0/postings/{token}", params={"mode": "json"})).json(), token, company)
    return parse_ashby((await get(c, f"https://api.ashbyhq.com/posting-api/job-board/{token}", params={"includeCompensation": "true"})).json(), token, company)


@dataclass(frozen=True)
class SourceDef:
    key: str
    name: str
    home: str
    min_interval_minutes: int
    kind: str  # feed or boards
    fetch: Callable[[httpx.AsyncClient], Awaitable[list[NormalizedJob]]] | None = None


SOURCES: dict[str, SourceDef] = {s.key: s for s in [
    SourceDef("remotive", "Remotive", "https://remotive.com", 360, "feed", fetch_remotive),
    SourceDef("remoteok", "Remote OK", "https://remoteok.com", 120, "feed", fetch_remoteok),
    SourceDef("weworkremotely", "We Work Remotely", "https://weworkremotely.com", 120, "feed", fetch_wwr),
    SourceDef("workingnomads", "Working Nomads", "https://www.workingnomads.com", 120, "feed", fetch_workingnomads),
    SourceDef("himalayas", "Himalayas", "https://himalayas.app", 120, "feed", fetch_himalayas),
    SourceDef("greenhouse", "Greenhouse boards", "https://www.greenhouse.com", 120, "boards"),
    SourceDef("lever", "Lever boards", "https://www.lever.co", 120, "boards"),
    SourceDef("ashby", "Ashby boards", "https://www.ashbyhq.com", 120, "boards"),
]}
