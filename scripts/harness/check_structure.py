"""Architecture-fitness gate for the Antigravity harness layout (stdlib only).

Checks the guidance and wiring that Antigravity reads; no other IDE layout is required:
- AGENTS.md (and harness/templates/AGENTS.md when present): exists, <= 200 lines, has the PT-BR
  sections of the template (accented or unaccented spellings).
- .agents/rules/*.md (optional): flat YAML front matter, valid trigger, < 24000 bytes.
- .agents/skills/<name>/SKILL.md (optional): name = folder, lowercase-hyphen, description length.
- .agents/hooks.json (required): `{group: {Event: [...]}}`, every harness call is
  `python ../scripts/harness/cli.py hook <event> --agent antigravity` without double quotes,
  all six harness events are wired, tool events use `"matcher": ""`.
- Every repository path quoted in backticks in AGENTS.md, README.md, .agents/ and docs/*.md
  exists (the preserved Stage-1 catalogs are excluded).
- harness/packs/*/pack.toml load with `config.load_pack`.
- plugin/ (only when plugin/plugin.json exists): manifest, forbidden files, rules, skills,
  native subagents, shared scripts identical to scripts/harness/.
- No private-domain or other-IDE leaks in plugin/ and harness/templates/.

Usage: python scripts/harness/check_structure.py
Exit code: 0 when valid, 1 otherwise.
"""

from __future__ import annotations

import argparse
import ast
import functools
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tomllib
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol, cast

import config
import dialect
import mcp_catalog

REPO_ROOT = config.REPO_ROOT
AGENTS_MAX_LINES = 200
AGENTS_MAX_BYTES = 24_000
AGENTS_TEMPLATE = "harness/templates/AGENTS.md"
REQUIRED_SECTIONS = (
    "## Projeto",
    "## Stack",
    "## Comandos",
    "## Topologia do Repositório",
    "## Convenções Críticas",
    "## Comportamento do Agente",
    "## Fluxo de Trabalho",
    "## Critério de Pronto",
    "## Mapa de Conhecimento",
)
SKILL_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SKILL_NAME_MAX = 64
DESCRIPTION_MIN, DESCRIPTION_MAX = 30, 1024
CONTEXT_HOT_WARM_MAX_BYTES = 48_000
SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500
CONSUMER_SKILL_FRONTMATTER_BUDGET_BY_PROFILE: dict[int, int] = {
    1: SKILL_FRONTMATTER_BUDGET_MAX_BYTES,
    2: 9_500,
    3: 14_500,
}
_CONSUMER_CONFIG_MAX_BYTES = 1_048_576
SKILL_MAX_BYTES = 5_000
COMPATIBILITY_MAX = 500
AAIF_ALLOWED_FRONTMATTER_KEYS = frozenset(
    {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
)
NEGATIVE_DESC_RE = re.compile(
    r"\b(n[aã]o\s+use|n[aã]o\s+se\s+aplica|fora\s+de\s+escopo|evite\s+para|exclu[ií]|exceto)\b",
    re.IGNORECASE,
)
NEGATIVE_BODY_RE = re.compile(
    r"(quando\s+n[aã]o\s+usar|n[aã]o\s+use\s+quando|fora\s+de\s+escopo|quando\s+n[aã]o\s+aplicar)",
    re.IGNORECASE,
)
RULE_TRIGGERS = ("always_on", "model_decision", "glob", "manual")
RULE_MAX_BYTES = 24_000  # Antigravity truncates rule files at 24 KB: stay strictly below
PATH_REF = re.compile(
    r"`((?:\.agents|\.claude|\.harness|scripts|tests|docs|harness|tools|plugin|specs|contracts|schemas)/[^`\s<>*{}]*)`"
)
MD_LINK_REF = re.compile(r"\]\(([^)\s]+)\)")
STANDALONE_OPTIONAL_PREFIXES = (
    "specs/",
    "tests/harness/",
    "contracts/",
    "schemas/",
    "docs/context/",
    "docs/adr/",
    "docs/links.txt",
    "plugin/",
    ".claude/mcp_config.json",
)
PROJECT_RULE_FILES = frozenset(f"{name}.md" for name in config.INIT_TEMPLATE_NAMES)

HOOKS_FILE = dialect.HOOKS_REL
CLI = "scripts/harness/cli.py"
_KNOWN_CLI_RELS = (
    (config.SOURCE_LAYOUT.runtime_rel / "cli.py").as_posix(),
    (config.DOTDIR_LAYOUT.runtime_rel / "cli.py").as_posix(),
)
AGENT = "antigravity"
HOOK_EVENTS = dialect.RENDERED_EVENTS  # hook event -> harness CLI event, in render order
TOOL_EVENTS = dialect.TOOL_EVENTS
HOOK_CALL = re.compile(r"\bhook\s+([\w-]+)\s+--agent\s+([\w-]+)")
HARNESS_COMMAND = re.compile(
    r"^python3?\s+\.\./scripts/harness/cli\.py\s+hook\s+[\w-]+\s+--agent\s+antigravity$"
)
_THIN_HOOK_CALL_RE = re.compile(r"(?:^|\s)kuara\s+hook\b")
_AG_THIN_COMMAND_RE = re.compile(r"^kuara\s+hook\s+[\w-]+\s+--agent\s+antigravity$")
_CLAUDE_THIN_COMMAND_RE = re.compile(r"^kuara\s+hook\s+[\w-]+\s+--agent\s+claude$", re.ASCII)
_CLAUDE_PLUGIN_ROOT_COMMAND_RE = re.compile(
    r'^python3?\s+"\$\{CLAUDE_PLUGIN_ROOT\}/scripts/harness/cli\.py"\s+hook\s+[\w-]+\s+--agent\s+claude$',
    re.ASCII,
)
CLAUDE_HOOKS_FILE = dialect.CLAUDE_HOOKS_REL
CLAUDE_AGENT = "claude"
CLAUDE_PROJECT_DIR = dialect.CLAUDE_PROJECT_DIR
CLAUDE_HOOK_EVENTS = dialect.CLAUDE_RENDERED_EVENTS
CLAUDE_AGENT_MODELS = frozenset({"haiku", "sonnet", "inherit"})
CLAUDE_AGENT_TOOLS: dict[str, frozenset[str]] = {
    name: frozenset(tools) for name, tools in dialect.get_dialect("claude").subagent_tools.items()
}
CLAUDE_ANY_AGENT_TOOLS = frozenset(tool for tools in CLAUDE_AGENT_TOOLS.values() for tool in tools)
CLAUDE_WRITE_OR_SHELL_TOOLS = frozenset(
    {"Write", "Edit", "MultiEdit", "NotebookEdit", "Bash", "PowerShell"}
)
CLAUDE_READ_ONLY_AGENTS = frozenset({"researcher", "planner"})
MCP_TOOL_PATTERN = re.compile(r"^mcp__[A-Za-z0-9_-]+__[A-Za-z0-9_-]+$")
CLAUDE_PACK_HOOK_COMMAND_RE = re.compile(
    r'python3? "\$\{CLAUDE_PROJECT_DIR\}/(?:\.harness/packs|\.harness/policies)/[a-z0-9-]+/scripts/'
    r'[A-Za-z0-9_.-]+\.py"(?: --agent claude)?',
    re.ASCII,
)
DRIVE_PATH = re.compile(r"^[A-Za-z]:[\\/]")

PLUGIN = "plugin"
PLUGIN_NAME = "kuara"
PLUGIN_FIELDS = ("displayName", "version", "description")
PLUGIN_ROOT_FORBIDDEN = ("hooks.json",)
PLUGIN_ANYWHERE_FORBIDDEN = ("mcp_config.json", ".mcp.json", "mcp.json")
CODEX_NATIVE_MANIFEST_FILES = (
    ".codex-plugin/plugin.json",
    "plugin/.codex-plugin/plugin.json",
    ".agents/plugins/marketplace.json",
)
NATIVE_MANIFEST_FILES = (
    ".claude-plugin/marketplace.json",
    ".claude-plugin/plugin.json",
    ".antigravity-plugin/plugin.json",
    "gemini-extension.json",
    *CODEX_NATIVE_MANIFEST_FILES,
)
CANONICAL_REPO_URL = "https://github.com/dominato-labs/kuara"
CANONICAL_OWNER_URL = "https://github.com/MatheusR0drigues"
NATIVE_LICENSE = "MIT"
_SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_MCP_FORBIDDEN_REFS = PLUGIN_ANYWHERE_FORBIDDEN
OTHER_IDE_DIRS = frozenset({".claude", ".kiro", ".codex"})
PLUGIN_FORBIDDEN_DIRS = OTHER_IDE_DIRS
RESERVED_AGENT_NAMES = frozenset({"self", "browser", "research", "deepagent", "review-agent"})
AGENT_TOOLS: dict[str, frozenset[str]] = {
    "researcher": frozenset({"read_file"}),
    "planner": frozenset({"read_file", "search_web"}),
    "implementer": frozenset(
        {"read_file", "edit_file", "write_file", "run_command", "manage_task"}
    ),
    "code-reviewer": frozenset({"read_file", "run_command", "manage_task"}),
    "security-auditor": frozenset({"read_file", "run_command", "manage_task"}),
}
ANY_AGENT_TOOLS = frozenset(tool for tools in AGENT_TOOLS.values() for tool in tools)
WRITE_OR_SHELL_TOOLS = frozenset(
    {
        "edit_file",
        "write_file",
        "write_to_file",
        "replace_file_content",
        "multi_replace_file_content",
        "run_command",
        "send_command_input",
    }
)
AUDITOR_AGENTS = frozenset({"code-reviewer", "security-auditor"})
AGENT_MODELS = frozenset({"inherit", "flash", "flash_lite", "pro"})
VERDICT_TERMS = ("PASS", "FAIL", "blocker", "major", "minor")
SHARED_SCRIPTS = ("check_secrets.py", "validate_spec.py")
CORE_SKILL_NAMES = frozenset(
    {
        "spec-fast-track",
        "spec-driven",
        "review",
        "fix-bug",
        "write-tests",
        "git-worktree-flow",
    }
)
LEAK_TERMS = re.compile(r"(?i)\bAP-00[1-6]\b|\.kiro\b|\{\{")
PRIVATE_TOKEN_RE = re.compile(r"src/[a-z0-9_-]+/|[a-z0-9]+(?:-[a-z0-9]+)*")
# SHA-256 digests of lowercase private project/client identifiers and internal paths (ADR-0026).
PRIVATE_TOKEN_HASHES = frozenset(
    {
        "24f5c2c2af437a1175c4ff3baff47b06fbc9d95277753d833b1be71f2faf07fd",
        "314718a1579424f5c2d38c27c21f03c2c0028e9f0cf62bd4e503c1ae3c36ac1e",
        "b66f392490c54d546a69585e711e6baf85468d03a9897337a18e2f165124f025",
        "ce815334aa5b6865a49df82651b44fd9e0a660290619bc73b859a68cfced455a",
        "d3a50fe9cd63963b6e4c2637c83d7af0f4b9f16b15c6bc050302d95fea4b2ed9",
        "d43d73447fca72aabcf91917c5f935621d8b903396b42551e8705e8753d90ea0",
    }
)
HINT = (
    "Fix the files listed above. Keep AGENTS.md a short map (detail goes to rules or skills), "
    "keep every rule below 24000 bytes with valid front matter, wire .agents/hooks.json with "
    "`python ../scripts/harness/cli.py hook <event> --agent antigravity` (no double quotes) and "
    "keep plugin/ free of private-domain and other-IDE content. Never edit this gate to make it "
    "pass."
)


def parse_front_matter(text: str) -> dict[str, str] | None:
    """Flat `key: value` YAML front matter; None when the file does not start with one."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip("\"'")
    return meta


def body_of(text: str) -> str:
    """Everything after the closing `---` of the front matter (the whole text without one)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[index + 1 :])
    return text


YAML_INDICATORS = tuple("-?:,[]{}#&*!|>'\"%@`")
_YAML_GLOB_WILDCARDS = ("*", "?", "[", "{")


def _raw_front_matter_field(text: str, key: str) -> str | None:
    """Return raw value after `<key>:` inside `--- ... ---` before quote stripping, or None."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None
    for line in lines[1:end]:
        if ":" in line and not line.startswith((" ", "\t", "-")):
            field, value = line.split(":", 1)
            if field.strip() == key:
                return value.strip()
    return None


def _check_globs_value(raw_value: str | None, where: str) -> list[str]:
    """Validate raw `globs:` front-matter value for non-empty patterns and quoted YAML wildcards."""
    if raw_value is None or not raw_value.strip():
        return [f"{where}: trigger glob needs `globs` (comma-separated patterns)"]
    stripped = raw_value.strip()
    is_quoted = len(stripped) >= 2 and stripped[0] in ('"', "'") and stripped[-1] == stripped[0]
    if not is_quoted and any(ch in _YAML_GLOB_WILDCARDS for ch in stripped):
        return [f"{where}: globs with YAML wildcards must be quoted"]
    inner = stripped[1:-1] if is_quoted else stripped
    if not inner.strip() or any(not item.strip() for item in inner.split(",")):
        return [f"{where}: trigger glob needs non-empty `globs` patterns (no empty items)"]
    return []


def yaml_problems(text: str) -> list[str]:
    """Front-matter values that a real YAML parser would reject or misread.

    Antigravity parses front matter with a full YAML parser; an unquoted value containing `: `
    or starting with an indicator character makes the whole block invalid, and the skill, rule
    or subagent silently disappears.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    problems: list[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line or line.startswith((" ", "\t", "-", "#")):
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        if not value or value[0] in "\"'[{" or value in ("|", ">"):
            continue
        if (
            ": " in value
            or value.endswith(":")
            or " #" in value
            or value.startswith(YAML_INDICATORS)
        ):
            problems.append(
                f"`{key}` must be quoted (its value contains `: `, ` #` or a leading "
                "YAML indicator)"
            )
    return problems


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def fold_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _check_agents_file(paths: Sequence[Path], root: Path) -> list[str]:
    """Line and byte limits for each file of the guidance set; required sections in their union.

    `paths[0]` is the guidance file itself, the one named by missing-section errors.
    """
    errors: list[str] = []
    folded: list[str] = []
    for path in paths:
        where = rel(path, root)
        raw_bytes = path.read_bytes()
        if len(raw_bytes) >= AGENTS_MAX_BYTES:
            errors.append(
                f"{where}: {len(raw_bytes)} bytes; guidance file must stay below "
                f"{AGENTS_MAX_BYTES} bytes. Move detail into .agents/rules, plugin rules or skills."
            )
        lines = read(path).splitlines()
        if len(lines) > AGENTS_MAX_LINES:
            errors.append(
                f"{where}: {len(lines)} lines; the limit is {AGENTS_MAX_LINES}. "
                "Move detail into .agents/rules, plugin rules or skills."
            )
        folded += [fold_accents(line) for line in lines]
    where = rel(paths[0], root)
    errors.extend(
        f"{where}: missing section `{section}`"
        for section in REQUIRED_SECTIONS
        if not any(line.startswith(fold_accents(section)) for line in folded)
    )
    return errors


def _active_providers(root: Path) -> tuple[str, ...]:
    """Detect active providers for `root` (source repo itself stays Antigravity)."""
    if (root / PLUGIN / "plugin.json").is_file():
        return ("antigravity",)
    configured: list[str] = []
    target = config.resolve_config_path(root)
    if target.is_file():
        try:
            data = tomllib.loads(target.read_text(encoding="utf-8-sig"))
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


def _check_guidance(path: Path, root: Path, *, provider: str = "antigravity") -> list[str]:
    paths, errors = dialect.get_dialect(provider).guidance_set(path, root)
    return [*errors, *_check_agents_file(paths, root)]


def check_agents_md(root: Path) -> list[str]:
    path = root / "AGENTS.md"
    if not path.is_file():
        return ["AGENTS.md: file is missing"]
    return _check_guidance(path, root, provider="antigravity")


def check_claude_md(root: Path) -> list[str]:
    if "claude" not in _active_providers(root) and not (root / "CLAUDE.md").is_file():
        return []
    path = root / "CLAUDE.md"
    if not path.is_file():
        return ["CLAUDE.md: file is missing"]
    return _check_guidance(path, root, provider="claude")


def check_agents_template(root: Path) -> list[str]:
    """The AGENTS.md template projected into new repositories obeys the same contract."""
    path = root / AGENTS_TEMPLATE
    return _check_guidance(path, root) if path.is_file() else []


def check_rule_file(path: Path, root: Path) -> list[str]:
    where = rel(path, root)
    data = path.read_bytes()
    errors: list[str] = []
    if len(data) >= RULE_MAX_BYTES:
        errors.append(f"{where}: {len(data)} bytes; a rule must stay below {RULE_MAX_BYTES} bytes")
    text = data.decode("utf-8-sig", errors="replace")
    meta = parse_front_matter(text)
    if meta is None:
        errors.append(f"{where}: must start with a `---` front-matter block")
        return errors
    errors.extend(f"{where}: invalid YAML: {p}" for p in yaml_problems(text))
    trigger = meta.get("trigger", "")
    if trigger not in RULE_TRIGGERS:
        errors.append(f"{where}: trigger must be one of {', '.join(RULE_TRIGGERS)}")
    if trigger == "model_decision" and not meta.get("description"):
        errors.append(f"{where}: trigger model_decision needs a `description`")
    if trigger == "glob":
        errors.extend(_check_globs_value(_raw_front_matter_field(text, "globs"), where))
    return errors


def _parse_claude_front_matter(text: str) -> dict[str, str | list[str]] | None:
    """Flat or list-valued YAML front matter for Claude Code rules."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None
    meta: dict[str, str | list[str]] = {}
    current_key: str | None = None
    for line in lines[1:end]:
        stripped = line.strip()
        if stripped.startswith("- ") and current_key:
            item = stripped[2:].strip().strip("\"'")
            val = meta.get(current_key)
            if isinstance(val, list):
                val.append(item)
            else:
                meta[current_key] = [item]
            continue
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, value = line.split(":", 1)
            current_key = key.strip()
            val_str = value.strip().strip("\"'")
            if val_str == "[]":
                meta[current_key] = []
            elif val_str:
                meta[current_key] = val_str
            else:
                meta[current_key] = []
    return meta


def _check_claude_paths_frontmatter(text: str, where: str) -> list[str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return []
    raw_items: list[str] = []
    found = False
    for idx in range(1, end):
        line = lines[idx]
        if ":" not in line or line.startswith((" ", "\t", "-")):
            continue
        key, value = line.split(":", 1)
        if key.strip() != "paths":
            continue
        found = True
        raw_val = value.strip()
        if raw_val:
            if raw_val.startswith("[") and raw_val.endswith("]"):
                inner = raw_val[1:-1].strip()
                if not inner:
                    return [f"{where}: paths must be a non-empty list"]
                raw_items = [part.strip() for part in inner.split(",")]
            else:
                return [f"{where}: paths must be a non-empty list"]
        else:
            for sub in lines[idx + 1 : end]:
                stripped = sub.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if ":" in sub and not sub.startswith((" ", "\t", "-")):
                    break
                if stripped.startswith("-"):
                    raw_items.append(stripped[1:].strip())
                else:
                    break
            if not raw_items:
                return [f"{where}: paths must be a non-empty list"]
        break
    if not found:
        return []
    errors: list[str] = []
    for raw_item in raw_items:
        if not raw_item:
            errors.append(f"{where}: paths contains an empty item")
            continue
        is_quoted = len(raw_item) >= 2 and raw_item[0] in ('"', "'") and raw_item[-1] == raw_item[0]
        inner_item = raw_item[1:-1] if is_quoted else raw_item
        if not inner_item.strip():
            errors.append(f"{where}: paths contains an empty item")
            continue
        if not is_quoted and any(ch in _YAML_GLOB_WILDCARDS for ch in raw_item):
            errors.append(
                f"{where}: paths item `{raw_item}` with YAML wildcard must be quoted "
                '(e.g. "**/*.py")'
            )
    return errors


def check_claude_rule_file(path: Path, root: Path) -> list[str]:
    where = rel(path, root)
    data = path.read_bytes()
    errors: list[str] = []
    if len(data) >= RULE_MAX_BYTES:
        errors.append(f"{where}: {len(data)} bytes; a rule must stay below {RULE_MAX_BYTES} bytes")
    text = data.decode("utf-8-sig", errors="replace")
    if not text.lstrip().startswith("---"):
        return errors
    meta = _parse_claude_front_matter(text)
    if meta is None:
        errors.append(f"{where}: invalid front-matter block")
        return errors
    errors.extend(f"{where}: invalid YAML: {p}" for p in yaml_problems(text))
    if "trigger" in meta:
        errors.append(f"{where}: trigger is forbidden in Claude Code rules")
    if "globs" in meta:
        errors.append(f"{where}: globs is forbidden in Claude Code rules (use paths:)")
    if "paths" in meta:
        errors.extend(_check_claude_paths_frontmatter(text, where))
    return errors


def check_claude_rules(root: Path) -> list[str]:
    rules_dir = root / ".claude" / "rules"
    if not rules_dir.is_dir():
        return []
    return [
        error
        for path in sorted(rules_dir.rglob("*.md"))
        for error in check_claude_rule_file(path, root)
    ]


def _sha256_lf(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def check_project_rules_parity(root: Path) -> list[str]:
    """Verify LF-normalized SHA-256 body parity between `.agents/rules/` and `.harness/project/`."""
    project_dir = root / ".harness" / "project"
    if not project_dir.is_dir():
        return []
    rules_dir = root / ".agents" / "rules"
    errors: list[str] = []
    for stem in config.INIT_TEMPLATE_NAMES:
        canonical = project_dir / f"{stem}.md"
        mirror = rules_dir / f"{stem}.md"
        if (
            canonical.is_file()
            and not canonical.is_symlink()
            and mirror.is_file()
            and not mirror.is_symlink()
        ):
            canon_digest = _sha256_lf(read(canonical).strip())
            mirror_digest = _sha256_lf(body_of(read(mirror)).strip())
            if canon_digest != mirror_digest:
                errors.append(
                    f".agents/rules/{stem}.md: body differs from canonical "
                    f".harness/project/{stem}.md (sync both files)"
                )
    return errors


def check_rules(root: Path) -> list[str]:
    if "antigravity" not in _active_providers(root):
        return []
    return [
        error
        for path in sorted((root / ".agents" / "rules").glob("*.md"))
        for error in check_rule_file(path, root)
    ]


class SkillsRefRunner(Protocol):
    """Callable protocol matching `subprocess.run` for `skills-ref` invocation."""

    def __call__(
        self,
        args: list[str],
        /,
        *,
        capture_output: bool = ...,
        text: Literal[True] = ...,
        shell: bool = ...,
        timeout: int = ...,
        check: bool = ...,
    ) -> subprocess.CompletedProcess[str]: ...


def has_negative_polarity_description(desc: str) -> bool:
    """Return True when `desc` declares an explicit negative scope boundary in PT-BR."""
    return NEGATIVE_DESC_RE.search(desc) is not None


def has_negative_polarity_body(body: str) -> bool:
    """Return True when `body` declares a negative-usage section or clause in PT-BR."""
    return NEGATIVE_BODY_RE.search(body) is not None


def resolve_skills_ref_binary(
    which: Callable[[str], str | None] = shutil.which,
) -> str | None:
    """Locate optional `skills-ref` binary via `which` (never npx -y, uvx, or @latest)."""
    resolved = which("skills-ref")
    return resolved if resolved else None


def validate_skill_aaif(
    folder: Path,
    meta: dict[str, str],
    body: str,
    *,
    raw_lf_bytes: int,
    which: Callable[[str], str | None] = shutil.which,
    runner: SkillsRefRunner = subprocess.run,
) -> list[str]:
    """Validate AAIF/agentskills.io conformance, negative polarity, and optional `skills-ref`."""
    slug = folder.name
    errors: list[str] = []
    if raw_lf_bytes > SKILL_MAX_BYTES:
        errors.append(
            f"{slug}: SKILL.md is {raw_lf_bytes} B LF (max {SKILL_MAX_BYTES} B; "
            "move details to references/*.md)"
        )
    unknown_keys = sorted(set(meta.keys()) - AAIF_ALLOWED_FRONTMATTER_KEYS)
    if unknown_keys:
        errors.append(f"{slug}: disallowed AAIF frontmatter keys: {', '.join(unknown_keys)}")
    compatibility = meta.get("compatibility")
    if compatibility is not None and not (1 <= len(compatibility) <= COMPATIBILITY_MAX):
        errors.append(
            f"{slug}: `compatibility` must be 1-{COMPATIBILITY_MAX} characters "
            f"(got {len(compatibility)})"
        )
    description = meta.get("description", "")
    if not has_negative_polarity_description(description):
        errors.append(f"{slug}: missing negative polarity in description")
    if not has_negative_polarity_body(body):
        errors.append(
            f"{slug}: missing negative polarity clause/section (`Quando NÃO usar`) in body"
        )

    binary = resolve_skills_ref_binary(which)
    if binary is not None:
        argv = [binary, "validate", str(folder)]
        try:
            completed = runner(
                argv,
                capture_output=True,
                text=True,
                shell=False,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired:
            errors.append(f"{slug}: skills-ref validate timed out after 30s")
        else:
            if completed.returncode != 0:
                lines = (completed.stderr or completed.stdout or "").strip().splitlines()
                detail = lines[0] if lines else f"exit code {completed.returncode}"
                errors.append(f"{slug}: skills-ref validate failed: {detail}")
    return errors


def check_skill_folder(folder: Path, root: Path) -> list[str]:
    skill = folder / "SKILL.md"
    where = rel(skill, root)
    if not skill.is_file():
        return [f"{rel(folder, root)}: SKILL.md is missing"]
    raw_lf = skill.read_bytes().replace(b"\r\n", b"\n")
    text = raw_lf.decode("utf-8-sig", errors="replace")
    meta = parse_front_matter(text)
    if meta is None:
        return [f"{where}: must start with a `---` front-matter block"]
    errors = [f"{where}: invalid YAML: {p}" for p in yaml_problems(text)]
    name = meta.get("name", "")
    if name != folder.name:
        errors.append(f"{where}: name `{name}` must equal the folder name `{folder.name}`")
    if not SKILL_NAME.match(folder.name) or len(folder.name) > SKILL_NAME_MAX:
        errors.append(f"{where}: name must be lowercase letters, digits and hyphens (max 64)")
    description = meta.get("description", "")
    if not DESCRIPTION_MIN <= len(description) <= DESCRIPTION_MAX:
        errors.append(
            f"{where}: description must be {DESCRIPTION_MIN}-{DESCRIPTION_MAX} characters "
            "and say what the skill does and when to use it"
        )
    body = body_of(text)
    errors.extend(
        f"{where}: {err}"
        for err in validate_skill_aaif(folder, meta, body, raw_lf_bytes=len(raw_lf))
    )
    return errors


def _folders(directory: Path) -> list[Path]:
    return sorted(p for p in directory.iterdir() if p.is_dir()) if directory.is_dir() else []


def check_skills(root: Path) -> list[str]:
    if not {"antigravity", "codex"}.intersection(_active_providers(root)):
        return []
    return [
        error
        for folder in _folders(root / ".agents" / "skills")
        for error in check_skill_folder(folder, root)
    ]


def check_claude_skills(root: Path) -> list[str]:
    if "claude" not in _active_providers(root) and not (root / ".claude" / "skills").is_dir():
        return []
    return [
        error
        for folder in _folders(root / ".claude" / "skills")
        for error in check_skill_folder(folder, root)
    ]


def _check_claude_agent_tools(name: str, value: str, where: str) -> list[str]:
    tools = [item.strip() for item in value.split(",") if item.strip()]
    if not tools:
        return [f"{where}: missing or empty `tools` list (expected e.g. `Read, Grep, Glob`)"]
    errors: list[str] = []
    mcp_tools = [tool for tool in tools if MCP_TOOL_PATTERN.fullmatch(tool)]
    unknown = [
        tool for tool in tools if tool not in CLAUDE_ANY_AGENT_TOOLS and tool not in mcp_tools
    ]
    if unknown:
        errors.append(
            f"{where}: unknown tools {', '.join(unknown)} "
            f"(known: {', '.join(sorted(CLAUDE_ANY_AGENT_TOOLS))})"
        )
    if name in CLAUDE_READ_ONLY_AGENTS:
        writes = [tool for tool in tools if tool in CLAUDE_WRITE_OR_SHELL_TOOLS]
        if writes:
            errors.append(
                f"{where}: {name} must stay read-only; remove write/shell tools {', '.join(writes)}"
            )
    if name in AUDITOR_AGENTS:
        errors += [
            f"{where}: review agent {name} must not use MCP tool {tool}" for tool in mcp_tools
        ]
    expected = CLAUDE_AGENT_TOOLS.get(name)
    if expected is not None:
        disallowed = [tool for tool in tools if tool not in expected and tool not in unknown]
        if disallowed:
            errors.append(
                f"{where}: tools {', '.join(disallowed)} are not allowed for `{name}` "
                f"(expected: {', '.join(sorted(expected))})"
            )
        missing = sorted(expected - set(tools))
        if missing:
            errors.append(f"{where}: missing required tools for `{name}`: {', '.join(missing)}")
    return errors


def _check_claude_agent(path: Path, root: Path) -> list[str]:
    where = rel(path, root)
    text = read(path)
    meta = parse_front_matter(text)
    if meta is None:
        return [f"{where}: must start with a `---` front-matter block"]
    errors = [f"{where}: invalid YAML: {p}" for p in yaml_problems(text)]
    name = meta.get("name", "")
    if name != path.stem:
        errors.append(f"{where}: name `{name}` must equal the file name `{path.stem}`")
    if name in RESERVED_AGENT_NAMES or path.stem in RESERVED_AGENT_NAMES:
        errors.append(f"{where}: name `{name}` collides with a reserved agent name")
    description = meta.get("description", "")
    if not DESCRIPTION_MIN <= len(description) <= DESCRIPTION_MAX:
        errors.append(
            f"{where}: description must be {DESCRIPTION_MIN}-{DESCRIPTION_MAX} characters"
        )
    if "subagent" in meta:
        errors.append(f"{where}: `subagent` is forbidden in Claude Code agents")
    if "mainAgent" in meta:
        errors.append(f"{where}: `mainAgent` is forbidden in Claude Code agents")
    if "model" in meta:
        model = meta["model"]
        if model not in CLAUDE_AGENT_MODELS:
            errors.append(
                f"{where}: model `{model}` must be one of {', '.join(sorted(CLAUDE_AGENT_MODELS))}"
            )
    errors += _check_claude_agent_tools(name, meta.get("tools", ""), where)
    body = body_of(text)
    if "send_message" in body:
        errors.append(f"{where}: `send_message` is forbidden in Claude Code agents")
    if name in AUDITOR_AGENTS:
        missing = [term for term in VERDICT_TERMS if term not in body]
        if missing:
            errors.append(
                f"{where}: auditor prompt must use the verdict vocabulary PASS | FAIL and "
                f"[blocker | major | minor]; missing {', '.join(missing)}"
            )
    return errors


def check_claude_agents(root: Path) -> list[str]:
    if "claude" not in _active_providers(root) and not (root / ".claude" / "agents").is_dir():
        return []
    agents_dir = root / ".claude" / "agents"
    if not agents_dir.is_dir():
        return []
    return [
        error
        for path in sorted(agents_dir.glob("*.md"))
        for error in _check_claude_agent(path, root)
    ]


def _local_markdown_refs(text: str) -> set[str]:
    """Local file targets of markdown links `[label](target)` (URLs and placeholders excluded)."""
    refs: set[str] = set()
    for raw in MD_LINK_REF.findall(text):
        target = raw.split("#", 1)[0].rstrip(".,:;")
        if (
            not target
            or "://" in target
            or "..." in raw
            or target.startswith(("mailto:", "tel:", "/"))
            or DRIVE_PATH.match(target)
            or any(char in target for char in "<>*{}")
        ):
            continue
        refs.add(target)
    return refs


def guidance_files(root: Path) -> Iterator[Path]:
    providers = _active_providers(root)
    if (root / "AGENTS.md").is_file():
        yield root / "AGENTS.md"
    if "claude" in providers and (root / "CLAUDE.md").is_file():
        yield root / "CLAUDE.md"
    if (root / "README.md").is_file():
        yield root / "README.md"
    if "antigravity" in providers:
        yield from sorted((root / ".agents" / "rules").glob("*.md"))
    if "antigravity" in providers or "codex" in providers:
        yield from sorted((root / ".agents" / "skills").glob("*/**/*.md"))
    if "codex" in providers:
        base = root / ".codex" / "instructions"
        if not base.parent.is_symlink() and not base.is_symlink():
            yield from sorted(
                path
                for path in base.rglob("*.md")
                if not path.is_symlink()
                and not any(
                    parent.is_symlink() for parent in path.parents if parent.is_relative_to(base)
                )
            )
    if "claude" in providers:
        yield from sorted((root / ".claude" / "rules").rglob("*.md"))
        yield from sorted((root / ".claude" / "skills").glob("*/**/*.md"))
    yield from sorted((root / "docs").glob("*.md"))
    yield from sorted((root / "docs" / "context").glob("*.md"))


def _is_standalone_kit_guidance(path: Path, root: Path) -> bool:
    rel_path = rel(path, root)
    if rel_path.startswith((".agents/skills/", ".claude/skills/", ".codex/instructions/")):
        return True
    if rel_path.startswith(
        (".claude/rules/core/", ".claude/rules/packs/", ".claude/rules/policies/")
    ):
        return True
    if rel_path.startswith(".claude/rules/project/"):
        return False
    if rel_path.startswith((".agents/rules/", ".claude/rules/")):
        return path.name not in PROJECT_RULE_FILES
    return False


def check_references(root: Path) -> list[str]:
    errors: list[str] = []
    is_standalone = not (root / PLUGIN / "plugin.json").is_file()
    is_thin_repo = (
        is_standalone
        and config.detect_layout(root) == config.DOTDIR_LAYOUT
        and not (root / ".harness" / "runtime").exists()
    )
    for path in guidance_files(root):
        text = read(path)
        rel_path = rel(path, root)
        relax_kit = is_standalone and _is_standalone_kit_guidance(path, root)
        refs = {ref.split("::")[0].rstrip(".,:;") for ref in PATH_REF.findall(text)}
        missing_backticks = {
            r
            for r in refs
            if not (root / r).exists()
            and not (is_standalone and r == "docs/adr/")
            and not (
                is_thin_repo
                and (
                    r in {".harness/runtime/", ".harness/core.toml"}
                    or (relax_kit and r.startswith(".harness/runtime/"))
                )
            )
            and not (relax_kit and r == ".agents/mcp_config.json")
            and not (relax_kit and r.startswith(STANDALONE_OPTIONAL_PREFIXES))
        }
        missing_links = {
            r
            for r in _local_markdown_refs(text)
            if not (path.parent / r).exists()
            and not (root / r).exists()
            and not (
                relax_kit
                and (
                    r.startswith(STANDALONE_OPTIONAL_PREFIXES)
                    or (
                        rel_path.startswith((".agents/skills/", ".claude/skills/"))
                        and r.startswith("../")
                    )
                )
            )
        }
        missing = sorted(missing_backticks | missing_links)
        if missing:
            errors.append(f"{rel_path}: references missing paths: {', '.join(missing)}")
    return errors


def hook_commands(doc: dict[str, object]) -> list[str]:
    """Every command of every handler entry of the hooks document, in document order."""
    entries, _ = dialect.walk(doc)
    return [command for entry in entries for command in entry.commands]


_commands = hook_commands  # former name, kept for tests/harness/test_check_hooks.py


def matchers(data: object, event: str) -> list[str]:
    """Matcher of every entry wired to `event` in the `{group: {Event: [...]}}` hooks shape."""
    found: list[str] = []
    table = cast(dict[str, object], data) if isinstance(data, dict) else {}
    for group in table.values():
        entries = cast(dict[str, object], group).get(event) if isinstance(group, dict) else None
        if isinstance(entries, list):
            for raw in cast(list[object], entries):
                entry = cast(dict[str, object], raw) if isinstance(raw, dict) else {}
                found.append(str(entry.get("matcher", "")))
    return found


def _load_json(path: Path, root: Path, errors: list[str]) -> object | None:
    try:
        return json.loads(read(path))
    except json.JSONDecodeError as exc:
        errors.append(f"{rel(path, root)}: not valid JSON ({exc.msg})")
        return None


def _path_tokens(command: str) -> list[str]:
    """Tokens that name a relative filesystem path (URLs, flags and absolute paths excluded)."""
    tokens: list[str] = []
    for raw in command.split():
        token = raw.strip("\"'")
        if token.startswith(CLAUDE_PROJECT_DIR + "/"):
            token = token[len(CLAUDE_PROJECT_DIR) + 1 :]
        if "/" not in token and "\\" not in token:
            continue
        if token.startswith(("-", "/", "~", "$", "%")) or "://" in token or DRIVE_PATH.match(token):
            continue
        tokens.append(token)
    return tokens


def _cli_rel_for(layout: config.Layout) -> str:
    return (layout.runtime_rel / "cli.py").as_posix()


def _harness_command_re(cli_rel: str) -> re.Pattern[str]:
    return re.compile(
        rf"^python3?\s+\.\./{re.escape(cli_rel)}\s+hook\s+[\w-]+\s+--agent\s+{re.escape(AGENT)}$"
    )


def _hint(layout: config.Layout) -> str:
    if layout == config.SOURCE_LAYOUT:
        return HINT
    cli_rel = _cli_rel_for(layout)
    return (
        "Fix the files listed above. Keep AGENTS.md a short map (detail goes to rules or skills), "
        "keep every rule below 24000 bytes with valid front matter, wire .agents/hooks.json with "
        "`kuara hook <event> --agent antigravity` (Thin-Repo) or "
        f"`python ../{cli_rel} hook <event> --agent antigravity` (--vendored, no double quotes) "
        "and keep plugin/ free of private-domain and other-IDE content. Never edit this gate to "
        "make it pass."
    )


def _check_command(command: str, label: str, root: Path, *, cli_rel: str = CLI) -> list[str]:
    """Rules every hook command obeys, harness CLI or pack script (ADR-0004, CWD = .agents/)."""
    errors: list[str] = []
    if '"' in command:
        errors.append(
            f"{label}: commands must contain no double quotes (Antigravity escapes them before "
            f"cmd.exe runs the hook); use `python ../{cli_rel} hook <event> --agent {AGENT}`"
        )
    for token in _path_tokens(command):
        normalized = token.replace("\\", "/")
        if not normalized.startswith("../"):
            errors.append(
                f"{label}: path `{token}` is relative to the repository root, but Antigravity "
                f"runs hooks from .agents/; use `../{normalized}`"
            )
        elif normalized.endswith(".py") and not (root / ".agents" / normalized).resolve().is_file():
            errors.append(f"{label}: `{token}` does not exist (resolved from .agents/)")
    return errors


def _check_harness_call(
    command: str, event: str, matcher: str | None, label: str, *, cli_rel: str = CLI
) -> tuple[str | None, list[str]]:
    """Validate one harness CLI call; return the harness event it wires (None if invalid)."""
    errors: list[str] = []
    call = HOOK_CALL.search(command)
    if call is None:
        return None, [
            f"{label}: harness call must be `python ../{cli_rel} hook <event> --agent {AGENT}`"
        ]
    cli_event, agent = call.groups()
    expected = HOOK_EVENTS.get(event)
    if expected is None:
        return None, [
            f"{label}: {event} does not call the harness (harness events: {', '.join(HOOK_EVENTS)})"
        ]
    if agent != AGENT:
        errors.append(f"{label}: command uses --agent {agent}; expected --agent {AGENT}")
    if cli_event != expected:
        errors.append(f"{label}: {event} must call `hook {expected}`, not `hook {cli_event}`")
    if event in TOOL_EVENTS and matcher != "":
        errors.append(
            f'{label}: {event} entries calling the harness must use "matcher": "" so every tool '
            "(including MCP tools) passes through the guards"
        )
    return (cli_event if not errors else None), errors


def _check_entry(
    entry: dialect.HookEntry,
    root: Path,
    *,
    cli_rel: str = CLI,
    harness_command: re.Pattern[str] | None = None,
) -> tuple[list[str], int]:
    """Errors of one handler entry and how many valid harness CLI calls it holds.

    Every command that calls the CLI obeys the harness rules, kit entry or not (D17); the
    quoting and path rules of `_check_command` reach third-party entries only when the dialect
    says so.
    """
    if entry.owner == "kit":
        errors = [] if entry.commands else [f"{entry.label}: declares no `command`"]
    else:
        errors = dialect.third_party_errors(entry)
    event = entry.event
    entry_label = entry.label
    expected_command = HARNESS_COMMAND if harness_command is None else harness_command
    calls = 0
    for command in entry.commands:
        normalized_cmd = command.replace("\\", "/")
        is_thin_call = _THIN_HOOK_CALL_RE.search(normalized_cmd) is not None
        calls_cli = (
            is_thin_call
            or cli_rel in normalized_cmd
            or any(candidate in normalized_cmd for candidate in _KNOWN_CLI_RELS)
        )
        command_errors: list[str] = []
        if calls_cli or entry.owner == "kit" or dialect.QUOTES_RULE_APPLIES_TO_THIRD_PARTY:
            command_errors += _check_command(command, entry_label, root, cli_rel=cli_rel)
        if calls_cli:
            harness_event, call_errors = _check_harness_call(
                command, event, entry.matcher, entry_label, cli_rel=cli_rel
            )
            command_errors += call_errors
            stripped_cmd = command.strip()
            matches_exact = (
                cli_rel in normalized_cmd and expected_command.match(stripped_cmd) is not None
            ) or _AG_THIN_COMMAND_RE.fullmatch(stripped_cmd) is not None
            if (
                event in HOOK_EVENTS
                and not matches_exact
                and (not command_errors or (cli_rel not in normalized_cmd and not is_thin_call))
            ):
                command_errors.append(
                    f"{entry_label}: harness call must be exactly "
                    f"`kuara hook {HOOK_EVENTS[event]} --agent {AGENT}` or "
                    f"`python ../{cli_rel} hook {HOOK_EVENTS[event]} --agent {AGENT}`"
                )
            if harness_event is not None and not command_errors:
                calls += 1
        errors += command_errors
    return errors, calls


def _claude_harness_command_re(cli_rel: str) -> re.Pattern[str]:
    return re.compile(
        rf'python3? "\$\{{CLAUDE_PROJECT_DIR\}}/{re.escape(cli_rel)}"'
        rf" hook [\w-]+ --agent {re.escape(CLAUDE_AGENT)}",
        re.ASCII,
    )


def _check_claude_command(
    command: str,
    label: str,
    root: Path,
    *,
    cli_rel: str = CLI,
    harness_command: re.Pattern[str] | None = None,
) -> list[str]:
    """Rules every Claude Code hook command obeys (CWD = repository root)."""
    errors: list[str] = []
    expected = _claude_harness_command_re(cli_rel) if harness_command is None else harness_command
    if any(ord(c) < 32 or 127 <= ord(c) <= 159 or (c.isspace() and c != " ") for c in command):
        errors.append(
            f"{label}: commands must not contain control characters or non-ASCII "
            "whitespace (the shell does not split on them)"
        )
    stripped = command.strip(" ")
    allowed_quoted = (
        expected.fullmatch(stripped) is not None
        or _CLAUDE_PLUGIN_ROOT_COMMAND_RE.fullmatch(stripped) is not None
        or (
            cli_rel == ".harness/runtime/cli.py"
            and CLAUDE_PACK_HOOK_COMMAND_RE.fullmatch(stripped) is not None
        )
    )
    if '"' in command and not allowed_quoted:
        errors.append(
            f"{label}: commands must contain no double quotes except the kit command "
            f'`python "{CLAUDE_PROJECT_DIR}/{cli_rel}" hook <event> --agent {CLAUDE_AGENT}`'
        )
    for token in _path_tokens(command):
        normalized = token.replace("\\", "/")
        if normalized.endswith(".py") and not (root / normalized).resolve().is_file():
            errors.append(f"{label}: `{token}` does not exist")
    return errors


def _check_claude_harness_call(
    command: str, event: str, matcher: str | None, label: str, *, cli_rel: str = CLI
) -> tuple[str | None, list[str]]:
    errors: list[str] = []
    call = HOOK_CALL.search(command)
    if call is None:
        return None, [
            f"{label}: harness call must be "
            f'`python "{CLAUDE_PROJECT_DIR}/{cli_rel}" hook <event> --agent {CLAUDE_AGENT}`'
        ]
    cli_event, agent = call.groups()
    expected = CLAUDE_HOOK_EVENTS.get(event)
    if expected is None:
        return None, [
            f"{label}: {event} does not call the harness "
            f"(harness events: {', '.join(CLAUDE_HOOK_EVENTS)})"
        ]
    if agent != CLAUDE_AGENT:
        errors.append(f"{label}: command uses --agent {agent}; expected --agent {CLAUDE_AGENT}")
    if cli_event != expected:
        errors.append(f"{label}: {event} must call `hook {expected}`, not `hook {cli_event}`")
    if event in TOOL_EVENTS and matcher != "":
        errors.append(
            f'{label}: {event} entries calling the harness must use "matcher": "" so every tool '
            "(including MCP tools) passes through the guards"
        )
    return (cli_event if not errors else None), errors


def _check_claude_entry(
    entry: dialect.HookEntry,
    root: Path,
    *,
    cli_rel: str = CLI,
    harness_command: re.Pattern[str],
    adapter: dialect.DialectAdapter,
) -> tuple[list[str], int]:
    if entry.owner == "kit":
        errors = [] if entry.commands else [f"{entry.label}: declares no `command`"]
    else:
        errors = adapter.third_party_errors(entry)
    calls = 0
    for command in entry.commands:
        normalized_cmd = command.replace("\\", "/")
        is_thin_call = _THIN_HOOK_CALL_RE.search(normalized_cmd) is not None
        is_plugin_root_call = "${CLAUDE_PLUGIN_ROOT}/scripts/harness/cli.py" in normalized_cmd
        calls_cli = (
            is_thin_call
            or is_plugin_root_call
            or cli_rel in normalized_cmd
            or any(candidate in normalized_cmd for candidate in _KNOWN_CLI_RELS)
        )
        command_errors: list[str] = []
        if calls_cli or entry.owner == "kit" or adapter.quotes_rule_applies_to_third_party:
            command_errors += _check_claude_command(
                command,
                entry.label,
                root,
                cli_rel=cli_rel,
                harness_command=harness_command,
            )
        if calls_cli:
            harness_event, call_errors = _check_claude_harness_call(
                command, entry.event, entry.matcher, entry.label, cli_rel=cli_rel
            )
            command_errors += call_errors
            stripped_cmd = command.strip(" ")
            matches_exact = (
                (cli_rel in normalized_cmd and harness_command.fullmatch(stripped_cmd) is not None)
                or _CLAUDE_THIN_COMMAND_RE.fullmatch(stripped_cmd) is not None
                or _CLAUDE_PLUGIN_ROOT_COMMAND_RE.fullmatch(stripped_cmd) is not None
            )
            if (
                entry.event in CLAUDE_HOOK_EVENTS
                and not matches_exact
                and (
                    not command_errors
                    or (
                        cli_rel not in normalized_cmd
                        and not is_thin_call
                        and not is_plugin_root_call
                    )
                )
            ):
                migrate_hint = (
                    f"; run `python {cli_rel} init --force` to migrate"
                    if stripped_cmd in dialect.LEGACY_KIT_COMMANDS
                    else ""
                )
                command_errors.append(
                    f"{entry.label}: harness call must be exactly "
                    f"`kuara hook {CLAUDE_HOOK_EVENTS[entry.event]} --agent {CLAUDE_AGENT}` or "
                    f'`python "{CLAUDE_PROJECT_DIR}/{cli_rel}" hook '
                    f"{CLAUDE_HOOK_EVENTS[entry.event]} --agent {CLAUDE_AGENT}`{migrate_hint}"
                )
            if harness_event is not None and not command_errors:
                calls += 1
        errors += command_errors
    return errors, calls


def check_claude_hooks(root: Path) -> list[str]:
    adapter = dialect.get_dialect("claude")
    layout = config.detect_layout(root)
    cli_rel = _cli_rel_for(layout)
    harness_command = _claude_harness_command_re(cli_rel)
    path = root / CLAUDE_HOOKS_FILE
    if not path.is_file():
        return [
            f"{CLAUDE_HOOKS_FILE}: file is missing "
            f"(project it with `python {cli_rel} init --agent claude`)"
        ]
    try:
        doc = adapter.load(path.read_bytes())
    except dialect.HooksFileError as exc:
        return [str(exc)]
    errors = adapter.top_level_errors(doc)
    wired: Counter[str] = Counter()
    entries, shape_errors = adapter.walk(doc)
    for entry in entries:
        entry_errors, calls = _check_claude_entry(
            entry,
            root,
            cli_rel=cli_rel,
            harness_command=harness_command,
            adapter=adapter,
        )
        errors += entry_errors
        wired[entry.event] += calls
    errors += shape_errors
    errors.extend(
        f"{CLAUDE_HOOKS_FILE}: {event} has {wired[event]} harness entries; keep exactly one"
        for event in CLAUDE_HOOK_EVENTS
        if wired[event] > 1
    )
    missing = [
        f"{event} (hook {cli})" for event, cli in CLAUDE_HOOK_EVENTS.items() if not wired[event]
    ]
    if missing:
        errors.append(f"{CLAUDE_HOOKS_FILE}: missing harness events: {', '.join(missing)}")
    return errors


def _check_antigravity_hooks(root: Path) -> list[str]:
    layout = config.detect_layout(root)
    cli_rel = _cli_rel_for(layout)
    harness_command = _harness_command_re(cli_rel)
    path = root / HOOKS_FILE
    if not path.is_file():
        return [f"{HOOKS_FILE}: file is missing (project it with `python {cli_rel} init`)"]
    try:
        doc = dialect.load(path.read_bytes())
    except dialect.HooksFileError as exc:
        return [str(exc)]
    errors = dialect.top_level_errors(doc)
    wired: Counter[str] = Counter()
    # One walk per top-level key keeps the errors of each key in document order: the entry
    # errors of a key, then its shape errors, before the next key.
    for name, value in doc.items():
        entries, shape_errors = dialect.walk({name: value})
        for entry in entries:
            entry_errors, calls = _check_entry(
                entry, root, cli_rel=cli_rel, harness_command=harness_command
            )
            errors += entry_errors
            wired[entry.event] += calls
        errors += shape_errors
    # D16: count valid harness CLI calls per rendered event; pack commands never count.
    errors.extend(
        f"{HOOKS_FILE}: {event} has {wired[event]} harness entries; keep exactly one"
        for event in HOOK_EVENTS
        if wired[event] > 1
    )
    missing = [f"{event} (hook {cli})" for event, cli in HOOK_EVENTS.items() if not wired[event]]
    if missing:
        errors.append(f"{HOOKS_FILE}: missing harness events: {', '.join(missing)}")
    return errors


def check_codex_hooks(root: Path) -> list[str]:
    adapter = dialect.get_dialect("codex")
    path = root / adapter.hooks_rel
    if path.is_symlink() or not path.is_file():
        return [f"{adapter.hooks_rel}: expected a regular hooks file"]
    try:
        doc = adapter.load(path.read_bytes())
    except (OSError, dialect.HooksFileError) as exc:
        return [f"{adapter.hooks_rel}: {exc}"]
    entries, shape_errors = adapter.walk(doc)
    errors = [*adapter.top_level_errors(doc), *shape_errors]
    wired: Counter[str] = Counter()
    layout = config.detect_layout(root)
    runtime = (root / layout.runtime_rel / "cli.py").is_file()
    for entry in entries:
        errors.extend(adapter.third_party_errors(entry))
        raw_handler = entry.raw
        handler = cast(dict[str, object], raw_handler) if isinstance(raw_handler, dict) else {}
        if "onFailure" in handler:
            errors.append(f"{entry.label}: unsupported Codex field onFailure")
        expected = adapter.rendered_events.get(entry.event)
        if (
            expected
            and dialect.codex_hook_command(expected, layout if runtime else None) in entry.commands
        ):
            wired[entry.event] += 1
            if handler.get("type") != "command" or handler.get("async", False) is not False:
                errors.append(f"{entry.label}: Kûara hook must be a synchronous command")
            if {"commandWindows", "command_windows"} & handler.keys():
                errors.append(f"{entry.label}: Kûara hook must use the same command on Windows")
            if entry.matcher not in (None, ""):
                errors.append(f"{entry.label}: Kûara hook matcher must cover every invocation")
    errors.extend(
        f"{adapter.hooks_rel}: expected exactly one Kûara hook for {event}; found {wired[event]}"
        for event in adapter.rendered_events
        if wired[event] != 1
    )
    return errors


def check_hooks(root: Path) -> list[str]:
    errors: list[str] = []
    providers = _active_providers(root)
    if "antigravity" in providers:
        errors.extend(_check_antigravity_hooks(root))
    if "claude" in providers:
        errors.extend(check_claude_hooks(root))
    if "codex" in providers:
        errors.extend(check_codex_hooks(root))
    return errors


def _check_manifest_group(
    root: Path,
    base_dir: Path,
    manifest_name: str,
    *,
    layout: config.Layout,
    is_policy: bool,
    tree: _TreeSnapshot | None = None,
) -> list[str]:
    if not base_dir.is_dir():
        return []
    manifests = (
        sorted(p for p in tree.files if p.name == manifest_name and p.parent.parent == base_dir)
        if tree is not None
        else sorted(base_dir.glob(f"*/{manifest_name}"))
    )
    errors: list[str] = []
    for manifest in manifests:
        where = rel(manifest, root)
        try:
            if is_policy:
                config.load_policy(root, manifest.parent.name, layout=layout)
            else:
                config.load_pack(root, manifest.parent.name, layout=layout)
        except config.ConfigError as exc:
            errors.append(f"{where}: {exc}")
        try:
            raw_table = cast(dict[str, object], tomllib.loads(read(manifest)))
        except (OSError, tomllib.TOMLDecodeError):
            raw_table = {}
        section_key = "policy" if (is_policy and "policy" in raw_table) else "pack"
        meta_obj = raw_table.get(section_key)
        if isinstance(meta_obj, dict):
            raw_skills = cast(dict[str, object], meta_obj).get("skills")
            if isinstance(raw_skills, list):
                skill_strs = [
                    item for item in cast(list[object], raw_skills) if isinstance(item, str)
                ]
                if len(skill_strs) != len(set(skill_strs)):
                    errors.append(f"{where}: duplicate skill(s) in `skills`")
        rules_dir = manifest.parent / "rules"
        rule_files = (
            sorted(p for p in tree.files if p.parent == rules_dir and p.suffix == ".md")
            if tree is not None
            else sorted(rules_dir.glob("*.md"))
            if rules_dir.is_dir()
            else []
        )
        for rule_path in rule_files:
            errors.extend(check_rule_file(rule_path, root))
    return errors


def check_packs(root: Path, *, _packs_tree: _TreeSnapshot | None = None) -> list[str]:
    """Each installed pack/policy manifest loads with the config schema."""
    layout = config.detect_layout(root)
    errors = _check_manifest_group(
        root,
        root / layout.packs_rel,
        config.PACK_FILE,
        layout=layout,
        is_policy=False,
        tree=_packs_tree,
    )
    if layout.packs_contrib_rel != layout.packs_rel:
        errors.extend(
            _check_manifest_group(
                root,
                root / layout.packs_contrib_rel,
                config.PACK_FILE,
                layout=layout,
                is_policy=False,
            )
        )
    errors.extend(
        _check_manifest_group(
            root,
            root / layout.policies_rel,
            config.POLICY_FILE,
            layout=layout,
            is_policy=True,
        )
    )
    return errors


def _find_skill_cycle(graph: dict[str, tuple[str, ...]]) -> list[str] | None:
    """Return the first deterministic `requires_skills` cycle as `[a, ..., a]`, or None."""
    state: dict[str, int] = {}
    path: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        path.append(node)
        for dep in sorted(graph.get(node, ())):
            if dep not in graph:
                continue
            dep_state = state.get(dep, 0)
            if dep_state == 1:
                return [*path[path.index(dep) :], dep]
            if dep_state == 0:
                cycle = visit(dep)
                if cycle is not None:
                    return cycle
        path.pop()
        state[node] = 2
        return None

    for slug in sorted(graph):
        if state.get(slug, 0) == 0:
            cycle = visit(slug)
            if cycle is not None:
                return cycle
    return None


def check_catalog(
    root: Path,
    *,
    _plugin_tree: _TreeSnapshot | None = None,
    _packs_tree: _TreeSnapshot | None = None,
) -> list[str]:
    """Validate `<catalog_rel>` referential integrity, core skills, and cycles."""
    layout = config.detect_layout(root)
    catalog_rel = layout.catalog_rel.as_posix()
    has_plugin = (root / PLUGIN / "plugin.json").is_file()
    manifest = root / layout.catalog_rel
    if not manifest.is_file():
        return [f"{catalog_rel}: file is missing"] if has_plugin else []
    try:
        catalog = config.load_catalog(root, layout=layout)
    except config.ConfigError as exc:
        return [f"{catalog_rel}: {exc}"]

    errors: list[str] = []
    actual_core = frozenset(
        slug for slug, entry in catalog.skills.items() if entry.regime == "core"
    )
    if actual_core != CORE_SKILL_NAMES:
        missing_core = sorted(CORE_SKILL_NAMES - actual_core)
        extra_core = sorted(actual_core - CORE_SKILL_NAMES)
        parts: list[str] = []
        if missing_core:
            parts.append(f"missing: {', '.join(missing_core)}")
        if extra_core:
            parts.append(f"unexpected: {', '.join(extra_core)}")
        errors.append(f"{catalog_rel}: core regime mismatch ({'; '.join(parts)})")

    for level, prof in sorted(catalog.profiles.items()):
        for skill in prof.skills:
            if skill not in catalog.skills:
                errors.append(
                    f"{catalog_rel}: [profiles.{level}] references unknown skill `{skill}`"
                )

    for slug, entry in sorted(catalog.skills.items()):
        for target in entry.requires_skills:
            if target not in catalog.skills:
                errors.append(
                    f"{catalog_rel}: [skills.{slug}].requires_skills references unknown "
                    f"skill `{target}`"
                )
        for target in entry.composes_with:
            if target not in catalog.skills:
                errors.append(
                    f"{catalog_rel}: [skills.{slug}].composes_with references unknown "
                    f"skill `{target}`"
                )

    cycle = _find_skill_cycle(
        {slug: entry.requires_skills for slug, entry in catalog.skills.items()}
    )
    if cycle is not None:
        errors.append(f"{catalog_rel}: requires_skills dependency cycle: {' -> '.join(cycle)}")

    if has_plugin:
        plugin_skills_dir = root / PLUGIN / "skills"
        folder_names = (
            {d.name for d in _plugin_tree.dirs if d.parent == plugin_skills_dir}
            if _plugin_tree is not None
            else {p.name for p in _folders(plugin_skills_dir)}
        )
        for name in sorted(folder_names - set(catalog.skills)):
            errors.append(f"{PLUGIN}/skills/{name}: orphan skill folder missing from {catalog_rel}")
        for slug in sorted(catalog.skills):
            if not (plugin_skills_dir / slug / "SKILL.md").is_file():
                errors.append(
                    f"{catalog_rel}: skill `{slug}` has no {PLUGIN}/skills/{slug}/SKILL.md"
                )

    manifest_groups: list[tuple[Path, str, _TreeSnapshot | None]] = [
        (root / layout.packs_rel, config.PACK_FILE, _packs_tree),
        (root / layout.policies_rel, config.POLICY_FILE, None),
    ]
    if layout.packs_contrib_rel != layout.packs_rel:
        manifest_groups.append((root / layout.packs_contrib_rel, config.PACK_FILE, None))
    for base_dir, manifest_name, tree in manifest_groups:
        if not base_dir.is_dir():
            continue
        pack_manifests = (
            sorted(p for p in tree.files if p.name == manifest_name and p.parent.parent == base_dir)
            if tree is not None
            else sorted(base_dir.glob(f"*/{manifest_name}"))
        )
        for pack_manifest in pack_manifests:
            try:
                raw_table = cast(dict[str, object], tomllib.loads(read(pack_manifest)))
            except (OSError, tomllib.TOMLDecodeError):
                continue
            section_key = (
                "policy"
                if (manifest_name == config.POLICY_FILE and "policy" in raw_table)
                else "pack"
            )
            pack_obj = raw_table.get(section_key)
            if not isinstance(pack_obj, dict):
                continue
            pack_table = cast(dict[str, object], pack_obj)
            skills_obj = pack_table.get("skills")
            if not isinstance(skills_obj, list):
                continue
            where = rel(pack_manifest, root)
            for item in cast(list[object], skills_obj):
                if isinstance(item, str) and item not in catalog.skills:
                    errors.append(
                        f"{where}: {section_key}.skills references unknown catalog skill `{item}`"
                    )

    return errors


def check_mcp_catalog(root: Path) -> list[str]:
    """Validate `<mcp_catalog_rel>` and pack recommended_mcps when either is present."""
    layout = config.detect_layout(root)
    if not (root / layout.mcp_catalog_rel).is_file() and (
        not mcp_catalog.pack_declares_recommended_mcps(root, layout=layout)
    ):
        return []
    return mcp_catalog.validate_mcp_catalog(root, layout=layout)


def _check_plugin_manifest(plugin: Path, root: Path) -> list[str]:
    manifest = plugin / "plugin.json"
    where = rel(manifest, root)
    errors: list[str] = []
    data = _load_json(manifest, root, errors)
    if data is None:
        return errors
    if not isinstance(data, dict):
        return [f"{where}: must be a JSON object"]
    table = cast(dict[str, object], data)
    if table.get("name") != PLUGIN_NAME:
        errors.append(f'{where}: "name" must be "{PLUGIN_NAME}"')
    for field in PLUGIN_FIELDS:
        value = table.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f'{where}: "{field}" must be a non-empty string')
    for key in _find_manifest_key(table, "mcpservers"):
        errors.append(f'{where}: forbidden key "mcpServers" at {key}')
    return errors


@dataclass(frozen=True, slots=True)
class _TreeSnapshot:
    """Single-pass filesystem snapshot of a subtree (`os.walk` without pruning)."""

    root: Path
    dirs: tuple[Path, ...]
    files: tuple[Path, ...]
    walk_entries: tuple[tuple[Path, tuple[str, ...], tuple[str, ...]], ...]


def _collect_tree(base: Path) -> _TreeSnapshot:
    dirs: list[Path] = []
    files: list[Path] = []
    walk_entries: list[tuple[Path, tuple[str, ...], tuple[str, ...]]] = []
    for dirpath, dirnames, filenames in os.walk(base):
        cur = Path(dirpath)
        sorted_dirs = tuple(sorted(dirnames))
        sorted_files = tuple(sorted(filenames))
        walk_entries.append((cur, sorted_dirs, sorted_files))
        for name in sorted_dirs:
            dirs.append(cur / name)
        for name in sorted_files:
            files.append(cur / name)
    return _TreeSnapshot(
        root=base,
        dirs=tuple(dirs),
        files=tuple(files),
        walk_entries=tuple(walk_entries),
    )


def _check_plugin_forbidden(
    plugin: Path, root: Path, *, plugin_tree: _TreeSnapshot | None = None
) -> list[str]:
    errors = [
        f"{PLUGIN}/{name}: forbidden in the global plugin (hooks live in .agents/hooks.json)"
        for name in PLUGIN_ROOT_FORBIDDEN
        if (plugin / name).exists()
    ]
    if plugin_tree is None:
        for dirpath, dirnames, filenames in os.walk(plugin):
            base = Path(dirpath)
            for name in sorted([*dirnames, *filenames]):
                where = rel(base / name, root)
                if name in OTHER_IDE_DIRS:
                    errors.append(f"{where}: other-IDE content is out of scope for the plugin")
                elif name in PLUGIN_ANYWHERE_FORBIDDEN:
                    errors.append(
                        f"{where}: MCP servers are configured manually by the user, never shipped "
                        "by the plugin"
                    )
            dirnames[:] = [d for d in dirnames if d not in OTHER_IDE_DIRS]
        return errors

    for base, dirnames, filenames in plugin_tree.walk_entries:
        try:
            rel_parts = base.relative_to(plugin).parts
        except ValueError:
            continue
        if any(part in OTHER_IDE_DIRS for part in rel_parts):
            continue
        for name in sorted([*dirnames, *filenames]):
            where = rel(base / name, root)
            if name in OTHER_IDE_DIRS:
                errors.append(f"{where}: other-IDE content is out of scope for the plugin")
            elif name in PLUGIN_ANYWHERE_FORBIDDEN:
                errors.append(
                    f"{where}: MCP servers are configured manually by the user, never shipped "
                    "by the plugin"
                )
    return errors


def _check_plugin_rules(
    plugin: Path, root: Path, *, plugin_tree: _TreeSnapshot | None = None
) -> list[str]:
    rules = plugin / "rules"
    agents = rules / "global-contract.md"
    errors: list[str] = []
    if not agents.is_file():
        errors.append(f"{rel(agents, root)}: file is missing")
    else:
        text = read(agents)
        where = rel(agents, root)
        if parse_front_matter(text) is not None or text.lstrip().startswith("---"):
            errors.append(f"{where}: must not have YAML front matter (standalone rule)")
        agent_bytes = agents.read_bytes()
        if len(agent_bytes) >= AGENTS_MAX_BYTES:
            errors.append(
                f"{where}: {len(agent_bytes)} bytes; guidance file must stay below "
                f"{AGENTS_MAX_BYTES} bytes"
            )
        line_count = len(text.splitlines())
        if line_count > AGENTS_MAX_LINES:
            errors.append(f"{where}: {line_count} lines; the limit is {AGENTS_MAX_LINES}")
    rule_files = (
        sorted(p for p in plugin_tree.files if p.parent == rules and p.suffix == ".md")
        if plugin_tree is not None
        else sorted(rules.glob("*.md"))
    )
    for path in rule_files:
        if path != agents:
            errors += check_rule_file(path, root)
    return errors


def _relative_refs(text: str) -> set[str]:
    """`../` targets of markdown links and of backtick spans that start with `../`.

    Only spans that begin with the path count: a quoted command such as
    `python ../scripts/harness/cli.py ...` is relative to another directory (.agents/).
    Placeholders (`<`, `>`, `*`, `{`, `}`) are ignored.
    """
    candidates: list[str] = re.findall(r"\]\((\.\./[^)\s]+)\)", text)
    candidates += [span.split()[0] for span in re.findall(r"`(\.\./[^`\n]*)`", text)]
    refs: set[str] = set()
    for candidate in candidates:
        target = candidate.split("#", 1)[0].rstrip(".,:;")
        if target and not any(char in target for char in "<>*{}"):
            refs.add(target)
    return refs


def _check_plugin_skills(
    plugin: Path, root: Path, *, plugin_tree: _TreeSnapshot | None = None
) -> list[str]:
    skills = plugin / "skills"
    errors: list[str] = []
    resolved_plugin = plugin.resolve()
    resolved_plugin_scripts = (plugin / "scripts").resolve()
    skill_folders = (
        sorted(d for d in plugin_tree.dirs if d.parent == skills)
        if plugin_tree is not None
        else _folders(skills)
    )
    for folder in skill_folders:
        errors += check_skill_folder(folder, root)
        md_files: list[Path] = []
        skill = folder / "SKILL.md"
        if skill.is_file():
            md_files.append(skill)
        refs_dir = folder / "references"
        if plugin_tree is not None:
            md_files.extend(
                sorted(p for p in plugin_tree.files if p.parent == refs_dir and p.suffix == ".md")
            )
        elif refs_dir.is_dir():
            md_files.extend(sorted(refs_dir.glob("*.md")))
        for md_file in md_files:
            content = read(md_file)
            refs = _relative_refs(content) | _local_markdown_refs(content)
            for ref in sorted(refs):
                target = (md_file.parent / ref).resolve()
                if not target.is_relative_to(resolved_plugin):
                    errors.append(
                        f"{rel(md_file, root)}: `{ref}` escapes plugin/ and breaks once the "
                        "plugin is installed globally"
                    )
                elif target.parent == resolved_plugin_scripts and target.name in SHARED_SCRIPTS:
                    canonical = root / "scripts" / "harness" / target.name
                    if not canonical.is_file():
                        errors.append(f"{rel(md_file, root)}: `{ref}` does not exist")
                elif not target.exists():
                    errors.append(f"{rel(md_file, root)}: `{ref}` does not exist")
    if skills.is_dir():
        py_files = (
            sorted(p for p in plugin_tree.files if p.suffix == ".py" and p.is_relative_to(skills))
            if plugin_tree is not None
            else sorted(skills.rglob("*.py"))
        )
        errors.extend(
            f"{rel(path, root)}: scripts live once in plugin/scripts/, never inside a skill"
            for path in py_files
        )
    return errors


def parse_inline_list(value: str) -> list[str] | None:
    """Items of an inline YAML list `[a, b]`; None when `value` is not an inline list."""
    stripped = value.strip()
    if not (stripped.startswith("[") and stripped.endswith("]")):
        return None
    inner = stripped[1:-1].strip()
    if not inner:
        return []
    items = [item.strip().strip("\"'") for item in inner.split(",")]
    return None if any(not item for item in items) else items


def _check_agent_tools(name: str, value: str, where: str) -> list[str]:
    tools = parse_inline_list(value)
    if not tools:
        return [f"{where}: `tools` must be a non-empty inline YAML list such as `[read_file]`"]
    errors: list[str] = []
    allowed = AGENT_TOOLS.get(name, ANY_AGENT_TOOLS)
    disallowed = [tool for tool in tools if tool not in allowed]
    if name == "researcher":
        writes = [tool for tool in tools if tool in WRITE_OR_SHELL_TOOLS]
        if writes:
            errors.append(
                f"{where}: researcher must stay read-only; remove write/shell tools "
                f"{', '.join(writes)}"
            )
        disallowed = [tool for tool in disallowed if tool not in writes]
    if disallowed:
        errors.append(
            f"{where}: tools {', '.join(disallowed)} are not allowed for `{name}` "
            f"(allowed: {', '.join(sorted(allowed))})"
        )
    return errors


def _check_plugin_agent(path: Path, root: Path) -> list[str]:
    where = rel(path, root)
    text = read(path)
    meta = parse_front_matter(text)
    if meta is None:
        return [f"{where}: must start with a `---` front-matter block"]
    errors = [f"{where}: invalid YAML: {p}" for p in yaml_problems(text)]
    name = meta.get("name", "")
    if name != path.stem:
        errors.append(f"{where}: name `{name}` must equal the file name `{path.stem}`")
    if name in RESERVED_AGENT_NAMES or path.stem in RESERVED_AGENT_NAMES:
        errors.append(f"{where}: name `{name}` collides with a built-in Antigravity agent")
    description = meta.get("description", "")
    if not DESCRIPTION_MIN <= len(description) <= DESCRIPTION_MAX:
        errors.append(
            f"{where}: description must be {DESCRIPTION_MIN}-{DESCRIPTION_MAX} characters"
        )
    if meta.get("subagent", "").lower() != "true":
        errors.append(f"{where}: needs `subagent: true`")
    if meta.get("mainAgent", "").lower() != "false":
        errors.append(f"{where}: needs `mainAgent: false`")
    if "model" in meta:
        model = meta["model"]
        if model not in AGENT_MODELS:
            errors.append(
                f"{where}: model `{model}` must be one of {', '.join(sorted(AGENT_MODELS))}"
            )
    errors += _check_agent_tools(name, meta.get("tools", ""), where)
    body = body_of(text)
    if "send_message" not in body and "retorno nativo ao coordenador" not in body:
        errors.append(
            f"{where}: the prompt must return its report to the caller "
            "using the native response mechanism"
        )
    if name in AUDITOR_AGENTS:
        missing = [term for term in VERDICT_TERMS if term not in body]
        if missing:
            errors.append(
                f"{where}: auditor prompt must use the verdict vocabulary PASS | FAIL and "
                f"[blocker | major | minor]; missing {', '.join(missing)}"
            )
    return errors


def _check_plugin_agents(plugin: Path, root: Path) -> list[str]:
    return [
        error
        for path in sorted((plugin / "agents").glob("*.md"))
        for error in _check_plugin_agent(path, root)
    ]


def _check_plugin_scripts(plugin: Path, root: Path) -> list[str]:
    scripts = plugin / "scripts"
    errors: list[str] = []
    for name in SHARED_SCRIPTS:
        copy = scripts / name
        canonical = root / "scripts" / "harness" / name
        if copy.exists() or copy.is_symlink():
            errors.append(
                f"{rel(copy, root)}: duplicate shared script forbidden in source checkout; "
                f"canonical source lives in scripts/harness/{name} and is materialized on build"
            )
        if not canonical.is_file():
            errors.append(f"scripts/harness/{name}: canonical copy is missing")
    return errors


def check_plugin(root: Path, *, _plugin_tree: _TreeSnapshot | None = None) -> list[str]:
    plugin = root / PLUGIN
    if not (plugin / "plugin.json").is_file():
        return []
    return [
        *_check_plugin_manifest(plugin, root),
        *_check_plugin_forbidden(plugin, root, plugin_tree=_plugin_tree),
        *_check_plugin_rules(plugin, root, plugin_tree=_plugin_tree),
        *_check_plugin_skills(plugin, root, plugin_tree=_plugin_tree),
        *_check_plugin_agents(plugin, root),
        *_check_plugin_scripts(plugin, root),
        *_check_plugin_mcp_keys(plugin, root, _plugin_tree),
    ]


def _find_manifest_key(obj: object, name: str, prefix: str = "") -> list[str]:
    paths: list[str] = []
    if isinstance(obj, dict):
        for key, value in cast(dict[str, object], obj).items():
            loc = f"{prefix}.{key}" if prefix else key
            if key.lower() == name:
                paths.append(loc)
            paths.extend(_find_manifest_key(value, name, loc))
    elif isinstance(obj, list):
        for idx, item in enumerate(cast(list[object], obj)):
            paths.extend(_find_manifest_key(item, name, f"{prefix}[{idx}]"))
    return paths


def _check_plugin_mcp_keys(plugin: Path, root: Path, snapshot: _TreeSnapshot | None) -> list[str]:
    paths = snapshot.files if snapshot is not None else plugin.rglob("*.json")
    errors: list[str] = []
    for path in paths:
        if (
            path.suffix != ".json"
            or path == plugin / "plugin.json"
            or path.name in PLUGIN_ANYWHERE_FORBIDDEN
        ):
            continue
        document = _load_json(path, root, errors)
        for key in _find_manifest_key(document, "mcpservers"):
            errors.append(f'{rel(path, root)}: forbidden key "mcpServers" at {key}')
    return errors


def _require_str(table: dict[str, object], field: str, where: str, errors: list[str]) -> str | None:
    value = table.get(field)
    if not isinstance(value, str) or not value.strip():
        errors.append(f'{where}: "{field}" must be a non-empty string')
        return None
    return value.strip()


def _check_semver_field(
    table: dict[str, object],
    field: str,
    where: str,
    errors: list[str],
    expected_version: str | None = None,
) -> str | None:
    value = _require_str(table, field, where, errors)
    if value is None:
        return None
    if _SEMVER_RE.fullmatch(value) is None:
        errors.append(f'{where}: "{field}" (`{value}`) must be valid SemVer')
        return None
    if expected_version is not None and value != expected_version:
        errors.append(f'{where}: "{field}" (`{value}`) must match `{expected_version}`')
    return value


def _check_exact_str(
    table: dict[str, object], field: str, expected: str, where: str, errors: list[str]
) -> None:
    value = table.get(field)
    if value != expected:
        errors.append(f'{where}: "{field}" must be "{expected}"')


def _check_marketplace_manifest(
    table: dict[str, object], where: str, expected_version: str | None, errors: list[str]
) -> None:
    _check_exact_str(table, "name", PLUGIN_NAME, where, errors)
    owner = table.get("owner")
    if not isinstance(owner, dict):
        errors.append(f'{where}: "owner" must be a JSON object')
    else:
        owner_table = cast(dict[str, object], owner)
        _require_str(owner_table, "name", f"{where} (owner)", errors)
        _check_exact_str(owner_table, "url", CANONICAL_OWNER_URL, f"{where} (owner)", errors)

    metadata_version: str | None = None
    metadata = table.get("metadata")
    if not isinstance(metadata, dict):
        errors.append(f'{where}: "metadata" must be a JSON object')
    else:
        meta_table = cast(dict[str, object], metadata)
        metadata_version = _check_semver_field(
            meta_table, "version", f"{where} (metadata)", errors, expected_version
        )
        _require_str(meta_table, "description", f"{where} (metadata)", errors)

    plugins = table.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        errors.append(f'{where}: "plugins" must be a non-empty list')
        return
    for idx, raw_entry in enumerate(cast(list[object], plugins)):
        entry_where = f"{where} (plugins[{idx}])"
        if not isinstance(raw_entry, dict):
            errors.append(f"{entry_where}: must be a JSON object")
            continue
        entry = cast(dict[str, object], raw_entry)
        if idx == 0:
            _check_exact_str(entry, "name", PLUGIN_NAME, entry_where, errors)
        else:
            _require_str(entry, "name", entry_where, errors)
        _require_str(entry, "source", entry_where, errors)
        _check_semver_field(
            entry,
            "version",
            entry_where,
            errors,
            metadata_version if metadata_version is not None else expected_version,
        )
        _require_str(entry, "description", entry_where, errors)
        _check_exact_str(entry, "license", NATIVE_LICENSE, entry_where, errors)
        _check_exact_str(entry, "repository", CANONICAL_REPO_URL, entry_where, errors)


def _check_codex_marketplace(
    root: Path, table: dict[str, object], where: str, errors: list[str]
) -> None:
    _check_exact_str(table, "name", PLUGIN_NAME, where, errors)
    raw = table.get("plugins")
    plugins = cast(list[object], raw) if isinstance(raw, list) else []
    if len(plugins) != 1 or not isinstance(plugins[0], dict):
        errors.append(f"{where}: expected one Kûara marketplace entry")
        return
    entry = cast(dict[str, object], plugins[0])
    _check_exact_str(entry, "name", PLUGIN_NAME, f"{where} (plugins[0])", errors)
    if entry.get("source") != {"source": "local", "path": "./plugin"}:
        errors.append(f'{where}: plugins[0].source must be the local path "./plugin"')
    if entry.get("policy") != {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}:
        errors.append(f"{where}: plugins[0].policy must use AVAILABLE and ON_INSTALL")
    # Codex gets local_version from the target plugin manifest, which is checked alongside it.
    if (root / "plugin").is_symlink():
        errors.append(f"{where}: local plugin path must not be a symlink")


def check_native_manifests(root: Path) -> list[str]:
    """Validate the native distribution manifests in the source repository."""
    plugin_manifest = root / PLUGIN / "plugin.json"
    if not plugin_manifest.is_file():
        return []

    expected_version: str | None = None
    try:
        plugin_data = json.loads(read(plugin_manifest))
    except json.JSONDecodeError:
        plugin_data = None
    if isinstance(plugin_data, dict):
        raw_ver = cast(dict[str, object], plugin_data).get("version")
        if isinstance(raw_ver, str) and _SEMVER_RE.fullmatch(raw_ver.strip()) is not None:
            expected_version = raw_ver.strip()

    errors: list[str] = []
    for manifest_rel in NATIVE_MANIFEST_FILES:
        path = root / manifest_rel
        if any(
            candidate.is_symlink()
            for candidate in (path, *path.parents)
            if candidate.is_relative_to(root) and candidate != root
        ):
            errors.append(f"{manifest_rel}: manifest must not be a symlink")
            continue
        if not path.is_file():
            errors.append(f"{manifest_rel}: file is missing")
            continue
        raw_text = read(path)
        if "{{" in raw_text or "}}" in raw_text:
            errors.append(f"{manifest_rel}: contains unresolved placeholder")
        lowered = raw_text.lower()
        for forbidden_ref in _MCP_FORBIDDEN_REFS:
            if forbidden_ref in lowered:
                errors.append(
                    f"{manifest_rel}: MCP config references (`{forbidden_ref}`) are forbidden"
                )
        data = _load_json(path, root, errors)
        if data is None:
            continue
        if not isinstance(data, dict):
            errors.append(f"{manifest_rel}: must be a JSON object")
            continue
        table = cast(dict[str, object], data)
        for mcp_path in _find_manifest_key(table, "mcpservers"):
            errors.append(f'{manifest_rel}: forbidden key "mcpServers" at `{mcp_path}`')
        for hook_path in _find_manifest_key(table, "hooks"):
            errors.append(f'{manifest_rel}: forbidden key "hooks" at `{hook_path}`')
        if manifest_rel == ".agents/plugins/marketplace.json":
            _check_codex_marketplace(root, table, manifest_rel, errors)
            continue
        if manifest_rel == ".claude-plugin/marketplace.json":
            _check_marketplace_manifest(table, manifest_rel, expected_version, errors)
            continue

        _check_exact_str(table, "name", PLUGIN_NAME, manifest_rel, errors)
        _check_semver_field(table, "version", manifest_rel, errors, expected_version)
        _require_str(table, "description", manifest_rel, errors)
        _check_exact_str(table, "license", NATIVE_LICENSE, manifest_rel, errors)
        _check_exact_str(table, "repository", CANONICAL_REPO_URL, manifest_rel, errors)
        _check_exact_str(table, "homepage", CANONICAL_REPO_URL, manifest_rel, errors)
        if manifest_rel in CODEX_NATIVE_MANIFEST_FILES:
            expected_skills = (
                "./skills" if manifest_rel.startswith("plugin/") else "./plugin/skills"
            )
            _check_exact_str(table, "skills", expected_skills, manifest_rel, errors)
        if manifest_rel == ".claude-plugin/plugin.json":
            _require_str(table, "skills", manifest_rel, errors)
            _require_str(table, "agents", manifest_rel, errors)
        elif manifest_rel == ".antigravity-plugin/plugin.json":
            _require_str(table, "displayName", manifest_rel, errors)
            _require_str(table, "rules", manifest_rel, errors)
            _require_str(table, "skills", manifest_rel, errors)
            _require_str(table, "agents", manifest_rel, errors)
        elif manifest_rel == "gemini-extension.json":
            _require_str(table, "contextFileName", manifest_rel, errors)
    return errors


def leak_files(
    root: Path,
    *,
    _plugin_tree: _TreeSnapshot | None = None,
    _packs_tree: _TreeSnapshot | None = None,
) -> list[Path]:
    plugin = root / PLUGIN
    found: list[Path] = []
    plugin_text_suffixes = {".md", ".json", ".toml", ".yaml", ".yml"}
    if _plugin_tree is not None:
        found += sorted(p for p in _plugin_tree.files if p.suffix in plugin_text_suffixes)
    elif plugin.is_dir():
        found += sorted(
            p for p in plugin.rglob("*") if p.suffix in plugin_text_suffixes and p.is_file()
        )
    for manifest_rel in NATIVE_MANIFEST_FILES:
        manifest_path = root / manifest_rel
        if manifest_path.is_file():
            found.append(manifest_path)
    templates = root / "harness" / "templates"
    if templates.is_dir():
        found += sorted(p for p in templates.iterdir() if p.is_file())
    packs = root / "harness" / "packs"
    if _packs_tree is not None:
        found += sorted(p for p in _packs_tree.files if p.suffix in (".md", ".toml"))
    elif packs.is_dir():
        found += sorted(p for p in packs.rglob("*") if p.suffix in (".md", ".toml") and p.is_file())
    for extra_dir in (root / "harness" / "packs-contrib", root / "harness" / "policies"):
        if extra_dir.is_dir():
            found += sorted(
                p for p in extra_dir.rglob("*") if p.suffix in (".md", ".toml") and p.is_file()
            )
    return found


@functools.lru_cache(maxsize=4096)
def _sha256_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def find_line_leaks(line: str) -> list[str]:
    found = {match[0].lower() for match in LEAK_TERMS.finditer(line)}
    for match in PRIVATE_TOKEN_RE.finditer(line.lower()):
        token = match[0]
        if _sha256_token(token) in PRIVATE_TOKEN_HASHES:
            found.add(token)
    return sorted(found)


def check_leaks(
    root: Path,
    *,
    _plugin_tree: _TreeSnapshot | None = None,
    _packs_tree: _TreeSnapshot | None = None,
) -> list[str]:
    errors: list[str] = []
    for path in leak_files(root, _plugin_tree=_plugin_tree, _packs_tree=_packs_tree):
        for number, line in enumerate(read(path).splitlines(), start=1):
            terms = find_line_leaks(line)
            if path.is_relative_to(root / PLUGIN) and re.search(r"\{\{\s*[\w.-]+\s*\}\}", line):
                terms.append("unresolved template marker")
            if terms:
                errors.append(
                    f"{rel(path, root)}:{number}: private-domain, other-IDE or unresolved "
                    f"placeholder reference: {', '.join(terms)}"
                )
    return errors


def _enabled_pack_names(root: Path) -> tuple[str, ...]:
    target = config.resolve_config_path(root)
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return ()
    packs = data.get("packs")
    enabled = cast(dict[str, object], packs).get("enabled") if isinstance(packs, dict) else None
    if not isinstance(enabled, list):
        return ()
    return tuple(
        item
        for item in cast(list[object], enabled)
        if isinstance(item, str) and config.PACK_ITEM_RE.fullmatch(item) is not None
    )


def _kit_agents(root: Path) -> frozenset[str]:
    layout = config.detect_layout(root)
    reserved_lower = {name.lower() for name in RESERVED_AGENT_NAMES}
    allowed = set(config.CORE_AGENT_NAMES)
    for pack_name in _enabled_pack_names(root):
        manifest = root / layout.packs_rel / pack_name / config.PACK_FILE
        if not manifest.is_file() and pack_name in config.CONTRIB_PACKS:
            manifest = root / layout.packs_contrib_rel / pack_name / config.PACK_FILE
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            continue
        pack_table = data.get("pack")
        if not isinstance(pack_table, dict):
            continue
        agents = cast(dict[str, object], pack_table).get("agents")
        if isinstance(agents, list):
            for item in cast(list[object], agents):
                if (
                    isinstance(item, str)
                    and config.PACK_ITEM_RE.fullmatch(item) is not None
                    and item.lower() not in reserved_lower
                ):
                    allowed.add(item)
    return frozenset(allowed)


def local_agent_collisions(root: Path, *, providers: Sequence[str] | None = None) -> list[str]:
    active = _active_providers(root) if providers is None else tuple(providers)
    agent_dirs = [root / dialect.get_dialect(provider).agent_dir / "agents" for provider in active]
    existing_dirs = [d for d in agent_dirs if d.is_dir()]
    if not existing_dirs:
        return []
    errors: list[str] = []
    global_map = {name.lower(): name for name in config.GLOBAL_AGENT_NAMES}
    reserved_map = {name.lower(): name for name in RESERVED_AGENT_NAMES}
    overrides = {name.lower() for name in config.agent_overrides(root)}
    kit_agents = _kit_agents(root)

    for agents_dir in existing_dirs:
        for path in sorted(agents_dir.glob("*.md")):
            where = rel(path, root)
            text = read(path)
            meta = parse_front_matter(text)
            fm_name = (
                next((v for k, v in meta.items() if k.lower() == "name"), "").strip()
                if meta
                else ""
            )
            if path.stem in kit_agents and fm_name == path.stem:
                continue

            candidates: list[str] = [path.stem]
            if fm_name and fm_name != path.stem:
                candidates.append(fm_name)

            reported_for_file: set[str] = set()
            for cand in candidates:
                cand_lower = cand.lower()
                if cand_lower in reported_for_file:
                    continue
                if cand_lower in reserved_map:
                    reported_for_file.add(cand_lower)
                    errors.append(
                        f"{where}: local agent `{cand}` collides with reserved agent "
                        f"`{reserved_map[cand_lower]}`"
                    )
                elif cand_lower in global_map:
                    if cand_lower not in overrides:
                        reported_for_file.add(cand_lower)
                        errors.append(
                            f"{where}: local agent `{cand}` collides with global agent "
                            f"`{global_map[cand_lower]}` (declare in [agents].allow_override to "
                            "allow)"
                        )
    return errors


def _lf_bytes(path: Path) -> int:
    return len(path.read_bytes().replace(b"\r\n", b"\n"))


def _frontmatter_lf_bytes(path: Path) -> int:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if not raw.startswith(b"---\n"):
        return 0
    end_idx = raw.find(b"\n---\n", 4)
    if end_idx != -1:
        return end_idx + 5
    if raw.endswith(b"\n---"):
        return len(raw)
    return 0


def _consumer_profile(root: Path) -> int:
    """Resolve consumer project.profile from manifest fail-closed to profile 1."""
    target = config.resolve_config_path(root)
    try:
        rel_parts = target.relative_to(root).parts
    except ValueError:
        return 1
    cur = root
    for part in rel_parts:
        cur = cur / part
        if cur.is_symlink() or os.path.islink(cur):
            return 1
    try:
        st = os.lstat(target)
    except OSError:
        return 1
    if not stat.S_ISREG(st.st_mode):
        return 1
    try:
        resolved_root = root.resolve()
        resolved_target = target.resolve()
    except OSError:
        return 1
    if not resolved_target.is_relative_to(resolved_root):
        return 1
    try:
        with resolved_target.open("rb") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                return 1
            raw = fh.read(_CONSUMER_CONFIG_MAX_BYTES + 1)
    except OSError:
        return 1
    if len(raw) > _CONSUMER_CONFIG_MAX_BYTES:
        return 1
    try:
        data = tomllib.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return 1
    project = data.get("project")
    if not isinstance(project, dict):
        return 1
    raw_profile = cast(dict[str, object], project).get("profile")
    if (
        not isinstance(raw_profile, bool)
        and isinstance(raw_profile, int)
        and raw_profile in CONSUMER_SKILL_FRONTMATTER_BUDGET_BY_PROFILE
    ):
        return raw_profile
    return 1


def check_context_budget(root: Path) -> list[str]:
    """Enforce aggregate Hot+Warm and skill frontmatter context budgets and databricks globs."""
    errors: list[str] = []

    if (root / PLUGIN / "rules").is_dir() or (root / "harness" / "templates").is_dir():
        hot_warm_paths = (
            root / "harness" / "templates" / "AGENTS.md",
            root / "plugin" / "rules" / "ai-security.md",
            root / "plugin" / "rules" / "behavior.md",
            root / "plugin" / "rules" / "security.md",
            root / "plugin" / "rules" / "testing.md",
            root / "harness" / "templates" / "product.md",
            root / "harness" / "templates" / "tech.md",
            root / "harness" / "templates" / "structure.md",
            root / "harness" / "templates" / "anti-patterns.md",
        )
        hot_warm_total = sum(_lf_bytes(path) for path in hot_warm_paths if path.is_file())
        if hot_warm_total > CONTEXT_HOT_WARM_MAX_BYTES:
            errors.append(
                f"context budget: base Quente+Morna is {hot_warm_total} B LF "
                f"(max {CONTEXT_HOT_WARM_MAX_BYTES} B)"
            )

    plugin_skills = root / PLUGIN / "skills"
    catalog_path = root / config.SOURCE_LAYOUT.catalog_rel
    if plugin_skills.is_dir() and catalog_path.is_file():
        try:
            catalog = config.load_catalog(root, layout=config.SOURCE_LAYOUT)
        except config.ConfigError:
            catalog = None
        if catalog is not None:
            core_skills = [
                slug for slug, entry in sorted(catalog.skills.items()) if entry.regime == "core"
            ]
            for level, prof in sorted(catalog.profiles.items()):
                active = tuple(dict.fromkeys([*core_skills, *prof.skills]))
                profile_total = sum(
                    _frontmatter_lf_bytes(plugin_skills / slug / "SKILL.md")
                    for slug in active
                    if (plugin_skills / slug / "SKILL.md").is_file()
                )
                if profile_total > SKILL_FRONTMATTER_BUDGET_MAX_BYTES:
                    errors.append(
                        f"context budget: profile {level} ({prof.name}) active skill "
                        f"frontmatters total {profile_total} B LF "
                        f"(max {SKILL_FRONTMATTER_BUDGET_MAX_BYTES} B)"
                    )

    consumer_dirs = [
        (rel_dir, root / rel_dir)
        for rel_dir in (".agents/skills", ".claude/skills")
        if (root / rel_dir).is_dir()
    ]
    if consumer_dirs:
        consumer_profile = _consumer_profile(root)
        consumer_limit = CONSUMER_SKILL_FRONTMATTER_BUDGET_BY_PROFILE[consumer_profile]
        for rel_dir, skills_dir in consumer_dirs:
            consumer_total = sum(
                _frontmatter_lf_bytes(folder / "SKILL.md")
                for folder in _folders(skills_dir)
                if (folder / "SKILL.md").is_file()
            )
            if consumer_total > consumer_limit:
                errors.append(
                    f"context budget: {rel_dir}/ skill frontmatters total {consumer_total} B LF "
                    f"(max {consumer_limit} B for profile {consumer_profile})"
                )

    databricks_rule = root / "harness" / "packs-contrib" / "databricks" / "rules" / "databricks.md"
    if databricks_rule.is_file():
        raw_globs = _raw_front_matter_field(read(databricks_rule), "globs") or ""
        glob_items = [item.strip().strip("\"'") for item in raw_globs.split(",")]
        if "**/*.py" in glob_items or "**/*.py" in raw_globs:
            errors.append(
                "harness/packs-contrib/databricks/rules/databricks.md: globs must not include "
                "`**/*.py` (prevents triple Python context collision)"
            )

    return errors


def _codex_project_toml(path: Path, root: Path) -> tuple[dict[str, object], list[str]]:
    where = rel(path, root)
    if path.is_symlink() or not path.is_file():
        return {}, [f"{where}: expected a regular TOML file"]
    try:
        return tomllib.loads(read(path)), []
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return {}, [f"{where}: invalid TOML ({exc})"]


def _check_codex_agents(folder: Path, root: Path, adapter: dialect.DialectAdapter) -> list[str]:
    if folder.is_symlink() or not folder.is_dir():
        return [f"{rel(folder, root)}: expected an agent directory"]
    paths = set(folder.glob("*.toml"))
    paths.update(folder / f"{name}.toml" for name in adapter.subagent_models)
    errors: list[str] = []
    for path in sorted(paths):
        where = rel(path, root)
        fields, problems = _codex_project_toml(path, root)
        if problems:
            errors.extend(problems)
            continue
        for key in ("name", "description", "developer_instructions"):
            value = fields.get(key)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{where}: {key} must be a non-empty string")
        if path.stem in {"researcher", "planner"}:
            raw_features = fields.get("features")
            features = (
                cast(dict[str, object], raw_features) if isinstance(raw_features, dict) else {}
            )
            for key in ("shell_tool", "request_permissions_tool"):
                if features.get(key) is not False:
                    errors.append(f"{where}: features.{key} must be false")
    return errors


def check_codex_execpolicy(path: Path, root: Path) -> list[str]:
    where = rel(path, root)
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return [f"{where}: expected a regular Codex execution rules file"]
    try:
        module = ast.parse(read(path))
    except (OSError, SyntaxError):
        return [f"{where}: invalid execution rules syntax"]
    rules: dict[object, object] = {}
    for statement in module.body:
        call = statement.value if isinstance(statement, ast.Expr) else None
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
            return [f"{where}: expected only prefix_rule calls"]
        if call.func.id != "prefix_rule" or call.args:
            return [f"{where}: expected only named prefix_rule arguments"]
        values = {kw.arg: kw.value for kw in call.keywords}
        try:
            pattern: object = ast.literal_eval(values["pattern"])
            decision: object = ast.literal_eval(values["decision"])
            if (
                not isinstance(pattern, list)
                or not pattern
                or decision not in ("allow", "prompt", "forbidden")
            ):
                raise ValueError("invalid pattern or decision")
            alternatives: list[tuple[str, ...]] = []
            for token in cast(list[object], pattern):
                options = cast(list[object], token) if isinstance(token, list) else [token]
                if not options or not all(isinstance(value, str) and value for value in options):
                    raise ValueError("invalid pattern token")
                alternatives.append(tuple(cast(list[str], options)))
            signature = tuple(
                tuple(cast(list[object], item)) if isinstance(item, list) else item
                for item in cast(list[object], pattern)
            )
            for field in ("match", "not_match"):
                if field not in values:
                    continue
                examples: object = ast.literal_eval(values[field])
                if not isinstance(examples, list):
                    return [f"{where}: prefix_rule {field} must be a list of commands"]
                for example in cast(list[object], examples):
                    if not isinstance(example, str):
                        return [f"{where}: prefix_rule {field} must be a list of commands"]
                    parts = shlex.split(example)
                    matches = len(parts) >= len(alternatives) and all(
                        value in options
                        for value, options in zip(parts, alternatives, strict=False)
                    )
                    if matches != (field == "match"):
                        return [f"{where}: prefix_rule {field} example contradicts its prefix"]
            rules[signature] = decision
        except (KeyError, SyntaxError, TypeError, ValueError):
            return [f"{where}: invalid prefix_rule pattern or decision"]
    required = {
        ("gh", "pr", ("create", "merge")): "prompt",
        ("git", "push", ("--force", "-f", "--force-with-lease")): "forbidden",
        ("git", "reset", "--hard"): "forbidden",
    }
    return [
        f"{where}: required {decision} prefix rule for {prefix}"
        for prefix, decision in required.items()
        if rules.get(prefix) != decision
    ]


def check_codex_bundle(root: Path) -> list[str]:
    if "codex" not in _active_providers(root):
        return []
    if (root / ".codex").is_symlink():
        return [".codex: configuration directory must not be a symlink"]
    adapter = dialect.get_dialect("codex")
    capabilities = adapter.capabilities
    assert capabilities.config_toml_rel is not None and capabilities.execpolicy_rel is not None
    settings, errors = _codex_project_toml(root / capabilities.config_toml_rel, root)
    invalid_hook = config.disabled_codex_hook_setting(settings.get("features"))
    if invalid_hook is not None:
        errors.append(
            f"{capabilities.config_toml_rel}: {invalid_hook} must enable hooks "
            "without duplicate aliases"
        )
    errors.extend(_check_codex_agents(root / capabilities.agents_dir, root, adapter))
    errors.extend(check_codex_execpolicy(root / capabilities.execpolicy_rel, root))
    for layer in (
        capabilities.core_rules_dir,
        capabilities.pack_rules_dir,
        capabilities.policy_rules_dir,
    ):
        folder = root / layer
        if folder.parent.is_symlink() or folder.is_symlink():
            errors.append(f"{layer}: instruction directory must not be a symlink")
            continue
        paths = set(folder.glob("*.md"))
        if layer == capabilities.core_rules_dir:
            paths.update(
                folder / f"{name}.md" for name in ("security", "ai-security", "behavior", "testing")
            )
        for path in sorted(paths):
            where = rel(path, root)
            if path.is_symlink() or not path.is_file():
                errors.append(f"{where}: expected a regular instruction file")
            elif not read(path).strip() or parse_front_matter(read(path)) is not None:
                errors.append(f"{where}: expected Markdown instructions without YAML front matter")
    return errors


def check_codex_guidance(root: Path) -> list[str]:
    """One instruction file per directory, accumulated from the project root."""
    if "codex" not in _active_providers(root):
        return []
    maximum = dialect.get_dialect("codex").capabilities.guidance_max_bytes
    totals: dict[Path, int] = {}
    errors: list[str] = []
    for name, dirs, _ in os.walk(root):
        folder = Path(name)
        dirs[:] = sorted(
            item
            for item in dirs
            if item
            not in {
                ".git",
                ".venv",
                ".pytest_cache",
                ".ruff_cache",
                ".mypy_cache",
                "node_modules",
                "__pycache__",
            }
            and not (folder / item).is_symlink()
        )
        total = totals.get(folder.parent, 0)
        for filename in ("AGENTS.override.md", "AGENTS.md"):
            path = folder / filename
            if path.is_symlink():
                errors.append(f"{rel(path, root)}: guidance must not be a symlink")
                break
            if not path.is_file():
                continue
            raw = path.read_bytes()
            if not raw.strip():
                continue
            total += len(raw)
            if total > maximum:
                errors.append(
                    f"{rel(path, root)}: cumulative Codex guidance is {total} bytes; "
                    f"maximum {maximum}"
                )
            break
        totals[folder] = total
    return errors


def check_local_agents(root: Path) -> list[str]:
    return local_agent_collisions(root)


CHECKS: tuple[Callable[[Path], list[str]], ...] = (
    check_agents_md,
    check_agents_template,
    check_claude_md,
    check_codex_guidance,
    check_codex_bundle,
    check_rules,
    check_project_rules_parity,
    check_claude_rules,
    check_skills,
    check_claude_skills,
    check_claude_agents,
    check_references,
    check_hooks,
    check_packs,
    check_catalog,
    check_mcp_catalog,
    check_plugin,
    check_native_manifests,
    check_leaks,
    check_local_agents,
    check_context_budget,
)


def check_all(root: Path) -> list[str]:
    layout = config.detect_layout(root)
    plugin_dir = root / PLUGIN
    packs_dir = root / layout.packs_rel
    plugin_tree = _collect_tree(plugin_dir) if plugin_dir.is_dir() else None
    packs_tree = _collect_tree(packs_dir) if packs_dir.is_dir() else None
    errors: list[str] = []
    for check in CHECKS:
        if check is check_packs:
            errors.extend(check_packs(root, _packs_tree=packs_tree))
        elif check is check_catalog:
            errors.extend(check_catalog(root, _plugin_tree=plugin_tree, _packs_tree=packs_tree))
        elif check is check_plugin:
            errors.extend(check_plugin(root, _plugin_tree=plugin_tree))
        elif check is check_leaks:
            leak_packs_tree = packs_tree if packs_dir == root / "harness" / "packs" else None
            errors.extend(check_leaks(root, _plugin_tree=plugin_tree, _packs_tree=leak_packs_tree))
        else:
            errors.extend(check(root))
    return errors


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate harness repository structure.")
    parser.add_argument("--repo-root", type=Path, default=None, help="target repository root")
    return parser


def main(argv: Sequence[str] | None = None, root: Path = REPO_ROOT) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    parsed = _build_parser().parse_args(raw_args)
    effective_root = root if parsed.repo_root is None else parsed.repo_root
    errors = check_all(effective_root)
    if not errors:
        print("STRUCTURE VALID")
        return 0
    print(f"STRUCTURE INVALID: {len(errors)} problem(s)")
    for error in errors:
        print(f"  {error}")
    print("--- fix hint ---")
    print(_hint(config.detect_layout(effective_root)))
    return 1


if __name__ == "__main__":
    sys.exit(main())
