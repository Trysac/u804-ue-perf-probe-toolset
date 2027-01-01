"""Tests for the C2 active render profile check."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ue_perf_probe_toolset import adapter
from ue_perf_probe_toolset.core import profile as prof

VALUES = [{"name": "r.A", "value": 1}, {"name": "r.B", "value": "x"}]


def make(values: list[dict[str, Any]], **over: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": "High",
        "engine": "unreal",
        "platform": "PC",
        "values": values,
        "values_sha256": prof.values_sha256(values),
        "applied_at": "2024-05-01T10:00:00Z",
        "source": "u803",
    }
    data.update(over)
    return data


def fake_ue(tmp_path: Path, cvars: dict[str, Any], calls: list[str] | None = None) -> Any:
    def get(name: str) -> Any:
        if calls is not None:
            calls.append(name)
        if name not in cvars:
            raise RuntimeError("unknown")
        return cvars[name]

    return SimpleNamespace(
        Paths=SimpleNamespace(
            project_dir=lambda: str(tmp_path),
            project_saved_dir=lambda: str(tmp_path / "Saved"),
        ),
        SystemLibrary=SimpleNamespace(get_console_variable_string_value=get),
    )


def write(tmp_path: Path, data: Any) -> None:
    folder = tmp_path / "Saved" / "RenderProfiles"
    folder.mkdir(parents=True, exist_ok=True)
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    (folder / "active_profile.json").write_bytes(raw)
    csv = tmp_path / "Saved" / "Profiling" / "CSV"
    csv.mkdir(parents=True, exist_ok=True)
    (csv / "a.csv").write_text("x")
    (csv / "b.csv").write_text("x")


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    record: dict[str, Any] = {}

    def fake_build(source: str, profile: Any, **kw: Any) -> Any:
        record.update(kw)
        return SimpleNamespace(warnings=kw["extra_warnings"], render_profile=kw["render_profile"])

    monkeypatch.setattr(adapter, "parse_csv_profile", lambda path: object())
    monkeypatch.setattr(adapter, "build_report", fake_build)
    return record


def test_matching_profile_is_named_and_engine_queried_once_each(
    tmp_path: Path, seen: dict[str, Any]
) -> None:
    write(tmp_path, make(VALUES))
    calls: list[str] = []
    report = adapter.get_report(
        fake_ue(tmp_path, {"r.A": "1", "r.B": "x"}, calls), csv_path="a.csv"
    )
    assert report.render_profile == "High"
    assert report.warnings == ()
    assert calls == ["r.A", "r.B"]


def test_one_difference_is_named(tmp_path: Path, seen: dict[str, Any]) -> None:
    write(tmp_path, make(VALUES))
    report = adapter.get_report(fake_ue(tmp_path, {"r.A": "1", "r.B": "y"}), csv_path="a.csv")
    assert report.warnings == ("perfil desactualizado: r.B",)
    assert report.render_profile is None


def test_several_differences_and_unknown_setting(tmp_path: Path, seen: dict[str, Any]) -> None:
    write(tmp_path, make(VALUES))
    report = adapter.get_report(fake_ue(tmp_path, {"r.A": "2"}), csv_path="a.csv")
    assert report.warnings == ("perfil desactualizado: r.A", "perfil desactualizado: r.B")


def test_none_from_engine_is_unknown(tmp_path: Path, seen: dict[str, Any]) -> None:
    write(tmp_path, make(VALUES))
    report = adapter.get_report(fake_ue(tmp_path, {"r.A": None, "r.B": "x"}), csv_path="a.csv")
    assert report.warnings == ("perfil desactualizado: r.A",)


@pytest.mark.parametrize(
    ("expected", "actual", "result"),
    [
        (1, "1", True),
        ("1", "1", True),
        ("1.0", "1", True),
        ("true", "1", True),
        (True, "1", True),
        (False, "0", True),
        (True, "0", False),
        (1.5, "1.50", True),
        (2, "x", False),
        ("abc", "abc", True),
        ("abc", "ABC", False),
        ("1", "2", False),
        ("100.0", "100", True),
        ("0.800000011920929", "0.8", True),
        ("0.8", "0.81", False),
        ("100.0", "100.001", False),
        ("0.0", "0", True),
        ("0.0", "0.0001", False),
        ("nan", "nan", True),
        ("1", "", False),
    ],
)
def test_values_match(expected: Any, actual: str, result: bool) -> None:
    assert prof.values_match(expected, actual) is result


def test_hash_mismatch_gives_warning_and_no_name(tmp_path: Path, seen: dict[str, Any]) -> None:
    write(tmp_path, make(VALUES, values_sha256="0" * 64))
    report = adapter.get_report(fake_ue(tmp_path, {"r.A": "1", "r.B": "x"}), csv_path="a.csv")
    assert report.render_profile is None
    assert len(report.warnings) == 1
    assert report.warnings[0].startswith("perfil invalido")


def test_no_file_is_as_before(tmp_path: Path, seen: dict[str, Any]) -> None:
    report = adapter.get_report(fake_ue(tmp_path, {}), csv_path="a.csv")
    assert report.warnings == ()
    assert report.render_profile is None


@pytest.mark.parametrize("raw", [b"{not json", b" " * 65537, json.dumps({"name": "High"}).encode()])
def test_bad_files_warn_without_exception(tmp_path: Path, seen: dict[str, Any], raw: bytes) -> None:
    write(tmp_path, raw)
    report = adapter.get_report(fake_ue(tmp_path, {}), csv_path="a.csv")
    assert report.render_profile is None
    assert len(report.warnings) == 1
    assert report.warnings[0].startswith("perfil invalido")


def test_profile_path_and_size_limit_literals(tmp_path: Path, seen: dict[str, Any]) -> None:
    write(tmp_path, make(VALUES))
    path = tmp_path / "Saved" / "RenderProfiles/active_profile.json"
    assert path.is_file()
    assert prof.MAX_PROFILE_BYTES == 65536
    path.write_bytes(b" " * 65536 + b" ")
    report = adapter.get_report(fake_ue(tmp_path, {}), csv_path="a.csv")
    assert report.render_profile is None
    assert report.warnings[0].startswith("perfil invalido")


def test_empty_values_is_valid(tmp_path: Path, seen: dict[str, Any]) -> None:
    write(tmp_path, make([]))
    report = adapter.get_report(fake_ue(tmp_path, {}), csv_path="a.csv")
    assert report.render_profile == "High"
    assert report.warnings == ()


def test_parse_ok() -> None:
    parsed = prof.parse_active_profile(json.dumps(make(VALUES)).encode())
    assert parsed.name == "High"
    assert parsed.values == (("r.A", 1), ("r.B", "x"))


@pytest.mark.parametrize(
    "over",
    [
        {"name": ""},
        {"name": "n" * 121},
        {"engine": "godot"},
        {"platform": 5},
        {"applied_at": "nope"},
        {"applied_at": 5},
        {"applied_at": "2024-05-01"},
        {"values": "x"},
        {"values": ["x"]},
        {"values": [{"name": "", "value": 1}]},
        {"values": [{"name": "a", "value": None}]},
        {"values": [{"name": "a", "value": 1, "extra": 1}]},
        {"values_sha256": "zz"},
        {"values_sha256": prof.values_sha256(VALUES).upper()},
        {"values_sha256": 5},
        {"extra": 1},
    ],
)
def test_parse_rejects_bad_shapes(over: dict[str, Any]) -> None:
    data = make(VALUES)
    data.update(over)
    with pytest.raises(prof.ProfileFormatError):
        prof.parse_active_profile(json.dumps(data).encode())


def test_parse_rejects_non_object_and_nan_and_depth() -> None:
    with pytest.raises(prof.ProfileFormatError):
        prof.parse_active_profile(b"[]")
    nan_values = [{"name": "a", "value": float("nan")}]
    with pytest.raises(prof.ProfileFormatError):
        prof.parse_active_profile(json.dumps(make(nan_values)).encode())
    with pytest.raises(prof.ProfileFormatError):
        prof.parse_active_profile(b"[" * 60000)


def test_hash_is_order_independent() -> None:
    assert prof.values_sha256(VALUES) == prof.values_sha256(list(reversed(VALUES)))


def test_schema_file_matches_parser() -> None:
    path = Path(__file__).parent.parent / "schemas" / "c2-active-render-profile.v1.schema.json"
    schema = json.loads(path.read_text())
    assert set(schema["required"]) == set(make(VALUES))
    assert schema["additionalProperties"] is False


@dataclass(frozen=True)
class FakeResult:
    notes: tuple[str, ...] = ()


def test_compare_reports_shows_stale_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path, make(VALUES))
    monkeypatch.setattr(adapter, "_samples", lambda path, warmup: {})
    monkeypatch.setattr(adapter, "compare_profiles", lambda b, c, **kw: FakeResult())
    stale = adapter.compare_reports(fake_ue(tmp_path, {"r.A": "1"}), "a.csv", "b.csv")
    assert "perfil desactualizado: r.B" in stale.notes
    fresh = adapter.compare_reports(fake_ue(tmp_path, {"r.A": "1", "r.B": "x"}), "a.csv", "b.csv")
    assert fresh.notes == ("render profile: High",)


def test_perf_report_md_shows_stale_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seen: dict[str, Any]
) -> None:
    write(tmp_path, make(VALUES))
    monkeypatch.setattr(adapter, "render_perf_markdown", lambda r: " ".join(r.warnings))
    text = adapter.perf_report_md(fake_ue(tmp_path, {"r.A": "1"}), csv_path="a.csv")
    assert "perfil desactualizado: r.B" in text
