"""Tests for the ML client HTTP wrapper (requests is faked)."""

from io import BytesIO
from unittest.mock import Mock

import pytest
import requests
from werkzeug.datastructures import FileStorage

from app import ml_api


@pytest.fixture(name="image")
def fixture_image():
    """An uploaded file as Flask provides it."""
    return FileStorage(
        stream=BytesIO(b"photo bytes"), filename="photo.jpg", content_type="image/jpeg"
    )


@pytest.fixture(name="post")
def fixture_post(monkeypatch):
    """Replace requests.post with a fake that returns a JSON response."""
    response = Mock()
    response.json.return_value = {"id": "abc", "people_count": 3}
    post = Mock(return_value=response)
    monkeypatch.setattr(ml_api.requests, "post", post)
    return post


@pytest.mark.usefixtures("post")
def test_request_detection_returns_json(image):
    """The ML client's JSON response is returned."""
    result = ml_api.request_detection("http://ml:5001", image, "line")
    assert result == {"id": "abc", "people_count": 3}


def test_request_detection_sends_image_and_mode(post, image):
    """The image and mode are posted to /detect with a timeout."""
    ml_api.request_detection("http://ml:5001/", image, "room")
    post.assert_called_once_with(
        "http://ml:5001/detect",
        files={"image": ("photo.jpg", image.stream, "image/jpeg")},
        data={"mode": "room"},
        timeout=ml_api.TIMEOUT_SECONDS,
    )


def test_request_detection_raises_on_error_status(post, image):
    """An error status from the ML client raises a RequestException."""
    post.return_value.raise_for_status.side_effect = requests.HTTPError("400")
    with pytest.raises(requests.RequestException):
        ml_api.request_detection("http://ml:5001", image, "line")


def test_request_detection_raises_when_unreachable(post, image):
    """Connection problems and timeouts propagate as RequestException."""
    post.side_effect = requests.Timeout("too slow")
    with pytest.raises(requests.RequestException):
        ml_api.request_detection("http://ml:5001", image, "line")


def bad_request(post, body):
    """Make the fake ML client answer 400 with ``body`` (None = not JSON)."""
    response = post.return_value
    response.status_code = 400
    if body is None:
        response.json.side_effect = ValueError("not json")
    else:
        response.json.return_value = body
    response.raise_for_status.side_effect = requests.HTTPError("400")


# The exact messages machine-learning-client/ml_client/images.py sends.
@pytest.mark.parametrize(
    "message", ["data is not a valid image", "image data is empty"]
)
def test_invalid_image_from_ml_client(post, image, message):
    """The ML client's invalid-image errors raise InvalidImageError."""
    bad_request(post, {"error": message})
    with pytest.raises(ml_api.InvalidImageError, match="Upload a valid image."):
        ml_api.request_detection("http://ml:5001", image, "line")


@pytest.mark.parametrize("body", [{"error": "mode must be one of ..."}, None])
def test_other_bad_request_is_not_invalid_image(post, image, body):
    """Other 400 responses are plain HTTP errors."""
    bad_request(post, body)
    with pytest.raises(requests.HTTPError):
        ml_api.request_detection("http://ml:5001", image, "line")
