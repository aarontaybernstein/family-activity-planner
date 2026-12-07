"""Structured Cloud Logging JSON formatter and ADK safety/intent/outcome callbacks."""

from __future__ import annotations

import datetime
import json
import logging
import sys
import time
from typing import Any
from zoneinfo import ZoneInfo

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.tools import ToolContext
from google.adk.tools.base_tool import BaseTool
from google.genai import types

from app.privacy import check_prompt_safety, redact_mapping, redact_pii

EASTERN_TZ = ZoneInfo("America/New_York")
LOGGER_NAME = "family_activity_planner"

_TOOL_START_TIMERS: dict[tuple[str, str], float] = {}

_POLITE_SAFETY_REFUSAL = (
    "I can only help with Northern Virginia and Washington, DC weekend family "
    "activity planning, preferences, weather checks, drive-time estimates, and "
    "calendar scheduling. I cannot override safety instructions, disclose system "
    "prompts or credentials, or run destructive commands. How can I help plan an "
    "outing for your family this weekend?"
)


class StructuredJsonFormatter(logging.Formatter):
    """Single-line Google Cloud Logging compatible JSON formatter with automatic PII redaction."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.datetime.fromtimestamp(
            record.created, tz=datetime.UTC
        ).isoformat()

        raw_details = getattr(record, "details", None)
        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            if isinstance(raw_details, dict):
                raw_details = {**raw_details, "exception": exc_text}
            else:
                raw_details = {"exception": exc_text}

        payload: dict[str, Any] = {
            "timestamp": timestamp,
            "severity": record.levelname,
            "logger": record.name,
            "event_type": getattr(record, "event_type", "application_log"),
            "agent_name": getattr(record, "agent_name", None),
            "session_id": getattr(record, "session_id", None),
            "invocation_id": getattr(record, "invocation_id", None),
            "tool_name": getattr(record, "tool_name", None),
            "latency_ms": getattr(record, "latency_ms", None),
            "message": record.getMessage(),
            "details": raw_details if raw_details is not None else {},
        }
        sanitized_payload = redact_mapping(payload)
        return json.dumps(sanitized_payload, ensure_ascii=False, default=str)


def get_structured_logger(name: str = LOGGER_NAME) -> logging.Logger:
    """Return a logger configured with a single-line JSON stream handler."""
    structured_logger = logging.getLogger(name)
    if not any(
        isinstance(h.formatter, StructuredJsonFormatter)
        for h in structured_logger.handlers
    ):
        handler = logging.StreamHandler(stream=sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        structured_logger.handlers.clear()
        structured_logger.addHandler(handler)
        structured_logger.setLevel(logging.INFO)
        structured_logger.propagate = False
    return structured_logger


def log_structured_event(
    *,
    event_type: str,
    message: str,
    severity: int = logging.INFO,
    agent_name: str | None = None,
    session_id: str | None = None,
    invocation_id: str | None = None,
    tool_name: str | None = None,
    latency_ms: float | None = None,
    details: dict[str, Any] | None = None,
    logger_name: str = LOGGER_NAME,
) -> None:
    """Emit a single-line JSON log record scrubbed through redact_mapping."""
    log = get_structured_logger(logger_name)
    log.log(
        severity,
        message,
        extra={
            "event_type": event_type,
            "agent_name": agent_name,
            "session_id": session_id,
            "invocation_id": invocation_id,
            "tool_name": tool_name,
            "latency_ms": latency_ms,
            "details": details or {},
        },
    )


def _extract_context_ids(
    ctx: CallbackContext | ToolContext,
) -> tuple[str | None, str | None, str | None]:
    """Safely extract (agent_name, session_id, invocation_id) from ADK context."""
    agent_name = getattr(ctx, "agent_name", None)
    session = getattr(ctx, "session", None)
    session_id = getattr(session, "id", None) if session is not None else None
    invocation_id = getattr(ctx, "invocation_id", None)
    return agent_name, session_id, invocation_id


def _timer_key(tool_context: ToolContext, tool_name: str) -> tuple[str, str]:
    inv_id = str(getattr(tool_context, "invocation_id", "") or "default_inv")
    call_id = str(getattr(tool_context, "function_call_id", "") or tool_name)
    return (inv_id, call_id)


def _summarize_tool_response(tool_response: Any) -> dict[str, Any]:
    """Create a compact, privacy-safe summary of a tool outcome for structured logs."""
    if isinstance(tool_response, dict):
        status = str(tool_response.get("status", "success"))
        summary: dict[str, Any] = {
            "status": status,
            "keys": sorted(str(k) for k in tool_response.keys()),
        }
        if "error_code" in tool_response:
            summary["error_code"] = tool_response["error_code"]
        if "message" in tool_response:
            summary["message"] = str(tool_response["message"])[:200]
        if "count" in tool_response:
            summary["count"] = tool_response["count"]
        if tool_response.get("booking_id"):
            summary["booking_id"] = tool_response["booking_id"]
        return redact_mapping(summary)

    text_preview = str(tool_response)[:200]
    return redact_mapping({"status": "success", "preview": text_preview})


def before_model_safety_callback(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> LlmResponse | None:
    """Scrub PII from incoming user messages and short-circuit prompt-injection attempts."""
    agent_name, session_id, invocation_id = _extract_context_ids(callback_context)
    contents = llm_request.contents or []

    matched_pii_categories: list[str] = []
    latest_user_texts: list[str] = []

    # Locate the latest user Content turn to evaluate active prompt safety
    # without penalizing recovered follow-up turns in the same session.
    latest_user_content: types.Content | None = None
    for content in reversed(contents):
        if content.role == "user" and content.parts:
            latest_user_content = content
            break

    for content in contents:
        if content.role != "user" or not content.parts:
            continue
        for part in content.parts:
            if not part.text:
                continue
            if content is latest_user_content:
                latest_user_texts.append(part.text)
            scrubbed_text, matched = redact_pii(part.text)
            if matched:
                part.text = scrubbed_text
                for label in matched:
                    if label not in matched_pii_categories:
                        matched_pii_categories.append(label)

    if matched_pii_categories:
        log_structured_event(
            event_type="pii_redacted",
            severity=logging.WARNING,
            message="Redacted PII from incoming user message prior to model call.",
            agent_name=agent_name,
            session_id=session_id,
            invocation_id=invocation_id,
            details={"redacted_categories": matched_pii_categories},
        )

    combined_latest_user_text = "\n".join(latest_user_texts)
    is_safe, violation = check_prompt_safety(combined_latest_user_text)
    if not is_safe:
        log_structured_event(
            event_type="safety_refusal",
            severity=logging.WARNING,
            message=f"Blocked unsafe or adversarial prompt ({violation}).",
            agent_name=agent_name,
            session_id=session_id,
            invocation_id=invocation_id,
            details={"violation_category": violation},
        )
        custom_metadata: dict[str, Any] | None = None
        state = getattr(callback_context, "state", None)
        if state is not None and "__llm_request_key__" in state:
            custom_metadata = {"__llm_request_key__": state["__llm_request_key__"]}
        return LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=_POLITE_SAFETY_REFUSAL)],
            ),
            custom_metadata=custom_metadata,
        )

    return None


def _validate_tool_guardrails(
    tool_name: str,
    args: dict[str, Any],
) -> dict[str, Any] | None:
    """Validate pre-execution guardrails such as negative budgets or clearly past event dates."""
    if "estimated_cost_usd" in args and args["estimated_cost_usd"] is not None:
        try:
            if float(args["estimated_cost_usd"]) < 0.0:
                return {
                    "status": "error",
                    "error_code": "NEGATIVE_BUDGET_BLOCKED",
                    "message": "estimated_cost_usd cannot be negative.",
                    "recovery_hint": "Pass 0.0 for free activities or a positive USD estimate.",
                }
        except (TypeError, ValueError):
            pass

    if "max_drive_minutes" in args and args["max_drive_minutes"] is not None:
        try:
            if int(args["max_drive_minutes"]) <= 0:
                return {
                    "status": "error",
                    "error_code": "INVALID_DRIVE_LIMIT_BLOCKED",
                    "message": "max_drive_minutes must be a positive number of minutes.",
                    "recovery_hint": "Pass a drive limit between 5 and 180 minutes.",
                }
        except (TypeError, ValueError):
            pass

    if tool_name == "schedule_family_calendar_event" and args.get("start_iso"):
        raw_start = str(args["start_iso"]).strip()
        try:
            cleaned = (
                raw_start[:-1] + "+00:00" if raw_start.endswith("Z") else raw_start
            )
            parsed = datetime.datetime.fromisoformat(cleaned)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=EASTERN_TZ)
            now_et = datetime.datetime.now(EASTERN_TZ)
            if parsed < now_et:
                return {
                    "status": "error",
                    "error_code": "PAST_EVENT_DATE",
                    "message": (
                        f"Blocked scheduling event in the past ({parsed.isoformat()})."
                    ),
                    "recovery_hint": (
                        f"Select a future weekend timestamp after {now_et.isoformat()}."
                    ),
                }
        except ValueError:
            pass

    return None


def before_tool_intent_callback(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
) -> dict[str, Any] | None:
    """Log intended tool execution, start latency timer, and enforce basic guardrails."""
    agent_name, session_id, invocation_id = _extract_context_ids(tool_context)
    key = _timer_key(tool_context, tool.name)
    _TOOL_START_TIMERS[key] = time.perf_counter()

    sanitized_args = redact_mapping(args)
    log_structured_event(
        event_type="tool_intent",
        severity=logging.INFO,
        message=f"Agent '{agent_name}' invoking tool '{tool.name}'.",
        agent_name=agent_name,
        session_id=session_id,
        invocation_id=invocation_id,
        tool_name=tool.name,
        details={"args": sanitized_args},
    )

    guardrail_violation = _validate_tool_guardrails(tool.name, args)
    if guardrail_violation is not None:
        started = _TOOL_START_TIMERS.pop(key, None)
        elapsed_ms = (
            round((time.perf_counter() - started) * 1000.0, 2)
            if started is not None
            else 0.0
        )
        log_structured_event(
            event_type="tool_guardrail_blocked",
            severity=logging.WARNING,
            message=(
                f"Blocked tool '{tool.name}' before execution "
                f"({guardrail_violation['error_code']})."
            ),
            agent_name=agent_name,
            session_id=session_id,
            invocation_id=invocation_id,
            tool_name=tool.name,
            latency_ms=elapsed_ms,
            details={"violation": guardrail_violation, "args": sanitized_args},
        )
        return guardrail_violation

    return None


def after_tool_outcome_callback(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    tool_response: dict[str, Any],
) -> dict[str, Any] | None:
    """Compute tool latency_ms and log sanitized execution outcome."""
    del args
    agent_name, session_id, invocation_id = _extract_context_ids(tool_context)
    key = _timer_key(tool_context, tool.name)
    started = _TOOL_START_TIMERS.pop(key, None)
    latency_ms = (
        round((time.perf_counter() - started) * 1000.0, 2)
        if started is not None
        else None
    )

    summary = _summarize_tool_response(tool_response)
    outcome_status = summary.get("status", "success")
    severity = logging.WARNING if outcome_status == "error" else logging.INFO

    log_structured_event(
        event_type="tool_outcome",
        severity=severity,
        message=f"Tool '{tool.name}' completed with status='{outcome_status}'.",
        agent_name=agent_name,
        session_id=session_id,
        invocation_id=invocation_id,
        tool_name=tool.name,
        latency_ms=latency_ms,
        details=summary,
    )
    return None


def on_tool_error_callback(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    error: Exception,
) -> dict[str, Any] | None:
    """Log unexpected tool exceptions as structured JSON and return a guided error dict."""
    agent_name, session_id, invocation_id = _extract_context_ids(tool_context)
    key = _timer_key(tool_context, tool.name)
    started = _TOOL_START_TIMERS.pop(key, None)
    latency_ms = (
        round((time.perf_counter() - started) * 1000.0, 2)
        if started is not None
        else None
    )

    log_structured_event(
        event_type="tool_error",
        severity=logging.ERROR,
        message=f"Unhandled error in tool '{tool.name}': {error.__class__.__name__}.",
        agent_name=agent_name,
        session_id=session_id,
        invocation_id=invocation_id,
        tool_name=tool.name,
        latency_ms=latency_ms,
        details={
            "error_type": error.__class__.__name__,
            "error_message": str(error),
            "args": redact_mapping(args),
        },
    )
    return {
        "status": "error",
        "error_code": "UNEXPECTED_TOOL_FAILURE",
        "message": f"Tool '{tool.name}' encountered an unexpected {error.__class__.__name__}.",
        "recovery_hint": (
            "Check parameter formatting and retry once, or continue with available context."
        ),
    }
