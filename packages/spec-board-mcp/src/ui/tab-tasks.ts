import type { SpecStateV1, SpecTask } from "../types.ts";
import { renderDagSvg } from "./dag.ts";
import {
  asSvgDoc,
  buildHighlightedEarsParagraph,
  el,
  makeButton,
  renderBadge,
  taskStatusBadge,
} from "./dom.ts";
import { createEmblem, createIcon, type EmblemTone } from "./icons.ts";
import type {
  DomDocumentLike,
  DomElementLike,
  RenderActions,
  SpecBoardUiState,
  TaskFilter,
} from "./types.ts";

export function findCriterion(s: SpecStateV1, reqId: string) {
  for (const req of s.requirements) {
    for (const crit of req.criteria) {
      if (crit.id === reqId) return crit;
    }
  }
  return null;
}

export function renderTaskInspector<TNode, TEl extends DomElementLike<TNode> & TNode>(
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

export function renderTasksTab<TNode, TEl extends DomElementLike<TNode> & TNode>(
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
