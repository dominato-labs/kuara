"""Shared pytest fixtures and deterministic filesystem/env helpers for harness tests."""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def isolated_env(home_dir: Path, **extra: str) -> dict[str, str]:
    """Return an isolated subprocess environment rooted at `home_dir` without bytecode writes."""
    home_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    home_str = str(home_dir)
    env["HOME"] = home_str
    env["USERPROFILE"] = home_str
    env["TMP"] = home_str
    env["TEMP"] = home_str
    env["TMPDIR"] = home_str
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(extra)
    return env


def make_tree_writable(path: Path) -> None:
    """Clear read-only attributes recursively (e.g. `.git` packs on Windows)."""
    if not path.exists() and not path.is_symlink():
        return
    if path.is_file() or path.is_symlink():
        if not path.is_symlink():
            os.chmod(path, stat.S_IWRITE)
        return
    for root, dirs, files in os.walk(path, topdown=True, followlinks=False):
        root_path = Path(root)
        for name in files:
            file_path = root_path / name
            if not file_path.is_symlink():
                os.chmod(file_path, stat.S_IWRITE)
        for name in dirs:
            dir_path = root_path / name
            if not dir_path.is_symlink():
                os.chmod(dir_path, stat.S_IWRITE | stat.S_IRUSR | stat.S_IXUSR)
    os.chmod(path, stat.S_IWRITE | stat.S_IRUSR | stat.S_IXUSR)


def rmtree_readonly(path: Path) -> None:
    """Remove a directory tree, clearing read-only attributes (e.g. `.git` packs on Windows)."""
    if not path.exists() and not path.is_symlink():
        return
    if path.is_file() or path.is_symlink():
        if not path.is_symlink():
            os.chmod(path, stat.S_IWRITE)
        path.unlink()
        return
    make_tree_writable(path)
    shutil.rmtree(path)


@pytest.fixture(autouse=True)
def _cleanup_readonly_git_in_tmp_path(request: pytest.FixtureRequest) -> object:
    """Ensure POSIX `tmp_path` uses `0o700` and `.git` entries are writable before teardown."""
    if os.name != "nt" and "tmp_path" in request.fixturenames:
        with contextlib.suppress(OSError):
            tmp_dir = request.getfixturevalue("tmp_path")
            if isinstance(tmp_dir, Path) and tmp_dir.is_dir() and not tmp_dir.is_symlink():
                os.chmod(tmp_dir, 0o700)
    yield
    if "tmp_path" not in request.fixturenames:
        return
    try:
        tmp_dir = request.getfixturevalue("tmp_path")
    except Exception:
        return
    if not isinstance(tmp_dir, Path) or not tmp_dir.is_dir():
        return
    for root_dir, dirnames, _filenames in os.walk(tmp_dir, followlinks=False):
        if ".git" in dirnames:
            make_tree_writable(Path(root_dir) / ".git")
            dirnames.remove(".git")


def copy_tree_clean(src: Path, dst: Path) -> Path:
    """Copy a directory tree while excluding `__pycache__` directories."""
    return shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
