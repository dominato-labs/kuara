"""Tests for swarm light-model routing in `guards.subagent_routing`."""

import guards
import pytest
from payload import Event

ALLOWED_SWARM_MODELS = (
    "flash",
    "flash_lite",
    "flash-lite",
    "Flash",
    "gemini-2.5-flash",
    "gemini-4-hydrogen-low",
    "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-high",
    "Gemini 4 Hydrogen (Low)",
    "Gemini 4 Hydrogen (Medium)",
    "Gemini 4 Hydrogen (High)",
    "gemini-4-neon-low",
    "gemini-4-neon-medium",
    "Gemini 4 Neon (Low)",
    "Gemini 4 Neon (Medium)",
    "claude-sonnet-5-5-low",
    "claude-sonnet-5-5-medium",
    "Claude Sonnet 5.5 (Low)",
    "Claude Sonnet 5.5 (Medium)",
    "haiku",
    "claude-haiku-4-5",
    "gemini-helium-low",
    "gemini-helium-medium",
    "gemini-helium-high",
    "Gemini Helium (Low)",
    "Gemini Helium (Medium)",
    "Gemini Helium (High)",
    "gemini-4-helium-medium",
    "gemini-helium",
)

BLOCKED_SWARM_MODELS = (
    "",
    "   ",
    "inherit",
    "INHERIT",
    "pro",
    "opus",
    "fable",
    "gemini-2.5-pro",
    "claude-opus-5-5-low",
    "claude-opus-5-5-medium",
    "claude-opus-5-5-high",
    "claude-sonnet-5-5-high",
    "claude-sonnet-5-5",
    "gemini-4-carbon-low",
    "gemini-4-carbon-medium",
    "gemini-4-carbon-high",
    "gemini-pro-orchestrator",
    "gemini-pro-orchestrator-high",
    "gemini-4-argon-low",
    "gemini-4-argon-medium",
    "gemini-4-hydrogen-xhigh",
    "Gemini 4 Hydrogen (XHigh)",
    "gemini-4-neon-high",
    "gemini-4-neon-xhigh",
    "gemini-4-neon",
    "gemini-helium-xhigh",
    "Gemini Helium (XHigh)",
    "Gemini Helium (Extra)",
    "gemini-helium-tiered-xhigh",
    "Gemini 4 Hydrogen (Extra)",
    "gemini-pro-orchestrator-neon",
    "unknown-model",
)


@pytest.mark.parametrize("action", ("add", "model", "Add", "MODEL"))
@pytest.mark.parametrize("model", ALLOWED_SWARM_MODELS)
def test_swarm_light_models_are_allowed(action: str, model: str) -> None:
    event = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action=action,
        model=model,
    )
    assert guards.subagent_routing(event) is None


@pytest.mark.parametrize("action", ("add", "model", "Add", "MODEL"))
@pytest.mark.parametrize("model", BLOCKED_SWARM_MODELS)
def test_swarm_heavy_or_unrecognized_models_are_blocked(action: str, model: str) -> None:
    event = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action=action,
        model=model,
    )
    reason = guards.subagent_routing(event)
    assert reason is not None
    assert "gemini-helium-medium" in reason
    assert "gemini-helium-low" in reason
    assert "gemini-4-hydrogen-medium" in reason
    assert "gemini-4-hydrogen-low" in reason
    assert "claude-sonnet-5-5-medium" in reason
    assert "flash" in reason


def test_swarm_block_reason_does_not_leak_brief_content() -> None:
    secret_brief = "SENSITIVE_SWARM_BRIEF_CONTENT"
    event = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action="add",
        model="claude-opus-5-5-medium",
        content=secret_brief,
    )
    reason = guards.subagent_routing(event)
    assert reason is not None
    assert secret_brief not in reason


@pytest.mark.parametrize("action", ("status", "models", "title", "kill"))
@pytest.mark.parametrize("model", ("", "inherit", "claude-opus-5-5-high", "gemini-4-carbon-high"))
def test_swarm_readonly_actions_bypass_model_check(action: str, model: str) -> None:
    event = Event(
        agent="antigravity",
        event="pre",
        tool="swarm",
        kind="subagent",
        action=action,
        model=model,
    )
    assert guards.subagent_routing(event) is None
