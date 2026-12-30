import type { RiskTier, SpecStateV1, SpecTask } from "../types.ts";
import {
  createEmblem,
  createIcon,
  type EmblemTone,
  type IconName,
  type SvgDocumentLike,
} from "./icons.ts";
import type { DomDocumentLike, DomElementLike, RenderActions } from "./types.ts";

const EARS_HIGHLIGHT_RE = /\b(QUANDO|SE|ENTÃO|ENQUANTO|ONDE|DEVEM?|SHALL)\b/g;

export function asSvgDoc<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
): SvgDocumentLike<TNode, TEl> {
  if (typeof doc.createElementNS === "function") {
    return doc as SvgDocumentLike<TNode, TEl>;
  }
  return {
    createElement: (tag: string) => doc.createElement(tag),
    createElementNS: (_ns: string, tag: string) => doc.createElement(tag),
  };
}

export function el<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  tag: string,
  className?: string,
  text?: string,
): TEl {
  const node = doc.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function appendText<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  parent: TEl,
  text: string,
): void {
  if (typeof doc.createTextNode === "function") {
    parent.appendChild(doc.createTextNode(text));
  } else {
    parent.appendChild(el(doc, "span", undefined, text));
  }
}

export function makeButton<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  label: string,
  action: string,
  onClick?: () => unknown,
  options: { disabled?: boolean; className?: string; stopPropagation?: boolean } = {},
): TEl {
  const { disabled = false, className = "sb-btn", stopPropagation = false } = options;
  const btn = el(doc, "button", className, label);
  btn.type = "button";
  btn.disabled = disabled;
  btn.setAttribute("data-action", action);
  if (disabled) {
    btn.setAttribute("aria-disabled", "true");
  }
  if (onClick) {
    btn.addEventListener("click", (ev) => {
      if (stopPropagation && typeof ev.stopPropagation === "function") {
        ev.stopPropagation();
      }
      void onClick();
    });
  }
  return btn;
}

export function renderDot<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  variant: "ok" | "info" | "warn" | "danger" | "muted",
  live = false,
): TEl {
  const cls = [
    "status-dot",
    variant === "muted" ? "" : `status-dot-${variant}`,
    live ? (variant === "ok" ? "status-dot-live-ok" : "status-dot-live") : "",
  ]
    .filter(Boolean)
    .join(" ");
  const dot = el(doc, "span", cls);
  dot.setAttribute("aria-hidden", "true");
  return dot;
}

export function renderBadge<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  variant: "ok" | "info" | "warn" | "danger" | "muted" | "optional",
  text: string,
  icon?: IconName,
): TEl {
  const badge = el(doc, "span", `badge badge-${variant}`);
  if (icon) badge.appendChild(createIcon(asSvgDoc(doc), icon, 12));
  badge.appendChild(el(doc, "span", undefined, text));
  return badge;
}

export function renderSectionHeading<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  title: string,
  emblemIcon?: IconName,
  emblemTone: EmblemTone = "neutral",
  rightNode?: TEl,
): TEl {
  const head = el(doc, "div", "section-heading");
  const grp = el(doc, "div", "section-title-group");
  if (emblemIcon) grp.appendChild(createEmblem(asSvgDoc(doc), emblemIcon, emblemTone, "sm"));
  grp.appendChild(el(doc, "h3", "section-label", title));
  head.appendChild(grp);
  if (rightNode) head.appendChild(rightNode);
  return head;
}

export function phaseIconName(phase: string): IconName {
  if (phase === "Specify") return "specify";
  if (phase === "Design") return "design";
  if (phase === "Tasks") return "tasks";
  return "implement";
}

export function taskStatusBadge<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  task: SpecTask,
): TEl {
  if (task.status === "done") return renderBadge(doc, "ok", "done", "done");
  if (task.status === "in_progress") return renderBadge(doc, "info", "in_progress", "active");
  if (task.optional) return renderBadge(doc, "optional", "todo (opcional)", "optional");
  return renderBadge(doc, "muted", "todo", "pending");
}

export function buildHighlightedEarsParagraph<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  text: string,
): TEl {
  const span = el(doc, "span");
  const re = new RegExp(EARS_HIGHLIGHT_RE.source, "g");
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = re.exec(text)) !== null) {
    if (match.index > lastIndex) {
      appendText(doc, span, text.slice(lastIndex, match.index));
    }
    span.appendChild(el(doc, "span", "ears-kw", match[0]));
    lastIndex = match.index + match[0].length;
  }
  if (lastIndex < text.length) {
    appendText(doc, span, text.slice(lastIndex));
  }
  return span;
}

export function renderWaitingHumanBanner<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  s: SpecStateV1,
  actions: RenderActions,
): TEl {
  const banner = el(doc, "section", "sb-waiting-human-banner");
  banner.setAttribute("data-banner", "waiting-human");
  banner.setAttribute("role", "status");

  const left = el(doc, "div", "hero-header-row");
  left.appendChild(createEmblem(asSvgDoc(doc), "gateHuman", "warn", "sm"));
  const body = el(doc, "div", "hero-body-col");
  body.appendChild(el(doc, "div", "task-title", "WAITING_HUMAN — Aguardando Ação Humana"));
  const waveText = s.waitingHuman.blockingWave
    ? `Fatia/Wave bloqueada: ${s.waitingHuman.blockingWave}`
    : "Tarefa humana obrigatória pendente";
  body.appendChild(el(doc, "div", "muted small", waveText));

  const list = el(doc, "div", "sb-waiting-human-list");
  for (const tid of s.waitingHuman.pendingTaskIds) {
    const chip = makeButton(
      doc,
      `Tarefa ${tid}`,
      "jump-to-task",
      () => {
        actions.onSelectTask?.(tid);
        actions.onSwitchTab?.("tasks");
      },
      { className: "dep-jump-chip" },
    );
    chip.setAttribute("data-task-id", tid);
    list.appendChild(chip);
  }
  body.appendChild(list);
  left.appendChild(body);
  banner.appendChild(left);
  return banner;
}

export function renderRiskTierBadge<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  riskTier: RiskTier,
): TEl {
  const isHotl = riskTier.tier === "TIER_1_HOTL";
  const badge = el(
    doc,
    "span",
    `sb-risk-tier-badge ${isHotl ? "sb-risk-tier-hotl" : "sb-risk-tier-hitl"}`,
  );
  badge.appendChild(createIcon(asSvgDoc(doc), isHotl ? "gateSensor" : "gateHuman", 12));
  badge.appendChild(el(doc, "span", undefined, riskTier.tier));
  return badge;
}

export function formatUiWorkspaceLine(
  workspaceRoot: string,
  git?: SpecStateV1["workspaceGit"],
): string {
  if (!git) {
    return `Workspace: ${workspaceRoot}`;
  }
  if (git.detached) {
    return git.commit
      ? `Workspace: ${workspaceRoot} (HEAD destacado @ ${git.commit})`
      : `Workspace: ${workspaceRoot} (HEAD destacado)`;
  }
  if (git.branch) {
    return git.commit
      ? `Workspace: ${workspaceRoot} (branch: ${git.branch} @ ${git.commit})`
      : `Workspace: ${workspaceRoot} (branch: ${git.branch})`;
  }
  return `Workspace: ${workspaceRoot}`;
}
