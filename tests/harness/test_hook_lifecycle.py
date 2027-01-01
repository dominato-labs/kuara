"""Stop lifecycle of the dispatcher (scripts/harness/hook.py): verify, continue, give up.

The Antigravity IDE never sends `continuationActive`, so the per-conversation counter in
`state_dir` is the only bound on automatic continuations; these tests pin that contract.
"""

import json
import subprocess
from pathlib import Path
from typing import NoReturn

import hook
import pytest
from payload_fixtures import load, raw

FAIL_REPORT = "GATE FAILED: ruff-lint (exit code 1)"
TERMINAL_REASONS = (
    "USER_CANCELED",
    "ERROR",
    "error",
    "MAX_INVOCATIONS",
    "MAX_FORCED_INVOCATIONS",
    "MAX_TOKEN_BUDGET_EXCEEDED",
    "max_steps_exceeded",
    "TERMINAL_STEP_TYPE",
    "TERMINAL_CUSTOM_HOOK",
    "INJECTED_RESPONSE",
)


class FakeVerify:
    def __init__(self, *results: bool) -> None:
        self.results = list(results)
        self.calls = 0

    def __call__(self) -> tuple[bool, str]:
        self.calls += 1
        ok = self.results.pop(0) if self.results else True
        return ok, "ALL GATES PASSED" if ok else FAIL_REPORT


def stop_payload(
    session: str = "s1", reason: str = "model_stop", active: bool | None = None
) -> str:
    data: dict[str, object] = {**load("antigravity", "stop"), "conversationId": session}
    data["terminationReason"] = reason
    if active is not None:
        data["continuationActive"] = active
    return json.dumps(data)


def stop(
    verify: FakeVerify,
    state: Path,
    raw_payload: str | None = None,
    has_changes_fn: hook.HasChangesFn = lambda: True,
) -> hook.Response:
    body = stop_payload() if raw_payload is None else raw_payload
    return hook.run(
        "antigravity",
        "stop",
        body,
        verify_fn=verify,
        state_dir=state,
        # Exercise Stop in a temporary project with the real tamper check.
        repo_root=state.parent,
        has_changes_fn=has_changes_fn,
    )


def decision(response: hook.Response) -> str:
    assert response.code == 0
    return str(json.loads(response.stdout)["decision"])


def test_passing_verify_lets_the_session_stop(tmp_path: Path) -> None:
    verify = FakeVerify(True)

    response = stop(verify, tmp_path)

    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify.calls == 1
    assert list(tmp_path.iterdir()) == []


def test_failing_verify_continues_with_the_report(tmp_path: Path) -> None:
    response = stop(FakeVerify(False), tmp_path)

    data = json.loads(response.stdout)
    assert data["decision"] == "continue"
    assert FAIL_REPORT in data["reason"]
    assert "1/2" in data["reason"]


def test_continuations_are_capped_then_the_failure_is_reported(tmp_path: Path) -> None:
    verify = FakeVerify(False, False, False)

    first = stop(verify, tmp_path)
    second = stop(verify, tmp_path)
    third = stop(verify, tmp_path)

    assert [decision(first), decision(second), decision(third)] == ["continue", "continue", "stop"]
    assert "2/2" in json.loads(second.stdout)["reason"]
    final = json.loads(third.stdout)
    assert final["decision"] == "stop"
    assert "gave up after 2 automatic attempts" in final["reason"]
    assert FAIL_REPORT in final["reason"]
    assert "gave up after 2 automatic attempts" in third.stderr
    assert FAIL_REPORT in third.stderr
    assert verify.calls == 3


def test_giving_up_does_not_restart_the_continuation_cycle(tmp_path: Path) -> None:
    verify = FakeVerify(False, False, False, False, False)

    decisions = [stop(verify, tmp_path) for _ in range(5)]

    assert [decision(r) == "continue" for r in decisions] == [True, True, False, False, False]
    assert verify.calls == 5


def test_continuation_active_false_does_not_reset_the_counter(tmp_path: Path) -> None:
    verify = FakeVerify(False, False, False, False)
    ide = stop_payload(active=False)
    cli_continuation = stop_payload(reason="NO_TOOL_CALL", active=True)

    decisions = [decision(stop(verify, tmp_path, body)) for body in (ide, ide, ide, ide)]
    after_cli = decision(stop(FakeVerify(False), tmp_path, cli_continuation))

    assert decisions == ["continue", "continue", "stop", "stop"]
    assert after_cli == "stop"


def test_passing_verify_resets_the_counter(tmp_path: Path) -> None:
    verify = FakeVerify(False, False, True, False)
    for _ in range(3):
        stop(verify, tmp_path)

    again = stop(verify, tmp_path)

    assert decision(again) == "continue"
    assert "1/2" in json.loads(again.stdout)["reason"]


def test_passing_verify_after_giving_up_restarts_the_cycle(tmp_path: Path) -> None:
    verify = FakeVerify(False, False, False, True, False)

    decisions = [decision(stop(verify, tmp_path)) for _ in range(5)]

    assert decisions == ["continue", "continue", "stop", "stop", "continue"]


@pytest.mark.parametrize("reason", TERMINAL_REASONS)
def test_terminal_reason_stops_immediately_without_verify(reason: str, tmp_path: Path) -> None:
    verify = FakeVerify(False)

    response = stop(verify, tmp_path, stop_payload(reason=reason, active=True))

    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify.calls == 0


def test_dispatcher_terminal_reasons_match_adr_0013() -> None:
    assert frozenset(TERMINAL_REASONS) == hook.TERMINAL_REASONS
    assert "model_stop" not in hook.TERMINAL_REASONS
    assert "NO_TOOL_CALL" not in hook.TERMINAL_REASONS


def test_terminal_reason_ends_the_chain_and_clears_the_counter(tmp_path: Path) -> None:
    verify = FakeVerify(False, False, False)
    stop(verify, tmp_path)
    stop(verify, tmp_path)

    canceled = stop(verify, tmp_path, stop_payload(reason="USER_CANCELED"))
    next_turn = stop(verify, tmp_path)

    assert decision(canceled) == "stop"
    assert decision(next_turn) == "continue"
    assert "1/2" in json.loads(next_turn.stdout)["reason"]


@pytest.mark.parametrize("name", ["stop", "stop_cli_continuation"])
def test_normal_model_endings_run_verify(name: str, tmp_path: Path) -> None:
    verify = FakeVerify(False)

    response = stop(verify, tmp_path, raw("antigravity", name))

    assert verify.calls == 1
    assert decision(response) == "continue"


def test_counters_are_isolated_per_conversation(tmp_path: Path) -> None:
    verify = FakeVerify(False, False, False)
    stop(verify, tmp_path, stop_payload(session="a"))
    stop(verify, tmp_path, stop_payload(session="a"))

    other = stop(verify, tmp_path, stop_payload(session="b"))

    assert decision(other) == "continue"
    assert "1/2" in json.loads(other.stdout)["reason"]


def test_counter_file_stays_inside_the_state_dir(tmp_path: Path) -> None:
    state = tmp_path / "state"

    stop(FakeVerify(False), state, stop_payload(session="../../escape\\x"))

    files = list(state.iterdir())
    assert len(files) == 1
    assert files[0].parent == state
    assert not (tmp_path / "escape").exists()


def test_corrupt_counter_file_counts_as_zero(tmp_path: Path) -> None:
    stop(FakeVerify(False), tmp_path)
    counter = next(tmp_path.iterdir())
    counter.write_text("not a number", encoding="utf-8")

    response = stop(FakeVerify(False), tmp_path)

    assert "1/2" in json.loads(response.stdout)["reason"]


def test_clean_working_tree_stops_without_running_verify_and_resets_counter(
    tmp_path: Path,
) -> None:
    dirty_verify = FakeVerify(False)
    hook.run(
        "antigravity",
        "stop",
        stop_payload(),
        verify_fn=dirty_verify,
        state_dir=tmp_path,
        repo_root=tmp_path,
        has_changes_fn=lambda: True,
    )
    assert len(list(tmp_path.iterdir())) == 1

    clean_verify = FakeVerify(False)
    response = hook.run(
        "antigravity",
        "stop",
        stop_payload(),
        verify_fn=clean_verify,
        state_dir=tmp_path,
        repo_root=tmp_path,
        has_changes_fn=lambda: False,
    )

    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert clean_verify.calls == 0
    assert list(tmp_path.iterdir()) == []


def test_tamper_takes_precedence_over_clean_working_tree(tmp_path: Path) -> None:
    verify = FakeVerify(False)
    tamper_msg = "Harness baseline modified: .agents/hooks.json"

    response = hook.run(
        "antigravity",
        "stop",
        stop_payload(),
        verify_fn=verify,
        state_dir=tmp_path,
        tamper_fn=lambda: tamper_msg,
        has_changes_fn=lambda: False,
    )

    assert response.code == 0
    data = json.loads(response.stdout)
    assert data["decision"] == "stop"
    assert tamper_msg in data["reason"]
    assert tamper_msg in response.stderr
    assert verify.calls == 0


def test_default_has_changes_distinguishes_clean_dirty_nongit_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nongit = tmp_path / "nongit"
    nongit.mkdir()
    assert hook.default_has_changes(nongit) is True

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    tracked = repo / "tracked.txt"
    tracked.write_text("initial\n", encoding="utf-8")
    subprocess.run(["git", "add", "tracked.txt"], cwd=repo, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "init",
        ],
        cwd=repo,
        check=True,
    )
    assert hook.default_has_changes(repo) is False

    untracked = repo / "untracked.txt"
    untracked.write_text("dirty\n", encoding="utf-8")
    assert hook.default_has_changes(repo) is True
    untracked.unlink()
    assert hook.default_has_changes(repo) is False

    tracked.write_text("modified\n", encoding="utf-8")
    assert hook.default_has_changes(repo) is True

    def raise_oserror(*_args: object, **_kwargs: object) -> NoReturn:
        raise OSError("git not available")

    monkeypatch.setattr(subprocess, "run", raise_oserror)
    assert hook.default_has_changes(repo) is True

    def raise_timeout(*_args: object, **_kwargs: object) -> NoReturn:
        raise subprocess.TimeoutExpired(cmd=["git"], timeout=10)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    assert hook.default_has_changes(repo) is True


def test_default_has_changes_uses_hardened_git_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[list[str]] = []
    timeouts: list[object] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.append(argv)
        timeouts.append(kwargs.get("timeout"))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)

    assert hook.default_has_changes(tmp_path) is False
    assert captured == [
        [
            "git",
            "-c",
            "core.fsmonitor=false",
            "-C",
            str(tmp_path),
            "status",
            "--porcelain",
            "--untracked-files=normal",
        ]
    ]
    assert timeouts == [10]


def test_default_has_changes_ignores_hidden_untracked_config(tmp_path: Path) -> None:
    repo = _init_clean_repo(tmp_path)
    subprocess.run(
        ["git", "-C", str(repo), "config", "status.showUntrackedFiles", "no"],
        check=True,
        timeout=30,
    )
    (repo / "new.txt").write_text("dirty\n", encoding="utf-8")

    assert hook.default_has_changes(repo) is True


def _init_clean_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "stop-repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, timeout=30)
    (repo / "tracked.txt").write_text("initial\n", encoding="utf-8")
    subprocess.run(["git", "add", "tracked.txt"], cwd=repo, check=True, timeout=30)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "init",
        ],
        cwd=repo,
        check=True,
        timeout=30,
    )
    return repo


def test_stop_uses_event_cwd_with_default_detector(tmp_path: Path) -> None:
    repo = _init_clean_repo(tmp_path)
    payload = json.dumps(
        {**load("antigravity", "stop"), "workspacePaths": [str(repo)]},
    )
    state = tmp_path / "state"
    state.mkdir(mode=0o700)

    clean_verify = FakeVerify(True)
    response = hook.run(
        "antigravity",
        "stop",
        payload,
        verify_fn=clean_verify,
        state_dir=state,
        tamper_fn=lambda: None,
    )
    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert clean_verify.calls == 0

    (repo / "untracked.txt").write_text("dirty\n", encoding="utf-8")
    dirty_verify = FakeVerify(True)
    hook.run(
        "antigravity",
        "stop",
        payload,
        verify_fn=dirty_verify,
        state_dir=state,
        tamper_fn=lambda: None,
    )
    assert dirty_verify.calls == 1


def _add_worktree(repo: Path, worktree_dir: Path, branch: str = "feat/wt") -> Path:
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-q", "-b", branch, str(worktree_dir)],
        check=True,
        timeout=30,
    )
    return worktree_dir.resolve()


def test_resolve_stop_root_accepts_same_repo_worktree_and_subdirs(tmp_path: Path) -> None:
    repo = _init_clean_repo(tmp_path)
    wt = _add_worktree(repo, repo / ".claude" / "worktrees" / "wt1")
    nested = wt / "src" / "pkg"
    nested.mkdir(parents=True)

    assert hook.resolve_stop_root(str(wt), repo_root=repo) == wt
    assert hook.resolve_stop_root(str(nested), repo_root=repo) == wt
    assert hook.resolve_stop_root(str(repo), repo_root=repo) == repo.resolve()


def test_resolve_stop_root_rejects_unrelated_repo_and_missing_cwd(tmp_path: Path) -> None:
    (tmp_path / "main").mkdir()
    (tmp_path / "other").mkdir()
    repo = _init_clean_repo(tmp_path / "main")
    unrelated = _init_clean_repo(tmp_path / "other")

    assert hook.resolve_stop_root(str(unrelated), repo_root=repo) == repo
    assert hook.resolve_stop_root(str(tmp_path / "missing"), repo_root=repo) == repo
    assert hook.resolve_stop_root("", repo_root=repo) == repo


def test_fast_verify_targets_worktree_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import verify

    main_repo = tmp_path / "main"
    wt_repo = tmp_path / "wt"
    for root in (main_repo, wt_repo):
        (root / "harness").mkdir(parents=True)
        (root / "harness" / "core.toml").write_text("", encoding="utf-8")
    (main_repo / "harness.toml").write_text(
        '[[gates]]\nname = "main-gate"\ncommand = ["python", "-c", "pass"]\n'
        'hint = "h"\ngroup = "stack"\nfast = true\n',
        encoding="utf-8",
    )
    (wt_repo / "harness.toml").write_text(
        '[[gates]]\nname = "wt-gate"\ncommand = ["python", "-c", "pass"]\n'
        'hint = "h"\ngroup = "stack"\nfast = true\n',
        encoding="utf-8",
    )

    seen_cwds: list[Path] = []
    seen_gates: list[str] = []

    def fake_runner(
        command: object, timeout: int, *, cwd: Path = verify.REPO_ROOT
    ) -> verify.RunResult:
        _ = (command, timeout)
        seen_cwds.append(cwd.resolve())
        return verify.RunResult(0, "ok")

    real_run_gates = verify.run_gates

    def spy_run_gates(
        gates: object,
        runner: object,
        **kwargs: object,
    ) -> tuple[bool, str]:
        seen_gates.extend(g.name for g in gates)  # type: ignore[attr-defined]  # spy param uses object typing
        return real_run_gates(gates, runner, **kwargs)  # type: ignore[arg-type]  # spy forwards object params

    monkeypatch.setattr(hook, "REPO_ROOT", main_repo)
    monkeypatch.setattr(verify, "subprocess_runner", fake_runner)
    monkeypatch.setattr(verify, "run_gates", spy_run_gates)

    ok, report = hook.fast_verify(wt_repo)

    assert ok is True
    assert "wt-gate" in report
    assert seen_gates == ["wt-gate"]
    assert seen_cwds == [wt_repo.resolve()]


def test_stop_run_passes_worktree_root_to_verify_and_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_clean_repo(tmp_path)
    wt = _add_worktree(repo, repo / ".claude" / "worktrees" / "wt-stop")
    (wt / "dirty.txt").write_text("changed\n", encoding="utf-8")

    verify_roots: list[Path | None] = []
    tamper_roots: list[Path | None] = []

    def fake_fast_verify(root: Path | None = None) -> tuple[bool, str]:
        verify_roots.append(root)
        return True, "ALL GATES PASSED"

    def fake_tamper_notice(root: Path | None = None) -> str | None:
        tamper_roots.append(root)
        return None

    monkeypatch.setattr(hook, "REPO_ROOT", repo.resolve())
    monkeypatch.setattr(hook, "fast_verify", fake_fast_verify)
    monkeypatch.setattr(hook, "default_tamper_notice", fake_tamper_notice)

    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    body = json.dumps({**load("antigravity", "stop"), "workspacePaths": [str(wt)]})
    response = hook.run("antigravity", "stop", body, state_dir=state)

    assert response == hook.Response(0, json.dumps({"decision": "stop"}))
    assert verify_roots == [wt]
    assert tamper_roots == [wt]
