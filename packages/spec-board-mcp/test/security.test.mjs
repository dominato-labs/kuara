import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { z } from "zod";

import {
  SpecStateV1Schema,
  WorkspaceGitInfoSchema,
  WorktreeDivergenceItemSchema,
} from "../src/types.ts";
import {
  MAX_TIMEOUT_MS,
  SpecBoardError,
  buildValidatorEnv,
  isStrictlyInsideBase,
  listAvailableFeatures,
  resolveSafeFeature,
  runValidateSpecJson,
} from "../src/validate.ts";
import { formatToolError, formatWorkspaceLine } from "../src/workspace.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..", "..");
const REAL_VALIDATE_SPEC = path.join(REPO_ROOT, "scripts", "harness", "validate_spec.py");

function createValidSpecFixture(workspaceRoot, feature = "alpha-spec") {
  const specDir = path.join(workspaceRoot, "specs", feature);
  fs.mkdirSync(specDir, { recursive: true });
  fs.writeFileSync(
    path.join(specDir, "requirements.md"),
    [
      `# Requisitos: ${feature}`,
      "",
      "### Requisito 1: Exportação determinística",
      "",
      "**História:** Como operador, quero validar specs, para acompanhar o estado.",
      "",
      "#### Critérios de Aceite",
      "",
      "1. QUANDO `validate_spec.py --json` executar, o sistema DEVE retornar código 0 para spec válida.",
      "",
      "## Fora de Escopo",
      "",
      "- Acesso de rede externo.",
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(specDir, "design.md"),
    [
      `# Design: ${feature}`,
      "",
      "## Segurança",
      "",
      "| Ameaça | Vetor | Controle | Verificação |",
      "| :--- | :--- | :--- | :--- |",
      "| LLM05 | Entrada inválida | Validação estrita | security.test.mjs |",
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(specDir, "tasks.md"),
    [
      `# Plano: ${feature}`,
      "",
      "- [x] 1. Tarefa inicial",
      "  - _Requisitos: 1.1_",
      "- [ ] 2. Tarefa pendente",
      "  - _Requisitos: 1.1_",
      "  - _Depende de: 1_",
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(specDir, "progress.md"),
    [
      `# Progresso: ${feature}`,
      "",
      "- **Fase atual:** Implement",
      "- **Última atualização:** 2026-12-21",
      "",
      "## Core State (Estado Ativo)",
      "",
      "- **Correlation ID:** n/a",
      "- **Sync Mode:** none",
      "- **Wave:** n/a",
      "- **Concluído:** 1",
      "- **Em andamento:** 2",
      "- **Bloqueios e anti-loop:** nenhum",
      "- **Próximo passo:** concluir tarefa 2",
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
  return specDir;
}

function createWorkspaceWithValidator(t) {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-sec-"));
  t.after(() => {
    fs.rmSync(tmpRoot, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 });
  });
  const harnessDir = path.join(tmpRoot, "scripts", "harness");
  fs.mkdirSync(harnessDir, { recursive: true });
  fs.copyFileSync(REAL_VALIDATE_SPEC, path.join(harnessDir, "validate_spec.py"));
  return tmpRoot;
}

function snapshotTreeHashes(dir) {
  const result = {};
  for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      result[entry.name] = snapshotTreeHashes(full);
    } else if (entry.isFile()) {
      result[entry.name] = crypto.createHash("sha256").update(fs.readFileSync(full)).digest("hex");
    }
  }
  return result;
}

test("MAX_TIMEOUT_MS é menor ou igual a 10_000 ms", () => {
  assert.equal(typeof MAX_TIMEOUT_MS, "number");
  assert.ok(MAX_TIMEOUT_MS > 0 && MAX_TIMEOUT_MS <= 10_000);
});

test("runValidateSpecJson retorna spec-state.v1 válido para spec válida e não muta specs/", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  createValidSpecFixture(workspace, "alpha-spec");
  createValidSpecFixture(workspace, "beta-spec");

  const beforeHashes = snapshotTreeHashes(path.join(workspace, "specs"));
  const state = await runValidateSpecJson(workspace, "alpha-spec");
  const afterHashes = snapshotTreeHashes(path.join(workspace, "specs"));

  assert.deepEqual(afterHashes, beforeHashes, "specs/ não pode sofrer nenhuma mutação");
  assert.equal(state.schemaVersion, 1);
  assert.equal(state.feature, "alpha-spec");
  assert.equal(state.validatorPassed, true);
  assert.deepEqual(state.validationErrors, []);
  assert.deepEqual(state.availableFeatures, ["alpha-spec", "beta-spec"]);
  assert.equal(state.gates.length, 4);
  assert.equal(state.tasks.length, 2);
});

test("runValidateSpecJson retorna spec-state.v1 com validatorPassed=false quando spec é inválida (exit 1)", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  const badDir = path.join(workspace, "specs", "broken-spec");
  fs.mkdirSync(badDir, { recursive: true });
  fs.writeFileSync(
    path.join(badDir, "requirements.md"),
    [
      "# Requisitos: broken-spec",
      "",
      "### Requisito 1: Critério vago",
      "",
      "**História:** Como usuário, quero algo rápido.",
      "",
      "#### Critérios de Aceite",
      "",
      "1. O sistema DEVE ser rápido.",
      "",
    ].join("\n"),
    "utf8",
  );

  const state = await runValidateSpecJson(workspace, "broken-spec");
  assert.equal(state.schemaVersion, 1);
  assert.equal(state.feature, "broken-spec");
  assert.equal(state.validatorPassed, false);
  assert.ok(state.validationErrors.length >= 1);
  assert.equal(state.gates[0].sensor, "fail");
});

test("resolveSafeFeature e runValidateSpecJson rejeitam path traversal e nomes fora de kebab-case antes de abrir subprocesso", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  createValidSpecFixture(workspace, "valid-spec");

  // Script espião que gravaria um marcador se fosse executado
  const markerPath = path.join(workspace, "subprocess-was-invoked.txt");
  const spyScript = path.join(workspace, "spy_validate.py");
  fs.writeFileSync(
    spyScript,
    [
      "from pathlib import Path",
      `Path(${JSON.stringify(markerPath)}).write_text("invoked", encoding="utf-8")`,
    ].join("\n"),
    "utf8",
  );

  const invalidInputs = [
    "../x",
    "..",
    "/etc/passwd",
    "C:\\Windows",
    "C:secret",
    "a/b",
    "a\\b",
    "Invalid_Case",
    "has space",
    "-leading-dash",
    "a".repeat(65),
    "bad\0null",
    "",
  ];

  for (const candidate of invalidInputs) {
    assert.throws(
      () => resolveSafeFeature(workspace, candidate),
      (err) =>
        err instanceof SpecBoardError &&
        err.code === "INVALID_FEATURE_PATH" &&
        !err.message.includes(workspace) &&
        !/\n\s+at\s+/.test(err.message),
      `Esperava rejeição INVALID_FEATURE_PATH para ${JSON.stringify(candidate)}`,
    );

    await assert.rejects(
      () => runValidateSpecJson(workspace, candidate, { scriptPath: spyScript }),
      (err) =>
        err instanceof SpecBoardError &&
        err.code === "INVALID_FEATURE_PATH" &&
        !err.message.includes(workspace),
    );
  }

  assert.equal(fs.existsSync(markerPath), false, "Subprocesso não pode ser iniciado para entrada inválida");
});

test("resolveSafeFeature e listAvailableFeatures rejeitam symlink/junction escapando de specs/", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  createValidSpecFixture(workspace, "legit-spec");

  const outsideDir = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-outside-"));
  t.after(() => {
    fs.rmSync(outsideDir, { recursive: true, force: true });
  });
  fs.writeFileSync(path.join(outsideDir, "requirements.md"), "# Secret\n", "utf8");

  const evilLink = path.join(workspace, "specs", "evil-link");
  fs.symlinkSync(outsideDir, evilLink, process.platform === "win32" ? "junction" : "dir");

  const features = listAvailableFeatures(workspace);
  assert.deepEqual(features, ["legit-spec"]);

  assert.throws(
    () => resolveSafeFeature(workspace, "evil-link"),
    (err) =>
      err instanceof SpecBoardError &&
      err.code === "INVALID_FEATURE_PATH" &&
      !err.message.includes(outsideDir) &&
      !err.message.includes(workspace),
  );

  await assert.rejects(
    () => runValidateSpecJson(workspace, "evil-link"),
    (err) =>
      err instanceof SpecBoardError &&
      err.code === "INVALID_FEATURE_PATH" &&
      !err.message.includes(outsideDir),
  );
});

test("listAvailableFeatures ignora pastas com prefixo _ ou .", (t) => {
  const workspace = createWorkspaceWithValidator(t);
  createValidSpecFixture(workspace, "zeta-spec");
  createValidSpecFixture(workspace, "alpha-spec");
  fs.mkdirSync(path.join(workspace, "specs", "_template"), { recursive: true });
  fs.mkdirSync(path.join(workspace, "specs", ".hidden"), { recursive: true });

  assert.deepEqual(listAvailableFeatures(workspace), ["alpha-spec", "zeta-spec"]);
});

test("runValidateSpecJson retorna VALIDATOR_TIMEOUT quando subprocesso excede timeoutMs sem usar sleep no teste", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  createValidSpecFixture(workspace, "slow-spec");

  const hangingScript = path.join(workspace, "hanging_validate.py");
  fs.writeFileSync(
    hangingScript,
    [
      "import threading",
      "threading.Event().wait(30)",
    ].join("\n"),
    "utf8",
  );

  await assert.rejects(
    () => runValidateSpecJson(workspace, "slow-spec", { scriptPath: hangingScript, timeoutMs: 150 }),
    (err) =>
      err instanceof SpecBoardError &&
      err.code === "VALIDATOR_TIMEOUT" &&
      !err.message.includes(workspace),
  );
});

test("runValidateSpecJson retorna VALIDATOR_INVALID_OUTPUT para saída não-JSON e VALIDATOR_NOT_FOUND quando script não existe", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  createValidSpecFixture(workspace, "alpha-spec");

  const garbageScript = path.join(workspace, "garbage_validate.py");
  fs.writeFileSync(garbageScript, 'print("not valid json")', "utf8");

  await assert.rejects(
    () => runValidateSpecJson(workspace, "alpha-spec", { scriptPath: garbageScript }),
    (err) => err instanceof SpecBoardError && err.code === "VALIDATOR_INVALID_OUTPUT",
  );

  const emptyWorkspace = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-empty-"));
  t.after(() => {
    fs.rmSync(emptyWorkspace, { recursive: true, force: true });
  });
  createValidSpecFixture(emptyWorkspace, "alpha-spec");

  await assert.rejects(
    () => runValidateSpecJson(emptyWorkspace, "alpha-spec"),
    (err) => err instanceof SpecBoardError && err.code === "VALIDATOR_NOT_FOUND",
  );
});

test("runValidateSpecJson retorna VALIDATOR_UNSUPPORTED com raiz, script e orientação quando validador não suporta --json", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  createValidSpecFixture(workspace, "alpha-spec");

  for (const [label, code] of [
    [
      "stdout-backticks-real-legacy",
      'import sys\nprint("SPEC USAGE ERROR: expected `--all` or one spec folder, got [\'--json\', \'specs/alpha-spec\']")\nsys.exit(2)\n',
    ],
    [
      "stdout-plain",
      'import sys\nprint("SPEC USAGE ERROR: expected --all or one spec folder")\nsys.exit(2)\n',
    ],
    [
      "stderr-backticks",
      'import sys\nprint("SPEC USAGE ERROR: expected `--all` or one spec folder", file=sys.stderr)\nsys.exit(2)\n',
    ],
  ]) {
    const legacyScript = path.join(workspace, `legacy_${label}_validate.py`);
    fs.writeFileSync(legacyScript, code, "utf8");

    await assert.rejects(
      () => runValidateSpecJson(workspace, "alpha-spec", { scriptPath: legacyScript }),
      (err) =>
        err instanceof SpecBoardError &&
        err.code === "VALIDATOR_UNSUPPORTED" &&
        err.message.includes(workspace) &&
        err.message.includes(legacyScript) &&
        /--json/.test(err.message) &&
        /update/i.test(err.message),
      `Esperava VALIDATOR_UNSUPPORTED para saída em ${label}`,
    );
  }
});

test("runValidateSpecJson não gera falso positivo VALIDATOR_UNSUPPORTED quando spec válida cita mensagem de erro legada", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  const specDir = createValidSpecFixture(workspace, "legacy-phrase-spec");
  fs.writeFileSync(
    path.join(specDir, "requirements.md"),
    [
      "# Requisitos: legacy-phrase-spec",
      "",
      "### Requisito 1: Compatibilidade com kit legado",
      "",
      "**História:** Como operador, quero detectar SPEC USAGE ERROR: expected `--all` or one spec folder.",
      "",
      "#### Critérios de Aceite",
      "",
      "1. QUANDO o validador imprimir `SPEC USAGE ERROR: expected --all or one spec folder`, o servidor DEVE retornar VALIDATOR_UNSUPPORTED.",
      "",
      "## Fora de Escopo",
      "",
      "- Nenhum.",
      "",
    ].join("\n"),
    "utf8",
  );

  const state = await runValidateSpecJson(workspace, "legacy-phrase-spec");
  assert.equal(state.validatorPassed, true);
  assert.equal(state.feature, "legacy-phrase-spec");
});

test("runValidateSpecJson rejeita validador symlink fora do workspace e não repassa variáveis secretas do process.env", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  createValidSpecFixture(workspace, "env-spec");

  // 1. Env allowlist: segredo sintético no ambiente pai não pode vazar para o subprocesso
  const secretKey = "SPEC_BOARD_SYNTHETIC_SECRET";
  const secretVal = "tok_" + "secret_value_not_inherited";
  process.env[secretKey] = secretVal;
  t.after(() => {
    delete process.env[secretKey];
  });

  const envCheckScript = path.join(workspace, "env_check_validate.py");
  fs.writeFileSync(
    envCheckScript,
    [
      "import json, os, sys",
      `leaked = os.environ.get(${JSON.stringify(secretKey)})`,
      'if leaked is not None:',
      '    print("LEAKED_ENV_SECRET", file=sys.stderr)',
      '    sys.exit(9)',
      'print("SPEC USAGE ERROR: expected `--all` or one spec folder")',
      'sys.exit(2)',
    ].join("\n"),
    "utf8",
  );

  await assert.rejects(
    () => runValidateSpecJson(workspace, "env-spec", { scriptPath: envCheckScript }),
    (err) => err instanceof SpecBoardError && err.code === "VALIDATOR_UNSUPPORTED",
    "Subprocesso não pode herdar variáveis arbitrárias fora da allowlist",
  );

  // 2. Symlink escape em scripts/harness/validate_spec.py
  const evilWs = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-evil-val-"));
  const outsideDir = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-outside-val-"));
  t.after(() => {
    fs.rmSync(evilWs, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 });
    fs.rmSync(outsideDir, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 });
  });
  createValidSpecFixture(evilWs, "alpha-spec");
  const outsideScript = path.join(outsideDir, "validate_spec.py");
  fs.writeFileSync(outsideScript, 'raise RuntimeError("should never execute")\n', "utf8");
  fs.mkdirSync(path.join(evilWs, "scripts", "harness"), { recursive: true });
  const linkTarget = path.join(evilWs, "scripts", "harness", "validate_spec.py");
  try {
    fs.symlinkSync(outsideScript, linkTarget, "file");
  } catch (symErr) {
    // Em Windows sem Developer Mode, file symlink pode exigir privilégio; testar directory junction em scripts/harness
    if (symErr && typeof symErr === "object" && "code" in symErr && symErr.code === "EPERM") {
      fs.rmSync(path.join(evilWs, "scripts", "harness"), { recursive: true, force: true });
      fs.symlinkSync(outsideDir, path.join(evilWs, "scripts", "harness"), "junction");
    } else {
      throw symErr;
    }
  }

  await assert.rejects(
    () => runValidateSpecJson(evilWs, "alpha-spec"),
    (err) =>
      err instanceof SpecBoardError &&
      err.code === "INVALID_FEATURE_PATH" &&
      !err.message.includes(outsideDir),
    "Validador via symlink/junction escapando do workspace deve ser rejeitado",
  );
});

test("runValidateSpecJson decodifica acentos PT-BR sem PYTHONUTF8/PYTHONIOENCODING e não vaza path absoluto para spec inexistente", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  const specDir = path.join(workspace, "specs", "ptbr-spec");
  fs.mkdirSync(specDir, { recursive: true });
  fs.writeFileSync(
    path.join(specDir, "requirements.md"),
    [
      "# Requisitos: Catálogo e Segurança",
      "",
      "### Requisito 1: Catálogo de Segurança",
      "",
      "**História:** Como auditor, quero Catálogo e Segurança em UTF-8, para evitar corrupção.",
      "",
      "#### Critérios de Aceite",
      "",
      "1. QUANDO `runValidateSpecJson` executar, o sistema DEVE preservar Catálogo e Segurança.",
      "",
      "## Fora de Escopo",
      "",
      "- Saída com caracteres corrompidos.",
      "",
    ].join("\n"),
    "utf8",
  );

  const prevUtf8 = process.env.PYTHONUTF8;
  const prevIoEnc = process.env.PYTHONIOENCODING;
  delete process.env.PYTHONUTF8;
  delete process.env.PYTHONIOENCODING;
  t.after(() => {
    if (prevUtf8 === undefined) delete process.env.PYTHONUTF8;
    else process.env.PYTHONUTF8 = prevUtf8;
    if (prevIoEnc === undefined) delete process.env.PYTHONIOENCODING;
    else process.env.PYTHONIOENCODING = prevIoEnc;
  });

  const state = await runValidateSpecJson(workspace, "ptbr-spec");
  assert.equal(state.validatorPassed, true);
  const serialized = JSON.stringify(state);
  assert.equal(serialized.includes("\uFFFD"), false, "Não pode conter replacement char U+FFFD");
  assert.ok(state.requirements[0].title.includes("Catálogo"));
  assert.ok(state.requirements[0].title.includes("Segurança"));

  const missingState = await runValidateSpecJson(workspace, "nonexistent-spec-check");
  assert.equal(missingState.validatorPassed, false);
  assert.ok(missingState.validationErrors.length >= 1);
  const errFile = missingState.validationErrors[0].file;
  assert.equal(errFile, "specs/nonexistent-spec-check");
  assert.equal(errFile.includes(workspace), false, "validationErrors[0].file não pode vazar caminho absoluto");
  assert.equal(path.isAbsolute(errFile), false);
});

function createLegacySingleRepoPayload(overrides = {}) {
  return {
    schemaVersion: 1,
    feature: "legacy-single",
    availableFeatures: ["legacy-single"],
    phase: "Implement",
    validatorPassed: true,
    validationErrors: [],
    files: {
      req: { filename: "requirements.md", exists: true, uri: "specs/legacy-single/requirements.md" },
      des: { filename: "design.md", exists: true, uri: "specs/legacy-single/design.md" },
      tsk: { filename: "tasks.md", exists: true, uri: "specs/legacy-single/tasks.md" },
      prog: { filename: "progress.md", exists: true, uri: "specs/legacy-single/progress.md" },
    },
    gates: [
      { id: 1, phase: "Specify", sensor: "pass", human: "approved", label: "Requisitos" },
      { id: 2, phase: "Design", sensor: "pass", human: "approved", label: "Design" },
      { id: 3, phase: "Tasks", sensor: "pass", human: "approved", label: "Tarefas" },
      { id: 4, phase: "Implement", sensor: "pending", human: "pending", label: "Implementação" },
    ],
    requirements: [],
    outOfScope: [],
    decisions: [],
    threats: { items: [], uncoveredNote: "" },
    tasks: [
      {
        id: "1.1",
        sliceId: "1",
        sliceTitle: "1. Núcleo",
        title: "Implementar núcleo",
        status: "todo",
        optional: false,
        requirements: ["1.1"],
        dependsOn: [],
        demo: null,
      },
    ],
    progress: {
      lastUpdated: "2026-12-21",
      coreState: {
        correlationId: "n/a",
        syncMode: "none",
        wave: "n/a",
        completed: [],
        inProgress: null,
        nextStep: "Implementar 1.1",
      },
      gates: [
        { id: 1, checked: true, sensor: "pass", human: "approved" },
        { id: 2, checked: true, sensor: "pass", human: "approved" },
        { id: 3, checked: true, sensor: "pass", human: "approved" },
        { id: 4, checked: false, sensor: "pending", human: "pending" },
      ],
      antiLoop: { count: 0, blockerNote: null },
      recall: [],
    },
    sync: null,
    finalChecks: {
      mandatoryTasksTotal: 1,
      mandatoryTasksDone: 0,
      hasIndependentVerdictPass: false,
    },
    ...overrides,
  };
}

test("test_spec_state_schema_single_repo_defaults", () => {
  z.config({ jitless: true });
  const parsed = SpecStateV1Schema.parse(createLegacySingleRepoPayload());

  assert.equal(parsed.tasks[0].executor, "agent");
  assert.deepEqual(parsed.waitingHuman, {
    active: false,
    pendingTaskIds: [],
    blockingWave: null,
  });
  assert.equal(parsed.riskTier, null);
  assert.equal(parsed.crossRepo, null);
  assert.equal(parsed.progress.coreState.handoffOrigin, "n/a");
  assert.equal(parsed.progress.coreState.peerSpec, "n/a");
});

test("test_run_validate_spec_json_parses_cross_repo_and_human_executor", async (t) => {
  const workspace = createWorkspaceWithValidator(t);
  const specDir = createValidSpecFixture(workspace, "xrepo-human");
  const targetDigest = `jcs-sha256-v1:${"a".repeat(64)}`;
  const baseDigest = targetDigest;

  fs.writeFileSync(
    path.join(specDir, "tasks.md"),
    [
      "# Plano: xrepo-human",
      "",
      "- [ ] 1. Fatia 1",
      "  - [x] 1.1 Preparar contrato",
      "    - _Requisitos: 1.1_",
      "  - [ ] 1.2 Validar corte humano",
      "    - _Executor: humano_",
      "    - _Requisitos: 1.1_",
      "    - _Depende de: 1.1_",
      "",
    ].join("\n"),
    "utf8",
  );

  fs.writeFileSync(
    path.join(specDir, "progress.md"),
    [
      "# Progresso: xrepo-human",
      "",
      "- **Fase atual:** Implement",
      "- **Última atualização:** 2026-12-22",
      "",
      "## Core State (Estado Ativo)",
      "",
      "- **Correlation ID:** orders-checkout-v2",
      "- **Sync Mode:** cross-repo",
      "- **Wave:** 1",
      `- **Handoff Origem:** orders-api@${targetDigest} (specs/orders/handoff-storefront.md)`,
      "- **Spec Par:** orders-api:specs/orders-v2",
      "- **Concluído:** 1.1",
      "- **Em andamento:** 1.2",
      "- **Bloqueios e anti-loop:** nenhum",
      "- **Próximo passo:** aguardar tarefa humana 1.2",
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

  fs.writeFileSync(
    path.join(specDir, "spec.meta.json"),
    JSON.stringify({
      schema_version: "xrepo-spec-meta-v1",
      correlation_id: "orders-checkout-v2",
      role: "consumer",
      interaction_class: "api_data",
      topology_mode: "federated",
      touched_edges: ["orders-to-storefront"],
      depends_on: [],
      target_contract_digest: targetDigest,
      base_contract_digest: baseDigest,
      new_public_surface: false,
      touches_auth_or_collections: false,
      security_threat_delta: "none",
      affected_paths: ["src/client.ts"],
      destructive_migration: false,
      change_type: "additive",
      reversible: true,
      wave_stage: "rollout",
      canary_digest: null,
      conformance_profile: "storefront-v1",
      rollback_order: [],
    }),
    "utf8",
  );

  fs.writeFileSync(
    path.join(workspace, ".spec-lock.json"),
    JSON.stringify({
      schema_version: "xrepo-lock-v1",
      edges: {
        "orders-to-storefront": {
          owner_repo: "orders-api",
          interaction_class: "api_data",
          sealed_stage: "post_merge",
          contract_digest: targetDigest,
          anchor_ref: "a".repeat(40),
          updated_at: "2026-12-21T12:00:00Z",
        },
      },
    }),
    "utf8",
  );

  fs.writeFileSync(
    path.join(specDir, "handoff-storefront.md"),
    `# Handoff Storefront\n\nContrato selado: ${targetDigest}\n`,
    "utf8",
  );

  const state = await runValidateSpecJson(workspace, "xrepo-human");
  assert.equal(state.validatorPassed, true);

  const humanTask = state.tasks.find((task) => task.id === "1.2");
  assert.ok(humanTask);
  assert.equal(humanTask.executor, "human");

  assert.deepEqual(state.waitingHuman, {
    active: true,
    pendingTaskIds: ["1.2"],
    blockingWave: "1",
  });

  assert.ok(state.riskTier);
  assert.equal(state.riskTier.tier, "TIER_1_HOTL");
  assert.deepEqual(state.riskTier.collapsedGates, [1, 2, 3]);
  assert.equal(state.riskTier.preconditions.length, 5);
  assert.ok(state.riskTier.preconditions.every((item) => item.passed === true));

  assert.ok(state.crossRepo);
  assert.equal(state.crossRepo.meta?.schema_version, "xrepo-spec-meta-v1");
  assert.equal(state.crossRepo.meta?.valid, true);
  assert.equal(state.crossRepo.meta?.role, "consumer");
  assert.equal(state.crossRepo.lock?.schema_version, "xrepo-lock-v1");
  assert.equal(state.crossRepo.lock?.valid, true);
  assert.equal(state.crossRepo.lock?.edges[0]?.edge, "orders-to-storefront");
  assert.equal(state.crossRepo.handoffs.length, 1);
  assert.equal(state.crossRepo.handoffs[0].filename, "handoff-storefront.md");
  assert.equal(state.crossRepo.handoffs[0].withinBudget, true);
  assert.equal(state.crossRepo.handoffs[0].digestMatches, true);

  assert.equal(
    state.progress.coreState.handoffOrigin,
    `orders-api@${targetDigest} (specs/orders/handoff-storefront.md)`,
  );
  assert.equal(state.progress.coreState.peerSpec, "orders-api:specs/orders-v2");
});

test("test_spec_state_schema_accepts_extended_ledger_v1_and_legacy_sync", () => {
  z.config({ jitless: true });

  const extendedLedger = {
    schema_version: 1,
    correlation_id: "orders-checkout-v2",
    mode: "cross-repo",
    feature: "checkout-ui",
    global_status: "IN_PROGRESS",
    expected_contract_digest: `jcs-sha256-v1:${"a".repeat(64)}`,
    participants: {
      "orders-bff": {
        role: "hybrid",
        target_contract_digest: `jcs-sha256-v1:${"a".repeat(64)}`,
        touched_edges: ["orders-to-bff", "bff-to-storefront"],
        verify_passed: true,
        review_verdict: "PASS",
      },
    },
  };

  const legacyLedger = {
    schema_version: 1,
    correlation_id: "wave-sync-01",
    mode: "cross-repo",
    feature: "alpha",
    global_status: "PRODUCER_READY",
    participants: {
      api: { role: "producer", status: "done" },
    },
  };

  const syntheticObject = { provider: "trello", status: "synced" };

  for (const syncCandidate of [extendedLedger, legacyLedger, syntheticObject, null]) {
    const parsed = SpecStateV1Schema.parse(createLegacySingleRepoPayload({ sync: syncCandidate }));
    assert.deepEqual(parsed.sync, syncCandidate);
  }
});

test("resolveValidatorScript e runValidateSpecJson suportam consumidor no layout .harness/runtime/", async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-dotdir-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 }));
  fs.mkdirSync(path.join(dir, ".git"), { recursive: true });
  fs.mkdirSync(path.join(dir, ".harness", "runtime"), { recursive: true });
  fs.copyFileSync(
    REAL_VALIDATE_SPEC,
    path.join(dir, ".harness", "runtime", "validate_spec.py"),
  );
  createValidSpecFixture(dir, "dotdir-consumer-spec");

  const state = await runValidateSpecJson(dir, "dotdir-consumer-spec");
  assert.equal(state.feature, "dotdir-consumer-spec");
  assert.equal(state.validatorPassed, true);
});

test("SpecStateV1Schema mantém retrocompatibilidade sem workspaceGit nem worktreeDivergence", () => {
  z.config({ jitless: true });
  const legacy = SpecStateV1Schema.parse(createLegacySingleRepoPayload());
  assert.equal(legacy.workspaceGit, undefined);
  assert.equal(legacy.worktreeDivergence, undefined);

  const withNullGit = SpecStateV1Schema.parse(
    createLegacySingleRepoPayload({
      workspaceRoot: "/tmp/repo",
      workspaceGit: null,
    }),
  );
  assert.equal(withNullGit.workspaceRoot, "/tmp/repo");
  assert.equal(withNullGit.workspaceGit, null);

  const withWorktreeData = SpecStateV1Schema.parse(
    createLegacySingleRepoPayload({
      workspaceRoot: "/tmp/repo-wt",
      workspaceGit: {
        branch: "feat/wt",
        commit: "a1b2c3d",
        detached: false,
      },
      worktreeDivergence: [
        {
          workspaceRoot: "/tmp/repo",
          branch: "main",
          commit: "1234567",
          differingFiles: ["tasks.md"],
        },
      ],
    }),
  );
  assert.deepEqual(withWorktreeData.workspaceGit, {
    branch: "feat/wt",
    commit: "a1b2c3d",
    detached: false,
  });
  assert.deepEqual(withWorktreeData.worktreeDivergence, [
    {
      workspaceRoot: "/tmp/repo",
      branch: "main",
      detached: false,
      commit: "1234567",
      differingFiles: ["tasks.md"],
    },
  ]);
});

test("WorkspaceGitInfoSchema valida branch, commit 7-12 hex e detached", () => {
  z.config({ jitless: true });
  assert.deepEqual(
    WorkspaceGitInfoSchema.parse({
      branch: "feat/worktree",
      commit: "1a2b3c4",
      detached: false,
    }),
    {
      branch: "feat/worktree",
      commit: "1a2b3c4",
      detached: false,
    },
  );
  assert.deepEqual(
    WorkspaceGitInfoSchema.parse({
      branch: null,
      commit: "1a2b3c4d5e6f",
      detached: true,
    }),
    {
      branch: null,
      commit: "1a2b3c4d5e6f",
      detached: true,
    },
  );
  assert.deepEqual(
    WorkspaceGitInfoSchema.parse({
      branch: "main",
      commit: null,
      detached: false,
    }),
    {
      branch: "main",
      commit: null,
      detached: false,
    },
  );

  for (const invalidCommit of ["xyz", "abc12", "1234567890abc", "123456G", "ABCDEF1", ""]) {
    assert.equal(
      WorkspaceGitInfoSchema.safeParse({
        branch: "main",
        commit: invalidCommit,
        detached: false,
      }).success,
      false,
      `Esperava rejeição para commit inválido ${JSON.stringify(invalidCommit)}`,
    );
  }
});

test("WorktreeDivergenceItemSchema valida campos obrigatórios, default de detached e commit opcional", () => {
  z.config({ jitless: true });
  const minimal = WorktreeDivergenceItemSchema.parse({
    workspaceRoot: "/tmp/wt-1",
    branch: "feat/a",
    differingFiles: ["tasks.md"],
  });
  assert.deepEqual(minimal, {
    workspaceRoot: "/tmp/wt-1",
    branch: "feat/a",
    detached: false,
    differingFiles: ["tasks.md"],
  });

  const detachedWithNullCommit = WorktreeDivergenceItemSchema.parse({
    workspaceRoot: "/tmp/wt-2",
    branch: null,
    detached: true,
    commit: null,
    differingFiles: ["requirements.md", "design.md"],
  });
  assert.equal(detachedWithNullCommit.detached, true);
  assert.equal(detachedWithNullCommit.commit, null);

  for (const invalidItem of [
    { workspaceRoot: "", branch: "main", differingFiles: ["tasks.md"] },
    { workspaceRoot: "/tmp/wt", branch: "main", differingFiles: [""] },
    { workspaceRoot: "/tmp/wt", branch: "main", commit: "xyz", differingFiles: ["tasks.md"] },
    { workspaceRoot: "/tmp/wt", branch: "main", commit: "abc12", differingFiles: ["tasks.md"] },
  ]) {
    assert.equal(WorktreeDivergenceItemSchema.safeParse(invalidItem).success, false);
  }
});

test("SpecBoardError aceita WORKSPACE_NOT_ALLOWED e validate.ts exporta buildValidatorEnv e isStrictlyInsideBase", (t) => {
  const err = new SpecBoardError("WORKSPACE_NOT_ALLOWED", "Workspace outside worktree allowlist.");
  assert.ok(err instanceof SpecBoardError);
  assert.equal(err.code, "WORKSPACE_NOT_ALLOWED");

  const secretKey = "SPEC_BOARD_TEST_NON_ALLOWLISTED_VAR";
  process.env[secretKey] = "synthetic_" + "secret_val";
  t.after(() => {
    delete process.env[secretKey];
  });

  const env = buildValidatorEnv();
  assert.equal(env.PYTHONUTF8, "1");
  assert.equal(env.PYTHONIOENCODING, "utf-8");
  assert.equal(env[secretKey], undefined);

  const base = path.resolve(os.tmpdir(), "spec-board-base-dir");
  const inside = path.join(base, "specs", "alpha");
  const outside = path.resolve(os.tmpdir(), "spec-board-other-dir");
  assert.equal(isStrictlyInsideBase(base, base), false);
  assert.equal(isStrictlyInsideBase(base, inside), true);
  assert.equal(isStrictlyInsideBase(base, outside), false);
});

test("formatWorkspaceLine formata branch normal, HEAD destacado, sem commit e sem Git", () => {
  assert.equal(
    formatWorkspaceLine("/tmp/repo-wt", {
      branch: "feat/wt-test",
      commit: "a1b2c3d",
      detached: false,
    }),
    "Workspace: /tmp/repo-wt (branch: feat/wt-test @ a1b2c3d)",
  );

  assert.equal(
    formatWorkspaceLine("/tmp/repo-wt", {
      branch: "main",
      commit: null,
      detached: false,
    }),
    "Workspace: /tmp/repo-wt (branch: main)",
  );

  assert.equal(
    formatWorkspaceLine("/tmp/repo-wt", {
      branch: null,
      commit: "1a2b3c4",
      detached: true,
    }),
    "Workspace: /tmp/repo-wt (HEAD destacado @ 1a2b3c4)",
  );

  assert.equal(
    formatWorkspaceLine("/tmp/repo-wt", {
      branch: null,
      commit: null,
      detached: true,
    }),
    "Workspace: /tmp/repo-wt (HEAD destacado)",
  );

  assert.equal(formatWorkspaceLine("/tmp/non-git", null), "Workspace: /tmp/non-git");
  assert.equal(formatWorkspaceLine("/tmp/non-git"), "Workspace: /tmp/non-git");
});

test("formatToolError inclui linha Workspace segura e omite stack trace em erros de domínio e internos", () => {
  const gitInfo = { branch: "main", commit: "abc1234", detached: false };
  const logs = [];

  for (const [code, message] of [
    ["WORKSPACE_NOT_ALLOWED", "Requested workspace is outside the authorized Git worktrees."],
    ["INVALID_FEATURE_PATH", "Invalid feature identifier; expected kebab-case [a-z0-9-]."],
    ["NO_SPECS_FOUND", "No spec folders found under specs/."],
  ]) {
    const err = new SpecBoardError(code, message);
    const formatted = formatToolError(err, "/tmp/repo", gitInfo, (msg) => logs.push(msg));
    assert.ok(formatted.startsWith(`${code}: ${message}`));
    assert.ok(formatted.includes("Workspace: /tmp/repo (branch: main @ abc1234)"));
    assert.ok(!/\n\s+at\s+/.test(formatted));
  }

  // VALIDATOR_UNSUPPORTED menciona o path na mensagem, mas ainda deve incluir a linha Workspace com branch/commit
  const unsupported = new SpecBoardError(
    "VALIDATOR_UNSUPPORTED",
    "Validator script in workspace (/tmp/repo) does not support --json.",
  );
  const formattedUnsupported = formatToolError(unsupported, "/tmp/repo", gitInfo, (msg) => logs.push(msg));
  assert.ok(
    formattedUnsupported.includes("Workspace: /tmp/repo (branch: main @ abc1234)"),
    `Esperava linha Workspace com branch/commit em VALIDATOR_UNSUPPORTED, veio: ${formattedUnsupported}`,
  );
  assert.equal(formattedUnsupported.split("Workspace:").length - 1, 1);

  // Não duplica Workspace quando a mensagem já inclui exatamente a linha Workspace completa
  const alreadyHasWorkspaceLine = new SpecBoardError(
    "NO_SPECS_FOUND",
    "No specs.\nWorkspace: /tmp/repo (branch: main @ abc1234)",
  );
  const formattedAlready = formatToolError(alreadyHasWorkspaceLine, "/tmp/repo", gitInfo, (msg) => logs.push(msg));
  assert.equal(formattedAlready.split("Workspace:").length - 1, 1);

  // Erro inesperado vira INTERNAL_ERROR sem stack trace na saída ao cliente
  const internal = new Error("secret path C:\\Users\\dev\\internal.ts failed");
  internal.stack = "Error: secret path\n    at Object.<anonymous> (C:\\Users\\dev\\server.ts:42:7)";
  const formattedInternal = formatToolError(internal, "/tmp/repo", {
    branch: null,
    commit: "def5678",
    detached: true,
  }, (msg) => logs.push(msg));
  assert.equal(
    formattedInternal,
    "INTERNAL_ERROR: failed to load spec state.\nWorkspace: /tmp/repo (HEAD destacado @ def5678)",
  );
  assert.ok(!/\n\s+at\s+/.test(formattedInternal));
  assert.equal(logs.length, 1);
  assert.ok(logs[0].includes("unexpected error"));
});
