"""Deterministic unit tests for tools/watch_worktree.py."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest
import watch_worktree as wt


@dataclass(frozen=True, slots=True)
class RecordedCall:
    argv: tuple[str, ...]
    cwd: Path
    timeout: float
    env: dict[str, str] | None


@dataclass(frozen=True, slots=True)
class FakeResult:
    returncode: int = 0
    stdout: bytes = b""
    stderr: bytes = b""


class FakeRunner:
    """Deterministic fake subprocess runner recording all calls."""

    def __init__(self, responses: Sequence[FakeResult] | None = None) -> None:
        self.calls: list[RecordedCall] = []
        self._responses: list[FakeResult] = list(responses or [])

    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: float,
        env: Mapping[str, str] | None = None,
    ) -> FakeResult:
        self.calls.append(
            RecordedCall(
                argv=tuple(argv),
                cwd=cwd,
                timeout=timeout,
                env=dict(env) if env is not None else None,
            )
        )
        if self._responses:
            return self._responses.pop(0)
        return FakeResult(returncode=0)


@pytest.mark.parametrize("slug", ["cli-1-5-12", "a", "a" * 49])
def test_validate_slug_accepts_valid_values(slug: str) -> None:
    assert wt.validate_slug(slug) == slug


@pytest.mark.parametrize(
    "slug",
    ["", "../x", "A", "a b", "a_b", "a" * 50, "-leading-dash"],
)
def test_validate_slug_rejects_invalid_values(slug: str) -> None:
    with pytest.raises(ValueError):
        wt.validate_slug(slug)


def test_parse_git_status_z_handles_standard_and_rename_entries() -> None:
    raw = (
        b" M plugin/rules/behavior.md\x00"
        b"?? tests/harness/test_x.py\x00"
        b"R  plugin/new.md\x00scripts/harness/cli.py\x00"
        b"C  docs/copy.md\x00plugin/rules/behavior.md\x00"
    )
    parsed = wt.parse_git_status_z(raw)
    assert parsed == [
        "plugin/rules/behavior.md",
        "tests/harness/test_x.py",
        "plugin/new.md",
        "scripts/harness/cli.py",
        "docs/copy.md",
    ]


def test_validate_worktree_changes_accepts_safe_tier1_files() -> None:
    safe_files = ["plugin/rules/behavior.md", "tests/harness/test_x.py"]
    assert wt.validate_worktree_changes(safe_files) == safe_files


def test_validate_worktree_changes_rejects_empty_and_over_limit() -> None:
    with pytest.raises(ValueError):
        wt.validate_worktree_changes([])

    too_many = [f"plugin/file_{idx}.md" for idx in range(wt.MAX_TIER1_FILES + 1)]
    with pytest.raises(ValueError):
        wt.validate_worktree_changes(too_many)


@pytest.mark.parametrize(
    "protected_path",
    [
        "scripts/harness/cli.py",
        "Scripts/harness/cli.py",
        "scripts/harness/guards.py",
        "harness/core.toml",
        "harness/baseline.json",
        ".agents/hooks.json",
        ".github/workflows/ci.yml",
        "pyproject.toml",
        "uv.lock",
        "docs/adr/0026.md",
        ".env",
        ".ENV",
        ".env.local",
        "../outside.md",
        "plugin/../scripts/harness/cli.py",
    ],
)
def test_validate_worktree_changes_rejects_protected_and_traversal_paths(
    protected_path: str,
) -> None:
    with pytest.raises(ValueError):
        wt.validate_worktree_changes([protected_path])


def test_validate_body_file_accepts_regular_file_inside_work_dir(tmp_path: Path) -> None:
    work_dir = tmp_path / wt.WORK_DIRNAME
    work_dir.mkdir(parents=True)
    body_file = work_dir / "pr-body.md"
    body_file.write_text("Draft PR body", encoding="utf-8")

    resolved = wt.validate_body_file(body_file, work_dir)
    assert resolved == body_file.resolve(strict=True)


def test_validate_body_file_rejects_outside_traversal_and_missing(tmp_path: Path) -> None:
    work_dir = tmp_path / wt.WORK_DIRNAME
    work_dir.mkdir(parents=True)

    outside_file = tmp_path / "README.md"
    outside_file.write_text("Outside", encoding="utf-8")
    with pytest.raises(ValueError):
        wt.validate_body_file(outside_file, work_dir)

    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text("Agents", encoding="utf-8")
    with pytest.raises(ValueError):
        wt.validate_body_file(work_dir / ".." / "AGENTS.md", work_dir)

    with pytest.raises(ValueError):
        wt.validate_body_file(work_dir / "missing.md", work_dir)


def test_validate_body_file_rejects_symlink_pointing_outside(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    work_dir = tmp_path / wt.WORK_DIRNAME
    work_dir.mkdir(parents=True)
    body_link = work_dir / "pr-body-link.md"
    body_link.write_text("placeholder", encoding="utf-8")
    outside_target = tmp_path / "secret-outside.md"
    outside_target.write_text("outside", encoding="utf-8")

    real_resolve = Path.resolve

    def fake_resolve(self: Path, strict: bool = False) -> Path:
        if self == body_link:
            return real_resolve(outside_target, strict=strict)
        return real_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", fake_resolve)

    with pytest.raises(ValueError):
        wt.validate_body_file(body_link, work_dir)


def test_prepare_fetches_and_creates_worktree_under_harness_work(tmp_path: Path) -> None:
    runner = FakeRunner([FakeResult(0), FakeResult(0)])
    expected_wt = (tmp_path / wt.WORK_DIRNAME / "watch-cli-1-5-12").resolve()

    exit_code = wt.main(
        ["prepare", "--slug", "cli-1-5-12"],
        repo_root=tmp_path,
        runner=runner,
    )

    assert exit_code == 0
    assert (tmp_path / wt.WORK_DIRNAME).is_dir()
    assert [call.argv for call in runner.calls] == [
        ("git", "fetch", "origin", "main"),
        (
            "git",
            "worktree",
            "add",
            str(expected_wt),
            "-b",
            "chore/antigravity-cli-1-5-12",
            "origin/main",
        ),
    ]
    assert all(call.cwd == tmp_path.resolve() for call in runner.calls)


def test_publish_happy_path_runs_verify_pushes_draft_pr_and_cleans_up(tmp_path: Path) -> None:
    repo_root = tmp_path.resolve()
    venv_dir = repo_root / ".venv"
    venv_dir.mkdir()
    work_dir = repo_root / wt.WORK_DIRNAME
    work_dir.mkdir()
    wt_dir = work_dir / "watch-cli-1-5-12"
    wt_dir.mkdir()
    body_file = work_dir / "pr-body-cli-1-5-12.md"
    body_file.write_text("Summary of Tier 1 change", encoding="utf-8")
    resolved_body = body_file.resolve(strict=True)

    runner = FakeRunner(
        [
            FakeResult(0, stdout=b" M plugin/rules/behavior.md\x00?? tests/harness/test_x.py\x00"),
            FakeResult(0),
            FakeResult(0),
            FakeResult(0),
            FakeResult(0),
            FakeResult(0, stdout=b"https://github.com/org/repo/pull/42\n"),
            FakeResult(0),
        ]
    )

    exit_code = wt.main(
        [
            "publish",
            "--slug",
            "cli-1-5-12",
            "--title",
            "chore: sync CLI v1.5.12",
            "--body-file",
            str(body_file),
            "--commit-message",
            "chore: update behavior for antigravity cli v1.5.12",
        ],
        repo_root=repo_root,
        runner=runner,
    )

    assert exit_code == 0
    assert not body_file.exists()
    assert [call.argv for call in runner.calls] == [
        ("git", "status", "--porcelain=v1", "-z", "--untracked-files=all"),
        ("uv", "run", "python", "scripts/harness/verify.py"),
        ("git", "add", "--", "plugin/rules/behavior.md", "tests/harness/test_x.py"),
        ("git", "commit", "-m", "chore: update behavior for antigravity cli v1.5.12"),
        ("git", "push", "-u", "origin", "HEAD:refs/heads/chore/antigravity-cli-1-5-12"),
        (
            "gh",
            "pr",
            "create",
            "--draft",
            "--base",
            "main",
            "--head",
            "chore/antigravity-cli-1-5-12",
            "--title",
            "chore: sync CLI v1.5.12",
            "--body-file",
            str(resolved_body),
        ),
        ("git", "worktree", "remove", "--force", str(wt_dir)),
    ]
    assert runner.calls[1].env == {"UV_PROJECT_ENVIRONMENT": str(venv_dir)}
    assert runner.calls[1].cwd == wt_dir
    assert runner.calls[-1].cwd == repo_root


def test_publish_verify_failure_skips_git_mutations_and_removes_worktree(tmp_path: Path) -> None:
    repo_root = tmp_path.resolve()
    work_dir = repo_root / wt.WORK_DIRNAME
    work_dir.mkdir()
    wt_dir = work_dir / "watch-cli-1-5-12"
    wt_dir.mkdir()
    body_file = work_dir / "pr-body.md"
    body_file.write_text("Body", encoding="utf-8")

    runner = FakeRunner(
        [
            FakeResult(0, stdout=b" M plugin/rules/behavior.md\x00"),
            FakeResult(1, stderr=b"gate failed"),
            FakeResult(0),
            FakeResult(0),
        ]
    )

    exit_code = wt.publish(
        "cli-1-5-12",
        title="chore: test",
        body_file=body_file,
        commit_message="chore: test",
        repo_root=repo_root,
        runner=runner,
    )

    assert exit_code == 1
    assert not body_file.exists()
    assert [call.argv for call in runner.calls] == [
        ("git", "status", "--porcelain=v1", "-z", "--untracked-files=all"),
        ("uv", "run", "python", "scripts/harness/verify.py"),
        ("git", "worktree", "remove", "--force", str(wt_dir)),
        ("git", "branch", "-D", "chore/antigravity-cli-1-5-12"),
    ]
    assert runner.calls[-1].cwd == repo_root


@pytest.mark.parametrize(
    "status_bytes",
    [
        b"R  plugin/moved.md\x00scripts/harness/cli.py\x00",
        b"".join(f" M plugin/f{idx}.md\x00".encode() for idx in range(6)),
        b"".join(f"?? plugin/newdir/f{idx}.md\x00".encode() for idx in range(6)),
    ],
)
def test_publish_policy_violation_blocks_verify_and_removes_worktree(
    tmp_path: Path,
    status_bytes: bytes,
) -> None:
    repo_root = tmp_path.resolve()
    work_dir = repo_root / wt.WORK_DIRNAME
    work_dir.mkdir()
    wt_dir = work_dir / "watch-cli-1-5-12"
    wt_dir.mkdir()
    body_file = work_dir / "pr-body.md"
    body_file.write_text("Body", encoding="utf-8")

    runner = FakeRunner(
        [
            FakeResult(0, stdout=status_bytes),
            FakeResult(0),
            FakeResult(0),
        ]
    )

    exit_code = wt.publish(
        "cli-1-5-12",
        title="chore: policy block",
        body_file=body_file,
        commit_message="chore: policy block",
        repo_root=repo_root,
        runner=runner,
    )

    assert exit_code == 2
    assert not body_file.exists()
    assert [call.argv for call in runner.calls] == [
        ("git", "status", "--porcelain=v1", "-z", "--untracked-files=all"),
        ("git", "worktree", "remove", "--force", str(wt_dir)),
        ("git", "branch", "-D", "chore/antigravity-cli-1-5-12"),
    ]
    assert runner.calls[-1].cwd == repo_root


def test_publish_push_failure_removes_worktree_and_local_branch(tmp_path: Path) -> None:
    repo_root = tmp_path.resolve()
    work_dir = repo_root / wt.WORK_DIRNAME
    work_dir.mkdir()
    wt_dir = work_dir / "watch-cli-1-5-12"
    wt_dir.mkdir()
    body_file = work_dir / "pr-body.md"
    body_file.write_text("Body", encoding="utf-8")

    runner = FakeRunner(
        [
            FakeResult(0, stdout=b" M plugin/rules/behavior.md\x00"),
            FakeResult(0),
            FakeResult(0),
            FakeResult(0),
            FakeResult(1, stderr=b"push failed"),
            FakeResult(0),
            FakeResult(0),
        ]
    )

    exit_code = wt.publish(
        "cli-1-5-12",
        title="chore: push failure",
        body_file=body_file,
        commit_message="chore: push failure",
        repo_root=repo_root,
        runner=runner,
    )

    assert exit_code == 1
    assert not body_file.exists()
    assert [call.argv for call in runner.calls] == [
        ("git", "status", "--porcelain=v1", "-z", "--untracked-files=all"),
        ("uv", "run", "python", "scripts/harness/verify.py"),
        ("git", "add", "--", "plugin/rules/behavior.md"),
        ("git", "commit", "-m", "chore: push failure"),
        ("git", "push", "-u", "origin", "HEAD:refs/heads/chore/antigravity-cli-1-5-12"),
        ("git", "worktree", "remove", "--force", str(wt_dir)),
        ("git", "branch", "-D", "chore/antigravity-cli-1-5-12"),
    ]
    assert runner.calls[-1].cwd == repo_root


def test_publish_gh_pr_failure_still_removes_worktree(tmp_path: Path) -> None:
    repo_root = tmp_path.resolve()
    work_dir = repo_root / wt.WORK_DIRNAME
    work_dir.mkdir()
    wt_dir = work_dir / "watch-cli-1-5-12"
    wt_dir.mkdir()
    body_file = work_dir / "pr-body.md"
    body_file.write_text("Body", encoding="utf-8")

    runner = FakeRunner(
        [
            FakeResult(0, stdout=b" M plugin/rules/behavior.md\x00"),
            FakeResult(0),
            FakeResult(0),
            FakeResult(0),
            FakeResult(0),
            FakeResult(1, stderr=b"gh error"),
            FakeResult(0),
        ]
    )

    exit_code = wt.publish(
        "cli-1-5-12",
        title="chore: gh failure",
        body_file=body_file,
        commit_message="chore: gh failure",
        repo_root=repo_root,
        runner=runner,
    )

    assert exit_code == 1
    assert not body_file.exists()
    assert runner.calls[-1].argv == ("git", "worktree", "remove", "--force", str(wt_dir))


def test_cleanup_removes_existing_and_handles_absent_worktree(tmp_path: Path) -> None:
    repo_root = tmp_path.resolve()
    wt_dir = repo_root / wt.WORK_DIRNAME / "watch-cli-1-5-12"
    wt_dir.mkdir(parents=True)

    runner = FakeRunner([FakeResult(0), FakeResult(0)])
    assert wt.main(["cleanup", "--slug", "cli-1-5-12"], repo_root=repo_root, runner=runner) == 0
    assert [call.argv for call in runner.calls] == [
        ("git", "worktree", "remove", "--force", str(wt_dir)),
        ("git", "branch", "-D", "chore/antigravity-cli-1-5-12"),
    ]
    assert runner.calls[-1].cwd == repo_root

    absent_runner = FakeRunner()
    assert (
        wt.main(["cleanup", "--slug", "absent-slug"], repo_root=repo_root, runner=absent_runner)
        == 0
    )
    assert absent_runner.calls == []
