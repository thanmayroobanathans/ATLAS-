"""Detect pages whose content is produced by JavaScript. ATLAS does not run a browser: such a page is recorded as
'unrenderable' and yields nothing, rather than guessing at content that was never seen."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

MIN_VISIBLE = 200
SPA_ROOT = re.compile(r'id=["\'](root|app|__next|__nuxt)["\']', re.I)
NEEDS_JS = re.compile(r"(enable javascript|requires javascript|javascript is (required|disabled)|you need to enable javascript)", re.I)


def needs_javascript(html: str, has_structured_jobs: bool) -> bool:
    if has_structured_jobs:
        return False
    soup = BeautifulSoup(html or "", "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    visible = soup.get_text(" ", strip=True)
    if len(visible) >= MIN_VISIBLE:
        return False
    return bool(SPA_ROOT.search(html or "") or NEEDS_JS.search(html or "") or "<script" in (html or "").lower())
