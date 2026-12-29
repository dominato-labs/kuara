import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { WorkspaceGitInfo, WorktreeDivergenceItem } from "./types.ts";
import { SpecBoardError, buildValidatorEnv, isStrictlyInsideBase } from "./validate.ts";

export const GIT_TIMEOUT_MS = 3_000;
export const ROOTS_TIMEOUT_MS = 3_000;
export const MAX_MCP_ROOTS = 50;
export const MONITORED_SPEC_FILES = [
  "requirements.md",
  "design.md",
  "tasks.md",
  "progress.md",
  "spec.meta.json",
] as const;
export const MAX_SIBLING_WORKTREES = 20;
export const MAX_MONITORED_FILE_BYTES = 1_048_576;
export const DIVERGENCE_BUDGET_MS = 3_000;

const GIT_MAX_BUFFER_BYTES = 1024 * 1024;
const SHORT_COMMIT_RE = /^[0-9a-f]{7,12}$/;
const HEX_SHA_RE = /^[0-9a-f]{7,40}$/i;
const FEATURE_NAME_RE = /^[a-z0-9][a-z0-9-]{0,63}$/;

export interface RootsClientLike {
  getClientCapabilities(): { roots?: unknown } | undefined;
  listRoots(
    params?: undefined,
    options?: { timeout?: number },
  ): Promise<{ roots: ReadonlyArray<{ uri: string; name?: string }> }>;
}

export interface RootsCache {
  getRootWorkspace(): Promise<string | undefined>;
  invalidate(): void;
}

export interface RawGitWorktreeEntry {
  worktree: string;
  headSha: string | null;
  branchRef: string | null;
  branch: string | null;
  detached: boolean;
  bare: boolean;
  prunable: boolean;
}

export interface AuthorizedWorktree {
  workspaceRoot: string;
  compareKey: string;
  branch: string | null;
  detached: boolean;
  headSha: string | null;
}

export interface GitExecResult {
  ok: boolean;
  stdout: string;
  stderr: string;
  timedOut: boolean;
  enoent: boolean;
}

export type GitExecFn = (
  args: readonly string[],
  cwd: string,
  timeoutMs?: number,
) => Promise<GitExecResult>;

export interface ResolveWorkspaceInput {
  requestedWorkspace?: string;
  cliWorkspaceRoot?: string;
  env?: NodeJS.ProcessEnv;
  cwd?: string;
  rootsCache?: Pick<RootsCache, "getRootWorkspace">;
  execGit?: GitExecFn;
  logger?: (msg: string) => void;
}

export interface WorkspaceContext {
  workspaceRoot: string;
  baseWorkspaceRoot: string;
  isGitRepo: boolean;
  git: WorkspaceGitInfo | null;
  worktrees: AuthorizedWorktree[];
}

export interface DivergenceInput {
  activeWorkspaceRoot: string;
  feature: string;
  worktrees: readonly AuthorizedWorktree[];
  maxWorktrees?: number;
  maxFileBytes?: number;
  budgetMs?: number;
  now?: () => number;
  logger?: (msg: string) => void;
}

function defaultLogger(msg: string): void {
  console.error(msg);
}

function firstNonEmptyEnv(env: NodeJS.ProcessEnv, name: string): string | undefined {
  const val = env[name]?.trim();
  return val ? val : undefined;
}

function hasValidSpecsDir(dirReal: string): boolean {
  const specsDir = path.join(dirReal, "specs");
  try {
    const specsReal = fs.realpathSync(specsDir);
    return isStrictlyInsideBase(dirReal, specsReal) && fs.statSync(specsReal).isDirectory();
  } catch {
    return false;
  }
}

function isUncOrDevicePath(rawOrResolved: string): boolean {
  return /^(?:[\\/]{2})/.test(rawOrResolved.trim()) || rawOrResolved.startsWith("\\\\");
}

export function normalizePathForCompare(p: string): string {
  const resolved = path.resolve(p);
  return process.platform === "win32" ? resolved.toLowerCase() : resolved;
}

export function parseFileRootUri(uri: string): string | null {
  if (typeof uri !== "string" || uri.includes("\0")) {
    return null;
  }
  let parsed: URL;
  try {
    parsed = new URL(uri);
  } catch {
    return null;
  }
  if (parsed.protocol !== "file:") {
    return null;
  }
  if (parsed.hostname && parsed.hostname.toLowerCase() !== "localhost") {
    return null;
  }

  let fsPath: string;
  try {
    fsPath = fileURLToPath(parsed);
  } catch {
    return null;
  }
  if (fsPath.includes("\0") || isUncOrDevicePath(fsPath)) {
    return null;
  }

  try {
    const real = fs.realpathSync(fsPath);
    if (!fs.statSync(real).isDirectory()) {
      return null;
    }
    return real;
  } catch {
    return null;
  }
}

export function createRootsCache(
  client: RootsClientLike,
  options?: { timeoutMs?: number; logger?: (msg: string) => void },
): RootsCache {
  const timeoutMs = Math.max(1, Math.min(options?.timeoutMs ?? ROOTS_TIMEOUT_MS, ROOTS_TIMEOUT_MS));
  const logger = options?.logger ?? defaultLogger;

  let hasCached = false;
  let cachedRoot: string | undefined;
  let generation = 0;
  let inFlight: Promise<string | undefined> | null = null;
  let inFlightGeneration = -1;

  return {
    invalidate(): void {
      generation += 1;
      hasCached = false;
      cachedRoot = undefined;
      inFlight = null;
      inFlightGeneration = -1;
    },

    async getRootWorkspace(): Promise<string | undefined> {
      if (hasCached) {
        return cachedRoot;
      }
      if (!client.getClientCapabilities()?.roots) {
        return undefined;
      }
      if (inFlight !== null && inFlightGeneration === generation) {
        return inFlight;
      }

      const callGen = generation;
      const fetchPromise = (async (): Promise<string | undefined> => {
        let timer: ReturnType<typeof setTimeout> | undefined;
        const rootsPromise = Promise.resolve(client.listRoots(undefined, { timeout: timeoutMs }));
        rootsPromise.catch(() => {
          // Prevent unhandled rejection if timeout wins the race.
        });

        const timeoutPromise = new Promise<never>((_, reject) => {
          timer = setTimeout(() => {
            reject(new Error(`timed out after ${timeoutMs} ms`));
          }, timeoutMs);
        });

        try {
          const result = await Promise.race([rootsPromise, timeoutPromise]);
          const validDirs: string[] = [];
          const rawRoots = Array.isArray(result?.roots)
            ? result.roots.slice(0, MAX_MCP_ROOTS)
            : [];
          for (const root of rawRoots) {
            const parsed = parseFileRootUri(root.uri);
            if (parsed !== null) {
              validDirs.push(parsed);
            }
          }
          const preferred = validDirs.find((dir) => hasValidSpecsDir(dir)) ?? validDirs[0];
          if (preferred === undefined) {
            logger("[spec-board-mcp] roots/list fallback: no existing local file:// root directory");
          }
          if (callGen === generation) {
            cachedRoot = preferred;
            hasCached = true;
          }
          return preferred;
        } catch (err) {
          const reason = err instanceof Error ? err.message : String(err);
          logger(`[spec-board-mcp] roots/list fallback: ${reason}`);
          if (callGen === generation) {
            cachedRoot = undefined;
            hasCached = true;
          }
          return undefined;
        } finally {
          if (timer !== undefined) {
            clearTimeout(timer);
          }
          if (inFlightGeneration === callGen) {
            inFlight = null;
            inFlightGeneration = -1;
          }
        }
      })();

      inFlight = fetchPromise;
      inFlightGeneration = callGen;
      return fetchPromise;
    },
  };
}

export function parseWorktreePorcelain(stdout: string): RawGitWorktreeEntry[] {
  const blocks = stdout.split(/\r?\n\r?\n/);
  const entries: RawGitWorktreeEntry[] = [];

  for (const block of blocks) {
    const lines = block.split(/\r?\n/).filter((line) => line.length > 0);
    if (lines.length === 0) {
      continue;
    }

    let worktree: string | null = null;
    let headSha: string | null = null;
    let branchRef: string | null = null;
    let branch: string | null = null;
    let detached = false;
    let bare = false;
    let prunable = false;

    for (const line of lines) {
      if (line.startsWith("worktree ")) {
        worktree = line.slice("worktree ".length);
      } else if (line.startsWith("HEAD ")) {
        headSha = line.slice("HEAD ".length).trim() || null;
      } else if (line.startsWith("branch ")) {
        branchRef = line.slice("branch ".length).trim() || null;
        if (branchRef) {
          branch = branchRef.startsWith("refs/heads/")
            ? branchRef.slice("refs/heads/".length)
            : branchRef;
        }
      } else if (line === "detached") {
        detached = true;
      } else if (line === "bare") {
        bare = true;
      } else if (line === "prunable" || line.startsWith("prunable ")) {
        prunable = true;
      }
    }

    if (worktree === null || worktree.length === 0) {
      continue;
    }

    entries.push({
      worktree,
      headSha,
      branchRef: detached ? null : branchRef,
      branch: detached ? null : branch,
      detached,
      bare,
      prunable,
    });
  }

  return entries;
}

export async function runGitCommand(
  args: readonly string[],
  cwd: string,
  timeoutMs?: number,
): Promise<GitExecResult> {
  const timeout = Math.max(1, Math.min(timeoutMs ?? GIT_TIMEOUT_MS, GIT_TIMEOUT_MS));
  return new Promise<GitExecResult>((resolve) => {
    execFile(
      "git",
      [...args],
      {
        cwd,
        env: buildValidatorEnv(),
        shell: false,
        timeout,
        maxBuffer: GIT_MAX_BUFFER_BYTES,
        windowsHide: true,
      },
      (err, stdout, stderr) => {
        const outText = stdout ?? "";
        const errText = stderr ?? "";
        if (!err) {
          resolve({
            ok: true,
            stdout: outText,
            stderr: errText,
            timedOut: false,
            enoent: false,
          });
          return;
        }
        const execErr = err as NodeJS.ErrnoException & {
          killed?: boolean;
          signal?: string | null;
        };
        const timedOut = Boolean(
          execErr.killed || execErr.signal === "SIGTERM" || execErr.code === "ETIMEDOUT",
        );
        const enoent = execErr.code === "ENOENT";
        resolve({
          ok: false,
          stdout: outText,
          stderr: errText,
          timedOut,
          enoent,
        });
      },
    );
  });
}

function extractValidShortSha(candidate: string | null | undefined): string | null {
  if (!candidate) {
    return null;
  }
  const trimmed = candidate.trim().toLowerCase();
  if (!HEX_SHA_RE.test(trimmed) || /^0+$/.test(trimmed)) {
    return null;
  }
  return trimmed.slice(0, 7);
}

export async function collectGitMetadata(
  workspaceRoot: string,
  knownEntry?: AuthorizedWorktree,
  execGit: GitExecFn = runGitCommand,
): Promise<WorkspaceGitInfo | null> {
  if (knownEntry !== undefined) {
    const shortRes = await execGit(["rev-parse", "--short", "HEAD"], workspaceRoot, GIT_TIMEOUT_MS);
    const shortText = shortRes.ok ? shortRes.stdout.trim().toLowerCase() : "";
    const commit = SHORT_COMMIT_RE.test(shortText)
      ? shortText
      : extractValidShortSha(knownEntry.headSha);
    return {
      branch: knownEntry.detached ? null : knownEntry.branch,
      commit,
      detached: knownEntry.detached,
    };
  }

  const insideRes = await execGit(
    ["rev-parse", "--is-inside-work-tree"],
    workspaceRoot,
    GIT_TIMEOUT_MS,
  );
  if (!insideRes.ok || insideRes.stdout.trim() !== "true") {
    return null;
  }

  const branchRes = await execGit(
    ["symbolic-ref", "--quiet", "--short", "HEAD"],
    workspaceRoot,
    GIT_TIMEOUT_MS,
  );
  if (branchRes.enoent || branchRes.timedOut) {
    return null;
  }

  const commitRes = await execGit(["rev-parse", "--short", "HEAD"], workspaceRoot, GIT_TIMEOUT_MS);
  if (commitRes.enoent || commitRes.timedOut) {
    return null;
  }

  const commitText = commitRes.ok ? commitRes.stdout.trim().toLowerCase() : "";
  const commit = SHORT_COMMIT_RE.test(commitText) ? commitText : null;
  const branchText = branchRes.ok ? branchRes.stdout.trim() : "";

  if (branchText.length > 0) {
    return {
      branch: branchText,
      commit,
      detached: false,
    };
  }

  if (commit !== null) {
    return {
      branch: null,
      commit,
      detached: true,
    };
  }

  return null;
}

function validateRequestedWorkspaceSyntax(requestedWorkspace: string): void {
  if (typeof requestedWorkspace !== "string") {
    throw new SpecBoardError("WORKSPACE_NOT_ALLOWED", "Workspace parameter must be a string.");
  }
  const trimmed = requestedWorkspace.trim();
  if (
    trimmed.length === 0 ||
    requestedWorkspace.includes("\0") ||
    trimmed.startsWith("-")
  ) {
    throw new SpecBoardError(
      "WORKSPACE_NOT_ALLOWED",
      "Requested workspace path is empty or syntactically invalid.",
    );
  }
  if (isUncOrDevicePath(trimmed)) {
    throw new SpecBoardError(
      "WORKSPACE_NOT_ALLOWED",
      "Requested workspace UNC or device paths are not allowed.",
    );
  }
}

function resolveRealDirectoryOrThrow(dirPath: string): string {
  try {
    const real = fs.realpathSync(dirPath);
    if (!fs.statSync(real).isDirectory()) {
      throw new Error("not a directory");
    }
    return real;
  } catch {
    throw new SpecBoardError(
      "WORKSPACE_NOT_ALLOWED",
      "Requested workspace directory does not exist or is not accessible.",
    );
  }
}

function resolveBaseDirectory(rawBase: string, cwd: string): string {
  const resolved = path.resolve(cwd, rawBase);
  try {
    return fs.realpathSync(resolved);
  } catch {
    return resolved;
  }
}

export async function resolveBaseWorkspaceRoot(input: {
  cliWorkspaceRoot?: string;
  env?: NodeJS.ProcessEnv;
  cwd?: string;
  rootsCache?: Pick<RootsCache, "getRootWorkspace">;
}): Promise<string> {
  const env = input.env ?? process.env;
  const cwd = input.cwd ?? process.cwd();
  const cliRoot = input.cliWorkspaceRoot?.trim() ? input.cliWorkspaceRoot.trim() : undefined;
  const envWorkspace = firstNonEmptyEnv(env, "SPEC_BOARD_WORKSPACE");
  let rawBase = cliRoot ?? envWorkspace;
  if (!rawBase && input.rootsCache) {
    rawBase = await input.rootsCache.getRootWorkspace();
  }
  if (!rawBase) {
    rawBase = firstNonEmptyEnv(env, "CLAUDE_PROJECT_DIR") ?? cwd;
  }
  return resolveBaseDirectory(rawBase, cwd);
}

export function formatWorkspaceLine(
  workspaceRoot: string,
  git?: WorkspaceGitInfo | null,
): string {
  if (!git) {
    return `Workspace: ${workspaceRoot}`;
  }
  if (git.detached) {
    return git.commit
      ? `Workspace: ${workspaceRoot} (HEAD destacado @ ${git.commit})`
      : `Workspace: ${workspaceRoot} (HEAD destacado)`;
  }
  if (git.branch) {
    return git.commit
      ? `Workspace: ${workspaceRoot} (branch: ${git.branch} @ ${git.commit})`
      : `Workspace: ${workspaceRoot} (branch: ${git.branch})`;
  }
  return `Workspace: ${workspaceRoot}`;
}

export function formatToolError(
  err: unknown,
  workspaceRoot: string,
  git?: WorkspaceGitInfo | null,
  logger: (msg: string) => void = defaultLogger,
): string {
  const workspaceLine = formatWorkspaceLine(workspaceRoot, git);
  if (err instanceof SpecBoardError) {
    const suffix = err.message.includes(workspaceLine) ? "" : `\n${workspaceLine}`;
    return `${err.code}: ${err.message}${suffix}`;
  }
  logger(`[spec-board-mcp] unexpected error: ${err instanceof Error ? err.message : String(err)}`);
  return `INTERNAL_ERROR: failed to load spec state.\n${workspaceLine}`;
}

function buildAuthorizedWorktrees(entries: readonly RawGitWorktreeEntry[]): AuthorizedWorktree[] {
  const worktrees: AuthorizedWorktree[] = [];
  const seenKeys = new Set<string>();

  for (const entry of entries) {
    if (entry.bare || entry.prunable) {
      continue;
    }
    let realPath: string;
    try {
      realPath = fs.realpathSync(entry.worktree);
      if (!fs.statSync(realPath).isDirectory()) {
        continue;
      }
    } catch {
      continue;
    }
    const compareKey = normalizePathForCompare(realPath);
    if (seenKeys.has(compareKey)) {
      continue;
    }
    seenKeys.add(compareKey);
    worktrees.push({
      workspaceRoot: realPath,
      compareKey,
      branch: entry.detached ? null : entry.branch,
      detached: entry.detached,
      headSha: entry.headSha,
    });
  }

  return worktrees;
}

export async function resolveWorkspaceContext(
  input: ResolveWorkspaceInput,
): Promise<WorkspaceContext> {
  const env = input.env ?? process.env;
  const cwd = input.cwd ?? process.cwd();
  const execGit = input.execGit ?? runGitCommand;
  const logger = input.logger ?? defaultLogger;

  if (input.requestedWorkspace !== undefined) {
    validateRequestedWorkspaceSyntax(input.requestedWorkspace);
  }

  const baseWorkspaceRoot = await resolveBaseWorkspaceRoot({
    cliWorkspaceRoot: input.cliWorkspaceRoot,
    env,
    cwd,
    rootsCache: input.rootsCache,
  });
  const wtResult = await execGit(["worktree", "list", "--porcelain"], baseWorkspaceRoot, GIT_TIMEOUT_MS);

  if (wtResult.timedOut) {
    logger(`[spec-board-mcp] git worktree list timed out after ${GIT_TIMEOUT_MS} ms`);
    if (input.requestedWorkspace !== undefined) {
      throw new SpecBoardError(
        "WORKSPACE_NOT_ALLOWED",
        "Unable to authorize requested workspace because git worktree list timed out.",
      );
    }
    return {
      workspaceRoot: baseWorkspaceRoot,
      baseWorkspaceRoot,
      isGitRepo: false,
      git: null,
      worktrees: [],
    };
  }

  const isGitRepo = wtResult.ok;
  const worktrees = isGitRepo ? buildAuthorizedWorktrees(parseWorktreePorcelain(wtResult.stdout)) : [];

  let workspaceRoot = baseWorkspaceRoot;
  let knownEntry: AuthorizedWorktree | undefined;

  if (input.requestedWorkspace !== undefined) {
    const resolvedRequested = path.resolve(cwd, input.requestedWorkspace);
    if (isUncOrDevicePath(resolvedRequested)) {
      throw new SpecBoardError(
        "WORKSPACE_NOT_ALLOWED",
        "Requested workspace UNC or device paths are not allowed.",
      );
    }
    const reqReal = resolveRealDirectoryOrThrow(resolvedRequested);
    const reqKey = normalizePathForCompare(reqReal);

    if (isGitRepo) {
      const matched = worktrees.find((wt) => wt.compareKey === reqKey);
      if (!matched) {
        throw new SpecBoardError(
          "WORKSPACE_NOT_ALLOWED",
          "Requested workspace is outside the authorized Git worktrees of this repository.",
        );
      }
      workspaceRoot = matched.workspaceRoot;
      knownEntry = matched;
    } else {
      const baseReal = resolveRealDirectoryOrThrow(baseWorkspaceRoot);
      const baseKey = normalizePathForCompare(baseReal);
      if (reqKey !== baseKey) {
        throw new SpecBoardError(
          "WORKSPACE_NOT_ALLOWED",
          "Requested workspace does not match the active non-Git workspace.",
        );
      }
      workspaceRoot = baseReal;
    }
  } else if (isGitRepo) {
    const activeKey = normalizePathForCompare(workspaceRoot);
    knownEntry = worktrees.find((wt) => wt.compareKey === activeKey);
  }

  const git = isGitRepo ? await collectGitMetadata(workspaceRoot, knownEntry, execGit) : null;

  return {
    workspaceRoot,
    baseWorkspaceRoot,
    isGitRepo,
    git,
    worktrees,
  };
}

type MonitoredFileHash = string | null | undefined;

type FeatureDirResolution =
  | { status: "ok"; dirReal: string }
  | { status: "missing" }
  | { status: "rejected" };

function isNotFoundError(err: unknown): boolean {
  if (!err || typeof err !== "object" || !("code" in err)) {
    return false;
  }
  const code = (err as { code?: unknown }).code;
  return code === "ENOENT" || code === "ENOTDIR";
}

function resolveSafeFeatureDir(
  worktreeReal: string,
  feature: string,
  logger: (msg: string) => void,
  role: "active" | "sibling",
): FeatureDirResolution {
  const specsDir = path.join(worktreeReal, "specs");
  try {
    fs.lstatSync(specsDir);
  } catch (err) {
    if (isNotFoundError(err)) {
      return { status: "missing" };
    }
    throw err;
  }

  let specsReal: string;
  try {
    specsReal = fs.realpathSync(specsDir);
  } catch {
    logger(`[spec-board-mcp] ${role} worktree check skipped: unresolved specs directory`);
    return { status: "rejected" };
  }

  if (!isStrictlyInsideBase(worktreeReal, specsReal)) {
    logger(`[spec-board-mcp] ${role} worktree check skipped: specs resolves outside worktree`);
    return { status: "rejected" };
  }

  if (!fs.statSync(specsReal).isDirectory()) {
    return { status: "missing" };
  }

  const featurePath = path.join(specsReal, feature);
  try {
    fs.lstatSync(featurePath);
  } catch (err) {
    if (isNotFoundError(err)) {
      return { status: "missing" };
    }
    throw err;
  }

  let featureReal: string;
  try {
    featureReal = fs.realpathSync(featurePath);
  } catch {
    logger(`[spec-board-mcp] ${role} worktree check skipped: unresolved specs/${feature} path`);
    return { status: "rejected" };
  }

  if (!isStrictlyInsideBase(specsReal, featureReal)) {
    logger(
      `[spec-board-mcp] ${role} worktree check skipped: specs/${feature} resolves outside specs directory`,
    );
    return { status: "rejected" };
  }

  if (!fs.statSync(featureReal).isDirectory()) {
    return { status: "missing" };
  }

  return { status: "ok", dirReal: featureReal };
}

function readMonitoredFileHash(
  featureDirReal: string,
  filename: string,
  maxFileBytes: number,
  logger: (msg: string) => void,
  role: "active" | "sibling",
): MonitoredFileHash {
  const filePath = path.join(featureDirReal, filename);
  try {
    fs.lstatSync(filePath);
  } catch (err) {
    if (isNotFoundError(err)) {
      return null;
    }
    throw err;
  }

  let fileReal: string;
  try {
    fileReal = fs.realpathSync(filePath);
  } catch {
    logger(`[spec-board-mcp] ${role} worktree check skipped: unresolved path for ${filename}`);
    return undefined;
  }

  if (!isStrictlyInsideBase(featureDirReal, fileReal)) {
    logger(
      `[spec-board-mcp] ${role} worktree check skipped: ${filename} resolves outside feature directory`,
    );
    return undefined;
  }

  const fd = fs.openSync(fileReal, "r");
  try {
    const stat = fs.fstatSync(fd);
    if (!stat.isFile()) {
      logger(`[spec-board-mcp] ${role} worktree check skipped: ${filename} is not a regular file`);
      return undefined;
    }

    if (stat.size > maxFileBytes) {
      logger(
        `[spec-board-mcp] ${role} worktree check skipped: ${filename} exceeds maxFileBytes (${stat.size} > ${maxFileBytes})`,
      );
      return undefined;
    }

    const hash = createHash("sha256");
    const chunkSize = Math.min(65_536, maxFileBytes + 1);
    const buf = Buffer.allocUnsafe(chunkSize);
    let totalRead = 0;
    while (true) {
      const remaining = maxFileBytes + 1 - totalRead;
      const toRead = Math.min(buf.length, remaining);
      const bytesRead = fs.readSync(fd, buf, 0, toRead, null);
      if (bytesRead === 0) {
        break;
      }
      totalRead += bytesRead;
      if (totalRead > maxFileBytes) {
        logger(
          `[spec-board-mcp] ${role} worktree check skipped: ${filename} exceeds maxFileBytes (> ${maxFileBytes})`,
        );
        return undefined;
      }
      hash.update(buf.subarray(0, bytesRead));
    }
    return hash.digest("hex");
  } finally {
    fs.closeSync(fd);
  }
}

function collectFeatureFileHashes(
  featureDirReal: string | null,
  maxFileBytes: number,
  logger: (msg: string) => void,
  role: "active" | "sibling",
): Map<string, MonitoredFileHash> {
  const hashes = new Map<string, MonitoredFileHash>();
  for (const filename of MONITORED_SPEC_FILES) {
    if (featureDirReal === null) {
      hashes.set(filename, null);
    } else {
      hashes.set(
        filename,
        readMonitoredFileHash(featureDirReal, filename, maxFileBytes, logger, role),
      );
    }
  }
  return hashes;
}

export function detectWorktreeDivergence(options: DivergenceInput): WorktreeDivergenceItem[] {
  if (typeof options.feature !== "string" || !FEATURE_NAME_RE.test(options.feature)) {
    return [];
  }

  const maxWorktrees = Math.max(
    0,
    Math.min(options.maxWorktrees ?? MAX_SIBLING_WORKTREES, MAX_SIBLING_WORKTREES),
  );
  const maxFileBytes = Math.max(
    0,
    Math.min(options.maxFileBytes ?? MAX_MONITORED_FILE_BYTES, MAX_MONITORED_FILE_BYTES),
  );
  const budgetMs = Math.max(
    0,
    Math.min(options.budgetMs ?? DIVERGENCE_BUDGET_MS, DIVERGENCE_BUDGET_MS),
  );
  const now = options.now ?? Date.now;
  const logger = options.logger ?? defaultLogger;

  let activeReal: string;
  try {
    activeReal = fs.realpathSync(options.activeWorkspaceRoot);
    if (!fs.statSync(activeReal).isDirectory()) {
      return [];
    }
  } catch (err) {
    const reason = err instanceof Error ? err.message : String(err);
    logger(`[spec-board-mcp] active worktree check skipped: ${reason}`);
    return [];
  }

  const activeCompareKey = normalizePathForCompare(activeReal);
  let activeHashes: Map<string, MonitoredFileHash>;
  try {
    const activeFeatureDir = resolveSafeFeatureDir(activeReal, options.feature, logger, "active");
    if (activeFeatureDir.status === "rejected") {
      return [];
    }
    activeHashes = collectFeatureFileHashes(
      activeFeatureDir.status === "ok" ? activeFeatureDir.dirReal : null,
      maxFileBytes,
      logger,
      "active",
    );
  } catch (err) {
    const reason = err instanceof Error ? err.message : String(err);
    logger(`[spec-board-mcp] active worktree check skipped: ${reason}`);
    return [];
  }

  const startMs = now();
  const divergences: WorktreeDivergenceItem[] = [];
  let inspectedSiblings = 0;

  for (const sibling of options.worktrees) {
    if (sibling.compareKey === activeCompareKey) {
      continue;
    }
    if (inspectedSiblings >= maxWorktrees) {
      break;
    }
    if (now() - startMs >= budgetMs) {
      logger(
        `[spec-board-mcp] sibling worktree check skipped: time budget (${budgetMs} ms) exceeded`,
      );
      break;
    }
    inspectedSiblings += 1;

    try {
      const siblingReal = fs.realpathSync(sibling.workspaceRoot);
      if (normalizePathForCompare(siblingReal) === activeCompareKey) {
        continue;
      }
      if (!fs.statSync(siblingReal).isDirectory()) {
        logger(
          "[spec-board-mcp] sibling worktree check skipped: workspaceRoot is not a directory",
        );
        continue;
      }
      const siblingFeatureDir = resolveSafeFeatureDir(
        siblingReal,
        options.feature,
        logger,
        "sibling",
      );
      if (siblingFeatureDir.status !== "ok") {
        continue;
      }

      const siblingHashes = collectFeatureFileHashes(
        siblingFeatureDir.dirReal,
        maxFileBytes,
        logger,
        "sibling",
      );

      const differingFiles: string[] = [];
      for (const filename of MONITORED_SPEC_FILES) {
        const activeHash = activeHashes.get(filename);
        const siblingHash = siblingHashes.get(filename);
        if (activeHash === undefined || siblingHash === undefined) {
          continue;
        }
        if (activeHash !== siblingHash) {
          differingFiles.push(filename);
        }
      }

      if (differingFiles.length > 0) {
        differingFiles.sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
        divergences.push({
          workspaceRoot: sibling.workspaceRoot,
          branch: sibling.detached ? null : sibling.branch,
          detached: sibling.detached,
          commit: extractValidShortSha(sibling.headSha),
          differingFiles,
        });
      }
    } catch (err) {
      const reason = err instanceof Error ? err.message : String(err);
      logger(`[spec-board-mcp] sibling worktree check skipped: ${reason}`);
    }
  }

  return divergences;
}
