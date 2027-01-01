# Case study: u804-ue-perf-probe-toolset

Status: figures marked `PROVISIONAL (no id)` until `figures.json` (E1) assigns an `id`.

## 1. Problem and baseline

Reading CSV Profiler output and `stat unit` by hand is slow and inconsistent; an agent optimizing a game needs a repeatable PASS/FAIL against a budget and a comparison with the previous run (README, Problem).

Baseline: Epic's documentation states that Unreal MCP "is Experimental" and runs tool calls one at a time on the game thread (S1), so each step an agent repeats by hand is serial editor work. No manual time baseline was measured for this repo.

## 2. Success measure (defined before building)

Toolset for: performance probe (CSV Profiler capture, frame statistics, PASS/FAIL against a budget, bootstrap comparison, build size). Measure: a capture yields frame statistics; a budget yields PASS or FAIL; two captures compare with a seeded bootstrap that is reproducible; build size sums exact bytes. Factory run budget and scope are in `docs/PROJECT.md` (Objective, Scope, dated 2026-11-08).

## 3. First deliverable and why

CSV parser and statistics first, with Hypothesis tests against a naive reference (`tests/test_stats.py`, `tests/test_csvparse.py`).

## 4. Measured result

| Figure | Value | Where measured | id |
|---|---|---|---|
| Tests passing | 178 (+2 skipped: symlinks unavailable on this Windows host) | test suite run in this repo, 2026-12-13, Windows, Python via uv (`docs/TESTING.md`) | PROVISIONAL (no id) |
| Factory API cost | USD 0.9709 | `docs/PROJECT.md` "Factory run" table, Anthropic list prices | PROVISIONAL (no id) |

All four toolsets (u801-u804) together: USD 4.52, 4 of 4 merged (factory STATE B10). Per-repo costs sum to 4.5226.

## 5. How to verify

```
git clone https://github.com/Trysac/u804-ue-perf-probe-toolset
cd u804-ue-perf-probe-toolset
uv run python scripts/check.py
```

`scripts/check.py` runs every gate, tests included (`docs/TESTING.md`). Public repository (MIT). Install steps for the Unreal plugin are in `README.md`. No video or editor demo yet.

## 6. Known limits

- Tested inside Unreal Editor `5.8.4-58902052+++UE5+Release-5.8` on Windows on 2027-01-01, with the four toolsets of this family installed together: 12/12 smoke steps passed (`evidence/evidence-2027-01-01.json`). Not tested: other engine versions, packaged builds, other operating systems, and a comparison with `stat unit`, and captures longer than the smoke run. CI itself runs against a fake `unreal` module.
- Unreal MCP is documented by Epic as experimental; APIs and data formats may change (S1). The toolset targets UE 5.8; the page read on 2026-12-13 is the 5.9 documentation (S1 note).
- Plugin packaging for distribution needs Miguel (factory STATE B10).
- No manual-build baseline was measured; there is no claim of being faster than a person.
- Cost is the factory's recorded API spend at list prices, not total effort (human hours: pending measurement).
- Only synthetic fixtures are committed; no real editor captures; `stat unit` comparison pending.

## 7. Short version (CV / LinkedIn)

Built an MCP toolset for Unreal Engine 5.8: performance probe (CSV Profiler capture, frame statistics, PASS/FAIL against a budget, bootstrap comparison, build size). Pure tested core plus a thin adapter over the `unreal` module; 178 tests, USD 0.9709 of factory API spend (provisional figures, no id yet). Smoke run in Unreal Editor 5.8.4 on 2027-01-01: 12/12 steps.
