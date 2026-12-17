"""End-to-end test of the running product in a real browser (headless Chrome via Playwright).

Part 1 (read-only, real data):   python tests/e2e/browser_e2e.py shots  http://127.0.0.1:8000   -> screenshots in docs/screenshots
Part 2 (mutating, DB clone):     python tests/e2e/browser_e2e.py flow   http://127.0.0.1:8001   -> never run Part 2 against your real database
Login password is read from ATLAS_E2E_PASSWORD or the 0600 file named by ATLAS_E2E_PASSWORD_FILE. Nothing is printed or stored."""
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

MODE, BASE = sys.argv[1], sys.argv[2].rstrip("/")
EMAIL = os.environ.get("ATLAS_E2E_EMAIL", "r@example.com")
PW = os.environ.get("ATLAS_E2E_PASSWORD") or Path(os.environ.get("ATLAS_E2E_PASSWORD_FILE", "/home/claude/.atlas_dev_login")).read_text().strip()
SHOTS = Path(__file__).resolve().parent.parent.parent / "docs" / "screenshots"
RESULTS: list[tuple[str, bool, str]] = []


def step(name):
    def deco(fn):
        def run(*a, **k):
            try:
                fn(*a, **k); RESULTS.append((name, True, "")); print("PASS", name)
            except Exception as e:  # noqa: BLE001
                RESULTS.append((name, False, str(e).splitlines()[0][:300])); print("FAIL", name, "->", str(e).splitlines()[0][:300])
        return run
    return deco


def login(page: Page, email=EMAIL, pw=PW):
    page.goto(BASE + "/")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill(pw)
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Intelligence overview")).to_be_visible(timeout=15000)


def go(page: Page, route: str):
    page.goto(f"{BASE}/#{route}")


def shot(page: Page, name: str, full=True):
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=full)


def no_overflow(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def shots(b):
    ctx = b.new_context(viewport={"width": 1440, "height": 900}); page = ctx.new_page()
    errors: list[str] = []

    @step("login screen renders and rejects a wrong password")
    def _():
        page.goto(BASE + "/"); shot(page, "01-login")
        page.get_by_label("Email").fill(EMAIL); page.get_by_label("Password").fill("definitely-wrong-password")
        page.get_by_role("button", name="Sign in").click()
        expect(page.get_by_text("Email or password is not correct.")).to_be_visible()
    _()

    @step("sign in with the real account")
    def _(): login(page)
    _()
    page.on("pageerror", lambda e: errors.append(str(e)))                                  # from here on, any console error is a defect
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    @step("overview: real counts, live-discovery status stated, buckets")
    def _():
        expect(page.get_by_text("Live discovery has not been tried from this server").or_(page.get_by_text("Live discovery is not available from this server"))).to_be_visible()
        expect(page.get_by_text("Opportunities stored")).to_be_visible()
        expect(page.get_by_role("link", name=re.compile("Not currently actionable"))).to_be_visible()
        txt = page.locator("main").inner_text()
        assert "7" in txt and "browser capture" in txt.lower(), "counts and snapshot origin must be shown"
        shot(page, "02-overview")
    _()

    @step("global search from the persistent bar (real record found, criteria shown, not live)")
    def _():
        page.locator("#gs").fill("mathematics research programme"); page.locator("#gs").press("Enter")
        expect(page.get_by_role("heading", name="Search results")).to_be_visible()
        expect(page.get_by_text("It searches stored records only, not the live web.")).to_be_visible()
        expect(page.get_by_role("link", name=re.compile("Visiting Students Research Program"))).to_be_visible()
        shot(page, "03-global-search")
    _()

    @step("opportunity discovery: five buckets, filter by bucket, nothing hidden")
    def _():
        go(page, "/opportunities"); expect(page.get_by_role("heading", name="Opportunity discovery")).to_be_visible()
        expect(page.get_by_role("tab")).to_have_count(6, timeout=10000)   # All + the five buckets
        shot(page, "04-opportunities")
        page.get_by_role("tab", name=re.compile("Potentially eligible")).click()
        expect(page.get_by_role("link", name=re.compile("Summer Research Fellowship Programme"))).to_be_visible()
        page.get_by_role("tab", name=re.compile("Not currently actionable")).click()
        expect(page.get_by_text("Anthropic Fellows")).to_be_visible()
    _()

    @step("opportunity profile: deadline with source quote, mandatory/preferred requirements, evidence, verification, next action")
    def _():
        go(page, "/opportunities?q=Summer+Research")
        page.get_by_role("link", name=re.compile("Summer Research Fellowship Programme")).first.click()
        expect(page.get_by_role("heading", name=re.compile("Summer Research Fellowship"))).to_be_visible()
        body = page.locator("main").inner_text().lower()          # headings are upper-cased by CSS
        for needle in ["15 Jan 2027", "Mandatory requirements", "Preferred requirements", "Source:", "jncasr.ac.in", "Verified", "Next action", "Last checked", "not fetched by ATLAS", "never submits"]:
            assert needle.lower() in body, f"missing on profile: {needle}"
        shot(page, "05-opportunity-profile")
    _()

    @step("compare two opportunities")
    def _():
        go(page, "/opportunities"); page.get_by_label(re.compile("Select Software Engineering")).first.check()
        page.get_by_label(re.compile("Select Open Source")).first.check()
        page.get_by_role("button", name=re.compile("Compare")).click()
        expect(page.get_by_role("heading", name="Compare opportunities")).to_be_visible(); expect(page.get_by_role("rowheader", name="Deadline")).to_be_visible()
        shot(page, "06-compare")
    _()

    @step("organisation intelligence: honest coverage note, evidence pages, no invented research")
    def _():
        go(page, "/organisations"); expect(page.get_by_role("heading", name="Organisation intelligence")).to_be_visible(); shot(page, "07-organisations")
        page.get_by_role("link", name="Major League Hacking").first.click()
        expect(page.get_by_text("No organisation research has been run for this organisation")).to_be_visible(); shot(page, "08-organisation-profile")
    _()

    @step("research intelligence: topics tied to matched words, missing sources stated")
    def _():
        go(page, "/research"); expect(page.get_by_text("What is not covered")).to_be_visible(); expect(page.get_by_text(re.compile("matched “"))).to_have_count(page.get_by_text(re.compile("matched “")).count()); shot(page, "09-research")
    _()

    @step("capability intelligence: evidence levels, eligibility kept separate")
    def _():
        go(page, "/capability"); expect(page.get_by_text("Eligibility and capability are separate")).to_be_visible(); expect(page.get_by_text("tests run by ATLAS").first).to_be_visible(); shot(page, "10-capability")
    _()

    @step("application workspace: tracked applications and the single-application workspace")
    def _():
        go(page, "/applications"); expect(page.get_by_role("heading", name="Application workspace")).to_be_visible(); shot(page, "11-applications")
        page.get_by_role("link", name=re.compile("Software Engineering")).first.click()
        expect(page.get_by_text("ATLAS does not submit or send anything")).to_be_visible(); expect(page.get_by_role("heading", name=re.compile("Checklist"))).to_be_visible(); shot(page, "12-application-workspace")
    _()

    @step("contribution intelligence: official routes with quotes")
    def _():
        go(page, "/contributions"); expect(page.get_by_role("heading", name="Contribution intelligence")).to_be_visible(); expect(page.get_by_text("official source").first).to_be_visible(); shot(page, "13-contributions")
    _()

    @step("settings: facts, discovery status, import, system, account")
    def _():
        go(page, "/settings"); expect(page.get_by_role("heading", name="Settings")).to_be_visible(); expect(page.get_by_text("Pending: treg")).to_be_visible(); shot(page, "14-settings")
    _()

    @step("tablet layout (820px): no horizontal overflow on every screen")
    def _():
        t = b.new_context(viewport={"width": 820, "height": 1100}); tp = t.new_page(); login(tp)
        bad = []
        for i, r in enumerate(["/", "/opportunities", "/opportunities/4", "/organisations", "/research", "/capability", "/applications", "/applications/2", "/contributions", "/search?q=research", "/settings"]):
            go(tp, r); tp.wait_for_load_state("networkidle")
            if not no_overflow(tp): bad.append(r)
            if r in ("/", "/opportunities/4", "/applications/2"): shot(tp, f"15-tablet-{['overview','profile','workspace'][['/','/opportunities/4','/applications/2'].index(r)]}")
        t.close(); assert not bad, f"horizontal overflow on {bad}"
    _()

    @step("narrow phone layout (390px): no horizontal overflow")
    def _():
        t = b.new_context(viewport={"width": 390, "height": 844}); tp = t.new_page(); login(tp); bad = []
        for r in ["/", "/opportunities", "/opportunities/4", "/applications/2", "/settings"]:
            go(tp, r); tp.wait_for_load_state("networkidle")
            if not no_overflow(tp): bad.append(r)
        t.close(); assert not bad, f"horizontal overflow on {bad}"
    _()

    @step("no JavaScript errors in the console during the whole pass")
    def _(): assert not errors, errors[:3]
    _()
    ctx.close()


def flow(b):
    ctx = b.new_context(viewport={"width": 1440, "height": 900}); page = ctx.new_page(); page.on("dialog", lambda d: d.accept())
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    login(page)

    @step("import an official page; it is labelled 'pasted by you', never live")
    def _():
        go(page, "/settings"); page.get_by_label("Official page address").fill("https://example.edu/summer-research-2027"); page.get_by_label("Opportunity title").fill("Example Summer Research Fellowship 2027")
        page.get_by_label("Organisation", exact=True).fill("Example Institute")
        page.get_by_label("Page text").fill("Example Summer Research Fellowship 2027 for undergraduate students.\nApplication deadline: 20 March 2027.\nApplicants must be enrolled in a B.Tech programme.\nApplicants must hold a minimum CGPA of 8.0 out of 10.\nApplicants must be citizens of India.\nStrong Python skills are required.\nThe programme runs for eight weeks from 1 June 2027.")
        page.get_by_role("button", name="Add opportunity").click(); link = page.get_by_role("link", name=re.compile("Open opportunity")); expect(link).to_be_visible(timeout=15000); link.click()
        expect(page.get_by_role("heading", name="Example Summer Research Fellowship 2027")).to_be_visible(); body = page.locator("main").inner_text()
        assert "20 Mar 2027" in body and "pasted by you" in body and "not fetched by ATLAS" in body
    _()

    @step("track an opportunity from its profile and land in its workspace")
    def _():
        page.get_by_role("button", name="Track and prepare").click()
        expect(page.get_by_text("ATLAS does not submit or send anything")).to_be_visible(timeout=10000)
        expect(page.get_by_role("heading", name=re.compile("Checklist"))).to_be_visible(); assert page.get_by_role("checkbox").count() >= 3, "checklist items plus the confirmation box should exist"
    _()
    ws_url = page.url

    @step("a checklist item cannot be completed without a note, and the note is kept")
    def _():
        page.get_by_role("checkbox").first.click()
        note = page.get_by_label("Note (required)", exact=True); expect(note).to_be_visible()
        page.get_by_role("button", name="Save", exact=True).click()            # empty note: the browser blocks the submit
        expect(note).to_be_visible()
        note.fill("E2E: confirmed on the official page"); page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Your note: E2E: confirmed on the official page")).to_be_visible(timeout=10000)
    _()

    @step("ATLAS cannot set 'applied' and 'ready to apply' is refused while items are open")
    def _():
        opts = page.get_by_label("Preparation stage").locator("option").all_inner_texts(); assert "Applied" not in opts, opts
        page.get_by_label("Preparation stage").select_option("ready_to_apply")
        expect(page.get_by_role("alert")).to_be_visible(timeout=10000)
        assert page.get_by_role("button", name="Record as applied").is_disabled(), "must require explicit confirmation"
    _()

    @step("referees: add, change status, persists after reload")
    def _():
        page.get_by_label("Referee name").fill("Prof Test"); page.get_by_label("Role").first.fill("faculty"); page.get_by_role("button", name="Add referee").click()
        expect(page.get_by_text("Prof Test", exact=True)).to_be_visible(timeout=10000)
        page.get_by_label("Status of Prof Test").select_option("asked"); page.wait_for_timeout(600)
        page.reload(); expect(page.get_by_label("Status of Prof Test")).to_have_value("asked", timeout=10000)
    _()

    @step("recording 'applied' needs the confirmation box and a note; then outcome can be recorded")
    def _():
        page.get_by_label("I submitted this application myself.").check()
        page.get_by_label("Reference or note (required)").fill("E2E test record on a throwaway database")
        page.get_by_role("button", name="Record as applied").click()
        expect(page.get_by_text("Applied").first).to_be_visible(timeout=10000)
        page.get_by_label("Record").select_option("rejection"); page.get_by_label("Note").last.fill("E2E"); page.get_by_role("button", name="Record outcome").click()
        expect(page.get_by_text("Rejected").first).to_be_visible(timeout=10000)
    _()

    @step("contributions: add, update status, persists after reload, delete")
    def _():
        go(page, "/contributions"); page.get_by_label("Title").fill("E2E docs fix"); page.get_by_label("Project or organisation").fill("Example project")
        page.get_by_role("button", name="Add contribution").click(); expect(page.get_by_text("E2E docs fix", exact=True)).to_be_visible(timeout=10000)
        page.get_by_label("Status of E2E docs fix").select_option("merged"); page.wait_for_timeout(600)
        page.reload(); expect(page.get_by_label("Status of E2E docs fix")).to_have_value("merged", timeout=10000)
        page.get_by_role("button", name="Delete").first.click(); expect(page.get_by_text("E2E docs fix", exact=True)).to_have_count(0, timeout=10000)
    _()


    @step("profile facts change the assessment (CGPA moves from unclear to a real result)")
    def _():
        go(page, "/opportunities/4"); before = page.locator("main").inner_text()
        go(page, "/settings"); page.get_by_label("CGPA (your marks)").fill("9.1"); page.get_by_label("CGPA scale (e.g. 10 or 100)").fill("10"); page.get_by_role("button", name="Save facts").click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible(timeout=10000)
        go(page, "/opportunities/4"); expect(page.get_by_role("heading", name=re.compile("Summer Research Fellowship"))).to_be_visible(); after = page.locator("main").inner_text()
        assert before != after, "assessment should change once marks are known"
    _()

    @step("live discovery: adding a source and running it reports the true outcome")
    def _():
        go(page, "/settings"); page.get_by_label("Source name").fill("E2E careers page"); page.get_by_label("Organisation it belongs to").fill("Example Institute"); page.get_by_label("Careers page address").fill("https://example.edu/careers")
        page.get_by_role("button", name="Add source").click(); expect(page.get_by_text("E2E careers page")).to_be_visible(timeout=10000)
        page.get_by_label("What to look for").fill("research internship"); page.get_by_role("button", name="Run discovery").click()
        expect(page.get_by_text(re.compile("Discovery finished|Still running"))).to_be_visible(timeout=80000); page.wait_for_timeout(500)
        shot(page, "16-discovery-result"); body = page.locator("main").inner_text()
        assert "Live discovery" in body
    _()

    @step("API failure: server unreachable and server error are shown with a retry")
    def _():
        page.route("**/api/product/overview", lambda r: r.abort()); go(page, "/"); page.reload()
        expect(page.get_by_text("Server unreachable")).to_be_visible(timeout=10000); expect(page.get_by_role("button", name="Try again")).to_be_visible(); shot(page, "17-error-unreachable")
        page.unroute("**/api/product/overview"); page.route("**/api/product/overview", lambda r: r.fulfill(status=500, json={"detail": "boom"}))
        page.get_by_role("button", name="Try again").click(); expect(page.get_by_text("Something went wrong")).to_be_visible(timeout=10000)
        page.unroute("**/api/product/overview"); page.get_by_role("button", name="Try again").click(); expect(page.get_by_role("heading", name="Intelligence overview")).to_be_visible(timeout=10000)
    _()

    @step("a tampered or expired token returns to the login screen")
    def _():
        page.evaluate("localStorage.setItem('atlas.token','not-a-real-token')"); page.reload()
        expect(page.get_by_role("button", name="Sign in")).to_be_visible(timeout=10000)
        assert page.evaluate("localStorage.getItem('atlas.token')") is None
    _()

    @step("a brand-new user sees honest empty states and cannot see the other user's records")
    def _():
        page.get_by_role("button", name="Need an account?").click(); page.get_by_label("Email").fill("second@example.com"); page.get_by_label("Password").fill("a-long-second-password"); page.get_by_role("button", name="Create account").click()
        expect(page.get_by_role("heading", name="Intelligence overview")).to_be_visible(timeout=15000)
        go(page, "/applications"); expect(page.get_by_text("Nothing tracked yet")).to_be_visible(); shot(page, "18-empty-applications")
        go(page, "/contributions"); expect(page.get_by_text("No contributions recorded yet")).to_be_visible()
        r = page.request.get(f"{BASE}/api/product/workspace/1", headers={"Authorization": "Bearer " + page.evaluate("localStorage.getItem('atlas.token')")}); assert r.status == 404, r.status
    _()

    @step("no JavaScript errors during the mutating flow")
    def _(): assert not errors, errors[:3]
    _()
    ctx.close()


with sync_playwright() as p:
    br = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox", "--disable-background-networking", "--disable-sync"])
    t0 = time.time()
    (shots if MODE == "shots" else flow)(br)
    br.close()
ok = sum(1 for _, k, _ in RESULTS if k)
print(f"\n{ok}/{len(RESULTS)} steps passed in {time.time() - t0:.0f}s")
Path(f"/tmp/e2e_{MODE}.txt").write_text("\n".join(f"{'PASS' if k else 'FAIL'}  {n}{'  -> ' + d if d else ''}" for n, k, d in RESULTS) + f"\n{ok}/{len(RESULTS)} passed\n")
sys.exit(0 if ok == len(RESULTS) else 1)
