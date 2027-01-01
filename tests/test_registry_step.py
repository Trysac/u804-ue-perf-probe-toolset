"""Tests for the registry step, sanitizing and evidence writing of tests/ue_smoke.py."""

import importlib.util
import json
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

SMOKE = Path(__file__).resolve().parent / "ue_smoke.py"
TOOLS = [
    "start_capture",
    "capture_status",
    "get_report",
    "compare_reports",
    "build_size_report",
    "perf_report_md",
]
TOOLSETS = ["AssetIntakeTools", "CaptureTools", "RenderProfileTools", "PerfProbeTools"]
SHA = "0123456789abcdef0123456789abcdef01234567"


def schemas(tools: list[str] = TOOLS, toolsets: list[str] = TOOLSETS) -> list[dict[str, Any]]:
    out = []
    for ts in toolsets:
        names = tools if ts == "PerfProbeTools" else ["other_tool"]
        out.append(
            {
                "name": f"pkg.toolsets.mod.{ts}",
                "description": "localized text",
                "tools": [{"name": f"pkg.toolsets.mod.{ts}.{t}"} for t in names],
            }
        )
    return out


def fake_unreal(fn: Callable[[], str], saved: Path = Path(".")) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        ToolsetRegistry=types.SimpleNamespace(get_all_toolset_json_schemas=fn),
        Paths=types.SimpleNamespace(project_saved_dir=lambda: str(saved)),
        SystemLibrary=types.SimpleNamespace(get_engine_version=lambda: "5.8.4-test"),
        log=lambda message: None,
    )


def load_smoke(monkeypatch: pytest.MonkeyPatch, fake: Any) -> Any:
    monkeypatch.setenv("UE_SMOKE_NO_RUN", "1")
    monkeypatch.setitem(sys.modules, "unreal", fake)
    spec = importlib.util.spec_from_file_location("ue_smoke_under_test", SMOKE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_check(monkeypatch: pytest.MonkeyPatch, data: Any) -> dict[str, Any]:
    fake = fake_unreal(lambda: json.dumps(data))
    smoke = load_smoke(monkeypatch, fake)
    result: dict[str, Any] = smoke.check_registry(fake)
    return result


def test_acceptance_literals_exist() -> None:
    root = SMOKE.parent.parent
    for name in ("tests/test_registry_step.py", "tests/test_docs_match_evidence.py", "uv.lock"):
        assert (root / name).is_file()


def test_all_present_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    result = run_check(monkeypatch, schemas())
    assert "error" not in result
    assert result["functions"] == TOOLS


def test_unqualified_names_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    data = [{"name": ts, "tools": list(TOOLS)} for ts in TOOLSETS]
    assert "error" not in run_check(monkeypatch, {"toolsets": data})


@pytest.mark.parametrize("removed", TOOLS)
def test_removed_function_fails_naming_it(monkeypatch: pytest.MonkeyPatch, removed: str) -> None:
    result = run_check(monkeypatch, schemas([t for t in TOOLS if t != removed]))
    assert result["error"]["missing_functions"] == [f"PerfProbeTools.{removed}"]
    assert removed in result["error"]["message"]


@pytest.mark.parametrize("missing", TOOLSETS)
def test_missing_toolset_fails_naming_it(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    result = run_check(monkeypatch, schemas(toolsets=[t for t in TOOLSETS if t != missing]))
    assert result["error"]["missing_toolsets"] == [missing]
    assert missing in result["error"]["message"]


def test_garbage_entries_and_shapes_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    data: list[Any] = ["x", {"name": 5}, {"name": "a.B", "tools": [3, "a.B.t"]}]
    result = run_check(monkeypatch, data)
    assert result["error"]["code"] == "registry_incomplete"
    assert run_check(monkeypatch, 7)["error"]["missing_toolsets"] == TOOLSETS


def test_unreadable_registry_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom() -> str:
        raise RuntimeError("no registry")

    fake = fake_unreal(boom)
    smoke = load_smoke(monkeypatch, fake)
    assert smoke.check_registry(fake)["error"]["code"] == "registry_unreadable"
    fake2 = fake_unreal(lambda: "not json")
    assert smoke.check_registry(fake2)["error"]["code"] == "registry_unreadable"


def test_sanitize_removes_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    smoke = load_smoke(monkeypatch, fake_unreal(lambda: "[]"))
    raw = {
        "a": [
            'File "C:\\Users\\bob\\x.py", line 1',
            r"\\server\share\f",
            "at /Users/bob/p.py and /home/bob/q.py",
            "D:/proj/a.uasset",
        ],
        "n": 3,
    }
    text = json.dumps(smoke.sanitize(raw))
    for bad in ("C:", "D:/", "\\\\", "/Users/", "/home/", "bob"):
        assert bad not in text
    assert smoke.sanitize(raw)["n"] == 3
    assert smoke.sanitize_text("http://example.invalid/x") == "http://example.invalid/x"


def test_sanitize_paths_with_spaces(monkeypatch: pytest.MonkeyPatch) -> None:
    smoke = load_smoke(monkeypatch, fake_unreal(lambda: "[]"))
    for raw in ("C:/Users/John Smith/proj", "at /home/john smith/x", "C:\\My Dir\\a b.py"):
        out = smoke.sanitize_text(raw)
        assert "Smith" not in out and "smith" not in out and "Dir" not in out and "b.py" not in out


def test_read_commit_sources(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    smoke = load_smoke(monkeypatch, fake_unreal(lambda: "[]"))
    monkeypatch.delenv("UE_SMOKE_COMMIT", raising=False)
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    assert smoke.read_commit(tmp_path) is None
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    assert smoke.read_commit(tmp_path) is None
    (git / "refs" / "heads" / "main").write_text(SHA + "\n", encoding="utf-8")
    assert smoke.read_commit(tmp_path) == SHA
    (git / "refs" / "heads" / "main").unlink()
    (git / "packed-refs").write_text(f"# pack\n{SHA} refs/heads/main\n", encoding="utf-8")
    assert smoke.read_commit(tmp_path) == SHA
    (git / "HEAD").write_text(SHA, encoding="utf-8")
    assert smoke.read_commit(tmp_path) == SHA
    (git / "HEAD").write_text("garbage", encoding="utf-8")
    assert smoke.read_commit(tmp_path) is None
    (git / "HEAD").write_text("ref: ../../etc", encoding="utf-8")
    assert smoke.read_commit(tmp_path) is None
    monkeypatch.setenv("UE_SMOKE_COMMIT", SHA.upper())
    assert smoke.read_commit(tmp_path) == SHA
    monkeypatch.delenv("UE_SMOKE_COMMIT")
    monkeypatch.setenv("GITHUB_SHA", SHA)
    assert smoke.read_commit(tmp_path / "absent") == SHA


def test_run_step_records_success_failure_and_error_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    smoke = load_smoke(monkeypatch, fake_unreal(lambda: "[]"))
    results: list[dict[str, Any]] = []
    assert smoke.run_step(results, "a", lambda: json.dumps({"x": 1})) == {"x": 1}
    smoke.run_step(results, "b", lambda: {"error": {"code": "c"}})
    smoke.run_step(results, "c", lambda: 1 / 0)
    assert [r["ok"] for r in results] == [True, False, False]
    assert "ZeroDivisionError" in results[2]["error"]


def test_write_outputs_and_main_keep_running_after_failed_registry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = fake_unreal(lambda: "[]", tmp_path)
    smoke = load_smoke(monkeypatch, fake)
    monkeypatch.setenv("UE_SMOKE_COMMIT", SHA)

    def fail_import() -> Any:
        raise ImportError(r"C:\Users\bob\x.py /home/bob/y")

    monkeypatch.setattr(smoke, "_load_mcp", fail_import)
    smoke.main()
    smoke_dir = tmp_path / "Smoke"
    report = json.loads((smoke_dir / "u804-ue-perf-probe-toolset.json").read_text("utf-8"))
    names = [s["step"] for s in report["steps"]]
    assert names[0] == "registry"
    assert names[1] == "toolset module imports"
    assert report["steps"][0]["ok"] is False
    assert report["passed"] + 1 <= report["total"]
    assert report["engine"] == "5.8.4-test"
    evidence_file = smoke_dir / "evidence-u804-ue-perf-probe-toolset.json"
    text = evidence_file.read_text("utf-8")
    evidence = json.loads(text)
    for key in ("repo", "commit", "engine", "date", "passed", "total", "steps"):
        assert key in evidence
    assert evidence["commit"] == SHA
    assert [s["step"] for s in evidence["steps"]] == names

    def strings(value: Any) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, dict):
            return [s for v in value.values() for s in strings(v)]
        if isinstance(value, list):
            return [s for v in value for s in strings(v)]
        return []

    decoded = "\n".join(strings(evidence))
    for bad in ("C:", "\\", "/Users/", "/home/"):
        assert bad not in decoded


def test_finish_does_not_need_dunder_file_in_a_later_tick(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The editor removes ``__file__`` when the script returns; the capture ends ticks later."""
    callbacks: list[Callable[[float], None]] = []

    def register(fn: Callable[[float], None]) -> int:
        callbacks.append(fn)
        return 1

    fake = fake_unreal(lambda: "[]", tmp_path)
    fake.register_slate_post_tick_callback = register
    fake.unregister_slate_post_tick_callback = lambda handle: None
    smoke = load_smoke(monkeypatch, fake)
    monkeypatch.setenv("UE_SMOKE_COMMIT", SHA)
    reply = json.dumps({"channels": [], "job_id": "j", "state": "completed", "csv_name": "a.csv"})
    mcp = types.SimpleNamespace(
        **{
            name: lambda *args, **kwargs: reply
            for name in [*TOOLS, "start_capture", "capture_status"]
        }
    )
    monkeypatch.setattr(smoke, "_load_mcp", lambda: mcp)
    smoke.main()
    evidence_file = tmp_path / "Smoke" / "evidence-u804-ue-perf-probe-toolset.json"
    assert not evidence_file.exists()
    monkeypatch.delattr(smoke, "__file__")
    callbacks[0](0.016)
    assert json.loads(evidence_file.read_text("utf-8"))["commit"] == SHA
