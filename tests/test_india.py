"""India registry, precision filtering, opening status, grouping. Titles marked REAL were stored by the live GitHub runs of December 2026."""
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from atlas import models as m
from atlas.config import settings
from atlas.db import session_scope
from atlas.discovery import quality
from atlas.discovery.india import organisations, registry, seed_india
from atlas.discovery.signals import exclusion_reason, is_internship
from atlas.discovery.topic import career_links, retire_mislinked
from atlas.eligibility.extract import extract
from atlas.scoring import evaluate as ev
from atlas.scoring.student import Student
from conftest import register
from test_discovery import add_src, mk_user, run, srv  # noqa: F401  (srv is a fixture)

TODAY = date(2026, 12, 24)


@pytest.mark.parametrize("title", [
    "Modificare Regulament Intern ASE (H.S. nr. 208 / 27.10.2019)",                      # REAL
    "Regulamentul Intern ASE (RI) (aprobat prin H.S. nr. 25 / 29.03.2017)",              # REAL
    "Structural Welder, Stage 0 Ground Fabrication (Starship)",                          # REAL
    "Pipe Welder, Stage 0 Ground Fabriciation (Starship) - Night Shift",                 # REAL
    "Propulsion Engineer, Stage Systems (Starship)",                                     # REAL
    "Career & Internship Center", "Featured jobs & internships",                         # REAL
    "Internal Complaints Committee", "International Students Cell", "Senior Internal Auditor",
    "Graduate Engineer Trainee", "Management Trainee (Finance)", "Trainee Scientific Officer",
    "List of selected interns 2026", "Internship Policy", "Senior Mechanical Engineer"])
def test_not_an_opportunity(title):
    assert exclusion_reason(title) and not is_internship(title)


@pytest.mark.parametrize("title,kind", [
    ("Software Engineer, Internship - Query Engines", "internship"), ("Summer 2027 Internship/Co-op", "internship"), ("Finance Operator Intern", "internship"),   # REAL
    ("Quality Control Intern", "internship"), ("Internal Audit Intern", "internship"), ("Graduate Engineer Trainee Internship", "internship"),
    ("Project Trainees", "training"), ("Trade Apprenticeship Scheme at RRCAT (TASAR)", "apprenticeship"), ("Neurodivergent Fellowship", "fellowship"),           # REAL
    ("Summer Research Internship 2027", "research"), ("CSIR-IGIB Research Trainees", "research"), ("Stage de fin d'études", "other"),
    ("In-plant Training for B.Tech students", "training"), ("Humboldt Internship Program", "internship")])
def test_real_opportunities_are_kept_and_typed(title, kind):
    assert exclusion_reason(title) is None and is_internship(title)
    assert kind == "other" or quality.opportunity_type(title) == kind


def test_board_employment_type_keeps_a_posting_but_cannot_rescue_a_job_or_an_office_page():
    assert is_internship("Data Analyst", "Internship") and not is_internship("Data Analyst", "Full-time")
    assert not is_internship("Management Trainee", "Trainee")


def test_international_and_internal_links_are_not_careers_links():
    """REAL regression: 'intern' matched 'International', and those links used up both slots per university."""
    html = """<a href="/international/">International</a><a href="/page?page=internal-complaints-committee">Internal Complaints Committee</a>
              <a href="/admission/internacional/">Internacional</a><a href="/x">Student Internship Programme</a><a href="/career/">Careers</a>"""
    assert [u for _, u in career_links(html, "https://uni.ac.in/")] == ["https://uni.ac.in/x", "https://uni.ac.in/career/"]


def test_mislinked_topic_sources_are_switched_off_not_deleted():
    uid = mk_user()
    add_src(uid, "career_page", "Topic: Uni - International Office", {"url": "https://io.uni.ac.id/", "company_name": "Uni"})
    add_src(uid, "career_page", "Topic: RRCAT - प्रोजेक्ट कार्य", {"url": "https://www.rrcat.gov.in/hrd/ProjectWork_Training_Opper.html", "company_name": "RRCAT"})
    add_src(uid, "career_page", "Topic: SJU - Careers", {"url": "https://sju.ac.in/career/", "company_name": "SJU"})
    with session_scope() as db:
        assert retire_mislinked(db, uid) == 1 and retire_mislinked(db, uid) == 0
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(m.Source)) == 3
        assert [s.name for s in db.scalars(select(m.Source).where(m.Source.enabled.is_(False)))] == ["Topic: Uni - International Office"]


# ---- registry ----
def test_registry_is_well_formed_and_never_claims_openings():
    r = registry()
    ids = [e["id"] for e in r["sources"]]
    assert len(ids) == len(set(ids)) >= 12
    for e in r["sources"]:
        assert e["url"].startswith("https://") and e["category"] and e["fields"] and e["url_basis"] in ("atlas_live", "web_search_2026-12-24", "supplied_unchecked")
    orgs = organisations()
    assert len({o["organisation"] for o in orgs}) == len(orgs)
    assert all(not o["watched"] and not o["pages"] for o in orgs if o["category"] == "industry")


def test_seed_india_is_idempotent_and_reuses_a_page_already_read(client):
    h = register(client)
    with session_scope() as db:
        uid = db.scalar(select(m.User.id))
        db.add(m.Source(user_id=uid, kind="career_page", name="Topic: RRCAT - x", enabled=False,
                        config={"url": "https://www.rrcat.gov.in/hrd/ProjectWork_Training_Opper.html", "company_name": "RRCAT"}))
    n = len(registry()["sources"])
    assert client.post("/api/sources/india", headers=h).json()["added"] == n - 1
    assert client.post("/api/sources/india", headers=h).json()["added"] == 0
    with session_scope() as db:
        s = db.scalar(select(m.Source).where(m.Source.name == "Topic: RRCAT - x"))
        assert s.config["registry_id"] == "rrcat" and s.enabled is False       # the user's switch is respected
        assert seed_india(db, uid) == 0


# ---- reading the page behind a link ----
POSTING = """<html><body><nav><a href="/">Fellowship menu CGPA 9.9</a></nav><main><h1>Summer Internship 2027</h1><h2>Eligibility</h2>
<ul><li>B.Tech students who have completed at least two semesters</li><li>Minimum CGPA of 8.0 out of 10</li></ul>
<p>Submit your resume and a No Objection Certificate (NOC) from your college.</p><p>Last date to apply: 15 March 2027</p></main></body></html>"""


def test_linked_posting_is_read_for_evidence_and_unused_pages_are_not_stored(srv):  # noqa: F811
    srv.pages["/c/x"] = POSTING
    uid = mk_user()
    add_src(uid, "career_page", "links", {"url": srv.base + "/links", "company_name": "Linky", "follow": 3})
    add_src(uid, "career_page", "plain", {"url": srv.base + "/plain", "company_name": "Widgets"})
    assert run(uid)["new"] == 1
    with session_scope() as db:
        o = db.scalar(select(m.Opportunity))
        assert "completed at least two semesters" in o.description and "9.9" not in o.description          # menus are not read as requirements
        reqs = {r.kind: r for r in db.scalars(select(m.OpportunityRequirement))}
        assert reqs["semesters"].value == {"completed_min": 2} and reqs["cgpa"].value["min"] == 8.0
        assert reqs["deadline"].value["date"] == "2027-03-15" and "no objection certificate" in " ".join(reqs["documents"].value["documents"])
        assert db.get(m.OpportunitySnapshot, o.snapshot_id).url == srv.base + "/c/x"                       # evidence = the posting page itself
        plain = db.scalar(select(m.OpportunitySnapshot).where(m.OpportunitySnapshot.url.like("%/plain")))
        assert plain.body == "" and db.scalar(select(m.FetchAttempt).where(m.FetchAttempt.url.like("%/plain"))).outcome == "ok"


def test_unreadable_or_offsite_links_stay_links(srv):  # noqa: F811
    srv.pages["/list"] = '<a href="/gone">Internship A</a><a href="/advt.pdf">Internship B</a><a href="https://other.example/i">Internship C</a>'
    uid = mk_user()
    add_src(uid, "career_page", "l", {"url": srv.base + "/list", "company_name": "L", "follow": 5})
    assert run(uid)["new"] == 3
    with session_scope() as db:
        assert {o.description for o in db.scalars(select(m.Opportunity))} == {""}
        assert not db.scalar(select(m.FetchAttempt).where(m.FetchAttempt.host == "other.example"))


def test_registered_programme_page_is_the_posting(srv):  # noqa: F811
    srv.pages["/prog"] = POSTING
    uid = mk_user()
    add_src(uid, "career_page", "p", {"url": srv.base + "/prog", "company_name": "Inst", "programme": "Inst Summer Internship"})
    add_src(uid, "career_page", "q", {"url": srv.base + "/plain", "company_name": "Other", "programme": "Other Internship"})
    assert run(uid)["new"] == 1             # a page that no longer mentions internships yields nothing, whatever the registry says


def test_edited_board_title_updates_the_same_posting(srv):  # noqa: F811
    import json
    job = {"id": 1, "title": "Privacy Engineer, Internship", "absolute_url": "http://x/1", "location": {"name": "Pune"}, "content": "Python"}
    srv.pages["/v1/boards/e/jobs"] = json.dumps({"jobs": [job]})
    uid = mk_user()
    add_src(uid, "greenhouse", "e", {"board": "e", "api_base": srv.base, "company_name": "E"})
    run(uid)
    srv.pages["/v1/boards/e/jobs"] = json.dumps({"jobs": [{**job, "title": "Software Engineer, Internship - Privacy"}]})
    assert run(uid)["new"] == 0
    with session_scope() as db:
        assert [o.title for o in db.scalars(select(m.Opportunity))] == ["Software Engineer, Internship - Privacy"]


# ---- Indian eligibility ----
def reqs_of(text):
    return [{"kind": r.kind, "level": r.level, "value": r.value, "excerpt": r.excerpt, "confidence": r.confidence, "status": "verified", "source_url": "x"}
            for r in extract(text, reference=TODAY)]


@pytest.mark.parametrize("text,n", [("Applicants must have completed at least two semesters.", 2), ("Candidates should have completed 6th semester of B.Tech.", 6),
                                    ("Eligible after the fourth semester examination: after fourth semester only.", 4)])
def test_semesters(text, n):
    assert [r["value"] for r in reqs_of(text) if r["kind"] == "semesters"] == [{"completed_min": n}]


def test_cgpa_cutoffs_by_institution_never_decide_for_everyone():
    rs = [r for r in reqs_of("Eligibility:\nMinimum CGPA of 7.5 for IITs/IISc, 8.0 for NITs/IISERs, 8.5 for other institutes") if r["kind"] == "cgpa"]
    assert [(r["value"]["min"], r["value"]["applies_to"]) for r in rs] == [(7.5, "IITs/IISc"), (8.0, "NITs/IISERs"), (8.5, "other institutes")]
    for c in ev.evaluate(Student(today=TODAY, cgpa=8.2, cgpa_scale=10), rs):
        assert c.result == "unclear"


def test_plain_cgpa_still_decides():
    (r,) = [r for r in reqs_of("Applicants must have a minimum CGPA of 8.0 out of 10 for selection.") if r["kind"] == "cgpa"]
    assert "applies_to" not in r["value"] and r["value"]["min"] == 8.0


# ---- opening status ----
def rec(**k):
    return {"title": "Summer Internship", "category": "confirmed", "source": "career_page", "last_seen": TODAY, "description": "x" * 300, "location": "",
            "url": "https://www.inst.ac.in/i", "apply_url": "https://www.inst.ac.in/i", "live": True, **k}


def dl(d):
    return [{"kind": "deadline", "level": "fact", "value": {"date": d}, "status": "verified", "excerpt": "", "confidence": "high"}]


@pytest.mark.parametrize("record,reqs,want", [
    (rec(), dl("2027-01-15"), "open"), (rec(), dl("2026-11-30"), "closed"), (rec(), [], "unconfirmed"), (rec(description=""), [], "unconfirmed"),
    (rec(description="Applications are now closed. " * 10), [], "closed"), (rec(description="Applications for 2027 will open in February. " * 5), [], "upcoming"),
    (rec(source="greenhouse"), [], "open"), (rec(source="greenhouse", last_seen=TODAY - timedelta(days=6)), [], "not_seen"),
    (rec(category="interest"), [], "lead"), (rec(category="research"), dl("2027-01-15"), "lead")])
def test_open_needs_evidence(record, reqs, want):
    assert quality.assess(record, reqs, TODAY)["opening"] == want


def test_india_access_and_evidence_score():
    us = [{"kind": "citizenship", "level": "mandatory", "value": {"countries": ["united states"], "regions": []}, "status": "verified", "excerpt": "must be a U.S. citizen", "confidence": "high"}]
    assert quality.assess(rec(), [], TODAY)["india_access"] == "in_india"
    assert quality.assess(rec(source="greenhouse", location="Starbase, TX", url="https://x.com"), us, TODAY)["india_access"] == "restricted"
    assert quality.assess(rec(source="lever", location="Paris, France", url="https://x.com"), [], TODAY)["india_access"] == "check"
    weak, strong = quality.assess(rec(description="", live=False), [], TODAY)["evidence"], quality.assess(rec(), dl("2027-01-15"), TODAY)["evidence"]
    assert weak["score"] < strong["score"] <= 100 and "deadline stated" in weak["missing"]


def test_grouping_keeps_every_place_and_puts_india_first():
    def g(i, company, title, loc, access, opening="open"):
        return {"id": i, "company": company, "title": title, "location": loc, "url": f"u{i}", "apply_url": "", "quality": {
            "opening": opening, "india_access": access, "india_access_reason": "", "country": None, "country_basis": ""}}
    out = quality.group([g(1, "P", "SWE, Internship", "London", "check"), g(2, "P", "SWE,  internship", "Paris", "check"), g(3, "P", "PM Intern", "Paris", "check"),
                         g(4, "Q", "Intern", "Berlin", "check"), g(5, "I", "Trainee", "", "in_india", "unconfirmed")])
    assert [x["company"] for x in out] == ["I", "Q", "P", "P"] or [x["company"] for x in out] == ["I", "P", "Q", "P"]
    assert sum(len(x["places"]) for x in out) == 5


# REAL: text of https://www.isro.gov.in/InternshipAndProjects.html as read by ATLAS on 2026-12-24 (shortened)
ISRO = """1. INTERNSHIP SCHEME
Eligibility Conditions & Duration:
- Internship opportunity shall be extended for UG/ PG/ PhD students (a Citizen of India) pursuing from a recognized University/ Institution (India/Abroad) in the disciplines of Science/Technology or have completed within six months of the application.
- The duration of the Internship work will be a maximum period of 45 days.
- The student should possess an aggregate of a minimum of 60% or a CGPA of 6.32 on a scale of 10.
2. STUDENT PROJECT TRAINEE SCHEME
Eligibility Conditions & Duration:
Opportunity shall be extended for the following category of students, in offline mode, with prescribed educational eligibility as stated below:
Degree
Eligibility Criteria
Engineering (BE/ BTech)
Should have completed 6th semester
ME/ MTech
Should have completed 1st semester
BSc/ Diploma
Only final-year students
All the students wanting to pursue academic project work in DoS/ISRO shall possess an aggregate of Min. 60% or CGPA 6.32 on a scale of 10.
- The Project Trainees/ Interns shall not be eligible for any stipend/ remuneration/ financial assistance.
U R Rao Satellite Centre, Bengaluru
https://www.lpsc.gov.in/Internship.html"""


def test_real_isro_page_does_not_disqualify_a_first_year_engineering_student():
    rs = reqs_of(ISRO)
    by = {}
    for r in rs:
        by.setdefault(r["kind"], []).append(r["value"])
    assert by["academic_year"] == [{"allowed": [4], "applies_to": "BSc/ Diploma"}]
    assert [(v["completed_min"], v["applies_to"]) for v in by["semesters"]] == [(6, "Engineering (BE/ BTech)"), (1, "ME/ MTech")]
    assert by["education_level"] == [{"allowed": ["masters", "phd", "undergraduate"]}]
    assert by["cgpa"] == [{"min": 6.32, "scale": 10.0, "scale_inferred": False}] and by["citizenship"][0]["countries"] == ["india"]
    assert by["compensation"] == [{"paid": False}] and by["duration"] == [{"weeks_min": 6, "weeks_max": 6}]
    assert "skill" not in by and "discipline" not in by            # "U R Rao" is not the language R; "shall be" is not a BE degree
    st = Student(today=TODAY, degree="B.Tech", level="undergraduate", graduation_year=2030, citizenship="india", cgpa=9, cgpa_scale=10)
    checks = ev.evaluate(st, rs)
    assert not [c for c in checks if c.result == "violated"]
    assert ev.classify("confirmed", checks, 3000)[0] == "B"
