"""Tests for restaurant names, posted results, the feed, and invalid images."""

from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from pymongo.errors import PyMongoError

from app import ml_api, routes
from tests.test_routes import ANALYSIS_ID, RESTAURANT, USER_ID, post_photo

PUBLISH_URL = f"/analyses/{ANALYSIS_ID}/publish"


@pytest.fixture(name="signed_in_client")
def fixture_signed_in_client(client):
    """A test client with an active login session."""
    with client.session_transaction() as session:
        session["user_id"] = USER_ID
    return client


@pytest.fixture(name="detect", autouse=True)
def fixture_detect(monkeypatch):
    """Fake the ML client so no test calls it for real."""
    detect = Mock(return_value={"id": ANALYSIS_ID, "people_count": 4})
    monkeypatch.setattr(routes.ml_api, "request_detection", detect)
    return detect


@pytest.fixture(name="database")
def fixture_database(monkeypatch):
    """Fake MongoDB and return the fake database."""
    database = Mock()
    database.analyses.update_one.return_value = Mock(matched_count=1)
    database.analyses.aggregate.return_value = []
    monkeypatch.setattr(routes.db, "get_db", Mock(return_value=database))
    return database


@pytest.mark.parametrize("path", ["/line", "/room"])
@pytest.mark.parametrize("name", ["", "   ", "x" * 121])
def test_upload_requires_restaurant_name(
    signed_in_client, database, detect, path, name
):
    """A missing, blank, or too-long name is rejected before detection."""
    fields = {"restaurant_name": name, "avg_service_minutes": "2"}
    response = post_photo(signed_in_client, path, fields)
    assert response.status_code == 400
    assert b"restaurant name" in response.data
    detect.assert_not_called()
    database.analyses.update_one.assert_not_called()


def test_restaurant_name_is_trimmed(signed_in_client, database):
    """Surrounding spaces are removed before saving."""
    post_photo(signed_in_client, "/room", {"restaurant_name": "  Taco Spot  "})
    saved = database.analyses.update_one.call_args.args[1]["$set"]
    assert saved["restaurant_name"] == "Taco Spot"


@pytest.mark.usefixtures("database")
@pytest.mark.parametrize("path", ["/line", "/room"])
def test_result_page_posts_without_asking_name_again(signed_in_client, path):
    """The result names the restaurant and Post needs no extra input."""
    response = post_photo(signed_in_client, path, {"avg_service_minutes": "2"})
    page = response.data.decode()
    assert response.status_code == 200
    assert "Joe&#39;s Pizza" in page
    assert f'action="{PUBLISH_URL}"' in page
    assert 'name="restaurant_name"' not in page


@pytest.mark.parametrize(
    "message", ["data is not a valid image", "image data is empty"]
)
def test_invalid_image_message_shown(signed_in_client, database, detect, message):
    """An image the ML client rejects shows a clear message, not a 502."""
    detect.side_effect = ml_api.InvalidImageError("Upload a valid image.")
    response = post_photo(signed_in_client, "/line", {"avg_service_minutes": "2"})
    assert response.status_code == 400, message
    assert b"Upload a valid image." in response.data
    database.analyses.update_one.assert_not_called()


def share(client, analysis_id=ANALYSIS_ID):
    """Mark ``analysis_id`` as the result this browser may post."""
    with client.session_transaction() as session:
        session["shareable_analysis_id"] = analysis_id


def test_publish_rejects_other_sessions_result(signed_in_client, database):
    """A result from another session cannot be posted."""
    share(signed_in_client, "64b7f0c2a1b2c3d4e5f60000")
    assert signed_in_client.post(PUBLISH_URL).status_code == 403
    database.analyses.update_one.assert_not_called()


def test_publish_rejects_bad_id(signed_in_client, database):
    """An id that is not an ObjectId is not found."""
    share(signed_in_client, "not-an-id")
    assert signed_in_client.post("/analyses/not-an-id/publish").status_code == 404
    database.analyses.update_one.assert_not_called()


def test_publish_database_failure(signed_in_client, database):
    """A database error while posting returns 503."""
    database.analyses.update_one.side_effect = PyMongoError("down")
    share(signed_in_client)
    assert signed_in_client.post(PUBLISH_URL).status_code == 503


def set_posts(database, posts):
    """Make the dashboard query return ``posts``."""
    find = database.analyses.find
    find.return_value.sort.return_value.limit.return_value = posts
    return find


def test_dashboard_shows_lines_and_rooms(client, database):
    """Both posted line waits and room busyness appear on the feed."""
    published = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)
    find = set_posts(
        database,
        [
            {
                "mode": "line",
                "restaurant_name": RESTAURANT,
                "wait_minutes": 12.0,
                "published_at": published,
            },
            {
                "mode": "room",
                "restaurant_name": "Taco Spot",
                "busyness": "Busy",
                "people_count": 18,
                "published_at": published,
            },
        ],
    )

    page = client.get("/dashboard").data.decode()

    assert "Joe&#39;s Pizza" in page
    assert "Estimated wait: 12.0 minutes" in page
    assert 'data-published="2026-11-30T18:00:00+00:00"' in page
    assert "Busyness: Busy (18 people)" in page
    query = find.call_args.args[0]
    assert query["mode"] == {"$in": ["line", "room"]}
    assert query["published_at"] == {"$type": "date"}


def test_dashboard_empty(client, database):
    """An empty feed says nothing has been posted."""
    set_posts(database, [])
    assert b"Nothing has been posted yet." in client.get("/dashboard").data


def test_dashboard_database_failure(client, database):
    """A database error on the feed returns 503."""
    database.analyses.find.side_effect = PyMongoError("down")
    assert client.get("/dashboard").status_code == 503


def test_history_shows_posted_and_private(signed_in_client, monkeypatch):
    """History marks posted results as posted and the rest as private."""
    created = datetime(2026, 11, 30, 18, 0)
    analyses = [
        {
            "mode": "line",
            "restaurant_name": RESTAURANT,
            "wait_minutes": 8.0,
            "created_at": created,
            "published_at": created,
            "user_id": USER_ID,
        },
        {
            "mode": "room",
            "restaurant_name": "Taco Spot",
            "busyness": "Quiet",
            "created_at": created,
            "user_id": USER_ID,
        },
    ]
    monkeypatch.setattr(routes.db, "get_recent_analyses", Mock(return_value=analyses))

    page = signed_in_client.get("/history").data.decode()

    assert page.count("Posted to community feed") == 1
    assert page.count("Private") == 1
    assert page.index("Posted to community feed") < page.index("Taco Spot")
