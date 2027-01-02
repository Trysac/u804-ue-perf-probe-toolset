# Compare each function with the official Unreal toolsets

Status: proposed (nothing is removed until the maintainer approves it)

## Context

Unreal Engine 5.8 ships its own toolsets for the experimental MCP server. A function that repeats an official one costs maintenance and confuses an agent that sees both. On 2027-01-02 the Toolset Registry of Unreal Editor `5.8.4-58902052+++UE5+Release-5.8` on Windows was read with `unreal.ToolsetRegistry.get_all_toolset_json_schemas()`: 61 toolsets and 899 functions, this one included. The comparison reads names, descriptions and parameters. The official functions were not run.

## Decision

Proposal: keep the six functions.

| Function | Official equivalent in 5.8.4 | Proposal | Reason |
|---|---|---|---|
| `start_capture` | none | keep | No official function starts the CSV Profiler. |
| `capture_status` | none | keep | Needed to wait for a capture. |
| `get_report` | none | keep | No official frame statistics or budget. |
| `compare_reports` | none | keep | No official comparison of captures. |
| `build_size_report` | none | keep | No official build size report. |
| `perf_report_md` | none | keep | No official performance report. |

`AutomationTestToolset` discovers, runs and reports automation tests. It does not measure frames, so the two complement each other.

## Consequences

The toolset stays as it is for now. The comparison must be repeated when the engine version changes, because the official toolsets are experimental.
