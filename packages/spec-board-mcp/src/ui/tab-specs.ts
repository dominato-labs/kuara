import type { SpecStateV1 } from "../types.ts";
import {
  appendText,
  asSvgDoc,
  buildHighlightedEarsParagraph,
  el,
  makeButton,
  renderBadge,
  renderSectionHeading,
} from "./dom.ts";
import { createIcon, type IconName } from "./icons.ts";
import type {
  DomDocumentLike,
  DomElementLike,
  RenderActions,
  SpecBoardUiState,
  SpecsSubTab,
} from "./types.ts";

export function renderSpecsTab<TNode, TEl extends DomElementLike<TNode> & TNode>(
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
