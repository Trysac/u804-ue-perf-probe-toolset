"""The docs may only claim what the evidence files in evidence/ prove."""

import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CLAIM = re.compile(
    r"(tested|passed|works?|worked|validated) (successfully|inside unreal|in unreal|in the editor)"
    r"|verified (in|inside) unreal|smoke test passed|validated",
    re.IGNORECASE,
)
NEG = re.compile(r"\b(not|never|no|without|nor)\b|n't", re.IGNORECASE)
MARKER = "Not tested inside Unreal yet"


def find_claims(text: str) -> list[str]:
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        match = CLAIM.search(sentence)
        if match and not NEG.search(sentence[: match.end()]):
            out.append(" ".join(sentence.split()))
    return out


def check_docs(docs_dir: Path, evidence_dir: Path) -> list[str]:
    """Return the problems found between the docs and the evidence files."""
    texts = {p: p.read_text(encoding="utf-8") for p in sorted(docs_dir.rglob("*.md"))}
    claims = [f"{p.name}: {line}" for p, t in texts.items() for line in find_claims(t)]
    files = sorted(evidence_dir.glob("*.json")) if evidence_dir.is_dir() else []
    if not files:
        return [f"claim without evidence: {c}" for c in claims]
    problems: list[str] = []
    records: list[dict[str, Any]] = []
    for file in files:
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except ValueError:
            problems.append(f"unreadable evidence: {file.name}")
            continue
        if isinstance(data, dict):
            records.append(data)
        else:
            problems.append(f"evidence is not an object: {file.name}")
    if not records:
        return problems
    newest = max(records, key=lambda r: str(r.get("date", "")))
    steps = newest.get("steps")
    green = (
        isinstance(steps, list)
        and len(steps) > 0
        and all(isinstance(s, dict) and s.get("ok") is True for s in steps)
        and steps[0].get("step") == "registry"
        and newest.get("passed") == newest.get("total") == len(steps)
    )
    if not green:
        return problems + [f"claim despite failed evidence: {c}" for c in claims]
    update = docs_dir / "root-docs-update.md"
    body = update.read_text(encoding="utf-8") if update.is_file() else ""
    if str(newest.get("engine", "")) not in body or not newest.get("engine"):
        problems.append("root-docs-update.md does not state the engine")
    if str(newest.get("date", ""))[:10] not in body or not newest.get("date"):
        problems.append("root-docs-update.md does not state the date")
    if "not tested" not in body.lower():
        problems.append("root-docs-update.md does not state what was not tested")
    return problems


def write_evidence(folder: Path, name: str, **fields: Any) -> None:
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(json.dumps(fields), encoding="utf-8")


GREEN = {
    "engine": "5.8.4-test",
    "date": "2030-01-02T03:04:05Z",
    "passed": 2,
    "total": 2,
    "steps": [{"step": "registry", "ok": True}, {"step": "x", "ok": True}],
}


def make_docs(tmp_path: Path, text: str) -> tuple[Path, Path]:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "root-docs-update.md").write_text(text, encoding="utf-8")
    return docs, tmp_path / "evidence"


def test_repository_docs_match_evidence() -> None:
    assert check_docs(ROOT / "docs", ROOT / "evidence") == []


def test_no_evidence_marker_or_no_claim_passes(tmp_path: Path) -> None:
    docs, evidence = make_docs(tmp_path, MARKER + "\n")
    assert check_docs(docs, evidence) == []
    evidence.mkdir()
    assert check_docs(docs, evidence) == []


def test_no_evidence_with_claim_fails(tmp_path: Path) -> None:
    docs, evidence = make_docs(tmp_path, "The toolset was tested successfully.\n")
    assert check_docs(docs, evidence)


def test_green_evidence_requires_engine_date_and_untested(tmp_path: Path) -> None:
    docs, evidence = make_docs(
        tmp_path, "Engine 5.8.4-test on 2030-01-02. Not tested: packaging.\n"
    )
    write_evidence(evidence, "evidence-a.json", **GREEN)
    assert check_docs(docs, evidence) == []
    (docs / "root-docs-update.md").write_text("nothing here\n", encoding="utf-8")
    assert len(check_docs(docs, evidence)) == 3
    (docs / "root-docs-update.md").unlink()
    assert len(check_docs(docs, evidence)) == 3


def test_failed_evidence_rejects_success_claim(tmp_path: Path) -> None:
    docs, evidence = make_docs(tmp_path, "Tested successfully in Unreal.\n")
    failed = dict(GREEN, passed=1, steps=[{"step": "registry", "ok": False}, {"ok": True}])
    write_evidence(evidence, "evidence-a.json", **failed)
    assert check_docs(docs, evidence)
    (docs / "root-docs-update.md").write_text(MARKER + "\n", encoding="utf-8")
    assert check_docs(docs, evidence) == []


def test_newest_evidence_wins_and_bad_files_reported(tmp_path: Path) -> None:
    docs, evidence = make_docs(tmp_path, "Engine 5.8.4-test 2030-01-02 Not tested: x\n")
    old = dict(GREEN, date="2020-01-01T00:00:00Z", passed=0)
    write_evidence(evidence, "evidence-old.json", **old)
    write_evidence(evidence, "evidence-new.json", **GREEN)
    assert check_docs(docs, evidence) == []
    (evidence / "broken.json").write_text("{", encoding="utf-8")
    (evidence / "list.json").write_text("[]", encoding="utf-8")
    assert len(check_docs(docs, evidence)) == 2


def test_only_unreadable_evidence(tmp_path: Path) -> None:
    docs, evidence = make_docs(tmp_path, MARKER + "\n")
    evidence.mkdir()
    (evidence / "broken.json").write_text("{", encoding="utf-8")
    assert check_docs(docs, evidence) == ["unreadable evidence: broken.json"]


def test_find_claims_mixed_sentences() -> None:
    assert find_claims("Tested successfully in Unreal. Not tested: x")
    assert find_claims("The smoke test passed in the editor.")


def test_find_claims_ignores_negations() -> None:
    assert find_claims("Not tested inside Unreal yet") == []
    assert find_claims("it was verified in Unreal") == ["it was verified in Unreal"]


def test_registry_must_be_the_first_step(tmp_path: Path) -> None:
    docs, evidence = make_docs(tmp_path, "The toolset was tested successfully.")
    write_evidence(evidence, "evidence-x.json", **{**GREEN, "steps": GREEN["steps"][::-1]})
    assert check_docs(docs, evidence)
