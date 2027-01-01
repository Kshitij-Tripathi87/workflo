import pytest
from workflo_worker_host.retrieve import apply, retrieve


def test_function_context_and_dependency():
    files = {
        "src/pkg/a.py": "from .b import total\ndef invoice_total(value):\n    return total(value)\n",
        "src/pkg/b.py": "def total(value):\n    return value+1\n",
    }
    result = retrieve(files, "invoice_total returns wrong total")
    assert result["edges"] >= 1 and result["functions"] == 2
    assert result["pool"][0]["name"] == "invoice_total"
    ctx = result["pool"]
    pos = next(x for x in ctx if x["name"] == "total")
    assert (
        apply(
            files,
            [pos],
            [{"id": pos["id"], "old": "return value+1", "new": "return value+2"}],
        )[0]["path"]
        == pos["path"]
    )
    for edit in (
        {"old": "return value+3", "new": "return 0"},
        {"old": "return value+1", "new": "return ("},
        {"old": "return value+1", "new": "return value+1 # comment"},
    ):
        with pytest.raises((ValueError, SyntaxError)):
            apply(files, [pos], [{"id": pos["id"], **edit}])


def test_cannot_edit_docstring_or_unseen_function():
    files = {
        "x.py": 'def fn():\n    """example"""\n    return 1\n\ndef other():\n    return 2\n'
    }
    ctx = next(x for x in retrieve(files, "fn")["pool"] if x["name"] == "fn")
    for old in ('"""example"""', "return 2"):
        with pytest.raises(ValueError):
            apply(files, [ctx], [{"id": ctx["id"], "old": old, "new": "return 3"}])


def test_exploration_handles_small_pools_and_untrusted_ids():
    from workflo_worker_host.explore import select_ids

    assert select_ids([{"id": 0}], [2, True, 0]) == [0]
    assert select_ids([{"id": 4}, {"id": 9}], [9, 100]) == [4, 9]
    assert select_ids([{"id": 4}], {"id": 5}) == [4]
    assert select_ids([], [0]) == []


def test_indexed_proposals_can_only_use_visible_statement_ids():
    from workflo_worker_host.explore import resolve_anchor, statement_anchors

    files = {"x.py": "def f(v):\n    return v + 1\n"}
    context = retrieve(files, "f")["pool"]
    anchors = statement_anchors(context)
    assert anchors == [{"id": 0, "old": "return v + 1"}]
    edits = resolve_anchor(anchors, [{"anchor": 0, "new": "return v + 2"}])
    assert apply(files, context, edits)[0]["path"] == "x.py"
    for bad in (True, -1, 1, "0"):
        with pytest.raises(ValueError):
            resolve_anchor(anchors, [{"anchor": bad, "new": "return 0"}])
