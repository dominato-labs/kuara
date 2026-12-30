import type { SpecStateV1 } from "../types.ts";
import {
  asSvgDoc,
  el,
  formatUiWorkspaceLine,
  makeButton,
  phaseIconName,
  renderDot,
  renderRiskTierBadge,
} from "./dom.ts";
import { createEmblem, createIcon, type IconName } from "./icons.ts";
import type {
  DomDocumentLike,
  DomElementLike,
  NormalizedSyncLedger,
  RenderActions,
  SpecBoardUiState,
  TabId,
} from "./types.ts";

export function renderStickyHeader<TNode, TEl extends DomElementLike<TNode> & TNode>(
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
