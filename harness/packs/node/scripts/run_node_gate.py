"""Multi-lockfile Node.js gate runner with prefer-binary discovery (stdlib-only)."""

from __future__ import annotations

import argparse
import json
import os
import shutil

# Bandit B404: executes allowlisted package managers or validated local/PATH binaries (no shell).
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal, cast

PackageManager = Literal["pnpm", "yarn", "bun", "npm"]
GateName = Literal["lint", "typecheck", "test", "audit", "dead-code"]
CommandRunner = Callable[[Sequence[str], Path, int], int]
WhichFn = Callable[[str], str | None]

MAX_PACKAGE_JSON_BYTES = 1_000_000

GATE_TIMEOUTS: dict[GateName, int] = {
    "lint": 300,
    "typecheck": 300,
    "test": 900,
    "audit": 300,
    "dead-code": 300,
}

LOCKFILE_ORDER: tuple[tuple[str, PackageManager], ...] = (
    ("pnpm-lock.yaml", "pnpm"),
    ("yarn.lock", "yarn"),
    ("bun.lock", "bun"),
    ("bun.lockb", "bun"),
    ("package-lock.json", "npm"),
)


def detect_package_manager(root: Path) -> PackageManager:
    """Detect the Node.js package manager from lockfiles in `root`."""
    for filename, manager in LOCKFILE_ORDER:
        if (root / filename).is_file():
            return manager
    return "npm"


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


def load_package_scripts(root: Path) -> dict[str, str] | None:
    """Load `scripts` from `root/package.json` with symlink, root-containment, and size guards."""
    resolved_root = root.resolve()
    pkg_path = root / "package.json"
    if pkg_path.is_symlink():
        raise ValueError("package.json cannot be a symlink")
    if not pkg_path.is_file():
        return None
    resolved = pkg_path.resolve()
    if not resolved.is_relative_to(resolved_root):
        raise ValueError("package.json resolves outside project root")
    if pkg_path.stat().st_size > MAX_PACKAGE_JSON_BYTES:
        raise ValueError(f"package.json exceeds maximum size of {MAX_PACKAGE_JSON_BYTES} bytes")

    raw = json.loads(pkg_path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("package.json must contain a JSON object")
    pkg = cast(dict[str, object], raw)
    scripts_obj = pkg.get("scripts")
    if scripts_obj is None:
        return {}
    if not isinstance(scripts_obj, dict):
        raise ValueError("package.json `scripts` must be a JSON object")
    scripts = cast(dict[object, object], scripts_obj)
    return {
        key: value
        for key, value in scripts.items()
        if isinstance(key, str) and isinstance(value, str) and value.strip()
    }


def build_command(manager: PackageManager, gate: GateName) -> list[str]:
    """Build the argv list for `gate` under `manager`."""
    if gate == "audit":
        if manager == "yarn":
            return ["yarn", "audit", "--level", "high"]
        if manager == "bun":
            return []
        return [manager, "audit", "--audit-level=high"]
    return [manager, "run", gate]


def _default_runner(argv: Sequence[str], cwd: Path, timeout: int) -> int:
    try:
        # Bandit B603: argv uses allowlisted managers or validated binary paths; shell=False.
        completed = subprocess.run(  # nosec B603
            list(argv),
            cwd=cwd,
            shell=False,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        print(f"[node-gate] ERROR: executable '{argv[0]}' not found in PATH", file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired:
        print(f"[node-gate] ERROR: command timed out after {timeout}s", file=sys.stderr)
        return 124
    return int(completed.returncode)


def run_gate(
    gate: GateName,
    root: Path,
    *,
    runner: CommandRunner | None = None,
    which: WhichFn | None = None,
) -> int:
    """Execute a Node.js gate with binary preference, lockfile fallback, and safe skip."""
    resolved_root = root.resolve()
    manager = detect_package_manager(resolved_root)
    exec_fn = _default_runner if runner is None else runner

    if gate == "audit":
        if manager == "bun":
            print("[node-gate] SKIP: bun does not provide a native 'audit' subcommand")
            return 0
        argv = build_command(manager, gate)
        return exec_fn(argv, resolved_root, GATE_TIMEOUTS[gate])

    try:
        scripts = load_package_scripts(resolved_root)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"[node-gate] ERROR: cannot read package.json ({exc})", file=sys.stderr)
        return 1

    if scripts is None:
        print("[node-gate] SKIP: package.json not found")
        return 0

    if gate == "dead-code":
        knip_bin = resolve_node_binary("knip", resolved_root, which=which)
        if knip_bin is None:
            print("[node-gate] SKIP: knip not found in node_modules/.bin or PATH")
            return 0
        return exec_fn([knip_bin], resolved_root, GATE_TIMEOUTS[gate])

    if gate == "lint":
        biome_bin = resolve_node_binary("biome", resolved_root, which=which)
        if biome_bin is not None:
            return exec_fn([biome_bin, "check", "."], resolved_root, GATE_TIMEOUTS[gate])
        oxlint_bin = resolve_node_binary("oxlint", resolved_root, which=which)
        if oxlint_bin is not None:
            return exec_fn([oxlint_bin, "."], resolved_root, GATE_TIMEOUTS[gate])
        if "lint" in scripts:
            return exec_fn(build_command(manager, gate), resolved_root, GATE_TIMEOUTS[gate])
        print(
            "[node-gate] SKIP: script 'lint' not declared in package.json (biome/oxlint not found)"
        )
        return 0

    if gate not in scripts:
        print(f"[node-gate] SKIP: script '{gate}' not declared in package.json")
        return 0

    argv = build_command(manager, gate)
    return exec_fn(argv, resolved_root, GATE_TIMEOUTS[gate])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a Node.js pack gate via detected lockfile.")
    parser.add_argument("gate", choices=("lint", "typecheck", "test", "audit", "dead-code"))
    parser.add_argument("--root", type=Path, default=None, help="Project root directory.")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    runner: CommandRunner | None = None,
    which: WhichFn | None = None,
) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2

    root = Path.cwd() if args.root is None else Path(args.root)
    gate = cast(GateName, args.gate)
    return run_gate(gate, root, runner=runner, which=which)


if __name__ == "__main__":
    sys.exit(main())
