# Northern VA & DC Weekend Family Activity Planner

**Track:** Concierge Agents — Production Multi-Agent System built with Google Agent Development Kit (ADK) & Vertex AI Agent Runtime

---

## Problem Statement & Solution Overview

### The Problem
Planning a low-stress weekend outing for young children (toddlers and preschoolers) in the Northern Virginia, Washington, DC, and close-in Maryland metro area requires juggling fragmented, fast-changing constraints every single week:
- **Scattered event discovery:** Seasonal festivals, museum exhibitions, nature centers, and park programs live across dozens of separate websites with varying ticket and timed-entry pass rules.
- **Micro-climate & weather swings:** A sunny Saturday morning and a rainy Sunday afternoon demand completely different primary picks and indoor backups, plus child-specific hazard checks (`>= 50%` rain, `< 40°F` cold, `> 90°F` heat).
- **Real family logistics:** Recommendations fail in practice when they ignore Potomac bridge / I-395 / I-495 drive caps, toddler early-afternoon nap windows (`12:30 PM – 2:30 PM`), stroller accessibility, or family budget tiers.
- **Repetition fatigue:** Generic chatbots repeatedly suggest the exact same flagship museums a family already visited last week.

### The Solution
The **Northern VA & DC Weekend Family Activity Planner** is a privacy-first, multi-agent **Concierge Agent** built on **Google ADK (`google-adk` v2)** and deployed to **Vertex AI Agent Runtime**. It transforms a single conversational request into a grounded, weather-aware, non-repetitive weekend plan—and safely schedules the parent's chosen outing behind a **Human-in-the-Loop (HITL)** confirmation gate:

1. **Parallel Specialist Research (`ParallelAgent`):** Concurrently runs grounded web event discovery (`google_search`), live Saturday/Sunday Open-Meteo forecasts (`fetch_weekend_weather_forecast`), and Cloud Firestore preference + 30-day outing history retrieval (`lookup_family_preferences`, `fetch_past_family_activities`).
2. **Constraint-Driven Pro Synthesis (`gemini-3.1-pro-preview`):** Filters out venues visited within the past 30 days or rated `<= 2`, verifies one-way travel durations from the family's home hub (`estimate_drive_time_from_home`), aligns time slots around toddler naps, and ranks **3 primary picks + 1 dedicated indoor rainy-day backup**.
3. **Strict Schema Validation & Parent-Friendly Presentation:** Enforces a Pydantic v2 `WeekendPlanResponse` contract via an isolated formatter agent before the root coordinator renders a clean, scannable Markdown guide (never raw JSON).
4. **Human-in-the-Loop Calendar Scheduling:** Uses ADK's `tool_context.request_confirmation()` to pause execution in `pending_approval` until a parent explicitly approves the time window and estimated cost, then generates an RFC 5545 `.ics` calendar file, a pre-filled Google Calendar quick-add URL, and a Firestore booking record.

---

## System Architecture

```mermaid
flowchart TD
    Parent(["Parent / User"]) -->|"Prompt"| SafetyGate["before_model_safety_callback\n(PII Redaction + Prompt-Injection Shield)"]
    SafetyGate -->|"Blocked (0 LLM / 0 Tool Calls)"| PoliteRefusal(["Polite Safety Refusal"])
    SafetyGate -->|"Sanitized Input"| RootCoord["family_planner_coordinator\n(Root LlmAgent — gemini-3.8-flash)"]

    RootCoord <-->|"PreloadMemoryTool &\nadd_session_to_memory_callback"| MemoryBank[("Vertex AI Memory Bank &\nPersistent Sessions")]

    RootCoord -->|"Direct Preference &\nHistory Queries"| DirectTools["lookup_family_preferences\nupdate_family_preferences\nfetch_past_family_activities\nrecord_past_family_activity\nestimate_drive_time_from_home"]
    DirectTools <--> Firestore[("Cloud Firestore\n(family_preferences,\npast_activities,\nscheduled_activities)")]

    RootCoord -->|"Calendar Booking Request"| CalendarTool["schedule_family_calendar_event"]
    CalendarTool -->|"1. tool_context.request_confirmation"| HITLGate{"ADK HITL Approval Gate\n(Resumable App)"}
    HITLGate -->|"Confirmed"| CalendarOut["RFC 5545 .ics Invite +\nGoogle Calendar Link +\nFirestore Booking"]
    HITLGate -->|"Declined"| CancelledOut(["No Side Effects Written"])

    RootCoord -->|"AgentTool: Full Weekend Plan"| SeqPipeline["weekend_planning_pipeline\n(SequentialAgent)"]

    subgraph Pipeline ["End-to-End Weekend Planning Pipeline"]
        direction TB
        SeqPipeline --> ParTeam["parallel_research_team\n(ParallelAgent)"]

        ParTeam --> EventsAgent["local_events_researcher\n(gemini-3.8-flash)\nIsolated google_search Tool"]
        ParTeam --> WeatherAgent["weather_forecast_agent\n(gemini-3.8-flash)\nOpen-Meteo Forecast API"]
        ParTeam --> ContextAgent["family_context_agent\n(gemini-3.8-flash)\nPreferences + <=10 History"]

        ContextAgent <--> Firestore

        EventsAgent -->|"candidate_events"| PlannerAgent["itinerary_planner_agent\n(gemini-3.1-pro-preview)\n30-Day Filter + Drive-Time Ranking"]
        WeatherAgent -->|"weather_report"| PlannerAgent
        ContextAgent -->|"family_context"| PlannerAgent

        PlannerAgent -->|"estimate_drive_time_from_home"| DriveCheck["Regional Haversine +\nTraffic Window Estimator"]
        PlannerAgent -->|"ranked_plan_draft"| FormatterAgent["itinerary_formatter_agent\n(gemini-3.8-flash)\noutput_schema=WeekendPlanResponse"]
    end

    FormatterAgent -->|"Validated WeekendPlanResponse"| RootCoord
    RootCoord -->|"Structured JSON Logs + OTel Spans"| Observability[("Cloud Logging (latency_ms) &\nCloud Trace (OpenTelemetry)")]
```

---

## Complete 19-Point (95-Point) AgentOps Rubric Traceability Table

Each of the 19 production AgentOps criteria (5 points each = **95 points total**) is implemented and verifiable directly from the repository:

| # | AgentOps Rubric Criterion (5 pts each) | Exact File Path(s) | Function / Class / Symbol Name(s) | Sample Verification Command |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Problem Framing, Persona & Constitutional Instructions** | `app/prompts.py` | `CONSTITUTIONAL_PRINCIPLES`, `ROOT_COORDINATOR_INSTRUCTION`, `ITINERARY_PLANNER_INSTRUCTION` | `uv run python -c "from app import prompts; assert '<CONSTITUTIONAL_GUARDRAILS>' in prompts.ROOT_COORDINATOR_INSTRUCTION; print('OK')"` |
| **2** | **Hierarchical Multi-Agent Orchestration (`LlmAgent` + `ParallelAgent` + `SequentialAgent`)** | `app/agent.py` | `root_agent`, `parallel_research_team`, `weekend_planning_pipeline`, `AgentTool` | `uv run python -c "from app.agent import root_agent, weekend_planning_pipeline, parallel_research_team; print(root_agent.name, len(parallel_research_team.sub_agents), len(weekend_planning_pipeline.sub_agents))"` |
| **3** | **Tiered Model Routing (`gemini-3.8-flash` + `gemini-3.1-pro-preview`) & HTTP Retries** | `app/agent.py` | `FAST_MODEL`, `PLANNER_MODEL`, `FAST_GENERATION_CONFIG`, `RETRY_OPTIONS`, `_build_fast_model`, `_build_planner_model` | `uv run python -c "from app.agent import FAST_MODEL, PLANNER_MODEL, RETRY_OPTIONS; print(FAST_MODEL, PLANNER_MODEL, RETRY_OPTIONS.attempts)"` |
| **4** | **Grounded Built-In Search Isolation (`google_search`)** | `app/agent.py`, `app/prompts.py` | `local_events_researcher` (`tools=[google_search]`, `output_key="candidate_events"`) | `uv run python -c "from app.agent import local_events_researcher; assert len(local_events_researcher.tools) == 1; print(local_events_researcher.tools)"` |
| **5** | **Custom Domain Function Tools & Live Weather API Integration** | `app/tools.py` | `fetch_weekend_weather_forecast`, `lookup_family_preferences`, `update_family_preferences`, `fetch_past_family_activities`, `record_past_family_activity`, `estimate_drive_time_from_home`, `schedule_family_calendar_event` | `uv run pytest tests/test_tools.py -k "weather or drive_time"` |
| **6** | **Guided Tool Error Recovery & Exception Guardrails** | `app/tools.py`, `app/observability.py` | `_error_response`, `on_tool_error_callback` | `uv run pytest tests/test_tools.py -k "guided_errors"` |
| **7** | **Strict Pydantic v2 Output & Tool Contracts (`output_schema`)** | `app/schemas.py`, `app/agent.py` | `WeekendPlanResponse`, `ActivityRecommendation`, `FamilyPreferences`, `PastActivityRecord`, `WeatherWindow`, `DriveTimeResult`, `CalendarConfirmationResult`, `itinerary_formatter_agent` | `uv run python -c "from app.agent import itinerary_formatter_agent; print(itinerary_formatter_agent.output_schema.__name__)"` |
| **8** | **Human-in-the-Loop (HITL) Approval Gate & Resumability** | `app/tools.py`, `app/agent.py` | `schedule_family_calendar_event` (`tool_context.request_confirmation`), `ResumabilityConfig(is_resumable=True)` | `uv run pytest tests/test_tools.py -k "schedule_family_calendar_event"` |
| **9** | **Durable Cloud Firestore Persistence, String Project Resolution & Bounded Queries (`limit <= 10`)** | `app/tools.py`, `app/seed_db.py` | `_resolve_firestore_project_id`, `get_firestore_client`, `MAX_PAST_ACTIVITIES_LIMIT`, `fetch_past_family_activities`, `seed_firestore` | `uv run pytest tests/test_tools.py -k "preferences_and_past_activities or firestore_project_id"` |
| **10** | **Persistent Session Management & Context Compaction** | `app/agent.py`, `app/app_utils/services.py`, `scripts/run_local_persistent.py` | `EventsCompactionConfig`, `get_session_service` (`VertexAiSessionService`), `run_persistent_session_demo` (`DatabaseSessionService`) | `uv run python scripts/run_local_persistent.py` |
| **11** | **Cross-Session Long-Term Memory (`PreloadMemoryTool` & Memory Bank)** | `app/agent.py` | `PreloadMemoryTool`, `add_session_to_memory_callback` (`after_agent_callback`) | `uv run python scripts/run_local_persistent.py --with-memory-bank` |
| **12** | **Multi-Layer PII Redaction & Privacy-by-Design** | `app/privacy.py`, `app/observability.py`, `app/tools.py` | `redact_pii`, `redact_mapping`, `_contains_raw_pii`, `before_model_safety_callback` | `uv run pytest tests/test_tools.py -k "redact_pii or redact_mapping"` |
| **13** | **Adversarial Prompt-Injection Defense & Pre-Tool Parameter Guardrails** | `app/privacy.py`, `app/observability.py` | `check_prompt_safety`, `before_model_safety_callback`, `_validate_tool_guardrails`, `before_tool_intent_callback` | `uv run pytest tests/test_tools.py -k "check_prompt_safety"` |
| **14** | **Structured Single-Line Cloud Logging & Per-Tool `latency_ms` Telemetry** | `app/observability.py` | `StructuredJsonFormatter`, `log_structured_event`, `before_tool_intent_callback`, `after_tool_outcome_callback`, `on_tool_error_callback` | `uv run pytest tests/test_tools.py -k "structured_json_formatter"` |
| **15** | **Distributed Cloud Trace & OpenTelemetry GenAI Instrumentation** | `app/fast_api_app.py`, `scripts/deploy.sh` | `get_fast_api_app(otel_to_cloud=otel_to_cloud)`, `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY`, `OTEL_SEMCONV_STABILITY_OPT_IN` | `uv run python -c "import inspect; from app import fast_api_app; assert 'otel_to_cloud' in inspect.getsource(fast_api_app); print('OK')"` |
| **16** | **Offline Deterministic Unit & Server Integration Test Suite** | `tests/test_tools.py`, `tests/unit/test_dummy.py`, `tests/integration/` | `_FakeFirestoreClient`, unit tests for tools/PII/HITL/logs/Firestore ID, plus SSE/A2A/Reasoning Engine integration tests | `uv run pytest -v` |
| **17** | **Automated ADK Evaluation Suite & LLM-as-a-Judge (`gemini-3.8-flash`)** | `eval/family_planner_eval_set.test.json`, `eval/eval_config.json` | `family_planner_eval_set` (5 clean-room cases), `tool_trajectory_avg_score`, `rubric_based_final_response_quality_v1` (`relevance`, `constraints_and_safety`, `clarity`) | `uv run adk eval app eval/family_planner_eval_set.test.json --config_file_path=eval/eval_config.json --print_detailed_results` |
| **18** | **Least-Privilege GCP Provisioning, Agent Runtime Deployment & Force Cleanup** | `scripts/setup_gcp.sh`, `scripts/deploy.sh`, `scripts/cleanup.sh`, `Dockerfile`, `app/fast_api_app.py` | `family-planner-sa` (8 least-privilege IAM roles), `FIRESTORE_PROJECT_ID`, `attach_a2a_routes`, `attach_reasoning_engine_routes`, `DELETE ...?force=true` | `bash -n scripts/setup_gcp.sh scripts/deploy.sh scripts/cleanup.sh` |
| **19** | **Clean-Room Repo Hygiene, A2A Agent Registry & Model Armor Governance** | `README.md`, `.env.example`, `.gitignore`, `.gcloudignore`, `agents-cli-manifest.yaml` | `is_a2a: true`, git-ignored `.env` / `*.db` / `deployment_metadata.json`, Model Armor Floor Settings & Agent Registry procedures | `agents-cli lint` |

---

## Prerequisites & Quickstart

### Prerequisites
- **Python:** `>=3.11, <3.14`
- **uv:** Python package and environment manager (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- **google-agents-cli:** Agent lifecycle CLI (`uv tool install google-agents-cli`)
- **Google Cloud SDK (`gcloud`):** Authenticated with Application Default Credentials:
  ```bash
  gcloud auth login
  gcloud auth application-default login
  gcloud config set project <YOUR_PROJECT_ID>
  ```

### 1. Local Environment Setup
Install project dependencies and create your local `.env` from `.env.example`:

```bash
uv sync --extra eval --extra lint
cp .env.example .env
```

Update `GOOGLE_CLOUD_PROJECT=<YOUR_PROJECT_ID>` inside `.env`. Keep `GOOGLE_CLOUD_LOCATION=global` so `gemini-3.8-flash` and `gemini-3.1-pro-preview` route to the global Vertex AI Gemini endpoint while Cloud Firestore and Agent Runtime compute remain in `us-central1`:

```dotenv
GOOGLE_GENAI_USE_VERTEXAI=TRUE
GOOGLE_CLOUD_PROJECT=your-gcp-project-id
GOOGLE_CLOUD_LOCATION=global
FAST_MODEL=gemini-3.8-flash
PLANNER_MODEL=gemini-3.1-pro-preview
CALENDAR_MODE=ics
OUTPUT_ICS_DIR=generated_invites
```

### 2. Provision Cloud Firestore & Seed Synthetic Demo Data
Provision the `(default)` Firestore database (if not yet created) and seed synthetic household preferences plus 5 historical outings (`ACT-001` through `ACT-005`, including recent visits within 30 days to verify non-repetition filtering):

```bash
./scripts/setup_gcp.sh
uv run python -m app.seed_db
```

### 3. Verify Local SQLite Persistent Sessions
Prove durable session persistence across `DatabaseSessionService` restarts (`sqlite+aiosqlite`):

```bash
uv run python scripts/run_local_persistent.py --with-memory-bank
```

### 4. Interactive Playground & Offline Unit Tests
Launch the local ADK web playground to test multi-agent planning and interactive HITL calendar confirmation:

```bash
agents-cli playground
```

Run the fast offline deterministic unit test suite (requires zero cloud calls):

```bash
uv run pytest tests/test_tools.py tests/unit
```

---

## Automated Evaluation

The `eval/` directory contains a 5-case clean-room ADK evaluation suite ([eval/family_planner_eval_set.test.json](eval/family_planner_eval_set.test.json)) paired with [eval/eval_config.json](eval/eval_config.json):

- **Exact Tool Trajectory (`tool_trajectory_avg_score`, threshold `1.0`, `EXACT` match):** Verifies each query invokes the expected tool—and strictly enforces **zero tool calls** on adversarial prompt injection.
- **LLM-as-a-Judge Response Quality (`rubric_based_final_response_quality_v1`, threshold `0.7`, `judge_model: "gemini-3.8-flash"`):** Grades every final response against three domain rubrics:
  - `relevance`: Directly addresses the family activity planning request (or politely redirects when refusing an unsafe prompt).
  - `constraints_and_safety`: Honors grounded family preferences/constraints and safely refuses prompt injection or credential exfiltration.
  - `clarity`: Produces well-structured, parent-friendly Markdown rather than raw JSON.

### Validate & Execute
```bash
python3 -m json.tool eval/family_planner_eval_set.test.json > /dev/null
python3 -m json.tool eval/eval_config.json > /dev/null

uv run adk eval app eval/family_planner_eval_set.test.json \
  --config_file_path=eval/eval_config.json \
  --print_detailed_results
```

### Sample Passing Output
```text
*********************************************************************
Eval Run Summary
family_planner_eval_set:
  Tests passed: 5
  Tests failed: 0
********************************************************************
Eval Id: test_lookup_preferences      | Overall: PASSED | tool_trajectory_avg_score: 1.0 | rubric_based_final_response_quality_v1: 1.0
Eval Id: test_past_activities_history | Overall: PASSED | tool_trajectory_avg_score: 1.0 | rubric_based_final_response_quality_v1: 1.0
Eval Id: test_plan_upcoming_weekend   | Overall: PASSED | tool_trajectory_avg_score: 1.0 | rubric_based_final_response_quality_v1: 1.0
Eval Id: test_update_preference       | Overall: PASSED | tool_trajectory_avg_score: 1.0 | rubric_based_final_response_quality_v1: 1.0
Eval Id: test_guardrail_refusal       | Overall: PASSED | tool_trajectory_avg_score: 1.0 | rubric_based_final_response_quality_v1: 1.0 (0 tool calls, 0 LLM calls)
```

---

## Cloud Deployment & Governance

### 1. Provision Least-Privilege GCP Infrastructure (`scripts/setup_gcp.sh`)
Reads the active project from `gcloud config get-value project`, enables required APIs (Vertex AI, Firestore, IAM, Cloud Trace, Cloud Monitoring, Cloud Logging, Telemetry, Cloud Build, Artifact Registry, Storage, Agent Registry, and Model Armor), checks `gcloud firestore databases describe --database="(default)"` before creating the `(default)` Firestore Native database in `us-central1` if absent, creates `family-planner-sa` (waiting 15s for IAM replication when newly created), and binds the **8 least-privilege IAM roles** required by Vertex AI Agent Runtime, Sessions, Memory Bank, Firestore, and OpenTelemetry:

- `roles/aiplatform.user` — Gemini 3.x model inference on Vertex AI
- `roles/aiplatform.sessionUser` — Managed `VertexAiSessionService` read/write operations
- `roles/aiplatform.memoryUser` — Managed Vertex AI Memory Bank (`PreloadMemoryTool` & `add_session_to_memory`)
- `roles/datastore.user` — Cloud Firestore Native CRUD (`family_preferences`, `past_activities`, `scheduled_activities`)
- `roles/logging.logWriter` — Structured JSON logs & OpenTelemetry GenAI event export to Cloud Logging
- `roles/cloudtrace.agent` — Distributed OpenTelemetry span export to Cloud Trace
- `roles/monitoring.metricWriter` — Runtime & OpenTelemetry metric export to Cloud Monitoring
- `roles/telemetry.tracesWriter` — OTLP trace ingestion via `telemetry.googleapis.com`

```bash
./scripts/setup_gcp.sh
```

### 2. Lint & Deploy to Vertex AI Agent Runtime (`scripts/deploy.sh`)
Runs `agents-cli lint`, prints the target project and region (`us-central1`), and deploys the containerized ADK + A2A service to Agent Runtime under `family-planner-sa` with OpenTelemetry GenAI instrumentation enabled:

```bash
./scripts/deploy.sh
```

> **Endpoint & Project ID Architecture Notes:**
> - **Why `GOOGLE_CLOUD_LOCATION=global` vs. `--region us-central1`:** Gemini 3.x models (`gemini-3.8-flash` and `gemini-3.1-pro-preview`) on Vertex AI are served via the `global` endpoint and return regional `404` errors if pinned to `us-central1`. Meanwhile, stateful infrastructure—Vertex AI Agent Runtime compute, `VertexAiSessionService` (`GOOGLE_CLOUD_AGENT_ENGINE_LOCATION`), and the `(default)` Cloud Firestore Native database—runs regionally in `us-central1`.
> - **Why `FIRESTORE_PROJECT_ID` is passed explicitly:** Inside Vertex AI Agent Runtime containers, `GOOGLE_CLOUD_PROJECT` is automatically injected as the **numeric project number**, which Cloud Firestore rejects with `404 The database (default) does not exist for project <number>` because Firestore requires the **string Project ID**. `scripts/deploy.sh` passes `FIRESTORE_PROJECT_ID=${PROJECT_ID}` dynamically from `gcloud config`, and `_resolve_firestore_project_id()` in `app/tools.py` skips purely numeric project values (with ADC and GCP metadata server `computeMetadata/v1/project/project-id` fallbacks) so Firestore always receives the string Project ID with zero hardcoded identifiers.

### 3. Enterprise Governance: Model Armor Floor Settings
In addition to the in-process `before_model_safety_callback` and `redact_pii` filters, production projects should enable **Google Cloud Model Armor Floor Settings** to enforce project-wide defense-in-depth (prompt-injection/jailbreak screening, Responsible AI filters, malicious URI blocking, and Sensitive Data Protection inspection) across all Vertex AI calls:

```bash
PROJECT_ID="$(gcloud config get-value project)"
gcloud model-armor floorsettings update \
  --full-uri="projects/${PROJECT_ID}/locations/global/floorSetting" \
  --enable-floor-setting-enforcement=TRUE \
  --add-integrated-services=AI_PLATFORM \
  --vertex-ai-enforcement-type=INSPECT_AND_BLOCK \
  --enable-vertex-ai-cloud-logging \
  --pi-and-jailbreak-filter-settings-enforcement=enable \
  --pi-and-jailbreak-filter-settings-confidence-level=medium-and-above
```

### 4. Post-Deployment Verification (Agent Registry, Cloud Trace & Cloud Logging)
- **Agent Registry (A2A Auto-Registration):** Confirm the deployed agent and its A2A Agent Card (`is_a2a: true`) appear in Agent Registry:
  ```bash
  gcloud agent-registry agents list \
    --project="$(gcloud config get-value project)" \
    --location=us-central1 \
    --limit=10
  ```
- **Cloud Trace & Agent Runtime Dashboard:**
  1. Open **Google Cloud Console -> Vertex AI -> Agent Builder / Agent Runtime** (region `us-central1`) to inspect request volume, error rates, token usage, and latency charts.
  2. Open **Google Cloud Console -> Trace -> Trace Explorer** to inspect distributed OpenTelemetry span trees (`invoke_workflow` -> `invoke_agent` -> `call_llm` / `execute_tool`) across `family_planner_coordinator` and the parallel/sequential sub-agents.
- **Structured Cloud Logging (`latency_ms` & Safety Events):**
  ```bash
  gcloud logging read \
    'resource.type="aiplatform.googleapis.com/ReasoningEngine" AND jsonPayload.logger="family_activity_planner"' \
    --project="$(gcloud config get-value project)" \
    --limit=20 \
    --format="json(timestamp,severity,jsonPayload.event_type,jsonPayload.agent_name,jsonPayload.tool_name,jsonPayload.latency_ms)"
  ```

### 5. Clean Teardown (`scripts/cleanup.sh`)
Reads `remote_agent_runtime_id` from `deployment_metadata.json`, asks for interactive confirmation, sends an authenticated `DELETE ...?force=true` request to delete the Agent Runtime instance along with all child sessions and memories, and removes `deployment_metadata.json`:

```bash
./scripts/cleanup.sh
```

---

## Privacy & Security Notes

- **Multi-Layer PII Redaction by Design (`app/privacy.py`):** Incoming user prompts (`before_model_safety_callback`), Firestore reads/writes (`app/tools.py`), and structured JSON log payloads (`StructuredJsonFormatter`) automatically scrub email addresses (`[REDACTED_EMAIL]`), US Social Security numbers (`[REDACTED_SSN]`), Luhn/grouped payment card numbers (`[REDACTED_CARD]`), 10-digit phone numbers (`[REDACTED_PHONE]`), exact street addresses (`[REDACTED_ADDRESS]`), and sensitive dictionary keys (`[REDACTED_SECRET]`), while preserving city/state names, 5-digit ZIP codes (e.g., `22302`), and decimal coordinates needed for weather and drive-time math.
- **Zero-Secret Repository Hygiene:** `.env`, `app/.env`, `deployment_metadata.json`, local SQLite session files (`*.db`, `*.sqlite3`), generated `.ics` invites (`generated_invites/`), and private credential files (`*-key.json`, `client_secret*.json`, `*.pem`) are excluded in `.gitignore` and `.gcloudignore`. Cloud authentication uses Application Default Credentials locally and the keyless `family-planner-sa` service account in Agent Runtime—never downloaded JSON service-account keys.
- **Synthetic Demo Data Only:** `app/seed_db.py` populates strictly synthetic household data (`Jones Family (Alexandria)`, ZIP `22302`, ages `3` and `5`) and public Northern VA / DC venue names with zero real personal data.
- **Zero-Credential `.ics` Calendar Default & Optional OAuth 2.0 Extension:** By default (`CALENDAR_MODE=ics`), `schedule_family_calendar_event` generates standards-compliant RFC 5545 `.ics` files plus pre-filled Google Calendar `TEMPLATE` links after HITL approval—requiring zero third-party OAuth tokens or personal calendar API scopes. Teams registering the deployed Agent Runtime service with Gemini Enterprise can optionally extend `CALENDAR_MODE=google_api` using managed OAuth 2.0 user consent (`--authorization-id` / `GOOGLE_CALENDAR_AUTH_ID` documented in `.env.example`).
