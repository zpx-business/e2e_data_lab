"""Pytest fixtures backed by an isolated temp SQLite database.

DATABASE_URL is pinned to a throwaway temp file before any app module is
imported, so app/config.py and app/database.py bind their engine to the temp
file and the suite never touches data/dragon.db.
"""

from __future__ import annotations

import os
import tempfile

import pytest

# Set DATABASE_URL before importing app modules so the engine created at import
# time in app/database.py points at the throwaway temp file, not data/dragon.db.
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from ingest.load_seed import load_all  # noqa: E402


def _prepare_database() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        load_all(db)


@pytest.fixture(scope="session", autouse=True)
def seeded_database() -> None:
    _prepare_database()
    yield
    Base.metadata.drop_all(bind=engine)
    try:
        os.unlink(_tmp_db.name)
    except OSError:
        pass


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def db_session():
    with SessionLocal() as session:
        yield session
