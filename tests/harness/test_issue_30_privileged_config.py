"""Tests for read-only inspections, plugin scripts, and git baseline in privileged_config."""

from __future__ import annotations

import json
from pathlib import Path

import guards
import hook
import pytest
from payload import Event

ROOT = guards.REPO_ROOT
PLUGIN_SCRIPTS = "C:/Users/dev/.gemini/config/plugins/ai-harness/scripts"


def _shell_envelope(command: str) -> str:
    return json.dumps(
        {
            "toolCall": {"name": "run_command", "args": {"CommandLine": command, "Cwd": str(ROOT)}},
            "conversationId": "c",
            "workspacePaths": [str(ROOT)],
        }
    )


def _assert_hook_outcome(response: hook.Response, blocked: bool) -> None:
    if blocked:
        assert response.code == 0
        assert response.stderr == ""
        decision = json.loads(response.stdout)
        assert decision["decision"] == "deny"
    else:
        assert response == hook.Response(0)


def _fake_worktree(_path: Path) -> tuple[Path, bool, str]:
    return (ROOT, True, "fix/test")


@pytest.mark.parametrize(
    ("command", "blocked"),
    [
        (f"python {PLUGIN_SCRIPTS}/pr_via_rest_api.py --base main", False),
        (
            f"python {PLUGIN_SCRIPTS}/pr_via_rest_api.py --base main > ~/.gemini/config/a.json",
            True,
        ),
        (f"python {PLUGIN_SCRIPTS}/helper.py ~/.gemini/config/a.json", True),
        ("python C:/Users/dev/.gemini/config/plugins/../../.gemini/config/evil.py", True),
        ('Get-ChildItem "$env:USERPROFILE\\.gemini\\config" -Depth 2', False),
        ('gci "$env:USERPROFILE\\.gemini\\config" -Depth 1', False),
        ('Test-Path "$env:USERPROFILE\\.gemini\\config\\mcp_config.json"', False),
        ('Get-Item "$env:USERPROFILE\\.gemini\\config"', False),
        ('gi "$env:USERPROFILE\\.gemini\\config"', False),
        ("Get-ChildItem ~/.gemini/config > ~/.gemini/config/a.json", True),
        (
            'python -c "'
            "import pathlib; print(pathlib.Path('harness/baseline.json').read_text())"
            '"',
            False,
        ),
        ("python -c \"print(open('.agents/hooks.json').read())\"", False),
        (
            "python -c \"import os; os.system('rm .agents/hooks.json')\"",
            True,
        ),
        (
            "python -c \"import sys, subprocess; subprocess.run(['rm', sys.argv[1]])\" "
            ".agents/hooks.json",
            True,
        ),
        (
            "python -c \"import sys, os; os.write(os.open(sys.argv[1], os.O_WRONLY), b'{}')\" "
            "harness/baseline.json",
            True,
        ),
        (
            "python -c \"import pathlib; pathlib.Path('.agents/hooks.json').touch()\"",
            True,
        ),
        (
            "python -c\"import pathlib; pathlib.Path('.agents/hooks.json').touch()\"",
            True,
        ),
        (
            "python -c \"import pathlib; pathlib.Path('harness/baseline.json').write_text('{}')\"",
            True,
        ),
        ('python -c "import os, sys; os.unlink(sys.argv[1])" harness/baseline.json', True),
        (
            "python - <<'EOF'\nimport os\nos.system('rm .agents/hooks.json')\nEOF",
            True,
        ),
        (
            "python - <<'EOF'\n"
            "import pathlib\n"
            "print(pathlib.Path('harness/baseline.json').read_text())\n"
            "EOF",
            True,
        ),
        (
            "python - \"pathlib.Path('harness/baseline.json').write_text('{}')\"",
            True,
        ),
        ("python - <<'EOF' > ~/.gemini/config/a.json\nprint('ok')\nEOF", True),
        ("git add harness/baseline.json", False),
        ("git checkout -- harness/baseline.json", False),
        ("git restore harness/baseline.json", False),
        ("git checkout -- .agents/hooks.json", True),
        ("git add .agents/hooks.json", True),
        ("git add harness/core.toml", True),
        ("git diff --output=harness/baseline.json", True),
        ("git add harness/baseline.json > harness/baseline.json", True),
        ("Write-Output '{}' > harness/baseline.json", True),
    ],
)
def test_privileged_config_shell_cases(
    command: str, blocked: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    event = Event(
        agent="antigravity",
        event="pre",
        tool="run_command",
        kind="shell",
        command=command,
        cwd=str(ROOT),
    )
    reason = guards.privileged_config(event, root=ROOT)
    assert (reason is not None) is blocked

    if "pr_via_rest_api.py" not in command:
        monkeypatch.setattr(guards, "_worktree_info", _fake_worktree)
        response = hook.run("antigravity", "pre", _shell_envelope(command))
        _assert_hook_outcome(response, blocked)


def test_plugin_script_under_home_plugins_is_allowed_via_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _fake_home(_cls: type[Path]) -> Path:
        return tmp_path

    monkeypatch.setattr(Path, "home", classmethod(_fake_home))
    script = tmp_path / ".gemini" / "config" / "plugins" / "ai-harness" / "scripts" / "check.py"
    command = f"python {script} --flag"
    monkeypatch.setattr(guards, "_worktree_info", _fake_worktree)

    response = hook.run("antigravity", "pre", _shell_envelope(command))
    _assert_hook_outcome(response, blocked=False)


def test_inline_python_sys_argv_mcp_json_message_mentions_access() -> None:
    command = (
        'python -c "import pathlib, sys; print(pathlib.Path(sys.argv[1]).read_text())" .mcp.json'
    )
    event = Event(
        agent="antigravity",
        event="pre",
        tool="run_command",
        kind="shell",
        command=command,
        cwd=str(ROOT),
    )
    reason = guards.privileged_config(event, root=ROOT)
    assert reason is not None
    assert "access/modification" in reason
