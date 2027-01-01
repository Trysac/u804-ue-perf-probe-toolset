from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ue_perf_probe_toolset import perf_export
from ue_perf_probe_toolset.errors import PerfError
from ue_perf_probe_toolset.perf_export import build_perf_report, export_perf_report

SCHEMA = json.loads(
    (Path(__file__).parent.parent / "schemas" / "c3-perf-report.v1.schema.json").read_text(
        encoding="utf-8"
    )
)


def check(schema: dict[str, Any], value: Any, where: str = "$") -> None:
    types = schema.get("type")
    if types is not None:
        names = types if isinstance(types, list) else [types]
        ok = False
        for name in names:
            if name == "null":
                ok = ok or value is None
            elif name == "string":
                ok = ok or isinstance(value, str)
            elif name == "object":
                ok = ok or isinstance(value, dict)
            elif name == "integer":
                ok = ok or (isinstance(value, int) and not isinstance(value, bool))
            elif name == "number":
                ok = ok or (isinstance(value, int | float) and not isinstance(value, bool))
        assert ok, f"{where}: wrong type {value!r}"
    if value is None:
        return
    if "enum" in schema:
        assert value in schema["enum"], where
    if isinstance(value, str):
        assert len(value) >= schema.get("minLength", 0), where
        assert len(value) <= schema.get("maxLength", 10**9), where
        if "pattern" in schema:
            import re

            assert re.search(schema["pattern"], value), where
    if isinstance(value, int | float) and not isinstance(value, bool):
        assert value >= schema.get("minimum", float("-inf")), where
        assert value <= schema.get("maximum", float("inf")), where
        assert value > schema.get("exclusiveMinimum", float("-inf")), where
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            assert key in value, f"{where}: missing {key}"
        if schema.get("additionalProperties") is False:
            assert set(value) <= set(props), f"{where}: extra keys"
        for key, sub in props.items():
            if key in value:
                check(sub, value[key], f"{where}.{key}")


def make_ue(root: Path, engine: str | None = "5.5.0") -> Any:
    def version() -> str:
        if engine is None:
            raise RuntimeError("no")
        return engine

    return SimpleNamespace(
        Paths=SimpleNamespace(
            project_dir=lambda: str(root), project_saved_dir=lambda: str(root / "Saved")
        ),
        SystemLibrary=SimpleNamespace(get_engine_version=version),
    )


def patch_report(monkeypatch: pytest.MonkeyPatch, **stats: Any) -> None:
    names = ("frame_ms_mean", "frame_ms_p50", "frame_ms_p95", "frame_ms_p99")
    values: dict[str, Any] = {n: None for n in (*names, "hitch_count", "duration_s")}
    values.update(stats)
    report = SimpleNamespace(stats=SimpleNamespace(**values), render_profile="High")
    monkeypatch.setattr(perf_export, "get_report", lambda *a, **k: report)


FULL = {
    "frame_ms_mean": 10.0,
    "frame_ms_p50": 9.5,
    "frame_ms_p95": 12.0,
    "frame_ms_p99": 20.0,
    "hitch_count": 2,
}
ARGS: dict[str, Any] = {
    "scene": "Arena",
    "commit": "abc1234",
    "p95_ms_max": 16.6,
    "duration_s": 30,
    "gpu_class": "mid",
    "cpu_class": "mid",
    "os_family": "windows",
}


def test_pass_validates_schema(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    patch_report(monkeypatch, **FULL)
    data = export_perf_report(make_ue(tmp_path), **ARGS)
    check(SCHEMA, data)
    assert set(data) == set(SCHEMA["required"])
    assert data["verdict"] == "pass"
    assert data["profile"] == "High"
    assert data["engine_version"] == "5.5.0"
    assert data["frame_ms"]["hitches"] == 2


def test_p95_equal_to_the_limit_passes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    patch_report(monkeypatch, **FULL)
    args = {**ARGS, "p95_ms_max": 12.0}
    assert export_perf_report(make_ue(tmp_path), **args)["verdict"] == "pass"


def test_fail(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    patch_report(monkeypatch, **FULL)
    args = {**ARGS, "p95_ms_max": 10}
    assert export_perf_report(make_ue(tmp_path), **args)["verdict"] == "fail"


def test_unmeasured_is_null_never_zero(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    patch_report(monkeypatch)
    data = export_perf_report(make_ue(tmp_path), **ARGS)
    check(SCHEMA, data)
    assert data["verdict"] == "not_measured"
    assert data["frame_ms"] == {
        "mean": None,
        "p50": None,
        "p95": None,
        "p99": None,
        "hitches": None,
    }
    assert data["cpu"] is None and data["gpu"] is None and data["memory_mb"] is None


def test_measured_zero_is_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    patch_report(monkeypatch, **FULL)
    data = export_perf_report(make_ue(tmp_path), **ARGS, cpu=0, gpu=50, memory_mb=0)
    assert data["cpu"] == 0 and data["gpu"] == 50 and data["memory_mb"] == 0
    check(SCHEMA, data)


@pytest.mark.parametrize("field", ["scene", "commit", "p95_ms_max"])
def test_missing_field_named(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, field: str) -> None:
    patch_report(monkeypatch, **FULL)
    args = {**ARGS}
    del args[field]
    with pytest.raises(PerfError, match=field):
        export_perf_report(make_ue(tmp_path), **args)


def test_missing_engine_and_duration(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    patch_report(monkeypatch, **FULL)
    with pytest.raises(PerfError, match="engine_version"):
        export_perf_report(make_ue(tmp_path, engine=None), **ARGS)
    args = {**ARGS}
    del args["duration_s"]
    with pytest.raises(PerfError, match="duration_s"):
        export_perf_report(make_ue(tmp_path), **args)


@pytest.mark.parametrize(
    "override",
    [
        {"commit": "XYZ"},
        {"commit": "abc12"},
        {"commit": "abc1234\n"},
        {"os_family": "beos"},
        {"p95_ms_max": 0},
        {"p95_ms_max": True},
        {"scene": "x" * 201},
        {"gpu_class": "g" * 81},
        {"scene": 5},
        {"cpu": 101},
        {"gpu": -1},
        {"memory_mb": -5},
        {"memory_mb": float("inf")},
    ],
)
def test_invalid_values(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, override: dict[str, Any]
) -> None:
    patch_report(monkeypatch, **FULL)
    with pytest.raises(PerfError):
        export_perf_report(make_ue(tmp_path), **{**ARGS, **override})


def test_writes_json_without_local_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    patch_report(monkeypatch, **FULL)
    export_perf_report(make_ue(tmp_path), **ARGS, output_path="out.json")
    text = (tmp_path / "out.json").read_text(encoding="utf-8")
    check(SCHEMA, json.loads(text))
    assert str(tmp_path) not in text


def test_output_path_confined_and_writable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    patch_report(monkeypatch, **FULL)
    project = tmp_path / "proj"
    project.mkdir()
    ue = make_ue(project)
    with pytest.raises(PerfError) as outside:
        export_perf_report(ue, **ARGS, output_path=str(tmp_path / "x.json"))
    assert outside.value.code == "path_not_allowed"
    with pytest.raises(PerfError):
        export_perf_report(ue, **ARGS, output_path="x.txt")
    with pytest.raises(PerfError) as missing:
        export_perf_report(ue, **ARGS, output_path="nodir/x.json")
    assert missing.value.code == "path_not_found"


def test_build_truncation_and_profile_default() -> None:
    data = build_perf_report(
        scene="s",
        commit="a" * 40,
        p95_ms_max=5,
        duration_s=1,
        warmup_s=0,
        engine_version="5.5",
        gpu_class="",
        cpu_class="",
        os_family="linux",
        profile="",
        frame_ms={},
    )
    check(SCHEMA, data)
    assert data["profile"] == "" and data["frame_ms"]["p95"] is None
    assert data["frame_ms"]["hitches"] is None
    for bad in ({"p95": float("nan")}, {"hitches": True}):
        with pytest.raises(PerfError):
            build_perf_report(
                scene="s",
                commit="a" * 40,
                p95_ms_max=5,
                duration_s=1,
                warmup_s=0,
                engine_version="5.5",
                gpu_class="",
                cpu_class="",
                os_family="linux",
                profile="",
                frame_ms=bad,
            )


def test_export_of_a_real_capture_measures_every_frame_value(fake_ue: Any, write_csv: Any) -> None:
    write_csv(fake_ue.csv_dir, "a.csv", [10.0] * 99 + [500.0])
    data = export_perf_report(fake_ue, csv_path="a.csv", engine_version="5.8.4", **ARGS)
    check(SCHEMA, data)
    assert data["frame_ms"]["p50"] == 10.0
    assert data["frame_ms"]["hitches"] == 1
    assert all(value is not None for value in data["frame_ms"].values())
