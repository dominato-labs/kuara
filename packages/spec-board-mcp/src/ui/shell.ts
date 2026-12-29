import { z } from "zod";
import {
  SpecStateV1Schema,
  type CrossRepo,
  type RiskTier,
  type SpecGate,
  type SpecStateV1,
  type SpecTask,
} from "../types.ts";
import { renderDagSvg, type DagElementLike, type DagEventLike } from "./dag.ts";
import {
  createEmblem,
  createIcon,
  type EmblemTone,
  type IconName,
  type SvgDocumentLike,
} from "./icons.ts";

z.config({ jitless: true });

export type TabId = "overview" | "tasks" | "specs" | "progress";
export type SpecsSubTab = "requirements" | "decisions" | "threats" | "outOfScope" | "crossRepo";
export type TaskFilter = "all" | "active" | "mandatory" | "optional" | "human";
export type MobileTaskView = "list" | "dag";

export interface SpecBoardUiState {
  activeTab: TabId;
  activeSubTab: SpecsSubTab;
  taskFilter: TaskFilter;
  mobileTaskView: MobileTaskView;
  selectedTaskId: string | null;
  expandedReqKey: string | null;
  pollCount: number;
  autoPollEnabled: boolean;
  pollInFlight: boolean;
  lastSignature: string;
  copiedTaskId: string | null;
  statusMessage: string;
  diagLogs: string[];
}

export interface KeydownEventLike {
  key?: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
  target?: { tagName?: string } | null;
}

export interface ClipboardLike {
  writeText?: (text: string) => Promise<void>;
}

export interface DomElementLike<TNode = unknown> extends DagElementLike<TNode> {
  tagName: string;
  id: string;
  className: string;
  textContent: string | null;
  disabled?: boolean;
  value?: string;
  type?: string;
  title?: string;
  placeholder?: string;
  selected?: boolean;
  open?: boolean;
  style?: { width?: string; marginTop?: string };
  clientWidth?: number;
  setAttribute(name: string, value: string): void;
  getAttribute?(name: string): string | null;
  appendChild(node: TNode): unknown;
  replaceChildren(...nodes: TNode[]): void;
  addEventListener(type: string, listener: (event: DagEventLike & Record<string, unknown>) => void): void;
}

export interface DomDocumentLike<
  TNode = unknown,
  TEl extends DomElementLike<TNode> & TNode = DomElementLike<TNode> & TNode,
> {
  createElement(tagName: string): TEl;
  createElementNS?: (namespaceURI: string, qualifiedName: string) => TEl;
  createTextNode?: (data: string) => TNode;
  getElementById?: (id: string) => TEl | null;
  activeElement?: { tagName?: string } | null;
}

export interface SpecBoardBridge {
  getHostCapabilities?: () =>
    | {
        serverTools?: unknown;
        message?: unknown;
        updateModelContext?: unknown;
      }
    | undefined;
  callServerTool: (params: { name: string; arguments?: Record<string, unknown> }) => Promise<unknown>;
  updateModelContext: (params: {
    content: Array<{ type: "text"; text: string; _meta?: Record<string, unknown> }>;
  }) => Promise<unknown>;
  sendMessage: (params: {
    role: "user";
    content: Array<{ type: "text"; text: string }>;
  }) => Promise<{ isError?: boolean }>;
  request: <T>(
    req: { method: string; params?: Record<string, unknown> },
    schema: z.ZodType<T>,
  ) => Promise<T>;
}

export type SpecValidationResult =
  | { ok: true; state: SpecStateV1 }
  | { ok: false; error: string };

export interface NormalizedSyncParticipant {
  key: string;
  repo: string;
  branch: string;
  role: string;
  status: string;
  verifyPassed: boolean;
  reviewVerdict: string;
  targetContractDigest: string | null;
  touchedEdges: string[];
}

export interface NormalizedSyncLedger {
  active: boolean;
  isStructuredLedger: boolean;
  mode: string;
  globalStatus: string;
  parityValid: boolean;
  expectedContractDigest: string | null;
  participants: NormalizedSyncParticipant[];
  rawJson: string | null;
}

export interface RenderActions {
  statusMessage?: string;
  hostCapabilities?: unknown;
  onRefresh?: () => unknown;
  onSelectFeature?: (feature: string) => unknown;
  onFocusFeature?: () => unknown;
  onFocusGate?: (gateId: number) => unknown;
  onApproveGate?: (gateId: number) => unknown;
  onAttachValidationErrors?: () => unknown;
  onToggleAuxPane?: (uri?: string) => unknown;
  onSwitchTab?: (tab: TabId, subTab?: SpecsSubTab) => unknown;
  onSetTaskFilter?: (filter: TaskFilter) => unknown;
  onSelectTask?: (taskId: string | null) => unknown;
  onToggleReqPreview?: (key: string) => unknown;
  onCopyDemo?: (taskId: string) => unknown;
  onFocusTask?: (taskId: string) => unknown;
  onToggleAutoPoll?: () => unknown;
  onSetMobileTaskView?: (view: MobileTaskView) => unknown;
}

export interface RenderResult<
  TNode = unknown,
  TEl extends DomElementLike<TNode> & TNode = DomElementLike<TNode> & TNode,
> {
  valid: boolean;
  gateApproveButtons: Map<number, TEl>;
  featureSelector?: TEl;
  pollCountEl?: TEl;
  diagLogsEl?: TEl;
}

export interface SpecBoardController {
  getState: () => SpecStateV1 | null;
  getUiState: () => SpecBoardUiState;
  setState: (payload: unknown) => boolean;
  setResult: (result: unknown) => boolean;
  refresh: (feature?: string) => Promise<boolean>;
  pollTick: () => Promise<boolean>;
  selectFeature: (feature: string) => Promise<boolean>;
  focusFeature: () => Promise<{ ok: boolean; reason?: string }>;
  focusGate: (gateId: number) => Promise<{ ok: boolean; reason?: string }>;
  attachValidationErrors: () => Promise<{ ok: boolean; reason?: string }>;
  toggleAuxPane: (uri?: string) => Promise<{ ok: boolean; fallback: boolean }>;
  approveGate: (gateId: number) => Promise<{ sent: boolean; blocked: boolean; reason?: string }>;
  setTab: (tab: TabId, subTab?: SpecsSubTab) => void;
  setTaskFilter: (filter: TaskFilter) => void;
  selectTask: (taskId: string | null) => void;
  copyDemo: (taskId: string) => Promise<{ ok: boolean; reason?: string }>;
  handleKeydown: (ev: KeydownEventLike) => void;
  setAutoPoll: (enabled: boolean) => void;
  destroy: () => void;
}

const AuxPaneResultSchema = z.object({ isError: z.boolean().optional() }).passthrough();
const EARS_HIGHLIGHT_RE = /\b(QUANDO|SE|ENTÃO|ENQUANTO|ONDE|DEVEM?|SHALL)\b/g;

export function validateSpecState(payload: unknown): SpecValidationResult {
  if (!payload || typeof payload !== "object") {
    return { ok: false, error: "Payload spec-state.v1 inválido." };
  }
  const parsed = SpecStateV1Schema.safeParse(payload);
  if (!parsed.success) {
    return { ok: false, error: "Payload spec-state.v1 inválido." };
  }
  return { ok: true, state: parsed.data };
}

export function parseToolResultState(result: unknown): SpecValidationResult {
  if (!result || typeof result !== "object") {
    return { ok: false, error: "Payload spec-state.v1 inválido." };
  }
  const obj = result as {
    isError?: unknown;
    structuredContent?: unknown;
    content?: Array<{ type?: unknown; text?: unknown }>;
  };
  if (obj.isError === true && Array.isArray(obj.content)) {
    const errText = obj.content
      .filter((b) => b && b.type === "text" && typeof b.text === "string" && b.text.trim().length > 0)
      .map((b) => String(b.text).trim())
      .join("\n");
    if (errText) {
      return { ok: false, error: errText };
    }
  }
  if (obj.structuredContent !== undefined) {
    return validateSpecState(obj.structuredContent);
  }
  if (Array.isArray(obj.content)) {
    for (const block of obj.content) {
      if (block && block.type === "text" && typeof block.text === "string") {
        try {
          const parsedJson: unknown = JSON.parse(block.text);
          const validated = validateSpecState(parsedJson);
          if (validated.ok) return validated;
        } catch {
          // Ignore non-JSON summary text blocks.
        }
      }
    }
  }
  return { ok: false, error: "Payload spec-state.v1 inválido." };
}

export function snapshotSignature(state: SpecStateV1): string {
  const { pollCount: _p, serverTimeIso: _t, ...rest } = state as SpecStateV1 & {
    pollCount?: unknown;
    serverTimeIso?: unknown;
  };
  return JSON.stringify(rest);
}

function asOptionalString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function asString(value: unknown, fallback: string): string {
  return typeof value === "string" && value.length > 0 ? value : fallback;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function normalizeParticipant(key: string, raw: Record<string, unknown>): NormalizedSyncParticipant {
  return {
    key: asString(raw.key, key),
    repo: asString(raw.repo, key),
    branch: asString(raw.branch, "n/a"),
    role: asString(raw.role, "consumer"),
    status: asString(raw.status, "PENDING"),
    verifyPassed: Boolean(raw.verify_passed ?? raw.verifyPassed ?? false),
    reviewVerdict: asString(raw.review_verdict ?? raw.reviewVerdict, "N/A"),
    targetContractDigest: asOptionalString(
      raw.target_contract_digest ?? raw.targetContractDigest,
    ),
    touchedEdges: asStringArray(raw.touched_edges ?? raw.touchedEdges),
  };
}

export function normalizeSyncLedger(sync: Record<string, unknown> | null): NormalizedSyncLedger {
  if (!sync || typeof sync !== "object") {
    return {
      active: false,
      isStructuredLedger: false,
      mode: "none",
      globalStatus: "n/a",
      parityValid: true,
      expectedContractDigest: null,
      participants: [],
      rawJson: null,
    };
  }

  const rawParticipants = sync.participants;
  const hasLedgerMarkers =
    rawParticipants !== undefined ||
    "correlation_id" in sync ||
    "global_status" in sync ||
    "globalStatus" in sync ||
    "expected_contract_digest" in sync ||
    "expectedContractDigest" in sync;

  if (!hasLedgerMarkers) {
    return {
      active: true,
      isStructuredLedger: false,
      mode: asString(sync.mode ?? sync.provider, "custom"),
      globalStatus: asString(sync.status, "active"),
      parityValid: true,
      expectedContractDigest: null,
      participants: [],
      rawJson: JSON.stringify(sync),
    };
  }

  const participants: NormalizedSyncParticipant[] = [];
  if (Array.isArray(rawParticipants)) {
    rawParticipants.forEach((entry, idx) => {
      if (entry && typeof entry === "object") {
        const rec = entry as Record<string, unknown>;
        const key = asString(rec.key ?? rec.repo, `p-${idx + 1}`);
        participants.push(normalizeParticipant(key, rec));
      }
    });
  } else if (rawParticipants && typeof rawParticipants === "object") {
    for (const [k, v] of Object.entries(rawParticipants as Record<string, unknown>)) {
      if (v && typeof v === "object") {
        participants.push(normalizeParticipant(k, v as Record<string, unknown>));
      }
    }
  }

  return {
    active: true,
    isStructuredLedger: true,
    mode: asString(sync.mode, "cross-repo"),
    globalStatus: asString(sync.global_status ?? sync.globalStatus, "ACTIVE"),
    parityValid: Boolean(sync.parity_valid ?? sync.parityValid ?? true),
    expectedContractDigest: asOptionalString(
      sync.expected_contract_digest ?? sync.expectedContractDigest,
    ),
    participants,
    rawJson: JSON.stringify(sync),
  };
}

function asSvgDoc<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function el<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function appendText<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function makeButton<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function renderDot<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function renderBadge<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function renderSectionHeading<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function phaseIconName(phase: string): IconName {
  if (phase === "Specify") return "specify";
  if (phase === "Design") return "design";
  if (phase === "Tasks") return "tasks";
  return "implement";
}

function taskStatusBadge<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  task: SpecTask,
): TEl {
  if (task.status === "done") return renderBadge(doc, "ok", "done", "done");
  if (task.status === "in_progress") return renderBadge(doc, "info", "in_progress", "active");
  if (task.optional) return renderBadge(doc, "optional", "todo (opcional)", "optional");
  return renderBadge(doc, "muted", "todo", "pending");
}

function buildHighlightedEarsParagraph<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function renderWaitingHumanBanner<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function renderRiskTierBadge<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

function renderStickyHeader<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  s: SpecStateV1,
  ui: SpecBoardUiState,
  syncNorm: NormalizedSyncLedger,
  actions: RenderActions,
): { header: TEl; featureSelector: TEl; pollCountEl: TEl } {
  const sDoc = asSvgDoc(doc);
  const header = el(doc, "header", "sticky-header");

  const bar = el(doc, "div", "header-bar");
  const left = el(doc, "div", "header-left");

  const brand = el(doc, "span", "brand-mark");
  brand.appendChild(createEmblem(sDoc, "brand", "info", "sm"));
  brand.appendChild(el(doc, "span", undefined, "Spec Board"));
  left.appendChild(brand);
  left.appendChild(el(doc, "span", "header-sep", "/"));

  const featureSelector = el(doc, "select", "feature-select");
  featureSelector.setAttribute("aria-label", "Feature ativa");
  featureSelector.setAttribute("data-testid", "feature-selector");

  const featuresList = s.availableFeatures.includes(s.feature)
    ? s.availableFeatures
    : [s.feature, ...s.availableFeatures];
  for (const feat of featuresList) {
    const opt = el(doc, "option", undefined, feat);
    opt.value = feat;
    opt.setAttribute("value", feat);
    if (feat === s.feature) opt.selected = true;
    featureSelector.appendChild(opt);
  }
  featureSelector.value = s.feature;
  featureSelector.addEventListener("change", (ev) => {
    const target = ev && typeof ev === "object" && "target" in ev ? (ev.target as { value?: string }) : null;
    const nextFeature = target?.value;
    if (nextFeature) {
      void actions.onSelectFeature?.(nextFeature);
    }
  });
  left.appendChild(featureSelector);

  const valBtn = el(
    doc,
    "button",
    `badge badge-clickable ${s.validatorPassed ? "badge-ok" : "badge-danger"}`,
  );
  valBtn.type = "button";
  valBtn.title = "Ir para diagnóstico em Overview";
  valBtn.appendChild(createIcon(sDoc, s.validatorPassed ? "gateSensor" : "danger", 13));
  valBtn.appendChild(
    el(
      doc,
      "span",
      undefined,
      s.validatorPassed ? "SPEC VALID" : `SPEC INVALID (${s.validationErrors.length} erro(s))`,
    ),
  );
  valBtn.addEventListener("click", () => actions.onSwitchTab?.("overview"));
  left.appendChild(valBtn);

  if (s.riskTier !== null) {
    left.appendChild(renderRiskTierBadge(doc, s.riskTier));
  }
  bar.appendChild(left);

  const right = el(doc, "div", "header-right");
  const fileLinks = el(doc, "div", "file-links");
  const fileItems: Array<{ label: string; meta: SpecStateV1["files"]["req"] }> = [
    { label: "req", meta: s.files.req },
    { label: "des", meta: s.files.des },
    { label: "tsk", meta: s.files.tsk },
    { label: "prog", meta: s.files.prog },
  ];
  fileItems.forEach((entry, idx) => {
    const btn = makeButton(
      doc,
      "",
      "open-aux-file",
      () => actions.onToggleAuxPane?.(entry.meta.uri),
      {
        disabled: !entry.meta.exists,
        className: `file-link ${entry.meta.exists ? "" : "file-link-missing"}`,
      },
    );
    btn.setAttribute("data-file-uri", entry.meta.uri);
    btn.title = entry.meta.exists ? `Abrir ${entry.meta.filename}` : `${entry.meta.filename} ausente`;
    btn.appendChild(createIcon(sDoc, "file", 12));
    btn.appendChild(el(doc, "span", undefined, entry.label));
    fileLinks.appendChild(btn);

    if (idx < fileItems.length - 1) {
      const sep = el(doc, "span", "file-dot-sep", "·");
      sep.setAttribute("aria-hidden", "true");
      fileLinks.appendChild(sep);
    }
  });
  right.appendChild(fileLinks);

  const controls = el(doc, "div", "header-controls");
  const btnFocus = makeButton(doc, "", "focus-feature", actions.onFocusFeature, {
    className: "btn-icon",
  });
  btnFocus.title = "Focar feature no contexto";
  btnFocus.setAttribute("aria-label", "Focar feature no contexto");
  btnFocus.appendChild(createIcon(sDoc, "focus", 13));
  controls.appendChild(btnFocus);

  const btnPoll = makeButton(
    doc,
    "",
    "toggle-autopoll",
    () => actions.onToggleAutoPoll?.(),
    { className: `btn-poll ${ui.autoPollEnabled ? "btn-poll-on" : ""}` },
  );
  btnPoll.title = "Alternar auto-poll 2000ms (0 tokens)";
  btnPoll.appendChild(renderDot(doc, ui.autoPollEnabled ? "ok" : "muted", ui.autoPollEnabled));
  btnPoll.appendChild(el(doc, "span", "mono", ui.autoPollEnabled ? "2s ON" : "2s"));
  controls.appendChild(btnPoll);

  const btnRefresh = makeButton(doc, "", "refresh", actions.onRefresh, { className: "btn-icon" });
  btnRefresh.title = "Atualizar snapshot agora";
  btnRefresh.setAttribute("aria-label", "Atualizar snapshot agora");
  btnRefresh.appendChild(createIcon(sDoc, "refresh", 13));
  controls.appendChild(btnRefresh);

  const pollCountEl = el(doc, "span", "poll-counter", `#${ui.pollCount}`);
  pollCountEl.id = "sb-poll-count";
  controls.appendChild(pollCountEl);

  right.appendChild(controls);
  bar.appendChild(right);
  header.appendChild(bar);

  // Connected 4-Phase Mission Rail
  const railWrap = el(doc, "div", "phase-rail-wrap");
  const rail = el(doc, "div", "phase-rail");
  rail.setAttribute("aria-label", "Progresso das 4 fases da spec");

  s.gates.forEach((gate, idx) => {
    const isDone = gate.sensor === "pass" && gate.human === "approved";
    const isFail = gate.sensor === "fail";
    const isActive =
      !isDone && !isFail && (gate.phase === s.phase || (s.phase === "Review" && gate.id === 4));
    const cls = isFail
      ? "rail-step rail-step-fail"
      : isDone
        ? "rail-step rail-step-done"
        : isActive
          ? "rail-step rail-step-active"
          : "rail-step";
    const stIcon: IconName = isFail ? "danger" : isDone ? "done" : isActive ? "active" : "pending";

    const step = el(doc, "span", cls);
    step.appendChild(createIcon(sDoc, phaseIconName(gate.phase), 13));
    step.appendChild(el(doc, "span", undefined, gate.phase));
    step.appendChild(createIcon(sDoc, stIcon, 12));
    rail.appendChild(step);

    if (idx < s.gates.length - 1) {
      const conn = el(doc, "span", `rail-connector ${isDone ? "rail-connector-done" : ""}`);
      conn.setAttribute("aria-hidden", "true");
      rail.appendChild(conn);
    }
  });
  railWrap.appendChild(rail);

  const mandatory = s.tasks.filter((t) => !t.optional);
  const doneMandatory = mandatory.filter((t) => t.status === "done").length;
  const pct = mandatory.length > 0 ? Math.round((doneMandatory / mandatory.length) * 100) : 0;
  const track = el(doc, "div", "progress-track");
  track.setAttribute("role", "progressbar");
  track.setAttribute("aria-valuenow", String(pct));
  track.setAttribute("aria-valuemin", "0");
  track.setAttribute("aria-valuemax", "100");
  const fill = el(doc, "div", "progress-fill");
  if (fill.style) fill.style.width = `${pct}%`;
  track.appendChild(fill);
  railWrap.appendChild(track);
  header.appendChild(railWrap);

  // 4 Tabs
  const tabBar = el(doc, "nav", "tab-bar");
  tabBar.setAttribute("role", "tablist");
  tabBar.setAttribute("aria-label", "Abas do Spec Board");

  const tabs: Array<{ id: TabId; label: string; icon: IconName; count?: string; liveDot?: boolean }> = [
    { id: "overview", label: "Overview", icon: "brand" },
    { id: "tasks", label: "Tasks & DAG", icon: "tasks", count: `${doneMandatory}/${mandatory.length}` },
    { id: "specs", label: "Specs & Rastreio", icon: "specify" },
    { id: "progress", label: "Progresso & Ondas", icon: "swarmWave", liveDot: syncNorm.active },
  ];

  for (const t of tabs) {
    const isSel = ui.activeTab === t.id;
    const btn = el(doc, "button", `tab-btn ${isSel ? "tab-active" : ""}`);
    btn.type = "button";
    btn.setAttribute("role", "tab");
    btn.setAttribute("data-tab-id", t.id);
    btn.setAttribute("aria-selected", isSel ? "true" : "false");
    btn.appendChild(createIcon(sDoc, t.icon, 14));
    btn.appendChild(el(doc, "span", undefined, t.label));
    if (t.count) btn.appendChild(el(doc, "span", "tab-count", t.count));
    if (t.liveDot) btn.appendChild(renderDot(doc, "info", true));
    btn.addEventListener("click", () => actions.onSwitchTab?.(t.id));
    tabBar.appendChild(btn);
  }
  header.appendChild(tabBar);

  if (s.workspaceRoot) {
    const wsEl = el(
      doc,
      "p",
      "sb-status muted small mono",
      formatUiWorkspaceLine(s.workspaceRoot, s.workspaceGit),
    );
    wsEl.setAttribute("data-testid", "workspace-root");
    wsEl.title = s.workspaceRoot;
    header.appendChild(wsEl);
  }

  if (s.worktreeDivergence && s.worktreeDivergence.length > 0) {
    const details = s.worktreeDivergence
      .map(
        (d) =>
          `${d.workspaceRoot} (${d.detached ? "HEAD destacado" : (d.branch ?? "sem branch")}; arquivos: ${d.differingFiles.join(", ")})`,
      )
      .join(" | ");
    const warnEl = el(
      doc,
      "p",
      "sb-divergence-warn small",
      `Aviso de divergência entre worktrees: feature "${s.feature}" difere em ${s.worktreeDivergence.length} worktree(s): ${details}`,
    );
    warnEl.setAttribute("data-testid", "worktree-divergence-warning");
    warnEl.setAttribute("role", "status");
    header.appendChild(warnEl);
  }

  if (actions.statusMessage) {
    const status = el(doc, "p", "sb-status muted small", actions.statusMessage);
    status.setAttribute("role", "status");
    header.appendChild(status);
  }

  return { header, featureSelector, pollCountEl };
}

function renderHeroDecision<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  s: SpecStateV1,
  actions: RenderActions,
): TEl {
  const sDoc = asSvgDoc(doc);

  // Estado A: Validator RED -> D2 (updateModelContext, zero sendMessage)
  if (!s.validatorPassed) {
    const block = el(doc, "section", "hero-block hero-block-danger");
    const rowTop = el(doc, "div", "hero-header-row");
    rowTop.appendChild(createEmblem(sDoc, "danger", "danger", "md"));
    const col = el(doc, "div", "hero-body-col");
    col.appendChild(el(doc, "div", "hero-kicker", `Trava Determinística Bloqueada · Fase ${s.phase}`));
    col.appendChild(
      el(doc, "h2", "hero-title", `validate_spec.py encontrou ${s.validationErrors.length} erro(s)`),
    );
    col.appendChild(
      el(doc, "p", "muted", "Aprovação humana bloqueada até o sensor retornar para SPEC VALID."),
    );
    rowTop.appendChild(col);
    block.appendChild(rowTop);

    const list = el(doc, "ul", "err-list");
    for (const err of s.validationErrors) {
      const loc = err.line !== null ? `${err.file}:${err.line}` : err.file;
      list.appendChild(el(doc, "li", "err-item", `${loc} — ${err.message}`));
    }
    block.appendChild(list);

    const row = el(doc, "div", "btn-row");
    const btnBlocked = makeButton(doc, "Aprovar Gate (bloqueado)", "hero-approve-blocked", undefined, {
      disabled: true,
      className: "btn-ok",
    });
    row.appendChild(btnBlocked);

    const btnAttach = makeButton(
      doc,
      "Anexar erros ao contexto",
      "attach-validation-errors",
      actions.onAttachValidationErrors,
      { className: "btn-secondary" },
    );
    row.appendChild(btnAttach);
    block.appendChild(row);
    return block;
  }

  // NotStarted
  if (s.phase === "NotStarted") {
    const block = el(doc, "section", "hero-block");
    const rowTop = el(doc, "div", "hero-header-row");
    rowTop.appendChild(createEmblem(sDoc, "brand", "neutral", "md"));
    const col = el(doc, "div", "hero-body-col");
    col.appendChild(el(doc, "div", "hero-kicker", "NotStarted · Spec ainda não iniciada"));
    col.appendChild(el(doc, "h2", "hero-title", `Spec "${s.feature}" aguardando fase Specify`));
    col.appendChild(el(doc, "p", "muted", "Nenhum artefato Markdown foi preenchido ainda."));
    rowTop.appendChild(col);
    block.appendChild(rowTop);

    const row = el(doc, "div", "btn-row");
    row.appendChild(
      makeButton(doc, "Focar feature no contexto", "hero-focus-feature", actions.onFocusFeature, {
        className: "btn-primary",
      }),
    );
    block.appendChild(row);
    return block;
  }

  // Done
  if (s.phase === "Done") {
    const block = el(doc, "section", "hero-block hero-block-ok");
    const rowTop = el(doc, "div", "hero-header-row");
    rowTop.appendChild(createEmblem(sDoc, "done", "ok", "md"));
    const col = el(doc, "div", "hero-body-col");
    col.appendChild(el(doc, "div", "hero-kicker", "Done · Entrega Concluída"));
    col.appendChild(el(doc, "h2", "hero-title", `Spec "${s.feature}" concluída e validada`));
    const meta = el(doc, "div", "hero-meta");
    meta.appendChild(
      renderBadge(
        doc,
        "ok",
        `Obrigatórias: ${s.finalChecks.mandatoryTasksDone}/${s.finalChecks.mandatoryTasksTotal}`,
        "done",
      ),
    );
    meta.appendChild(
      renderBadge(
        doc,
        s.finalChecks.hasIndependentVerdictPass ? "ok" : "warn",
        `VEREDITO: PASS: ${s.finalChecks.hasIndependentVerdictPass ? "sim" : "não"}`,
        "gateSensor",
      ),
    );
    col.appendChild(meta);
    rowTop.appendChild(col);
    block.appendChild(rowTop);
    return block;
  }

  // Review
  if (s.phase === "Review") {
    const gate4 = s.gates.find((g) => g.id === 4);
    const gate4Ready = Boolean(gate4 && gate4.sensor === "pass");
    const block = el(doc, "section", `hero-block ${gate4Ready ? "hero-block-ok" : "hero-block-warn"}`);
    const rowTop = el(doc, "div", "hero-header-row");
    rowTop.appendChild(createEmblem(sDoc, gate4Ready ? "done" : "gateHuman", gate4Ready ? "ok" : "warn", "md"));
    const col = el(doc, "div", "hero-body-col");
    col.appendChild(el(doc, "div", "hero-kicker", "Review · Gate 4 — Revisão Final e Pull Request"));
    col.appendChild(
      el(
        doc,
        "h2",
        "hero-title",
        s.finalChecks.hasIndependentVerdictPass
          ? "Sensores e revisão independente aprovados"
          : "Aguardando VEREDITO: PASS e aprovação do Gate 4",
      ),
    );
    const meta = el(doc, "div", "hero-meta");
    meta.appendChild(
      renderBadge(
        doc,
        s.finalChecks.mandatoryTasksDone === s.finalChecks.mandatoryTasksTotal ? "ok" : "warn",
        `Obrigatórias: ${s.finalChecks.mandatoryTasksDone}/${s.finalChecks.mandatoryTasksTotal}`,
        "tasks",
      ),
    );
    meta.appendChild(
      renderBadge(
        doc,
        s.finalChecks.hasIndependentVerdictPass ? "ok" : "warn",
        `VEREDITO: PASS: ${s.finalChecks.hasIndependentVerdictPass ? "sim" : "não"}`,
        "gateSensor",
      ),
    );
    col.appendChild(meta);
    rowTop.appendChild(col);
    block.appendChild(rowTop);

    const row = el(doc, "div", "btn-row");
    row.appendChild(
      makeButton(
        doc,
        "Autorizar abertura de PR (Gate 4)",
        "hero-approve-gate",
        () => actions.onApproveGate?.(4),
        { disabled: !gate4Ready, className: "btn-ok" },
      ),
    );
    block.appendChild(row);
    return block;
  }

  // Specify / Design / Tasks
  if (s.phase === "Specify" || s.phase === "Design" || s.phase === "Tasks") {
    const phaseGateId = s.phase === "Specify" ? 1 : s.phase === "Design" ? 2 : 3;
    const gate = s.gates.find((g) => g.id === phaseGateId);
    const waitingApproval = Boolean(gate && gate.sensor === "pass" && gate.human === "waiting");
    const block = el(doc, "section", `hero-block ${waitingApproval ? "hero-block-warn" : ""}`);
    const rowTop = el(doc, "div", "hero-header-row");
    rowTop.appendChild(
      createEmblem(
        sDoc,
        waitingApproval ? "gateHuman" : phaseIconName(s.phase),
        waitingApproval ? "warn" : "info",
        "md",
      ),
    );
    const col = el(doc, "div", "hero-body-col");
    col.appendChild(
      el(
        doc,
        "div",
        "hero-kicker",
        `${s.phase} · ${gate?.label ?? `Gate ${phaseGateId}`}${waitingApproval ? " — Aguardando Aprovação" : ""}`,
      ),
    );
    col.appendChild(
      el(
        doc,
        "h2",
        "hero-title",
        waitingApproval
          ? `Sensor SPEC VALID · Aprovar Gate ${phaseGateId} (${s.phase})`
          : `Fase ${s.phase} em andamento`,
      ),
    );
    if (s.progress.coreState.nextStep) {
      col.appendChild(el(doc, "p", "muted", s.progress.coreState.nextStep));
    }
    rowTop.appendChild(col);
    block.appendChild(rowTop);

    const row = el(doc, "div", "btn-row");
    if (waitingApproval) {
      row.appendChild(
        makeButton(
          doc,
          `Aprovar Gate ${phaseGateId} e avançar`,
          "hero-approve-gate",
          () => actions.onApproveGate?.(phaseGateId),
          { className: "btn-ok" },
        ),
      );
    }
    row.appendChild(
      makeButton(
        doc,
        "Abrir Specs & Rastreio",
        "hero-open-specs",
        () => actions.onSwitchTab?.("specs", "requirements"),
        { className: "btn-secondary" },
      ),
    );
    block.appendChild(row);
    return block;
  }

  // Implement
  const activeTask = s.tasks.find((t) => t.status === "in_progress");
  const antiCount = s.progress.antiLoop.count;
  const hasWarn = antiCount > 0;
  const block = el(doc, "section", `hero-block ${hasWarn ? "hero-block-warn" : ""}`);
  const rowTop = el(doc, "div", "hero-header-row");
  rowTop.appendChild(createEmblem(sDoc, "implement", hasWarn ? "warn" : "info", "md"));
  const col = el(doc, "div", "hero-body-col");

  const kicker = el(doc, "div", "hero-kicker");
  kicker.appendChild(renderDot(doc, "info", Boolean(activeTask)));
  kicker.appendChild(el(doc, "span", undefined, "Implement · Tarefa ativa (1 por vez)"));
  col.appendChild(kicker);

  col.appendChild(
    el(
      doc,
      "h2",
      "hero-title",
      activeTask
        ? `${activeTask.id} ${activeTask.title}`
        : s.progress.coreState.nextStep || "Implementação em andamento",
    ),
  );

  const meta = el(doc, "div", "hero-meta");
  if (antiCount === 0) {
    meta.appendChild(renderBadge(doc, "ok", "Anti-loop 0/2", "done"));
  } else if (antiCount === 1) {
    meta.appendChild(renderBadge(doc, "warn", "Anti-loop 1/2", "antiloop"));
  } else {
    meta.appendChild(renderBadge(doc, "danger", `Anti-loop ${antiCount}/2 BLOQUEADO`, "danger"));
  }
  col.appendChild(meta);
  rowTop.appendChild(col);
  block.appendChild(rowTop);

  if (s.progress.antiLoop.blockerNote) {
    block.appendChild(el(doc, "p", "muted small", s.progress.antiLoop.blockerNote));
  }

  const row = el(doc, "div", "btn-row");
  if (activeTask) {
    row.appendChild(
      makeButton(
        doc,
        `Focar tarefa ${activeTask.id}`,
        "hero-focus-task",
        () => actions.onFocusTask?.(activeTask.id),
        { className: "btn-primary" },
      ),
    );
  }
  row.appendChild(
    makeButton(doc, "Abrir Tasks & DAG", "hero-open-tasks", () => actions.onSwitchTab?.("tasks"), {
      className: "btn-secondary",
    }),
  );
  block.appendChild(row);
  return block;
}

function renderGateRow<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  gate: SpecGate,
  validatorPassed: boolean,
  riskTier: RiskTier | null,
  actions: RenderActions,
  gateApproveButtons: Map<number, TEl>,
): TEl {
  const sDoc = asSvgDoc(doc);
  const row = el(doc, "div", "hairline-row");
  row.setAttribute("data-gate-id", String(gate.id));

  const left = el(doc, "div", "hairline-row-left");
  const dotVariant =
    gate.sensor === "fail"
      ? "danger"
      : gate.sensor === "pass" && gate.human === "approved"
        ? "ok"
        : gate.human === "waiting"
          ? "warn"
          : "muted";
  left.appendChild(renderDot(doc, dotVariant, gate.human === "waiting"));
  left.appendChild(createIcon(sDoc, phaseIconName(gate.phase), 14, "muted"));
  left.appendChild(el(doc, "span", "hairline-row-title", gate.label));

  // D3: HOTL (auto) nos Gates 1-3 colapsados; Gate 4 sempre HITL obrigatório
  const isCollapsedHotl =
    gate.id !== 4 &&
    riskTier?.tier === "TIER_1_HOTL" &&
    riskTier.collapsedGates.includes(gate.id);
  if (isCollapsedHotl) {
    const hotl = el(doc, "span", "sb-hotl-pill");
    hotl.setAttribute("data-hotl-gate", String(gate.id));
    hotl.appendChild(createIcon(sDoc, "gateSensor", 11));
    hotl.appendChild(el(doc, "span", undefined, "HOTL (auto)"));
    left.appendChild(hotl);
  } else if (gate.id === 4) {
    const hitl = el(doc, "span", "gate-lock-pill gate-lock-warn");
    hitl.setAttribute("data-hitl-required", "true");
    hitl.appendChild(createIcon(sDoc, "gateHuman", 11));
    hitl.appendChild(el(doc, "span", undefined, "HITL obrigatório"));
    left.appendChild(hitl);
  }
  row.appendChild(left);

  const right = el(doc, "div", "hairline-row-right");
  const sensorTone =
    gate.sensor === "pass" ? "gate-lock-ok" : gate.sensor === "fail" ? "gate-lock-danger" : "";
  const sensorPill = el(doc, "span", `gate-lock-pill ${sensorTone}`);
  sensorPill.appendChild(createIcon(sDoc, "gateSensor", 12));
  sensorPill.appendChild(el(doc, "span", undefined, `sensor: ${gate.sensor}`));
  right.appendChild(sensorPill);

  const humanTone =
    gate.human === "approved" ? "gate-lock-ok" : gate.human === "waiting" ? "gate-lock-warn" : "";
  const humanPill = el(doc, "span", `gate-lock-pill ${humanTone}`);
  humanPill.appendChild(createIcon(sDoc, "gateHuman", 12));
  humanPill.appendChild(el(doc, "span", undefined, `human: ${gate.human}`));
  right.appendChild(humanPill);

  const btnGroup = el(doc, "div", "sb-gate-actions");
  const focusBtn = makeButton(
    doc,
    `Focar Gate ${gate.id}`,
    "focus-gate",
    () => actions.onFocusGate?.(gate.id),
    { className: "btn-secondary sb-gate-row-btn" },
  );
  focusBtn.setAttribute("data-gate-id", String(gate.id));
  btnGroup.appendChild(focusBtn);

  const approveDisabled = !validatorPassed || gate.sensor !== "pass";
  const approveBtn = makeButton(
    doc,
    `Aprovar Gate ${gate.id}`,
    "approve-gate",
    () => actions.onApproveGate?.(gate.id),
    { disabled: approveDisabled, className: "btn-ok sb-gate-row-btn" },
  );
  approveBtn.setAttribute("data-gate-id", String(gate.id));
  gateApproveButtons.set(gate.id, approveBtn);
  btnGroup.appendChild(approveBtn);

  right.appendChild(btnGroup);
  row.appendChild(right);
  return row;
}

function renderRiskTierPanel<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  riskTier: RiskTier,
): TEl {
  const sec = el(doc, "section", "surface-panel");
  sec.setAttribute("data-section", "risk-tier");
  sec.appendChild(
    renderSectionHeading(
      doc,
      "Classificação de Risco",
      riskTier.tier === "TIER_1_HOTL" ? "gateSensor" : "gateHuman",
      riskTier.tier === "TIER_1_HOTL" ? "info" : "warn",
      renderRiskTierBadge(doc, riskTier),
    ),
  );

  const list = el(doc, "div", "sb-preconditions-list");
  for (const pre of riskTier.preconditions) {
    const item = el(doc, "div", "sb-precondition-item");
    const left = el(doc, "div", "hairline-row-left");
    left.appendChild(el(doc, "span", "mono", pre.id));
    left.appendChild(el(doc, "span", "muted small", pre.detail));
    item.appendChild(left);
    item.appendChild(
      renderBadge(doc, pre.passed ? "ok" : "danger", pre.passed ? "PASS" : "FAIL", pre.passed ? "done" : "danger"),
    );
    list.appendChild(item);
  }
  sec.appendChild(list);
  return sec;
}

function renderCrossRepoSummaryCard<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  xrepo: CrossRepo,
  actions: RenderActions,
): TEl {
  const card = el(doc, "section", "surface-panel");
  card.setAttribute("data-section", "cross-repo-overview");
  const openBtn = makeButton(
    doc,
    "Detalhes Cross-Repo →",
    "open-cross-repo",
    () => actions.onSwitchTab?.("specs", "crossRepo"),
    { className: "btn-ghost btn-xs" },
  );
  card.appendChild(renderSectionHeading(doc, "Resumo Cross-Repo", "swarmWave", "info", openBtn));

  const meta = xrepo.meta;
  const edgesCount = xrepo.lock?.edges.length ?? 0;
  const summaryLine = meta
    ? `Papel: ${meta.role ?? "n/a"} | Classe: ${meta.interaction_class ?? "n/a"} | Topologia: ${meta.topology_mode ?? "n/a"} | Arestas: ${meta.touched_edges.join(", ") || "nenhuma"}`
    : "Sem spec.meta.json";
  card.appendChild(el(doc, "p", "muted small", summaryLine));
  card.appendChild(
    el(
      doc,
      "p",
      "muted small mono",
      `Lock edges: ${edgesCount} | Handoffs: ${xrepo.handoffs.length}`,
    ),
  );
  return card;
}

function renderOverviewTab<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  s: SpecStateV1,
  ui: SpecBoardUiState,
  syncNorm: NormalizedSyncLedger,
  actions: RenderActions,
  gateApproveButtons: Map<number, TEl>,
): TEl {
  const sDoc = asSvgDoc(doc);
  const body = el(doc, "div", "main-body");
  if (s.waitingHuman.active) {
    body.appendChild(renderWaitingHumanBanner(doc, s, actions));
  }

  const grid = el(doc, "div", "overview-grid");
  const left = el(doc, "div", "overview-left");

  left.appendChild(renderHeroDecision(doc, s, actions));

  // Gates — Dupla Trava (D1, D3)
  const gatesSec = el(doc, "section", "hairline-section");
  gatesSec.appendChild(
    renderSectionHeading(
      doc,
      "Gates — Dupla Trava",
      "gateSensor",
      "neutral",
      el(doc, "span", "muted small", "Sensor + Humano"),
    ),
  );
  const gatesList = el(doc, "div", "hairline-list");
  for (const gate of s.gates) {
    gatesList.appendChild(
      renderGateRow(doc, gate, s.validatorPassed, s.riskTier, actions, gateApproveButtons),
    );
  }
  gatesSec.appendChild(gatesList);
  left.appendChild(gatesSec);

  // 4 Clickable KPIs
  const totalCriteria = s.requirements.reduce((acc, r) => acc + r.criteria.length, 0);
  const coveredCriteria = s.requirements.reduce(
    (acc, r) => acc + r.criteria.filter((c) => c.coveredByTasks.length > 0).length,
    0,
  );
  const earsPct = totalCriteria > 0 ? Math.round((coveredCriteria / totalCriteria) * 100) : 0;
  const mandatory = s.tasks.filter((t) => !t.optional);
  const doneMandatory = mandatory.filter((t) => t.status === "done").length;
  const tasksPct = mandatory.length > 0 ? Math.round((doneMandatory / mandatory.length) * 100) : 0;
  const optionalCount = s.tasks.length - mandatory.length;

  const kpiStrip = el(doc, "section", "kpi-strip");
  kpiStrip.setAttribute("aria-label", "Indicadores clicáveis de saúde da spec");

  const makeKpiBtn = (
    kpiKey: string,
    val: string,
    label: string,
    sub: string,
    icon: IconName,
    pct: number | null,
    barTone: "ok" | "info" | "warn",
    onClick: () => void,
  ): TEl => {
    const btn = el(doc, "button", "kpi-btn");
    btn.type = "button";
    btn.setAttribute("data-kpi", kpiKey);
    btn.title = `Abrir detalhes de ${label}`;
    const top = el(doc, "div", "kpi-top-line");
    top.appendChild(el(doc, "span", "kpi-label", label));
    top.appendChild(createIcon(sDoc, icon, 13));
    btn.appendChild(top);
    btn.appendChild(el(doc, "div", "kpi-val", val));
    if (pct !== null) {
      const bar = el(doc, "div", "kpi-microbar");
      const fill = el(
        doc,
        "div",
        `kpi-microbar-fill ${barTone === "info" ? "kpi-microbar-info" : barTone === "warn" ? "kpi-microbar-warn" : ""}`,
      );
      if (fill.style) fill.style.width = `${pct}%`;
      bar.appendChild(fill);
      btn.appendChild(bar);
    }
    btn.appendChild(el(doc, "div", "kpi-sub", sub));
    btn.addEventListener("click", onClick);
    return btn;
  };

  kpiStrip.appendChild(
    makeKpiBtn(
      "ears",
      `${coveredCriteria}/${totalCriteria}`,
      "EARS",
      totalCriteria > 0 && coveredCriteria === totalCriteria ? "100% rastreado" : "Aguardando tasks",
      "specify",
      earsPct,
      earsPct === 100 ? "ok" : "warn",
      () => actions.onSwitchTab?.("specs", "requirements"),
    ),
  );
  kpiStrip.appendChild(
    makeKpiBtn(
      "tasks",
      `${doneMandatory}/${mandatory.length}`,
      "Tarefas",
      optionalCount > 0 ? `+${optionalCount} opcional (*)` : "Sem opcionais",
      "tasks",
      tasksPct,
      tasksPct === 100 ? "ok" : "info",
      () => actions.onSwitchTab?.("tasks"),
    ),
  );
  kpiStrip.appendChild(
    makeKpiBtn(
      "owasp",
      String(s.threats.items.length),
      "OWASP",
      s.threats.items.length > 0 ? "## Segurança OK" : "Não mapeado",
      "owaspShield",
      s.threats.items.length > 0 ? 100 : 0,
      s.threats.items.length > 0 ? "ok" : "warn",
      () => actions.onSwitchTab?.("specs", "threats"),
    ),
  );
  kpiStrip.appendChild(
    makeKpiBtn(
      "waves",
      syncNorm.active
        ? `wave-${s.progress.coreState.wave}`
        : s.finalChecks.hasIndependentVerdictPass
          ? "PASS"
          : "Pendente",
      syncNorm.active ? "Ondas" : "Veredito",
      `${s.decisions.length} decisão(ões) D1–Dn`,
      syncNorm.active ? "swarmWave" : "gateSensor",
      null,
      "info",
      () => actions.onSwitchTab?.("progress"),
    ),
  );
  left.appendChild(kpiStrip);

  if (s.riskTier !== null) {
    left.appendChild(renderRiskTierPanel(doc, s.riskTier));
  }
  if (s.crossRepo !== null) {
    left.appendChild(renderCrossRepoSummaryCard(doc, s.crossRepo, actions));
  }

  grid.appendChild(left);

  // Right column: compact DAG + Ondas/Próximo Passo
  const right = el(doc, "div", "overview-right");
  const dagSec = el(doc, "section", "hairline-section");
  const openTasksBtn = makeButton(
    doc,
    "Abrir Tasks & DAG →",
    "open-tasks-tab",
    () => actions.onSwitchTab?.("tasks"),
    { className: "btn-ghost btn-xs" },
  );
  dagSec.appendChild(renderSectionHeading(doc, "Grafo DAG", "tasks", "info", openTasksBtn));

  const dagCanvas = el(doc, "div", "surface-panel");
  const activeTask = s.tasks.find((t) => t.status === "in_progress");
  dagCanvas.appendChild(
    renderDagSvg(
      sDoc,
      s.tasks,
      ui.selectedTaskId ?? activeTask?.id ?? null,
      (id) => {
        actions.onSelectTask?.(id);
        actions.onSwitchTab?.("tasks");
      },
      { mode: "compact", idPrefix: "dag-ov" },
    ),
  );
  dagSec.appendChild(dagCanvas);
  right.appendChild(dagSec);

  const waveSec = el(doc, "section", "hairline-section");
  const parityNode = syncNorm.active
    ? renderBadge(
        doc,
        syncNorm.parityValid ? "ok" : "danger",
        syncNorm.parityValid ? "PARITY VALID" : "PARITY FAIL",
        syncNorm.parityValid ? "done" : "danger",
      )
    : undefined;
  waveSec.appendChild(
    renderSectionHeading(
      doc,
      syncNorm.active ? "Ondas (/swarm)" : "Próximo Passo",
      syncNorm.active ? "swarmWave" : "recall",
      syncNorm.active ? "ok" : "neutral",
      parityNode,
    ),
  );

  if (syncNorm.active && syncNorm.isStructuredLedger && syncNorm.participants.length > 0) {
    const list = el(doc, "div", "hairline-list");
    for (const p of syncNorm.participants) {
      const row = el(doc, "div", "hairline-row");
      const rLeft = el(doc, "div", "hairline-row-left");
      const isDone = p.status === "WAVE_DONE" || p.status === "PR_OPENED" || p.status === "done";
      const isFail = p.status === "FAILED";
      rLeft.appendChild(renderDot(doc, isFail ? "danger" : isDone ? "ok" : "info", !isDone && !isFail));
      rLeft.appendChild(el(doc, "span", "hairline-row-title mono", p.key));
      rLeft.appendChild(el(doc, "span", "muted small mono", p.branch));
      row.appendChild(rLeft);

      const rRight = el(doc, "div", "hairline-row-right");
      rRight.appendChild(el(doc, "span", "mono small", p.status));
      row.appendChild(rRight);
      list.appendChild(row);
    }
    waveSec.appendChild(list);
  } else {
    waveSec.appendChild(
      el(doc, "p", "muted", s.progress.coreState.nextStep || "Nenhum próximo passo declarado."),
    );
  }
  right.appendChild(waveSec);

  grid.appendChild(right);
  body.appendChild(grid);
  return body;
}

function findCriterion(s: SpecStateV1, reqId: string) {
  for (const req of s.requirements) {
    for (const crit of req.criteria) {
      if (crit.id === reqId) return crit;
    }
  }
  return null;
}

function renderTaskInspector<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  s: SpecStateV1,
  task: SpecTask,
  ui: SpecBoardUiState,
  actions: RenderActions,
): TEl {
  const sDoc = asSvgDoc(doc);
  const box = el(doc, "section", "inspector-card");
  box.setAttribute("aria-label", `Detalhes da tarefa ${task.id}`);

  const top = el(doc, "div", "inspector-top");
  const labelWrap = el(doc, "div", "section-title-group");
  const tone: EmblemTone =
    task.status === "done"
      ? "ok"
      : task.status === "in_progress"
        ? "info"
        : task.optional
          ? "warn"
          : "neutral";
  labelWrap.appendChild(
    createEmblem(sDoc, task.executor === "human" ? "gateHuman" : "implement", tone, "sm"),
  );
  labelWrap.appendChild(el(doc, "span", "section-label", `Tarefa ${task.id}`));
  labelWrap.appendChild(taskStatusBadge(doc, task));

  if (task.executor === "human") {
    const humanBadge = el(doc, "span", "sb-human-badge");
    humanBadge.appendChild(createIcon(sDoc, "gateHuman", 12));
    humanBadge.appendChild(el(doc, "span", undefined, "Humano"));
    labelWrap.appendChild(humanBadge);
  } else {
    labelWrap.appendChild(renderBadge(doc, "muted", "Agente", "implement"));
  }

  top.appendChild(labelWrap);
  top.appendChild(el(doc, "span", "muted small mono", `Fatia ${task.sliceId}`));
  box.appendChild(top);

  box.appendChild(el(doc, "h3", "inspector-title", task.title));

  if (task.requirements.length > 0) {
    for (const reqId of task.requirements) {
      const crit = findCriterion(s, reqId);
      const quote = el(doc, "div", "req-preview");
      quote.appendChild(el(doc, "strong", "mono", `Req ${reqId} · `));
      quote.appendChild(
        buildHighlightedEarsParagraph(doc, crit ? crit.text : `Critério ${reqId} não encontrado.`),
      );
      box.appendChild(quote);
    }
  }

  const successors = s.tasks.filter((t) => t.dependsOn.includes(task.id));
  const depsRow = el(doc, "div", "inspector-deps");
  depsRow.appendChild(el(doc, "span", undefined, "Dependências:"));

  if (task.dependsOn.length === 0 && successors.length === 0) {
    depsRow.appendChild(el(doc, "span", "muted small", "Nenhuma ligação no DAG"));
  } else {
    for (const depId of task.dependsOn) {
      const btn = makeButton(doc, `← ${depId}`, "nav-dep", () => actions.onSelectTask?.(depId), {
        className: "dep-jump-chip",
      });
      btn.setAttribute("data-nav-dir", "prev");
      btn.setAttribute("data-target-task", depId);
      btn.title = `Ir para predecessora ${depId}`;
      depsRow.appendChild(btn);
    }
    for (const succ of successors) {
      const btn = makeButton(
        doc,
        `→ ${succ.id}${succ.optional ? "*" : ""}`,
        "nav-succ",
        () => actions.onSelectTask?.(succ.id),
        { className: "dep-jump-chip" },
      );
      btn.setAttribute("data-nav-dir", "next");
      btn.setAttribute("data-target-task", succ.id);
      btn.title = `Ir para sucessora ${succ.id}`;
      depsRow.appendChild(btn);
    }
  }
  box.appendChild(depsRow);

  if (task.demo) {
    const cmdBox = el(doc, "div", "demo-cmd-box");
    cmdBox.appendChild(el(doc, "span", "demo-cmd-text", `$ ${task.demo}`));
    const isCopied = ui.copiedTaskId === task.id;
    const btnCopy = makeButton(doc, "", "copy-demo", () => actions.onCopyDemo?.(task.id), {
      className: "btn-xs",
    });
    btnCopy.setAttribute("data-task-id", task.id);
    btnCopy.appendChild(createIcon(sDoc, isCopied ? "done" : "copy", 12));
    btnCopy.appendChild(el(doc, "span", undefined, isCopied ? "Copiado" : "Copiar"));
    cmdBox.appendChild(btnCopy);
    box.appendChild(cmdBox);
  }

  const row = el(doc, "div", "btn-row");
  if (row.style) row.style.marginTop = "2px";
  const btnFocus = makeButton(
    doc,
    "",
    "focus-task",
    () => actions.onFocusTask?.(task.id),
    { className: "btn-primary" },
  );
  btnFocus.appendChild(createIcon(sDoc, "focus", 14));
  btnFocus.appendChild(el(doc, "span", undefined, `Focar tarefa ${task.id}`));
  row.appendChild(btnFocus);
  box.appendChild(row);

  return box;
}

function renderTasksTab<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  s: SpecStateV1,
  ui: SpecBoardUiState,
  actions: RenderActions,
): TEl {
  const sDoc = asSvgDoc(doc);
  const body = el(doc, "div", "main-body");

  const toolbar = el(doc, "div", "tasks-toolbar");
  const filters = el(doc, "div", "filter-pills");
  const filterDefs: Array<{ id: TaskFilter; label: string }> = [
    { id: "all", label: "Todas" },
    { id: "active", label: "Ativa / Pendentes" },
    { id: "mandatory", label: "Obrigatórias" },
    { id: "optional", label: "Opcionais (*)" },
    { id: "human", label: "Humanas" },
  ];
  for (const f of filterDefs) {
    const btn = makeButton(
      doc,
      f.label,
      "filter-tasks",
      () => actions.onSetTaskFilter?.(f.id),
      { className: `pill-btn ${ui.taskFilter === f.id ? "pill-active" : ""}` },
    );
    btn.setAttribute("data-task-filter", f.id);
    filters.appendChild(btn);
  }
  toolbar.appendChild(filters);

  const viewToggle = el(doc, "div", "filter-pills view-toggle-mobile");
  for (const v of [
    { id: "list" as const, label: "Lista" },
    { id: "dag" as const, label: "DAG SVG" },
  ]) {
    const btn = makeButton(
      doc,
      v.label,
      "mobile-task-view",
      () => actions.onSetMobileTaskView?.(v.id),
      { className: `pill-btn ${ui.mobileTaskView === v.id ? "pill-active" : ""}` },
    );
    viewToggle.appendChild(btn);
  }
  toolbar.appendChild(viewToggle);
  body.appendChild(toolbar);

  const filtered = s.tasks.filter((t) => {
    if (ui.taskFilter === "active") return t.status !== "done";
    if (ui.taskFilter === "mandatory") return !t.optional;
    if (ui.taskFilter === "optional") return t.optional;
    if (ui.taskFilter === "human") return t.executor === "human";
    return true;
  });

  const taskById = new Map<string, SpecTask>(s.tasks.map((t) => [t.id, t]));
  const activeTask = s.tasks.find((t) => t.status === "in_progress") ?? s.tasks[0] ?? null;
  const inspectedTaskId =
    ui.selectedTaskId && taskById.has(ui.selectedTaskId) ? ui.selectedTaskId : (activeTask?.id ?? null);

  const split = el(doc, "div", "tasks-split split-enabled");
  split.setAttribute("data-mobile-view", ui.mobileTaskView);

  const listCol = el(doc, "div", "tasks-left");
  if (filtered.length === 0) {
    listCol.appendChild(el(doc, "div", "empty-state", "Nenhuma tarefa para o filtro atual."));
  } else {
    const slices = new Map<string, { title: string; items: SpecTask[] }>();
    for (const t of filtered) {
      const entry = slices.get(t.sliceId) ?? { title: t.sliceTitle, items: [] };
      entry.items.push(t);
      slices.set(t.sliceId, entry);
    }

    for (const slice of slices.values()) {
      const group = el(doc, "section", "slice-group");
      const doneCount = slice.items.filter((i) => i.status === "done").length;
      const sh = el(doc, "div", "slice-header");
      sh.appendChild(el(doc, "span", undefined, slice.title));
      sh.appendChild(el(doc, "span", "muted small mono", `${doneCount}/${slice.items.length}`));
      group.appendChild(sh);

      for (const task of slice.items) {
        const isSelected = inspectedTaskId === task.id;
        const isHuman = task.executor === "human";
        const row = el(
          doc,
          "div",
          [
            "task-row",
            task.status === "in_progress" ? "task-active" : "",
            isSelected ? "task-selected" : "",
            isHuman ? "sb-node-human" : "",
          ]
            .filter(Boolean)
            .join(" "),
        );
        row.setAttribute("data-task-id", task.id);
        row.setAttribute("data-executor", task.executor);
        row.addEventListener("click", (ev) => {
          const t = ev?.target as { tagName?: string } | null | undefined;
          if (t?.tagName && t.tagName.toUpperCase() === "BUTTON") return;
          actions.onSelectTask?.(task.id);
        });

        const top = el(doc, "div", "task-top");
        const titleWrap = el(doc, "div", "task-title-wrap");
        titleWrap.appendChild(el(doc, "span", "task-id", `${task.id}${task.optional ? "*" : ""}`));
        titleWrap.appendChild(el(doc, "span", "task-title", task.title));
        top.appendChild(titleWrap);
        top.appendChild(taskStatusBadge(doc, task));
        row.appendChild(top);

        const meta = el(doc, "div", "task-meta");
        if (isHuman) {
          const hBadge = el(doc, "span", "sb-human-badge");
          hBadge.appendChild(createIcon(sDoc, "gateHuman", 12));
          hBadge.appendChild(el(doc, "span", undefined, "Humano"));
          meta.appendChild(hBadge);
        }

        for (const reqId of task.requirements) {
          const key = `${task.id}:${reqId}`;
          const isOpen = ui.expandedReqKey === key;
          const chip = makeButton(
            doc,
            `Req ${reqId}`,
            "toggle-req-preview",
            () => actions.onToggleReqPreview?.(key),
            { className: `req-chip ${isOpen ? "req-chip-open" : ""}`, stopPropagation: true },
          );
          meta.appendChild(chip);
        }

        if (task.dependsOn.length > 0) {
          const unmet = task.dependsOn.filter((dep) => taskById.get(dep)?.status !== "done");
          meta.appendChild(
            renderBadge(
              doc,
              unmet.length > 0 ? "warn" : "muted",
              `Dep: ${task.dependsOn.join(", ")}`,
              unmet.length > 0 ? "warn" : "tasks",
            ),
          );
        }

        if (task.demo) {
          meta.appendChild(el(doc, "span", "muted small mono", `demo: ${task.demo}`));
        }

        row.appendChild(meta);

        for (const reqId of task.requirements) {
          if (ui.expandedReqKey === `${task.id}:${reqId}`) {
            const crit = findCriterion(s, reqId);
            const prev = el(doc, "div", "req-preview");
            prev.appendChild(el(doc, "strong", "mono", `Critério ${reqId}: `));
            prev.appendChild(
              buildHighlightedEarsParagraph(doc, crit ? crit.text : "Critério não encontrado."),
            );
            row.appendChild(prev);
          }
        }

        group.appendChild(row);
      }
      listCol.appendChild(group);
    }
  }

  const dagCol = el(doc, "div", "tasks-right");
  const dagPanel = el(doc, "section", "surface-panel");
  const dagHead = el(doc, "div", "dag-header");
  const titleGrp = el(doc, "div", "section-title-group");
  titleGrp.appendChild(createEmblem(sDoc, "tasks", "info", "sm"));
  titleGrp.appendChild(el(doc, "h3", "section-label", "Grafo DAG — Swimlanes por Fatia"));
  dagHead.appendChild(titleGrp);
  dagPanel.appendChild(dagHead);

  dagPanel.appendChild(
    renderDagSvg(
      sDoc,
      s.tasks,
      inspectedTaskId,
      (id) => actions.onSelectTask?.(id),
      { mode: "swimlanes", idPrefix: "dag-tasks" },
    ),
  );
  dagCol.appendChild(dagPanel);

  if (inspectedTaskId) {
    const inspected = taskById.get(inspectedTaskId);
    if (inspected) {
      dagCol.appendChild(renderTaskInspector(doc, s, inspected, ui, actions));
    }
  }

  split.appendChild(listCol);
  split.appendChild(dagCol);
  body.appendChild(split);
  return body;
}

function renderSpecsTab<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  s: SpecStateV1,
  ui: SpecBoardUiState,
  actions: RenderActions,
): TEl {
  const sDoc = asSvgDoc(doc);
  const body = el(doc, "div", "main-body");

  const subBar = el(doc, "div", "subtab-bar");
  subBar.setAttribute("role", "tablist");
  subBar.setAttribute("aria-label", "Seções de especificação e rastreabilidade");

  const subTabs: Array<{ id: SpecsSubTab; label: string; icon: IconName }> = [
    { id: "requirements", label: `Requisitos EARS (${s.requirements.length})`, icon: "specify" },
    { id: "decisions", label: `Decisões (${s.decisions.length})`, icon: "design" },
    { id: "threats", label: `Ameaças OWASP (${s.threats.items.length})`, icon: "owaspShield" },
    { id: "outOfScope", label: `Fora de Escopo (${s.outOfScope.length})`, icon: "outOfScope" },
  ];
  if (s.crossRepo !== null) {
    subTabs.push({ id: "crossRepo", label: "Cross-Repo", icon: "swarmWave" });
  }

  const activeSubTab: SpecsSubTab =
    ui.activeSubTab === "crossRepo" && s.crossRepo === null ? "requirements" : ui.activeSubTab;

  for (const st of subTabs) {
    const isSel = activeSubTab === st.id;
    const btn = el(doc, "button", `subtab-btn ${isSel ? "subtab-active" : ""}`);
    btn.type = "button";
    btn.setAttribute("role", "tab");
    btn.setAttribute("data-subtab-id", st.id);
    btn.setAttribute("aria-selected", isSel ? "true" : "false");
    btn.appendChild(createIcon(sDoc, st.icon, 13));
    btn.appendChild(el(doc, "span", undefined, st.label));
    btn.addEventListener("click", () => actions.onSwitchTab?.("specs", st.id));
    subBar.appendChild(btn);
  }
  body.appendChild(subBar);

  const makeSubPanel = (id: SpecsSubTab): TEl => {
    const panel = el(doc, "div", "specs-subpanel");
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("data-specs-subpanel", id);
    if (activeSubTab !== id) {
      panel.setAttribute("hidden", "");
      panel.setAttribute("aria-hidden", "true");
    }
    return panel;
  };

  // Sub-panel 1: Requirements EARS
  const reqPanel = makeSubPanel("requirements");
  const reqGrid = el(doc, "div", "specs-grid specs-grid-with-aside");
  const reqListCol = el(doc, "div");
  if (s.requirements.length === 0) {
    reqListCol.appendChild(el(doc, "div", "empty-state", "Nenhum requisito registrado em requirements.md."));
  } else {
    for (const req of s.requirements) {
      const block = el(doc, "article", "req-block");
      block.id = `sb-req-${req.number ?? req.id}`;
      const coveredInReq = req.criteria.filter((c) => c.coveredByTasks.length > 0).length;

      const rHead = el(doc, "div", "req-header");
      const titleEl = el(doc, "div", "task-title");
      titleEl.appendChild(el(doc, "span", "req-num", `REQ-0${req.number ?? req.id}`));
      appendText(doc, titleEl, req.title);
      rHead.appendChild(titleEl);
      rHead.appendChild(
        renderBadge(
          doc,
          coveredInReq === req.criteria.length && req.criteria.length > 0 ? "ok" : "warn",
          `${coveredInReq}/${req.criteria.length} coberto`,
          coveredInReq === req.criteria.length && req.criteria.length > 0 ? "done" : "warn",
        ),
      );
      block.appendChild(rHead);
      if (req.story) block.appendChild(el(doc, "p", "muted small", req.story));

      for (const c of req.criteria) {
        const card = el(doc, "div", "ears-card");
        const p = el(doc, "div");
        p.appendChild(el(doc, "strong", "mono small", `${c.id} · `));
        p.appendChild(buildHighlightedEarsParagraph(doc, c.text));
        card.appendChild(p);

        const meta = el(doc, "div", "task-meta");
        if (c.coveredByTasks.length > 0) {
          for (const tid of c.coveredByTasks) {
            const btn = makeButton(
              doc,
              "",
              "jump-to-task",
              () => {
                actions.onSelectTask?.(tid);
                actions.onSwitchTab?.("tasks");
              },
              { className: "task-jump-pill" },
            );
            btn.setAttribute("data-task-id", tid);
            btn.title = `Abrir tarefa ${tid} no DAG`;
            btn.appendChild(createIcon(sDoc, "done", 12));
            btn.appendChild(el(doc, "span", undefined, `Task ${tid}`));
            meta.appendChild(btn);
          }
        } else {
          meta.appendChild(renderBadge(doc, "warn", "Sem tarefa vinculada", "warn"));
        }
        card.appendChild(meta);
        block.appendChild(card);
      }
      reqListCol.appendChild(block);
    }
  }
  reqGrid.appendChild(reqListCol);

  const totalCriteria = s.requirements.reduce((acc, r) => acc + r.criteria.length, 0);
  const coveredCriteria = s.requirements.reduce(
    (acc, r) => acc + r.criteria.filter((c) => c.coveredByTasks.length > 0).length,
    0,
  );
  const pendingCriteria = totalCriteria - coveredCriteria;
  const pct = totalCriteria > 0 ? Math.round((coveredCriteria / totalCriteria) * 100) : 0;

  const aside = el(doc, "aside", "ears-aside");
  aside.appendChild(
    renderSectionHeading(doc, "Rastreabilidade EARS", "specify", pct === 100 ? "ok" : "warn"),
  );
  const covLine = el(doc, "div", "aside-stat-row");
  covLine.appendChild(el(doc, "span", undefined, "Cobertura"));
  covLine.appendChild(el(doc, "span", "aside-stat-val", `${coveredCriteria}/${totalCriteria} (${pct}%)`));
  aside.appendChild(covLine);

  const track = el(doc, "div", "progress-track");
  const fill = el(doc, "div", "progress-fill");
  if (fill.style) fill.style.width = `${pct}%`;
  track.appendChild(fill);
  aside.appendChild(track);

  const r1 = el(doc, "div", "aside-stat-row");
  r1.appendChild(el(doc, "span", undefined, "Requisitos"));
  r1.appendChild(el(doc, "span", "aside-stat-val", String(s.requirements.length)));
  aside.appendChild(r1);

  const r2 = el(doc, "div", "aside-stat-row");
  r2.appendChild(el(doc, "span", undefined, "Critérios"));
  r2.appendChild(el(doc, "span", "aside-stat-val", String(totalCriteria)));
  aside.appendChild(r2);

  const r3 = el(doc, "div", "aside-stat-row");
  r3.appendChild(el(doc, "span", undefined, "Sem tarefa"));
  r3.appendChild(
    el(
      doc,
      "span",
      `aside-stat-val ${pendingCriteria > 0 ? "status-text-warn" : "status-text-ok"}`,
      String(pendingCriteria),
    ),
  );
  aside.appendChild(r3);
  reqGrid.appendChild(aside);
  reqPanel.appendChild(reqGrid);
  body.appendChild(reqPanel);

  // Sub-panel 2: Decisions
  const decPanel = makeSubPanel("decisions");
  if (s.decisions.length === 0) {
    decPanel.appendChild(el(doc, "div", "empty-state", "Nenhuma decisão registrada ainda em design.md."));
  } else {
    const list = el(doc, "div", "hairline-list");
    for (const d of s.decisions) {
      const row = el(doc, "article", "decision-row");
      const top = el(doc, "div", "hairline-row-left");
      top.appendChild(renderBadge(doc, "info", d.id, "design"));
      top.appendChild(el(doc, "span", "task-title", d.summary));
      top.appendChild(el(doc, "span", "muted small mono", d.date));
      row.appendChild(top);

      const cols = el(doc, "div", "decision-meta-grid");
      const c1 = el(doc, "div");
      c1.appendChild(el(doc, "div", "meta-col-label", "Motivo"));
      c1.appendChild(el(doc, "div", "muted small", d.rationale));
      cols.appendChild(c1);

      const c2 = el(doc, "div");
      c2.appendChild(el(doc, "div", "meta-col-label", "Alternativa descartada"));
      c2.appendChild(el(doc, "div", "muted small", d.rejectedAlternative));
      cols.appendChild(c2);

      row.appendChild(cols);
      list.appendChild(row);
    }
    decPanel.appendChild(list);
  }
  body.appendChild(decPanel);

  // Sub-panel 3: Threats OWASP
  const thrPanel = makeSubPanel("threats");
  if (s.threats.items.length === 0) {
    thrPanel.appendChild(
      el(doc, "div", "empty-state", "Seção ## Segurança ainda não preenchida em design.md."),
    );
  } else {
    const list = el(doc, "div", "hairline-list");
    for (const t of s.threats.items) {
      const row = el(doc, "article", "decision-row");
      const top = el(doc, "div", "hairline-row-left");
      top.appendChild(renderBadge(doc, "warn", t.owaspId, "owaspShield"));
      top.appendChild(el(doc, "span", "task-title", t.vector));
      row.appendChild(top);

      const cols = el(doc, "div", "decision-meta-grid");
      const c1 = el(doc, "div");
      c1.appendChild(el(doc, "div", "meta-col-label", "Controle"));
      c1.appendChild(el(doc, "div", "muted small", t.control));
      cols.appendChild(c1);

      const c2 = el(doc, "div");
      c2.appendChild(el(doc, "div", "meta-col-label", "Verificação"));
      c2.appendChild(el(doc, "div", "muted small", t.verification));
      cols.appendChild(c2);

      row.appendChild(cols);
      list.appendChild(row);
    }
    thrPanel.appendChild(list);
  }
  if (s.threats.uncoveredNote) {
    thrPanel.appendChild(
      el(doc, "p", "muted small", `Considerado e não coberto: ${s.threats.uncoveredNote}`),
    );
  }
  body.appendChild(thrPanel);

  // Sub-panel 4: Out of Scope
  const oosPanel = makeSubPanel("outOfScope");
  if (s.outOfScope.length === 0) {
    oosPanel.appendChild(
      el(doc, "div", "empty-state", "Nenhum item registrado em ## Fora de Escopo."),
    );
  } else {
    const list = el(doc, "div", "hairline-list");
    for (const item of s.outOfScope) {
      const row = el(doc, "div", "hairline-row");
      const left = el(doc, "div", "hairline-row-left");
      left.appendChild(createIcon(sDoc, "outOfScope", 14, "muted"));
      left.appendChild(el(doc, "span", "hairline-row-title", item));
      row.appendChild(left);
      list.appendChild(row);
    }
    oosPanel.appendChild(list);
  }
  body.appendChild(oosPanel);

  // Sub-panel 5: Cross-Repo
  if (s.crossRepo !== null) {
    const xrPanel = makeSubPanel("crossRepo");
    const grid = el(doc, "div", "sb-xrepo-grid");

    const metaCard = el(doc, "section", "sb-xrepo-card");
    metaCard.appendChild(renderSectionHeading(doc, "spec.meta.json", "specify", "info"));
    const meta = s.crossRepo.meta;
    if (!meta) {
      metaCard.appendChild(el(doc, "p", "muted small", "spec.meta.json ausente."));
    } else {
      metaCard.appendChild(
        renderBadge(
          doc,
          meta.valid ? "ok" : "danger",
          meta.valid ? "xrepo-spec-meta-v1 válido" : `Inválido: ${meta.error ?? "erro"}`,
          meta.valid ? "done" : "danger",
        ),
      );
      const pairs: Array<[string, string]> = [
        ["correlation_id", meta.correlation_id ?? "n/a"],
        ["role", meta.role ?? "n/a"],
        ["interaction_class", meta.interaction_class ?? "n/a"],
        ["topology_mode", meta.topology_mode ?? "n/a"],
        ["touched_edges", meta.touched_edges.join(", ") || "nenhuma"],
        ["target_contract_digest", meta.target_contract_digest ?? "n/a"],
        ["base_contract_digest", meta.base_contract_digest ?? "n/a"],
        ["wave_stage", meta.wave_stage ?? "n/a"],
        ["canary_digest", meta.canary_digest ?? "n/a"],
        ["conformance_profile", meta.conformance_profile ?? "n/a"],
        ["rollback_order", meta.rollback_order.join(", ") || "nenhum"],
      ];
      for (const [k, v] of pairs) {
        const line = el(doc, "div", "aside-stat-row");
        line.appendChild(el(doc, "span", "mono small", k));
        line.appendChild(el(doc, "span", "mono small", v));
        metaCard.appendChild(line);
      }
    }
    grid.appendChild(metaCard);

    const lockCard = el(doc, "section", "sb-xrepo-card");
    lockCard.appendChild(renderSectionHeading(doc, ".spec-lock.json", "gateSensor", "neutral"));
    const lock = s.crossRepo.lock;
    if (!lock) {
      lockCard.appendChild(el(doc, "p", "muted small", ".spec-lock.json ausente."));
    } else {
      lockCard.appendChild(
        renderBadge(
          doc,
          lock.valid ? "ok" : "danger",
          lock.valid ? "xrepo-lock-v1 válido" : `Inválido: ${lock.error ?? "erro"}`,
          lock.valid ? "done" : "danger",
        ),
      );
      if (lock.edges.length === 0) {
        lockCard.appendChild(el(doc, "p", "muted small", "Nenhuma aresta registrada."));
      } else {
        for (const edge of lock.edges) {
          const row = el(doc, "div", "sb-lock-edge-row");
          const eLeft = el(doc, "div");
          eLeft.appendChild(el(doc, "div", "mono", edge.edge));
          eLeft.appendChild(
            el(
              doc,
              "div",
              "muted small mono",
              `owner=${edge.owner_repo ?? "n/a"} | stage=${edge.sealed_stage ?? "n/a"}`,
            ),
          );
          row.appendChild(eLeft);
          row.appendChild(
            el(
              doc,
              "span",
              "muted small mono",
              edge.contract_digest ? edge.contract_digest.slice(0, 28) : "n/a",
            ),
          );
          lockCard.appendChild(row);
        }
      }
    }
    grid.appendChild(lockCard);
    xrPanel.appendChild(grid);

    const handoffCard = el(doc, "section", "sb-xrepo-card");
    if (handoffCard.style) handoffCard.style.marginTop = "12px";
    handoffCard.appendChild(renderSectionHeading(doc, "Handoffs Cross-Repo", "file", "info"));
    if (s.crossRepo.handoffs.length === 0) {
      handoffCard.appendChild(el(doc, "p", "muted small", "Nenhum arquivo handoff-*.md encontrado."));
    } else {
      for (const h of s.crossRepo.handoffs) {
        const row = el(doc, "div", "sb-handoff-row");
        const hLeft = el(doc, "div", "hairline-row-left");
        hLeft.appendChild(
          makeButton(
            doc,
            h.filename,
            "open-handoff",
            () => actions.onToggleAuxPane?.(h.uri),
            { className: "btn-ghost btn-xs mono" },
          ),
        );
        row.appendChild(hLeft);

        const hRight = el(doc, "div", "hairline-row-right");
        hRight.appendChild(
          renderBadge(
            doc,
            h.withinBudget ? "ok" : "danger",
            `${h.estimatedTokens}/1500 tokens`,
            h.withinBudget ? "done" : "danger",
          ),
        );
        const digestLabel =
          h.digestMatches === true
            ? "digestMatches: true"
            : h.digestMatches === false
              ? "digestMatches: false"
              : "digestMatches: n/a";
        hRight.appendChild(
          renderBadge(
            doc,
            h.digestMatches === true ? "ok" : h.digestMatches === false ? "danger" : "muted",
            digestLabel,
            h.digestMatches === true ? "done" : h.digestMatches === false ? "danger" : "pending",
          ),
        );
        row.appendChild(hRight);
        handoffCard.appendChild(row);
      }
    }
    xrPanel.appendChild(handoffCard);
    body.appendChild(xrPanel);
  }

  return body;
}

function renderProgressTab<TNode, TEl extends DomElementLike<TNode> & TNode>(
  doc: DomDocumentLike<TNode, TEl>,
  s: SpecStateV1,
  ui: SpecBoardUiState,
  syncNorm: NormalizedSyncLedger,
  actions: RenderActions,
): { panel: TEl; diagLogsEl: TEl } {
  const sDoc = asSvgDoc(doc);
  const body = el(doc, "div", "main-body");

  if (s.waitingHuman.active) {
    body.appendChild(renderWaitingHumanBanner(doc, s, actions));
  }

  // Medidor Anti-Loop de 2 segmentos (distinto de WAITING_HUMAN)
  const antiCount = s.progress.antiLoop.count;
  const isDanger = antiCount >= 2;
  const isWarn = antiCount === 1;
  const strip = el(
    doc,
    "section",
    `antiloop-strip ${isDanger ? "antiloop-strip-danger" : ""}`,
  );
  const aLeft = el(doc, "div", "hero-header-row");
  aLeft.appendChild(
    createEmblem(sDoc, isDanger ? "danger" : "antiloop", isDanger ? "danger" : isWarn ? "warn" : "ok", "sm"),
  );
  const aCol = el(doc, "div");
  aCol.appendChild(
    el(
      doc,
      "div",
      `task-title ${isDanger ? "status-text-danger" : isWarn ? "status-text-warn" : "status-text-ok"}`,
      isDanger
        ? "Ciclo Anti-Loop Atingido (2/2) — Bloqueado"
        : isWarn
          ? "Alerta Anti-Loop (1/2) — Escalado flash -> inherit"
          : "Anti-Loop (0/2) — Saudável",
    ),
  );
  if (s.progress.antiLoop.blockerNote) {
    aCol.appendChild(el(doc, "div", "muted small", s.progress.antiLoop.blockerNote));
  }
  aLeft.appendChild(aCol);
  strip.appendChild(aLeft);

  const meter = el(doc, "div", "antiloop-meter");
  meter.setAttribute("aria-label", `Medidor anti-loop ${antiCount} de 2`);
  for (let i = 1; i <= 2; i += 1) {
    const filled = i <= antiCount;
    const segCls = filled
      ? isDanger
        ? "meter-seg meter-seg-danger"
        : "meter-seg meter-seg-warn"
      : "meter-seg";
    meter.appendChild(el(doc, "span", segCls));
  }
  meter.appendChild(el(doc, "span", "muted", `${antiCount}/2`));
  strip.appendChild(meter);
  body.appendChild(strip);

  const grid = el(doc, "div", "progress-grid");
  const left = el(doc, "div", "progress-left");

  // Swarm Roster
  const rosterSec = el(doc, "section", "hairline-section");
  const rosterRight = syncNorm.active
    ? (() => {
        const badges = el(doc, "div", "hairline-row-right");
        badges.appendChild(renderBadge(doc, "muted", `Modo: ${syncNorm.mode}`));
        if (syncNorm.isStructuredLedger) {
          badges.appendChild(
            renderBadge(
              doc,
              syncNorm.parityValid ? "ok" : "danger",
              syncNorm.parityValid ? "PARITY VALID" : "PARITY FAIL",
              syncNorm.parityValid ? "done" : "danger",
            ),
          );
        }
        return badges;
      })()
    : undefined;
  rosterSec.appendChild(
    renderSectionHeading(
      doc,
      "Ondas & Sync Ledger — Swarm Roster",
      "swarmWave",
      syncNorm.active ? "ok" : "neutral",
      rosterRight,
    ),
  );

  if (!syncNorm.active) {
    rosterSec.appendChild(
      el(doc, "div", "empty-state", "Execução em sessão única — sem sync ledger multi-onda ativo."),
    );
  } else if (!syncNorm.isStructuredLedger) {
    rosterSec.appendChild(el(doc, "pre", "diag-pre sb-sync", `Sync: ${syncNorm.rawJson ?? "{}"}`));
  } else {
    if (syncNorm.expectedContractDigest) {
      rosterSec.appendChild(
        el(doc, "p", "muted small mono", `expected_contract_digest: ${syncNorm.expectedContractDigest}`),
      );
    }
    if (syncNorm.participants.length === 0) {
      rosterSec.appendChild(el(doc, "div", "empty-state", "Ledger ativo sem participantes."));
    } else {
      const list = el(doc, "div", "hairline-list");
      for (const p of syncNorm.participants) {
        const row = el(doc, "div", "hairline-row");
        const rLeft = el(doc, "div", "hairline-row-left");
        const isDone = p.status === "WAVE_DONE" || p.status === "PR_OPENED" || p.status === "done";
        const isFail = p.status === "FAILED";
        rLeft.appendChild(renderDot(doc, isFail ? "danger" : isDone ? "ok" : "info", !isDone && !isFail));

        const info = el(doc, "div");
        const titleLine = el(doc, "div", "hairline-row-left");
        titleLine.appendChild(el(doc, "span", "hairline-row-title mono", p.key));
        titleLine.appendChild(el(doc, "span", "muted small mono", `${p.repo} / ${p.branch}`));
        info.appendChild(titleLine);
        const edgeSuffix = p.touchedEdges.length > 0 ? ` | edges: ${p.touchedEdges.join(", ")}` : "";
        info.appendChild(el(doc, "div", "muted small", `Papel: ${p.role}${edgeSuffix}`));
        rLeft.appendChild(info);
        row.appendChild(rLeft);

        const rRight = el(doc, "div", "hairline-row-right");
        rRight.appendChild(
          renderBadge(doc, isDone ? "ok" : isFail ? "danger" : "info", p.status, isDone ? "done" : isFail ? "danger" : "active"),
        );
        rRight.appendChild(
          renderBadge(doc, p.verifyPassed ? "ok" : "muted", "verify", p.verifyPassed ? "done" : "pending"),
        );
        rRight.appendChild(
          renderBadge(
            doc,
            p.reviewVerdict === "PASS" ? "ok" : p.reviewVerdict === "FAIL" ? "danger" : "muted",
            `review: ${p.reviewVerdict}`,
            p.reviewVerdict === "PASS" ? "gateSensor" : "pending",
          ),
        );
        row.appendChild(rRight);
        list.appendChild(row);
      }
      rosterSec.appendChild(list);
    }
  }
  left.appendChild(rosterSec);

  // Core State (progress.md)
  const coreSec = el(doc, "section", "hairline-section");
  coreSec.appendChild(
    renderSectionHeading(
      doc,
      "Core State (progress.md)",
      "implement",
      "neutral",
      el(doc, "span", "muted small mono", s.progress.lastUpdated || "n/a"),
    ),
  );
  const cs = s.progress.coreState;
  const coreStrip = el(doc, "div", "core-strip");
  const cells: Array<[string, string, boolean]> = [
    ["Correlation ID", cs.correlationId, true],
    ["Wave / Modo", `${cs.wave} · ${cs.syncMode}`, true],
    ["Handoff Origem", cs.handoffOrigin, true],
    ["Spec Par", cs.peerSpec, true],
    ["Concluídas", cs.completed.join(", ") || "nenhuma", true],
    ["Em andamento", cs.inProgress ?? "nenhuma", true],
    ["Próximo passo", cs.nextStep || "n/a", false],
  ];
  for (const [k, v, isMono] of cells) {
    const cell = el(doc, "div", "core-cell");
    cell.appendChild(el(doc, "span", "meta-col-label", k));
    cell.appendChild(el(doc, "span", `core-val ${isMono ? "mono" : ""}`, v));
    coreStrip.appendChild(cell);
  }
  coreSec.appendChild(coreStrip);
  left.appendChild(coreSec);
  grid.appendChild(left);

  // Right column: Recall timeline + collapsed Diagnostics <details>
  const right = el(doc, "div", "progress-right");
  const recSec = el(doc, "section", "hairline-section");
  recSec.appendChild(renderSectionHeading(doc, "Timeline de Recall", "recall", "neutral"));
  if (s.progress.recall.length === 0) {
    recSec.appendChild(el(doc, "div", "empty-state", "Nenhuma decisão registrada no recall ainda."));
  } else {
    const timeline = el(doc, "div", "timeline");
    for (const r of s.progress.recall) {
      const item = el(doc, "div", "timeline-item");
      const dot = el(doc, "span", "timeline-dot");
      dot.setAttribute("aria-hidden", "true");
      item.appendChild(dot);
      item.appendChild(el(doc, "span", "timeline-date", r.date));
      item.appendChild(el(doc, "span", "timeline-text", r.summary));
      timeline.appendChild(item);
    }
    recSec.appendChild(timeline);
  }
  right.appendChild(recSec);

  const diag = el(doc, "details", "acc");
  const sum = el(doc, "summary");
  const sumLeft = el(doc, "span", "section-title-group");
  sumLeft.appendChild(createIcon(sDoc, "gateSensor", 13));
  sumLeft.appendChild(el(doc, "span", undefined, "Diagnóstico do Host MCP App"));
  sum.appendChild(sumLeft);
  sum.appendChild(el(doc, "span", "mono small", "v0.4.0"));
  diag.appendChild(sum);
  const accBody = el(doc, "div", "acc-body");
  const diagLogsEl = el(doc, "pre", "diag-pre", ui.diagLogs.join("\n") || "Sem eventos.");
  diagLogsEl.id = "sb-diag-logs";
  accBody.appendChild(diagLogsEl);
  accBody.appendChild(
    el(doc, "pre", "diag-pre", `Capabilities: ${JSON.stringify(actions.hostCapabilities ?? null)}`),
  );
  diag.appendChild(accBody);
  right.appendChild(diag);

  grid.appendChild(right);
  body.appendChild(grid);
  return { panel: body, diagLogsEl };
}

function createDefaultUiState(partial: Partial<SpecBoardUiState> = {}): SpecBoardUiState {
  return {
    activeTab: partial.activeTab ?? "overview",
    activeSubTab: partial.activeSubTab ?? "requirements",
    taskFilter: partial.taskFilter ?? "all",
    mobileTaskView: partial.mobileTaskView ?? "list",
    selectedTaskId: partial.selectedTaskId ?? null,
    expandedReqKey: partial.expandedReqKey ?? null,
    pollCount: partial.pollCount ?? 0,
    autoPollEnabled: partial.autoPollEnabled ?? true,
    pollInFlight: partial.pollInFlight ?? false,
    lastSignature: partial.lastSignature ?? "",
    copiedTaskId: partial.copiedTaskId ?? null,
    statusMessage: partial.statusMessage ?? "",
    diagLogs: partial.diagLogs ? [...partial.diagLogs] : [],
  };
}

export function renderSpecBoard<
  TNode = unknown,
  TEl extends DomElementLike<TNode> & TNode = DomElementLike<TNode> & TNode,
>(
  doc: DomDocumentLike<TNode, TEl>,
  root: TEl,
  payload: unknown,
  actions: RenderActions = {},
  uiStatePartial: Partial<SpecBoardUiState> = {},
): RenderResult<TNode, TEl> {
  const gateApproveButtons = new Map<number, TEl>();
  const validation = validateSpecState(payload);

  if (!validation.ok) {
    const errBox = el(doc, "section", "hero-block hero-block-danger");
    errBox.setAttribute("role", "alert");
    errBox.appendChild(el(doc, "h1", "hero-title", "Spec Board"));
    errBox.appendChild(el(doc, "p", "muted", actions.statusMessage || validation.error));
    root.replaceChildren(errBox);
    return { valid: false, gateApproveButtons };
  }

  const s = validation.state;
  const ui = createDefaultUiState(uiStatePartial);
  const syncNorm = normalizeSyncLedger(s.sync);
  const container = el(doc, "main", "sb-shell");

  const { header, featureSelector, pollCountEl } = renderStickyHeader(doc, s, ui, syncNorm, actions);
  container.appendChild(header);

  const wrapTabPanel = (tabId: TabId, child: TEl): TEl => {
    const sec = el(doc, "section", "tab-panel");
    sec.setAttribute("role", "tabpanel");
    sec.setAttribute("data-tab-panel", tabId);
    if (ui.activeTab !== tabId) {
      sec.setAttribute("hidden", "");
      sec.setAttribute("aria-hidden", "true");
    }
    sec.appendChild(child);
    return sec;
  };

  container.appendChild(
    wrapTabPanel("overview", renderOverviewTab(doc, s, ui, syncNorm, actions, gateApproveButtons)),
  );
  container.appendChild(wrapTabPanel("tasks", renderTasksTab(doc, s, ui, actions)));
  container.appendChild(wrapTabPanel("specs", renderSpecsTab(doc, s, ui, actions)));
  const prog = renderProgressTab(doc, s, ui, syncNorm, actions);
  container.appendChild(wrapTabPanel("progress", prog.panel));

  root.replaceChildren(container);
  return {
    valid: true,
    gateApproveButtons,
    featureSelector,
    pollCountEl,
    diagLogsEl: prog.diagLogsEl,
  };
}

export function createSpecBoardController<
  TNode = unknown,
  TEl extends DomElementLike<TNode> & TNode = DomElementLike<TNode> & TNode,
>(options: {
  doc: DomDocumentLike<TNode, TEl>;
  root: TEl;
  bridge: SpecBoardBridge;
  initialState?: unknown;
  clipboard?: ClipboardLike;
  isVisible?: () => boolean;
  onScheduleRender?: (preserveScroll: boolean) => void;
  onAfterRender?: (preserveScroll: boolean) => void;
}): SpecBoardController {
  const { doc, root, bridge, clipboard, isVisible, onScheduleRender, onAfterRender } = options;
  let currentState: SpecStateV1 | null = null;
  let activeWorkspaceRoot: string | null = null;
  let destroyed = false;
  let lastPollCountEl: TEl | null = null;
  let lastDiagLogsEl: TEl | null = null;

  const uiState: SpecBoardUiState = createDefaultUiState();

  const addLog = (msg: string): void => {
    uiState.diagLogs.unshift(msg);
    if (uiState.diagLogs.length > 20) uiState.diagLogs.pop();
    const elLogs = doc.getElementById?.("sb-diag-logs") ?? lastDiagLogsEl;
    if (elLogs) {
      elLogs.textContent = uiState.diagLogs.join("\n") || "Sem eventos.";
    }
  };

  const render = (preserveScroll = false): void => {
    if (destroyed) return;
    if (preserveScroll) {
      onScheduleRender?.(true);
    }
    const res = renderSpecBoard(
      doc,
      root,
      currentState,
      {
        statusMessage: uiState.statusMessage,
        hostCapabilities: bridge.getHostCapabilities?.() ?? null,
        onRefresh: () => refresh(),
        onSelectFeature: (feat) => selectFeature(feat),
        onFocusFeature: () => focusFeature(),
        onFocusGate: (gateId) => focusGate(gateId),
        onApproveGate: (gateId) => approveGate(gateId),
        onAttachValidationErrors: () => attachValidationErrors(),
        onToggleAuxPane: (uri) => toggleAuxPane(uri),
        onSwitchTab: (tab, subTab) => setTab(tab, subTab),
        onSetTaskFilter: (filter) => setTaskFilter(filter),
        onSelectTask: (taskId) => selectTask(taskId),
        onToggleReqPreview: (key) => {
          uiState.expandedReqKey = uiState.expandedReqKey === key ? null : key;
          render(true);
        },
        onCopyDemo: (taskId) => copyDemo(taskId),
        onFocusTask: (taskId) => focusTask(taskId),
        onToggleAutoPoll: () => setAutoPoll(!uiState.autoPollEnabled),
        onSetMobileTaskView: (view) => {
          uiState.mobileTaskView = view;
          render(true);
        },
      },
      uiState,
    );
    lastPollCountEl = res.pollCountEl ?? null;
    lastDiagLogsEl = res.diagLogsEl ?? null;
    onAfterRender?.(preserveScroll);
  };

  const applyNewState = (nextState: SpecStateV1, isPoll: boolean): void => {
    const prevFeature = currentState?.feature;
    const switchedFeature = prevFeature !== undefined && prevFeature !== nextState.feature;
    const switchedWorkspace =
      currentState !== null && currentState.workspaceRoot !== nextState.workspaceRoot;
    const switchedContext = switchedFeature || switchedWorkspace;
    const nextSig = snapshotSignature(nextState);
    const unchanged =
      isPoll &&
      currentState !== null &&
      !switchedContext &&
      nextSig === uiState.lastSignature;

    currentState = nextState;
    activeWorkspaceRoot =
      typeof nextState.workspaceRoot === "string" && nextState.workspaceRoot.length > 0
        ? nextState.workspaceRoot
        : null;
    uiState.lastSignature = nextSig;

    if (switchedContext) {
      uiState.selectedTaskId = null;
      uiState.expandedReqKey = null;
      if (uiState.activeSubTab === "crossRepo" && nextState.crossRepo === null) {
        uiState.activeSubTab = "requirements";
      }
    }

    if (unchanged) {
      addLog(`poll #${uiState.pollCount} (${nextState.feature}, sem mudança)`);
      const pollEl = doc.getElementById?.("sb-poll-count") ?? lastPollCountEl;
      if (pollEl) {
        pollEl.textContent = `#${uiState.pollCount}`;
      }
      return;
    }

    addLog(`snapshot OK (${nextState.feature}, fase=${nextState.phase}, poll=${uiState.pollCount})`);
    render(!switchedContext && isPoll);
  };

  const setState = (payload: unknown): boolean => {
    const validated = validateSpecState(payload);
    if (!validated.ok) {
      uiState.statusMessage = validated.error;
      if (!currentState) {
        renderSpecBoard(doc, root, payload, { statusMessage: uiState.statusMessage }, uiState);
      } else {
        render(true);
      }
      return false;
    }
    uiState.statusMessage = "";
    applyNewState(validated.state, false);
    return true;
  };

  const setResult = (result: unknown): boolean => {
    const parsed = parseToolResultState(result);
    if (!parsed.ok) {
      uiState.statusMessage = parsed.error;
      if (!currentState) {
        renderSpecBoard(doc, root, null, { statusMessage: uiState.statusMessage }, uiState);
      } else {
        render(true);
      }
      return false;
    }
    uiState.statusMessage = "";
    applyNewState(parsed.state, false);
    return true;
  };

  const refresh = async (feature?: string): Promise<boolean> => {
    if (destroyed || uiState.pollInFlight) return false;
    const caps = bridge.getHostCapabilities?.();
    if (caps !== undefined && !caps.serverTools) {
      uiState.statusMessage = "Host atual não habilita serverTools.";
      render(true);
      return false;
    }
    uiState.pollInFlight = true;
    try {
      const targetFeature = feature ?? currentState?.feature;
      const args: Record<string, unknown> = {};
      if (targetFeature) {
        args.feature = targetFeature;
      }
      if (typeof activeWorkspaceRoot === "string" && activeWorkspaceRoot.length > 0) {
        args.workspace = activeWorkspaceRoot;
      }
      const result = await bridge.callServerTool({
        name: "get_spec_snapshot",
        arguments: args,
      });
      const parsed = parseToolResultState(result);
      if (!parsed.ok) {
        if (parsed.error.includes("WORKSPACE_NOT_ALLOWED")) {
          activeWorkspaceRoot = null;
        }
        uiState.statusMessage = parsed.error;
        if (!currentState) {
          renderSpecBoard(doc, root, null, { statusMessage: uiState.statusMessage }, uiState);
        } else {
          render(true);
        }
        return false;
      }
      uiState.pollCount += 1;
      uiState.statusMessage = "";
      applyNewState(parsed.state, true);
      return true;
    } catch {
      uiState.statusMessage = "Falha ao atualizar snapshot da spec.";
      render(true);
      return false;
    } finally {
      uiState.pollInFlight = false;
    }
  };

  const pollTick = async (): Promise<boolean> => {
    if (destroyed || !uiState.autoPollEnabled || currentState === null) return false;
    if (isVisible && !isVisible()) return false;
    return refresh();
  };

  const selectFeature = async (feature: string): Promise<boolean> => {
    if (!feature) return false;
    return refresh(feature);
  };

  const focusFeature = async (): Promise<{ ok: boolean; reason?: string }> => {
    if (destroyed || !currentState) return { ok: false, reason: "no_state" };
    const caps = bridge.getHostCapabilities?.();
    if (caps !== undefined && !caps.updateModelContext) {
      uiState.statusMessage = "Host atual não suporta updateModelContext.";
      render(true);
      return { ok: false, reason: "unsupported" };
    }
    const text = `Spec ${currentState.feature} | Fase: ${currentState.phase} | Validador: ${currentState.validatorPassed ? "PASS" : "FAIL"}`;
    try {
      await bridge.updateModelContext({ content: [{ type: "text", text }] });
      uiState.statusMessage = `Contexto atualizado para ${currentState.feature}.`;
      render(true);
      return { ok: true };
    } catch {
      uiState.statusMessage = "Erro ao atualizar contexto do modelo.";
      render(true);
      return { ok: false, reason: "error" };
    }
  };

  const focusGate = async (gateId: number): Promise<{ ok: boolean; reason?: string }> => {
    if (destroyed || !currentState) return { ok: false, reason: "no_state" };
    const gate = currentState.gates.find((g) => g.id === gateId);
    if (!gate) return { ok: false, reason: "gate_not_found" };
    const caps = bridge.getHostCapabilities?.();
    if (caps !== undefined && !caps.updateModelContext) {
      uiState.statusMessage = "Host atual não suporta updateModelContext.";
      render(true);
      return { ok: false, reason: "unsupported" };
    }
    const text = `Spec ${currentState.feature} | ${gate.label} (${gate.phase}) | sensor=${gate.sensor} | human=${gate.human}`;
    try {
      await bridge.updateModelContext({ content: [{ type: "text", text }] });
      uiState.statusMessage = `Contexto atualizado para ${gate.label}.`;
      render(true);
      return { ok: true };
    } catch {
      uiState.statusMessage = "Erro ao atualizar contexto do gate.";
      render(true);
      return { ok: false, reason: "error" };
    }
  };

  const attachValidationErrors = async (): Promise<{ ok: boolean; reason?: string }> => {
    if (destroyed || !currentState) return { ok: false, reason: "no_state" };
    const caps = bridge.getHostCapabilities?.();
    if (caps !== undefined && !caps.updateModelContext) {
      uiState.statusMessage = "Host atual não suporta updateModelContext.";
      render(true);
      return { ok: false, reason: "unsupported" };
    }
    const summary = currentState.validationErrors
      .slice(0, 10)
      .map((e) => `${e.file}${e.line !== null ? `:${e.line}` : ""} ${e.message}`)
      .join("; ");
    const text = `Erros validate_spec.py em ${currentState.feature}: ${summary || "SPEC INVALID"}`;
    try {
      await bridge.updateModelContext({ content: [{ type: "text", text }] });
      uiState.statusMessage = "Erros de validação anexados ao contexto.";
      addLog("updateModelContext: erros anexados ao contexto");
      render(true);
      return { ok: true };
    } catch {
      uiState.statusMessage = "Erro ao anexar erros ao contexto.";
      render(true);
      return { ok: false, reason: "error" };
    }
  };

  const focusTask = async (taskId: string): Promise<{ ok: boolean; reason?: string }> => {
    if (destroyed || !currentState) return { ok: false, reason: "no_state" };
    const task = currentState.tasks.find((t) => t.id === taskId);
    if (!task) return { ok: false, reason: "task_not_found" };
    const caps = bridge.getHostCapabilities?.();
    if (caps !== undefined && !caps.updateModelContext) {
      uiState.statusMessage = "Host atual não suporta updateModelContext.";
      render(true);
      return { ok: false, reason: "unsupported" };
    }
    const text = `Tarefa ${task.id} (${task.title}) | Status: ${task.status} | Executor: ${task.executor} | Requisitos: ${task.requirements.join(", ") || "n/a"}`;
    try {
      await bridge.updateModelContext({ content: [{ type: "text", text }] });
      uiState.statusMessage = `Tarefa ${task.id} anexada ao contexto.`;
      render(true);
      return { ok: true };
    } catch {
      uiState.statusMessage = "Erro ao anexar tarefa ao contexto.";
      render(true);
      return { ok: false, reason: "error" };
    }
  };

  const toggleAuxPane = async (uri?: string): Promise<{ ok: boolean; fallback: boolean }> => {
    if (destroyed) return { ok: false, fallback: true };
    try {
      const res = await bridge.request(
        {
          method: "com.google.antigravity/toggle-aux-pane",
          params: uri ? { tabType: "fileView", uri } : {},
        },
        AuxPaneResultSchema,
      );
      if (res && res.isError) {
        uiState.statusMessage = "Painel auxiliar indisponível neste host (fallback ativo).";
        render(true);
        return { ok: false, fallback: true };
      }
      uiState.statusMessage = uri ? `Painel auxiliar alternado para ${uri}.` : "Painel auxiliar alternado.";
      render(true);
      return { ok: true, fallback: false };
    } catch {
      uiState.statusMessage = "Painel auxiliar não suportado neste host (fallback ativo).";
      render(true);
      return { ok: false, fallback: true };
    }
  };

  const approveGate = async (
    gateId: number,
  ): Promise<{ sent: boolean; blocked: boolean; reason?: string }> => {
    if (destroyed || !currentState) {
      return { sent: false, blocked: true, reason: "no_state" };
    }
    if (currentState.validatorPassed !== true) {
      uiState.statusMessage = "Envio bloqueado: validador da spec está vermelho.";
      render(true);
      return { sent: false, blocked: true, reason: "validator_failed" };
    }
    const gate = currentState.gates.find((g) => g.id === gateId);
    if (!gate) {
      return { sent: false, blocked: true, reason: "gate_not_found" };
    }
    if (gate.sensor !== "pass") {
      uiState.statusMessage = `Envio bloqueado: sensor do ${gate.label} ainda não está em pass (${gate.sensor}).`;
      render(true);
      return { sent: false, blocked: true, reason: "gate_sensor_not_pass" };
    }
    const caps = bridge.getHostCapabilities?.();
    if (caps !== undefined && !caps.message) {
      uiState.statusMessage = "Host atual não habilita sendMessage.";
      render(true);
      return { sent: false, blocked: false, reason: "unsupported" };
    }
    try {
      const res = await bridge.sendMessage({
        role: "user",
        content: [
          {
            type: "text",
            text: `Aprovar ${gate.label} da spec "${currentState.feature}" (fase ${currentState.phase}, sensor=${gate.sensor}).`,
          },
        ],
      });
      if (res && res.isError) {
        uiState.statusMessage = "Host recusou a mensagem de aprovação.";
        render(true);
        return { sent: false, blocked: false, reason: "host_rejected" };
      }
      uiState.statusMessage = `Aprovação solicitada para ${gate.label}.`;
      render(true);
      return { sent: true, blocked: false };
    } catch {
      uiState.statusMessage = "Falha ao enviar aprovação de gate.";
      render(true);
      return { sent: false, blocked: false, reason: "error" };
    }
  };

  const setTab = (tab: TabId, subTab?: SpecsSubTab): void => {
    if (destroyed) return;
    uiState.activeTab = tab;
    if (subTab !== undefined) {
      uiState.activeSubTab =
        subTab === "crossRepo" && currentState?.crossRepo === null ? "requirements" : subTab;
    }
    render(false);
  };

  const setTaskFilter = (filter: TaskFilter): void => {
    if (destroyed) return;
    uiState.taskFilter = filter;
    render(true);
  };

  const selectTask = (taskId: string | null): void => {
    if (destroyed) return;
    uiState.selectedTaskId = taskId;
    render(true);
  };

  const copyDemo = async (taskId: string): Promise<{ ok: boolean; reason?: string }> => {
    if (destroyed || !currentState) return { ok: false, reason: "no_state" };
    const task = currentState.tasks.find((t) => t.id === taskId);
    if (!task || !task.demo) return { ok: false, reason: "no_demo" };
    if (!clipboard || typeof clipboard.writeText !== "function") {
      uiState.statusMessage = "Área de transferência indisponível neste host.";
      addLog(`copyDemo ${taskId}: clipboard indisponível`);
      render(true);
      return { ok: false, reason: "unsupported" };
    }
    try {
      await clipboard.writeText(task.demo);
      uiState.copiedTaskId = task.id;
      uiState.statusMessage = `Comando da tarefa ${task.id} copiado.`;
      addLog(`copyDemo ${task.id}: copiado`);
      render(true);
      return { ok: true };
    } catch {
      uiState.statusMessage = "Área de transferência bloqueada pelo sandbox do iframe.";
      addLog(`copyDemo ${task.id}: bloqueado pelo sandbox`);
      render(true);
      return { ok: false, reason: "blocked" };
    }
  };

  const handleKeydown = (ev: KeydownEventLike): void => {
    if (destroyed) return;
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const tag = (ev.target?.tagName ?? doc.activeElement?.tagName ?? "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (ev.key === "1") setTab("overview");
    else if (ev.key === "2") setTab("tasks");
    else if (ev.key === "3") setTab("specs");
    else if (ev.key === "4") setTab("progress");
  };

  const setAutoPoll = (enabled: boolean): void => {
    if (destroyed) return;
    uiState.autoPollEnabled = enabled;
    addLog(enabled ? "Auto-poll 2000ms ativado." : "Auto-poll pausado.");
    render(true);
  };

  const destroy = (): void => {
    destroyed = true;
    currentState = null;
    activeWorkspaceRoot = null;
    lastPollCountEl = null;
    lastDiagLogsEl = null;
  };

  if (options.initialState !== undefined) {
    setState(options.initialState);
  }

  return {
    getState: () => currentState,
    getUiState: () => ({ ...uiState, diagLogs: [...uiState.diagLogs] }),
    setState,
    setResult,
    refresh,
    pollTick,
    selectFeature,
    focusFeature,
    focusGate,
    attachValidationErrors,
    toggleAuxPane,
    approveGate,
    setTab,
    setTaskFilter,
    selectTask,
    copyDemo,
    handleKeydown,
    setAutoPoll,
    destroy,
  };
}
