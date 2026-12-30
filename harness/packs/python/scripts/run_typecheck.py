"""Gate: run Python static type checking preferring ty -> basedpyright -> pyright.

Resolves external binaries strictly from PATH via `shutil.which` without triggering automatic
package installation. Execution order under `--checker auto`:
  1. `ty check` when `ty` is available
  2. `basedpyright` when `basedpyright` is available
  3. `uv run pyright` when `uv` is available and `pyproject.toml` or `uv.lock` exists in root,
     otherwise `pyright` directly

Usage:
  python harness/packs/python/scripts/run_typecheck.py [options]
  Options: [--checker auto|ty|basedpyright|pyright] [--root DIR]

Exit code: 0 when clean, 1 on type errors / unavailable checker / timeout / OSError,
2 on invalid CLI arguments or missing root directory. Stdlib only.
"""

from __future__ import annotations

import argparse
import shutil

# Bandit B404: runs configured type checker with fixed argument lists (no shell).
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

TYPECHECK_TIMEOUT = 300
CHECKER_CHOICES = ("auto", "ty", "basedpyright", "pyright")

WhichFn = Callable[[str], str | None]


class ToolRunner(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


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
    timeout: int = TYPECHECK_TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    """Execute an external type checker with an argv list, shell=False, and explicit timeout."""
    # Bandit B603: argv is built from which-resolved binary and fixed flags; shell=False.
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


def _resolve_pyright(root: Path, which_fn: WhichFn) -> tuple[str, list[str]] | None:
    has_uv_project = (root / "pyproject.toml").is_file() or (root / "uv.lock").is_file()
    if has_uv_project:
        uv_bin = resolve_native_binary("uv", which=which_fn)
        if uv_bin is not None:
            return ("pyright", [uv_bin, "run", "pyright"])
    pyright_bin = resolve_native_binary("pyright", which=which_fn)
    if pyright_bin is not None:
        return ("pyright", [pyright_bin])
    return None


def resolve_typechecker_command(
    root: Path,
    *,
    checker: str = "auto",
    which: WhichFn | None = None,
) -> tuple[str, list[str]] | None:
    """Return `(tool_name, argv)` according to `checker` policy, or `None` if unavailable."""
    which_fn = shutil.which if which is None else which

    if checker == "ty":
        ty_bin = resolve_native_binary("ty", which=which_fn)
        return ("ty", [ty_bin, "check"]) if ty_bin is not None else None

    if checker == "basedpyright":
        bp_bin = resolve_native_binary("basedpyright", which=which_fn)
        return ("basedpyright", [bp_bin]) if bp_bin is not None else None

    if checker == "pyright":
        return _resolve_pyright(root, which_fn)

    if checker != "auto":
        raise ValueError(f"unsupported checker: {checker}")

    ty_bin = resolve_native_binary("ty", which=which_fn)
    if ty_bin is not None:
        return ("ty", [ty_bin, "check"])

    bp_bin = resolve_native_binary("basedpyright", which=which_fn)
    if bp_bin is not None:
        return ("basedpyright", [bp_bin])

    return _resolve_pyright(root, which_fn)


def run_typecheck(
    root: Path,
    *,
    checker: str = "auto",
    which: WhichFn | None = None,
    runner: ToolRunner | None = None,
    timeout: int = TYPECHECK_TIMEOUT,
) -> int:
    """Run the resolved Python type checker in `root` and return exit code (0/1)."""
    resolved = resolve_typechecker_command(root, checker=checker, which=which)
    if resolved is None:
        if checker == "auto":
            print(
                "[py-types] ERROR: no Python type checker found in PATH "
                "(tried ty, basedpyright, uv run pyright, pyright)."
            )
        else:
            print(f"[py-types] ERROR: requested type checker '{checker}' is not available.")
        return 1

    tool_name, argv = resolved
    exec_fn = run_tool if runner is None else runner
    try:
        completed = exec_fn(argv, cwd=root, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"[py-types] ERROR: {tool_name} timed out after {timeout}s.")
        return 1
    except OSError as exc:
        print(f"[py-types] ERROR: {tool_name} failed to execute ({type(exc).__name__}: {exc}).")
        return 1

    output = "\n".join(
        part for part in (completed.stdout.strip(), completed.stderr.strip()) if part
    )
    if output:
        print(output)

    if completed.returncode != 0:
        if not output:
            print(f"[py-types] FAILED: {tool_name} exited with code {completed.returncode}.")
        return 1

    if not output:
        print(f"[py-types] OK: {tool_name} passed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Python static type checking (ty -> basedpyright -> pyright)."
    )
    parser.add_argument(
        "--checker",
        choices=CHECKER_CHOICES,
        default="auto",
        help="Type checker to run (default: auto).",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Repository root directory (default: current working directory).",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    which: WhichFn | None = None,
    runner: ToolRunner | None = None,
) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2

    raw_root = getattr(args, "root", None)
    raw_checker = getattr(args, "checker", "auto")
    checker = raw_checker if isinstance(raw_checker, str) else "auto"

    if raw_root is None:
        root = Path.cwd()
    elif isinstance(raw_root, str):
        root = Path(raw_root)
    else:
        return 2

    if not root.exists() or not root.is_dir():
        print(f"[py-types] ERROR: root directory does not exist: {root}")
        return 2

    return run_typecheck(root.resolve(), checker=checker, which=which, runner=runner)


if __name__ == "__main__":
    sys.exit(main())
