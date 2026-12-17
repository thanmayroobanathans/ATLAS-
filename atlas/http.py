"""Polite HTTP: robots.txt, per-host delay, retries, size cap, SSRF guard, manual redirects.

ATLAS never bypasses access controls: a robots.txt disallow, a 401/403 or a CAPTCHA page means "skip".
"""
from __future__ import annotations

import ipaddress
import logging
import os
import socket
import time
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from .config import settings

log = logging.getLogger("atlas.http")


class FetchError(Exception):
    def __init__(self, kind: str, msg: str, status: int | None = None):
        super().__init__(f"{kind}: {msg}")
        self.status = status
        self.kind = kind  # robots | blocked | http | network | ssrf | toolarge


def _allow_private() -> bool:  # read at call time so tests/deployments can toggle it
    return os.getenv("ATLAS_ALLOW_PRIVATE_HOSTS", "false").lower() == "true"


def check_host_public(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise FetchError("ssrf", f"unsupported URL {url!r}")
    if _allow_private():
        return
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror as e:
        raise FetchError("network", f"cannot resolve {p.hostname}: {e}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise FetchError("ssrf", f"{p.hostname} resolves to non-public address {ip}")


class Fetcher:
    def __init__(self, client: httpx.Client | None = None, recorder=None):
        self.client = client or httpx.Client(timeout=settings.http_timeout, follow_redirects=False,
                                             headers={"User-Agent": settings.user_agent,
                                                      "Accept": "application/json, text/html, application/rss+xml, */*;q=0.5"})
        self._robots: dict[str, RobotFileParser | None] = {}
        self._robots_err: dict[str, FetchError] = {}
        self._last: dict[str, float] = {}
        # optional callable(url, outcome, status=None, detail="", response=None). Called for EVERY get(): success and failure alike.
        self.recorder = recorder

    def close(self):
        self.client.close()

    # -- robots --
    def _robots_for(self, url: str) -> RobotFileParser | None:
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        rp = RobotFileParser()
        try:
            r = self._raw_get(origin + "/robots.txt", check_robots=False)
            if r.status_code in (401, 403):
                rp.disallow_all = True
            elif r.status_code >= 500:
                self._robots[origin] = rp = None  # cannot tell: fail closed below
                return rp
            elif r.status_code >= 400:
                rp.allow_all = True
            else:
                rp.parse(r.text.splitlines())
        except FetchError as e:
            self._robots[origin] = None
            self._robots_err[origin] = e     # keep WHY robots.txt could not be read (network, blocked host...) so it is not misreported
            return None
        self._robots[origin] = rp
        return rp

    def _throttle(self, host: str):
        wait = settings.crawl_delay_seconds - (time.monotonic() - self._last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.monotonic()

    def _raw_get(self, url: str, check_robots: bool = True, max_bytes: int | None = None) -> httpx.Response:
        for hop in range(4):
            check_host_public(url)
            self._throttle(urlparse(url).netloc)
            last = None
            for attempt in range(settings.http_retries + 1):
                try:
                    with self.client.stream("GET", url) as r:
                        body = b""
                        for chunk in r.iter_bytes():
                            body += chunk
                            if len(body) > (max_bytes or settings.max_response_bytes):
                                raise FetchError("toolarge", url)
                        hdrs = [(k, v) for k, v in r.headers.multi_items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
                        resp = httpx.Response(r.status_code, headers=hdrs, content=body, request=r.request)   # body is already decoded: drop the encoding header or it is gunzipped twice
                    if resp.status_code in (429, 503) and attempt < settings.http_retries:
                        time.sleep(min(2 ** attempt, 5) * (1 if settings.crawl_delay_seconds else 0))
                        continue
                    last = resp
                    break
                except httpx.HTTPError as e:
                    last = None
                    err = e
                    if attempt < settings.http_retries:
                        time.sleep(min(2 ** attempt, 5) * (1 if settings.crawl_delay_seconds else 0))
            if last is None:
                raise FetchError("network", f"{url}: {err}")
            if last.status_code in (301, 302, 303, 307, 308) and "location" in last.headers:
                url = urljoin(url, last.headers["location"])
                if check_robots:
                    self._check_robots(url)
                continue
            return last
        raise FetchError("http", "too many redirects")

    def _check_robots(self, url: str):
        rp = self._robots_for(url)
        if rp is None:
            origin = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
            err = self._robots_err.get(origin)
            if err is not None and err.kind in ("network", "ssrf", "toolarge"):
                raise FetchError(err.kind, f"robots.txt for {urlparse(url).netloc} could not be fetched ({err}); nothing was retrieved", err.status)
            raise FetchError("robots", f"cannot read robots.txt for {urlparse(url).netloc}; skipping")
        if not rp.can_fetch(settings.user_agent, url):
            raise FetchError("robots", f"{url} disallowed by robots.txt")

    def _record(self, url, outcome, status=None, detail="", response=None):
        if self.recorder:
            try:
                self.recorder(url, outcome, status, detail, response)
            except Exception:  # noqa: BLE001 - recording must never break retrieval
                log.exception("fetch recorder failed")

    def note(self, url: str, outcome: str, detail: str = "") -> None:
        """Record a retrieval-level finding that is not an HTTP error (e.g. 'unrenderable': the page needs JavaScript)."""
        self._record(url, outcome, None, detail)

    def get(self, url: str, *, max_bytes: int | None = None, defer_record: bool = False) -> httpx.Response:
        """GET a URL if allowed. Raises FetchError otherwise. Never returns non-2xx responses. Every outcome is recorded.
        defer_record: failures are still recorded here, but a SUCCESS is left for the caller to record with record_ok(), so a huge
        response (a whole company job board) can be stored as just the part that was used."""
        try:
            self._check_robots(url)
            r = self._raw_get(url, max_bytes=max_bytes)
            if r.status_code in (401, 403):
                raise FetchError("blocked", f"{url} requires authorisation or blocks bots (HTTP {r.status_code}); skipped", r.status_code)
            if r.status_code >= 400:
                raise FetchError("http", f"{url} returned HTTP {r.status_code}", r.status_code)
        except FetchError as e:
            self._record(url, e.kind, e.status, str(e))
            raise
        if not defer_record:
            self._record(url, "ok", r.status_code, "", r)
        return r

    def record_ok(self, url: str, r: httpx.Response, body: str, detail: str = "") -> None:
        """Record a successful retrieval, storing `body` (the used part of the response) as the snapshot instead of the whole response."""
        trimmed = httpx.Response(r.status_code, headers={"content-type": r.headers.get("content-type", "application/json")},
                                 content=body.encode("utf-8"), request=r.request)
        self._record(url, "ok", r.status_code, detail, trimmed)
