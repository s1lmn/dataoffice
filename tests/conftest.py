"""All tests operate on synthetic input in a temporary single-tenant store."""

import os
import tempfile
import time

import pytest
from fastapi.testclient import TestClient

ROOT = tempfile.TemporaryDirectory(prefix="dataoffice-tests-")
os.environ.update(
    DATAOFFICE_HOME=ROOT.name,
    DATABASE_URL="",
    DEMO="1",
    AUTO_SEED="0",
    WATCH_SECONDS="0",
    SECURE_COOKIE="0",
)
for name in ("ADMIN_PASSWORD", "OPERATOR_PASSWORD", "VIEWER_PASSWORD"):
    os.environ.pop(name, None)

from dataoffice import api, db  # noqa: E402


@pytest.fixture(autouse=True)
def isolated():
    db.migrate()
    with db.tx() as c:
        for entity in reversed(db.meta.sorted_tables):
            if entity not in (db.users, db.revision):
                c.execute(entity.delete())
    api.recent.clear()
    yield


@pytest.fixture
def client():
    with TestClient(api.app) as session:
        yield session


def login(client, role="admin"):
    res = client.post(
        "/login", json={"role": role, "password": "demo-" + role}, headers={"X-DataOffice": "1"}
    )
    assert res.status_code == 200
    client.headers["X-CSRF-Token"] = res.json()["csrf"]
    return res


def task(client, url, data):
    reply = client.post(url, json=data)
    assert reply.status_code == 202, reply.text
    for _ in range(300):
        result = client.get("/jobs/" + reply.json()["job"]).json()
        if result["state"] not in ("queued", "running"):
            assert result["state"] == "done", result
            return result["result"]
        time.sleep(0.05)
    raise AssertionError("Job did not complete")
