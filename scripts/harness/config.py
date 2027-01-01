"""Loader and schema validation for harness/core.toml + harness.toml (stdlib only).

harness/core.toml (harness-owned) holds the core gates and the controls baseline;
harness.toml (project-owned) holds project settings, opt-in packs and custom gates
(ADR-0011). Harness Python code remains stack-agnostic: projects configure data here.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import ClassVar, Literal, cast

REPO_ROOT = Path(__file__).resolve().parents[2]
CORE_RELATIVE = Path("harness") / "core.toml"
CORE_KEYS = frozenset({"controls", "gates", "subagent_routing"})
DEFAULT_TIMEOUT = 600
GROUPS = ("core", "harness", "stack")
SUPPORTED_PROVIDERS: tuple[str, ...] = ("antigravity", "claude", "codex")
CORE_PACKS = frozenset(
    {
        "python",
        "node",
        "web-ui",
        "web-bff",
        "terraform",
        "data-engineering",
        "data-contracts",
        "api-contracts",
        "ai-agents",
        "github",
    }
)
CONTRIB_PACKS = frozenset(
    {
        "azure-cloud",
        "databricks",
        "bi-pbip",
    }
)
POLICY_NAMES = frozenset({"research", "release"})
PACK_ALIASES: Mapping[str, str] = {
    "ai-engineering": "ai-agents",
    "chatbot-agents": "ai-agents",
    "research-guard": "policy:research",
    "release-craft": "policy:release",
}
SUPPORTED_PACKS = CORE_PACKS | CONTRIB_PACKS
CORE_AGENT_NAMES = frozenset(
    {
        "researcher",
        "planner",
        "implementer",
        "code-reviewer",
        "security-auditor",
    }
)
GLOBAL_AGENT_NAMES = CORE_AGENT_NAMES

TOP_LEVEL_KEYS = frozenset(
    {
        "project",
        "packs",
        "policies",
        "skills",
        "secrets",
        "untrusted",
        "code_risks",
        "comments",
        "determinism",
        "test_integrity",
        "controls",
        "gates",
        "subagent_routing",
        "agents",
        "init",
        "ecosystem",
        "audit",
        "gardening",
        "web_ui",
    }
)
PROJECT_KEYS = frozenset({"name", "profile", "providers"})
PACKS_KEYS = frozenset({"enabled"})
POLICIES_KEYS = frozenset({"research", "release"})
POLICY_ENTRY_KEYS = frozenset({"enabled"})
SKILLS_KEYS = frozenset({"enabled"})
AGENTS_KEYS = frozenset({"allow_override"})
INIT_KEYS = frozenset({"skip_templates"})
INIT_TEMPLATE_NAMES = ("anti-patterns", "product", "structure", "tech")
ECOSYSTEM_KEYS = frozenset(
    {
        "name",
        "role",
        "peers",
        "contracts",
        "control_repo",
        "owned_edges",
        "consumed_edges",
        "communicates_with",
        "conformance_profiles",
    }
)
ECOSYSTEM_ROLES = ("producer", "consumer", "peer", "hybrid")
CONTRACT_PREFIXES = ("contracts/", "schemas/")
SECRETS_KEYS = frozenset({"extra_patterns", "exempt_paths", "safe_values", "safe_value_patterns"})
SCAN_KEYS = frozenset({"include", "exempt_paths"})
TEST_INTEGRITY_KEYS = frozenset({"include", "exempt_paths", "protected_fixtures"})
CONTROLS_KEYS = frozenset({"required_gates", "required_guards"})
SUBAGENT_ROUTING_KEYS = frozenset(
    {
        "heavy_model_tokens",
        "heavy_swarm_tokens",
        "light_claude_tokens",
        "light_antigravity_models",
        "light_antigravity_tokens",
        "light_swarm_unconditional_tokens",
        "light_swarm_tiered_tokens",
        "light_swarm_allowed_tiers",
    }
)
SUBAGENT_TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SUBAGENT_SUBTOKEN_RE = re.compile(r"[a-z0-9]+")
PATTERN_KEYS = frozenset({"name", "regex"})
GATE_KEYS = frozenset({"name", "command", "hint", "fast", "group", "timeout", "requires_glob"})
GATE_REQUIRED = ("name", "command", "hint", "group")
PACKS_RELATIVE = Path("harness") / "packs"
PACKS_CONTRIB_RELATIVE = Path("harness") / "packs-contrib"
POLICIES_RELATIVE = Path("harness") / "policies"
PACK_FILE = "pack.toml"
POLICY_FILE = "policy.toml"
PACK_TOP_KEYS = frozenset({"pack", "gates", "hooks"})
POLICY_TOP_KEYS = frozenset({"policy", "pack", "gates", "hooks"})
PACK_META_KEYS = frozenset({"name", "description", "rules", "skills", "agents", "recommended_mcps"})
PACK_ITEM_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PACK_HOOK_KEYS = frozenset({"event", "command", "timeout", "matcher"})
PACK_HOOK_EVENTS = (
    "PreToolUse",
    "PostToolUse",
    "SessionStart",
    "PreInvocation",
    "PostInvocation",
    "Stop",
)
DEFAULT_HOOK_TIMEOUT = 30
AUDIT_KEYS = frozenset({"exceptions"})
AUDIT_EXCEPTION_KEYS = frozenset(
    {"id", "reason", "expires_at", "package", "only_when_unfixed", "adr"}
)
AUDIT_EXCEPTION_REQUIRED = ("id", "reason", "expires_at")
AUDIT_ID_RE = re.compile(
    r"^(?:CVE-\d{4}-\d{4,}|GHSA-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}|PYSEC-\d{4}-\d+)$"
)
AUDIT_PACKAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
AUDIT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AUDIT_MIN_REASON_LEN = 10
AUDIT_ADR_PREFIX = "docs/adr/"
GARDENING_KEYS = frozenset(
    {
        "prod_include",
        "prod_exclude",
        "window_days",
        "zero_audit_days",
        "top_hotspots",
        "gardening_branch_prefixes",
        "max_files_per_commit",
        "max_lines_per_commit",
        "baseline",
        "cross_repo",
        "runtime_snapshot",
    }
)
GARDENING_BASELINE_KEYS = frozenset({"max_waivers", "max_suppressions", "max_boundary_exceptions"})
DEFAULT_FROZEN_PATHS: tuple[str, ...] = (
    "contracts/**",
    "schemas/**",
    "openapi*.json",
    "openapi*.yaml",
    "proto/**",
    "*.schema.json",
    "*.sha256",
)
GARDENING_CROSS_REPO_KEYS = frozenset(
    {"frozen_paths", "public_export_modules", "wire_snapshot_cmd"}
)
GARDENING_RUNTIME_SNAPSHOT_KEYS = frozenset({"enabled", "command", "timeout_seconds"})
PYTHON_MODULE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
GARDENING_BRANCH_PREFIX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$")
DEFAULT_GARDENING_BRANCH_PREFIXES = ("gardening/",)
DEFAULT_PROD_EXCLUDE: tuple[str, ...] = (
    # Infra, build, vendor, cache, and harness directories
    ".git/**",
    ".venv/**",
    "venv/**",
    "node_modules/**",
    "dist/**",
    "build/**",
    "__pycache__/**",
    ".pytest_cache/**",
    ".ruff_cache/**",
    ".mypy_cache/**",
    ".harness/**",
    "harness.toml",
    ".agents/**",
    ".claude/**",
    ".codex/**",
    # Tests
    "tests/**",
    "test/**",
    "**/tests/**",
    "**/test/**",
    "**/__tests__/**",
    "**/*.test.*",
    "**/*.spec.*",
    "**/test_*.py",
    "**/*_test.py",
    # Documentation, specs, lockfiles, and generated artifacts
    "docs/**",
    "specs/**",
    "*.lock",
    "**/*.lock",
    "package-lock.json",
    "**/package-lock.json",
    "pnpm-lock.yaml",
    "**/pnpm-lock.yaml",
    "yarn.lock",
    "**/yarn.lock",
    "*.min.js",
    "**/*.min.js",
    "*.min.css",
    "**/*.min.css",
    "**/*.generated.*",
    "**/*.pb.py",
    "**/*.pb.ts",
)
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
CATALOG_RELATIVE = Path("harness") / "catalog.toml"
SKILL_REGIMES = ("core", "profile", "constellation", "standalone", "meta")
VALID_PROFILES = (1, 2, 3)
CATALOG_TOP_KEYS = frozenset({"profiles", "packs", "skills"})
CATALOG_PROFILE_KEYS = frozenset({"name", "description", "skills"})
CATALOG_PACK_KEYS = frozenset({"category"})
CATALOG_SKILL_KEYS = frozenset(
    {
        "regime",
        "min_profile",
        "group",
        "requires_skills",
        "composes_with",
        "tags",
        "detect_hints",
        "external_requirements",
    }
)


class ConfigError(ValueError):
    """harness.toml/.harness/config.toml or core.toml is missing or does not match the schema."""


@dataclass(frozen=True, slots=True)
class Layout:
    """Physical path layout for a canonical source repository or a `.harness/` consumer."""

    name: Literal["source", "dotdir"]
    runtime_rel: Path
    core_rel: Path
    config_rel: Path
    baseline_rel: Path
    catalog_rel: Path
    packs_rel: Path
    mcp_catalog_rel: Path = Path("harness") / "mcp-catalog.toml"
    packs_contrib_rel: Path = Path("harness") / "packs-contrib"
    policies_rel: Path = Path("harness") / "policies"


SOURCE_LAYOUT = Layout(
    name="source",
    runtime_rel=Path("scripts") / "harness",
    core_rel=Path("harness") / "core.toml",
    config_rel=Path("harness.toml"),
    baseline_rel=Path("harness") / "baseline.json",
    catalog_rel=Path("harness") / "catalog.toml",
    packs_rel=Path("harness") / "packs",
    mcp_catalog_rel=Path("harness") / "mcp-catalog.toml",
    packs_contrib_rel=Path("harness") / "packs-contrib",
    policies_rel=Path("harness") / "policies",
)

DOTDIR_LAYOUT = Layout(
    name="dotdir",
    runtime_rel=Path(".harness") / "runtime",
    core_rel=Path(".harness") / "core.toml",
    config_rel=Path(".harness") / "config.toml",
    baseline_rel=Path(".harness") / "baseline.json",
    catalog_rel=Path(".harness") / "catalog.toml",
    packs_rel=Path(".harness") / "packs",
    mcp_catalog_rel=Path(".harness") / "mcp-catalog.toml",
    packs_contrib_rel=Path(".harness") / "packs",
    policies_rel=Path(".harness") / "policies",
)


def _same_path(first: Path, second: Path) -> bool:
    try:
        return first.resolve() == second.resolve()
    except OSError:
        return first == second


def _is_dotdir_runtime_dir(path: Path) -> bool:
    if path.parts[-2:] == (".harness", "runtime"):
        return True
    try:
        return path.resolve().parts[-2:] == (".harness", "runtime")
    except OSError:
        return False


def _validate_explicit_repo_root(raw: str | Path, *, source_label: str) -> Path:
    if isinstance(raw, str) and not raw.strip():
        raise ValueError(f"{source_label} must not be empty")
    candidate = Path(raw)
    if candidate.is_symlink() or os.path.islink(candidate):
        raise ValueError(f"{source_label} must not be a symlink: `{raw}`")
    if not candidate.exists():
        raise ValueError(f"{source_label} does not exist: `{raw}`")
    if not candidate.is_dir():
        raise ValueError(f"{source_label} is not a directory: `{raw}`")
    return candidate.resolve()


def configured_codex_home(
    env: Mapping[str, str] | None = None, *, resolve: bool = True
) -> Path | None:
    raw = (os.environ if env is None else env).get("CODEX_HOME", "").strip()
    if not raw:
        return None
    path = Path(os.path.abspath(Path(raw).expanduser()))
    return path.resolve() if resolve else path


def codex_home_paths(env: Mapping[str, str] | None = None) -> tuple[Path, ...]:
    default = Path.home() / ".codex"
    configured = configured_codex_home(env, resolve=False)
    roots = (default, configured) if configured is not None else (default,)
    return tuple(dict.fromkeys(path for root in roots for path in (root, root.resolve())))


def disabled_codex_hook_setting(features: object) -> str | None:
    if not isinstance(features, dict):
        return None
    values = cast(dict[str, object], features)
    for name in ("hooks", "codex_hooks"):
        if name in values and values[name] is not True:
            return f"features.{name}"
    # Codex treats the legacy spelling as an alias for the same field.
    if "hooks" in values and "codex_hooks" in values:
        return "features.codex_hooks"
    return None


def _codex_local_path(path: Path) -> Path:
    local = path.absolute()
    if any(directory.is_symlink() for directory in (local, *local.parents)):
        raise ValueError("Codex project path traverses a symlink")
    return local


def _codex_repo_root(cwd: Path) -> Path:
    local = _codex_local_path(cwd)
    for directory in (local, *local.parents):
        markers = tuple(directory / label for label in (".harness", ".codex", ".git"))
        for marker in markers:
            if marker.is_symlink():
                raise ValueError(f"Codex repository marker {marker.name} is a symlink")
        if any(marker.is_dir() for marker in markers) or (directory / ".git").is_file():
            return directory.resolve()
    return local.resolve()


def resolve_repo_root(
    explicit: Path | None = None,
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    provider: str = "",
) -> Path:
    """Resolve the explicit target or the project root for the active provider."""
    if explicit is not None:
        if provider == "codex":
            _codex_local_path(explicit)
        return _validate_explicit_repo_root(explicit, source_label="--repo-root")
    if provider == "codex":
        return _codex_repo_root(Path.cwd() if cwd is None else cwd)
    effective_env = os.environ if env is None else env
    env_dir = effective_env.get("CLAUDE_PROJECT_DIR", "").strip()
    if env_dir:
        return _validate_explicit_repo_root(env_dir, source_label="CLAUDE_PROJECT_DIR")
    effective_cwd = (Path.cwd() if cwd is None else cwd).resolve()
    if (
        effective_cwd.name == ".agents"
        and (effective_cwd.parent / ".agents").resolve() == effective_cwd
    ):
        return effective_cwd.parent
    return effective_cwd


def detect_layout(root: Path = REPO_ROOT, *, script_dir: Path | None = None) -> Layout:
    """Detect whether `root` uses the canonical source layout or the `.harness/` consumer layout."""
    effective_script_dir = (
        script_dir
        if script_dir is not None
        else (Path(__file__).resolve().parent if _same_path(root, REPO_ROOT) else None)
    )
    if effective_script_dir is not None and _is_dotdir_runtime_dir(effective_script_dir):
        return DOTDIR_LAYOUT
    dotdir = root / ".harness"
    if (
        (dotdir / "core.toml").is_file()
        or (dotdir / "config.toml").is_file()
        or (dotdir / "runtime").is_dir()
        or (dotdir / "project").is_dir()
        or (dotdir / "baseline.json").is_file()
    ):
        return DOTDIR_LAYOUT
    return SOURCE_LAYOUT


def resolve_config_path(root: Path, explicit: Path | None = None) -> Path:
    """Resolve the active project config path under `root`, honoring an explicit override."""
    if explicit is not None:
        return explicit
    dotdir_cfg = root / DOTDIR_LAYOUT.config_rel
    if dotdir_cfg.is_file():
        return dotdir_cfg
    legacy_cfg = root / SOURCE_LAYOUT.config_rel
    if legacy_cfg.is_file():
        return legacy_cfg
    return root / detect_layout(root).config_rel


CONFIG_PATH = resolve_config_path(REPO_ROOT)


@dataclass(frozen=True, slots=True)
class Gate:
    name: str
    command: tuple[str, ...]
    hint: str
    group: str
    fast: bool = False
    timeout: int = DEFAULT_TIMEOUT
    requires_glob: str = ""


@dataclass(frozen=True, slots=True)
class SecretPattern:
    name: str
    regex: re.Pattern[str]


@dataclass(frozen=True, slots=True)
class ScanSettings:
    """Which paths a file scanner inspects. Empty `include` means the whole repository."""

    include: tuple[str, ...] = ()
    exempt_paths: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TestIntegritySettings:
    """Scope and opt-in protected fixtures read from [test_integrity]."""

    include: tuple[str, ...] = ()
    exempt_paths: tuple[str, ...] = ()
    protected_fixtures: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ControlsBaseline:
    """The gates and guards the repository refuses to lose."""

    required_gates: tuple[str, ...] = ()
    required_guards: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SubagentRoutingConfig:
    """Declarative model classification lists used by `guards.subagent_routing` (SEC-08)."""

    heavy_model_tokens: tuple[str, ...] = ("fable", "opus", "pro")
    heavy_swarm_tokens: tuple[str, ...] = (
        "opus",
        "pro",
        "fable",
        "carbon",
        "orchestrator",
        "argon",
        "xhigh",
        "extra",
    )
    light_claude_tokens: tuple[str, ...] = ("haiku", "sonnet")
    # This provider default is built in; the sealed core.toml requires no new routing key.
    light_codex_tokens: ClassVar[tuple[str, ...]] = ("luna", "terra", "sol", "mini")
    light_antigravity_models: tuple[str, ...] = ("flash", "flash_lite", "flash-lite")
    light_antigravity_tokens: tuple[str, ...] = ("flash", "helium")
    light_swarm_unconditional_tokens: tuple[str, ...] = ("helium", "flash", "hydrogen", "haiku")
    light_swarm_tiered_tokens: tuple[str, ...] = ("neon", "sonnet")
    light_swarm_allowed_tiers: tuple[str, ...] = ("low", "medium")


@dataclass(frozen=True, slots=True)
class EcosystemSettings:
    """Declarative multi-repo topology and contract paths read from [ecosystem]."""

    name: str = ""
    role: str = ""
    peers: tuple[str, ...] = ()
    contracts: tuple[str, ...] = ()
    control_repo: str = ""
    owned_edges: tuple[str, ...] = ()
    consumed_edges: tuple[str, ...] = ()
    communicates_with: tuple[str, ...] = ()
    conformance_profiles: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AuditException:
    """Declarative temporary waiver for a known dependency advisory."""

    id: str
    reason: str
    expires_at: date
    package: str = ""
    only_when_unfixed: bool = True
    adr: str = ""


@dataclass(frozen=True, slots=True)
class AuditSettings:
    """Validated dependency audit exception settings read from [audit]."""

    exceptions: tuple[AuditException, ...] = ()


@dataclass(frozen=True, slots=True)
class GardeningBaseline:
    """Optional shrink-only ceilings declared in [gardening.baseline]."""

    max_waivers: int | None = None
    max_suppressions: int | None = None
    max_boundary_exceptions: int | None = None


@dataclass(frozen=True, slots=True)
class GardeningCrossRepoSettings:
    """Cross-repo contract shielding settings read from [gardening.cross_repo]."""

    frozen_paths: tuple[str, ...] = DEFAULT_FROZEN_PATHS
    public_export_modules: tuple[str, ...] = ()
    wire_snapshot_cmd: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class GardeningRuntimeSnapshotSettings:
    """Opt-in offline runtime snapshot settings read from [gardening.runtime_snapshot]."""

    enabled: bool = False
    command: tuple[str, ...] = ()
    timeout_seconds: int = 30


@dataclass(frozen=True, slots=True)
class GardeningSettings:
    """Opt-in Code Gardening settings read from [gardening]."""

    prod_include: tuple[str, ...] = ()
    prod_exclude: tuple[str, ...] = ()
    window_days: int = 30
    zero_audit_days: int = 7
    top_hotspots: int = 15
    gardening_branch_prefixes: tuple[str, ...] = DEFAULT_GARDENING_BRANCH_PREFIXES
    max_files_per_commit: int = 4
    max_lines_per_commit: int = 100
    baseline: GardeningBaseline = GardeningBaseline()
    cross_repo: GardeningCrossRepoSettings = field(default_factory=GardeningCrossRepoSettings)
    runtime_snapshot: GardeningRuntimeSnapshotSettings = field(
        default_factory=GardeningRuntimeSnapshotSettings
    )


@dataclass(frozen=True, slots=True)
class PoliciesConfig:
    """Opt-in declarative cross-cutting policies configured under [policies]."""

    research: bool = False
    release: bool = False


@dataclass(frozen=True, slots=True)
class HarnessConfig:
    project_name: str
    exempt_paths: tuple[str, ...]
    extra_patterns: tuple[SecretPattern, ...]
    gates: tuple[Gate, ...]
    packs: tuple[str, ...] = ()
    policies: PoliciesConfig = PoliciesConfig()
    profile: int | None = None
    skills: tuple[str, ...] = ()
    safe_values: tuple[str, ...] = ()
    safe_value_patterns: tuple[re.Pattern[str], ...] = ()
    untrusted: ScanSettings = ScanSettings()
    code_risks: ScanSettings = ScanSettings()
    comments: ScanSettings = ScanSettings()
    determinism: ScanSettings = ScanSettings()
    test_integrity: TestIntegritySettings = TestIntegritySettings()
    controls: ControlsBaseline = ControlsBaseline()
    subagent_routing: SubagentRoutingConfig = SubagentRoutingConfig()
    core_required_gates: tuple[str, ...] = ()
    agents_allow_override: tuple[str, ...] = ()
    init_skip_templates: tuple[str, ...] = ()
    ecosystem: EcosystemSettings = EcosystemSettings()
    audit: AuditSettings = AuditSettings()
    gardening: GardeningSettings = GardeningSettings()
    providers: tuple[str, ...] = ("antigravity",)


@dataclass(frozen=True, slots=True)
class ProfileEntry:
    """Profile definition read from harness/catalog.toml."""

    level: int
    name: str
    description: str
    skills: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SkillEntry:
    """Skill metadata and graph edges read from harness/catalog.toml."""

    name: str
    regime: str
    min_profile: int = 1
    group: str = ""
    requires_skills: tuple[str, ...] = ()
    composes_with: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    detect_hints: tuple[str, ...] = ()
    external_requirements: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CatalogPackEntry:
    """Pack category entry read from harness/catalog.toml."""

    name: str
    category: str


@dataclass(frozen=True, slots=True)
class Catalog:
    """Validated declarative catalog read from harness/catalog.toml."""

    profiles: dict[int, ProfileEntry]
    packs: dict[str, CatalogPackEntry]
    skills: dict[str, SkillEntry]


@dataclass(frozen=True, slots=True)
class PackHook:
    """One extra Antigravity hook handler a pack asks `cli.py init` to register."""

    event: str
    command: str
    timeout: int = DEFAULT_HOOK_TIMEOUT
    matcher: str = ""


@dataclass(frozen=True, slots=True)
class Pack:
    """An opt-in stack pack read from harness/packs/<name>/pack.toml."""

    name: str
    description: str
    root: Path
    rules: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    gates: tuple[Gate, ...] = ()
    hooks: tuple[PackHook, ...] = ()
    recommended_mcps: tuple[str, ...] = ()


def _table(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a table")
    return cast(dict[str, object], value)


def _check_keys(table: dict[str, object], allowed: frozenset[str], where: str) -> None:
    for key in table:
        if key not in allowed:
            raise ConfigError(
                f"{where}: unknown key `{key}` (allowed: {', '.join(sorted(allowed))})"
            )


def _str(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where} must be a non-empty string")
    return value


def _str_list(value: object, where: str, *, allow_empty: bool) -> tuple[str, ...]:
    items = cast(list[object], value) if isinstance(value, list) else None
    if items is None or not all(isinstance(i, str) and i for i in items):
        raise ConfigError(f"{where} must be a non-empty list of strings")
    if not items and not allow_empty:
        raise ConfigError(f"{where} must be a non-empty list of strings")
    return tuple(cast(list[str], items))


def _parse_gate(raw: object, index: int) -> Gate:
    table = _table(raw, f"gates[{index}]")
    label = f"gates[{index}]" + (
        f" ({table['name']})" if isinstance(table.get("name"), str) else ""
    )
    _check_keys(table, GATE_KEYS, label)
    for key in GATE_REQUIRED:
        if key not in table:
            raise ConfigError(f"{label}: missing required key `{key}`")
    group = _str(table["group"], f"{label}.group")
    if group not in GROUPS:
        raise ConfigError(f"{label}: group must be one of {', '.join(GROUPS)}; got `{group}`")
    fast = table.get("fast", False)
    if not isinstance(fast, bool):
        raise ConfigError(f"{label}.fast must be a boolean")
    timeout = table.get("timeout", DEFAULT_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
        raise ConfigError(f"{label}.timeout must be a positive integer (seconds)")
    requires_glob = ""
    if "requires_glob" in table:
        requires_glob = _str(table["requires_glob"], f"{label}.requires_glob")
    return Gate(
        name=_str(table["name"], f"{label}.name"),
        command=_str_list(table["command"], f"{label}.command", allow_empty=False),
        hint=_str(table["hint"], f"{label}.hint"),
        group=group,
        fast=fast,
        timeout=timeout,
        requires_glob=requires_glob,
    )


def _parse_patterns(value: object) -> tuple[SecretPattern, ...]:
    if not isinstance(value, list):
        raise ConfigError("secrets.extra_patterns must be a list of {name, regex} tables")
    patterns: list[SecretPattern] = []
    for index, raw in enumerate(cast(list[object], value)):
        where = f"secrets.extra_patterns[{index}]"
        table = _table(raw, where)
        _check_keys(table, PATTERN_KEYS, where)
        name = _str(table.get("name"), f"{where}.name")
        source = _str(table.get("regex"), f"{where}.regex")
        try:
            patterns.append(SecretPattern(name, re.compile(source)))
        except re.error as exc:
            raise ConfigError(f"{where}: invalid regex `{source}`: {exc}") from exc
    return tuple(patterns)


# Grammar of a project safe-value pattern: a literal prefix, then one positive character class
# (alphanumeric ranges within one range, `_ . /`, optional trailing `-`) with a bounded quantifier.
# It is matched before any `re.compile`, so a project can never declare a catastrophic or
# match-everything regex (`.*`, `(a|a)+$`, `[^@]*`, `[ -~]+`).
_SAFE_VALUE_PATTERN_GRAMMAR = re.compile(
    r"([A-Za-z0-9_.:/-]{4,64})"
    r"(\[(?:[a-z]-[a-z]|[A-Z]-[A-Z]|[0-9]-[0-9]|[A-Za-z0-9_./])+-?\])"
    r"(\+|\*|\{[0-9]{1,4}(?:,[0-9]{1,4})?\})"
)
# Prefixes of well-known token formats: a project may never declare them "safe".
_KNOWN_TOKEN_PREFIXES = (
    "eyJ",
    "sk-",
    "sk_live_",
    "sk_test_",
    "rk_live_",
    "ya29.",
    "glpat-",
    "xox",
    "ghp_",
    "gho_",
    "ghu_",
    "ghs_",
    "ghr_",
    "github_pat_",
    "AKIA",
    "ASIA",
    "AIza",
    "dapi",
    "npm_",
    "pypi-",
    "hf_",
    "shpat_",
    "whsec_",
    "sg.",
    "dop_v1_",
    "xapp-",
    "glsa_",
    "rk_test_",
)


def _parse_safe_value_patterns(value: object) -> tuple[re.Pattern[str], ...]:
    if not isinstance(value, list):
        raise ConfigError("secrets.safe_value_patterns must be a list of strings")
    compiled: list[re.Pattern[str]] = []
    for index, raw in enumerate(cast(list[object], value)):
        where = f"secrets.safe_value_patterns[{index}]"
        if not isinstance(raw, str):
            raise ConfigError(f"{where} must be a string")
        grammar = _SAFE_VALUE_PATTERN_GRAMMAR.fullmatch(raw)
        if grammar is None:
            raise ConfigError(
                f"{where} must be a literal prefix (4-64 chars of [A-Za-z0-9_.:/-]) followed by "
                "one [...] class and a +, *, {n} or {n,m} quantifier"
            )
        literal = grammar.group(1).lower()
        known = next(
            (
                p
                for p in _KNOWN_TOKEN_PREFIXES
                if literal.startswith(p.lower()) or p.lower().startswith(literal)
            ),
            None,
        )
        if known is not None:
            raise ConfigError(f"{where} starts with a known token prefix ({known})")
        try:
            compiled.append(
                re.compile(re.escape(grammar.group(1)) + grammar.group(2) + grammar.group(3))
            )
        except re.error as exc:
            raise ConfigError(f"{where} is not a valid regex: {exc}") from exc
    return tuple(compiled)


def _parse_policies(value: object) -> PoliciesConfig:
    if value is None:
        return PoliciesConfig()
    table = _table(value, "policies")
    _check_keys(table, POLICIES_KEYS, "policies")
    flags = {"research": False, "release": False}
    for policy_name in ("research", "release"):
        if policy_name not in table:
            continue
        sub = _table(table[policy_name], f"policies.{policy_name}")
        _check_keys(sub, POLICY_ENTRY_KEYS, f"policies.{policy_name}")
        enabled = sub.get("enabled", False)
        if not isinstance(enabled, bool):
            raise ConfigError(f"policies.{policy_name}.enabled must be a boolean")
        flags[policy_name] = enabled
    return PoliciesConfig(research=flags["research"], release=flags["release"])


def _parse_packs_and_aliases(
    value: object, policies: PoliciesConfig
) -> tuple[tuple[str, ...], PoliciesConfig]:
    table = _table(value, "packs")
    _check_keys(table, PACKS_KEYS, "packs")
    enabled = _str_list(table.get("enabled", []), "packs.enabled", allow_empty=True)
    resolved: list[str] = []
    research_enabled = policies.research
    release_enabled = policies.release
    valid_names = sorted(SUPPORTED_PACKS | frozenset(PACK_ALIASES))
    for pack in enabled:
        if pack in SUPPORTED_PACKS:
            if pack not in resolved:
                resolved.append(pack)
            continue
        mapped = PACK_ALIASES.get(pack)
        if mapped is None:
            raise ConfigError(
                f"packs.enabled: unsupported pack `{pack}` (supported: {', '.join(valid_names)})"
            )
        if mapped.startswith("policy:"):
            pol = mapped.split(":", 1)[1]
            if pol == "research":
                research_enabled = True
            elif pol == "release":
                release_enabled = True
        elif mapped not in resolved:
            resolved.append(mapped)
    return tuple(resolved), PoliciesConfig(research=research_enabled, release=release_enabled)


def _kebab_list(value: object, where: str) -> tuple[str, ...]:
    items = _str_list(value, where, allow_empty=True)
    for item in items:
        if PACK_ITEM_RE.fullmatch(item) is None:
            raise ConfigError(
                f"{where}: invalid identifier `{item}` (expected lowercase kebab-case)"
            )
    return tuple(dict.fromkeys(items))


def _unique_str_list(value: object, where: str) -> tuple[str, ...]:
    items = _str_list(value, where, allow_empty=True)
    for item in items:
        if not item.strip():
            raise ConfigError(f"{where} must be a list of non-empty strings")
    return tuple(dict.fromkeys(items))


def _parse_skills(value: object) -> tuple[str, ...]:
    table = _table(value, "skills")
    _check_keys(table, SKILLS_KEYS, "skills")
    return _kebab_list(table.get("enabled", []), "skills.enabled")


def _parse_profile(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value not in VALID_PROFILES:
        raise ConfigError("project.profile must be 1, 2 or 3")
    return value


def _parse_providers(value: object) -> tuple[str, ...]:
    if value is None:
        return ("antigravity",)
    if not isinstance(value, list):
        raise ConfigError("project.providers must be a non-empty list of strings")
    raw_items = cast(list[object], value)
    if not raw_items:
        raise ConfigError("project.providers must be a non-empty list of strings")
    seen: list[str] = []
    for item in raw_items:
        if not isinstance(item, str) or not item.strip():
            raise ConfigError("project.providers must be a non-empty list of strings")
        if item not in SUPPORTED_PROVIDERS:
            raise ConfigError(
                f"project.providers: unsupported provider `{item}` "
                f"(supported: {', '.join(SUPPORTED_PROVIDERS)})"
            )
        if item in seen:
            raise ConfigError(f"project.providers: duplicate provider `{item}`")
        seen.append(item)
    return tuple(seen)


def _parse_scan(value: object, where: str) -> ScanSettings:
    table = _table(value, where)
    _check_keys(table, SCAN_KEYS, where)
    return ScanSettings(
        include=_str_list(table.get("include", []), f"{where}.include", allow_empty=True),
        exempt_paths=_str_list(
            table.get("exempt_paths", []), f"{where}.exempt_paths", allow_empty=True
        ),
    )


def _parse_test_integrity(value: object) -> TestIntegritySettings:
    table = _table(value, "test_integrity")
    _check_keys(table, TEST_INTEGRITY_KEYS, "test_integrity")

    def _non_blank_list(field: str) -> tuple[str, ...]:
        where = f"test_integrity.{field}"
        items = _str_list(table.get(field, []), where, allow_empty=True)
        for item in items:
            if not item.strip():
                raise ConfigError(f"{where} must be a list of non-empty strings")
        return items

    return TestIntegritySettings(
        include=_non_blank_list("include"),
        exempt_paths=_non_blank_list("exempt_paths"),
        protected_fixtures=_non_blank_list("protected_fixtures"),
    )


def _parse_controls(value: object, where: str) -> ControlsBaseline:
    table = _table(value, where)
    _check_keys(table, CONTROLS_KEYS, where)
    return ControlsBaseline(
        required_gates=_str_list(
            table.get("required_gates", []), f"{where}.required_gates", allow_empty=True
        ),
        required_guards=_str_list(
            table.get("required_guards", []), f"{where}.required_guards", allow_empty=True
        ),
    )


def _parse_agents(value: object) -> tuple[str, ...]:
    table = _table(value, "agents")
    _check_keys(table, AGENTS_KEYS, "agents")
    overrides = _str_list(
        table.get("allow_override", []), "agents.allow_override", allow_empty=True
    )
    for name in overrides:
        if name not in GLOBAL_AGENT_NAMES:
            raise ConfigError(
                f"agents.allow_override: unknown agent `{name}` "
                f"(allowed: {', '.join(sorted(GLOBAL_AGENT_NAMES))})"
            )
    return tuple(dict.fromkeys(overrides))


def parse_init(table: object) -> tuple[str, ...]:
    """Validate the [init] table; return the rule seeds `cli.py init` must skip."""
    init = _table(table, "init")
    _check_keys(init, INIT_KEYS, "init")
    raw = init.get("skip_templates", [])
    items = cast(list[object], raw) if isinstance(raw, list) else None
    if items is None or not all(isinstance(item, str) for item in items):
        raise ConfigError("[init] skip_templates must be a list of strings")
    names = cast(list[str], items)
    for name in names:
        if name not in INIT_TEMPLATE_NAMES:
            raise ConfigError(
                f"[init] skip_templates: unknown template `{name}` "
                f"(allowed: {', '.join(INIT_TEMPLATE_NAMES)})"
            )
    return tuple(dict.fromkeys(names))


def agent_overrides(root: Path) -> tuple[str, ...]:
    """Read [agents].allow_override leniently from the active config under `root`."""
    target = resolve_config_path(root)
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return ()
    agents = data.get("agents")
    if not isinstance(agents, dict):
        return ()
    raw = cast(dict[str, object], agents).get("allow_override")
    if not isinstance(raw, list):
        return ()
    return tuple(item for item in cast(list[object], raw) if isinstance(item, str))


def _parse_contract_paths(value: object, where: str) -> tuple[str, ...]:
    items = _str_list(value, where, allow_empty=True)
    cleaned: list[str] = []
    for index, raw in enumerate(items):
        item_where = f"{where}[{index}]"
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
            raise ConfigError(
                f"{item_where}: contract path `{raw!r}` must not contain control characters"
            )
        if "\\" in raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
            raise ConfigError(
                f"{item_where}: contract path `{raw}` must be a relative POSIX path "
                "under `contracts/` or `schemas/`"
            )
        parts = raw.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise ConfigError(
                f"{item_where}: contract path `{raw}` must not contain empty, `.` or `..` segments"
            )
        if not raw.startswith(CONTRACT_PREFIXES):
            raise ConfigError(
                f"{item_where}: contract path `{raw}` must start with `contracts/` or `schemas/`"
            )
        if raw not in cleaned:
            cleaned.append(raw)
    return tuple(cleaned)


def _parse_ecosystem(value: object) -> EcosystemSettings:
    if value is None:
        return EcosystemSettings()
    table = _table(value, "ecosystem")
    _check_keys(table, ECOSYSTEM_KEYS, "ecosystem")
    if not table:
        return EcosystemSettings()

    name = ""
    if "name" in table:
        name = _str(table["name"], "ecosystem.name")
        if PACK_ITEM_RE.fullmatch(name) is None:
            raise ConfigError(
                f"ecosystem.name: invalid identifier `{name}` (expected lowercase kebab-case)"
            )

    control_repo = ""
    if "control_repo" in table:
        control_repo = _str(table["control_repo"], "ecosystem.control_repo")
        if PACK_ITEM_RE.fullmatch(control_repo) is None:
            raise ConfigError(
                f"ecosystem.control_repo: invalid identifier `{control_repo}` "
                "(expected lowercase kebab-case)"
            )

    peers = _kebab_list(table.get("peers", []), "ecosystem.peers")
    contracts = _parse_contract_paths(table.get("contracts", []), "ecosystem.contracts")
    owned_edges = _kebab_list(table.get("owned_edges", []), "ecosystem.owned_edges")
    consumed_edges = _kebab_list(table.get("consumed_edges", []), "ecosystem.consumed_edges")
    communicates_with = _kebab_list(
        table.get("communicates_with", []), "ecosystem.communicates_with"
    )
    conformance_profiles = _kebab_list(
        table.get("conformance_profiles", []), "ecosystem.conformance_profiles"
    )

    overlap = sorted(set(owned_edges) & set(consumed_edges))
    if overlap:
        raise ConfigError(
            "ecosystem.owned_edges and ecosystem.consumed_edges must be disjoint; "
            f"overlapping edge(s): {', '.join(overlap)}"
        )

    role = ""
    if "role" in table:
        role = _str(table["role"], "ecosystem.role")
        if role not in ECOSYSTEM_ROLES:
            raise ConfigError(
                f"ecosystem.role must be one of {', '.join(ECOSYSTEM_ROLES)}; got `{role}`"
            )
    else:
        raise ConfigError("ecosystem.role is required when [ecosystem] declares configuration keys")

    return EcosystemSettings(
        name=name,
        role=role,
        peers=peers,
        contracts=contracts,
        control_repo=control_repo,
        owned_edges=owned_edges,
        consumed_edges=consumed_edges,
        communicates_with=communicates_with,
        conformance_profiles=conformance_profiles,
    )


def _validate_audit_adr(raw: object, index: int) -> str:
    where = f"audit.exceptions[{index}].adr"
    if not isinstance(raw, str) or not raw:
        raise ConfigError(f"{where} must be a non-empty relative path under {AUDIT_ADR_PREFIX}")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise ConfigError(f"{where} must not contain control characters")
    if "\\" in raw or raw.startswith("/") or _DRIVE_PREFIX_RE.match(raw) is not None:
        raise ConfigError(f"{where} must be a relative POSIX path under {AUDIT_ADR_PREFIX}")
    if not raw.startswith(AUDIT_ADR_PREFIX):
        raise ConfigError(f"{where} must start with {AUDIT_ADR_PREFIX}")
    parts = raw.split("/")
    if len(parts) < 3 or any(part in ("", ".", "..") for part in parts):
        raise ConfigError(f"{where} must point to a file inside {AUDIT_ADR_PREFIX}")
    return raw


def _parse_audit_exception(item: object, index: int, seen_ids: set[str]) -> AuditException:
    where = f"audit.exceptions[{index}]"
    entry = _table(item, where)
    _check_keys(entry, AUDIT_EXCEPTION_KEYS, where)
    missing = [key for key in AUDIT_EXCEPTION_REQUIRED if key not in entry]
    if missing:
        raise ConfigError(f"{where}: missing required key(s): {', '.join(missing)}")

    raw_id = entry["id"]
    if not isinstance(raw_id, str) or AUDIT_ID_RE.fullmatch(raw_id) is None:
        raise ConfigError(
            f"{where}.id must match CVE-YYYY-NNNN+, GHSA-xxxx-xxxx-xxxx, or PYSEC-YYYY-N+"
        )
    norm_id = raw_id.casefold()
    if norm_id in seen_ids:
        raise ConfigError(f"duplicate audit exception id `{raw_id}`")
    seen_ids.add(norm_id)

    raw_reason = entry["reason"]
    if not isinstance(raw_reason, str) or len(raw_reason.strip()) < AUDIT_MIN_REASON_LEN:
        raise ConfigError(
            f"{where}.reason must be a string with at least {AUDIT_MIN_REASON_LEN} characters"
        )

    raw_expires = entry["expires_at"]
    if not isinstance(raw_expires, str) or AUDIT_DATE_RE.fullmatch(raw_expires) is None:
        raise ConfigError(f"{where}.expires_at must be an ISO date string YYYY-MM-DD")
    try:
        expires_at = date.fromisoformat(raw_expires)
    except ValueError as exc:
        raise ConfigError(
            f"{where}.expires_at is not a valid calendar date: {raw_expires}"
        ) from exc

    package = ""
    if "package" in entry:
        raw_package = entry["package"]
        if not isinstance(raw_package, str) or AUDIT_PACKAGE_RE.fullmatch(raw_package) is None:
            raise ConfigError(f"{where}.package must be a valid package name")
        package = raw_package

    only_when_unfixed = True
    if "only_when_unfixed" in entry:
        raw_unfixed = entry["only_when_unfixed"]
        if not isinstance(raw_unfixed, bool):
            raise ConfigError(f"{where}.only_when_unfixed must be a boolean")
        only_when_unfixed = raw_unfixed

    adr = _validate_audit_adr(entry["adr"], index) if "adr" in entry else ""

    return AuditException(
        id=raw_id,
        reason=raw_reason.strip(),
        expires_at=expires_at,
        package=package,
        only_when_unfixed=only_when_unfixed,
        adr=adr,
    )


def _parse_audit(value: object) -> AuditSettings:
    if value is None:
        return AuditSettings()
    table = _table(value, "audit")
    _check_keys(table, AUDIT_KEYS, "audit")
    if "exceptions" not in table:
        return AuditSettings()
    raw_exceptions = table["exceptions"]
    if not isinstance(raw_exceptions, list):
        raise ConfigError("audit.exceptions must be an array of tables")
    seen_ids: set[str] = set()
    exceptions = tuple(
        _parse_audit_exception(item, index, seen_ids)
        for index, item in enumerate(cast(list[object], raw_exceptions))
    )
    return AuditSettings(exceptions=exceptions)


def _strict_int(
    value: object,
    where: str,
    *,
    min_value: int,
    max_value: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{where} must be an integer")
    if value < min_value or (max_value is not None and value > max_value):
        if max_value is None:
            raise ConfigError(f"{where} must be >= {min_value}; got {value}")
        raise ConfigError(f"{where} must be between {min_value} and {max_value}; got {value}")
    return value


def _parse_gardening_globs(value: object, where: str) -> tuple[str, ...]:
    items = _str_list(value, where, allow_empty=True)
    cleaned: list[str] = []
    for index, raw in enumerate(items):
        item_where = f"{where}[{index}]"
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
            raise ConfigError(f"{item_where}: glob `{raw!r}` must not contain control characters")
        if "\\" in raw or raw.startswith("/") or _DRIVE_PREFIX_RE.match(raw) is not None:
            raise ConfigError(f"{item_where}: glob `{raw}` must be a relative POSIX glob")
        if ".." in raw.split("/"):
            raise ConfigError(f"{item_where}: glob `{raw}` must not contain `..` segments")
        if raw not in cleaned:
            cleaned.append(raw)
    return tuple(cleaned)


def _parse_gardening_branch_prefixes(value: object) -> tuple[str, ...]:
    where = "gardening.gardening_branch_prefixes"
    items = _str_list(value, where, allow_empty=False)
    cleaned: list[str] = []
    for index, raw in enumerate(items):
        item_where = f"{where}[{index}]"
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
            raise ConfigError(f"{item_where}: prefix `{raw!r}` must not contain control characters")
        if ".." in raw or "//" in raw or GARDENING_BRANCH_PREFIX_RE.fullmatch(raw) is None:
            raise ConfigError(
                f"{item_where}: invalid branch prefix `{raw}` "
                "(expected ^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$ without `..` or `//`)"
            )
        if raw not in cleaned:
            cleaned.append(raw)
    return tuple(cleaned)


def _parse_gardening_baseline(value: object) -> GardeningBaseline:
    table = _table(value, "gardening.baseline")
    _check_keys(table, GARDENING_BASELINE_KEYS, "gardening.baseline")
    return GardeningBaseline(
        max_waivers=(
            _strict_int(table["max_waivers"], "gardening.baseline.max_waivers", min_value=0)
            if "max_waivers" in table
            else None
        ),
        max_suppressions=(
            _strict_int(
                table["max_suppressions"],
                "gardening.baseline.max_suppressions",
                min_value=0,
            )
            if "max_suppressions" in table
            else None
        ),
        max_boundary_exceptions=(
            _strict_int(
                table["max_boundary_exceptions"],
                "gardening.baseline.max_boundary_exceptions",
                min_value=0,
            )
            if "max_boundary_exceptions" in table
            else None
        ),
    )


def _parse_gardening_argv(value: object, where: str) -> tuple[str, ...]:
    items = _str_list(value, where, allow_empty=True)
    for index, raw in enumerate(items):
        item_where = f"{where}[{index}]"
        if not raw.strip():
            raise ConfigError(f"{item_where}: command item must not be empty")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
            raise ConfigError(
                f"{item_where}: command item `{raw!r}` must not contain control characters"
            )
    return items


def _parse_gardening_python_modules(value: object, where: str) -> tuple[str, ...]:
    items = _str_list(value, where, allow_empty=True)
    cleaned: list[str] = []
    for index, raw in enumerate(items):
        item_where = f"{where}[{index}]"
        if PYTHON_MODULE_RE.fullmatch(raw) is None:
            raise ConfigError(
                f"{item_where}: invalid Python module path `{raw}` "
                "(expected dotted identifier matching "
                "^[A-Za-z_][A-Za-z0-9_]*(?:\\.[A-Za-z_][A-Za-z0-9_]*)*$)"
            )
        if raw not in cleaned:
            cleaned.append(raw)
    return tuple(cleaned)


def _parse_gardening_cross_repo(value: object) -> GardeningCrossRepoSettings:
    table = _table(value, "gardening.cross_repo")
    _check_keys(table, GARDENING_CROSS_REPO_KEYS, "gardening.cross_repo")
    frozen_paths = (
        _parse_gardening_globs(table["frozen_paths"], "gardening.cross_repo.frozen_paths")
        if "frozen_paths" in table
        else DEFAULT_FROZEN_PATHS
    )
    public_export_modules = (
        _parse_gardening_python_modules(
            table["public_export_modules"], "gardening.cross_repo.public_export_modules"
        )
        if "public_export_modules" in table
        else ()
    )
    wire_snapshot_cmd = (
        _parse_gardening_argv(table["wire_snapshot_cmd"], "gardening.cross_repo.wire_snapshot_cmd")
        if "wire_snapshot_cmd" in table
        else ()
    )
    return GardeningCrossRepoSettings(
        frozen_paths=frozen_paths,
        public_export_modules=public_export_modules,
        wire_snapshot_cmd=wire_snapshot_cmd,
    )


def _parse_gardening_runtime_snapshot(value: object) -> GardeningRuntimeSnapshotSettings:
    table = _table(value, "gardening.runtime_snapshot")
    _check_keys(table, GARDENING_RUNTIME_SNAPSHOT_KEYS, "gardening.runtime_snapshot")
    enabled = table.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ConfigError("gardening.runtime_snapshot.enabled must be a boolean")
    command = (
        _parse_gardening_argv(table["command"], "gardening.runtime_snapshot.command")
        if "command" in table
        else ()
    )
    if enabled and not command:
        raise ConfigError(
            "gardening.runtime_snapshot.command must be non-empty when enabled is true"
        )
    timeout_seconds = (
        _strict_int(
            table["timeout_seconds"],
            "gardening.runtime_snapshot.timeout_seconds",
            min_value=1,
            max_value=300,
        )
        if "timeout_seconds" in table
        else 30
    )
    return GardeningRuntimeSnapshotSettings(
        enabled=enabled,
        command=command,
        timeout_seconds=timeout_seconds,
    )


def _parse_gardening(value: object) -> GardeningSettings:
    """Validate the optional [gardening] and nested subsection tables."""
    if value is None:
        return GardeningSettings()
    table = _table(value, "gardening")
    _check_keys(table, GARDENING_KEYS, "gardening")
    if not table:
        return GardeningSettings()

    prod_include = (
        _parse_gardening_globs(table["prod_include"], "gardening.prod_include")
        if "prod_include" in table
        else ()
    )
    prod_exclude = (
        _parse_gardening_globs(table["prod_exclude"], "gardening.prod_exclude")
        if "prod_exclude" in table
        else ()
    )
    window_days = (
        _strict_int(table["window_days"], "gardening.window_days", min_value=7, max_value=90)
        if "window_days" in table
        else 30
    )
    zero_audit_days = (
        _strict_int(
            table["zero_audit_days"], "gardening.zero_audit_days", min_value=1, max_value=30
        )
        if "zero_audit_days" in table
        else 7
    )
    top_hotspots = (
        _strict_int(table["top_hotspots"], "gardening.top_hotspots", min_value=1, max_value=50)
        if "top_hotspots" in table
        else 15
    )
    branch_prefixes = (
        _parse_gardening_branch_prefixes(table["gardening_branch_prefixes"])
        if "gardening_branch_prefixes" in table
        else DEFAULT_GARDENING_BRANCH_PREFIXES
    )
    max_files_per_commit = (
        _strict_int(table["max_files_per_commit"], "gardening.max_files_per_commit", min_value=1)
        if "max_files_per_commit" in table
        else 4
    )
    max_lines_per_commit = (
        _strict_int(table["max_lines_per_commit"], "gardening.max_lines_per_commit", min_value=1)
        if "max_lines_per_commit" in table
        else 100
    )
    baseline = (
        _parse_gardening_baseline(table["baseline"]) if "baseline" in table else GardeningBaseline()
    )
    cross_repo = (
        _parse_gardening_cross_repo(table["cross_repo"])
        if "cross_repo" in table
        else GardeningCrossRepoSettings()
    )
    runtime_snapshot = (
        _parse_gardening_runtime_snapshot(table["runtime_snapshot"])
        if "runtime_snapshot" in table
        else GardeningRuntimeSnapshotSettings()
    )
    return GardeningSettings(
        prod_include=prod_include,
        prod_exclude=prod_exclude,
        window_days=window_days,
        zero_audit_days=zero_audit_days,
        top_hotspots=top_hotspots,
        gardening_branch_prefixes=branch_prefixes,
        max_files_per_commit=max_files_per_commit,
        max_lines_per_commit=max_lines_per_commit,
        baseline=baseline,
        cross_repo=cross_repo,
        runtime_snapshot=runtime_snapshot,
    )


def _parse_routing_tokens(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ConfigError(f"{where} must be a list of non-empty strings")
    cleaned: list[str] = []
    seen: set[str] = set()
    for index, raw in enumerate(cast(list[object], value)):
        if not isinstance(raw, str):
            raise ConfigError(f"{where}[{index}] must be a non-empty string")
        token = raw.strip().lower()
        if not token or SUBAGENT_TOKEN_RE.fullmatch(token) is None:
            raise ConfigError(
                f"{where}[{index}]: invalid token `{raw}` "
                "(expected lowercase alphanumeric matching ^[a-z0-9][a-z0-9._-]*$)"
            )
        if token not in seen:
            seen.add(token)
            cleaned.append(token)
    return tuple(cleaned)


def _validate_subagent_routing(routing: SubagentRoutingConfig, where: str) -> None:
    heavy_models = set(routing.heavy_model_tokens) | {"inherit"}
    heavy_swarm = set(routing.heavy_swarm_tokens)

    for field_name, tokens in (
        ("light_claude_tokens", routing.light_claude_tokens),
        ("light_antigravity_models", routing.light_antigravity_models),
        ("light_antigravity_tokens", routing.light_antigravity_tokens),
        ("light_swarm_unconditional_tokens", routing.light_swarm_unconditional_tokens),
        ("light_swarm_tiered_tokens", routing.light_swarm_tiered_tokens),
        ("light_swarm_allowed_tiers", routing.light_swarm_allowed_tiers),
    ):
        for token in tokens:
            candidates = (
                [token, *_SUBAGENT_SUBTOKEN_RE.findall(token)]
                if field_name == "light_antigravity_models"
                else [token]
            )
            for candidate in candidates:
                if candidate in heavy_models:
                    raise ConfigError(
                        f"{where}.{field_name}: light token `{token}` conflicts with "
                        f"heavy/blocked token `{candidate}`"
                    )
                if field_name != "light_claude_tokens" and candidate in heavy_swarm:
                    raise ConfigError(
                        f"{where}.{field_name}: light token `{token}` conflicts with "
                        f"heavy_swarm_tokens entry `{candidate}`"
                    )


def _parse_subagent_routing(
    value: object,
    *,
    use_defaults: bool,
    where: str = "subagent_routing",
) -> SubagentRoutingConfig:
    defaults = (
        SubagentRoutingConfig()
        if use_defaults
        else SubagentRoutingConfig(
            heavy_model_tokens=(),
            heavy_swarm_tokens=(),
            light_claude_tokens=(),
            light_antigravity_models=(),
            light_antigravity_tokens=(),
            light_swarm_unconditional_tokens=(),
            light_swarm_tiered_tokens=(),
            light_swarm_allowed_tiers=(),
        )
    )
    if value is None:
        return defaults
    table = _table(value, where)
    _check_keys(table, SUBAGENT_ROUTING_KEYS, where)
    routing = SubagentRoutingConfig(
        heavy_model_tokens=(
            _parse_routing_tokens(table["heavy_model_tokens"], f"{where}.heavy_model_tokens")
            if "heavy_model_tokens" in table
            else defaults.heavy_model_tokens
        ),
        heavy_swarm_tokens=(
            _parse_routing_tokens(table["heavy_swarm_tokens"], f"{where}.heavy_swarm_tokens")
            if "heavy_swarm_tokens" in table
            else defaults.heavy_swarm_tokens
        ),
        light_claude_tokens=(
            _parse_routing_tokens(table["light_claude_tokens"], f"{where}.light_claude_tokens")
            if "light_claude_tokens" in table
            else defaults.light_claude_tokens
        ),
        light_antigravity_models=(
            _parse_routing_tokens(
                table["light_antigravity_models"], f"{where}.light_antigravity_models"
            )
            if "light_antigravity_models" in table
            else defaults.light_antigravity_models
        ),
        light_antigravity_tokens=(
            _parse_routing_tokens(
                table["light_antigravity_tokens"], f"{where}.light_antigravity_tokens"
            )
            if "light_antigravity_tokens" in table
            else defaults.light_antigravity_tokens
        ),
        light_swarm_unconditional_tokens=(
            _parse_routing_tokens(
                table["light_swarm_unconditional_tokens"],
                f"{where}.light_swarm_unconditional_tokens",
            )
            if "light_swarm_unconditional_tokens" in table
            else defaults.light_swarm_unconditional_tokens
        ),
        light_swarm_tiered_tokens=(
            _parse_routing_tokens(
                table["light_swarm_tiered_tokens"], f"{where}.light_swarm_tiered_tokens"
            )
            if "light_swarm_tiered_tokens" in table
            else defaults.light_swarm_tiered_tokens
        ),
        light_swarm_allowed_tiers=(
            _parse_routing_tokens(
                table["light_swarm_allowed_tiers"], f"{where}.light_swarm_allowed_tiers"
            )
            if "light_swarm_allowed_tiers" in table
            else defaults.light_swarm_allowed_tiers
        ),
    )
    _validate_subagent_routing(routing, where)
    return routing


def parse(data: dict[str, object], *, config_label: str = "harness.toml") -> HarnessConfig:
    _check_keys(data, TOP_LEVEL_KEYS, config_label)
    if "web_ui" in data:
        _table(data["web_ui"], "web_ui")
    is_core = Path(config_label).name == "core.toml"
    project = _table(data.get("project", {}), "project")
    _check_keys(project, PROJECT_KEYS, "project")
    secrets = _table(data.get("secrets", {}), "secrets")
    _check_keys(secrets, SECRETS_KEYS, "secrets")
    agents_table = data.get("agents")
    agents_allow_override = _parse_agents(agents_table) if agents_table is not None else ()
    init_table = data.get("init")
    init_skip_templates = parse_init(init_table) if init_table is not None else ()
    raw_gates = data.get("gates", [])
    if not isinstance(raw_gates, list):
        raise ConfigError("gates must be an array of tables ([[gates]])")
    gates = tuple(_parse_gate(raw, i) for i, raw in enumerate(cast(list[object], raw_gates)))
    seen: set[str] = set()
    for gate in gates:
        if gate.name in seen:
            raise ConfigError(f"duplicate gate name `{gate.name}`")
        seen.add(gate.name)
    policies_cfg = _parse_policies(data.get("policies"))
    packs_tuple, policies_cfg = _parse_packs_and_aliases(data.get("packs", {}), policies_cfg)
    return HarnessConfig(
        project_name=_str(project.get("name", "unnamed-project"), "project.name"),
        profile=_parse_profile(project.get("profile")),
        providers=_parse_providers(project.get("providers")),
        packs=packs_tuple,
        policies=policies_cfg,
        skills=_parse_skills(data.get("skills", {})),
        exempt_paths=_str_list(
            secrets.get("exempt_paths", []), "secrets.exempt_paths", allow_empty=True
        ),
        safe_values=_str_list(
            secrets.get("safe_values", []), "secrets.safe_values", allow_empty=True
        ),
        safe_value_patterns=_parse_safe_value_patterns(secrets.get("safe_value_patterns", [])),
        extra_patterns=_parse_patterns(secrets.get("extra_patterns", [])),
        gates=gates,
        untrusted=_parse_scan(data.get("untrusted", {}), "untrusted"),
        code_risks=_parse_scan(data.get("code_risks", {}), "code_risks"),
        comments=_parse_scan(data.get("comments", {}), "comments"),
        determinism=_parse_scan(data.get("determinism", {}), "determinism"),
        test_integrity=_parse_test_integrity(data.get("test_integrity", {})),
        controls=_parse_controls(data.get("controls", {}), "controls"),
        subagent_routing=_parse_subagent_routing(
            data.get("subagent_routing"), use_defaults=is_core
        ),
        agents_allow_override=agents_allow_override,
        init_skip_templates=init_skip_templates,
        ecosystem=_parse_ecosystem(data.get("ecosystem")),
        audit=_parse_audit(data.get("audit")),
        gardening=_parse_gardening(data.get("gardening")),
    )


def _read(target: Path) -> dict[str, object]:
    try:
        # utf-8-sig removes BOM potentially added by Windows editors or PowerShell.
        return tomllib.loads(target.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{target.as_posix()} is not valid TOML: {exc}") from exc


def _union(first: tuple[str, ...], second: tuple[str, ...]) -> tuple[str, ...]:
    return first + tuple(name for name in second if name not in first)


def merge(
    core: HarnessConfig, project: HarnessConfig, *, layout: Layout = SOURCE_LAYOUT
) -> HarnessConfig:
    """Core gates first; a project may add gates and controls, never shadow or drop core ones."""
    core_label = layout.core_rel.as_posix()
    cfg_label = layout.config_rel.as_posix()
    core_names = {gate.name for gate in core.gates}
    for gate in core.gates:
        if gate.group != "core":
            raise ConfigError(f"{core_label}: gate `{gate.name}` must be in group `core`")
    for gate in project.gates:
        if gate.name in core_names:
            raise ConfigError(
                f"{cfg_label}: gate `{gate.name}` is a core gate defined in {core_label}; "
                "a project cannot redefine it (pick another name)"
            )
        if gate.group == "core":
            raise ConfigError(
                f"{cfg_label}: gate `{gate.name}` uses group `core`, which only "
                f"{core_label} may declare; use `stack` (or `harness`)"
            )
    controls = ControlsBaseline(
        required_gates=_union(core.controls.required_gates, project.controls.required_gates),
        required_guards=_union(core.controls.required_guards, project.controls.required_guards),
    )
    core_routing = core.subagent_routing
    proj_routing = project.subagent_routing
    merged_routing = SubagentRoutingConfig(
        heavy_model_tokens=_union(core_routing.heavy_model_tokens, proj_routing.heavy_model_tokens),
        heavy_swarm_tokens=_union(core_routing.heavy_swarm_tokens, proj_routing.heavy_swarm_tokens),
        light_claude_tokens=_union(
            core_routing.light_claude_tokens, proj_routing.light_claude_tokens
        ),
        light_antigravity_models=_union(
            core_routing.light_antigravity_models, proj_routing.light_antigravity_models
        ),
        light_antigravity_tokens=_union(
            core_routing.light_antigravity_tokens, proj_routing.light_antigravity_tokens
        ),
        light_swarm_unconditional_tokens=_union(
            core_routing.light_swarm_unconditional_tokens,
            proj_routing.light_swarm_unconditional_tokens,
        ),
        light_swarm_tiered_tokens=_union(
            core_routing.light_swarm_tiered_tokens, proj_routing.light_swarm_tiered_tokens
        ),
        light_swarm_allowed_tiers=_union(
            core_routing.light_swarm_allowed_tiers, proj_routing.light_swarm_allowed_tiers
        ),
    )
    _validate_subagent_routing(merged_routing, f"{cfg_label} [subagent_routing]")
    return replace(
        project,
        gates=core.gates + project.gates,
        controls=controls,
        subagent_routing=merged_routing,
        core_required_gates=core.controls.required_gates,
    )


def _parse_pack_hook(raw: object, where: str) -> PackHook:
    table = _table(raw, where)
    _check_keys(table, PACK_HOOK_KEYS, where)
    event = _str(table.get("event"), f"{where}.event")
    if event not in PACK_HOOK_EVENTS:
        raise ConfigError(f"{where}.event must be one of {', '.join(PACK_HOOK_EVENTS)}")
    command = _str(table.get("command"), f"{where}.command")
    if '"' in command:
        raise ConfigError(
            f"{where}.command must not contain double quotes (Antigravity escapes them, ADR-0004)"
        )
    timeout = table.get("timeout", DEFAULT_HOOK_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
        raise ConfigError(f"{where}.timeout must be a positive integer (seconds)")
    matcher = table.get("matcher", "")
    if not isinstance(matcher, str):
        raise ConfigError(f"{where}.matcher must be a string")
    return PackHook(event=event, command=command, timeout=timeout, matcher=matcher)


def _parse_pack_items(
    meta: dict[str, object],
    field: str,
    where: str,
    root: Path,
    *,
    has_plugin: bool,
) -> tuple[str, ...]:
    raw_items = _str_list(meta.get(field, []), f"{where} [pack].{field}", allow_empty=True)
    items = tuple(dict.fromkeys(raw_items))
    kind = field[:-1]
    for item in items:
        if PACK_ITEM_RE.fullmatch(item) is None:
            raise ConfigError(
                f"{where}: invalid {kind} identifier `{item}` (expected lowercase kebab-case)"
            )
        if has_plugin:
            target = (
                root / "plugin" / "skills" / item / "SKILL.md"
                if field == "skills"
                else root / "plugin" / "agents" / f"{item}.md"
            )
            if not target.is_file():
                rel = target.relative_to(root).as_posix()
                raise ConfigError(f"{where}: {kind} `{item}` does not exist at {rel}")
    return items


def _parse_pack_recommended_mcps(
    meta: dict[str, object],
    where: str,
    root: Path,
    *,
    layout: Layout | None = None,
) -> tuple[str, ...]:
    if "recommended_mcps" not in meta:
        return ()
    raw_items = _str_list(
        meta["recommended_mcps"], f"{where} [pack].recommended_mcps", allow_empty=True
    )
    items = tuple(dict.fromkeys(raw_items))
    for item in items:
        if PACK_ITEM_RE.fullmatch(item) is None:
            raise ConfigError(
                f"{where}: invalid recommended_mcps identifier `{item}` "
                "(expected lowercase kebab-case)"
            )
    active_layout = detect_layout(root) if layout is None else layout
    if (root / active_layout.mcp_catalog_rel).is_file():
        import mcp_catalog

        try:
            known_ids = frozenset(
                entry.id
                for entry in mcp_catalog.load_mcp_catalog(root, layout=active_layout).servers
            )
        except mcp_catalog.McpCatalogError as exc:
            raise ConfigError(f"{where}: cannot validate recommended_mcps ({exc})") from exc
        for item in items:
            if item not in known_ids:
                raise ConfigError(
                    f"{where}: unknown MCP `{item}` in `recommended_mcps` "
                    f"(not declared in {active_layout.mcp_catalog_rel.as_posix()})"
                )
    return items


def _init_pack_hint(root: Path, active_layout: Layout, pack_arg: str) -> str:
    if (
        active_layout == DOTDIR_LAYOUT
        and not (root / active_layout.runtime_rel / "cli.py").is_file()
    ):
        return f"kuara init --packs {pack_arg}"
    cli_rel = (active_layout.runtime_rel / "cli.py").as_posix()
    return f"python {cli_rel} init --packs {pack_arg}"


def resolve_pack_dir(root: Path, name: str, layout: Layout | None = None) -> Path:
    """Resolve a Core Pack, Contrib Pack, or Policy directory (supporting legacy aliases)."""
    active_layout = detect_layout(root) if layout is None else layout
    canonical = PACK_ALIASES.get(name, name)
    if canonical.startswith("policy:") or canonical in POLICY_NAMES:
        policy_name = canonical.split(":", 1)[1] if canonical.startswith("policy:") else canonical
        policy_dir = root / active_layout.policies_rel / policy_name
        if not (policy_dir / POLICY_FILE).is_file():
            init_cmd = _init_pack_hint(root, active_layout, name)
            raise ConfigError(
                f"{active_layout.policies_rel.as_posix()}/{policy_name}/{POLICY_FILE} "
                f"does not exist; the policy `{policy_name}` is enabled in "
                f"{active_layout.config_rel.as_posix()} "
                f"but not installed (run `{init_cmd}`)"
            )
        return policy_dir
    if canonical in CORE_PACKS:
        pack_dir = root / active_layout.packs_rel / canonical
        if not (pack_dir / PACK_FILE).is_file():
            init_cmd = _init_pack_hint(root, active_layout, canonical)
            raise ConfigError(
                f"{active_layout.packs_rel.as_posix()}/{canonical}/{PACK_FILE} does not exist; "
                f"the pack `{canonical}` is enabled in {active_layout.config_rel.as_posix()} "
                f"but not installed (run `{init_cmd}`)"
            )
        return pack_dir
    if canonical in CONTRIB_PACKS:
        contrib_dir = root / active_layout.packs_contrib_rel / canonical
        if (contrib_dir / PACK_FILE).is_file():
            return contrib_dir
        fallback_dir = root / active_layout.packs_rel / canonical
        if (fallback_dir / PACK_FILE).is_file():
            return fallback_dir
        init_cmd = _init_pack_hint(root, active_layout, canonical)
        raise ConfigError(
            f"{active_layout.packs_contrib_rel.as_posix()}/{canonical}/{PACK_FILE} "
            f"does not exist; the pack `{canonical}` is enabled in "
            f"{active_layout.config_rel.as_posix()} "
            f"but not installed (run `{init_cmd}`)"
        )
    valid_names = sorted(SUPPORTED_PACKS | frozenset(PACK_ALIASES) | POLICY_NAMES)
    raise ConfigError(f"unsupported pack `{name}` (supported: {', '.join(valid_names)})")


def _parse_pack_manifest_common(
    root: Path,
    manifest: Path,
    pack_dir: Path,
    where: str,
    expected_name: str,
    *,
    active_layout: Layout,
    is_policy: bool,
) -> Pack:
    data = _read(manifest)
    top_keys = POLICY_TOP_KEYS if is_policy else PACK_TOP_KEYS
    _check_keys(data, top_keys, where)
    section_key = "policy" if (is_policy and "policy" in data) else "pack"
    meta = _table(data.get(section_key, {}), f"{where} [{section_key}]")
    _check_keys(meta, PACK_META_KEYS, f"{where} [{section_key}]")
    declared = _str(meta.get("name"), f"{where} [{section_key}].name")
    if declared != expected_name:
        raise ConfigError(
            f"{where}: [{section_key}].name `{declared}` must equal the folder `{expected_name}`"
        )
    description = _str(meta.get("description"), f"{where} [{section_key}].description")
    has_plugin = (root / "plugin" / "plugin.json").is_file()
    rules = _str_list(meta.get("rules", []), f"{where} [{section_key}].rules", allow_empty=True)
    for rule in rules:
        rule_path = (pack_dir / rule).resolve()
        try:
            rule_path.relative_to(pack_dir.resolve())
        except ValueError as exc:
            raise ConfigError(f"{where}: rule `{rule}` escapes the pack folder") from exc
        if has_plugin and not rule_path.is_file():
            raise ConfigError(f"{where}: rule `{rule}` does not exist")
    skills = _parse_pack_items(meta, "skills", where, root, has_plugin=has_plugin)
    agents = _parse_pack_items(meta, "agents", where, root, has_plugin=has_plugin)
    recommended_mcps = _parse_pack_recommended_mcps(meta, where, root, layout=active_layout)
    gates_cfg = parse({"gates": data.get("gates", [])})
    for gate in gates_cfg.gates:
        if gate.group != "stack":
            raise ConfigError(f'{where}: gate `{gate.name}` must use group = "stack"')
    raw_hooks = data.get("hooks", [])
    if not isinstance(raw_hooks, list):
        raise ConfigError(f"{where}: hooks must be an array of tables ([[hooks]])")
    hooks = tuple(
        _parse_pack_hook(raw, f"{where} hooks[{index}]")
        for index, raw in enumerate(cast(list[object], raw_hooks))
    )
    return Pack(
        name=expected_name,
        description=description,
        root=pack_dir,
        rules=rules,
        skills=skills,
        agents=agents,
        gates=gates_cfg.gates,
        hooks=hooks,
        recommended_mcps=recommended_mcps,
    )


def load_policy(root: Path, name: str, *, layout: Layout | None = None) -> Pack:
    """Read `<policies_rel>/<policy>/policy.toml` under `root`; gates must be `stack`."""
    mapped = PACK_ALIASES.get(name, name)
    policy_name = mapped.split(":", 1)[1] if mapped.startswith("policy:") else mapped
    if policy_name not in POLICY_NAMES:
        raise ConfigError(
            f"unsupported policy `{name}` (supported: {', '.join(sorted(POLICY_NAMES))})"
        )
    active_layout = detect_layout(root) if layout is None else layout
    policy_dir = resolve_pack_dir(root, policy_name, layout=active_layout)
    manifest = policy_dir / POLICY_FILE
    where = manifest.relative_to(root).as_posix()
    return _parse_pack_manifest_common(
        root,
        manifest,
        policy_dir,
        where,
        policy_name,
        active_layout=active_layout,
        is_policy=True,
    )


def load_pack(root: Path, name: str, *, layout: Layout | None = None) -> Pack:
    """Read `<packs_rel>/<name>/pack.toml` (or contrib/policy alias) under `root`."""
    mapped = PACK_ALIASES.get(name, name)
    if mapped.startswith("policy:"):
        return load_policy(root, mapped.split(":", 1)[1], layout=layout)
    canonical = mapped
    if canonical not in SUPPORTED_PACKS:
        valid_names = sorted(SUPPORTED_PACKS | frozenset(PACK_ALIASES))
        raise ConfigError(f"unsupported pack `{name}` (supported: {', '.join(valid_names)})")
    active_layout = detect_layout(root) if layout is None else layout
    pack_dir = resolve_pack_dir(root, canonical, layout=active_layout)
    manifest = pack_dir / PACK_FILE
    where = manifest.relative_to(root).as_posix()
    return _parse_pack_manifest_common(
        root,
        manifest,
        pack_dir,
        where,
        canonical,
        active_layout=active_layout,
        is_policy=False,
    )


def merge_packs(
    cfg: HarnessConfig, packs: tuple[Pack, ...], *, layout: Layout = SOURCE_LAYOUT
) -> HarnessConfig:
    """Insert enabled pack gates after the core gates; names must stay unique."""
    if not packs:
        return cfg
    core_count = sum(1 for gate in cfg.gates if gate.group == "core")
    core, project = cfg.gates[:core_count], cfg.gates[core_count:]
    seen = {
        gate.name: f"{layout.core_rel.as_posix()} or {layout.config_rel.as_posix()}"
        for gate in cfg.gates
    }
    pack_gates: list[Gate] = []
    for pack in packs:
        for gate in pack.gates:
            if gate.name in seen:
                raise ConfigError(
                    f"pack `{pack.name}`: gate `{gate.name}` already defined in {seen[gate.name]}"
                )
            seen[gate.name] = f"pack `{pack.name}`"
            pack_gates.append(gate)
    return replace(cfg, gates=core + tuple(pack_gates) + project)


def load(
    path: Path | None = None,
    *,
    harness_root: Path | None = None,
    allow_thin_fallback: bool = True,
) -> HarnessConfig:
    """Load config merged over core.toml and the enabled packs next to it.

    When `harness_root` is provided (external mode), or when loading a Thin-Repo
    `.harness/config.toml` without a local `.harness/runtime/` directory, `core.toml`
    and `packs/` fall back to the harness package root if not present next to `target`.
    Vendored `.harness/runtime/` consumers still fail closed if `.harness/core.toml`
    is missing.
    """
    target = resolve_config_path(REPO_ROOT) if path is None else path
    if not target.is_file():
        raise ConfigError(f"{target.as_posix()} does not exist")
    is_dotdir_cfg = target.parent.name == ".harness" and target.name == "config.toml"
    config_root = target.parent.parent if is_dotdir_cfg else target.parent
    local_layout = DOTDIR_LAYOUT if is_dotdir_cfg else detect_layout(config_root)
    core_path = config_root / local_layout.core_rel
    is_vendored_dotdir = is_dotdir_cfg and (config_root / local_layout.runtime_rel).is_dir()
    effective_harness_root = harness_root
    if (
        effective_harness_root is None
        and allow_thin_fallback
        and is_dotdir_cfg
        and not is_vendored_dotdir
        and not core_path.is_file()
        and config_root.resolve() != REPO_ROOT.resolve()
        and (REPO_ROOT / CORE_RELATIVE).is_file()
    ):
        effective_harness_root = REPO_ROOT
    harness_layout = (
        detect_layout(effective_harness_root) if effective_harness_root is not None else None
    )
    if (
        not core_path.is_file()
        and not is_vendored_dotdir
        and effective_harness_root is not None
        and harness_layout is not None
    ):
        fallback_core = effective_harness_root / harness_layout.core_rel
        if fallback_core.is_file():
            core_path = fallback_core
    if not core_path.is_file():
        raise ConfigError(
            f"{core_path.as_posix()} does not exist; it holds the core gates and the controls "
            "baseline (ADR-0011). Restore it from the harness."
        )
    core_data = _read(core_path)
    core_label = local_layout.core_rel.as_posix()
    for key in core_data:
        if key not in CORE_KEYS:
            raise ConfigError(
                f"{core_label}: unknown key `{key}` (allowed: {', '.join(sorted(CORE_KEYS))})"
            )
    merged = merge(
        parse(core_data, config_label=core_label),
        parse(_read(target), config_label=local_layout.config_rel.as_posix()),
        layout=local_layout,
    )
    packs_list: list[Pack] = []
    for name in merged.packs:
        has_local = (config_root / local_layout.packs_rel / name / PACK_FILE).is_file() or (
            name in CONTRIB_PACKS
            and (config_root / local_layout.packs_contrib_rel / name / PACK_FILE).is_file()
        )
        if has_local or effective_harness_root is None or harness_layout is None:
            packs_list.append(load_pack(config_root, name, layout=local_layout))
        else:
            packs_list.append(load_pack(effective_harness_root, name, layout=harness_layout))
    for policy_name in ("research", "release"):
        if not getattr(merged.policies, policy_name):
            continue
        has_local_policy = (
            config_root / local_layout.policies_rel / policy_name / POLICY_FILE
        ).is_file()
        if has_local_policy or effective_harness_root is None or harness_layout is None:
            packs_list.append(load_policy(config_root, policy_name, layout=local_layout))
        else:
            packs_list.append(
                load_policy(effective_harness_root, policy_name, layout=harness_layout)
            )
    return merge_packs(merged, tuple(packs_list), layout=local_layout)


def load_subagent_routing(
    config_path: Path | None = None, *, root: Path = REPO_ROOT
) -> SubagentRoutingConfig:
    """Load validated `[subagent_routing]` from `config_path` or the repository root."""
    if config_path is not None:
        is_thin_dotdir = (
            config_path.parent.name == ".harness"
            and config_path.name == "config.toml"
            and not (config_path.parent / "core.toml").is_file()
            and (REPO_ROOT / CORE_RELATIVE).is_file()
        )
        try:
            return load(
                config_path,
                harness_root=REPO_ROOT if is_thin_dotdir else None,
            ).subagent_routing
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"{config_path.as_posix()}: failed to read config: {exc}") from exc
    target = resolve_config_path(root)
    if target.is_file():
        try:
            return load(target).subagent_routing
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"{target.as_posix()}: failed to read config: {exc}") from exc
    core_path = root / detect_layout(root).core_rel
    if core_path.is_file():
        try:
            core_data = _read(core_path)
            core_label = detect_layout(root).core_rel.as_posix()
            for key in core_data:
                if key not in CORE_KEYS:
                    raise ConfigError(
                        f"{core_label}: unknown key `{key}` "
                        f"(allowed: {', '.join(sorted(CORE_KEYS))})"
                    )
            return parse(core_data, config_label=core_label).subagent_routing
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"{core_path.as_posix()}: failed to read config: {exc}") from exc
    return SubagentRoutingConfig()


def _parse_catalog_profiles(raw_profiles: dict[str, object], where: str) -> dict[int, ProfileEntry]:
    profiles: dict[int, ProfileEntry] = {}
    for raw_level, raw_entry in raw_profiles.items():
        if raw_level not in ("1", "2", "3"):
            raise ConfigError(
                f"{where} [profiles]: invalid profile level `{raw_level}` (expected 1, 2 or 3)"
            )
        level = int(raw_level)
        entry_where = f"{where} [profiles.{raw_level}]"
        entry = _table(raw_entry, entry_where)
        _check_keys(entry, CATALOG_PROFILE_KEYS, entry_where)
        profiles[level] = ProfileEntry(
            level=level,
            name=_str(entry.get("name"), f"{entry_where}.name"),
            description=_str(entry.get("description"), f"{entry_where}.description"),
            skills=_kebab_list(entry.get("skills", []), f"{entry_where}.skills"),
        )
    return profiles


def _parse_catalog_packs(raw_packs: dict[str, object], where: str) -> dict[str, CatalogPackEntry]:
    packs: dict[str, CatalogPackEntry] = {}
    for pack_name, raw_pack in raw_packs.items():
        if PACK_ITEM_RE.fullmatch(pack_name) is None:
            raise ConfigError(
                f"{where} [packs]: invalid pack identifier `{pack_name}` "
                "(expected lowercase kebab-case)"
            )
        pack_where = f"{where} [packs.{pack_name}]"
        pack_table = _table(raw_pack, pack_where)
        _check_keys(pack_table, CATALOG_PACK_KEYS, pack_where)
        packs[pack_name] = CatalogPackEntry(
            name=pack_name,
            category=_str(pack_table.get("category"), f"{pack_where}.category"),
        )
    return packs


def _parse_catalog_skills(raw_skills: dict[str, object], where: str) -> dict[str, SkillEntry]:
    skills: dict[str, SkillEntry] = {}
    for slug, raw_skill in raw_skills.items():
        if PACK_ITEM_RE.fullmatch(slug) is None:
            raise ConfigError(
                f"{where} [skills]: invalid skill slug `{slug}` (expected lowercase kebab-case)"
            )
        skill_where = f"{where} [skills.{slug}]"
        skill_table = _table(raw_skill, skill_where)
        _check_keys(skill_table, CATALOG_SKILL_KEYS, skill_where)
        regime = _str(skill_table.get("regime"), f"{skill_where}.regime")
        if regime not in SKILL_REGIMES:
            raise ConfigError(
                f"{skill_where}.regime must be one of {', '.join(SKILL_REGIMES)}; got `{regime}`"
            )
        raw_min = skill_table.get("min_profile", 1)
        if (
            isinstance(raw_min, bool)
            or not isinstance(raw_min, int)
            or raw_min not in VALID_PROFILES
        ):
            raise ConfigError(f"{skill_where}.min_profile must be 1, 2 or 3")
        group = _str(skill_table["group"], f"{skill_where}.group") if "group" in skill_table else ""
        tags = _unique_str_list(skill_table.get("tags", []), f"{skill_where}.tags")
        detect_hints = _unique_str_list(
            skill_table.get("detect_hints", []), f"{skill_where}.detect_hints"
        )
        external_requirements = _unique_str_list(
            skill_table.get("external_requirements", []),
            f"{skill_where}.external_requirements",
        )
        skills[slug] = SkillEntry(
            name=slug,
            regime=regime,
            min_profile=raw_min,
            group=group,
            requires_skills=_kebab_list(
                skill_table.get("requires_skills", []), f"{skill_where}.requires_skills"
            ),
            composes_with=_kebab_list(
                skill_table.get("composes_with", []), f"{skill_where}.composes_with"
            ),
            tags=tags,
            detect_hints=detect_hints,
            external_requirements=external_requirements,
        )
    return skills


def load_catalog(root: Path = REPO_ROOT, *, layout: Layout | None = None) -> Catalog:
    """Read and validate harness/catalog.toml (or .harness/catalog.toml) under `root`."""
    active_layout = detect_layout(root) if layout is None else layout
    manifest = root / active_layout.catalog_rel
    if not manifest.is_file():
        raise ConfigError(f"{manifest.as_posix()} does not exist")
    data = _read(manifest)
    where = active_layout.catalog_rel.as_posix()
    _check_keys(data, CATALOG_TOP_KEYS, where)
    profiles = _parse_catalog_profiles(
        _table(data.get("profiles", {}), f"{where} [profiles]"), where
    )
    packs = _parse_catalog_packs(_table(data.get("packs", {}), f"{where} [packs]"), where)
    skills = _parse_catalog_skills(_table(data.get("skills", {}), f"{where} [skills]"), where)
    return Catalog(profiles=profiles, packs=packs, skills=skills)
