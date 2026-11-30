"""Tests for the Flask page routes."""

from io import BytesIO
from unittest.mock import Mock

import pytest
from pymongo.errors import PyMongoError
from requests.exceptions import RequestException

from app import create_app, routes


@pytest.fixture
def app():
    """Create a Flask app configured for testing."""
    return create_app({"TESTING": True, "ML_CLIENT_URL": "http://ml-test:5001"})


@pytest.fixture(name="services")
def mock_services(monkeypatch):
    """Replace the ML and database calls used by the routes."""
    detect = Mock(return_value={"people_count": 4})
    insert = Mock()
    recent = Mock(return_value=[])
    database = Mock()
    database.analyses.insert_one = insert

    monkeypatch.setattr(routes.ml_api, "request_detection", detect)
    monkeypatch.setattr(routes.db, "get_db", Mock(return_value=database))
    monkeypatch.setattr(routes.db, "get_recent_analyses", recent)
    return detect, insert, recent


def post_photo(client, path, fields):
    """Submit a sample upload through Flask's multipart parser."""
    return client.post(
        path,
        data={**fields, "image": (BytesIO(b"sample photo"), "photo.jpg")},
    )


@pytest.mark.parametrize("path", ["/", "/line", "/room"])
def test_get_pages(client, path):
    """Render each page without requiring a photo."""
    assert client.get(path).status_code == 200


@pytest.mark.parametrize(
    ("path", "fields", "saved_fields"),
    [
        (
            "/line",
            {"avg_service_minutes": "1.5"},
            {"people_count": 4, "avg_service_minutes": 1.5, "wait_minutes": 6.0},
        ),
        (
            "/line",
            {"avg_service_minutes": "0"},
            {"people_count": 0, "avg_service_minutes": 0.0, "wait_minutes": 0.0},
        ),
        (
            "/room",
            {"capacity": "5"},
            {"people_count": 4, "capacity": 5, "busyness": "Packed"},
        ),
        (
            "/room",
            {"capacity": ""},
            {"people_count": 0, "capacity": None, "busyness": "Quiet"},
        ),
    ],
)
def test_valid_submission(client, services, path, fields, saved_fields):
    """Send the photo to ML and save the calculated analysis."""
    detect, insert, _ = services
    detect.return_value = {"people_count": saved_fields["people_count"]}

    response = post_photo(client, path, fields)

    assert response.status_code == 200
    detect.assert_called_once()
    url, image, mode = detect.call_args.args
    assert url == "http://ml-test:5001"
    assert image.filename == "photo.jpg"
    assert mode == path[1:]

    insert.assert_called_once()
    record = insert.call_args.args[0]
    assert record["mode"] == mode
    assert record["created_at"].utcoffset().total_seconds() == 0
    for field, value in saved_fields.items():
        assert record[field] == value


@pytest.mark.parametrize("path", ["/line", "/room"])
def test_missing_photo(client, services, path):
    """Reject a submission without a photo before calling ML."""
    detect, insert, _ = services

    assert client.post(path, data={}).status_code == 400
    detect.assert_not_called()
    insert.assert_not_called()


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("/line", {}),
        ("/line", {"avg_service_minutes": "-1"}),
        ("/line", {"avg_service_minutes": "nan"}),
        ("/room", {"capacity": "0"}),
        ("/room", {"capacity": "2.5"}),
    ],
)
def test_invalid_input(client, services, path, fields):
    """Reject invalid form values before starting detection."""
    detect, insert, _ = services

    assert post_photo(client, path, fields).status_code == 400
    detect.assert_not_called()
    insert.assert_not_called()


def test_detection_failure(client, services):
    """Return 502 when the ML service request fails."""
    detect, insert, _ = services
    detect.side_effect = RequestException("ML unavailable")

    assert post_photo(client, "/room", {}).status_code == 502
    insert.assert_not_called()


def test_invalid_detection_result(client, services):
    """Reject an invalid people count from the ML service."""
    detect, insert, _ = services
    detect.return_value = {"people_count": -1}

    assert post_photo(client, "/room", {}).status_code == 502
    insert.assert_not_called()


def test_save_failure(client, services):
    """Return 503 when MongoDB cannot save the analysis."""
    _, insert, _ = services
    insert.side_effect = PyMongoError("Write failed")

    assert post_photo(client, "/room", {}).status_code == 503
    insert.assert_called_once()


def test_history(client, services, monkeypatch):
    """Pass the recent MongoDB records to the history template."""
    _, _, recent = services
    recent.return_value = [{"mode": "room", "people_count": 4}]
    render = Mock(return_value="History")
    monkeypatch.setattr(routes, "render_template", render)

    assert client.get("/history").status_code == 200
    recent.assert_called_once_with()
    render.assert_called_once_with("history.html", analyses=recent.return_value)


def test_history_failure(client, services):
    """Return 503 when MongoDB cannot load history."""
    _, _, recent = services
    recent.side_effect = PyMongoError("Read failed")

    assert client.get("/history").status_code == 503


def test_login_page(client):
    """Login page loads and shows the login form."""
    response = client.get("/login")
    assert response.status_code == 200
    assert b'name="password"' in response.data


def test_line_result_page(client, services):
    """A successful line upload shows the results page with the photo."""
    detect, insert, _ = services

    response = post_photo(client, "/line", {"avg_service_minutes": "1.5"})
    assert response.status_code == 200
    assert b"Estimated wait" in response.data
    assert b"data:" in response.data
    detect.assert_called_once()
    insert.assert_called_once()
