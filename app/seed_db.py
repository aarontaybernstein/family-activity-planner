"""Idempotent Firestore seed script for synthetic Northern VA / DC family demo data."""

from __future__ import annotations

import datetime
import os
from typing import Any

import google.auth
from dotenv import load_dotenv
from google.cloud import firestore

from app.observability import log_structured_event
from app.privacy import redact_mapping

FAMILY_PREFERENCES_COLLECTION = "family_preferences"
DEFAULT_FAMILY_DOC_ID = "default_family"
PAST_ACTIVITIES_COLLECTION = "past_activities"


def get_firestore_client() -> firestore.Client:
    """Initialize Cloud Firestore client using ambient project configuration."""
    load_dotenv()
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project_id:
        _, project_id = google.auth.default()
    if not project_id:
        raise RuntimeError(
            "Unable to determine Google Cloud project ID from GOOGLE_CLOUD_PROJECT "
            "or Application Default Credentials."
        )
    return firestore.Client(project=project_id)


def build_family_preferences() -> dict[str, Any]:
    """Return synthetic family preferences for a Northern VA / DC family."""
    return {
        "family_label": "Jones Family (Alexandria)",
        "home_hub": "Alexandria, VA",
        "home_zip": "22302",
        "home_lat": 38.8241631,
        "home_lon": -77.0876701,
        "kid_ages": [3, 5],
        "max_drive_minutes": 45,
        "budget_tier": "moderate",  # free to $60 total
        "preferred_categories": [
            "parks & nature",
            "playgrounds & sports",
            "science & museums",
            "hands-on crafts",
            "theme parks & rides",
            "zoos & animals",
            "seasonal festivals",
        ],
        "avoid_categories": [
            "bars & nightlife",
            "long seated concerts",
            "high-crowds without tickets",
        ],
        "accessibility_notes": (
            "Stroller-friendly paths preferred for long walks or hikes."
        ),
        "weather_sensitivity": (
            "Switch to indoor venues when precipitation chance >= 50%, "
            "temperature < 40F, or temperature > 90F."
        ),
    }


def build_past_activities(
    today: datetime.date | None = None,
) -> dict[str, dict[str, Any]]:
    """Return synthetic past activities keyed by deterministic document ID."""
    reference_date = today or datetime.date.today()

    return {
        "ACT-001": {
            "title": "Smithsonian National Museum of Natural History",
            "location": "Washington, DC",
            "category": "science & museums",
            "date_attended": (reference_date - datetime.timedelta(days=7)).isoformat(),
            "setting": "indoor",
            "rating": 5,
            "notes": (
                "Older kid loved the dinosaur exhibits; visited recently "
                "(7 days ago) so avoid suggesting it immediately."
            ),
            "would_repeat": True,
        },
        "ACT-002": {
            "title": "Smithsonian National Zoological Park",
            "location": "Washington, DC",
            "category": "zoos & animals",
            "date_attended": (reference_date - datetime.timedelta(days=18)).isoformat(),
            "setting": "outdoor",
            "rating": 5,
            "notes": (
                "Great when the weather is nice; both kids enjoyed the animals "
                "and the carousel ride."
            ),
            "would_repeat": True,
        },
        "ACT-003": {
            "title": "National Children's Museum",
            "location": "Washington, DC",
            "category": "science & museums",
            "date_attended": (reference_date - datetime.timedelta(days=28)).isoformat(),
            "setting": "indoor",
            "rating": 5,
            "notes": "Both kids loved the interactive exhibits and play areas.",
            "would_repeat": True,
        },
        "ACT-004": {
            "title": "Miller Farms",
            "location": "Clinton, MD",
            "category": "parks & nature",
            "date_attended": (reference_date - datetime.timedelta(days=42)).isoformat(),
            "setting": "outdoor",
            "rating": 5,
            "notes": "Both kids enjoyed picking their own strawberries.",
            "would_repeat": True,
        },
        "ACT-005": {
            "title": "Fall Festival at First Baptist Church",
            "location": "Alexandria, VA",
            "category": "seasonal festivals",
            "date_attended": (reference_date - datetime.timedelta(days=52)).isoformat(),
            "setting": "outdoor",
            "rating": 5,
            "notes": ("Both kids enjoyed the moon bounces, rides, and face painting."),
            "would_repeat": True,
        },
    }


def seed_firestore(db: firestore.Client | None = None) -> None:
    """Idempotently seed family_preferences and past_activities collections."""
    client = db or get_firestore_client()
    batch = client.batch()

    prefs_ref = client.collection(FAMILY_PREFERENCES_COLLECTION).document(
        DEFAULT_FAMILY_DOC_ID
    )
    family_prefs = redact_mapping(build_family_preferences())
    batch.set(prefs_ref, family_prefs)

    past_activities = build_past_activities()
    activities_col = client.collection(PAST_ACTIVITIES_COLLECTION)
    for doc_id, activity_data in past_activities.items():
        batch.set(activities_col.document(doc_id), redact_mapping(activity_data))

    batch.commit()

    log_structured_event(
        event_type="firestore_seed_completed",
        message=(
            f"Seeded {FAMILY_PREFERENCES_COLLECTION}/{DEFAULT_FAMILY_DOC_ID} "
            f"and {len(past_activities)} documents in {PAST_ACTIVITIES_COLLECTION}."
        ),
        details={
            "family_preferences_doc": DEFAULT_FAMILY_DOC_ID,
            "past_activity_ids": sorted(past_activities),
        },
    )


if __name__ == "__main__":
    seed_firestore()
