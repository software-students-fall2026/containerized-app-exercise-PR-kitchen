"""Client for the machine-learning-client HTTP service."""

import requests

TIMEOUT_SECONDS = 60
INVALID_IMAGE_ERRORS = {"data is not a valid image", "image data is empty"}


class InvalidImageError(requests.exceptions.RequestException):
    """The ML service rejected the upload as an invalid image."""


def request_detection(ml_client_url: str, image_file, mode: str) -> dict:
    """POST an image to the ML client's /detect endpoint and return its JSON.

    ``image_file`` is the uploaded ``FileStorage`` from the form. Raises a
    ``requests`` ``RequestException`` if the ML client is unreachable, returns
    an error status, or does not send back JSON.
    """
    response = requests.post(
        f"{ml_client_url.rstrip('/')}/detect",
        files={"image": (image_file.filename, image_file.stream, image_file.mimetype)},
        data={"mode": mode},
        timeout=TIMEOUT_SECONDS,
    )
    if response.status_code == 400:
        try:
            payload = response.json()
        except ValueError:
            payload = None

        if isinstance(payload, dict) and payload.get("error") in INVALID_IMAGE_ERRORS:
            raise InvalidImageError("Upload a valid image.")

    response.raise_for_status()
    return response.json()
