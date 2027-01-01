"""Stdlib dialect registry for Antigravity, Claude Code and OpenAI Codex.

The single dialect seam (ADR-0022, ADR-0075): init.py, check_tamper.py, check_structure.py and
doctor.py call this registry instead of hard-coding a single provider format. All backward-
compatible module-level symbols (`DIALECT`, `HOOKS_REL`, `AGENT`, `load`, `kit_items`, ...)
delegate to the default `AntigravityDialect` instance.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Literal, Protocol, cast

import config

SUPPORTED_PROVIDERS: tuple[str, ...] = config.SUPPORTED_PROVIDERS
PROVIDER_CHOICES: tuple[str, ...] = (*SUPPORTED_PROVIDERS, "all", "auto")
SEMANTIC_TIERS: tuple[str, ...] = ("fast", "balanced", "frontier")

# Antigravity constants (preserved at module level for backward compatibility).
DIALECT = "antigravity"
HOOKS_REL = ".agents/hooks.json"
AGENT = "antigravity"
# Kit-owned groups of harness/templates/hooks.antigravity.json, in template order.
TEMPLATE_GROUPS: tuple[str, ...] = (
    "harness-guards",
    "harness-post",
    "harness-session-start",
    "harness-stop",
)
# Retired kit-owned groups removed by ADR-0065 (v0.20.0); still recognized as kit-owned so
# `cli.py init --force` strips them cleanly on upgrade and `check_tamper` detects re-injection.
RETIRED_TEMPLATE_GROUPS: frozenset[str] = frozenset(
    {
        "harness-pre-invocation",
        "harness-post-invocation",
        "pack-research-guard",
    }
)
RENDERED_EVENTS: dict[str, str] = {  # Antigravity hook event -> harness CLI event
    "PreToolUse": "pre",
    "PostToolUse": "post",
    "SessionStart": "session-start",
    "Stop": "stop",
}
# Antigravity hook events, from docs/agent-setup.md (checked 2026-12-23, ADR-0065).
# PreInvocation/PostInvocation are no-op in the kit but remain valid for third-party hooks.
KNOWN_EVENTS: frozenset[str] = frozenset(RENDERED_EVENTS) | frozenset(
    {"PreInvocation", "PostInvocation"}
)
TOOL_EVENTS: frozenset[str] = frozenset({"PreToolUse", "PostToolUse"})
QUOTES_RULE_APPLIES_TO_THIRD_PARTY = True  # ADR-0004: cmd.exe mangles quotes in every hook

PACK_PREFIX = "pack-"
POLICY_PREFIX = "policy-"
_SOURCE_RUNTIME_RE = re.compile(r"(^|\s)(\.\./)?scripts/harness/")
_SOURCE_PACKS_RE = re.compile(r"(^|\s)(\.\./)?(?:harness/packs|harness/packs-contrib)/")
_SOURCE_POLICIES_RE = re.compile(r"(^|\s)(\.\./)?harness/policies/")
_DOTDIR_RUNTIME_RE = re.compile(r"(^|\s)(\.\./)?\.harness/runtime/")
_DOTDIR_PACKS_RE = re.compile(r"(^|\s)(\.\./)?\.harness/packs/")
_DOTDIR_POLICIES_RE = re.compile(r"(^|\s)(\.\./)?\.harness/policies/")

_AG_TIER_MODELS: dict[str, str] = {
    "fast": "flash",
    "balanced": "Gemini Helium (High)",
    "frontier": "inherit",
}
_AG_SUBAGENT_MODELS: dict[str, str] = {
    "researcher": "flash",
    "planner": "inherit",
    "implementer": "Gemini Helium (High)",
    "code-reviewer": "inherit",
    "security-auditor": "inherit",
}
_AG_SUBAGENT_TOOLS: dict[str, tuple[str, ...]] = {
    "researcher": ("read_file",),
    "planner": ("read_file", "search_web"),
    "implementer": ("read_file", "edit_file", "write_file", "run_command", "manage_task"),
    "code-reviewer": ("read_file", "run_command", "manage_task"),
    "security-auditor": ("read_file", "run_command", "manage_task"),
}
ANTIGRAVITY_COMMAND_EXECUTION_POLICIES: frozenset[str] = frozenset(
    {"off", "auto", "eager", "sandbox"}
)
ANTIGRAVITY_AGENT_FRONTMATTER_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "description",
        "tools",
        "excludeDefaultComponents",
        "mainAgent",
        "subagent",
        "model",
        "commandExecutionPolicy",
        "mcpServers",
        "skills",
        "plugins",
        "rules",
        "agents",
        "hooks",
    }
)
ANTIGRAVITY_AGENT_FRONTMATTER_MODELS: frozenset[str] = frozenset({"inherit", "flash", "pro"})
_AG_SUBAGENT_COMMAND_EXECUTION_POLICY: Mapping[str, str] = MappingProxyType(
    {
        "researcher": "off",
        "planner": "off",
        "implementer": "sandbox",
        "code-reviewer": "sandbox",
        "security-auditor": "sandbox",
    }
)

# Claude Code constants (promoted from tools/claude_dialect.py, ADR-0033 / ADR-0075).
CLAUDE_HOOKS_REL = ".claude/settings.json"
CLAUDE_CLI = "scripts/harness/cli.py"
CLAUDE_DOTDIR_CLI = ".harness/runtime/cli.py"
CLAUDE_PROJECT_DIR = "${CLAUDE_PROJECT_DIR}"
CLAUDE_KIT_CLI_COMMAND = (
    'python "' + CLAUDE_PROJECT_DIR + "/" + CLAUDE_DOTDIR_CLI + '" hook <event> --agent claude'
)
CLAUDE_THIN_KIT_CLI_COMMAND = "kuara hook <event> --agent claude"
_AG_THIN_HOOK_RE = re.compile(
    r"^python3?\s+(?:\.\./)?(?:scripts/harness|\.harness/runtime)/cli\.py\s+"
    r"(hook\s+[\w-]+\s+--agent\s+antigravity)$"
)
CLAUDE_RENDERED_EVENTS: dict[str, str] = {
    "PreToolUse": "pre",
    "PostToolUse": "post",
    "SessionStart": "session-start",
    "Stop": "stop",
    "PreCompact": "pre-compact",
    "InstructionsLoaded": "instructions-loaded",
}
CLAUDE_KNOWN_EVENTS: frozenset[str] = frozenset(
    {
        "PreToolUse",
        "PostToolUse",
        "PostToolUseFailure",
        "PermissionRequest",
        "PermissionDenied",
        "UserPromptSubmit",
        "UserPromptExpansion",
        "Notification",
        "Stop",
        "StopFailure",
        "SubagentStart",
        "SubagentStop",
        "SessionStart",
        "SessionEnd",
        "Setup",
        "PreCompact",
        "PostCompact",
        "InstructionsLoaded",
        "ConfigChange",
        "CwdChanged",
        "DirectoryAdded",
        "FileChanged",
        "WorktreeCreate",
        "WorktreeRemove",
        "TeammateIdle",
        "TaskCreated",
        "TaskCompleted",
        "PostToolBatch",
        "MessageDisplay",
        "PreModelSwitch",
        "PostModelSwitch",
        "Elicitation",
        "ElicitationResult",
    }
)
CLAUDE_HANDLER_TYPES: frozenset[str] = frozenset({"command", "http", "mcp_tool", "prompt", "agent"})
_CLAUDE_AGENT_FLAG_SCRIPTS: frozenset[str] = frozenset({"research_guard.py"})
PACK_HOOK_COMMANDS: dict[str, tuple[str, ...]] = {
    "research": (
        'python "'
        + CLAUDE_PROJECT_DIR
        + '/.harness/policies/research/scripts/research_guard.py" --agent claude',
    ),
    "terraform": (
        'python "' + CLAUDE_PROJECT_DIR + '/.harness/packs/terraform/scripts/terraform_guard.py"',
    ),
}
CLAUDE_KIT_COMMANDS: frozenset[str] = frozenset(
    {
        CLAUDE_KIT_CLI_COMMAND.replace("<event>", cli_event)
        for cli_event in CLAUDE_RENDERED_EVENTS.values()
    }
    | {
        CLAUDE_THIN_KIT_CLI_COMMAND.replace("<event>", cli_event)
        for cli_event in CLAUDE_RENDERED_EVENTS.values()
    }
    | {
        command
        for pack in (config.SUPPORTED_PACKS | config.POLICY_NAMES)
        for command in PACK_HOOK_COMMANDS.get(pack, ())
    }
)
LEGACY_KIT_COMMANDS: frozenset[str] = frozenset(
    {
        *(
            f"python {CLAUDE_CLI} hook {cli_event} --agent claude"
            for cli_event in CLAUDE_RENDERED_EVENTS.values()
        ),
        *(
            f'python "{CLAUDE_PROJECT_DIR}/{CLAUDE_CLI}" hook {cli_event} --agent claude'
            for cli_event in CLAUDE_RENDERED_EVENTS.values()
        ),
        "python harness/packs/research-guard/scripts/research_guard.py",
        "python harness/policies/research/scripts/research_guard.py",
        "python harness/packs/terraform/scripts/terraform_guard.py",
        (
            'python "'
            + CLAUDE_PROJECT_DIR
            + '/.harness/packs/research-guard/scripts/research_guard.py"'
        ),
        (
            'python "'
            + CLAUDE_PROJECT_DIR
            + '/.harness/policies/research/scripts/research_guard.py"'
        ),
    }
)

_CLAUDE_IMPORT_LINE = re.compile(r"^@(\S+)$")
_CLAUDE_DRIVE_LETTER = re.compile(r"^[A-Za-z]:")
_CLAUDE_SOURCE_RUNTIME_CLI_RE = re.compile(
    r'^(python3?\s+)(?:"\$\{CLAUDE_PROJECT_DIR\}/scripts/harness/cli\.py"|'
    r"(?:\.\./)?scripts/harness/cli\.py)(\s+.*)$"
)
_CLAUDE_DOTDIR_RUNTIME_CLI_RE = re.compile(
    r'^(python3?\s+)(?:"\$\{CLAUDE_PROJECT_DIR\}/\.harness/runtime/cli\.py"|'
    r"(?:\.\./)?\.harness/runtime/cli\.py)(\s+.*)$"
)
_CLAUDE_SOURCE_PACK_CMD_RE = re.compile(
    r'^(python3?\s+)(?:"\$\{CLAUDE_PROJECT_DIR\}/'
    r'(?:\.harness/packs|harness/packs|harness/packs-contrib)/([^"\s]+)"|'
    r"(?:\.\./)?(?:\.harness/packs|harness/packs|harness/packs-contrib)/([^\s]+))(.*)$"
)
_CLAUDE_DOTDIR_PACK_CMD_RE = re.compile(
    r'^(python3?\s+)(?:"\$\{CLAUDE_PROJECT_DIR\}/\.harness/packs/([^"\s]+)"|'
    r"(?:\.\./)?\.harness/packs/([^\s]+))(.*)$"
)
_CLAUDE_SOURCE_POLICY_CMD_RE = re.compile(
    r'^(python3?\s+)(?:"\$\{CLAUDE_PROJECT_DIR\}/(?:\.harness/policies|harness/policies)/([^"\s]+)"|'
    r"(?:\.\./)?(?:\.harness/policies|harness/policies)/([^\s]+))(.*)$"
)
_CLAUDE_DOTDIR_POLICY_CMD_RE = re.compile(
    r'^(python3?\s+)(?:"\$\{CLAUDE_PROJECT_DIR\}/\.harness/policies/([^"\s]+)"|'
    r"(?:\.\./)?\.harness/policies/([^\s]+))(.*)$"
)
_CLAUDE_TIER_MODELS: dict[str, str] = {
    "fast": "haiku",
    "balanced": "sonnet",
    "frontier": "inherit",
}
_CLAUDE_SUBAGENT_MODELS: dict[str, str] = {
    "researcher": "haiku",
    "planner": "inherit",
    "implementer": "sonnet",
    "code-reviewer": "inherit",
    "security-auditor": "inherit",
}
_CLAUDE_SUBAGENT_TOOLS: dict[str, tuple[str, ...]] = {
    "researcher": ("Read", "Grep", "Glob"),
    "planner": ("Read", "Grep", "Glob", "WebSearch", "WebFetch"),
    "implementer": ("Read", "Grep", "Glob", "Edit", "MultiEdit", "Write", "Bash"),
    "code-reviewer": ("Read", "Grep", "Glob", "Bash"),
    "security-auditor": ("Read", "Grep", "Glob", "Bash"),
}
_CLAUDE_SUBAGENT_ISOLATION: dict[str, str] = {"implementer": "worktree"}
_CLAUDE_SUBAGENT_OMIT_CLAUDE_MD: dict[str, bool] = {"researcher": True}
_CLAUDE_REGISTRY_FRONTMATTER = '---\npaths:\n  - ".claude/rules/project/anti-patterns.md"\n---\n\n'


@dataclass(frozen=True, slots=True)
class _TranslationRule:
    pattern: str
    replacement: str
    is_regex: bool = False
    flags: int = 0


_CLAUDE_TOOL_MAP: Mapping[str, str] = MappingProxyType(
    {
        "multi_replace_file_content": "MultiEdit",
        "replace_file_content": "Edit",
        "write_to_file": "Write",
        "write_file": "Write",
        "edit_file": "Edit",
        "read_file": "Read",
        "run_command": "Bash",
        "send_command_input": "Bash",
        "grep_search": "Grep",
        "find_by_name": "Glob",
        "read_url_content": "WebFetch",
        "search_web": "WebSearch",
        "manage_task": "checklist",
    }
)


@dataclass(frozen=True)
class HookEntry:
    event: str
    label: str
    raw: object
    owner: Literal["kit", "third"]
    matcher: str | None
    commands: tuple[str, ...]


class HooksFileError(Exception):
    """The hooks file is not a JSON object; the message never quotes the file content."""


@dataclass(frozen=True, slots=True)
class HookResponse:
    code: int
    stdout: str = ""
    stderr: str = ""


class HookProtocol:
    """Lifecycle responses shared by the Codex and Claude command hooks."""

    supports_compaction = True
    supports_instructions_loaded = False
    resets_stop_counter = True
    includes_stop_report = False

    def block(self, reason: str) -> HookResponse:
        return HookResponse(2, stderr=reason if reason.strip() else "Blocked by the harness.")

    def ask(self, reason: str) -> HookResponse:
        return self.block(
            f"{reason} This call requires a human to run it directly. "
            "See the native confirmation rules in .codex/rules/kuara.rules."
        )

    def stop(self, warning: str = "") -> HookResponse:
        return HookResponse(0, stderr=warning)

    def continue_stop(self, reason: str) -> HookResponse:
        return HookResponse(0, json.dumps({"decision": "block", "reason": reason}))

    def exhausted(self, report: str, limit: int) -> HookResponse:
        return self.stop(
            f"Harness: `verify --fast` still fails; gave up after {limit} automatic "
            f"attempts (continuation limit reached). Report the failure to the human instead "
            f"of claiming done.\n{report}"
        )

    def post(self) -> HookResponse:
        return HookResponse(0)

    def start(self, notice: str | None, snapshot: str) -> HookResponse:
        return HookResponse(0, stdout="\n\n".join(part for part in (snapshot, notice) if part))


class _ClaudeHookProtocol(HookProtocol):
    supports_instructions_loaded = True
    includes_stop_report = True

    def ask(self, reason: str) -> HookResponse:
        return HookResponse(
            0,
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "ask",
                        "permissionDecisionReason": reason,
                    }
                }
            ),
        )


class _AntigravityHookProtocol(HookProtocol):
    supports_compaction = False
    resets_stop_counter = False
    includes_stop_report = True

    def block(self, reason: str) -> HookResponse:
        return HookResponse(0, json.dumps({"decision": "deny", "reason": reason}))

    def ask(self, reason: str) -> HookResponse:
        return HookResponse(0, json.dumps({"decision": "force_ask", "reason": reason}))

    def stop(self, warning: str = "") -> HookResponse:
        body = {"decision": "stop"}
        if warning:
            body["reason"] = warning
        return HookResponse(0, json.dumps(body), stderr=warning)

    def continue_stop(self, reason: str) -> HookResponse:
        return HookResponse(0, json.dumps({"decision": "continue", "reason": reason}))

    def exhausted(self, report: str, limit: int) -> HookResponse:
        return self.stop(
            f"Harness: `verify --fast` still fails; gave up after {limit} automatic "
            f"attempts. Report the failure to the human instead of claiming done.\n{report}"
        )

    def post(self) -> HookResponse:
        return HookResponse(0, "{}")

    def start(self, notice: str | None, snapshot: str) -> HookResponse:
        if not notice:
            return self.post()
        return HookResponse(
            0, json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": notice}}]})
        )


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    """Native layout, guidance budget and hook behavior for a provider."""

    provider: str
    agent_dir: str
    guidance_file: str
    skills_dir: str
    agents_dir: str
    agent_ext: Literal[".md", ".toml"]
    core_rules_dir: str
    pack_rules_dir: str
    policy_rules_dir: str
    project_rules_dir: str | None
    hooks_rel: str
    supports_pre_tool_ask: bool
    hooks_fail_closed_native: bool
    guidance_max_bytes: int
    execpolicy_rel: str | None = None
    config_toml_rel: str | None = None


@dataclass(frozen=True, slots=True)
class AgentDefinition:
    description: str
    providers: Mapping[str, Mapping[str, object]]


def _agent_table(value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"agents.toml: {label} must be a table")
    return cast(dict[str, object], value)


def _agent_string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"agents.toml: {label} must be a non-empty string")
    return value


def load_agent_manifest(path: Path) -> dict[str, AgentDefinition]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError("agents.toml: expected schema_version = 1")
    agents: dict[str, AgentDefinition] = {}
    for name, raw in _agent_table(data.get("agents"), "agents").items():
        agent = _agent_table(raw, name)
        providers = _agent_table(agent.get("providers"), f"{name}.providers")
        agents[name] = AgentDefinition(
            _agent_string(agent.get("description"), f"{name}.description"),
            {
                key: _agent_table(value, f"{name}.providers.{key}")
                for key, value in providers.items()
            },
        )
    return agents


def _agent_quoted(value: str) -> str:
    # JSON basic string escapes are valid in TOML; escape TOML's extra control character.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _agent_tools(value: object) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("agents.toml: tools must be a list of strings")
    return [_agent_string(tool, "tools[]") for tool in cast(list[object], value)]


def _agent_codex(name: str, description: str, body: str, fields: Mapping[str, object]) -> str:
    lines = [f"name = {_agent_quoted(name)}", f"description = {_agent_quoted(description)}"]
    for key in ("model", "model_reasoning_effort"):
        if key in fields:
            lines.append(f"{key} = {_agent_quoted(_agent_string(fields[key], key))}")
    lines.extend([f"developer_instructions = {_agent_quoted(body)}", "", "[features]"])
    for key in ("shell_tool", "request_permissions_tool"):
        value = fields.get(key)
        if not isinstance(value, bool):
            raise ValueError(f"agents.toml: {key} must be a boolean")
        lines.append(f"{key} = {str(value).lower()}")
    rendered = "\n".join(lines) + "\n"
    tomllib.loads(rendered)
    return rendered


def _agent_antigravity(fields: Mapping[str, object]) -> list[str]:
    model = _agent_string(fields.get("frontmatter_model"), "frontmatter_model")
    if model not in {"inherit", "flash", "pro"}:
        raise ValueError("agents.toml: invalid Antigravity frontmatter_model")
    policy = _agent_string(fields.get("command_execution_policy"), "command_execution_policy")
    if policy not in {"off", "auto", "eager", "sandbox"}:
        raise ValueError("agents.toml: invalid Antigravity command_execution_policy")
    return [
        "subagent: true",
        "mainAgent: false",
        f"model: {model}",
        f"commandExecutionPolicy: {policy}",
        f"tools: [{', '.join(_agent_quoted(tool) for tool in _agent_tools(fields.get('tools')))}]",
    ]


def _agent_claude(fields: Mapping[str, object]) -> list[str]:
    model = _agent_string(fields.get("model"), "model")
    lines = [f"model: {model}", f"tools: {', '.join(_agent_tools(fields.get('tools')))}"]
    if fields.get("isolation") == "worktree":
        lines.append("isolation: worktree")
    if fields.get("omit_claude_md") is True:
        lines.append("omitClaudeMd: true")
    return lines


def _compile_agent(
    provider: str, name: str, body: str, manifest: Mapping[str, AgentDefinition]
) -> str:
    try:
        agent = manifest[name]
        fields = agent.providers[provider]
    except KeyError as exc:
        raise ValueError(f"agents.toml: undefined projection for {provider}/{name}") from exc
    if provider == "codex":
        return _agent_codex(name, agent.description, body.strip(), fields)
    extra = _agent_antigravity(fields) if provider == "antigravity" else _agent_claude(fields)
    header = [
        "---",
        f"name: {name}",
        f"description: {_agent_quoted(agent.description)}",
        *extra,
        "---",
    ]
    return "\n".join(header) + "\n\n" + body.strip() + "\n"


class _AgentCompiler:
    @property
    def name(self) -> str:
        raise NotImplementedError

    def compile_agent(self, name: str, text: str, manifest: Mapping[str, AgentDefinition]) -> str:
        # Accept legacy metadata in source prompts during migration, but compile from the manifest.
        parsed = _parse_frontmatter(text)
        body = parsed[1] if parsed is not None else text
        return _compile_agent(self.name, name, body, manifest)


class DialectAdapter(Protocol):
    """Provider dialect contract consumed by init, tamper, structure and doctor modules."""

    @property
    def capabilities(self) -> ProviderCapabilities: ...
    @property
    def hook_protocol(self) -> HookProtocol: ...
    @property
    def name(self) -> str: ...
    @property
    def hooks_rel(self) -> str: ...
    @property
    def agent_dir(self) -> str: ...
    @property
    def guidance_file(self) -> str: ...
    @property
    def hooks_template(self) -> str: ...
    @property
    def quotes_rule_applies_to_third_party(self) -> bool: ...
    @property
    def rendered_events(self) -> Mapping[str, str]: ...
    @property
    def known_events(self) -> frozenset[str]: ...
    @property
    def tool_events(self) -> frozenset[str]: ...
    @property
    def tier_models(self) -> Mapping[str, str]: ...
    @property
    def subagent_models(self) -> Mapping[str, str]: ...
    @property
    def subagent_tools(self) -> Mapping[str, tuple[str, ...]]: ...

    def load(self, data: bytes) -> dict[str, object]: ...
    def kit_items(self, doc: dict[str, object]) -> list[dict[str, object]]: ...
    def strip_kit(self, doc: dict[str, object]) -> dict[str, object]: ...
    def insert_kit(
        self, stripped: dict[str, object], rendered: dict[str, object]
    ) -> dict[str, object]: ...
    def rewrite_command_for_layout(
        self, command: str, layout: config.Layout = config.SOURCE_LAYOUT
    ) -> str: ...
    def rewrite_doc_for_layout(
        self, doc: dict[str, object], layout: config.Layout = config.SOURCE_LAYOUT
    ) -> dict[str, object]: ...
    def rewrite_doc_for_thin_repo(self, doc: dict[str, object]) -> dict[str, object]: ...
    def add_pack_hooks(
        self,
        doc: dict[str, object],
        packs: Sequence[config.Pack],
        *,
        layout: config.Layout | None = None,
    ) -> None: ...
    def dump(self, doc: dict[str, object]) -> bytes: ...
    def walk(self, doc: dict[str, object]) -> tuple[list[HookEntry], list[str]]: ...
    def top_level_errors(self, doc: dict[str, object]) -> list[str]: ...
    def third_party_errors(self, entry: HookEntry) -> list[str]: ...
    def guidance_set(self, path: Path, root: Path) -> tuple[list[Path], list[str]]: ...
    def transform_rule(self, text: str, rel_dest: str) -> str: ...
    def transform_agent(self, name: str, text: str) -> str: ...
    def compile_agent(
        self, name: str, text: str, manifest: Mapping[str, AgentDefinition]
    ) -> str: ...
    def transform_skill_markdown(self, text: str, rel_dest: str) -> str: ...


def _make_unique_keys_hook(hooks_rel: str):
    """Build a JSON object_pairs_hook that rejects repeated keys at any depth."""

    def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
        obj: dict[str, object] = {}
        for key, value in pairs:
            if key in obj:
                raise HooksFileError(f"{hooks_rel}: duplicate key `{key}`")
            obj[key] = value
        return obj

    return _unique_keys


def _load_json_object(data: bytes, hooks_rel: str, shape_msg: str) -> dict[str, object]:
    try:
        loaded: object = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=_make_unique_keys_hook(hooks_rel),
        )
    except UnicodeDecodeError as exc:
        raise HooksFileError(f"{hooks_rel}: not valid JSON (not UTF-8 text)") from exc
    except json.JSONDecodeError as exc:
        raise HooksFileError(f"{hooks_rel}: not valid JSON ({exc.msg}, line {exc.lineno})") from exc
    except RecursionError as exc:
        raise HooksFileError(f"{hooks_rel}: not valid JSON (nesting too deep)") from exc
    if not isinstance(loaded, dict):
        raise HooksFileError(shape_msg)
    return cast(dict[str, object], loaded)


def _is_kit_group(name: str) -> bool:
    if name in TEMPLATE_GROUPS or name in RETIRED_TEMPLATE_GROUPS:
        return True
    if name.startswith(PACK_PREFIX) and name[len(PACK_PREFIX) :] in config.SUPPORTED_PACKS:
        return True
    return name.startswith(POLICY_PREFIX) and name[len(POLICY_PREFIX) :] in config.POLICY_NAMES


def _commands(value: object) -> list[str]:
    """Every string under a `command` key, at any depth."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in cast(dict[str, object], value).items():
            if key == "command" and isinstance(item, str):
                found.append(item)
            else:
                found += _commands(item)
    elif isinstance(value, list):
        for item in cast(list[object], value):
            found += _commands(item)
    return found


def _ag_rewrite_thin_value(value: object, adapter: AntigravityDialect) -> object:
    if isinstance(value, dict):
        rewritten: dict[str, object] = {}
        for key, item in cast(dict[str, object], value).items():
            if key == "command" and isinstance(item, str):
                match = _AG_THIN_HOOK_RE.match(item.strip())
                rewritten[key] = (
                    f"kuara {match.group(1)}"
                    if match is not None
                    else adapter.rewrite_command_for_layout(item, config.DOTDIR_LAYOUT)
                )
            else:
                rewritten[key] = _ag_rewrite_thin_value(item, adapter)
        return rewritten
    if isinstance(value, list):
        return [_ag_rewrite_thin_value(item, adapter) for item in cast(list[object], value)]
    return value


def _ag_rewrite_value(value: object, layout: config.Layout, adapter: AntigravityDialect) -> object:
    if isinstance(value, dict):
        rewritten: dict[str, object] = {}
        for key, item in cast(dict[str, object], value).items():
            if key == "command" and isinstance(item, str):
                rewritten[key] = adapter.rewrite_command_for_layout(item, layout)
            else:
                rewritten[key] = _ag_rewrite_value(item, layout, adapter)
        return rewritten
    if isinstance(value, list):
        return [_ag_rewrite_value(item, layout, adapter) for item in cast(list[object], value)]
    return value


class AntigravityDialect(_AgentCompiler):
    """Google Antigravity dialect for `.agents/hooks.json` (`{group: {Event: [...]}}`)."""

    hook_protocol: HookProtocol = _AntigravityHookProtocol()
    capabilities = ProviderCapabilities(
        provider="antigravity",
        agent_dir=".agents",
        guidance_file="AGENTS.md",
        skills_dir=".agents/skills",
        agents_dir=".agents/agents",
        agent_ext=".md",
        core_rules_dir=".agents/rules",
        pack_rules_dir=".agents/rules",
        policy_rules_dir=".agents/rules",
        project_rules_dir=".agents/rules",
        hooks_rel=HOOKS_REL,
        supports_pre_tool_ask=True,
        hooks_fail_closed_native=True,
        guidance_max_bytes=24_000,
    )

    @property
    def name(self) -> str:
        return DIALECT

    @property
    def hooks_rel(self) -> str:
        return HOOKS_REL

    @property
    def agent_dir(self) -> str:
        return ".agents"

    @property
    def guidance_file(self) -> str:
        return "AGENTS.md"

    @property
    def hooks_template(self) -> str:
        return "hooks.antigravity.json"

    @property
    def quotes_rule_applies_to_third_party(self) -> bool:
        return QUOTES_RULE_APPLIES_TO_THIRD_PARTY

    @property
    def rendered_events(self) -> Mapping[str, str]:
        return RENDERED_EVENTS

    @property
    def known_events(self) -> frozenset[str]:
        return KNOWN_EVENTS

    @property
    def tool_events(self) -> frozenset[str]:
        return TOOL_EVENTS

    @property
    def tier_models(self) -> Mapping[str, str]:
        return _AG_TIER_MODELS

    @property
    def subagent_models(self) -> Mapping[str, str]:
        return _AG_SUBAGENT_MODELS

    @property
    def subagent_tools(self) -> Mapping[str, tuple[str, ...]]:
        return _AG_SUBAGENT_TOOLS

    @property
    def subagent_command_execution_policy(self) -> Mapping[str, str]:
        return _AG_SUBAGENT_COMMAND_EXECUTION_POLICY

    def load(self, data: bytes) -> dict[str, object]:
        return _load_json_object(
            data,
            self.hooks_rel,
            f"{self.hooks_rel}: top level must be an object of groups {{group: {{Event: [...]}}}}",
        )

    def kit_items(self, doc: dict[str, object]) -> list[dict[str, object]]:
        """One `{"group", "value"}` item per kit-owned top-level group, in document order."""
        return [
            {"group": name, "value": value} for name, value in doc.items() if _is_kit_group(name)
        ]

    def strip_kit(self, doc: dict[str, object]) -> dict[str, object]:
        """Shallow copy of `doc` without the kit-owned groups."""
        return {name: value for name, value in doc.items() if not _is_kit_group(name)}

    def insert_kit(
        self, stripped: dict[str, object], rendered: dict[str, object]
    ) -> dict[str, object]:
        """Kit groups of `rendered` first (rendered order), then third-party groups."""
        merged = {name: value for name, value in rendered.items() if _is_kit_group(name)}
        for name, value in stripped.items():
            if not _is_kit_group(name):
                merged[name] = value
        return merged

    def rewrite_command_for_layout(
        self, command: str, layout: config.Layout = config.SOURCE_LAYOUT
    ) -> str:
        """Rewrite kit runtime, pack and policy paths in `command` to match `layout`."""
        runtime_prefix = f"{layout.runtime_rel.as_posix()}/"
        packs_prefix = f"{layout.packs_rel.as_posix()}/"
        policies_prefix = f"{layout.policies_rel.as_posix()}/"
        if layout.name == "dotdir":
            rewritten = _SOURCE_RUNTIME_RE.sub(rf"\g<1>\g<2>{runtime_prefix}", command)
            rewritten = _SOURCE_PACKS_RE.sub(rf"\g<1>\g<2>{packs_prefix}", rewritten)
            return _SOURCE_POLICIES_RE.sub(rf"\g<1>\g<2>{policies_prefix}", rewritten)
        rewritten = _DOTDIR_RUNTIME_RE.sub(rf"\g<1>\g<2>{runtime_prefix}", command)
        rewritten = _DOTDIR_PACKS_RE.sub(rf"\g<1>\g<2>{packs_prefix}", rewritten)
        return _DOTDIR_POLICIES_RE.sub(rf"\g<1>\g<2>{policies_prefix}", rewritten)

    def rewrite_doc_for_layout(
        self,
        doc: dict[str, object],
        layout: config.Layout = config.SOURCE_LAYOUT,
        *,
        vendored: bool = True,
    ) -> dict[str, object]:
        """Return a copy of `doc` with kit-owned group commands rewritten for `layout`."""
        if not vendored:
            return self.rewrite_doc_for_thin_repo(doc)
        return {
            name: (_ag_rewrite_value(value, layout, self) if _is_kit_group(name) else value)
            for name, value in doc.items()
        }

    def rewrite_doc_for_thin_repo(self, doc: dict[str, object]) -> dict[str, object]:
        """Return a copy of `doc` with kit-owned hook commands rewritten to `kuara hook`."""
        return {
            name: (_ag_rewrite_thin_value(value, self) if _is_kit_group(name) else value)
            for name, value in doc.items()
        }

    def add_pack_hooks(
        self,
        doc: dict[str, object],
        packs: Sequence[config.Pack],
        *,
        layout: config.Layout | None = None,
    ) -> None:
        """Add one `pack-<name>` group per pack (in place); tool events get a matcher group."""
        for pack in packs:
            group: dict[str, list[object]] = {}
            for hook in pack.hooks:
                command = (
                    hook.command
                    if layout is None
                    else self.rewrite_command_for_layout(hook.command, layout)
                )
                handler: dict[str, object] = {
                    "type": "command",
                    "command": command,
                    "timeout": hook.timeout,
                }
                entry: object = (
                    {"matcher": hook.matcher, "hooks": [handler]}
                    if hook.event in self.tool_events
                    else handler
                )
                group.setdefault(hook.event, []).append(entry)
            prefix = POLICY_PREFIX if pack.name in config.POLICY_NAMES else PACK_PREFIX
            doc[f"{prefix}{pack.name}"] = group

    def dump(self, doc: dict[str, object]) -> bytes:
        """Same serialization as init.render_hooks."""
        return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    def walk(self, doc: dict[str, object]) -> tuple[list[HookEntry], list[str]]:
        """Every handler entry of the `{group: {Event: [...]}}` shape; shape problems are errors."""
        entries: list[HookEntry] = []
        errors: list[str] = []
        for group_name, group in doc.items():
            where = f"{self.hooks_rel} [{group_name}]"
            if not isinstance(group, dict):
                errors.append(f"{where}: must be an object mapping hook events to handler lists")
                continue
            owner: Literal["kit", "third"] = "kit" if _is_kit_group(group_name) else "third"
            for event, handlers in cast(dict[str, object], group).items():
                label = f"{where}.{event}"
                if event not in self.known_events:
                    errors.append(
                        f"{label}: unknown Antigravity hook event (expected one of "
                        f"{', '.join(self.rendered_events)})"
                    )
                    continue
                if not isinstance(handlers, list):
                    errors.append(f"{label}: must be a list of handlers")
                    continue
                for index, raw in enumerate(cast(list[object], handlers)):
                    entry_label = f"{label}[{index}]"
                    if not isinstance(raw, dict):
                        errors.append(f"{entry_label}: must be an object")
                        continue
                    entry = cast(dict[str, object], raw)
                    matcher = entry.get("matcher")
                    entries.append(
                        HookEntry(
                            event=event,
                            label=entry_label,
                            raw=entry,
                            owner=owner,
                            matcher=matcher if isinstance(matcher, str) else None,
                            commands=tuple(_commands(entry)),
                        )
                    )
        return entries, errors

    def top_level_errors(self, doc: dict[str, object]) -> list[str]:
        """Antigravity has no top-level keys beyond groups; `load` already checked the shape."""
        return []

    def third_party_errors(self, entry: HookEntry) -> list[str]:
        if any(command.strip() for command in entry.commands):
            return []
        return [f"{entry.label}: declares no `command`"]

    def guidance_set(self, path: Path, root: Path) -> tuple[list[Path], list[str]]:
        """Antigravity guidance has no imports: the file itself is the whole set."""
        return [path], []

    def transform_rule(self, text: str, rel_dest: str) -> str:
        return text

    def transform_agent(self, name: str, text: str) -> str:
        return text

    def transform_skill_markdown(self, text: str, rel_dest: str) -> str:
        return text


def _as_map(value: object) -> dict[str, object] | None:
    return cast(dict[str, object], value) if isinstance(value, dict) else None


def _hooks_map(doc: dict[str, object]) -> dict[str, object]:
    hooks = doc.get("hooks")
    return cast(dict[str, object], hooks) if isinstance(hooks, dict) else {}


def _is_claude_kit_handler(handler: object) -> bool:
    handler_map = _as_map(handler)
    command = handler_map.get("command") if handler_map is not None else None
    # Trim ASCII spaces only: str.strip() drops NBSP/VT/US which shells do not split on.
    return (
        isinstance(command, str) and command.strip(" ") in CLAUDE_KIT_COMMANDS | LEGACY_KIT_COMMANDS
    )


def _grouped_kit_handlers(
    doc: dict[str, object], is_kit_handler: Callable[[object], bool]
) -> Iterator[tuple[str, object, object]]:
    for event, groups in _hooks_map(doc).items():
        if not isinstance(groups, list):
            continue
        for group in cast(list[object], groups):
            if not isinstance(group, dict):
                continue
            group_map = cast(dict[str, object], group)
            handlers = group_map.get("hooks")
            if not isinstance(handlers, list):
                continue
            for handler in cast(list[object], handlers):
                if is_kit_handler(handler):
                    yield event, group_map.get("matcher"), handler


def _grouped_strip_groups(
    groups: list[object], is_kit_handler: Callable[[object], bool]
) -> tuple[list[object], bool]:
    kept: list[object] = []
    had_kit = False
    for group in groups:
        group_map = _as_map(group)
        handlers = group_map.get("hooks") if group_map is not None else None
        if group_map is None or not isinstance(handlers, list):
            kept.append(group)
            continue
        others = [h for h in cast(list[object], handlers) if not is_kit_handler(h)]
        if len(others) == len(cast(list[object], handlers)):
            kept.append(group)
            continue
        had_kit = True
        if others:
            kept.append({**group_map, "hooks": others})
    return kept, had_kit


def _claude_rewrite_thin_value(value: object, adapter: ClaudeDialect) -> object:
    if isinstance(value, dict):
        raw_map = cast(dict[str, object], value)
        if _is_claude_kit_handler(raw_map):
            cmd = raw_map.get("command")
            if isinstance(cmd, str):
                stripped = cmd.strip(" ")
                match = _CLAUDE_SOURCE_RUNTIME_CLI_RE.match(
                    stripped
                ) or _CLAUDE_DOTDIR_RUNTIME_CLI_RE.match(stripped)
                new_cmd = (
                    f"kuara{match.group(2)}"
                    if match is not None
                    else adapter.rewrite_command_for_layout(cmd, config.DOTDIR_LAYOUT)
                )
                return {**raw_map, "command": new_cmd}
        return {key: _claude_rewrite_thin_value(item, adapter) for key, item in raw_map.items()}
    if isinstance(value, list):
        return [_claude_rewrite_thin_value(item, adapter) for item in cast(list[object], value)]
    return value


def _claude_rewrite_value(value: object, layout: config.Layout, adapter: ClaudeDialect) -> object:
    if isinstance(value, dict):
        raw_map = cast(dict[str, object], value)
        if adapter.is_kit_handler(raw_map):
            cmd = raw_map.get("command")
            if isinstance(cmd, str):
                return {**raw_map, "command": adapter.rewrite_command_for_layout(cmd, layout)}
        return {key: _claude_rewrite_value(item, layout, adapter) for key, item in raw_map.items()}
    if isinstance(value, list):
        return [_claude_rewrite_value(item, layout, adapter) for item in cast(list[object], value)]
    return value


def _grouped_walk(
    event: str, groups: list[object], label: str, is_kit_handler: Callable[[object], bool]
) -> tuple[list[HookEntry], list[str]]:
    entries: list[HookEntry] = []
    errors: list[str] = []
    for index, group in enumerate(groups):
        group_label = f"{label}[{index}]"
        if not isinstance(group, dict):
            errors.append(f"{group_label}: must be an object")
            continue
        group_map = cast(dict[str, object], group)
        handlers = group_map.get("hooks")
        if not isinstance(handlers, list):
            errors.append(f"{group_label}: must have a `hooks` list of handlers")
            continue
        matcher = group_map.get("matcher")
        for position, raw in enumerate(cast(list[object], handlers)):
            entry_label = f"{group_label}.hooks[{position}]"
            handler = _as_map(raw)
            if handler is None:
                errors.append(f"{entry_label}: must be an object")
                continue
            command = handler.get("command")
            entries.append(
                HookEntry(
                    event=event,
                    label=entry_label,
                    raw=handler,
                    owner="kit" if is_kit_handler(handler) else "third",
                    matcher=matcher if isinstance(matcher, str) else None,
                    commands=(command,) if isinstance(command, str) else (),
                )
            )
    return entries, errors


def _is_link(path: Path) -> bool:
    return path.is_symlink()


def _real_path(path: Path) -> Path:
    """Resolve symlinks and NTFS junctions (`is_symlink()` misses junctions)."""
    return path.resolve()


def _claude_import_lines(text: str) -> list[str]:
    imports: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        marker = stripped[:3]
        if fence is None and marker in ("```", "~~~"):
            fence = marker
        elif fence is not None:
            if stripped.startswith(fence):
                fence = None
        elif match := _CLAUDE_IMPORT_LINE.match(stripped):
            imports.append(match.group(1))
    return imports


def _claude_resolve_import(raw: str, base: Path, root: Path) -> tuple[Path | None, str | None]:
    if raw.startswith(("/", "\\", "~")) or _CLAUDE_DRIVE_LETTER.match(raw) or os.path.isabs(raw):
        return None, "escapes the repository root"
    root_path = Path(os.path.normpath(root))
    target = Path(os.path.normpath(base / raw))
    if not target.is_relative_to(root_path):
        return None, "escapes the repository root"
    prefix = root_path
    for part in target.relative_to(root_path).parts:
        prefix = prefix / part
        if _is_link(prefix):
            return None, "is a symbolic link"
    if not _real_path(target).is_relative_to(_real_path(root_path)):
        return None, "escapes the repository root"
    if not target.is_file():
        return None, "does not exist"
    return target, None


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str] | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = lines.index("---", 1)
    except ValueError:
        return None
    fields: dict[str, str] = {}
    current_key = ""
    for raw in lines[1:end]:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line and not raw.startswith((" ", "\t", "-")):
            key, _, val = line.partition(":")
            current_key = key.strip()
            fields[current_key] = val.strip().strip('"').strip("'")
        elif current_key and (raw.startswith((" ", "\t")) or raw.strip().startswith("-")):
            fields[current_key] = (fields[current_key] + " " + line).strip()
    return fields, "\n".join(lines[end + 1 :])


def _yaml_double_quoted(value: str) -> str:
    stripped = value.strip()
    if len(stripped) >= 2 and (
        (stripped[0] == '"' and stripped[-1] == '"') or (stripped[0] == "'" and stripped[-1] == "'")
    ):
        stripped = stripped[1:-1]
    unescaped = stripped.replace('\\"', '"').replace("\\\\", "\\")
    escaped = unescaped.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


_CLAUDE_CORE_RULES: tuple[str, ...] = (
    "security.md",
    "ai-security.md",
    "behavior.md",
    "testing.md",
)
_CLAUDE_PROJECT_RULES: tuple[str, ...] = (
    "anti-patterns.md",
    "product.md",
    "structure.md",
    "tech.md",
)

_CLAUDE_PATH_RULES: tuple[_TranslationRule, ...] = (
    *(
        _TranslationRule(f".agents/rules/{name}", f".claude/rules/core/{name}")
        for name in _CLAUDE_CORE_RULES
    ),
    *(
        _TranslationRule(f".agents/rules/{name}", f".claude/rules/project/{name}")
        for name in _CLAUDE_PROJECT_RULES
    ),
    _TranslationRule(".agents/hooks.json", ".claude/settings.json"),
    _TranslationRule(".agents/rules/", ".claude/rules/"),
    _TranslationRule(".agents/skills/", ".claude/skills/"),
    _TranslationRule(".agents/agents/", ".claude/agents/"),
    _TranslationRule(".agents/", ".claude/"),
)

_CLAUDE_TOOL_POST_RULES: tuple[_TranslationRule, ...] = (
    _TranslationRule(
        r"- `checklist`[^\n]*",
        "- Checklist estruturado na resposta para registrar o andamento.",
        is_regex=True,
    ),
    _TranslationRule("`Bash` e `Bash`", "`Bash`"),
)

_CLAUDE_IMPLEMENTER_MODEL_RULES: tuple[_TranslationRule, ...] = (
    *(
        rule
        for variant in ("High", "Medium", "Low")
        for rule in (
            _TranslationRule(f'Model="Gemini Helium ({variant})"', "model: sonnet"),
            _TranslationRule(f"Gemini Helium ({variant})", "sonnet"),
        )
    ),
    _TranslationRule('Model="flash"', "model: sonnet"),
    _TranslationRule("`flash`", "`sonnet`"),
)

_CLAUDE_COMMON_MODEL_RULES: tuple[_TranslationRule, ...] = (
    _TranslationRule("`flash` / `flash_lite`", "`haiku`"),
    _TranslationRule('`Model="flash"` ou `"flash_lite"`', "`model: haiku`"),
    _TranslationRule("`flash_lite`", "`haiku`"),
    _TranslationRule('"flash_lite"', '"haiku"'),
    _TranslationRule("`flash`", "`haiku`"),
    _TranslationRule('"flash"', '"haiku"'),
    _TranslationRule("`inherit` (`pro`)", "`inherit`"),
    _TranslationRule("`inherit` / `pro`", "`inherit`"),
    _TranslationRule(
        "a configuração global do Antigravity",
        "a configuração global do Claude Code (`~/.claude/`)",
    ),
)

_CLAUDE_SEND_MESSAGE_RULES: tuple[_TranslationRule, ...] = (
    _TranslationRule(
        r"(?i)## Entrega via `?send_message`?",
        "## Entrega Final",
        is_regex=True,
    ),
    _TranslationRule(
        'Nunca passe `"parent"` nem invente UUID em `Recipient`: use `send_message` apenas se '
        "tiver o `conversationId` UUID exato do coordenador (caso o runtime já entregue "
        "automaticamente ao pai, devolva o relatório completo na saída final do turno).",
        "Devolva o relatório completo diretamente na saída final do turno.",
    ),
    _TranslationRule(
        "O relatório final vai ao coordenador via `send_message` (quando aplicável) "
        "ou na saída final do turno.",
        "O relatório final vai diretamente ao coordenador na saída final do turno.",
    ),
    _TranslationRule("no retorno via `send_message`", "no retorno ao coordenador"),
    _TranslationRule("no `send_message`,", "na resposta final,"),
    _TranslationRule(
        r"(?i)via `?send_message`?",
        "diretamente ao coordenador",
        is_regex=True,
    ),
    _TranslationRule(
        r"(?i)pela ferramenta `?send_message`?",
        "diretamente ao chamador",
        is_regex=True,
    ),
    _TranslationRule(
        r"(?i)com a ferramenta `?send_message`?",
        "diretamente",
        is_regex=True,
    ),
    _TranslationRule(
        r"(?i)ferramenta `?send_message`?",
        "resposta estruturada direta",
        is_regex=True,
    ),
    _TranslationRule("send_message", "saída direta"),
)

_CLAUDE_AGENTS_MD_RULES: tuple[_TranslationRule, ...] = (
    _TranslationRule(
        " (ou na pasta equivalente do provedor Claude Code quando habilitado via `--agent`)",
        "",
    ),
    _TranslationRule(
        "- `.agents/hooks.json`: configuração de lifecycle hooks do Antigravity "
        "(`CWD = .agents/`, comandos sem aspas duplas).",
        "- `.claude/settings.json`: configuração de lifecycle hooks do Claude Code "
        '(comandos ancorados em `"${CLAUDE_PROJECT_DIR}/.harness/..."`).',
    ),
    _TranslationRule(
        "`researcher` em `flash` e ao `implementer` em `Gemini Helium (High)`",
        "`researcher` em `haiku` e ao `implementer` em `sonnet`",
    ),
    _TranslationRule(
        "`researcher` em `flash` e ao `implementer` em `Gemini Helium (Medium)`",
        "`researcher` em `haiku` e ao `implementer` em `sonnet`",
    ),
)


def _apply_translation_rules(text: str, rules: tuple[_TranslationRule, ...]) -> str:
    """Apply ordered declarative translation rules to `text`."""
    for rule in rules:
        if rule.is_regex:
            text = re.sub(rule.pattern, rule.replacement, text, flags=rule.flags)
        else:
            text = text.replace(rule.pattern, rule.replacement)
    return text


def _adapt_claude_paths(text: str) -> str:
    return _apply_translation_rules(text, _CLAUDE_PATH_RULES)


def _adapt_claude_tools(text: str) -> str:
    for old_tool, new_tool in _CLAUDE_TOOL_MAP.items():
        text = re.sub(rf"\b{old_tool}\b", new_tool, text)
    return _apply_translation_rules(text, _CLAUDE_TOOL_POST_RULES)


class ClaudeDialect(_AgentCompiler):
    """Claude Code dialect for `.claude/settings.json` (`{\"hooks\": {Event: [...]}}`)."""

    hook_protocol: HookProtocol = _ClaudeHookProtocol()
    capabilities = ProviderCapabilities(
        provider="claude",
        agent_dir=".claude",
        guidance_file="CLAUDE.md",
        skills_dir=".claude/skills",
        agents_dir=".claude/agents",
        agent_ext=".md",
        core_rules_dir=".claude/rules/core",
        pack_rules_dir=".claude/rules/packs",
        policy_rules_dir=".claude/rules/policies",
        project_rules_dir=".claude/rules/project",
        hooks_rel=CLAUDE_HOOKS_REL,
        supports_pre_tool_ask=True,
        hooks_fail_closed_native=True,
        guidance_max_bytes=48_000,
    )

    @property
    def name(self) -> str:
        return "claude"

    @property
    def hooks_rel(self) -> str:
        return CLAUDE_HOOKS_REL

    @property
    def agent_dir(self) -> str:
        return ".claude"

    @property
    def guidance_file(self) -> str:
        return "CLAUDE.md"

    @property
    def hooks_template(self) -> str:
        return "settings.claude.json"

    @property
    def quotes_rule_applies_to_third_party(self) -> bool:
        return False

    @property
    def rendered_events(self) -> Mapping[str, str]:
        return CLAUDE_RENDERED_EVENTS

    @property
    def known_events(self) -> frozenset[str]:
        return CLAUDE_KNOWN_EVENTS

    @property
    def tool_events(self) -> frozenset[str]:
        return TOOL_EVENTS

    @property
    def handler_types(self) -> frozenset[str]:
        return CLAUDE_HANDLER_TYPES

    @property
    def pack_hook_commands(self) -> Mapping[str, tuple[str, ...]]:
        return PACK_HOOK_COMMANDS

    @property
    def kit_commands(self) -> frozenset[str]:
        return CLAUDE_KIT_COMMANDS

    @property
    def legacy_kit_commands(self) -> frozenset[str]:
        return LEGACY_KIT_COMMANDS

    @property
    def tier_models(self) -> Mapping[str, str]:
        return _CLAUDE_TIER_MODELS

    @property
    def subagent_models(self) -> Mapping[str, str]:
        return _CLAUDE_SUBAGENT_MODELS

    @property
    def subagent_tools(self) -> Mapping[str, tuple[str, ...]]:
        return _CLAUDE_SUBAGENT_TOOLS

    @property
    def provider_label(self) -> str:
        return "Claude Code"

    def is_kit_handler(self, handler: object) -> bool:
        return _is_claude_kit_handler(handler)

    def load(self, data: bytes) -> dict[str, object]:
        doc = _load_json_object(
            data,
            self.hooks_rel,
            f'{self.hooks_rel}: top level must be a settings object {{"hooks": {{Event: [...]}}}}',
        )
        if "hooks" in doc and not isinstance(doc["hooks"], dict):
            raise HooksFileError(
                f'{self.hooks_rel}: "hooks" must be an object {{Event: [matcher groups]}}'
            )
        return doc

    def kit_items(self, doc: dict[str, object]) -> list[dict[str, object]]:
        """One `{"event", "matcher", "handler"}` item per kit handler."""
        return [
            {"event": event, "matcher": matcher, "handler": handler}
            for event, matcher, handler in _grouped_kit_handlers(doc, self.is_kit_handler)
        ]

    def strip_kit(self, doc: dict[str, object]) -> dict[str, object]:
        """Copy of `doc` without kit handlers, preserving top-level key order."""
        stripped = dict(doc)
        if not isinstance(doc.get("hooks"), dict):
            return stripped
        hooks: dict[str, object] = {}
        for event, groups in _hooks_map(doc).items():
            if not isinstance(groups, list):
                hooks[event] = groups
                continue
            kept, had_kit = _grouped_strip_groups(cast(list[object], groups), self.is_kit_handler)
            if kept or not had_kit:
                hooks[event] = kept
        stripped["hooks"] = hooks
        return stripped

    def insert_kit(
        self, stripped: dict[str, object], rendered: dict[str, object]
    ) -> dict[str, object]:
        """Insert kit handlers of `rendered` into `stripped`, keeping third-party keys."""
        bundles: dict[tuple[str, str], tuple[object, list[object]]] = {}
        for event, matcher, handler in _grouped_kit_handlers(rendered, self.is_kit_handler):
            key = (event, json.dumps(matcher))
            bundles.setdefault(key, (matcher, []))[1].append(handler)
        merged = dict(stripped)
        current = merged.get("hooks", {})
        if not isinstance(current, dict):
            raise HooksFileError(
                f'{self.hooks_rel}: "hooks" must be an object {{Event: [matcher groups]}}'
            )
        hooks = dict(cast(dict[str, object], current))
        for (event, _), (matcher, handlers) in bundles.items():
            raw_groups = hooks.get(event, [])
            if not isinstance(raw_groups, list):
                raise HooksFileError(
                    f"{self.hooks_rel} hooks.{event}: must be a list of matcher groups"
                )
            groups = list(cast(list[object], raw_groups))
            for index, group in enumerate(groups):
                if not isinstance(group, dict):
                    continue
                group_map = cast(dict[str, object], group)
                current_handlers = group_map.get("hooks")
                if group_map.get("matcher") == matcher and isinstance(current_handlers, list):
                    groups[index] = {
                        **group_map,
                        "hooks": [*handlers, *cast(list[object], current_handlers)],
                    }
                    break
            else:
                new_group: dict[str, object] = {} if matcher is None else {"matcher": matcher}
                new_group["hooks"] = list(handlers)
                groups.append(new_group)
            hooks[event] = groups
        merged["hooks"] = hooks
        return merged

    def rewrite_command_for_layout(
        self, command: str, layout: config.Layout = config.SOURCE_LAYOUT
    ) -> str:
        """Rewrite kit runtime, pack and policy paths in `command` to match `layout`."""
        runtime_cli = f"{layout.runtime_rel.as_posix()}/cli.py"
        packs_prefix = layout.packs_rel.as_posix()
        policies_prefix = layout.policies_rel.as_posix()
        if layout.name == "dotdir":
            match = _CLAUDE_SOURCE_RUNTIME_CLI_RE.match(command)
            if match is not None:
                return f'{match.group(1)}"{CLAUDE_PROJECT_DIR}/{runtime_cli}"{match.group(2)}'
            pack_match = _CLAUDE_SOURCE_PACK_CMD_RE.match(command)
            if pack_match is not None:
                pack_sub = pack_match.group(2) or pack_match.group(3)
                prefix, suffix = pack_match.group(1), pack_match.group(4)
                return f'{prefix}"{CLAUDE_PROJECT_DIR}/{packs_prefix}/{pack_sub}"{suffix}'
            pol_match = _CLAUDE_SOURCE_POLICY_CMD_RE.match(command)
            if pol_match is not None:
                pol_sub = pol_match.group(2) or pol_match.group(3)
                prefix, suffix = pol_match.group(1), pol_match.group(4)
                return f'{prefix}"{CLAUDE_PROJECT_DIR}/{policies_prefix}/{pol_sub}"{suffix}'
            return command
        match = _CLAUDE_DOTDIR_RUNTIME_CLI_RE.match(command)
        if match is not None:
            return f'{match.group(1)}"{CLAUDE_PROJECT_DIR}/{runtime_cli}"{match.group(2)}'
        pack_match = _CLAUDE_DOTDIR_PACK_CMD_RE.match(command)
        if pack_match is not None:
            pack_sub = pack_match.group(2) or pack_match.group(3)
            return f"{pack_match.group(1)}{packs_prefix}/{pack_sub}{pack_match.group(4)}"
        pol_match = _CLAUDE_DOTDIR_POLICY_CMD_RE.match(command)
        if pol_match is not None:
            pol_sub = pol_match.group(2) or pol_match.group(3)
            return f"{pol_match.group(1)}{policies_prefix}/{pol_sub}{pol_match.group(4)}"
        return command

    def rewrite_doc_for_layout(
        self,
        doc: dict[str, object],
        layout: config.Layout = config.SOURCE_LAYOUT,
        *,
        vendored: bool = True,
    ) -> dict[str, object]:
        """Return a copy of `doc` with kit-owned handler commands rewritten for `layout`."""
        if not vendored:
            return self.rewrite_doc_for_thin_repo(doc)
        rewritten = dict(doc)
        hooks = doc.get("hooks")
        if isinstance(hooks, dict):
            rewritten["hooks"] = _claude_rewrite_value(cast(object, hooks), layout, self)
        return rewritten

    def rewrite_doc_for_thin_repo(self, doc: dict[str, object]) -> dict[str, object]:
        """Return a copy of `doc` with kit-owned handler commands rewritten to `kuara hook`."""
        rewritten = dict(doc)
        hooks = doc.get("hooks")
        if isinstance(hooks, dict):
            rewritten["hooks"] = _claude_rewrite_thin_value(cast(object, hooks), self)
        return rewritten

    def add_pack_hooks(
        self,
        doc: dict[str, object],
        packs: Sequence[config.Pack],
        *,
        layout: config.Layout | None = None,
    ) -> None:
        """Register pack hooks under `hooks.<Event>`, adding `--agent claude` where needed."""
        raw_hooks = doc.setdefault("hooks", {})
        if not isinstance(raw_hooks, dict):
            raise HooksFileError('"hooks" must be an object')
        hooks = cast(dict[str, object], raw_hooks)
        for pack in packs:
            for hook in pack.hooks:
                raw_groups = hooks.setdefault(hook.event, [])
                if not isinstance(raw_groups, list):
                    raise HooksFileError(f"event `{hook.event}` must be a list of matcher groups")
                groups = cast(list[object], raw_groups)
                command = (
                    hook.command
                    if layout is None
                    else self.rewrite_command_for_layout(hook.command, layout)
                )
                if "--agent " not in command and any(
                    f"/{script}" in command for script in _CLAUDE_AGENT_FLAG_SCRIPTS
                ):
                    command = f"{command} --agent claude"
                handler: dict[str, object] = {
                    "type": "command",
                    "command": command,
                    "timeout": hook.timeout,
                }
                if hook.event == "PreToolUse":
                    handler["onFailure"] = "block"
                target: dict[str, object] | None = None
                if hook.event in self.tool_events:
                    for group in groups:
                        group_map = (
                            cast(dict[str, object], group) if isinstance(group, dict) else {}
                        )
                        if group_map.get("matcher", "") == hook.matcher and isinstance(
                            group_map.get("hooks"), list
                        ):
                            target = group_map
                            break
                if target is not None:
                    cast(list[object], target["hooks"]).append(handler)
                elif hook.event in self.tool_events or hook.matcher:
                    groups.append({"matcher": hook.matcher, "hooks": [handler]})
                else:
                    groups.append({"hooks": [handler]})

    def dump(self, doc: dict[str, object]) -> bytes:
        return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    def walk(self, doc: dict[str, object]) -> tuple[list[HookEntry], list[str]]:
        """Every handler under `hooks.<Event>[i].hooks[j]`."""
        entries: list[HookEntry] = []
        errors: list[str] = []
        for event, groups in _hooks_map(doc).items():
            label = f"{self.hooks_rel} hooks.{event}"
            if event not in self.known_events:
                errors.append(
                    f"{label}: unknown {self.provider_label} hook event "
                    "(expected a documented event such as "
                    f"{', '.join(self.rendered_events)})"
                )
                continue
            if not isinstance(groups, list):
                errors.append(f"{label}: must be a list of matcher groups")
                continue
            found, problems = _grouped_walk(
                event, cast(list[object], groups), label, self.is_kit_handler
            )
            entries += found
            errors += problems
        return entries, errors

    def top_level_errors(self, doc: dict[str, object]) -> list[str]:
        errors: list[str] = []
        if "hooks" not in doc:
            errors.append(
                f'{self.hooks_rel}: missing "hooks" object '
                f"(project it with `python {CLAUDE_CLI} init --agent claude`)"
            )
        elif not isinstance(doc["hooks"], dict):
            errors.append(
                f'{self.hooks_rel}: "hooks" must be an object {{Event: [matcher groups]}}'
            )
        if doc.get("disableAllHooks") is True:
            errors.append(
                f"{self.hooks_rel}: disableAllHooks is true, which turns off every harness hook; "
                "remove it or set it to false"
            )
        return errors

    def third_party_errors(self, entry: HookEntry) -> list[str]:
        handler = _as_map(entry.raw) or {}
        kind = handler.get("type")
        if not isinstance(kind, str) or kind not in self.handler_types:
            return [f"{entry.label}: `type` must be one of {', '.join(sorted(self.handler_types))}"]
        if kind == "command" and not any(command.strip() for command in entry.commands):
            return [f"{entry.label}: declares no `command`"]
        return []

    def guidance_set(self, path: Path, root: Path) -> tuple[list[Path], list[str]]:
        """Guidance file plus valid `@<path>` imports (one level; safe against traversal/links)."""
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return [path], []
        try:
            where = path.relative_to(root).as_posix()
        except ValueError:
            where = path.name
        paths = [path]
        errors: list[str] = []
        for raw in _claude_import_lines(text):
            target, reason = _claude_resolve_import(raw, path.parent, root)
            if target is None:
                errors.append(f"{where}: import `{raw}` {reason}")
            elif target not in paths:
                paths.append(target)
        return paths, errors

    def transform_rule(self, text: str, rel_dest: str) -> str:
        """Convert Antigravity rule frontmatter to Claude Code `paths:` format or plain markdown."""
        adapted = _adapt_claude_tools(_adapt_claude_paths(text))
        parsed = _parse_frontmatter(adapted)
        if parsed is None:
            return adapted.strip() + "\n"
        fields, body = parsed
        normalized_dest = rel_dest.replace("\\", "/")
        if normalized_dest.endswith("anti-patterns.md"):
            return _CLAUDE_REGISTRY_FRONTMATTER + body.lstrip().strip() + "\n"
        globs_val = fields.get("globs", "")
        trigger_val = fields.get("trigger", "")
        if trigger_val == "glob" or globs_val:
            raw_parts = [g.strip().strip('"').strip("'") for g in globs_val.split(",")]
            if not globs_val.strip() or any(not p for p in raw_parts):
                raise ValueError(
                    f"Rule `{rel_dest}` has empty or malformed `globs` for Claude `paths:`"
                )
            yaml_lines = ["---", "paths:"]
            yaml_lines.extend(f"  - {_yaml_double_quoted(g)}" for g in raw_parts)
            yaml_lines.append("---")
            return "\n".join(yaml_lines) + "\n\n" + body.lstrip().strip() + "\n"
        return body.lstrip().strip() + "\n"

    def transform_agent(self, name: str, text: str) -> str:
        """Convert subagent frontmatter and body to Claude Code format."""
        if name not in self.subagent_models or name not in self.subagent_tools:
            raise ValueError(f"Unknown subagent `{name}`")
        parsed = _parse_frontmatter(text)
        if parsed is None:
            raise ValueError(f"Subagent `{name}` is missing frontmatter")
        fields, body = parsed
        desc_yaml = _yaml_double_quoted(_adapt_claude_paths(fields.get("description", "")))
        model = self.subagent_models[name]
        tools = ", ".join(self.subagent_tools[name])
        if name == "implementer":
            body = _apply_translation_rules(body, _CLAUDE_IMPLEMENTER_MODEL_RULES)
        body = _apply_translation_rules(body, _CLAUDE_COMMON_MODEL_RULES)
        body = _adapt_claude_tools(_adapt_claude_paths(body))
        body = _apply_translation_rules(body, _CLAUDE_SEND_MESSAGE_RULES)
        frontmatter_lines = [
            "---",
            f"name: {name}",
            f"description: {desc_yaml}",
            f"model: {model}",
            f"tools: {tools}",
        ]
        if name in _CLAUDE_SUBAGENT_ISOLATION:
            frontmatter_lines.append(f"isolation: {_CLAUDE_SUBAGENT_ISOLATION[name]}")
        if _CLAUDE_SUBAGENT_OMIT_CLAUDE_MD.get(name):
            frontmatter_lines.append("omitClaudeMd: true")
        frontmatter_lines.append("---")
        frontmatter = "\n".join(frontmatter_lines)
        return frontmatter + "\n\n" + body.lstrip().strip() + "\n"

    def transform_skill_markdown(self, text: str, rel_dest: str) -> str:
        """Adapt `.agents/` references to `.claude/` when projecting skills or `AGENTS.md`."""
        normalized_dest = rel_dest.replace("\\", "/")
        if normalized_dest == "AGENTS.md":
            text = _apply_translation_rules(text, _CLAUDE_AGENTS_MD_RULES)
        return _adapt_claude_paths(text)


CODEX_RENDERED_EVENTS = {
    event: cli for event, cli in CLAUDE_RENDERED_EVENTS.items() if event != "InstructionsLoaded"
}
CODEX_KNOWN_EVENTS = frozenset(CODEX_RENDERED_EVENTS) | {
    "SessionEnd",
    "SubagentStart",
    "SubagentStop",
    "UserPromptSubmit",
    "PermissionRequest",
    "PostCompact",
    "PreModelRequest",
    "PostModelRequest",
    "Interrupt",
}
_CODEX_COMMANDS = frozenset(
    f"kuara hook {cli} --agent codex" for cli in CODEX_RENDERED_EVENTS.values()
)


# The Codex runs hooks from the session directory. Resolve the vendored CLI
# without shell substitutions, a machine-specific path, or the kuara executable.
_CODEX_VENDORED_LAUNCHER = """from pathlib import Path
import subprocess
import sys

here = Path.cwd()
root = here
for folder in (here, *here.parents):
    markers = [folder / name for name in ('.harness', '.codex', '.git')]
    if any(path.is_symlink() for path in markers):
        print('Kûara refuses a symlinked project marker.', file=sys.stderr)
        sys.exit(2)
    if any(path.is_dir() for path in markers) or (folder / '.git').is_file():
        root = folder
        break
cli = root / sys.argv[1]
if any(path.is_symlink() for path in (cli, cli.parent)):
    print('Kûara refuses a symlinked vendored runtime.', file=sys.stderr)
    sys.exit(2)
try:
    result = subprocess.run([sys.executable, str(cli), *sys.argv[2:]], check=False)
except OSError:
    print('Kûara could not start its vendored runtime.', file=sys.stderr)
    sys.exit(2)
sys.exit(result.returncode)
"""


def codex_hook_command(event: str, layout: config.Layout | None = None) -> str:
    command = f"hook {event} --agent codex"
    if layout is None:
        return f"kuara {command}"
    runtime = (layout.runtime_rel / "cli.py").as_posix()
    return f'python -c "{_CODEX_VENDORED_LAUNCHER}" {runtime} {command}'


class CodexDialect(ClaudeDialect):
    """Codex hook files share the nested event/group layout with Claude Code."""

    hook_protocol: HookProtocol = HookProtocol()
    capabilities = ProviderCapabilities(
        provider="codex",
        agent_dir=".codex",
        guidance_file="AGENTS.md",
        skills_dir=".agents/skills",
        agents_dir=".codex/agents",
        agent_ext=".toml",
        core_rules_dir=".codex/instructions/core",
        pack_rules_dir=".codex/instructions/packs",
        policy_rules_dir=".codex/instructions/policies",
        project_rules_dir=None,
        hooks_rel=".codex/hooks.json",
        supports_pre_tool_ask=False,
        hooks_fail_closed_native=False,
        guidance_max_bytes=32_768,
        execpolicy_rel=".codex/rules/kuara.rules",
        config_toml_rel=".codex/config.toml",
    )

    @property
    def name(self) -> str:
        return self.capabilities.provider

    @property
    def provider_label(self) -> str:
        return "OpenAI Codex"

    @property
    def hooks_rel(self) -> str:
        return self.capabilities.hooks_rel

    @property
    def agent_dir(self) -> str:
        return self.capabilities.agent_dir

    @property
    def guidance_file(self) -> str:
        return self.capabilities.guidance_file

    @property
    def hooks_template(self) -> str:
        return "hooks.codex.json"

    @property
    def rendered_events(self) -> Mapping[str, str]:
        return CODEX_RENDERED_EVENTS

    @property
    def known_events(self) -> frozenset[str]:
        return CODEX_KNOWN_EVENTS

    @property
    def tier_models(self) -> Mapping[str, str]:
        return {"fast": "gpt-6-luna", "balanced": "gpt-6.2-sol", "frontier": "inherit"}

    @property
    def subagent_models(self) -> Mapping[str, str]:
        return {
            "researcher": "gpt-6-luna",
            "planner": "inherit",
            "implementer": "gpt-6.2-sol",
            "code-reviewer": "inherit",
            "security-auditor": "inherit",
        }

    @property
    def subagent_tools(self) -> Mapping[str, tuple[str, ...]]:
        # Codex roles use feature restrictions instead of YAML tool allowlists.
        return {}

    @property
    def handler_types(self) -> frozenset[str]:
        return frozenset({"command", "mcp_tool", "prompt", "agent"})

    def is_kit_handler(self, handler: object) -> bool:
        fields = _as_map(handler)
        command = fields.get("command") if fields is not None else None
        if not isinstance(command, str):
            return False
        command = command.strip()
        return command in _CODEX_COMMANDS or any(
            command == codex_hook_command(event, layout)
            for layout in (config.SOURCE_LAYOUT, config.DOTDIR_LAYOUT)
            for event in CODEX_RENDERED_EVENTS.values()
        )

    def rewrite_doc_for_layout(
        self,
        doc: dict[str, object],
        layout: config.Layout = config.SOURCE_LAYOUT,
        *,
        vendored: bool = True,
    ) -> dict[str, object]:
        if not vendored:
            return self.rewrite_doc_for_thin_repo(doc)
        result = dict(doc)
        if isinstance(hooks := doc.get("hooks"), dict):
            result["hooks"] = _claude_rewrite_value(cast(object, hooks), layout, self)
        return result

    def rewrite_doc_for_thin_repo(self, doc: dict[str, object]) -> dict[str, object]:
        return dict(doc)

    def rewrite_command_for_layout(
        self, command: str, layout: config.Layout = config.SOURCE_LAYOUT
    ) -> str:
        for event in CODEX_RENDERED_EVENTS.values():
            if command == codex_hook_command(event):
                return codex_hook_command(event, layout)
        return command

    def add_pack_hooks(
        self,
        doc: dict[str, object],
        packs: Sequence[config.Pack],
        *,
        layout: config.Layout | None = None,
    ) -> None:
        # Existing pack handlers implement the Antigravity or Claude wire contracts.
        # Their verification gates remain enabled independently of hook registration.
        return

    def top_level_errors(self, doc: dict[str, object]) -> list[str]:
        if not isinstance(doc.get("hooks"), dict):
            return [f'{self.hooks_rel}: "hooks" must be an object of matcher groups']
        return []

    def guidance_set(self, path: Path, root: Path) -> tuple[list[Path], list[str]]:
        return [path], []

    def transform_rule(self, text: str, rel_dest: str) -> str:
        parsed = _parse_frontmatter(text)
        return (parsed[1] if parsed is not None else text).strip() + "\n"

    def transform_agent(self, name: str, text: str) -> str:
        raise ValueError("Codex agent projections require an agents.toml manifest")

    def transform_skill_markdown(self, text: str, rel_dest: str) -> str:
        return text


_DEFAULT_DIALECT = AntigravityDialect()
DIALECTS: dict[str, DialectAdapter] = {
    "antigravity": _DEFAULT_DIALECT,
    "claude": ClaudeDialect(),
    "codex": CodexDialect(),
}


def get_dialect(provider: str) -> DialectAdapter:
    """Return the registered adapter for `provider`, raising `ValueError` if unknown."""
    try:
        return DIALECTS[provider]
    except KeyError as exc:
        supported = ", ".join(sorted(DIALECTS))
        raise ValueError(f"unsupported provider `{provider}` (supported: {supported})") from exc


def hook_protocol(provider: str) -> HookProtocol:
    """Use Antigravity's deny response for legacy malformed invocations."""
    return DIALECTS.get(provider, _DEFAULT_DIALECT).hook_protocol


def register_dialect(adapter: DialectAdapter) -> None:
    """Register or replace a provider dialect adapter in `DIALECTS`."""
    DIALECTS[adapter.name] = adapter


def detect_providers(root: Path, configured: Sequence[str] = ()) -> tuple[str, ...]:
    """Detect active providers under `root`, honoring `configured` when non-empty."""
    if configured:
        seen: list[str] = []
        for provider in configured:
            if provider not in DIALECTS:
                supported = ", ".join(sorted(DIALECTS))
                raise ValueError(f"unsupported provider `{provider}` (supported: {supported})")
            if provider not in seen:
                seen.append(provider)
        return tuple(seen)
    found: list[str] = []
    for provider in SUPPORTED_PROVIDERS:
        adapter = DIALECTS[provider]
        if (root / adapter.hooks_rel).is_file():
            found.append(provider)
        elif provider == "antigravity" and (root / ".codex").is_dir():
            cap = adapter.capabilities
            if (root / cap.agents_dir).is_dir() or (root / cap.core_rules_dir).is_dir():
                found.append(provider)
        elif (root / adapter.agent_dir).is_dir():
            found.append(provider)
    return tuple(found) if found else ("antigravity",)


def active_hooks_rels(root: Path, configured: Sequence[str] = ()) -> tuple[str, ...]:
    """Return relative hooks file paths for all active providers under `root`."""
    return tuple(DIALECTS[provider].hooks_rel for provider in detect_providers(root, configured))


# Backward-compatible module-level aliases delegating to AntigravityDialect.
def load(data: bytes) -> dict[str, object]:
    return _DEFAULT_DIALECT.load(data)


def kit_items(doc: dict[str, object]) -> list[dict[str, object]]:
    return _DEFAULT_DIALECT.kit_items(doc)


def strip_kit(doc: dict[str, object]) -> dict[str, object]:
    return _DEFAULT_DIALECT.strip_kit(doc)


def insert_kit(stripped: dict[str, object], rendered: dict[str, object]) -> dict[str, object]:
    return _DEFAULT_DIALECT.insert_kit(stripped, rendered)


def rewrite_command_for_layout(command: str, layout: config.Layout = config.SOURCE_LAYOUT) -> str:
    return _DEFAULT_DIALECT.rewrite_command_for_layout(command, layout)


def rewrite_doc_for_layout(
    doc: dict[str, object], layout: config.Layout = config.SOURCE_LAYOUT
) -> dict[str, object]:
    return _DEFAULT_DIALECT.rewrite_doc_for_layout(doc, layout)


def rewrite_doc_for_thin_repo(doc: dict[str, object]) -> dict[str, object]:
    return _DEFAULT_DIALECT.rewrite_doc_for_thin_repo(doc)


def add_pack_hooks(
    doc: dict[str, object],
    packs: Sequence[config.Pack],
    *,
    layout: config.Layout | None = None,
) -> None:
    _DEFAULT_DIALECT.add_pack_hooks(doc, packs, layout=layout)


def dump(doc: dict[str, object]) -> bytes:
    return _DEFAULT_DIALECT.dump(doc)


def walk(doc: dict[str, object]) -> tuple[list[HookEntry], list[str]]:
    return _DEFAULT_DIALECT.walk(doc)


def top_level_errors(doc: dict[str, object]) -> list[str]:
    return _DEFAULT_DIALECT.top_level_errors(doc)


def third_party_errors(entry: HookEntry) -> list[str]:
    return _DEFAULT_DIALECT.third_party_errors(entry)


def guidance_set(path: Path, root: Path) -> tuple[list[Path], list[str]]:
    return _DEFAULT_DIALECT.guidance_set(path, root)
