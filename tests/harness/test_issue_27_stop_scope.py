"""Tests for Stop hook session-mutation scoping and invalid-config continuation cap."""

import json
from pathlib import Path

import hook
import pytest


def _session_start_payload(session: str = "s-scope") -> str:
    return json.dumps(
        {
            "conversationId": session,
            "hookEventName": "SessionStart",
            "cwd": "/workspace/repo",
        }
    )


def _stop_payload(
    session: str = "s-scope",
    reason: str = "model_stop",
    *,
    fully_idle: bool | None = None,
) -> str:
    payload: dict[str, object] = {
        "conversationId": session,
        "terminationReason": reason,
        "workspacePaths": ["/workspace/repo"],
    }
    if fully_idle is not None:
        payload["fullyIdle"] = fully_idle
    return json.dumps(payload)


def _pre_payload(tool: str, args: dict[str, object], session: str = "s-scope") -> str:
    return json.dumps(
        {
            "conversationId": session,
            "toolCall": {"name": tool, "args": args},
        }
    )


def _run_pre(
    tool: str, args: dict[str, object], state_dir: Path, session: str = "s-scope"
) -> hook.Response:
    return hook.run(
        "antigravity",
        "pre",
        _pre_payload(tool, args, session=session),
        guards_seq=(),
        confirm_guards_seq=(),
        state_dir=state_dir,
    )


def _start_session(state_dir: Path, session: str = "s-scope") -> hook.Response:
    return hook.run(
        "antigravity",
        "session-start",
        _session_start_payload(session=session),
        state_dir=state_dir,
        notice_fn=lambda: None,
    )


class _SpyVerify:
    def __init__(self, *results: tuple[bool, str]) -> None:
        self.results = list(results)
        self.calls = 0

    def __call__(self) -> tuple[bool, str]:
        self.calls += 1
        return self.results.pop(0) if self.results else (True, "ALL GATES PASSED")


def _stop(
    verify: _SpyVerify,
    state_dir: Path,
    session: str = "s-scope",
    *,
    has_changes: bool = True,
    has_changes_fn: hook.HasChangesFn | None = None,
    tamper_msg: str | None = None,
    reason: str = "model_stop",
    fully_idle: bool | None = None,
) -> hook.Response:
    return hook.run(
        "antigravity",
        "stop",
        _stop_payload(session=session, reason=reason, fully_idle=fully_idle),
        verify_fn=verify,
        state_dir=state_dir,
        tamper_fn=lambda: tamper_msg,
        has_changes_fn=has_changes_fn if has_changes_fn is not None else (lambda: has_changes),
    )


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("read_file", {"Path": "README.md"}),
        (
            "invoke_subagent",
            {"TypeName": "research", "Role": "Reader", "Prompt": "Inspect hook.py"},
        ),
        ("run_command", {"CommandLine": "git diff"}),
        ("run_command", {"CommandLine": "git status"}),
        ("run_command", {"CommandLine": "git -C sub log -n 5"}),
        ("run_command", {"CommandLine": "git branch --show-current"}),
        ("run_command", {"CommandLine": "git ls-files"}),
        ("run_command", {"CommandLine": "git check-ignore -v .env"}),
        ("run_command", {"CommandLine": "pytest tests/harness/test_hook.py -q"}),
        ("run_command", {"CommandLine": "ruff check ."}),
        ("run_command", {"CommandLine": "ruff format --check ."}),
        ("run_command", {"CommandLine": "pyright"}),
        ("run_command", {"CommandLine": "uv run pytest -q"}),
        ("run_command", {"CommandLine": "python scripts/harness/verify.py --fast"}),
        ("run_command", {"CommandLine": "python scripts/harness/validate_spec.py --all"}),
        ("run_command", {"CommandLine": "python scripts/harness/check_structure.py"}),
        ("run_command", {"CommandLine": "python scripts/harness/doctor.py"}),
        ("run_command", {"CommandLine": "Get-ChildItem scripts/harness | Select-String def"}),
        ("run_command", {"CommandLine": "rg handle_stop scripts/harness"}),
        ("run_command", {"CommandLine": "Test-Path scripts/harness/hook.py"}),
        ("run_command", {"CommandLine": "pytest 2>&1"}),
    ],
)
def test_read_only_session_stops_without_running_verify(
    tool: str, args: dict[str, object], tmp_path: Path
) -> None:
    _start_session(tmp_path)
    pre_resp = _run_pre(tool, args, tmp_path)
    assert pre_resp == hook.Response(0)

    verify = _SpyVerify((False, "GATE FAILED: should not run"))
    response = _stop(verify, tmp_path, has_changes=True)

    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify.calls == 0


def test_write_file_session_runs_verify_continues_on_fail_and_clears_mutated_on_pass(
    tmp_path: Path,
) -> None:
    _start_session(tmp_path)
    _run_pre("write_file", {"Path": "src/app.py", "Content": "x = 1\n"}, tmp_path)

    verify = _SpyVerify((False, "GATE FAILED: ruff-lint"), (True, "ALL GATES PASSED"))
    first_stop = _stop(verify, tmp_path, has_changes=True)
    assert json.loads(first_stop.stdout)["decision"] == "continue"
    assert verify.calls == 1

    second_stop = _stop(verify, tmp_path, has_changes=True)
    assert second_stop == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify.calls == 2

    # Subsequent read-only turn in the same session skips verify because mutated flag is cleared.
    _run_pre("read_file", {"Path": "src/app.py"}, tmp_path)
    follow_up_verify = _SpyVerify((False, "GATE FAILED: should not run"))
    third_stop = _stop(follow_up_verify, tmp_path, has_changes=True)
    assert third_stop == hook.Response(0, json.dumps({"decision": "stop"}))
    assert follow_up_verify.calls == 0


@pytest.mark.parametrize(
    "command",
    [
        "echo hi > out.txt",
        "pytest > out.txt",
        "git diff --output=patch.txt",
        "git log --output=out.txt",
        "git show --output=out.txt",
        "git show -o out.txt",
        "time -o timing.txt pytest -q",
        "git commit -m msg",
        "git branch new-topic",
        "git branch -D old-topic",
        "ruff check --fix .",
        "ruff format .",
        "python scripts/harness/check_tamper.py --update",
        "python scripts/harness/verify.py --fix",
        "python -c \"open('x.txt', 'w')\"",
        "pytest && rm temp.txt",
        "git status $(touch pwned)",
    ],
)
def test_mutating_shell_session_runs_verify_on_stop(command: str, tmp_path: Path) -> None:
    _start_session(tmp_path)
    _run_pre("run_command", {"CommandLine": command}, tmp_path)

    verify = _SpyVerify((False, "GATE FAILED: pytest"))
    response = _stop(verify, tmp_path, has_changes=True)

    assert json.loads(response.stdout)["decision"] == "continue"
    assert verify.calls == 1


def test_denied_pre_write_does_not_mark_session_mutated(tmp_path: Path) -> None:
    _start_session(tmp_path)
    blocked = hook.run(
        "antigravity",
        "pre",
        _pre_payload("write_file", {"Path": "src/app.py", "Content": "x = 1"}),
        guards_seq=(lambda _e: "blocked",),
        confirm_guards_seq=(),
        state_dir=tmp_path,
    )
    assert json.loads(blocked.stdout)["decision"] == "deny"

    verify = _SpyVerify((False, "GATE FAILED"))
    response = _stop(verify, tmp_path, has_changes=True)

    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify.calls == 0


def test_session_start_clears_stale_mutated_flag_only_when_counter_is_zero(
    tmp_path: Path,
) -> None:
    _start_session(tmp_path)
    _run_pre("write_file", {"Path": "src/app.py", "Content": "x = 1"}, tmp_path)

    # New session-start with counter == 0 clears the mutated flag.
    _start_session(tmp_path)
    clean_verify = _SpyVerify((False, "GATE FAILED"))
    assert _stop(clean_verify, tmp_path) == hook.Response(0, json.dumps({"decision": "stop"}))
    assert clean_verify.calls == 0


def test_stop_without_session_start_still_runs_verify(tmp_path: Path) -> None:
    verify = _SpyVerify((False, "GATE FAILED"))
    response = _stop(verify, tmp_path, session="no-start", has_changes=True)

    assert json.loads(response.stdout)["decision"] == "continue"
    assert verify.calls == 1


def test_harness_config_invalid_caps_automatic_continuations_at_one(tmp_path: Path) -> None:
    _start_session(tmp_path)
    _run_pre("write_file", {"Path": "harness.toml", "Content": "[[gates]\n"}, tmp_path)

    verify = _SpyVerify(
        (False, "HARNESS CONFIG INVALID: invalid TOML"),
        (False, "HARNESS CONFIG INVALID: invalid TOML"),
    )
    first = _stop(verify, tmp_path)
    second = _stop(verify, tmp_path)

    first_data = json.loads(first.stdout)
    second_data = json.loads(second.stdout)
    assert first_data["decision"] == "continue"
    assert "1/1" in first_data["reason"]
    assert second_data["decision"] == "stop"
    assert "gave up after 1 automatic" in second_data["reason"]
    assert "HARNESS CONFIG INVALID" in second_data["reason"]
    assert verify.calls == 2


def test_tamper_takes_precedence_over_unmutated_session(tmp_path: Path) -> None:
    _start_session(tmp_path)
    _run_pre("read_file", {"Path": "README.md"}, tmp_path)

    verify = _SpyVerify((True, "ALL GATES PASSED"))
    response = _stop(verify, tmp_path, tamper_msg="Harness tamper baseline violation")

    data = json.loads(response.stdout)
    assert data["decision"] == "stop"
    assert "Harness tamper baseline violation" in data["reason"]
    assert verify.calls == 0


def test_stop_not_idle_still_reports_tamper(tmp_path: Path) -> None:
    _start_session(tmp_path)
    _run_pre("write_file", {"Path": "src/app.py", "Content": "x = 1\n"}, tmp_path)
    counter = tmp_path / "stop-s-scope.count"
    counter.write_text("1", encoding="utf-8")

    verify = _SpyVerify((True, "ALL GATES PASSED"))
    response = _stop(
        verify,
        tmp_path,
        tamper_msg="Harness tamper baseline violation",
        fully_idle=False,
    )

    data = json.loads(response.stdout)
    assert response.code == 0
    assert data == {"decision": "stop", "reason": "Harness tamper baseline violation"}
    assert "Harness tamper baseline violation" in response.stderr
    assert not counter.exists()
    assert verify.calls == 0


def test_stop_not_idle_still_honors_terminal_reason(tmp_path: Path) -> None:
    _start_session(tmp_path)
    _run_pre("write_file", {"Path": "src/app.py", "Content": "x = 1\n"}, tmp_path)
    counter = tmp_path / "stop-s-scope.count"
    counter.write_text("1", encoding="utf-8")

    verify = _SpyVerify((False, "GATE FAILED: should not run"))
    response = _stop(
        verify,
        tmp_path,
        reason="USER_CANCELED",
        fully_idle=False,
    )

    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert not counter.exists()
    assert verify.calls == 0


def test_stop_not_idle_skips_verify_and_preserves_state(tmp_path: Path) -> None:
    _start_session(tmp_path)
    _run_pre("write_file", {"Path": "src/app.py", "Content": "x = 1\n"}, tmp_path)
    counter = tmp_path / "stop-s-scope.count"
    counter.write_text("1", encoding="utf-8")
    mutated_flag = tmp_path / "mutated-s-scope.flag"
    assert mutated_flag.is_file()

    has_changes_calls = 0

    def spy_has_changes() -> bool:
        nonlocal has_changes_calls
        has_changes_calls += 1
        return True

    verify = _SpyVerify((False, "GATE FAILED: should not run"))
    response = _stop(
        verify,
        tmp_path,
        has_changes_fn=spy_has_changes,
        fully_idle=False,
    )

    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify.calls == 0
    assert has_changes_calls == 0
    assert mutated_flag.is_file()
    assert counter.read_text(encoding="utf-8") == "1"


def test_stop_not_idle_then_idle_runs_verify_and_enforces_cap(tmp_path: Path) -> None:
    _start_session(tmp_path)
    _run_pre("write_file", {"Path": "src/app.py", "Content": "x = 1\n"}, tmp_path)
    mutated_flag = tmp_path / "mutated-s-scope.flag"
    counter = tmp_path / "stop-s-scope.count"

    verify = _SpyVerify(
        (False, "GATE FAILED: ruff-lint"),
        (False, "GATE FAILED: ruff-lint"),
        (False, "GATE FAILED: ruff-lint"),
        (True, "ALL GATES PASSED"),
    )

    skipped = _stop(verify, tmp_path, fully_idle=False)
    assert skipped == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify.calls == 0
    assert mutated_flag.is_file()

    first_idle = _stop(verify, tmp_path, fully_idle=True)
    first_data = json.loads(first_idle.stdout)
    assert first_data["decision"] == "continue"
    assert "1/2" in first_data["reason"]
    assert verify.calls == 1

    second_idle = _stop(verify, tmp_path, fully_idle=True)
    second_data = json.loads(second_idle.stdout)
    assert second_data["decision"] == "continue"
    assert "2/2" in second_data["reason"]
    assert verify.calls == 2

    third_idle = _stop(verify, tmp_path, fully_idle=True)
    third_data = json.loads(third_idle.stdout)
    assert third_data["decision"] == "stop"
    assert "gave up after 2 automatic" in third_data["reason"]
    assert verify.calls == 3
    assert mutated_flag.is_file()

    fourth_idle = _stop(verify, tmp_path, fully_idle=True)
    assert fourth_idle == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify.calls == 4
    assert not mutated_flag.exists()
    assert not counter.exists()
