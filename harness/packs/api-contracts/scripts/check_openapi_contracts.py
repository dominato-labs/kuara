"""Hybrid api-contracts OpenAPI gate: prefer vacuum/oasdiff, fallback stdlib-only.

Checks:
  1. Optional PATH binaries:
     - `vacuum lint <spec>` when `vacuum` is installed in PATH (`shell=False`, `timeout=60`).
     - `oasdiff breaking <base> <spec>` when `oasdiff` is installed in PATH AND a base spec
       is provided (`--base <path>` or sibling `<stem>.base.<ext>`). When no base spec exists,
       emits an informative notice and skips only the breaking-diff step.
  2. Always-active stdlib-only OpenAPI structural validator:
     - JSON specs: valid JSON object with root keys `openapi` or `swagger`, `info`, and `paths`.
     - YAML specs: linear indentation check (no tabs, valid root keys) with root keys
       `openapi:` or `swagger:`, `info:`, and `paths:`.

Usage:
  python harness/packs/api-contracts/scripts/check_openapi_contracts.py \
      [--root PATH] [--base PATH] [PATH ...]

Exit code: 0 when clean, 1 on violations or tool failures, 2 on CLI usage errors.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil

# Bandit B404: executes optional PATH binaries (vacuum/oasdiff) with explicit argv and shell=False.
import subprocess  # nosec B404
import sys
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


EXTERNAL_TOOL_TIMEOUT = 60
OPENAPI_SUFFIXES = frozenset({".yml", ".yaml", ".json"})
YAML_SUFFIXES = frozenset({".yml", ".yaml"})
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

_YAML_KEY_RE = re.compile(
    r"""^(?:(?P<qkey>"[^"]+"|'[^']+')\s*:\s*(?P<qval>.*)|(?P<key>[A-Za-z0-9_.*-]+)\s*:(?:\s*(?P<val>.*)))$"""
)
_BLOCK_SCALAR_RE = re.compile(r"^[|>](?:[+-][1-9]?|[1-9][+-]?)?$")


@dataclass(frozen=True, slots=True)
class Finding:
    """Single static or external OpenAPI finding."""

    path: str
    line: int
    rule: str
    message: str

    def format(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Result from running an optional native OpenAPI binary."""

    tool: str
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    error: str | None = None


def resolve_native_binary(
    name: str,
    *,
    which: WhichFn | None = None,
) -> str | None:
    """Resolve an external native binary strictly via `which` (never node_modules)."""
    which_fn = shutil.which if which is None else which
    return which_fn(name)


def run_tool(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Execute an external tool with explicit argv, shell=False, and bounded timeout."""
    # Bandit B603: argv uses which-resolved binary paths and validated spec paths; shell=False.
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


def _is_base_spec_name(path: Path) -> bool:
    return path.stem.endswith(".base")


def _is_openapi_spec(rel_path: Path) -> bool:
    suffix = rel_path.suffix.lower()
    if suffix not in OPENAPI_SUFFIXES or _is_base_spec_name(rel_path):
        return False
    if rel_path.name.lower().startswith("openapi"):
        return True
    return suffix in YAML_SUFFIXES and bool(rel_path.parts) and rel_path.parts[0] == "contracts"


def _resolve_contained(candidate: Path, resolved_root: Path) -> Path | None:
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_relative_to(resolved_root):
        return None
    return resolved


def _resolve_sibling_base(spec_path: Path, resolved_root: Path) -> Path | None:
    candidate = spec_path.with_name(f"{spec_path.stem}.base{spec_path.suffix}")
    if not (candidate.exists() or candidate.is_symlink()):
        return None
    resolved = _resolve_contained(candidate, resolved_root)
    if resolved is None or not resolved.is_file():
        return None
    return resolved


def discover_specs(
    root: Path,
    explicit_paths: Sequence[str] = (),
    *,
    base_path: Path | None = None,
) -> list[tuple[Path, Path | None]]:
    """Discover OpenAPI specs under `root` paired with optional base specs.

    Excludes `*.base.*` from primary targets, ignores `.git`/`.venv`/`node_modules`,
    and ignores symlinks escaping `root.resolve()`.
    """
    resolved_root = root.resolve()
    resolved_explicit_base: Path | None = None
    if base_path is not None:
        raw_base = base_path if base_path.is_absolute() else (resolved_root / base_path)
        resolved_explicit_base = _resolve_contained(raw_base, resolved_root)
        if resolved_explicit_base is None or not resolved_explicit_base.is_file():
            raise ValueError(f"base spec not found or escapes root: {base_path}")

    collected: list[Path] = []
    if explicit_paths:
        for raw in explicit_paths:
            candidate = Path(raw)
            if not candidate.is_absolute():
                candidate = resolved_root / candidate
            resolved = _resolve_contained(candidate, resolved_root)
            if resolved is None:
                raise ValueError(f"path not found or escapes root: {raw}")
            if resolved.is_file():
                if (
                    resolved.suffix.lower() in OPENAPI_SUFFIXES
                    and not _is_base_spec_name(resolved)
                    and resolved != resolved_explicit_base
                ):
                    collected.append(resolved)
            elif resolved.is_dir():
                for dirpath, dirnames, filenames in os.walk(resolved):
                    current = Path(dirpath)
                    dirnames[:] = sorted(
                        d
                        for d in dirnames
                        if d not in IGNORE_DIRS
                        and _resolve_contained(current / d, resolved_root) is not None
                    )
                    for name in sorted(filenames):
                        file_path = current / name
                        resolved_file = _resolve_contained(file_path, resolved_root)
                        if resolved_file is None or not resolved_file.is_file():
                            continue
                        rel = resolved_file.relative_to(resolved_root)
                        if _is_openapi_spec(rel) and resolved_file != resolved_explicit_base:
                            collected.append(resolved_file)
    else:
        for dirpath, dirnames, filenames in os.walk(resolved_root):
            current = Path(dirpath)
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d not in IGNORE_DIRS
                and _resolve_contained(current / d, resolved_root) is not None
            )
            for name in sorted(filenames):
                file_path = current / name
                resolved_file = _resolve_contained(file_path, resolved_root)
                if resolved_file is None or not resolved_file.is_file():
                    continue
                rel = resolved_file.relative_to(resolved_root)
                if _is_openapi_spec(rel) and resolved_file != resolved_explicit_base:
                    collected.append(resolved_file)

    unique_specs = sorted(dict.fromkeys(collected), key=lambda p: p.as_posix())
    pairs: list[tuple[Path, Path | None]] = []
    for spec_path in unique_specs:
        if resolved_explicit_base is not None:
            pair_base: Path | None = (
                resolved_explicit_base if resolved_explicit_base != spec_path else None
            )
        else:
            pair_base = _resolve_sibling_base(spec_path, resolved_root)
        pairs.append((spec_path, pair_base))
    return pairs


def _find_json_key_line(text: str, key: str) -> int:
    match = re.search(rf'"{re.escape(key)}"\s*:', text)
    if match is None:
        return 1
    return text[: match.start()].count("\n") + 1


def _strip_yaml_inline_comment(value: str) -> str:
    in_quote: str | None = None
    for idx, ch in enumerate(value):
        if in_quote is not None:
            if ch == "\\" and in_quote == '"':
                continue
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ('"', "'"):
            in_quote = ch
        elif ch == "#" and (idx == 0 or value[idx - 1].isspace()):
            return value[:idx].strip()
    return value.strip()


def validate_json_spec(text: str, rel_path: str) -> list[Finding]:
    """Validate OpenAPI JSON structure (stdlib-only)."""
    try:
        parsed = cast(object, json.loads(text))
    except json.JSONDecodeError as exc:
        return [
            Finding(
                rel_path,
                max(1, exc.lineno),
                "openapi-json-syntax",
                f"invalid JSON: {exc.msg}",
            )
        ]

    if not isinstance(parsed, dict):
        return [Finding(rel_path, 1, "openapi-schema", "OpenAPI root must be a JSON object")]

    data = cast(dict[str, object], parsed)
    findings: list[Finding] = []

    version_key = "openapi" if "openapi" in data else ("swagger" if "swagger" in data else None)
    if version_key is None:
        findings.append(
            Finding(
                rel_path,
                1,
                "openapi-version",
                "missing required root key `openapi` or `swagger`",
            )
        )
    else:
        version_val = data[version_key]
        if not isinstance(version_val, str) or not version_val.strip():
            findings.append(
                Finding(
                    rel_path,
                    _find_json_key_line(text, version_key),
                    "openapi-version",
                    f"`{version_key}` must be a non-empty version string",
                )
            )

    if "info" not in data:
        findings.append(Finding(rel_path, 1, "openapi-info", "missing required root key `info`"))
    elif not isinstance(data["info"], dict):
        findings.append(
            Finding(
                rel_path,
                _find_json_key_line(text, "info"),
                "openapi-info",
                "`info` must be a JSON object",
            )
        )

    if "paths" not in data:
        findings.append(Finding(rel_path, 1, "openapi-paths", "missing required root key `paths`"))
    elif not isinstance(data["paths"], dict):
        findings.append(
            Finding(
                rel_path,
                _find_json_key_line(text, "paths"),
                "openapi-paths",
                "`paths` must be a JSON object",
            )
        )

    return findings


def validate_yaml_spec(text: str, rel_path: str) -> list[Finding]:
    """Validate linear OpenAPI YAML structure (stdlib-only)."""
    findings: list[Finding] = []
    root_keys: dict[str, tuple[int, str]] = {}
    has_content = False
    block_scalar_indent: int | None = None

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        ws_len = len(raw_line) - len(raw_line.lstrip(" \t"))
        prefix = raw_line[:ws_len]
        if "\t" in prefix:
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "openapi-yaml-syntax",
                    "tabs are not allowed in YAML indentation",
                )
            )
            continue

        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if block_scalar_indent is not None:
            if ws_len > block_scalar_indent:
                continue
            block_scalar_indent = None

        if ws_len == 0 and stripped in ("---", "..."):
            continue

        has_content = True
        if ws_len != 0:
            continue

        if stripped.startswith("- ") or stripped == "-":
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "openapi-yaml-syntax",
                    "OpenAPI root must be a YAML mapping, not a sequence",
                )
            )
            continue

        match = _YAML_KEY_RE.fullmatch(stripped)
        if match is None:
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "openapi-yaml-syntax",
                    "invalid root-level YAML mapping entry",
                )
            )
            continue

        raw_key = match.group("qkey") or match.group("key")
        key = raw_key[1:-1] if raw_key[:1] in ('"', "'") else raw_key
        raw_val = match.group("qval") if match.group("qkey") is not None else match.group("val")
        clean_val = _strip_yaml_inline_comment(raw_val or "")
        if _BLOCK_SCALAR_RE.fullmatch(clean_val):
            block_scalar_indent = 0
        root_keys.setdefault(key, (lineno, clean_val))

    if not has_content and not findings:
        return [Finding(rel_path, 1, "openapi-yaml-syntax", "empty OpenAPI YAML document")]

    if "openapi" not in root_keys and "swagger" not in root_keys:
        findings.append(
            Finding(
                rel_path,
                1,
                "openapi-version",
                "missing required root key `openapi` or `swagger`",
            )
        )
    if "info" not in root_keys:
        findings.append(Finding(rel_path, 1, "openapi-info", "missing required root key `info`"))
    if "paths" not in root_keys:
        findings.append(Finding(rel_path, 1, "openapi-paths", "missing required root key `paths`"))

    return findings


def validate_spec_file(spec_path: Path, resolved_root: Path) -> list[Finding]:
    """Run stdlib-only validation on a single OpenAPI JSON or YAML file."""
    rel_path = spec_path.relative_to(resolved_root).as_posix()
    try:
        text = spec_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return [Finding(rel_path, 1, "openapi-read", f"cannot read file ({type(exc).__name__})")]

    if spec_path.suffix.lower() == ".json":
        return validate_json_spec(text, rel_path)
    return validate_yaml_spec(text, rel_path)


def _execute_binary(
    tool: str,
    argv: Sequence[str],
    *,
    cwd: Path,
    runner: ToolRunner,
    timeout: int = EXTERNAL_TOOL_TIMEOUT,
) -> ToolResult:
    try:
        completed = runner(argv, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        return ToolResult(
            tool=tool,
            returncode=1,
            stdout="",
            stderr="",
            timed_out=True,
            error=f"{tool} timed out after {timeout}s",
        )
    except OSError as exc:
        return ToolResult(
            tool=tool,
            returncode=1,
            stdout="",
            stderr="",
            timed_out=False,
            error=f"{tool} failed to execute ({type(exc).__name__}: {exc})",
        )
    return ToolResult(
        tool=tool,
        returncode=int(completed.returncode),
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def _format_external_failures(results: Sequence[ToolResult]) -> list[str]:
    failures: list[str] = []
    for res in results:
        if res.error is not None:
            failures.append(f"[openapi-lint] ERROR: {res.error}")
        elif res.returncode != 0:
            lines = [
                line.strip() for line in f"{res.stdout}\n{res.stderr}".splitlines() if line.strip()
            ]
            if lines:
                failures.extend(f"[{res.tool}] {line}" for line in lines)
            else:
                failures.append(f"[{res.tool}] exited with code {res.returncode}")
    return failures


def main(
    argv: Sequence[str] | None = None,
    *,
    which: WhichFn | None = None,
    runner: ToolRunner | None = None,
) -> int:
    """CLI entrypoint for `check_openapi_contracts.py`."""
    parser = argparse.ArgumentParser(
        description=(
            "Validate OpenAPI specs via vacuum/oasdiff when available, with stdlib fallback."
        )
    )
    parser.add_argument("paths", nargs="*", help="Optional spec files or directories to check.")
    parser.add_argument("--root", type=Path, default=None, help="Repository root directory.")
    parser.add_argument(
        "--base",
        type=Path,
        default=None,
        help="Optional base OpenAPI spec path for `oasdiff breaking`.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    resolved_root = (args.root or Path.cwd()).resolve()
    try:
        spec_pairs = discover_specs(resolved_root, args.paths, base_path=args.base)
    except ValueError as exc:
        print(f"[openapi-lint] ERROR: {exc}", file=sys.stderr)
        return 1

    if not spec_pairs:
        print("[openapi-lint] INFO: no OpenAPI specs found; skipping")
        return 0

    vacuum_bin = resolve_native_binary("vacuum", which=which)
    oasdiff_bin = resolve_native_binary("oasdiff", which=which)
    exec_fn = run_tool if runner is None else runner

    findings: list[Finding] = []
    tool_results: list[ToolResult] = []
    skipped_oasdiff_specs: list[str] = []

    for spec_path, base_spec in spec_pairs:
        rel_path = spec_path.relative_to(resolved_root).as_posix()
        findings.extend(validate_spec_file(spec_path, resolved_root))

        if vacuum_bin is not None:
            tool_results.append(
                _execute_binary(
                    "vacuum",
                    [vacuum_bin, "lint", str(spec_path)],
                    cwd=resolved_root,
                    runner=exec_fn,
                )
            )

        if oasdiff_bin is not None:
            if base_spec is not None:
                tool_results.append(
                    _execute_binary(
                        "oasdiff",
                        [oasdiff_bin, "breaking", str(base_spec), str(spec_path)],
                        cwd=resolved_root,
                        runner=exec_fn,
                    )
                )
            else:
                skipped_oasdiff_specs.append(rel_path)

    if vacuum_bin is None and oasdiff_bin is None:
        print("[openapi-lint] INFO: vacuum/oasdiff not found in PATH; running stdlib-only checks")
    elif skipped_oasdiff_specs:
        joined = ", ".join(skipped_oasdiff_specs)
        print(
            f"[openapi-lint] INFO: oasdiff breaking skipped for {joined} "
            "(no base spec found; pass --base or add <stem>.base.<ext>)"
        )

    external_failures = _format_external_failures(tool_results)

    for finding in findings:
        print(finding.format(), file=sys.stderr)

    for failure in external_failures:
        print(failure, file=sys.stderr)

    if findings or external_failures:
        return 1

    print("OPENAPI CONTRACTS CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
