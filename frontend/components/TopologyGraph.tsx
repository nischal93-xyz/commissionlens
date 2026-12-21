"use client";

import { Background, BackgroundVariant, Controls, Handle, Position, ReactFlow } from "@xyflow/react";
import type { Edge, Node, NodeProps } from "@xyflow/react";
import { memo, useMemo } from "react";
import { ago, faultLabel, statusColor, statusRing, typeLabel } from "@/lib/format";
import type { DeviceState, Snapshot, Topology } from "@/lib/types";

type DeviceData = { device: DeviceState; now: string };
type GroupData = { title: string; subtitle: string };

const DeviceNode = memo(function DeviceNode({ data }: NodeProps<Node<DeviceData>>) {
  const { device: d, now } = data;
  const o = d.observed;
  const status = o?.last_seen ? d.status : "unknown";
  return (
    <div
      data-testid={`node-${d.name}`}
      data-status={d.status}
      className={`w-[190px] rounded-lg border-2 bg-slate-900 px-3 py-2 text-left shadow-lg ${statusRing[status]}`}
    >
      <Handle type="target" position={Position.Left} className="!opacity-0" />
      <div className="flex items-center gap-2">
        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${statusColor[status]}`} />
        <span className="font-semibold">{d.name}</span>
        <span className="ml-auto text-[10px] uppercase tracking-wide text-slate-400">
          {d.status}
        </span>
      </div>
      <div className="mt-0.5 text-[11px] text-slate-400">{typeLabel[d.type ?? ""] ?? d.type ?? "unknown"}</div>
      <div className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 font-mono text-[11px] text-slate-300">
        <span className="text-slate-500">ip</span>
        <span className={o?.identity && d.expected && o.identity.ip !== d.expected.ip ? "text-fail" : ""}>
          {o?.identity?.ip ?? d.expected?.ip ?? "-"}
        </span>
        <span className="text-slate-500">unit</span>
        <span className={o?.identity && d.expected && o.identity.unit_id !== d.expected.unit_id ? "text-fail" : ""}>
          {o?.identity?.unit_id ?? d.expected?.unit_id ?? "-"}
        </span>
        <span className="text-slate-500">seen</span>
        <span data-testid={`last-seen-${d.name}`} title={o?.last_seen ?? ""}>
          {ago(o?.last_seen, now)}
        </span>
      </div>
      {d.active_faults.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {d.active_faults.map((f) => (
            <span
              key={f.id}
              data-testid={`fault-badge-${d.name}`}
              className="rounded bg-fail/20 px-1.5 py-0.5 text-[10px] font-bold text-fail ring-1 ring-fail/50"
              title={`${f.id}: ${f.type}`}
            >
              {faultLabel[f.type] ?? f.type}
            </span>
          ))}
        </div>
      )}
    </div>
  );
});

const GroupNode = memo(function GroupNode({ data }: NodeProps<Node<GroupData>>) {
  return (
    <div className="w-[190px] rounded-md border border-slate-600 bg-slate-800 px-3 py-1.5 text-center">
      <Handle type="target" position={Position.Top} className="!opacity-0" />
      <div className="text-sm font-semibold">{data.title}</div>
      <div className="font-mono text-[11px] text-slate-400">{data.subtitle}</div>
      <Handle type="source" id="center" position={Position.Bottom} className="!opacity-0" />
      <Handle type="source" id="bus" position={Position.Bottom} style={{ left: BUS }} className="!opacity-0" />
    </div>
  );
});

const nodeTypes = { device: DeviceNode, net: GroupNode };

const BUS = 28; // x offset of the subnet's "bus" line inside its node
const COLW = 300; // width of one subnet column
const ROW = 150;

export function TopologyGraph({ topology, snapshot }: { topology: Topology; snapshot: Snapshot | null }) {
  const { nodes, edges } = useMemo(() => {
    const nodes: Node[] = [];
    const edges: Edge[] = [];
    const devices = snapshot?.devices ?? [];
    const now = snapshot?.generated_at ?? new Date().toISOString();
    const groups = topology.subnets.map((s) => ({
      id: `subnet-${s.name}`,
      title: s.name,
      subtitle: `${s.cidr}${s.vlan ? ` · VLAN ${s.vlan}` : ""}`,
      members: devices.filter((d) => d.subnet === s.name),
    }));
    const unmapped = devices.filter((d) => d.subnet === null);
    if (unmapped.length) groups.push({ id: "subnet-unmapped", title: "Undeclared", subtitle: "not in plan", members: unmapped });

    const width = groups.length * COLW - 40;
    nodes.push({ id: "core", type: "net", position: { x: width / 2 - 95, y: 0 }, data: { title: "Core switch", subtitle: "OT backbone" } });

    groups.forEach((g, gi) => {
      const x = gi * COLW;
      nodes.push({ id: g.id, type: "net", position: { x, y: 100 }, data: { title: g.title, subtitle: g.subtitle } });
      edges.push({ id: `core-${g.id}`, source: "core", sourceHandle: "center", target: g.id, type: "smoothstep" });
      g.members.forEach((d, i) => {
        const id = `dev-${d.name}`;
        nodes.push({ id, type: "device", position: { x: x + BUS + 40, y: 190 + i * ROW }, data: { device: d, now } });
        const bad = d.status === "fail";
        edges.push({
          id: `${g.id}-${id}`,
          source: g.id,
          sourceHandle: "bus",
          target: id,
          type: "smoothstep",
          animated: !bad,
          style: bad ? { stroke: "#ef4444", strokeDasharray: "6 4" } : d.status === "warn" ? { stroke: "#f59e0b" } : undefined,
        });
      });
    });
    return { nodes, edges };
  }, [topology, snapshot]);

  return (
    <div className="h-full w-full" data-testid="topology-graph">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.08 }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={18} size={1} color="#334155" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
