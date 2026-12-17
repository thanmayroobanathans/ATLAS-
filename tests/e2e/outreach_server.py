"""Throwaway server for the outreach browser test. Own database, test doubles for discovery, page fetching and Gmail. NEVER sends mail or touches the network.
   python tests/e2e/outreach_server.py   (port 8002; pid in /tmp/atlas_outreach_e2e.pid)"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
DB = "atlas_e2e_outreach"
os.environ["DATABASE_URL"] = f"postgresql+psycopg://atlas:atlas_dev_pw@127.0.0.1:5433/{DB}"
os.environ["ATLAS_ALLOW_REGISTRATION"] = "true"
os.environ["ATLAS_SCHEDULER"] = "false"
os.environ["ATLAS_LOGIN_RATE"] = "1000"

import httpx
import psycopg
import uvicorn

with psycopg.connect("postgresql://atlas:atlas_dev_pw@127.0.0.1:5433/postgres", autocommit=True) as c:
    c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
    c.execute(f"CREATE DATABASE {DB}")

from atlas.main import app  # noqa: E402
from atlas.api import outreach as API  # noqa: E402
from tests.test_outreach import FakeFetcher, FakeGoogle, FakeJson  # noqa: E402

google = FakeGoogle()
app.dependency_overrides[API.get_json_client] = lambda: FakeJson()
app.dependency_overrides[API.get_fetcher] = lambda: FakeFetcher()
app.dependency_overrides[API.get_gmail_transport] = lambda: httpx.MockTransport(google)


@app.get("/__test/sends")
def sends():
    return {"sends": len(google.sends()), "calls": [f"{m} {p}" for m, p in google.calls]}


app.router.routes.insert(0, app.router.routes.pop())    # before the static/SPA mount, which would otherwise swallow it
Path("/tmp/atlas_outreach_e2e.pid").write_text(str(os.getpid()))
uvicorn.run(app, host="127.0.0.1", port=8002, log_level="warning")
