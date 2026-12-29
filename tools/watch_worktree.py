"""Stdlib-only isolated worktree and Draft PR wrapper for Antigravity Changelog Watch."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Protocol

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,48}$")
WORK_DIRNAME = ".harness-work"
MAX_TIER1_FILES = 5
BRANCH_PREFIX = "chore/antigravity-"
BASE_BRANCH = "main"
GIT_TIMEOUT_SECONDS = 60.0
VERIFY_TIMEOUT_SECONDS = 600.0
PROTECTED_PREFIXES: tuple[str, ...] = (
    "scripts/harness/",
    ".agents/",
    ".github/",
    "docs/adr/",
)
PROTECTED_FILES: frozenset[str] = frozenset(
    {
        "harness/core.toml",
        "harness/baseline.json",
        "pyproject.toml",
        "uv.lock",
        ".env",
    }
)

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class CommandResult(Protocol):
    """Minimal subprocess result interface compatible with CompletedProcess."""

    @property
    def returncode(self) -> int: ...

    @property
    def stdout(self) -> bytes | str | None: ...

    @property
    def stderr(self) -> bytes | str | None: ...


class CommandRunner(Protocol):
    """Subprocess runner signature allowing deterministic injection in tests."""

    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: float,
        env: Mapping[str, str] | None = None,
    ) -> CommandResult: ...


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _default_runner(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: float,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    merged_env: dict[str, str] | None = None
    if env is not None:
        merged_env = os.environ.copy()
        merged_env.update(env)
    return subprocess.run(
        list(argv),
        cwd=cwd,
        env=merged_env,
        capture_output=True,
        shell=False,
        timeout=timeout,
        check=False,
    )


def _decode_output(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace").strip()
    return data.strip()


def _to_bytes(data: bytes | str | None) -> bytes:
    if data is None:
        return b""
    if isinstance(data, str):
        return data.encode("utf-8")
    return data


def _normalize_relpath(raw_path: str) -> str:
    norm = raw_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if len(norm) > 1:
        norm = norm.rstrip("/")
    return norm


def validate_slug(slug: str) -> str:
    """Validate and return a safe worktree/branch slug."""
    if not SLUG_RE.fullmatch(slug):
        raise ValueError(
            f"Invalid slug {slug!r}; must match {SLUG_RE.pattern}",
        )
    return slug


def parse_git_status_z(raw: bytes) -> list[str]:
    """Parse `git status --porcelain=v1 -z` output into unique normalized paths."""
    if not raw:
        return []

    tokens = raw.split(b"\x00")
    paths: list[str] = []
    seen: set[str] = set()
    index = 0

    while index < len(tokens):
        token = tokens[index]
        if not token:
            index += 1
            continue

        entry = token.decode("utf-8", errors="strict")
        if len(entry) < 4 or entry[2] != " ":
            raise ValueError(f"Malformed git status -z entry: {entry!r}")

        xy = entry[:2]
        current_path = _normalize_relpath(entry[3:])
        if current_path not in seen:
            seen.add(current_path)
            paths.append(current_path)

        if "R" in xy or "C" in xy:
            if index + 1 >= len(tokens) or not tokens[index + 1]:
                raise ValueError(f"Missing rename/copy source path in git status -z: {entry!r}")
            orig_path = _normalize_relpath(tokens[index + 1].decode("utf-8", errors="strict"))
            if orig_path not in seen:
                seen.add(orig_path)
                paths.append(orig_path)
            index += 2
        else:
            index += 1

    return paths


def _is_protected_path(norm: str) -> bool:
    lowered = norm.lower()
    if lowered in PROTECTED_FILES:
        return True
    if any(
        lowered == prefix.rstrip("/") or lowered.startswith(prefix) for prefix in PROTECTED_PREFIXES
    ):
        return True
    basename = PurePosixPath(lowered).name
    return basename == ".env" or basename.startswith(".env.")


def validate_worktree_changes(paths: Sequence[str]) -> list[str]:
    """Ensure changed worktree paths respect Tier 0/1 bounds and protected paths."""
    normalized: list[str] = []
    seen: set[str] = set()

    for raw_path in paths:
        norm = _normalize_relpath(raw_path)
        if not norm:
            raise ValueError("Empty path is not allowed in worktree changes")
        if norm.startswith("/") or _WINDOWS_DRIVE_RE.match(norm):
            raise ValueError(f"Absolute path is not allowed: {raw_path}")
        parts = PurePosixPath(norm).parts
        if ".." in parts or "." in parts:
            raise ValueError(f"Path traversal segment is not allowed: {raw_path}")
        if _is_protected_path(norm):
            raise ValueError(f"Protected path cannot be modified by watch_worktree: {norm}")
        if norm not in seen:
            seen.add(norm)
            normalized.append(norm)

    if not normalized:
        raise ValueError("Worktree has no changed files to publish")
    if len(normalized) > MAX_TIER1_FILES:
        raise ValueError(
            f"Too many changed files ({len(normalized)} > {MAX_TIER1_FILES}) for Tier 0/1 route",
        )
    return normalized


def validate_body_file(body_file: Path, work_dir: Path) -> Path:
    """Ensure body_file resolves to an existing regular file strictly inside work_dir."""
    try:
        resolved_work_dir = work_dir.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"Work directory does not exist: {work_dir}") from exc

    try:
        resolved_body = body_file.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"Body file does not exist: {body_file}") from exc

    if not resolved_body.is_file():
        raise ValueError(f"Body file must be a regular file: {body_file}")

    if resolved_body == resolved_work_dir or not resolved_body.is_relative_to(resolved_work_dir):
        raise ValueError(
            f"Body file must reside strictly inside {resolved_work_dir}: {body_file}",
        )

    return resolved_body


def _worktree_path(root: Path, slug: str) -> Path:
    return root / WORK_DIRNAME / f"watch-{slug}"


def _remove_worktree(root: Path, wt_dir: Path, runner: CommandRunner) -> int:
    result = runner(
        ["git", "worktree", "remove", "--force", str(wt_dir)],
        cwd=root,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if result.returncode != 0:
        err = _decode_output(result.stderr)
        if err:
            print(err, file=sys.stderr)
        return 1
    return 0


def _cleanup_branch(work_root: Path, branch: str, run: CommandRunner) -> None:
    """Best-effort deletion of an unpushed local chore branch after worktree removal."""
    run(
        ["git", "branch", "-D", branch],
        cwd=work_root,
        timeout=GIT_TIMEOUT_SECONDS,
    )


def prepare(
    slug: str,
    *,
    repo_root: Path | None = None,
    runner: CommandRunner | None = None,
) -> Path:
    """Fetch origin/main and create an isolated worktree under .harness-work/."""
    validated_slug = validate_slug(slug)
    root = (repo_root or _default_repo_root()).resolve()
    work_dir = root / WORK_DIRNAME
    work_dir.mkdir(parents=True, exist_ok=True)
    wt_dir = _worktree_path(root, validated_slug)
    if wt_dir.exists():
        raise ValueError(f"Worktree directory already exists: {wt_dir}")

    active_runner = runner or _default_runner
    fetch_res = active_runner(
        ["git", "fetch", "origin", BASE_BRANCH],
        cwd=root,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if fetch_res.returncode != 0:
        raise RuntimeError(_decode_output(fetch_res.stderr) or "git fetch origin main failed")

    branch = f"{BRANCH_PREFIX}{validated_slug}"
    add_res = active_runner(
        ["git", "worktree", "add", str(wt_dir), "-b", branch, f"origin/{BASE_BRANCH}"],
        cwd=root,
        timeout=GIT_TIMEOUT_SECONDS,
    )
    if add_res.returncode != 0:
        raise RuntimeError(_decode_output(add_res.stderr) or "git worktree add failed")

    return wt_dir


def publish(
    slug: str,
    *,
    title: str,
    body_file: Path,
    commit_message: str,
    repo_root: Path | None = None,
    runner: CommandRunner | None = None,
) -> int:
    """Validate changes, run verify.py, push chore branch, open Draft PR, and clean up."""
    try:
        validated_slug = validate_slug(slug)
        if not title.strip():
            raise ValueError("PR title must not be empty")
        if not commit_message.strip():
            raise ValueError("Commit message must not be empty")

        root = (repo_root or _default_repo_root()).resolve()
        work_dir = root / WORK_DIRNAME
        wt_dir = _worktree_path(root, validated_slug)
        if not wt_dir.is_dir():
            raise ValueError(f"Worktree does not exist: {wt_dir}")

        raw_body = body_file if body_file.is_absolute() else root / body_file
        resolved_body = validate_body_file(raw_body, work_dir)
    except ValueError as exc:
        print(f"POLICY ERROR: {exc}", file=sys.stderr)
        return 2

    active_runner = runner or _default_runner
    branch = f"{BRANCH_PREFIX}{validated_slug}"
    pushed = False

    try:
        status_res = active_runner(
            ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
            cwd=wt_dir,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        if status_res.returncode != 0:
            print(_decode_output(status_res.stderr) or "git status failed", file=sys.stderr)
            return 1

        try:
            changed_files = validate_worktree_changes(
                parse_git_status_z(_to_bytes(status_res.stdout)),
            )
        except ValueError as exc:
            print(f"POLICY ERROR: {exc}", file=sys.stderr)
            return 2

        venv_dir = root / ".venv"
        verify_env: dict[str, str] | None = (
            {"UV_PROJECT_ENVIRONMENT": str(venv_dir)} if venv_dir.is_dir() else None
        )
        verify_res = active_runner(
            ["uv", "run", "python", "scripts/harness/verify.py"],
            cwd=wt_dir,
            timeout=VERIFY_TIMEOUT_SECONDS,
            env=verify_env,
        )
        if verify_res.returncode != 0:
            err = _decode_output(verify_res.stderr) or _decode_output(verify_res.stdout)
            print(err or "scripts/harness/verify.py failed", file=sys.stderr)
            return 1

        add_res = active_runner(
            ["git", "add", "--", *changed_files],
            cwd=wt_dir,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        if add_res.returncode != 0:
            print(_decode_output(add_res.stderr) or "git add failed", file=sys.stderr)
            return 1

        commit_res = active_runner(
            ["git", "commit", "-m", commit_message],
            cwd=wt_dir,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        if commit_res.returncode != 0:
            print(_decode_output(commit_res.stderr) or "git commit failed", file=sys.stderr)
            return 1

        push_res = active_runner(
            ["git", "push", "-u", "origin", f"HEAD:refs/heads/{branch}"],
            cwd=wt_dir,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        if push_res.returncode != 0:
            print(_decode_output(push_res.stderr) or "git push failed", file=sys.stderr)
            return 1
        pushed = True

        pr_res = active_runner(
            [
                "gh",
                "pr",
                "create",
                "--draft",
                "--base",
                BASE_BRANCH,
                "--head",
                branch,
                "--title",
                title,
                "--body-file",
                str(resolved_body),
            ],
            cwd=wt_dir,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        if pr_res.returncode != 0:
            print(_decode_output(pr_res.stderr) or "gh pr create failed", file=sys.stderr)
            return 1

        pr_url = _decode_output(pr_res.stdout)
        if pr_url:
            print(pr_url)
        return 0
    finally:
        _remove_worktree(root, wt_dir, active_runner)
        if not pushed:
            _cleanup_branch(root, branch, active_runner)
        resolved_body.unlink(missing_ok=True)


def cleanup(
    slug: str,
    *,
    repo_root: Path | None = None,
    runner: CommandRunner | None = None,
) -> int:
    """Force-remove the worktree for slug, returning 0 if already absent."""
    validated_slug = validate_slug(slug)
    root = (repo_root or _default_repo_root()).resolve()
    wt_dir = _worktree_path(root, validated_slug)
    if not wt_dir.exists():
        return 0
    active_runner = runner or _default_runner
    rc = _remove_worktree(root, wt_dir, active_runner)
    _cleanup_branch(root, f"{BRANCH_PREFIX}{validated_slug}", active_runner)
    return rc


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage isolated .harness-work worktrees and Draft PRs for changelog watch.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    prep_parser = subparsers.add_parser(
        "prepare", help="Create isolated worktree from origin/main."
    )
    prep_parser.add_argument(
        "--slug", required=True, help="Slug matching ^[a-z0-9][a-z0-9-]{0,48}$."
    )

    pub_parser = subparsers.add_parser("publish", help="Validate, verify, push, and open Draft PR.")
    pub_parser.add_argument("--slug", required=True, help="Slug of an existing watch worktree.")
    pub_parser.add_argument("--title", required=True, help="Pull Request title.")
    pub_parser.add_argument(
        "--body-file", type=Path, required=True, help="Body file under .harness-work/."
    )
    pub_parser.add_argument("--commit-message", required=True, help="Commit message.")

    clean_parser = subparsers.add_parser("cleanup", help="Force-remove an isolated worktree.")
    clean_parser.add_argument("--slug", required=True, help="Slug of the watch worktree.")

    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    repo_root: Path | None = None,
    runner: CommandRunner | None = None,
) -> int:
    """CLI entrypoint returning 0 on success, 1 on command error, 2 on policy/input error."""
    parser = _build_arg_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else 2

    try:
        if args.command == "prepare":
            wt_dir = prepare(str(args.slug), repo_root=repo_root, runner=runner)
            print(str(wt_dir))
            return 0
        if args.command == "publish":
            return publish(
                str(args.slug),
                title=str(args.title),
                body_file=Path(str(args.body_file)),
                commit_message=str(args.commit_message),
                repo_root=repo_root,
                runner=runner,
            )
        if args.command == "cleanup":
            return cleanup(str(args.slug), repo_root=repo_root, runner=runner)
    except ValueError as exc:
        print(f"POLICY ERROR: {exc}", file=sys.stderr)
        return 2
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"EXECUTION ERROR: {exc}", file=sys.stderr)
        return 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
