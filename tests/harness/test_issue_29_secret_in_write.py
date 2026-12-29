"""Regression tests for Issue #29: secret_in_write scoping and explicit synthetic mocks.

All credential-like strings are constructed via runtime concatenation so this file never
triggers the secret scanner itself.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import check_secrets
import guards
import payload
import pytest
from payload import Event

REPO_ROOT = guards.REPO_ROOT
GENERIC_KEY = "api" + "_key"
GENERIC_VAL = "unlisted" + "_secret_value_99"
GITHUB_TOK = "ghp" + "_" + "a" * 36
OPENAI_TOK = "sk-" + "aB3dE6gH9jK2mN5pQ8sT1vW4yZ7cF0iL"
BEARER_HDR = "Bear" + "er " + "abcDEF1234567890ghij"
URL_PASS = "post" + "gres://user:" + "mock-pass1234" + "@db.example.com/app"


def _envelope(tool: str, args: dict[str, object]) -> str:
    return json.dumps(
        {
            "toolCall": {"name": tool, "args": args},
            "conversationId": "conv-29",
            "workspacePaths": [str(REPO_ROOT)],
        }
    )


@pytest.mark.parametrize("tool", ["send_message", "post_message", "exit_plan_mode"])
def test_internal_conversation_tools_allow_generic_assignment_prose(tool: str) -> None:
    prose = json.dumps({GENERIC_KEY: GENERIC_VAL, "note": "summary"})
    event = payload.parse("antigravity", "pre", _envelope(tool, {"Message": prose}))

    assert event.kind == "other"
    assert prose in event.content
    assert guards.secret_in_write(event) is None


@pytest.mark.parametrize(
    ("tool", "secret"),
    [
        ("send_message", GITHUB_TOK),
        ("post_message", OPENAI_TOK),
        ("exit_plan_mode", BEARER_HDR),
    ],
)
def test_internal_conversation_tools_still_block_high_confidence_secrets(
    tool: str, secret: str
) -> None:
    event = payload.parse("antigravity", "pre", _envelope(tool, {"Message": "val=" + secret}))

    assert guards.secret_in_write(event) is not None


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("update_steps", {"steps": [{"title": "Run tests", "status": "in_progress"}]}),
        ("update_focus", {"focus": "Inspecting " + GENERIC_KEY + " handling"}),
    ],
)
def test_ui_control_tools_do_not_extract_content_in_payload_parse(
    tool: str, args: dict[str, object]
) -> None:
    event = payload.parse("antigravity", "pre", _envelope(tool, args))

    assert event.kind == "other"
    assert event.content == ""
    assert guards.secret_in_write(event) is None


@pytest.mark.parametrize(
    "prefix",
    ["mock-", "fake-", "test-", "dummy-", "synthetic-"],
)
def test_synthetic_mock_values_pass_on_write_and_subagent_generic_assignments(
    prefix: str,
) -> None:
    val = prefix + "credential_1234"
    line = GENERIC_KEY + ' = "' + val + '"\n'
    write_ev = Event("antigravity", "pre", "write_file", "write", ("src/a.py",), line)
    sub_ev = Event("antigravity", "pre", "invoke_subagent", "subagent", (), line)

    assert guards.secret_in_write(write_ev) is None
    assert guards.secret_in_write(sub_ev) is None


@pytest.mark.parametrize(
    "line",
    [
        GENERIC_KEY + ' = "' + GITHUB_TOK + '"\n',
        GENERIC_KEY + ' = "' + OPENAI_TOK + '"\n',
        "auth = '" + BEARER_HDR + "'\n",
        "dsn = '" + URL_PASS + "'\n",
        "auth = '" + "Bear" + "er " + "mock-bearer1234567890" + "'\n",
    ],
)
def test_synthetic_mock_never_exempts_high_confidence_rules(line: str) -> None:
    write_ev = Event("antigravity", "pre", "write_file", "write", ("src/a.py",), line)
    sub_ev = Event("antigravity", "pre", "invoke_subagent", "subagent", (), line)

    assert guards.secret_in_write(write_ev) is not None
    assert guards.secret_in_write(sub_ev) is not None
    assert check_secrets.scan_text(line, "src/a.py") != []


def test_plugin_check_secrets_is_identical_to_scripts_harness(tmp_path: Path) -> None:
    from kuara import _build_backend

    harness_bytes = (REPO_ROOT / "scripts" / "harness" / "check_secrets.py").read_bytes()
    assert not (REPO_ROOT / "plugin" / "scripts" / "check_secrets.py").exists()

    wheel_path = tmp_path / _build_backend.build_wheel(str(tmp_path))
    with zipfile.ZipFile(wheel_path, "r") as zf:
        assert zf.read("kuara/_kit/plugin/scripts/check_secrets.py") == harness_bytes
