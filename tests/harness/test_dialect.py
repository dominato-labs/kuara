"""Tests for the Antigravity hooks-file dialect contract (scripts/harness/dialect.py)."""

from __future__ import annotations

import copy
import json
import re
import tomllib
from collections.abc import Callable
from dataclasses import FrozenInstanceError, is_dataclass
from pathlib import Path
from types import MappingProxyType
from typing import cast

import check_structure
import config
import dialect
import init
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "harness" / "templates" / "hooks.antigravity.json"
CLAUDE_TEMPLATE = REPO_ROOT / "harness" / "templates" / "settings.claude.json"

# Antigravity hook events rendered by the kit (ADR-0065).
DOCUMENTED_EVENTS = {
    "PreToolUse": "pre",
    "PostToolUse": "post",
    "SessionStart": "session-start",
    "Stop": "stop",
}
THIRD_PARTY_KNOWN_EVENTS = frozenset({"PreInvocation", "PostInvocation"})

THIRD_PARTY_GROUP: dict[str, object] = {
    "Stop": [{"type": "command", "command": "python ../x.py", "timeout": 5}]
}


def template_bytes() -> bytes:
    return TEMPLATE.read_bytes()


def template_doc() -> dict[str, object]:
    return cast(dict[str, object], json.loads(template_bytes().decode("utf-8")))


def pack_group(command: str) -> dict[str, object]:
    """A `pack-<name>` group shaped like init.render_hooks renders it."""
    handler = {"type": "command", "command": command, "timeout": 30}
    return {"PreToolUse": [{"matcher": "", "hooks": [handler]}]}


def test_known_events_match_documented_list() -> None:
    assert dialect.RENDERED_EVENTS == DOCUMENTED_EVENTS
    assert set(dialect.KNOWN_EVENTS) >= THIRD_PARTY_KNOWN_EVENTS
    assert set(dialect.KNOWN_EVENTS) == set(dialect.RENDERED_EVENTS) | THIRD_PARTY_KNOWN_EVENTS
    assert tuple(template_doc()) == dialect.TEMPLATE_GROUPS
    assert "harness-pre-invocation" not in dialect.TEMPLATE_GROUPS
    assert "harness-post-invocation" not in dialect.TEMPLATE_GROUPS


def test_walk_accepts_third_party_invocation_events() -> None:
    doc = template_doc()
    doc["third-party-inv"] = {
        "PreInvocation": [{"type": "command", "command": "python ../x.py", "timeout": 5}],
        "PostInvocation": [{"type": "command", "command": "python ../y.py", "timeout": 5}],
    }

    entries, errors = dialect.walk(doc)

    assert errors == []
    assert any(e.owner == "third" and e.event == "PreInvocation" for e in entries)
    assert any(e.owner == "third" and e.event == "PostInvocation" for e in entries)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("x-meta", {"owner": "time-dados", "notes": ["a", "b"]}),
        ("meu-grupo", THIRD_PARTY_GROUP),
    ],
    ids=["unknown-top-level-key", "third-party-group"],
)
def test_merge_preserves_third_party_entries(key: str, value: object) -> None:
    rendered = dialect.load(template_bytes())
    stale_stop: dict[str, object] = {
        "Stop": [
            {
                "type": "command",
                "command": "python ../scripts/harness/cli.py hook stop --agent antigravity",
                "timeout": 1,
            }
        ]
    }
    existing: dict[str, object] = {key: json.loads(json.dumps(value)), "harness-stop": stale_stop}

    merged = dialect.insert_kit(dialect.strip_kit(existing), rendered)
    result = cast(dict[str, object], json.loads(dialect.dump(merged)))

    assert result[key] == value
    assert {group: result[group] for group in rendered} == rendered
    assert list(result) == [*rendered, key]


@pytest.mark.parametrize("data", [b"{", b"[]", b'"x"'], ids=["invalid-json", "list", "string"])
def test_load_rejects_invalid_json_and_non_object(data: bytes) -> None:
    with pytest.raises(dialect.HooksFileError):
        dialect.load(data)


@pytest.mark.parametrize(
    ("data", "key"),
    [
        (b'{"harness-guards": {"Stop": []}, "harness-guards": {}}', "harness-guards"),
        (b'{"meu-grupo": {"Stop": [{"command": "python ../a.py", "command": "b"}]}}', "command"),
    ],
    ids=["top-level", "nested"],
)
def test_load_rejects_duplicate_keys(data: bytes, key: str) -> None:
    with pytest.raises(dialect.HooksFileError) as excinfo:
        dialect.load(data)

    assert str(excinfo.value) == f".agents/hooks.json: duplicate key `{key}`"


def test_kit_items_recognizes_template_and_supported_pack_groups() -> None:
    doc = template_doc()
    for name in sorted(config.SUPPORTED_PACKS):
        doc[f"pack-{name}"] = pack_group(f"python ../harness/packs/{name}/scripts/check.py")
    doc["pack-inexistente"] = pack_group("python ../tools/inexistente.py")
    doc["meu-grupo"] = THIRD_PARTY_GROUP

    items = dialect.kit_items(doc)

    expected_groups = [
        *dialect.TEMPLATE_GROUPS,
        *(f"pack-{name}" for name in sorted(config.SUPPORTED_PACKS)),
    ]
    assert "pack-python" in expected_groups
    assert sorted(str(item["group"]) for item in items) == sorted(expected_groups)
    assert all(set(item) == {"group", "value"} for item in items)
    assert all(item["value"] == doc[str(item["group"])] for item in items)


def test_walk_labels_kit_and_third_party_entries() -> None:
    doc = template_doc()
    doc["meu-grupo"] = THIRD_PARTY_GROUP

    entries, errors = dialect.walk(doc)

    expected = {
        (f".agents/hooks.json [{group}].{event}[0]", "kit", event)
        for group, value in template_doc().items()
        for event in cast(dict[str, object], value)
    }
    expected.add((".agents/hooks.json [meu-grupo].Stop[0]", "third", "Stop"))
    assert errors == []
    assert {(entry.label, entry.owner, entry.event) for entry in entries} == expected
    assert len(entries) == len(expected)


def test_antigravity_hooks_dotdir_four_events_no_double_quotes() -> None:
    dotdir_doc = dialect.rewrite_doc_for_layout(template_doc(), config.DOTDIR_LAYOUT)

    entries, errors = dialect.walk(dotdir_doc)
    commands_by_event = {entry.event: entry.commands for entry in entries}

    assert errors == []
    assert tuple(dotdir_doc) == dialect.TEMPLATE_GROUPS
    assert set(commands_by_event) == set(dialect.RENDERED_EVENTS)
    for event, cli_event in dialect.RENDERED_EVENTS.items():
        assert commands_by_event[event] == (
            f"python ../.harness/runtime/cli.py hook {cli_event} --agent antigravity",
        )
        assert '"' not in commands_by_event[event][0]


def test_antigravity_pack_hooks_dotdir_no_double_quotes() -> None:
    packs = [
        config.load_policy(REPO_ROOT, "research"),
        config.load_pack(REPO_ROOT, "terraform"),
    ]
    source_doc: dict[str, object] = {}
    dialect.add_pack_hooks(source_doc, packs)
    source_entries, _ = dialect.walk(source_doc)
    assert [entry.commands[0] for entry in source_entries] == [
        "python ../harness/policies/research/scripts/research_guard.py",
        "python ../harness/packs/terraform/scripts/terraform_guard.py",
    ]

    dotdir_doc: dict[str, object] = {}
    dialect.add_pack_hooks(dotdir_doc, packs, layout=config.DOTDIR_LAYOUT)
    dotdir_entries, errors = dialect.walk(dotdir_doc)

    assert errors == []
    commands = [entry.commands[0] for entry in dotdir_entries]
    assert commands == [
        "python ../.harness/policies/research/scripts/research_guard.py",
        "python ../.harness/packs/terraform/scripts/terraform_guard.py",
    ]
    assert all('"' not in cmd for cmd in commands)


def test_antigravity_hooks_merge_legacy_and_third_party() -> None:
    packs = [config.load_policy(REPO_ROOT, "research")]
    existing = template_doc()
    dialect.add_pack_hooks(existing, packs)
    existing["meu-grupo"] = json.loads(json.dumps(THIRD_PARTY_GROUP))
    second_third_party: dict[str, object] = {
        "PreToolUse": [
            {
                "matcher": "run_command",
                "hooks": [{"type": "command", "command": "python ../tools/lint.py", "timeout": 10}],
            }
        ]
    }
    existing["custom-lint"] = json.loads(json.dumps(second_third_party))

    rendered = dialect.rewrite_doc_for_layout(template_doc(), config.DOTDIR_LAYOUT)
    dialect.add_pack_hooks(rendered, packs, layout=config.DOTDIR_LAYOUT)

    merged = dialect.insert_kit(dialect.strip_kit(existing), rendered)
    result = cast(dict[str, object], json.loads(dialect.dump(merged)))

    assert result["meu-grupo"] == THIRD_PARTY_GROUP
    assert result["custom-lint"] == second_third_party
    assert list(result) == [*rendered, "meu-grupo", "custom-lint"]
    entries, errors = dialect.walk(result)
    assert errors == []
    kit_commands = [cmd for entry in entries if entry.owner == "kit" for cmd in entry.commands]
    assert all("../scripts/harness/" not in cmd for cmd in kit_commands)
    assert all("../harness/packs/" not in cmd for cmd in kit_commands)
    assert all("../harness/policies/" not in cmd for cmd in kit_commands)
    assert any("../.harness/runtime/cli.py" in cmd for cmd in kit_commands)
    assert any(
        "../.harness/policies/research/scripts/research_guard.py" in cmd for cmd in kit_commands
    )


def test_strip_kit_and_kit_items_cover_retired_invocation_groups() -> None:
    doc = template_doc()
    pre_cmd = "python ../.harness/runtime/cli.py hook pre-invocation --agent antigravity"
    post_cmd = "python ../.harness/runtime/cli.py hook post-invocation --agent antigravity"
    doc["harness-pre-invocation"] = {
        "PreInvocation": [{"type": "command", "command": pre_cmd, "timeout": 30}]
    }
    doc["harness-post-invocation"] = {
        "PostInvocation": [{"type": "command", "command": post_cmd, "timeout": 30}]
    }
    third_party_inv: dict[str, object] = {
        "PreInvocation": [{"type": "command", "command": "python ../custom.py", "timeout": 5}]
    }
    doc["third-party-inv"] = third_party_inv

    kit_groups = {str(item["group"]) for item in dialect.kit_items(doc)}
    assert "harness-pre-invocation" in kit_groups
    assert "harness-post-invocation" in kit_groups
    assert "third-party-inv" not in kit_groups

    stripped = dialect.strip_kit(doc)
    assert list(stripped) == ["third-party-inv"]
    assert stripped["third-party-inv"] == third_party_inv

    merged = dialect.insert_kit(stripped, template_doc())
    assert "harness-pre-invocation" not in merged
    assert "harness-post-invocation" not in merged
    assert merged["third-party-inv"] == third_party_inv


def test_init_force_strips_retired_invocation_groups_on_dotdir_and_legacy(tmp_path: Path) -> None:
    # Case A: dotdir consumer upgraded from v0.18/v0.19 still holding retired invocation groups.
    dotdir_target = tmp_path / "dotdir"
    dotdir_target.mkdir()
    assert init.main(["--target", str(dotdir_target)], source=REPO_ROOT, cwd=tmp_path) == 0
    (dotdir_target / "custom_inv.py").write_text("# custom\n", encoding="utf-8")
    custom_inv: dict[str, object] = {
        "PreInvocation": [{"type": "command", "command": "python ../custom_inv.py", "timeout": 10}]
    }
    dotdir_pre = "python ../.harness/runtime/cli.py hook pre-invocation --agent antigravity"
    dotdir_post = "python ../.harness/runtime/cli.py hook post-invocation --agent antigravity"
    hooks_path = dotdir_target / ".agents" / "hooks.json"
    hooks = cast(dict[str, object], json.loads(hooks_path.read_text(encoding="utf-8")))
    hooks["harness-pre-invocation"] = {
        "PreInvocation": [{"type": "command", "command": dotdir_pre, "timeout": 30}]
    }
    hooks["harness-post-invocation"] = {
        "PostInvocation": [{"type": "command", "command": dotdir_post, "timeout": 30}]
    }
    hooks["custom-inv"] = custom_inv
    hooks_path.write_text(json.dumps(hooks, indent=2) + "\n", encoding="utf-8")

    assert init.main(["--target", str(dotdir_target)], source=REPO_ROOT, cwd=tmp_path) == 1
    assert (
        init.main(["--target", str(dotdir_target), "--force"], source=REPO_ROOT, cwd=tmp_path) == 0
    )

    upgraded_dotdir = cast(dict[str, object], json.loads(hooks_path.read_text(encoding="utf-8")))
    assert "harness-pre-invocation" not in upgraded_dotdir
    assert "harness-post-invocation" not in upgraded_dotdir
    assert upgraded_dotdir["custom-inv"] == custom_inv
    assert check_structure.check_all(dotdir_target) == []

    # Case B: legacy scripts/harness/ consumer upgraded with --force.
    legacy_target = tmp_path / "legacy"
    legacy_target.mkdir()
    (legacy_target / "scripts" / "harness").mkdir(parents=True)
    (legacy_target / "scripts" / "harness" / "cli.py").write_text("# legacy\n", encoding="utf-8")
    (legacy_target / "harness.toml").write_text('[project]\nname = "legacy"\n', encoding="utf-8")
    (legacy_target / "x.py").write_text("# third party\n", encoding="utf-8")
    legacy_hooks = template_doc()
    legacy_pre = "python ../scripts/harness/cli.py hook pre-invocation --agent antigravity"
    legacy_post = "python ../scripts/harness/cli.py hook post-invocation --agent antigravity"
    legacy_hooks["harness-pre-invocation"] = {
        "PreInvocation": [{"type": "command", "command": legacy_pre, "timeout": 30}]
    }
    legacy_hooks["harness-post-invocation"] = {
        "PostInvocation": [{"type": "command", "command": legacy_post, "timeout": 30}]
    }
    legacy_hooks["meu-grupo"] = THIRD_PARTY_GROUP
    legacy_hooks_path = legacy_target / ".agents" / "hooks.json"
    legacy_hooks_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_hooks_path.write_text(json.dumps(legacy_hooks, indent=2) + "\n", encoding="utf-8")

    assert (
        init.main(["--target", str(legacy_target), "--force"], source=REPO_ROOT, cwd=tmp_path) == 0
    )

    upgraded_legacy = cast(
        dict[str, object], json.loads(legacy_hooks_path.read_text(encoding="utf-8"))
    )
    assert "harness-pre-invocation" not in upgraded_legacy
    assert "harness-post-invocation" not in upgraded_legacy
    assert upgraded_legacy["meu-grupo"] == THIRD_PARTY_GROUP
    assert check_structure.check_all(legacy_target) == []


# --- Multi-provider dialect registry (unified-multi-provider, reqs 1.1-1.4) ---


def test_supported_providers_choices_and_semantic_tiers() -> None:
    assert dialect.SUPPORTED_PROVIDERS == ("antigravity", "claude", "codex")
    assert dialect.PROVIDER_CHOICES == ("antigravity", "claude", "codex", "all", "auto")
    assert dialect.SEMANTIC_TIERS == ("fast", "balanced", "frontier")
    assert config.SUPPORTED_PROVIDERS == ("antigravity", "claude", "codex")
    assert set(dialect.DIALECTS) >= {"antigravity", "claude", "codex"}


@pytest.mark.parametrize(
    ("provider", "skills_dir", "ext", "supports_ask"),
    [
        ("antigravity", ".agents/skills", ".md", True),
        ("claude", ".claude/skills", ".md", True),
        ("codex", ".agents/skills", ".toml", False),
    ],
)
def test_provider_capabilities_define_native_projections(
    provider: str, skills_dir: str, ext: str, supports_ask: bool
) -> None:
    adapter = dialect.get_dialect(provider)
    assert adapter.capabilities.skills_dir == skills_dir
    assert adapter.capabilities.agent_ext == ext
    assert adapter.capabilities.supports_pre_tool_ask is supports_ask


@pytest.mark.parametrize(
    ("name", "codex_model", "shell", "ag_policy"),
    [
        ("researcher", "gpt-6-luna", False, "off"),
        ("planner", None, False, "off"),
        ("implementer", "gpt-6.2-sol", True, "sandbox"),
        ("code-reviewer", None, True, "sandbox"),
        ("security-auditor", None, True, "sandbox"),
    ],
)
def test_manifest_compiles_agents_without_rewriting_neutral_prose(
    name: str, codex_model: str | None, shell: bool, ag_policy: str
) -> None:
    manifest = dialect.load_agent_manifest(REPO_ROOT / "harness" / "agents.toml")
    body = '# Instruções\n\nLeia a fonte e registre "citações" com referências.\n'
    ag = dialect.get_dialect("antigravity").compile_agent(name, body, manifest)
    cl = dialect.get_dialect("claude").compile_agent(name, body, manifest)
    cx = dialect.get_dialect("codex").compile_agent(name, body, manifest)
    ag_metadata = check_structure.parse_front_matter(ag)
    cl_metadata = check_structure.parse_front_matter(cl)
    assert ag_metadata is not None
    assert set(ag_metadata) <= dialect.ANTIGRAVITY_AGENT_FRONTMATTER_KEYS
    assert ag_metadata["commandExecutionPolicy"] == ag_policy
    assert cl_metadata is not None
    assert cl_metadata.get("omitClaudeMd") == ("true" if name == "researcher" else None)
    assert cl_metadata.get("isolation") == ("worktree" if name == "implementer" else None)
    assert "commandExecutionPolicy" not in cl_metadata
    data = tomllib.loads(cx)
    assert data["name"] == name
    assert data["description"] == manifest[name].description
    assert data["developer_instructions"] == body.strip()
    assert data.get("model") == codex_model
    assert data["features"] == {"shell_tool": shell, "request_permissions_tool": False}
    assert ag.endswith(body)
    assert cl.endswith(body)


def test_codex_hooks_preserve_third_party_metadata_and_identify_managed_handlers() -> None:
    adapter = dialect.get_dialect("codex")
    document = adapter.load(
        b'{"description":"local","hooks":{"PreToolUse":[{"hooks":['
        b'{"type":"command","command":"kuara hook pre --agent codex"},'
        b'{"type":"command","command":"python local_checks.py"}]}]}}'
    )
    entries, errors = adapter.walk(document)
    assert errors == []
    assert [entry.owner for entry in entries] == ["kit", "third"]
    assert adapter.insert_kit(adapter.strip_kit(document), document) == document


def test_get_dialect_returns_adapters_and_rejects_unknown() -> None:
    ag = dialect.get_dialect("antigravity")
    cl = dialect.get_dialect("claude")

    assert isinstance(ag, dialect.AntigravityDialect)
    assert isinstance(cl, dialect.ClaudeDialect)
    assert ag.name == "antigravity"
    assert ag.hooks_rel == ".agents/hooks.json"
    assert ag.agent_dir == ".agents"
    assert ag.guidance_file == "AGENTS.md"
    assert ag.hooks_template == "hooks.antigravity.json"
    assert ag.quotes_rule_applies_to_third_party is True
    assert cl.name == "claude"
    assert cl.hooks_rel == ".claude/settings.json"
    assert cl.agent_dir == ".claude"
    assert cl.guidance_file == "CLAUDE.md"
    assert cl.hooks_template == "settings.claude.json"
    assert cl.quotes_rule_applies_to_third_party is False

    with pytest.raises(ValueError, match="unsupported provider `unknown`"):
        dialect.get_dialect("unknown")


def test_register_dialect_extends_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dialect, "DIALECTS", dict(dialect.DIALECTS))

    class _CustomDialect(dialect.AntigravityDialect):
        @property
        def name(self) -> str:
            return "cursor"

        @property
        def hooks_rel(self) -> str:
            return ".cursor/hooks.json"

        @property
        def agent_dir(self) -> str:
            return ".cursor"

    custom = _CustomDialect()
    dialect.register_dialect(custom)

    assert dialect.get_dialect("cursor") is custom


def test_detect_providers_and_active_hooks_rels(tmp_path: Path) -> None:
    assert dialect.detect_providers(tmp_path) == ("antigravity",)
    assert dialect.active_hooks_rels(tmp_path) == (".agents/hooks.json",)

    claude_only = tmp_path / "claude-only"
    (claude_only / ".claude").mkdir(parents=True)
    assert dialect.detect_providers(claude_only) == ("claude",)
    assert dialect.active_hooks_rels(claude_only) == (".claude/settings.json",)

    mixed = tmp_path / "mixed"
    (mixed / ".agents").mkdir(parents=True)
    (mixed / ".claude" / "settings.json").parent.mkdir(parents=True)
    (mixed / ".claude" / "settings.json").write_text('{"hooks": {}}\n', encoding="utf-8")
    assert dialect.detect_providers(mixed) == ("antigravity", "claude")
    assert dialect.active_hooks_rels(mixed) == (".agents/hooks.json", ".claude/settings.json")

    assert dialect.detect_providers(mixed, configured=("claude",)) == ("claude",)
    assert dialect.active_hooks_rels(mixed, configured=("claude",)) == (".claude/settings.json",)

    with pytest.raises(ValueError, match="unsupported provider `bogus`"):
        dialect.detect_providers(mixed, configured=("bogus",))


def test_tier_models_and_subagent_specs_for_both_providers() -> None:
    ag = dialect.get_dialect("antigravity")
    cl = dialect.get_dialect("claude")

    assert dict(ag.tier_models) == {
        "fast": "flash",
        "balanced": "Gemini Helium (High)",
        "frontier": "inherit",
    }
    assert dict(cl.tier_models) == {
        "fast": "haiku",
        "balanced": "sonnet",
        "frontier": "inherit",
    }

    expected_ag_models = {
        "researcher": "flash",
        "planner": "inherit",
        "implementer": "Gemini Helium (High)",
        "code-reviewer": "inherit",
        "security-auditor": "inherit",
    }
    expected_cl_models = {
        "researcher": "haiku",
        "planner": "inherit",
        "implementer": "sonnet",
        "code-reviewer": "inherit",
        "security-auditor": "inherit",
    }
    assert dict(ag.subagent_models) == expected_ag_models
    assert dict(cl.subagent_models) == expected_cl_models
    assert dict(ag.subagent_tools) == {
        "researcher": ("read_file",),
        "planner": ("read_file", "search_web"),
        "implementer": ("read_file", "edit_file", "write_file", "run_command", "manage_task"),
        "code-reviewer": ("read_file", "run_command", "manage_task"),
        "security-auditor": ("read_file", "run_command", "manage_task"),
    }
    assert dict(cl.subagent_tools) == {
        "researcher": ("Read", "Grep", "Glob"),
        "planner": ("Read", "Grep", "Glob", "WebSearch", "WebFetch"),
        "implementer": ("Read", "Grep", "Glob", "Edit", "MultiEdit", "Write", "Bash"),
        "code-reviewer": ("Read", "Grep", "Glob", "Bash"),
        "security-auditor": ("Read", "Grep", "Glob", "Bash"),
    }


def test_claude_dialect_hooks_lifecycle_legacy_and_disable_all() -> None:
    cl = dialect.get_dialect("claude")
    assert "PreToolUse" in cl.rendered_events
    assert "PostToolUse" in cl.rendered_events
    assert "SessionStart" in cl.rendered_events
    assert "Stop" in cl.rendered_events
    assert "SubagentStop" in cl.known_events

    raw_doc: dict[str, object] = {
        "disableAllHooks": True,
        "permissions": {"allow": ["Bash(uv run pytest:*)"]},
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": ("python scripts/harness/cli.py hook pre --agent claude"),
                            "timeout": 30,
                        },
                        {
                            "type": "command",
                            "command": ('python "${CLAUDE_PROJECT_DIR}/.claude/hooks/custom.py"'),
                            "timeout": 10,
                        },
                    ],
                }
            ]
        },
    }
    loaded = cl.load(json.dumps(raw_doc).encode("utf-8"))
    top_errors = cl.top_level_errors(loaded)
    assert any("disableAllHooks" in err for err in top_errors)
    assert len(cl.kit_items(loaded)) == 1

    rendered: dict[str, object] = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": (
                                'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" '
                                "hook pre --agent claude"
                            ),
                            "timeout": 30,
                        }
                    ],
                }
            ]
        }
    }
    merged = cl.insert_kit(cl.strip_kit(loaded), rendered)
    entries, walk_errors = cl.walk(merged)
    assert walk_errors == []
    assert merged["permissions"] == {"allow": ["Bash(uv run pytest:*)"]}
    assert [e.owner for e in entries] == ["kit", "third"]
    assert entries[0].commands == (
        'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" hook pre --agent claude',
    )
    assert cl.third_party_errors(entries[1]) == []

    bad_third = dialect.HookEntry(
        event="Stop",
        label=".claude/settings.json hooks.Stop[0].hooks[0]",
        raw={"type": "invalid"},
        owner="third",
        matcher=None,
        commands=(),
    )
    assert cl.third_party_errors(bad_third)


def test_claude_dialect_pack_hooks_append_agent_flag_for_research_guard() -> None:
    cl = dialect.get_dialect("claude")
    packs = [
        config.load_policy(REPO_ROOT, "research"),
        config.load_pack(REPO_ROOT, "terraform"),
    ]
    doc: dict[str, object] = {}
    cl.add_pack_hooks(doc, packs, layout=config.DOTDIR_LAYOUT)
    entries, errors = cl.walk(doc)

    assert errors == []
    cmds = [entry.commands[0] for entry in entries]
    assert cmds == [
        'python "${CLAUDE_PROJECT_DIR}/.harness/policies/research/scripts/research_guard.py"'
        " --agent claude",
        'python "${CLAUDE_PROJECT_DIR}/.harness/packs/terraform/scripts/terraform_guard.py"',
    ]
    assert all(entry.owner == "kit" for entry in entries)


@pytest.mark.parametrize(
    "bad_target",
    ["/etc/passwd", "~/secret.md", "../../secret.md", "C:/Windows/win.ini"],
    ids=["abs-posix", "home", "parent-traversal", "drive-letter"],
)
def test_claude_dialect_guidance_set_rejects_escape(tmp_path: Path, bad_target: str) -> None:
    cl = dialect.get_dialect("claude")
    guidance = tmp_path / "CLAUDE.md"
    guidance.write_text(f"@AGENTS.md\n@{bad_target}\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")

    paths, errors = cl.guidance_set(guidance, tmp_path)

    assert paths == [guidance, tmp_path / "AGENTS.md"]
    assert errors == [f"CLAUDE.md: import `{bad_target}` escapes the repository root"]


def test_claude_dialect_guidance_set_rejects_symlink_and_junction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cl = dialect.get_dialect("claude")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "extra.md").write_text("# Extra\n", encoding="utf-8")
    guidance = tmp_path / "CLAUDE.md"
    guidance.write_text("@docs/extra.md\n", encoding="utf-8")

    def fake_is_link(candidate: Path) -> bool:
        return candidate.name == "extra.md"

    def no_link(candidate: Path) -> bool:
        del candidate
        return False

    outside = tmp_path.parent / "outside" / "extra.md"

    def fake_real_path(candidate: Path) -> Path:
        return outside if candidate.name == "extra.md" else candidate.resolve()

    monkeypatch.setattr(dialect, "_is_link", fake_is_link)
    paths, errors = cl.guidance_set(guidance, tmp_path)
    assert paths == [guidance]
    assert errors == ["CLAUDE.md: import `docs/extra.md` is a symbolic link"]

    monkeypatch.setattr(dialect, "_is_link", no_link)
    monkeypatch.setattr(dialect, "_real_path", fake_real_path)
    paths, errors = cl.guidance_set(guidance, tmp_path)
    assert paths == [guidance]
    assert errors == ["CLAUDE.md: import `docs/extra.md` escapes the repository root"]


def test_claude_dialect_guidance_set_is_one_level_only(tmp_path: Path) -> None:
    cl = dialect.get_dialect("claude")
    (tmp_path / "AGENTS.md").write_text("@docs/nested.md\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "nested.md").write_text("# Nested\n", encoding="utf-8")
    guidance = tmp_path / "CLAUDE.md"
    guidance.write_text("@AGENTS.md\n\n```md\n@missing.md\n```\n", encoding="utf-8")

    paths, errors = cl.guidance_set(guidance, tmp_path)

    assert errors == []
    assert paths == [guidance, tmp_path / "AGENTS.md"]


def test_transform_rule_agent_and_skill_markdown() -> None:
    ag = dialect.get_dialect("antigravity")
    cl = dialect.get_dialect("claude")

    always_on = (
        "---\ntrigger: always_on\n---\n\n# Security\n\n"
        "See `.agents/rules/tech.md` and `.agents/rules/security.md`.\n"
    )
    assert ag.transform_rule(always_on, ".agents/rules/security.md") == always_on
    cl_always = cl.transform_rule(always_on, ".claude/rules/core/security.md")
    assert not cl_always.startswith("---")
    assert "trigger:" not in cl_always
    assert ".claude/rules/project/tech.md" in cl_always
    assert ".claude/rules/core/security.md" in cl_always

    glob_rule = '---\ntrigger: glob\nglobs: "**/*.py, pyproject.toml"\n---\n\n# Python\n'
    cl_glob = cl.transform_rule(glob_rule, ".claude/rules/packs/python.md")
    assert cl_glob.startswith('---\npaths:\n  - "**/*.py"\n  - "pyproject.toml"\n---\n')
    assert "trigger:" not in cl_glob
    assert "globs:" not in cl_glob

    anti_patterns = "---\ntrigger: model_decision\n---\n\n# Anti-patterns\n"
    cl_ap = cl.transform_rule(anti_patterns, ".claude/rules/project/anti-patterns.md")
    assert cl_ap.startswith('---\npaths:\n  - ".claude/rules/project/anti-patterns.md"\n---\n')

    agent_src = (
        '---\nname: researcher\ndescription: "Read-only mapper."\n'
        "subagent: true\nmainAgent: false\nmodel: flash\ntools: [read_file]\n---\n\n"
        "Report via `send_message` using `read_file` and `.agents/rules/product.md`.\n"
    )
    assert ag.transform_agent("researcher", agent_src) == agent_src
    cl_agent = cl.transform_agent("researcher", agent_src)
    assert "model: haiku" in cl_agent
    assert "tools: Read, Grep, Glob" in cl_agent
    assert "subagent:" not in cl_agent
    assert "mainAgent:" not in cl_agent
    assert "send_message" not in cl_agent
    assert ".claude/rules/project/product.md" in cl_agent

    skill_src = "Check `.agents/hooks.json` and `.agents/rules/tech.md` alongside `AGENTS.md`.\n"
    assert ag.transform_skill_markdown(skill_src, ".agents/skills/s/SKILL.md") == skill_src
    cl_skill = cl.transform_skill_markdown(skill_src, ".claude/skills/s/SKILL.md")
    assert ".claude/settings.json" in cl_skill
    assert ".claude/rules/project/tech.md" in cl_skill
    assert "AGENTS.md" in cl_skill


def test_claude_dialect_adapts_real_agents_md_research_policy_and_subagents_cleanly() -> None:
    cl = dialect.get_dialect("claude")

    agents_template = (REPO_ROOT / "harness" / "templates" / "AGENTS.md").read_text(
        encoding="utf-8"
    )
    cl_agents = cl.transform_skill_markdown(agents_template, "AGENTS.md")
    assert "`.harness/project/`" in cl_agents
    assert "`@AGENTS.md`" in cl_agents
    assert "`fast`" in cl_agents
    assert "`balanced`" in cl_agents
    assert "CWD = .claude/" not in cl_agents
    assert "Gemini Helium" not in cl_agents
    assert "`flash`" not in cl_agents

    research_policy = (
        REPO_ROOT / "harness" / "policies" / "research" / "rules" / "research-policy.md"
    ).read_text(encoding="utf-8")
    cl_policy = cl.transform_rule(research_policy, ".claude/rules/policies/research-policy.md")
    assert "`Bash` e `Bash`" not in cl_policy
    assert "`Bash`" in cl_policy

    for agent_name in cl.subagent_models:
        raw_agent = (REPO_ROOT / "plugin" / "agents" / f"{agent_name}.md").read_text(
            encoding="utf-8"
        )
        cl_agent = cl.transform_agent(agent_name, raw_agent)
        for bad_fragment in (
            "send_message",
            "saída direta",
            "ao coordenador diretamente ao coordenador",
            "## Entrega diretamente",
            "Recipient",
            "conversationId",
            "inherit` (`pro`)",
            "`inherit` / `pro`",
            "`haiku` / `haiku`",
            'Model="haiku"',
            "global do Antigravity",
        ):
            assert bad_fragment not in cl_agent, (
                f"Claude agent `{agent_name}` still contains `{bad_fragment}`"
            )


# --- Claude Code dialect invariants (migrated from test_claude_dialect.py, ADR-0075) ---

CLAUDE_KIT_PRE = 'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" hook pre --agent claude'
CLAUDE_SOURCE_KIT_PRE = (
    'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" hook pre --agent claude'
)
CLAUDE_LEGACY_PRE = "python scripts/harness/cli.py hook pre --agent claude"
CLAUDE_KIT_EVENTS = ("pre", "post", "session-start", "stop", "pre-compact", "instructions-loaded")
CLAUDE_RESEARCH_GUARD = (
    'python "${CLAUDE_PROJECT_DIR}/.harness/policies/research/scripts/research_guard.py"'
    " --agent claude"
)
CLAUDE_TERRAFORM_GUARD = (
    'python "${CLAUDE_PROJECT_DIR}/.harness/packs/terraform/scripts/terraform_guard.py"'
)
CLAUDE_LEGACY_RESEARCH_GUARD = "python harness/packs/research-guard/scripts/research_guard.py"
CLAUDE_POLICY_LEGACY_RESEARCH_GUARD = "python harness/policies/research/scripts/research_guard.py"
CLAUDE_LEGACY_DOTDIR_RESEARCH_GUARD = (
    'python "${CLAUDE_PROJECT_DIR}/.harness/packs/research-guard/scripts/research_guard.py"'
)
CLAUDE_POLICY_LEGACY_DOTDIR_RESEARCH_GUARD = (
    'python "${CLAUDE_PROJECT_DIR}/.harness/policies/research/scripts/research_guard.py"'
)
CLAUDE_LEGACY_TERRAFORM_GUARD = "python harness/packs/terraform/scripts/terraform_guard.py"
CLAUDE_THIRD_PARTY_HANDLER: dict[str, object] = {
    "type": "command",
    "command": 'python "${CLAUDE_PROJECT_DIR}/.claude/hooks/meu_hook.py" pre',
    "timeout": 10,
}
CLAUDE_BASH_GROUP: dict[str, object] = {"matcher": "Bash", "hooks": [CLAUDE_THIRD_PARTY_HANDLER]}
CLAUDE_PROMPT_GROUPS: list[dict[str, object]] = [
    {"hooks": [{"type": "prompt", "prompt": "Resuma o pedido."}]}
]
CLAUDE_SCHEMA = "https://json.schemastore.org/claude-code-settings.json"
CLAUDE_PERMISSIONS: dict[str, object] = {"allow": ["Bash(uv run pytest:*)"], "deny": ["WebFetch"]}
CLAUDE_ENV: dict[str, object] = {"HARNESS_DEMO": "1"}
CLAUDE_UNKNOWN_TOP_LEVEL: dict[str, object] = {"owner": "time-dados", "notes": ["a", "b"]}
# https://code.claude.com/docs/en/hooks, consulted 2026-11-18 (33 events).
CLAUDE_DOCUMENTED_EVENTS = frozenset(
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


def _claude_template_doc() -> dict[str, object]:
    return cast(dict[str, object], json.loads(CLAUDE_TEMPLATE.read_text(encoding="utf-8")))


def _claude_canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def _claude_sorted_kit_items(cl: dialect.DialectAdapter, doc: dict[str, object]) -> list[bytes]:
    return sorted(_claude_canonical(item) for item in cl.kit_items(doc))


def _claude_merge(
    cl: dialect.DialectAdapter, existing: dict[str, object], rendered: dict[str, object]
) -> dict[str, object]:
    return cl.insert_kit(cl.strip_kit(existing), copy.deepcopy(rendered))


def _claude_at(*keys: str) -> Callable[[dict[str, object]], object]:
    def extract(doc: dict[str, object]) -> object:
        current = doc
        for key in keys[:-1]:
            current = cast(dict[str, object], current[key])
        return current[keys[-1]]

    return extract


def _claude_groups_with_matcher(event: str, matcher: str) -> Callable[[dict[str, object]], object]:
    def extract(doc: dict[str, object]) -> object:
        hooks = cast(dict[str, object], doc["hooks"])
        groups = cast(list[dict[str, object]], hooks[event])
        return [group for group in groups if group.get("matcher") == matcher]

    return extract


def _claude_hook_commands(doc: dict[str, object]) -> list[str]:
    hooks = cast(dict[str, object], doc["hooks"])
    return [
        str(handler["command"])
        for raw_groups in hooks.values()
        for group in cast(list[dict[str, object]], raw_groups)
        for handler in cast(list[dict[str, object]], group["hooks"])
    ]


@pytest.mark.parametrize(
    ("existing", "extract", "expected"),
    [
        pytest.param({"$schema": CLAUDE_SCHEMA}, _claude_at("$schema"), CLAUDE_SCHEMA, id="schema"),
        pytest.param(
            {"permissions": CLAUDE_PERMISSIONS},
            _claude_at("permissions"),
            CLAUDE_PERMISSIONS,
            id="permissions",
        ),
        pytest.param({"env": CLAUDE_ENV}, _claude_at("env"), CLAUDE_ENV, id="env"),
        pytest.param(
            {"x-meta": CLAUDE_UNKNOWN_TOP_LEVEL},
            _claude_at("x-meta"),
            CLAUDE_UNKNOWN_TOP_LEVEL,
            id="unknown-top-level-key",
        ),
        pytest.param(
            {"hooks": {"PreToolUse": [CLAUDE_BASH_GROUP]}},
            _claude_groups_with_matcher("PreToolUse", "Bash"),
            [CLAUDE_BASH_GROUP],
            id="third-party-handler-in-kit-event",
        ),
        pytest.param(
            {"hooks": {"UserPromptSubmit": CLAUDE_PROMPT_GROUPS}},
            _claude_at("hooks", "UserPromptSubmit"),
            CLAUDE_PROMPT_GROUPS,
            id="third-party-handler-in-non-rendered-event",
        ),
    ],
)
def test_claude_merge_preserves_top_level_keys(
    existing: dict[str, object],
    extract: Callable[[dict[str, object]], object],
    expected: object,
) -> None:
    cl = dialect.get_dialect("claude")
    rendered = _claude_template_doc()
    loaded = cl.load(json.dumps(existing).encode("utf-8"))

    merged = _claude_merge(cl, loaded, rendered)

    assert extract(merged) == expected
    assert _claude_sorted_kit_items(cl, merged) == _claude_sorted_kit_items(cl, rendered)


def test_claude_merge_keeps_third_party_handler_in_kit_matcher_group() -> None:
    cl = dialect.get_dialect("claude")
    rendered = _claude_template_doc()
    existing = copy.deepcopy(rendered)
    hooks = cast(dict[str, object], existing["hooks"])
    pre_groups = cast(list[dict[str, object]], hooks["PreToolUse"])
    kit_group = pre_groups[0]
    kit_handlers = cast(list[dict[str, object]], kit_group["hooks"])
    kit_handlers[0]["timeout"] = 5  # diverged kit handler: the merge replaces it
    kit_handlers.append(CLAUDE_THIRD_PARTY_HANDLER)

    merged = _claude_merge(cl, existing, rendered)

    rendered_hooks = cast(dict[str, object], rendered["hooks"])
    rendered_pre = cast(list[dict[str, object]], rendered_hooks["PreToolUse"])
    rendered_kit_handler = cast(list[dict[str, object]], rendered_pre[0]["hooks"])[0]
    merged_hooks = cast(dict[str, object], merged["hooks"])
    assert merged_hooks["PreToolUse"] == [
        {
            "matcher": "",
            "hooks": [rendered_kit_handler, CLAUDE_THIRD_PARTY_HANDLER],
        }
    ]


def test_claude_known_events_and_handler_types_match_documented_list() -> None:
    rendered = _claude_template_doc()
    rendered_hooks = cast(dict[str, object], rendered["hooks"])

    assert set(dialect.CLAUDE_KNOWN_EVENTS) == CLAUDE_DOCUMENTED_EVENTS
    assert dialect.CLAUDE_RENDERED_EVENTS == CLAUDE_SIX_EVENTS
    assert list(dialect.CLAUDE_RENDERED_EVENTS) == list(rendered_hooks)
    assert set(dialect.CLAUDE_RENDERED_EVENTS) <= set(dialect.CLAUDE_KNOWN_EVENTS)
    assert set(dialect.CLAUDE_HANDLER_TYPES) == {"command", "http", "mcp_tool", "prompt", "agent"}


@pytest.mark.parametrize(
    "data",
    [b'{"hooks": []}\n', b'{"hooks": "PreToolUse"}\n', b'{"hooks": null}\n'],
    ids=["list", "string", "null"],
)
def test_claude_load_rejects_non_object_hooks(data: bytes) -> None:
    cl = dialect.get_dialect("claude")
    with pytest.raises(dialect.HooksFileError) as excinfo:
        cl.load(data)

    message = str(excinfo.value)
    assert message.startswith(".claude/settings.json")
    assert "hooks" in message


@pytest.mark.parametrize(
    ("data", "key"),
    [
        (b'{"hooks": {"Stop": []}, "hooks": {}}', "hooks"),
        (b'{"hooks": {"Stop": [{"hooks": [{"type": "command", "type": "http"}]}]}}', "type"),
    ],
    ids=["top-level", "nested"],
)
def test_claude_load_rejects_duplicate_keys(data: bytes, key: str) -> None:
    cl = dialect.get_dialect("claude")
    with pytest.raises(dialect.HooksFileError) as excinfo:
        cl.load(data)

    assert str(excinfo.value) == f".claude/settings.json: duplicate key `{key}`"


@pytest.mark.parametrize(
    ("command", "owned"),
    [
        pytest.param(CLAUDE_KIT_PRE, 1, id="template-command"),
        pytest.param(CLAUDE_SOURCE_KIT_PRE, 1, id="legacy-source-project-dir-command"),
        pytest.param(CLAUDE_LEGACY_PRE, 1, id="legacy-relative-command"),
        pytest.param(f"  {CLAUDE_KIT_PRE}  ", 1, id="surrounding-spaces"),
        pytest.param(CLAUDE_RESEARCH_GUARD, 1, id="supported-pack-command"),
        pytest.param(CLAUDE_TERRAFORM_GUARD, 1, id="supported-terraform-pack-command"),
        pytest.param(CLAUDE_LEGACY_RESEARCH_GUARD, 1, id="legacy-pack-command"),
        pytest.param(CLAUDE_LEGACY_DOTDIR_RESEARCH_GUARD, 1, id="legacy-dotdir-pack-command"),
        pytest.param(CLAUDE_LEGACY_TERRAFORM_GUARD, 1, id="legacy-terraform-pack-command"),
        pytest.param('python "scripts/harness/cli.py" hook pre --agent claude', 0, id="quoted"),
        pytest.param(
            'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py hook pre --agent claude"',
            0,
            id="quotes-around-whole-command",
        ),
        pytest.param(
            "python ${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py hook pre --agent claude",
            0,
            id="project-dir",
        ),
        pytest.param(f"{CLAUDE_KIT_PRE} --verbose", 0, id="extra-argument"),
        pytest.param("\xa0" + CLAUDE_KIT_PRE, 0, id="nbsp-leading"),
        pytest.param("\x0b" + CLAUDE_KIT_PRE, 0, id="vertical-tab-leading"),
        pytest.param(CLAUDE_KIT_PRE + "\r", 0, id="carriage-return-trailing"),
        pytest.param(CLAUDE_KIT_PRE.replace("python ", "python\xa0", 1), 0, id="nbsp-after-python"),
        pytest.param(CLAUDE_KIT_PRE.replace("python ", "python\r", 1), 0, id="cr-after-python"),
        pytest.param(
            CLAUDE_KIT_PRE.replace("python ", "python\n", 1), 0, id="newline-after-python"
        ),
        pytest.param(CLAUDE_KIT_PRE.replace("python ", "python\t", 1), 0, id="tab-after-python"),
        pytest.param(CLAUDE_KIT_PRE.replace(" hook", "\nhook", 1), 0, id="newline-before-hook"),
        pytest.param(
            CLAUDE_LEGACY_PRE.replace("python ", "python\x1f", 1), 0, id="legacy-unit-separator"
        ),
        pytest.param(CLAUDE_LEGACY_PRE.replace("python ", "python\xa0", 1), 0, id="legacy-nbsp"),
    ],
)
def test_claude_kit_items_by_exact_command(command: str, owned: int) -> None:
    cl = dialect.get_dialect("claude")
    handler: dict[str, object] = {"type": "command", "command": command, "timeout": 30}
    doc: dict[str, object] = {"hooks": {"PreToolUse": [{"matcher": "", "hooks": [handler]}]}}

    items = cl.kit_items(doc)

    assert items == [{"event": "PreToolUse", "matcher": "", "handler": handler}] * owned


def test_claude_kit_commands_are_template_and_pack_commands() -> None:
    cl = dialect.get_dialect("claude")
    dotdir_rendered = cl.rewrite_doc_for_layout(
        copy.deepcopy(_claude_template_doc()), config.DOTDIR_LAYOUT
    )
    thin_rendered = cl.rewrite_doc_for_thin_repo(copy.deepcopy(_claude_template_doc()))
    template_commands = set(_claude_hook_commands(dotdir_rendered)) | set(
        _claude_hook_commands(thin_rendered)
    )

    assert set(dialect.CLAUDE_KIT_COMMANDS) == template_commands | {
        CLAUDE_RESEARCH_GUARD,
        CLAUDE_TERRAFORM_GUARD,
    }


def test_claude_rendered_template_has_only_the_four_project_dir_commands() -> None:
    template_commands = _claude_hook_commands(_claude_template_doc())

    assert sorted(template_commands) == sorted(
        f'python "${{CLAUDE_PROJECT_DIR}}/scripts/harness/cli.py" hook {event} --agent claude'
        for event in CLAUDE_KIT_EVENTS
    )
    assert set(template_commands) <= set(dialect.LEGACY_KIT_COMMANDS)


def test_claude_legacy_commands_are_disjoint_from_kit_commands() -> None:
    expected_legacy = (
        {
            f"python scripts/harness/cli.py hook {event} --agent claude"
            for event in CLAUDE_KIT_EVENTS
        }
        | {
            f'python "${{CLAUDE_PROJECT_DIR}}/scripts/harness/cli.py" hook {event} --agent claude'
            for event in CLAUDE_KIT_EVENTS
        }
        | {
            CLAUDE_LEGACY_RESEARCH_GUARD,
            CLAUDE_POLICY_LEGACY_RESEARCH_GUARD,
            CLAUDE_LEGACY_TERRAFORM_GUARD,
            CLAUDE_LEGACY_DOTDIR_RESEARCH_GUARD,
            CLAUDE_POLICY_LEGACY_DOTDIR_RESEARCH_GUARD,
        }
    )
    assert set(dialect.LEGACY_KIT_COMMANDS) == expected_legacy
    assert not set(dialect.LEGACY_KIT_COMMANDS) & set(dialect.CLAUDE_KIT_COMMANDS)


def test_claude_pack_hook_commands_match_pack_manifests() -> None:
    cl = dialect.get_dialect("claude")
    packs_with_hooks = {
        name for name in config.SUPPORTED_PACKS if config.load_pack(REPO_ROOT, name).hooks
    } | {name for name in config.POLICY_NAMES if config.load_policy(REPO_ROOT, name).hooks}

    assert set(dialect.PACK_HOOK_COMMANDS) == packs_with_hooks
    assert dialect.PACK_HOOK_COMMANDS["research"] == tuple(
        f"{cl.rewrite_command_for_layout(hook.command, config.DOTDIR_LAYOUT)} --agent claude"
        for hook in config.load_policy(REPO_ROOT, "research").hooks
    )
    assert dialect.PACK_HOOK_COMMANDS["terraform"] == tuple(
        cl.rewrite_command_for_layout(hook.command, config.DOTDIR_LAYOUT)
        for hook in config.load_pack(REPO_ROOT, "terraform").hooks
    )


def test_claude_hooks_dotdir_anchored_in_project_dir() -> None:
    cl = dialect.get_dialect("claude")
    dotdir_doc = cl.rewrite_doc_for_layout(
        copy.deepcopy(_claude_template_doc()), config.DOTDIR_LAYOUT
    )
    hooks = cast(dict[str, object], dotdir_doc["hooks"])
    commands_by_event = {
        event: [
            str(handler["command"])
            for group in cast(list[dict[str, object]], groups)
            for handler in cast(list[dict[str, object]], group["hooks"])
        ]
        for event, groups in hooks.items()
    }

    assert set(commands_by_event) == set(CLAUDE_SIX_EVENTS)
    for event, cli_event in dialect.CLAUDE_RENDERED_EVENTS.items():
        assert commands_by_event[event] == [
            f'python "${{CLAUDE_PROJECT_DIR}}/.harness/runtime/cli.py" hook '
            f"{cli_event} --agent claude"
        ]


def test_claude_legacy_kit_commands_strip_and_merge_across_four_events() -> None:
    cl = dialect.get_dialect("claude")
    old_doc: dict[str, object] = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {"type": "command", "command": CLAUDE_LEGACY_PRE, "timeout": 30},
                        {
                            "type": "command",
                            "command": CLAUDE_LEGACY_RESEARCH_GUARD,
                            "timeout": 30,
                        },
                    ],
                },
                CLAUDE_BASH_GROUP,
            ],
            "PostToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": (
                                'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" '
                                "hook post --agent claude"
                            ),
                            "timeout": 60,
                        }
                    ],
                }
            ],
            "SessionStart": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": (
                                "python scripts/harness/cli.py hook session-start --agent claude"
                            ),
                            "timeout": 30,
                        }
                    ]
                }
            ],
            "Stop": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": (
                                'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" '
                                "hook stop --agent claude"
                            ),
                            "timeout": 300,
                        }
                    ]
                }
            ],
        }
    }
    rendered = cl.rewrite_doc_for_layout(
        copy.deepcopy(_claude_template_doc()), config.DOTDIR_LAYOUT
    )

    items = cl.kit_items(old_doc)
    assert len(items) == 5
    merged = cl.insert_kit(cl.strip_kit(old_doc), rendered)
    merged_cmds = _claude_hook_commands(merged)
    assert str(CLAUDE_THIRD_PARTY_HANDLER["command"]) in merged_cmds
    assert CLAUDE_LEGACY_PRE not in merged_cmds
    assert CLAUDE_LEGACY_RESEARCH_GUARD not in merged_cmds
    assert (
        'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" hook post --agent claude'
        not in merged_cmds
    )
    assert (
        'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" hook stop --agent claude'
        not in merged_cmds
    )
    assert "python scripts/harness/cli.py hook session-start --agent claude" not in merged_cmds
    assert CLAUDE_KIT_PRE in merged_cmds


def test_claude_dialect_guidance_set_missing_file_fails(tmp_path: Path) -> None:
    cl = dialect.get_dialect("claude")
    guidance = tmp_path / "CLAUDE.md"
    guidance.write_text("@docs/ausente.md\n", encoding="utf-8", newline="\n")

    paths, errors = cl.guidance_set(guidance, tmp_path)

    assert errors == ["CLAUDE.md: import `docs/ausente.md` does not exist"]
    assert paths == [guidance]


@pytest.mark.parametrize("link_name", ["docs", "contrato.md"], ids=["through-dir", "target"])
def test_claude_dialect_guidance_set_rejects_symlink_in_dir_and_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, link_name: str
) -> None:
    cl = dialect.get_dialect("claude")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "contrato.md").write_text("# Contrato\n", encoding="utf-8")
    guidance = tmp_path / "CLAUDE.md"
    guidance.write_text("@docs/contrato.md\n", encoding="utf-8", newline="\n")

    def fake_is_link(candidate: Path) -> bool:
        return candidate.name == link_name

    monkeypatch.setattr(dialect, "_is_link", fake_is_link)

    paths, errors = cl.guidance_set(guidance, tmp_path)

    assert errors == ["CLAUDE.md: import `docs/contrato.md` is a symbolic link"]
    assert paths == [guidance]


@pytest.mark.parametrize("fence", ["```", "~~~"], ids=["backticks", "tildes"])
def test_claude_dialect_guidance_set_ignores_at_line_in_fences(tmp_path: Path, fence: str) -> None:
    cl = dialect.get_dialect("claude")
    (tmp_path / "AGENTS.md").write_text("# AGENTS.md\n", encoding="utf-8")
    guidance = tmp_path / "CLAUDE.md"
    guidance.write_text(
        f"@AGENTS.md\n\n{fence}text\n@x.md\n{fence}\n", encoding="utf-8", newline="\n"
    )

    paths, errors = cl.guidance_set(guidance, tmp_path)

    assert errors == []
    assert paths == [guidance, tmp_path / "AGENTS.md"]


# --- Declarative translation tables (ARCH-02) ---


def test_claude_translation_tables_are_immutable_and_declarative(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rule_cls = dialect._TranslationRule  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal rule type
    assert is_dataclass(rule_cls)
    sample_rule = rule_cls("a", "b")
    attr_name = "pattern"
    with pytest.raises(FrozenInstanceError):
        setattr(sample_rule, attr_name, "c")

    tables = {
        "_CLAUDE_PATH_RULES": dialect._CLAUDE_PATH_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
        "_CLAUDE_TOOL_POST_RULES": dialect._CLAUDE_TOOL_POST_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
        "_CLAUDE_IMPLEMENTER_MODEL_RULES": dialect._CLAUDE_IMPLEMENTER_MODEL_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
        "_CLAUDE_COMMON_MODEL_RULES": dialect._CLAUDE_COMMON_MODEL_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
        "_CLAUDE_SEND_MESSAGE_RULES": dialect._CLAUDE_SEND_MESSAGE_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
        "_CLAUDE_AGENTS_MD_RULES": dialect._CLAUDE_AGENTS_MD_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
    }
    for table_name, table in tables.items():
        assert isinstance(table, tuple), f"{table_name} must be a tuple"
        assert len(table) > 0, f"{table_name} must be non-empty"
        assert all(isinstance(rule, rule_cls) for rule in table), (
            f"{table_name} must contain only _TranslationRule items"
        )

    tool_map = dialect._CLAUDE_TOOL_MAP  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal map
    assert isinstance(tool_map, MappingProxyType)
    assert len(tool_map) > 0

    seen_tables: list[tuple[object, ...]] = []
    original_apply = dialect._apply_translation_rules  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal helper

    def spy_apply(
        text: str,
        rules: tuple[dialect._TranslationRule, ...],  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal rule type
    ) -> str:
        seen_tables.append(rules)
        return original_apply(text, rules)

    monkeypatch.setattr(dialect, "_apply_translation_rules", spy_apply)
    cl = dialect.get_dialect("claude")

    assert (
        dialect._adapt_claude_paths(".agents/hooks.json")  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal adapter
        == ".claude/settings.json"
    )
    assert (
        dialect._adapt_claude_tools("`read_file`")  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal adapter
        == "`Read`"
    )
    cl.transform_agent(
        "implementer",
        '---\nname: implementer\ndescription: "Impl"\n---\n\n'
        'Model="Gemini Helium (High)" via `send_message` using `read_file`.\n',
    )
    cl.transform_skill_markdown(
        "`researcher` em `flash` e ao `implementer` em `Gemini Helium (High)`\n",
        "AGENTS.md",
    )

    for table_name, expected_table in tables.items():
        assert any(seen is expected_table for seen in seen_tables), (
            f"_apply_translation_rules was not called with {table_name}"
        )


def test_claude_translation_covers_all_known_antigravity_symbols() -> None:
    cl = dialect.get_dialect("claude")

    # 1. All Antigravity tier and subagent models are mapped cleanly without residue.
    ag_tier_models = dialect._AG_TIER_MODELS  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal map
    ag_subagent_models = dialect._AG_SUBAGENT_MODELS  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal map
    ag_models = set(ag_tier_models.values()) | set(ag_subagent_models.values())
    assert set(ag_tier_models) == set(cl.tier_models)
    assert set(ag_subagent_models) == set(cl.subagent_models)
    all_model_rules = (
        *dialect._CLAUDE_IMPLEMENTER_MODEL_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
        *dialect._CLAUDE_COMMON_MODEL_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
        *dialect._CLAUDE_AGENTS_MD_RULES,  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
    )
    for model_name in ag_models:
        if model_name == "inherit":
            continue
        assert any(model_name in rule.pattern for rule in all_model_rules), (
            f"Missing declarative rule for Antigravity model `{model_name}`"
        )

    for cl_model in (*cl.tier_models.values(), *cl.subagent_models.values()):
        assert cl_model in {"haiku", "sonnet", "inherit"}

    impl_prompt = (
        '---\nname: implementer\ndescription: "Impl"\n---\n\n'
        'Use Model="Gemini Helium (High)", Gemini Helium (Medium), Gemini Helium (Low), '
        'Model="flash", `flash`, `inherit` (`pro`), `inherit` / `pro`.\n'
    )
    impl_out = cl.transform_agent("implementer", impl_prompt)
    for leftover in ("Gemini Helium", "flash", "`pro`"):
        assert leftover not in impl_out
    assert "sonnet" in impl_out

    res_prompt = (
        '---\nname: researcher\ndescription: "Res"\n---\n\n'
        'Use `flash` / `flash_lite`, `Model="flash"` ou `"flash_lite"`, '
        '`flash_lite`, "flash_lite", `flash`, "flash", `inherit` (`pro`), `inherit` / `pro`.\n'
    )
    res_out = cl.transform_agent("researcher", res_prompt)
    for leftover in ("flash", "flash_lite", "`pro`"):
        assert leftover not in res_out
    assert "haiku" in res_out

    # 2. All Antigravity tools in _AG_SUBAGENT_TOOLS and _CLAUDE_TOOL_MAP are mapped cleanly.
    ag_subagent_tools = dialect._AG_SUBAGENT_TOOLS  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal map
    tool_map = dialect._CLAUDE_TOOL_MAP  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal map
    adapt_tools = dialect._adapt_claude_tools  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal adapter
    for agent_name, ag_tools in ag_subagent_tools.items():
        assert len(cl.subagent_tools[agent_name]) > 0
        for tool_name in ag_tools:
            assert tool_name in tool_map, (
                f"Subagent `{agent_name}` tool `{tool_name}` missing from _CLAUDE_TOOL_MAP"
            )

    for ag_tool, cl_tool in tool_map.items():
        adapted = adapt_tools(f"Use `{ag_tool}` now.")
        assert re.search(rf"\b{re.escape(ag_tool)}\b", adapted) is None
        assert cl_tool in adapted

    assert (
        adapt_tools("- `manage_task` para registrar progresso.")
        == "- Checklist estruturado na resposta para registrar o andamento."
    )

    # 3. All known .agents/ paths and rules in plugin/ have declared rules and translate cleanly.
    path_rules = dialect._CLAUDE_PATH_RULES  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
    adapt_paths = dialect._adapt_claude_paths  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal adapter
    project_rules = dialect._CLAUDE_PROJECT_RULES  # pyright: ignore[reportPrivateUsage]  # ARCH-02 internal table
    path_patterns = {rule.pattern for rule in path_rules}
    expected_static_paths = {
        ".agents/hooks.json": ".claude/settings.json",
        ".agents/rules/": ".claude/rules/",
        ".agents/skills/": ".claude/skills/",
        ".agents/agents/": ".claude/agents/",
        ".agents/": ".claude/",
    }
    for src_path, dest_path in expected_static_paths.items():
        assert src_path in path_patterns, f"Missing path rule for `{src_path}`"
        assert adapt_paths(src_path) == dest_path

    core_rule_files = sorted(
        p.name
        for p in (REPO_ROOT / "plugin" / "rules").glob("*.md")
        if p.name != "global-contract.md"
    )
    for rule_name in core_rule_files:
        src_rule = f".agents/rules/{rule_name}"
        assert src_rule in path_patterns, f"Missing core rule path for `{src_rule}`"
        assert adapt_paths(src_rule) == f".claude/rules/core/{rule_name}"

    for rule_name in project_rules:
        src_rule = f".agents/rules/{rule_name}"
        assert src_rule in path_patterns, f"Missing project rule path for `{src_rule}`"
        assert adapt_paths(src_rule) == f".claude/rules/project/{rule_name}"

    for md_file in sorted((REPO_ROOT / "plugin").rglob("*.md")):
        raw = md_file.read_text(encoding="utf-8")
        if ".agents/" not in raw:
            continue
        adapted = adapt_paths(raw)
        assert ".agents/" not in adapted, (
            f"Residual `.agents/` after _adapt_claude_paths on {md_file.relative_to(REPO_ROOT)}"
        )


# --- Claude Code hooks & subagents expansion (claude-hooks-subagents, reqs 1.1-1.4, 4.1-4.4) ---

CLAUDE_SIX_EVENTS: dict[str, str] = {
    "PreToolUse": "pre",
    "PostToolUse": "post",
    "SessionStart": "session-start",
    "Stop": "stop",
    "PreCompact": "pre-compact",
    "InstructionsLoaded": "instructions-loaded",
}


def test_claude_rendered_events_include_pre_compact_and_instructions_loaded() -> None:
    rendered = _claude_template_doc()
    rendered_hooks = cast(dict[str, object], rendered["hooks"])

    assert dialect.CLAUDE_RENDERED_EVENTS == CLAUDE_SIX_EVENTS
    assert list(rendered_hooks) == list(CLAUDE_SIX_EVENTS)

    pre_compact_groups = cast(list[dict[str, object]], rendered_hooks["PreCompact"])
    pre_compact_handlers = cast(list[dict[str, object]], pre_compact_groups[0]["hooks"])
    assert len(pre_compact_handlers) == 1
    assert pre_compact_handlers[0]["timeout"] == 30
    assert (
        str(pre_compact_handlers[0]["command"])
        == 'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" hook pre-compact --agent claude'
    )

    instructions_groups = cast(list[dict[str, object]], rendered_hooks["InstructionsLoaded"])
    instructions_handlers = cast(list[dict[str, object]], instructions_groups[0]["hooks"])
    assert len(instructions_handlers) == 1
    assert instructions_handlers[0]["timeout"] == 15
    assert (
        str(instructions_handlers[0]["command"])
        == 'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" '
        "hook instructions-loaded --agent claude"
    )


def test_claude_template_and_pack_hooks_declare_on_failure_block(tmp_path: Path) -> None:
    cl = dialect.get_dialect("claude")
    rendered = _claude_template_doc()
    rendered_hooks = cast(dict[str, object], rendered["hooks"])

    for event, raw_groups in rendered_hooks.items():
        for group in cast(list[dict[str, object]], raw_groups):
            for handler in cast(list[dict[str, object]], group["hooks"]):
                if event == "PreToolUse":
                    assert handler.get("onFailure") == "block"
                else:
                    assert "onFailure" not in handler

    # Verify projected Thin-Repo and --vendored settings.json both preserve onFailure: "block"
    # on every PreToolUse handler and omit it on non-guard events.
    for mode, extra_args in (("thin", ()), ("vendored", ("--vendored",))):
        target = tmp_path / mode
        target.mkdir()
        assert (
            init.main(
                ["--target", str(target), "--agent", "claude", "--packs", "terraform", *extra_args],
                source=REPO_ROOT,
                cwd=tmp_path,
            )
            == 0
        )
        settings = cast(
            dict[str, object],
            json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8")),
        )
        settings_hooks = cast(dict[str, object], settings["hooks"])
        assert set(settings_hooks) == set(CLAUDE_SIX_EVENTS)
        for event, raw_groups in settings_hooks.items():
            for group in cast(list[dict[str, object]], raw_groups):
                for handler in cast(list[dict[str, object]], group["hooks"]):
                    if event == "PreToolUse":
                        assert handler.get("onFailure") == "block", (mode, event, handler)
                    else:
                        assert "onFailure" not in handler, (mode, event, handler)

    # Verify ClaudeDialect.add_pack_hooks directly for research and terraform packs.
    packs = [
        config.load_policy(REPO_ROOT, "research"),
        config.load_pack(REPO_ROOT, "terraform"),
    ]
    pack_doc: dict[str, object] = {}
    cl.add_pack_hooks(pack_doc, packs, layout=config.DOTDIR_LAYOUT)
    entries, errors = cl.walk(pack_doc)
    assert errors == []
    assert len(entries) == 2
    for entry in entries:
        handler_raw = cast(dict[str, object], entry.raw)
        assert entry.event == "PreToolUse"
        assert handler_raw.get("onFailure") == "block"


def test_antigravity_dialect_unchanged_by_claude_hook_expansion() -> None:
    ag = dialect.get_dialect("antigravity")
    ag_template = template_doc()

    assert dict(ag.rendered_events) == DOCUMENTED_EVENTS
    assert "PreCompact" not in ag.rendered_events
    assert "InstructionsLoaded" not in ag.rendered_events
    assert "PreCompact" not in ag.known_events
    assert "InstructionsLoaded" not in ag.known_events
    assert "PreCompact" not in ag_template
    assert "InstructionsLoaded" not in ag_template
    assert "onFailure" not in json.dumps(ag_template)

    packs = [
        config.load_policy(REPO_ROOT, "research"),
        config.load_pack(REPO_ROOT, "terraform"),
    ]
    ag_pack_doc: dict[str, object] = {}
    ag.add_pack_hooks(ag_pack_doc, packs, layout=config.DOTDIR_LAYOUT)
    assert "onFailure" not in json.dumps(ag_pack_doc)


def test_claude_merge_preserves_third_party_hooks_with_six_kit_events() -> None:
    cl = dialect.get_dialect("claude")
    rendered = _claude_template_doc()
    existing: dict[str, object] = {
        "permissions": CLAUDE_PERMISSIONS,
        "env": CLAUDE_ENV,
        "hooks": {
            "PreToolUse": [CLAUDE_BASH_GROUP],
            "UserPromptSubmit": CLAUDE_PROMPT_GROUPS,
            "PreCompact": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'python "${CLAUDE_PROJECT_DIR}/.claude/hooks/custom_pc.py"',
                            "timeout": 10,
                        }
                    ]
                }
            ],
        },
    }

    merged = _claude_merge(cl, cl.load(json.dumps(existing).encode("utf-8")), rendered)
    merged_hooks = cast(dict[str, object], merged["hooks"])

    assert merged["permissions"] == CLAUDE_PERMISSIONS
    assert merged["env"] == CLAUDE_ENV
    assert set(merged_hooks) >= set(CLAUDE_SIX_EVENTS)
    assert merged_hooks["UserPromptSubmit"] == CLAUDE_PROMPT_GROUPS
    assert _claude_groups_with_matcher("PreToolUse", "Bash")(merged) == [CLAUDE_BASH_GROUP]
    pre_compact_cmds = [
        str(h["command"])
        for g in cast(list[dict[str, object]], merged_hooks["PreCompact"])
        for h in cast(list[dict[str, object]], g["hooks"])
    ]
    assert 'python "${CLAUDE_PROJECT_DIR}/.claude/hooks/custom_pc.py"' in pre_compact_cmds
    assert (
        'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" hook pre-compact --agent claude'
        in pre_compact_cmds
    )


def test_claude_transform_agent_isolation_and_omit_claude_md() -> None:
    cl = dialect.get_dialect("claude")
    expected_frontmatter: dict[str, tuple[str | None, bool | None]] = {
        "implementer": ("worktree", None),
        "researcher": (None, True),
        "planner": (None, None),
        "code-reviewer": (None, None),
        "security-auditor": (None, None),
    }

    for agent_name, (isolation, omit_claude_md) in expected_frontmatter.items():
        raw_agent = (REPO_ROOT / "plugin" / "agents" / f"{agent_name}.md").read_text(
            encoding="utf-8"
        )
        projected = cl.transform_agent(agent_name, raw_agent)
        frontmatter = check_structure.parse_front_matter(projected)
        assert frontmatter is not None, f"{agent_name} missing frontmatter"
        if isolation is not None:
            assert frontmatter.get("isolation") == isolation, agent_name
        else:
            assert "isolation" not in frontmatter, agent_name
        if omit_claude_md is True:
            assert frontmatter.get("omitClaudeMd") == "true", agent_name
        else:
            assert "omitClaudeMd" not in frontmatter, agent_name


def test_check_claude_agents_accepts_isolation_and_omit_claude_md(tmp_path: Path) -> None:
    cl = dialect.get_dialect("claude")
    agents_dir = tmp_path / ".claude" / "agents"
    agents_dir.mkdir(parents=True)
    for agent_name in cl.subagent_models:
        raw_agent = (REPO_ROOT / "plugin" / "agents" / f"{agent_name}.md").read_text(
            encoding="utf-8"
        )
        projected = cl.transform_agent(agent_name, raw_agent)
        (agents_dir / f"{agent_name}.md").write_text(projected, encoding="utf-8")

    impl_meta = check_structure.parse_front_matter(
        (agents_dir / "implementer.md").read_text(encoding="utf-8")
    )
    res_meta = check_structure.parse_front_matter(
        (agents_dir / "researcher.md").read_text(encoding="utf-8")
    )
    assert impl_meta is not None and impl_meta.get("isolation") == "worktree"
    assert res_meta is not None and res_meta.get("omitClaudeMd") == "true"
    assert check_structure.check_claude_agents(tmp_path) == []


# --- Antigravity frontmatter schema & commandExecutionPolicy (antigravity-rebalance, 1.1-1.3) ---


def test_antigravity_frontmatter_schema_and_policy_constants() -> None:
    ag = dialect.get_dialect("antigravity")
    assert isinstance(ag, dialect.AntigravityDialect)

    assert (
        frozenset({"off", "auto", "eager", "sandbox"})
        == dialect.ANTIGRAVITY_COMMAND_EXECUTION_POLICIES
    )
    expected_keys = frozenset(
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
    assert expected_keys == dialect.ANTIGRAVITY_AGENT_FRONTMATTER_KEYS
    assert len(dialect.ANTIGRAVITY_AGENT_FRONTMATTER_KEYS) == 14
    assert frozenset({"inherit", "flash", "pro"}) == dialect.ANTIGRAVITY_AGENT_FRONTMATTER_MODELS

    policies = ag.subagent_command_execution_policy
    assert isinstance(policies, MappingProxyType)
    assert dict(policies) == {
        "researcher": "off",
        "planner": "off",
        "implementer": "sandbox",
        "code-reviewer": "sandbox",
        "security-auditor": "sandbox",
    }
    assert "eager" not in policies.values()
    assert "auto" not in policies.values()


def test_plugin_agents_antigravity_frontmatter_and_command_execution_policy() -> None:
    ag = dialect.get_dialect("antigravity")
    assert isinstance(ag, dialect.AntigravityDialect)

    agent_files = sorted((REPO_ROOT / "plugin" / "agents").glob("*.md"))
    assert len(agent_files) == 5

    for agent_file in agent_files:
        text = agent_file.read_text(encoding="utf-8")
        frontmatter = check_structure.parse_front_matter(text)
        assert frontmatter is not None, f"{agent_file.name}: missing frontmatter"

        unknown_keys = set(frontmatter) - dialect.ANTIGRAVITY_AGENT_FRONTMATTER_KEYS
        assert not unknown_keys, f"{agent_file.name}: unknown frontmatter keys {unknown_keys}"
        assert "mcpServers" not in frontmatter, f"{agent_file.name}: must not declare mcpServers"

        if "model" in frontmatter:
            assert frontmatter["model"] in dialect.ANTIGRAVITY_AGENT_FRONTMATTER_MODELS, (
                f"{agent_file.name}: invalid model {frontmatter['model']!r}"
            )

        agent_name = frontmatter["name"]
        policy = frontmatter.get("commandExecutionPolicy")
        expected_policy = ag.subagent_command_execution_policy[agent_name]
        assert policy not in {"eager", "auto"}, (
            f"{agent_file.name}: forbidden commandExecutionPolicy {policy!r}"
        )
        assert policy == expected_policy, (
            f"{agent_file.name}: expected commandExecutionPolicy "
            f"{expected_policy!r}, got {policy!r}"
        )


def test_provider_agent_projection_preserves_or_omits_command_execution_policy() -> None:
    ag = dialect.get_dialect("antigravity")
    cl = dialect.get_dialect("claude")
    assert isinstance(ag, dialect.AntigravityDialect)
    assert isinstance(cl, dialect.ClaudeDialect)

    agent_files = sorted((REPO_ROOT / "plugin" / "agents").glob("*.md"))
    assert len(agent_files) == 5

    for agent_file in agent_files:
        name = agent_file.stem
        text = agent_file.read_text(encoding="utf-8")

        ag_projected = ag.transform_agent(name, text)
        ag_frontmatter = check_structure.parse_front_matter(ag_projected)
        assert ag_frontmatter is not None, f"{name}: Antigravity projection missing frontmatter"
        assert "commandExecutionPolicy" in ag_frontmatter, (
            f"{name}: Antigravity projection omitted commandExecutionPolicy"
        )
        assert (
            ag_frontmatter["commandExecutionPolicy"] == ag.subagent_command_execution_policy[name]
        )

        cl_projected = cl.transform_agent(name, text)
        cl_frontmatter = check_structure.parse_front_matter(cl_projected)
        assert cl_frontmatter is not None, f"{name}: Claude projection missing frontmatter"
        assert "commandExecutionPolicy" not in cl_frontmatter, (
            f"{name}: Claude projection leaked commandExecutionPolicy"
        )


# --- Readonly /run-workflow policy, docs & ADR-0018 (antigravity-rebalance, 2.1-2.3, 3.1) ---


def test_behavior_rule_authorizes_readonly_run_workflow_only() -> None:
    text = (REPO_ROOT / "plugin" / "rules" / "behavior.md").read_text(encoding="utf-8")
    assert len(text.encode("utf-8")) < 24000
    for token in (
        "/run-workflow",
        "read-only",
        'type_name="researcher"',
        'type_name="self"',
        'workspace="inherit"',
        "with_budget",
        "max_tokens",
        "max_agents",
        "max_seconds",
        "cache_read_tokens",
        "BudgetExceeded",
        "asyncio.CancelledError",
        "Google Antigravity",
        "tier `fast`",
        "JSON Schema",
    ):
        assert token in text, f"plugin/rules/behavior.md missing required token: {token}"

    lower = text.lower()
    assert 'proibindo `type_name="self"`' in lower or 'proibido `type_name="self"`' in lower
    assert "escrita concorrente" in lower
    assert "`1` `implementer`" in text


def test_ecosystem_audit_triage_recommends_readonly_run_workflow() -> None:
    skill_path = REPO_ROOT / "plugin" / "skills" / "ecosystem-audit-triage" / "SKILL.md"
    text = skill_path.read_text(encoding="utf-8")
    for token in (
        "/run-workflow",
        "read-only",
        'type_name="researcher"',
        'type_name="self"',
        'workspace="inherit"',
        "with_budget",
        "max_tokens",
        "max_agents",
        "max_seconds",
        "BudgetExceeded",
        "asyncio.CancelledError",
        "cache_read_tokens",
        "flash",
    ):
        assert token in text, f"{skill_path.name} missing required token: {token}"

    lower = text.lower()
    assert 'proibindo `type_name="self"`' in lower or 'proibido `type_name="self"`' in lower
    assert "/swarm" in text and "mutante" in lower
    assert "proibido editar arquivos" in lower


def test_agent_setup_documents_antigravity_models_policy_and_run_workflow() -> None:
    text = (REPO_ROOT / "docs" / "agent-setup.md").read_text(encoding="utf-8")
    for token in (
        "Gemini Helium",
        "todos os planos",
        "Enterprise",
        ".agents/agents/*.md",
        "invoke_subagent",
        "run_workflow",
        "commandExecutionPolicy",
        "off",
        "sandbox",
        "eager",
        "auto",
        "/run-workflow",
        "read-only",
        'type_name="researcher"',
        'type_name="self"',
        'workspace="inherit"',
        "with_budget",
    ):
        assert token in text, f"docs/agent-setup.md missing required token: {token}"

    assert "Gemini 3.8 Flash" in text or "Gemini 3.x Flash" in text


def test_adr_0018_present_with_required_sections() -> None:
    adr_path = REPO_ROOT / "docs" / "adr" / "0018-antigravity-primitives-rebalance.md"
    assert adr_path.is_file(), f"Missing ADR: {adr_path}"
    text = adr_path.read_text(encoding="utf-8")
    for token in (
        "## Context",
        "## Decision",
        "## Consequences",
        "### Alternativas descartadas",
        "scripts/harness/dialect.py",
        "harness/baseline.json",
        "commandExecutionPolicy",
        "/run-workflow",
        "Gemini Helium",
    ):
        assert token in text, f"{adr_path.name} missing required token: {token}"
