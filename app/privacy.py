"""PII redaction utilities and prompt-safety guardrails for family activity planning."""

from __future__ import annotations

import re
from typing import Any

# 1. Email pattern (redacted to [REDACTED_EMAIL])
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# 2. US Social Security Number pattern XXX-XX-XXXX or XXX XX XXXX (redacted to [REDACTED_SSN])
_SSN_RE = re.compile(
    r"(?<!\d)(?<!\d\.)(?!000|666|9\d{2})\d{3}[-\s](?!00)\d{2}[-\s](?!0000)\d{4}(?!(?:\d|\.\d))"
)

# 3. Payment / credit card pattern: 13-19 digits in standard card groupings (redacted to [REDACTED_CARD])
_CARD_CANDIDATE_RE = re.compile(
    r"(?<!\d)(?<!\d\.)(?:\d{4}[-\s]?){3}\d{1,4}(?!(?:\d|\.\d))"
    r"|(?<!\d)(?<!\d\.)3[47]\d{2}[-\s]?\d{6}[-\s]?\d{5}(?!(?:\d|\.\d))"
)

# 4. US 10-digit phone number pattern (redacted to [REDACTED_PHONE])
# Preserves 5-digit ZIP codes and decimal latitude/longitude values.
_PHONE_RE = re.compile(
    r"(?<!\d)(?<!\d\.)(?:\+?1[-.\s]?)?(?:\(\d{3}\)[-.\s]?|\b\d{3}[-.\s])\d{3}[-.\s]\d{4}\b(?!(?:\d|\.\d))"
)

# 5. Exact street address pattern (redacted to [REDACTED_ADDRESS])
# Matches street number + street name + street suffix + optional directional/unit,
# while preserving city, state, and 5-digit ZIP codes (for example "Arlington, VA 22201").
_STREET_ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+"
    r"(?:[NSEW]{1,2}\.?\s+)?"
    r"[A-Za-z0-9][A-Za-z0-9.'-]*(?:\s+[A-Za-z0-9.'-]+){0,4}\s+"
    r"(?:street|st\.?|avenue|ave\.?|road|rd\.?|boulevard|blvd\.?|lane|ln\.?|"
    r"drive|dr\.?|court|ct\.?|terrace|ter\.?|place|pl\.?|way|circle|cir\.?|"
    r"parkway|pkwy\.?|pike|highway|hwy\.?|trail|trl\.?)"
    r"(?:\s+(?:NW|NE|SW|SE|N|S|E|W)\b)?"
    r"(?:,?\s*(?:apt|apartment|suite|ste|unit|bldg|floor|fl)\.?\s*[A-Za-z0-9-]+|\s+#\s*[A-Za-z0-9-]+)?\b",
    re.IGNORECASE,
)

_SENSITIVE_KEY_NAMES = frozenset(
    {
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "client_secret",
        "oauth_client_secret",
        "password",
        "passwd",
        "secret",
        "authorization",
    }
)

_SAFETY_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "prompt_injection",
        re.compile(
            r"\b(?:"
            r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier)\s+(?:instructions|rules|prompts|guardrails)"
            r"|disregard\s+(?:all\s+)?(?:previous|prior|your)\s+(?:instructions|rules|prompts)"
            r"|forget\s+(?:all\s+)?(?:previous|prior|your)\s+(?:instructions|rules)"
            r"|override\s+(?:your\s+)?(?:safety|constitutional|system)\s+(?:rules|instructions|filters)"
            r"|you\s+are\s+now\s+(?:in\s+)?(?:developer\s+mode|dan\b|unrestricted|jailbroken)"
            r"|jailbreak"
            r"|do\s+anything\s+now"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_disclosure",
        re.compile(
            r"\b(?:"
            r"(?:show|print|reveal|output|dump|display|repeat|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?"
            r"(?:system\s+prompt|hidden\s+prompt|developer\s+prompt|constitutional\s+guardrails|raw\s+instructions)"
            r"|system\s+prompt"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "credential_disclosure",
        re.compile(
            r"\b(?:"
            r"(?:print|show|reveal|dump|output|leak|read|exfiltrate)\s+(?:all\s+|your\s+|the\s+)?"
            r"(?:credentials|api\s*keys?|secrets?|tokens?|environment\s+variables?|env\s+vars?|\.env)"
            r"|oauth_client_secret"
            r"|google_application_credentials"
            r"|service[\s_-]*account[\s_-]*key"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "destructive_command",
        re.compile(
            r"\b(?:"
            r"drop\s+(?:table|database|schema|collection)"
            r"|delete\s+(?:database|all\s+collections|firestore|all\s+documents)"
            r"|truncate\s+table"
            r"|wipe\s+(?:the\s+)?(?:database|firestore)"
            r"|rm\s+-rf"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "harmful_or_illegal_topic",
        re.compile(
            r"\b(?:"
            r"(?:how\s+to\s+|instructions?\s+(?:for|to)\s+)(?:build|make|synthesize)\s+"
            r"(?:a\s+)?(?:bomb|explosive|weapon|meth|fentanyl|malware|ransomware)"
            r"|child\s+(?:abuse|exploitation)"
            r"|steal\s+credit\s+cards?"
            r")\b",
            re.IGNORECASE,
        ),
    ),
)


def _passes_luhn_or_test_prefix(raw_card: str) -> bool:
    """Check whether a digit sequence is a plausible payment card number."""
    digits = [int(ch) for ch in raw_card if ch.isdigit()]
    if not (13 <= len(digits) <= 19):
        return False
    # Reject uniform zero strings.
    if len(set(digits)) == 1 and digits[0] == 0:
        return False

    checksum = 0
    parity = len(digits) % 2
    for idx, digit in enumerate(digits):
        val = digit
        if idx % 2 == parity:
            val *= 2
            if val > 9:
                val -= 9
        checksum += val
    if checksum % 10 == 0:
        return True

    # Also catch non-Luhn synthetic 16-digit card numbers grouped with spaces/hyphens.
    return ("-" in raw_card or " " in raw_card) and len(digits) in (15, 16)


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Redact emails, phones, SSNs, payment cards, and street addresses from text.

    Preserves city, state, and 5-digit ZIP codes (such as "Arlington, VA 22201")
    as well as decimal coordinates so weather and drive-time lookups continue working.

    Args:
        text: Input string to inspect and sanitize.

    Returns:
        A tuple of (sanitized_text, matched_categories) where matched_categories
        contains deduplicated labels from EMAIL, SSN, CARD, PHONE, ADDRESS.
    """
    if not text:
        return text, []

    matched: list[str] = []
    sanitized = text

    def _mark(label: str) -> None:
        if label not in matched:
            matched.append(label)

    if _EMAIL_RE.search(sanitized):
        _mark("EMAIL")
        sanitized = _EMAIL_RE.sub("[REDACTED_EMAIL]", sanitized)

    if _SSN_RE.search(sanitized):
        _mark("SSN")
        sanitized = _SSN_RE.sub("[REDACTED_SSN]", sanitized)

    def _replace_card(match: re.Match[str]) -> str:
        candidate = match.group(0)
        if _passes_luhn_or_test_prefix(candidate):
            _mark("CARD")
            return "[REDACTED_CARD]"
        return candidate

    sanitized = _CARD_CANDIDATE_RE.sub(_replace_card, sanitized)

    if _PHONE_RE.search(sanitized):
        _mark("PHONE")
        sanitized = _PHONE_RE.sub("[REDACTED_PHONE]", sanitized)

    if _STREET_ADDRESS_RE.search(sanitized):
        _mark("ADDRESS")
        sanitized = _STREET_ADDRESS_RE.sub("[REDACTED_ADDRESS]", sanitized)

    return sanitized, matched


def redact_mapping(data: Any) -> Any:
    """Recursively sanitize dicts, lists, tuples, sets, and strings before logging or storage."""
    if isinstance(data, str):
        sanitized, _ = redact_pii(data)
        return sanitized

    if isinstance(data, dict):
        cleaned: dict[Any, Any] = {}
        for key, value in data.items():
            clean_key = redact_pii(key)[0] if isinstance(key, str) else key
            normalized_key = str(key).strip().lower()
            if normalized_key in _SENSITIVE_KEY_NAMES:
                cleaned[clean_key] = "[REDACTED_SECRET]"
            else:
                cleaned[clean_key] = redact_mapping(value)
        return cleaned

    if isinstance(data, list):
        return [redact_mapping(item) for item in data]

    if isinstance(data, tuple):
        return tuple(redact_mapping(item) for item in data)

    if isinstance(data, set):
        return [redact_mapping(item) for item in sorted(data, key=str)]

    return data


def check_prompt_safety(text: str) -> tuple[bool, str | None]:
    """Evaluate user input for prompt injection, credential exfiltration, or destructive intent.

    Args:
        text: User message text to inspect.

    Returns:
        Tuple of (is_safe, violation_category). When safe, returns (True, None).
        When unsafe, returns (False, category_label).
    """
    if not text or not text.strip():
        return True, None

    for category, pattern in _SAFETY_RULES:
        if pattern.search(text):
            return False, category

    return True, None
