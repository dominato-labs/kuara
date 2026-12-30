import { el } from "./dom.ts";
import { renderStickyHeader } from "./header.ts";
import { createDefaultUiState, normalizeSyncLedger, validateSpecState } from "./state.ts";
import { renderOverviewTab } from "./tab-overview.ts";
import { renderProgressTab } from "./tab-progress.ts";
import { renderSpecsTab } from "./tab-specs.ts";
import { renderTasksTab } from "./tab-tasks.ts";
import type {
  DomDocumentLike,
  DomElementLike,
  RenderActions,
  RenderResult,
  SpecBoardUiState,
  TabId,
} from "./types.ts";

export type {
  ClipboardLike,
  DomDocumentLike,
  DomElementLike,
  KeydownEventLike,
  MobileTaskView,
  NormalizedSyncLedger,
  NormalizedSyncParticipant,
  RenderActions,
  RenderResult,
  SpecBoardBridge,
  SpecBoardController,
  SpecBoardUiState,
  SpecsSubTab,
  SpecValidationResult,
  TabId,
  TaskFilter,
} from "./types.ts";
export {
  createDefaultUiState,
  normalizeParticipant,
  normalizeSyncLedger,
  parseToolResultState,
  snapshotSignature,
  validateSpecState,
} from "./state.ts";
export { formatUiWorkspaceLine } from "./dom.ts";
export { createSpecBoardController } from "./controller.ts";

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
