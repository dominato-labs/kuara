import type { SpecStateV1 } from "../types.ts";
import {
  asSvgDoc,
  el,
  renderBadge,
  renderDot,
  renderSectionHeading,
  renderWaitingHumanBanner,
} from "./dom.ts";
import { createEmblem, createIcon } from "./icons.ts";
import type {
  DomDocumentLike,
  DomElementLike,
  NormalizedSyncLedger,
  RenderActions,
  SpecBoardUiState,
} from "./types.ts";

export function renderProgressTab<TNode, TEl extends DomElementLike<TNode> & TNode>(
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
