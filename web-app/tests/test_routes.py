"""Tests for the page routes."""


def test_index(client):
    """The landing page loads."""
    assert client.get("/").status_code == 200


# TODO: tests for /line, /room and /history (mock the ML client and MongoDB).


# test for login page
def test_login_page(client):
    """Login page loads successfully."""
    response = client.get("/login")
    assert response.status_code == 200
    assert b"Log in" in response.data
