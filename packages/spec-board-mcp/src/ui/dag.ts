import type { SpecTask } from "../types.ts";
import {
  createSvgIconGroup,
  type IconName,
  type SvgDocumentLike,
  type SvgElementLike,
} from "./icons.ts";

const SVG_NS = "http://www.w3.org/2000/svg";

export interface DagRenderOptions {
  mode?: "swimlanes" | "compact";
  idPrefix?: string;
}

export interface DagClassListLike {
  add(...tokens: string[]): void;
  remove(...tokens: string[]): void;
}

export interface DagEventLike {
  key?: string;
  preventDefault?: () => void;
}

export interface DagElementLike<TNode = unknown> extends SvgElementLike<TNode> {
  textContent: string | null;
  classList: DagClassListLike;
  addEventListener(type: string, listener: (event: DagEventLike) => void): void;
}

export type DagDocumentLike<
  TNode = unknown,
  TEl extends DagElementLike<TNode> & TNode = DagElementLike<TNode> & TNode,
> = SvgDocumentLike<TNode, TEl>;

interface NodePos {
  x: number;
  y: number;
  cx: number;
  cy: number;
}

interface LaneBox {
  id: string;
  label: string;
  y: number;
  height: number;
}

interface LayoutResult {
  coords: Map<string, NodePos>;
  lanes: LaneBox[];
  svgW: number;
  svgH: number;
  nodeW: number;
  nodeH: number;
}

function svgEl<TNode, TEl extends DagElementLike<TNode> & TNode>(
  doc: DagDocumentLike<TNode, TEl>,
  tag: string,
  attrs: Record<string, string | number>,
  text?: string,
): TEl {
  const node = doc.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  if (text !== undefined) node.textContent = text;
  return node;
}

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function statusIconName(task: SpecTask): IconName {
  if (task.status === "done") return "done";
  if (task.status === "in_progress") return "active";
  if (task.optional) return "optional";
  return "pending";
}

function statusLabelPt(task: SpecTask): string {
  if (task.status === "done") return "concluída";
  if (task.status === "in_progress") return "em andamento";
  if (task.optional) return "opcional pendente";
  return "pendente";
}

function collectChain(
  focusId: string,
  byId: Map<string, SpecTask>,
  tasks: readonly SpecTask[],
): { nodes: Set<string>; edges: Set<string> } {
  const nodes = new Set<string>([focusId]);
  const edges = new Set<string>();

  const upQueue: string[] = [focusId];
  const upVisited = new Set<string>([focusId]);
  while (upQueue.length > 0) {
    const cur = upQueue.shift()!;
    const t = byId.get(cur);
    if (!t) continue;
    for (const dep of t.dependsOn) {
      if (!byId.has(dep)) continue;
      edges.add(`${dep}->${cur}`);
      nodes.add(dep);
      if (!upVisited.has(dep)) {
        upVisited.add(dep);
        upQueue.push(dep);
      }
    }
  }

  const downQueue: string[] = [focusId];
  const downVisited = new Set<string>([focusId]);
  while (downQueue.length > 0) {
    const cur = downQueue.shift()!;
    for (const t of tasks) {
      if (t.dependsOn.includes(cur)) {
        edges.add(`${cur}->${t.id}`);
        nodes.add(t.id);
        if (!downVisited.has(t.id)) {
          downVisited.add(t.id);
          downQueue.push(t.id);
        }
      }
    }
  }

  return { nodes, edges };
}

function computeSwimlaneLayout(
  tasks: readonly SpecTask[],
  byId: Map<string, SpecTask>,
  nodeW: number,
  nodeH: number,
  gapX: number,
  gapY: number,
  padX: number,
  padY: number,
): LayoutResult {
  const sliceOrder: Array<{ id: string; title: string; items: SpecTask[] }> = [];
  const sliceMap = new Map<string, { id: string; title: string; items: SpecTask[] }>();
  for (const t of tasks) {
    let entry = sliceMap.get(t.sliceId);
    if (!entry) {
      entry = { id: t.sliceId, title: t.sliceTitle, items: [] };
      sliceMap.set(t.sliceId, entry);
      sliceOrder.push(entry);
    }
    entry.items.push(t);
  }

  const sliceRows = sliceOrder.map((slice) => {
    const localIds = new Set(slice.items.map((i) => i.id));
    const localDepth = new Map<string, number>();

    const getLocalDepth = (id: string, visiting = new Set<string>()): number => {
      if (localDepth.has(id)) return localDepth.get(id)!;
      if (visiting.has(id)) return 0;
      visiting.add(id);
      const task = byId.get(id);
      let maxParent = -1;
      if (task) {
        for (const dep of task.dependsOn) {
          if (localIds.has(dep)) {
            maxParent = Math.max(maxParent, getLocalDepth(dep, visiting));
          }
        }
      }
      visiting.delete(id);
      const d = maxParent + 1;
      localDepth.set(id, d);
      return d;
    };

    const rows = new Map<number, SpecTask[]>();
    let maxRow = 0;
    for (const item of slice.items) {
      const d = getLocalDepth(item.id);
      maxRow = Math.max(maxRow, d);
      const bucket = rows.get(d) ?? [];
      bucket.push(item);
      rows.set(d, bucket);
    }

    const orderedRows: SpecTask[][] = [];
    for (let r = 0; r <= maxRow; r++) {
      const bucket = rows.get(r);
      if (bucket && bucket.length > 0) orderedRows.push(bucket);
    }

    return { slice, orderedRows };
  });

  let maxCols = 1;
  for (const s of sliceRows) {
    for (const row of s.orderedRows) {
      maxCols = Math.max(maxCols, row.length);
    }
  }

  const lanePadX = 14;
  const laneHeaderH = 22;
  const lanePadBottom = 14;
  const laneGap = 12;

  const svgW = Math.max(350, (padX + lanePadX) * 2 + maxCols * nodeW + (maxCols - 1) * gapX);
  const coords = new Map<string, NodePos>();
  const lanes: LaneBox[] = [];

  let cursorY = padY;
  for (const { slice, orderedRows } of sliceRows) {
    const laneTop = cursorY;
    let rowY = laneTop + laneHeaderH + 4;
    for (const row of orderedRows) {
      const rowW = row.length * nodeW + (row.length - 1) * gapX;
      const startX = (svgW - rowW) / 2;
      row.forEach((task, idx) => {
        const x = startX + idx * (nodeW + gapX);
        coords.set(task.id, { x, y: rowY, cx: x + nodeW / 2, cy: rowY + nodeH / 2 });
      });
      rowY += nodeH + gapY;
    }
    const laneHeight = rowY - gapY - laneTop + lanePadBottom;
    lanes.push({
      id: slice.id,
      label: `Fatia ${slice.title}`,
      y: laneTop,
      height: laneHeight,
    });
    cursorY = laneTop + laneHeight + laneGap;
  }

  const svgH = Math.max(120, cursorY - laneGap + padY);
  return { coords, lanes, svgW, svgH, nodeW, nodeH };
}

function computeCompactLayout(
  tasks: readonly SpecTask[],
  byId: Map<string, SpecTask>,
  nodeW: number,
  nodeH: number,
  gapX: number,
  gapY: number,
  padX: number,
  padY: number,
): LayoutResult {
  const depth = new Map<string, number>();
  const computeDepth = (id: string, visiting = new Set<string>()): number => {
    if (depth.has(id)) return depth.get(id)!;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    const task = byId.get(id);
    let maxParent = 0;
    if (task && task.dependsOn.length > 0) {
      for (const dep of task.dependsOn) {
        if (byId.has(dep)) {
          maxParent = Math.max(maxParent, computeDepth(dep, visiting) + 1);
        }
      }
    }
    visiting.delete(id);
    depth.set(id, maxParent);
    return maxParent;
  };

  for (const t of tasks) computeDepth(t.id);

  const layers = new Map<number, SpecTask[]>();
  let maxLayer = 0;
  for (const t of tasks) {
    const d = depth.get(t.id) ?? 0;
    maxLayer = Math.max(maxLayer, d);
    const bucket = layers.get(d) ?? [];
    bucket.push(t);
    layers.set(d, bucket);
  }

  let maxCols = 1;
  for (const bucket of layers.values()) {
    maxCols = Math.max(maxCols, bucket.length);
  }

  const svgW = Math.max(320, padX * 2 + maxCols * nodeW + (maxCols - 1) * gapX);
  const svgH = padY * 2 + (maxLayer + 1) * nodeH + maxLayer * gapY;
  const coords = new Map<string, NodePos>();

  for (let layer = 0; layer <= maxLayer; layer++) {
    const bucket = layers.get(layer) ?? [];
    const rowW = bucket.length * nodeW + (bucket.length - 1) * gapX;
    const startX = (svgW - rowW) / 2;
    const y = padY + layer * (nodeH + gapY);
    bucket.forEach((task, idx) => {
      const x = startX + idx * (nodeW + gapX);
      coords.set(task.id, { x, y, cx: x + nodeW / 2, cy: y + nodeH / 2 });
    });
  }

  return { coords, lanes: [], svgW, svgH, nodeW, nodeH };
}

export function renderDagSvg<
  TNode = unknown,
  TEl extends DagElementLike<TNode> & TNode = DagElementLike<TNode> & TNode,
>(
  doc: DagDocumentLike<TNode, TEl>,
  tasks: readonly SpecTask[],
  selectedTaskId: string | null,
  onSelect: (taskId: string) => void,
  options: DagRenderOptions = {},
): TEl {
  const mode = options.mode ?? "swimlanes";
  const prefix = options.idPrefix ?? (mode === "compact" ? "dag-ov" : "dag-main");
  const wrap = doc.createElement("div");
  wrap.setAttribute("class", "dag-wrap");

  if (tasks.length === 0) {
    const emptySvg = svgEl(doc, "svg", {
      viewBox: "0 0 320 64",
      width: 320,
      height: 64,
      class: "dag-svg dag-empty",
      role: "graphics-document",
      "aria-label": "Grafo DAG vazio (nenhuma tarefa definida)",
    });
    emptySvg.appendChild(
      svgEl(
        doc,
        "text",
        { x: 160, y: 36, "text-anchor": "middle", class: "dag-lane-label" },
        "Nenhuma tarefa definida ainda em tasks.md.",
      ),
    );
    wrap.appendChild(emptySvg);
    return wrap;
  }

  const byId = new Map<string, SpecTask>(tasks.map((t) => [t.id, t]));
  const nodeW = mode === "compact" ? 152 : 168;
  const nodeH = mode === "compact" ? 42 : 48;
  const gapX = 16;
  const gapY = 24;
  const padX = mode === "compact" ? 10 : 16;
  const padY = 12;

  const { coords, lanes, svgW, svgH } =
    mode === "swimlanes"
      ? computeSwimlaneLayout(tasks, byId, nodeW, nodeH, gapX, gapY, padX, padY)
      : computeCompactLayout(tasks, byId, nodeW, nodeH, gapX, gapY, padX, padY);

  const arrowId = `${prefix}-arrow`;
  const arrowActiveId = `${prefix}-arrow-active`;

  const svg = svgEl(doc, "svg", {
    viewBox: `0 0 ${svgW} ${svgH}`,
    width: svgW,
    height: svgH,
    class: "dag-svg",
    role: "graphics-document",
    "aria-label": `Grafo DAG com ${tasks.length} tarefas e suas dependências`,
  });

  const defs = svgEl(doc, "defs", {});
  const makeMarker = (id: string, fillClass: string): TEl => {
    const m = svgEl(doc, "marker", {
      id,
      viewBox: "0 0 8 8",
      refX: "7",
      refY: "4",
      markerWidth: "6",
      markerHeight: "6",
      orient: "auto",
    });
    m.appendChild(svgEl(doc, "path", { d: "M 0 1.2 L 7 4 L 0 6.8 z", class: fillClass }));
    return m;
  };
  defs.appendChild(makeMarker(arrowId, "dag-arrow-fill"));
  defs.appendChild(makeMarker(arrowActiveId, "dag-arrow-active-fill"));
  svg.appendChild(defs);

  if (lanes.length > 0) {
    const laneLayer = svgEl(doc, "g", { "aria-hidden": "true" });
    for (const lane of lanes) {
      laneLayer.appendChild(
        svgEl(doc, "rect", {
          x: padX,
          y: lane.y,
          width: svgW - padX * 2,
          height: lane.height,
          rx: 8,
          ry: 8,
          class: "dag-lane-bg",
          "data-slice-id": lane.id,
        }),
      );
      laneLayer.appendChild(
        svgEl(
          doc,
          "text",
          { x: padX + 10, y: lane.y + 15, class: "dag-lane-label" },
          truncate(lane.label, 42),
        ),
      );
    }
    svg.appendChild(laneLayer);
  }

  const edgeElements: Array<{ key: string; optional: boolean; el: TEl }> = [];
  const edgeLayer = svgEl(doc, "g", { "aria-hidden": "true" });
  for (const task of tasks) {
    const to = coords.get(task.id);
    if (!to) continue;
    for (const depId of task.dependsOn) {
      const from = coords.get(depId);
      if (!from) continue;

      let d: string;
      if (Math.abs(from.y - to.y) < 4) {
        const x1 = from.x < to.x ? from.x + nodeW : from.x;
        const x2 = from.x < to.x ? to.x : to.x + nodeW;
        d = `M ${x1} ${from.cy} L ${x2} ${to.cy}`;
      } else {
        const x1 = from.cx;
        const y1 = from.y + nodeH;
        const x2 = to.cx;
        const y2 = to.y;
        const midY = y1 + (y2 - y1) * 0.52;
        d = `M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`;
      }

      const key = `${depId}->${task.id}`;
      const path = svgEl(doc, "path", {
        d,
        class: task.optional ? "dag-edge dag-edge-optional" : "dag-edge",
        "data-edge": key,
        "data-dimmed": "false",
        "marker-end": `url(#${arrowId})`,
      });
      edgeLayer.appendChild(path);
      edgeElements.push({ key, optional: task.optional, el: path });
    }
  }
  svg.appendChild(edgeLayer);

  const nodeElements: Array<{ id: string; el: TEl }> = [];
  const nodeLayer = svgEl(doc, "g", {});

  const applyFocusHighlight = (focusId: string | null): void => {
    if (!focusId || !byId.has(focusId)) {
      for (const n of nodeElements) {
        n.el.classList.remove("dag-dimmed");
        n.el.setAttribute("data-dimmed", "false");
      }
      for (const e of edgeElements) {
        e.el.classList.remove("dag-dimmed", "dag-edge-active");
        e.el.setAttribute("data-dimmed", "false");
        e.el.setAttribute("marker-end", `url(#${arrowId})`);
      }
      return;
    }

    const chain = collectChain(focusId, byId, tasks);
    for (const n of nodeElements) {
      if (chain.nodes.has(n.id)) {
        n.el.classList.remove("dag-dimmed");
        n.el.setAttribute("data-dimmed", "false");
      } else {
        n.el.classList.add("dag-dimmed");
        n.el.setAttribute("data-dimmed", "true");
      }
    }
    for (const e of edgeElements) {
      if (chain.edges.has(e.key)) {
        e.el.classList.remove("dag-dimmed");
        e.el.classList.add("dag-edge-active");
        e.el.setAttribute("data-dimmed", "false");
        e.el.setAttribute("marker-end", `url(#${arrowActiveId})`);
      } else {
        e.el.classList.remove("dag-edge-active");
        e.el.classList.add("dag-dimmed");
        e.el.setAttribute("data-dimmed", "true");
        e.el.setAttribute("marker-end", `url(#${arrowId})`);
      }
    }
  };

  for (const task of tasks) {
    const pos = coords.get(task.id);
    if (!pos) continue;
    const isSelected = task.id === selectedTaskId;
    const executor = task.executor === "human" ? "human" : "agent";
    const isHuman = executor === "human";
    const iconName = statusIconName(task);

    const g = svgEl(doc, "g", {
      class: [
        "dag-node",
        `dag-node-${task.status}`,
        task.optional ? "dag-node-optional" : "",
        isHuman ? "dag-node-human" : "",
        isSelected ? "dag-node-selected" : "",
      ]
        .filter(Boolean)
        .join(" "),
      transform: `translate(${pos.x}, ${pos.y})`,
      tabindex: "0",
      role: "button",
      "data-task-id": task.id,
      "data-status": task.status,
      "data-executor": executor,
      "data-dimmed": "false",
      "aria-pressed": isSelected ? "true" : "false",
      "aria-selected": isSelected ? "true" : "false",
      "aria-label": `Tarefa ${task.id} (${statusLabelPt(task)}${isHuman ? ", executor humano" : ""}): ${task.title}`,
    });

    const boxAttrs: Record<string, string | number> = {
      x: 0,
      y: 0,
      width: nodeW,
      height: nodeH,
      rx: 8,
      ry: 8,
      class: "dag-node-box",
    };
    if (isHuman) {
      boxAttrs["stroke-dasharray"] = "5 3";
    }
    g.appendChild(svgEl(doc, "rect", boxAttrs));

    const statusIcon = createSvgIconGroup(
      doc,
      iconName,
      9,
      mode === "compact" ? 6 : 8,
      mode === "compact" ? 0.54 : 0.58,
      "dag-node-ico",
    );
    statusIcon.setAttribute("data-icon", iconName);
    g.appendChild(statusIcon);

    g.appendChild(
      svgEl(
        doc,
        "text",
        { x: 26, y: mode === "compact" ? 16 : 19, class: "dag-node-id" },
        `${task.id}${task.optional ? "*" : ""}`,
      ),
    );

    if (isHuman) {
      g.appendChild(
        svgEl(
          doc,
          "text",
          {
            x: mode === "compact" ? nodeW - 60 : nodeW - 62,
            y: mode === "compact" ? 15 : 18,
            class: "dag-node-title dag-node-executor",
          },
          "Humano",
        ),
      );
      const humanIcon = createSvgIconGroup(
        doc,
        "gateHuman",
        nodeW - 22,
        mode === "compact" ? 5 : 7,
        mode === "compact" ? 0.52 : 0.56,
        "dag-node-ico dag-node-human-ico",
      );
      humanIcon.setAttribute("data-icon", "gateHuman");
      g.appendChild(humanIcon);
    }

    if (task.status === "in_progress") {
      g.appendChild(
        svgEl(doc, "circle", {
          cx: isHuman ? nodeW - 70 : nodeW - 11,
          cy: 13,
          r: 3.2,
          class: "dag-live-dot",
          "aria-hidden": "true",
        }),
      );
    }

    g.appendChild(
      svgEl(
        doc,
        "text",
        { x: 10, y: mode === "compact" ? 32 : 37, class: "dag-node-title" },
        truncate(task.title, mode === "compact" ? 20 : 23),
      ),
    );

    g.addEventListener("mouseenter", () => applyFocusHighlight(task.id));
    g.addEventListener("mouseleave", () => applyFocusHighlight(selectedTaskId));
    g.addEventListener("focus", () => applyFocusHighlight(task.id));
    g.addEventListener("blur", () => applyFocusHighlight(selectedTaskId));
    g.addEventListener("click", () => onSelect(task.id));
    g.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault?.();
        onSelect(task.id);
      }
    });

    nodeLayer.appendChild(g);
    nodeElements.push({ id: task.id, el: g });
  }
  svg.appendChild(nodeLayer);

  applyFocusHighlight(selectedTaskId);

  wrap.appendChild(svg);
  return wrap;
}
