import os

# ATLAS_TEST_DATABASE_URL=sqlite:////tmp/atlas_test.db runs the whole suite on SQLite (what the phone uses).
os.environ["DATABASE_URL"] = os.environ.get("ATLAS_TEST_DATABASE_URL", "postgresql+psycopg://atlas:atlas_dev_pw@127.0.0.1:5433/atlas_test")
os.environ["ATLAS_TOPIC_EXPANSION"] = "false"   # never touch the network from the suite; expansion tests switch it on with fakes
os.environ["ATLAS_SCHEDULER"] = "false"   # tests drive the queue explicitly
os.environ["ATLAS_LOGIN_RATE"] = "1000"

import pytest
from fastapi.testclient import TestClient

from sqlalchemy import text

from atlas.db import engine
from atlas.migrate import run_migrations


@pytest.fixture(autouse=True)
def clean_db():
    if engine.dialect.name == "sqlite":
        engine.dispose()
        from atlas.config import settings
        from pathlib import Path
        f = Path(settings.database_url.split("///", 1)[1])
        for suffix in ("", "-wal", "-shm"):
            Path(str(f) + suffix).unlink(missing_ok=True)
    else:
        with engine.begin() as c:   # fresh schema, built by the real migrations on every test
            c.execute(text("DROP SCHEMA public CASCADE"))
            c.execute(text("CREATE SCHEMA public"))
    run_migrations()
    from atlas.api.deps import limiter
    limiter.hits.clear()
    yield


@pytest.fixture
def client():
    from atlas.main import app
    with TestClient(app) as c:
        yield c


def register(client, email="a@example.com", pw="correct-horse-1"):
    r = client.post("/api/auth/register", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def auth(client):
    return register(client)
