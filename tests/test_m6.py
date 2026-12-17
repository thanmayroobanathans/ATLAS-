"""Milestone 6 regression tests: one per defect found in the 5B live pass (see docs/MILESTONE6_REPORT.md)."""
from datetime import date

import pytest
from sqlalchemy import select

from atlas import models as m
from atlas.db import session_scope
from atlas.eligibility.extract import extract
from atlas.scoring import evaluate as ev
from atlas.scoring import score, service
from atlas.sources import capture
from conftest import register

TODAY = date(2026, 12, 17)
SRFP = ("Students pursuing undergraduate or postgraduate programmes in Science or Engineering are eligible to apply.\n"
        "Applicants must have secured at least 65% marks in aggregate as well as in their core/main subjects and in both Class X and Class XII or equivalent examinations.\n"
        "Applicants must have secured at least 60% in the previous semesters of their qualifying degree programme.\n"
        "Only students who have studied Mathematics in both Class X and Class XII are eligible to apply.")
MLH = ("Program Eligibility:\nYou are over the age of 18.\nYou are able to commit at least 20 hours per week to this program for the full 12 weeks.\n"
       "You can communicate proficiently in English, both written and spoken.\nYou are willing to be online during normal business hours in ET, PT, GMT, or IST.")


def kinds(text, **kw):
    return [(r.kind, r.level, r.value) for r in extract(text, title="t", reference=TODAY, **kw)]


# --- defect 5: all mandatory conditions, workload, thresholds -------------------------------------------------------------
def test_both_academic_thresholds_are_extracted():
    mins = sorted(v["min"] for k, lv, v in kinds(SRFP) if k == "cgpa")
    assert mins == [60.0, 65.0]


def test_workload_age_language_timezone_are_extracted_as_mandatory():
    ks = kinds(MLH)
    assert ("workload", "mandatory", {"hours_per_week_min": 20, "hours_per_week_max": None}) in ks
    assert ("age", "mandatory", {"min": 19}) in ks               # "over the age of 18" = 19+
    assert ("language", "mandatory", {"language": "english"}) in ks
    assert ("timezone", "mandatory", {"zones": ["ET", "GMT", "IST", "PT"]}) in ks


def test_full_time_availability_is_a_workload():
    assert ("workload", "mandatory", {"full_time": True}) in kinds("Candidates must be: Available to work full-time on the Fellows program.")


# --- defect 2: unknown is not eligible ------------------------------------------------------------------------------------
def _req(kind, value, level="mandatory", excerpt="x"):
    return {"id": 1, "kind": kind, "level": level, "value": value, "excerpt": excerpt, "source_url": "https://o.example/p", "confidence": "high", "status": "verified"}


def test_commitments_are_unclear_never_satisfied():
    for k, v in (("workload", {"hours_per_week_min": 20}), ("age", {"min": 19}), ("language", {"language": "english"}), ("timezone", {"zones": ["IST"]})):
        c = ev.EVAL[k](None, _req(k, v))
        assert c.result == "unclear" and "confirmation" in c.reason


def test_unclear_conditions_earn_no_eligibility_points():
    class C:  # minimal check double
        def __init__(self, r): self.kind, self.level, self.result = "cgpa", "mandatory", r
    val, _ = score._eligibility([C("unclear"), C("unclear")])
    assert val == 0.0
    val, _ = score._eligibility([C("satisfied"), C("unclear")])
    assert val == 0.5


def test_class_b_never_reaches_apply_immediately():
    q, _ = score.choose_queue("B", {"state": "rolling", "note": "", "actionable": True}, "winter_2026_27", {"accessible": True}, 99, [], True)
    assert q == "potential_match"


# --- defect 1: closed / expired never actionable ---------------------------------------------------------------------------
def test_passed_dated_deadline_closes_even_when_rolling_is_also_stated():
    reqs = [{"kind": "deadline", "value": {"date": "2026-10-30", "precision": "day", "year_assumed": False}},
            {"kind": "deadline", "value": {"rolling": True}}]
    d = ev.deadline_state(reqs, TODAY)
    assert d["state"] == "closed" and d["actionable"] is False
    q, _ = score.choose_queue("A", d, "winter_2026_27", {"accessible": True}, 99, [], True)
    assert q == "closed"


def test_ended_programme_is_closed_and_unknown_deadline_is_not_actionable():
    assert ev.deadline_state([{"kind": "end", "value": {"date": "2026-04-16"}}], TODAY)["state"] == "closed"
    d = ev.deadline_state([], TODAY)
    assert d["state"] == "unknown" and d["actionable"] is False
    q, _ = score.choose_queue("A", d, "winter_2026_27", {"accessible": True}, 99, [], True)
    assert q == "strong_match"                                       # may be a strong match, but never "apply immediately"


# --- defect 4: no deadline year is invented ---------------------------------------------------------------------------------
def test_yearless_deadline_is_unresolved_not_rolled_forward():
    (d,) = [r for r in extract("Applications are now open for our January cohort - apply here by October 30.", reference=TODAY) if r.kind == "deadline"]
    assert d.value == {"date": None, "month": 10, "day": 30, "year_unresolved": True}
    st = ev.deadline_state([{"kind": "deadline", "value": d.value}, {"kind": "deadline", "value": {"rolling": True}}], TODAY)
    assert st["state"] == "unresolved_year" and st["date"] is None and st["actionable"] is False
    q, _ = score.choose_queue("A", st, "winter_2026_27", {"accessible": True}, 99, [], True)
    assert q != "apply_immediately"


def test_written_year_deadline_still_resolved():
    st = ev.deadline_state([{"kind": "deadline", "value": {"date": "2027-01-15", "precision": "day", "year_assumed": False}}], TODAY)
    assert st["state"] == "open" and st["actionable"] is True and st["days_left"] == 29


# --- defect 3: exact source URL per requirement ------------------------------------------------------------------------------
def test_each_requirement_keeps_the_url_of_its_own_page(client):
    register(client)
    main = "https://www.example-uni.ac.in/srfp/"
    portal = "https://portal.example-uni.ac.in/landing"
    html = capture.page_html("Summer Research Internship 2027", ["Selected students receive a fellowship."],
                             [(portal, ["Deadline: 15 Jan 2027."])])
    with session_scope() as db:
        u = db.scalar(select(m.User))
        r = capture.register(db, u, main, html, "Example University", "https://www.example-uni.ac.in", "browser_capture",
                             extra_pages=[(portal, ["Deadline: 15 Jan 2027."])])
        oid = r["opportunities"][0]["opportunity_id"]
        rows = db.scalars(select(m.OpportunityRequirement).where(m.OpportunityRequirement.opportunity_id == oid)).all()
        dl = [x for x in rows if x.kind == "deadline"]
        assert dl and all(x.source_url == portal for x in dl)
        assert all(x.source_url == main for x in rows if x.kind != "deadline")
        assert {s.url for s in db.scalars(select(m.OpportunitySnapshot)).all()} >= {main, portal}


# ---- M6 (capture pass): defects found while loading real official pages -------------------------------------------------------------
def _kinds(text, title="Programme"):
    from atlas.eligibility import extract as x
    return [(r.kind, r.level, r.value) for r in x.extract(text, title=title)]


def test_spelled_out_age_with_bracketed_number_is_an_age_requirement():
    k = _kinds("Requirements. To participate in the Program, a GSoC Contributor must: be eighteen (18) years of age or older upon registration for the Program;")
    assert ("age", "mandatory", {"min": 18}) in k


def test_eligible_to_work_in_country_is_a_work_authorisation_condition():
    assert any(r[0] == "work_authorisation" and r[1] == "mandatory" for r in _kinds("for the duration of the Program, be eligible to work in the country in which they reside;"))


def test_coding_begins_is_the_programme_start_not_the_application_window():
    from atlas.eligibility import extract as x
    from datetime import date
    assert [r.value["date"] for r in x.extract("2027 Timeline: May 24, 2027: Coding officially begins.", title="GSoC") if r.kind == "start"] == ["2027-05-24"]
    assert not [r for r in x.extract("2027 Timeline: March 15, 2027 - 18:00 UTC: GSoC contributor application period begins.", title="GSoC") if r.kind == "start"]


def test_date_followed_by_deadline_label_is_a_deadline():
    from atlas.eligibility import extract as x
    d = [r.value for r in x.extract("2027 Timeline: March 30, 2027 - 18:00 UTC: GSoC contributor application deadline.", title="GSoC") if r.kind == "deadline"]
    assert d and d[0]["date"] == "2027-03-30"


def test_range_with_year_only_on_second_date_gets_that_year_but_discussion_ranges_are_not_programme_dates():
    from atlas.eligibility import extract as x
    from datetime import date
    r = {k.kind: k.value["date"] for k in x.extract("Spring 2027: Jan 25 – Apr 16, 2027. 20 Hours per Week.", title="Fellowship", reference=date(2026, 12, 17)) if k.kind in ("start", "end")}
    assert r == {"start": "2027-01-25", "end": "2027-04-16"}
    assert not [k for k in x.extract("February 18 - March 14, 2027: Potential contributors discuss application ideas with mentoring organizations.", title="GSoC", reference=date(2026, 12, 17)) if k.kind == "start"]


def test_fluent_alone_is_not_the_ansys_fluent_skill():
    assert not [r for r in _kinds("Candidates must be: Fluent in Python programming.") if r[0] == "skill" and r[2].get("skill") == "cfd"]


def test_discussion_period_range_does_not_create_a_programme_end_date():
    from atlas.eligibility import extract as x
    from datetime import date
    got = [k.kind for k in x.extract("2027 Timeline: February 18 - March 14, 2027: Potential GSoC contributors discuss application ideas with mentoring organizations.", title="GSoC", reference=date(2026, 12, 17))]
    assert "end" not in got and "start" not in got


def test_labelled_deadline_lines_are_facts_not_headings():
    from atlas.eligibility import extract as x
    from datetime import date
    for line in ("Application deadline: March 06, 2026.", "Application deadline: 6 March 2026", "Applications close: March 1, 2027"):
        got = [r.value["date"] for r in x.extract(line, title="Programme", reference=date(2026, 12, 17)) if r.kind == "deadline"]
        assert got, line


def test_unresolved_year_deadline_cannot_outrank_actionable_opportunities():
    from atlas.scoring import score
    assert score.UNRESOLVED_YEAR_CAP <= 25
    q, why = score.choose_queue("B", {"state": "unresolved_year", "actionable": False, "note": "x"}, "unscheduled", {"accessible": True}, 70.0, [], True)
    assert q == "potential_match" and "year" in why
