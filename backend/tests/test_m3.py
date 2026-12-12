import pytest

from app import llm
from app.config import settings
from app.matching import ai, rules, service
from app.matching.countries import canon, countries_in, region_words_in, regions_of_countries
from app.sources import adapters
from app.sources.normalize import NormalizedJob

PROFILE = {
    "full_name": "Test", "headline": "Senior Product Designer", "email": "t@example.com", "summary": None,
    "skills": [{"name": "Figma", "kind": "tool"}, {"name": "KYC and onboarding", "kind": "skill"}, {"name": "design systems", "kind": "skill"},
               {"name": "usability testing", "kind": "skill"}],
    "experience": [{"title": "Senior Product Designer", "company": "X", "start": "Feb 2018", "end": "Present", "bullets": ["Built KYC flows"]}],
    "education": [], "certifications": [], "languages": [], "portfolio": [],
}
PREFS = {"titles": ["Senior Product Designer"], "seniority": ["Senior"], "industries": ["fintech"], "salary_min": 90000, "salary_currency": "USD",
         "work_countries": ["Iran"], "excluded_countries": [], "employment_types": [], "remote_scopes": []}
GOOD_DESC = "We build fintech payments. You will design in Figma, own KYC and onboarding, and grow our design systems. 5+ years of experience."


def job(**kw):
    base = dict(source="remotive", external_id="x", title="Senior Product Designer", company_name="Acme", url="https://x/1", description=GOOD_DESC,
                location_raw="Worldwide", remote_type="remote", remote_regions=["Worldwide"], seniority="Senior")
    base.update(kw)
    return NormalizedJob(**base)


JOBS = [
    job(external_id="good", company_name="Acme"),
    job(external_id="us", company_name="UsCo", location_raw="United States", remote_regions=["North America"]),
    job(external_id="eng", company_name="EngCo", title="Backend Engineer", description="Write Go services.", seniority="Senior"),
    job(external_id="jr", company_name="JrCo", title="Junior Product Designer", seniority="Junior"),
    job(external_id="low", company_name="LowCo", salary_min=40000, salary_max=60000, salary_currency="USD"),
    job(external_id="emea", company_name="EmeaCo", title="Product Designer", location_raw="Remote - EMEA", remote_regions=["Europe", "Middle East", "Africa"], seniority=None),
    job(external_id="sanc", company_name="SancCo", description=GOOD_DESC + " We cannot hire in OFAC sanctioned countries."),
]


def test_countries():
    assert canon("USA") == "united states" and canon("UK") == "united kingdom"
    assert countries_in("Remote, United States") == {"united states"}
    assert "Middle East" in region_words_in("Remote - EMEA")
    assert "Middle East" in regions_of_countries({"iran"}) and "Europe" not in regions_of_countries({"iran"})


def test_rules_gates():
    ctx = rules.build_ctx(PROFILE, PREFS)
    assert ctx.years and ctx.years >= 8
    res = {j.external_id: rules.score_job(j, ctx) for j in map(lambda n: type("J", (), {**n.__dict__, "tags": [], "salary_currency": n.salary_currency, "employment_type": None})(), JOBS)}
    assert res["good"].gate is None and res["good"].score >= 80
    assert "Open only to United States" in res["us"].gate
    assert res["eng"].score < res["good"].score - 30
    assert "Junior" in res["jr"].gate
    assert "below your minimum" in res["low"].gate
    assert res["emea"].gate is None  # EMEA includes the Middle East
    assert any("sanction" in n.lower() for n in res["sanc"].notes) and res["sanc"].sub["remote"] <= 50


def test_ai_evidence_is_checked():
    text = ai.norm("Title We build fintech payments in Figma")
    items = ai.clean_items([{"point": "Uses Figma", "evidence": "fintech payments in Figma"}, {"point": "Invented", "evidence": "we offer a ping pong table"}], text)
    assert items[0]["evidence"] and items[1]["evidence"] is None


@pytest.fixture()
def seeded(client, monkeypatch):
    async def fake(c):
        return JOBS
    object.__setattr__(adapters.SOURCES["remotive"], "fetch", fake)
    assert client.put("/api/v1/profile", json=PROFILE).status_code == 200
    assert client.put("/api/v1/preferences", json=PREFS).status_code == 200
    assert client.post("/api/v1/sources/remotive/sync").status_code == 202  # sync, then score, as a background task
    return client


def test_end_to_end_scores_and_filters(seeded):
    c = seeded
    st = c.get("/api/v1/matches/status").json()
    assert st["profile_ready"] and st["countries_set"] and st["jobs"] == 7 and st["scored"] == 7 and st["rejected"] == 3
    items = c.get("/api/v1/jobs?sort=match&hide_rejected=true").json()["items"]
    assert items[0]["company_name"] in {"Acme", "EmeaCo"} and items[0]["match"]["score"] >= 75
    assert all(i["match"]["gate_failed"] is None for i in items)
    rec = c.get("/api/v1/jobs?matched=true&min_score=70&sort=match").json()
    assert {i["company_name"] for i in rec["items"]} >= {"Acme"} and "UsCo" not in {i["company_name"] for i in rec["items"]}
    allj = {i["company_name"]: i for i in c.get("/api/v1/jobs?page_size=50").json()["items"]}
    assert allj["UsCo"]["match"]["gate_failed"].startswith("Open only to United States")
    # editing preferences re-scores: allow the US and the same job passes
    c.put("/api/v1/preferences", json={**PREFS, "work_countries": ["Iran", "United States"]})
    allj = {i["company_name"]: i for i in c.get("/api/v1/jobs?page_size=50").json()["items"]}
    assert allj["UsCo"]["match"]["gate_failed"] is None


def test_ai_review_updates_score_and_falls_back(seeded, monkeypatch):
    c = seeded
    monkeypatch.setattr(settings, "ai_matching_enabled", True)

    async def down(job, profile, prefs, years):
        raise llm.LLMUnavailable("The FreeLLMAPI gateway is not reachable")
    monkeypatch.setattr(ai, "judge", down)
    c.post("/api/v1/matches/recompute")
    st = c.get("/api/v1/matches/status").json()
    assert st["ai_reviewed"] == 0 and "not reachable" in st["ai_error"] and st["ai_pending"] >= 1  # rules scores still shown

    async def ok(job, profile, prefs, years):
        return {"sub": {"skills": 96, "experience": 95, "seniority": 90, "industry": 95}, "summary": "Strong fit.",
                "strengths": [{"point": "Figma", "evidence": None}], "gaps": []}
    monkeypatch.setattr(ai, "judge", ok)
    c.post("/api/v1/matches/recompute")
    top = c.get("/api/v1/jobs?sort=match&hide_rejected=true").json()["items"][0]
    assert top["match"]["method"] == "ai" and top["match"]["summary"] == "Strong fit." and top["match"]["score"] >= 90
    detail = c.get(f"/api/v1/jobs/{top['id']}").json()
    assert detail["match"]["strengths"][0]["point"] == "Figma"
