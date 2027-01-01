"""Tests for declarative `[subagent_routing]` configuration and fail-closed enforcement (SEC-08)."""

from __future__ import annotations

import json
import tomllib
from dataclasses import fields
from pathlib import Path
from typing import cast

import config
import guards
import hook
import pytest
from config_fixtures import write_core
from payload import Event

EXPLICIT_CORE_TOML = """
[controls]
required_gates = ["secrets"]
required_guards = ["subagent_routing"]

[subagent_routing]
heavy_model_tokens = ["fable", "opus", "pro"]
heavy_swarm_tokens = ["opus", "pro", "fable", "carbon", "orchestrator", "argon", "xhigh", "extra"]
light_claude_tokens = ["haiku", "sonnet"]
light_antigravity_models = ["flash", "flash_lite", "flash-lite"]
light_antigravity_tokens = ["flash", "helium"]
light_swarm_unconditional_tokens = ["helium", "flash", "hydrogen", "haiku"]
light_swarm_tiered_tokens = ["neon", "sonnet"]
light_swarm_allowed_tiers = ["low", "medium"]

[[gates]]
name = "secrets"
command = ["python", "scripts/harness/check_secrets.py"]
hint = "h"
group = "core"
fast = true
"""


def _write_project(tmp_path: Path, project_toml: str, core_toml: str = EXPLICIT_CORE_TOML) -> Path:
    write_core(tmp_path, core_toml)
    cfg_path = tmp_path / "harness.toml"
    cfg_path.write_text(project_toml, encoding="utf-8")
    return cfg_path


def _ag_swarm_payload(action: str, model: str) -> str:
    return json.dumps(
        {
            "toolCall": {
                "name": "swarm",
                "args": {"action": action, "model": model},
            }
        }
    )


def _claude_agent_payload(subagent_type: str, model: str) -> str:
    return json.dumps(
        {
            "tool_name": "Agent",
            "tool_input": {"subagent_type": subagent_type, "model": model},
        }
    )


def test_sec08_core_toml_matches_baseline_behavior(tmp_path: Path) -> None:
    cfg_path = _write_project(tmp_path, '[project]\nname = "baseline-check"\n')
    routing = config.load_subagent_routing(cfg_path)
    assert routing == config.SubagentRoutingConfig()

    # Claude native subagents
    for model in ("haiku", "sonnet", "claude-sonnet-5-5"):
        ev = Event(
            agent="claude",
            event="pre",
            tool="Agent",
            kind="subagent",
            subagent_type="general-purpose",
            model=model,
        )
        assert guards.subagent_routing(ev, config_path=cfg_path) is None
    for model in ("", "inherit", "opus", "fable", "pro"):
        ev = Event(
            agent="claude",
            event="pre",
            tool="Agent",
            kind="subagent",
            subagent_type="general-purpose",
            model=model,
        )
        assert guards.subagent_routing(ev, config_path=cfg_path) is not None

    # Antigravity researcher / implementer / native
    for stype in ("self", "research", "researcher", "implementer"):
        for model in ("flash", "flash_lite", "flash-lite", "gemini-helium-medium"):
            ev = Event(
                agent="antigravity",
                event="pre",
                tool="invoke_subagent",
                kind="subagent",
                subagent_type=stype,
                model=model,
            )
            assert guards.subagent_routing(ev, config_path=cfg_path) is None
        for model in ("", "pro", "opus", "fable", "gemini-helium-xhigh", "gemini-helium-extra"):
            ev = Event(
                agent="antigravity",
                event="pre",
                tool="invoke_subagent",
                kind="subagent",
                subagent_type=stype,
                model=model,
            )
            assert guards.subagent_routing(ev, config_path=cfg_path) is not None

    ev_impl_inherit = Event(
        agent="antigravity",
        event="pre",
        tool="invoke_subagent",
        kind="subagent",
        subagent_type="implementer",
        model="inherit",
    )
    assert guards.subagent_routing(ev_impl_inherit, config_path=cfg_path) is None

    ev_res_inherit = Event(
        agent="antigravity",
        event="pre",
        tool="invoke_subagent",
        kind="subagent",
        subagent_type="researcher",
        model="inherit",
    )
    assert guards.subagent_routing(ev_res_inherit, config_path=cfg_path) is not None

    # Swarm mutating vs readonly
    for model in (
        "flash",
        "flash_lite",
        "gemini-helium-low",
        "gemini-4-hydrogen-medium",
        "gemini-4-neon-medium",
        "claude-haiku-4-5",
        "claude-sonnet-5-5-low",
    ):
        ev = Event(
            agent="antigravity",
            event="pre",
            tool="swarm",
            kind="subagent",
            action="add",
            model=model,
        )
        assert guards.subagent_routing(ev, config_path=cfg_path) is None
    for model in (
        "",
        "inherit",
        "opus",
        "pro",
        "gemini-4-neon-high",
        "claude-sonnet-5-5-high",
        "gemini-helium-xhigh",
        "gemini-helium-extra",
    ):
        ev = Event(
            agent="antigravity",
            event="pre",
            tool="swarm",
            kind="subagent",
            action="add",
            model=model,
        )
        assert guards.subagent_routing(ev, config_path=cfg_path) is not None

    ev_ro = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action="status",
        model="pro",
    )
    assert guards.subagent_routing(ev_ro, config_path=cfg_path) is None


def test_sec08_guard_and_hook_respect_config_path(tmp_path: Path) -> None:
    cfg_path = _write_project(
        tmp_path,
        """
[project]
name = "custom-routing"

[subagent_routing]
light_swarm_unconditional_tokens = ["oxygen"]
""",
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700)

    ev_oxygen = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action="add",
        model="gemini-5-oxygen-medium",
    )
    assert guards.subagent_routing(ev_oxygen) is not None
    assert guards.subagent_routing(ev_oxygen, config_path=cfg_path) is None

    # hook.run passes config_path through to guards.subagent_routing
    resp_allow = hook.run(
        "antigravity",
        "pre",
        _ag_swarm_payload("add", "gemini-5-oxygen-medium"),
        guards_seq=[guards.subagent_routing],
        confirm_guards_seq=[],
        state_dir=state_dir,
        config_path=cfg_path,
    )
    assert resp_allow.code == 0
    assert resp_allow.stdout == ""

    # Heavy tokens remain strictly blocked even with additive project config
    for heavy in ("opus", "pro", "gemini-5-oxygen-xhigh"):
        resp_deny = hook.run(
            "antigravity",
            "pre",
            _ag_swarm_payload("add", heavy),
            guards_seq=[guards.subagent_routing],
            confirm_guards_seq=[],
            state_dir=state_dir,
            config_path=cfg_path,
        )
        assert resp_deny.code == 0
        body = json.loads(resp_deny.stdout)
        assert body["decision"] == "deny"


@pytest.mark.parametrize(
    ("label", "project_toml"),
    [
        ("malformed-toml", "[subagent_routing\nlight_claude_tokens = ['x'\n"),
        ("unknown-key", '[subagent_routing]\nbogus = ["oxygen"]\n'),
        ("heavy-light-conflict", '[subagent_routing]\nlight_claude_tokens = ["pro"]\n'),
    ],
)
def test_sec08_invalid_config_fails_closed(tmp_path: Path, label: str, project_toml: str) -> None:
    case_dir = tmp_path / label
    cfg_path = _write_project(case_dir, project_toml)
    state_dir = case_dir / "state"
    state_dir.mkdir(mode=0o700)

    ev_ag = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action="add",
        model="flash",
    )
    reason = guards.subagent_routing(ev_ag, config_path=cfg_path)
    assert reason is not None
    assert "subagent_routing" in reason

    resp_ag = hook.run(
        "antigravity",
        "pre",
        _ag_swarm_payload("add", "flash"),
        guards_seq=[guards.subagent_routing],
        confirm_guards_seq=[],
        state_dir=state_dir,
        config_path=cfg_path,
    )
    assert resp_ag.code == 0
    ag_body = json.loads(resp_ag.stdout)
    assert ag_body["decision"] == "deny"
    assert "subagent_routing" in ag_body["reason"]

    resp_claude = hook.run(
        "claude",
        "pre",
        _claude_agent_payload("general-purpose", "sonnet"),
        guards_seq=[guards.subagent_routing],
        confirm_guards_seq=[],
        state_dir=state_dir,
        config_path=cfg_path,
    )
    assert resp_claude.code == 2
    assert "subagent_routing" in resp_claude.stderr


def test_sec08_real_core_toml_declares_explicit_subagent_routing_section() -> None:
    core_path = Path(__file__).resolve().parents[2] / "harness" / "core.toml"
    data = tomllib.loads(core_path.read_text(encoding="utf-8"))
    assert "subagent_routing" in data
    raw_section = data["subagent_routing"]
    assert isinstance(raw_section, dict)
    section = cast(dict[str, object], raw_section)

    canonical = config.SubagentRoutingConfig()
    expected_keys = {f.name for f in fields(canonical)}
    assert len(expected_keys) == 8
    assert set(section.keys()) == expected_keys
    for key in expected_keys:
        assert section[key] == list(getattr(canonical, key))


def test_sec08_light_swarm_model_blocks_project_heavy_model_tokens(tmp_path: Path) -> None:
    cfg_path = _write_project(
        tmp_path,
        """
[project]
name = "custom-heavy-swarm"

[subagent_routing]
heavy_model_tokens = ["titan"]
""",
    )
    ev_mutating = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action="add",
        model="gemini-helium-titan-low",
    )
    assert guards.subagent_routing(ev_mutating) is None
    assert guards.subagent_routing(ev_mutating, config_path=cfg_path) is not None

    ev_readonly = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action="status",
        model="gemini-helium-titan-low",
    )
    assert guards.subagent_routing(ev_readonly, config_path=cfg_path) is None


@pytest.mark.parametrize(
    ("role", "model", "effort", "blocked"),
    [
        ("researcher", "gpt-6-luna", "medium", False),
        ("researcher", "gpt-6.3-astra", "low", True),
        ("researcher", "gpt-6-luna", "xhigh", True),
        ("explorer", "gpt-6.1-terra", "high", False),
        ("explorer", "gpt-6.2-sol", "max", True),
        ("explorer", "gpt-6.2-sol", "ultra", True),
        ("explorer", "gpt-6.2-sol", "high", False),
        ("explorer", "gpt-6-mini", "low", False),
        ("explorer", "", "", True),
        ("researcher", "", "", False),
        ("implementer", "inherit", "", False),
        ("implementer", "gpt-6.2-sol", "", False),
        ("implementer", "gpt-6.3-astra", "", True),
    ],
)
def test_codex_routing_respects_role_model_and_effort(
    tmp_path: Path, role: str, model: str, effort: str, blocked: bool
) -> None:
    cfg_path = _write_project(tmp_path, '[project]\nname = "routing-check"\n')
    event = Event(
        "codex",
        "pre",
        "spawn_agent",
        "subagent",
        subagent_type=role,
        model=model,
        reasoning_effort=effort,
    )
    assert (guards.subagent_routing(event, config_path=cfg_path) is not None) is blocked


@pytest.mark.parametrize(
    ("tool", "kind", "command"),
    [
        ("Bash", "shell", "gh pr merge 42"),
        ("Bash", "shell", "gh -R demo/project pr merge 42"),
        ("mcp__github__merge_pull_request", "other", ""),
    ],
)
def test_codex_pr_merge_requires_an_independent_human_action(
    tool: str, kind: str, command: str
) -> None:
    event = Event("codex", "pre", tool, kind, command=command)
    reason = guards.pr_confirmation(event)
    assert reason is not None
    assert "confirmation" in reason
