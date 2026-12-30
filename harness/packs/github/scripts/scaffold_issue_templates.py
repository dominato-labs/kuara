"""Opt-in scaffolder for GitHub Issue Forms templates in `.github/ISSUE_TEMPLATE/`.

Copies the canonical `config.yml`, `bug_report.yml`, and `feature_request.yml`
templates from the `github` pack without overwriting existing files and while
failing closed on invalid targets, invalid `--repo` slugs, symlinks, or path
traversal attempts.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

TEMPLATE_NAMES = ("config.yml", "bug_report.yml", "feature_request.yml")
REPO_PLACEHOLDER = "<owner>/<repo>"
REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
RELATIVE_TARGET_DIR = ".github/ISSUE_TEMPLATE"
DEFAULT_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "ISSUE_TEMPLATE"


class ValidationError(ValueError):
    """Raised when CLI arguments or target paths fail fail-closed validation."""


class TemplateSourceError(RuntimeError):
    """Raised when canonical template sources in the pack are missing or invalid."""


@dataclass(frozen=True)
class ScaffoldResult:
    """Outcome of projecting or previewing GitHub Issue Forms templates."""

    target_dir: str
    dry_run: bool
    repo: str | None
    created: list[str]
    skipped: list[str]
    would_create: list[str]

    def to_dict(self) -> dict[str, object]:
        """Serialize the result into the documented JSON contract."""
        return {
            "target_dir": self.target_dir,
            "dry_run": self.dry_run,
            "repo": self.repo,
            "created": list(self.created),
            "skipped": list(self.skipped),
            "would_create": list(self.would_create),
        }


def _is_within(candidate: Path, root: Path) -> bool:
    """Return True when `candidate` resolves inside `root`."""
    return candidate.is_relative_to(root)


def _validate_repo(repo: str) -> str:
    """Validate `<owner>/<repo>` slug strictly against path traversal and injection."""
    if not REPO_SLUG_RE.fullmatch(repo) or ".." in repo:
        raise ValidationError(f"invalid --repo value {repo!r}; expected <owner>/<repo>")
    owner, name = repo.split("/", 1)
    if owner in (".", "..") or name in (".", ".."):
        raise ValidationError(f"invalid --repo value {repo!r}; expected <owner>/<repo>")
    return repo


def _validate_target_root(target: Path) -> Path:
    """Verify `--target` exists, is a directory, and is not a symlink."""
    if target.is_symlink():
        raise ValidationError("refusing symlink or path escape at --target")
    if not target.exists() or not target.is_dir():
        raise ValidationError(f"target directory does not exist or is not a directory: {target}")
    return target.resolve()


def _validate_subdir(path: Path, target_root: Path, label: str) -> None:
    """Ensure an intermediate directory is neither a symlink nor outside `target_root`."""
    if path.is_symlink():
        raise ValidationError(f"refusing symlink or path escape at {label}")
    if path.exists():
        if not path.is_dir():
            raise ValidationError(f"expected directory at {label}, found non-directory")
        if not _is_within(path.resolve(), target_root):
            raise ValidationError(f"refusing symlink or path escape at {label}")


def _load_template_contents(templates_dir: Path, repo: str | None) -> dict[str, bytes]:
    """Read all canonical templates and optionally substitute `<owner>/<repo>` in `config.yml`."""
    if not templates_dir.is_dir():
        raise TemplateSourceError(f"templates directory not found: {templates_dir}")

    contents: dict[str, bytes] = {}
    for name in TEMPLATE_NAMES:
        src = templates_dir / name
        if src.is_symlink() or not src.is_file():
            raise TemplateSourceError(f"missing or invalid canonical template: {name}")
        text = src.read_text(encoding="utf-8")
        if name == "config.yml" and repo is not None:
            text = text.replace(REPO_PLACEHOLDER, repo)
        contents[name] = text.encode("utf-8")
    return contents


def _write_new_file_exclusive(dest: Path, data: bytes) -> None:
    """Create `dest` exclusively without following symlinks and without overwriting."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(dest, flags, 0o644)
    try:
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(data)
    finally:
        if fd >= 0:
            os.close(fd)


def scaffold_issue_templates(
    target: Path,
    *,
    repo: str | None = None,
    dry_run: bool = False,
    templates_dir: Path = DEFAULT_TEMPLATES_DIR,
) -> ScaffoldResult:
    """Project the 3 opt-in Issue Forms templates into `<target>/.github/ISSUE_TEMPLATE/`."""
    validated_repo = _validate_repo(repo) if repo is not None else None
    target_root = _validate_target_root(target)

    dot_github = target / ".github"
    _validate_subdir(dot_github, target_root, ".github")
    issue_tpl_dir = dot_github / "ISSUE_TEMPLATE"
    _validate_subdir(issue_tpl_dir, target_root, RELATIVE_TARGET_DIR)

    # Validate every destination path before touching the filesystem to avoid partial writes.
    to_write: list[str] = []
    skipped: list[str] = []
    for name in TEMPLATE_NAMES:
        dest = issue_tpl_dir / name
        if dest.is_symlink():
            raise ValidationError(
                f"refusing symlink or path escape at {RELATIVE_TARGET_DIR}/{name}"
            )
        if not _is_within(dest.resolve(strict=False), target_root):
            raise ValidationError(
                f"refusing symlink or path escape at {RELATIVE_TARGET_DIR}/{name}"
            )
        if dest.exists():
            skipped.append(name)
        else:
            to_write.append(name)

    contents = _load_template_contents(templates_dir, validated_repo)

    if dry_run:
        return ScaffoldResult(
            target_dir=RELATIVE_TARGET_DIR,
            dry_run=True,
            repo=validated_repo,
            created=[],
            skipped=skipped,
            would_create=to_write,
        )

    created: list[str] = []
    if to_write:
        issue_tpl_dir.mkdir(parents=True, exist_ok=True)
        for name in to_write:
            dest = issue_tpl_dir / name
            _write_new_file_exclusive(dest, contents[name])
            created.append(name)

    return ScaffoldResult(
        target_dir=RELATIVE_TARGET_DIR,
        dry_run=False,
        repo=validated_repo,
        created=created,
        skipped=skipped,
        would_create=[],
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scaffold_issue_templates.py",
        description="Project opt-in GitHub Issue Forms templates into .github/ISSUE_TEMPLATE/.",
    )
    parser.add_argument(
        "--target",
        required=True,
        type=Path,
        help="Path to the target repository root directory.",
    )
    parser.add_argument(
        "--repo",
        default=None,
        help="Optional GitHub repository slug (<owner>/<repo>) to populate config.yml.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview files that would be created without modifying the filesystem.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON summary to stdout.",
    )
    return parser


def _format_text(result: ScaffoldResult) -> str:
    """Format a concise human-readable summary."""
    mode = "dry-run" if result.dry_run else "applied"
    parts = [f"{result.target_dir} ({mode})"]
    if result.created:
        parts.append(f"created: {', '.join(result.created)}")
    if result.would_create:
        parts.append(f"would_create: {', '.join(result.would_create)}")
    if result.skipped:
        parts.append(f"skipped: {', '.join(result.skipped)}")
    return "\n".join(parts)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning 0 (ok), 2 (validation error), or 1 (unexpected/source error)."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        result = scaffold_issue_templates(
            args.target,
            repo=args.repo,
            dry_run=args.dry_run,
        )
    except ValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (TemplateSourceError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(_format_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
