"""Tests for the Flask page routes."""

from io import BytesIO
from unittest.mock import Mock

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError, PyMongoError
from requests.exceptions import RequestException
from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app, routes

ANALYSIS_ID = "64b7f0c2a1b2c3d4e5f60718"
USER_ID = "student@example.com"
RESTAURANT = "Joe's Pizza"


@pytest.fixture
def app():
    """Create a Flask app configured for testing."""
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-session-key",
            "ML_CLIENT_URL": "http://ml-test:5001",
        }
    )


@pytest.fixture(name="services")
def mock_services(monkeypatch):
    """Replace the ML and database calls used by the routes."""
    detect = Mock(return_value={"id": ANALYSIS_ID, "people_count": 4})
    update = Mock(return_value=Mock(matched_count=1))
    recent = Mock(return_value=[])
    database = Mock()
    database.analyses.update_one = update

    monkeypatch.setattr(routes.ml_api, "request_detection", detect)
    monkeypatch.setattr(routes.db, "get_db", Mock(return_value=database))
    monkeypatch.setattr(routes.db, "get_recent_analyses", recent)
    return detect, update, recent


@pytest.fixture(name="signed_in_client")
def mock_signed_in_client(client):
    """Return a test client with an active login session."""
    with client.session_transaction() as login_session:
        login_session["user_id"] = USER_ID
    return client


@pytest.fixture(name="users")
def mock_users(monkeypatch):
    """Replace the MongoDB users collection."""
    collection = Mock()
    database = Mock(users=collection)
    monkeypatch.setattr(routes.db, "get_db", lambda: database)
    return collection


def post_photo(client, path, fields):
    """Submit a sample upload through Flask's multipart parser."""
    return client.post(
        path,
        data={
            "restaurant_name": RESTAURANT,
            **fields,
            "image": (BytesIO(b"sample photo"), "photo.jpg"),
        },
    )


@pytest.mark.parametrize("path", ["/", "/line", "/room"])
def test_get_pages(signed_in_client, path):
    """Render each page without requiring a photo."""
    assert signed_in_client.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/profile", "/history", "/line", "/room"])
def test_private_page_requires_login(client, path):
    """Redirect signed-out visitors to login."""
    response = client.get(path)

    assert response.status_code == 303
    assert response.headers["Location"] == "/login"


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
def test_valid_submission(signed_in_client, services, path, fields, saved_fields):
    """Send the photo to ML and save the estimate with its owner."""
    detect, update, _ = services
    expected_update = saved_fields.copy()
    people_count = expected_update.pop("people_count")
    detect.return_value = {"id": ANALYSIS_ID, "people_count": people_count}

    response = post_photo(signed_in_client, path, fields)

    assert response.status_code == 200
    detect.assert_called_once()
    url, image, mode = detect.call_args.args
    assert url == "http://ml-test:5001"
    assert image.filename == "photo.jpg"
    assert mode == path[1:]

    update.assert_called_once_with(
        {"_id": ObjectId(ANALYSIS_ID)},
        {
            "$set": {
                **expected_update,
                "restaurant_name": RESTAURANT,
                "user_id": USER_ID,
            }
        },
    )


@pytest.mark.parametrize("path", ["/line", "/room"])
def test_missing_photo(signed_in_client, services, path):
    """Reject a submission without a photo before calling ML."""
    detect, update, _ = services

    assert signed_in_client.post(path, data={}).status_code == 400
    detect.assert_not_called()
    update.assert_not_called()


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
def test_invalid_input(signed_in_client, services, path, fields):
    """Reject invalid form values before starting detection."""
    detect, update, _ = services

    assert post_photo(signed_in_client, path, fields).status_code == 400
    detect.assert_not_called()
    update.assert_not_called()


def test_detection_failure(signed_in_client, services):
    """Return 502 when the ML service request fails."""
    detect, update, _ = services
    detect.side_effect = RequestException("ML unavailable")

    assert post_photo(signed_in_client, "/room", {}).status_code == 502
    update.assert_not_called()


@pytest.mark.parametrize(
    "detection",
    [
        {"id": ANALYSIS_ID, "people_count": -1},
        {"people_count": 4},
        {"id": "not-an-object-id", "people_count": 4},
        {"id": None, "people_count": 4},
        {"id": 12345, "people_count": 4},
    ],
)
def test_invalid_detection_result(signed_in_client, services, detection):
    """Reject a bad count or id from the ML service."""
    detect, update, _ = services
    detect.return_value = detection

    assert post_photo(signed_in_client, "/room", {}).status_code == 502
    update.assert_not_called()


def test_save_failure(signed_in_client, services):
    """Return 503 when MongoDB cannot save the analysis."""
    _, update, _ = services
    update.side_effect = PyMongoError("Write failed")

    assert post_photo(signed_in_client, "/room", {}).status_code == 503
    update.assert_called_once()


def test_missing_analysis_record(signed_in_client, services, caplog):
    """Show the result and log a warning if the ML record is missing."""
    _, update, _ = services
    update.return_value = Mock(matched_count=0)

    assert post_photo(signed_in_client, "/room", {}).status_code == 200
    assert "not found in MongoDB" in caplog.text


def test_line_result_page(signed_in_client, services):
    """Show the results page with the submitted photo after a line upload."""
    detect, update, _ = services

    response = post_photo(signed_in_client, "/line", {"avg_service_minutes": "1.5"})

    assert response.status_code == 200
    assert b"Estimated wait" in response.data
    assert b"data:" in response.data
    detect.assert_called_once()
    update.assert_called_once()


def test_history(signed_in_client, services, monkeypatch):
    """Pass the signed-in user's recent records to the history template."""
    _, _, recent = services
    recent.return_value = [{"mode": "room", "people_count": 4}]
    render = Mock(return_value="History")
    monkeypatch.setattr(routes, "render_template", render)

    assert signed_in_client.get("/history").status_code == 200
    recent.assert_called_once_with(user_id=USER_ID)
    render.assert_called_once_with("history.html", analyses=recent.return_value)


def test_history_failure(signed_in_client, services):
    """Return 503 when MongoDB cannot load history."""
    _, _, recent = services
    recent.side_effect = PyMongoError("Read failed")

    assert signed_in_client.get("/history").status_code == 503


def test_profile_uses_signed_in_user(signed_in_client, services, monkeypatch):
    """Use the session owner when fetching personal history."""
    _, _, recent = services
    records = [{"mode": "line", "people_count": 4}]
    recent.return_value = records
    render = Mock(return_value="Personal history")
    monkeypatch.setattr(routes, "render_template", render)

    response = signed_in_client.get("/profile?user_id=someone-else@example.com")

    assert response.status_code == 200
    recent.assert_called_once_with(user_id=USER_ID)
    render.assert_called_once_with("history.html", analyses=records)


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        (
            [
                {"_id": "line", "count": 2, "avg_wait_minutes": 6.5},
                {"_id": "room", "count": 3, "avg_people_count": 4.0},
            ],
            {
                "line": {"count": 2, "avg_wait_minutes": 6.5},
                "room": {"count": 3, "avg_people_count": 4.0},
            },
        ),
        (
            [],
            {
                "line": {"count": 0, "avg_wait_minutes": None},
                "room": {"count": 0, "avg_people_count": None},
            },
        ),
    ],
)
def test_stats(client, monkeypatch, rows, expected):
    """Return statistics for populated and empty history."""
    database = Mock()
    database.analyses.aggregate.return_value = rows
    monkeypatch.setattr(routes.db, "get_db", lambda: database)

    response = client.get("/api/stats")

    assert response.status_code == 200
    assert response.get_json() == expected
    database.analyses.aggregate.assert_called_once()


def test_stats_database_failure(client, monkeypatch):
    """Return 503 if MongoDB cannot load statistics."""
    get_db = Mock(side_effect=PyMongoError("Database unavailable"))
    monkeypatch.setattr(routes.db, "get_db", get_db)

    response = client.get("/api/stats")

    assert response.status_code == 503
    assert response.get_json() == {"error": "Could not load analysis statistics."}


def test_register_creates_account(client, users):
    """Normalize the email and save a hashed password."""
    password = "test-password"
    response = client.post(
        "/register",
        data={"email": " Student@Example.com ", "password": password},
    )

    assert response.status_code == 303
    assert response.headers["Location"] == "/login"
    users.insert_one.assert_called_once()
    account = users.insert_one.call_args.args[0]
    assert account["_id"] == account["email"] == USER_ID
    assert "password" not in account
    assert check_password_hash(account["password_hash"], password)


def test_register_rejects_short_password(client, users):
    """Reject invalid registration before writing to MongoDB."""
    response = client.post(
        "/register",
        data={"email": USER_ID, "password": "short"},
    )

    assert response.status_code == 400
    users.insert_one.assert_not_called()


def test_register_rejects_duplicate_email(client, users):
    """Return a conflict when the email already exists."""
    users.insert_one.side_effect = DuplicateKeyError("Duplicate email")

    response = client.post(
        "/register",
        data={"email": USER_ID, "password": "test-password"},
    )

    assert response.status_code == 409


def test_login_page(client):
    """Load the login page and show the password field."""
    response = client.get("/login")

    assert response.status_code == 200
    assert b'name="password"' in response.data


def test_login_starts_session(client, users):
    """Start a session and redirect to the dashboard after login."""
    password = "test-password"
    users.find_one.return_value = {
        "_id": USER_ID,
        "password_hash": generate_password_hash(password),
    }

    response = client.post(
        "/login", data={"email": " Student@Example.com ", "password": password}
    )

    assert response.status_code == 303
    assert response.headers["Location"] == "/dashboard"
    users.find_one.assert_called_once_with({"email": USER_ID})
    with client.session_transaction() as login_session:
        assert login_session["user_id"] == USER_ID


@pytest.mark.parametrize("account_exists", [True, False])
def test_login_rejects_invalid_credentials(client, users, account_exists):
    """Reject both a wrong password and an unknown email."""
    users.find_one.return_value = None
    if account_exists:
        users.find_one.return_value = {
            "_id": USER_ID,
            "password_hash": generate_password_hash("test-password"),
        }

    response = client.post(
        "/login", data={"email": USER_ID, "password": "wrong-password"}
    )

    assert response.status_code == 401
    with client.session_transaction() as login_session:
        assert "user_id" not in login_session


def test_logout_clears_session(signed_in_client):
    """Clear the current user's session on logout."""
    response = signed_in_client.post("/logout")

    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    with signed_in_client.session_transaction() as login_session:
        assert "user_id" not in login_session


@pytest.mark.parametrize(("matched_count", "expected_status"), [(1, 303), (0, 404)])
def test_publish_filters_by_owner(
    signed_in_client, services, matched_count, expected_status
):
    """Publish only when MongoDB finds an analysis owned by the signed-in user."""
    _, update, _ = services
    update.return_value.matched_count = matched_count

    with signed_in_client.session_transaction() as login_session:
        login_session["shareable_analysis_id"] = ANALYSIS_ID

    response = signed_in_client.post(f"/analyses/{ANALYSIS_ID}/publish")

    assert response.status_code == expected_status
    update.assert_called_once()
    query, changes = update.call_args.args
    assert query == {
        "_id": ObjectId(ANALYSIS_ID),
        "user_id": USER_ID,
        "mode": {"$in": ["line", "room"]},
    }
    assert list(changes["$set"]) == ["published_at"]
    if matched_count:
        assert response.headers["Location"] == "/dashboard"
        with signed_in_client.session_transaction() as login_session:
            assert "shareable_analysis_id" not in login_session


def test_publish_requires_login(client, monkeypatch):
    """Redirect signed-out visitors before accessing MongoDB."""
    get_db = Mock()
    monkeypatch.setattr(routes.db, "get_db", get_db)

    response = client.post(f"/analyses/{ANALYSIS_ID}/publish")

    assert response.status_code == 303
    assert response.headers["Location"] == "/login"
    get_db.assert_not_called()
