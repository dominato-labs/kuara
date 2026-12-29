import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..", "..");
const REAL_VALIDATE_SPEC = path.join(REPO_ROOT, "scripts", "harness", "validate_spec.py");
const SERVER_PATH = path.resolve(__dirname, "..", "dist", "server.mjs");

function writeSpec(workspaceRoot, feature) {
  const dir = path.join(workspaceRoot, "specs", feature);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(
    path.join(dir, "requirements.md"),
    [
      `# Requisitos: ${feature}`,
      "",
      "### Requisito 1: Contrato MCP",
      "",
      "**História:** Como engenheiro, quero abrir o painel, para inspecionar a spec.",
      "",
      "#### Critérios de Aceite",
      "",
      "1. QUANDO `open_spec_board` for chamado, o servidor DEVE retornar `spec-state.v1`.",
      "",
      "## Fora de Escopo",
      "",
      "- Edição de Markdown.",
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(dir, "design.md"),
    [
      `# Design: ${feature}`,
      "",
      "## Segurança",
      "",
      "| Ameaça | Vetor | Controle | Verificação |",
      "| :--- | :--- | :--- | :--- |",
      "| LLM01 | Conteúdo não confiável | textContent | smoke.mjs |",
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(dir, "tasks.md"),
    [
      `# Plano: ${feature}`,
      "",
      "- [x] 1. Base",
      "  - _Requisitos: 1.1_",
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    path.join(dir, "progress.md"),
    [
      `# Progresso: ${feature}`,
      "",
      "- **Fase atual:** Review",
      "- **Última atualização:** 2026-12-21",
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
}

const tmpWorkspace = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-smoke-"));
fs.mkdirSync(path.join(tmpWorkspace, "scripts", "harness"), { recursive: true });
fs.copyFileSync(REAL_VALIDATE_SPEC, path.join(tmpWorkspace, "scripts", "harness", "validate_spec.py"));
writeSpec(tmpWorkspace, "alpha-spec");
writeSpec(tmpWorkspace, "beta-spec");

const child = spawn(process.execPath, [SERVER_PATH], {
  stdio: ["pipe", "pipe", "pipe"],
  env: {
    ...process.env,
    SPEC_BOARD_WORKSPACE: tmpWorkspace,
  },
});

let stderrBuf = "";
child.stderr.on("data", (chunk) => {
  stderrBuf += chunk.toString("utf8");
});

const pending = new Map();
let stdoutRemainder = "";

child.stdout.on("data", (chunk) => {
  stdoutRemainder += chunk.toString("utf8");
  const lines = stdoutRemainder.split(/\r?\n/);
  stdoutRemainder = lines.pop() ?? "";
  for (const line of lines) {
    if (!line.trim()) continue;
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      throw new Error(`Saída não-JSON em stdout (violação STDIO): ${line}`);
    }
    if (msg.id !== undefined && pending.has(msg.id)) {
      const { resolve } = pending.get(msg.id);
      pending.delete(msg.id);
      resolve(msg);
    }
  }
});

let nextId = 1;
function sendRequest(method, params = {}) {
  const id = nextId++;
  const payload = JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n";
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`Timeout aguardando resposta para ${method}`));
    }, 8000);
    pending.set(id, {
      resolve: (msg) => {
        clearTimeout(timer);
        resolve(msg);
      },
    });
    child.stdin.write(payload);
  });
}

function sendNotification(method, params = {}) {
  child.stdin.write(JSON.stringify({ jsonrpc: "2.0", method, params }) + "\n");
}

try {
  const initRes = await sendRequest("initialize", {
    protocolVersion: "2025-03-26",
    capabilities: {},
    clientInfo: { name: "spec-board-smoke", version: "0.1.0" },
  });
  assert.equal(initRes.error, undefined);
  assert.ok(initRes.result.capabilities.tools);
  assert.ok(initRes.result.capabilities.resources);
  sendNotification("notifications/initialized");

  // 1. tools/list metadata
  const toolsRes = await sendRequest("tools/list");
  const openTool = toolsRes.result.tools.find((t) => t.name === "open_spec_board");
  const snapshotTool = toolsRes.result.tools.find((t) => t.name === "get_spec_snapshot");
  assert.ok(openTool, "open_spec_board deve estar registrado");
  assert.ok(snapshotTool, "get_spec_snapshot deve estar registrado");
  assert.equal(openTool._meta?.ui?.resourceUri, "ui://spec-board/app.html");
  assert.deepEqual(
    openTool._meta?.["com.google.antigravity/ui"]?.entrypoints?.map((e) => e.type),
    ["aux_pane", "global"],
  );
  assert.deepEqual(snapshotTool._meta?.ui?.visibility, ["app"]);

  // 2. open_spec_board({})
  const openRes = await sendRequest("tools/call", {
    name: "open_spec_board",
    arguments: {},
  });
  assert.equal(openRes.error, undefined);
  assert.notEqual(openRes.result.isError, true);
  assert.ok(Array.isArray(openRes.result.content) && openRes.result.content.length >= 1);
  assert.equal(openRes.result.content[0].type, "text");
  assert.ok(openRes.result.content[0].text.includes("alpha-spec"));
  assert.ok(
    openRes.result.content[0].text.includes(`Workspace: ${tmpWorkspace}`),
    "Resumo deve informar a raiz lida",
  );
  const openState = openRes.result.structuredContent;
  assert.equal(openState.schemaVersion, 1);
  assert.equal(openState.workspaceRoot, tmpWorkspace);
  assert.equal(openState.feature, "alpha-spec");
  assert.deepEqual(openState.availableFeatures, ["alpha-spec", "beta-spec"]);

  // 3. get_spec_snapshot({ feature: "beta-spec" })
  const snapRes = await sendRequest("tools/call", {
    name: "get_spec_snapshot",
    arguments: { feature: "beta-spec" },
  });
  assert.equal(snapRes.error, undefined);
  assert.notEqual(snapRes.result.isError, true);
  assert.equal(snapRes.result.structuredContent.feature, "beta-spec");
  assert.deepEqual(snapRes.result.structuredContent.availableFeatures, ["alpha-spec", "beta-spec"]);

  // 4. open_spec_board({ feature: "../escape" }) -> isError: true sem stack trace
  const badRes = await sendRequest("tools/call", {
    name: "open_spec_board",
    arguments: { feature: "../escape" },
  });
  assert.equal(badRes.result.isError, true);
  const badText = badRes.result.content[0].text;
  assert.ok(badText.includes("INVALID_FEATURE_PATH"), `Esperava INVALID_FEATURE_PATH, veio: ${badText}`);
  assert.ok(
    badText.includes(`Workspace: ${tmpWorkspace}`),
    `Erro deve informar a raiz lida, veio: ${badText}`,
  );
  assert.ok(!/\n\s+at\s+/.test(badText), "Erro não pode vazar stack trace");

  // 5. resources/read ui://spec-board/app.html
  const resRead = await sendRequest("resources/read", { uri: "ui://spec-board/app.html" });
  assert.equal(resRead.result.contents[0].mimeType, "text/html;profile=mcp-app");
  const html = resRead.result.contents[0].text;
  assert.equal(typeof html, "string");
  assert.ok(Buffer.byteLength(html, "utf8") < 10_485_760, "app.html deve ser menor que 10 MiB");
  assert.ok(html.startsWith("<!DOCTYPE html>"));
  assert.ok(html.includes("default-src 'none'"));
  assert.ok(!html.includes("unsafe-eval"));
  assert.ok(html.includes("--sb-bg-0"), "app.html deve embutir CSS v0.4.0 (--sb-bg-0)");
  assert.ok(html.includes("@container"), "app.html deve embutir @container queries v0.4.0");
  assert.ok(html.includes("0.4.0"), "app.html deve conter versão 0.4.0 do bundle");
  assert.equal(html.includes("get_demo_state"), false, "app.html não pode conter get_demo_state");
  assert.equal(html.includes("Simular avanço"), false, "app.html não pode conter Simular avanço");
  assert.equal(html.includes("Reiniciar simulação"), false, "app.html não pode conter Reiniciar simulação");
  assert.equal(/url\(\s*['"]?https?:/i.test(html), false, "app.html não pode conter url(http...");
  assert.equal(/<script\b[^>]*\bsrc\s*=/i.test(html), false, "app.html não pode referenciar scripts externos");
  assert.match(html, /<script>[\s\S]+<\/script>/i, "app.html deve conter script inline empacotado");
  assert.ok(html.includes("get_spec_snapshot"), "app.html deve conter lógica do painel Spec Board");

  console.log("SMOKE TEST PASS: stdio JSON-RPC limpo, tools/list, open_spec_board, get_spec_snapshot, erro seguro e resources/read OK.");
  if (stderrBuf.trim()) {
    console.log("STDERR esperado:", stderrBuf.trim());
  }
} finally {
  child.kill();
}

async function verifyWorkspaceCliFlag(cliArgs) {
  const cleanEnv = { ...process.env };
  delete cleanEnv.SPEC_BOARD_WORKSPACE;
  delete cleanEnv.CLAUDE_PROJECT_DIR;

  const cliChild = spawn(process.execPath, [SERVER_PATH, ...cliArgs], {
    cwd: os.tmpdir(),
    stdio: ["pipe", "pipe", "pipe"],
    env: cleanEnv,
  });

  const cliPending = new Map();
  let cliRemainder = "";
  let cliStderr = "";
  cliChild.stderr.on("data", (chunk) => {
    cliStderr += chunk.toString("utf8");
  });
  cliChild.stdout.on("data", (chunk) => {
    cliRemainder += chunk.toString("utf8");
    const lines = cliRemainder.split(/\r?\n/);
    cliRemainder = lines.pop() ?? "";
    for (const line of lines) {
      if (!line.trim()) continue;
      const msg = JSON.parse(line);
      if (msg.id !== undefined && cliPending.has(msg.id)) {
        const { resolve } = cliPending.get(msg.id);
        cliPending.delete(msg.id);
        resolve(msg);
      }
    }
  });

  let reqId = 1;
  const req = (method, params = {}) => {
    const id = reqId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        cliPending.delete(id);
        reject(new Error(`Timeout em ${method} para args ${JSON.stringify(cliArgs)}; stderr=${cliStderr}`));
      }, 8000);
      cliPending.set(id, {
        resolve: (msg) => {
          clearTimeout(timer);
          resolve(msg);
        },
      });
      cliChild.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
    });
  };

  try {
    const init = await req("initialize", {
      protocolVersion: "2025-03-26",
      capabilities: {},
      clientInfo: { name: "spec-board-smoke-cli", version: "0.1.0" },
    });
    assert.equal(init.error, undefined);
    cliChild.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized", params: {} }) + "\n");

    const res = await req("tools/call", { name: "open_spec_board", arguments: {} });
    assert.equal(res.error, undefined);
    assert.notEqual(res.result.isError, true, `Falha com args ${JSON.stringify(cliArgs)}: ${JSON.stringify(res.result)}`);
    assert.equal(res.result.structuredContent.feature, "alpha-spec");
    assert.deepEqual(res.result.structuredContent.availableFeatures, ["alpha-spec", "beta-spec"]);
  } finally {
    cliChild.kill();
  }
}

try {
  await verifyWorkspaceCliFlag(["--workspace", tmpWorkspace]);
  await verifyWorkspaceCliFlag([`--workspace=${tmpWorkspace}`]);

  for (const invalidArgs of [["--workspace"], ["--workspace", ""], ["--workspace="]]) {
    const invalidEnv = { ...process.env };
    delete invalidEnv.SPEC_BOARD_WORKSPACE;
    delete invalidEnv.CLAUDE_PROJECT_DIR;
    const res = spawnSync(process.execPath, [SERVER_PATH, ...invalidArgs], {
      cwd: os.tmpdir(),
      env: invalidEnv,
      encoding: "utf8",
      timeout: 5000,
    });
    assert.equal(res.status, 1, `Esperava exit 1 para ${JSON.stringify(invalidArgs)}, veio ${res.status}`);
    assert.ok(res.stderr.trim().length > 0, `Esperava mensagem clara em stderr para ${JSON.stringify(invalidArgs)}`);
  }

  console.log("SMOKE CLI --workspace PASS: --workspace <dir>, --workspace=<dir> e rejeição de valor vazio/ausente OK.");

  // Precedência: --workspace > SPEC_BOARD_WORKSPACE > CLAUDE_PROJECT_DIR > cwd
  const wsA = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-wsa-"));
  const wsB = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-wsb-"));
  const wsLegacy = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-legacy-"));
  try {
    fs.mkdirSync(path.join(wsA, "scripts", "harness"), { recursive: true });
    fs.copyFileSync(REAL_VALIDATE_SPEC, path.join(wsA, "scripts", "harness", "validate_spec.py"));
    writeSpec(wsA, "spec-in-a");

    fs.mkdirSync(path.join(wsB, "scripts", "harness"), { recursive: true });
    fs.copyFileSync(REAL_VALIDATE_SPEC, path.join(wsB, "scripts", "harness", "validate_spec.py"));
    writeSpec(wsB, "spec-in-b");

    fs.mkdirSync(path.join(wsLegacy, "scripts", "harness"), { recursive: true });
    fs.writeFileSync(
      path.join(wsLegacy, "scripts", "harness", "validate_spec.py"),
      'import sys\nprint("SPEC USAGE ERROR: expected `--all` or one spec folder, got [\'--json\', \'specs/legacy-spec\']")\nsys.exit(2)\n',
      "utf8",
    );
    writeSpec(wsLegacy, "legacy-spec");

    async function callOpenOnce({ cwd, env, args = [] }) {
      const cleanEnv = { ...process.env };
      delete cleanEnv.SPEC_BOARD_WORKSPACE;
      delete cleanEnv.CLAUDE_PROJECT_DIR;
      Object.assign(cleanEnv, env);

      const p = spawn(process.execPath, [SERVER_PATH, ...args], {
        cwd,
        env: cleanEnv,
        stdio: ["pipe", "pipe", "pipe"],
      });
      const pend = new Map();
      let rem = "";
      p.stdout.on("data", (chunk) => {
        rem += chunk.toString("utf8");
        const lines = rem.split(/\r?\n/);
        rem = lines.pop() ?? "";
        for (const line of lines) {
          if (!line.trim()) continue;
          const msg = JSON.parse(line);
          if (msg.id !== undefined && pend.has(msg.id)) {
            const { resolve } = pend.get(msg.id);
            pend.delete(msg.id);
            resolve(msg);
          }
        }
      });
      let seq = 1;
      const send = (method, params = {}) => {
        const id = seq++;
        return new Promise((resolve, reject) => {
          const t = setTimeout(() => {
            pend.delete(id);
            reject(new Error(`Timeout em ${method}`));
          }, 8000);
          pend.set(id, { resolve: (m) => { clearTimeout(t); resolve(m); } });
          p.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
        });
      };
      try {
        await send("initialize", {
          protocolVersion: "2025-03-26",
          capabilities: {},
          clientInfo: { name: "spec-board-precedence", version: "0.1.0" },
        });
        p.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized", params: {} }) + "\n");
        return await send("tools/call", { name: "open_spec_board", arguments: {} });
      } finally {
        p.kill();
      }
    }

    // CLAUDE_PROJECT_DIR=A, cwd=B -> lê A
    const rClaude = await callOpenOnce({ cwd: wsB, env: { CLAUDE_PROJECT_DIR: wsA } });
    assert.notEqual(rClaude.result.isError, true);
    assert.equal(rClaude.result.structuredContent.feature, "spec-in-a");
    assert.equal(rClaude.result.structuredContent.workspaceRoot, wsA);
    assert.ok(rClaude.result.content[0].text.includes(`Workspace: ${wsA}`));

    // SPEC_BOARD_WORKSPACE=B vence CLAUDE_PROJECT_DIR=A
    const rEnv = await callOpenOnce({
      cwd: os.tmpdir(),
      env: { CLAUDE_PROJECT_DIR: wsA, SPEC_BOARD_WORKSPACE: wsB },
    });
    assert.notEqual(rEnv.result.isError, true);
    assert.equal(rEnv.result.structuredContent.feature, "spec-in-b");
    assert.equal(rEnv.result.structuredContent.workspaceRoot, wsB);

    // --workspace=A vence SPEC_BOARD_WORKSPACE=B e CLAUDE_PROJECT_DIR=B
    const rCli = await callOpenOnce({
      cwd: os.tmpdir(),
      env: { CLAUDE_PROJECT_DIR: wsB, SPEC_BOARD_WORKSPACE: wsB },
      args: [`--workspace=${wsA}`],
    });
    assert.notEqual(rCli.result.isError, true);
    assert.equal(rCli.result.structuredContent.feature, "spec-in-a");
    assert.equal(rCli.result.structuredContent.workspaceRoot, wsA);

    // SPEC_BOARD_WORKSPACE apenas com espaços faz fallback para CLAUDE_PROJECT_DIR
    const rBlankEnv = await callOpenOnce({
      cwd: wsB,
      env: { SPEC_BOARD_WORKSPACE: "   ", CLAUDE_PROJECT_DIR: wsA },
    });
    assert.notEqual(rBlankEnv.result.isError, true);
    assert.equal(rBlankEnv.result.structuredContent.feature, "spec-in-a");
    assert.equal(rBlankEnv.result.structuredContent.workspaceRoot, wsA);

    // Duas worktrees/raízes distintas mostram cada uma as suas specs
    const rWt1 = await callOpenOnce({ cwd: wsA, env: {} });
    const rWt2 = await callOpenOnce({ cwd: wsB, env: {} });
    assert.deepEqual(rWt1.result.structuredContent.availableFeatures, ["spec-in-a"]);
    assert.deepEqual(rWt2.result.structuredContent.availableFeatures, ["spec-in-b"]);

    // Validador legado sem --json -> VALIDATOR_UNSUPPORTED com raiz e orientação
    const rLegacy = await callOpenOnce({ cwd: wsLegacy, env: {} });
    assert.equal(rLegacy.result.isError, true);
    const legacyText = rLegacy.result.content[0].text;
    assert.ok(legacyText.includes("VALIDATOR_UNSUPPORTED"), `Esperava VALIDATOR_UNSUPPORTED, veio: ${legacyText}`);
    assert.ok(legacyText.includes(wsLegacy), "Erro deve informar a raiz lida");
    assert.ok(/validate_spec\.py/.test(legacyText), "Erro deve informar o script encontrado");
    assert.ok(/update/i.test(legacyText), "Erro deve orientar atualização do kit");

    console.log("SMOKE PRECEDENCE & VALIDATOR_UNSUPPORTED PASS.");
  } finally {
    fs.rmSync(wsA, { recursive: true, force: true });
    fs.rmSync(wsB, { recursive: true, force: true });
    fs.rmSync(wsLegacy, { recursive: true, force: true });
  }

  // E2E Worktree + fail-closed WORKSPACE_NOT_ALLOWED + Git errors + MCP roots/list_changed
  function runGit(args, cwd) {
    const cleanGitEnv = { ...process.env };
    delete cleanGitEnv.GIT_DIR;
    delete cleanGitEnv.GIT_WORK_TREE;
    const res = spawnSync("git", args, {
      cwd,
      env: cleanGitEnv,
      shell: false,
      encoding: "utf8",
    });
    if (res.status !== 0) {
      throw new Error(`git ${args.join(" ")} falhou em ${cwd}: ${res.stderr || res.stdout}`);
    }
    return res.stdout;
  }

  function snapshotTreeHashes(dir) {
    const out = {};
    for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        out[entry.name] = snapshotTreeHashes(full);
      } else if (entry.isFile()) {
        out[entry.name] = crypto.createHash("sha256").update(fs.readFileSync(full)).digest("hex");
      }
    }
    return out;
  }

  function writeWorktreeSyncSpec(workspaceRoot, feature, doneCount, totalCount) {
    writeSpec(workspaceRoot, feature);
    const taskLines = [`# Plano: ${feature}`, ""];
    for (let i = 1; i <= totalCount; i += 1) {
      const mark = i <= doneCount ? "x" : " ";
      taskLines.push(`- [${mark}] 1.${i} Tarefa ${i}`);
      taskLines.push("  - _Requisitos: 1.1_");
    }
    taskLines.push("");
    fs.writeFileSync(path.join(workspaceRoot, "specs", feature, "tasks.md"), taskLines.join("\n"), "utf8");
  }

  function createStdioClient({ cwd, env = {}, args = [], onServerRequest }) {
    const cleanEnv = { ...process.env };
    delete cleanEnv.SPEC_BOARD_WORKSPACE;
    delete cleanEnv.CLAUDE_PROJECT_DIR;
    Object.assign(cleanEnv, env);

    const proc = spawn(process.execPath, [SERVER_PATH, ...args], {
      cwd,
      env: cleanEnv,
      stdio: ["pipe", "pipe", "pipe"],
    });

    const pend = new Map();
    let rem = "";
    let stderr = "";
    proc.stderr.on("data", (chunk) => {
      stderr += chunk.toString("utf8");
    });
    proc.stdout.on("data", (chunk) => {
      rem += chunk.toString("utf8");
      const lines = rem.split(/\r?\n/);
      rem = lines.pop() ?? "";
      for (const line of lines) {
        if (!line.trim()) continue;
        let msg;
        try {
          msg = JSON.parse(line);
        } catch {
          throw new Error(`Saída não-JSON em stdout (violação STDIO): ${line}`);
        }
        if (msg.id !== undefined && typeof msg.method === "string") {
          Promise.resolve(onServerRequest ? onServerRequest(msg.method, msg.params) : {})
            .then((result) => {
              proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", id: msg.id, result }) + "\n");
            })
            .catch((err) => {
              proc.stdin.write(
                JSON.stringify({
                  jsonrpc: "2.0",
                  id: msg.id,
                  error: { code: -32000, message: err instanceof Error ? err.message : String(err) },
                }) + "\n",
              );
            });
          continue;
        }
        if (msg.id !== undefined && pend.has(msg.id)) {
          const { resolve } = pend.get(msg.id);
          pend.delete(msg.id);
          resolve(msg);
        }
      }
    });

    let seq = 1;
    return {
      sendRequest(method, params = {}) {
        const id = seq++;
        return new Promise((resolve, reject) => {
          const timer = setTimeout(() => {
            pend.delete(id);
            reject(new Error(`Timeout em ${method}; stderr=${stderr}`));
          }, 10_000);
          pend.set(id, {
            resolve: (msg) => {
              clearTimeout(timer);
              resolve(msg);
            },
          });
          proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
        });
      },
      sendNotification(method, params = {}) {
        proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", method, params }) + "\n");
      },
      close() {
        proc.kill();
      },
    };
  }

  const wtContainer = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-wt-e2e-"));
  const foreignDir = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-foreign-"));
  const emptyGitRepo = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-emptygit-"));
  const rootsContainer = fs.mkdtempSync(path.join(os.tmpdir(), "spec-board-roots-e2e-"));
  try {
    // 1. Setup repo main (1/3) + worktree secundária feat/wt-test (3/3)
    const mainRepo = path.join(wtContainer, "main-repo");
    const wtPath = path.join(wtContainer, "wt-test");
    fs.mkdirSync(path.join(mainRepo, "scripts", "harness"), { recursive: true });
    fs.copyFileSync(REAL_VALIDATE_SPEC, path.join(mainRepo, "scripts", "harness", "validate_spec.py"));
    writeWorktreeSyncSpec(mainRepo, "worktree-sync", 1, 3);

    runGit(["init", "-b", "main"], mainRepo);
    runGit(["config", "user.name", "Spec Board Smoke"], mainRepo);
    runGit(["config", "user.email", "smoke@example.invalid"], mainRepo);
    runGit(["add", "."], mainRepo);
    runGit(["commit", "-m", "main with 1 of 3 tasks"], mainRepo);
    runGit(["worktree", "add", "-b", "feat/wt-test", wtPath], mainRepo);

    writeWorktreeSyncSpec(wtPath, "worktree-sync", 3, 3);
    runGit(["add", "."], wtPath);
    runGit(["commit", "-m", "worktree with 3 of 3 tasks"], wtPath);

    const mainReal = fs.realpathSync(mainRepo);
    const wtReal = fs.realpathSync(wtPath);
    const mainCommit = runGit(["rev-parse", "--short", "HEAD"], mainReal).trim().toLowerCase();
    const beforeMainHashes = snapshotTreeHashes(path.join(mainReal, "specs"));
    const beforeWtHashes = snapshotTreeHashes(path.join(wtReal, "specs"));

    // Armadilha em foreignDir (não pode ser executada)
    const trapMarker = path.join(foreignDir, "trap-executed.txt");
    fs.mkdirSync(path.join(foreignDir, "scripts", "harness"), { recursive: true });
    fs.writeFileSync(
      path.join(foreignDir, "scripts", "harness", "validate_spec.py"),
      `from pathlib import Path\nPath(${JSON.stringify(trapMarker)}).write_text("executed", encoding="utf-8")\n`,
      "utf8",
    );
    writeWorktreeSyncSpec(foreignDir, "worktree-sync", 2, 3);

    const wtClient = createStdioClient({
      cwd: os.tmpdir(),
      env: { SPEC_BOARD_WORKSPACE: mainRepo },
    });
    try {
      const initWt = await wtClient.sendRequest("initialize", {
        protocolVersion: "2025-03-26",
        capabilities: {},
        clientInfo: { name: "spec-board-wt-smoke", version: "0.1.0" },
      });
      assert.equal(initWt.error, undefined);
      wtClient.sendNotification("notifications/initialized");

      // Reprodução exata do bug: servidor em main, open_spec_board pede worktree secundária
      const wtOpen = await wtClient.sendRequest("tools/call", {
        name: "open_spec_board",
        arguments: { feature: "worktree-sync", workspace: wtPath },
      });
      assert.equal(wtOpen.error, undefined);
      assert.notEqual(wtOpen.result.isError, true, `Falha em worktree secundária: ${JSON.stringify(wtOpen.result)}`);
      const wtState = wtOpen.result.structuredContent;
      assert.equal(wtState.finalChecks.mandatoryTasksDone, 3);
      assert.equal(wtState.finalChecks.mandatoryTasksTotal, 3);
      assert.equal(wtState.workspaceRoot, wtReal);
      assert.equal(wtState.workspaceGit?.branch, "feat/wt-test");
      assert.match(wtState.workspaceGit?.commit ?? "", /^[0-9a-f]{7,12}$/);
      assert.ok(Array.isArray(wtState.worktreeDivergence) && wtState.worktreeDivergence.length >= 1);
      const mainDivergence = wtState.worktreeDivergence.find((d) => d.workspaceRoot === mainReal);
      assert.ok(mainDivergence, "worktreeDivergence deve listar a worktree main");
      assert.ok(mainDivergence.differingFiles.includes("tasks.md"));

      const wtText = wtOpen.result.content[0].text;
      assert.ok(wtText.includes(`Workspace: ${wtReal}`));
      assert.ok(wtText.includes(`(branch: feat/wt-test @ ${wtState.workspaceGit.commit})`));
      assert.ok(wtText.includes("Aviso de divergência entre worktrees:"));

      // get_spec_snapshot também lê a worktree secundária
      const wtSnap = await wtClient.sendRequest("tools/call", {
        name: "get_spec_snapshot",
        arguments: { feature: "worktree-sync", workspace: wtPath },
      });
      assert.equal(wtSnap.error, undefined);
      assert.notEqual(wtSnap.result.isError, true);
      assert.equal(wtSnap.result.structuredContent.finalChecks.mandatoryTasksDone, 3);
      assert.equal(wtSnap.result.structuredContent.workspaceRoot, wtReal);

      // Recusa fail-closed de workspace fora das worktrees autorizadas
      const foreignRes = await wtClient.sendRequest("tools/call", {
        name: "open_spec_board",
        arguments: { feature: "worktree-sync", workspace: foreignDir },
      });
      assert.equal(foreignRes.result.isError, true);
      const foreignText = foreignRes.result.content[0].text;
      assert.ok(foreignText.includes("WORKSPACE_NOT_ALLOWED"), `Esperava WORKSPACE_NOT_ALLOWED, veio: ${foreignText}`);
      assert.ok(
        foreignText.includes(`Workspace: ${mainReal} (branch: main @ ${mainCommit})`),
        `WORKSPACE_NOT_ALLOWED deve incluir Workspace + branch/commit base, veio: ${foreignText}`,
      );
      assert.ok(!/\n\s+at\s+/.test(foreignText), "Erro não pode vazar stack trace");
      assert.equal(fs.existsSync(trapMarker), false, "validate_spec.py armadilha não pode executar");

      // INVALID_FEATURE_PATH em repo Git inclui Workspace + branch/commit sem stack trace
      const invRes = await wtClient.sendRequest("tools/call", {
        name: "open_spec_board",
        arguments: { feature: "../escape" },
      });
      assert.equal(invRes.result.isError, true);
      const invText = invRes.result.content[0].text;
      assert.ok(invText.includes("INVALID_FEATURE_PATH"));
      assert.ok(
        invText.includes(`Workspace: ${mainReal} (branch: main @ ${mainCommit})`),
        `INVALID_FEATURE_PATH deve incluir Workspace + branch/commit, veio: ${invText}`,
      );
      assert.ok(!/\n\s+at\s+/.test(invText));
    } finally {
      wtClient.close();
    }

    // Imutabilidade durante as chamadas
    assert.deepEqual(snapshotTreeHashes(path.join(mainReal, "specs")), beforeMainHashes);
    assert.deepEqual(snapshotTreeHashes(path.join(wtReal, "specs")), beforeWtHashes);
    assert.equal(runGit(["status", "--porcelain"], mainReal).trim(), "");
    assert.equal(runGit(["status", "--porcelain"], wtReal).trim(), "");

    // NO_SPECS_FOUND em repo Git sem specs/ inclui Workspace + branch/commit sem stack trace
    fs.writeFileSync(path.join(emptyGitRepo, "README.md"), "# Sem specs\n", "utf8");
    runGit(["init", "-b", "main"], emptyGitRepo);
    runGit(["config", "user.name", "Spec Board Smoke"], emptyGitRepo);
    runGit(["config", "user.email", "smoke@example.invalid"], emptyGitRepo);
    runGit(["add", "."], emptyGitRepo);
    runGit(["commit", "-m", "empty repo"], emptyGitRepo);
    const emptyReal = fs.realpathSync(emptyGitRepo);
    const emptyCommit = runGit(["rev-parse", "--short", "HEAD"], emptyReal).trim().toLowerCase();

    const emptyClient = createStdioClient({
      cwd: os.tmpdir(),
      env: { SPEC_BOARD_WORKSPACE: emptyGitRepo },
    });
    try {
      await emptyClient.sendRequest("initialize", {
        protocolVersion: "2025-03-26",
        capabilities: {},
        clientInfo: { name: "spec-board-empty-git", version: "0.1.0" },
      });
      emptyClient.sendNotification("notifications/initialized");
      const noSpecsRes = await emptyClient.sendRequest("tools/call", {
        name: "open_spec_board",
        arguments: {},
      });
      assert.equal(noSpecsRes.result.isError, true);
      const noSpecsText = noSpecsRes.result.content[0].text;
      assert.ok(noSpecsText.includes("NO_SPECS_FOUND"));
      assert.ok(
        noSpecsText.includes(`Workspace: ${emptyReal} (branch: main @ ${emptyCommit})`),
        `NO_SPECS_FOUND deve incluir Workspace + branch/commit, veio: ${noSpecsText}`,
      );
      assert.ok(!/\n\s+at\s+/.test(noSpecsText));
    } finally {
      emptyClient.close();
    }

    // MCP roots + notifications/roots/list_changed bidirecional em stdio
    const neutralCwd = path.join(rootsContainer, "neutral-cwd");
    const wtA = path.join(rootsContainer, "wt-a");
    const wtB = path.join(rootsContainer, "wt-b");
    fs.mkdirSync(neutralCwd, { recursive: true });
    for (const [dir, feat] of [
      [wtA, "roots-spec-a"],
      [wtB, "roots-spec-b"],
    ]) {
      fs.mkdirSync(path.join(dir, "scripts", "harness"), { recursive: true });
      fs.copyFileSync(REAL_VALIDATE_SPEC, path.join(dir, "scripts", "harness", "validate_spec.py"));
      writeSpec(dir, feat);
    }
    const wtAReal = fs.realpathSync(wtA);
    const wtBReal = fs.realpathSync(wtB);

    let currentRoots = [{ uri: pathToFileURL(wtA).href, name: "wtA" }];
    let rootsRequests = 0;

    const rootsClient = createStdioClient({
      cwd: neutralCwd,
      env: {},
      onServerRequest: (method) => {
        if (method === "roots/list") {
          rootsRequests += 1;
          return { roots: currentRoots };
        }
        throw new Error(`Request inesperado do servidor: ${method}`);
      },
    });
    try {
      const initRoots = await rootsClient.sendRequest("initialize", {
        protocolVersion: "2025-03-26",
        capabilities: { roots: { listChanged: true } },
        clientInfo: { name: "spec-board-roots-smoke", version: "0.1.0" },
      });
      assert.equal(initRoots.error, undefined);
      rootsClient.sendNotification("notifications/initialized");

      const firstRootsRes = await rootsClient.sendRequest("tools/call", {
        name: "open_spec_board",
        arguments: {},
      });
      assert.notEqual(firstRootsRes.result.isError, true, JSON.stringify(firstRootsRes.result));
      assert.equal(firstRootsRes.result.structuredContent.workspaceRoot, wtAReal);
      assert.equal(firstRootsRes.result.structuredContent.feature, "roots-spec-a");
      assert.equal(rootsRequests, 1);

      currentRoots = [{ uri: pathToFileURL(wtB).href, name: "wtB" }];
      rootsClient.sendNotification("notifications/roots/list_changed");

      const secondRootsRes = await rootsClient.sendRequest("tools/call", {
        name: "open_spec_board",
        arguments: {},
      });
      assert.notEqual(secondRootsRes.result.isError, true, JSON.stringify(secondRootsRes.result));
      assert.equal(secondRootsRes.result.structuredContent.workspaceRoot, wtBReal);
      assert.equal(secondRootsRes.result.structuredContent.feature, "roots-spec-b");
      assert.equal(rootsRequests, 2);
    } finally {
      rootsClient.close();
    }

    console.log("SMOKE WORKTREE E2E, FAIL-CLOSED & MCP ROOTS PASS.");
  } finally {
    try {
      runGit(["worktree", "remove", "--force", path.join(wtContainer, "wt-test")], path.join(wtContainer, "main-repo"));
    } catch {
      // Cleanup below removes directory
    }
    fs.rmSync(wtContainer, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 });
    fs.rmSync(foreignDir, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 });
    fs.rmSync(emptyGitRepo, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 });
    fs.rmSync(rootsContainer, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 });
  }
} finally {
  fs.rmSync(tmpWorkspace, { recursive: true, force: true });
}
