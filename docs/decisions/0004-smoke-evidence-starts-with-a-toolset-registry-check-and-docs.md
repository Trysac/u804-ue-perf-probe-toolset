# Smoke evidence starts with a Toolset Registry check and docs follow the evidence

Status: accepted (generated, pending human review)

## Context

The in-editor smoke test imported the toolset module directly, so a toolset that was not registered with the Toolset Registry could go unnoticed. Docs could also claim an engine run without proof, and the smoke output could leak local paths.

## Decision

tests/ue_smoke.py runs a 'registry' step first. It reads the registry JSON, matches the last dot-separated segment of toolset and tool names, and requires all four toolsets and the six PerfProbeToolset functions. The script also writes a sanitized evidence-<repo>.json with repo, commit, engine, date, passed, total and steps. A pytest check compares docs/ with the files in evidence/: without evidence, or with failed evidence, docs may not claim a successful engine run; with green evidence the docs must state engine, date and what was not tested. Evidence files are only written by the script in the editor.

## Consequences

A missing toolset or function is reported by name and the remaining steps still run. Docs cannot drift ahead of the evidence. The engine run stays a manual step, and evidence must be copied into evidence/ by a person. The smoke module auto-runs main() unless UE_SMOKE_NO_RUN is set, which lets tests import it.
