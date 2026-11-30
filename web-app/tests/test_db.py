"""Tests for the web app's MongoDB helpers (uses a fake in-memory MongoDB)."""

from datetime import datetime, timedelta, timezone

import mongomock
import pytest

from app import db


@pytest.fixture(name="fake_db")
def fixture_fake_db(monkeypatch):
    """Replace the real database with a fake in-memory one."""
    fake = mongomock.MongoClient()["prkitchen"]
    monkeypatch.setattr(db, "get_db", lambda: fake)
    return fake


def add_analyses(fake_db, count):
    """Insert `count` analyses, one minute apart (index 0 is the oldest)."""
    start = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    for i in range(count):
        fake_db["analyses"].insert_one(
            {
                "mode": "line",
                "people_count": i,
                "metadata": {},
                "created_at": start + timedelta(minutes=i),
            }
        )


def test_get_db_uses_configured_name(app):
    """get_db returns the database named in the app config."""
    with app.app_context():
        assert db.get_db().name == app.config["MONGO_DBNAME"]


def test_get_db_reuses_one_client(app):
    """Repeated calls share one MongoClient instead of reconnecting."""
    with app.app_context():
        assert db.get_db().client is db.get_db().client


def test_recent_analyses_newest_first(fake_db):
    """Results come back newest first."""
    add_analyses(fake_db, 3)
    counts = [a["people_count"] for a in db.get_recent_analyses()]
    assert counts == [2, 1, 0]


def test_recent_analyses_respects_limit(fake_db):
    """Only `limit` results are returned."""
    add_analyses(fake_db, 5)
    assert len(db.get_recent_analyses(limit=2)) == 2


def test_recent_analyses_ids_are_strings(fake_db):
    """Ids are converted to strings so templates and JSON can use them."""
    add_analyses(fake_db, 1)
    assert isinstance(db.get_recent_analyses()[0]["_id"], str)


def test_recent_analyses_empty(fake_db):
    """An empty database gives an empty list."""
    assert fake_db["analyses"].count_documents({}) == 0
    assert not db.get_recent_analyses()
