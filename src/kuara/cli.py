"""Unified CLI entry point for Kûara (`kuara`, stdlib only)."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from kuara import __version__

USAGE = "usage: kuara [--version | --help] <init | verify | doctor | catalog | recommend> [args...]"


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
        print(f"kuara: {exc}", file=sys.stderr)
        return 1

    _ensure_runtime_path(source_root)
    if command == "init":
        import init

        return init.main(rest, source=source_root, cwd=effective_cwd)
    if command == "catalog":
        import init

        return init.main(["--catalog", *rest], source=source_root, cwd=effective_cwd)
    if command == "recommend":
        import init

        return init.main(["--recommend", *rest], source=source_root, cwd=effective_cwd)
    if command == "verify":
        import verify

        return verify.main(rest, root=effective_cwd)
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
        return doctor.main(rest, root=effective_cwd, config_path=cfg_path)

    print(f"kuara: unknown command `{command}`\n{USAGE}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
