"""Export of a capture report as contract C3 ``perf-report.v1``."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from typing import Any

from .adapter import JobStore, _confine, _project_dir, get_report
from .errors import PerfError

OS_FAMILIES = ("windows", "linux", "macos", "android", "ios", "other")
_COMMIT = re.compile(r"[a-f0-9]{7,40}")


def _missing(name: str) -> PerfError:
    return PerfError("invalid_argument", f"{name} is required")


def _positive(name: str, value: Any, allow_zero: bool = False) -> float:
    if value is None:
        raise _missing(name)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise PerfError("invalid_argument", f"{name} must be a finite number")
    if value < 0 or (value == 0 and not allow_zero):
        raise PerfError("invalid_argument", f"{name} is out of range")
    return float(value)


def _optional(name: str, value: Any, maximum: float | None = None) -> float | None:
    if value is None:
        return None
    number = _positive(name, value, allow_zero=True)
    if maximum is not None and number > maximum:
        raise PerfError("invalid_argument", f"{name} is out of range")
    return number


def _measured(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise PerfError("invalid_argument", "measured value must be a number")
    if not math.isfinite(value) or value < 0:
        raise PerfError("invalid_argument", "measured value is out of range")
    return float(value)


def _text(name: str, value: Any, maximum: int, required: bool = True) -> str:
    if value is None or (required and value == ""):
        raise _missing(name)
    if not isinstance(value, str):
        raise PerfError("invalid_argument", f"{name} must be a string")
    if len(value) > maximum:
        raise PerfError("invalid_argument", f"{name} is longer than {maximum} characters")
    return value


def build_perf_report(
    *,
    scene: str | None,
    commit: str | None,
    p95_ms_max: float | None,
    duration_s: float | None,
    warmup_s: float,
    engine_version: str | None,
    gpu_class: str,
    cpu_class: str,
    os_family: str,
    profile: str,
    frame_ms: Mapping[str, Any],
    cpu: float | None = None,
    gpu: float | None = None,
    memory_mb: float | None = None,
) -> dict[str, Any]:
    """Assemble a ``perf-report.v1`` dict. Unmeasured values are None, never 0.

    Raises:
        PerfError: ``invalid_argument`` naming the missing or invalid field.
    """
    scene_v = _text("scene", scene, 200)
    commit_v = _text("commit", commit, 40)
    if not _COMMIT.fullmatch(commit_v):
        raise PerfError("invalid_argument", "commit must be 7-40 lowercase hex characters")
    limit = _positive("p95_ms_max", p95_ms_max)
    duration = _positive("duration_s", duration_s)
    warmup = _positive("warmup_s", warmup_s, allow_zero=True)
    engine = _text("engine_version", engine_version, 60)
    if os_family not in OS_FAMILIES:
        raise PerfError("invalid_argument", "os_family is not one of the allowed values")
    hitches = frame_ms.get("hitches")
    if hitches is not None and (
        isinstance(hitches, bool) or not isinstance(hitches, int) or hitches < 0
    ):
        raise PerfError("invalid_argument", "hitches must be a non-negative integer")
    p95 = _measured(frame_ms.get("p95"))
    verdict = "not_measured" if p95 is None else "pass" if p95 <= limit else "fail"
    return {
        "scene": scene_v,
        "duration_s": duration,
        "warmup_s": warmup,
        "engine_version": engine,
        "commit": commit_v,
        "machine": {
            "gpu_class": _text("gpu_class", gpu_class, 80, required=False),
            "cpu_class": _text("cpu_class", cpu_class, 80, required=False),
            "os_family": os_family,
        },
        "profile": _text("profile", profile, 120, required=False),  # None raises
        "frame_ms": {
            "mean": _measured(frame_ms.get("mean")),
            "p50": _measured(frame_ms.get("p50")),
            "p95": p95,
            "p99": _measured(frame_ms.get("p99")),
            "hitches": hitches,
        },
        "cpu": _optional("cpu", cpu, 100.0),
        "gpu": _optional("gpu", gpu, 100.0),
        "memory_mb": _optional("memory_mb", memory_mb),
        "budget": {"p95_ms_max": limit},
        "verdict": verdict,
    }


def _engine_version(ue: Any) -> str | None:
    try:
        value = ue.SystemLibrary.get_engine_version()
    except Exception:
        return None
    return None if value is None else str(value)[:60]


def export_perf_report(
    ue: Any,
    *,
    scene: str | None = None,
    commit: str | None = None,
    p95_ms_max: float | None = None,
    duration_s: float | None = None,
    gpu_class: str = "",
    cpu_class: str = "",
    os_family: str = "other",
    warmup_s: float = 0.0,
    engine_version: str | None = None,
    job_id: str | None = None,
    csv_path: str | None = None,
    output_path: str | None = None,
    cpu: float | None = None,
    gpu: float | None = None,
    memory_mb: float | None = None,
    store: JobStore | None = None,
) -> dict[str, Any]:
    """Build the ``perf-report.v1`` of a capture and optionally write it as JSON.

    ``scene``, ``commit`` and ``p95_ms_max`` are required (an error names the field; nothing is
    invented). ``gpu_class`` and ``cpu_class`` are classes given by the caller; no user, host
    or path is read. ``output_path`` must be a ``.json`` file inside the project directory.

    Raises:
        PerfError: ``invalid_argument``, ``path_not_allowed``, ``path_not_found`` and the
            errors of ``get_report``.
    """
    _text("scene", scene, 200)
    _text("commit", commit, 40)
    _positive("p95_ms_max", p95_ms_max)
    _text("profile", "", 120, required=False)
    engine = engine_version if engine_version is not None else _engine_version(ue)
    _text("engine_version", engine, 60)
    if duration_s is not None:
        _positive("duration_s", duration_s)
    _positive("warmup_s", warmup_s, allow_zero=True)
    target = _confine(_project_dir(ue), output_path, ".json") if output_path is not None else None
    report = get_report(
        ue,
        job_id,
        csv_path,
        budget=None,
        warmup_seconds=warmup_s,
        store=store,
    )
    stats = report.stats
    hitches = stats.hitch_count
    data = build_perf_report(
        scene=scene,
        commit=commit,
        p95_ms_max=p95_ms_max,
        duration_s=duration_s if duration_s is not None else stats.duration_s,
        warmup_s=warmup_s,
        engine_version=engine,
        gpu_class=gpu_class,
        cpu_class=cpu_class,
        os_family=os_family,
        profile=(report.render_profile or "")[:120],
        frame_ms={
            "mean": stats.frame_ms_mean,
            "p50": stats.frame_ms_p50,
            "p95": stats.frame_ms_p95,
            "p99": stats.frame_ms_p99,
            "hitches": hitches,
        },
        cpu=cpu,
        gpu=gpu,
        memory_mb=memory_mb,
    )
    if target is not None:
        try:
            target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        except OSError:
            raise PerfError("path_not_found", "cannot write the output file") from None
    return data
