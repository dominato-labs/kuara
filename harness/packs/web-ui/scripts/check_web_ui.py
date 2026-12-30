"""Hybrid web-ui sanity gate: prefer biome/stylelint/playwright+axe, fallback stdlib-only.

Checks:
  1. Optional local/PATH binaries (`biome`, `stylelint`, `playwright` with validated
     `<root>/node_modules/@axe-core/playwright` and `*axe*.spec.*` / `*a11y*.spec.*`).
  2. Always-active stdlib-only static analyzer:
     - CSS: `css-no-transition-all`, `css-no-raw-100vh` (without `dvh`/`svh` in same declaration)
     - DTCG (`*tokens*.json`): `dtcg-token-schema` (`$value` and valid `$type`)
     - HTML/JSX/TSX/Vue accessibility: `a11y-img-alt`, `a11y-html-lang`,
       `a11y-empty-interactive`, `a11y-input-label`

Usage:
  python harness/packs/web-ui/scripts/check_web_ui.py [--root PATH] [PATH ...]

Exit code: 0 when clean, 1 on violations or tool failures, 2 on CLI/IO errors.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil

# Bandit B404: executes validated local/PATH UI binaries with explicit argv and shell=False.
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

WhichFn = Callable[[str], str | None]


class ToolRunner(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


UI_EXTENSIONS = frozenset({".html", ".css", ".tsx", ".jsx", ".vue"})
MARKUP_EXTENSIONS = frozenset({".html", ".tsx", ".jsx", ".vue"})
IGNORE_DIRS = frozenset(
    {
        ".git",
        ".harness",
        ".next",
        ".nuxt",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "venv",
    }
)
STATIC_EXCLUDED_DIRS = frozenset({"test", "tests", "__tests__", "e2e", "fixtures"})
ROOT_EXCLUDED_DIRS = frozenset({"docs"})
VALID_DTCG_TYPES = frozenset(
    {
        "border",
        "color",
        "cubicBezier",
        "dimension",
        "duration",
        "fontFamily",
        "fontWeight",
        "gradient",
        "number",
        "shadow",
        "strokeStyle",
        "transition",
        "typography",
    }
)
EXEMPT_INPUT_TYPES = frozenset({"hidden", "submit", "button", "reset"})
VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_TRANSITION_ALL_RE = re.compile(r"\btransition\s*:\s*all\b", re.IGNORECASE)
_RAW_100VH_RE = re.compile(r"\b100vh\b", re.IGNORECASE)
_DVH_SVH_RE = re.compile(r"\b\d*(?:\.\d+)?(?:dvh|svh)\b", re.IGNORECASE)
_ATTR_NAME_RE = re.compile(r"[A-Za-z_:@][A-Za-z0-9_.:-]*")

BIOME_TIMEOUT = 60
STYLELINT_TIMEOUT = 60
PLAYWRIGHT_TIMEOUT = 120


@dataclass(frozen=True, slots=True)
class Finding:
    """Single static or external tool finding."""

    path: str
    line: int
    rule: str
    message: str

    def format(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


def resolve_node_binary(
    name: str,
    root: Path,
    *,
    which: WhichFn | None = None,
    is_windows: bool | None = None,
) -> str | None:
    """Resolve a Node CLI from `<root>/node_modules/.bin/` (confined to root) or `which(name)`."""
    resolved_root = root.resolve()
    win = (os.name == "nt") if is_windows is None else is_windows
    candidates = (f"{name}.cmd", f"{name}.exe", name) if win else (name,)
    bin_dir = resolved_root / "node_modules" / ".bin"

    for candidate_name in candidates:
        candidate = bin_dir / candidate_name
        if not (candidate.exists() or candidate.is_symlink()):
            continue
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_file() and resolved.is_relative_to(resolved_root):
            return str(resolved)

    which_fn = shutil.which if which is None else which
    return which_fn(name)


def has_valid_axe_playwright(root: Path) -> bool:
    """Return True when `<root>/node_modules/@axe-core/playwright` exists inside `root`."""
    resolved_root = root.resolve()
    pkg = resolved_root / "node_modules" / "@axe-core" / "playwright"
    if not (pkg.exists() or pkg.is_symlink()):
        return False
    try:
        resolved = pkg.resolve(strict=True)
    except OSError:
        return False
    return resolved.is_dir() and resolved.is_relative_to(resolved_root)


def run_tool(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Execute an external tool with explicit argv, shell=False, and bounded timeout."""
    # Bandit B603: argv uses validated local/PATH binary paths and explicit args, shell=False.
    return subprocess.run(  # nosec B603
        list(argv),
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        timeout=timeout,
        check=False,
    )


def _is_token_file(path: Path) -> bool:
    return fnmatch.fnmatchcase(path.name, "*tokens*.json")


def _is_axe_spec(path: Path) -> bool:
    return fnmatch.fnmatchcase(path.name, "*axe*.spec.*") or fnmatch.fnmatchcase(
        path.name, "*a11y*.spec.*"
    )


def _is_excluded_static_path(path: Path, resolved_root: Path) -> bool:
    """Exclude test files, test directories, fixtures, and top-level docs from UI/token linting."""
    try:
        rel_parts = path.relative_to(resolved_root).parts
    except ValueError:
        return False
    if len(rel_parts) > 1 and rel_parts[0].lower() in ROOT_EXCLUDED_DIRS:
        return True
    if any(part.lower() in STATIC_EXCLUDED_DIRS for part in rel_parts[:-1]):
        return True
    name_lower = path.name.lower()
    return ".test." in name_lower or ".spec." in name_lower


def _resolve_contained(path: Path, resolved_root: Path) -> Path | None:
    """Return `path.resolve(strict=True)` when it stays inside `resolved_root`, else None."""
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_file() or not resolved.is_relative_to(resolved_root):
        return None
    return resolved


def collect_target_files(
    root: Path, explicit_paths: Sequence[str] = ()
) -> tuple[list[Path], list[Path], list[Path]]:
    """Collect (ui_files, token_files, axe_specs) under `root`, pruning ignored dirs."""
    resolved_root = root.resolve()
    ui_files: list[Path] = []
    token_files: list[Path] = []
    axe_specs: list[Path] = []

    if explicit_paths:
        candidates: list[Path] = []
        for raw in explicit_paths:
            candidate = Path(raw)
            if not candidate.is_absolute():
                candidate = resolved_root / candidate
            resolved = candidate.resolve()
            if not resolved.is_relative_to(resolved_root):
                raise ValueError(f"path escapes root: {raw}")
            if resolved.is_file():
                candidates.append(resolved)
            elif resolved.is_dir():
                for dirpath, dirnames, filenames in os.walk(resolved):
                    dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
                    for name in sorted(filenames):
                        contained = _resolve_contained(Path(dirpath) / name, resolved_root)
                        if contained is not None:
                            candidates.append(contained)
        seen: set[Path] = set()
        for file_path in candidates:
            if file_path in seen:
                continue
            seen.add(file_path)
            if not _is_excluded_static_path(file_path, resolved_root):
                if file_path.suffix.lower() in UI_EXTENSIONS:
                    ui_files.append(file_path)
                if _is_token_file(file_path):
                    token_files.append(file_path)
            if _is_axe_spec(file_path):
                axe_specs.append(file_path)
        return sorted(ui_files), sorted(token_files), sorted(axe_specs)

    for dirpath, dirnames, filenames in os.walk(resolved_root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
        base = Path(dirpath)
        for name in sorted(filenames):
            file_path = _resolve_contained(base / name, resolved_root)
            if file_path is None:
                continue
            if not _is_excluded_static_path(file_path, resolved_root):
                if file_path.suffix.lower() in UI_EXTENSIONS:
                    ui_files.append(file_path)
                if _is_token_file(file_path):
                    token_files.append(file_path)
            if _is_axe_spec(file_path):
                axe_specs.append(file_path)

    return ui_files, token_files, axe_specs


def _strip_css_comments_preserve_lines(text: str) -> str:
    """Replace CSS /* ... */ comment bodies with spaces while keeping newlines intact."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_quote: str | None = None
    while i < n:
        ch = text[i]
        if in_quote is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def scan_css_text(text: str, rel_path: str) -> list[Finding]:
    """Check CSS text for `transition: all` and raw `100vh` without `dvh`/`svh`."""
    cleaned = _strip_css_comments_preserve_lines(text)
    findings: list[Finding] = []

    for lineno, line in enumerate(cleaned.splitlines(), start=1):
        if _TRANSITION_ALL_RE.search(line):
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "css-no-transition-all",
                    "avoid `transition: all`; name explicit properties such as transform/opacity",
                )
            )

    # Split into declarations separated by `;`, `{`, or `}` while tracking line offsets.
    decl_start_offset = 0
    in_quote: str | None = None
    i = 0
    n = len(cleaned)
    while i <= n:
        ch = cleaned[i] if i < n else ";"
        if i < n and in_quote is not None:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if i < n and ch in ('"', "'"):
            in_quote = ch
            i += 1
            continue
        if ch in (";", "{", "}") or i == n:
            decl = cleaned[decl_start_offset:i]
            match = _RAW_100VH_RE.search(decl)
            if match is not None and _DVH_SVH_RE.search(decl) is None:
                lineno = cleaned[: decl_start_offset + match.start()].count("\n") + 1
                findings.append(
                    Finding(
                        rel_path,
                        lineno,
                        "css-no-raw-100vh",
                        "avoid raw `100vh` without `dvh` or `svh` in the same declaration",
                    )
                )
            decl_start_offset = i + 1
        i += 1

    return findings


def _find_json_key_line(text: str, key: str) -> int:
    match = re.search(rf'"{re.escape(key)}"\s*:', text)
    if match is None:
        return 1
    return text[: match.start()].count("\n") + 1


def _validate_dtcg_node(
    node: dict[str, object],
    *,
    inherited_type: str | None,
    rel_path: str,
    raw_text: str,
    node_key: str,
    findings: list[Finding],
) -> None:
    raw_type = node.get("$type")
    if "$type" in node and (not isinstance(raw_type, str) or raw_type not in VALID_DTCG_TYPES):
        findings.append(
            Finding(
                rel_path,
                _find_json_key_line(raw_text, "$type"),
                "dtcg-token-schema",
                f"invalid DTCG `$type` value {raw_type!r}",
            )
        )
        return

    effective_type = raw_type if isinstance(raw_type, str) else inherited_type

    if "$value" in node:
        value = node["$value"]
        if value is None or (isinstance(value, str) and not value.strip()):
            findings.append(
                Finding(
                    rel_path,
                    _find_json_key_line(raw_text, node_key or "$value"),
                    "dtcg-token-schema",
                    f"token `{node_key or '<root>'}` has empty `$value`",
                )
            )
        if effective_type is None or effective_type not in VALID_DTCG_TYPES:
            findings.append(
                Finding(
                    rel_path,
                    _find_json_key_line(raw_text, node_key or "$value"),
                    "dtcg-token-schema",
                    f"token `{node_key or '<root>'}` is missing a valid `$type`",
                )
            )
        return

    children = {k: v for k, v in node.items() if not k.startswith("$")}
    if not children:
        findings.append(
            Finding(
                rel_path,
                _find_json_key_line(raw_text, node_key) if node_key else 1,
                "dtcg-token-schema",
                f"token node `{node_key or '<root>'}` has no `$value` or child token groups",
            )
        )
        return

    for child_key, child_val in children.items():
        if isinstance(child_val, dict):
            _validate_dtcg_node(
                cast(dict[str, object], child_val),
                inherited_type=effective_type,
                rel_path=rel_path,
                raw_text=raw_text,
                node_key=child_key,
                findings=findings,
            )
        else:
            findings.append(
                Finding(
                    rel_path,
                    _find_json_key_line(raw_text, child_key),
                    "dtcg-token-schema",
                    f"leaf `{child_key}` must be a DTCG token object with `$value` and `$type`",
                )
            )


def scan_dtcg_text(text: str, rel_path: str) -> list[Finding]:
    """Validate DTCG token JSON syntax and `$value`/`$type` schema on leaf tokens."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return [
            Finding(
                rel_path,
                exc.lineno or 1,
                "dtcg-token-schema",
                f"invalid JSON in token file ({exc.msg})",
            )
        ]

    if not isinstance(parsed, dict):
        return [
            Finding(
                rel_path,
                1,
                "dtcg-token-schema",
                "DTCG token file root must be a JSON object",
            )
        ]

    findings: list[Finding] = []
    _validate_dtcg_node(
        cast(dict[str, object], parsed),
        inherited_type=None,
        rel_path=rel_path,
        raw_text=text,
        node_key="",
        findings=findings,
    )
    return findings


def _skip_jsx_braces(text: str, start: int) -> int:
    """Advance from `{` at `start` past balanced JSX braces, ignoring strings/comments."""
    depth = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ('"', "'", "`"):
            quote = ch
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if text[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _parse_tag_header(text: str, start: int) -> tuple[str, bool, bool, dict[str, str], int] | None:
    """Parse `<tag ...>` or `</tag>` at `start`.

    Returns `(tag_name_lower, is_closing, self_closing, attrs, end_index)` or `None`
    when `<` does not begin a well-formed HTML/JSX tag.
    """
    n = len(text)
    if start + 1 >= n:
        return None
    i = start + 1
    is_closing = False
    if text[i] == "/":
        is_closing = True
        i += 1
    if i >= n or not text[i].isalpha():
        return None
    name_start = i
    while i < n and (text[i].isalnum() or text[i] in ("-", "_", ".")):
        i += 1
    tag_name = text[name_start:i].lower()

    if is_closing:
        while i < n and text[i].isspace():
            i += 1
        if i < n and text[i] == ">":
            return tag_name, True, False, {}, i + 1
        return None

    attrs: dict[str, str] = {}
    self_closing = False
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            return None
        if text[i] == ">":
            return tag_name, False, self_closing, attrs, i + 1
        if text[i] == "/" and i + 1 < n and text[i + 1] == ">":
            return tag_name, False, True, attrs, i + 2
        if text[i] == "{":
            # JSX spread props `{...props}`
            i = _skip_jsx_braces(text, i)
            continue

        attr_match = _ATTR_NAME_RE.match(text, i)
        if attr_match is None:
            return None
        attr_name = attr_match.group(0).lower()
        i = attr_match.end()
        while i < n and text[i].isspace():
            i += 1
        if i < n and text[i] == "=":
            i += 1
            while i < n and text[i].isspace():
                i += 1
            if i >= n:
                return None
            if text[i] in ('"', "'"):
                quote = text[i]
                val_start = i + 1
                i += 1
                while i < n:
                    if text[i] == "\\" and i + 1 < n:
                        i += 2
                        continue
                    if text[i] == quote:
                        break
                    i += 1
                attrs[attr_name] = text[val_start:i]
                if i < n:
                    i += 1
            elif text[i] == "{":
                brace_end = _skip_jsx_braces(text, i)
                attrs[attr_name] = text[i:brace_end]
                i = brace_end
            else:
                val_start = i
                while i < n and not text[i].isspace() and text[i] not in (">", "/"):
                    i += 1
                attrs[attr_name] = text[val_start:i]
        else:
            attrs[attr_name] = ""
    return None


def _has_attr(attrs: dict[str, str], *names: str) -> bool:
    return any(name in attrs or f":{name}" in attrs or f"v-bind:{name}" in attrs for name in names)


def _has_nonempty_attr(attrs: dict[str, str], *names: str) -> bool:
    for key in names:
        for variant in (key, f":{key}", f"v-bind:{key}"):
            if variant in attrs and attrs[variant].strip() != "":
                return True
    return False


@dataclass
class _InteractiveEntry:
    tag: str
    line: int
    has_label: bool
    has_text: bool = False


def scan_markup_text(text: str, rel_path: str) -> list[Finding]:
    """Check HTML/JSX/TSX/Vue text for core WCAG accessibility defects."""
    findings: list[Finding] = []
    label_depth = 0
    label_for_ids: set[str] = set()
    recorded_inputs: list[tuple[int, dict[str, str], bool]] = []
    interactive_stack: list[_InteractiveEntry] = []

    i = 0
    n = len(text)
    line = 1

    def _advance_lines(start_idx: int, end_idx: int) -> None:
        nonlocal line
        line += text[start_idx:end_idx].count("\n")

    while i < n:
        if text.startswith("<!--", i):
            end = text.find("-->", i + 4)
            next_i = n if end == -1 else end + 3
            _advance_lines(i, next_i)
            i = next_i
            continue

        if text.startswith("{/*", i):
            end = text.find("*/}", i + 3)
            next_i = n if end == -1 else end + 3
            _advance_lines(i, next_i)
            i = next_i
            continue

        if text[i] == "<":
            parsed = _parse_tag_header(text, i)
            if parsed is not None:
                tag, is_closing, self_closing, attrs, tag_end = parsed
                tag_line = line

                if not is_closing and tag in ("script", "style") and not self_closing:
                    close_match = re.search(rf"</{tag}\s*>", text[tag_end:], re.IGNORECASE)
                    next_i = n if close_match is None else tag_end + close_match.end()
                    _advance_lines(i, next_i)
                    i = next_i
                    continue

                if is_closing:
                    if tag == "label":
                        label_depth = max(0, label_depth - 1)
                    elif tag in ("button", "a") and any(
                        entry.tag == tag for entry in interactive_stack
                    ):
                        while interactive_stack:
                            entry = interactive_stack.pop()
                            if entry.tag == tag:
                                if not entry.has_label and not entry.has_text:
                                    findings.append(
                                        Finding(
                                            rel_path,
                                            entry.line,
                                            "a11y-empty-interactive",
                                            f"<{entry.tag}> has no visible text, "
                                            "aria-label, or aria-labelledby",
                                        )
                                    )
                                break
                else:
                    is_void = self_closing or tag in VOID_TAGS
                    if tag == "img":
                        if not _has_attr(attrs, "alt"):
                            findings.append(
                                Finding(
                                    rel_path,
                                    tag_line,
                                    "a11y-img-alt",
                                    "<img> is missing an `alt` attribute",
                                )
                            )
                        elif attrs.get("alt", "").strip() != "" or _has_attr(attrs, ":alt"):
                            for entry in interactive_stack:
                                entry.has_text = True
                    elif tag == "html":
                        if not _has_nonempty_attr(attrs, "lang"):
                            findings.append(
                                Finding(
                                    rel_path,
                                    tag_line,
                                    "a11y-html-lang",
                                    "<html> is missing a non-empty `lang` attribute",
                                )
                            )
                    elif tag == "label":
                        for_val = attrs.get("for") or attrs.get("htmlfor") or ""
                        if for_val.strip():
                            label_for_ids.add(for_val.strip())
                        if not is_void:
                            label_depth += 1
                    elif tag == "input":
                        input_type = attrs.get("type", "text").strip().lower()
                        if input_type not in EXEMPT_INPUT_TYPES:
                            recorded_inputs.append((tag_line, attrs, label_depth > 0))
                    elif tag in ("button", "a"):
                        has_label = _has_nonempty_attr(attrs, "aria-label", "aria-labelledby")
                        if is_void:
                            if not has_label:
                                findings.append(
                                    Finding(
                                        rel_path,
                                        tag_line,
                                        "a11y-empty-interactive",
                                        f"<{tag}> has no visible text, "
                                        "aria-label, or aria-labelledby",
                                    )
                                )
                        else:
                            interactive_stack.append(_InteractiveEntry(tag, tag_line, has_label))

                _advance_lines(i, tag_end)
                i = tag_end
                continue

        if not text[i].isspace() and interactive_stack:
            for entry in interactive_stack:
                entry.has_text = True
        if text[i] == "\n":
            line += 1
        i += 1

    for input_line, attrs, wrapped in recorded_inputs:
        if wrapped or _has_nonempty_attr(attrs, "aria-label", "aria-labelledby"):
            continue
        input_id = attrs.get("id", "").strip()
        if input_id and input_id in label_for_ids:
            continue
        findings.append(
            Finding(
                rel_path,
                input_line,
                "a11y-input-label",
                "<input> is missing a <label>, aria-label, or aria-labelledby",
            )
        )

    findings.sort(key=lambda item: (item.line, item.rule))
    return findings


def _run_external_tool(
    name: str,
    argv: Sequence[str],
    cwd: Path,
    timeout: int,
    runner: ToolRunner,
) -> tuple[bool, list[str]]:
    """Run an external tool; return `(ok, error_lines)`."""
    try:
        completed = runner(argv, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, [f"[web-ui-sanity] ERROR: {name} timed out after {timeout}s"]
    except OSError as exc:
        return False, [f"[web-ui-sanity] ERROR: {name} failed to execute ({exc})"]

    if completed.returncode == 0:
        return True, []

    details = (completed.stdout + "\n" + completed.stderr).strip()
    lines = [f"[web-ui-sanity] ERROR: {name} exited with code {completed.returncode}"]
    if details:
        lines.extend(details.splitlines()[:20])
    return False, lines


def run_checks(
    root: Path,
    explicit_paths: Sequence[str] = (),
    *,
    which: WhichFn | None = None,
    runner: ToolRunner | None = None,
) -> int:
    """Run preferred UI binaries when available and always execute stdlib static checks."""
    resolved_root = root.resolve()
    try:
        ui_files, token_files, axe_specs = collect_target_files(resolved_root, explicit_paths)
    except ValueError as exc:
        print(f"[web-ui-sanity] ERROR: {exc}", file=sys.stderr)
        return 2

    if not ui_files and not token_files:
        print("[web-ui-sanity] SKIP: no UI or token files found")
        return 0

    exec_fn = run_tool if runner is None else runner
    external_ran = False
    external_failed = False

    biome_bin = resolve_node_binary("biome", resolved_root, which=which)
    if biome_bin is not None and ui_files:
        external_ran = True
        rel_ui = [p.relative_to(resolved_root).as_posix() for p in ui_files]
        ok, err_lines = _run_external_tool(
            "biome", [biome_bin, "check", *rel_ui], resolved_root, BIOME_TIMEOUT, exec_fn
        )
        if not ok:
            external_failed = True
            for msg in err_lines:
                print(msg, file=sys.stderr)

    css_files = [p for p in ui_files if p.suffix.lower() == ".css"]
    stylelint_bin = resolve_node_binary("stylelint", resolved_root, which=which)
    if stylelint_bin is not None and css_files:
        external_ran = True
        rel_css = [p.relative_to(resolved_root).as_posix() for p in css_files]
        ok, err_lines = _run_external_tool(
            "stylelint", [stylelint_bin, *rel_css], resolved_root, STYLELINT_TIMEOUT, exec_fn
        )
        if not ok:
            external_failed = True
            for msg in err_lines:
                print(msg, file=sys.stderr)

    playwright_bin = resolve_node_binary("playwright", resolved_root, which=which)
    if playwright_bin is not None and axe_specs and has_valid_axe_playwright(resolved_root):
        external_ran = True
        rel_specs = [p.relative_to(resolved_root).as_posix() for p in axe_specs]
        ok, err_lines = _run_external_tool(
            "playwright",
            [playwright_bin, "test", *rel_specs],
            resolved_root,
            PLAYWRIGHT_TIMEOUT,
            exec_fn,
        )
        if not ok:
            external_failed = True
            for msg in err_lines:
                print(msg, file=sys.stderr)

    findings: list[Finding] = []
    for path in ui_files:
        rel_path = path.relative_to(resolved_root).as_posix()
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"[web-ui-sanity] ERROR: cannot read {rel_path} ({exc})", file=sys.stderr)
            return 2
        suffix = path.suffix.lower()
        if suffix == ".css":
            findings.extend(scan_css_text(text, rel_path))
        elif suffix in MARKUP_EXTENSIONS:
            findings.extend(scan_markup_text(text, rel_path))

    for path in token_files:
        rel_path = path.relative_to(resolved_root).as_posix()
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"[web-ui-sanity] ERROR: cannot read {rel_path} ({exc})", file=sys.stderr)
            return 2
        findings.extend(scan_dtcg_text(text, rel_path))

    for finding in findings:
        print(finding.format())

    if external_failed or findings:
        return 1

    if not external_ran:
        print(
            "[web-ui-sanity] INFO: biome/stylelint/playwright not found; running stdlib-only checks"
        )
    print(f"[web-ui-sanity] PASSED ({len(ui_files)} UI, {len(token_files)} token file(s))")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hybrid web-ui sanity gate.")
    parser.add_argument("--root", default=".", help="Project root directory (default: .)")
    parser.add_argument("paths", nargs="*", help="Optional files or directories to scan")
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    which: WhichFn | None = None,
    runner: ToolRunner | None = None,
) -> int:
    """CLI entrypoint for `web-ui-sanity`."""
    args = parse_args(argv)
    return run_checks(Path(args.root), args.paths, which=which, runner=runner)


if __name__ == "__main__":
    raise SystemExit(main())
