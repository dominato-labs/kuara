"""Regression tests for Issue #41: allow Explore subagent without explicit model."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import config
import conftest
import guards
import hook
import pytest
from payload import Event


def test_explore_subagent_allows_omitted_or_light_model() -> None:
    for tool in ("Agent", "Task"):
        for model in ("", "  ", "haiku", "sonnet", "claude-3-5-sonnet-20241022"):
            ev = Event(
                agent="claude",
                event="pre",
                tool=tool,
                kind="subagent",
                subagent_type="Explore",
                model=model,
            )
            assert guards.subagent_routing(ev) is None, (
                f"expected {tool} Explore model={model!r} to be allowed"
            )


def test_explore_subagent_blocks_explicit_heavy_model() -> None:
    for tool in ("Agent", "Task"):
        for model in ("opus", "claude-3-opus-20240229", "inherit", "pro", "fable"):
            ev = Event(
                agent="claude",
                event="pre",
                tool=tool,
                kind="subagent",
                subagent_type="Explore",
                model=model,
            )
            reason = guards.subagent_routing(ev)
            assert reason is not None, f"expected {tool} Explore model={model!r} to be blocked"
            assert "light model" in reason


def test_other_claude_native_subagents_still_require_explicit_light_model() -> None:
    for tool in ("Agent", "Task"):
        for stype in ("general-purpose", "Plan", "claude"):
            ev = Event(
                agent="claude",
                event="pre",
                tool=tool,
                kind="subagent",
                subagent_type=stype,
                model="",
            )
            assert guards.subagent_routing(ev) is not None


def test_native_claude_hook_explore_routing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home_dir = tmp_path / "home"
    home_dir.mkdir(parents=True, exist_ok=True)
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))

    for tool_name, tool_input in (
        ("Agent", {"subagent_type": "Explore"}),
        ("Task", {"subagent_type": "Explore", "model": ""}),
        ("Task", {"subagent_type": "Explore", "model": "haiku"}),
    ):
        raw_json = json.dumps({"tool_name": tool_name, "tool_input": tool_input})
        resp = hook.run("claude", "pre", raw_json, state_dir=state_dir)
        assert resp.code == 0, f"expected exit 0 for {tool_name} {tool_input}: {resp.stderr}"
        assert resp.stdout == ""

    for tool_name, tool_input in (
        ("Agent", {"subagent_type": "Explore", "model": "opus"}),
        ("Task", {"subagent_type": "Explore", "model": "inherit"}),
        ("Agent", {"subagent_type": "general-purpose"}),
        ("Task", {"subagent_type": "Plan"}),
    ):
        raw_json = json.dumps({"tool_name": tool_name, "tool_input": tool_input})
        resp = hook.run("claude", "pre", raw_json, state_dir=state_dir)
        assert resp.code == 2, f"expected exit 2 for {tool_name} {tool_input}, got {resp.code}"
        assert resp.stdout == ""
        assert resp.stderr.strip() != ""


def test_native_claude_cli_smoke_explore_routing(tmp_path: Path) -> None:
    cli = config.REPO_ROOT / "scripts" / "harness" / "cli.py"
    env = conftest.isolated_env(tmp_path / "cli_home")

    allow_proc = subprocess.run(
        [sys.executable, str(cli), "hook", "pre", "--agent", "claude"],
        cwd=config.REPO_ROOT,
        input=json.dumps({"tool_name": "Agent", "tool_input": {"subagent_type": "Explore"}}),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    assert allow_proc.returncode == 0, f"unexpected block:\n{allow_proc.stderr}"
    assert allow_proc.stdout == ""

    block_proc = subprocess.run(
        [sys.executable, str(cli), "hook", "pre", "--agent", "claude"],
        cwd=config.REPO_ROOT,
        input=json.dumps(
            {"tool_name": "Agent", "tool_input": {"subagent_type": "Explore", "model": "opus"}}
        ),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    assert block_proc.returncode == 2
    assert block_proc.stdout == ""
    assert block_proc.stderr.strip() != ""
