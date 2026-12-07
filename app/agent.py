"""Multi-agent orchestration for the Northern VA / DC Family Activity Planner."""

from __future__ import annotations

import logging
import os
import warnings

from dotenv import load_dotenv

load_dotenv()
# Gemini 3.x models on Vertex AI require the global endpoint to avoid regional 404s;
# Agent Runtime compute and Cloud Firestore remain regional.
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")

from google.adk.agents import (  # noqa: E402
    LlmAgent,
    ParallelAgent,
    SequentialAgent,
)
from google.adk.agents.callback_context import CallbackContext  # noqa: E402
from google.adk.apps.app import (  # noqa: E402
    App,
    EventsCompactionConfig,
    ResumabilityConfig,
)
from google.adk.models import Gemini  # noqa: E402
from google.adk.tools import AgentTool, google_search  # noqa: E402
from google.adk.tools.preload_memory_tool import PreloadMemoryTool  # noqa: E402
from google.genai import types  # noqa: E402

from app.observability import (  # noqa: E402
    after_tool_outcome_callback,
    before_model_safety_callback,
    before_tool_intent_callback,
    log_structured_event,
    on_tool_error_callback,
)
from app.prompts import (  # noqa: E402
    FAMILY_CONTEXT_AGENT_INSTRUCTION,
    ITINERARY_FORMATTER_INSTRUCTION,
    ITINERARY_PLANNER_INSTRUCTION,
    LOCAL_EVENTS_RESEARCHER_INSTRUCTION,
    ROOT_COORDINATOR_INSTRUCTION,
    WEATHER_FORECAST_AGENT_INSTRUCTION,
)
from app.schemas import WeekendPlanResponse  # noqa: E402
from app.tools import (  # noqa: E402
    estimate_drive_time_from_home,
    fetch_past_family_activities,
    fetch_weekend_weather_forecast,
    lookup_family_preferences,
    record_past_family_activity,
    schedule_family_calendar_event,
    update_family_preferences,
)

FAST_MODEL = os.environ.get("FAST_MODEL", "gemini-3.8-flash")
PLANNER_MODEL = os.environ.get("PLANNER_MODEL", "gemini-3.1-pro-preview")

RETRY_OPTIONS = types.HttpRetryOptions(attempts=5, initial_delay=1.0)

# gemini-3.8-flash supports LOW, MEDIUM (default), or HIGH (never MINIMAL).
FAST_GENERATION_CONFIG = types.GenerateContentConfig(
    thinking_config=types.ThinkingConfig(
        thinking_level=types.ThinkingLevel.LOW,
    ),
)

_SHARED_AGENT_CALLBACKS = {
    "before_model_callback": before_model_safety_callback,
    "before_tool_callback": before_tool_intent_callback,
    "after_tool_callback": after_tool_outcome_callback,
    "on_tool_error_callback": on_tool_error_callback,
}


def _build_fast_model() -> Gemini:
    """Instantiate the fast Gemini model with resilient HTTP retry settings."""
    return Gemini(model=FAST_MODEL, retry_options=RETRY_OPTIONS)


def _build_planner_model() -> Gemini:
    """Instantiate the deep-reasoning Pro planner model with resilient HTTP retries."""
    return Gemini(model=PLANNER_MODEL, retry_options=RETRY_OPTIONS)


# 1. Parallel Specialist Sub-Agents
local_events_researcher = LlmAgent(
    name="local_events_researcher",
    description=(
        "Searches the web for kid-friendly Northern VA and Washington, DC "
        "weekend events, museums, parks, and seasonal festivals."
    ),
    model=_build_fast_model(),
    generate_content_config=FAST_GENERATION_CONFIG,
    instruction=LOCAL_EVENTS_RESEARCHER_INSTRUCTION,
    # Isolated to built-in google_search only (never mixed with custom function tools).
    tools=[google_search],
    output_key="candidate_events",
    **_SHARED_AGENT_CALLBACKS,
)

weather_forecast_agent = LlmAgent(
    name="weather_forecast_agent",
    description=(
        "Retrieves Saturday and Sunday Open-Meteo forecasts and indoor/outdoor "
        "suitability ratings for Northern VA and DC."
    ),
    model=_build_fast_model(),
    generate_content_config=FAST_GENERATION_CONFIG,
    instruction=WEATHER_FORECAST_AGENT_INSTRUCTION,
    tools=[fetch_weekend_weather_forecast],
    output_key="weather_report",
    **_SHARED_AGENT_CALLBACKS,
)

family_context_agent = LlmAgent(
    name="family_context_agent",
    description=(
        "Loads stored family preferences and bounded past outing history from Firestore."
    ),
    model=_build_fast_model(),
    generate_content_config=FAST_GENERATION_CONFIG,
    instruction=FAMILY_CONTEXT_AGENT_INSTRUCTION,
    tools=[lookup_family_preferences, fetch_past_family_activities],
    output_key="family_context",
    **_SHARED_AGENT_CALLBACKS,
)

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    parallel_research_team = ParallelAgent(
        name="parallel_research_team",
        description=(
            "Concurrently gathers local NoVA/DC weekend events, weather forecast, "
            "and stored family preferences/history."
        ),
        sub_agents=[
            local_events_researcher,
            weather_forecast_agent,
            family_context_agent,
        ],
    )

# 2. Pro Reasoning & Drive-Time Ranking Agent
itinerary_planner_agent = LlmAgent(
    name="itinerary_planner_agent",
    description=(
        "Synthesizes candidate events, weekend weather, family preferences, and "
        "drive-time estimates into 3 ranked picks plus 1 rainy-day indoor backup."
    ),
    model=_build_planner_model(),
    instruction=ITINERARY_PLANNER_INSTRUCTION,
    tools=[estimate_drive_time_from_home],
    output_key="ranked_plan_draft",
    **_SHARED_AGENT_CALLBACKS,
)

# 3. Strict Schema Formatter Agent (no tools when output_schema is active)
itinerary_formatter_agent = LlmAgent(
    name="itinerary_formatter_agent",
    description=(
        "Formats the ranked weekend plan draft into a strict WeekendPlanResponse JSON payload."
    ),
    model=_build_fast_model(),
    generate_content_config=FAST_GENERATION_CONFIG,
    instruction=ITINERARY_FORMATTER_INSTRUCTION,
    output_schema=WeekendPlanResponse,
    output_key="final_plan_json",
    disallow_transfer_to_parent=True,
    disallow_transfer_to_peers=True,
    before_model_callback=before_model_safety_callback,
)

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    weekend_planning_pipeline = SequentialAgent(
        name="weekend_planning_pipeline",
        description=(
            "End-to-end weekend family planning pipeline: runs parallel research "
            "(events, weather, family history), ranks top 3 options + 1 rainy-day "
            "backup with drive times, and returns validated structured plan data."
        ),
        sub_agents=[
            parallel_research_team,
            itinerary_planner_agent,
            itinerary_formatter_agent,
        ],
    )


async def add_session_to_memory_callback(
    callback_context: CallbackContext,
) -> None:
    """Persist completed session turns to Memory Bank; warn smoothly if unavailable."""
    try:
        await callback_context.add_session_to_memory()
    except Exception as exc:
        log_structured_event(
            event_type="memory_bank_unavailable",
            severity=logging.WARNING,
            message=(
                "Skipping cross-session Memory Bank export in local/unconfigured mode."
            ),
            agent_name=getattr(callback_context, "agent_name", None),
            session_id=getattr(getattr(callback_context, "session", None), "id", None),
            invocation_id=getattr(callback_context, "invocation_id", None),
            details={
                "error_type": exc.__class__.__name__,
                "reason": str(exc),
            },
        )


# 4. Root Coordinator Agent (kept in sync with agents-cli-manifest.yaml root_agent_name)
root_agent = LlmAgent(
    name="family_planner_coordinator",
    description=(
        "Northern Virginia and Washington, DC weekend family activity coordinator "
        "for personalized outing recommendations, preference updates, and HITL calendar scheduling."
    ),
    model=_build_fast_model(),
    generate_content_config=FAST_GENERATION_CONFIG,
    instruction=ROOT_COORDINATOR_INSTRUCTION,
    tools=[
        AgentTool(agent=weekend_planning_pipeline),
        lookup_family_preferences,
        update_family_preferences,
        fetch_past_family_activities,
        record_past_family_activity,
        estimate_drive_time_from_home,
        schedule_family_calendar_event,
        PreloadMemoryTool(),
    ],
    after_agent_callback=add_session_to_memory_callback,
    **_SHARED_AGENT_CALLBACKS,
)

app = App(
    name="app",
    root_agent=root_agent,
    events_compaction_config=EventsCompactionConfig(
        compaction_interval=4,
        overlap_size=1,
    ),
    resumability_config=ResumabilityConfig(is_resumable=True),
)
