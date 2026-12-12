"""Finds recruiter addresses that are published on the job posting or on a public company page.
Nothing is guessed: every address comes with the URL where it was seen."""
import asyncio
import ipaddress
import re
import socket
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import dns.asyncresolver
import httpx

from app.sources.adapters import client

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
CAREERS = re.compile(r"^(careers?|jobs?|hr|recruit(ing|ment|er|ers)?|talent|people|hiring|apply|applications?|work|join)([._\-+].*)?$", re.I)
JUNK_LOCAL = re.compile(r"^(no-?reply|do-?not-?reply|donotreply|abuse|privacy|legal|press|media|sales|billing|support|help|info|contact|admin|webmaster|security|dpo|gdpr)$", re.I)
MAX_BYTES = 1_000_000


class FetchBlocked(Exception):
    pass


async def host_is_public(host: str) -> bool:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return bool(infos)


async def safe_get(c: httpx.AsyncClient, url: str, hops: int = 3) -> httpx.Response:
    """GET with redirect handling that re-checks every hop, so a public page cannot bounce us to an internal address."""
    for _ in range(hops + 1):
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname or not await host_is_public(u.hostname):
            raise FetchBlocked("Blocked address")
        r = await c.get(url, follow_redirects=False)
        if r.is_redirect and r.headers.get("location"):
            url = urljoin(url, r.headers["location"])
            continue
        return r
    raise FetchBlocked("Too many redirects")


async def allowed_by_robots(c: httpx.AsyncClient, url: str) -> bool:
    u = urlparse(url)
    try:
        r = await safe_get(c, f"{u.scheme}://{u.netloc}/robots.txt")
    except (FetchBlocked, httpx.HTTPError):
        return False
    if r.status_code in (401, 403) or r.status_code >= 500:
        return False
    if r.status_code != 200:
        return True
    rp = robotparser.RobotFileParser()
    rp.parse(r.text.splitlines())
    return rp.can_fetch(c.headers.get("User-Agent", "*"), url)


def clean_emails(text: str) -> list[str]:
    seen, out = set(), []
    for m in EMAIL.findall(text.replace("mailto:", " ")):
        e = m.strip(".,;:)").lower()
        local, _, domain = e.partition("@")
        if e in seen or JUNK_LOCAL.match(local) or domain.endswith((".png", ".jpg", ".gif", ".svg", ".webp")):
            continue
        seen.add(e)
        out.append(e)
    return out


def kind_of(email: str) -> str:
    return "careers" if CAREERS.match(email.split("@")[0]) else "person"


async def mx_status(domain: str) -> str:
    try:
        answers = await dns.asyncresolver.resolve(domain, "MX", lifetime=5)
        return "published" if len(answers) else "no_mail_server"
    except (dns.asyncresolver.NXDOMAIN, dns.asyncresolver.NoAnswer):
        return "no_mail_server"
    except Exception:  # noqa: BLE001  (DNS unreachable: say so instead of guessing)
        return "unchecked"


async def discover(job, source_host: str | None) -> list[dict]:
    """Returns [{email, kind, source_url, source_type, status}]. Skips the aggregator's own addresses."""
    found: dict[str, dict] = {}

    def add(email: str, url: str, kind_src: str):
        if source_host and email.split("@")[1].endswith(source_host):
            return
        found.setdefault(email, {"email": email, "kind": kind_of(email), "source_url": url, "source_type": kind_src})

    for e in clean_emails(job.description or ""):
        add(e, job.url, "posting")

    apply_host = urlparse(job.apply_url or "").hostname
    job_host = urlparse(job.url).hostname
    if job.apply_url and apply_host and apply_host != job_host and not (source_host and apply_host.endswith(source_host)):
        try:
            async with client() as c:
                if await allowed_by_robots(c, job.apply_url):
                    r = await safe_get(c, job.apply_url)
                    ctype = r.headers.get("content-type", "")
                    if r.status_code == 200 and "html" in ctype:
                        for e in clean_emails(r.text[:MAX_BYTES]):
                            add(e, job.apply_url, "page")
        except (FetchBlocked, httpx.HTTPError):
            pass

    for item in found.values():
        item["status"] = await mx_status(item["email"].split("@")[1])
    return [i for i in found.values() if i["status"] != "no_mail_server"]
