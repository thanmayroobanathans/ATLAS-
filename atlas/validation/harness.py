"""Labelled snapshot evaluation: how often does extraction invent a requirement (false positive) or miss one (false negative)?

A case is a saved page (`<name>.html`) plus gold annotations (`<name>.json`) written by a human reading the page, NOT by running the extractor.
Every case declares its provenance. Only provenance 'live-fetch' (with a recorded fetch) can ever be reported as live validation;
'synthetic-fixture' cases are built by us to exercise page shapes and say nothing about real websites.

Gold format:
  {"provenance": "synthetic-fixture", "type": "...", "url": "...", "reference_date": "YYYY-MM-DD",
   "expect_posting": true, "retrieval_outcome": "ok",
   "fields": {"academic_year": [{"value": {...}, "level": "mandatory"}], "deadline": [{"value": {"date": "..."}}], ...}}
A field that is absent or [] means: the page states nothing about it, so extracting a row for it is a false positive.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path

from ..eligibility.extract import extract
from ..sources.importer import detect

ELIGIBILITY = ["academic_year", "graduation_year", "citizenship", "cgpa", "work_authorisation"]
FACTS = ["deadline", "duration"]
FIELDS = ELIGIBILITY + FACTS
LIVE_PROVENANCE = "live-fetch"


def _canon(kind: str, value: dict, level: str | None) -> str:
    v = dict(value)
    if kind == "deadline":
        v = {"date": v.get("date")}                       # precision/year_assumed are extractor detail, not claims
    if kind == "duration":
        v = {"weeks_min": v.get("weeks_min"), "weeks_max": v.get("weeks_max")}
    if kind == "cgpa":
        v = {k: v[k] for k in ("min", "scale") if k in v}
    if kind == "work_authorisation":
        v = {k: v.get(k) for k in ("countries", "regions", "sponsorship")}
    return json.dumps({"v": v, "l": level if kind in ELIGIBILITY else None}, sort_keys=True)


def load_cases(directory: str | Path) -> list[dict]:
    out = []
    for g in sorted(Path(directory).glob("*.json")):
        gold = json.loads(g.read_text())
        h = g.with_suffix(".html")
        gold["_name"] = g.stem
        gold["_html"] = h.read_text() if h.exists() else None
        out.append(gold)
    return out


def run_case(case: dict) -> dict:
    """-> per-field outcomes for one case. Pure: no database, no network."""
    gold_fields = case.get("fields", {})
    res = {"name": case["_name"], "type": case.get("type", ""), "provenance": case.get("provenance", ""), "items": [], "detected": None, "reason": ""}
    html = case["_html"]
    expect_posting = bool(case.get("expect_posting", True))
    if html is None:                                       # failed retrieval: nothing was read, so nothing can be extracted or missed
        res["retrieval_outcome"] = case.get("retrieval_outcome", "unknown")
        res["detected"] = False
        return res
    jobs, reason = detect(html, case.get("url", "https://example.invalid/"))
    res["detected"], res["reason"] = bool(jobs), reason
    if not jobs:
        return res
    j = jobs[0]
    ref = date.fromisoformat(case["reference_date"]) if case.get("reference_date") else date.today()
    rows = extract(f"{j.title}\n{j.description}", title=j.title, location=j.location, remote_mode=case.get("remote_mode", ""), reference=ref)
    for f in FIELDS:
        got = [(_canon(r.kind, r.value, r.level), r) for r in rows if r.kind == f and r.level != "inferred"]
        want = {_canon(f, g["value"], g.get("level")) for g in gold_fields.get(f, [])}
        got_keys = {k for k, _ in got}
        for k in want & got_keys:
            res["items"].append({"field": f, "outcome": "tp"})
        for k in want - got_keys:
            res["items"].append({"field": f, "outcome": "fn", "gold": json.loads(k),
                                 "got": [json.loads(x) for x in got_keys]})
        for k, r in got:
            if k not in want:
                res["items"].append({"field": f, "outcome": "fp", "got": json.loads(k), "level": r.level, "excerpt": r.excerpt,
                                     "gold": [json.loads(x) for x in want]})
    return res


def evaluate(directory: str | Path) -> dict:
    cases = load_cases(directory)
    results = [run_case(c) for c in cases]
    per = {f: defaultdict(int) for f in FIELDS}
    for r in results:
        for it in r["items"]:
            per[it["field"]][it["outcome"]] += 1
    table = {}
    for f in FIELDS:
        tp, fp, fn = per[f]["tp"], per[f]["fp"], per[f]["fn"]
        table[f] = {"tp": tp, "fp": fp, "fn": fn,
                    "precision": None if tp + fp == 0 else round(tp / (tp + fp), 3),
                    "recall": None if tp + fn == 0 else round(tp / (tp + fn), 3)}
    detection = {"expected_posting": 0, "detected_correctly": 0, "false_positive_postings": 0, "missed_postings": 0, "failed_retrievals": 0}
    for c, r in zip(cases, results):
        if c["_html"] is None:
            detection["failed_retrievals"] += 1
            continue
        if c.get("expect_posting", True):
            detection["expected_posting"] += 1
            detection["detected_correctly" if r["detected"] else "missed_postings"] += 1
        elif r["detected"]:
            detection["false_positive_postings"] += 1
    live = [c["_name"] for c in cases if c.get("provenance") == LIVE_PROVENANCE]
    return {"cases": len(cases), "live_cases": len(live), "live_validated": bool(live),
            "provenance": {p: sum(1 for c in cases if c.get("provenance") == p) for p in sorted({c.get("provenance", "") for c in cases})},
            "fields": table, "posting_detection": detection,
            "false_positives": [{"case": r["name"], **it} for r in results for it in r["items"] if it["outcome"] == "fp"],
            "false_negatives": [{"case": r["name"], **it} for r in results for it in r["items"] if it["outcome"] == "fn"],
            "results": results}


def to_markdown(rep: dict) -> str:
    L = ["# Extraction evaluation on labelled snapshots", "",
         f"Cases: {rep['cases']} ({rep['provenance']}). **Live validation: {'yes' if rep['live_validated'] else 'NO'}**"
         + ("" if rep["live_validated"] else " - every case is a synthetic or saved fixture; these numbers say nothing about real websites."), "",
         "| field | TP | FP | FN | precision | recall |", "|---|---|---|---|---|---|"]
    for f, v in rep["fields"].items():
        L.append(f"| {f} | {v['tp']} | {v['fp']} | {v['fn']} | {v['precision'] if v['precision'] is not None else 'n/a'} | {v['recall'] if v['recall'] is not None else 'n/a'} |")
    d = rep["posting_detection"]
    L += ["", f"Posting detection: {d['detected_correctly']}/{d['expected_posting']} found, {d['missed_postings']} missed, "
          f"{d['false_positive_postings']} false postings, {d['failed_retrievals']} failed retrievals (nothing to read).", ""]
    for title, key in (("False positives (invented or mis-valued claims)", "false_positives"), ("False negatives (missed claims)", "false_negatives")):
        L.append(f"## {title}")
        L += [f"- `{x['case']}` {x['field']}: gold={x.get('gold')} got={x.get('got')}" + (f" excerpt={x['excerpt']!r}" if x.get("excerpt") else "") for x in rep[key]] or ["- none"]
        L.append("")
    return "\n".join(L)
