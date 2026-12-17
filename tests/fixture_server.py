"""Local HTTP server that imitates job-board APIs and career pages. Used ONLY by tests."""
import json
import threading

from fixture_sites import ALL as SITES
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GH = {"jobs": [
    {"id": 1, "title": "Software Engineering Intern", "absolute_url": "http://HOST/jobs/1", "location": {"name": "Remote"},
     "content": "&lt;p&gt;Build things with Python and SQL. This is a fully remote internship, 12 weeks.&lt;/p&gt;", "updated_at": "2026-11-01T10:00:00Z"},
    {"id": 2, "title": "Senior Backend Engineer", "absolute_url": "http://HOST/jobs/2", "location": {"name": "Berlin"}, "content": "&lt;p&gt;5+ years&lt;/p&gt;"},
    {"id": 3, "title": "Marketing Internship", "absolute_url": "http://HOST/jobs/3", "location": {"name": "Berlin"},
     "content": "&lt;p&gt;Help with social media and content.&lt;/p&gt;"}]}
LEVER = [
    {"id": "a", "text": "Software Engineering Intern", "hostedUrl": "http://HOST/lever/a", "applyUrl": "http://HOST/lever/a/apply",
     "categories": {"location": "Remote", "commitment": "Internship"}, "descriptionPlain": "Python. Remote.", "createdAt": 1762000000000},
    {"id": "b", "text": "Data Analyst", "hostedUrl": "http://HOST/lever/b", "categories": {"location": "Paris", "commitment": "Full-time"}, "descriptionPlain": "x"}]
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Jobs</title>
<item><title>Policy Research Intern</title><link>http://HOST/rss/1</link><description>&lt;b&gt;Public policy&lt;/b&gt; research in Nairobi</description><pubDate>Mon, 02 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>Office Manager</title><link>http://HOST/rss/2</link><description>x</description></item></channel></rss>"""
JSONLD = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@graph":[
{"@type":"JobPosting","title":"Lab Intern - Materials","url":"http://HOST/c/lab","description":"<p>Thin film deposition.</p>",
 "datePosted":"2026-10-20","employmentType":"INTERN","jobLocation":{"address":{"addressLocality":"Vellore","addressCountry":"IN"}}},
{"@type":"JobPosting","title":"Director of Sales","url":"http://HOST/c/dir","employmentType":"FULL_TIME"}]}</script></head><body>Careers</body></html>"""
LINKS = '<html><body><a href="/c/x">Summer Internship Programme 2027</a><a href="/about">About us</a></body></html>'
INTEREST = "<html><body><h1>Join us</h1><p>No openings right now, but we welcome open applications from students for internships.</p></body></html>"
LAB = "<html><body><p>Our lab studies perovskites. Prospective students are welcome to contact the principal investigator.</p></body></html>"
PLAIN = "<html><body><p>We make widgets.</p></body></html>"


def make_server():
    hits = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _send(self, code, body, ctype="text/html", extra=None):
            host = f"127.0.0.1:{self.server.server_port}"
            data = (body if isinstance(body, str) else json.dumps(body)).replace("LOCALHOST", f"localhost:{self.server.server_port}").replace("HOST", host).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            p = self.path.split("?")[0]
            hits.append(p)
            routes = {
                "/robots.txt": (200, "User-agent: *\nDisallow: /private/\nDisallow: /site/private/\n", "text/plain"),
                "/v1/boards/acme/jobs": (200, GH, "application/json"),
                "/v0/postings/acme": (200, LEVER, "application/json"),
                "/feed.xml": (200, RSS, "application/rss+xml"),
                "/careers": (200, JSONLD, "text/html"),
                "/links": (200, LINKS, "text/html"),
                "/interest": (200, INTEREST, "text/html"),
                "/lab": (200, LAB, "text/html"),
                "/plain": (200, PLAIN, "text/html"),
                "/private/jobs": (200, JSONLD, "text/html"),
                "/locked": (403, "forbidden", "text/html"),
                "/boom": (500, "err", "text/plain"),
            }
            if p == "/offsite-careers":
                return self._send(302, "", extra={"Location": f"http://localhost:{self.server.server_port}/site/contact"})
            if p == "/offsite":
                return self._send(302, "", extra={"Location": f"http://localhost:{self.server.server_port}/site/"})
            if p in self.server.pages:
                return self._send(200, self.server.pages[p], "text/html")
            if p == "/gz/v1/boards/gz/jobs":   # real job boards answer gzip-compressed
                import gzip
                data = gzip.compress(json.dumps(GH).replace("HOST", f"127.0.0.1:{self.server.server_port}").encode())
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data); return
            if p == "/redir":
                return self._send(302, "", extra={"Location": "/careers"})
            code, body, ctype = routes.get(p, (404, "nope", "text/plain"))
            self._send(code, body, ctype)

    srv = ThreadingHTTPServer(("0.0.0.0", 0), H)   # tests only: 127.0.0.x aliases give each fixture org its own "domain"
    srv.pages = {k: v for k, v in SITES.items() if v is not None}   # mutable per server: tests can change a page
    hosts = {"helios": ("127.0.0.1", "/site/"), "sparse": ("127.0.0.2", "/sparse/"), "open": ("127.0.0.3", "/open/"),
             "none": ("127.0.0.4", "/none/"), "spec": ("127.0.0.5", "/spec/"), "offsite": ("127.0.0.6", "/offsite"),
             "helios2": ("127.0.0.7", "/site/"), "offcontact": ("127.0.0.8", "/offsite-careers")}
    srv.url = lambda name: f"http://{hosts[name][0]}:{srv.server_port}{hosts[name][1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, hits
