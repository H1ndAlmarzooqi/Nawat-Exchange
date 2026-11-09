"""Shared test set-up. Integration tests run against a real PostgreSQL (NAWAT_DSN) and wipe it:
each test module starts from an empty schema.

    NAWAT_DSN=... NAWAT_DEMO_PASSWORD=... NAWAT_DATA=../data NAWAT_REPLAY_DELAY=0 pytest
"""

import psycopg
import pytest
from fastapi.testclient import TestClient

from nawat.config import settings


@pytest.fixture(scope="module")
def app():
    with psycopg.connect(settings.dsn, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    from nawat.api import app

    with TestClient(app):
        yield app
