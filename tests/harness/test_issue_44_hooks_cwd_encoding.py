"""Regression tests for Issue #44: Claude hook CWD resolution and Windows cp1252 encoding."""

from __future__ import annotations

import io
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import config
import dialect
import hook
import pytest
import verify
from config_fixtures import write_core
from verify import RunResult

CLAUDE_SETTINGS_TEMPLATE = config.REPO_ROOT / "harness" / "templates" / "settings.claude.json"


class _FakeStdin:
    def __init__(self, data: bytes) -> None:
        self.buffer = io.BytesIO(data)


def _wrap_cp1252_stdio(monkeypatch: pytest.MonkeyPatch) -> tuple[io.BytesIO, io.BytesIO]:
    stdout_buf = io.BytesIO()
    stderr_buf = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(stdout_buf, encoding="cp1252"))
    monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(stderr_buf, encoding="cp1252"))
    return stdout_buf, stderr_buf


def _load_claude_settings_template() -> dict[str, object]:
    return cast(dict[str, object], json.loads(CLAUDE_SETTINGS_TEMPLATE.read_text(encoding="utf-8")))


def test_claude_settings_template_anchors_hooks_to_project_dir() -> None:
    data = _load_claude_settings_template()
    dotdir_data = dialect.get_dialect("claude").rewrite_doc_for_layout(data, config.DOTDIR_LAYOUT)

    for label, doc, expected_cli in (
        ("source", data, "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py"),
        ("dotdir", dotdir_data, "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py"),
    ):
        hooks = cast(dict[str, list[dict[str, Any]]], doc["hooks"])
        for event in ("PreToolUse", "PostToolUse", "SessionStart", "Stop"):
            groups = hooks[event]
            assert groups, f"missing hook groups for {event} ({label})"
            commands = [entry["command"] for group in groups for entry in group["hooks"]]
            assert any(expected_cli in cmd for cmd in commands), (
                f"{event} ({label}) hook command is not anchored to {expected_cli}: {commands}"
            )


def test_claude_hook_command_resolves_from_subfolder_cwd(tmp_path: Path) -> None:
    subfolder = tmp_path / "reports" / "relatorio-bi"
    subfolder.mkdir(parents=True)
    source_data = _load_claude_settings_template()
    dotdir_data = dialect.get_dialect("claude").rewrite_doc_for_layout(
        source_data, config.DOTDIR_LAYOUT
    )

    for layout, doc in (
        (config.SOURCE_LAYOUT, source_data),
        (config.DOTDIR_LAYOUT, dotdir_data),
    ):
        cli_path = tmp_path / layout.runtime_rel / "cli.py"
        cli_path.parent.mkdir(parents=True, exist_ok=True)
        cli_path.write_text(
            "import sys\nprint('OK:' + ' '.join(sys.argv[1:]))\n",
            encoding="utf-8",
        )
        hooks = cast(dict[str, list[dict[str, Any]]], doc["hooks"])
        raw_cmd = str(hooks["PreToolUse"][0]["hooks"][0]["command"])
        expanded = raw_cmd.replace("${CLAUDE_PROJECT_DIR}", tmp_path.as_posix())
        argv = shlex.split(expanded)
        argv[0] = sys.executable

        completed = subprocess.run(
            argv,
            cwd=subfolder,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert completed.returncode == 0
        assert completed.stdout.strip() == "OK:hook pre --agent claude"


def test_verify_subprocess_sets_pythonutf8_and_handles_unicode(tmp_path: Path) -> None:
    result = verify.subprocess_runner(
        [
            sys.executable,
            "-c",
            "import os; print(os.environ.get('PYTHONUTF8', '')); print('\\u2713')",
        ],
        10,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    lines = result.output.splitlines()
    assert lines[0] == "1"
    assert lines[1] == "\u2713"


def test_verify_main_cp1252_does_not_raise_unicode_encode_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_core(tmp_path)
    cfg_path = tmp_path / "harness.toml"
    cfg_path.write_text(
        '[[gates]]\nname = "u"\ncommand = ["python", "u"]\nhint = "h"\ngroup = "stack"\n',
        encoding="utf-8",
    )
    stdout_buf, _ = _wrap_cp1252_stdio(monkeypatch)

    def _runner(_cmd: object, _timeout: int) -> RunResult:
        return RunResult(1, "failed \u2713 \U0001f680")

    code = verify.main([], runner=_runner, config_path=cfg_path, root=tmp_path)
    sys.stdout.flush()

    assert code == 1
    assert b"\\u2713" in stdout_buf.getvalue()


def test_hook_main_cp1252_escapes_stdout_and_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    stdout_buf, stderr_buf = _wrap_cp1252_stdio(monkeypatch)
    monkeypatch.setattr(sys, "stdin", _FakeStdin(b"{}"))

    def _fake_run(*_args: object, **_kwargs: object) -> hook.Response:
        return hook.Response(1, stdout="out \u2713", stderr="err \u2713 \U0001f680")

    monkeypatch.setattr(hook, "run", _fake_run)

    code = hook.main(["pre", "--agent", "antigravity"])
    sys.stdout.flush()
    sys.stderr.flush()

    assert code == 1
    assert b"out \\u2713" in stdout_buf.getvalue()
    assert b"err \\u2713" in stderr_buf.getvalue()


def test_hook_main_cp1252_session_start_with_unicode_notice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stdout_buf, stderr_buf = _wrap_cp1252_stdio(monkeypatch)
    payload_bytes = json.dumps({"session_id": "s-44", "cwd": "."}).encode("utf-8")
    monkeypatch.setattr(sys, "stdin", _FakeStdin(payload_bytes))
    orig_handle = hook.handle_session_start

    def _fake_handle(
        event: hook.Event,
        _notice: hook.NoticeFn = hook.default_config_notice,
        *,
        compact_context: str = "",
    ) -> hook.Response:
        return orig_handle(event, lambda: "aviso \u2713", compact_context=compact_context)

    monkeypatch.setattr(hook, "handle_session_start", _fake_handle)

    code = hook.main(["session-start", "--agent", "antigravity"])
    sys.stdout.flush()
    sys.stderr.flush()

    assert code == 0
    assert stderr_buf.getvalue() == b""
    assert b"\\u2713" in stdout_buf.getvalue()
