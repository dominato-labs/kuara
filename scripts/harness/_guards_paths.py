"""Path normalization, worktree inspection, and anti-cycle facade helpers (stdlib only)."""

from __future__ import annotations

import os
import posixpath
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TypeVar, cast

import config

REPO_ROOT = config.REPO_ROOT
FULL_WRITE_TOOLS = frozenset({"Write", "write_to_file", "write_file"})
_DYNAMIC_PATH_CHARS = frozenset("$`%*?{}()[]")
_DRIVE_LETTER_RE = re.compile(r"^[A-Za-z]:[/\\]")
_UNRESOLVED_CWD = "<unresolved-cwd>"
_GIT_BASH_DRIVE_RE = re.compile(r"^/([A-Za-z])(/|$)")
_PYTHON_VERB_RE = re.compile(r"^(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?$")
_PYTHON_INLINE_FLAG_RE = re.compile(r"^-[bBdEiIOqsSuvP]*c(.*)$")
_PYTHON_VALUE_FLAGS = frozenset({"-W", "-X", "--check-hash-based-pycs"})
_PROTECTED_BRANCHES = frozenset({"main", "master"})

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class _Segment:
    tokens: tuple[str, ...]
    raw_tokens: tuple[str, ...]
    redirections: tuple[str, ...]
    piped_in: bool
    piped_out: bool
    background: bool = False
    # Shell nesting path: `()` is the top level, each wrapper or `$(...)` adds one level.
    scope: tuple[int, ...] = ()
    # Inside an `if`/`while`/`for`/`case` body, which may not run.
    conditional: bool = False
    # Inside a function body, which runs later from an unknown directory.
    deferred: bool = False


def _facade() -> ModuleType | None:
    """Return the loaded `guards` facade module without importing it (zero cycle)."""
    return sys.modules.get("guards")


def _facade_attr(name: str, default: _T) -> _T:
    facade = _facade()
    if facade is None:
        return default
    return cast(_T, vars(facade).get(name, default))


def _os_name() -> str:
    os_obj = _facade_attr("os", os)
    return str(getattr(os_obj, "name", os.name))


def _is_windows() -> bool:
    return _os_name() == "nt"


def _facade_is_windows() -> bool:
    fn = _facade_attr("_is_windows", _is_windows)
    return bool(fn())


def _strip_win32_device_prefix(posix_path: str) -> str:
    """Strip Win32 device/extended-length prefixes (`\\\\?\\`, `\\\\.\\`, `\\\\?\\UNC\\`).

    On Windows, also turn a Git Bash drive path (`/c/Users/x`) into `C:/Users/x`.
    """
    if _facade_is_windows():
        drive = _GIT_BASH_DRIVE_RE.match(posix_path)
        if drive:
            return f"{drive.group(1).upper()}:/{posix_path[drive.end() :]}"
    lowered = posix_path.lower()
    if lowered.startswith(("//?/unc/", "//./unc/")):
        return "//" + posix_path[8:]
    if posix_path.startswith(("//?/", "//./")):
        return posix_path[4:]
    return posix_path


def _norm_win_segment(segment: str) -> str:
    if segment in ("", ".", "..") or (len(segment) == 2 and segment[1] == ":"):
        return segment
    if len(segment) >= 2 and segment[0].isalpha() and segment[1] == ":":
        drive, rest = segment[:2], segment[2:]
    else:
        drive, rest = "", segment
    base = rest.split(":", 1)[0] if ":" in rest else rest
    cleaned = base.rstrip(". ") or base
    return f"{drive}{cleaned}"


def _norm_win_segments(posix_path: str) -> str:
    """On Windows, strip trailing dots/spaces and NTFS `:stream` suffixes per segment."""
    if not posix_path or not _facade_is_windows():
        return posix_path
    has_drive_root = len(posix_path) >= 3 and posix_path[0].isalpha() and posix_path[1:3] == ":/"
    if has_drive_root:
        # `..` can never climb above the drive root (`C:\..` is `C:\`), so normalize the rest.
        rest = "/".join(_norm_win_segment(p) for p in posix_path[2:].split("/"))
        return posix_path[:2] + posixpath.normpath("/" + rest.lstrip("/"))
    parts = [_norm_win_segment(p) for p in posix_path.split("/")]
    return posixpath.normpath("/".join(parts))


def _normalize_input_path(path: str) -> str:
    """Return normalized POSIX-slashed path without Win32 device prefixes or NTFS/dot quirks."""
    return _norm_win_segments(_strip_win32_device_prefix(path.replace("\\", "/")))


def _resolve_git_dir(git_marker: Path, wt_root: Path) -> Path | None:
    try:
        lines = git_marker.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    if not lines:
        return None
    first_line = lines[0].strip()
    if not first_line.startswith("gitdir:"):
        return None
    raw_gitdir = first_line[len("gitdir:") :].strip()
    if not raw_gitdir:
        return None
    gitdir = Path(raw_gitdir)
    if not gitdir.is_absolute():
        gitdir = wt_root / gitdir
    try:
        return gitdir.resolve()
    except OSError:
        return None


def _linked_worktree_root(resolved_candidate: Path, resolved_root: Path) -> Path | None:
    """Return the worktree root if `resolved_candidate` is inside a worktree of `resolved_root`."""
    try:
        worktrees_dir = (resolved_root / ".git" / "worktrees").resolve()
    except OSError:
        return None
    for ancestor in (resolved_candidate, *resolved_candidate.parents):
        git_marker = ancestor / ".git"
        try:
            if git_marker.is_dir():
                return None
            if not git_marker.is_file():
                continue
        except OSError:
            return None
        resolved_gitdir = _resolve_git_dir(git_marker, ancestor)
        if resolved_gitdir is None:
            return None
        if resolved_gitdir != worktrees_dir and resolved_gitdir.is_relative_to(worktrees_dir):
            return ancestor
        return None
    return None


def repo_relative(path: str, cwd: str, root: Path = REPO_ROOT) -> str | None:
    """Return POSIX path relative to `root` (or linked worktree), or None if outside."""
    if not path:
        return None
    normalized = _normalize_input_path(path)
    candidate = Path(normalized)
    if not candidate.is_absolute():
        base = _normalize_input_path(cwd) if cwd else ""
        candidate = Path(base or root) / candidate
    try:
        resolved_candidate = candidate.resolve()
        resolved_root = root.resolve()
    except OSError:
        return None
    try:
        rel = resolved_candidate.relative_to(resolved_root).as_posix()
        return _norm_win_segments(rel)
    except ValueError:
        wt_root = _linked_worktree_root(resolved_candidate, resolved_root)
        if wt_root is None:
            return None
        try:
            rel = resolved_candidate.relative_to(wt_root.resolve()).as_posix()
        except (OSError, ValueError):
            return None
        return _norm_win_segments(rel)


def _read_git_branch(git_dir: Path) -> str:
    head_path = git_dir / "HEAD"
    try:
        head_text = head_path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    prefix = "ref: refs/heads/"
    if head_text.startswith(prefix):
        return head_text[len(prefix) :].strip()
    return ""


def _worktree_info(path: Path) -> tuple[Path, bool, str] | None:
    """Return `(wt_root, is_linked, branch)` for the enclosing git worktree, or None."""
    try:
        resolved = path.resolve()
    except OSError:
        return None
    for ancestor in (resolved, *resolved.parents):
        git_marker = ancestor / ".git"
        try:
            if git_marker.is_dir():
                return ancestor, False, _read_git_branch(git_marker)
            if not git_marker.is_file():
                continue
        except OSError:
            return None
        resolved_gitdir = _resolve_git_dir(git_marker, ancestor)
        if resolved_gitdir is None:
            return None
        return ancestor, True, _read_git_branch(resolved_gitdir)
    return None


def _facade_worktree_info() -> Callable[[Path], tuple[Path, bool, str] | None]:
    return _facade_attr("_worktree_info", _worktree_info)


def _norm_case(value: str) -> str:
    return value.lower() if _os_name() == "nt" else value


def _has_short_flag(token: str, letter: str) -> bool:
    """True for single-dash flag clusters containing `letter` (`-f`, `-rf`, `-uf`)."""
    return token.startswith("-") and not token.startswith("--") and letter in token[1:]


def _resolve_under(target: str, base_dir: str) -> str:
    cleaned = _strip_win32_device_prefix(target.replace("\\", "/"))
    if not cleaned or not base_dir:
        return cleaned or target
    candidate = Path(cleaned)
    if candidate.is_absolute() or _DRIVE_LETTER_RE.match(cleaned):
        return cleaned
    base = _strip_win32_device_prefix(base_dir.replace("\\", "/"))
    return str(Path(base) / candidate)


def _resolved_str(path: str, cwd: str, root: Path) -> str:
    candidate = Path(_normalize_input_path(path))
    if not candidate.is_absolute():
        base = _normalize_input_path(cwd) if cwd else ""
        candidate = Path(base or root) / candidate
    return str(candidate)


def _is_python_verb(verb: str) -> bool:
    """True for `python`, `python3`, `python3.11`, `py` and their `.exe` variants."""
    return bool(_PYTHON_VERB_RE.fullmatch(verb))


def _parse_inline_python(
    verb: str, args: Sequence[str]
) -> tuple[bool, str, tuple[str, ...]] | None:
    """Return `(has_code, code, extra_args)` for `python [-flags] -c ...`, else None."""
    if not _is_python_verb(verb):
        return None
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if tok in ("--", "-", "-m") or not tok.startswith("-"):
            return None
        match = _PYTHON_INLINE_FLAG_RE.fullmatch(tok)
        if match is not None:
            attached = match.group(1)
            if attached:
                return True, attached, tuple(args[idx + 1 :])
            if idx + 1 < len(args):
                return True, args[idx + 1], tuple(args[idx + 2 :])
            return False, "", ()
        if tok in _PYTHON_VALUE_FLAGS:
            idx += 2
            continue
        idx += 1
    return None


__all__ = [
    "FULL_WRITE_TOOLS",
    "REPO_ROOT",
    "_DRIVE_LETTER_RE",
    "_DYNAMIC_PATH_CHARS",
    "_PROTECTED_BRANCHES",
    "_PYTHON_INLINE_FLAG_RE",
    "_Segment",
    "_UNRESOLVED_CWD",
    "_facade",
    "_facade_attr",
    "_facade_is_windows",
    "_facade_worktree_info",
    "_has_short_flag",
    "_is_python_verb",
    "_is_windows",
    "_linked_worktree_root",
    "_norm_case",
    "_norm_win_segment",
    "_norm_win_segments",
    "_normalize_input_path",
    "_os_name",
    "_parse_inline_python",
    "_read_git_branch",
    "_resolve_git_dir",
    "_resolve_under",
    "_resolved_str",
    "_strip_win32_device_prefix",
    "_worktree_info",
    "repo_relative",
]
