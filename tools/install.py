"""Canonical multi-provider installer wrapper for ai-harness (stdlib only).

Delegates directly to `scripts/harness/init.py` with `--agent antigravity|claude|codex|all|auto`
(preserving `--dialect` as a backwards-compatible alias).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENTS: tuple[str, ...] = ("antigravity", "claude", "codex", "all", "auto")
DIALECTS: tuple[str, ...] = AGENTS
USAGE = (
    "usage: install.py [--agent antigravity|claude|codex|all|auto] "
    "[--dialect antigravity|claude|codex|all|auto] --target PATH "
    "[--profile 1|2|3] [--packs CSV] [--skills CSV] [--exclude-skills CSV] "
    "[--sync-config] [--catalog | --recommend] [--json] [--dry-run] [--force]"
)


class InstallError(ValueError):
    """Raised when provider selection or target validation fails."""


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _validate_target(source: Path, target: Path) -> Path:
    resolved = target.resolve()
    if not resolved.is_dir():
        raise InstallError(f"target `{target}` is not an existing directory")
    source_resolved = source.resolve()
    if resolved == source_resolved or _is_within(resolved, source_resolved):
        raise InstallError("refusing to install onto the source repository (or a folder inside it)")
    gemini = (Path.home() / ".gemini").resolve()
    if resolved == gemini or _is_within(resolved, gemini):
        raise InstallError("refusing to install under `~/.gemini/`")
    claude = (Path.home() / ".claude").resolve()
    if resolved == claude or _is_within(resolved, claude):
        raise InstallError("refusing to install under `~/.claude/`")
    claude_cfg_env = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    if claude_cfg_env:
        claude_cfg = Path(claude_cfg_env).expanduser().resolve()
        if resolved == claude_cfg or _is_within(resolved, claude_cfg):
            raise InstallError("refusing to install under `$CLAUDE_CONFIG_DIR`")
    global_codex = [(Path.home() / ".codex").resolve()]
    codex_home = os.environ.get("CODEX_HOME", "").strip()
    if codex_home:
        global_codex.append(Path(codex_home).expanduser().resolve())
    if any(_is_within(resolved, folder) for folder in global_codex):
        raise InstallError("refusing to install under the global OpenAI Codex configuration")
    return resolved


def _parse_install_args(
    argv: Sequence[str], cwd: Path
) -> tuple[str | None, Path | None, list[str]]:
    agent_value: str | None = None
    dialect_value: str | None = None
    raw_target: str | None = None
    forwarded: list[str] = []
    args = list(argv)
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg in ("--agent", "--dialect"):
            if idx + 1 >= len(args) or args[idx + 1].startswith("--"):
                raise InstallError(f"{arg} needs a value")
            value = args[idx + 1].strip().lower()
            if arg == "--agent":
                agent_value = value
            else:
                dialect_value = value
            idx += 2
            continue
        if arg.startswith("--agent="):
            agent_value = arg.split("=", 1)[1].strip().lower()
            idx += 1
            continue
        if arg.startswith("--dialect="):
            dialect_value = arg.split("=", 1)[1].strip().lower()
            idx += 1
            continue
        if arg == "--target":
            if idx + 1 >= len(args) or args[idx + 1].startswith("--"):
                raise InstallError("--target needs a value")
            raw_target = args[idx + 1]
            idx += 2
            continue
        if arg.startswith("--target="):
            raw_target = arg.split("=", 1)[1]
            idx += 1
            continue
        forwarded.append(arg)
        idx += 1

    if agent_value is not None and dialect_value is not None and agent_value != dialect_value:
        raise InstallError(
            f"conflicting --agent `{agent_value}` and --dialect `{dialect_value}` values"
        )

    selected_agent = agent_value if agent_value is not None else dialect_value
    if selected_agent is not None and selected_agent not in AGENTS:
        supported = ", ".join(AGENTS)
        raise InstallError(f"unsupported dialect/agent `{selected_agent}` (expected: {supported})")

    target_path: Path | None = None
    if raw_target is not None:
        if not raw_target.strip():
            raise InstallError("--target needs a non-empty path")
        candidate = Path(raw_target)
        target_path = candidate if candidate.is_absolute() else cwd / candidate
    elif "--catalog" not in forwarded:
        raise InstallError("--target is required unless --catalog is specified")

    return selected_agent, target_path, forwarded


def _run_init(forwarded: Sequence[str], source: Path, cwd: Path) -> int:
    harness_dir = str((source / "scripts" / "harness").resolve())
    if harness_dir not in sys.path:
        sys.path.insert(0, harness_dir)
    import init

    return init.main(forwarded, source=source, cwd=cwd)


def main(
    argv: Sequence[str] | None = None,
    source: Path = REPO_ROOT,
    cwd: Path | None = None,
) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    effective_cwd = Path.cwd() if cwd is None else cwd
    try:
        selected_agent, target_path, forwarded = _parse_install_args(args, effective_cwd)
        if target_path is not None:
            resolved_target = _validate_target(source, target_path)
            forwarded = ["--target", str(resolved_target), *forwarded]
        is_query = "--catalog" in forwarded or "--recommend" in forwarded
        if selected_agent is not None and not is_query:
            forwarded = ["--agent", selected_agent, *forwarded]
        return _run_init(forwarded, source, effective_cwd)
    except (InstallError, OSError) as exc:
        print(f"HARNESS INSTALL FAILED: {exc}", file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
