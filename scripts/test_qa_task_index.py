"""Run after fetching the pinned planning commit, without checking out its branch."""

import pytest
from qa_task_index import build, read


@pytest.fixture(scope="module")
def documents():
    return (
        read("engineering/WORKFLO-IMPLEMENTATION-PLAN-V2.md"),
        read("quality/WORKFLO-TEST-CASE-CATALOG-V1.md"),
        read("quality/WORKFLO-TRACEABILITY-INDEX.md"),
    )


def test_dependencies_and_scope(documents):
    rows = build(*documents)
    assert len({row[0] for row in rows}) == 167
    assert len(set(" ".join(row[4] for row in rows).split())) == 259
    assert len(set(" ".join(row[3] for row in rows[7:]).split())) == 22
    for key, _, dependencies, _, scope in rows:
        phase = int(key.split(".")[0][1:])
        assert all(int(dep[1:]) < phase for dep in dependencies.split())
        assert "FX-" not in scope
        if key == "P3.5":
            assert "SRC-010" in scope and "SBX-018" in scope


@pytest.mark.parametrize(
    ("doc", "old", "new"),
    [
        (0, "- P3.4 ", "- P3.5 "),
        (1, "| SRC-009 |", "| SRC-010 |"),
        (1, "| SRC-009 |", "| GAP-009 |"),
        (2, "| F-02 |", "| F-01 |"),
    ],
)
def test_invalid_input_fails(documents, doc, old, new):
    data = list(documents)
    data[doc] = data[doc].replace(old, new)
    with pytest.raises(ValueError):
        build(*data)
