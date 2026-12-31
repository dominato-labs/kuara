"""Extract release notes for a single version from CHANGELOG.md (stdlib only).

Usage:
    extract_release_notes.py [--changelog PATH] [--pyproject PATH]
        [--version X.Y.Z] [--output PATH] [--github-output PATH]

Exit codes:
    0: Release notes extracted successfully.
    1: Validation or lookup error (invalid SemVer, missing or empty section, unterminated
       code fence).
    2: CLI usage or I/O error (missing, symlinked, non-regular, oversized, or non-UTF-8 file).
"""

from __future__ import annotations

import argparse
import os
import re
import stat
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import cast

USAGE = (
    "usage: extract_release_notes.py [--changelog PATH] [--pyproject PATH] "
    "[--version X.Y.Z] [--output PATH] [--github-output PATH]"
)

_MAX_FILE_BYTES = 1_048_576
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")
_H2_HEADING_RE = re.compile(r"^ {0,3}## ")
_H2_VERSION_RE = re.compile(r"^##\s+\[([^\]]+)\](?:\s+-\s+.*)?$")
_LINK_DEF_RE = re.compile(r"^\[[^\]]+\]:\s*\S+")
# CommonMark fenced code blocks: up to 3 spaces of indentation, then >= 3 backticks or tildes.
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")


def _error(message: str, code: int) -> int:
    print(f"release-notes: {message}", file=sys.stderr)
    return code


def _read_utf8_file(path: Path, label: str) -> tuple[str | None, str | None]:
    try:
        # O_NONBLOCK keeps a FIFO from blocking the open before the S_ISREG check.
        fd = os.open(path, os.O_RDONLY | _O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        return None, f"{label} not found"
    except OSError:
        if path.is_symlink():
            return None, f"{label} must not be a symlink"
        return None, f"cannot read {label}"
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None, f"{label} is not a regular file"
        chunks: list[bytes] = []
        remaining = _MAX_FILE_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        if len(raw) > _MAX_FILE_BYTES:
            return None, f"{label} exceeds {_MAX_FILE_BYTES} bytes"
        return raw.decode("utf-8", errors="strict"), None
    except UnicodeDecodeError:
        return None, f"{label} is not valid UTF-8"
    except OSError:
        return None, f"cannot read {label}"
    finally:
        os.close(fd)


def _write_file(path: Path, text: str, flags: int) -> None:
    """Write `text` to `path` without following a symlink in the final component."""
    fd = os.open(path, flags | _O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def read_project_version(text: str) -> str | None:
    """Return `[project].version` from TOML text, or None if missing/invalid."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    project = data.get("project")
    if not isinstance(project, dict):
        return None
    version = cast(dict[str, object], project).get("version")
    if not isinstance(version, str):
        return None
    return version if version else None


def extract_section(changelog: str, version: str) -> str | None:
    """Return trimmed body for `## [version]`, `""` if empty, or None if absent.

    Raises ValueError when the requested section ends inside an unterminated code fence.
    """
    fence: str | None = None
    found = False
    body_lines: list[str] = []

    for raw_line in changelog.splitlines():
        if fence is None:
            opening = _FENCE_OPEN_RE.match(raw_line)
            if opening is not None and not (opening.group(1)[0] == "`" and "`" in opening.group(2)):
                fence = opening.group(1)
                if found:
                    body_lines.append(raw_line)
                continue
        else:
            closing = _FENCE_CLOSE_RE.match(raw_line)
            if (
                closing is not None
                and closing.group(1)[0] == fence[0]
                and len(closing.group(1)) >= len(fence)
            ):
                fence = None
            if found:
                body_lines.append(raw_line)
            continue

        if _H2_HEADING_RE.match(raw_line) is not None:
            if found:
                break
            match = _H2_VERSION_RE.match(raw_line.strip())
            if match is not None and match.group(1) == version:
                found = True
            continue

        if found:
            body_lines.append(raw_line)

    if not found:
        return None
    if fence is not None:
        raise ValueError("unterminated code fence")

    while body_lines and not body_lines[0].strip():
        body_lines.pop(0)

    while body_lines:
        last = body_lines[-1].strip()
        if not last or _LINK_DEF_RE.match(last):
            body_lines.pop()
        else:
            break

    return "\n".join(body_lines)


def _parse_args(argv: Sequence[str]) -> tuple[argparse.Namespace | None, int]:
    parser = argparse.ArgumentParser(prog="extract_release_notes.py")
    parser.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    parser.add_argument("--pyproject", type=Path, default=Path("pyproject.toml"))
    parser.add_argument("--version", default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--github-output", type=Path, default=None)
    try:
        return parser.parse_args(list(argv)), 0
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return None, code


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for extracting release notes."""
    args_list = list(sys.argv[1:] if argv is None else argv)
    parsed, parse_code = _parse_args(args_list)
    if parsed is None:
        if parse_code != 0:
            return _error(f"invalid arguments ({USAGE})", 2)
        return 0

    version: str | None = parsed.version
    if version is None:
        pyproject_text, err = _read_utf8_file(parsed.pyproject, "pyproject")
        if err is not None or pyproject_text is None:
            return _error(err or "cannot read pyproject", 2)
        version = read_project_version(pyproject_text)

    if not version or _SEMVER_RE.fullmatch(version) is None:
        return _error("invalid or missing SemVer version", 1)

    changelog_text, err = _read_utf8_file(parsed.changelog, "changelog")
    if err is not None or changelog_text is None:
        return _error(err or "cannot read changelog", 2)

    try:
        notes = extract_section(changelog_text, version)
    except ValueError as exc:
        return _error(str(exc), 1)
    if notes is None:
        return _error("requested version section not found", 1)
    if not notes:
        return _error("requested version section is empty", 1)

    rendered = f"{notes}\n"
    if parsed.output is not None:
        try:
            parsed.output.parent.mkdir(parents=True, exist_ok=True)
            _write_file(parsed.output, rendered, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
        except OSError:
            if parsed.output.is_symlink():
                return _error("output path must not be a symlink", 2)
            return _error("cannot write output file", 2)
    else:
        sys.stdout.write(rendered)

    if parsed.github_output is not None:
        try:
            parsed.github_output.parent.mkdir(parents=True, exist_ok=True)
            _write_file(
                parsed.github_output,
                f"version={version}\n",
                os.O_WRONLY | os.O_CREAT | os.O_APPEND,
            )
        except OSError:
            if parsed.github_output.is_symlink():
                return _error("github-output path must not be a symlink", 2)
            return _error("cannot append to github-output file", 2)

    return 0


if __name__ == "__main__":
    sys.exit(main())
