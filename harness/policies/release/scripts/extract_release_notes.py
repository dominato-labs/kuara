"""Extract release notes for a single version from CHANGELOG.md (stdlib only).

Usage:
    extract_release_notes.py [--changelog PATH] [--pyproject PATH]
        [--version X.Y.Z] [--output PATH] [--github-output PATH]

Exit codes:
    0: Release notes extracted successfully.
    1: Validation or lookup error (invalid SemVer, missing or empty section).
    2: CLI usage or I/O error (missing, non-regular, oversized, or non-UTF-8 file).
"""

from __future__ import annotations

import argparse
import re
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
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")
_H2_VERSION_RE = re.compile(r"^##\s+\[([^\]]+)\](?:\s+-\s+.*)?$")
_LINK_DEF_RE = re.compile(r"^\[[^\]]+\]:\s*\S+")


def _error(message: str, code: int) -> int:
    print(f"release-notes: {message}", file=sys.stderr)
    return code


def _read_utf8_file(path: Path, label: str) -> tuple[str | None, str | None]:
    try:
        if path.is_symlink():
            return None, f"{label} must not be a symlink"
        if not path.exists():
            return None, f"{label} not found"
        if not path.is_file():
            return None, f"{label} is not a regular file"
        size = path.stat().st_size
        if size > _MAX_FILE_BYTES:
            return None, f"{label} exceeds {_MAX_FILE_BYTES} bytes"
        raw = path.read_bytes()
        if len(raw) > _MAX_FILE_BYTES:
            return None, f"{label} exceeds {_MAX_FILE_BYTES} bytes"
        return raw.decode("utf-8", errors="strict"), None
    except UnicodeDecodeError:
        return None, f"{label} is not valid UTF-8"
    except OSError:
        return None, f"cannot read {label}"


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
    stripped = version.strip()
    return stripped if stripped else None


def extract_section(changelog: str, version: str) -> str | None:
    """Return trimmed body for `## [version]`, `""` if empty, or None if absent."""
    fence_char: str | None = None
    found = False
    body_lines: list[str] = []

    for raw_line in changelog.splitlines():
        stripped = raw_line.strip()
        if fence_char is None:
            if stripped.startswith(("```", "~~~")):
                fence_char = stripped[0]
                if found:
                    body_lines.append(raw_line)
                continue
        else:
            if stripped.startswith(fence_char * 3):
                fence_char = None
            if found:
                body_lines.append(raw_line)
            continue

        if stripped.startswith("## "):
            if found:
                break
            match = _H2_VERSION_RE.match(stripped)
            if match is not None and match.group(1) == version:
                found = True
            continue

        if found:
            body_lines.append(raw_line)

    if not found:
        return None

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

    notes = extract_section(changelog_text, version)
    if notes is None:
        return _error("requested version section not found", 1)
    if not notes:
        return _error("requested version section is empty", 1)

    rendered = f"{notes}\n"
    if parsed.output is not None:
        try:
            if parsed.output.is_symlink():
                return _error("output path must not be a symlink", 2)
            parsed.output.parent.mkdir(parents=True, exist_ok=True)
            parsed.output.write_text(rendered, encoding="utf-8")
        except OSError:
            return _error("cannot write output file", 2)
    else:
        sys.stdout.write(rendered)

    if parsed.github_output is not None:
        try:
            if parsed.github_output.is_symlink():
                return _error("github-output path must not be a symlink", 2)
            parsed.github_output.parent.mkdir(parents=True, exist_ok=True)
            with parsed.github_output.open("a", encoding="utf-8") as handle:
                handle.write(f"version={version}\n")
        except OSError:
            return _error("cannot append to github-output file", 2)

    return 0


if __name__ == "__main__":
    sys.exit(main())
