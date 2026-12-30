"""Tests for the ai-agents pack hybrid gate (check_ai_agents.py)."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol, cast

import config
import pytest
import verify

SCRIPT_PATH = (
    config.REPO_ROOT / "harness" / "packs" / "ai-agents" / "scripts" / "check_ai_agents.py"
)


class _RunnerProto(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


class _AiAgentsModule(Protocol):
    def resolve_node_binary(
        self,
        name: str,
        root: Path,
        *,
        which: Callable[[str], str | None] | None = None,
        is_windows: bool | None = None,
    ) -> str | None: ...

    def main(
        self,
        argv: Sequence[str] | None = None,
        *,
        which: Callable[[str], str | None] | None = None,
        runner: _RunnerProto | None = None,
    ) -> int: ...


def _load_module() -> _AiAgentsModule:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("check_ai_agents", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_ai_agents"] = module
    spec.loader.exec_module(module)
    return cast(_AiAgentsModule, module)


def _no_which(_name: str) -> str | None:
    return None


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _valid_tool(name: str = "search_docs") -> dict[str, object]:
    return {
        "name": name,
        "description": "Search approved internal documents with ACL pre-filtering.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    }


def test_ai_agents_pack_registers_sanity_gate() -> None:
    pack = config.load_pack(config.REPO_ROOT, "ai-agents")
    gates = {gate.name: gate for gate in pack.gates}

    assert tuple(gates) == ("ai-agents-sanity",)
    gate = gates["ai-agents-sanity"]
    assert gate.group == "stack"
    assert gate.fast is True
    assert gate.timeout == 300
    assert (
        gate.requires_glob
        == "**/promptfooconfig.*, **/tools*.json, **/*.tools.json, **/*.agent.json"
    )
    assert gate.command == ("python", "harness/packs/ai-agents/scripts/check_ai_agents.py")
    assert any(
        word in gate.hint.lower()
        for word in ("corrija", "schema", "segredos", "ai-agents", "violac")
    )


@pytest.mark.parametrize(
    ("rel_path", "should_run"),
    [
        ("README.md", False),
        ("src/agent.py", False),
        ("package.json", False),
        ("promptfooconfig.yaml", True),
        ("evals/promptfooconfig.json", True),
        ("tools.json", True),
        ("src/tools.v2.json", True),
        ("agents/support.tools.json", True),
        ("agents/planner.agent.json", True),
    ],
)
def test_ai_agents_sanity_skip_reason_follows_requires_glob(
    tmp_path: Path, rel_path: str, should_run: bool
) -> None:
    pack = config.load_pack(config.REPO_ROOT, "ai-agents")
    gate = next(g for g in pack.gates if g.name == "ai-agents-sanity")
    _write(tmp_path / rel_path, "{}\n")

    reason = verify.skip_reason(gate, tmp_path)

    if should_run:
        assert reason is None
    else:
        assert reason is not None


def test_resolve_node_binary_windows_and_posix_order(tmp_path: Path) -> None:
    mod = _load_module()
    bin_dir = tmp_path / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    cmd_bin = bin_dir / "promptfoo.cmd"
    exe_bin = bin_dir / "promptfoo.exe"
    posix_bin = bin_dir / "promptfoo"
    exe_bin.write_text("", encoding="utf-8")
    posix_bin.write_text("", encoding="utf-8")
    cmd_bin.write_text("", encoding="utf-8")

    assert mod.resolve_node_binary("promptfoo", tmp_path, which=_no_which, is_windows=True) == str(
        cmd_bin.resolve()
    )
    assert mod.resolve_node_binary("promptfoo", tmp_path, which=_no_which, is_windows=False) == str(
        posix_bin.resolve()
    )

    cmd_bin.unlink()
    assert mod.resolve_node_binary("promptfoo", tmp_path, which=_no_which, is_windows=True) == str(
        exe_bin.resolve()
    )


def test_resolve_node_binary_rejects_escaping_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    bin_dir = project / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    outside = tmp_path / "outside.cmd"
    outside.write_text("@echo off\n", encoding="utf-8")
    link = bin_dir / "promptfoo.cmd"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        link.write_text("", encoding="utf-8")
        real_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == link:
                return real_resolve(outside, strict=strict)
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    assert mod.resolve_node_binary("promptfoo", project, which=_no_which, is_windows=True) is None
    assert (
        mod.resolve_node_binary(
            "promptfoo",
            project,
            which=lambda name: f"/usr/bin/{name}",
            is_windows=True,
        )
        == "/usr/bin/promptfoo"
    )


@pytest.mark.parametrize(
    "config_name",
    [
        "promptfooconfig.yaml",
        "promptfooconfig.yml",
        "promptfooconfig.json",
        "promptfooconfig.js",
        "promptfooconfig.mjs",
        "promptfooconfig.cjs",
    ],
)
def test_prefer_binary_runs_promptfoo_when_local_binary_and_config_exist(
    tmp_path: Path, config_name: str
) -> None:
    mod = _load_module()
    bin_dir = tmp_path / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    local_bin = bin_dir / ("promptfoo.cmd" if os.name == "nt" else "promptfoo")
    local_bin.write_text("", encoding="utf-8")
    config_file = _write(tmp_path / config_name, "description: smoke\n")
    _write(tmp_path / "tools.json", json.dumps([_valid_tool()]))

    calls: list[tuple[list[str], Path, int]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append((list(argv), cwd, timeout))
        return subprocess.CompletedProcess(list(argv), 0, stdout="eval ok\n", stderr="")

    rc = mod.main(["--root", str(tmp_path)], which=_no_which, runner=fake_runner)

    assert rc == 0
    assert calls == [
        (
            [
                str(local_bin.resolve()),
                "eval",
                "--no-progress-bar",
                "-c",
                str(config_file.resolve()),
            ],
            tmp_path.resolve(),
            240,
        )
    ]


def test_prefer_binary_rejects_escaping_promptfooconfig_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    bin_dir = project / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    local_bin = bin_dir / ("promptfoo.cmd" if os.name == "nt" else "promptfoo")
    local_bin.write_text("", encoding="utf-8")
    outside_cfg = tmp_path / "outside.yaml"
    outside_cfg.write_text("description: external\n", encoding="utf-8")
    link = project / "promptfooconfig.yaml"
    try:
        os.symlink(outside_cfg, link)
    except (OSError, NotImplementedError):
        link.write_text("description: external\n", encoding="utf-8")
        real_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == link:
                return real_resolve(outside_cfg, strict=strict)
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    _write(project / "tools.json", json.dumps([_valid_tool()]))
    calls: list[list[str]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(["--root", str(project)], which=_no_which, runner=fake_runner)
    out = capsys.readouterr().out

    assert rc == 0
    assert calls == []
    assert "[ai-agents-sanity] INFO: promptfoo skipped" in out


def test_prefer_binary_skips_promptfoo_when_config_absent_and_runs_stdlib(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "tools.json", json.dumps([_valid_tool()]))
    calls: list[list[str]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/promptfoo" if name == "promptfoo" else None,
        runner=fake_runner,
    )
    out = capsys.readouterr().out

    assert rc == 0
    assert calls == []
    assert "[ai-agents-sanity] INFO: promptfoo skipped" in out


def test_prefer_binary_skips_promptfoo_when_binary_absent_and_runs_stdlib(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "promptfooconfig.yaml", "description: eval\n")
    _write(tmp_path / "tools.json", json.dumps([_valid_tool()]))
    calls: list[list[str]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(["--root", str(tmp_path)], which=_no_which, runner=fake_runner)
    out = capsys.readouterr().out

    assert rc == 0
    assert calls == []
    assert "[ai-agents-sanity] INFO: promptfoo skipped" in out


@pytest.mark.parametrize(
    "exc",
    [
        subprocess.TimeoutExpired(cmd=["promptfoo"], timeout=240),
        OSError("permission denied"),
    ],
)
def test_prefer_binary_returns_one_on_promptfoo_timeout_or_oserror(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], exc: BaseException
) -> None:
    mod = _load_module()
    _write(tmp_path / "promptfooconfig.yaml", "description: eval\n")
    _write(tmp_path / "tools.json", json.dumps([_valid_tool()]))

    def failing_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        raise exc

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/promptfoo" if name == "promptfoo" else None,
        runner=failing_runner,
    )
    err = capsys.readouterr().err

    assert rc == 1
    assert "[ai-agents-sanity] ERROR:" in err


def test_prefer_binary_returns_one_on_promptfoo_nonzero_exit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "promptfooconfig.yaml", "description: eval\n")

    def failing_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(argv), 1, stdout="", stderr="eval assertion failed")

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/promptfoo" if name == "promptfoo" else None,
        runner=failing_runner,
    )
    err = capsys.readouterr().err

    assert rc == 1
    assert "promptfoo" in err
    assert "eval assertion failed" in err


def test_default_runner_uses_shell_false_and_timeout_240_never_npx(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    _write(tmp_path / "promptfooconfig.yaml", "description: eval\n")
    seen: list[tuple[list[str], Path | str | None, bool, int | None]] = []

    def fake_subprocess_run(
        argv: Sequence[str],
        *,
        cwd: Path | str | None = None,
        capture_output: bool = False,
        text: bool = False,
        encoding: str | None = None,
        errors: str | None = None,
        shell: bool = False,
        timeout: int | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        seen.append((list(argv), cwd, shell, timeout))
        assert capture_output is True
        assert text is True
        assert check is False
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/promptfoo" if name == "promptfoo" else None,
    )

    assert rc == 0
    assert len(seen) == 1
    argv, _, shell, timeout = seen[0]
    assert shell is False
    assert timeout == 240
    assert argv[0] == "/usr/bin/promptfoo"
    joined = " ".join(argv)
    assert "npx" not in joined
    assert "@" + "latest" not in joined


@pytest.mark.parametrize(
    ("rel_path", "payload"),
    [
        ("tools.json", [_valid_tool("read_docs")]),
        ("mcp.tools.json", {"tools": [_valid_tool("search_index")]}),
        (
            "single.tools.json",
            {
                "name": "fetch_ticket",
                "description": "Fetch support ticket metadata.",
                "parameters": {"type": "object", "properties": {}},
            },
        ),
        (
            "agents/planner.agent.json",
            {
                "name": "planner-agent",
                "description": "Plans tasks safely using read-only context.",
                "tools": [_valid_tool("list_specs")],
            },
        ),
        (
            "agents/minimal.agent.json",
            {
                "name": "minimal-agent",
                "description": "Single agent manifest without embedded tool array.",
            },
        ),
    ],
)
def test_stdlib_static_accepts_valid_tool_and_agent_shapes(
    tmp_path: Path, rel_path: str, payload: object
) -> None:
    mod = _load_module()
    _write(tmp_path / rel_path, json.dumps(payload, indent=2))

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)

    assert rc == 0


def test_stdlib_static_rejects_invalid_json_with_file_line_and_rule(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "tools.json", '{\n  "name": "broken",\n  "description": \n}\n')

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tools.json:4: [invalid-json]" in out


@pytest.mark.parametrize(
    ("rel_path", "payload", "expected_rule"),
    [
        (
            "tools.json",
            [{"description": "Missing name", "parameters": {"type": "object"}}],
            "schema-missing-name",
        ),
        (
            "tools.json",
            [{"name": "   ", "description": "Empty name", "inputSchema": {"type": "object"}}],
            "schema-missing-name",
        ),
        (
            "tools.json",
            [{"name": "no_desc", "description": "", "parameters": {"type": "object"}}],
            "schema-missing-description",
        ),
        (
            "tools.json",
            [{"name": "no_schema", "description": "Valid description"}],
            "schema-missing-parameters",
        ),
        (
            "mcp.tools.json",
            {"tools": [{"name": "bad_schema", "description": "Valid", "inputSchema": ["invalid"]}]},
            "schema-invalid-parameters",
        ),
        (
            "agents/bad.agent.json",
            {"name": "", "description": "Agent with empty name"},
            "schema-missing-name",
        ),
    ],
)
def test_stdlib_static_rejects_invalid_tool_and_agent_schemas(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    rel_path: str,
    payload: object,
    expected_rule: str,
) -> None:
    mod = _load_module()
    _write(tmp_path / rel_path, json.dumps(payload, indent=2))

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert f"{rel_path}:" in out
    assert f"[{expected_rule}]" in out


def test_stdlib_static_rejects_prohibited_command_and_secret_patterns(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    npx_cmd = "npx" + " -y @modelcontextprotocol/server-memory"
    latest_pkg = "mcp-server" + "@" + "latest"
    shell_flag = "subprocess.run(cmd, " + "shell" + "=True)"
    fake_openai = "sk" + "-" + "A" * 36
    fake_github = "ghp" + "_" + "B" * 36

    payload = [
        {
            "name": "mcp_runner",
            "description": f"Launches {npx_cmd} and {latest_pkg}",
            "inputSchema": {
                "type": "object",
                "properties": {"cmd": {"type": "string", "example": shell_flag}},
            },
            "env": {"OPENAI_API_KEY": fake_openai, "GITHUB_TOKEN": fake_github},
        }
    ]
    _write(tmp_path / "tools.json", json.dumps(payload, indent=2))

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tools.json:" in out
    assert "[unsafe-npx-yes]" in out
    assert "[unsafe-latest-tag]" in out
    assert "[unsafe-shell-true]" in out
    assert "[literal-secret]" in out
    assert fake_openai not in out
    assert fake_github not in out


def test_stdlib_static_ignores_node_modules_venv_git_and_escaping_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    _write(project / "tools.json", json.dumps([_valid_tool()]))
    for ignored in ("node_modules", ".venv", ".git"):
        _write(project / ignored / "bad.tools.json", "{invalid json")

    outside_tools = tmp_path / "outside.tools.json"
    outside_tools.write_text("{invalid json", encoding="utf-8")
    link = project / "linked.tools.json"
    try:
        os.symlink(outside_tools, link)
    except (OSError, NotImplementedError):
        link.write_text("{invalid json", encoding="utf-8")
        real_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == link:
                return real_resolve(outside_tools, strict=strict)
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    rc = mod.main(["--root", str(project)], which=_no_which)

    assert rc == 0
