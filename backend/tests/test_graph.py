import pytest

from app.schemas.graph import ExecutionGraph, GraphError, Node, NodeKind, NodeStatus


def n(i: str, kind: NodeKind = NodeKind.MODEL, deps: list[str] | None = None) -> Node:
    return Node(id=i, kind=kind, depends_on=deps or [], reason=f"test {i}")


def simple_graph() -> ExecutionGraph:
    g = ExecutionGraph()
    g.add(n("classify", NodeKind.CLASSIFY))
    g.add(n("t1", NodeKind.MODEL, ["classify"]))
    g.add(n("conf", NodeKind.CONFIDENCE, ["t1"]))
    g.add(n("final", NodeKind.FINAL, ["conf"]))
    return g


def test_topological_order() -> None:
    assert simple_graph().topological_order() == ["classify", "t1", "conf", "final"]


def test_unknown_dependency_and_duplicates_rejected() -> None:
    g = simple_graph()
    with pytest.raises(GraphError):
        g.add(n("x", deps=["nope"]))
    with pytest.raises(GraphError):
        g.add(n("t1"))


def test_insert_after_rewires_dependants() -> None:
    g = simple_graph()
    g.insert_after("conf", [n("escalate", NodeKind.ESCALATE), n("t2"), n("verify", NodeKind.VERIFY)])
    assert g.nodes["final"].depends_on == ["verify"]
    assert g.nodes["t2"].inserted_at_runtime
    order = g.topological_order()
    assert order.index("conf") < order.index("escalate") < order.index("t2") < order.index("final")


def test_ready_nodes_and_parallel_branches() -> None:
    g = ExecutionGraph()
    g.add(n("classify", NodeKind.CLASSIFY))
    g.add(n("sql", NodeKind.SQL, ["classify"]))
    g.add(n("rag", NodeKind.RETRIEVE, ["classify"]))
    g.add(n("t2", NodeKind.MODEL, ["sql", "rag"]))
    assert [x.id for x in g.ready_nodes()] == ["classify"]
    g.nodes["classify"].status = NodeStatus.DONE
    assert {x.id for x in g.ready_nodes()} == {"sql", "rag"}  # can run in parallel
    g.nodes["sql"].status = NodeStatus.DONE
    g.nodes["rag"].status = NodeStatus.SKIPPED
    assert [x.id for x in g.ready_nodes()] == ["t2"]


def test_skipped_reasons_recorded() -> None:
    g = simple_graph()
    g.skip(NodeKind.RETRIEVE, "question needs no company data")
    assert g.skipped == {"retrieve": "question needs no company data"}


def test_node_requires_reason() -> None:
    with pytest.raises(ValueError):
        Node(id="x", kind=NodeKind.MODEL, reason="")
