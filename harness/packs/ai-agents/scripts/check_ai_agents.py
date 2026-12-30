"""Hybrid ai-agents sanity gate: prefer local promptfoo, fallback stdlib-only.

Checks:
  1. Optional local/PATH `promptfoo` binary (anti-symlink validated against project root)
     when `promptfooconfig.{yaml,yml,json,js,mjs,cjs}` exists in the project root:
     executes `[promptfoo_bin, "eval", "--no-progress-bar", "-c", str(config_file)]`
     with `shell=False` and `timeout=240`. Never runs `npx` or auto-installers.
  2. Always-active stdlib-only static analyzer over `tools*.json`, `*.tools.json`,
     and `*.agent.json` (ignoring `.git`, `.venv`, `node_modules`, and escaping symlinks):
     - Strict RFC 8259 JSON parsing
     - Required schema fields (`name`, `description`, and `parameters` or `inputSchema` object)
     - Prohibited command/supply-chain patterns and literal credential detection

Usage:
  python harness/packs/ai-agents/scripts/check_ai_agents.py [--root PATH] [PATH ...]

Exit code: 0 when clean, 1 on violations or tool failures, 2 on CLI/IO errors.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil

# Bandit B404: executes validated local/PATH promptfoo binary with explicit argv and shell=False.
import subprocess  # nosec B404
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

WhichFn = Callable[[str], str | None]


class ToolRunner(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


PROMPTFOO_TIMEOUT = 240
PROMPTFOO_CONFIG_NAMES = (
    "promptfooconfig.yaml",
    "promptfooconfig.yml",
    "promptfooconfig.json",
    "promptfooconfig.js",
    "promptfooconfig.mjs",
    "promptfooconfig.cjs",
)
IGNORE_DIRS = frozenset(
    {
        ".git",
        ".harness",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "venv",
    }
)

# Built dynamically so static scanners do not report self-matches on this file.
_NPX_YES_RE = re.compile(r"\bnpx\s+" + r"-y\b", re.IGNORECASE)
_LATEST_TAG_RE = re.compile(r"@" + r"latest\b", re.IGNORECASE)
_SHELL_TRUE_RE = re.compile(r"\bshell\s*" + r"=\s*True\b", re.IGNORECASE)

_SECRET_PREFIX_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:AK" + r"IA|AS" + r"IA)[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN " + r"(?:[A-Z]+ )*PRIVATE KEY-----"),
    re.compile(r"\b(?:gh" + r"[pousr]_[A-Za-z0-9]{20,}|github_" + r"pat_\w{20,})\b"),
    re.compile(
        r"\b(?:(?<![A-Za-z0-9_-])sk" + r"-(?:ant-)?" + r"[A-Za-z0-9_-]{20,}"
        r"|(?<![A-Za-z0-9_-])xox" + r"[baprs]-[A-Za-z0-9-]{10,})\b"
    ),
    re.compile(r"\bAI" + r"za[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bgl" + r"pat-[A-Za-z0-9_-]{16,}\b"),
    re.compile(
        r"(?<![\w-])(?i:bear" + r"er)[ \t]+(?=[A-Za-z0-9._~+/=-]*\d)[A-Za-z0-9._~+/=-]{16,}"
    ),
)

_SENSITIVE_JSON_FIELD_RE = re.compile(
    r'"(?P<key>[A-Za-z0-9_.-]*?(?:passw'
    + r"or?d|api_?key|secret(?:_?key)?|access_?token|refresh_?token|client_?secret)"
    + r')"'
    + r'\s*:\s*"(?P<val>[^"\s]{12,})"',
    re.IGNORECASE,
)
_SAFE_JSON_PLACEHOLDER_RE = re.compile(
    r"^(?:\$\{[^}]+\}|\{\{[^}]+\}\}|<[^>]+>|\$[A-Z_][A-Z0-9_]*|"
    r"(?-i:[A-Z][A-Z0-9]*_[A-Z0-9_]+)|"
    r"(?i:(?:placeholder|changeme|redacted|example|sample|dummy|fake|mock|test)[-_a-z0-9]*)|"
    r"\*{3,})$"
)


@dataclass(frozen=True, slots=True)
class Finding:
    """Single static or schema finding."""

    path: str
    line: int
    rule: str
    message: str

    def format(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


def resolve_node_binary(
    name: str,
    root: Path,
    *,
    which: WhichFn | None = None,
    is_windows: bool | None = None,
) -> str | None:
    """Resolve a Node CLI from `<root>/node_modules/.bin/` (confined to root) or `which(name)`."""
    resolved_root = root.resolve()
    win = (os.name == "nt") if is_windows is None else is_windows
    candidates = (f"{name}.cmd", f"{name}.exe", name) if win else (name,)
    bin_dir = resolved_root / "node_modules" / ".bin"

    for candidate_name in candidates:
        candidate = bin_dir / candidate_name
        if not (candidate.exists() or candidate.is_symlink()):
            continue
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_file() and resolved.is_relative_to(resolved_root):
            return str(resolved)

    which_fn = shutil.which if which is None else which
    return which_fn(name)


def run_tool(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Execute an external tool with explicit argv, shell=False, and bounded timeout."""
    # Bandit B603: argv uses validated local/PATH binary paths and explicit args, shell=False.
    return subprocess.run(  # nosec B603
        list(argv),
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        timeout=timeout,
        check=False,
    )


def find_promptfoo_config(root: Path) -> Path | None:
    """Return a validated `promptfooconfig.*` inside `root`, rejecting escaping symlinks."""
    resolved_root = root.resolve()
    for name in PROMPTFOO_CONFIG_NAMES:
        candidate = resolved_root / name
        if not (candidate.exists() or candidate.is_symlink()):
            continue
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_file() and resolved.is_relative_to(resolved_root):
            return resolved
    return None


def _is_target_json(path: Path) -> bool:
    name = path.name
    return (
        fnmatch.fnmatchcase(name, "tools*.json")
        or fnmatch.fnmatchcase(name, "*.tools.json")
        or fnmatch.fnmatchcase(name, "*.agent.json")
    )


def _safe_file_inside_root(candidate: Path, resolved_root: Path) -> Path | None:
    if not (candidate.exists() or candidate.is_symlink()):
        return None
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None
    if resolved.is_file() and resolved.is_relative_to(resolved_root):
        return candidate
    return None


def collect_target_files(root: Path, explicit_paths: Sequence[str] = ()) -> list[Path]:
    """Collect `tools*.json`, `*.tools.json`, and `*.agent.json` confined to `root`."""
    resolved_root = root.resolve()
    collected: list[Path] = []
    seen: set[Path] = set()

    def _add_if_target(candidate: Path) -> None:
        safe = _safe_file_inside_root(candidate, resolved_root)
        if safe is None or not _is_target_json(safe):
            return
        resolved = safe.resolve()
        if resolved not in seen:
            seen.add(resolved)
            collected.append(safe)

    if explicit_paths:
        for raw in explicit_paths:
            candidate = Path(raw)
            if not candidate.is_absolute():
                candidate = resolved_root / candidate
            try:
                resolved = candidate.resolve(strict=True)
            except OSError as exc:
                raise ValueError(f"cannot resolve path: {raw}") from exc
            if not resolved.is_relative_to(resolved_root):
                raise ValueError(f"path escapes root: {raw}")
            if resolved.is_file():
                _add_if_target(candidate)
            elif resolved.is_dir():
                for dirpath, dirnames, filenames in os.walk(resolved):
                    dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
                    base = Path(dirpath)
                    for fname in sorted(filenames):
                        _add_if_target(base / fname)
        return sorted(collected)

    for dirpath, dirnames, filenames in os.walk(resolved_root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
        base = Path(dirpath)
        for fname in sorted(filenames):
            _add_if_target(base / fname)

    return sorted(collected)


def _reject_json_constant(token: str) -> object:
    raise ValueError(f"non-standard JSON constant {token!r} is not allowed")


def _find_key_line(text: str, key: str, default: int = 1) -> int:
    pattern = re.compile(rf'"{re.escape(key)}"\s*:')
    for lineno, line in enumerate(text.splitlines(), start=1):
        if pattern.search(line):
            return lineno
    return default


def _scan_prohibited_lines(text: str, rel_path: str) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if _NPX_YES_RE.search(line):
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "unsafe-npx-yes",
                    "prohibited auto-install command pattern in ai-agents definition",
                )
            )
        if _LATEST_TAG_RE.search(line):
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "unsafe-latest-tag",
                    "prohibited unpinned latest tag in ai-agents definition",
                )
            )
        if _SHELL_TRUE_RE.search(line):
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "unsafe-shell-true",
                    "prohibited shell execution flag in ai-agents definition",
                )
            )

        secret_hit = any(pattern.search(line) for pattern in _SECRET_PREFIX_PATTERNS)
        if not secret_hit:
            for match in _SENSITIVE_JSON_FIELD_RE.finditer(line):
                val = match.group("val")
                if not _SAFE_JSON_PLACEHOLDER_RE.match(val):
                    secret_hit = True
                    break
        if secret_hit:
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "literal-secret",
                    "literal credential detected; use environment variable references instead",
                )
            )
    return findings


def _validate_definition(
    entry: dict[str, object],
    rel_path: str,
    text: str,
    *,
    require_schema: bool,
) -> list[Finding]:
    findings: list[Finding] = []
    name_val = entry.get("name")
    if not isinstance(name_val, str) or not name_val.strip():
        findings.append(
            Finding(
                rel_path,
                _find_key_line(text, "name"),
                "schema-missing-name",
                "definition requires a non-empty string `name`",
            )
        )

    desc_val = entry.get("description")
    if not isinstance(desc_val, str) or not desc_val.strip():
        findings.append(
            Finding(
                rel_path,
                _find_key_line(text, "description"),
                "schema-missing-description",
                "definition requires a non-empty string `description`",
            )
        )

    has_params = "parameters" in entry
    has_input_schema = "inputSchema" in entry
    if has_params or has_input_schema:
        for schema_key in ("parameters", "inputSchema"):
            if schema_key in entry and not isinstance(entry[schema_key], dict):
                findings.append(
                    Finding(
                        rel_path,
                        _find_key_line(text, schema_key),
                        "schema-invalid-parameters",
                        f"`{schema_key}` must be a JSON object",
                    )
                )
    elif require_schema:
        findings.append(
            Finding(
                rel_path,
                1,
                "schema-missing-parameters",
                "tool definition requires a `parameters` or `inputSchema` object",
            )
        )

    return findings


def scan_json_artifact(path: Path, resolved_root: Path) -> list[Finding]:
    """Validate strict JSON, schema fields, and prohibited patterns on one artifact."""
    rel_path = path.relative_to(resolved_root).as_posix()
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return [Finding(rel_path, 1, "read-error", f"cannot read file ({type(exc).__name__})")]

    findings = _scan_prohibited_lines(text, rel_path)

    try:
        parsed = cast(object, json.loads(text, parse_constant=_reject_json_constant))
    except json.JSONDecodeError as exc:
        findings.append(Finding(rel_path, max(1, exc.lineno), "invalid-json", exc.msg))
        return sorted(findings, key=lambda item: (item.line, item.rule))
    except ValueError as exc:
        findings.append(Finding(rel_path, 1, "invalid-json", str(exc)))
        return sorted(findings, key=lambda item: (item.line, item.rule))

    is_agent_file = path.name.endswith(".agent.json")

    if isinstance(parsed, list):
        items = cast(list[object], parsed)
        if not items:
            findings.append(
                Finding(rel_path, 1, "schema-empty-list", "tool definition array must not be empty")
            )
        for item in items:
            if not isinstance(item, dict):
                findings.append(
                    Finding(
                        rel_path,
                        1,
                        "schema-invalid-entry",
                        "each item in tool list must be a JSON object",
                    )
                )
                continue
            findings.extend(
                _validate_definition(
                    cast(dict[str, object], item),
                    rel_path,
                    text,
                    require_schema=True,
                )
            )
    elif isinstance(parsed, dict):
        obj = cast(dict[str, object], parsed)
        if "tools" in obj:
            if "name" in obj or "description" in obj:
                findings.extend(_validate_definition(obj, rel_path, text, require_schema=False))
            tools_val = obj["tools"]
            if not isinstance(tools_val, list):
                findings.append(
                    Finding(
                        rel_path,
                        _find_key_line(text, "tools"),
                        "schema-invalid-tools",
                        "`tools` field must be a JSON array",
                    )
                )
            else:
                for item in cast(list[object], tools_val):
                    if not isinstance(item, dict):
                        findings.append(
                            Finding(
                                rel_path,
                                _find_key_line(text, "tools"),
                                "schema-invalid-entry",
                                "each item in `tools` must be a JSON object",
                            )
                        )
                        continue
                    findings.extend(
                        _validate_definition(
                            cast(dict[str, object], item),
                            rel_path,
                            text,
                            require_schema=True,
                        )
                    )
        else:
            findings.extend(
                _validate_definition(
                    obj,
                    rel_path,
                    text,
                    require_schema=not is_agent_file,
                )
            )
    else:
        findings.append(
            Finding(
                rel_path,
                1,
                "schema-invalid-root",
                "JSON root must be an object or an array of tool definitions",
            )
        )

    findings.sort(key=lambda item: (item.line, item.rule))
    return findings


def _run_promptfoo(
    promptfoo_bin: str,
    config_file: Path,
    root: Path,
    runner: ToolRunner,
) -> tuple[bool, list[str]]:
    argv = [promptfoo_bin, "eval", "--no-progress-bar", "-c", str(config_file)]
    try:
        completed = runner(argv, cwd=root, timeout=PROMPTFOO_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, [f"[ai-agents-sanity] ERROR: promptfoo timed out after {PROMPTFOO_TIMEOUT}s"]
    except OSError as exc:
        return False, [f"[ai-agents-sanity] ERROR: promptfoo failed to execute ({exc})"]

    if completed.returncode == 0:
        return True, []

    details = (completed.stdout + "\n" + completed.stderr).strip()
    lines = [f"[ai-agents-sanity] ERROR: promptfoo exited with code {completed.returncode}"]
    if details:
        lines.extend(details.splitlines()[:20])
    return False, lines


def run_checks(
    root: Path,
    explicit_paths: Sequence[str] = (),
    *,
    which: WhichFn | None = None,
    runner: ToolRunner | None = None,
) -> int:
    """Run optional local promptfoo eval and always execute stdlib static checks."""
    import sys

    resolved_root = root.resolve()
    try:
        json_files = collect_target_files(resolved_root, explicit_paths)
    except ValueError as exc:
        print(f"[ai-agents-sanity] ERROR: {exc}", file=sys.stderr)
        return 2

    config_file = find_promptfoo_config(resolved_root)
    if not json_files and config_file is None:
        print("[ai-agents-sanity] SKIP: no ai-agents artifacts found")
        return 0

    exec_fn = run_tool if runner is None else runner
    promptfoo_bin = resolve_node_binary("promptfoo", resolved_root, which=which)
    external_failed = False

    if promptfoo_bin is not None and config_file is not None:
        ok, err_lines = _run_promptfoo(promptfoo_bin, config_file, resolved_root, exec_fn)
        if not ok:
            external_failed = True
            for msg in err_lines:
                print(msg, file=sys.stderr)
    else:
        print(
            "[ai-agents-sanity] INFO: promptfoo skipped "
            "(binary or promptfooconfig.* absent); running stdlib static checks"
        )

    findings: list[Finding] = []
    for path in json_files:
        findings.extend(scan_json_artifact(path, resolved_root))

    for finding in findings:
        print(finding.format())

    if external_failed or findings:
        return 1

    print(f"[ai-agents-sanity] PASSED ({len(json_files)} artifact file(s))")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hybrid ai-agents sanity gate.")
    parser.add_argument("--root", default=".", help="Project root directory (default: .)")
    parser.add_argument("paths", nargs="*", help="Optional files or directories to scan")
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    which: WhichFn | None = None,
    runner: ToolRunner | None = None,
) -> int:
    """CLI entrypoint for `ai-agents-sanity`."""
    args = parse_args(argv)
    return run_checks(Path(args.root), args.paths, which=which, runner=runner)


if __name__ == "__main__":
    raise SystemExit(main())
