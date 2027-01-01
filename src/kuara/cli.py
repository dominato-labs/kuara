"""Unified CLI entry point for Kûara (`kuara`, stdlib only)."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path

from kuara import __version__

USAGE = (
    "usage: kuara [--version | --help] "
    "<init | hook | verify | doctor | catalog | recommend | fleet> [args...]"
)


def resolve_source_root(pkg_dir: Path | None = None) -> Path:
    """Resolve the bundled `_kit/` root (wheel/uvx) or checkout root (editable/dev)."""
    base = (Path(__file__).resolve().parent if pkg_dir is None else pkg_dir).resolve()
    kit_root = base / "_kit"
    if (kit_root / "scripts" / "harness" / "init.py").is_file():
        return kit_root
    if len(base.parents) >= 2:
        checkout_root = base.parents[1]
        if (checkout_root / "scripts" / "harness" / "init.py").is_file():
            return checkout_root
    raise FileNotFoundError(f"could not locate kuara kit assets relative to `{base}`")


def _ensure_runtime_path(source_root: Path) -> None:
    runtime_dir = str((source_root / "scripts" / "harness").resolve())
    if runtime_dir not in sys.path:
        sys.path.insert(0, runtime_dir)


def _parse_hook_event_and_agent(rest: Sequence[str]) -> tuple[str, str]:
    args = list(rest)
    event = args[0] if args else ""
    agent = ""
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if tok == "--agent":
            agent = args[idx + 1] if idx + 1 < len(args) else ""
            break
        if tok.startswith("--agent="):
            agent = tok.split("=", 1)[1]
            break
        idx += 1
    return event, agent


def _fail_closed_hook(event: str, agent: str, reason: str) -> int:
    if event == "pre":
        if agent in ("claude", "codex"):
            sys.stderr.write(reason + "\n")
            return 2
        sys.stdout.write(json.dumps({"decision": "deny", "reason": reason}) + "\n")
        return 0
    sys.stderr.write(reason + "\n")
    return 1


def _run_hook_subcommand(
    rest: Sequence[str],
    *,
    source_root: Path,
    cwd: Path | None = None,
) -> int:
    event, agent = _parse_hook_event_and_agent(rest)
    try:
        import hook

        if cwd is None:
            return hook.main(rest, harness_root=source_root)
        return hook.main(rest, harness_root=source_root, cwd=cwd)
    except BaseException as exc:
        if isinstance(exc, SystemExit):
            raise
        return _fail_closed_hook(
            event,
            agent,
            f"BLOCKED by harness: hook dispatch error ({type(exc).__name__}: {exc}).",
        )


def _run_fleet_subcommand(
    rest: Sequence[str],
    *,
    source_root: Path,
    cwd: Path,
) -> int:
    import fleet

    return fleet.main(rest, source=source_root, cwd=cwd)


def main(argv: Sequence[str] | None = None, *, cwd: Path | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    if args[0] == "--version":
        print(f"kuara {__version__}")
        return 0

    command, rest = args[0], args[1:]
    effective_cwd = Path.cwd() if cwd is None else cwd
    try:
        source_root = resolve_source_root()
    except FileNotFoundError as exc:
        if command == "hook":
            event, agent = _parse_hook_event_and_agent(rest)
            return _fail_closed_hook(event, agent, f"BLOCKED by harness: {exc}")
        print(f"kuara: {exc}", file=sys.stderr)
        return 1

    _ensure_runtime_path(source_root)
    if command == "init":
        import init

        return init.main(rest, source=source_root, cwd=effective_cwd)
    if command == "hook":
        return _run_hook_subcommand(rest, source_root=source_root, cwd=cwd)
    if command == "catalog":
        import init

        return init.main(["--catalog", *rest], source=source_root, cwd=effective_cwd)
    if command == "recommend":
        import init

        return init.main(["--recommend", *rest], source=source_root, cwd=effective_cwd)
    if command == "verify":
        import verify

        return verify.main(rest, root=effective_cwd, harness_root=source_root)
    if command == "doctor":
        import config
        import doctor

        has_root = any(
            item in ("--repo-root", "--config")
            or item.startswith("--repo-root=")
            or item.startswith("--config=")
            for item in rest
        )
        cfg_path = None if has_root else config.resolve_config_path(effective_cwd)
        return doctor.main(rest, root=effective_cwd, config_path=cfg_path, harness_root=source_root)
    if command == "fleet":
        return _run_fleet_subcommand(rest, source_root=source_root, cwd=effective_cwd)

    print(f"kuara: unknown command `{command}`\n{USAGE}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
