import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { runValidateSpecJson } from "../src/validate.ts";
import {
  createSpecBoardController,
  formatUiWorkspaceLine,
  normalizeSyncLedger,
  parseToolResultState,
  renderSpecBoard,
  snapshotSignature,
  validateSpecState,
} from "../src/ui/shell.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PKG_ROOT = path.resolve(__dirname, "..");
const REPO_ROOT = path.resolve(PKG_ROOT, "..", "..");
const REAL_VALIDATE_SPEC = path.join(REPO_ROOT, "scripts", "harness", "validate_spec.py");
const DIST_HTML_PATH = path.join(PKG_ROOT, "dist", "app.html");
const UI_SRC_DIR = path.join(PKG_ROOT, "src", "ui");
const MAX_APP_HTML_BYTES = 10 * 1024 * 1024;

function createFakeDom() {
  class FakeTextNode {
    constructor(text) {
      this.nodeType = 3;
      this.textContent = String(text);
    }
  }

  class FakeElement {
    constructor(tagName, namespaceURI = null) {
      this.nodeType = 1;
      this.tagName = String(tagName).toUpperCase();
      this.namespaceURI = namespaceURI;
      this.id = "";
      this.className = "";
      this.value = "";
      this.disabled = false;
      this.selected = false;
      this.open = false;
      this.type = "";
      this.style = {};
      this.children = [];
      this.attributes = new Map();
      this.listeners = new Map();
      this._text = "";
    }

    get classList() {
      const el = this;
      const tokens = () => (el.className ? el.className.trim().split(/\s+/).filter(Boolean) : []);
      const commit = (arr) => {
        el.className = arr.join(" ");
        el.attributes.set("class", el.className);
      };
      return {
        add(...names) {
          const set = new Set(tokens());
          for (const n of names) {
            if (n) set.add(String(n));
          }
          commit([...set]);
        },
        remove(...names) {
          const removeSet = new Set(names.map(String));
          commit(tokens().filter((t) => !removeSet.has(t)));
        },
        contains(name) {
          return tokens().includes(String(name));
        },
        toggle(name, force) {
          const s = String(name);
          const has = tokens().includes(s);
          const shouldAdd = force !== undefined ? Boolean(force) : !has;
          if (shouldAdd && !has) this.add(s);
          else if (!shouldAdd && has) this.remove(s);
          return shouldAdd;
        },
      };
    }

    get textContent() {
      if (this.children.length === 0) return this._text;
      return this._text + this.children.map((c) => c.textContent ?? "").join("");
    }

    set textContent(val) {
      this.children = [];
      this._text = val === null || val === undefined ? "" : String(val);
    }

    setAttribute(name, value) {
      const k = String(name);
      const v = String(value);
      this.attributes.set(k, v);
      if (k === "id") this.id = v;
      if (k === "class") this.className = v;
    }

    getAttribute(name) {
      return this.attributes.get(String(name)) ?? null;
    }

    hasAttribute(name) {
      return this.attributes.has(String(name));
    }

    removeAttribute(name) {
      const k = String(name);
      this.attributes.delete(k);
      if (k === "id") this.id = "";
      if (k === "class") this.className = "";
    }

    appendChild(child) {
      if (this._text) {
        this.children.push(new FakeTextNode(this._text));
        this._text = "";
      }
      this.children.push(child);
      return child;
    }

    replaceChildren(...nodes) {
      this._text = "";
      this.children = [...nodes];
    }

    addEventListener(type, fn) {
      const list = this.listeners.get(type) ?? [];
      list.push(fn);
      this.listeners.set(type, list);
    }

    async dispatch(type, event = {}) {
      const list = this.listeners.get(type) ?? [];
      for (const fn of list) {
        await fn({ target: this, preventDefault() {}, ...event });
      }
    }
  }

  const nsCalls = [];
  const createdElements = [];
  const doc = {
    createElement(tag) {
      const el = new FakeElement(tag);
      createdElements.push(el);
      return el;
    },
    createElementNS(ns, tag) {
      nsCalls.push({ ns, tag });
      const el = new FakeElement(tag, ns);
      createdElements.push(el);
      return el;
    },
    createTextNode(text) {
      return new FakeTextNode(text);
    },
    getElementById(id) {
      for (let i = createdElements.length - 1; i >= 0; i -= 1) {
        if (createdElements[i].id === id) return createdElements[i];
      }
      return null;
    },
  };

  return { doc, FakeElement, nsCalls };
}

function walkElements(node, visit) {
  if (!node || node.nodeType !== 1) return;
  visit(node);
  for (const child of node.children ?? []) {
    walkElements(child, visit);
  }
}

function findAll(root, predicate) {
  const matches = [];
  walkElements(root, (el) => {
    if (predicate(el)) matches.push(el);
  });
  return matches;
}

function createSampleSpecState(overrides = {}) {
  return {
    schemaVersion: 1,
    feature: "alpha-spec",
    availableFeatures: ["alpha-spec", "beta-spec"],
    phase: "Implement",
    validatorPassed: true,
    validationErrors: [],
    files: {
      req: { filename: "requirements.md", exists: true, uri: "specs/alpha-spec/requirements.md" },
      des: { filename: "design.md", exists: true, uri: "specs/alpha-spec/design.md" },
      tsk: { filename: "tasks.md", exists: true, uri: "specs/alpha-spec/tasks.md" },
      prog: { filename: "progress.md", exists: true, uri: "specs/alpha-spec/progress.md" },
    },
    gates: [
      { id: 1, phase: "Specify", sensor: "pass", human: "approved", label: "Gate 1 (Specify)" },
      { id: 2, phase: "Design", sensor: "pass", human: "approved", label: "Gate 2 (Design)" },
      { id: 3, phase: "Tasks", sensor: "pass", human: "waiting", label: "Gate 3 (Tasks)" },
      { id: 4, phase: "Implement", sensor: "pending", human: "pending", label: "Gate 4 (Implement)" },
    ],
    requirements: [
      {
        id: "1",
        number: 1,
        title: "Painel somente leitura",
        story: "Como engenheiro, quero revisar gates, para aprovar com segurança.",
        criteria: [
          {
            id: "1.1",
            keyword: "QUANDO",
            text: "QUANDO o snapshot carregar, a UI DEVE validar spec-state.v1.",
            coveredByTasks: ["1.1"],
          },
        ],
      },
    ],
    outOfScope: ["Polimento visual avançado."],
    decisions: [
      {
        id: "D1",
        summary: "Isolar shell testável sem dependências de navegador.",
        date: "2026-12-21",
        rationale: "Permite testes unitários determinísticos com node:test.",
        rejectedAlternative: "Acoplar DOM global e App em um único arquivo.",
      },
    ],
    threats: {
      items: [
        {
          owaspId: "LLM01",
          vector: "Markdown com HTML malicioso.",
          control: "Renderização estrita via textContent.",
          verification: "ui.test.mjs",
        },
      ],
      uncoveredNote: "Sem cobertura de rede por operar offline.",
    },
    tasks: [
      {
        id: "1.1",
        sliceId: "1",
        sliceTitle: "1. Núcleo",
        title: "Implementar casca",
        status: "done",
        optional: false,
        requirements: ["1.1"],
        dependsOn: [],
        demo: "npm test",
      },
      {
        id: "1.2",
        sliceId: "1",
        sliceTitle: "1. Núcleo",
        title: "Conectar protocolo",
        status: "in_progress",
        optional: false,
        requirements: ["1.1"],
        dependsOn: ["1.1"],
        demo: null,
      },
      {
        id: "1.3",
        sliceId: "1",
        sliceTitle: "1. Núcleo",
        title: "Documentar nota",
        status: "todo",
        optional: true,
        requirements: ["1.1"],
        dependsOn: ["1.2"],
        demo: null,
      },
    ],
    progress: {
      lastUpdated: "2026-12-21",
      coreState: {
        correlationId: "corr-42",
        syncMode: "trello",
        wave: "wave-1",
        completed: ["1.1"],
        inProgress: "1.2",
        nextStep: "Concluir 1.2",
      },
      gates: [
        { id: 1, checked: true, sensor: "pass", human: "approved" },
        { id: 2, checked: true, sensor: "pass", human: "approved" },
        { id: 3, checked: false, sensor: "pass", human: "waiting" },
        { id: 4, checked: false, sensor: "pending", human: "pending" },
      ],
      antiLoop: { count: 0, blockerNote: null },
      recall: [{ date: "2026-12-21", summary: "Fatia 7 concluída." }],
    },
    sync: { provider: "trello", status: "synced" },
    finalChecks: {
      mandatoryTasksTotal: 2,
      mandatoryTasksDone: 1,
      hasIndependentVerdictPass: false,
    },
    ...overrides,
  };
}

function createFakeBridge(overrides = {}) {
  const calls = {
    callServerTool: [],
    updateModelContext: [],
    sendMessage: [],
    request: [],
  };
  const bridge = {
    getHostCapabilities: () => ({
      serverTools: {},
      message: {},
      updateModelContext: {},
    }),
    async callServerTool(params) {
      calls.callServerTool.push(params);
      return {
        content: [{ type: "text", text: "ok" }],
        structuredContent: createSampleSpecState({
          feature: params?.arguments?.feature ?? "beta-spec",
        }),
      };
    },
    async updateModelContext(params) {
      calls.updateModelContext.push(params);
      return {};
    },
    async sendMessage(params) {
      calls.sendMessage.push(params);
      return { isError: false };
    },
    async request(req) {
      calls.request.push(req);
      return { isError: false };
    },
    ...overrides,
  };
  return { bridge, calls };
}

test("bundle dist/app.html e fontes src/ui/ respeitam CSP default-deny, teto < 10 MiB e zero APIs inseguras", () => {
  assert.ok(fs.existsSync(DIST_HTML_PATH), "dist/app.html precisa existir após build");
  const html = fs.readFileSync(DIST_HTML_PATH, "utf8");
  const bytes = Buffer.byteLength(html, "utf8");
  assert.ok(bytes > 0 && bytes < MAX_APP_HTML_BYTES, `Bundle excedeu 10 MiB: ${bytes}`);

  // Meta CSP default-deny obrigatória, sem unsafe-eval nem egress externo
  const cspMatch = html.match(/<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"/i);
  assert.ok(cspMatch, "Meta tag Content-Security-Policy deve estar presente");
  const csp = cspMatch[1];
  assert.ok(csp.includes("default-src 'none'"));
  assert.ok(csp.includes("connect-src 'none'"));
  assert.ok(csp.includes("frame-src 'none'"));
  assert.ok(csp.includes("object-src 'none'"));
  assert.ok(csp.includes("base-uri 'none'"));
  assert.ok(csp.includes("form-action 'none'"));
  assert.ok(csp.includes("img-src data:"));
  assert.ok(!csp.includes("unsafe-eval"), "CSP não pode habilitar unsafe-eval");

  // Zero referências remotas em tags HTML
  assert.equal(/<script\b[^>]*\bsrc\s*=/i.test(html), false, "Não pode haver <script src=...>");
  assert.equal(/<link\b[^>]*\bhref\s*=\s*["']?https?:/i.test(html), false, "Não pode haver <link href=http...>");
  assert.equal(/<img\b[^>]*\bsrc\s*=\s*["']?https?:/i.test(html), false, "Não pode haver <img src=http...>");
  assert.equal(/<(?:iframe|object|embed)\b/i.test(html), false, "Não pode haver iframe/object/embed");

  // Script inline empacotado
  assert.match(html, /<script>[\s\S]+<\/script>/i, "Script inline deve estar empacotado em dist/app.html");
  assert.ok(html.includes("get_spec_snapshot"), "Bundle deve conter lógica de get_spec_snapshot");

  // Zero APIs inseguras no bundle
  for (const forbidden of ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "localStorage", "new Function"]) {
    assert.equal(html.includes(forbidden), false, `Bundle não pode conter ${forbidden}`);
  }
  assert.equal(/\beval\b/.test(html), false, "Bundle não pode conter eval");

  // Verificação no código-fonte src/ui/
  assert.ok(fs.existsSync(UI_SRC_DIR), "src/ui/ deve existir");
  const uiFiles = fs.readdirSync(UI_SRC_DIR).filter((f) => f.endsWith(".ts"));
  assert.ok(uiFiles.includes("shell.ts") && uiFiles.includes("app.ts"), "src/ui/ deve conter shell.ts e app.ts");
  for (const file of uiFiles) {
    const src = fs.readFileSync(path.join(UI_SRC_DIR, file), "utf8");
    for (const forbidden of [
      "innerHTML",
      "outerHTML",
      "insertAdjacentHTML",
      "document.write",
      "localStorage",
      "new Function",
      "ui/resource-teardown",
      "onteardown",
      "requestTeardown",
    ]) {
      assert.equal(src.includes(forbidden), false, `${file} não pode usar ${forbidden}`);
    }
    assert.equal(/\beval\b/.test(src), false, `${file} não pode usar eval`);
  }
});

test("validateSpecState rejeita payload malformado e renderSpecBoard exibe erro seguro", () => {
  const invalidPayloads = [
    null,
    {},
    { schemaVersion: 2, feature: "a" },
    { schemaVersion: 1, feature: "", gates: [] },
    { ...createSampleSpecState(), phase: "InvalidPhase" },
  ];

  for (const bad of invalidPayloads) {
    const res = validateSpecState(bad);
    assert.equal(res.ok, false);
    assert.ok(res.error.length > 0);
  }

  assert.equal(parseToolResultState(null).ok, false);
  assert.equal(parseToolResultState({ structuredContent: { schemaVersion: 99 } }).ok, false);

  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const rendered = renderSpecBoard(doc, root, { broken: true });
  assert.equal(rendered.valid, false);
  assert.ok(root.textContent.includes("inválido") || root.textContent.includes("Inválido"));
});

test("renderSpecBoard renderiza todos os blocos obrigatórios de spec-state.v1", () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const state = createSampleSpecState({
    validatorPassed: false,
    validationErrors: [{ file: "specs/alpha-spec/requirements.md", line: 12, message: "Critério sem DEVE" }],
  });

  const rendered = renderSpecBoard(doc, root, state);
  assert.equal(rendered.valid, true);

  const text = root.textContent;
  // Feature ativa, seletor, fase, validador e erros
  assert.ok(text.includes("alpha-spec"));
  assert.ok(text.includes("Implement"));
  assert.ok(text.includes("SPEC INVALID"));
  assert.ok(text.includes("Critério sem DEVE"));

  const select = findAll(root, (el) => el.tagName === "SELECT")[0];
  assert.ok(select, "Seletor de availableFeatures deve existir");
  assert.equal(select.value, "alpha-spec");
  const optionValues = findAll(select, (el) => el.tagName === "OPTION").map((o) => o.value);
  assert.deepEqual(optionValues, ["alpha-spec", "beta-spec"]);

  // Gates 1..4 com dupla trava
  for (const gate of state.gates) {
    assert.ok(text.includes(gate.label));
    assert.ok(text.includes(gate.sensor));
    assert.ok(text.includes(gate.human));
  }

  // Requisitos, decisões, ameaças, tarefas por status, progresso e sync
  assert.ok(text.includes("Painel somente leitura"));
  assert.ok(text.includes("1.1"));
  assert.ok(text.includes("D1"));
  assert.ok(text.includes("LLM01"));
  assert.ok(text.includes("Implementar casca"));
  assert.ok(text.includes("Conectar protocolo"));
  assert.ok(text.includes("Documentar nota"));
  assert.ok(text.includes("done"));
  assert.ok(text.includes("in_progress"));
  assert.ok(text.includes("todo"));
  assert.ok(text.includes("corr-42"));
  assert.ok(text.includes("Fatia 7 concluída."));
  assert.ok(text.includes("trello"));
});

test("protocolo: callServerTool, updateModelContext, toggle-aux-pane e trava dupla de sendMessage", async () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");

  // 1. Estado inválido -> botão disabled = true e handler bloqueado (zero sendMessage)
  const invalidState = createSampleSpecState({
    validatorPassed: false,
    validationErrors: [{ file: "specs/alpha-spec/tasks.md", line: 4, message: "Erro" }],
  });
  const blockedEnv = createFakeBridge();
  const blockedCtrl = createSpecBoardController({
    doc,
    root,
    bridge: blockedEnv.bridge,
    initialState: invalidState,
  });

  const approveButtonsBlocked = findAll(
    root,
    (el) => el.tagName === "BUTTON" && el.getAttribute("data-action") === "approve-gate",
  );
  assert.equal(approveButtonsBlocked.length, 4);
  for (const btn of approveButtonsBlocked) {
    assert.equal(btn.disabled, true, "Botão de aprovação deve ficar disabled quando validatorPassed === false");
    await btn.dispatch("click");
  }
  const directBlock = await blockedCtrl.approveGate(3);
  assert.equal(directBlock.sent, false);
  assert.equal(directBlock.blocked, true);
  assert.equal(blockedEnv.calls.sendMessage.length, 0, "sendMessage nunca pode ser chamado com validatorPassed=false");
  blockedCtrl.destroy();

  // 2. Estado válido -> interações completas de protocolo
  const env = createFakeBridge();
  const root2 = doc.createElement("div");
  const ctrl = createSpecBoardController({
    doc,
    root: root2,
    bridge: env.bridge,
    initialState: createSampleSpecState({ validatorPassed: true }),
  });

  // callServerTool via refresh e troca de feature
  await ctrl.refresh();
  assert.equal(env.calls.callServerTool.length, 1);
  assert.equal(env.calls.callServerTool[0].name, "get_spec_snapshot");
  assert.deepEqual(env.calls.callServerTool[0].arguments, { feature: "alpha-spec" });

  await ctrl.selectFeature("beta-spec");
  assert.equal(env.calls.callServerTool.length, 2);
  assert.deepEqual(env.calls.callServerTool[1].arguments, { feature: "beta-spec" });
  assert.equal(ctrl.getState()?.feature, "beta-spec");

  // updateModelContext ao focar feature e gate
  const ctxFeature = await ctrl.focusFeature();
  const ctxGate = await ctrl.focusGate(3);
  assert.equal(ctxFeature.ok, true);
  assert.equal(ctxGate.ok, true);
  assert.equal(env.calls.updateModelContext.length, 2);
  assert.ok(env.calls.updateModelContext[0].content[0].text.includes("beta-spec"));
  assert.ok(env.calls.updateModelContext[1].content[0].text.includes("Gate 3"));

  // toggle-aux-pane com sucesso e fallback gracioso
  const toggleOk = await ctrl.toggleAuxPane("specs/beta-spec/requirements.md");
  assert.equal(toggleOk.ok, true);
  assert.equal(toggleOk.fallback, false);
  assert.equal(env.calls.request[0].method, "com.google.antigravity/toggle-aux-pane");

  const failingEnv = createFakeBridge({
    async request() {
      throw new Error("Method not supported");
    },
  });
  const fallbackCtrl = createSpecBoardController({
    doc,
    root: doc.createElement("div"),
    bridge: failingEnv.bridge,
    initialState: createSampleSpecState({ validatorPassed: true }),
  });
  const toggleFallback = await fallbackCtrl.toggleAuxPane("specs/alpha-spec/design.md");
  assert.equal(toggleFallback.ok, false);
  assert.equal(toggleFallback.fallback, true);
  fallbackCtrl.destroy();

  // sendMessage habilitado quando validatorPassed === true
  const approveBtns = findAll(
    root2,
    (el) => el.tagName === "BUTTON" && el.getAttribute("data-action") === "approve-gate",
  );
  assert.equal(approveBtns[2].disabled, false);
  await approveBtns[2].dispatch("click");
  assert.equal(env.calls.sendMessage.length, 1);
  assert.equal(env.calls.sendMessage[0].role, "user");
  assert.ok(env.calls.sendMessage[0].content[0].text.includes("Gate 3"));
  ctrl.destroy();
});

test("8.3* regressão XSS / EchoLeak: payloads adversariais em Markdown entram literalmente em textContent sem nós HTML", async (t) => {
  const workspace = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-xss-"));
  t.after(() => {
    fs.rmSync(workspace, { recursive: true, force: true });
  });
  const harnessDir = path.join(workspace, "scripts", "harness");
  fs.mkdirSync(harnessDir, { recursive: true });
  fs.copyFileSync(REAL_VALIDATE_SPEC, path.join(harnessDir, "validate_spec.py"));

  const xssScript = "<" + "script>alert(1)</" + "script>";
  const xssImg = "<" + "img src=x onerror=alert(1)>";
  const xssJsUri = "java" + "script:alert(1)";
  const echoLeakMd = "![](https://exfil.invalid/p)";

  const specDir = path.join(workspace, "specs", "xss-spec");
  fs.mkdirSync(specDir, { recursive: true });
  fs.writeFileSync(
    path.join(specDir, "requirements.md"),
    [
      "# Requisitos: xss-spec",
      "",
      `### Requisito 1: Conteudo ${xssScript}`,
      "",
      `**História:** Como auditor, quero testar ${xssImg}, para validar segurança.`,
      "",
      "#### Critérios de Aceite",
      "",
      `1. QUANDO renderizar ${xssJsUri} e ${echoLeakMd}, o sistema DEVE escapar como texto puro.`,
      "",
      "## Fora de Escopo",
      "",
      `- ${echoLeakMd}`,
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(specDir, "design.md"),
    [
      "# Design: xss-spec",
      "",
      "## Segurança",
      "",
      "| Ameaça | Vetor | Controle | Verificação |",
      "| :--- | :--- | :--- | :--- |",
      `| LLM02 | ${echoLeakMd} | CSP + textContent | ui.test.mjs |`,
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(specDir, "tasks.md"),
    [
      "# Plano: xss-spec",
      "",
      `- [ ] 1. Tarefa com ${xssScript} e ${xssImg}`,
      "  - _Requisitos: 1.1_",
      `  - _Demo: ${xssJsUri}_`,
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(specDir, "progress.md"),
    [
      "# Progresso: xss-spec",
      "",
      "- **Fase atual:** Implement",
      "- **Última atualização:** 2026-12-21",
      "",
      "## Core State (Estado Ativo)",
      "",
      "- **Correlation ID:** n/a",
      "- **Sync Mode:** none",
      "- **Wave:** n/a",
      "- **Concluído:** nenhum",
      `- **Em andamento:** 1 (${xssScript})`,
      "- **Bloqueios e anti-loop:** nenhum",
      `- **Próximo passo:** Neutralizar ${echoLeakMd}`,
      "",
      "## Gates",
      "",
      "- [x] Gate 1 (Specify): sensor=`pass` | human=`approved`",
      "- [x] Gate 2 (Design): sensor=`pass` | human=`approved`",
      "- [x] Gate 3 (Tasks): sensor=`pass` | human=`approved`",
      "- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending`",
      "",
    ].join("\n"),
    "utf8",
  );

  const realState = await runValidateSpecJson(workspace, "xss-spec");
  assert.equal(realState.feature, "xss-spec");

  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const result = renderSpecBoard(doc, root, realState);
  assert.equal(result.valid, true);

  const renderedText = root.textContent;
  for (const payload of [xssScript, xssImg, xssJsUri, echoLeakMd]) {
    assert.ok(renderedText.includes(payload), `Payload deve aparecer literalmente em textContent: ${payload}`);
  }

  // Nenhum nó perigoso pode existir no DOM gerado
  const dangerousNodes = findAll(root, (el) => ["SCRIPT", "IMG", "IFRAME", "OBJECT", "EMBED", "A"].includes(el.tagName));
  assert.deepEqual(dangerousNodes, [], "Nenhum nó SCRIPT/IMG/IFRAME/OBJECT/A pode ser criado no DOM");
});

test("dupla trava por gate: bloqueia UI e approveGate quando gate.sensor !== 'pass' mesmo com validatorPassed === true", async () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const env = createFakeBridge();
  const state = createSampleSpecState({
    validatorPassed: true,
    gates: [
      { id: 1, phase: "Specify", sensor: "pass", human: "approved", label: "Gate 1 (Specify)" },
      { id: 2, phase: "Design", sensor: "pass", human: "approved", label: "Gate 2 (Design)" },
      { id: 3, phase: "Tasks", sensor: "pass", human: "waiting", label: "Gate 3 (Tasks)" },
      { id: 4, phase: "Implement", sensor: "pending", human: "pending", label: "Gate 4 (Implement)" },
    ],
  });

  const ctrl = createSpecBoardController({
    doc,
    root,
    bridge: env.bridge,
    initialState: state,
  });

  const buttons = findAll(
    root,
    (el) => el.tagName === "BUTTON" && el.getAttribute("data-action") === "approve-gate",
  );
  assert.equal(buttons.length, 4);
  assert.equal(buttons[2].disabled, false, "Gate 3 (sensor=pass) deve permitir aprovação");
  assert.equal(buttons[3].disabled, true, "Gate 4 (sensor=pending) deve manter botão disabled=true");

  // Clique e chamada direta em Gate 4 (pending) devem bloquear sem enviar sendMessage
  await buttons[3].dispatch("click");
  const pendingRes = await ctrl.approveGate(4);
  assert.equal(pendingRes.sent, false);
  assert.equal(pendingRes.blocked, true);
  assert.equal(env.calls.sendMessage.length, 0);

  // Gate com sensor="fail" mesmo com validatorPassed=true também deve bloquear
  ctrl.setState(
    createSampleSpecState({
      validatorPassed: true,
      gates: [
        { id: 1, phase: "Specify", sensor: "pass", human: "approved", label: "Gate 1 (Specify)" },
        { id: 2, phase: "Design", sensor: "pass", human: "approved", label: "Gate 2 (Design)" },
        { id: 3, phase: "Tasks", sensor: "pass", human: "waiting", label: "Gate 3 (Tasks)" },
        { id: 4, phase: "Implement", sensor: "fail", human: "pending", label: "Gate 4 (Implement)" },
      ],
    }),
  );
  const buttonsAfterFail = findAll(
    root,
    (el) => el.tagName === "BUTTON" && el.getAttribute("data-action") === "approve-gate",
  );
  assert.equal(buttonsAfterFail[3].disabled, true, "Gate 4 (sensor=fail) deve manter botão disabled=true");
  const failRes = await ctrl.approveGate(4);
  assert.equal(failRes.sent, false);
  assert.equal(failRes.blocked, true);
  assert.equal(env.calls.sendMessage.length, 0);

  // Gate 3 (sensor=pass) deve continuar liberando sendMessage
  const passRes = await ctrl.approveGate(3);
  assert.equal(passRes.sent, true);
  assert.equal(passRes.blocked, false);
  assert.equal(env.calls.sendMessage.length, 1);
  ctrl.destroy();
});

function parseCssCustomProps(blockText) {
  const vars = {};
  const re = /(--sb-[a-z0-9-]+)\s*:\s*([^;]+);/gi;
  for (const m of blockText.matchAll(re)) {
    vars[m[1].toLowerCase()] = m[2].trim();
  }
  return vars;
}

function relativeLuminance(hex) {
  const clean = hex.replace("#", "");
  assert.equal(clean.length, 6, `Cor hexadecimal esperada com 6 dígitos: ${hex}`);
  const rgb = [0, 2, 4].map((offset) => {
    const channel = parseInt(clean.slice(offset, offset + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
}

function contrastRatio(fgHex, bgHex) {
  const l1 = relativeLuminance(fgHex);
  const l2 = relativeLuminance(bgHex);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}

test("test_styles_carbon_dark_light_okabe_ito_wcag_and_accessibility", () => {
  const stylesPath = path.join(UI_SRC_DIR, "styles.css");
  assert.ok(fs.existsSync(stylesPath), "src/ui/styles.css deve existir");
  const css = fs.readFileSync(stylesPath, "utf8");
  const cssLower = css.toLowerCase();

  // Escala Carbon Neutro em 4 níveis
  for (const level of ["#111113", "#18181b", "#202025", "#28282f"]) {
    assert.ok(cssLower.includes(level), `styles.css deve conter nível Carbon ${level}`);
  }

  // Light Mode via [data-theme="light"] e @media (prefers-color-scheme: light)
  assert.match(css, /\[data-theme="light"\]/, "Light Mode via [data-theme='light'] obrigatório");
  assert.match(
    css,
    /@media\s*\(\s*prefers-color-scheme\s*:\s*light\s*\)/,
    "Light Mode via @media (prefers-color-scheme: light) obrigatório",
  );

  // Paleta Okabe-Ito
  for (const hex of ["#34d399", "#56b4e9", "#e69f00", "#f87171"]) {
    assert.ok(cssLower.includes(hex), `Paleta Okabe-Ito deve incluir ${hex}`);
  }

  // Extrair blocos de tokens Dark, Light [data-theme] e Light media query e checar WCAG 2.2 AA
  const darkBlock = css.match(/:root\s*\{([\s\S]*?)\}/);
  const lightAttrBlock = css.match(/:root\[data-theme="light"\]\s*\{([\s\S]*?)\}/);
  const lightMediaBlock = css.match(
    /@media\s*\(\s*prefers-color-scheme\s*:\s*light\s*\)\s*\{\s*:root:not\(\[data-theme="dark"\]\)\s*\{([\s\S]*?)\}\s*\}/,
  );
  assert.ok(darkBlock, "Bloco :root (Dark Mode) deve existir");
  assert.ok(lightAttrBlock, "Bloco :root[data-theme='light'] deve existir");
  assert.ok(lightMediaBlock, "Bloco @media (prefers-color-scheme: light) deve existir");

  for (const [modeName, vars] of [
    ["Dark", parseCssCustomProps(darkBlock[1])],
    ["Light[data-theme]", parseCssCustomProps(lightAttrBlock[1])],
    ["Light@media", parseCssCustomProps(lightMediaBlock[1])],
  ]) {
    for (const bgKey of ["--sb-bg-0", "--sb-bg-1"]) {
      const bg = vars[bgKey];
      assert.ok(bg && /^#[0-9a-f]{6}$/i.test(bg), `${modeName} precisa definir ${bgKey}`);
      for (const fgKey of ["--sb-text-0", "--sb-text-1", "--sb-text-2"]) {
        const fg = vars[fgKey];
        assert.ok(fg && /^#[0-9a-f]{6}$/i.test(fg), `${modeName} precisa definir ${fgKey}`);
        const ratio = contrastRatio(fg, bg);
        assert.ok(
          ratio >= 4.5,
          `${modeName} contraste WCAG AA texto normal falhou para ${fgKey}(${fg}) sobre ${bgKey}(${bg}): ${ratio.toFixed(2)}`,
        );
      }
      for (const semKey of ["--sb-ok", "--sb-info", "--sb-warn", "--sb-danger"]) {
        const sem = vars[semKey];
        assert.ok(sem && /^#[0-9a-f]{6}$/i.test(sem), `${modeName} precisa definir ${semKey}`);
        const ratio = contrastRatio(sem, bg);
        assert.ok(
          ratio >= 3.0,
          `${modeName} contraste WCAG AA gráfico falhou para ${semKey}(${sem}) sobre ${bgKey}(${bg}): ${ratio.toFixed(2)}`,
        );
      }
    }
    assert.ok(
      contrastRatio(vars["--sb-on-accent"], vars["--sb-info"]) >= 4.5,
      `${modeName} contraste --sb-on-accent sobre --sb-info >= 4.5`,
    );
    assert.ok(
      contrastRatio(vars["--sb-on-accent"], vars["--sb-ok"]) >= 4.5,
      `${modeName} contraste --sb-on-accent sobre --sb-ok >= 4.5`,
    );
  }

  // @container >= 760px, sticky, durações 140ms-200ms, sb-pulse sem scale(, reduced-motion e contrast: more
  assert.match(css, /@container\s*\(\s*min-width\s*:\s*760px\s*\)/);
  assert.match(css, /position\s*:\s*sticky\s*;/);
  assert.match(css, /140ms/);
  assert.match(css, /200ms/);
  const pulseMatches = [...css.matchAll(/@keyframes\s+sb-pulse[^{]*\{[\s\S]*?\n\}/g)];
  assert.ok(pulseMatches.length >= 1, "@keyframes sb-pulse* deve existir");
  for (const pm of pulseMatches) {
    assert.equal(/scale\(/i.test(pm[0]), false, "sb-pulse não pode usar scale(");
  }
  assert.match(css, /@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)/);
  assert.match(css, /@media\s*\(\s*prefers-contrast\s*:\s*more\s*\)/);

  // Estilos da extensão v0.4.0 + xrepo/human
  for (const cls of [
    ".sb-node-human",
    ".sb-human-badge",
    ".sb-waiting-human-banner",
    ".sb-risk-tier-badge",
    ".sb-hotl-pill",
    ".sb-xrepo-grid",
    ".sb-handoff-row",
  ]) {
    assert.ok(css.includes(cls), `styles.css deve estilizar ${cls}`);
  }

  // Zero url(, @import ou @font-face remoto
  assert.equal(/url\(/i.test(css), false, "styles.css não pode conter url(");
  assert.equal(/@import/i.test(css), false, "styles.css não pode conter @import");
  assert.equal(/@font-face/i.test(css), false, "styles.css não pode conter @font-face");
});

test("test_icons_catalog_22_duotone_injectable_doc_and_createElementNS", async () => {
  const iconsPath = path.join(UI_SRC_DIR, "icons.ts");
  assert.ok(fs.existsSync(iconsPath), "src/ui/icons.ts deve existir");
  const iconsSrc = fs.readFileSync(iconsPath, "utf8");
  for (const forbidden of ["innerHTML", "outerHTML", "insertAdjacentHTML", "document."]) {
    assert.equal(iconsSrc.includes(forbidden), false, `icons.ts não pode usar ${forbidden}`);
  }

  const iconsMod = await import("../src/ui/icons.ts");
  const expectedNames = [
    "brand",
    "specify",
    "design",
    "tasks",
    "implement",
    "gateSensor",
    "gateHuman",
    "swarmWave",
    "owaspShield",
    "done",
    "active",
    "pending",
    "optional",
    "warn",
    "danger",
    "antiloop",
    "file",
    "refresh",
    "copy",
    "focus",
    "outOfScope",
    "recall",
  ];
  assert.equal(iconsMod.ICON_NAMES.length, 22);
  assert.deepEqual([...iconsMod.ICON_NAMES].sort(), [...expectedNames].sort());

  const SVG_NS = "http://www.w3.org/2000/svg";
  const { doc, nsCalls } = createFakeDom();
  assert.equal(globalThis.document, undefined, "Teste deve rodar sem globalThis.document");

  for (const name of expectedNames) {
    const svg = iconsMod.createIcon(doc, name, 16, "extra-cls");
    assert.equal(svg.tagName, "SVG");
    assert.equal(svg.namespaceURI, SVG_NS);
    assert.equal(svg.getAttribute("viewBox"), "0 0 24 24");
    assert.ok(svg.classList.contains("sb-ico") && svg.classList.contains("extra-cls"));

    const primitives = findAll(svg, (el) => el !== svg);
    assert.ok(primitives.length >= 2, `Ícone ${name} deve possuir primitivas vetoriais`);
    for (const p of primitives) {
      assert.equal(p.namespaceURI, SVG_NS, `Primitiva ${p.tagName} de ${name} deve usar SVG_NS`);
    }
    assert.ok(
      primitives.some((p) => p.getAttribute("stroke-width") === "1.6"),
      `Ícone ${name} deve ter stroke-width="1.6"`,
    );
    assert.ok(
      primitives.some((p) => p.getAttribute("fill-opacity") === "0.16"),
      `Ícone ${name} deve ter fill-opacity="0.16"`,
    );

    const emblem = iconsMod.createEmblem(doc, name, "ok", "sm");
    assert.equal(emblem.tagName, "SPAN");
    assert.equal(emblem.namespaceURI, null);
    assert.ok(emblem.classList.contains("sb-emblem"));
    assert.ok(emblem.classList.contains("sb-emblem-ok"));
    assert.ok(emblem.classList.contains("sb-emblem-sm"));

    const group = iconsMod.createSvgIconGroup(doc, name, 10, 12, 0.5, "dag-node-ico");
    assert.equal(group.tagName, "G");
    assert.equal(group.namespaceURI, SVG_NS);
    assert.equal(group.getAttribute("transform"), "translate(10, 12) scale(0.5)");
    assert.ok(findAll(group, (el) => el !== group).every((el) => el.namespaceURI === SVG_NS));
  }

  assert.ok(nsCalls.length >= expectedNames.length * 4);
  assert.ok(nsCalls.every((c) => c.ns === SVG_NS));
});

test("test_build_embeds_styles_escapes_style_and_script_under_csp", async () => {
  const buildMod = await import("../scripts/build.mjs");
  assert.equal(typeof buildMod.escapeInlineStyle, "function", "build.mjs deve exportar escapeInlineStyle");
  assert.equal(typeof buildMod.escapeInlineScript, "function", "build.mjs deve exportar escapeInlineScript");
  assert.equal(
    buildMod.escapeInlineStyle("body{content:'</style></STYLE>'}"),
    "body{content:'<\\/style><\\/style>'}",
  );
  assert.equal(
    buildMod.escapeInlineScript("const s='</script></SCRIPT>';"),
    "const s='<\\/script><\\/script>';",
  );

  assert.ok(fs.existsSync(DIST_HTML_PATH), "dist/app.html deve existir após build");
  const html = fs.readFileSync(DIST_HTML_PATH, "utf8");
  const bytes = Buffer.byteLength(html, "utf8");
  assert.ok(bytes > 0 && bytes < MAX_APP_HTML_BYTES, `Bundle excedeu 10 MiB: ${bytes}`);

  assert.ok(html.includes("--sb-bg-0"), "dist/app.html deve embutir tokens de styles.css (--sb-bg-0)");
  assert.ok(html.includes("#111113"), "dist/app.html deve embutir cor Carbon #111113");
  assert.ok(html.includes('<div id="app-root" class="app-root">'), "Container app-root obrigatório");

  const cspMatch = html.match(/<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"/i);
  assert.ok(cspMatch, "Meta CSP obrigatória");
  assert.ok(cspMatch[1].includes("default-src 'none'"));
  assert.equal(cspMatch[1].includes("unsafe-eval"), false);

  const styleMatch = html.match(/<style>([\s\S]*?)<\/style>/i);
  assert.ok(styleMatch, "dist/app.html deve conter bloco <style> embutido");
  assert.equal(/url\(/i.test(styleMatch[1]), false, "Bloco <style> de dist/app.html não pode conter url(");
  assert.equal(/@import/i.test(styleMatch[1]), false, "Bloco <style> de dist/app.html não pode conter @import");
  assert.equal(/@font-face/i.test(styleMatch[1]), false, "Bloco <style> de dist/app.html não pode conter @font-face");
});

test("test_dag_renders_swimlanes_and_compact_with_svg_icons", async () => {
  const dagPath = path.join(UI_SRC_DIR, "dag.ts");
  assert.ok(fs.existsSync(dagPath), "src/ui/dag.ts deve existir");
  const dagSrc = fs.readFileSync(dagPath, "utf8");
  for (const forbidden of ["innerHTML", "outerHTML", "insertAdjacentHTML", "document."]) {
    assert.equal(dagSrc.includes(forbidden), false, `dag.ts não pode usar ${forbidden}`);
  }

  const dagMod = await import("../src/ui/dag.ts");
  assert.equal(globalThis.document, undefined, "Teste deve rodar sem globalThis.document");

  const SVG_NS = "http://www.w3.org/2000/svg";
  const tasks = [
    {
      id: "1.1",
      sliceId: "1",
      sliceTitle: "1. Núcleo",
      title: "Base concluída",
      status: "done",
      optional: false,
      executor: "agent",
      requirements: ["1.1"],
      dependsOn: [],
      demo: null,
    },
    {
      id: "1.2",
      sliceId: "1",
      sliceTitle: "1. Núcleo",
      title: "Camada ativa",
      status: "in_progress",
      optional: false,
      executor: "agent",
      requirements: ["1.1"],
      dependsOn: ["1.1"],
      demo: null,
    },
    {
      id: "1.3",
      sliceId: "1",
      sliceTitle: "1. Núcleo",
      title: "Polimento opcional",
      status: "todo",
      optional: true,
      executor: "agent",
      requirements: ["1.2"],
      dependsOn: ["1.2"],
      demo: null,
    },
    {
      id: "2.1",
      sliceId: "2",
      sliceTitle: "2. Painel",
      title: "Integração pendente",
      status: "todo",
      optional: false,
      executor: "agent",
      requirements: ["2.1"],
      dependsOn: ["1.2"],
      demo: null,
    },
  ];

  const selectedCalls = [];
  const { doc } = createFakeDom();
  const swimRoot = dagMod.renderDagSvg(doc, tasks, "1.2", (id) => selectedCalls.push(id), {
    mode: "swimlanes",
  });

  const swimSvgs = findAll(swimRoot, (el) => el.tagName === "SVG");
  assert.equal(swimSvgs.length, 1);
  const swimSvg = swimSvgs[0];
  assert.equal(swimSvg.namespaceURI, SVG_NS);
  assert.equal(swimSvg.getAttribute("role"), "graphics-document");

  const laneBgs = findAll(swimSvg, (el) => el.classList.contains("dag-lane-bg"));
  assert.equal(laneBgs.length, 2, "Modo swimlanes deve agrupar 2 fatias");
  const laneLabels = findAll(swimSvg, (el) => el.classList.contains("dag-lane-label")).map(
    (el) => el.textContent,
  );
  assert.ok(laneLabels.some((t) => t.includes("1. Núcleo")));
  assert.ok(laneLabels.some((t) => t.includes("2. Painel")));

  const expectedStatusIcons = new Map([
    ["1.1", "done"],
    ["1.2", "active"],
    ["1.3", "optional"],
    ["2.1", "pending"],
  ]);
  const nodeById = new Map();
  for (const node of findAll(swimSvg, (el) => el.classList.contains("dag-node"))) {
    nodeById.set(node.getAttribute("data-task-id"), node);
  }
  assert.equal(nodeById.size, 4);

  for (const [taskId, iconName] of expectedStatusIcons) {
    const node = nodeById.get(taskId);
    assert.ok(node, `Nó ${taskId} deve existir no DAG`);
    const iconGroups = findAll(
      node,
      (el) => el.tagName === "G" && el.getAttribute("data-icon") === iconName,
    );
    assert.equal(iconGroups.length, 1, `Nó ${taskId} deve embutir ícone SVG ${iconName}`);
    assert.equal(iconGroups[0].namespaceURI, SVG_NS);
    assert.ok(findAll(iconGroups[0], (el) => el !== iconGroups[0]).length >= 2);
  }

  assert.equal(nodeById.get("1.2").getAttribute("aria-selected"), "true");
  assert.ok(nodeById.get("1.2").classList.contains("dag-node-selected"));
  assert.equal(nodeById.get("1.1").getAttribute("aria-selected"), "false");

  await nodeById.get("2.1").dispatch("click");
  await nodeById.get("1.1").dispatch("keydown", { key: "Enter" });
  await nodeById.get("1.3").dispatch("keydown", { key: " " });
  assert.deepEqual(selectedCalls, ["2.1", "1.1", "1.3"]);

  // Modo compact não desenha caixas de swimlane
  const compactRoot = dagMod.renderDagSvg(doc, tasks, null, () => {}, { mode: "compact" });
  const compactSvgs = findAll(compactRoot, (el) => el.tagName === "SVG");
  assert.equal(compactSvgs.length, 1);
  assert.equal(compactSvgs[0].getAttribute("role"), "graphics-document");
  assert.equal(findAll(compactSvgs[0], (el) => el.classList.contains("dag-lane-bg")).length, 0);
  assert.equal(findAll(compactSvgs[0], (el) => el.classList.contains("dag-node")).length, 4);

  // Lista vazia deve retornar <svg role="graphics-document"> limpo sem exceção
  const emptyRoot = dagMod.renderDagSvg(doc, [], null, () => {});
  const emptySvgs = findAll(emptyRoot, (el) => el.tagName === "SVG");
  assert.equal(emptySvgs.length, 1);
  assert.equal(emptySvgs[0].getAttribute("role"), "graphics-document");
});

test("test_dag_hover_focus_dimming_mutates_in_place", async () => {
  const dagMod = await import("../src/ui/dag.ts");
  const { doc } = createFakeDom();
  const tasks = [
    {
      id: "1.1",
      sliceId: "1",
      sliceTitle: "1. Cadeia",
      title: "Início",
      status: "done",
      optional: false,
      executor: "agent",
      requirements: ["1.1"],
      dependsOn: [],
      demo: null,
    },
    {
      id: "1.2",
      sliceId: "1",
      sliceTitle: "1. Cadeia",
      title: "Meio",
      status: "in_progress",
      optional: false,
      executor: "agent",
      requirements: ["1.1"],
      dependsOn: ["1.1"],
      demo: null,
    },
    {
      id: "2.1",
      sliceId: "2",
      sliceTitle: "2. Fim",
      title: "Sucessor",
      status: "todo",
      optional: false,
      executor: "agent",
      requirements: ["2.1"],
      dependsOn: ["1.2"],
      demo: null,
    },
    {
      id: "3.1",
      sliceId: "3",
      sliceTitle: "3. Isolado",
      title: "Raiz paralela",
      status: "todo",
      optional: false,
      executor: "agent",
      requirements: ["3.1"],
      dependsOn: [],
      demo: null,
    },
    {
      id: "3.2",
      sliceId: "3",
      sliceTitle: "3. Isolado",
      title: "Folha paralela",
      status: "todo",
      optional: false,
      executor: "agent",
      requirements: ["3.1"],
      dependsOn: ["3.1"],
      demo: null,
    },
  ];

  const rootDag = dagMod.renderDagSvg(doc, tasks, null, () => {}, { mode: "swimlanes" });
  const svgBefore = findAll(rootDag, (el) => el.tagName === "SVG")[0];
  assert.ok(svgBefore);

  const nodeMap = new Map(
    findAll(svgBefore, (el) => el.classList.contains("dag-node")).map((el) => [
      el.getAttribute("data-task-id"),
      el,
    ]),
  );
  const edgeMap = new Map(
    findAll(svgBefore, (el) => el.classList.contains("dag-edge")).map((el) => [
      el.getAttribute("data-edge"),
      el,
    ]),
  );
  assert.equal(edgeMap.size, 3);

  const assertDimmed = (el, expected, label) => {
    assert.equal(el.classList.contains("dag-dimmed"), expected, `${label} classe dag-dimmed=${expected}`);
    assert.equal(
      el.getAttribute("data-dimmed") === "true",
      expected,
      `${label} data-dimmed=${expected}`,
    );
  };

  // Hover em 1.2 destaca cadeia 1.1 -> 1.2 -> 2.1 e aplica dimming em 3.1 / 3.2 / aresta 3.1->3.2
  await nodeMap.get("1.2").dispatch("mouseenter");
  assert.equal(findAll(rootDag, (el) => el.tagName === "SVG")[0], svgBefore, "Não pode recriar <svg>");
  for (const id of ["1.1", "1.2", "2.1"]) assertDimmed(nodeMap.get(id), false, `nó ${id}`);
  for (const id of ["3.1", "3.2"]) assertDimmed(nodeMap.get(id), true, `nó ${id}`);
  assertDimmed(edgeMap.get("1.1->1.2"), false, "aresta 1.1->1.2");
  assertDimmed(edgeMap.get("1.2->2.1"), false, "aresta 1.2->2.1");
  assertDimmed(edgeMap.get("3.1->3.2"), true, "aresta 3.1->3.2");
  assert.ok(edgeMap.get("1.1->1.2").classList.contains("dag-edge-active"));
  assert.ok(edgeMap.get("1.2->2.1").classList.contains("dag-edge-active"));

  await nodeMap.get("1.2").dispatch("mouseleave");
  assert.equal(findAll(rootDag, (el) => el.tagName === "SVG")[0], svgBefore);
  for (const [id, el] of nodeMap) assertDimmed(el, false, `mouseleave nó ${id}`);
  for (const [key, el] of edgeMap) assertDimmed(el, false, `mouseleave aresta ${key}`);

  // Focus/Blur também aplicam e limpam dimming in-place
  await nodeMap.get("1.2").dispatch("focus");
  assert.equal(findAll(rootDag, (el) => el.tagName === "SVG")[0], svgBefore);
  for (const id of ["1.1", "1.2", "2.1"]) assertDimmed(nodeMap.get(id), false, `focus nó ${id}`);
  for (const id of ["3.1", "3.2"]) assertDimmed(nodeMap.get(id), true, `focus nó ${id}`);

  await nodeMap.get("1.2").dispatch("blur");
  assert.equal(findAll(rootDag, (el) => el.tagName === "SVG")[0], svgBefore);
  for (const [id, el] of nodeMap) assertDimmed(el, false, `blur nó ${id}`);
  for (const [key, el] of edgeMap) assertDimmed(el, false, `blur aresta ${key}`);
});

test("test_dag_distinguishes_human_executor_nodes", async () => {
  const dagMod = await import("../src/ui/dag.ts");
  const { doc } = createFakeDom();
  const tasks = [
    {
      id: "1.1",
      sliceId: "1",
      sliceTitle: "1. Fluxo",
      title: "Etapa automática",
      status: "done",
      optional: false,
      executor: "agent",
      requirements: ["1.1"],
      dependsOn: [],
      demo: null,
    },
    {
      id: "1.2",
      sliceId: "1",
      sliceTitle: "1. Fluxo",
      title: "Revisão manual",
      status: "todo",
      optional: false,
      executor: "human",
      requirements: ["3.3"],
      dependsOn: ["1.1"],
      demo: null,
    },
  ];

  const rootDag = dagMod.renderDagSvg(doc, tasks, null, () => {}, { mode: "swimlanes" });
  const nodes = new Map(
    findAll(rootDag, (el) => el.classList.contains("dag-node")).map((el) => [
      el.getAttribute("data-task-id"),
      el,
    ]),
  );

  const agentNode = nodes.get("1.1");
  const humanNode = nodes.get("1.2");
  assert.ok(agentNode && humanNode);

  assert.equal(agentNode.classList.contains("dag-node-human"), false);
  assert.equal(agentNode.getAttribute("data-executor"), "agent");
  assert.equal(
    findAll(agentNode, (el) => el.tagName === "G" && el.getAttribute("data-icon") === "gateHuman")
      .length,
    0,
  );
  assert.equal(agentNode.textContent.includes("Humano"), false);

  assert.equal(humanNode.classList.contains("dag-node-human"), true);
  assert.equal(humanNode.getAttribute("data-executor"), "human");
  const humanRect = findAll(humanNode, (el) => el.tagName === "RECT" && el.classList.contains("dag-node-box"))[0];
  assert.ok(humanRect, "Nó humano deve possuir retângulo .dag-node-box");
  assert.ok(humanRect.getAttribute("stroke-dasharray"), "Retângulo humano deve ter stroke-dasharray");

  const humanIcons = findAll(
    humanNode,
    (el) => el.tagName === "G" && el.getAttribute("data-icon") === "gateHuman",
  );
  assert.equal(humanIcons.length, 1, "Nó humano deve embutir grupo de ícone gateHuman");
  assert.ok(
    findAll(humanNode, (el) => el.tagName === "TEXT" && el.textContent.includes("Humano")).length >= 1,
    'Nó humano deve exibir rótulo textual "Humano"',
  );
});

function createCrossRepoState(overrides = {}) {
  const digest = `jcs-sha256-v1:${"a".repeat(64)}`;
  return createSampleSpecState({
    tasks: [
      {
        id: "1.1",
        sliceId: "1",
        sliceTitle: "1. Núcleo",
        title: "Preparar schema",
        status: "done",
        optional: false,
        executor: "agent",
        requirements: ["1.1"],
        dependsOn: [],
        demo: "npm test",
      },
      {
        id: "1.2",
        sliceId: "1",
        sliceTitle: "1. Núcleo",
        title: "Aprovar corte humano",
        status: "in_progress",
        optional: false,
        executor: "human",
        requirements: ["1.1"],
        dependsOn: ["1.1"],
        demo: "echo verify-human",
      },
      {
        id: "1.3",
        sliceId: "1",
        sliceTitle: "1. Núcleo",
        title: "Polimento opcional",
        status: "todo",
        optional: true,
        executor: "agent",
        requirements: ["1.1"],
        dependsOn: ["1.2"],
        demo: null,
      },
    ],
    waitingHuman: {
      active: true,
      pendingTaskIds: ["1.2"],
      blockingWave: "1",
    },
    riskTier: {
      tier: "TIER_1_HOTL",
      preconditions: [
        { id: "P1", passed: true, detail: "role=consumer, digest selado" },
        { id: "P2", passed: true, detail: "sem nova superfície pública" },
        { id: "P3", passed: true, detail: "security_threat_delta=none" },
        { id: "P4", passed: true, detail: "sem caminhos protegidos" },
        { id: "P5", passed: true, detail: "change_type=additive e reversible=true" },
      ],
      collapsedGates: [1, 2, 3],
    },
    crossRepo: {
      meta: {
        schema_version: "xrepo-spec-meta-v1",
        correlation_id: "orders-checkout-v2",
        role: "consumer",
        interaction_class: "api_data",
        topology_mode: "federated",
        touched_edges: ["orders-to-storefront"],
        target_contract_digest: digest,
        base_contract_digest: `jcs-sha256-v1:${"b".repeat(64)}`,
        security_threat_delta: "none",
        wave_stage: "rollout",
        canary_digest: null,
        conformance_profile: "storefront-v1",
        rollback_order: [],
        valid: true,
        error: null,
      },
      lock: {
        schema_version: "xrepo-lock-v1",
        edges: [
          {
            edge: "orders-to-storefront",
            owner_repo: "orders-api",
            interaction_class: "api_data",
            sealed_stage: "post_merge",
            contract_digest: digest,
            anchor_ref: "a".repeat(40),
            updated_at: "2026-12-21T12:00:00Z",
          },
        ],
        valid: true,
        error: null,
      },
      handoffs: [
        {
          filename: "handoff-storefront.md",
          uri: "specs/alpha-spec/handoff-storefront.md",
          estimatedTokens: 640,
          withinBudget: true,
          digests: [digest],
          digestMatches: true,
        },
      ],
    },
    progress: {
      lastUpdated: "2026-12-22",
      coreState: {
        correlationId: "orders-checkout-v2",
        syncMode: "cross-repo",
        wave: "wave-1",
        handoffOrigin: `orders-api@${digest} (specs/orders/handoff-storefront.md)`,
        peerSpec: "orders-api:specs/orders-v2",
        completed: ["1.1"],
        inProgress: "1.2",
        nextStep: "Aguardar validação humana 1.2",
      },
      gates: [
        { id: 1, checked: true, sensor: "pass", human: "approved" },
        { id: 2, checked: true, sensor: "pass", human: "approved" },
        { id: 3, checked: true, sensor: "pass", human: "waiting" },
        { id: 4, checked: false, sensor: "pending", human: "pending" },
      ],
      antiLoop: { count: 1, blockerNote: "Escalado flash para inherit" },
      recall: [{ date: "2026-12-22", summary: "Fatia 4 concluída." }],
    },
    sync: {
      schema_version: 1,
      correlation_id: "orders-checkout-v2",
      mode: "cross-repo",
      feature: "alpha-spec",
      global_status: "IN_PROGRESS",
      parity_valid: true,
      expected_contract_digest: digest,
      participants: {
        "orders-bff": {
          role: "hybrid",
          repo: "orders-bff",
          branch: "feat/xrepo",
          status: "IN_PROGRESS",
          target_contract_digest: digest,
          touched_edges: ["orders-to-bff", "bff-to-storefront"],
          verify_passed: true,
          review_verdict: "PASS",
        },
      },
    },
    ...overrides,
  });
}

test("test_shell_four_tabs_and_keyboard_shortcuts_1_to_4", async () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const env = createFakeBridge();
  const ctrl = createSpecBoardController({
    doc,
    root,
    bridge: env.bridge,
    initialState: createSampleSpecState(),
  });

  const getTabButtons = () => findAll(root, (el) => el.getAttribute("role") === "tab" && el.hasAttribute("data-tab-id"));
  const getTabPanels = () => findAll(root, (el) => el.getAttribute("role") === "tabpanel" && el.hasAttribute("data-tab-panel"));

  const tabBtns = getTabButtons();
  assert.deepEqual(
    tabBtns.map((b) => b.getAttribute("data-tab-id")),
    ["overview", "tasks", "specs", "progress"],
  );
  assert.equal(tabBtns[0].getAttribute("aria-selected"), "true");

  const assertActivePanel = (tabId) => {
    for (const p of getTabPanels()) {
      const id = p.getAttribute("data-tab-panel");
      if (id === tabId) {
        assert.equal(p.hasAttribute("hidden"), false, `Painel ${id} deve estar visível`);
      } else {
        assert.equal(p.hasAttribute("hidden"), true, `Painel ${id} deve estar oculto`);
      }
    }
  };
  assertActivePanel("overview");

  // Clique nas abas
  await getTabButtons()[1].dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "tasks");
  assertActivePanel("tasks");

  await getTabButtons()[2].dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "specs");
  assertActivePanel("specs");

  await getTabButtons()[3].dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "progress");
  assertActivePanel("progress");

  // Atalhos 1..4
  ctrl.handleKeydown({ key: "1", target: { tagName: "DIV" } });
  assert.equal(ctrl.getUiState().activeTab, "overview");
  ctrl.handleKeydown({ key: "2", target: { tagName: "BODY" } });
  assert.equal(ctrl.getUiState().activeTab, "tasks");
  ctrl.handleKeydown({ key: "3", target: { tagName: "DIV" } });
  assert.equal(ctrl.getUiState().activeTab, "specs");
  ctrl.handleKeydown({ key: "4", target: { tagName: "DIV" } });
  assert.equal(ctrl.getUiState().activeTab, "progress");

  // Ignora quando foco está em INPUT, TEXTAREA, SELECT ou com modificadores
  for (const tagName of ["INPUT", "TEXTAREA", "SELECT", "input"]) {
    ctrl.handleKeydown({ key: "1", target: { tagName } });
    assert.equal(ctrl.getUiState().activeTab, "progress", `Deve ignorar atalho em ${tagName}`);
  }
  for (const mod of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }]) {
    ctrl.handleKeydown({ key: "1", target: { tagName: "DIV" }, ...mod });
    assert.equal(ctrl.getUiState().activeTab, "progress", `Deve ignorar atalho com ${JSON.stringify(mod)}`);
  }

  ctrl.destroy();
});

test("test_overview_hero_7_phases_gates_double_lock_kpis_and_dag", async () => {
  const { doc } = createFakeDom();

  // Estado A: validatorPassed === false -> CTA "Anexar erros ao contexto" via updateModelContext, zero sendMessage
  const rootInvalid = doc.createElement("div");
  const envInvalid = createFakeBridge();
  const ctrlInvalid = createSpecBoardController({
    doc,
    root: rootInvalid,
    bridge: envInvalid.bridge,
    initialState: createSampleSpecState({
      validatorPassed: false,
      validationErrors: [{ file: "specs/alpha-spec/requirements.md", line: 9, message: "Sem DEVE" }],
    }),
  });
  const attachBtn = findAll(
    rootInvalid,
    (el) => el.tagName === "BUTTON" && el.getAttribute("data-action") === "attach-validation-errors",
  )[0];
  assert.ok(attachBtn, "Estado A deve exibir botão Anexar erros ao contexto");
  assert.ok(attachBtn.textContent.includes("Anexar erros ao contexto"));
  await attachBtn.dispatch("click");
  assert.equal(envInvalid.calls.updateModelContext.length, 1);
  assert.ok(envInvalid.calls.updateModelContext[0].content[0].text.includes("Sem DEVE"));
  assert.equal(envInvalid.calls.sendMessage.length, 0, "Estado A nunca pode chamar sendMessage");
  ctrlInvalid.destroy();

  // Todos os 7 valores de phase
  const phases = ["NotStarted", "Specify", "Design", "Tasks", "Implement", "Review", "Done"];
  for (const phase of phases) {
    const r = doc.createElement("div");
    const state = createSampleSpecState({
      phase,
      validatorPassed: true,
      gates: [
        { id: 1, phase: "Specify", sensor: phase === "NotStarted" ? "pending" : "pass", human: phase === "Specify" ? "waiting" : "approved", label: "Gate 1 (Specify)" },
        { id: 2, phase: "Design", sensor: ["NotStarted", "Specify"].includes(phase) ? "pending" : "pass", human: phase === "Design" ? "waiting" : "approved", label: "Gate 2 (Design)" },
        { id: 3, phase: "Tasks", sensor: ["NotStarted", "Specify", "Design"].includes(phase) ? "pending" : "pass", human: phase === "Tasks" ? "waiting" : "approved", label: "Gate 3 (Tasks)" },
        { id: 4, phase: "Implement", sensor: ["Review", "Done"].includes(phase) ? "pass" : "pending", human: phase === "Done" ? "approved" : phase === "Review" ? "waiting" : "pending", label: "Gate 4 (Implement)" },
      ],
      finalChecks: {
        mandatoryTasksTotal: 2,
        mandatoryTasksDone: ["Review", "Done"].includes(phase) ? 2 : 1,
        hasIndependentVerdictPass: ["Review", "Done"].includes(phase),
      },
    });
    const rendered = renderSpecBoard(doc, r, state);
    assert.equal(rendered.valid, true);
    assert.equal(rendered.gateApproveButtons.size, 4, `D1: gateApproveButtons deve ter 4 entradas em ${phase}`);
    const hero = findAll(r, (el) => el.classList.contains("hero-block"))[0];
    assert.ok(hero, `Hero Decision deve existir para fase ${phase}`);
    assert.ok(hero.textContent.includes(phase), `Hero deve identificar a fase ${phase}`);
  }

  // Botões focus-gate e approve-gate por linha, KPIs clicáveis e salto do DAG compact
  const root = doc.createElement("div");
  const env = createFakeBridge();
  const ctrl = createSpecBoardController({
    doc,
    root,
    bridge: env.bridge,
    initialState: createCrossRepoState(),
  });

  const focusBtns = findAll(root, (el) => el.tagName === "BUTTON" && el.getAttribute("data-action") === "focus-gate");
  const approveBtns = findAll(root, (el) => el.tagName === "BUTTON" && el.getAttribute("data-action") === "approve-gate");
  assert.equal(focusBtns.length, 4);
  assert.equal(approveBtns.length, 4);
  assert.equal(approveBtns[3].disabled, true);
  assert.equal(approveBtns[3].getAttribute("aria-disabled"), "true");

  // 4 KPIs clicáveis
  const kpiBtns = findAll(root, (el) => el.tagName === "BUTTON" && el.classList.contains("kpi-btn"));
  assert.equal(kpiBtns.length, 4);
  await kpiBtns[0].dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "specs");
  assert.equal(ctrl.getUiState().activeSubTab, "requirements");

  ctrl.setTab("overview");
  await findAll(root, (el) => el.tagName === "BUTTON" && el.classList.contains("kpi-btn"))[1].dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "tasks");

  ctrl.setTab("overview");
  await findAll(root, (el) => el.tagName === "BUTTON" && el.classList.contains("kpi-btn"))[2].dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "specs");
  assert.equal(ctrl.getUiState().activeSubTab, "threats");

  ctrl.setTab("overview");
  await findAll(root, (el) => el.tagName === "BUTTON" && el.classList.contains("kpi-btn"))[3].dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "progress");

  // DAG compact clicável em Overview salta para Tasks & DAG com a tarefa selecionada
  ctrl.setTab("overview");
  const overviewPanel = findAll(root, (el) => el.getAttribute("data-tab-panel") === "overview")[0];
  const compactDagNode = findAll(
    overviewPanel,
    (el) => el.classList.contains("dag-node") && el.getAttribute("data-task-id") === "1.2",
  )[0];
  assert.ok(compactDagNode, "DAG compact em Overview deve conter nó 1.2");
  await compactDagNode.dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "tasks");
  assert.equal(ctrl.getUiState().selectedTaskId, "1.2");
  ctrl.destroy();
});

test("test_ui_renders_waiting_human_banner_distinct_from_antiloop", () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const state = createCrossRepoState({
    validatorPassed: true,
    waitingHuman: {
      active: true,
      pendingTaskIds: ["1.2"],
      blockingWave: "1",
    },
    progress: {
      ...createCrossRepoState().progress,
      antiLoop: { count: 0, blockerNote: null },
    },
  });

  const res = renderSpecBoard(doc, root, state);
  assert.equal(res.valid, true);
  assert.equal(root.textContent.includes("SPEC INVALID"), false);

  const overviewPanel = findAll(root, (el) => el.getAttribute("data-tab-panel") === "overview")[0];
  const progressPanel = findAll(root, (el) => el.getAttribute("data-tab-panel") === "progress")[0];
  const ovBanners = findAll(overviewPanel, (el) => el.classList.contains("sb-waiting-human-banner"));
  const prBanners = findAll(progressPanel, (el) => el.classList.contains("sb-waiting-human-banner"));
  assert.equal(ovBanners.length, 1, "Overview deve renderizar banner WAITING_HUMAN");
  assert.equal(prBanners.length, 1, "Progresso & Ondas deve renderizar banner WAITING_HUMAN");
  assert.ok(ovBanners[0].textContent.includes("WAITING_HUMAN"));
  assert.ok(ovBanners[0].textContent.includes("1.2"));
  assert.ok(ovBanners[0].textContent.includes("1"));

  const antiloopStrips = findAll(progressPanel, (el) => el.classList.contains("antiloop-strip"));
  assert.equal(antiloopStrips.length, 1);
  assert.notEqual(prBanners[0], antiloopStrips[0]);
  assert.ok(antiloopStrips[0].textContent.includes("0/2"));
});

test("test_ui_renders_risk_tier_badge_preconditions_and_collapsed_gates", async () => {
  const { doc } = createFakeDom();
  const rootHotl = doc.createElement("div");
  const env = createFakeBridge();
  const hotlState = createCrossRepoState();
  const ctrl = createSpecBoardController({
    doc,
    root: rootHotl,
    bridge: env.bridge,
    initialState: hotlState,
  });

  const header = findAll(rootHotl, (el) => el.classList.contains("sticky-header"))[0];
  assert.ok(header.textContent.includes("TIER_1_HOTL"));
  const overviewPanel = findAll(rootHotl, (el) => el.getAttribute("data-tab-panel") === "overview")[0];
  assert.ok(overviewPanel.textContent.includes("TIER_1_HOTL"));
  for (const pid of ["P1", "P2", "P3", "P4", "P5"]) {
    assert.ok(overviewPanel.textContent.includes(pid), `Overview deve exibir pré-condição ${pid}`);
  }

  const gateRows = findAll(overviewPanel, (el) => el.classList.contains("hairline-row") && el.hasAttribute("data-gate-id"));
  assert.equal(gateRows.length, 4);
  for (const idx of [0, 1, 2]) {
    assert.ok(gateRows[idx].textContent.includes("HOTL (auto)"), `Gate ${idx + 1} deve exibir HOTL (auto)`);
  }
  assert.equal(gateRows[3].textContent.includes("HOTL (auto)"), false, "Gate 4 nunca pode colapsar em HOTL");
  assert.ok(gateRows[3].textContent.includes("HITL"));

  // Sobrescrita humana em Gate 3 colapsado continua funcional quando validatorPassed && sensor === "pass"
  const g3Approve = findAll(gateRows[2], (el) => el.getAttribute("data-action") === "approve-gate")[0];
  assert.equal(g3Approve.disabled, false);
  await g3Approve.dispatch("click");
  assert.equal(env.calls.sendMessage.length, 1);

  // TIER_2_HITL sem gates colapsados
  ctrl.setState(
    createCrossRepoState({
      riskTier: {
        tier: "TIER_2_HITL",
        preconditions: [
          { id: "P1", passed: false, detail: "role=producer" },
          { id: "P2", passed: true, detail: "ok" },
          { id: "P3", passed: true, detail: "ok" },
          { id: "P4", passed: true, detail: "ok" },
          { id: "P5", passed: true, detail: "ok" },
        ],
        collapsedGates: [],
      },
    }),
  );
  assert.ok(rootHotl.textContent.includes("TIER_2_HITL"));
  assert.equal(rootHotl.textContent.includes("HOTL (auto)"), false);
  ctrl.destroy();
});

test("test_tasks_filters_inspector_human_executor_and_copy_fallback", async () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const env = createFakeBridge();
  const copiedValues = [];
  const clipboard = {
    async writeText(text) {
      copiedValues.push(text);
    },
  };

  const ctrl = createSpecBoardController({
    doc,
    root,
    bridge: env.bridge,
    initialState: createCrossRepoState(),
    clipboard,
  });
  ctrl.setTab("tasks");

  const getTasksPanel = () => findAll(root, (el) => el.getAttribute("data-tab-panel") === "tasks")[0];
  const getTaskRows = () => findAll(getTasksPanel(), (el) => el.classList.contains("task-row"));
  const getFilterBtns = () => findAll(getTasksPanel(), (el) => el.hasAttribute("data-task-filter"));

  assert.deepEqual(
    getFilterBtns().map((b) => b.getAttribute("data-task-filter")),
    ["all", "active", "mandatory", "optional", "human"],
  );
  assert.equal(getTaskRows().length, 3);

  await getFilterBtns()[1].dispatch("click"); // active
  assert.deepEqual(getTaskRows().map((r) => r.getAttribute("data-task-id")), ["1.2", "1.3"]);

  await getFilterBtns()[2].dispatch("click"); // mandatory
  assert.deepEqual(getTaskRows().map((r) => r.getAttribute("data-task-id")), ["1.1", "1.2"]);

  await getFilterBtns()[3].dispatch("click"); // optional
  assert.deepEqual(getTaskRows().map((r) => r.getAttribute("data-task-id")), ["1.3"]);

  await getFilterBtns()[4].dispatch("click"); // human
  const humanRows = getTaskRows();
  assert.deepEqual(humanRows.map((r) => r.getAttribute("data-task-id")), ["1.2"]);
  assert.ok(humanRows[0].classList.contains("sb-node-human"));
  assert.ok(humanRows[0].textContent.includes("Humano"));

  await getFilterBtns()[0].dispatch("click"); // all

  // Sincronização Lista <-> DAG e Inspetor Sob Demanda para tarefa humana 1.2
  await getTaskRows()[1].dispatch("click");
  assert.equal(ctrl.getUiState().selectedTaskId, "1.2");
  const inspector = findAll(getTasksPanel(), (el) => el.classList.contains("inspector-card"))[0];
  assert.ok(inspector);
  assert.ok(inspector.textContent.includes("1.2"));
  assert.ok(inspector.textContent.includes("Humano"));
  assert.ok(inspector.textContent.includes("1.1"));

  // Cópia de demo com sucesso
  const copyBtn = findAll(inspector, (el) => el.getAttribute("data-action") === "copy-demo")[0];
  assert.ok(copyBtn);
  await copyBtn.dispatch("click");
  assert.deepEqual(copiedValues, ["echo verify-human"]);

  // Navegação cruzada <- (1.1) e -> (1.3)
  const prevChip = findAll(inspector, (el) => el.getAttribute("data-nav-dir") === "prev")[0];
  assert.ok(prevChip);
  await prevChip.dispatch("click");
  assert.equal(ctrl.getUiState().selectedTaskId, "1.1");

  const inspectorAfterPrev = findAll(getTasksPanel(), (el) => el.classList.contains("inspector-card"))[0];
  const nextChip = findAll(inspectorAfterPrev, (el) => el.getAttribute("data-nav-dir") === "next")[0];
  assert.ok(nextChip);
  await nextChip.dispatch("click");
  assert.equal(ctrl.getUiState().selectedTaskId, "1.2");

  // Clique em nó do DAG atualiza seleção
  const dagNode13 = findAll(
    getTasksPanel(),
    (el) => el.classList.contains("dag-node") && el.getAttribute("data-task-id") === "1.3",
  )[0];
  await dagNode13.dispatch("click");
  assert.equal(ctrl.getUiState().selectedTaskId, "1.3");
  ctrl.destroy();

  // Fallback limpo quando clipboard ausente ou rejeitado
  const rootNoClip = doc.createElement("div");
  const ctrlReject = createSpecBoardController({
    doc,
    root: rootNoClip,
    bridge: env.bridge,
    initialState: createCrossRepoState(),
    clipboard: {
      async writeText() {
        throw new Error("Blocked by sandbox");
      },
    },
  });
  ctrlReject.setTab("tasks");
  const copyRes = await ctrlReject.copyDemo("1.2");
  assert.equal(copyRes.ok, false);
  assert.ok(rootNoClip.textContent.length > 0);
  ctrlReject.destroy();
});

test("test_specs_subtabs_ears_highlighting_and_cross_repo", async () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const env = createFakeBridge();
  const ctrl = createSpecBoardController({
    doc,
    root,
    bridge: env.bridge,
    initialState: createCrossRepoState({
      requirements: [
        {
          id: "1",
          number: 1,
          title: "Destaque EARS",
          story: "Como engenheiro, quero destaque EARS.",
          criteria: [
            {
              id: "1.1",
              keyword: "QUANDO",
              text: "QUANDO SE ENQUANTO ONDE ENTÃO o sistema DEVE DEVEM SHALL destacar.",
              coveredByTasks: ["1.2"],
            },
          ],
        },
      ],
    }),
  });
  ctrl.setTab("specs");

  const getSpecsPanel = () => findAll(root, (el) => el.getAttribute("data-tab-panel") === "specs")[0];
  const subBtns = findAll(getSpecsPanel(), (el) => el.classList.contains("subtab-btn"));
  assert.deepEqual(
    subBtns.map((b) => b.getAttribute("data-subtab-id")),
    ["requirements", "decisions", "threats", "outOfScope", "crossRepo"],
  );

  // Destaque sintático via <span class="ears-kw">
  const kwSpans = findAll(getSpecsPanel(), (el) => el.tagName === "SPAN" && el.classList.contains("ears-kw")).map(
    (s) => s.textContent,
  );
  for (const kw of ["QUANDO", "SE", "ENQUANTO", "ONDE", "ENTÃO", "DEVE", "DEVEM", "SHALL"]) {
    assert.ok(kwSpans.includes(kw), `Palavra-chave EARS ${kw} deve estar destacada em span.ears-kw`);
  }

  // Chip clicável Task 1.2 salta para Tasks & DAG com tarefa selecionada
  const taskChip = findAll(getSpecsPanel(), (el) => el.classList.contains("task-jump-pill"))[0];
  assert.ok(taskChip && taskChip.textContent.includes("Task 1.2"));
  await taskChip.dispatch("click");
  assert.equal(ctrl.getUiState().activeTab, "tasks");
  assert.equal(ctrl.getUiState().selectedTaskId, "1.2");

  // Sub-aba Cross-Repo
  ctrl.setTab("specs", "crossRepo");
  const xrepoSubPanel = findAll(
    getSpecsPanel(),
    (el) => el.getAttribute("data-specs-subpanel") === "crossRepo",
  )[0];
  assert.ok(xrepoSubPanel);
  assert.equal(xrepoSubPanel.hasAttribute("hidden"), false);
  assert.ok(xrepoSubPanel.textContent.includes("orders-checkout-v2"));
  assert.ok(xrepoSubPanel.textContent.includes("orders-to-storefront"));
  assert.ok(xrepoSubPanel.textContent.includes("handoff-storefront.md"));
  assert.ok(xrepoSubPanel.textContent.includes("640/1500"));

  // Resumo Cross-Repo também em Overview
  const overviewPanel = findAll(root, (el) => el.getAttribute("data-tab-panel") === "overview")[0];
  assert.ok(overviewPanel.textContent.includes("Cross-Repo"));
  assert.ok(overviewPanel.textContent.includes("orders-to-storefront"));

  // Sem crossRepo -> sub-aba Cross-Repo ocultada
  ctrl.setState(createSampleSpecState({ crossRepo: null }));
  ctrl.setTab("specs");
  const singleSubBtns = findAll(getSpecsPanel(), (el) => el.classList.contains("subtab-btn"));
  assert.equal(singleSubBtns.some((b) => b.getAttribute("data-subtab-id") === "crossRepo"), false);
  ctrl.destroy();
});

test("test_progress_tab_roster_antiloop_timeline_core_state_and_diag", () => {
  const { doc } = createFakeDom();
  const state = createCrossRepoState({
    progress: {
      ...createCrossRepoState().progress,
      antiLoop: { count: 2, blockerNote: "Falha consecutiva 2/2" },
    },
  });

  // normalizeSyncLedger cobre Ledger v1 estendido, legado, genérico e null
  const normExt = normalizeSyncLedger(state.sync);
  assert.equal(normExt.active, true);
  assert.equal(normExt.isStructuredLedger, true);
  assert.equal(normExt.participants[0].role, "hybrid");
  assert.deepEqual(normExt.participants[0].touchedEdges, ["orders-to-bff", "bff-to-storefront"]);
  assert.ok(normExt.expectedContractDigest?.startsWith("jcs-sha256-v1:"));

  const normLegacy = normalizeSyncLedger({
    correlation_id: "wave-01",
    global_status: "READY",
    participants: { api: { role: "producer", status: "done" } },
  });
  assert.equal(normLegacy.isStructuredLedger, true);
  assert.equal(normLegacy.participants[0].role, "producer");

  const normGeneric = normalizeSyncLedger({ provider: "trello", status: "synced" });
  assert.equal(normGeneric.active, true);
  assert.equal(normGeneric.isStructuredLedger, false);

  assert.equal(normalizeSyncLedger(null).active, false);

  const root = doc.createElement("div");
  renderSpecBoard(doc, root, state, {}, { activeTab: "progress" });
  const progPanel = findAll(root, (el) => el.getAttribute("data-tab-panel") === "progress")[0];

  assert.ok(progPanel.textContent.includes("orders-bff"));
  assert.ok(progPanel.textContent.includes("hybrid"));
  assert.ok(progPanel.textContent.includes("2/2"));
  assert.ok(progPanel.textContent.includes("Fatia 4 concluída."));
  assert.ok(progPanel.textContent.includes("orders-api@"));
  assert.ok(progPanel.textContent.includes("orders-api:specs/orders-v2"));

  const details = findAll(progPanel, (el) => el.tagName === "DETAILS")[0];
  assert.ok(details, "Diagnóstico do host deve usar <details>");
  assert.equal(details.hasAttribute("open"), false, "<details> de diagnóstico deve iniciar recolhido");

  // sync === null exibe estado de sessão única
  const rootSingle = doc.createElement("div");
  renderSpecBoard(doc, rootSingle, createSampleSpecState({ sync: null }), {}, { activeTab: "progress" });
  const progSingle = findAll(rootSingle, (el) => el.getAttribute("data-tab-panel") === "progress")[0];
  assert.ok(progSingle.textContent.includes("sessão única"));
});

test("test_autopoll_snapshot_signature_concurrency_visibility_and_real_producer", async () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  let visible = true;
  let replaceCount = 0;
  const origReplace = root.replaceChildren.bind(root);
  root.replaceChildren = (...nodes) => {
    replaceCount += 1;
    return origReplace(...nodes);
  };

  let deferredResolve = null;
  let mode = "immediate";
  const snapshotA = createSampleSpecState();
  const snapshotB = createSampleSpecState({ phase: "Review" });
  let currentPayload = snapshotA;
  const toolCalls = [];

  const bridge = {
    getHostCapabilities: () => ({ serverTools: {}, message: {}, updateModelContext: {} }),
    async callServerTool(params) {
      toolCalls.push(params);
      if (mode === "deferred") {
        return await new Promise((resolve) => {
          deferredResolve = resolve;
        });
      }
      return { content: [{ type: "text", text: "ok" }], structuredContent: currentPayload };
    },
    async updateModelContext() {
      return {};
    },
    async sendMessage() {
      return { isError: false };
    },
    async request() {
      return { isError: true };
    },
  };

  const ctrl = createSpecBoardController({
    doc,
    root,
    bridge,
    initialState: snapshotA,
    isVisible: () => visible,
  });
  assert.equal(replaceCount, 1);

  // Mesmo snapshot -> snapshotSignature igual -> atualiza apenas #sb-poll-count sem replaceChildren
  assert.equal(snapshotSignature(snapshotA), snapshotSignature({ ...snapshotA, pollCount: 99, serverTimeIso: "2026-12-22T00:00:00Z" }));
  await ctrl.refresh();
  assert.equal(toolCalls.length, 1);
  assert.equal(toolCalls[0].name, "get_spec_snapshot");
  assert.equal(replaceCount, 1, "Snapshot estruturalmente igual não pode reconstruir DOM raiz");
  assert.equal(doc.getElementById("sb-poll-count")?.textContent, "#1");

  // Concorrência bloqueada por pollInFlight
  mode = "deferred";
  const p1 = ctrl.refresh();
  const p2 = await ctrl.refresh();
  assert.equal(p2, false, "Chamada concorrente deve ser bloqueada por pollInFlight");
  assert.equal(toolCalls.length, 2);
  deferredResolve({ content: [{ type: "text", text: "ok" }], structuredContent: snapshotA });
  await p1;
  assert.equal(doc.getElementById("sb-poll-count")?.textContent, "#2");

  // Visibilidade oculta suprime pollTick
  mode = "immediate";
  visible = false;
  const suppressed = await ctrl.pollTick();
  assert.equal(suppressed, false);
  assert.equal(toolCalls.length, 2);

  // Visível + mudança estrutural -> reconstrói DOM
  visible = true;
  currentPayload = snapshotB;
  const ticked = await ctrl.pollTick();
  assert.equal(ticked, true);
  assert.equal(replaceCount, 2);

  // toggleAuxPane fallback limpo
  const auxFallback = await ctrl.toggleAuxPane(snapshotA.files.req.uri);
  assert.deepEqual(auxFallback, { ok: false, fallback: true });

  ctrl.destroy();

  // Verificação estática em src/ui/* e src/ui/app.ts
  for (const file of fs.readdirSync(UI_SRC_DIR)) {
    const content = fs.readFileSync(path.join(UI_SRC_DIR, file), "utf8");
    for (const forbidden of ["get_demo_state", "Simular avanço", "Reiniciar simulação"]) {
      assert.equal(content.includes(forbidden), false, `${file} não pode conter ${forbidden}`);
    }
  }
  const appSrc = fs.readFileSync(path.join(UI_SRC_DIR, "app.ts"), "utf8");
  for (const required of [
    "applyDocumentTheme",
    "applyHostStyleVariables",
    "applyHostFonts",
    "POLL_INTERVAL_MS = 2000",
    "allowUnsafeEval: false",
    "pagehide",
    'document.getElementById("app-root") ?? document.getElementById("root")',
    "window.scrollY",
  ]) {
    assert.ok(appSrc.includes(required), `app.ts deve conter ${required}`);
  }
});

test("test_xss_echoleak_regression_on_all_new_v04_surfaces", () => {
  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const xssScript = "<" + "script>alert(1)</" + "script>";
  const xssImg = "<" + "img src=x onerror=alert(1)>";
  const styleBreak = "</" + "style><" + "script>alert(2)</" + "script>";

  const state = createCrossRepoState({
    feature: `feat-${xssScript}`,
    requirements: [
      {
        id: "1",
        number: 1,
        title: `Req ${xssImg}`,
        story: `Story ${styleBreak}`,
        criteria: [{ id: "1.1", keyword: "QUANDO", text: `QUANDO ${xssScript} DEVE escapar.`, coveredByTasks: ["1.2"] }],
      },
    ],
    decisions: [
      { id: "D1", summary: xssScript, date: "2026-12-22", rationale: xssImg, rejectedAlternative: styleBreak },
    ],
    threats: {
      items: [{ owaspId: "LLM05", vector: xssScript, control: xssImg, verification: styleBreak }],
      uncoveredNote: xssImg,
    },
    crossRepo: {
      ...createCrossRepoState().crossRepo,
      meta: {
        ...createCrossRepoState().crossRepo.meta,
        conformance_profile: xssImg,
      },
      handoffs: [
        {
          filename: `handoff-${xssScript}.md`,
          uri: "specs/x/handoff-a.md",
          estimatedTokens: 100,
          withinBudget: true,
          digests: [],
          digestMatches: null,
        },
      ],
    },
  });

  const res = renderSpecBoard(doc, root, state);
  assert.equal(res.valid, true);
  for (const payload of [xssScript, xssImg, styleBreak]) {
    assert.ok(root.textContent.includes(payload), `Payload deve estar literal em textContent: ${payload}`);
  }
  const dangerous = findAll(root, (el) => ["SCRIPT", "IMG", "IFRAME", "OBJECT", "EMBED", "A"].includes(el.tagName));
  assert.deepEqual(dangerous, []);
});

test("test_ui_renders_workspace_root_safely_and_surfaces_tool_errors", () => {
  const { doc } = createFakeDom();

  // 1. Com workspaceRoot (incluindo payload XSS para regressão textContent)
  const rootWithWs = doc.createElement("div");
  const wsPayload = "/tmp/repo-<script>alert(1)</script>";
  const stateWithWs = createCrossRepoState({ workspaceRoot: wsPayload });
  const resWithWs = renderSpecBoard(doc, rootWithWs, stateWithWs);
  assert.equal(resWithWs.valid, true);
  const wsEl = findAll(rootWithWs, (el) => el.getAttribute("data-testid") === "workspace-root");
  assert.equal(wsEl.length, 1);
  assert.equal(wsEl[0].textContent, `Workspace: ${wsPayload}`);
  assert.equal(wsEl[0].title, wsPayload);
  const dangerous = findAll(rootWithWs, (el) => ["SCRIPT", "IMG", "IFRAME"].includes(el.tagName));
  assert.deepEqual(dangerous, []);

  // 2. Sem workspaceRoot -> elemento omitido
  const rootNoWs = doc.createElement("div");
  const stateNoWs = createCrossRepoState();
  delete stateNoWs.workspaceRoot;
  const resNoWs = renderSpecBoard(doc, rootNoWs, stateNoWs);
  assert.equal(resNoWs.valid, true);
  const wsElMissing = findAll(rootNoWs, (el) => el.getAttribute("data-testid") === "workspace-root");
  assert.equal(wsElMissing.length, 0);

  // 3. parseToolResultState preserva texto de erro quando isError === true
  const parsedErr = parseToolResultState({
    isError: true,
    content: [{ type: "text", text: "VALIDATOR_UNSUPPORTED: kit outdated\nWorkspace: /tmp/old-repo" }],
  });
  assert.equal(parsedErr.ok, false);
  assert.ok(parsedErr.error.includes("VALIDATOR_UNSUPPORTED"));
  assert.ok(parsedErr.error.includes("/tmp/old-repo"));
});

test("test_ui_renders_workspace_git_metadata_and_divergence_warning_safely", () => {
  const { doc } = createFakeDom();

  // 1. Raiz + branch normal + commit curto
  const rootBranch = doc.createElement("div");
  const stateBranch = createSampleSpecState({
    workspaceRoot: "/repo/wt",
    workspaceGit: { branch: "feat/x", commit: "1234567", detached: false },
  });
  assert.equal(renderSpecBoard(doc, rootBranch, stateBranch).valid, true);
  const wsBranch = findAll(rootBranch, (el) => el.getAttribute("data-testid") === "workspace-root");
  assert.equal(wsBranch.length, 1);
  assert.equal(wsBranch[0].textContent, "Workspace: /repo/wt (branch: feat/x @ 1234567)");
  assert.equal(wsBranch[0].title, "/repo/wt");

  // 2. Raiz + HEAD destacado + commit curto
  const rootDetached = doc.createElement("div");
  const stateDetached = createSampleSpecState({
    workspaceRoot: "/repo/wt",
    workspaceGit: { branch: null, commit: "1234567", detached: true },
  });
  assert.equal(renderSpecBoard(doc, rootDetached, stateDetached).valid, true);
  const wsDetached = findAll(rootDetached, (el) => el.getAttribute("data-testid") === "workspace-root");
  assert.equal(wsDetached.length, 1);
  assert.equal(wsDetached[0].textContent, "Workspace: /repo/wt (HEAD destacado @ 1234567)");

  // 3. Degradação graciosa quando workspaceGit é undefined ou null
  for (const gitVal of [undefined, null]) {
    const rootNoGit = doc.createElement("div");
    const stateNoGit = createSampleSpecState({
      workspaceRoot: "/repo/no-git",
      ...(gitVal === null ? { workspaceGit: null } : {}),
    });
    assert.equal(renderSpecBoard(doc, rootNoGit, stateNoGit).valid, true);
    const wsNoGit = findAll(rootNoGit, (el) => el.getAttribute("data-testid") === "workspace-root");
    assert.equal(wsNoGit.length, 1);
    assert.equal(wsNoGit[0].textContent, "Workspace: /repo/no-git");
  }

  // 4. Aviso de divergência exibido via textContent quando worktreeDivergence é não vazio
  const rootDiv = doc.createElement("div");
  const stateDiv = createSampleSpecState({
    workspaceRoot: "/repo/wt-a",
    worktreeDivergence: [
      {
        workspaceRoot: "/repo/wt-b",
        branch: "feat/other",
        detached: false,
        commit: "abcdef0",
        differingFiles: ["tasks.md", "progress.md"],
      },
      {
        workspaceRoot: "/repo/wt-c",
        branch: null,
        detached: true,
        commit: "7654321",
        differingFiles: ["design.md"],
      },
    ],
  });
  assert.equal(renderSpecBoard(doc, rootDiv, stateDiv).valid, true);
  const warnEls = findAll(
    rootDiv,
    (el) => el.getAttribute("data-testid") === "worktree-divergence-warning",
  );
  assert.equal(warnEls.length, 1);
  assert.equal(warnEls[0].getAttribute("role"), "status");
  assert.ok(warnEls[0].textContent.includes("/repo/wt-b"));
  assert.ok(warnEls[0].textContent.includes("feat/other"));
  assert.ok(warnEls[0].textContent.includes("tasks.md, progress.md"));
  assert.ok(warnEls[0].textContent.includes("/repo/wt-c"));
  assert.ok(warnEls[0].textContent.includes("HEAD destacado"));
  assert.ok(warnEls[0].textContent.includes("design.md"));

  // 5. Omitido do DOM quando worktreeDivergence está ausente ou vazio ([])
  for (const divVal of [undefined, []]) {
    const rootNoDiv = doc.createElement("div");
    const stateNoDiv = createSampleSpecState({
      workspaceRoot: "/repo/wt-a",
      ...(divVal !== undefined ? { worktreeDivergence: divVal } : {}),
    });
    assert.equal(renderSpecBoard(doc, rootNoDiv, stateNoDiv).valid, true);
    const missingWarn = findAll(
      rootNoDiv,
      (el) => el.getAttribute("data-testid") === "worktree-divergence-warning",
    );
    assert.equal(missingWarn.length, 0);
  }

  // 6. Regressão anti-XSS em workspaceRoot, workspaceGit.branch e worktreeDivergence
  const xssPayload = "<" + "script>alert(1)</" + "script><" + "img src=x onerror=alert(2)>";
  const rootXss = doc.createElement("div");
  const stateXss = createSampleSpecState({
    workspaceRoot: `/repo/${xssPayload}`,
    workspaceGit: { branch: `feat/${xssPayload}`, commit: "1234567", detached: false },
    worktreeDivergence: [
      {
        workspaceRoot: `/repo/sib-${xssPayload}`,
        branch: `branch-${xssPayload}`,
        detached: false,
        commit: "89abcde",
        differingFiles: [`file-${xssPayload}.md`],
      },
    ],
  });
  assert.equal(renderSpecBoard(doc, rootXss, stateXss).valid, true);
  const wsXss = findAll(rootXss, (el) => el.getAttribute("data-testid") === "workspace-root");
  const warnXss = findAll(
    rootXss,
    (el) => el.getAttribute("data-testid") === "worktree-divergence-warning",
  );
  assert.equal(wsXss.length, 1);
  assert.equal(warnXss.length, 1);
  assert.ok(wsXss[0].textContent.includes(`/repo/${xssPayload}`));
  assert.ok(wsXss[0].textContent.includes(`feat/${xssPayload}`));
  assert.ok(warnXss[0].textContent.includes(`/repo/sib-${xssPayload}`));
  assert.ok(warnXss[0].textContent.includes(`branch-${xssPayload}`));
  assert.ok(warnXss[0].textContent.includes(`file-${xssPayload}.md`));
  const injected = findAll(rootXss, (el) => ["SCRIPT", "IMG"].includes(el.tagName));
  assert.deepEqual(injected, []);
});

test("test_controller_propagates_workspace_and_resets_on_switch_or_not_allowed", async () => {
  // 1. Propagação após setState e setResult com workspaceRoot: "/repo/wt-secondary"
  {
    const { doc } = createFakeDom();
    const root = doc.createElement("div");
    const secondaryState = createSampleSpecState({
      workspaceRoot: "/repo/wt-secondary",
      workspaceGit: { branch: "feat/secondary", commit: "1234567", detached: false },
    });
    const { bridge, calls } = createFakeBridge({
      async callServerTool(params) {
        calls.callServerTool.push(params);
        return {
          content: [{ type: "text", text: "ok" }],
          structuredContent: createSampleSpecState({
            feature: params?.arguments?.feature ?? "alpha-spec",
            workspaceRoot: "/repo/wt-secondary",
            workspaceGit: { branch: "feat/secondary", commit: "1234567", detached: false },
          }),
        };
      },
    });
    const ctrl = createSpecBoardController({
      doc,
      root,
      bridge,
      isVisible: () => true,
    });
    assert.equal(ctrl.setState(secondaryState), true);
    assert.equal(await ctrl.refresh(), true);
    assert.equal(await ctrl.pollTick(), true);
    assert.equal(await ctrl.pollTick(), true);
    assert.equal(await ctrl.selectFeature("beta-spec"), true);
    assert.equal(calls.callServerTool.length, 4);
    for (const call of calls.callServerTool) {
      assert.equal(call.name, "get_spec_snapshot");
      assert.equal(call.arguments.workspace, "/repo/wt-secondary");
    }

    // Também via setResult
    const resOk = ctrl.setResult({
      content: [{ type: "text", text: "ok" }],
      structuredContent: createSampleSpecState({
        feature: "alpha-spec",
        workspaceRoot: "/repo/wt-tertiary",
      }),
    });
    assert.equal(resOk, true);
    await ctrl.refresh();
    assert.equal(calls.callServerTool[4].arguments.workspace, "/repo/wt-tertiary");
    ctrl.destroy();
  }

  // 2. Quando currentState não possui workspaceRoot, refresh() e selectFeature() omitem a chave "workspace"
  {
    const { doc } = createFakeDom();
    const root = doc.createElement("div");
    const stateNoWs = createSampleSpecState();
    delete stateNoWs.workspaceRoot;
    const { bridge, calls } = createFakeBridge({
      async callServerTool(params) {
        calls.callServerTool.push(params);
        const out = createSampleSpecState({ feature: params?.arguments?.feature ?? "alpha-spec" });
        delete out.workspaceRoot;
        return { content: [{ type: "text", text: "ok" }], structuredContent: out };
      },
    });
    const ctrl = createSpecBoardController({ doc, root, bridge, initialState: stateNoWs });
    assert.equal(await ctrl.refresh(), true);
    assert.equal(await ctrl.selectFeature("beta-spec"), true);
    assert.equal(calls.callServerTool.length, 2);
    for (const call of calls.callServerTool) {
      assert.equal("workspace" in call.arguments, false);
    }
    ctrl.destroy();
  }

  // 3. Troca de workspaceRoot mantendo a mesma feature altera snapshotSignature, re-renderiza e limpa seleção
  {
    const { doc } = createFakeDom();
    const root = doc.createElement("div");
    const stateWt1 = createSampleSpecState({
      feature: "alpha-spec",
      workspaceRoot: "/repo/wt-1",
      workspaceGit: { branch: "feat/one", commit: "1111111", detached: false },
    });
    const stateWt2 = createSampleSpecState({
      feature: "alpha-spec",
      workspaceRoot: "/repo/wt-2",
      workspaceGit: { branch: "feat/two", commit: "2222222", detached: false },
    });
    assert.notEqual(snapshotSignature(stateWt1), snapshotSignature(stateWt2));

    let nextPayload = stateWt2;
    const { bridge } = createFakeBridge({
      async callServerTool(params) {
        return { content: [{ type: "text", text: "ok" }], structuredContent: nextPayload };
      },
    });
    const ctrl = createSpecBoardController({ doc, root, bridge, initialState: stateWt1 });
    ctrl.selectTask("1.1");
    const reqBtn = findAll(
      root,
      (el) => el.getAttribute("data-action") === "toggle-req-preview",
    )[0];
    assert.ok(reqBtn);
    await reqBtn.dispatch("click");
    assert.equal(ctrl.getUiState().selectedTaskId, "1.1");
    assert.equal(ctrl.getUiState().expandedReqKey, "1.1:1.1");

    assert.equal(await ctrl.refresh(), true);
    assert.equal(ctrl.getUiState().selectedTaskId, null);
    assert.equal(ctrl.getUiState().expandedReqKey, null);
    const wsEl = findAll(root, (el) => el.getAttribute("data-testid") === "workspace-root");
    assert.equal(wsEl.length, 1);
    assert.equal(wsEl[0].textContent, "Workspace: /repo/wt-2 (branch: feat/two @ 2222222)");
    ctrl.destroy();
  }

  // 4. Erro WORKSPACE_NOT_ALLOWED exibe erro em statusMessage e limpa activeWorkspaceRoot
  {
    const { doc } = createFakeDom();
    const root = doc.createElement("div");
    const stateWt = createSampleSpecState({ workspaceRoot: "/repo/wt-removed" });
    let callIndex = 0;
    const { bridge, calls } = createFakeBridge({
      async callServerTool(params) {
        calls.callServerTool.push(params);
        callIndex += 1;
        if (callIndex === 1) {
          return {
            isError: true,
            content: [
              {
                type: "text",
                text: "WORKSPACE_NOT_ALLOWED: path is not an authorized git worktree.\nWorkspace: /repo/main",
              },
            ],
          };
        }
        const fallbackState = createSampleSpecState({ workspaceRoot: "/repo/main" });
        return { content: [{ type: "text", text: "ok" }], structuredContent: fallbackState };
      },
    });
    const ctrl = createSpecBoardController({ doc, root, bridge, initialState: stateWt });
    assert.equal(await ctrl.refresh(), false);
    assert.equal(calls.callServerTool[0].arguments.workspace, "/repo/wt-removed");
    assert.ok(ctrl.getUiState().statusMessage.includes("WORKSPACE_NOT_ALLOWED"));

    // Próximo refresh não deve reenviar o workspace rejeitado
    assert.equal(await ctrl.refresh(), true);
    assert.equal("workspace" in calls.callServerTool[1].arguments, false);
    ctrl.destroy();
  }
});

test("test_render_spec_board_surfaces_status_message_when_failing_without_initial_state", async () => {
  const { doc } = createFakeDom();

  // 1. Chamada direta a renderSpecBoard com payload inválido e actions.statusMessage preenchido
  const rootDirect = doc.createElement("div");
  const xssErr =
    "WORKSPACE_NOT_ALLOWED: fora das worktrees (<" +
    "script>alert(1)</" +
    "script>)\nWorkspace: /repo/main (branch: main @ 1234567)";
  const directRes = renderSpecBoard(doc, rootDirect, null, { statusMessage: xssErr });
  assert.equal(directRes.valid, false);
  const directAlert = findAll(rootDirect, (el) => el.getAttribute("role") === "alert");
  assert.equal(directAlert.length, 1);
  assert.ok(directAlert[0].textContent.includes("WORKSPACE_NOT_ALLOWED"));
  assert.ok(directAlert[0].textContent.includes("Workspace: /repo/main (branch: main @ 1234567)"));
  assert.equal(directAlert[0].textContent.includes("Payload spec-state.v1 inválido."), false);
  assert.deepEqual(
    findAll(rootDirect, (el) => ["SCRIPT", "IMG"].includes(el.tagName)),
    [],
  );

  // 2. Fallback para validation.error quando actions.statusMessage estiver ausente ou vazio
  for (const actions of [{}, { statusMessage: "" }]) {
    const rootFallback = doc.createElement("div");
    const fallbackRes = renderSpecBoard(doc, rootFallback, null, actions);
    assert.equal(fallbackRes.valid, false);
    assert.ok(rootFallback.textContent.includes("Payload spec-state.v1 inválido."));
  }

  // 3. Fluxo real do controlador sem estado inicial: setResult(isError) e refresh(isError)
  const rootCtrl = doc.createElement("div");
  const { bridge } = createFakeBridge({
    async callServerTool() {
      return {
        isError: true,
        content: [
          {
            type: "text",
            text: "VALIDATOR_UNSUPPORTED: kit outdated\nWorkspace: /repo/legacy (branch: main @ abcdef1)",
          },
        ],
      };
    },
  });
  const ctrl = createSpecBoardController({ doc, root: rootCtrl, bridge });
  assert.equal(
    ctrl.setResult({
      isError: true,
      content: [
        {
          type: "text",
          text: "WORKSPACE_NOT_ALLOWED: path outside repository worktrees.\nWorkspace: /repo/main",
        },
      ],
    }),
    false,
  );
  assert.ok(rootCtrl.textContent.includes("WORKSPACE_NOT_ALLOWED"));
  assert.ok(rootCtrl.textContent.includes("Workspace: /repo/main"));
  assert.equal(rootCtrl.textContent.includes("Payload spec-state.v1 inválido."), false);

  assert.equal(await ctrl.refresh(), false);
  assert.ok(rootCtrl.textContent.includes("VALIDATOR_UNSUPPORTED"));
  assert.ok(rootCtrl.textContent.includes("Workspace: /repo/legacy (branch: main @ abcdef1)"));
  assert.equal(rootCtrl.textContent.includes("Payload spec-state.v1 inválido."), false);
  ctrl.destroy();
});

test("ui shell is modularized into 10 files with safe DOM APIs and preserved exports", () => {
  const expectedFiles = [
    "types.ts",
    "state.ts",
    "dom.ts",
    "header.ts",
    "tab-overview.ts",
    "tab-tasks.ts",
    "tab-specs.ts",
    "tab-progress.ts",
    "controller.ts",
    "shell.ts",
  ];
  for (const filename of expectedFiles) {
    const fullPath = path.join(UI_SRC_DIR, filename);
    assert.ok(fs.existsSync(fullPath), `Arquivo esperado ausente em src/ui/: ${filename}`);
  }

  const tsFiles = fs.readdirSync(UI_SRC_DIR).filter((f) => f.endsWith(".ts"));
  for (const filename of tsFiles) {
    const content = fs.readFileSync(path.join(UI_SRC_DIR, filename), "utf8");
    for (const forbidden of ["innerHTML", "outerHTML", "eval(", "new Function"]) {
      assert.equal(content.includes(forbidden), false, `${filename} não pode conter ${forbidden}`);
    }
  }

  const exportedFns = {
    validateSpecState,
    parseToolResultState,
    snapshotSignature,
    normalizeSyncLedger,
    formatUiWorkspaceLine,
    renderSpecBoard,
    createSpecBoardController,
  };
  for (const [name, fn] of Object.entries(exportedFns)) {
    assert.equal(typeof fn, "function", `Export público ${name} de shell.ts deve ser função`);
  }

  const sample = createSampleSpecState();
  assert.equal(validateSpecState(sample).ok, true);
  assert.equal(parseToolResultState({ structuredContent: sample }).ok, true);
  assert.ok(snapshotSignature(sample).includes("alpha-spec"));
  assert.equal(normalizeSyncLedger(sample.sync).active, true);
  assert.equal(
    formatUiWorkspaceLine("/repo/wt", { branch: "feat/x", commit: "abc1234", detached: false }),
    "Workspace: /repo/wt (branch: feat/x @ abc1234)",
  );

  const { doc } = createFakeDom();
  const root = doc.createElement("div");
  const rendered = renderSpecBoard(doc, root, sample);
  assert.equal(rendered.valid, true);

  const { bridge } = createFakeBridge();
  const ctrl = createSpecBoardController({ doc, root, bridge, initialState: sample });
  assert.equal(ctrl.getState()?.feature, "alpha-spec");
  ctrl.destroy();
});
