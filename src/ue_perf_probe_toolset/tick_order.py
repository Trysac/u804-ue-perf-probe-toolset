"""Probe logic: how many frames after a stall does the Slate post-tick callback see it?

Pure logic plus one frame-counter reader. The in-editor script is ``tests/ue_tick_order.py``.
Engine runs are stored under ``evidence/``; a statement about the tick order holds only for
the engine version and settings of those files.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from .errors import PerfError

SAME = "same"
NEXT = "next"
LATER = "later"
UNKNOWN = "unknown"
DEFAULT_STALL_MS = 200.0
DEFAULT_THRESHOLD_MS = 100.0
MAX_SAMPLES = 10_000


@dataclass(frozen=True)
class TickSample:
    """One post-tick callback: frame number (or tick index) and the delta it received, in ms."""

    frame: int
    delta_ms: float


def read_frame_number(ue: Any) -> int | None:
    """The single place that reads the engine frame counter.

    None means ``SystemLibrary.get_frame_count`` is unavailable or returned something else.
    """
    try:
        value = ue.SystemLibrary.get_frame_count()
    except Exception:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def stall_offset(
    samples: Sequence[TickSample], stall_frame: int, threshold_ms: float
) -> int | None:
    """Frames between the stall and the only sample with ``delta_ms >= threshold_ms``.

    None when no sample or several samples reach the threshold, or when the sample is from a
    frame before the stall.

    Raises:
        PerfError: ``invalid_argument`` for a bad threshold or too many samples.
    """
    if (
        isinstance(threshold_ms, bool)
        or not isinstance(threshold_ms, int | float)
        or not math.isfinite(threshold_ms)
        or threshold_ms <= 0
    ):
        raise PerfError("invalid_argument", "threshold_ms must be a positive number")
    if len(samples) > MAX_SAMPLES:
        raise PerfError("invalid_argument", f"at most {MAX_SAMPLES} samples are allowed")
    hits = [s for s in samples if s.delta_ms >= threshold_ms]
    if len(hits) != 1 or hits[0].frame < stall_frame:
        return None
    return hits[0].frame - stall_frame


def classify_tick_order(
    samples: Sequence[TickSample], stall_frame: int, threshold_ms: float
) -> str:
    """Name the offset: ``same`` (0), ``next`` (1), ``later`` (2 or more) or ``unknown``.

    Raises:
        PerfError: ``invalid_argument`` for a bad threshold or too many samples.
    """
    offset = stall_offset(samples, stall_frame, threshold_ms)
    if offset is None:
        return UNKNOWN
    return {0: SAME, 1: NEXT}.get(offset, LATER)


class TickProbe:
    """Driver for the post-tick callback; all I/O is injected.

    ``stall_ms`` and ``threshold_ms`` are not validated here: the person running the probe
    chooses them (a stall shorter than the threshold gives ``unknown``).
    """

    def __init__(
        self,
        frame_reader: Callable[[], int | None],
        stall: Callable[[float], None],
        stall_ms: float = DEFAULT_STALL_MS,
        threshold_ms: float = DEFAULT_THRESHOLD_MS,
        warmup_ticks: int = 5,
        total_ticks: int = 30,
    ) -> None:
        if warmup_ticks < 0 or total_ticks <= warmup_ticks + 1 or total_ticks > MAX_SAMPLES:
            raise PerfError("invalid_argument", "tick counts are out of range")
        self.stall_ms = stall_ms
        self.threshold_ms = threshold_ms
        self._reader = frame_reader
        self._stall = stall
        self._warmup = warmup_ticks
        self._total = total_ticks
        self.samples: list[TickSample] = []
        self.stall_frame: int | None = None
        self._stalled_now = False

    @property
    def done(self) -> bool:
        """Whether enough ticks were recorded."""
        return len(self.samples) >= self._total

    def on_tick(self, delta_seconds: float) -> bool:
        """Record one callback (stalling once after warmup); return True when finished."""
        if self.done:
            return True
        index = len(self.samples)
        frame = self._reader()
        number = index if frame is None else frame
        self.samples.append(TickSample(number, float(delta_seconds) * 1000.0))
        if self._stalled_now:
            self.stall_frame = number
            self._stalled_now = False
        return self.done

    def on_stall_hook(self) -> None:
        """Hook for the pre-tick callback, before ``on_tick`` in a frame: stalls once after warmup.

        The delta later given to ``on_tick`` is what the engine measured, so the stall is
        never part of the delta of the callback that triggered it.
        """
        if self.stall_frame is None and not self._stalled_now and len(self.samples) == self._warmup:
            self._stalled_now = True
            self._stall(self.stall_ms / 1000.0)

    def result(self) -> str:
        """Classification of the recorded samples (``unknown`` when no stall was injected)."""
        if self.stall_frame is None:
            return UNKNOWN
        return classify_tick_order(self.samples, self.stall_frame, self.threshold_ms)

    def offset_frames(self) -> int | None:
        """Frames between the stall and the delta that shows it (None when unknown)."""
        if self.stall_frame is None:
            return None
        return stall_offset(self.samples, self.stall_frame, self.threshold_ms)


def build_probe_result(probe: TickProbe, engine_version: str, date: str) -> dict[str, Any]:
    """JSON-ready result of a finished probe. Holds no local path.

    Raises:
        PerfError: ``invalid_argument`` for an empty engine version or a date not YYYY-MM-DD.
    """
    if not isinstance(engine_version, str) or not engine_version.strip():
        raise PerfError("invalid_argument", "engine_version is required")
    parts = date.split("-") if isinstance(date, str) else []
    if (
        len(parts) != 3
        or [len(p) for p in parts] != [4, 2, 2]
        or not all(p.isdigit() for p in parts)
    ):
        raise PerfError("invalid_argument", "date must be YYYY-MM-DD")
    return {
        "engine_version": engine_version[:60],
        "date": date,
        "result": probe.result(),
        "offset_frames": probe.offset_frames(),
        "max_delta_ms": max((s.delta_ms for s in probe.samples), default=None),
        "stall_ms": probe.stall_ms,
        "threshold_ms": probe.threshold_ms,
        "stall_frame": probe.stall_frame,
        "samples": [{"frame": s.frame, "delta_ms": s.delta_ms} for s in probe.samples],
    }
