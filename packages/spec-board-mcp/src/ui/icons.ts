const SVG_NS = "http://www.w3.org/2000/svg";

export type IconName =
  | "brand"
  | "specify"
  | "design"
  | "tasks"
  | "implement"
  | "gateSensor"
  | "gateHuman"
  | "swarmWave"
  | "owaspShield"
  | "done"
  | "active"
  | "pending"
  | "optional"
  | "warn"
  | "danger"
  | "antiloop"
  | "file"
  | "refresh"
  | "copy"
  | "focus"
  | "outOfScope"
  | "recall";

export const ICON_NAMES: readonly IconName[] = [
  "brand",
  "specify",
  "design",
  "tasks",
  "implement",
  "gateSensor",
  "gateHuman",
  "swarmWave",
  "owaspShield",
  "done",
  "active",
  "pending",
  "optional",
  "warn",
  "danger",
  "antiloop",
  "file",
  "refresh",
  "copy",
  "focus",
  "outOfScope",
  "recall",
];

export type EmblemTone = "neutral" | "ok" | "info" | "warn" | "danger";

export interface SvgElementLike<TNode = unknown> {
  setAttribute(name: string, value: string): void;
  appendChild(node: TNode): unknown;
}

export interface SvgDocumentLike<
  TNode = unknown,
  TEl extends SvgElementLike<TNode> & TNode = SvgElementLike<TNode> & TNode,
> {
  createElement(tagName: string): TEl;
  createElementNS(namespaceURI: string, qualifiedName: string): TEl;
}

interface VectorShape {
  tag: "path" | "circle" | "rect" | "line" | "polyline" | "polygon";
  attrs: Record<string, string>;
}

const STROKE_BASE: Record<string, string> = {
  fill: "none",
  stroke: "currentColor",
  "stroke-width": "1.6",
  "stroke-linecap": "round",
  "stroke-linejoin": "round",
};

const DUOTONE_FILL: Record<string, string> = {
  fill: "currentColor",
  "fill-opacity": "0.16",
  stroke: "none",
};

// Geometria vetorial autoral (viewBox 0 0 24 24) calibrada para 14px, 16px e 20px + codificação geométrica.
const ICON_SHAPES: Record<IconName, VectorShape[]> = {
  brand: [
    { tag: "rect", attrs: { x: "4", y: "4", width: "6", height: "6", rx: "1.5", ...DUOTONE_FILL } },
    { tag: "rect", attrs: { x: "14", y: "14", width: "6", height: "6", rx: "1.5", ...DUOTONE_FILL } },
    { tag: "rect", attrs: { x: "4", y: "4", width: "6", height: "6", rx: "1.5", ...STROKE_BASE } },
    { tag: "rect", attrs: { x: "14", y: "14", width: "6", height: "6", rx: "1.5", ...STROKE_BASE } },
    { tag: "circle", attrs: { cx: "17", cy: "7", r: "2", ...STROKE_BASE } },
    { tag: "circle", attrs: { cx: "7", cy: "17", r: "2", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M10 7h5M7 10v5M17 9v5M9 17h5", ...STROKE_BASE } },
  ],
  specify: [
    {
      tag: "path",
      attrs: {
        d: "M4 4.5A1.5 1.5 0 0 1 5.5 3h8.7L19 7.8V19.5A1.5 1.5 0 0 1 17.5 21h-12A1.5 1.5 0 0 1 4 19.5v-15z",
        ...DUOTONE_FILL,
      },
    },
    {
      tag: "path",
      attrs: {
        d: "M14 3v5h5M4 4.5A1.5 1.5 0 0 1 5.5 3h8.7L19 7.8V19.5A1.5 1.5 0 0 1 17.5 21h-12A1.5 1.5 0 0 1 4 19.5v-15z",
        ...STROKE_BASE,
      },
    },
    {
      tag: "path",
      attrs: { d: "M7.5 12l1.5 1.5 3-3M7.5 16.5l1.5 1.5 3-3M14 12.5h2M14 17h2", ...STROKE_BASE },
    },
  ],
  design: [
    { tag: "rect", attrs: { x: "3", y: "3", width: "8", height: "8", rx: "2", ...DUOTONE_FILL } },
    { tag: "rect", attrs: { x: "13", y: "13", width: "8", height: "8", rx: "2", ...DUOTONE_FILL } },
    { tag: "rect", attrs: { x: "3", y: "3", width: "8", height: "8", rx: "2", ...STROKE_BASE } },
    { tag: "rect", attrs: { x: "13", y: "13", width: "8", height: "8", rx: "2", ...STROKE_BASE } },
    {
      tag: "path",
      attrs: { d: "M11 7h4a2 2 0 0 1 2 2v4M7 11v4a2 2 0 0 0 2 2h4", ...STROKE_BASE },
    },
  ],
  tasks: [
    { tag: "circle", attrs: { cx: "5", cy: "12", r: "2.5", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "19", cy: "6", r: "2.5", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "19", cy: "18", r: "2.5", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "5", cy: "12", r: "2.5", ...STROKE_BASE } },
    { tag: "circle", attrs: { cx: "19", cy: "6", r: "2.5", ...STROKE_BASE } },
    { tag: "circle", attrs: { cx: "19", cy: "18", r: "2.5", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M7.4 11l9.2-3.9M7.4 13l9.2 3.9", ...STROKE_BASE } },
  ],
  implement: [
    { tag: "rect", attrs: { x: "3", y: "4", width: "18", height: "16", rx: "3", ...DUOTONE_FILL } },
    { tag: "rect", attrs: { x: "3", y: "4", width: "18", height: "16", rx: "3", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M7.5 9l3.5 3-3.5 3M12.5 15h4", ...STROKE_BASE } },
  ],
  gateSensor: [
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "5", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "9", ...STROKE_BASE } },
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "5", ...STROKE_BASE } },
    {
      tag: "path",
      attrs: { d: "M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M10 12l1.5 1.5 3-3", ...STROKE_BASE },
    },
  ],
  gateHuman: [
    { tag: "circle", attrs: { cx: "9", cy: "7", r: "3", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "18", cy: "16", r: "3.5", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "9", cy: "7", r: "3", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M3 19a6 6 0 0 1 11.2-3", ...STROKE_BASE } },
    { tag: "circle", attrs: { cx: "18", cy: "16", r: "3.5", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M16.5 16l1 1 2-2", ...STROKE_BASE } },
  ],
  swarmWave: [
    {
      tag: "path",
      attrs: { d: "M2 12c3-4 6-4 9 0s6 4 9 0v3c-3 4-6 4-9 0s-6-4-9 0v-3z", ...DUOTONE_FILL },
    },
    {
      tag: "path",
      attrs: {
        d: "M2 7c3-3.5 6-3.5 9 0s6 3.5 9 0M2 12c3-3.5 6-3.5 9 0s6 3.5 9 0M2 17c3-3.5 6-3.5 9 0s6 3.5 9 0",
        ...STROKE_BASE,
      },
    },
  ],
  owaspShield: [
    {
      tag: "path",
      attrs: {
        d: "M12 3L4 6.5v5.8c0 5.2 3.4 10.1 8 11.2 4.6-1.1 8-6 8-11.2V6.5L12 3z",
        ...DUOTONE_FILL,
      },
    },
    {
      tag: "path",
      attrs: {
        d: "M12 3L4 6.5v5.8c0 5.2 3.4 10.1 8 11.2 4.6-1.1 8-6 8-11.2V6.5L12 3z",
        ...STROKE_BASE,
      },
    },
    { tag: "rect", attrs: { x: "9.5", y: "12", width: "5", height: "4", rx: "1", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M10.5 12V10a1.5 1.5 0 0 1 3 0v2", ...STROKE_BASE } },
  ],
  done: [
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "8.5", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "8.5", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M8.5 12.2l2.3 2.3 4.7-4.7", ...STROKE_BASE } },
  ],
  active: [
    { tag: "polygon", attrs: { points: "10,8.5 16,12 10,15.5", ...DUOTONE_FILL } },
    {
      tag: "circle",
      attrs: { cx: "12", cy: "12", r: "8.5", ...STROKE_BASE, "stroke-dasharray": "12 4" },
    },
    { tag: "polygon", attrs: { points: "10,8.5 16,12 10,15.5", ...STROKE_BASE } },
  ],
  pending: [
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "8.5", ...DUOTONE_FILL } },
    {
      tag: "circle",
      attrs: { cx: "12", cy: "12", r: "8.5", ...STROKE_BASE, "stroke-dasharray": "3.5 3.5" },
    },
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "1.6", fill: "currentColor", stroke: "none" } },
  ],
  optional: [
    { tag: "polygon", attrs: { points: "12,3.5 20.5,12 12,20.5 3.5,12", ...DUOTONE_FILL } },
    { tag: "polygon", attrs: { points: "12,3.5 20.5,12 12,20.5 3.5,12", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M9.5 12h5", ...STROKE_BASE } },
  ],
  warn: [
    {
      tag: "path",
      attrs: {
        d: "M10.3 3.8a2 2 0 0 1 3.4 0l8.1 14.2A2 2 0 0 1 20.1 21H3.9a2 2 0 0 1-1.7-3L10.3 3.8z",
        ...DUOTONE_FILL,
      },
    },
    {
      tag: "path",
      attrs: {
        d: "M10.3 3.8a2 2 0 0 1 3.4 0l8.1 14.2A2 2 0 0 1 20.1 21H3.9a2 2 0 0 1-1.7-3L10.3 3.8z",
        ...STROKE_BASE,
      },
    },
    { tag: "path", attrs: { d: "M12 9v4M12 16.8v.2", ...STROKE_BASE } },
  ],
  danger: [
    {
      tag: "polygon",
      attrs: {
        points: "7.8,3.5 16.2,3.5 20.5,7.8 20.5,16.2 16.2,20.5 7.8,20.5 3.5,16.2 3.5,7.8",
        ...DUOTONE_FILL,
      },
    },
    {
      tag: "polygon",
      attrs: {
        points: "7.8,3.5 16.2,3.5 20.5,7.8 20.5,16.2 16.2,20.5 7.8,20.5 3.5,16.2 3.5,7.8",
        ...STROKE_BASE,
      },
    },
    { tag: "path", attrs: { d: "M9.5 9.5l5 5M14.5 9.5l-5 5", ...STROKE_BASE } },
  ],
  antiloop: [
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "8", ...DUOTONE_FILL } },
    { tag: "path", attrs: { d: "M20 12A8 8 0 1 1 12 4c2.4 0 4.6 1.1 6.1 2.8", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M18.5 3v4H14.5M7 7l10 10", ...STROKE_BASE } },
  ],
  file: [
    {
      tag: "path",
      attrs: {
        d: "M5 4.5A1.5 1.5 0 0 1 6.5 3H14l5 5v11.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19.5v-15z",
        ...DUOTONE_FILL,
      },
    },
    {
      tag: "path",
      attrs: {
        d: "M14 3v5h5M5 4.5A1.5 1.5 0 0 1 6.5 3H14l5 5v11.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19.5v-15z",
        ...STROKE_BASE,
      },
    },
    { tag: "path", attrs: { d: "M9 13h6M9 17h4", ...STROKE_BASE } },
  ],
  refresh: [
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "7", ...DUOTONE_FILL } },
    { tag: "path", attrs: { d: "M20 12A8 8 0 0 1 6.3 17.7M4 12A8 8 0 0 1 17.7 6.3", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M18 2.5v4h-4M6 21.5v-4h4", ...STROKE_BASE } },
  ],
  copy: [
    { tag: "rect", attrs: { x: "4", y: "8", width: "11", height: "12", rx: "2", ...DUOTONE_FILL } },
    { tag: "rect", attrs: { x: "4", y: "8", width: "11", height: "12", rx: "2", ...STROKE_BASE } },
    {
      tag: "path",
      attrs: { d: "M8 4.5A1.5 1.5 0 0 1 9.5 3h7A1.5 1.5 0 0 1 18 4.5V14a1.5 1.5 0 0 1-1.5 1.5H16", ...STROKE_BASE },
    },
  ],
  focus: [
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "3", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "3", ...STROKE_BASE } },
    {
      tag: "path",
      attrs: { d: "M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3", ...STROKE_BASE },
    },
  ],
  outOfScope: [
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "8.5", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "8.5", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M6 6l12 12", ...STROKE_BASE } },
  ],
  recall: [
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "8.5", ...DUOTONE_FILL } },
    { tag: "circle", attrs: { cx: "12", cy: "12", r: "8.5", ...STROKE_BASE } },
    { tag: "path", attrs: { d: "M12 7.5V12l3 2M4.5 12a7.5 7.5 0 0 1 1.5-4.5L4 6", ...STROKE_BASE } },
  ],
};

function appendShapes<TNode, TEl extends SvgElementLike<TNode> & TNode>(
  doc: SvgDocumentLike<TNode, TEl>,
  target: TEl,
  name: IconName,
): void {
  const shapes = ICON_SHAPES[name];
  for (const shape of shapes) {
    const node = doc.createElementNS(SVG_NS, shape.tag);
    for (const [k, v] of Object.entries(shape.attrs)) {
      node.setAttribute(k, v);
    }
    target.appendChild(node);
  }
}

/** Estilo A · Duotone Linear inline SVG (construção estrita via doc.createElementNS) */
export function createIcon<TNode, TEl extends SvgElementLike<TNode> & TNode>(
  doc: SvgDocumentLike<TNode, TEl>,
  name: IconName,
  size = 15,
  extraClass = "",
): TEl {
  const svg = doc.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("class", extraClass ? `sb-ico ${extraClass}` : "sb-ico");
  svg.setAttribute("aria-hidden", "true");
  appendShapes(doc, svg, name);
  return svg;
}

/** Estilo C · Micro-Emblema Tátil em cápsula com micro-luz superior (macro-seções & Hero) */
export function createEmblem<TNode, TEl extends SvgElementLike<TNode> & TNode>(
  doc: SvgDocumentLike<TNode, TEl>,
  name: IconName,
  tone: EmblemTone = "neutral",
  size: "sm" | "md" = "md",
): TEl {
  const box = doc.createElement("span");
  box.setAttribute("class", `sb-emblem sb-emblem-${tone} sb-emblem-${size}`);
  box.setAttribute("aria-hidden", "true");
  box.appendChild(createIcon(doc, name, size === "sm" ? 14 : 17));
  return box;
}

/** Renderiza o ícone vetorial dentro de um grupo SVG (usado nos nós do DAG em dag.ts) */
export function createSvgIconGroup<TNode, TEl extends SvgElementLike<TNode> & TNode>(
  doc: SvgDocumentLike<TNode, TEl>,
  name: IconName,
  x: number,
  y: number,
  scale = 0.56,
  className = "dag-node-ico",
): TEl {
  const g = doc.createElementNS(SVG_NS, "g");
  g.setAttribute("transform", `translate(${x}, ${y}) scale(${scale})`);
  g.setAttribute("class", className);
  g.setAttribute("aria-hidden", "true");
  appendShapes(doc, g, name);
  return g;
}
