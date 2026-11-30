"""Tests for the ML client HTTP endpoints."""

from io import BytesIO
from unittest.mock import Mock

import pytest
from pymongo.errors import PyMongoError

from ml_client import app as app_module

RESULT = {"id": "abc123", "mode": "line", "people_count": 3, "metadata": {}}


@pytest.fixture(name="analyze")
def fixture_analyze(monkeypatch):
    """Replace analyze_image() so no model or database is used."""
    analyze = Mock(return_value=RESULT)
    monkeypatch.setattr(app_module, "analyze_image", analyze)
    return analyze


def post_image(client, data):
    """POST a multipart form to /detect."""
    return client.post("/detect", data=data, content_type="multipart/form-data")


def test_health(client):
    """The health endpoint responds with ok."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_detect_returns_result(client, analyze):
    """A valid upload is analyzed and the saved result is returned."""
    response = post_image(
        client, {"mode": "line", "image": (BytesIO(b"photo bytes"), "photo.jpg")}
    )
    assert response.status_code == 201
    assert response.get_json() == RESULT
    analyze.assert_called_once_with(b"photo bytes", "line")


def test_detect_requires_image(client, analyze):
    """A request without an image is rejected."""
    response = post_image(client, {"mode": "line"})
    assert response.status_code == 400
    assert response.get_json() == {"error": "missing image file"}
    analyze.assert_not_called()


def test_detect_passes_missing_mode_as_empty(client, analyze):
    """A missing mode is passed through so analyze_image() rejects it."""
    post_image(client, {"image": (BytesIO(b"photo bytes"), "photo.jpg")})
    analyze.assert_called_once_with(b"photo bytes", "")


def test_detect_reports_invalid_input(client, analyze):
    """A bad mode or image becomes a 400 with the error message."""
    analyze.side_effect = ValueError("data is not a valid image")
    response = post_image(
        client, {"mode": "room", "image": (BytesIO(b"nope"), "photo.jpg")}
    )
    assert response.status_code == 400
    assert response.get_json() == {"error": "data is not a valid image"}


def test_detect_reports_database_failure(client, analyze):
    """A database error becomes a 503."""
    analyze.side_effect = PyMongoError("write failed")
    response = post_image(
        client, {"mode": "room", "image": (BytesIO(b"photo bytes"), "photo.jpg")}
    )
    assert response.status_code == 503
    assert response.get_json() == {"error": "could not save analysis"}
