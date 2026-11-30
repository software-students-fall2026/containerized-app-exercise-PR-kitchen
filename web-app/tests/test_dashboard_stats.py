"""Tests for the statistics shown on the dashboard."""

from unittest.mock import Mock

from pymongo.errors import PyMongoError

from app import db


def fake_database(monkeypatch, stats_rows):
    """Fake MongoDB with no posts and ``stats_rows`` from the aggregation."""
    database = Mock()
    database.analyses.find.return_value.sort.return_value.limit.return_value = []
    database.analyses.aggregate.return_value = stats_rows
    monkeypatch.setattr(db, "get_db", Mock(return_value=database))
    return database


def test_dashboard_shows_stats(client, monkeypatch):
    """Counts and rounded averages for lines and rooms are shown."""
    fake_database(
        monkeypatch,
        [
            {"_id": "line", "count": 3, "avg_wait_minutes": 9.4666},
            {"_id": "room", "count": 2, "avg_people_count": 11.25},
        ],
    )

    page = " ".join(client.get("/dashboard").data.decode().split())

    assert "By the Numbers" in page
    assert '<span class="stat-value">3</span> lines measured' in page
    assert '<span class="stat-value">9.5 min</span> average wait' in page
    assert '<span class="stat-value">2</span> rooms checked' in page
    assert '<span class="stat-value">11.2</span> people per room' in page


def test_dashboard_stats_with_no_data(client, monkeypatch):
    """With nothing saved, counts are zero and averages are hidden."""
    fake_database(monkeypatch, [])

    page = " ".join(client.get("/dashboard").data.decode().split())

    assert '<span class="stat-value">0</span> lines measured' in page
    assert '<span class="stat-value">0</span> rooms checked' in page
    assert "average wait" not in page
    assert "people per room" not in page


def test_dashboard_stats_database_failure(client, monkeypatch):
    """A database error while loading stats returns 503."""
    database = fake_database(monkeypatch, [])
    database.analyses.aggregate.side_effect = PyMongoError("down")
    assert client.get("/dashboard").status_code == 503


def test_dashboard_stats_singular(client, monkeypatch):
    """A count of one uses the singular word."""
    fake_database(
        monkeypatch,
        [
            {"_id": "line", "count": 1, "avg_wait_minutes": 5.0},
            {"_id": "room", "count": 1, "avg_people_count": 4.0},
        ],
    )

    page = " ".join(client.get("/dashboard").data.decode().split())

    assert '<span class="stat-value">1</span> line measured' in page
    assert '<span class="stat-value">1</span> room checked' in page
