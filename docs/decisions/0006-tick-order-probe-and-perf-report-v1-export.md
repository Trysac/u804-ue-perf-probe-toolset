# Tick-order probe and perf-report.v1 export

Status: accepted (generated, pending human review)

## Context

It is not known whether a Slate post-tick callback receives the delta of its own frame or of the previous one, and the engine frame counter (SystemLibrary.get_frame_count) is not confirmed. Separately, captures must be exported in the C3 perf-report.v1 contract with honest unmeasured values.

## Decision

Add an in-editor probe (tests/ue_tick_order.py) on top of pure logic in tick_order.py that classifies a single injected stall as same, next or unknown, with the frame counter behind one function. The start_capture sampling code is left unchanged. The probe output is evidence a person produces later; until evidence/ holds it, the tick order is recorded as unverified. Add export_perf_report, which builds exactly the perf-report.v1 keys, uses null for unmeasured values, derives the verdict from p95 against p95_ms_max, and requires scene, commit and p95_ms_max. The schema ships under schemas/ and a test validates the output against it.

## Consequences

The tick order stays unverified until a person runs the probe in an engine and stores the JSON under evidence/. Exports never invent values and hold no user, host or local path. The stall is injected from a Slate pre-tick callback, so it always falls before the post-tick callback of the same frame and does not depend on the order in which post-tick callbacks run. `schemas/c3-perf-report.v1.schema.json` is an exact copy of the shared C3 contract (SHA-256 `4290d05fb085ced605114c830c09b837768dc872966f5c759a9bdb0fdb343c85`).

## Update 2027-01-01

Measured in Unreal Editor 5.8.4, three runs (`evidence/tick-order/`): the result is `later`, two
callbacks after the stall, with the delta clamped at 125 ms. The probe first could not express an
offset of two frames; it now reports `offset_frames` and `max_delta_ms`.
