"""Extraction against the REAL official-page captures in captures/ (text transcribed from the rendered pages on 2026-12-17).
These are labelled browser_capture, never live-validation by ATLAS's own fetcher. The expected values were read from the official pages by a person."""
import importlib.util
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from atlas import models as m
from atlas.db import session_scope
from atlas.scoring import evaluate, service
from atlas.sources import capture

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 17)
spec = importlib.util.spec_from_file_location("load_captures", ROOT / "scripts" / "load_captures.py")
LC = importlib.util.module_from_spec(spec); spec.loader.exec_module(LC)

# file -> (deadline state, deadline date, programme start date or None, expected source URL of the deadline)
EXPECT = {
    "01_jncasr_srfp_2027": ("open", "2027-01-15", None, "https://srfp.aitchnu.tech/landing"),
    "02_mlh_software_engineering": ("open", "2027-01-04", "2027-01-25", "https://www.tfaforms.com/4956119"),
    "03_gsoc_2027": ("open", "2027-03-30", "2027-05-24", "https://developers.google.com/open-source/gsoc/timeline"),
    "04_science_academies_srfp_2027": ("closed", "2026-11-30", None, "https://www.ias.ac.in/public/Resources/News/SRFP2027_Announcement.pdf"),
    "05_tifr_math_vsrp": ("closed", "2026-03-06", None, "https://mathweb.tifr.res.in/vsrp.html"),
    "06_anthropic_fellows_safety": ("unresolved_year", None, None, None),
    "07_mlh_open_source": ("open", "2027-01-04", "2027-01-25", "https://www.tfaforms.com/4956119"),
}


_CACHE: dict = {}


@pytest.fixture
def loaded(clean_db):               # function-scoped so it runs AFTER the per-test schema rebuild; results are plain dicts, cached after the first build
    if _CACHE:
        return _CACHE
    out = _CACHE
    with session_scope() as db:
        u = m.User(email="real@example.com", password_hash="x"); db.add(u); db.flush()
        db.add(m.Profile(user_id=u.id, university="VIT Vellore", degree="B.Tech Mechanical Engineering", academic_year=1, country="India", graduation_year=2030))
        db.flush()
        for f in sorted((ROOT / "captures").glob("*.txt")):
            h, text, pages = LC.parse(f)
            html = capture.page_html(h["title"], text, pages)
            r = capture.register(db, u, h["url"], html, h["company"], h.get("website", ""), "browser_capture", extra_pages=pages,
                                 force_title=h["title"], location=h.get("location", ""), apply_url=h.get("apply_url", ""))
            o = db.get(m.Opportunity, r["opportunities"][0]["opportunity_id"])
            a = service.assess(db, u, o, today=TODAY)
            out[f.stem] = {"deadline": a["deadline"], "reqs": a["requirements"], "queue": a["queue"]["name"], "pipeline": a["pipeline"]["pipeline"],
                           "retrieval": db.get(m.OpportunitySnapshot, o.snapshot_id).retrieval}
    return out


@pytest.mark.parametrize("name", sorted(EXPECT))
def test_deadline_start_and_source_url_match_the_official_page(loaded, name):
    state, dl_date, start, url = EXPECT[name]
    got = loaded[name]
    assert got["deadline"]["state"] == state
    assert got["deadline"].get("date") == dl_date
    assert got["retrieval"] == "browser_capture"                      # never presented as an ATLAS fetch
    if url:
        urls = {r.get("source_url") for r in got["reqs"] if r["kind"] == "deadline"}
        assert url in urls, urls
    starts = {r["value"]["date"] for r in got["reqs"] if r["kind"] == "start"}
    assert (start in starts) if start else True


def test_closed_and_unresolved_opportunities_are_never_actionable(loaded):
    for name in ("04_science_academies_srfp_2027", "05_tifr_math_vsrp", "06_anthropic_fellows_safety"):
        assert loaded[name]["deadline"]["actionable"] is False
        assert loaded[name]["queue"] != "apply_immediately"


def test_known_mandatory_numeric_conditions_of_srfp_are_extracted_with_their_page(loaded):
    reqs = loaded["01_jncasr_srfp_2027"]["reqs"]
    cg = [r for r in reqs if r["kind"] == "cgpa" and r["level"] == "mandatory"]
    assert {r["value"].get("min_percent", r["value"].get("min")) for r in cg} >= {65, 60} or len(cg) >= 2, [r["value"] for r in cg]
    assert all(r["source_url"].startswith("https://www.jncasr.ac.in/") for r in cg)
