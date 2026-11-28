# Configure the test environment BEFORE importing core (settings is a singleton).
import os
import pathlib
import tempfile

_TMP = tempfile.mkdtemp(prefix="dokkaebi-test-")
os.environ["DOKKAEBI_DATABASE_URL"] = f"sqlite:///{pathlib.Path(_TMP) / 'test.db'}"
os.environ["DOKKAEBI_ALLOW_OPEN_SIGNUP"] = "true"
os.environ["DOKKAEBI_DIGEST_CHAIN"] = ""  # template digests only — tests never hit the network
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("OPENAI_API_KEY", None)

import time  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from core.db import Base, engine  # noqa: E402
from server.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.create_all(engine)
    yield


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def token(client):
    r = client.post("/api/v1/users", json={"username": f"u{int(time.time() * 1000)}{os.getpid()}"})
    assert r.status_code == 201, r.text
    return r.json()["token"]


@pytest.fixture()
def h(token):
    return {"X-Dokkaebi-Token": token}
