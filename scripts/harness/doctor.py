"""Explicit, stdlib-only diagnostics for the harness environment (ADR-0007).

Reports, without changing anything:
- the Python interpreter (>= 3.11 required);
- harness/core.toml + harness.toml load (schema, enabled packs);
- .agents/hooks.json is present and parses as a JSON object;
- every enabled pack is installed under harness/packs/<name>/pack.toml;
- each gate's top-level executable resolves on PATH (never executed);
- for `harness` group gates run through `uv run`: uv, .venv and bounded `--version` probes of the
  allowlisted tools ruff, pyright and pytest (`uv run --no-sync`);
- passive `[WARN]` on `release-tag` if `pyproject.toml` version lacks a `v<version>` tag.

Usage: python scripts/harness/doctor.py
Exit code: 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import sys
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

import check_structure
import check_tamper
import config
import dialect
import verify

import mcp_catalog  # isort: skip
from config import ConfigError, HarnessConfig
from verify import RunResult

REPO_ROOT = config.REPO_ROOT
MIN_PYTHON = (3, 11)
PROBE_TIMEOUT = 10
HARNESS_TOOLS = frozenset({"ruff", "pyright", "pytest"})
HOOKS_FILE = ".agents/hooks.json"
STALE_SHIM = verify.STALE_SHIM
CORE_RULES = ("security.md", "ai-security.md", "behavior.md", "testing.md")
CORE_AGENTS = ("researcher", "planner", "implementer", "code-reviewer", "security-auditor")
CORE_SKILLS = (
    "spec-fast-track",
    "spec-driven",
    "review",
    "fix-bug",
    "write-tests",
    "git-worktree-flow",
)
DEFAULT_PROFILE_SKILLS: dict[int, tuple[str, ...]] = {
    1: (),
    2: ("repo-map", "pr-impact-analysis"),
    3: ("repo-map", "pr-impact-analysis", "create-specialist"),
}

Runner = Callable[[Sequence[str], int], RunResult]
Which = Callable[[str], str | None]


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str
    hint: str = ""
    warn: bool = False


_SEMVER_RE = re.compile(r"^([0-9]+)\.([0-9]+)\.([0-9]+)(?:-([0-9A-Za-z.-]+))?$")


def resolve_kit_version(
    root: Path = REPO_ROOT,
    *,
    metadata_version: Callable[[str], str] | None = None,
) -> str:
    """Resolve the Kûara version dynamically without hardcoding it in protected files."""
    pyproject_path = root / "pyproject.toml"
    if (
        not pyproject_path.is_symlink()
        and not os.path.islink(pyproject_path)
        and pyproject_path.is_file()
    ):
        try:
            data = tomllib.loads(pyproject_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            data = None
        if isinstance(data, dict):
            project = data.get("project")
            if isinstance(project, dict):
                proj_map = cast(dict[str, object], project)
                name = proj_map.get("name")
                version = proj_map.get("version")
                if (
                    (name is None or name == "kuara")
                    and isinstance(version, str)
                    and version
                    and version == version.strip()
                    and _SEMVER_RE.fullmatch(version) is not None
                ):
                    return version

    resolver = importlib.metadata.version if metadata_version is None else metadata_version
    try:
        meta_ver = resolver("kuara")
    except (importlib.metadata.PackageNotFoundError, OSError, ValueError):
        return "unknown"
    if meta_ver and meta_ver == meta_ver.strip():
        return meta_ver
    return "unknown"


KIT_VERSION: str = resolve_kit_version(REPO_ROOT)


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "no output")[:240]


def check_version(
    root: Path = REPO_ROOT,
    *,
    metadata_version: Callable[[str], str] | None = None,
) -> Check:
    ver = resolve_kit_version(root, metadata_version=metadata_version)
    return Check("kit-version", True, f"kuara {ver} (standalone)")


def _parse_semver_key(version: str) -> tuple[int, int, int, int] | None:
    match = _SEMVER_RE.fullmatch(version)
    if match is None:
        return None
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    stable_rank = 1 if match.group(4) is None else 0
    return (major, minor, patch, stable_rank)


def check_release_tag(root: Path, runner: Runner, which: Which) -> Check | None:
    """Emit a passive warning when `[project].version` exceeds local SemVer git tags."""
    if not (root / ".git").exists() or which("git") is None:
        return None
    pyproject_path = root / "pyproject.toml"
    if not pyproject_path.is_file():
        return None
    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    project = data.get("project")
    version = cast(dict[str, object], project).get("version") if isinstance(project, dict) else None
    if not isinstance(version, str):
        return None
    current_key = _parse_semver_key(version)
    if current_key is None:
        return None

    result = runner(("git", "-C", str(root), "tag", "--list", "v*"), PROBE_TIMEOUT)
    if result.returncode != 0:
        return None

    has_current_tag = False
    highest_key: tuple[int, int, int, int] | None = None
    highest_tag = ""
    for raw_line in result.output.splitlines():
        tag = raw_line.strip()
        if not tag.startswith("v"):
            continue
        tag_version = tag[1:]
        tag_key = _parse_semver_key(tag_version)
        if tag_key is None:
            continue
        if tag_version == version:
            has_current_tag = True
        if highest_key is None or tag_key > highest_key:
            highest_key = tag_key
            highest_tag = tag

    if has_current_tag:
        return Check("release-tag", True, f"v{version} tagged")
    hint = (
        "If the repository adopted the release workflow (.github/workflows/release.yml, or the "
        "opt-in template of the github pack), merging the version bump to main publishes it; "
        f"otherwise create the annotated tag v{version} manually."
    )
    if highest_key is None:
        return Check(
            "release-tag",
            True,
            f"v{version} has no git tag yet (no existing SemVer tags)",
            hint,
            warn=True,
        )
    if current_key > highest_key:
        return Check(
            "release-tag",
            True,
            f"v{version} has no git tag yet (latest tag: {highest_tag})",
            hint,
            warn=True,
        )
    return Check(
        "release-tag",
        True,
        f"v{version} not tagged (latest tag: {highest_tag})",
    )


def _layout_for_config(root: Path, target: Path | None = None) -> config.Layout:
    if target is not None and target.parent.name == ".harness" and target.name == "config.toml":
        return config.DOTDIR_LAYOUT
    return config.detect_layout(root)


def _active_providers(
    root: Path,
    cfg: HarnessConfig | None = None,
    target: Path | None = None,
) -> tuple[str, ...]:
    if (root / "plugin" / "plugin.json").is_file():
        return ("antigravity",)
    if cfg is not None:
        return dialect.detect_providers(root, configured=cfg.providers)
    configured: list[str] = []
    cfg_path = config.resolve_config_path(root) if target is None else target
    if cfg_path.is_file():
        try:
            data = tomllib.loads(cfg_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            data = {}
        project = data.get("project")
        raw_providers = (
            cast(dict[str, object], project).get("providers") if isinstance(project, dict) else None
        )
        if isinstance(raw_providers, list):
            for item in cast(list[object], raw_providers):
                if isinstance(item, str) and item in dialect.DIALECTS and item not in configured:
                    configured.append(item)
    return dialect.detect_providers(root, configured=configured)


def _check_name(base: str, provider: str, providers: Sequence[str]) -> str:
    return base if len(providers) == 1 else f"{base}:{provider}"


def _check_bundle_tree(
    rules_dir: Path,
    agents_dir: Path,
    skills_dir: Path,
    label: str,
    *,
    cli_rel: str = "scripts/harness/cli.py",
    rules_label: str | None = None,
    capabilities: dialect.ProviderCapabilities | None = None,
    name: str = "core-bundle",
) -> Check:
    effective_rules_label = f"{label}rules/" if rules_label is None else rules_label
    extension = capabilities.agent_ext if capabilities is not None else ".md"
    skills_label = capabilities.skills_dir if capabilities is not None else f"{label}skills"
    missing: list[str] = []
    for rule in CORE_RULES:
        if not (rules_dir / rule).is_file():
            missing.append(f"{effective_rules_label}{rule}")
    for agent in CORE_AGENTS:
        if not (agents_dir / f"{agent}{extension}").is_file():
            missing.append(f"{label}agents/{agent}{extension}")
    for skill in CORE_SKILLS:
        if not (skills_dir / skill / "SKILL.md").is_file():
            missing.append(f"{skills_label}/{skill}/SKILL.md")
    if missing:
        return Check(
            name,
            False,
            f"missing {len(missing)} Core Bundle file(s): {', '.join(missing)}",
            f"Run `python {cli_rel} init` (or `--force`) to restore the Core Bundle.",
        )
    return Check(
        name,
        True,
        f"{len(CORE_RULES)} rules, {len(CORE_AGENTS)} agents, {len(CORE_SKILLS)} skills present",
    )


def check_core_bundle(
    root: Path,
    *,
    external: bool = False,
    provider: str | None = None,
    name: str = "core-bundle",
) -> Check:
    if external:
        return Check(name, True, "external mode (core bundle from harness root)")
    layout = config.detect_layout(root)
    cli_rel = (layout.runtime_rel / "cli.py").as_posix()
    if (root / "plugin" / "plugin.json").is_file():
        return _check_bundle_tree(
            root / "plugin" / "rules",
            root / "plugin" / "agents",
            root / "plugin" / "skills",
            "plugin/",
            cli_rel=cli_rel,
            name=name,
        )
    active_provider = _active_providers(root)[0] if provider is None else provider
    if active_provider == "codex":
        capabilities = dialect.get_dialect(active_provider).capabilities
        return _check_bundle_tree(
            root / capabilities.core_rules_dir,
            root / capabilities.agents_dir,
            root / capabilities.skills_dir,
            ".codex/",
            cli_rel=cli_rel,
            rules_label=f"{capabilities.core_rules_dir}/",
            capabilities=capabilities,
            name=name,
        )
    if active_provider == "claude":
        if layout == config.DOTDIR_LAYOUT:
            return _check_bundle_tree(
                root / ".claude" / "rules" / "core",
                root / ".claude" / "agents",
                root / ".claude" / "skills",
                ".claude/",
                cli_rel=cli_rel,
                rules_label=".claude/rules/core/",
                name=name,
            )
        return _check_bundle_tree(
            root / ".claude" / "rules",
            root / ".claude" / "agents",
            root / ".claude" / "skills",
            ".claude/",
            cli_rel=cli_rel,
            name=name,
        )
    return _check_bundle_tree(
        root / ".agents" / "rules",
        root / ".agents" / "agents",
        root / ".agents" / "skills",
        ".agents/",
        cli_rel=cli_rel,
        name=name,
    )


def check_python(version: Sequence[int], executable: str) -> Check:
    supported = tuple(version[:2]) >= MIN_PYTHON
    return Check(
        "python",
        supported,
        f"{version[0]}.{version[1]} at {executable}",
        "" if supported else "Install Python 3.11+ and run the doctor with that interpreter.",
    )


def load_config(
    target: Path, *, harness_root: Path | None = None
) -> tuple[HarnessConfig | None, Check]:
    is_dotdir_cfg = target.parent.name == ".harness" and target.name == "config.toml"
    config_root = target.parent.parent if is_dotdir_cfg else target.parent
    layout = config.DOTDIR_LAYOUT if is_dotdir_cfg else config.detect_layout(config_root)
    core_rel = layout.core_rel.as_posix()
    cfg_rel = layout.config_rel.as_posix()
    runtime_rel = layout.runtime_rel.as_posix()
    try:
        cfg = config.load(
            target,
            harness_root=harness_root,
            allow_thin_fallback=harness_root is not None,
        )
    except ConfigError as exc:
        return None, Check(
            "config",
            False,
            str(exc),
            f"Fix {cfg_rel} / {core_rel} (schema in {runtime_rel}/config.py).",
        )
    packs = ", ".join(cfg.packs) or "none"
    detail = f"{core_rel} + {cfg_rel} loaded ({len(cfg.gates)} gate(s), packs: {packs})"
    return cfg, Check("config", True, detail)


def check_hooks_file(
    root: Path,
    *,
    provider: str | None = None,
    name: str = "hooks",
) -> Check:
    active_provider = _active_providers(root)[0] if provider is None else provider
    adapter = dialect.get_dialect(active_provider)
    hooks_rel = adapter.hooks_rel
    layout = config.detect_layout(root)
    cli_rel = (layout.runtime_rel / "cli.py").as_posix()
    structure_rel = (layout.runtime_rel / "check_structure.py").as_posix()
    path = root / hooks_rel
    init_flag = "" if active_provider == "antigravity" else f" --agent {active_provider}"
    hint = (
        f"Restore {hooks_rel} (`python {cli_rel} init{init_flag}`), "
        f"then run `python {structure_rel}`."
    )
    if active_provider == "codex":
        errors = check_structure.check_codex_hooks(root)
        if errors:
            return Check(name, False, "; ".join(errors), hint)
        return Check(name, True, f"{hooks_rel} contains the synchronous Kûara hooks")
    if not path.is_file():
        return Check(name, False, f"{hooks_rel} is missing", hint)
    try:
        data: object = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return Check(name, False, f"{hooks_rel} does not parse: {exc}", hint)
    if not isinstance(data, dict):
        return Check(name, False, f"{hooks_rel} must be a JSON object", hint)
    mapping = cast(dict[str, object], data)
    if active_provider == "claude":
        if mapping.get("disableAllHooks") is True:
            return Check(
                name,
                False,
                f"{hooks_rel} sets disableAllHooks: true (all hooks disabled)",
                hint,
            )
        hooks_obj = mapping.get("hooks")
        if not isinstance(hooks_obj, dict):
            return Check(name, False, f'{hooks_rel} must contain a "hooks" object', hint)
        events = len(cast(dict[str, object], hooks_obj))
        return Check(name, True, f"{hooks_rel} parses ({events} event(s))")
    groups = len(mapping)
    return Check(name, True, f"{hooks_rel} parses ({groups} group(s))")


def check_local_agents(
    root: Path,
    *,
    providers: Sequence[str] | None = None,
    name: str = "local-agents",
) -> Check:
    collisions = check_structure.local_agent_collisions(root, providers=providers)
    if not collisions:
        return Check(
            name,
            True,
            "no undeclared collisions with global or reserved agents",
        )
    cfg_rel = config.detect_layout(root).config_rel.as_posix()
    detail = f"{len(collisions)} collision(s): {'; '.join(collisions)}"
    hint = (
        f"Declare allowed overrides in {cfg_rel} [agents].allow_override "
        "or rename colliding local agents."
    )
    return Check(name, False, detail, hint)


_SHA256_ENTRY_RE = re.compile(r"^([0-9a-f]{64})[ \t]+(.+)$")
_JCS_DIGEST_RE = re.compile(r"^jcs-sha256-v1:[0-9a-f]{64}$")
_RFC3339_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$")
_LOCK_INTERACTION_CLASSES = frozenset(
    {"api_data", "bidirectional", "semantic_state", "fanout_1_to_n"}
)
_LOCK_SEALED_STAGES = frozenset({"pre_review", "post_merge"})
_MUTABLE_ANCHORS = frozenset({"main", "master", "latest", "head"})
_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
_IMMUTABLE_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_ABS_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _validate_lock_anchor_ref(anchor_ref: object, edge_name: str) -> str | None:
    if not isinstance(anchor_ref, str) or not anchor_ref or anchor_ref != anchor_ref.strip():
        return f"`.spec-lock.json` edge `{edge_name}` invalid `anchor_ref`"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in anchor_ref) or any(
        ch.isspace() for ch in anchor_ref
    ):
        return f"`.spec-lock.json` edge `{edge_name}` invalid `anchor_ref`"
    if (
        ".." in anchor_ref
        or "\\" in anchor_ref
        or anchor_ref.startswith("/")
        or _ABS_WIN_DRIVE_RE.match(anchor_ref)
    ):
        return f"`.spec-lock.json` edge `{edge_name}` unsafe `anchor_ref`"
    lowered = anchor_ref.lower()
    if lowered in _MUTABLE_ANCHORS or lowered.startswith(("refs/heads/", "origin/")):
        return f"`.spec-lock.json` edge `{edge_name}` uses mutable anchor_ref `{anchor_ref}`"
    if _SHA40_RE.fullmatch(anchor_ref) is not None:
        return None
    if _IMMUTABLE_TAG_RE.fullmatch(anchor_ref) is not None:
        return None
    return f"`.spec-lock.json` edge `{edge_name}` invalid `anchor_ref`"


def _has_symlink_component(root: Path, rel_path: str) -> bool:
    current = root
    for part in Path(rel_path).parts:
        current = current / part
        if current.is_symlink() or os.path.islink(current):
            return True
    return False


def _verify_lf_sha256(
    root: Path, root_resolved: Path, target_rel: str, expected: str
) -> str | None:
    if "\\" in target_rel or target_rel.startswith("/") or re.match(r"^[A-Za-z]:", target_rel):
        return f"invalid target path `{target_rel}`"
    if any(part in ("", ".", "..") for part in target_rel.split("/")):
        return f"unsafe target path `{target_rel}`"
    if _has_symlink_component(root, target_rel):
        return f"symlinked target `{target_rel}`"
    target_path = root / target_rel
    try:
        resolved = target_path.resolve()
        resolved.relative_to(root_resolved)
    except (OSError, ValueError):
        return f"target `{target_rel}` escapes repository root"
    if not resolved.is_file():
        return f"missing target `{target_rel}`"
    try:
        raw = resolved.read_bytes()
    except OSError as exc:
        return f"cannot read `{target_rel}`: {exc}"
    normalized = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    actual = hashlib.sha256(normalized).hexdigest()
    if actual != expected:
        return f"digest mismatch for `{target_rel}` (expected {expected[:12]}, got {actual[:12]})"
    return None


def _verify_sidecar_file(root: Path, root_resolved: Path, sidecar_rel: str) -> str | None:
    if _has_symlink_component(root, sidecar_rel):
        return f"symlinked sidecar `{sidecar_rel}`"
    sidecar_path = root / sidecar_rel
    try:
        resolved = sidecar_path.resolve()
        resolved.relative_to(root_resolved)
    except (OSError, ValueError):
        return f"sidecar `{sidecar_rel}` escapes repository root"
    if not resolved.is_file():
        return f"missing sidecar `{sidecar_rel}`"
    try:
        text = resolved.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return f"cannot read sidecar `{sidecar_rel}`: {exc}"
    entries = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _SHA256_ENTRY_RE.fullmatch(stripped)
        if match is None:
            return f"invalid entry in `{sidecar_rel}`"
        entries += 1
        err = _verify_lf_sha256(root, root_resolved, match.group(2).strip(), match.group(1))
        if err is not None:
            return f"{sidecar_rel}: {err}"
    if entries == 0:
        return f"empty sidecar `{sidecar_rel}`"
    return None


def _verify_spec_lock_file(root: Path, root_resolved: Path) -> str | None:
    lock_path = root / ".spec-lock.json"
    if lock_path.is_symlink() or os.path.islink(lock_path):
        return "symlinked `.spec-lock.json` is not allowed"
    try:
        resolved = lock_path.resolve()
        resolved.relative_to(root_resolved)
    except (OSError, ValueError):
        return "`.spec-lock.json` escapes repository root"
    if not resolved.is_file():
        return "`.spec-lock.json` must be a regular file"
    try:
        data: object = json.loads(resolved.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return f"invalid `.spec-lock.json`: {exc}"
    if not isinstance(data, dict):
        return "`.spec-lock.json` must be a JSON object"
    obj = cast(dict[str, object], data)
    if obj.get("schema_version") != "xrepo-lock-v1":
        return "`.spec-lock.json` schema_version must be `xrepo-lock-v1`"
    raw_edges = obj.get("edges")
    if not isinstance(raw_edges, dict):
        return "`.spec-lock.json` edges must be a JSON object"
    edges = cast(dict[str, object], raw_edges)
    for edge_name, raw_entry in edges.items():
        if not edge_name or config.PACK_ITEM_RE.fullmatch(edge_name) is None:
            return f"`.spec-lock.json` invalid edge key `{edge_name}`"
        if not isinstance(raw_entry, dict):
            return f"`.spec-lock.json` edge `{edge_name}` must be a JSON object"
        entry = cast(dict[str, object], raw_entry)
        owner_repo = entry.get("owner_repo")
        if not isinstance(owner_repo, str) or not owner_repo.strip():
            return f"`.spec-lock.json` edge `{edge_name}` missing valid `owner_repo`"
        interaction_class = entry.get("interaction_class")
        if (
            not isinstance(interaction_class, str)
            or interaction_class not in _LOCK_INTERACTION_CLASSES
        ):
            return f"`.spec-lock.json` edge `{edge_name}` invalid `interaction_class`"
        contract_digest = entry.get("contract_digest")
        if (
            not isinstance(contract_digest, str)
            or _JCS_DIGEST_RE.fullmatch(contract_digest) is None
        ):
            return f"`.spec-lock.json` edge `{edge_name}` invalid `contract_digest`"
        sealed_stage = entry.get("sealed_stage")
        if not isinstance(sealed_stage, str) or sealed_stage not in _LOCK_SEALED_STAGES:
            return f"`.spec-lock.json` edge `{edge_name}` invalid `sealed_stage`"
        updated_at = entry.get("updated_at")
        if not isinstance(updated_at, str) or _RFC3339_UTC_RE.fullmatch(updated_at) is None:
            return f"`.spec-lock.json` edge `{edge_name}` invalid `updated_at`"
        try:
            datetime.fromisoformat(updated_at)
        except ValueError:
            return f"`.spec-lock.json` edge `{edge_name}` invalid `updated_at`"
        anchor_ref = entry.get("anchor_ref")
        if anchor_ref is not None:
            anchor_err = _validate_lock_anchor_ref(anchor_ref, edge_name)
            if anchor_err is not None:
                return anchor_err
        elif sealed_stage == "post_merge":
            return f"`.spec-lock.json` edge `{edge_name}` missing `anchor_ref` for post_merge"
    return None


def check_ecosystem(root: Path, cfg: HarnessConfig) -> Check:
    """Verify [ecosystem] contracts exist without symlinks and match .sha256 sidecars."""
    eco = cfg.ecosystem
    root_resolved = root.resolve()
    hint = "Sync declared [ecosystem].contracts and their .sha256 sidecars."
    for rel_contract in eco.contracts:
        if _has_symlink_component(root, rel_contract):
            return Check("ecosystem", False, f"symlinked contract path `{rel_contract}`", hint)
        contract_path = root / rel_contract
        try:
            resolved = contract_path.resolve()
            resolved.relative_to(root_resolved)
        except (OSError, ValueError):
            return Check("ecosystem", False, f"contract `{rel_contract}` escapes root", hint)
        if not resolved.is_file():
            return Check("ecosystem", False, f"missing contract `{rel_contract}`", hint)
        if rel_contract.endswith(".sha256"):
            err = _verify_sidecar_file(root, root_resolved, rel_contract)
            if err is not None:
                return Check("ecosystem", False, err, hint)
        elif rel_contract.endswith((".json", ".yaml", ".yml")):
            sidecar_rel = Path(rel_contract).with_suffix(".sha256").as_posix()
            if (root / sidecar_rel).exists() or _has_symlink_component(root, sidecar_rel):
                err = _verify_sidecar_file(root, root_resolved, sidecar_rel)
                if err is not None:
                    return Check("ecosystem", False, err, hint)
    lock_path = root / ".spec-lock.json"
    if lock_path.exists() or lock_path.is_symlink():
        err = _verify_spec_lock_file(root, root_resolved)
        if err is not None:
            return Check("ecosystem", False, err, hint)
    return Check(
        "ecosystem",
        True,
        f"role={eco.role}, peers={len(eco.peers)}, contracts={len(eco.contracts)} verified",
    )


def enabled_packs(target: Path) -> tuple[str, ...]:
    """`[packs].enabled` read leniently, so pack checks still run when the full config fails."""
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return ()
    packs = data.get("packs")
    enabled = cast(dict[str, object], packs).get("enabled") if isinstance(packs, dict) else None
    if not isinstance(enabled, list):
        return ()
    return tuple(item for item in cast(list[object], enabled) if isinstance(item, str))


def check_packs(
    root: Path,
    packs: Sequence[str],
    *,
    harness_root: Path | None = None,
    external: bool = False,
    providers: Sequence[str] | None = None,
) -> list[Check]:
    checks: list[Check] = []
    layout = config.detect_layout(root)
    cli_rel = (layout.runtime_rel / "cli.py").as_posix()
    packs_rel = layout.packs_rel
    cfg_rel = layout.config_rel.as_posix()
    harness_layout = config.detect_layout(harness_root) if harness_root is not None else None
    is_canonical = (root / "plugin" / "plugin.json").is_file()
    active_providers = _active_providers(root) if providers is None else tuple(providers)
    for raw_name in packs:
        name = config.PACK_ALIASES.get(raw_name, raw_name)
        if name.startswith("policy:"):
            continue
        manifest = root / packs_rel / name / config.PACK_FILE
        if not manifest.is_file() and name in config.CONTRIB_PACKS:
            contrib_manifest = root / layout.packs_contrib_rel / name / config.PACK_FILE
            if contrib_manifest.is_file():
                manifest = contrib_manifest
        hint = f"Run `python {cli_rel} init --packs {name}`."
        if manifest.is_file():
            installed = True
            detail = manifest.relative_to(root).as_posix()
            if not external and not is_canonical:
                try:
                    pack = config.load_pack(root, name, layout=layout)
                except ConfigError as exc:
                    installed = False
                    detail = str(exc)
                else:
                    missing: list[str] = []
                    for prov in active_providers:
                        cap = dialect.get_dialect(prov).capabilities
                        if prov == "codex" or (prov == "claude" and layout == config.DOTDIR_LAYOUT):
                            for rule in pack.rules:
                                rule_path = f"{cap.pack_rules_dir}/{Path(rule).name}"
                                if not (root / rule_path).is_file():
                                    missing.append(rule_path)
                        for skill in pack.skills:
                            skill_path = f"{cap.skills_dir}/{skill}/SKILL.md"
                            if skill_path not in missing and not (root / skill_path).is_file():
                                missing.append(skill_path)
                        for agent in pack.agents:
                            agent_path = f"{cap.agents_dir}/{agent}{cap.agent_ext}"
                            if not (root / agent_path).is_file():
                                missing.append(agent_path)
                    if missing:
                        installed = False
                        detail = f"missing pack item(s): {', '.join(missing)}"
        elif harness_root is not None and harness_layout is not None:
            ext_manifest = harness_root / harness_layout.packs_rel / name / config.PACK_FILE
            if not ext_manifest.is_file() and name in config.CONTRIB_PACKS:
                ext_manifest = (
                    harness_root / harness_layout.packs_contrib_rel / name / config.PACK_FILE
                )
            if ext_manifest.is_file():
                installed = True
                detail = f"external:{ext_manifest.relative_to(harness_root).as_posix()}"
            else:
                installed = False
                detail = (
                    f"enabled in {cfg_rel} but "
                    f"{packs_rel.as_posix()}/{name}/{config.PACK_FILE} is missing"
                )
        else:
            installed = False
            detail = (
                f"enabled in {cfg_rel} but "
                f"{packs_rel.as_posix()}/{name}/{config.PACK_FILE} is missing"
            )
        checks.append(
            Check(
                f"pack:{name}",
                installed,
                detail,
                "" if installed else hint,
            )
        )
    return checks


def _lenient_profile_and_skills(target: Path) -> tuple[int | None, tuple[str, ...]]:
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None, ()
    project = data.get("project")
    raw_profile = (
        cast(dict[str, object], project).get("profile") if isinstance(project, dict) else None
    )
    profile = (
        raw_profile
        if not isinstance(raw_profile, bool)
        and isinstance(raw_profile, int)
        and raw_profile in config.VALID_PROFILES
        else None
    )
    skills_tbl = data.get("skills")
    raw_skills = (
        cast(dict[str, object], skills_tbl).get("enabled") if isinstance(skills_tbl, dict) else None
    )
    if not isinstance(raw_skills, list):
        return profile, ()
    skills = tuple(
        dict.fromkeys(
            item
            for item in cast(list[object], raw_skills)
            if isinstance(item, str) and config.PACK_ITEM_RE.fullmatch(item) is not None
        )
    )
    return profile, skills


def check_selected_skills(
    root: Path,
    cfg: HarnessConfig | None,
    target: Path,
    *,
    external: bool = False,
    provider: str | None = None,
    name: str = "selected-skills",
    harness_root: Path | None = None,
) -> Check:
    """Verify skills declared by [project].profile and [skills].enabled (with requires_skills)."""
    if external:
        return Check(name, True, "external mode (selected skills from harness root)")
    if (root / "plugin" / "plugin.json").is_file():
        return Check(name, True, "canonical plugin repository")
    profile, skills = (
        (cfg.profile, cfg.skills) if cfg is not None else _lenient_profile_and_skills(target)
    )
    if profile is None and not skills:
        return Check(name, True, "no profile or extra skills configured")

    layout = config.detect_layout(root)
    cli_rel = (layout.runtime_rel / "cli.py").as_posix()
    catalog_rel = layout.catalog_rel.as_posix()
    catalog_path = root / layout.catalog_rel
    harness_layout = config.detect_layout(harness_root) if harness_root is not None else None
    harness_catalog_path = (
        (harness_root / harness_layout.catalog_rel)
        if (harness_root is not None and harness_layout is not None)
        else None
    )
    if catalog_path.is_file() or (
        harness_catalog_path is not None and harness_catalog_path.is_file()
    ):
        cat_root = root if catalog_path.is_file() else cast(Path, harness_root)
        cat_layout = layout if catalog_path.is_file() else cast(config.Layout, harness_layout)
        try:
            cat = config.load_catalog(cat_root, layout=cat_layout)
        except ConfigError as exc:
            return Check(
                name,
                False,
                str(exc),
                f"Restore {catalog_rel} (`python {cli_rel} init --force`).",
            )
        seed_skills = (
            list(cat.profiles[profile].skills)
            if (profile is not None and profile in cat.profiles)
            else []
        )
        seed_skills.extend(skills)
        expected = list(dict.fromkeys(seed_skills))
        seen = set(expected)
        idx = 0
        while idx < len(expected):
            slug = expected[idx]
            idx += 1
            entry = cat.skills.get(slug)
            if entry is None:
                continue
            for req in entry.requires_skills:
                if req not in seen:
                    seen.add(req)
                    expected.append(req)
    else:
        seed_skills = list(DEFAULT_PROFILE_SKILLS.get(profile, ())) if profile is not None else []
        seed_skills.extend(skills)
        expected = list(dict.fromkeys(seed_skills))

    active_provider = (
        _active_providers(root, cfg=cfg, target=target)[0] if provider is None else provider
    )
    skills_dir = dialect.get_dialect(active_provider).capabilities.skills_dir
    missing = [
        f"{skills_dir}/{slug}/SKILL.md"
        for slug in expected
        if not (root / skills_dir / slug / "SKILL.md").is_file()
    ]
    if missing:
        return Check(
            name,
            False,
            f"missing selected skill(s): {', '.join(missing)}",
            f"Run `python {cli_rel} init --force` to restore selected skills.",
        )
    return Check(name, True, f"{len(expected)} selected skill(s) present")


def _probe(name: str, command: Sequence[str], runner: Runner) -> Check:
    result = runner(command, PROBE_TIMEOUT)
    if result.returncode == 0:
        return Check(name, True, _first_line(result.output))
    if STALE_SHIM in result.output.lower():
        return Check(
            name,
            False,
            "stale virtual-environment shim (failed to canonicalize script path)",
            "Run `uv sync --reinstall`, then run the doctor again.",
        )
    return Check(
        name,
        False,
        f"probe failed with exit code {result.returncode}: {_first_line(result.output)}",
        "Repair or reinstall the tool, then run the doctor again.",
    )


def _uv_tool(gate: config.Gate) -> str | None:
    command = gate.command
    if gate.group != "harness" or len(command) < 3 or command[:2] != ("uv", "run"):
        return None
    tool = next((part for part in command[2:] if not part.startswith("-")), "")
    return tool if tool in HARNESS_TOOLS else None


def diagnose(
    cfg: HarnessConfig,
    *,
    runner: Runner = verify.subprocess_runner,
    which: Which = shutil.which,
    root: Path = REPO_ROOT,
) -> tuple[Check, ...]:
    """Gate executables on PATH, plus uv/.venv/tool probes for `harness` gates run via uv."""
    checks: list[Check] = []
    executables = sorted({gate.command[0] for gate in cfg.gates if gate.command[0] != "python"})
    resolved = {name: which(name) for name in executables}
    for name in executables:
        path = resolved[name]
        checks.append(
            Check(
                f"executable:{name}",
                path is not None,
                path or "not found on PATH",
                f"Install `{name}` or fix the gate command." if path is None else "",
            )
        )

    tools = sorted({tool for gate in cfg.gates if (tool := _uv_tool(gate))})
    if not tools or resolved.get("uv") is None:
        return tuple(checks)

    checks.append(_probe("uv", ("uv", "--version"), runner))
    venv_exists = (root / ".venv").is_dir()
    checks.append(
        Check(
            "venv",
            venv_exists,
            str(root / ".venv") if venv_exists else ".venv is missing",
            "" if venv_exists else "Run `uv sync` to create the harness development environment.",
        )
    )
    if venv_exists:
        for tool in tools:
            checks.append(_probe(tool, ("uv", "run", "--no-sync", tool, "--version"), runner))
    return tuple(checks)


def _resolve_mcp_catalog(
    root: Path,
    layout: config.Layout,
    *,
    harness_root: Path | None = None,
) -> tuple[Path, config.Layout]:
    fallback_root = REPO_ROOT if harness_root is None else harness_root
    repo_layout = config.detect_layout(fallback_root)
    if (root / layout.mcp_catalog_rel).is_file():
        return root, layout
    if (fallback_root / repo_layout.mcp_catalog_rel).is_file():
        return fallback_root, repo_layout
    return root, layout


def _check_codex_security(root: Path) -> tuple[Check, ...]:
    capabilities = dialect.get_dialect("codex").capabilities
    config_rel = capabilities.config_toml_rel
    rules_rel = capabilities.execpolicy_rel
    assert config_rel is not None and rules_rel is not None
    path = root / config_rel
    checks: list[Check] = []
    hook_config_problem = ""
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        hook_config_problem = f"{config_rel}: expected a regular file"
        checks.append(Check("codex-env-policy", False, f"{config_rel}: expected a regular file"))
    else:
        try:
            if path.stat().st_size > mcp_catalog.MAX_LOCKFILE_BYTES:
                raise ValueError("config exceeds size limit")
            data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            hook_config_problem = f"{config_rel}: cannot read valid TOML"
            checks.append(Check("codex-env-policy", False, f"{config_rel}: cannot read valid TOML"))
        else:
            invalid_hook = config.disabled_codex_hook_setting(data.get("features"))
            if invalid_hook is not None:
                hook_config_problem = (
                    f"{config_rel}: {invalid_hook} must enable hooks without duplicate aliases"
                )
            policy = data.get("shell_environment_policy")
            excludes = (
                cast(dict[str, object], policy).get("ignore_default_excludes")
                if isinstance(policy, dict)
                else None
            )
            safe = excludes is False
            setting = "shell_environment_policy.ignore_default_excludes"
            checks.append(
                Check(
                    "codex-env-policy",
                    True,
                    f"{setting} = false"
                    if safe
                    else f"{setting} should be false to filter credentials",
                    "" if safe else f"Review {config_rel} and set {setting} = false.",
                    warn=not safe,
                )
            )
    if (root / ".codex").is_symlink():
        errors = [".codex: configuration directory must not be a symlink"]
    else:
        errors = check_structure.check_codex_execpolicy(root / rules_rel, root)
        if not errors:
            errors = check_tamper.verify_covered_file(root, rules_rel)
    checks.extend(
        (
            Check(
                "codex-execpolicy",
                not errors,
                "; ".join(errors) if errors else f"{rules_rel} valid",
            ),
            Check(
                "codex-hook-trust",
                not hook_config_problem,
                hook_config_problem or "Review project hook trust with /hooks in Codex.",
                warn=not hook_config_problem,
            ),
        )
    )
    return tuple(checks)


def check_mcp_configs(
    root: Path,
    *,
    include_user: bool = False,
    home_dir: Path | None = None,
    harness_root: Path | None = None,
) -> tuple[Check, ...]:
    """Passive, offline, read-only audit of existing MCP configs (never writes disk)."""
    if not mcp_catalog.has_mcp_configs(root, include_user=include_user, home_dir=home_dir):
        return ()

    layout = config.detect_layout(root)
    catalog_root, catalog_layout = _resolve_mcp_catalog(root, layout, harness_root=harness_root)
    try:
        catalog = mcp_catalog.load_mcp_catalog(catalog_root, layout=catalog_layout)
    except mcp_catalog.McpCatalogError as exc:
        cli_rel = (layout.runtime_rel / "cli.py").as_posix()
        return (
            Check(
                "mcp-audit:catalog",
                False,
                str(exc),
                f"Restore or fix {layout.mcp_catalog_rel.as_posix()} (`python {cli_rel} init`).",
            ),
        )

    findings = mcp_catalog.audit_mcp_configs(
        root,
        catalog,
        include_user=include_user,
        home_dir=home_dir,
    )
    if not findings:
        return (
            Check(
                "mcp-audit",
                True,
                "MCP config(s) audited passively with no policy violations",
            ),
        )
    return tuple(
        Check(
            f"mcp-audit:{finding.category}",
            finding.ok,
            f"{finding.path}: {finding.message}",
            finding.fix,
        )
        for finding in findings
    )


def check_mcp_schemas(
    root: Path,
    *,
    config_path: Path | None = None,
    harness_root: Path | None = None,
    payloads_dir: Path | None = None,
) -> tuple[Check, ...]:
    """Offline, fail-closed TOFU verification of remote `streamable-http` MCP schemas."""
    layout = _layout_for_config(root, config_path)
    catalog_root, catalog_layout = _resolve_mcp_catalog(root, layout, harness_root=harness_root)
    try:
        catalog = mcp_catalog.load_mcp_catalog(catalog_root, layout=catalog_layout)
    except mcp_catalog.McpCatalogError as exc:
        cli_rel = (layout.runtime_rel / "cli.py").as_posix()
        return (
            Check(
                "mcp-schemas",
                False,
                str(exc),
                f"Restore or fix {layout.mcp_catalog_rel.as_posix()} (`python {cli_rel} init`).",
            ),
        )

    lock_path = mcp_catalog.resolve_mcp_schemas_lock_path(root, layout=layout)
    try:
        results = mcp_catalog.verify_mcp_schemas(
            root,
            catalog=catalog,
            lock_path=lock_path,
            payloads_dir=payloads_dir,
            layout=layout,
        )
    except mcp_catalog.McpCatalogError as exc:
        lock_rel = lock_path.relative_to(root).as_posix()
        return (
            Check(
                "mcp-schemas",
                False,
                str(exc),
                f"Fix or regenerate {lock_rel} as a regular file <= 1 MiB.",
            ),
        )

    if not results:
        return (Check("mcp-schemas", True, "no remote streamable-http servers in catalog"),)

    checks: list[Check] = []
    for res in results:
        if res.status == "invalid_lock":
            checks.append(
                Check(
                    f"mcp-schema:{res.server_id}",
                    False,
                    res.detail,
                    "Fix or regenerate mcp-schemas.lock.json.",
                )
            )
        elif res.status == "drift":
            checks.append(
                Check(
                    f"mcp-schema:{res.server_id}",
                    False,
                    (
                        f"drift detected: expected={res.expected_sha256} "
                        f"observed={res.observed_sha256}"
                    ),
                    (
                        f"Review tool schema changes for `{res.server_id}` "
                        "before updating mcp-schemas.lock.json."
                    ),
                )
            )
        elif res.status == "verified":
            checks.append(
                Check(
                    f"mcp-schema:{res.server_id}",
                    True,
                    f"remote-tofu-sha256 ({res.expected_sha256})",
                )
            )
        else:
            checks.append(
                Check(
                    f"mcp-schema:{res.server_id}",
                    True,
                    "remote-https-unpinned (no TOFU snapshot in disk)",
                )
            )
    return tuple(checks)


def run_checks(
    *,
    runner: Runner = verify.subprocess_runner,
    which: Which = shutil.which,
    root: Path = REPO_ROOT,
    config_path: Path | None = None,
    version: Sequence[int] = (sys.version_info.major, sys.version_info.minor),
    executable: str = sys.executable,
    external: bool = False,
    include_user_mcp: bool = False,
    home_dir: Path | None = None,
    harness_root: Path | None = None,
    verify_mcp_schemas: bool = False,
    mcp_payloads_dir: Path | None = None,
) -> tuple[Check, ...]:
    target = config.resolve_config_path(root) if config_path is None else config_path
    effective_harness = REPO_ROOT if harness_root is None else harness_root
    harness_fallback = effective_harness if (external or harness_root is not None) else None
    cfg, config_check = load_config(target, harness_root=harness_fallback)
    providers = _active_providers(root, cfg=cfg, target=target)
    checks: list[Check] = [
        check_version(effective_harness),
    ]
    release_tag = check_release_tag(root, runner, which)
    if release_tag is not None:
        checks.append(release_tag)
    checks.extend(
        (
            check_python(version, executable),
            config_check,
        )
    )
    if external:
        checks.append(Check("hooks", True, "external mode (no local hooks required)"))
        checks.append(check_core_bundle(root, external=True))
    else:
        for prov in providers:
            checks.append(
                check_hooks_file(root, provider=prov, name=_check_name("hooks", prov, providers))
            )
        for prov in providers:
            checks.append(
                check_core_bundle(
                    root, provider=prov, name=_check_name("core-bundle", prov, providers)
                )
            )
    checks.append(check_local_agents(root, providers=providers))
    if not external and "claude" in providers and (root / ".claude" / "rules").is_dir():
        rule_errors = check_structure.check_claude_rules(root)
        checks.append(
            Check(
                _check_name("rules", "claude", providers),
                not rule_errors,
                "valid .claude/rules/ tree" if not rule_errors else "; ".join(rule_errors[:3]),
                "" if not rule_errors else "Fix invalid frontmatter or size in .claude/rules/.",
            )
        )
    if not external and "codex" in providers:
        checks.extend(_check_codex_security(root))
    checks += check_packs(
        root,
        cfg.packs if cfg is not None else enabled_packs(target),
        harness_root=harness_fallback,
        external=external,
        providers=providers,
    )
    profile, selected_skills = (
        (cfg.profile, cfg.skills) if cfg is not None else _lenient_profile_and_skills(target)
    )
    if (
        not external
        and not (root / "plugin" / "plugin.json").is_file()
        and (profile is not None or selected_skills)
    ):
        for prov in providers:
            checks.append(
                check_selected_skills(
                    root,
                    cfg,
                    target,
                    external=external,
                    provider=prov,
                    name=_check_name("selected-skills", prov, providers),
                    harness_root=harness_fallback,
                )
            )
    if cfg is not None:
        if cfg.ecosystem.role:
            checks.append(check_ecosystem(root, cfg))
        checks += diagnose(cfg, runner=runner, which=which, root=root)
    checks.extend(
        check_mcp_configs(
            root,
            include_user=include_user_mcp,
            home_dir=home_dir,
            harness_root=harness_fallback,
        )
    )
    if verify_mcp_schemas:
        checks.extend(
            check_mcp_schemas(
                root,
                config_path=target,
                harness_root=harness_fallback,
                payloads_dir=mcp_payloads_dir,
            )
        )
    return tuple(checks)


def render(checks: Sequence[Check]) -> str:
    lines: list[str] = []
    for check in checks:
        status = "WARN" if (check.ok and check.warn) else ("PASS" if check.ok else "FAIL")
        lines.append(f"[{status}] {check.name}: {check.detail}")
        if check.hint:
            lines.append(f"  Fix: {check.hint}")
    lines.append("DOCTOR PASSED" if all(check.ok for check in checks) else "DOCTOR FAILED")
    return "\n".join(lines)


def main(
    argv: Sequence[str] | None = None,
    runner: Runner = verify.subprocess_runner,
    which: Which = shutil.which,
    root: Path = REPO_ROOT,
    config_path: Path | None = None,
    *,
    home_dir: Path | None = None,
    harness_root: Path | None = None,
) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="doctor.py", add_help=False)
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--include-user-mcp", action="store_true")
    parser.add_argument("--verify-mcp-schemas", action="store_true")
    parser.add_argument("--mcp-payloads-dir", type=Path, default=None)
    usage = (
        "usage: doctor.py [--repo-root DIR] [--config PATH] "
        "[--include-user-mcp] [--verify-mcp-schemas] [--mcp-payloads-dir DIR]"
    )
    try:
        parsed, unknown = parser.parse_known_args(args)
    except SystemExit:
        print(usage)
        return 1
    if unknown:
        print(usage)
        return 1
    effective_root = root if parsed.repo_root is None else parsed.repo_root
    effective_harness = REPO_ROOT if harness_root is None else harness_root
    effective_config = config_path if parsed.config is None else parsed.config
    if effective_config is None and parsed.repo_root is not None:
        effective_config = config.resolve_config_path(effective_root)
    effective_layout = _layout_for_config(effective_root, effective_config)
    external = (parsed.repo_root is not None or parsed.config is not None) and (
        effective_root.resolve() != effective_harness.resolve()
        or not (effective_root / effective_layout.core_rel).is_file()
    )
    checks = run_checks(
        runner=runner,
        which=which,
        root=effective_root,
        config_path=effective_config,
        external=external,
        include_user_mcp=bool(parsed.include_user_mcp),
        home_dir=home_dir,
        harness_root=harness_root,
        verify_mcp_schemas=bool(parsed.verify_mcp_schemas),
        mcp_payloads_dir=parsed.mcp_payloads_dir,
    )
    print(render(checks))
    return 0 if all(check.ok for check in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
