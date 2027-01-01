"""In-editor smoke test (NOT collected by pytest). Run inside Unreal Editor 5.8 with the plugin on.

Output Log > Cmd > Python:  py "<repo>/tests/ue_smoke.py"
The first step, "registry", confirms in the Toolset Registry that the four toolsets and the six
PerfProbeTools functions are registered, before the toolset module is imported. Then it starts a
5 second CSV Profiler capture and returns at once: a Slate post-tick callback polls the job and
writes two files under ``<Project>/Saved/Smoke/``: ``<repo>.json`` and the path-free copy
``evidence-<repo>.json`` (repo, commit, engine, date, passed, total, steps). Nothing sleeps on the
game thread and nothing is deleted.
"""

import json
import os
import re
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import unreal

REPO = "u804-ue-perf-probe-toolset"
CAPTURE_SECONDS = 5.0
TIMEOUT_SECONDS = 60.0
REQUIRED_TOOLSETS = (
    "AssetIntakeTools",
    "CaptureTools",
    "RenderProfileTools",
    "PerfProbeTools",
)
REQUIRED_TOOLS = (
    "start_capture",
    "capture_status",
    "get_report",
    "compare_reports",
    "build_size_report",
    "perf_report_md",
)
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_PATH_PATTERNS = (
    re.compile(r'\b[A-Za-z]:[\\/][^\r\n"<>|]*'),
    re.compile(r'\\\\[^\r\n"<>|]*'),
    re.compile(r'/(?:Users|home)/[^\r\n"<>|]*'),
)


def sanitize_text(text):
    """Replace drive, UNC, /Users/ and /home/ paths and any backslash."""
    for pattern in _PATH_PATTERNS:
        text = pattern.sub("<path>", text)
    return text.replace("\\", "/")


def sanitize(value):
    """Recursively sanitize every string of a JSON-like value."""
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, dict):
        return {sanitize_text(str(k)): sanitize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize(v) for v in value]
    return value


def _last_segment(name):
    return str(name).split(".")[-1]


def check_registry(api):
    """Check the Toolset Registry of ``api`` (the unreal module); return a result dict.

    The dict has an ``error`` key naming every missing toolset or function when incomplete.
    """
    try:
        raw = api.ToolsetRegistry.get_all_toolset_json_schemas()
        data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    except Exception as exc:  # any registry failure is a failed step, not a crash
        message = f"registry unreadable: {type(exc).__name__}"
        return {"error": {"code": "registry_unreadable", "message": message}}
    if isinstance(data, dict):
        data = data.get("toolsets", [])
    if not isinstance(data, list):
        data = []
    registered = {}
    for entry in data:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            continue
        tools = registered.setdefault(_last_segment(entry["name"]), set())
        for tool in entry.get("tools") or []:
            tool_name = tool.get("name") if isinstance(tool, dict) else tool
            if isinstance(tool_name, str):
                tools.add(_last_segment(tool_name))
    missing_toolsets = [t for t in REQUIRED_TOOLSETS if t not in registered]
    missing_functions = []
    if "PerfProbeTools" in registered:
        missing_functions = [
            f"PerfProbeTools.{f}" for f in REQUIRED_TOOLS if f not in registered["PerfProbeTools"]
        ]
    if not missing_toolsets and not missing_functions:
        return {
            "summary": "all toolsets and PerfProbeTools functions registered",
            "toolsets": list(REQUIRED_TOOLSETS),
            "functions": list(REQUIRED_TOOLS),
        }
    names = missing_toolsets + missing_functions
    return {
        "error": {
            "code": "registry_incomplete",
            "message": ("missing: " + ", ".join(names))[:200],
            "missing_toolsets": missing_toolsets,
            "missing_functions": missing_functions,
        }
    }


def read_commit(root):
    """Commit hash from an environment variable or the .git files; None when unknown."""
    for var in ("UE_SMOKE_COMMIT", "GITHUB_SHA"):
        value = os.environ.get(var, "").strip().lower()
        if _HEX40.match(value):
            return value
    try:
        git = Path(root) / ".git"
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            value = head.lower()
            return value if _HEX40.match(value) else None
        ref = head[5:].strip()
        if ".." in ref:
            return None
        ref_file = git / ref
        value = ""
        if ref_file.is_file():
            value = ref_file.read_text(encoding="utf-8").strip().lower()
        elif (git / "packed-refs").is_file():
            for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref:
                    value = parts[0].lower()
        return value if _HEX40.match(value) else None
    except OSError:
        return None


def run_step(results, name, fn):
    """Run one step, append its record to ``results`` and return the parsed result."""
    started = time.time()
    try:
        value = fn()
        parsed = json.loads(value) if isinstance(value, str) else value
        ok = not (isinstance(parsed, dict) and "error" in parsed)
        results.append({"step": name, "ok": ok, "result": parsed})
    except Exception:  # the smoke test records every failure instead of stopping
        results.append({"step": name, "ok": False, "error": traceback.format_exc()[-2000:]})
        parsed = None
    results[-1]["seconds"] = round(time.time() - started, 3)
    return parsed


def write_outputs(out_dir, results, engine, commit, date):
    """Write the smoke JSON and the sanitized evidence copy; return both paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    passed = sum(1 for r in results if r["ok"])
    report = {
        "repo": REPO,
        "engine": engine,
        "passed": passed,
        "total": len(results),
        "steps": results,
    }
    target = out_dir / f"{REPO}.json"
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    evidence = sanitize(
        {
            "repo": REPO,
            "commit": commit,
            "engine": engine,
            "date": date,
            "passed": passed,
            "total": len(results),
            "steps": results,
        }
    )
    evidence_path = out_dir / f"evidence-{REPO}.json"
    evidence_path.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    return target, evidence_path


def _load_mcp():
    from ue_perf_probe_toolset import mcp

    return mcp


def main() -> None:
    out_dir = Path(unreal.Paths.project_saved_dir()) / "Smoke"
    results = []
    state = {"job_id": None, "elapsed": 0.0, "handle": None, "done": False}
    holder = {}
    # Read now: the editor removes `__file__` once the script returns, before the tick callbacks.
    commit = read_commit(Path(__file__).resolve().parents[1])

    def finish():
        state["done"] = True
        if state["handle"] is not None:
            unreal.unregister_slate_post_tick_callback(state["handle"])
        date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        engine = unreal.SystemLibrary.get_engine_version()
        target, _ = write_outputs(out_dir, results, engine, commit, date)
        passed = sum(1 for r in results if r["ok"])
        unreal.log(f"[smoke] {REPO}: {passed}/{len(results)} ok -> {target}")

    def step(name, fn):
        return run_step(results, name, fn)

    def on_tick(delta_seconds):
        if state["done"]:
            return
        mcp = holder["mcp"]
        state["elapsed"] += delta_seconds
        try:
            status = json.loads(mcp.capture_status(unreal, state["job_id"]))
        except Exception:  # never let the callback raise every frame
            error = traceback.format_exc()[-2000:]
            results.append({"step": "capture_status", "ok": False, "error": error})
            finish()
            return
        if status.get("state") == "completed":
            job_id = state["job_id"]
            step("capture completed", lambda: json.dumps(status))
            step(
                "get_report",
                lambda: mcp.get_report(
                    unreal, job_id=job_id, target_fps=30, max_hitches_per_min=1000
                ),
            )
            step("perf_report_md", lambda: mcp.perf_report_md(unreal, job_id=job_id))
            step(
                "channels found",
                lambda: {
                    "channels": [
                        c["channel"]
                        for c in json.loads(mcp.get_report(unreal, job_id=job_id))["channels"]
                    ]
                },
            )
            step(
                "compare_reports (same csv)",
                lambda: mcp.compare_reports(
                    unreal, status["csv_name"], status["csv_name"], iterations=50
                ),
            )
            finish()
        elif state["elapsed"] > TIMEOUT_SECONDS:
            results.append({"step": "capture completed", "ok": False, "error": f"timeout {status}"})
            finish()

    step("registry", lambda: check_registry(unreal))
    step(
        "toolset module imports",
        lambda: {"module": __import__("perf_probe_toolset_mcp").__name__},
    )

    def import_mcp():
        holder["mcp"] = _load_mcp()
        return {"module": "ue_perf_probe_toolset.mcp"}

    step("package import", import_mcp)
    if "mcp" not in holder:
        finish()
        return
    mcp = holder["mcp"]
    step(
        "api names",
        lambda: {
            name: hasattr(unreal, name)
            for name in (
                "register_slate_post_tick_callback",
                "unregister_slate_post_tick_callback",
                "SystemLibrary",
                "Paths",
            )
        },
    )
    step("build_size_report (Config)", lambda: mcp.build_size_report(unreal, "Config"))
    started = step("start_capture", lambda: mcp.start_capture(unreal, CAPTURE_SECONDS, "smoke"))
    step("second capture refused", lambda: _expect_error(mcp.start_capture(unreal, 5)))
    if started and "job_id" in started:
        state["job_id"] = started["job_id"]
        state["handle"] = unreal.register_slate_post_tick_callback(on_tick)
        unreal.log(f"[smoke] {REPO}: capture running, results in ~{CAPTURE_SECONDS:g} s")
    else:
        finish()


def _expect_error(raw):
    data = json.loads(raw)
    if data.get("error", {}).get("code") == "capture_in_progress":
        return {"summary": "refused as expected"}
    return {"error": data}


if not os.environ.get("UE_SMOKE_NO_RUN"):
    main()
