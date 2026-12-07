"""Strict Pydantic v2 schemas for family activity planning tools and structured outputs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SuitabilityRating = Literal[
    "outdoor_ideal",
    "mixed_pack_layers",
    "indoor_preferred",
    "weather_hazard_indoor_only",
]

DepartureWindow = Literal[
    "saturday_morning",
    "saturday_afternoon",
    "sunday_morning",
    "sunday_afternoon",
    "weekday_peak",
]

BudgetTier = Literal["free", "low", "moderate", "splurge"]

ActivitySetting = Literal["indoor", "outdoor", "mixed"]

RecommendedDay = Literal["Saturday", "Sunday", "Either"]

PricingConfidence = Literal[
    "verified_from_search",
    "estimated_verify_on_site",
    "free_public_venue",
]

ConfirmationStatus = Literal[
    "pending_approval",
    "confirmed",
    "cancelled",
    "error",
]


class WeatherWindow(BaseModel):
    """Weekend Saturday and Sunday weather summary and indoor/outdoor suitability."""

    location_name: str = Field(
        ...,
        min_length=2,
        description="Resolved Northern Virginia or Washington, DC area location name.",
    )
    latitude: float = Field(
        ...,
        ge=-90.0,
        le=90.0,
        description="Latitude in decimal degrees.",
    )
    longitude: float = Field(
        ...,
        ge=-180.0,
        le=180.0,
        description="Longitude in decimal degrees.",
    )
    saturday_date: str = Field(
        ...,
        description="Saturday ISO-8601 date string (YYYY-MM-DD).",
    )
    sunday_date: str = Field(
        ...,
        description="Sunday ISO-8601 date string (YYYY-MM-DD).",
    )
    saturday_high_f: float = Field(
        ...,
        ge=-50.0,
        le=140.0,
        description="Forecast Saturday high temperature in degrees Fahrenheit.",
    )
    saturday_low_f: float = Field(
        ...,
        ge=-60.0,
        le=130.0,
        description="Forecast Saturday low temperature in degrees Fahrenheit.",
    )
    saturday_precip_prob_pct: int = Field(
        ...,
        ge=0,
        le=100,
        description="Maximum Saturday precipitation probability percentage (0-100).",
    )
    saturday_wmo_code: int = Field(
        ...,
        ge=0,
        le=99,
        description="Open-Meteo WMO weather interpretation code for Saturday.",
    )
    saturday_condition: str = Field(
        ...,
        description="Human-readable WMO weather condition label for Saturday.",
    )
    sunday_high_f: float = Field(
        ...,
        ge=-50.0,
        le=140.0,
        description="Forecast Sunday high temperature in degrees Fahrenheit.",
    )
    sunday_low_f: float = Field(
        ...,
        ge=-60.0,
        le=130.0,
        description="Forecast Sunday low temperature in degrees Fahrenheit.",
    )
    sunday_precip_prob_pct: int = Field(
        ...,
        ge=0,
        le=100,
        description="Maximum Sunday precipitation probability percentage (0-100).",
    )
    sunday_wmo_code: int = Field(
        ...,
        ge=0,
        le=99,
        description="Open-Meteo WMO weather interpretation code for Sunday.",
    )
    sunday_condition: str = Field(
        ...,
        description="Human-readable WMO weather condition label for Sunday.",
    )
    max_weekend_precip_prob_pct: int = Field(
        ...,
        ge=0,
        le=100,
        description="Peak precipitation probability across Saturday and Sunday.",
    )
    suitability_rating: SuitabilityRating = Field(
        ...,
        description="Overall weekend indoor/outdoor suitability classification.",
    )
    planning_guidance: str = Field(
        ...,
        description="Actionable guidance for choosing outdoor vs indoor family venues.",
    )


class DriveTimeResult(BaseModel):
    """Estimated Northern VA / DC weekend drive distance and travel duration."""

    origin_hub: str = Field(
        ...,
        description="Family home hub used as the origin point.",
    )
    destination_name: str = Field(
        ...,
        description="Target venue or neighborhood name.",
    )
    destination_lat: float = Field(
        ...,
        ge=-90.0,
        le=90.0,
        description="Resolved destination latitude in decimal degrees.",
    )
    destination_lon: float = Field(
        ...,
        ge=-180.0,
        le=180.0,
        description="Resolved destination longitude in decimal degrees.",
    )
    straight_line_miles: float = Field(
        ...,
        ge=0.0,
        le=500.0,
        description="Great-circle Haversine distance in miles.",
    )
    estimated_road_miles: float = Field(
        ...,
        ge=0.0,
        le=750.0,
        description="Estimated road distance applying regional route circuity.",
    )
    departure_window: DepartureWindow = Field(
        ...,
        description="Weekend or peak travel departure window.",
    )
    estimated_drive_minutes: int = Field(
        ...,
        ge=1,
        le=600,
        description="Estimated door-to-parking travel time in minutes.",
    )
    max_drive_minutes: int = Field(
        ...,
        ge=5,
        le=240,
        description="Configured family maximum one-way drive limit in minutes.",
    )
    exceeds_max_drive: bool = Field(
        ...,
        description="True when estimated_drive_minutes exceeds max_drive_minutes.",
    )
    route_note: str = Field(
        ...,
        description="Contextual note covering traffic, bridges, or parking buffer.",
    )


class FamilyPreferences(BaseModel):
    """Privacy-safe stored preferences for a Northern VA / DC family."""

    family_label: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Display label for the household profile (no raw PII).",
    )
    home_hub: str = Field(
        ...,
        min_length=2,
        max_length=80,
        description="General city or neighborhood hub (never a street address).",
    )
    home_zip: str = Field(
        ...,
        pattern=r"^\d{5}$",
        description="Five-digit home ZIP code used for regional weather/routing.",
    )
    home_lat: float = Field(
        ...,
        ge=-90.0,
        le=90.0,
        description="Approximate hub latitude in decimal degrees.",
    )
    home_lon: float = Field(
        ...,
        ge=-180.0,
        le=180.0,
        description="Approximate hub longitude in decimal degrees.",
    )
    kid_ages: list[int] = Field(
        ...,
        min_length=1,
        max_length=10,
        description="Ages of children in years.",
    )
    max_drive_minutes: int = Field(
        ...,
        ge=5,
        le=180,
        description="Maximum comfortable one-way drive time in minutes.",
    )
    budget_tier: BudgetTier = Field(
        ...,
        description="Target family outing budget tier (free, low, moderate, splurge).",
    )
    preferred_categories: list[str] = Field(
        default_factory=list,
        description="Activity categories the family enjoys most.",
    )
    avoid_categories: list[str] = Field(
        default_factory=list,
        description="Activity categories or crowd conditions to avoid.",
    )
    accessibility_notes: str = Field(
        default="",
        max_length=500,
        description="Stroller, mobility, or sensory accessibility preferences.",
    )
    weather_sensitivity: str = Field(
        default="",
        max_length=500,
        description="Thresholds for switching from outdoor to indoor venues.",
    )


class PastActivityRecord(BaseModel):
    """Completed family outing stored in Firestore past_activities."""

    activity_id: str = Field(
        ...,
        min_length=1,
        description="Firestore document identifier for the activity.",
    )
    title: str = Field(
        ...,
        min_length=2,
        max_length=160,
        description="Venue or event name.",
    )
    location: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description="City and state/district where the activity took place.",
    )
    category: str = Field(
        ...,
        min_length=2,
        max_length=80,
        description="Activity category label.",
    )
    date_attended: str = Field(
        ...,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="ISO-8601 date attended (YYYY-MM-DD).",
    )
    setting: ActivitySetting = Field(
        ...,
        description="Whether the venue is indoor, outdoor, or mixed.",
    )
    rating: int = Field(
        ...,
        ge=1,
        le=5,
        description="Family satisfaction rating from 1 (poor) to 5 (loved it).",
    )
    notes: str = Field(
        default="",
        max_length=600,
        description="Parent notes on highlights, kids' reactions, or timing tips.",
    )
    would_repeat: bool = Field(
        default=True,
        description="Whether the family would gladly visit again in the future.",
    )


class ActivityRecommendation(BaseModel):
    """Single ranked weekend family activity option or indoor backup."""

    rank: int = Field(
        ...,
        ge=1,
        le=4,
        description="Rank order (1-3 for primary options, 4 for rainy-day backup).",
    )
    title: str = Field(
        ...,
        description="Specific venue, park, museum, or seasonal event title.",
    )
    venue_location: str = Field(
        ...,
        description="City/neighborhood and state or district (for example Alexandria, VA).",
    )
    category: str = Field(
        ...,
        description="Activity category aligned with family preferences.",
    )
    recommended_day: RecommendedDay = Field(
        ...,
        description="Best day of the weekend given forecast and crowd patterns.",
    )
    suggested_time_window: str = Field(
        ...,
        description="Recommended outing window honoring morning energy and afternoon naps.",
    )
    setting: ActivitySetting = Field(
        ...,
        description="Venue setting: indoor, outdoor, or mixed.",
    )
    estimated_drive_minutes: int = Field(
        ...,
        ge=0,
        le=240,
        description="Estimated one-way drive duration from the family home hub.",
    )
    within_drive_limit: bool = Field(
        ...,
        description="Whether the drive time respects the family max_drive_minutes.",
    )
    estimated_total_cost_usd: float = Field(
        ...,
        ge=0.0,
        le=1000.0,
        description="Estimated total cost in USD for the family (0.0 if free).",
    )
    pricing_confidence: PricingConfidence = Field(
        ...,
        description="Whether cost was verified via search, estimated, or free public entry.",
    )
    stroller_friendly: bool = Field(
        ...,
        description="True if paths and facilities comfortably accommodate a stroller.",
    )
    age_fit_summary: str = Field(
        ...,
        description="Why this outing works specifically for the children's ages.",
    )
    why_it_fits: str = Field(
        ...,
        description="Personalized rationale tying weather, preferences, and novelty.",
    )
    safety_and_logistics_note: str = Field(
        ...,
        description="Parking, timed-entry, stroller, weather, or child-safety tips.",
    )
    verification_note: str = Field(
        ...,
        description="Source attribution or reminder to verify live hours and tickets.",
    )


class WeekendPlanResponse(BaseModel):
    """Strict structured weekend itinerary produced by itinerary_formatter_agent."""

    weekend_dates: str = Field(
        ...,
        description="Saturday and Sunday date range covered by this plan.",
    )
    home_hub: str = Field(
        ...,
        description="Family home hub used for weather and drive-time calculations.",
    )
    weather_summary: str = Field(
        ...,
        description="Concise Saturday and Sunday forecast summary.",
    )
    suitability_rating: SuitabilityRating = Field(
        ...,
        description="Overall weekend weather suitability rating.",
    )
    top_recommendations: list[ActivityRecommendation] = Field(
        ...,
        min_length=3,
        max_length=3,
        description="Top 3 ranked weekend activity recommendations.",
    )
    rainy_day_backup: ActivityRecommendation = Field(
        ...,
        description="Dedicated indoor backup option if weather deteriorates.",
    )
    filtered_out_notes: list[str] = Field(
        default_factory=list,
        description="Venues intentionally excluded due to <30-day recency or <=2 rating.",
    )
    safety_reminders: list[str] = Field(
        default_factory=list,
        description="Key weather, hydration, crowd, or child-safety reminders.",
    )


class CalendarConfirmationResult(BaseModel):
    """Structured result from the Human-in-the-Loop calendar scheduling tool."""

    status: ConfirmationStatus = Field(
        ...,
        description="Execution status: pending_approval, confirmed, cancelled, or error.",
    )
    title: str = Field(
        ...,
        description="Scheduled family activity title.",
    )
    start_iso: str = Field(
        ...,
        description="Normalized ISO-8601 event start timestamp.",
    )
    end_iso: str = Field(
        ...,
        description="Normalized ISO-8601 event end timestamp.",
    )
    location: str = Field(
        ...,
        description="Event venue location.",
    )
    estimated_cost_usd: float = Field(
        ...,
        ge=0.0,
        description="Estimated total outing cost in USD.",
    )
    message: str = Field(
        ...,
        description="Human-readable explanation of the confirmation state.",
    )
    ics_file_path: str | None = Field(
        default=None,
        description="Relative or absolute path to the generated .ics invite when confirmed.",
    )
    google_calendar_url: str | None = Field(
        default=None,
        description="Pre-filled Google Calendar template link when confirmed.",
    )
    booking_id: str | None = Field(
        default=None,
        description="Firestore scheduled_activities document ID when confirmed.",
    )
