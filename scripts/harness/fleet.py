"""Multi-repository harness fleet auditing and safe upgrade CLI (stdlib only).

Subcommands:
  status   Inspect repositories (--repos, --manifest, --root) and report mode,
           installed vs kit version, active providers, tamper status and upgrade readiness.
  upgrade  Plan (default --dry-run) or apply (--apply) kit upgrades across managed
           consumer repositories, preserving project-owned files, honoring mode/providers,
           blocking SOURCE_LAYOUT checkouts, and never invoking git.

Exit code: 0 when all targets succeed cleanly, 1 when any input/repo error or
source-blocked upgrade occurs.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, cast

import check_tamper
import config
import dialect
import doctor
import init

SOURCE_ROOT = config.REPO_ROOT
_KIT_VERSION_RE = re.compile(r'^KIT_VERSION\s*=\s*"([^"]+)"', re.MULTILINE)
USAGE = (
    "usage: fleet.py <status | upgrade> "
    "[--repos DIR...] [--manifest PATH] [--root DIR] "
    "[--json] [--dry-run | --apply] [--state-dir DIR]"
)


class FleetError(ValueError):
    """Raised when fleet CLI arguments, manifest or state-dir are invalid."""


@dataclass(frozen=True, slots=True)
class FleetRepoStatus:
    path: str
    mode: Literal["thin-repo", "vendored", "unmanaged", "source", "error"]
    installed_version: str | None
    kit_version: str
    providers: tuple[str, ...]
    tamper_ok: bool | None
    upgrade_status: Literal["up-to-date", "outdated", "unmanaged", "source-blocked", "error"]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class FleetUpgradeEntry:
    path: str
    mode: str
    applied: bool
    planned_actions: dict[str, int]
    skipped_reason: str | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class _ParsedArgs:
    command: Literal["status", "upgrade"]
    repos: tuple[Path, ...]
    manifest: Path | None
    root: Path | None
    as_json: bool
    apply_changes: bool
    state_dir: Path | None


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _resolve_input_path(raw: str, base: Path) -> Path:
    if not raw or "\x00" in raw:
        raise FleetError("path argument must be a non-empty string without null bytes")
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else base / candidate


def _consume_value(args: Sequence[str], index: int, flag: str) -> tuple[str, int]:
    if index + 1 >= len(args) or args[index + 1].startswith("--"):
        raise FleetError(f"{flag} requires a value")
    return args[index + 1], index + 2


def parse_args(argv: Sequence[str], cwd: Path) -> _ParsedArgs:
    args = list(argv)
    if not args:
        raise FleetError("missing subcommand (expected `status` or `upgrade`)")
    command = args[0]
    if command not in ("status", "upgrade"):
        raise FleetError(f"unknown subcommand `{command}` (expected `status` or `upgrade`)")

    repos: list[Path] = []
    manifest: Path | None = None
    root: Path | None = None
    state_dir: Path | None = None
    as_json = False
    dry_run_flag = False
    apply_flag = False

    index = 1
    while index < len(args):
        arg = args[index]
        if arg == "--repos":
            index += 1
            count = 0
            while index < len(args) and not args[index].startswith("--"):
                repos.append(_resolve_input_path(args[index], cwd))
                index += 1
                count += 1
            if count == 0:
                raise FleetError("--repos requires at least one directory path")
            continue
        if arg.startswith("--repos="):
            raw = arg.split("=", 1)[1]
            repos.append(_resolve_input_path(raw, cwd))
            index += 1
            continue
        if arg == "--manifest":
            raw, index = _consume_value(args, index, "--manifest")
            manifest = _resolve_input_path(raw, cwd)
            continue
        if arg.startswith("--manifest="):
            manifest = _resolve_input_path(arg.split("=", 1)[1], cwd)
            index += 1
            continue
        if arg == "--root":
            raw, index = _consume_value(args, index, "--root")
            root = _resolve_input_path(raw, cwd)
            continue
        if arg.startswith("--root="):
            root = _resolve_input_path(arg.split("=", 1)[1], cwd)
            index += 1
            continue
        if arg == "--state-dir":
            raw, index = _consume_value(args, index, "--state-dir")
            state_dir = _resolve_input_path(raw, cwd)
            continue
        if arg.startswith("--state-dir="):
            state_dir = _resolve_input_path(arg.split("=", 1)[1], cwd)
            index += 1
            continue
        if arg == "--json":
            as_json = True
            index += 1
            continue
        if arg == "--dry-run":
            dry_run_flag = True
            index += 1
            continue
        if arg == "--apply":
            apply_flag = True
            index += 1
            continue
        raise FleetError(f"unknown argument `{arg}`")

    if command == "status" and (dry_run_flag or apply_flag):
        raise FleetError("`--dry-run` and `--apply` are only valid with `upgrade`")
    if dry_run_flag and apply_flag:
        raise FleetError("`--dry-run` and `--apply` are mutually exclusive")
    if not repos and manifest is None and root is None:
        raise FleetError(
            "specify at least one repository source (`--repos`, `--manifest`, or `--root`)"
        )

    return _ParsedArgs(
        command=command,
        repos=tuple(repos),
        manifest=manifest,
        root=root,
        as_json=as_json,
        apply_changes=apply_flag,
        state_dir=state_dir,
    )


def _ensure_state_dir(state_dir: Path) -> Path:
    if "\x00" in str(state_dir):
        raise FleetError("state-dir contains invalid null byte")
    if state_dir.is_symlink() or os.path.islink(state_dir):
        raise FleetError(f"state-dir `{state_dir}` is a symlink; refusing to use")
    if state_dir.exists():
        if not state_dir.is_dir():
            raise FleetError(f"state-dir `{state_dir}` exists and is not a directory")
    else:
        state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(state_dir, 0o700)
    return state_dir.resolve()


def _load_manifest(manifest_path: Path) -> list[Path]:
    if manifest_path.is_symlink() or os.path.islink(manifest_path):
        raise FleetError(f"manifest `{manifest_path}` is a symlink; refusing to read")
    if not manifest_path.is_file():
        raise FleetError(f"manifest `{manifest_path}` is missing or not a file")
    try:
        raw_text = manifest_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise FleetError(f"cannot read manifest `{manifest_path}` ({exc})") from exc

    suffix = manifest_path.suffix.lower()
    loaded: object
    if suffix == ".toml":
        try:
            loaded = tomllib.loads(raw_text)
        except tomllib.TOMLDecodeError as exc:
            raise FleetError(f"invalid TOML manifest `{manifest_path}` ({exc})") from exc
    elif suffix == ".json":
        try:
            loaded = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise FleetError(f"invalid JSON manifest `{manifest_path}` ({exc})") from exc
    else:
        raise FleetError(
            f"unsupported manifest format `{manifest_path.suffix}` (expected `.toml` or `.json`)"
        )

    if not isinstance(loaded, dict):
        raise FleetError(f"manifest `{manifest_path}` must have a top-level object/table")
    raw_dict = cast(dict[object, object], loaded)
    unknown = [str(key) for key in raw_dict if key != "repos"]
    if unknown:
        raise FleetError(
            f"manifest `{manifest_path}` has unknown key(s): {', '.join(sorted(unknown))}"
        )
    raw_repos = raw_dict.get("repos")
    if not isinstance(raw_repos, list):
        raise FleetError(f"manifest `{manifest_path}` must define `repos` as a list of strings")

    manifest_dir = manifest_path.resolve().parent
    targets: list[Path] = []
    for idx, item in enumerate(cast(list[object], raw_repos)):
        if not isinstance(item, str) or not item.strip() or "\x00" in item:
            raise FleetError(
                f"manifest `{manifest_path}`: `repos[{idx}]` must be a non-empty string"
            )
        entry = Path(item)
        targets.append(entry if entry.is_absolute() else manifest_dir / entry)
    return targets


def _discover_root(root_path: Path) -> list[Path]:
    if root_path.is_symlink() or os.path.islink(root_path):
        raise FleetError(f"--root `{root_path}` is a symlink; refusing to traverse")
    if not root_path.exists() or not root_path.is_dir():
        raise FleetError(f"--root `{root_path}` is not an existing directory")
    targets: list[Path] = []
    for entry in sorted(root_path.iterdir(), key=lambda item: item.name):
        if entry.name.startswith("."):
            continue
        if entry.is_symlink() or os.path.islink(entry):
            continue
        if entry.is_dir():
            targets.append(entry)
    return targets


def _collect_targets(parsed: _ParsedArgs) -> list[Path]:
    candidates: list[Path] = list(parsed.repos)
    if parsed.manifest is not None:
        candidates.extend(_load_manifest(parsed.manifest))
    if parsed.root is not None:
        candidates.extend(_discover_root(parsed.root))

    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = (
            str(candidate.resolve())
            if candidate.exists() and not candidate.is_symlink()
            else str(candidate)
        )
        if key not in seen:
            seen.add(key)
            deduped.append(candidate)
    return deduped


def _validate_repo_candidate(raw_path: Path) -> tuple[Path | None, str | None]:
    if "\x00" in str(raw_path):
        return None, "invalid null byte in path"
    if raw_path.is_symlink() or os.path.islink(raw_path):
        if not raw_path.exists():
            return None, f"broken symlink: {raw_path}"
        return None, f"symlink not allowed as repository path: {raw_path}"
    if not raw_path.exists():
        return None, f"path does not exist: {raw_path}"
    if not raw_path.is_dir():
        return None, f"path is not a directory: {raw_path}"
    return raw_path.resolve(), None


def _is_source_checkout(repo_dir: Path, source: Path) -> bool:
    resolved_repo = repo_dir.resolve()
    resolved_source = source.resolve()
    if resolved_repo == resolved_source or _is_within(resolved_repo, resolved_source):
        return True
    layout = config.detect_layout(resolved_repo)
    if layout == config.SOURCE_LAYOUT:
        has_init = (resolved_repo / config.SOURCE_LAYOUT.runtime_rel / "init.py").is_file()
        has_core = (resolved_repo / config.SOURCE_LAYOUT.core_rel).is_file()
        if has_init and has_core:
            return True
    return False


def _detect_repo_mode(
    repo_dir: Path, source: Path
) -> Literal["thin-repo", "vendored", "unmanaged", "source"]:
    if _is_source_checkout(repo_dir, source):
        return "source"
    layout = config.detect_layout(repo_dir)
    if layout == config.DOTDIR_LAYOUT:
        if (repo_dir / layout.runtime_rel).is_dir() or (repo_dir / layout.core_rel).is_file():
            return "vendored"
        return "thin-repo"
    return "unmanaged"


def _read_pyproject_version(repo_dir: Path) -> str | None:
    pyproject_path = repo_dir / "pyproject.toml"
    if (
        pyproject_path.is_symlink()
        or os.path.islink(pyproject_path)
        or not pyproject_path.is_file()
    ):
        return None
    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    project = data.get("project")
    if not isinstance(project, dict):
        return None
    version = cast(dict[str, object], project).get("version")
    if isinstance(version, str) and version and version == version.strip():
        return version
    return None


def _read_installed_version(repo_dir: Path, mode: str) -> str | None:
    if mode == "vendored":
        doctor_path = repo_dir / config.DOTDIR_LAYOUT.runtime_rel / "doctor.py"
    elif mode == "source":
        doctor_path = repo_dir / config.SOURCE_LAYOUT.runtime_rel / "doctor.py"
    else:
        return None
    if not doctor_path.is_symlink() and not os.path.islink(doctor_path) and doctor_path.is_file():
        try:
            text = doctor_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            text = None
        if text is not None:
            match = _KIT_VERSION_RE.search(text)
            if match is not None:
                return match.group(1)
    if mode == "source":
        return _read_pyproject_version(repo_dir)
    return None


def _inspect_repo(raw_path: Path, source: Path) -> FleetRepoStatus:
    repo_dir, validation_error = _validate_repo_candidate(raw_path)
    if validation_error is not None or repo_dir is None:
        return FleetRepoStatus(
            path=str(raw_path),
            mode="error",
            installed_version=None,
            kit_version=doctor.KIT_VERSION,
            providers=(),
            tamper_ok=None,
            upgrade_status="error",
            error=validation_error or "invalid repository path",
        )

    mode = _detect_repo_mode(repo_dir, source)
    if mode == "unmanaged":
        return FleetRepoStatus(
            path=str(repo_dir),
            mode="unmanaged",
            installed_version=None,
            kit_version=doctor.KIT_VERSION,
            providers=(),
            tamper_ok=None,
            upgrade_status="unmanaged",
        )
    if mode == "source":
        installed_ver = _read_installed_version(repo_dir, "source")
        has_baseline = (repo_dir / config.SOURCE_LAYOUT.baseline_rel).is_file()
        tamper_ok = len(check_tamper.verify(repo_dir)) == 0 if has_baseline else None
        return FleetRepoStatus(
            path=str(repo_dir),
            mode="source",
            installed_version=installed_ver,
            kit_version=doctor.KIT_VERSION,
            providers=("antigravity",),
            tamper_ok=tamper_ok,
            upgrade_status="source-blocked",
        )

    try:
        configured = init._existing_providers(repo_dir)  # pyright: ignore[reportPrivateUsage]
        providers = dialect.detect_providers(repo_dir, configured=configured)
        init._existing_selection(repo_dir)  # pyright: ignore[reportPrivateUsage]
        opts = init.Options(
            target=repo_dir,
            dry_run=True,
            force=True,
            vendored=(mode == "vendored"),
        )
        actions = init.plan(source, opts)
    except (init.InitError, config.ConfigError, ValueError) as exc:
        return FleetRepoStatus(
            path=str(repo_dir),
            mode="error",
            installed_version=None,
            kit_version=doctor.KIT_VERSION,
            providers=(),
            tamper_ok=None,
            upgrade_status="error",
            error=str(exc),
        )

    tamper_ok = len(check_tamper.verify(repo_dir)) == 0
    has_mutations = any(action.status in init.MUTATION_STATUSES for action in actions)
    if mode == "vendored":
        installed_ver = _read_installed_version(repo_dir, "vendored")
        if installed_ver is None:
            needs_upgrade = has_mutations
            installed_ver = None if needs_upgrade else doctor.KIT_VERSION
        else:
            needs_upgrade = has_mutations or (installed_ver != doctor.KIT_VERSION)
    else:
        needs_upgrade = has_mutations
        installed_ver = None if needs_upgrade else doctor.KIT_VERSION

    return FleetRepoStatus(
        path=str(repo_dir),
        mode=mode,
        installed_version=installed_ver,
        kit_version=doctor.KIT_VERSION,
        providers=providers,
        tamper_ok=tamper_ok,
        upgrade_status="outdated" if needs_upgrade else "up-to-date",
    )


def _upgrade_repo(raw_path: Path, source: Path, *, apply_changes: bool) -> FleetUpgradeEntry:
    repo_dir, validation_error = _validate_repo_candidate(raw_path)
    if validation_error is not None or repo_dir is None:
        return FleetUpgradeEntry(
            path=str(raw_path),
            mode="error",
            applied=False,
            planned_actions={},
            error=validation_error or "invalid repository path",
        )

    mode = _detect_repo_mode(repo_dir, source)
    if mode == "source":
        return FleetUpgradeEntry(
            path=str(repo_dir),
            mode="source",
            applied=False,
            planned_actions={},
            skipped_reason="source-blocked",
            error="refusing to upgrade Kûara source repository (SOURCE_LAYOUT)",
        )
    if mode == "unmanaged":
        return FleetUpgradeEntry(
            path=str(repo_dir),
            mode="unmanaged",
            applied=False,
            planned_actions={},
            skipped_reason="unmanaged",
        )

    try:
        init._existing_providers(repo_dir)  # pyright: ignore[reportPrivateUsage]
        init._existing_selection(repo_dir)  # pyright: ignore[reportPrivateUsage]
        opts = init.Options(
            target=repo_dir,
            dry_run=not apply_changes,
            force=True,
            vendored=(mode == "vendored"),
        )
        actions = init.plan(source, opts)
        counts = dict(sorted(Counter(action.status for action in actions).items()))
        if apply_changes:
            init.apply(repo_dir, actions)
    except (init.InitError, config.ConfigError, OSError, ValueError) as exc:
        return FleetUpgradeEntry(
            path=str(repo_dir),
            mode="error",
            applied=False,
            planned_actions={},
            error=str(exc),
        )

    return FleetUpgradeEntry(
        path=str(repo_dir),
        mode=mode,
        applied=apply_changes,
        planned_actions=counts,
    )


def _render_status_json(entries: Sequence[FleetRepoStatus]) -> str:
    payload = {
        "command": "status",
        "kit_version": doctor.KIT_VERSION,
        "repos": [
            {
                **asdict(entry),
                "providers": list(entry.providers),
            }
            for entry in entries
        ],
        "summary": {
            "error": sum(1 for entry in entries if entry.upgrade_status == "error"),
            "outdated": sum(1 for entry in entries if entry.upgrade_status == "outdated"),
            "source_blocked": sum(
                1 for entry in entries if entry.upgrade_status == "source-blocked"
            ),
            "total": len(entries),
            "unmanaged": sum(1 for entry in entries if entry.upgrade_status == "unmanaged"),
            "up_to_date": sum(1 for entry in entries if entry.upgrade_status == "up-to-date"),
        },
    }
    return json.dumps(payload, indent=2, sort_keys=True)


def _render_status_table(entries: Sequence[FleetRepoStatus]) -> str:
    lines = [f"FLEET STATUS (kit {doctor.KIT_VERSION}): {len(entries)} repo(s)"]
    if not entries:
        return "\n".join(lines)
    headers = ("MODE", "INSTALLED", "KIT", "PROVIDERS", "TAMPER", "UPGRADE", "PATH", "DETAIL")
    rows: list[tuple[str, ...]] = [headers]
    for entry in entries:
        tamper_str = "-" if entry.tamper_ok is None else ("ok" if entry.tamper_ok else "fail")
        providers_str = ",".join(entry.providers) if entry.providers else "-"
        installed_str = entry.installed_version or "-"
        detail_str = entry.error or "-"
        rows.append(
            (
                entry.mode,
                installed_str,
                entry.kit_version,
                providers_str,
                tamper_str,
                entry.upgrade_status,
                entry.path,
                detail_str,
            )
        )
    widths = [max(len(row[col]) for row in rows) for col in range(len(headers))]
    for row in rows:
        formatted = "  ".join(row[col].ljust(widths[col]) for col in range(len(headers) - 1))
        lines.append(f"{formatted}  {row[-1]}")
    return "\n".join(lines)


def _render_upgrade_json(entries: Sequence[FleetUpgradeEntry], *, dry_run: bool) -> str:
    payload = {
        "command": "upgrade",
        "dry_run": dry_run,
        "kit_version": doctor.KIT_VERSION,
        "repos": [asdict(entry) for entry in entries],
        "summary": {
            "applied": sum(1 for entry in entries if entry.applied),
            "dry_run": sum(
                1
                for entry in entries
                if not entry.applied and entry.skipped_reason is None and entry.error is None
            ),
            "error": sum(1 for entry in entries if entry.mode == "error"),
            "source_blocked": sum(
                1 for entry in entries if entry.skipped_reason == "source-blocked"
            ),
            "total": len(entries),
            "unmanaged": sum(1 for entry in entries if entry.skipped_reason == "unmanaged"),
        },
    }
    return json.dumps(payload, indent=2, sort_keys=True)


def _render_upgrade_table(entries: Sequence[FleetUpgradeEntry], *, dry_run: bool) -> str:
    mode_label = "dry-run" if dry_run else "apply"
    lines = [f"FLEET UPGRADE ({mode_label}, kit {doctor.KIT_VERSION}): {len(entries)} repo(s)"]
    for entry in entries:
        if entry.error:
            state = entry.skipped_reason or "error"
            lines.append(f"  [{state}] {entry.path} ({entry.mode}): {entry.error}")
            continue
        if entry.skipped_reason:
            lines.append(f"  [{entry.skipped_reason}] {entry.path} ({entry.mode})")
            continue
        state = "applied" if entry.applied else "dry-run"
        actions_str = ", ".join(
            f"{count} {status}" for status, count in sorted(entry.planned_actions.items())
        )
        lines.append(f"  [{state}] {entry.path} ({entry.mode}): {actions_str or 'no changes'}")
    return "\n".join(lines)


def main(
    argv: Sequence[str] | None = None,
    *,
    source: Path = SOURCE_ROOT,
    cwd: Path | None = None,
) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]) or (
        len(args) == 2 and args[0] in ("status", "upgrade") and args[1] in ("-h", "--help")
    ):
        print(USAGE)
        return 0
    effective_cwd = Path.cwd() if cwd is None else cwd
    try:
        parsed = parse_args(args, effective_cwd)
        if parsed.state_dir is not None:
            _ensure_state_dir(parsed.state_dir)
        targets = _collect_targets(parsed)
    except FleetError as exc:
        print(f"HARNESS FLEET FAILED: {exc}")
        print(USAGE)
        return 1

    if parsed.command == "status":
        statuses = [_inspect_repo(target, source) for target in targets]
        print(_render_status_json(statuses) if parsed.as_json else _render_status_table(statuses))
        return 1 if any(entry.mode == "error" for entry in statuses) else 0

    upgrades = [
        _upgrade_repo(target, source, apply_changes=parsed.apply_changes) for target in targets
    ]
    print(
        _render_upgrade_json(upgrades, dry_run=not parsed.apply_changes)
        if parsed.as_json
        else _render_upgrade_table(upgrades, dry_run=not parsed.apply_changes)
    )
    has_failure = any(
        entry.mode == "error" or entry.skipped_reason == "source-blocked" for entry in upgrades
    )
    return 1 if has_failure else 0


if __name__ == "__main__":
    sys.exit(main())
