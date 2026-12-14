"""Shared text & email hygiene helpers (emoji blocking and Gmail canonicalization)."""

from __future__ import annotations

import re
import unicodedata

# Matches Unicode emoji blocks, dingbats, symbols, variation selectors, ZWJ, keycaps, flags.
_EMOJI_RE = re.compile(
    "["
    "\U0001F1E0-\U0001F1FF"  # Regional indicator flags
    "\U0001F300-\U0001F5FF"  # Misc symbols & pictographs
    "\U0001F600-\U0001F64F"  # Emoticons
    "\U0001F680-\U0001F6FF"  # Transport & map symbols
    "\U0001F700-\U0001F77F"  # Alchemical symbols
    "\U0001F780-\U0001F7FF"  # Geometric shapes extended
    "\U0001F800-\U0001F8FF"  # Supplemental arrows-C
    "\U0001F900-\U0001F9FF"  # Supplemental symbols & pictographs
    "\U0001FA00-\U0001FA6F"  # Chess symbols
    "\U0001FA70-\U0001FAFF"  # Symbols & pictographs extended-A
    "\U00002600-\U000027BF"  # Misc symbols & dingbats
    "\U00002300-\U000023FF"  # Misc technical (watches, hourglass, etc.)
    "\U00002B00-\U00002BFF"  # Misc symbols & arrows
    "\u200D"                 # Zero-width joiner
    "\uFE0E\uFE0F"           # Variation selectors
    "\u20E3"                 # Combining enclosing keycap
    "]+",
    flags=re.UNICODE,
)


def contains_emoji(value: str | None) -> bool:
    """Return True if the string contains any emoji or symbol pictograph."""
    if not value:
        return False
    if _EMOJI_RE.search(value):
        return True
    for ch in value:
        if unicodedata.category(ch) == "So" and ord(ch) >= 0x2190:
            return True
    return False


def reject_emojis(value: str, field_label: str = "This field") -> str:
    """Raise ValueError if `value` contains emojis/pictographs."""
    if contains_emoji(value):
        raise ValueError(f"{field_label} cannot contain emojis")
    return value


def strip_emojis(value: str) -> str:
    """Remove emojis and collapse extra whitespace (for OAuth auto-profiles)."""
    cleaned = _EMOJI_RE.sub("", value)
    cleaned = "".join(
        ch
        for ch in cleaned
        if not (unicodedata.category(ch) == "So" and ord(ch) >= 0x2190)
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def canonicalize_email(email: str) -> str:
    """Normalize email for anti-fraud matching (strips Gmail dots and +tags)."""
    cleaned = email.strip().lower()
    if "@" not in cleaned:
        return cleaned
    local, domain = cleaned.rsplit("@", 1)
    if domain in ("gmail.com", "googlemail.com"):
        domain = "gmail.com"
        local = local.split("+", 1)[0].replace(".", "")
    elif "+" in local:
        local = local.split("+", 1)[0]
    return f"{local}@{domain}"
