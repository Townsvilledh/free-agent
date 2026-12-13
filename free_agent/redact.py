"""Redaction: strip secrets/PII BEFORE it can reach an LLM.

v1.0.50: delegates to privacy.py's expanded deterministic
detectors (seed phrases, private keys, JWTs, IBAN, Luhn
cards, BVN/NIN cues, token URLs, plus the original OTP/card/
email/phone/key shapes). One-time codes are never logged,
stored, or sent to a model.
"""
from .privacy import redact as _redact

def redact(text: str) -> str:
    return _redact(text) if text else text

def snippet(text: str, limit: int = 500) -> str:
    """Minimal, redacted snippet — the only shape of private
    content an LLM may see."""
    return redact(text)[:limit]
