"""Execution-graph data model.

A graph is built per request by the planner. Nodes can be inserted while the graph
runs (escalation does this), and every skipped node kind keeps the reason it was
skipped, so the dashboard can show what ran and what did not.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class NodeKind(str, Enum):
    TRANSCRIBE = "transcribe"   # speech → text, before anything else reads the question
    CLASSIFY = "classify"
    COMPLEXITY = "complexity"
    VISION = "vision"           # image → description and exact text, used as evidence
    RETRIEVE = "retrieve"
    SQL = "sql"
    TOOL = "tool"
    MODEL = "model"
    VERIFY = "verify"
    CONFIDENCE = "confidence"
    ESCALATE = "escalate"
    FINAL = "final"


class NodeStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    SKIPPED = "skipped"
    FAILED = "failed"


class Node(BaseModel):
    id: str
    kind: NodeKind
    params: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    reason: str = Field(..., min_length=1, description="Why the planner included this node")
    status: NodeStatus = NodeStatus.PENDING
    output: dict[str, Any] | None = None
    error: str | None = None
    started_ms: float | None = None
    ended_ms: float | None = None
    inserted_at_runtime: bool = False


class GraphError(ValueError):
    pass


class ExecutionGraph(BaseModel):
    nodes: dict[str, Node] = Field(default_factory=dict)
    skipped: dict[str, str] = Field(
        default_factory=dict, description="Node kinds not planned, with the reason"
    )

    def add(self, node: Node) -> Node:
        if node.id in self.nodes:
            raise GraphError(f"duplicate node id {node.id!r}")
        missing = [d for d in node.depends_on if d not in self.nodes]
        if missing:
            raise GraphError(f"node {node.id!r} depends on unknown nodes {missing}")
        self.nodes[node.id] = node
        return node

    def skip(self, kind: NodeKind, reason: str) -> None:
        self.skipped[kind.value] = reason

    def insert_after(self, anchor_id: str, new_nodes: list[Node]) -> None:
        """Insert a chain of nodes after `anchor_id` at runtime.

        Nodes that depended on the anchor are rewired to depend on the last new
        node, so the inserted chain runs before them.
        """
        if anchor_id not in self.nodes:
            raise GraphError(f"unknown anchor {anchor_id!r}")
        if not new_nodes:
            return
        dependants = [n for n in self.nodes.values() if anchor_id in n.depends_on]
        prev = anchor_id
        for node in new_nodes:
            node.depends_on = list(dict.fromkeys([prev, *node.depends_on]))
            node.inserted_at_runtime = True
            self.add(node)
            prev = node.id
        for dep in dependants:
            dep.depends_on = [prev if d == anchor_id else d for d in dep.depends_on]
        self.topological_order()  # raises if the insert produced a cycle

    def topological_order(self) -> list[str]:
        indegree = {nid: 0 for nid in self.nodes}
        for n in self.nodes.values():
            for d in n.depends_on:
                indegree[n.id] += 1 if d in self.nodes else 0
        ready = [nid for nid, deg in indegree.items() if deg == 0]
        order: list[str] = []
        children: dict[str, list[str]] = {nid: [] for nid in self.nodes}
        for n in self.nodes.values():
            for d in n.depends_on:
                children[d].append(n.id)
        while ready:
            nid = ready.pop(0)
            order.append(nid)
            for c in children[nid]:
                indegree[c] -= 1
                if indegree[c] == 0:
                    ready.append(c)
        if len(order) != len(self.nodes):
            raise GraphError("graph has a cycle")
        return order

    def ready_nodes(self) -> list[Node]:
        """Pending nodes whose dependencies have all finished (done, skipped or failed).

        A failed dependency does not block its dependants: the confidence node sees the
        missing answer and escalates instead, so failures degrade rather than stall."""
        finished = {NodeStatus.DONE, NodeStatus.SKIPPED, NodeStatus.FAILED}
        return [
            n
            for n in self.nodes.values()
            if n.status == NodeStatus.PENDING
            and all(self.nodes[d].status in finished for d in n.depends_on)
        ]

    def path(self) -> list[str]:
        """Executed node ids in execution order (for display)."""
        done = [n for n in self.nodes.values() if n.status == NodeStatus.DONE]
        return [n.id for n in sorted(done, key=lambda n: n.started_ms or 0.0)]
