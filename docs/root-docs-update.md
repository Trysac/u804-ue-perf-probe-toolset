# Root documentation update

The root `README.md`, `llms.txt` and `AGENTS.md` are outside the paths this change may write.
The maintainer copies the text below into them.

## Status (README.md, section on status or testing)

Not tested inside Unreal yet. The pytest suite covers the Python package and the smoke script logic
with a fake `unreal` module. The engine run with the four plugins installed in one test project is
still pending.

## llms.txt

```
Status: Not tested inside Unreal yet. Evidence of an engine run will be stored in evidence/.
```

## AGENTS.md (add to the folder map and conventions)

- `evidence/`: JSON files written by `tests/ue_smoke.py` inside the editor and copied here by a
  person. Never create or edit them by hand.
- `tests/ue_smoke.py` starts with a `registry` step that checks the Toolset Registry for
  `AssetIntakeToolset`, `CaptureToolset`, `RenderProfilesToolset` and `PerfProbeToolset`, and for the
  six PerfProbeToolset functions. Docs may only describe an engine run that a file in `evidence/` shows.

## How the smoke run works

1. Install the four plugins in one test project and open it in Unreal Editor 5.8.
2. Run `py "<repo>/tests/ue_smoke.py"` from the Output Log.
3. Take `Saved/Smoke/evidence-u804-ue-perf-probe-toolset.json`. It holds repo, commit, engine, date,
   passed, total and steps, with no local paths.
4. Copy it into `evidence/`.
5. When every step is green, replace the status text above with the engine and date from the file
   and list what was not covered, such as packaged builds and other platforms. When a step failed,
   keep the Not tested status and name the failed step.

`tests/test_docs_match_evidence.py` enforces this rule.
