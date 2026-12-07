"""Custom tools for Northern VA / DC family activity planning with guided error handling."""

from __future__ import annotations

import datetime
import math
import os
import re
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, get_args
from zoneinfo import ZoneInfo

import google.auth
import httpx
from dotenv import load_dotenv
from google.adk.tools import ToolContext
from google.cloud import firestore
from pydantic import ValidationError

from app.privacy import redact_mapping, redact_pii
from app.schemas import (
    ActivitySetting,
    BudgetTier,
    CalendarConfirmationResult,
    DepartureWindow,
    DriveTimeResult,
    FamilyPreferences,
    PastActivityRecord,
    SuitabilityRating,
    WeatherWindow,
)

EASTERN_TZ = ZoneInfo("America/New_York")
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
GOOGLE_CALENDAR_RENDER_URL = "https://calendar.google.com/calendar/render"

FAMILY_PREFERENCES_COLLECTION = "family_preferences"
PAST_ACTIVITIES_COLLECTION = "past_activities"
SCHEDULED_ACTIVITIES_COLLECTION = "scheduled_activities"
DEFAULT_FAMILY_ID = "default_family"
MAX_PAST_ACTIVITIES_LIMIT = 10
HTTP_TIMEOUT_SECONDS = 12.0

# Built-in Northern Virginia, Washington DC, and Maryland suburb hub coordinates.
NOVA_DC_HUB_COORDS: dict[str, tuple[str, float, float]] = {
    "arlington": ("Arlington, VA", 38.8799697, -77.1067698),
    "alexandria": ("Alexandria, VA", 38.8241631, -77.0876701),
    "fairfax": ("Fairfax, VA", 38.8462236, -77.3063733),
    "reston": ("Reston, VA", 38.9586307, -77.3570028),
    "mclean": ("McLean, VA", 38.9338676, -77.1772604),
    "tysons": ("Tysons, VA", 38.9187222, -77.2310923),
    "vienna": ("Vienna, VA", 38.9012225, -77.2652604),
    "falls church": ("Falls Church, VA", 38.8823340, -77.1710914),
    "leesburg": ("Leesburg, VA", 39.1156615, -77.5636015),
    "ashburn": ("Ashburn, VA", 39.0437567, -77.4874416),
    "washington": ("Washington, DC", 38.9071923, -77.0368707),
    "washington, dc": ("Washington, DC", 38.9071923, -77.0368707),
    "dc": ("Washington, DC", 38.9071923, -77.0368707),
    "bethesda": ("Bethesda, MD", 38.9846520, -77.0947092),
    "silver spring": ("Silver Spring, MD", 38.9906657, -77.0260880),
}

# Popular regional family venues so drive times work fast and deterministically.
NOVA_DC_LANDMARK_COORDS: dict[str, tuple[str, float, float]] = {
    "smithsonian national museum of natural history": (
        "Smithsonian National Museum of Natural History, Washington, DC",
        38.8912662,
        -77.0260654,
    ),
    "natural history museum": (
        "Smithsonian National Museum of Natural History, Washington, DC",
        38.8912662,
        -77.0260654,
    ),
    "smithsonian national zoological park": (
        "Smithsonian National Zoological Park, Washington, DC",
        38.9296156,
        -77.0497844,
    ),
    "national zoo": (
        "Smithsonian National Zoological Park, Washington, DC",
        38.9296156,
        -77.0497844,
    ),
    "national children's museum": (
        "National Children's Museum, Washington, DC",
        38.8947720,
        -77.0301870,
    ),
    "national air and space museum": (
        "National Air and Space Museum, Washington, DC",
        38.8881601,
        -77.0198679,
    ),
    "steven f. udvar-hazy center": (
        "Steven F. Udvar-Hazy Center, Chantilly, VA",
        38.9109188,
        -77.4442075,
    ),
    "udvar-hazy": (
        "Steven F. Udvar-Hazy Center, Chantilly, VA",
        38.9109188,
        -77.4442075,
    ),
    "clemyjontri park": ("Clemyjontri Park, McLean, VA", 38.9525220, -77.1592640),
    "burke lake park": (
        "Burke Lake Park, Fairfax Station, VA",
        38.7615290,
        -77.3004190,
    ),
    "meadowlark botanical gardens": (
        "Meadowlark Botanical Gardens, Vienna, VA",
        38.9392780,
        -77.2797020,
    ),
    "frying pan farm park": (
        "Frying Pan Farm Park, Herndon, VA",
        38.9403880,
        -77.4230450,
    ),
    "great falls park": ("Great Falls Park, McLean, VA", 38.9980890, -77.2535280),
    "huntley meadows park": (
        "Huntley Meadows Park, Alexandria, VA",
        38.7556700,
        -77.1149830,
    ),
    "gravelly point": ("Gravelly Point, Arlington, VA", 38.8650670, -77.0391350),
    "mount vernon": (
        "George Washington's Mount Vernon, Mount Vernon, VA",
        38.7079240,
        -77.0861070,
    ),
    "glen echo park": ("Glen Echo Park, Glen Echo, MD", 38.9661710, -77.1402130),
    "cabin john regional park": (
        "Cabin John Regional Park, Bethesda, MD",
        39.0352670,
        -77.1494900,
    ),
    "wheaton regional park": (
        "Wheaton Regional Park, Silver Spring, MD",
        39.0574910,
        -77.0342180,
    ),
    "united states botanic garden": (
        "United States Botanic Garden, Washington, DC",
        38.8879320,
        -77.0128560,
    ),
    "us botanic garden": (
        "United States Botanic Garden, Washington, DC",
        38.8879320,
        -77.0128560,
    ),
    "national building museum": (
        "National Building Museum, Washington, DC",
        38.8976590,
        -77.0172650,
    ),
    "roer's zoofari": ("Roer's Zoofari, Vienna, VA", 38.9722210, -77.3266680),
    "cox farms": ("Cox Farms, Centreville, VA", 38.8753200, -77.4847790),
    "miller farms": ("Miller Farms, Clinton, MD", 38.7495610, -76.9499740),
    "lubber run park": ("Lubber Run Park, Arlington, VA", 38.8741000, -77.1173000),
    "old town waterfront": (
        "Old Town Waterfront, Alexandria, VA",
        38.8047220,
        -77.0402780,
    ),
    "torpedo factory art center": (
        "Torpedo Factory Art Center, Alexandria, VA",
        38.8049200,
        -77.0398100,
    ),
    "dinosaur park": ("Dinosaur Park, Laurel, MD", 39.0642000, -76.8781000),
}

WMO_WEATHER_LABELS: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Freezing fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}

HAZARD_WMO_CODES = {56, 57, 65, 66, 67, 75, 82, 86, 95, 96, 99}

_firestore_client: firestore.Client | None = None


def _error_response(
    error_code: str,
    message: str,
    recovery_hint: str,
) -> dict[str, Any]:
    """Build a standardized guided error payload for LLM tool recovery."""
    return {
        "status": "error",
        "error_code": error_code,
        "message": message,
        "recovery_hint": recovery_hint,
    }


METADATA_PROJECT_ID_URL = (
    "http://metadata.google.internal/computeMetadata/v1/project/project-id"
)
METADATA_TIMEOUT_SECONDS = 2.0


def _resolve_firestore_project_id() -> str | None:
    """Resolve string GCP Project ID for Firestore, ignoring numeric project numbers."""
    firestore_proj = (os.environ.get("FIRESTORE_PROJECT_ID") or "").strip()
    if firestore_proj and not firestore_proj.isdigit():
        return firestore_proj

    gcp_proj = (os.environ.get("GOOGLE_CLOUD_PROJECT") or "").strip()
    if gcp_proj and not gcp_proj.isdigit():
        return gcp_proj

    try:
        _, adc_proj = google.auth.default()
        if isinstance(adc_proj, str):
            cleaned_adc = adc_proj.strip()
            if cleaned_adc and not cleaned_adc.isdigit():
                return cleaned_adc
    except Exception:
        pass

    try:
        resp = httpx.get(
            METADATA_PROJECT_ID_URL,
            headers={"Metadata-Flavor": "Google"},
            timeout=METADATA_TIMEOUT_SECONDS,
        )
        if resp.status_code == 200:
            meta_proj = resp.text.strip()
            if meta_proj and not meta_proj.isdigit():
                return meta_proj
    except Exception:
        pass

    return None


def get_firestore_client() -> firestore.Client:
    """Lazily initialize Cloud Firestore using project= (never project_id=)."""
    global _firestore_client
    if _firestore_client is None:
        load_dotenv()
        project_id = _resolve_firestore_project_id()
        _firestore_client = firestore.Client(project=project_id)
    return _firestore_client


def _contains_raw_pii(text: str) -> str | None:
    """Return the detected PII category label if text contains raw PII."""
    _, matched = redact_pii(text)
    if not matched:
        return None
    label_map = {
        "EMAIL": "email address",
        "PHONE": "phone number",
        "SSN": "Social Security number",
        "CARD": "payment card number",
        "ADDRESS": "street address",
    }
    return label_map.get(matched[0], matched[0].lower())


def _normalize_place_key(raw_name: str) -> str:
    """Normalize a town or venue string for dictionary lookup."""
    cleaned = raw_name.strip().lower()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def _resolve_coordinates(place_name: str) -> tuple[str, float, float]:
    """Resolve a NoVA/DC hub or venue name via built-in maps or Open-Meteo geocoding."""
    norm = _normalize_place_key(place_name)
    stripped_state = re.sub(r",\s*(va|dc|md|virginia|maryland)\b.*$", "", norm).strip()

    for candidate_key in (norm, stripped_state):
        if candidate_key in NOVA_DC_HUB_COORDS:
            return NOVA_DC_HUB_COORDS[candidate_key]
        if candidate_key in NOVA_DC_LANDMARK_COORDS:
            return NOVA_DC_LANDMARK_COORDS[candidate_key]

    for key, coords in NOVA_DC_LANDMARK_COORDS.items():
        if key in norm or norm in key:
            return coords
    for key, coords in NOVA_DC_HUB_COORDS.items():
        if len(key) > 3 and key in stripped_state:
            return coords

    # Open-Meteo Geocoding API fallback (free, keyless).
    query_term = stripped_state or place_name.strip()
    with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS) as client:
        resp = client.get(
            OPEN_METEO_GEOCODING_URL,
            params={
                "name": query_term,
                "count": 5,
                "language": "en",
                "format": "json",
            },
        )
        resp.raise_for_status()
        payload = resp.json()

    results = payload.get("results") or []
    if not results:
        raise ValueError(
            f"Could not geocode '{place_name}'. Try specifying a Northern VA or DC "
            "city name such as 'Alexandria, VA', 'Vienna, VA', or 'Washington, DC'."
        )

    # Prefer US results in VA, DC, or MD when present.
    preferred_regions = {"virginia", "district of columbia", "maryland"}
    chosen = results[0]
    for item in results:
        country = str(item.get("country_code", "")).upper()
        admin1 = str(item.get("admin1", "")).lower()
        if country == "US" and admin1 in preferred_regions:
            chosen = item
            break
    else:
        for item in results:
            if str(item.get("country_code", "")).upper() == "US":
                chosen = item
                break

    admin1 = chosen.get("admin1")
    resolved_label = f"{chosen['name']}, {admin1}" if admin1 else str(chosen["name"])
    return (
        resolved_label,
        float(chosen["latitude"]),
        float(chosen["longitude"]),
    )


def _classify_weekend_suitability(
    sat_high_f: float,
    sun_high_f: float,
    sat_low_f: float,
    sun_low_f: float,
    sat_precip_pct: int,
    sun_precip_pct: int,
    sat_wmo: int,
    sun_wmo: int,
) -> tuple[SuitabilityRating, str]:
    """Compute indoor/outdoor suitability rating and actionable parent guidance."""
    max_precip = max(sat_precip_pct, sun_precip_pct)
    max_high = max(sat_high_f, sun_high_f)
    min_high = min(sat_high_f, sun_high_f)
    min_low = min(sat_low_f, sun_low_f)

    if (
        sat_wmo in HAZARD_WMO_CODES
        or sun_wmo in HAZARD_WMO_CODES
        or max_high >= 98.0
        or min_high <= 28.0
    ):
        return (
            "weather_hazard_indoor_only",
            "Hazardous weather conditions (storms, freezing precipitation, or extreme "
            "temperatures) expected; stick strictly to indoor museums and play spaces.",
        )

    both_days_unsuitable = (
        sat_precip_pct >= 50 or sat_high_f < 40.0 or sat_high_f > 90.0
    ) and (sun_precip_pct >= 50 or sun_high_f < 40.0 or sun_high_f > 90.0)
    if both_days_unsuitable:
        return (
            "indoor_preferred",
            "Both weekend days cross family weather sensitivity thresholds "
            "(precip >= 50%, < 40F, or > 90F); prioritize indoor venues.",
        )

    one_day_unsuitable = (
        max_precip >= 50
        or min_high < 40.0
        or max_high > 90.0
        or max_precip >= 30
        or min_low < 38.0
    )
    if one_day_unsuitable:
        better_day = (
            "Saturday"
            if (sat_precip_pct <= sun_precip_pct and 42.0 <= sat_high_f <= 88.0)
            else "Sunday"
        )
        return (
            "mixed_pack_layers",
            f"Mixed conditions across the weekend; target {better_day} morning for "
            "outdoor parks and keep an indoor museum ready if showers or temperature swings hit.",
        )

    return (
        "outdoor_ideal",
        "Comfortable temperatures and low rain risk all weekend; great weather for "
        "outdoor parks, zoos, botanical gardens, and stroller-friendly trails.",
    )


def fetch_weekend_weather_forecast(
    weekend_start_date: str,
    location_name: str = "Alexandria, VA",
) -> dict[str, Any]:
    """Fetch Saturday and Sunday weather forecast and suitability rating via Open-Meteo.

    Args:
        weekend_start_date: Saturday start date of the target weekend in YYYY-MM-DD format
            (must be today or within the next 14 days).
        location_name: Northern Virginia, Washington, DC, or Maryland suburb hub name
            (defaults to "Alexandria, VA").

    Returns:
        A dictionary with 'status' ("success" or "error") and validated weekend
        forecast metrics, WMO condition labels, and indoor/outdoor suitability guidance.
    """
    today_et = datetime.datetime.now(EASTERN_TZ).date()
    try:
        sat_date = datetime.date.fromisoformat(weekend_start_date.strip())
    except ValueError:
        days_until_sat = (5 - today_et.weekday()) % 7
        next_sat = (today_et + datetime.timedelta(days=days_until_sat)).isoformat()
        return _error_response(
            error_code="INVALID_DATE_FORMAT",
            message=(
                f"Invalid weekend_start_date '{weekend_start_date}'. "
                "Expected ISO format YYYY-MM-DD."
            ),
            recovery_hint=f"Pass a valid date string such as '{next_sat}'.",
        )

    delta_days = (sat_date - today_et).days
    max_valid_date = today_et + datetime.timedelta(days=14)
    days_until_sat = (5 - today_et.weekday()) % 7
    suggested_sat = today_et + datetime.timedelta(days=days_until_sat)

    if delta_days < 0:
        return _error_response(
            error_code="DATE_IN_PAST",
            message=(
                f"Requested date {sat_date.isoformat()} is in the past "
                f"(today is {today_et.isoformat()})."
            ),
            recovery_hint=(
                f"Retry with an upcoming weekend start date between "
                f"{today_et.isoformat()} and {max_valid_date.isoformat()} "
                f"(upcoming Saturday is {suggested_sat.isoformat()})."
            ),
        )

    if delta_days > 14:
        return _error_response(
            error_code="DATE_OUT_OF_RANGE",
            message=(
                f"Requested date {sat_date.isoformat()} is {delta_days} days out, "
                "which exceeds the 14-day reliable forecast horizon."
            ),
            recovery_hint=(
                f"Retry with a date between {today_et.isoformat()} and "
                f"{max_valid_date.isoformat()} (upcoming Saturday is "
                f"{suggested_sat.isoformat()})."
            ),
        )

    sun_date = sat_date + datetime.timedelta(days=1)

    try:
        resolved_location, lat, lon = _resolve_coordinates(location_name)
        with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS) as client:
            resp = client.get(
                OPEN_METEO_FORECAST_URL,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "daily": (
                        "temperature_2m_max,temperature_2m_min,"
                        "precipitation_probability_max,weather_code"
                    ),
                    "temperature_unit": "fahrenheit",
                    "timezone": "America/New_York",
                    "start_date": sat_date.isoformat(),
                    "end_date": sun_date.isoformat(),
                },
            )
            resp.raise_for_status()
            data = resp.json()

        daily = data.get("daily") or {}
        times = daily.get("time") or []
        highs = daily.get("temperature_2m_max") or []
        lows = daily.get("temperature_2m_min") or []
        precips = daily.get("precipitation_probability_max") or []
        codes = daily.get("weather_code") or []

        if len(times) < 2:
            return _error_response(
                error_code="INCOMPLETE_FORECAST_DATA",
                message="Open-Meteo returned fewer than 2 daily forecast entries.",
                recovery_hint=(
                    f"Retry with upcoming Saturday {suggested_sat.isoformat()} "
                    "and a known hub such as 'Alexandria, VA'."
                ),
            )

        sat_high = round(float(highs[0]), 1)
        sun_high = round(float(highs[1]), 1)
        sat_low = round(float(lows[0]), 1)
        sun_low = round(float(lows[1]), 1)
        sat_precip = int(precips[0] or 0)
        sun_precip = int(precips[1] or 0)
        sat_code = int(codes[0] or 0)
        sun_code = int(codes[1] or 0)

        suitability, guidance = _classify_weekend_suitability(
            sat_high_f=sat_high,
            sun_high_f=sun_high,
            sat_low_f=sat_low,
            sun_low_f=sun_low,
            sat_precip_pct=sat_precip,
            sun_precip_pct=sun_precip,
            sat_wmo=sat_code,
            sun_wmo=sun_code,
        )

        weather_window = WeatherWindow(
            location_name=resolved_location,
            latitude=lat,
            longitude=lon,
            saturday_date=times[0],
            sunday_date=times[1],
            saturday_high_f=sat_high,
            saturday_low_f=sat_low,
            saturday_precip_prob_pct=sat_precip,
            saturday_wmo_code=sat_code,
            saturday_condition=WMO_WEATHER_LABELS.get(
                sat_code, f"Weather code {sat_code}"
            ),
            sunday_high_f=sun_high,
            sunday_low_f=sun_low,
            sunday_precip_prob_pct=sun_precip,
            sunday_wmo_code=sun_code,
            sunday_condition=WMO_WEATHER_LABELS.get(
                sun_code, f"Weather code {sun_code}"
            ),
            max_weekend_precip_prob_pct=max(sat_precip, sun_precip),
            suitability_rating=suitability,
            planning_guidance=guidance,
        )
        return {
            "status": "success",
            "forecast": weather_window.model_dump(),
        }
    except ValueError as exc:
        return _error_response(
            error_code="LOCATION_RESOLUTION_ERROR",
            message=str(exc),
            recovery_hint=(
                "Use one of the supported hubs such as 'Alexandria, VA', "
                "'Arlington, VA', 'Fairfax, VA', 'Reston, VA', or 'Washington, DC'."
            ),
        )
    except httpx.HTTPError as exc:
        return _error_response(
            error_code="WEATHER_API_UNAVAILABLE",
            message=f"Open-Meteo request failed: {exc.__class__.__name__}.",
            recovery_hint=(
                "Proceed with balanced indoor and outdoor recommendations and "
                "advise the parent to check local forecast updates before departing."
            ),
        )
    except Exception as exc:
        return _error_response(
            error_code="WEATHER_TOOL_ERROR",
            message=f"Unexpected error fetching weather: {exc}",
            recovery_hint="Verify date/location parameters and retry once.",
        )


def lookup_family_preferences(
    family_id: str = DEFAULT_FAMILY_ID,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Read stored family preferences from Firestore and cache non-PII routing keys in state.

    Args:
        family_id: Firestore document ID inside the family_preferences collection
            (defaults to "default_family").

    Returns:
        A dictionary containing 'status' ("success" or "error") and the validated
        'preferences' record for the household.
    """
    try:
        db = get_firestore_client()
        doc_snap = (
            db.collection(FAMILY_PREFERENCES_COLLECTION)
            .document(family_id.strip() or DEFAULT_FAMILY_ID)
            .get()
        )
        if not doc_snap.exists:
            return _error_response(
                error_code="FAMILY_PROFILE_NOT_FOUND",
                message=(f"No family_preferences document found for '{family_id}'."),
                recovery_hint=(
                    "Use family_id='default_family' or ask the parent for their "
                    "general NoVA/DC hub, kid ages, and max drive time."
                ),
            )

        raw_data = doc_snap.to_dict() or {}
        prefs = FamilyPreferences.model_validate(raw_data)

        if tool_context is not None:
            tool_context.state["user:home_hub"] = prefs.home_hub
            tool_context.state["user:max_drive_minutes"] = prefs.max_drive_minutes

        return {
            "status": "success",
            "family_id": doc_snap.id,
            "preferences": prefs.model_dump(),
        }
    except ValidationError as exc:
        return _error_response(
            error_code="PREFERENCES_SCHEMA_MISMATCH",
            message=f"Stored preferences failed validation: {exc.error_count()} issue(s).",
            recovery_hint=(
                "Call update_family_preferences to repair any malformed preference fields."
            ),
        )
    except Exception as exc:
        return _error_response(
            error_code="FIRESTORE_READ_ERROR",
            message=f"Failed reading family preferences: {exc.__class__.__name__}: {exc}",
            recovery_hint=(
                "Verify Firestore connectivity or ask the parent directly for "
                "their home hub, kid ages, and drive-time preference."
            ),
        )


def update_family_preferences(
    family_id: str = DEFAULT_FAMILY_ID,
    family_label: str | None = None,
    home_hub: str | None = None,
    home_zip: str | None = None,
    kid_ages: list[int] | None = None,
    max_drive_minutes: int | None = None,
    budget_tier: str | None = None,
    preferred_categories: list[str] | None = None,
    avoid_categories: list[str] | None = None,
    accessibility_notes: str | None = None,
    weather_sensitivity: str | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Update specific family preference fields in Firestore while rejecting raw PII.

    Args:
        family_id: Firestore document ID in family_preferences (defaults to "default_family").
        family_label: Optional household display label (no email, phone, or street address).
        home_hub: Optional city/neighborhood hub such as "Alexandria, VA" or "Vienna, VA".
        home_zip: Optional 5-digit ZIP code string.
        kid_ages: Optional updated list of children's ages in years (0-18).
        max_drive_minutes: Optional maximum one-way drive time in minutes (5-180).
        budget_tier: Optional budget tier ("free", "low", "moderate", or "splurge").
        preferred_categories: Optional replacement list of preferred activity categories.
        avoid_categories: Optional replacement list of categories to avoid.
        accessibility_notes: Optional stroller, mobility, or sensory accessibility notes.
        weather_sensitivity: Optional weather threshold guidance for indoor switching.

    Returns:
        A dictionary with 'status', 'updated_fields', and the merged preferences snapshot.
    """
    text_inputs: dict[str, str] = {}
    if family_label is not None:
        text_inputs["family_label"] = family_label
    if home_hub is not None:
        text_inputs["home_hub"] = home_hub
    if home_zip is not None:
        text_inputs["home_zip"] = home_zip
    if accessibility_notes is not None:
        text_inputs["accessibility_notes"] = accessibility_notes
    if weather_sensitivity is not None:
        text_inputs["weather_sensitivity"] = weather_sensitivity
    for idx, cat in enumerate(preferred_categories or []):
        text_inputs[f"preferred_categories[{idx}]"] = cat
    for idx, cat in enumerate(avoid_categories or []):
        text_inputs[f"avoid_categories[{idx}]"] = cat

    for field_name, val in text_inputs.items():
        pii_kind = _contains_raw_pii(val)
        if pii_kind:
            return _error_response(
                error_code="PII_REJECTED",
                message=(
                    f"Rejected update to '{field_name}' because it appears to "
                    f"contain a raw {pii_kind}."
                ),
                recovery_hint=(
                    "Omit emails, phone numbers, and street addresses. Store only "
                    "city/neighborhood hubs (for example 'Alexandria, VA') and 5-digit ZIP codes."
                ),
            )

    updates: dict[str, Any] = {}
    if family_label is not None:
        updates["family_label"] = family_label.strip()
    if home_zip is not None:
        cleaned_zip = home_zip.strip()
        if not re.fullmatch(r"\d{5}", cleaned_zip):
            return _error_response(
                error_code="INVALID_ZIP_CODE",
                message=f"home_zip '{home_zip}' must be a 5-digit ZIP code.",
                recovery_hint="Provide a 5-digit ZIP code such as '22302' or '22180'.",
            )
        updates["home_zip"] = cleaned_zip
    if kid_ages is not None:
        if not kid_ages or any(age < 0 or age > 18 for age in kid_ages):
            return _error_response(
                error_code="INVALID_KID_AGES",
                message="kid_ages must contain one or more integer ages between 0 and 18.",
                recovery_hint="Pass ages as integers in years, for example [3, 5].",
            )
        updates["kid_ages"] = list(kid_ages)
    if max_drive_minutes is not None:
        if not (5 <= max_drive_minutes <= 180):
            return _error_response(
                error_code="INVALID_MAX_DRIVE",
                message="max_drive_minutes must be between 5 and 180 minutes.",
                recovery_hint="Choose a realistic one-way drive cap such as 30, 45, or 60.",
            )
        updates["max_drive_minutes"] = max_drive_minutes
    if budget_tier is not None:
        normalized_tier = budget_tier.strip().lower()
        allowed_tiers = set(get_args(BudgetTier))
        if normalized_tier not in allowed_tiers:
            return _error_response(
                error_code="INVALID_BUDGET_TIER",
                message=(
                    f"Unsupported budget_tier '{budget_tier}'. "
                    f"Allowed values: {sorted(allowed_tiers)}."
                ),
                recovery_hint="Use one of: 'free', 'low', 'moderate', or 'splurge'.",
            )
        updates["budget_tier"] = normalized_tier
    if preferred_categories is not None:
        updates["preferred_categories"] = [
            c.strip() for c in preferred_categories if c.strip()
        ]
    if avoid_categories is not None:
        updates["avoid_categories"] = [c.strip() for c in avoid_categories if c.strip()]
    if accessibility_notes is not None:
        updates["accessibility_notes"] = accessibility_notes.strip()
    if weather_sensitivity is not None:
        updates["weather_sensitivity"] = weather_sensitivity.strip()

    if home_hub is not None:
        try:
            resolved_label, lat, lon = _resolve_coordinates(home_hub)
            updates["home_hub"] = resolved_label
            updates["home_lat"] = lat
            updates["home_lon"] = lon
        except Exception:
            updates["home_hub"] = home_hub.strip()

    if not updates:
        return _error_response(
            error_code="NO_FIELDS_PROVIDED",
            message="No preference fields were supplied to update.",
            recovery_hint=(
                "Pass at least one preference parameter such as max_drive_minutes "
                "or budget_tier."
            ),
        )

    try:
        db = get_firestore_client()
        doc_ref = db.collection(FAMILY_PREFERENCES_COLLECTION).document(
            family_id.strip() or DEFAULT_FAMILY_ID
        )
        sanitized_updates = redact_mapping(updates)
        doc_ref.set(sanitized_updates, merge=True)
        merged_snapshot = redact_mapping(doc_ref.get().to_dict() or sanitized_updates)

        if tool_context is not None:
            if "home_hub" in merged_snapshot:
                tool_context.state["user:home_hub"] = merged_snapshot["home_hub"]
            if "max_drive_minutes" in merged_snapshot:
                tool_context.state["user:max_drive_minutes"] = merged_snapshot[
                    "max_drive_minutes"
                ]

        return {
            "status": "success",
            "family_id": doc_ref.id,
            "updated_fields": sorted(updates.keys()),
            "preferences": merged_snapshot,
        }
    except Exception as exc:
        return _error_response(
            error_code="FIRESTORE_WRITE_ERROR",
            message=f"Failed updating family preferences: {exc.__class__.__name__}: {exc}",
            recovery_hint="Verify Firestore write permissions and retry once.",
        )


def fetch_past_family_activities(
    limit: int = 10,
    min_rating: int = 0,
) -> dict[str, Any]:
    """Query recent past family outings from Firestore bounded strictly to limit <= 10.

    Args:
        limit: Maximum number of past activity records to return (1-10, capped at 10).
        min_rating: Optional minimum satisfaction rating filter from 0 to 5.

    Returns:
        A dictionary with 'status', 'count', and 'activities' sorted newest-first,
        annotated with days_ago and visited_within_30_days flags.
    """
    if limit < 1:
        return _error_response(
            error_code="INVALID_LIMIT",
            message=f"limit must be >= 1 (received {limit}).",
            recovery_hint="Pass a limit between 1 and 10.",
        )
    if min_rating < 0 or min_rating > 5:
        return _error_response(
            error_code="INVALID_MIN_RATING",
            message=f"min_rating must be between 0 and 5 (received {min_rating}).",
            recovery_hint="Pass min_rating=0 to inspect all outings including low-rated ones.",
        )

    effective_limit = min(limit, MAX_PAST_ACTIVITIES_LIMIT)
    today_et = datetime.datetime.now(EASTERN_TZ).date()

    try:
        db = get_firestore_client()
        # Bound server-side scan and filter/sort in memory to avoid composite-index errors.
        docs = list(
            db.collection(PAST_ACTIVITIES_COLLECTION)
            .order_by("date_attended", direction=firestore.Query.DESCENDING)
            .limit(50)
            .stream()
        )

        activities: list[dict[str, Any]] = []
        for doc in docs:
            raw = doc.to_dict() or {}
            rating_val = int(raw.get("rating", 0))
            if rating_val < min_rating:
                continue

            record = PastActivityRecord(
                activity_id=doc.id,
                title=str(raw.get("title", "")),
                location=str(raw.get("location", "")),
                category=str(raw.get("category", "general")),
                date_attended=str(raw.get("date_attended", today_et.isoformat())),
                setting=raw.get("setting", "outdoor"),
                rating=rating_val,
                notes=str(raw.get("notes", "")),
                would_repeat=bool(raw.get("would_repeat", True)),
            )
            item = record.model_dump()
            try:
                attended_date = datetime.date.fromisoformat(record.date_attended)
                days_ago = (today_et - attended_date).days
            except ValueError:
                days_ago = 999
            item["days_ago"] = days_ago
            item["visited_within_30_days"] = 0 <= days_ago <= 30
            activities.append(item)

            if len(activities) >= effective_limit:
                break

        return {
            "status": "success",
            "effective_limit": effective_limit,
            "count": len(activities),
            "activities": activities,
        }
    except Exception as exc:
        return _error_response(
            error_code="FIRESTORE_QUERY_ERROR",
            message=f"Failed querying past_activities: {exc.__class__.__name__}: {exc}",
            recovery_hint="Proceed with family preferences if history is temporarily unreachable.",
        )


def record_past_family_activity(
    title: str,
    location: str,
    category: str,
    date_attended: str,
    setting: str,
    rating: int,
    notes: str,
    would_repeat: bool = True,
) -> dict[str, Any]:
    """Persist a completed family outing to the Firestore past_activities collection.

    Args:
        title: Name of the museum, park, farm, or event attended.
        location: City and state/district (for example "Washington, DC" or "Vienna, VA").
        category: Activity category label (for example "parks & nature").
        date_attended: Date attended in YYYY-MM-DD ISO format (must not be in the future).
        setting: Venue setting ("indoor", "outdoor", or "mixed").
        rating: Family rating from 1 (would not recommend) to 5 (loved it).
        notes: Brief parent notes on kids' reactions or logistics (no raw PII).
        would_repeat: Whether the family wants to visit again in the future.

    Returns:
        A dictionary with 'status' and the saved 'activity' record.
    """
    for field_name, val in (("title", title), ("location", location), ("notes", notes)):
        pii_kind = _contains_raw_pii(val)
        if pii_kind:
            return _error_response(
                error_code="PII_REJECTED",
                message=f"Field '{field_name}' contains a raw {pii_kind}.",
                recovery_hint="Remove personal emails, phone numbers, or street addresses.",
            )

    today_et = datetime.datetime.now(EASTERN_TZ).date()
    try:
        parsed_date = datetime.date.fromisoformat(date_attended.strip())
    except ValueError:
        return _error_response(
            error_code="INVALID_DATE_FORMAT",
            message=f"Invalid date_attended '{date_attended}'; expected YYYY-MM-DD.",
            recovery_hint=f"Use YYYY-MM-DD format, such as '{today_et.isoformat()}'.",
        )

    if parsed_date > today_et:
        return _error_response(
            error_code="FUTURE_DATE_NOT_ALLOWED",
            message=(
                f"date_attended {parsed_date.isoformat()} is in the future "
                f"(today is {today_et.isoformat()})."
            ),
            recovery_hint=(
                "Use record_past_family_activity only for completed outings, or "
                "use schedule_family_calendar_event for upcoming outings."
            ),
        )

    normalized_setting = setting.strip().lower()
    allowed_settings = set(get_args(ActivitySetting))
    if normalized_setting not in allowed_settings:
        return _error_response(
            error_code="INVALID_SETTING",
            message=f"setting '{setting}' must be one of {sorted(allowed_settings)}.",
            recovery_hint="Pass 'indoor', 'outdoor', or 'mixed'.",
        )

    doc_id = f"ACT-{uuid.uuid4().hex[:8].upper()}"
    try:
        record = PastActivityRecord(
            activity_id=doc_id,
            title=title.strip(),
            location=location.strip(),
            category=category.strip(),
            date_attended=parsed_date.isoformat(),
            setting=normalized_setting,  # type: ignore[arg-type]
            rating=rating,
            notes=notes.strip(),
            would_repeat=would_repeat,
        )
        payload = redact_mapping(record.model_dump(exclude={"activity_id"}))
        db = get_firestore_client()
        db.collection(PAST_ACTIVITIES_COLLECTION).document(doc_id).set(payload)
        return {
            "status": "success",
            "activity": record.model_dump(),
        }
    except ValidationError as exc:
        return _error_response(
            error_code="VALIDATION_ERROR",
            message=f"Invalid activity parameters: {exc}",
            recovery_hint="Ensure rating is an integer from 1 to 5 and strings are non-empty.",
        )
    except Exception as exc:
        return _error_response(
            error_code="FIRESTORE_WRITE_ERROR",
            message=f"Failed recording past activity: {exc.__class__.__name__}: {exc}",
            recovery_hint="Verify Firestore write access and retry once.",
        )


def _haversine_miles(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Compute great-circle distance in miles between two coordinate pairs."""
    earth_radius_miles = 3958.7613
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * earth_radius_miles * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def estimate_drive_time_from_home(
    destination_name: str,
    destination_lat: float | None = None,
    destination_lon: float | None = None,
    departure_window: str = "saturday_morning",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Estimate weekend drive distance and minutes from the family's saved home hub.

    Args:
        destination_name: Target venue, park, museum, or town name in NoVA/DC/MD.
        destination_lat: Optional explicit destination latitude in decimal degrees.
        destination_lon: Optional explicit destination longitude in decimal degrees.
        departure_window: Travel window ("saturday_morning", "saturday_afternoon",
            "sunday_morning", "sunday_afternoon", or "weekday_peak").

    Returns:
        A dictionary with 'status' and a validated 'drive_estimate' containing road
        miles, estimated drive minutes, and whether it exceeds max_drive_minutes.
    """
    normalized_window = departure_window.strip().lower()
    allowed_windows = set(get_args(DepartureWindow))
    if normalized_window not in allowed_windows:
        normalized_window = "saturday_morning"

    # Load origin hub and max_drive_minutes from Firestore (with safe Alexandria fallback).
    origin_hub = "Alexandria, VA"
    origin_lat = 38.8241631
    origin_lon = -77.0876701
    max_drive_minutes = 45

    if tool_context is not None:
        if cached_hub := tool_context.state.get("user:home_hub"):
            origin_hub = str(cached_hub)
        if cached_max := tool_context.state.get("user:max_drive_minutes"):
            max_drive_minutes = int(cached_max)

    try:
        db = get_firestore_client()
        snap = (
            db.collection(FAMILY_PREFERENCES_COLLECTION)
            .document(DEFAULT_FAMILY_ID)
            .get()
        )
        if snap.exists:
            prefs_dict = snap.to_dict() or {}
            origin_hub = str(prefs_dict.get("home_hub", origin_hub))
            origin_lat = float(prefs_dict.get("home_lat", origin_lat))
            origin_lon = float(prefs_dict.get("home_lon", origin_lon))
            max_drive_minutes = int(
                prefs_dict.get("max_drive_minutes", max_drive_minutes)
            )
    except Exception:
        # Fallback to state/built-in hub coordinates if Firestore is unreachable.
        try:
            origin_hub, origin_lat, origin_lon = _resolve_coordinates(origin_hub)
        except Exception:
            pass

    try:
        if destination_lat is not None and destination_lon is not None:
            resolved_dest_name = destination_name.strip()
            dest_lat = float(destination_lat)
            dest_lon = float(destination_lon)
        else:
            resolved_dest_name, dest_lat, dest_lon = _resolve_coordinates(
                destination_name
            )

        straight_miles = _haversine_miles(origin_lat, origin_lon, dest_lat, dest_lon)
        # Regional road circuity factor across Potomac bridges, I-395, I-495, and arterial roads.
        road_miles = straight_miles * 1.32

        speed_mph_by_window: dict[str, float] = {
            "saturday_morning": 29.0,
            "sunday_morning": 31.0,
            "saturday_afternoon": 23.0,
            "sunday_afternoon": 25.0,
            "weekday_peak": 19.0,
        }
        avg_speed_mph = speed_mph_by_window[normalized_window]

        # Add kid car-seat loading / bridge / garage parking buffer.
        dc_core_penalty = (
            7
            if (
                "washington, dc" in resolved_dest_name.lower()
                or (straight_miles < 9.0 and dest_lat > 38.88 and dest_lon > -77.06)
            )
            else 4
        )
        raw_minutes = (road_miles / avg_speed_mph) * 60.0 + dc_core_penalty
        estimated_minutes = max(5, round(raw_minutes))
        exceeds = estimated_minutes > max_drive_minutes

        route_note = (
            f"Estimated from {origin_hub} during {normalized_window.replace('_', ' ')} "
            f"(includes {dc_core_penalty}-min bridge/parking buffer)."
        )
        if exceeds:
            route_note += (
                f" Exceeds family {max_drive_minutes}-min limit by "
                f"{estimated_minutes - max_drive_minutes} min."
            )

        result = DriveTimeResult(
            origin_hub=origin_hub,
            destination_name=resolved_dest_name,
            destination_lat=round(dest_lat, 6),
            destination_lon=round(dest_lon, 6),
            straight_line_miles=round(straight_miles, 2),
            estimated_road_miles=round(road_miles, 2),
            departure_window=normalized_window,  # type: ignore[arg-type]
            estimated_drive_minutes=estimated_minutes,
            max_drive_minutes=max_drive_minutes,
            exceeds_max_drive=exceeds,
            route_note=route_note,
        )
        return {
            "status": "success",
            "drive_estimate": result.model_dump(),
        }
    except ValueError as exc:
        return _error_response(
            error_code="DESTINATION_GEOCODE_FAILED",
            message=str(exc),
            recovery_hint=(
                "Include the city and state in destination_name (for example "
                "'Clemyjontri Park, McLean, VA' or 'National Zoo, Washington, DC') "
                "or pass destination_lat and destination_lon."
            ),
        )
    except httpx.HTTPError as exc:
        return _error_response(
            error_code="GEOCODING_API_UNAVAILABLE",
            message=f"Open-Meteo geocoding failed: {exc.__class__.__name__}.",
            recovery_hint="Pass destination_lat and destination_lon or use a known regional hub.",
        )
    except Exception as exc:
        return _error_response(
            error_code="DRIVE_TIME_ERROR",
            message=f"Unexpected error computing drive time: {exc}",
            recovery_hint="Check destination coordinates/name and retry.",
        )


def _parse_event_datetime(iso_str: str) -> datetime.datetime:
    """Parse an ISO-8601 timestamp, defaulting naive values to America/New_York."""
    cleaned = iso_str.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    parsed = datetime.datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=EASTERN_TZ)
    return parsed.astimezone(EASTERN_TZ)


def _escape_ics_text(value: str) -> str:
    """Escape RFC 5545 special characters in text properties."""
    escaped = value.replace("\\", "\\\\")
    escaped = escaped.replace(";", "\\;").replace(",", "\\,")
    escaped = escaped.replace("\r\n", "\\n").replace("\n", "\\n")
    return escaped


def _build_ics_content(
    booking_id: str,
    title: str,
    start_dt: datetime.datetime,
    end_dt: datetime.datetime,
    location: str,
    description: str,
) -> str:
    """Build a standards-compliant RFC 5545 VCALENDAR string with CRLF line endings."""
    now_utc = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    dtstart_utc = start_dt.astimezone(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    dtend_utc = end_dt.astimezone(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//FamilyActivityPlanner//WeekendConcierge//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:urn:uuid:{booking_id.lower()}",
        f"DTSTAMP:{now_utc}",
        f"DTSTART:{dtstart_utc}",
        f"DTEND:{dtend_utc}",
        f"SUMMARY:{_escape_ics_text(title)}",
        f"LOCATION:{_escape_ics_text(location)}",
        f"DESCRIPTION:{_escape_ics_text(description)}",
        "STATUS:CONFIRMED",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(lines)


def _build_google_calendar_url(
    title: str,
    start_dt: datetime.datetime,
    end_dt: datetime.datetime,
    location: str,
    description: str,
) -> str:
    """Construct a pre-filled Google Calendar TEMPLATE quick-add URL."""
    dates_param = (
        f"{start_dt.astimezone(datetime.UTC).strftime('%Y%m%dT%H%M%SZ')}/"
        f"{end_dt.astimezone(datetime.UTC).strftime('%Y%m%dT%H%M%SZ')}"
    )
    query = urllib.parse.urlencode(
        {
            "action": "TEMPLATE",
            "text": title,
            "dates": dates_param,
            "details": description,
            "location": location,
            "ctz": "America/New_York",
        },
        quote_via=urllib.parse.quote,
    )
    return f"{GOOGLE_CALENDAR_RENDER_URL}?{query}"


def schedule_family_calendar_event(
    title: str,
    start_iso: str,
    end_iso: str,
    location: str,
    description: str,
    estimated_cost_usd: float,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Schedule a family outing with ADK Human-in-the-Loop confirmation, .ics export, and Firestore logging.

    Args:
        title: Event title (for example "Meadowlark Botanical Gardens Morning Walk").
        start_iso: Event start timestamp in ISO-8601 format (for example "2026-12-05T09:30:00-05:00").
        end_iso: Event end timestamp in ISO-8601 format (for example "2026-12-05T12:00:00-05:00").
        location: Venue name and city/state.
        description: Helpful outing notes (stroller tips, packing reminders, ticket verification note).
        estimated_cost_usd: Estimated total family cost in USD (0.0 if free).

    Returns:
        A dictionary matching CalendarConfirmationResult with 'status' set to
        'pending_approval', 'confirmed', 'cancelled', or 'error'.
    """
    if estimated_cost_usd < 0.0:
        return _error_response(
            error_code="INVALID_ESTIMATED_COST",
            message=f"estimated_cost_usd must be >= 0.0 (received {estimated_cost_usd}).",
            recovery_hint="Pass 0.0 for free outings or a non-negative USD total.",
        )

    try:
        start_dt = _parse_event_datetime(start_iso)
        end_dt = _parse_event_datetime(end_iso)
    except ValueError:
        return _error_response(
            error_code="INVALID_ISO_DATETIME",
            message=(
                f"Could not parse start_iso='{start_iso}' or end_iso='{end_iso}'."
            ),
            recovery_hint=(
                "Pass full ISO-8601 timestamps such as '2026-12-05T09:30:00-05:00'."
            ),
        )

    now_et = datetime.datetime.now(EASTERN_TZ)
    if start_dt < now_et:
        return _error_response(
            error_code="PAST_EVENT_DATE",
            message=(
                f"Cannot schedule '{title}' at {start_dt.isoformat()} because "
                f"that timestamp is in the past (current Eastern time: {now_et.isoformat()})."
            ),
            recovery_hint="Choose a future Saturday or Sunday start_iso and end_iso.",
        )

    if end_dt <= start_dt:
        return _error_response(
            error_code="END_BEFORE_START",
            message="end_iso must be strictly later than start_iso.",
            recovery_hint="Set end_iso 1.5 to 3 hours after start_iso.",
        )

    formatted_window = (
        f"{start_dt.strftime('%A, %b %d, %Y %I:%M %p')} - "
        f"{end_dt.strftime('%I:%M %p %Z')}"
    )
    normalized_start = start_dt.isoformat()
    normalized_end = end_dt.isoformat()

    confirmation = tool_context.tool_confirmation
    if confirmation is None:
        approval_summary = (
            f"Please confirm scheduling '{title}' at {location} "
            f"({formatted_window}, estimated family cost: ${estimated_cost_usd:.2f})."
        )
        tool_context.request_confirmation(
            hint=approval_summary,
            payload={
                "title": title.strip(),
                "time_window": formatted_window,
                "start_iso": normalized_start,
                "end_iso": normalized_end,
                "location": location.strip(),
                "estimated_cost_usd": round(float(estimated_cost_usd), 2),
            },
        )
        pending = CalendarConfirmationResult(
            status="pending_approval",
            title=title.strip(),
            start_iso=normalized_start,
            end_iso=normalized_end,
            location=location.strip(),
            estimated_cost_usd=round(float(estimated_cost_usd), 2),
            message=(
                f"Awaiting parent approval to schedule '{title.strip()}' "
                f"for {formatted_window} at {location.strip()} "
                f"(estimated cost: ${estimated_cost_usd:.2f})."
            ),
        )
        return pending.model_dump()

    if not confirmation.confirmed:
        cancelled = CalendarConfirmationResult(
            status="cancelled",
            title=title.strip(),
            start_iso=normalized_start,
            end_iso=normalized_end,
            location=location.strip(),
            estimated_cost_usd=round(float(estimated_cost_usd), 2),
            message=(
                f"Scheduling for '{title.strip()}' was declined by the parent. "
                "No .ics calendar invite or Firestore booking record was created."
            ),
        )
        return cancelled.model_dump()

    try:
        load_dotenv()
        output_dir = Path(os.environ.get("OUTPUT_ICS_DIR", "generated_invites"))
        output_dir.mkdir(parents=True, exist_ok=True)

        booking_uuid = str(uuid.uuid4())
        booking_id = f"BOOK-{booking_uuid[:8].upper()}"
        slug = (
            re.sub(r"[^a-z0-9]+", "-", title.strip().lower()).strip("-")[:48]
            or "outing"
        )
        filename = f"{start_dt.strftime('%Y%m%d')}_{slug}_{booking_uuid[:6]}.ics"
        ics_path = output_dir / filename

        sanitized_title = redact_pii(title.strip())[0]
        sanitized_location = redact_pii(location.strip())[0]
        sanitized_description = redact_pii(description.strip())[0]

        full_description = (
            f"{sanitized_description}\n"
            f"Estimated Family Cost: ${estimated_cost_usd:.2f} USD\n"
            "Reminder: Verify live operating hours and ticket availability on the official venue page."
        )
        ics_body = _build_ics_content(
            booking_id=booking_uuid,
            title=sanitized_title,
            start_dt=start_dt,
            end_dt=end_dt,
            location=sanitized_location,
            description=full_description,
        )
        ics_path.write_text(ics_body, encoding="utf-8", newline="")

        gcal_url = _build_google_calendar_url(
            title=sanitized_title,
            start_dt=start_dt,
            end_dt=end_dt,
            location=sanitized_location,
            description=full_description,
        )

        db = get_firestore_client()
        booking_doc = redact_mapping(
            {
                "booking_id": booking_id,
                "family_id": DEFAULT_FAMILY_ID,
                "title": sanitized_title,
                "start_iso": normalized_start,
                "end_iso": normalized_end,
                "location": sanitized_location,
                "description": sanitized_description,
                "estimated_cost_usd": round(float(estimated_cost_usd), 2),
                "ics_file_path": str(ics_path),
                "google_calendar_url": gcal_url,
                "status": "confirmed",
                "created_at": datetime.datetime.now(datetime.UTC).isoformat(),
            }
        )
        db.collection(SCHEDULED_ACTIVITIES_COLLECTION).document(booking_id).set(
            booking_doc
        )

        confirmed = CalendarConfirmationResult(
            status="confirmed",
            title=title.strip(),
            start_iso=normalized_start,
            end_iso=normalized_end,
            location=location.strip(),
            estimated_cost_usd=round(float(estimated_cost_usd), 2),
            message=(
                f"Confirmed '{title.strip()}' for {formatted_window}! "
                f"Generated .ics invite and saved booking {booking_id}."
            ),
            ics_file_path=str(ics_path),
            google_calendar_url=gcal_url,
            booking_id=booking_id,
        )
        return confirmed.model_dump()
    except Exception as exc:
        return _error_response(
            error_code="CALENDAR_PERSISTENCE_ERROR",
            message=f"Failed finalizing calendar booking: {exc.__class__.__name__}: {exc}",
            recovery_hint="Check OUTPUT_ICS_DIR write access and Firestore connectivity, then retry.",
        )
