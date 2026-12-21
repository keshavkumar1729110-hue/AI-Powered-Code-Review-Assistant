"""Deterministic secret redaction utilities shared across analysis engines and findings."""

import math
import re

SECRET_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("AWS Access Key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), 0.98),
    ("GitHub Personal Access Token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{24,}\b"), 0.98),
    ("GitHub Fine-Grained Token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b"), 0.98),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), 0.99),
    (
        "Hardcoded Secret Assignment",
        re.compile(
            r"""(?i)\b(?:api_key|apikey|secret_key|client_secret|jwt_secret|db_password|password)\s*=\s*["']([^"'\s]{10,})["']"""
        ),
        0.86,
    ),
]

PLACEHOLDER_PREFIXES = ("replace-with", "change_me", "your_", "example", "dummy", "test-secret")


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(value)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def redact_secret(value: str) -> str:
    """Mask secret tokens so raw credentials are never stored in findings or logs."""
    if len(value) <= 8:
        return "[REDACTED]"
    return f"{value[:4]}...{value[-3:]}"


def redact_secrets_in_text(text: str) -> str:
    """Redact any recognizable secret tokens inside an arbitrary snippet or message."""
    result = text
    for _label, pattern, _conf in SECRET_PATTERNS:
        def _replace(match: re.Match[str]) -> str:
            token = match.group(1) if match.lastindex else match.group(0)
            if any(token.lower().startswith(p) for p in PLACEHOLDER_PREFIXES):
                return match.group(0)
            if match.lastindex and shannon_entropy(token) < 3.0:
                return match.group(0)
            return match.group(0).replace(token, redact_secret(token))

        result = pattern.sub(_replace, result)
    return result
