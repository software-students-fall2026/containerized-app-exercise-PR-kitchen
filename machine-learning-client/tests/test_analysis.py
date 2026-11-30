"""Tests for the full analyze-an-image flow."""

import mongomock
import pytest
from bson import ObjectId

from ml_client import analysis, db, detector
from tests.helpers import make_image_bytes

DETECTIONS = [
    {"confidence": 0.9, "box": [1.0, 2.0, 3.0, 4.0]},
    {"confidence": 0.7, "box": [5.0, 6.0, 7.0, 8.0]},
]


@pytest.fixture(name="fake_db")
def fixture_fake_db(monkeypatch):
    """Point get_db() at a mongomock database."""
    database = mongomock.MongoClient()["test"]
    monkeypatch.setattr(db, "get_db", lambda: database)
    return database


@pytest.fixture(name="detections", autouse=True)
def fixture_detections(monkeypatch):
    """Make detect_people() return fixed detections instead of running YOLO."""
    calls = []

    def fake_detect(image):
        calls.append(image)
        return DETECTIONS

    monkeypatch.setattr(detector, "detect_people", fake_detect)
    return calls


def test_analyze_image_returns_result(fake_db):
    """The result has the id, mode, count and metadata."""
    result = analysis.analyze_image(make_image_bytes(size=(64, 48)), "room")
    assert result["mode"] == "room"
    assert result["people_count"] == 2
    assert result["metadata"] == {
        "image": {"width": 64, "height": 48},
        "model": detector.MODEL_PATH,
        "confidence_threshold": detector.CONFIDENCE_THRESHOLD,
        "detections": DETECTIONS,
    }
    assert fake_db.analyses.find_one({"_id": ObjectId(result["id"])})


def test_analyze_image_saves_result(fake_db):
    """What is saved matches what is returned."""
    result = analysis.analyze_image(make_image_bytes(), "line")
    saved = fake_db.analyses.find_one({"_id": ObjectId(result["id"])})
    assert saved["mode"] == "line"
    assert saved["people_count"] == 2
    assert saved["metadata"] == result["metadata"]


def test_analyze_image_rejects_bad_mode_before_detecting(fake_db, detections):
    """An invalid mode fails fast without running the model or saving."""
    with pytest.raises(ValueError, match="mode"):
        analysis.analyze_image(make_image_bytes(), "queue")
    assert not detections
    assert fake_db.analyses.count_documents({}) == 0


def test_analyze_image_rejects_bad_image(fake_db, detections):
    """Invalid image data fails without running the model or saving."""
    with pytest.raises(ValueError, match="not a valid image"):
        analysis.analyze_image(b"not an image", "room")
    assert not detections
    assert fake_db.analyses.count_documents({}) == 0
