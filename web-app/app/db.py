"""MongoDB access for the web app."""

import functools

from flask import current_app
from pymongo import DESCENDING, MongoClient


@functools.cache
def _client(uri: str) -> MongoClient:
    """Return one shared client per URI; pymongo pools its connections."""
    return MongoClient(uri)


def get_db():
    """Return a handle to the application database."""
    return _client(current_app.config["MONGO_URI"])[current_app.config["MONGO_DBNAME"]]


def get_recent_analyses(limit: int = 20, *, user_id: str | None = None) -> list[dict]:
    """Return recent analyses, optionally filtered by owner."""
    collection = get_db().analyses
    cursor = (
        collection.find() if user_id is None else collection.find({"user_id": user_id})
    )
    cursor = cursor.sort("created_at", DESCENDING).limit(limit)

    analyses = []
    for document in cursor:
        document["_id"] = str(document["_id"])
        analyses.append(document)
    return analyses


def get_analysis_stats() -> dict:
    """Return counts and averages for saved line and room analyses."""
    pipeline = [
        {"$match": {"mode": {"$in": ["line", "room"]}}},
        {
            "$group": {
                "_id": "$mode",
                "count": {"$sum": 1},
                "avg_wait_minutes": {"$avg": "$wait_minutes"},
                "avg_people_count": {"$avg": "$people_count"},
            }
        },
    ]
    by_mode = {row["_id"]: row for row in get_db().analyses.aggregate(pipeline)}
    line = by_mode.get("line", {})
    room = by_mode.get("room", {})

    return {
        "line": {
            "count": line.get("count", 0),
            "avg_wait_minutes": line.get("avg_wait_minutes"),
        },
        "room": {
            "count": room.get("count", 0),
            "avg_people_count": room.get("avg_people_count"),
        },
    }
