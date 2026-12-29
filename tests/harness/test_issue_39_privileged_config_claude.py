"""Regression tests for Issue #39: privileged_config false positives in Claude Code."""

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


def _run_claude_pre_hook_cli(
    env: dict[str, str],
    tool_name: str,
    tool_input: dict[str, object],
) -> subprocess.CompletedProcess[str]:
    cli = config.REPO_ROOT / "scripts" / "harness" / "cli.py"
    return subprocess.run(
        [sys.executable, str(cli), "hook", "pre", "--agent", "claude"],
        cwd=config.REPO_ROOT,
        input=json.dumps({"tool_name": tool_name, "tool_input": tool_input}),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


def test_canonical_guards_allows_readonly_git_ls_tree_and_for_loop(tmp_path: Path) -> None:
    allowed_cmds = (
        "git ls-tree -r --name-only HEAD -- .claude",
        "git status --short .claude",
        "git diff -- .claude/rules",
        "git log -n 5 -- .claude",
        "git show HEAD:.claude/settings.json",
        'for f in CLAUDE.md .claude/rules/*.md; do cat "$f"; done',
        'git -C ".claude/worktrees/wt1" commit -m "chore: wip"',
    )
    for cmd in allowed_cmds:
        ev = Event(
            agent="claude",
            event="pre",
            tool="Bash",
            kind="shell",
            command=cmd,
            cwd=str(tmp_path),
        )
        assert guards.privileged_config(ev, root=tmp_path) is None, f"unexpected block for: {cmd}"


def test_canonical_guards_still_blocks_shell_mutations_to_privileged_targets(
    tmp_path: Path,
) -> None:
    blocked_cmds = (
        "git ls-tree HEAD > .claude/settings.json",
        "echo '{}' > .claude/settings.json",
        'for f in a b; do echo "{}" > .claude/settings.local.json; done',
    )
    for cmd in blocked_cmds:
        ev = Event(
            agent="claude",
            event="pre",
            tool="Bash",
            kind="shell",
            command=cmd,
            cwd=str(tmp_path),
        )
        assert guards.privileged_config(ev, root=tmp_path) is not None, f"expected block for: {cmd}"


def test_native_claude_allows_operational_home_claude_and_worktrees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home_dir = tmp_path / "home_allow"
    home_dir.mkdir(parents=True, exist_ok=True)
    state_dir = tmp_path / "state_allow"
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    wt_dir = config.REPO_ROOT / ".claude" / "worktrees" / "wt-alpha"
    home_wt_dir = home_dir / ".claude" / "worktrees" / "wt-beta"
    home_wt_dir.mkdir(parents=True, exist_ok=True)

    allowed_cases: list[tuple[str, dict[str, object], Path | None]] = [
        (
            "Write",
            {"file_path": "~/.claude/projects/repo-a/memory/MEMORY.md", "content": "# M"},
            None,
        ),
        (
            "Write",
            {
                "file_path": str(
                    home_dir / ".claude" / "projects" / "repo-a" / "memory" / "note.md"
                ),
                "content": "note",
            },
            None,
        ),
        (
            "Bash",
            {"command": "cat ~/.claude/projects/repo-a/1234/tool-results/out.txt"},
            None,
        ),
        ("Write", {"file_path": "$HOME/.claude/plans/feature-plan.md", "content": "# Plan"}, None),
        ("Write", {"file_path": "~/.claude/todos/session-1.json", "content": "[]"}, None),
        ("Write", {"file_path": "~/.claude/tasks/task-1.json", "content": "{}"}, None),
        (
            "Write",
            {"file_path": str(home_wt_dir / "src" / "app.py"), "content": "x = 1\n"},
            None,
        ),
        (
            "Edit",
            {
                "file_path": str(wt_dir / ".claude" / "rules" / "anti-patterns.md"),
                "new_string": "# updated",
            },
            None,
        ),
        ("Bash", {"command": "rmdir ~/.claude/worktrees/wt-beta"}, None),
        ("Bash", {"command": "rm ~/.claude/plans/old-plan.md"}, None),
        ("Bash", {"command": 'git -C ".claude/worktrees/wt-alpha" commit -m "wip"'}, None),
        ("Bash", {"command": "git ls-tree -r --name-only HEAD -- .claude"}, None),
        ("Bash", {"command": 'for f in CLAUDE.md .claude/rules/*.md; do cat "$f"; done'}, None),
        # Common tokens inside a worktree cwd must not be treated as ~/.claude/ targets
        ("Bash", {"command": "git log --graph --oneline"}, home_wt_dir),
        ("Bash", {"command": "python --version"}, wt_dir),
        ("PowerShell", {"command": "git branch -f worktree = main"}, home_wt_dir),
    ]

    for tool_name, tool_input, cwd in allowed_cases:
        body: dict[str, object] = {"tool_name": tool_name, "tool_input": tool_input}
        if cwd is not None:
            body["cwd"] = str(cwd)
        resp = hook.run("claude", "pre", json.dumps(body), state_dir=state_dir)
        assert resp.code == 0, (
            f"expected exit 0 for {tool_name} {tool_input} (cwd={cwd}), got {resp.code}:\n"
            f"stdout: {resp.stdout}\nstderr: {resp.stderr}"
        )
        assert resp.stdout == ""


def test_native_claude_still_blocks_human_claude_configs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home_dir = tmp_path / "home_block"
    home_dir.mkdir(parents=True, exist_ok=True)
    state_dir = tmp_path / "state_block"
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("USERPROFILE", str(home_dir))
    wt_dir = config.REPO_ROOT / ".claude" / "worktrees" / "wt-gamma"
    outside_dir = tmp_path / "outside"

    blocked_cases: list[tuple[str, dict[str, object]]] = [
        ("Write", {"file_path": str(home_dir / ".claude" / "settings.json"), "content": "{}"}),
        ("Write", {"file_path": "~/.claude/settings.local.json", "content": "{}"}),
        ("Write", {"file_path": "~/.claude/CLAUDE.md", "content": "# global"}),
        ("Write", {"file_path": "$env:USERPROFILE/.claude/rules/security.md", "content": "# sec"}),
        ("Edit", {"file_path": str(wt_dir / ".claude" / "settings.json"), "new_string": "{}"}),
        ("Write", {"file_path": str(outside_dir / ".claude" / "custom.md"), "content": "x"}),
        ("Bash", {"command": "rmdir ~/.claude"}),
        ("PowerShell", {"command": "Remove-Item ${env:USERPROFILE}\\.claude"}),
        ("Bash", {"command": "echo '{}' > ~/.claude/settings.json"}),
    ]

    for tool_name, tool_input in blocked_cases:
        raw_json = json.dumps({"tool_name": tool_name, "tool_input": tool_input})
        resp = hook.run("claude", "pre", raw_json, state_dir=state_dir)
        assert resp.code == 2, (
            f"expected exit 2 for {tool_name} {tool_input}, got {resp.code}:\n"
            f"stdout: {resp.stdout}\nstderr: {resp.stderr}"
        )
        assert resp.stdout == ""
        assert resp.stderr.strip() != ""


def test_native_claude_cli_smoke_pre_hook(tmp_path: Path) -> None:
    env = conftest.isolated_env(tmp_path / "cli_home")

    allow_proc = _run_claude_pre_hook_cli(
        env,
        "Write",
        {"file_path": "~/.claude/projects/repo-a/memory/MEMORY.md", "content": "# M"},
    )
    assert allow_proc.returncode == 0, f"unexpected block:\n{allow_proc.stderr}"
    assert allow_proc.stdout == ""

    block_proc = _run_claude_pre_hook_cli(
        env,
        "Write",
        {"file_path": "~/.claude/settings.local.json", "content": "{}"},
    )
    assert block_proc.returncode == 2
    assert block_proc.stdout == ""
    assert block_proc.stderr.strip() != ""
