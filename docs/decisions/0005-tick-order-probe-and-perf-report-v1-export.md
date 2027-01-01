# Tick-order probe and perf-report.v1 export

Status: accepted (generated, pending human review)

## Context

It is not known whether a Slate post-tick callback receives the delta of its own frame or of the previous one, and the engine frame counter (SystemLibrary.get_frame_count) is not confirmed. Separately, captures must be exported in the C3 perf-report.v1 contract with honest unmeasured values.

## Decision

Add an in-editor probe (tests/ue_tick_order.py) on top of pure logic in tick_order.py that classifies a single injected stall as same, next or unknown, with the frame counter behind one function. The start_capture sampling code is left unchanged. The probe output is evidence a person produces later; until evidence/ holds it, the tick order is recorded as unverified. Add export_perf_report, which builds exactly the perf-report.v1 keys, uses null for unmeasured values, derives the verdict from p95 against p95_ms_max, and requires scene, commit and p95_ms_max. The schema ships under schemas/ and a test validates the output against it.

## Consequences

The tick order stays unverified until a person runs the probe in an engine and stores the JSON under evidence/. Exports never invent values and hold no user, host or local path. Mean, p50 and hitch counts depend on the attribute names of FrameStats and are null when absent, which the maintainer should check. The schema copy must be replaced by the original and its SHA-256 recorded.
