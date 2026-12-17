#!/usr/bin/env python3
"""Load every captures/*.txt into ATLAS as browser_capture snapshots + opportunities (idempotent).
File format: '#key: value' header lines (url, company, website, title, location, apply_url, read, area, windows, note), then the captured
text, one paragraph per line; a line '#page: <url>' starts a further official page whose text follows. Text must be copied from the page."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import select  # noqa: E402

from atlas import models as m  # noqa: E402
from atlas.db import session_scope  # noqa: E402
from atlas.sources import capture  # noqa: E402


def parse(path):
    hdr, main, pages, cur = {}, [], [], None
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        if raw.startswith("#page:"):
            cur = (raw[6:].strip(), []); pages.append(cur); continue
        if raw.startswith("#") and cur is None and not main:
            k, _, v = raw[1:].partition(":"); hdr[k.strip()] = v.strip(); continue
        (cur[1] if cur else main).append(raw.strip())
    return hdr, main, [(u, ls) for u, ls in pages]


def main():
    d = Path(__file__).resolve().parent.parent / "captures"
    with session_scope() as db:
        u = db.scalar(select(m.User))
        for f in sorted(d.glob("*.txt")):
            h, text, pages = parse(f)
            html = capture.page_html(h["title"], text, pages)
            r = capture.register(db, u, h["url"], html, h["company"], h.get("website", ""), "browser_capture", extra_pages=pages,
                                 force_title=h["title"], location=h.get("location", ""), apply_url=h.get("apply_url", ""))
            print(f.name, [o["opportunity_id"] for o in r["opportunities"]], r["reason"])


if __name__ == "__main__":
    main()
