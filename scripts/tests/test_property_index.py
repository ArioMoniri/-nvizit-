"""The property index of docs/contracts/safety-properties-v2-draft.md.

Every P and N id of the v2 draft names its test files, and every property test file is listed. A row is
``enforced`` (the file exists and holds tests) or ``planned`` (the file does not exist yet and an open
rebuild issue owns it). When the planned file is added the row must be changed to ``enforced``, so the
index cannot go stale in either direction.

Run: uv run pytest -q -o addopts="" scripts/tests/test_property_index.py
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROPS_V2 = ROOT / "docs" / "contracts" / "safety-properties-v2-draft.md"
REBUILD = ROOT / "docs" / "roadmap" / "onprem-rebuild.md"
PROPERTY_DIR = "packages/protocols/tests/properties"

STATUS_ROW = re.compile(r"^\|\s*(P\d+)\s*\|\s*(holds|changes|retired)\s*\|", re.M)
NEW_ROW = re.compile(r"^\|\s*(N\d+)\s*\|", re.M)
INDEX_ROW = re.compile(
    r"^\|\s*`([PN]\d+|other)`\s*\|\s*`([^`|]+)`\s*\|\s*([a-z]+)\s*\|\s*([^|]+?)\s*\|\s*$", re.M
)
# Files that are property tests by their name, wherever they are.
PROPERTY_FILE = re.compile(r"(^|/)test_[pn]\d\d_[a-z0-9_]+\.py$")


@dataclass(frozen=True)
class Row:
    pid: str
    path: str
    state: str
    owner: str


def index_section(text: str) -> str:
    m = re.search(r"^## Property index\s*$", text, re.M)
    assert m, "the v2 draft has no '## Property index' section"
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def rows(text: str) -> list[Row]:
    return [Row(*m.groups()) for m in INDEX_ROW.finditer(index_section(text))]


def open_issue_keys() -> set[str]:
    return set(re.findall(r"^\| (RB-\d+) \|", REBUILD.read_text(encoding="utf-8"), re.M))


def repo_files() -> set[str]:
    out = subprocess.run(  # noqa: S603
        ["git", "ls-files", "-co", "--exclude-standard"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return set(out.splitlines())


def has_tests(path: str) -> bool:
    text = (ROOT / path).read_text(encoding="utf-8")
    # A test function, a test class, or a Hypothesis state machine bound to a ``Test*`` name.
    return bool(re.search(r"^\s*(async )?def test_|^class Test|^Test\w* = ", text, re.M))


def check(
    text: str,
    files: set[str],
    issues: set[str],
    holds_tests: Callable[[str], bool] = has_tests,
) -> list[str]:
    """Every problem of the index, as sentences. Empty when the index is right."""
    problems: list[str] = []
    status = dict(STATUS_ROW.findall(text))
    ids = set(status) | set(NEW_ROW.findall(text))
    index = rows(text)

    by_id: dict[str, list[Row]] = {}
    for row in index:
        by_id.setdefault(row.pid, []).append(row)
        if row.pid != "other" and row.pid not in ids:
            problems.append(f"{row.pid}: the index names an id the document does not define")
        if row.state == "enforced":
            if row.path not in files:
                problems.append(f"{row.pid}: {row.path} is marked enforced but does not exist")
            elif not holds_tests(row.path):
                problems.append(f"{row.pid}: {row.path} is marked enforced but holds no test")
        elif row.state == "planned":
            if row.path in files:
                problems.append(f"{row.pid}: {row.path} exists; change its row from planned to enforced")
            if row.owner not in issues:
                problems.append(
                    f"{row.pid}: planned test {row.path} names no open rebuild issue ({row.owner})"
                )
        else:
            problems.append(f"{row.pid}: state '{row.state}' is neither enforced nor planned")
    paths = [row.path for row in index]
    problems += [f"{p} is listed twice" for p in sorted({p for p in paths if paths.count(p) > 1})]

    for pid in sorted(ids, key=lambda p: (p[0], int(p[1:]))):
        mine = by_id.get(pid, [])
        if not mine:
            problems.append(f"{pid}: no test file is named in the index")
            continue
        flow2 = [r for r in mine if r.owner.startswith("RB-")]
        if pid.startswith("N") and not flow2:
            problems.append(f"{pid}: a new property needs a test owned by a rebuild issue")
        if status.get(pid) == "changes" and not flow2:
            problems.append(
                f"{pid}: the rule changes in flow 2 and needs a flow 2 test beside the flow 1 one"
            )
        if status.get(pid) in ("holds", "changes", "retired") and not any(
            r.state == "enforced" for r in mine
        ):
            problems.append(f"{pid}: the flow 1 test that keeps running is not listed")
        if status.get(pid) == "retired" and any(r.state == "planned" for r in mine):
            problems.append(f"{pid}: a retired property has no planned test")

    listed = set(paths)
    for path in sorted(files):
        in_dir = path.startswith(PROPERTY_DIR + "/") and Path(path).name.startswith("test_")
        if (in_dir or PROPERTY_FILE.search(path)) and path not in listed:
            problems.append(f"{path} is a property test file that the index does not list")
    return problems


# --------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def doc() -> str:
    return PROPS_V2.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def files() -> set[str]:
    return repo_files()


def test_the_index_is_complete_and_true(doc: str, files: set[str]) -> None:
    problems = check(doc, files, open_issue_keys())
    assert not problems, "\n".join(problems)


def test_the_index_covers_fifteen_p_and_eleven_n_ids(doc: str) -> None:
    ids = {row.pid for row in rows(doc)}
    assert {f"P{n}" for n in range(1, 16)} | {f"N{n}" for n in range(1, 12)} <= ids


def test_the_canary_is_the_enforced_test_of_identifier_containment(doc: str) -> None:
    n9 = [row for row in rows(doc) if row.pid == "N9"]
    assert [(r.path, r.state, r.owner) for r in n9] == [
        ("services/api/tests/test_phi_canary.py", "enforced", "RB-06")
    ]


def _without(doc: str, pid: str) -> str:
    return "\n".join(line for line in doc.splitlines() if not line.startswith(f"| `{pid}` |"))


@pytest.mark.parametrize("pid", ["P3", "P10", "N4", "N9"])
def test_a_property_id_with_no_test_fails(doc: str, files: set[str], pid: str) -> None:
    problems = check(_without(doc, pid), files, open_issue_keys())
    assert f"{pid}: no test file is named in the index" in problems


def test_a_new_id_in_the_document_without_a_row_fails(doc: str, files: set[str]) -> None:
    grown = doc.replace("| N11 |", "| N12 | A rule nobody tests. | D5 |\n| N11 |", 1)
    assert "N12: no test file is named in the index" in check(grown, files, open_issue_keys())


def test_an_unlisted_property_test_file_fails(doc: str, files: set[str]) -> None:
    for extra in (
        f"{PROPERTY_DIR}/test_p16_something_new.py",
        f"{PROPERTY_DIR}/test_scorer_more_properties.py",
        "services/api/tests/test_n12_unlisted.py",
    ):
        problems = check(doc, files | {extra}, open_issue_keys())
        assert f"{extra} is a property test file that the index does not list" in problems


def test_an_enforced_row_needs_its_file_and_tests_in_it(doc: str, files: set[str]) -> None:
    target = f"{PROPERTY_DIR}/test_p13_progress_monotone.py"
    problems = check(doc, files - {target}, open_issue_keys())
    assert f"P13: {target} is marked enforced but does not exist" in problems
    problems = check(doc, files, open_issue_keys(), holds_tests=lambda path: path != target)
    assert f"P13: {target} is marked enforced but holds no test" in problems


def test_a_planned_row_must_be_flipped_when_its_file_arrives(doc: str, files: set[str]) -> None:
    planned = [row for row in rows(doc) if row.state == "planned"]
    assert planned, "flow 2 tests that are not written yet are listed as planned"
    row = planned[0]
    problems = check(doc, files | {row.path}, open_issue_keys())
    assert f"{row.pid}: {row.path} exists; change its row from planned to enforced" in problems


def test_a_planned_row_needs_an_open_issue(doc: str, files: set[str]) -> None:
    row = next(row for row in rows(doc) if row.state == "planned")
    problems = check(doc, files, open_issue_keys() - {row.owner})
    assert any(
        p.startswith(f"{row.pid}: planned test {row.path} names no open rebuild issue") for p in problems
    )
    assert "RB-25" not in {r.owner for r in rows(doc)}, "the dropped issue owns nothing"


def test_a_changed_rule_needs_a_flow_2_test(doc: str, files: set[str]) -> None:
    cut = "\n".join(
        line for line in doc.splitlines() if not (line.startswith("| `P6` |") and "| planned |" in line)
    )
    problems = check(cut, files, open_issue_keys())
    assert "P6: the rule changes in flow 2 and needs a flow 2 test beside the flow 1 one" in problems


def test_a_file_cannot_stand_for_two_rows(doc: str, files: set[str]) -> None:
    first = next(line for line in doc.splitlines() if line.startswith("| `P3` |"))
    problems = check(doc.replace(first, first + "\n" + first, 1), files, open_issue_keys())
    assert any(p.endswith("is listed twice") for p in problems)
