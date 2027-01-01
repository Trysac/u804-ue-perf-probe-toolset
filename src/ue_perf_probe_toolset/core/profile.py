"""Active render profile (contract C2 ``active-render-profile.v1``): validation, staleness."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

MAX_PROFILE_BYTES = 65536
MAX_SETTING_NAME = 200
_REQUIRED = frozenset(
    {"name", "engine", "platform", "values", "values_sha256", "applied_at", "source"}
)
_SHA = re.compile(r"^[0-9a-f]{64}$")
_BOOLEANS = {"true": 1.0, "false": 0.0}
# Two decimal spellings of one 32-bit float differ by less than this, relative to the value.
FLOAT32_TOLERANCE = 1e-6


class ProfileFormatError(ValueError):
    """The profile file does not follow the C2 contract. The message never echoes input."""


@dataclass(frozen=True)
class ActiveProfile:
    """A validated profile: its name and its ``(setting, value)`` pairs."""

    name: str
    values: tuple[tuple[str, str | int | float | bool], ...]


def values_sha256(values: Iterable[Mapping[str, Any]]) -> str:
    """SHA-256 (hex) of the compact, key-sorted JSON of the values ordered by name."""
    ordered = sorted(
        ({"name": item["name"], "value": item["value"]} for item in values),
        key=lambda item: str(item["name"]),
    )
    text = json.dumps(ordered, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _text(data: dict[str, Any], key: str, low: int, high: int) -> str:
    value = data[key]
    if not isinstance(value, str) or not low <= len(value) <= high:
        raise ProfileFormatError(f"{key} is not a string of {low}..{high} characters")
    return value


def _entry(item: Any) -> tuple[str, str | int | float | bool]:
    if not isinstance(item, dict) or set(item) != {"name", "value"}:
        raise ProfileFormatError("values entries need exactly name and value")
    name = item["name"]
    value = item["value"]
    if not isinstance(name, str) or not 1 <= len(name) <= MAX_SETTING_NAME:
        raise ProfileFormatError("a setting name is invalid")
    if not isinstance(value, str | int | float):
        raise ProfileFormatError("a setting value must be string, number or boolean")
    if isinstance(value, float) and not math.isfinite(value):
        raise ProfileFormatError("a setting value is not finite")
    return name, value


def parse_active_profile(data: bytes) -> ActiveProfile:
    """Validate the bytes of ``active_profile.json`` and return the profile.

    Raises:
        ProfileFormatError: too large, invalid JSON, wrong shape or ``values_sha256`` mismatch.
    """
    if len(data) > MAX_PROFILE_BYTES:
        raise ProfileFormatError(f"file is larger than {MAX_PROFILE_BYTES} bytes")
    try:
        parsed = json.loads(data)
    except (ValueError, RecursionError):
        raise ProfileFormatError("file is not valid JSON") from None
    if not isinstance(parsed, dict) or set(parsed) != _REQUIRED:
        raise ProfileFormatError("keys do not match the active-render-profile.v1 contract")
    name = _text(parsed, "name", 1, 120)
    _text(parsed, "platform", 1, 60)
    _text(parsed, "source", 1, 200)
    if parsed["engine"] not in ("unreal", "unity"):
        raise ProfileFormatError("engine must be unreal or unity")
    stamp = parsed["applied_at"]
    try:
        if not isinstance(stamp, str) or "T" not in stamp:
            raise ValueError(stamp)
        datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        raise ProfileFormatError("applied_at is not an ISO date-time") from None
    raw = parsed["values"]
    if not isinstance(raw, list):
        raise ProfileFormatError("values must be a list")
    entries = tuple(_entry(item) for item in raw)
    digest = parsed["values_sha256"]
    if not isinstance(digest, str) or not _SHA.match(digest):
        raise ProfileFormatError("values_sha256 must be 64 hex characters")
    if digest != values_sha256(raw):
        raise ProfileFormatError("values_sha256 does not match the values")
    return ActiveProfile(name, entries)


def _number(value: str | int | float | bool) -> float | None:
    """The value as a finite number (``true``/``false`` are 1 and 0), or None for plain text."""
    text = str(value).strip().lower()
    if text in _BOOLEANS:
        return _BOOLEANS[text]
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def values_match(expected: str | int | float | bool, actual: str) -> bool:
    """Whether the profile value equals the engine string.

    Values that are numbers on both sides compare numerically, also when the profile stores them as
    text: the writer saves what the engine returns as a 32-bit float (``"100.0"``,
    ``"0.800000011920929"``) while the console variable string is ``"100"`` or ``"0.8"``.
    ``true`` and ``false`` count as 1 and 0. Any other text compares exactly.
    """
    wanted = _number(expected)
    found = _number(actual)
    if wanted is not None and found is not None:
        return math.isclose(wanted, found, rel_tol=FLOAT32_TOLERANCE)
    return str(expected) == actual


def stale_settings(profile: ActiveProfile, getter: Callable[[str], str | None]) -> tuple[str, ...]:
    """Names of settings that differ from the engine or that the engine does not know.

    ``getter`` is called once per entry of ``profile.values``; ``None`` means unknown.
    """
    stale: list[str] = []
    for name, value in profile.values:
        actual = getter(name)
        if actual is None or not values_match(value, actual):
            stale.append(name)
    return tuple(stale)
