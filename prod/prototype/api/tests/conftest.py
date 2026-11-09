"""Shared test set-up. Integration tests run against a real PostgreSQL (NAWAT_DSN) and wipe it:
each test module starts from an empty schema.

    NAWAT_DSN=... NAWAT_DEMO_PASSWORD=... NAWAT_DATA=../data NAWAT_REPLAY_DELAY=0 pytest
"""

import os
from pathlib import Path

# Test-only settings (not secrets). NAWAT_DSN must point at a throwaway database for the
# integration tests; unit tests never connect.
os.environ.setdefault("NAWAT_DSN", "host=localhost port=5432 dbname=nawat_test user=nawat")
os.environ.setdefault("NAWAT_DEMO_PASSWORD", "test-only-password")
os.environ.setdefault("NAWAT_DATA", str(Path(__file__).resolve().parents[2] / "data"))
os.environ.setdefault("NAWAT_REPLAY_DELAY", "0")

import psycopg  # noqa: E402  (after the environment above)
import pytest  # noqa: E402
from fastapi.testclient import TestClient

from nawat.config import settings  # noqa: E402


@pytest.fixture(scope="module")
def app():
    """The API on an empty database. Integration tests only."""
    with psycopg.connect(settings.dsn, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    from nawat.api import app

    with TestClient(app):
        yield app
