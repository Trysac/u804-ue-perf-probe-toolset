from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from ue_perf_probe_toolset.errors import PerfError
from ue_perf_probe_toolset.tick_order import (
    LATER,
    NEXT,
    SAME,
    UNKNOWN,
    TickProbe,
    TickSample,
    build_probe_result,
    classify_tick_order,
    read_frame_number,
)


def drive(deltas_ms: list[float], frames: bool = True, warmup: int = 2) -> TickProbe:
    counter = iter(range(100, 1000))
    stalls: list[float] = []
    probe = TickProbe(
        (lambda: next(counter)) if frames else (lambda: None),
        stalls.append,
        stall_ms=200.0,
        threshold_ms=100.0,
        warmup_ticks=warmup,
        total_ticks=len(deltas_ms),
    )
    finished = False
    for delta in deltas_ms:
        probe.on_stall_hook()
        finished = probe.on_tick(delta / 1000.0)
    assert finished
    assert stalls == [0.2]
    return probe


def test_same() -> None:
    assert drive([16, 16, 200, 16, 16]).result() == SAME


def test_next() -> None:
    probe = drive([16, 16, 16, 200, 16])
    assert probe.result() == NEXT
    assert probe.stall_frame == 102


def test_later_keeps_the_offset_and_the_clamped_delta() -> None:
    probe = drive([16, 16, 16, 16, 125, 16])
    assert probe.result() == LATER
    assert probe.offset_frames() == 2
    data = build_probe_result(probe, "5.8.4", "2027-01-01")
    assert (data["result"], data["offset_frames"]) == (LATER, 2)
    assert data["max_delta_ms"] == pytest.approx(125.0)


def test_slow_frame_before_the_stall_is_unknown() -> None:
    assert drive([200, 16, 16, 16, 16]).result() == UNKNOWN


def test_unknown_none_or_several() -> None:
    assert drive([16, 16, 16, 16, 16]).result() == UNKNOWN
    assert drive([16, 16, 200, 200, 16]).result() == UNKNOWN


def test_frame_counter_unavailable_uses_index() -> None:
    probe = drive([16, 16, 16, 200, 16], frames=False)
    assert probe.result() == NEXT
    assert probe.on_tick(0.016) is True
    assert len(probe.samples) == 5


def test_result_before_stall_is_unknown() -> None:
    probe = TickProbe(lambda: 1, lambda s: None, warmup_ticks=3, total_ticks=10)
    assert probe.result() == UNKNOWN
    assert probe.offset_frames() is None


def test_probe_bad_counts() -> None:
    with pytest.raises(PerfError):
        TickProbe(lambda: 1, lambda s: None, warmup_ticks=5, total_ticks=5)


@pytest.mark.parametrize("threshold", [0, -1, float("nan"), True, "x"])
def test_classify_bad_threshold(threshold: object) -> None:
    with pytest.raises(PerfError):
        classify_tick_order([], 1, threshold)  # type: ignore[arg-type]


def test_classify_too_many_samples() -> None:
    with pytest.raises(PerfError):
        classify_tick_order([TickSample(1, 1.0)] * 10_001, 1, 100.0)


def test_read_frame_number() -> None:
    ok = SimpleNamespace(SystemLibrary=SimpleNamespace(get_frame_count=lambda: 42))
    assert read_frame_number(ok) == 42
    bad = SimpleNamespace(SystemLibrary=SimpleNamespace(get_frame_count=lambda: "x"))
    assert read_frame_number(bad) is None
    assert read_frame_number(SimpleNamespace()) is None


def test_build_probe_result_has_no_path() -> None:
    probe = drive([16, 16, 200, 16, 16])
    data = build_probe_result(probe, "5.5.0", "2025-01-31")
    text = json.dumps(data)
    assert data["result"] == SAME
    assert data["engine_version"] == "5.5.0"
    assert data["date"] == "2025-01-31"
    assert "/" not in text.replace("2025-01-31", "") and "\\\\" not in text


@pytest.mark.parametrize(
    ("version", "date"), [("", "2025-01-31"), ("5.5", "31/01/2025"), ("5.5", "2025-1-31")]
)
def test_build_probe_result_errors(version: str, date: str) -> None:
    probe = drive([16, 16, 200, 16, 16])
    with pytest.raises(PerfError):
        build_probe_result(probe, version, date)
