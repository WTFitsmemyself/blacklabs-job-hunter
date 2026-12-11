"""Parsers are tested on small payloads written to match each provider's documented format.
They are test data only and never reach the app. The first real sync is the final check."""
import pytest

from app import sync as sync_mod
from app.sources import adapters
from app.sources.normalize import (NormalizedJob, canonical_hash, detect_regions, detect_seniority, html_to_text, norm_employment,
                                   parse_dt, parse_salary_text)

REMOTIVE = {"jobs": [
    {"id": 101, "url": "https://remotive.com/remote-jobs/design/senior-product-designer-101", "title": "Senior Product Designer",
     "company_name": "Acme Pay", "company_logo": "https://x/logo.png", "category": "Design", "tags": ["figma", "fintech"],
     "job_type": "full_time", "publication_date": "2026-12-08T10:00:00", "candidate_required_location": "Europe",
     "salary": "$90,000 - $120,000", "description": "<p>Design <b>payments</b>.</p><ul><li>Figma</li></ul>"},
    {"id": 102, "url": "https://remotive.com/remote-jobs/design/ux-102", "title": "UX Designer", "company_name": "Beta",
     "job_type": "contract", "publication_date": "2026-12-07T10:00:00", "candidate_required_location": "Worldwide", "salary": "$40/hour",
     "description": "x", "tags": []},
]}
REMOTEOK = [{"legal": "notice"}, {"id": "9", "slug": "9-x", "epoch": 1796700000, "company": "Gamma", "position": "Lead Product Designer",
             "tags": ["design"], "description": "<p>Hi</p>", "location": "Worldwide", "salary_min": 100000, "salary_max": 140000,
             "url": "https://remoteok.com/remote-jobs/9", "apply_url": "https://remoteok.com/l/9"}]
WWR = """<?xml version="1.0"?><rss><channel><item><title>Delta: Senior UX Designer</title><region>Anywhere in the World</region>
<category>Design</category><type>Full-Time</type><pubDate>Mon, 07 Dec 2026 10:00:00 +0000</pubDate>
<link>https://weworkremotely.com/remote-jobs/delta-senior-ux</link><guid>https://weworkremotely.com/remote-jobs/delta-senior-ux</guid>
<description>&lt;p&gt;Hello&lt;/p&gt;</description></item></channel></rss>"""
GREENHOUSE = {"jobs": [{"id": 5, "title": "Product Designer", "updated_at": "2026-12-01T10:00:00-05:00", "absolute_url": "https://boards.greenhouse.io/eps/jobs/5",
                        "location": {"name": "Remote - EMEA"}, "content": "&lt;p&gt;About us&lt;/p&gt;", "departments": [{"name": "Design"}]},
                       {"id": 6, "title": "Designer", "updated_at": "2026-12-01T10:00:00-05:00", "absolute_url": "https://boards.greenhouse.io/eps/jobs/6",
                        "location": {"name": "San Francisco, CA"}, "content": ""}]}
LEVER = [{"id": "abc", "text": "Staff Designer", "categories": {"location": "Remote", "commitment": "Full-time", "team": "Design"},
          "workplaceType": "remote", "descriptionPlain": "Plain", "hostedUrl": "https://jobs.lever.co/x/abc", "createdAt": 1796700000000}]
ASHBY = {"jobs": [{"id": "j1", "title": "Senior Designer", "location": "Remote", "isRemote": True, "workplaceType": "Remote", "employmentType": "FullTime",
                   "descriptionPlain": "Plain", "publishedAt": "2026-12-02T10:00:00.000+00:00", "jobUrl": "https://jobs.ashbyhq.com/a/j1",
                   "applyUrl": "https://jobs.ashbyhq.com/a/j1/application", "compensation": {"summaryComponents": [
                       {"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "EUR", "minValue": 80000, "maxValue": 100000}]}}]}


def test_normalizers():
    assert html_to_text("<p>A</p><ul><li>B</li></ul>") == "A\n\n• B"
    assert detect_regions("Worldwide") == ["Worldwide"]
    assert "Europe" in detect_regions("Remote - EMEA") and "Middle East" in detect_regions("Remote - EMEA")
    assert detect_regions("Berlin") == []
    assert detect_seniority("Senior Product Designer") == "Senior"
    assert detect_seniority("Product Designer") is None
    assert detect_seniority("Head of Design") == "Lead"
    assert norm_employment("Full_time") == "Full-time" and norm_employment("PartTime") == "Part-time"
    assert parse_salary_text("$90,000 - $120,000") == (90000, 120000, "USD")
    assert parse_salary_text("80k-100k EUR") == (80000, 100000, "EUR")
    assert parse_salary_text("$40/hour") == (None, None, None)
    assert parse_salary_text("Competitive") == (None, None, None)
    assert parse_dt(1796700000000) == parse_dt(1796700000)
    assert canonical_hash("Acme Pay", "Senior Designer (Remote)") == canonical_hash("ACME  pay", "senior designer")


def test_parsers():
    r = adapters.parse_remotive(REMOTIVE)
    assert r[0].salary_min == 90000 and r[0].remote_regions == ["Europe"] and r[0].employment_type == "Full-time"
    assert r[0].description.startswith("Design payments.") and r[1].salary_min is None
    k = adapters.parse_remoteok(REMOTEOK)
    assert len(k) == 1 and k[0].salary_currency == "USD" and k[0].seniority == "Lead"
    w = adapters.parse_wwr(WWR)[0]
    assert w.company_name == "Delta" and w.title == "Senior UX Designer" and w.employment_type == "Full-time"
    g = adapters.parse_greenhouse(GREENHOUSE, "eps", "EPS")
    assert g[0].remote_type == "remote" and g[0].description == "About us" and g[1].remote_type == "onsite" and g[1].remote_regions == []
    assert adapters.parse_lever(LEVER, "x", "X")[0].remote_type == "remote"
    a = adapters.parse_ashby(ASHBY, "a", "A")[0]
    assert a.salary_min == 80000 and a.salary_currency == "EUR" and a.remote_type == "remote"


def stub_sources(monkeypatch):
    async def fake_remotive(c):
        return adapters.parse_remotive(REMOTIVE)
    async def fake_remoteok(c):
        return adapters.parse_remoteok(REMOTEOK) + [
            # same company and title as a Remotive job: must be flagged as a duplicate, not listed twice
            NormalizedJob(source="remoteok", external_id="dup1", title="Senior Product Designer", company_name="Acme Pay",
                          url="https://remoteok.com/dup", remote_type="remote")]
    async def boards(c, provider, token, company):
        raise adapters.SourceError("boards-api.greenhouse.io answered 404")
    object.__setattr__(adapters.SOURCES["remotive"], "fetch", fake_remotive)
    object.__setattr__(adapters.SOURCES["remoteok"], "fetch", fake_remoteok)
    monkeypatch.setattr(adapters, "fetch_board", boards)


def test_sync_list_filter_state(client, monkeypatch):
    stub_sources(monkeypatch)
    assert client.post("/api/v1/sources/remotive/sync").status_code == 202  # runs as a background task
    assert client.post("/api/v1/sources/remoteok/sync").status_code == 202
    src = {s["key"]: s for s in client.get("/api/v1/sources").json()}
    assert src["remotive"]["status"] == "connected" and src["remotive"]["job_count"] == 2
    assert src["remoteok"]["job_count"] == 1  # the duplicate of a Remotive job is flagged and not counted
    assert client.post("/api/v1/sources/remotive/sync").status_code == 429  # interval respected
    assert src["greenhouse"]["status"] == "disconnected"

    jobs = client.get("/api/v1/jobs").json()
    titles = [j["title"] for j in jobs["items"]]
    assert titles.count("Senior Product Designer") == 1 and jobs["total"] == 3
    assert [j["title"] for j in client.get("/api/v1/jobs?q=designer lead").json()["items"]] == ["Lead Product Designer"]
    eu = client.get("/api/v1/jobs?region=Europe").json()["items"]
    assert {j["title"] for j in eu} == {"Senior Product Designer", "UX Designer", "Lead Product Designer"}  # Europe + Worldwide
    assert [j["title"] for j in client.get("/api/v1/jobs?region=Worldwide").json()["items"] if j["title"] == "Senior Product Designer"] == []
    assert client.get("/api/v1/jobs?salary_min=130000").json()["total"] == 1
    assert client.get("/api/v1/jobs?employment_type=Contract").json()["total"] == 1

    jid = jobs["items"][0]["id"]
    assert client.post(f"/api/v1/jobs/{jid}/state", json={"state": "dismissed"}).json()["state"] == "dismissed"
    assert client.get("/api/v1/jobs").json()["total"] == 2
    assert client.get("/api/v1/jobs?state=dismissed").json()["total"] == 1
    client.post(f"/api/v1/jobs/{jid}/state", json={"state": "saved"})
    assert client.get("/api/v1/jobs?state=saved").json()["items"][0]["state"] == "saved"
    assert "description" in client.get(f"/api/v1/jobs/{jid}").json()

    ov = client.get("/api/v1/overview").json()
    assert ov["has_data"] and ov["vacancies"]["total"] == 3 and ov["jobs_by_seniority"]["senior"] == 2
    ints = {i["key"]: i for i in client.get("/api/v1/integrations/status").json()["items"]}
    assert ints["remotive"]["status"] == "connected"


def test_boards_validation(client, monkeypatch):
    async def missing(c, provider, token):
        raise adapters.SourceError("404")
    monkeypatch.setattr(adapters, "board_name", missing)
    assert client.post("/api/v1/boards", json={"provider": "lever", "token": "nope"}).status_code == 400
    assert client.post("/api/v1/boards", json={"provider": "lever", "token": "bad token!"}).status_code == 422

    async def ok(c, provider, token):
        return "Example Inc"
    monkeypatch.setattr(adapters, "board_name", ok)
    r = client.post("/api/v1/boards", json={"provider": "greenhouse", "token": "example"})
    assert r.status_code == 201 and r.json()["company_name"] == "Example Inc"
    assert client.post("/api/v1/boards", json={"provider": "greenhouse", "token": "example"}).status_code == 409
    assert client.delete(f"/api/v1/boards/{r.json()['id']}").status_code == 204
