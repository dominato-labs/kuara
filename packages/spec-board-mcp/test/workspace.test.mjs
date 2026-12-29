import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

import { SpecBoardError } from "../src/validate.ts";
import {
  DIVERGENCE_BUDGET_MS,
  GIT_TIMEOUT_MS,
  MAX_MCP_ROOTS,
  MAX_MONITORED_FILE_BYTES,
  MAX_SIBLING_WORKTREES,
  MONITORED_SPEC_FILES,
  ROOTS_TIMEOUT_MS,
  collectGitMetadata,
  createRootsCache,
  detectWorktreeDivergence,
  normalizePathForCompare,
  parseFileRootUri,
  parseWorktreePorcelain,
  resolveWorkspaceContext,
  runGitCommand,
} from "../src/workspace.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WORKSPACE_SRC_PATH = path.resolve(__dirname, "..", "src", "workspace.ts");

function makeTempDir(t, prefix = "spec-board-ws-") {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 50 }));
  return dir;
}

function runGitSetup(args, cwd) {
  return execFileSync("git", args, {
    cwd,
    shell: false,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
}

function createTempGitRepoWithWorktree(t) {
  const container = makeTempDir(t, "spec-board-git-");
  const mainRepo = path.join(container, "main-repo");
  const secondaryWt = path.join(container, "wt-feature");
  fs.mkdirSync(path.join(mainRepo, "specs", "alpha"), { recursive: true });
  fs.writeFileSync(path.join(mainRepo, "specs", "alpha", "requirements.md"), "# Req\n", "utf8");

  runGitSetup(["init", "-b", "main"], mainRepo);
  runGitSetup(["config", "user.name", "Test User"], mainRepo);
  runGitSetup(["config", "user.email", "test@example.invalid"], mainRepo);
  runGitSetup(["add", "."], mainRepo);
  runGitSetup(["commit", "-m", "initial commit"], mainRepo);
  runGitSetup(["worktree", "add", "-b", "feat/wt-test", secondaryWt], mainRepo);

  t.after(() => {
    try {
      runGitSetup(["worktree", "remove", "--force", secondaryWt], mainRepo);
    } catch {
      // Directory cleanup in container handles leftovers
    }
  });

  return {
    container,
    mainRepo: fs.realpathSync(mainRepo),
    secondaryWt: fs.realpathSync(secondaryWt),
  };
}

function createNonGitWorkspace(t, name = "non-git", withSpecs = false) {
  const dir = makeTempDir(t, `spec-board-${name}-`);
  if (withSpecs) {
    fs.mkdirSync(path.join(dir, "specs"), { recursive: true });
  }
  return fs.realpathSync(dir);
}

test("constantes de timeout respeitam o teto de 3000 ms", () => {
  assert.equal(GIT_TIMEOUT_MS, 3_000);
  assert.equal(ROOTS_TIMEOUT_MS, 3_000);
});

test("precedência das 6 camadas em resolveWorkspaceContext: requestedWorkspace > cli > SPEC_BOARD_WORKSPACE > roots > CLAUDE_PROJECT_DIR > cwd", async (t) => {
  const cliDir = createNonGitWorkspace(t, "cli");
  const envWsDir = createNonGitWorkspace(t, "env-ws");
  const rootsDir = createNonGitWorkspace(t, "roots");
  const claudeDir = createNonGitWorkspace(t, "claude");
  const cwdDir = createNonGitWorkspace(t, "cwd");
  const mockExecGit = async () => ({
    ok: false,
    stdout: "",
    stderr: "not a git repo",
    timedOut: false,
    enoent: false,
  });

  let rootsCalled = 0;
  const rootsCache = {
    async getRootWorkspace() {
      rootsCalled += 1;
      return rootsDir;
    },
  };

  // Camada 2: cliWorkspaceRoot vence SPEC_BOARD_WORKSPACE, roots, CLAUDE_PROJECT_DIR e cwd
  const fromCli = await resolveWorkspaceContext({
    cliWorkspaceRoot: cliDir,
    env: { SPEC_BOARD_WORKSPACE: envWsDir, CLAUDE_PROJECT_DIR: claudeDir },
    cwd: cwdDir,
    rootsCache,
    execGit: mockExecGit,
  });
  assert.equal(fromCli.workspaceRoot, cliDir);
  assert.equal(fromCli.baseWorkspaceRoot, cliDir);
  assert.equal(rootsCalled, 0, "roots não deve ser consultado quando cliWorkspaceRoot está definido");

  // Camada 3: SPEC_BOARD_WORKSPACE vence roots, CLAUDE_PROJECT_DIR e cwd
  const fromEnvWs = await resolveWorkspaceContext({
    env: { SPEC_BOARD_WORKSPACE: envWsDir, CLAUDE_PROJECT_DIR: claudeDir },
    cwd: cwdDir,
    rootsCache,
    execGit: mockExecGit,
  });
  assert.equal(fromEnvWs.workspaceRoot, envWsDir);
  assert.equal(rootsCalled, 0, "roots não deve ser consultado quando SPEC_BOARD_WORKSPACE está definido");

  // Camada 4: roots vence CLAUDE_PROJECT_DIR e cwd
  const fromRoots = await resolveWorkspaceContext({
    env: { CLAUDE_PROJECT_DIR: claudeDir },
    cwd: cwdDir,
    rootsCache,
    execGit: mockExecGit,
  });
  assert.equal(fromRoots.workspaceRoot, rootsDir);
  assert.equal(rootsCalled, 1);

  // Camada 5: CLAUDE_PROJECT_DIR vence cwd quando roots retorna undefined
  const emptyRootsCache = {
    async getRootWorkspace() {
      return undefined;
    },
  };
  const fromClaude = await resolveWorkspaceContext({
    env: { CLAUDE_PROJECT_DIR: claudeDir },
    cwd: cwdDir,
    rootsCache: emptyRootsCache,
    execGit: mockExecGit,
  });
  assert.equal(fromClaude.workspaceRoot, claudeDir);

  // Camada 6: fallback para cwd quando todas as anteriores estão ausentes/vazias
  const fromCwd = await resolveWorkspaceContext({
    env: { SPEC_BOARD_WORKSPACE: "   ", CLAUDE_PROJECT_DIR: "" },
    cwd: cwdDir,
    rootsCache: emptyRootsCache,
    execGit: mockExecGit,
  });
  assert.equal(fromCwd.workspaceRoot, cwdDir);

  // Camada 1: requestedWorkspace vence todas as camadas em repositório Git autorizado
  const { mainRepo, secondaryWt } = createTempGitRepoWithWorktree(t);
  const fromRequested = await resolveWorkspaceContext({
    requestedWorkspace: secondaryWt,
    cliWorkspaceRoot: mainRepo,
    env: { SPEC_BOARD_WORKSPACE: cliDir, CLAUDE_PROJECT_DIR: claudeDir },
    cwd: cwdDir,
    rootsCache,
  });
  assert.equal(fromRequested.workspaceRoot, secondaryWt);
  assert.equal(fromRequested.baseWorkspaceRoot, mainRepo);
});

test("parseFileRootUri aceita apenas diretórios locais file:// válidos e rejeita remotos, arquivos e inexistentes", (t) => {
  const validDir = createNonGitWorkspace(t, "uri-dir");
  const regularFile = path.join(validDir, "file.txt");
  fs.writeFileSync(regularFile, "hello", "utf8");
  const missingDir = path.join(validDir, "does-not-exist");

  assert.equal(parseFileRootUri(pathToFileURL(validDir).href), validDir);
  assert.equal(parseFileRootUri("http://example.com/repo"), null);
  assert.equal(parseFileRootUri("https://example.com/repo"), null);
  assert.equal(parseFileRootUri("file://remote-host/share/repo"), null);
  assert.equal(parseFileRootUri(pathToFileURL(missingDir).href), null);
  assert.equal(parseFileRootUri(pathToFileURL(regularFile).href), null);
  assert.equal(parseFileRootUri("not-a-uri"), null);
  assert.equal(parseFileRootUri(`${pathToFileURL(validDir).href}\0`), null);
});

test("createRootsCache filtra URIs, prioriza specs/, faz cache até invalidate() e degrada com logger em erro/timeout", async (t) => {
  const dirWithoutSpecs = createNonGitWorkspace(t, "no-specs", false);
  const dirWithSpecs = createNonGitWorkspace(t, "with-specs", true);
  const regularFile = path.join(dirWithoutSpecs, "plain.txt");
  fs.writeFileSync(regularFile, "x", "utf8");

  let listCalls = 0;
  let rootsPayload = [
    { uri: "https://evil.example/repo" },
    { uri: "file://remote-host/share/repo" },
    { uri: pathToFileURL(path.join(dirWithoutSpecs, "missing")).href },
    { uri: pathToFileURL(regularFile).href },
    { uri: pathToFileURL(dirWithoutSpecs).href },
    { uri: pathToFileURL(dirWithSpecs).href },
  ];

  const logs = [];
  const cache = createRootsCache(
    {
      getClientCapabilities: () => ({ roots: { listChanged: true } }),
      listRoots: async (_params, opts) => {
        listCalls += 1;
        assert.ok(opts && typeof opts.timeout === "number" && opts.timeout <= ROOTS_TIMEOUT_MS);
        return { roots: rootsPayload };
      },
    },
    { logger: (msg) => logs.push(msg) },
  );

  // Prioriza primeiro diretório com specs/
  assert.equal(await cache.getRootWorkspace(), dirWithSpecs);
  assert.equal(listCalls, 1);

  // Cache hit antes de invalidate()
  assert.equal(await cache.getRootWorkspace(), dirWithSpecs);
  assert.equal(listCalls, 1);

  // Após invalidate(), usa fallback para o primeiro diretório válido quando nenhum tem specs/
  rootsPayload = [{ uri: pathToFileURL(dirWithoutSpecs).href }];
  cache.invalidate();
  assert.equal(await cache.getRootWorkspace(), dirWithoutSpecs);
  assert.equal(listCalls, 2);

  // Sem capability roots -> undefined sem chamar listRoots
  let uncapableCalls = 0;
  const noCapCache = createRootsCache({
    getClientCapabilities: () => ({}),
    listRoots: async () => {
      uncapableCalls += 1;
      return { roots: [] };
    },
  });
  assert.equal(await noCapCache.getRootWorkspace(), undefined);
  assert.equal(uncapableCalls, 0);

  // Erro rejeitado em listRoots -> loga no logger e retorna undefined
  const errLogs = [];
  const errCache = createRootsCache(
    {
      getClientCapabilities: () => ({ roots: {} }),
      listRoots: async () => {
        throw new Error("roots disabled by host");
      },
    },
    { logger: (msg) => errLogs.push(msg) },
  );
  assert.equal(await errCache.getRootWorkspace(), undefined);
  assert.equal(errLogs.length, 1);
  assert.match(errLogs[0], /roots\/list fallback/i);

  // Timeout curto com promise pendente -> loga no logger e retorna undefined
  const timeoutLogs = [];
  const timeoutCache = createRootsCache(
    {
      getClientCapabilities: () => ({ roots: {} }),
      listRoots: () => new Promise(() => {}),
    },
    { timeoutMs: 15, logger: (msg) => timeoutLogs.push(msg) },
  );
  assert.equal(await timeoutCache.getRootWorkspace(), undefined);
  assert.equal(timeoutLogs.length, 1);
  assert.match(timeoutLogs[0], /timed out/i);
});

test("parseWorktreePorcelain interpreta main, secundária, detached, bare, prunable e CRLF/LF", () => {
  const lfSample = [
    "worktree /repo/main",
    "HEAD 1111111222222233333334444444555555566666",
    "branch refs/heads/main",
    "",
    "worktree /repo/wt-feat",
    "HEAD aaaaaaa222222233333334444444555555566666",
    "branch refs/heads/feat/login",
    "",
    "worktree /repo/wt-detached",
    "HEAD bbbbbbb222222233333334444444555555566666",
    "detached",
    "",
  ].join("\n");

  const parsedLf = parseWorktreePorcelain(lfSample);
  assert.equal(parsedLf.length, 3);
  assert.deepEqual(parsedLf[0], {
    worktree: "/repo/main",
    headSha: "1111111222222233333334444444555555566666",
    branchRef: "refs/heads/main",
    branch: "main",
    detached: false,
    bare: false,
    prunable: false,
  });
  assert.equal(parsedLf[1].branch, "feat/login");
  assert.deepEqual(parsedLf[2], {
    worktree: "/repo/wt-detached",
    headSha: "bbbbbbb222222233333334444444555555566666",
    branchRef: null,
    branch: null,
    detached: true,
    bare: false,
    prunable: false,
  });

  const crlfSample = [
    "worktree C:\\repos\\bare.git",
    "bare",
    "",
    "worktree C:\\repos\\pruned",
    "HEAD ccccccc222222233333334444444555555566666",
    "branch refs/heads/old",
    "prunable gitdir file points to non-existent location",
    "",
  ].join("\r\n");

  const parsedCrlf = parseWorktreePorcelain(crlfSample);
  assert.equal(parsedCrlf.length, 2);
  assert.equal(parsedCrlf[0].bare, true);
  assert.equal(parsedCrlf[0].worktree, "C:\\repos\\bare.git");
  assert.equal(parsedCrlf[1].prunable, true);
  assert.equal(parsedCrlf[1].branch, "old");
});

test("resolveWorkspaceContext em repositório Git real aceita worktrees autorizadas e rejeita entradas fora da allowlist", async (t) => {
  const { container, mainRepo, secondaryWt } = createTempGitRepoWithWorktree(t);

  // Aceita worktree principal e secundária
  const mainCtx = await resolveWorkspaceContext({
    cliWorkspaceRoot: mainRepo,
    requestedWorkspace: mainRepo,
  });
  assert.equal(mainCtx.isGitRepo, true);
  assert.equal(mainCtx.workspaceRoot, mainRepo);
  assert.equal(mainCtx.git?.branch, "main");
  assert.equal(mainCtx.git?.detached, false);
  assert.match(mainCtx.git?.commit ?? "", /^[0-9a-f]{7,12}$/);

  // Caminho não-normalizado (e letra da unidade com caixa invertida no Windows) resolvendo para a secundária
  let altSecondary = path.join(secondaryWt, ".", "specs", "..");
  if (process.platform === "win32" && /^[A-Za-z]:/.test(altSecondary)) {
    const drive = altSecondary[0];
    const flipped = drive === drive.toUpperCase() ? drive.toLowerCase() : drive.toUpperCase();
    altSecondary = flipped + altSecondary.slice(1);
  }
  const secCtx = await resolveWorkspaceContext({
    cliWorkspaceRoot: mainRepo,
    requestedWorkspace: altSecondary,
  });
  assert.equal(secCtx.workspaceRoot, secondaryWt);
  assert.equal(secCtx.git?.branch, "feat/wt-test");
  assert.equal(secCtx.git?.detached, false);
  assert.match(secCtx.git?.commit ?? "", /^[0-9a-f]{7,12}$/);

  // Cria symlink/junction dentro de mainRepo apontando para fora
  const outsideDir = createNonGitWorkspace(t, "outside-target");
  const escapeLink = path.join(mainRepo, "escape-link");
  fs.symlinkSync(outsideDir, escapeLink, process.platform === "win32" ? "junction" : "dir");

  // Cria outro repositório Git independente
  const otherRepo = path.join(container, "other-repo");
  fs.mkdirSync(otherRepo, { recursive: true });
  runGitSetup(["init", "-b", "main"], otherRepo);
  runGitSetup(["config", "user.name", "Other User"], otherRepo);
  runGitSetup(["config", "user.email", "other@example.invalid"], otherRepo);
  fs.writeFileSync(path.join(otherRepo, "README.md"), "other", "utf8");
  runGitSetup(["add", "."], otherRepo);
  runGitSetup(["commit", "-m", "other"], otherRepo);

  const rejectedInputs = [
    "",
    "   ",
    `${mainRepo}\0`,
    "--help",
    "-C",
    path.join(container, "missing-wt"),
    path.join(mainRepo, "..", path.basename(outsideDir)),
    escapeLink,
    path.join(secondaryWt, "specs"),
    otherRepo,
  ];

  for (const candidate of rejectedInputs) {
    await assert.rejects(
      () =>
        resolveWorkspaceContext({
          cliWorkspaceRoot: mainRepo,
          requestedWorkspace: candidate,
        }),
      (err) => err instanceof SpecBoardError && err.code === "WORKSPACE_NOT_ALLOWED",
      `Esperava WORKSPACE_NOT_ALLOWED para ${JSON.stringify(candidate)}`,
    );
  }
});

test("resolveWorkspaceContext falha fechado (WORKSPACE_NOT_ALLOWED) se git worktree list exceder timeout com requestedWorkspace explícito", async (t) => {
  const dir = createNonGitWorkspace(t, "git-timeout");
  const logs = [];
  await assert.rejects(
    () =>
      resolveWorkspaceContext({
        cliWorkspaceRoot: dir,
        requestedWorkspace: dir,
        logger: (msg) => logs.push(msg),
        execGit: async () => ({
          ok: false,
          stdout: "",
          stderr: "",
          timedOut: true,
          enoent: false,
        }),
      }),
    (err) => err instanceof SpecBoardError && err.code === "WORKSPACE_NOT_ALLOWED",
  );
  assert.equal(logs.length, 1);
  assert.match(logs[0], /timed out/i);
});

test("diretório não-Git retorna isGitRepo=false, git=null, worktrees=[] e aceita apenas seu próprio realpath", async (t) => {
  const nonGitDir = createNonGitWorkspace(t, "plain-base");
  const siblingDir = createNonGitWorkspace(t, "plain-other");

  const ctx = await resolveWorkspaceContext({
    cliWorkspaceRoot: nonGitDir,
    requestedWorkspace: path.join(nonGitDir, "."),
  });
  assert.equal(ctx.isGitRepo, false);
  assert.equal(ctx.git, null);
  assert.deepEqual(ctx.worktrees, []);
  assert.equal(ctx.workspaceRoot, nonGitDir);

  await assert.rejects(
    () =>
      resolveWorkspaceContext({
        cliWorkspaceRoot: nonGitDir,
        requestedWorkspace: siblingDir,
      }),
    (err) => err instanceof SpecBoardError && err.code === "WORKSPACE_NOT_ALLOWED",
  );
});

test("collectGitMetadata cobre branch normal, HEAD destacado, unborn HEAD, não-Git e ENOENT", async (t) => {
  const { mainRepo } = createTempGitRepoWithWorktree(t);

  // Branch normal em repo real
  const normalMeta = await collectGitMetadata(mainRepo);
  assert.equal(normalMeta?.branch, "main");
  assert.equal(normalMeta?.detached, false);
  assert.match(normalMeta?.commit ?? "", /^[0-9a-f]{7,12}$/);

  // HEAD destacado em repo real
  runGitSetup(["checkout", "--detach", "HEAD"], mainRepo);
  const detachedMeta = await collectGitMetadata(mainRepo);
  assert.equal(detachedMeta?.branch, null);
  assert.equal(detachedMeta?.detached, true);
  assert.match(detachedMeta?.commit ?? "", /^[0-9a-f]{7,12}$/);

  // Unborn HEAD (git init sem commit)
  const unbornRepo = createNonGitWorkspace(t, "unborn");
  runGitSetup(["init", "-b", "main"], unbornRepo);
  const unbornMeta = await collectGitMetadata(unbornRepo);
  assert.deepEqual(unbornMeta, {
    branch: "main",
    commit: null,
    detached: false,
  });

  // Diretório não-Git -> null
  const nonGitDir = createNonGitWorkspace(t, "non-git-meta");
  assert.equal(await collectGitMetadata(nonGitDir), null);

  // Executor git com ENOENT -> null
  const enoentMeta = await collectGitMetadata(mainRepo, undefined, async () => ({
    ok: false,
    stdout: "",
    stderr: "",
    timedOut: false,
    enoent: true,
  }));
  assert.equal(enoentMeta, null);
});

test("segurança do executor git: shell:false, argv estático sem interpolar requestedWorkspace, env allowlist e timeout <= 3000ms", async (t) => {
  const src = fs.readFileSync(WORKSPACE_SRC_PATH, "utf8");
  assert.equal(/shell\s*:\s*true/.test(src), false, "Proibido shell: true em src/workspace.ts");
  assert.match(src, /shell\s*:\s*false/);
  assert.match(src, /buildValidatorEnv\s*\(/);
  assert.match(src, /execFile\s*\(/);

  // Confirma que requestedWorkspace malicioso nunca aparece em argv do executor git
  const dir = createNonGitWorkspace(t, "sec-argv");
  const recordedCalls = [];
  await assert.rejects(
    () =>
      resolveWorkspaceContext({
        cliWorkspaceRoot: dir,
        requestedWorkspace: `${dir} --upload-pack=evil`,
        execGit: async (args, cwd, timeoutMs) => {
          recordedCalls.push({ args: [...args], cwd, timeoutMs });
          return { ok: false, stdout: "", stderr: "", timedOut: false, enoent: false };
        },
      }),
    (err) => err instanceof SpecBoardError && err.code === "WORKSPACE_NOT_ALLOWED",
  );
  assert.equal(recordedCalls.length, 1);
  assert.deepEqual(recordedCalls[0].args, ["worktree", "list", "--porcelain"]);
  assert.ok((recordedCalls[0].timeoutMs ?? 0) <= 3_000);

  // Verifica normalizePathForCompare
  const p1 = path.join(dir, "sub", "..");
  assert.equal(normalizePathForCompare(p1), normalizePathForCompare(dir));

  // Verifica runGitCommand em execução real segura (git --version)
  const ver = await runGitCommand(["--version"], dir, 10_000);
  assert.equal(typeof ver.ok, "boolean");
});

function writeSpecFiles(workspaceRoot, feature, filesMap) {
  const featureDir = path.join(workspaceRoot, "specs", feature);
  fs.mkdirSync(featureDir, { recursive: true });
  for (const [name, content] of Object.entries(filesMap)) {
    fs.writeFileSync(path.join(featureDir, name), content);
  }
}

function makeAuthorizedWorktreeEntry(workspaceRoot, overrides = {}) {
  return {
    workspaceRoot,
    compareKey: normalizePathForCompare(workspaceRoot),
    branch: "main",
    detached: false,
    headSha: "1111111222222233333334444444555555566666",
    ...overrides,
  };
}

test("constantes de divergência exportam os limites esperados", () => {
  assert.deepEqual(MONITORED_SPEC_FILES, [
    "requirements.md",
    "design.md",
    "tasks.md",
    "progress.md",
    "spec.meta.json",
  ]);
  assert.equal(MAX_SIBLING_WORKTREES, 20);
  assert.equal(MAX_MONITORED_FILE_BYTES, 1_048_576);
  assert.equal(DIVERGENCE_BUDGET_MS, 3_000);
});

test("detectWorktreeDivergence detecta conteúdo distinto e ausência/presença nos 5 arquivos monitorados com differingFiles ordenados", (t) => {
  const active = createNonGitWorkspace(t, "div-active");
  const siblingBranch = createNonGitWorkspace(t, "div-sib-branch");
  const siblingDetached = createNonGitWorkspace(t, "div-sib-detached");
  const feature = "alpha-spec";

  writeSpecFiles(active, feature, {
    "requirements.md": "# Req\n",
    "design.md": "# Design\n",
    "tasks.md": "- [ ] 1. Task\n",
  });

  // Irmã 1: tasks.md modificado, design.md ausente, spec.meta.json presente só na irmã
  writeSpecFiles(siblingBranch, feature, {
    "requirements.md": "# Req\n",
    "tasks.md": "- [x] 1. Task\n",
    "spec.meta.json": '{"schema_version":"1"}\n',
  });

  // Irmã 2 (detached HEAD, sem headSha válido): requirements.md modificado e progress.md presente só na irmã
  writeSpecFiles(siblingDetached, feature, {
    "requirements.md": "# Req v2\n",
    "design.md": "# Design\n",
    "tasks.md": "- [ ] 1. Task\n",
    "progress.md": "# Progress\n",
  });

  const logs = [];
  const result = detectWorktreeDivergence({
    activeWorkspaceRoot: active,
    feature,
    worktrees: [
      makeAuthorizedWorktreeEntry(active, { branch: "main" }),
      makeAuthorizedWorktreeEntry(siblingBranch, {
        branch: "feat/div",
        detached: false,
        headSha: "abcdef1234567890abcdef1234567890abcdef12",
      }),
      makeAuthorizedWorktreeEntry(siblingDetached, {
        branch: null,
        detached: true,
        headSha: null,
      }),
    ],
    logger: (msg) => logs.push(msg),
  });

  assert.equal(logs.length, 0);
  assert.deepEqual(result, [
    {
      workspaceRoot: siblingBranch,
      branch: "feat/div",
      detached: false,
      commit: "abcdef1",
      differingFiles: ["design.md", "spec.meta.json", "tasks.md"],
    },
    {
      workspaceRoot: siblingDetached,
      branch: null,
      detached: true,
      commit: null,
      differingFiles: ["progress.md", "requirements.md"],
    },
  ]);
});

test("detectWorktreeDivergence retorna [] quando arquivos monitorados são idênticos, feature ausente ou nome inválido", (t) => {
  const active = createNonGitWorkspace(t, "div-same-active");
  const siblingSame = createNonGitWorkspace(t, "div-same-sib");
  const siblingNoFeature = createNonGitWorkspace(t, "div-no-feat", true);
  const feature = "beta-spec";

  const baseFiles = {
    "requirements.md": "# Req\n",
    "design.md": "# Design\n",
    "tasks.md": "- [x] 1. Done\n",
    "progress.md": "# Progress\n",
    "spec.meta.json": '{"role":"producer"}\n',
  };
  writeSpecFiles(active, feature, { ...baseFiles, "notes.md": "active-only" });
  writeSpecFiles(siblingSame, feature, { ...baseFiles, "notes.md": "sibling-only" });

  const worktrees = [
    makeAuthorizedWorktreeEntry(active),
    makeAuthorizedWorktreeEntry(siblingSame, { branch: "feat/same" }),
    makeAuthorizedWorktreeEntry(siblingNoFeature, { branch: "feat/other" }),
  ];

  assert.deepEqual(
    detectWorktreeDivergence({
      activeWorkspaceRoot: active,
      feature,
      worktrees,
    }),
    [],
  );

  // Nomes inválidos de feature são rejeitados com []
  assert.deepEqual(
    detectWorktreeDivergence({
      activeWorkspaceRoot: active,
      feature: "../escape",
      worktrees,
    }),
    [],
  );
  assert.deepEqual(
    detectWorktreeDivergence({
      activeWorkspaceRoot: active,
      feature: "Invalid_Name",
      worktrees,
    }),
    [],
  );
});

test("detectWorktreeDivergence respeita teto máximo de 20 worktrees irmãs inspecionadas", (t) => {
  const active = createNonGitWorkspace(t, "div-cap-active");
  const feature = "cap-spec";
  writeSpecFiles(active, feature, { "requirements.md": "# Same\n" });

  // 25 irmãs divergentes -> retorna no máximo 20
  const worktreesAllDiff = [makeAuthorizedWorktreeEntry(active)];
  for (let i = 0; i < 25; i += 1) {
    const sib = createNonGitWorkspace(t, `div-cap-d${i}`);
    writeSpecFiles(sib, feature, { "requirements.md": `# Diff ${i}\n` });
    worktreesAllDiff.push(makeAuthorizedWorktreeEntry(sib, { branch: `feat/d-${i}` }));
  }
  const capped = detectWorktreeDivergence({
    activeWorkspaceRoot: active,
    feature,
    worktrees: worktreesAllDiff,
    maxWorktrees: 25,
  });
  assert.equal(capped.length, 20);

  // 20 primeiras irmãs idênticas + 5 últimas divergentes -> para após inspecionar 20 irmãs e retorna []
  const worktreesFirst20Same = [makeAuthorizedWorktreeEntry(active)];
  for (let i = 0; i < 20; i += 1) {
    const sib = createNonGitWorkspace(t, `div-cap-s${i}`);
    writeSpecFiles(sib, feature, { "requirements.md": "# Same\n" });
    worktreesFirst20Same.push(makeAuthorizedWorktreeEntry(sib, { branch: `feat/s-${i}` }));
  }
  for (let i = 0; i < 5; i += 1) {
    const sib = createNonGitWorkspace(t, `div-cap-late${i}`);
    writeSpecFiles(sib, feature, { "requirements.md": `# Late Diff ${i}\n` });
    worktreesFirst20Same.push(makeAuthorizedWorktreeEntry(sib, { branch: `feat/late-${i}` }));
  }
  const stoppedAt20 = detectWorktreeDivergence({
    activeWorkspaceRoot: active,
    feature,
    worktrees: worktreesFirst20Same,
  });
  assert.deepEqual(stoppedAt20, []);
});

test("detectWorktreeDivergence ignora arquivo maior que 1_048_576 bytes com log em logger sem lançar exceção", (t) => {
  const active = createNonGitWorkspace(t, "div-size-active");
  const sibling = createNonGitWorkspace(t, "div-size-sib");
  const feature = "size-spec";

  writeSpecFiles(active, feature, {
    "requirements.md": "# Req\n",
    "design.md": "# Design\n",
  });
  writeSpecFiles(sibling, feature, {
    "requirements.md": "# Req\n",
    "design.md": Buffer.alloc(MAX_MONITORED_FILE_BYTES + 1, 0x61),
  });

  const logs = [];
  const result = detectWorktreeDivergence({
    activeWorkspaceRoot: active,
    feature,
    worktrees: [
      makeAuthorizedWorktreeEntry(active),
      makeAuthorizedWorktreeEntry(sibling, { branch: "feat/huge" }),
    ],
    logger: (msg) => logs.push(msg),
  });

  assert.deepEqual(result, []);
  assert.equal(logs.length, 1);
  assert.match(logs[0], /skipped/i);
  assert.match(logs[0], /1048576|size|maxFileBytes/i);
});

test("detectWorktreeDivergence rejeita symlink/junction externo em specs/<feature> ou arquivo monitorado sem ler alvo externo", (t) => {
  const active = createNonGitWorkspace(t, "div-sym-active");
  const siblingDirLink = createNonGitWorkspace(t, "div-sym-dir");
  const siblingFileLink = createNonGitWorkspace(t, "div-sym-file");
  const outsideDir = createNonGitWorkspace(t, "div-sym-outside");
  const feature = "sym-spec";

  writeSpecFiles(active, feature, {
    "requirements.md": "# Req\n",
    "design.md": "# Design\n",
  });

  const outsideFeatureDir = path.join(outsideDir, "secret-spec");
  fs.mkdirSync(outsideFeatureDir, { recursive: true });
  const outsideReq = path.join(outsideFeatureDir, "requirements.md");
  const outsideDesign = path.join(outsideDir, "outside-design.md");
  fs.writeFileSync(outsideReq, "OUTSIDE SECRET REQ\n", "utf8");
  fs.writeFileSync(outsideDesign, "OUTSIDE SECRET DESIGN\n", "utf8");

  // Irmã 1: specs/<feature> é junction/symlink apontando para fora da worktree
  fs.mkdirSync(path.join(siblingDirLink, "specs"), { recursive: true });
  fs.symlinkSync(
    outsideFeatureDir,
    path.join(siblingDirLink, "specs", feature),
    process.platform === "win32" ? "junction" : "dir",
  );

  // Irmã 2: specs/<feature>/design.md é symlink para fora (ou specs/<feature> junction se EPERM em Win sem Dev Mode)
  writeSpecFiles(siblingFileLink, feature, {
    "requirements.md": "# Req\n",
  });
  const designLinkPath = path.join(siblingFileLink, "specs", feature, "design.md");
  let usedFileSymlink = false;
  try {
    fs.symlinkSync(outsideDesign, designLinkPath, "file");
    usedFileSymlink = true;
  } catch (err) {
    if (err && typeof err === "object" && "code" in err && err.code === "EPERM") {
      fs.rmSync(path.join(siblingFileLink, "specs", feature), { recursive: true, force: true });
      fs.symlinkSync(outsideFeatureDir, path.join(siblingFileLink, "specs", feature), "junction");
    } else {
      throw err;
    }
  }

  // Espiona fs.openSync para garantir que nenhum alvo externo seja aberto/lido
  const readPaths = [];
  const origOpenSync = fs.openSync;
  t.mock.method(fs, "openSync", (targetPath, ...rest) => {
    readPaths.push(String(targetPath));
    return origOpenSync.call(fs, targetPath, ...rest);
  });

  const logs = [];
  const result = detectWorktreeDivergence({
    activeWorkspaceRoot: active,
    feature,
    worktrees: [
      makeAuthorizedWorktreeEntry(active),
      makeAuthorizedWorktreeEntry(siblingDirLink, { branch: "feat/sym-dir" }),
      makeAuthorizedWorktreeEntry(siblingFileLink, { branch: "feat/sym-file" }),
    ],
    logger: (msg) => logs.push(msg),
  });

  assert.deepEqual(result, []);
  assert.ok(logs.length >= 2, `Esperava logs para os symlinks externos, obteve ${logs.length}`);
  assert.equal(
    readPaths.some((p) => p.includes(outsideDir)),
    false,
    `Alvo externo não pode ser lido (usedFileSymlink=${usedFileSymlink}): ${JSON.stringify(readPaths)}`,
  );
});

test("detectWorktreeDivergence respeita orçamento de 3000 ms com relógio injetável now", (t) => {
  const active = createNonGitWorkspace(t, "div-budget-active");
  const feature = "budget-spec";
  writeSpecFiles(active, feature, { "requirements.md": "# Base\n" });

  const worktrees = [makeAuthorizedWorktreeEntry(active)];
  for (let i = 0; i < 5; i += 1) {
    const sib = createNonGitWorkspace(t, `div-budget-s${i}`);
    writeSpecFiles(sib, feature, { "requirements.md": `# Sib ${i}\n` });
    worktrees.push(makeAuthorizedWorktreeEntry(sib, { branch: `feat/b-${i}` }));
  }

  // startMs = 1000; checagens antes de cada irmã retornam 1000, 2500, 4000 (>= 3000ms após 2 irmãs)
  const ticks = [1000, 1000, 2500, 4000];
  let idx = 0;
  const now = () => {
    const val = ticks[Math.min(idx, ticks.length - 1)];
    idx += 1;
    return val;
  };

  const logs = [];
  const result = detectWorktreeDivergence({
    activeWorkspaceRoot: active,
    feature,
    worktrees,
    now,
    logger: (msg) => logs.push(msg),
  });

  assert.equal(result.length, 2);
  assert.equal(result[0].branch, "feat/b-0");
  assert.equal(result[1].branch, "feat/b-1");
  assert.equal(logs.length, 1);
  assert.match(logs[0], /budget|3000/i);
});

test("detectWorktreeDivergence isola erro de leitura em irmã inacessível/corrompida e retorna demais irmãs válidas", (t) => {
  const active = createNonGitWorkspace(t, "div-err-active");
  const missingSibling = path.join(makeTempDir(t, "div-err-missing-"), "absent-wt");
  const unreadableSibling = createNonGitWorkspace(t, "div-err-read");
  const healthySibling = createNonGitWorkspace(t, "div-err-healthy");
  const feature = "err-spec";

  writeSpecFiles(active, feature, { "requirements.md": "# Req\n" });
  writeSpecFiles(unreadableSibling, feature, { "requirements.md": "# Unreadable\n" });
  writeSpecFiles(healthySibling, feature, { "requirements.md": "# Healthy Diff\n" });

  const origOpenSync = fs.openSync;
  t.mock.method(fs, "openSync", (targetPath, ...rest) => {
    if (String(targetPath).includes(unreadableSibling)) {
      const err = new Error("EACCES: permission denied");
      err.code = "EACCES";
      throw err;
    }
    return origOpenSync.call(fs, targetPath, ...rest);
  });

  const logs = [];
  const result = detectWorktreeDivergence({
    activeWorkspaceRoot: active,
    feature,
    worktrees: [
      makeAuthorizedWorktreeEntry(active),
      makeAuthorizedWorktreeEntry(missingSibling, { branch: "feat/missing" }),
      makeAuthorizedWorktreeEntry(unreadableSibling, { branch: "feat/unreadable" }),
      makeAuthorizedWorktreeEntry(healthySibling, { branch: "feat/healthy" }),
    ],
    logger: (msg) => logs.push(msg),
  });

  assert.equal(result.length, 1);
  assert.equal(result[0].workspaceRoot, healthySibling);
  assert.equal(result[0].branch, "feat/healthy");
  assert.deepEqual(result[0].differingFiles, ["requirements.md"]);
  assert.equal(logs.length, 2);
  assert.match(logs[0], /skipped/i);
  assert.match(logs[1], /EACCES|skipped/i);
});

test("rejeita caminhos UNC e Win32 device namespace sem chamar fs.realpathSync", async (t) => {
  const baseDir = createNonGitWorkspace(t, "unc-base");
  const origRealpathSync = fs.realpathSync;
  const realpathSpy = t.mock.method(fs, "realpathSync", (targetPath, ...rest) => {
    const str = String(targetPath);
    if (/^(?:\\\\|\/\/)/.test(str.trim()) || str.includes("attacker.invalid") || str.includes("pipe")) {
      const err = new Error(`ENOENT: blocked UNC/device call in test: ${str}`);
      err.code = "ENOENT";
      throw err;
    }
    return origRealpathSync.call(fs, targetPath, ...rest);
  });

  const uncCandidates = [
    "\\\\attacker.invalid\\share",
    "//attacker.invalid/share",
    "\\\\?\\UNC\\attacker.invalid\\share",
    "\\\\.\\pipe\\spec-board",
  ];

  for (const candidate of uncCandidates) {
    await assert.rejects(
      () =>
        resolveWorkspaceContext({
          cliWorkspaceRoot: baseDir,
          requestedWorkspace: candidate,
          execGit: async () => ({
            ok: false,
            stdout: "",
            stderr: "",
            timedOut: false,
            enoent: false,
          }),
        }),
      (err) => err instanceof SpecBoardError && err.code === "WORKSPACE_NOT_ALLOWED",
      `Esperava WORKSPACE_NOT_ALLOWED para ${candidate}`,
    );
  }

  assert.equal(parseFileRootUri("file:////attacker.invalid/share"), null);

  const uncRealpathCalls = realpathSpy.mock.calls.filter((call) => {
    const arg = String(call.arguments[0] ?? "");
    return (
      arg.includes("attacker.invalid") ||
      arg.includes("pipe") ||
      /^(?:\\\\|\/\/)/.test(arg.trim())
    );
  });
  assert.equal(
    uncRealpathCalls.length,
    0,
    `fs.realpathSync não pode ser chamado para caminhos UNC/device: ${JSON.stringify(
      uncRealpathCalls.map((c) => c.arguments[0]),
    )}`,
  );
});

test("createRootsCache registra log de fallback quando roots/list retorna 0 diretórios file:// válidos", async () => {
  for (const [label, roots] of [
    ["lista vazia", []],
    [
      "apenas URIs inválidas/remotas/inexistentes",
      [{ uri: "https://example.com" }, { uri: "file:///caminho/inexistente" }],
    ],
  ]) {
    const logs = [];
    const cache = createRootsCache(
      {
        getClientCapabilities: () => ({ roots: {} }),
        listRoots: async () => ({ roots }),
      },
      { logger: (msg) => logs.push(msg) },
    );

    const resolved = await cache.getRootWorkspace();
    assert.equal(resolved, undefined, `Esperava undefined para ${label}`);
    assert.equal(logs.length, 1, `Esperava 1 log de fallback para ${label}`);
    assert.match(logs[0], /roots\/list fallback/i);
  }
});

test("detectWorktreeDivergence ignora symlink intra-worktree em specs/<feature>/tasks.md apontando para fora do diretório da feature", (t) => {
  const active = createNonGitWorkspace(t, "div-intra-active");
  const sibling = createNonGitWorkspace(t, "div-intra-sib");
  const feature = "intra-sym-spec";

  writeSpecFiles(active, feature, {
    "requirements.md": "# Req\n",
    "tasks.md": "- [ ] 1. Task\n",
  });
  writeSpecFiles(sibling, feature, {
    "requirements.md": "# Req\n",
  });

  const internalSecret = path.join(sibling, "secret-note.txt");
  fs.writeFileSync(internalSecret, "INTERNAL_WORKTREE_SECRET\n", "utf8");

  const tasksLinkPath = path.join(sibling, "specs", feature, "tasks.md");
  let usedFileSymlink = false;
  try {
    fs.symlinkSync(internalSecret, tasksLinkPath, "file");
    usedFileSymlink = true;
  } catch (err) {
    if (err && typeof err === "object" && "code" in err && err.code === "EPERM") {
      // Em Windows sem Developer Mode, file symlink pode falhar com EPERM; simula resolução de symlink
      // em tasks.md para ../../secret-note.txt (intra-worktree fora de specs/<feature>/)
      fs.writeFileSync(tasksLinkPath, "placeholder\n", "utf8");
      const origRealpath = fs.realpathSync;
      t.mock.method(fs, "realpathSync", (targetPath, ...rest) => {
        if (normalizePathForCompare(String(targetPath)) === normalizePathForCompare(tasksLinkPath)) {
          return origRealpath.call(fs, internalSecret);
        }
        return origRealpath.call(fs, targetPath, ...rest);
      });
    } else {
      throw err;
    }
  }

  const openedPaths = [];
  const origOpenSync = fs.openSync;
  t.mock.method(fs, "openSync", (targetPath, ...rest) => {
    openedPaths.push(String(targetPath));
    return origOpenSync.call(fs, targetPath, ...rest);
  });

  const logs = [];
  const result = detectWorktreeDivergence({
    activeWorkspaceRoot: active,
    feature,
    worktrees: [
      makeAuthorizedWorktreeEntry(active),
      makeAuthorizedWorktreeEntry(sibling, { branch: "feat/intra-sym" }),
    ],
    logger: (msg) => logs.push(msg),
  });

  assert.deepEqual(result, []);
  assert.ok(
    logs.length >= 1,
    `Esperava log ao ignorar symlink intra-worktree (usedFileSymlink=${usedFileSymlink}), logs=${JSON.stringify(logs)}`,
  );
  assert.match(logs[0], /skipped/i);
  assert.equal(
    openedPaths.some((p) => p.includes("secret-note.txt") || p.includes("internal-dir")),
    false,
    `Alvo fora de specs/${feature} não pode ser aberto: ${JSON.stringify(openedPaths)}`,
  );
});

test("createRootsCache limita cardinalidade a MAX_MCP_ROOTS, deduplica chamadas concorrentes e respeita invalidate() em voo", async (t) => {
  assert.equal(MAX_MCP_ROOTS, 50);

  const dirA = createNonGitWorkspace(t, "roots-inflight-a", true);
  const dirB = createNonGitWorkspace(t, "roots-inflight-b", true);

  // 1. Limite MAX_MCP_ROOTS: 50 URIs inválidas seguidas de 1 válida no índice 50 -> ignorada
  const overflowRoots = Array.from({ length: 50 }, (_, idx) => ({
    uri: `https://invalid-${idx}.example/repo`,
  }));
  overflowRoots.push({ uri: pathToFileURL(dirA).href });

  const overflowLogs = [];
  const overflowCache = createRootsCache(
    {
      getClientCapabilities: () => ({ roots: {} }),
      listRoots: async () => ({ roots: overflowRoots }),
    },
    { logger: (msg) => overflowLogs.push(msg) },
  );
  assert.equal(await overflowCache.getRootWorkspace(), undefined);
  assert.equal(overflowLogs.length, 1);

  // 2. Deduplicação concorrente: 3 chamadas simultâneas invocam listRoots apenas 1 vez
  let concurrentCalls = 0;
  let resolveFirst;
  const concurrentCache = createRootsCache({
    getClientCapabilities: () => ({ roots: {} }),
    listRoots: () => {
      concurrentCalls += 1;
      return new Promise((resolve) => {
        resolveFirst = resolve;
      });
    },
  });

  const p1 = concurrentCache.getRootWorkspace();
  const p2 = concurrentCache.getRootWorkspace();
  const p3 = concurrentCache.getRootWorkspace();
  assert.equal(concurrentCalls, 1);
  resolveFirst({ roots: [{ uri: pathToFileURL(dirA).href }] });
  const [r1, r2, r3] = await Promise.all([p1, p2, p3]);
  assert.equal(r1, dirA);
  assert.equal(r2, dirA);
  assert.equal(r3, dirA);
  assert.equal(concurrentCalls, 1);

  // 3. Invalidação em voo: resultado antigo não é cacheado e próxima chamada busca novamente
  let flightCalls = 0;
  let resolveStale;
  const flightCache = createRootsCache({
    getClientCapabilities: () => ({ roots: {} }),
    listRoots: () => {
      flightCalls += 1;
      if (flightCalls === 1) {
        return new Promise((resolve) => {
          resolveStale = resolve;
        });
      }
      return Promise.resolve({ roots: [{ uri: pathToFileURL(dirB).href }] });
    },
  });

  const stalePromise = flightCache.getRootWorkspace();
  assert.equal(flightCalls, 1);
  flightCache.invalidate();

  // Chamada após invalidate() enquanto a antiga ainda está pendente inicia nova requisição
  const freshDuringFlight = await flightCache.getRootWorkspace();
  assert.equal(freshDuringFlight, dirB);
  assert.equal(flightCalls, 2);

  // Resolução tardia da chamada antiga não sobrescreve o cache atual
  resolveStale({ roots: [{ uri: pathToFileURL(dirA).href }] });
  assert.equal(await stalePromise, dirA);
  assert.equal(await flightCache.getRootWorkspace(), dirB);
  assert.equal(flightCalls, 2);
});
