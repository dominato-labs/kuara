"""Complementary bi-pbip Best Practice Analyzer gate: TabularEditor3/TabularEditor CLI.

Runs Tabular Editor CLI BPA analysis (`-TMDL -A`) when `TabularEditor3` or
`TabularEditor` is installed in PATH. On environments without .NET / Tabular Editor
(e.g. Linux CI), prints an informative SKIP message and exits 0 while `pbip-sanity`
continues to run cross-platform stdlib-only checks.

Usage:
  python harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py \
      [--root PATH] [--bpa-rules PATH] [PATH ...]

Exit code: 0 when clean or skipped cleanly, 1 on BPA violations or execution/input errors,
2 on CLI usage errors.
"""

from __future__ import annotations

import argparse
import os
import shutil

# Bandit B404: executes optional PATH TabularEditor binaries with explicit argv and shell=False.
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

WhichFn = Callable[[str], str | None]


class ToolRunner(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


EXTERNAL_TOOL_TIMEOUT = 300
TABULAR_EDITOR_CANDIDATES = ("TabularEditor3", "TabularEditor")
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
SKIP_NO_BINARY_MSG = (
    "[pbip-bpa] SKIP: TabularEditor3/TabularEditor not found in PATH (zero-.NET fallback active)"
)


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Result from running TabularEditor on a TMDL model directory."""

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


def resolve_tabular_editor(*, which: WhichFn | None = None) -> str | None:
    """Discover TabularEditor3 first, then TabularEditor, via `which`."""
    for candidate in TABULAR_EDITOR_CANDIDATES:
        resolved = resolve_native_binary(candidate, which=which)
        if resolved is not None:
            return resolved
    return None


def run_tool(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: int = EXTERNAL_TOOL_TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    """Execute TabularEditor with explicit argv, shell=False, and bounded timeout."""
    # Bandit B603: argv uses which-resolved binary and validated model/rule paths; shell=False.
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


def _resolve_contained(candidate: Path, resolved_root: Path) -> Path | None:
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_relative_to(resolved_root):
        return None
    return resolved


def _validate_bpa_rules(bpa_rules: Path, resolved_root: Path) -> Path:
    candidate = bpa_rules if bpa_rules.is_absolute() else (resolved_root / bpa_rules)
    resolved = _resolve_contained(candidate, resolved_root)
    if resolved is None or not resolved.is_file():
        raise ValueError(f"BPA rules file not found or escapes root: {bpa_rules}")
    return resolved


def _dir_has_tmdl(directory: Path, resolved_root: Path) -> bool:
    for dirpath, dirnames, filenames in os.walk(directory):
        current = Path(dirpath)
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in IGNORE_DIRS and _resolve_contained(current / d, resolved_root) is not None
        )
        for name in sorted(filenames):
            if not name.lower().endswith(".tmdl"):
                continue
            resolved_file = _resolve_contained(current / name, resolved_root)
            if resolved_file is not None and resolved_file.is_file():
                return True
    return False


def _collect_model_dirs_under(base_dir: Path, resolved_root: Path, found: list[Path]) -> None:
    for dirpath, dirnames, _filenames in os.walk(base_dir):
        current = Path(dirpath)
        resolved_current = _resolve_contained(current, resolved_root)
        if resolved_current is None:
            dirnames[:] = []
            continue
        if resolved_current.name == "definition" and _dir_has_tmdl(resolved_current, resolved_root):
            found.append(resolved_current)
            dirnames[:] = []
            continue
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in IGNORE_DIRS and _resolve_contained(current / d, resolved_root) is not None
        )


def _definition_ancestor(file_path: Path, resolved_root: Path) -> Path | None:
    current = file_path.parent
    while current.is_relative_to(resolved_root):
        if current.name == "definition":
            return current
        if current == resolved_root:
            break
        current = current.parent
    return None


def discover_model_dirs(
    root: Path,
    explicit_paths: Sequence[str] = (),
) -> list[Path]:
    """Discover TMDL model `definition/` directories contained within `root`."""
    resolved_root = root.resolve()
    found: list[Path] = []

    if explicit_paths:
        for raw in explicit_paths:
            candidate = Path(raw)
            if not candidate.is_absolute():
                candidate = resolved_root / candidate
            resolved = _resolve_contained(candidate, resolved_root)
            if resolved is None:
                raise ValueError(f"path not found or escapes root: {raw}")
            if resolved.is_dir():
                _collect_model_dirs_under(resolved, resolved_root, found)
            elif resolved.is_file() and resolved.suffix.lower() == ".tmdl":
                def_dir = _definition_ancestor(resolved, resolved_root)
                if def_dir is not None and _dir_has_tmdl(def_dir, resolved_root):
                    found.append(def_dir)
    else:
        _collect_model_dirs_under(resolved_root, resolved_root, found)

    return sorted(dict.fromkeys(found), key=lambda p: p.as_posix())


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
            failures.append(f"[pbip-bpa] ERROR: {res.error}")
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
    """CLI entrypoint for `check_tabular_editor.py`."""
    parser = argparse.ArgumentParser(
        description=("Run TabularEditor3/TabularEditor BPA checks on TMDL models when available.")
    )
    parser.add_argument("paths", nargs="*", help="Optional model directories or TMDL files.")
    parser.add_argument("--root", type=Path, default=None, help="Repository root directory.")
    parser.add_argument(
        "--bpa-rules",
        type=Path,
        default=None,
        help="Optional BPA rules file path (must stay inside --root).",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    resolved_root = (args.root or Path.cwd()).resolve()

    resolved_bpa_rules: Path | None = None
    if args.bpa_rules is not None:
        try:
            resolved_bpa_rules = _validate_bpa_rules(args.bpa_rules, resolved_root)
        except ValueError as exc:
            print(f"[pbip-bpa] ERROR: {exc}", file=sys.stderr)
            return 1

    te_bin = resolve_tabular_editor(which=which)
    if te_bin is None:
        print(SKIP_NO_BINARY_MSG)
        return 0

    try:
        model_dirs = discover_model_dirs(resolved_root, args.paths)
    except ValueError as exc:
        print(f"[pbip-bpa] ERROR: {exc}", file=sys.stderr)
        return 1

    if not model_dirs:
        print("[pbip-bpa] SKIP: no TMDL model directory found in scope")
        return 0

    tool_name = Path(te_bin).stem or "TabularEditor"
    exec_fn = run_tool if runner is None else runner
    extra_args = [str(resolved_bpa_rules)] if resolved_bpa_rules is not None else []

    results = [
        _execute_binary(
            tool_name,
            [te_bin, str(model_dir), "-TMDL", "-A", *extra_args],
            cwd=resolved_root,
            runner=exec_fn,
            timeout=EXTERNAL_TOOL_TIMEOUT,
        )
        for model_dir in model_dirs
    ]

    failures = _format_external_failures(results)
    for failure in failures:
        print(failure, file=sys.stderr)

    if failures:
        return 1

    print("PBIP BPA CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
