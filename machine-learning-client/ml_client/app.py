"""HTTP service that the web app calls to analyze an image."""

import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from pymongo.errors import PyMongoError

from .analysis import analyze_image

load_dotenv()


def create_app() -> Flask:
    """Create and configure the ML client Flask app."""
    app = Flask(__name__)

    @app.get("/health")
    def health():
        """Liveness check used by docker-compose / the web app."""
        return jsonify(status="ok")

    @app.post("/detect")
    def detect():
        """Count the people in an uploaded image and store the result.

        Expected request: multipart/form-data with an ``image`` file plus a
        ``mode`` field (``"line"`` or ``"room"``).
        """
        image = request.files.get("image")
        if image is None:
            return jsonify(error="missing image file"), 400
        try:
            result = analyze_image(image.read(), request.form.get("mode", ""))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except PyMongoError:
            app.logger.exception("Could not save analysis")
            return jsonify(error="could not save analysis"), 503
        return jsonify(result), 201

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.environ.get("ML_CLIENT_PORT", 5001)))
