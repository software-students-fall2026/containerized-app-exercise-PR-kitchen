"""End-to-end analysis of one uploaded image."""

from . import db, detector
from .images import load_image


def analyze_image(data: bytes, mode: str) -> dict:
    """Count the people in an image, save the result, and return it.

    ``mode`` is ``"line"`` or ``"room"``. Raises ``ValueError`` for an invalid
    mode or image.
    """
    db.validate_mode(mode)
    image = load_image(data)
    detections = detector.detect_people(image)
    metadata = {
        "image": {"width": image.width, "height": image.height},
        "model": detector.MODEL_PATH,
        "confidence_threshold": detector.CONFIDENCE_THRESHOLD,
        "detections": detections,
    }
    result_id = db.save_result(mode, len(detections), metadata)
    return {
        "id": result_id,
        "mode": mode,
        "people_count": len(detections),
        "metadata": metadata,
    }
