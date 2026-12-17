"""Browser test of the Outreach workspace against tests/e2e/outreach_server.py (throwaway DB, fake sources, fake Gmail).
   python tests/e2e/outreach_e2e.py http://127.0.0.1:8002"""
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1].rstrip("/")
SHOTS = Path(__file__).resolve().parent.parent.parent / "docs" / "screenshots"
EMAIL, PW = "e2e@example.com", "e2e-password-123"
R: list[tuple[str, bool, str]] = []


def step(name):
    def deco(fn):
        try:
            fn(); R.append((name, True, "")); print("PASS", name)
        except Exception as e:  # noqa: BLE001
            R.append((name, False, str(e).splitlines()[0][:300])); print("FAIL", name, "->", str(e).splitlines()[0][:300])
    return deco


tok = httpx.post(BASE + "/api/auth/register", json={"email": EMAIL, "password": PW}).json()["token"]
H = {"Authorization": f"Bearer {tok}"}
httpx.put(BASE + "/api/profile", headers=H, json={"full_name": "Asha Test", "university": "VIT Vellore", "degree": "B.Tech Mechanical Engineering"})
httpx.post(BASE + "/api/projects", headers=H, json={"title": "Robot arm RL controller", "url": "https://example.org/rl",
           "description": "Trained a reinforcement learning policy to control a simulated robot arm.", "skills": ["reinforcement learning", "python"]})

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--disable-background-networking", "--disable-sync", "--disable-component-update", "--no-first-run"])
    page = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errors: list[str] = []

    @step("sign in")
    def _():
        page.goto(BASE + "/")
        page.get_by_label("Email").fill(EMAIL); page.get_by_label("Password").fill(PW)
        page.get_by_role("button", name="Sign in").click()
        expect(page.get_by_role("heading", name="Intelligence overview")).to_be_visible(timeout=15000)
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

    @step("existing screens still open from the nav, and Outreach is listed")
    def _():
        nav = page.get_by_role("navigation", name="Main")
        for name in ("Opportunities", "Organisations", "Research", "Capability", "Contributions", "Settings"):
            nav.get_by_role("link", name=name).click(); page.wait_for_load_state("networkidle")
            assert page.get_by_role("heading").first.is_visible()
        nav.get_by_role("link", name="Outreach").click()
        expect(page.get_by_role("heading", name="Outreach intelligence")).to_be_visible()

    @step("empty state, then create a campaign and run discovery: result is labelled not live")
    def _():
        expect(page.get_by_text("No organisations yet")).to_be_visible()
        page.get_by_label("Name").fill("RL robotics"); page.get_by_label("What are you looking for?").fill("reinforcement learning robot manipulation research internship")
        page.get_by_role("button", name="Create campaign").click()
        page.get_by_role("button", name="Run discovery").click()
        expect(page.get_by_text("NOT live data")).to_be_visible(timeout=10000)
        expect(page.get_by_role("link", name="North Lab")).to_be_visible()
        expect(page.get_by_text("not live-checked").first).to_be_visible()
        page.wait_for_load_state("networkidle"); page.screenshot(path=str(SHOTS / "21-outreach-orgs.png"), full_page=True)

    @step("research the official site: a published contact appears, with its source")
    def _():
        page.get_by_role("link", name="North Lab").click()
        page.get_by_role("button", name="Research their official site").click()
        expect(page.get_by_text("students@northlab.org")).to_be_visible(timeout=10000)
        expect(page.get_by_text("published by them").first).to_be_visible()
        page.wait_for_load_state("networkidle"); page.screenshot(path=str(SHOTS / "22-outreach-org.png"), full_page=True)

    @step("evidence check supports a message and a draft is written")
    def _():
        page.get_by_role("button", name="Check the evidence for a message").click()
        expect(page.get_by_text("supported", exact=True).first).to_be_visible(timeout=10000)
        page.get_by_role("button", name="Write a draft to students@northlab.org").click()
        expect(page.get_by_role("heading", name="Draft")).to_be_visible(timeout=10000)
        expect(page.get_by_text("Where each sentence comes from")).to_be_visible()
        assert "Robot arm RL controller" in page.locator("textarea").first.input_value()
        page.wait_for_load_state("networkidle"); page.screenshot(path=str(SHOTS / "23-outreach-draft.png"), full_page=True)

    @step("approval requires reading it; sending is blocked and explained while Gmail is not connected")
    def _():
        approve = page.get_by_role("button", name="Approve this message")
        expect(approve).to_be_disabled()
        page.get_by_text("I have read this exact message and the recipient.").click()
        expect(approve).to_be_enabled(); approve.click()
        expect(page.get_by_text("Gmail is not connected")).to_be_visible(timeout=10000)
        expect(page.get_by_role("button", name="Send to students@northlab.org")).to_be_disabled()
        assert httpx.get(BASE + "/__test/sends").json()["sends"] == 0

    @step("editing an approved message withdraws the approval")
    def _():
        page.locator("textarea").first.fill(page.locator("textarea").first.input_value() + "\nP.S. Thank you.")
        page.get_by_role("button", name="Save edits").click()
        expect(page.locator("strong", has_text="draft").first).to_be_visible(timeout=10000)
        expect(page.get_by_role("button", name="Approve this message")).to_be_visible()

    @step("connect Gmail (test double), approve again, send once after an explicit confirmation")
    def _():
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Outreach").click()
        page.get_by_role("tab", name="Safety and Gmail").click()
        page.get_by_label("Client ID").fill("client-id-123456"); page.get_by_label("Client secret").fill("secret-xyz")
        page.get_by_role("button", name="Save client").click()
        expect(page.get_by_role("button", name="Authorise in Google")).to_be_visible(timeout=10000)
        url = httpx.get(BASE + "/api/outreach/gmail/authorize", headers=H, params={"redirect_uri": "http://localhost:8000/oauth-return"}).json()["url"]
        state = parse_qs(urlparse(url).query)["state"][0]
        page.get_by_label("Address Google sent you to").fill(f"http://localhost:8000/oauth-return?code=abc&state={state}")
        page.get_by_role("button", name="Finish connecting").click()
        expect(page.get_by_text("me@gmail.test")).to_be_visible(timeout=10000)
        page.get_by_label("Minimum seconds between sends").fill("30")
        page.get_by_label("Minimum seconds between sends").blur()
        page.wait_for_load_state("networkidle"); page.screenshot(path=str(SHOTS / "24-outreach-safety.png"), full_page=True)
        page.get_by_role("tab", name="Drafts").click()
        page.locator("ul.list a").first.click()
        page.get_by_text("I have read this exact message and the recipient.").click()
        page.get_by_role("button", name="Approve this message").click()
        send = page.get_by_role("button", name="Send to students@northlab.org")
        expect(send).to_be_enabled(timeout=10000)
        dialogs: list[str] = []
        page.once("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
        send.click(); page.wait_for_timeout(500)
        assert dialogs and "cannot be undone" in dialogs[0]
        assert httpx.get(BASE + "/__test/sends").json()["sends"] == 0, "dismissing the confirmation must not send"
        page.once("dialog", lambda d: d.accept())
        send.click()
        expect(page.get_by_text("Gmail message msg1")).to_be_visible(timeout=10000)
        assert httpx.get(BASE + "/__test/sends").json()["sends"] == 1

    @step("sent is not success: record a reply and outcome, results update")
    def _():
        expect(page.get_by_text("Sent is not success")).to_be_visible()
        page.get_by_label("Reply").select_option("positive"); page.get_by_label("Outcome").select_option("interview")
        page.get_by_role("button", name="Record").click()
        page.get_by_role("link", name="← Drafts").click(); page.get_by_role("tab", name="Results").click()
        expect(page.get_by_text("Interview invitations")).to_be_visible()
        page.wait_for_load_state("networkidle"); page.screenshot(path=str(SHOTS / "25-outreach-results.png"), full_page=True)

    @step("suppression list: add a domain, then remove it")
    def _():
        page.get_by_role("tab", name="Safety and Gmail").click()
        page.get_by_label("Value").fill("blocked.example"); page.get_by_role("button", name="Never contact").click()
        expect(page.get_by_text("blocked.example")).to_be_visible(timeout=10000)
        page.get_by_role("button", name="Remove").click()
        expect(page.get_by_text("Nobody suppressed")).to_be_visible(timeout=10000)

    @step("no horizontal overflow at 820px and 390px on the outreach screens")
    def _():
        for w in (820, 390):
            page.set_viewport_size({"width": w, "height": 900})
            for tab in ("orgs", "drafts", "safety", "metrics"):
                page.goto(f"{BASE}/#/outreach?tab={tab}"); page.wait_for_load_state("networkidle")
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), (w, tab)

    @step("no console or page errors during the whole run")
    def _():
        assert not errors, errors[:3]

    b.close()

failed = [r for r in R if not r[1]]
Path(__file__).resolve().parent.parent.parent.joinpath("docs", "E2E_RESULTS_outreach.txt").write_text(
    "Outreach browser test (headless Chrome vs throwaway DB, fake sources, fake Gmail; no real network or email)\n" + "\n".join(f"{'PASS' if ok else 'FAIL'}  {n}{'  -> ' + e if e else ''}" for n, ok, e in R) + f"\n\n{len(R) - len(failed)}/{len(R)} passed\n")
print(f"{len(R) - len(failed)}/{len(R)} passed")
sys.exit(1 if failed else 0)
