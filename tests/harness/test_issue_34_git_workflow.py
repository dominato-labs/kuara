"""Tests for fast-forward-only git pull handling on protected branches."""

import subprocess
from pathlib import Path

import guards
import pytest
from payload import Event


def _run_git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_real_repo(tmp_path: Path, branch: str = "main") -> tuple[Path, Path]:
    main_repo = tmp_path / "main_repo"
    main_repo.mkdir()
    _run_git(main_repo, "init", "-b", branch)
    _run_git(main_repo, "config", "user.name", "Test User")
    _run_git(main_repo, "config", "user.email", "test@example.invalid")
    (main_repo / "README.md").write_text("hello\n", encoding="utf-8")
    _run_git(main_repo, "add", "README.md")
    _run_git(main_repo, "commit", "-m", "initial commit")

    wt_feat = tmp_path / "wt_feat"
    _run_git(main_repo, "worktree", "add", "-b", "feat/sample", str(wt_feat))
    return main_repo, wt_feat


def _shell_event(command: str, cwd: Path) -> Event:
    return Event(
        agent="antigravity",
        event="pre",
        kind="shell",
        tool="run_command",
        command=command,
        cwd=str(cwd),
    )


@pytest.mark.parametrize("branch", ["main", "master"])
@pytest.mark.parametrize(
    "command_template",
    [
        "git pull --ff-only",
        "git pull --ff-only origin {branch}",
        "git pull --ff-only -- origin {branch}",
    ],
)
def test_git_workflow_allows_ff_only_pull_on_protected_branch(
    tmp_path: Path, branch: str, command_template: str
) -> None:
    main_repo, _ = _init_real_repo(tmp_path, branch=branch)
    command = command_template.format(branch=branch)

    assert guards.git_workflow(_shell_event(command, main_repo), root=main_repo) is None


@pytest.mark.parametrize(
    "command_suffix",
    [
        "pull --ff-only",
        "pull --ff-only origin main",
    ],
)
def test_git_workflow_allows_ff_only_pull_via_git_dash_c_to_main(
    tmp_path: Path, command_suffix: str
) -> None:
    main_repo, wt_feat = _init_real_repo(tmp_path, branch="main")
    command = f'git -C "{main_repo.as_posix()}" {command_suffix}'

    assert guards.git_workflow(_shell_event(command, wt_feat), root=main_repo) is None


@pytest.mark.parametrize(
    "command",
    [
        "git pull",
        "git pull origin main",
        "git pull --rebase origin main",
        "git pull -r origin main",
        "git pull --ff-only --rebase=true origin main",
        "git pull --ff-only --no-ff origin main",
        "git pull --no-ff --ff-only origin main",
        "git pull -- origin main --ff-only",
        "git pull --ff-only $REMOTE main",
        "git pull --ff-only $(echo origin) main",
        "git merge origin/main",
        "git rebase origin/main",
        'git commit -m "direct commit"',
        "git push origin main",
    ],
)
def test_git_workflow_blocks_non_ff_pull_and_history_mutations_on_main(
    tmp_path: Path, command: str
) -> None:
    main_repo, _ = _init_real_repo(tmp_path, branch="main")

    reason = guards.git_workflow(_shell_event(command, main_repo), root=main_repo)

    assert reason is not None


def test_git_workflow_blocks_switch_to_main_then_ff_only_pull(tmp_path: Path) -> None:
    main_repo, wt_feat = _init_real_repo(tmp_path, branch="main")

    reason = guards.git_workflow(
        _shell_event("git switch main && git pull --ff-only", wt_feat),
        root=main_repo,
    )

    assert reason is not None
    assert "after switching to a protected" in reason


def test_git_workflow_blocks_non_ff_pull_via_git_dash_c_to_main(tmp_path: Path) -> None:
    main_repo, wt_feat = _init_real_repo(tmp_path, branch="main")
    command = f'git -C "{main_repo.as_posix()}" pull origin main'

    reason = guards.git_workflow(_shell_event(command, wt_feat), root=main_repo)

    assert reason is not None
    assert "`git pull` on branch `main` is blocked" in reason


def test_git_workflow_blocks_ff_only_pull_with_unresolved_cwd(tmp_path: Path) -> None:
    main_repo, wt_feat = _init_real_repo(tmp_path, branch="main")

    reason = guards.git_workflow(
        _shell_event("cd $TARGET_DIR && git pull --ff-only", wt_feat),
        root=main_repo,
    )

    assert reason is not None
    assert "cannot resolve the directory" in reason


def test_session_start_warns_when_feature_branch_lags_local_origin_main(tmp_path: Path) -> None:
    import hook

    remote = tmp_path / "remote.git"
    _run_git(tmp_path, "init", "--bare", "--initial-branch=main", str(remote))

    seed = tmp_path / "seed"
    _run_git(tmp_path, "clone", str(remote), str(seed))
    _run_git(seed, "config", "user.name", "Test User")
    _run_git(seed, "config", "user.email", "test@example.invalid")
    (seed / "README.md").write_text("v1\n", encoding="utf-8")
    _run_git(seed, "add", "README.md")
    _run_git(seed, "commit", "-m", "v1")
    _run_git(seed, "push", "-u", "origin", "main")

    wt = tmp_path / "wt_feat"
    _run_git(seed, "worktree", "add", "-b", "feat/stale", str(wt), "origin/main")

    (seed / "README.md").write_text("v2\n", encoding="utf-8")
    _run_git(seed, "add", "README.md")
    _run_git(seed, "commit", "-m", "v2")
    _run_git(seed, "push", "origin", "main")
    _run_git(wt, "fetch", "origin")

    notice = hook.default_stale_worktree_notice(wt)
    assert notice is not None
    assert "feat/stale" in notice
    assert "1 commit(s) behind local `origin/main`" in notice
    assert hook.default_stale_worktree_notice(seed) is None
