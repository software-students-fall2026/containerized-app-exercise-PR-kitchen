"""Page routes for the web app."""

from datetime import datetime, timezone
from math import isfinite
from base64 import b64encode

from bson import ObjectId
from flask import (
    Blueprint,
    current_app,
    render_template,
    request,
    session,
    redirect,
    jsonify,
    url_for,
)
from pymongo.errors import PyMongoError, DuplicateKeyError
from requests.exceptions import RequestException

from werkzeug.security import check_password_hash, generate_password_hash

from . import db, estimates, ml_api

bp = Blueprint("main", __name__)


def _line_inputs():
    """Parse the service time and return the saved form fields."""
    message = "Enter a finite, nonnegative service time."
    try:
        minutes = float(request.form.get("avg_service_minutes", ""))
    except ValueError as exc:
        raise ValueError(message) from exc

    if not isfinite(minutes) or minutes < 0:
        raise ValueError(message)

    return {"avg_service_minutes": minutes}


def _room_inputs():
    """Parse the optional room capacity."""
    raw_capacity = request.form.get("capacity", "").strip()
    if not raw_capacity:
        return {"capacity": None}

    message = "Enter a capacity of at least 1 as a whole number."
    try:
        capacity = int(raw_capacity)
    except ValueError as exc:
        raise ValueError(message) from exc

    if capacity < 1:
        raise ValueError(message)

    return {"capacity": capacity}


def _restaurant_name():
    """Return the restaurant name from the upload form."""
    name = request.form.get("restaurant_name", "").strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("Enter a restaurant name between 1 and 120 characters.")
    return name


def _analysis_id(raw_id):
    """Return the ML client's record id as an ObjectId.

    ``ObjectId(None)`` makes a new id instead of failing, so check first.
    """
    if not isinstance(raw_id, str) or not ObjectId.is_valid(raw_id):
        raise ValueError(f"invalid analysis id: {raw_id!r}")
    return ObjectId(raw_id)


def _image_data_url(image):
    """Return the uploaded image as a data URL so the result page can show it."""
    data = image.read()
    image.seek(0)
    mimetype = image.mimetype or "image/jpeg"
    return f"data:{mimetype};base64,{b64encode(data).decode('ascii')}"


def _submit_analysis(mode, read_inputs, make_result):
    """Validate a submission, request a count, and save the estimate.

    The ML client saves the detection itself; the user's inputs and the
    estimate are added to that same record.
    """
    template = f"{mode}.html"
    image = request.files.get("image")
    if not image or not image.filename:
        return render_template(template, error="Choose a photo to upload."), 400

    try:
        inputs = read_inputs()
        restaurant_name = _restaurant_name()
    except ValueError as exc:
        return render_template(template, error=str(exc)), 400

    image_url = _image_data_url(image)
    try:
        detection = ml_api.request_detection(
            current_app.config["ML_CLIENT_URL"], image, mode
        )
        people_count = detection["people_count"]
        estimates.check_count("people_count", people_count)
        analysis_id = _analysis_id(detection["id"])
    except ml_api.InvalidImageError as exc:
        return render_template(template, error=str(exc)), 400
    except (RequestException, KeyError, TypeError, ValueError):
        current_app.logger.exception("People detection failed for %s", mode)
        return render_template(template, error="Could not analyze the photo."), 502

    result = make_result(people_count, **inputs)
    try:
        update = db.get_db().analyses.update_one(
            {"_id": analysis_id},
            {
                "$set": {
                    **inputs,
                    **result,
                    "restaurant_name": restaurant_name,
                    "user_id": session["user_id"],
                }
            },
        )
    except PyMongoError:
        current_app.logger.exception("Could not save %s analysis", mode)
        return render_template(template, error="Could not save the analysis."), 503
    if update.matched_count == 0:
        current_app.logger.warning("Analysis %s not found in MongoDB", analysis_id)
    if update.matched_count:
        session["shareable_analysis_id"] = str(analysis_id)

    return render_template(
        f"{mode}_result.html",
        people_count=people_count,
        image_url=image_url,
        restaurant_name=restaurant_name,
        analysis_id=str(analysis_id) if update.matched_count else None,
        **inputs,
        **result,
    )


def _line_result(people_count, avg_service_minutes):
    """Return the estimated wait for the line page and history record."""
    return {
        "wait_minutes": estimates.estimate_wait_minutes(
            people_count, avg_service_minutes
        )
    }


def _room_result(people_count, capacity):
    """Return the busyness level for the room page and history record."""
    return {"busyness": estimates.busyness_level(people_count, capacity)}


@bp.get("/")
def index():
    """Render the landing page."""
    return render_template("index.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    """Create an account and send the user to the login page."""
    if request.method == "GET":
        return render_template("register.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    parts = email.split("@")
    if (
        len(parts) != 2
        or not all(parts)
        or any(char.isspace() for char in email)
        or len(email) > 254
    ):
        return render_template("register.html", error="Enter a valid email."), 400

    if not 8 <= len(password) <= 128:
        message = "Use a password between 8 and 128 characters."
        return render_template("register.html", error=message), 400

    try:
        db.get_db().users.insert_one(
            {
                "_id": email,
                "email": email,
                "password_hash": generate_password_hash(password),
            }
        )
    except DuplicateKeyError:
        message = "An account already exists for that email."
        return render_template("register.html", error=message), 409
    except PyMongoError:
        current_app.logger.exception("Could not register user")
        return (
            render_template("register.html", error="Registration is unavailable."),
            503,
        )

    return redirect(url_for("main.login"), code=303)


@bp.get("/dashboard")
def dashboard():
    """Show published line waits and room busyness."""
    try:
        posts = list(
            db.get_db()
            .analyses.find(
                {
                    "mode": {"$in": ["line", "room"]},
                    "restaurant_name": {"$type": "string"},
                    "published_at": {"$type": "date"},
                },
                {
                    "_id": 0,
                    "mode": 1,
                    "restaurant_name": 1,
                    "wait_minutes": 1,
                    "busyness": 1,
                    "people_count": 1,
                    "published_at": 1,
                },
            )
            .sort("published_at", -1)
            .limit(20)
        )
        analysis_stats = db.get_analysis_stats()
    except PyMongoError:
        current_app.logger.exception("Could not load the dashboard")
        return "Could not load the dashboard.", 503

    for post in posts:
        post["published_at"] = post["published_at"].isoformat()

    return render_template("dashboard.html", posts=posts, stats=analysis_stats)


@bp.route("/line", methods=["GET", "POST"])
def line():
    """Count people in a line and estimate the wait."""
    if not session.get("user_id"):
        return redirect(url_for("main.login"), code=303)
    if request.method == "POST":
        return _submit_analysis("line", _line_inputs, _line_result)
    return render_template("line.html")


@bp.route("/room", methods=["GET", "POST"])
def room():
    """Count people in a room and estimate its busyness."""
    if not session.get("user_id"):
        return redirect(url_for("main.login"), code=303)
    if request.method == "POST":
        return _submit_analysis("room", _room_inputs, _room_result)
    return render_template("room.html")


@bp.get("/profile", endpoint="profile")
@bp.get("/history")
def history():
    """Show recent analyses owned by the signed-in user."""
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("main.login"), code=303)

    try:
        analyses = db.get_recent_analyses(user_id=user_id)
    except PyMongoError:
        current_app.logger.exception("Could not load analysis history")
        return "Could not load analysis history.", 503

    return render_template("history.html", analyses=analyses)


@bp.get("/api/stats")
def stats():
    """Return statistics for saved analyses as JSON."""
    try:
        return jsonify(db.get_analysis_stats())
    except PyMongoError:
        current_app.logger.exception("Could not load analysis statistics")
        return jsonify(error="Could not load analysis statistics."), 503


@bp.post("/analyses/<analysis_id>/publish")
def publish_analysis(analysis_id):
    """Publish the analysis generated by this browser session."""
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("main.login"), code=303)
    if session.get("shareable_analysis_id") != analysis_id:
        return "Open a new analysis result before sharing.", 403

    try:
        record_id = _analysis_id(analysis_id)
    except ValueError:
        record_id = None

    matched_count = 0
    if record_id is not None:
        try:
            update = db.get_db().analyses.update_one(
                {
                    "_id": record_id,
                    "user_id": user_id,
                    "mode": {"$in": ["line", "room"]},
                },
                {"$set": {"published_at": datetime.now(timezone.utc)}},
            )
            matched_count = update.matched_count
        except PyMongoError:
            current_app.logger.exception("Could not publish analysis %s", analysis_id)
            return "Could not publish the analysis.", 503

    if not matched_count:
        return "Analysis not found.", 404

    session.pop("shareable_analysis_id", None)
    return redirect(url_for("main.dashboard"), code=303)


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Verify credentials and start a session."""
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    invalid_credentials = "Invalid email or password."

    if not email or not password:
        return render_template("login.html", error=invalid_credentials), 400

    try:
        user = db.get_db().users.find_one({"email": email})
    except PyMongoError:
        current_app.logger.exception("Could not look up user during login")
        return render_template("login.html", error="Login is unavailable."), 503

    if user is None or not check_password_hash(user["password_hash"], password):
        return render_template("login.html", error=invalid_credentials), 401

    session.clear()
    session["user_id"] = str(user["_id"])
    return redirect(url_for("main.dashboard"), code=303)


@bp.post("/logout")
def logout():
    """Log out the current user."""
    session.clear()
    return redirect("/")
