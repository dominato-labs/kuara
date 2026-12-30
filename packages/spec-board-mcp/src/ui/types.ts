import type { z } from "zod";
import type { SpecStateV1 } from "../types.ts";
import type { DagElementLike, DagEventLike } from "./dag.ts";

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
