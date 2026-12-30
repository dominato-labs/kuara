import { z } from "zod";
import type { SpecStateV1 } from "../types.ts";
import { renderSpecBoard } from "./shell.ts";
import {
  createDefaultUiState,
  parseToolResultState,
  snapshotSignature,
  validateSpecState,
} from "./state.ts";
import type {
  ClipboardLike,
  DomDocumentLike,
  DomElementLike,
  KeydownEventLike,
  SpecBoardBridge,
  SpecBoardController,
  SpecBoardUiState,
  SpecsSubTab,
  TabId,
  TaskFilter,
} from "./types.ts";

const AuxPaneResultSchema = z.object({ isError: z.boolean().optional() }).passthrough();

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
