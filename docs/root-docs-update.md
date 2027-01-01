# Root documentation status

`README.md`, `llms.txt` and `AGENTS.md` carry this text since 2027-01-01.

## Status

Tested inside Unreal Editor `5.8.4-58902052+++UE5+Release-5.8` on Windows on 2027-01-01, with the
four toolsets of this family installed together: 12/12 smoke steps passed
(`evidence/evidence-2027-01-01.json`). Not tested: other engine versions, packaged builds, other
operating systems, and a comparison with `stat unit`, and captures longer than the smoke run.

The evidence file records commit `d4fe55f`, which belongs to the pull request branch; the squash
merge gives `main` a different commit with the same source.

## When to change it

After a new all-green run, copy its JSON to `evidence/`, then update the engine version, the date
and the step count here and in the three root files. `tests/test_docs_match_evidence.py` fails when
this file does not match the newest evidence.
