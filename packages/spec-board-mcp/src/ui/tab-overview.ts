import type { CrossRepo, RiskTier, SpecGate, SpecStateV1 } from "../types.ts";
import { renderDagSvg } from "./dag.ts";
import {
  asSvgDoc,
  el,
  makeButton,
  phaseIconName,
  renderBadge,
  renderDot,
  renderRiskTierBadge,
  renderSectionHeading,
  renderWaitingHumanBanner,
} from "./dom.ts";
import { createEmblem, createIcon, type IconName } from "./icons.ts";
import type {
  DomDocumentLike,
  DomElementLike,
  NormalizedSyncLedger,
  RenderActions,
  SpecBoardUiState,
} from "./types.ts";

export function renderHeroDecision<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

export function renderGateRow<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

export function renderRiskTierPanel<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

export function renderCrossRepoSummaryCard<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

export function renderOverviewTab<TNode, TEl extends DomElementLike<TNode> & TNode>(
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
