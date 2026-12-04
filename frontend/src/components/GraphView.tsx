import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useMemo, useState } from "react";
import type { GraphNode } from "../types";
import { ROLE_COLOR } from "../theme";
import { Legend } from "./ui";

const KIND_ICON: Record<string, string> = {
  classify: "🏷", complexity: "📐", retrieve: "📚", sql: "🗄", tool: "🧮", model: "🤖", verify: "🔍",
  confidence: "🎯", escalate: "⬆", final: "🏁",
};

type FlowData = { g: GraphNode; selected: boolean; simulated: boolean };

function roleOf(g: GraphNode): string | null {
  const r = (g.params?.role as string | undefined) ?? null;
  return g.kind === "model" || g.kind === "verify" ? r ?? (g.kind === "verify" ? "verifier" : null) : null;
}

function NodeBox({ data }: NodeProps<Node<FlowData>>) {
  const g = data.g;
  const role = roleOf(g);
  const skipped = g.status === "skipped";
  const failed = g.status === "failed";
  const dur = g.started_ms != null && g.ended_ms != null ? g.ended_ms - g.started_ms : null;
  return (
    <div title={g.reason}
      className={`w-44 rounded-lg border-2 bg-white px-3 py-2 text-left shadow-sm ${data.selected ? "ring-2 ring-ink/40" : ""}`}
      style={{
        borderColor: failed ? "#dc3c3d" : skipped ? "#c8c8c8" : role ? ROLE_COLOR[role] : "#8a8a8a",
        borderStyle: skipped ? "dashed" : "solid", opacity: skipped ? 0.6 : 1,
      }}>
      <Handle type="target" position={Position.Left} className="!h-1.5 !w-1.5 !bg-stone-400" />
      <div className="flex items-center justify-between gap-2 text-[11px]">
        <span className="font-semibold text-ink">{KIND_ICON[g.kind] ?? "•"} {g.id}</span>
        {g.inserted_at_runtime && <span className="rounded bg-orange-100 px-1 text-[9px] font-semibold text-orange-800">added</span>}
      </div>
      <div className="mt-0.5 flex items-center justify-between text-[10px] text-ink2">
        <span>{g.status}{role ? ` · ${role}` : ""}</span>
        {dur != null && !skipped && !(data.simulated && (g.kind === "model" || g.kind === "verify")) && <span className="num">{dur.toFixed(0)} ms</span>}
      </div>
      <Handle type="source" position={Position.Right} className="!h-1.5 !w-1.5 !bg-stone-400" />
    </div>
  );
}

const nodeTypes = { box: NodeBox };

/** Lay the DAG out left to right by longest-path depth. */
function layout(nodes: GraphNode[]) {
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const depth: Record<string, number> = {};
  const visit = (id: string, seen = new Set<string>()): number => {
    if (depth[id] != null) return depth[id];
    if (seen.has(id)) return 0;
    seen.add(id);
    const deps = (byId[id]?.depends_on ?? []).filter((d) => byId[d]);
    depth[id] = deps.length ? Math.max(...deps.map((d) => visit(d, seen))) + 1 : 0;
    return depth[id];
  };
  nodes.forEach((n) => visit(n.id));
  const rows: Record<number, number> = {};
  return Object.fromEntries(nodes.map((n) => {
    const d = depth[n.id];
    const r = rows[d] ?? 0;
    rows[d] = r + 1;
    return [n.id, { x: d * 220, y: r * 90 }];
  }));
}

export default function GraphView({ nodes, height = 300, simulated = false }: { nodes: Record<string, GraphNode>; height?: number; simulated?: boolean }) {
  const [sel, setSel] = useState<string | null>(null);
  const list = useMemo(() => Object.values(nodes), [nodes]);
  const pos = useMemo(() => layout(list), [list]);
  const flowNodes: Node<FlowData>[] = list.map((g) => ({
    id: g.id, type: "box", position: pos[g.id], data: { g, selected: g.id === sel, simulated },
  }));
  const edges: Edge[] = list.flatMap((g) => g.depends_on.filter((d) => nodes[d]).map((d) => {
    const skipped = nodes[d].status === "skipped" || g.status === "skipped";
    return {
      id: `${d}->${g.id}`, source: d, target: g.id, animated: g.inserted_at_runtime && !skipped,
      style: { stroke: skipped ? "#d0d0d0" : "#8a8a8a", strokeWidth: 1.5, strokeDasharray: skipped ? "4 4" : undefined },
      markerEnd: { type: MarkerType.ArrowClosed, color: skipped ? "#d0d0d0" : "#8a8a8a" },
    };
  }));
  const s = sel ? nodes[sel] : null;
  return (
    <div className="space-y-3">
      <div style={{ height }} className="rounded-lg border border-line bg-stone-50">
        <ReactFlow nodes={flowNodes} edges={edges} nodeTypes={nodeTypes} fitView minZoom={0.3}
          onNodeClick={(_, n) => setSel(n.id === sel ? null : n.id)} nodesDraggable={false} proOptions={{ hideAttribution: true }}>
          <Background gap={16} color="#e6e6e6" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <Legend items={[
        { label: "small model", color: ROLE_COLOR.t1 }, { label: "medium model", color: ROLE_COLOR.t2 },
        { label: "large model", color: ROLE_COLOR.t3 }, { label: "code model", color: ROLE_COLOR.code },
        { label: "checker model", color: ROLE_COLOR.verifier }, { label: "data or decision step", color: "#8a8a8a" },
        { label: "skipped (dashed)", color: "#c8c8c8" }, { label: "failed", color: "#dc3c3d" },
      ]} />
      <p className="text-xs text-ink2">Click a box to see why that step ran and what it produced. Boxes marked <b>added</b> were added while answering (a double-check or a bigger model).{simulated ? " Model step timings are simulated, so they are not shown on the nodes; see Model calls." : ""}</p>
      {s && (
        <div className="rounded-lg border border-line bg-white p-3 text-xs">
          <div className="font-semibold">{s.id} <span className="font-normal text-ink2">({s.kind}, {s.status})</span></div>
          <div className="mt-1"><span className="text-ink2">Why: </span>{s.reason}</div>
          {s.error && <div className="mt-1 text-red-700">Error: {s.error}</div>}
          {s.output && <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap rounded bg-stone-50 p-2 text-[11px]">{JSON.stringify(s.output, null, 1)}</pre>}
        </div>
      )}
    </div>
  );
}
