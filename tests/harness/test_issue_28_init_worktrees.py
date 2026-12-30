"""Tests for kit projection into Antigravity git worktrees and dry-run conflict guidance."""

from pathlib import Path

import init
import pytest

SOURCE = init.SOURCE_ROOT


def _files_under(root: Path) -> set[str]:
    return {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


@pytest.mark.parametrize("git_kind", ["file", "dir"], ids=["git-file", "git-dir"])
def test_init_accepts_git_worktree_under_antigravity_worktrees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, git_kind: str
) -> None:
    """Projects the kit into an existing git worktree under ~/.gemini/antigravity/worktrees."""
    home = tmp_path / "home"
    target = home / ".gemini" / "antigravity" / "worktrees" / "app" / "feat_x"
    target.mkdir(parents=True)
    git_marker = target / ".git"
    if git_kind == "file":
        git_marker.write_text("gitdir: /tmp/main/.git/worktrees/feat_x\n", encoding="utf-8")
    else:
        git_marker.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)

    exit_code = init.main(["--target", str(target), "--vendored"], source=SOURCE, cwd=target)

    assert exit_code == 0
    assert (target / "AGENTS.md").is_file()
    assert (target / ".harness" / "config.toml").is_file()
    assert (target / ".harness" / "runtime" / "verify.py").is_file()
    assert not (target / "scripts").exists()
    assert not (target / "harness").exists()


@pytest.mark.parametrize(
    "relative_parts",
    [
        (".gemini", "config"),
        (".gemini", "antigravity", "brain", "sess"),
        (".gemini", "antigravity", "worktrees"),
        (".gemini", "antigravity", "worktrees", "sem_git"),
    ],
    ids=["gemini-config", "antigravity-brain", "worktrees-root", "worktree-without-git"],
)
def test_init_still_refuses_non_worktree_paths_under_gemini(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    relative_parts: tuple[str, ...],
) -> None:
    """Rejects global Antigravity paths and directories lacking a .git marker."""
    home = tmp_path / "home"
    target = home.joinpath(*relative_parts)
    target.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)

    exit_code = init.main(["--target", str(target), "--vendored"], source=SOURCE, cwd=target)

    assert exit_code == 1
    assert "~/.gemini/" in capsys.readouterr().out
    assert _files_under(target) == set()


def test_dry_run_with_conflict_prints_force_hint_and_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Guides the caller to re-run with --force when dry-run detects kit-owned conflicts."""
    target = tmp_path / "projeto-demo"
    target.mkdir()
    (target / ".git").mkdir()
    assert init.main(["--target", str(target), "--vendored"], source=SOURCE, cwd=target) == 0

    guards = target / ".harness" / "runtime" / "guards.py"
    guards.write_text("# local edit\n", encoding="utf-8")
    (target / ".harness" / "core.toml").unlink()
    capsys.readouterr()

    exit_code = init.main(
        ["--target", str(target), "--vendored", "--dry-run"], source=SOURCE, cwd=target
    )

    assert exit_code == 1
    out = capsys.readouterr().out
    assert "conflict: .harness/runtime/guards.py" in out
    assert (
        "Dry-run found conflict(s) in kit-owned files; re-run with --force to upgrade kit "
        "files (project-owned files are kept)."
    ) in out
    assert guards.read_text(encoding="utf-8") == "# local edit\n"
    assert not (target / ".harness" / "core.toml").exists()
