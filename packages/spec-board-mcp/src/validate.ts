import { execFile } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { SpecStateV1Schema, type SpecStateV1 } from "./types.ts";

export const MAX_TIMEOUT_MS = 10_000;
const MAX_BUFFER_BYTES = 4 * 1024 * 1024;
const FEATURE_NAME_RE = /^[a-z0-9][a-z0-9-]{0,63}$/;
const MAX_UNSUPPORTED_INSPECT_CHARS = 4096;
const VALIDATOR_ENV_ALLOWLIST = [
  "PATH",
  "Path",
  "SYSTEMROOT",
  "SystemRoot",
  "COMSPEC",
  "ComSpec",
  "PATHEXT",
  "HOME",
  "USERPROFILE",
  "TMP",
  "TEMP",
  "TMPDIR",
  "AI_HARNESS_SYNC_DIR",
] as const;

export type SpecBoardErrorCode =
  | "INVALID_FEATURE_PATH"
  | "WORKSPACE_NOT_ALLOWED"
  | "VALIDATOR_NOT_FOUND"
  | "VALIDATOR_UNSUPPORTED"
  | "VALIDATOR_TIMEOUT"
  | "VALIDATOR_INVALID_OUTPUT"
  | "NO_SPECS_FOUND";

export interface ValidateSpecOptions {
  timeoutMs?: number;
  scriptPath?: string;
}

export class SpecBoardError extends Error {
  readonly code: SpecBoardErrorCode;

  constructor(code: SpecBoardErrorCode, message: string) {
    super(message);
    this.name = "SpecBoardError";
    this.code = code;
  }
}

export function isStrictlyInsideBase(baseReal: string, candidateReal: string): boolean {
  const rel = path.relative(baseReal, candidateReal);
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
}

function resolveSpecsBaseReal(workspaceRoot: string): string | null {
  const specsDir = path.join(workspaceRoot, "specs");
  if (!fs.existsSync(specsDir)) {
    return null;
  }
  let workspaceReal: string;
  let specsReal: string;
  try {
    workspaceReal = fs.realpathSync(workspaceRoot);
    specsReal = fs.realpathSync(specsDir);
  } catch {
    throw new SpecBoardError("INVALID_FEATURE_PATH", "Unable to resolve specs directory safely.");
  }
  if (!isStrictlyInsideBase(workspaceReal, specsReal) || !fs.statSync(specsReal).isDirectory()) {
    throw new SpecBoardError("INVALID_FEATURE_PATH", "Specs directory resolves outside workspace.");
  }
  return specsReal;
}

export function listAvailableFeatures(workspaceRoot: string): string[] {
  const specsDir = path.join(workspaceRoot, "specs");
  if (!fs.existsSync(specsDir)) {
    return [];
  }
  let specsReal: string;
  try {
    specsReal = fs.realpathSync(specsDir);
    const workspaceReal = fs.realpathSync(workspaceRoot);
    if (!isStrictlyInsideBase(workspaceReal, specsReal) || !fs.statSync(specsReal).isDirectory()) {
      return [];
    }
  } catch {
    return [];
  }

  const entries = fs
    .readdirSync(specsDir, { withFileTypes: true })
    .map((e) => e.name)
    .sort((a, b) => a.localeCompare(b));

  const features: string[] = [];
  for (const name of entries) {
    if (name.startsWith("_") || name.startsWith(".") || !FEATURE_NAME_RE.test(name)) {
      continue;
    }
    const entryPath = path.join(specsDir, name);
    try {
      const entryReal = fs.realpathSync(entryPath);
      if (isStrictlyInsideBase(specsReal, entryReal) && fs.statSync(entryReal).isDirectory()) {
        features.push(name);
      }
    } catch {
      // Ignore broken links or unreadable entries
    }
  }
  return features;
}

export function resolveSafeFeature(workspaceRoot: string, feature?: string): string {
  if (feature === undefined) {
    const available = listAvailableFeatures(workspaceRoot);
    if (available.length === 0) {
      throw new SpecBoardError("NO_SPECS_FOUND", "No spec folders found under specs/.");
    }
    return available[0];
  }

  if (
    typeof feature !== "string" ||
    feature.includes("\0") ||
    feature.includes("..") ||
    feature.includes("/") ||
    feature.includes("\\") ||
    feature.includes(":") ||
    !FEATURE_NAME_RE.test(feature)
  ) {
    throw new SpecBoardError(
      "INVALID_FEATURE_PATH",
      "Invalid feature identifier; expected kebab-case [a-z0-9-].",
    );
  }

  const specsReal = resolveSpecsBaseReal(workspaceRoot);
  if (specsReal !== null) {
    const candidatePath = path.join(workspaceRoot, "specs", feature);
    let exists = false;
    try {
      fs.lstatSync(candidatePath);
      exists = true;
    } catch {
      exists = false;
    }
    if (exists) {
      let targetReal: string;
      try {
        targetReal = fs.realpathSync(candidatePath);
      } catch {
        throw new SpecBoardError(
          "INVALID_FEATURE_PATH",
          "Feature path could not be resolved safely inside specs/.",
        );
      }
      if (!isStrictlyInsideBase(specsReal, targetReal)) {
        throw new SpecBoardError(
          "INVALID_FEATURE_PATH",
          "Feature path resolves outside the workspace specs/ directory.",
        );
      }
    }
  }

  return feature;
}

function resolveValidatorScript(workspaceRoot: string, overridePath?: string): string {
  if (overridePath !== undefined) {
    try {
      if (fs.statSync(overridePath).isFile()) {
        return overridePath;
      }
    } catch {
      // Fall through to error
    }
    throw new SpecBoardError("VALIDATOR_NOT_FOUND", "Validator script override not found.");
  }

  let workspaceReal: string;
  try {
    workspaceReal = fs.realpathSync(workspaceRoot);
  } catch {
    throw new SpecBoardError(
      "VALIDATOR_NOT_FOUND",
      "Validator script (.harness/runtime/validate_spec.py or scripts/harness/validate_spec.py) not found in workspace.",
    );
  }

  const candidates = [
    path.join(workspaceRoot, ".harness", "runtime", "validate_spec.py"),
    path.join(workspaceRoot, "scripts", "harness", "validate_spec.py"),
    path.join(workspaceRoot, "plugin", "scripts", "validate_spec.py"),
  ];
  for (const candidate of candidates) {
    let exists = false;
    try {
      fs.lstatSync(candidate);
      exists = true;
    } catch {
      exists = false;
    }
    if (!exists) {
      continue;
    }
    let candidateReal: string;
    try {
      candidateReal = fs.realpathSync(candidate);
    } catch {
      throw new SpecBoardError(
        "INVALID_FEATURE_PATH",
        "Validator script path could not be resolved safely inside workspace.",
      );
    }
    if (!isStrictlyInsideBase(workspaceReal, candidateReal)) {
      throw new SpecBoardError(
        "INVALID_FEATURE_PATH",
        "Validator script resolves outside workspace.",
      );
    }
    try {
      if (fs.statSync(candidateReal).isFile()) {
        return candidateReal;
      }
    } catch {
      // Try next candidate
    }
  }
  throw new SpecBoardError(
    "VALIDATOR_NOT_FOUND",
    "Validator script (.harness/runtime/validate_spec.py or scripts/harness/validate_spec.py) not found in workspace.",
  );
}

function resolvePythonBinary(): string {
  // validate_spec.py is strictly stdlib-only: never execute untrusted consumer .venv binaries.
  return process.platform === "win32" ? "python" : "python3";
}

export function buildValidatorEnv(): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {
    PYTHONUTF8: "1",
    PYTHONIOENCODING: "utf-8",
  };
  for (const key of VALIDATOR_ENV_ALLOWLIST) {
    const val = process.env[key];
    if (val !== undefined) {
      env[key] = val;
    }
  }
  return env;
}

function isUnsupportedValidatorOutput(stdout: string, stderr: string): boolean {
  const sample = `${stdout.slice(0, MAX_UNSUPPORTED_INSPECT_CHARS)}\n${stderr.slice(0, MAX_UNSUPPORTED_INSPECT_CHARS)}`;
  return (
    /SPEC USAGE ERROR:[^\r\n]{0,200}(?:expected\s+`?--all`?\s+or\s+one\s+spec\s+folder|unexpected argument\s+`?--json`?)/i.test(
      sample,
    ) ||
    /unrecognized arguments?:[^\r\n]{0,200}--json/i.test(sample) ||
    /(?:no such|unknown)\s+option:\s*--json/i.test(sample)
  );
}

function unsupportedValidatorError(workspaceRoot: string, scriptPath: string): SpecBoardError {
  return new SpecBoardError(
    "VALIDATOR_UNSUPPORTED",
    `Validator script (${scriptPath}) in workspace (${workspaceRoot}) does not support --json (kit outdated). Update the harness kit to a version with validate_spec.py --json (spec-state.v1).`,
  );
}

function parseAndValidateOutput(stdout: string): SpecStateV1 {
  const trimmed = stdout.trim();
  if (!trimmed) {
    throw new SpecBoardError("VALIDATOR_INVALID_OUTPUT", "Spec validator produced empty output.");
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    throw new SpecBoardError("VALIDATOR_INVALID_OUTPUT", "Spec validator produced non-JSON output.");
  }
  const checked = SpecStateV1Schema.safeParse(parsed);
  if (!checked.success) {
    console.error("[spec-board-mcp] schema validation failed:", checked.error.issues.length, "issue(s)");
    throw new SpecBoardError(
      "VALIDATOR_INVALID_OUTPUT",
      "Spec validator output does not match spec-state.v1.",
    );
  }
  return checked.data;
}

export async function runValidateSpecJson(
  workspaceRoot: string,
  feature?: string,
  options?: ValidateSpecOptions,
): Promise<SpecStateV1> {
  const safeFeature = resolveSafeFeature(workspaceRoot, feature);
  const scriptPath = resolveValidatorScript(workspaceRoot, options?.scriptPath);
  const pythonBin = resolvePythonBinary();
  const requestedTimeout = options?.timeoutMs ?? MAX_TIMEOUT_MS;
  const timeout = Math.max(1, Math.min(requestedTimeout, MAX_TIMEOUT_MS));
  const specDir = path.posix.join("specs", safeFeature);

  return new Promise<SpecStateV1>((resolve, reject) => {
    execFile(
      pythonBin,
      [scriptPath, "--json", specDir],
      {
        cwd: workspaceRoot,
        env: buildValidatorEnv(),
        shell: false,
        timeout,
        maxBuffer: MAX_BUFFER_BYTES,
        windowsHide: true,
      },
      (err, stdout, stderr) => {
        const outText = stdout ?? "";
        const errText = stderr ?? "";
        if (err) {
          const execErr = err as NodeJS.ErrnoException & {
            killed?: boolean;
            signal?: string | null;
          };
          if (execErr.killed || execErr.signal === "SIGTERM" || execErr.code === "ETIMEDOUT") {
            reject(
              new SpecBoardError(
                "VALIDATOR_TIMEOUT",
                `Spec validator exceeded timeout (${timeout} ms).`,
              ),
            );
            return;
          }
          if (execErr.code === "ENOENT") {
            reject(
              new SpecBoardError(
                "VALIDATOR_NOT_FOUND",
                "Python interpreter or validator script could not be executed.",
              ),
            );
            return;
          }
          if (outText.trim()) {
            try {
              resolve(parseAndValidateOutput(outText));
              return;
            } catch (parseErr) {
              if (isUnsupportedValidatorOutput(outText, errText)) {
                reject(unsupportedValidatorError(workspaceRoot, scriptPath));
                return;
              }
              reject(parseErr);
              return;
            }
          }
          if (isUnsupportedValidatorOutput(outText, errText)) {
            reject(unsupportedValidatorError(workspaceRoot, scriptPath));
            return;
          }
          reject(
            new SpecBoardError(
              "VALIDATOR_INVALID_OUTPUT",
              "Spec validator exited with an error without valid JSON output.",
            ),
          );
          return;
        }

        try {
          resolve(parseAndValidateOutput(outText));
        } catch (parseErr) {
          if (isUnsupportedValidatorOutput(outText, errText)) {
            reject(unsupportedValidatorError(workspaceRoot, scriptPath));
            return;
          }
          reject(parseErr);
        }
      },
    );
  });
}
