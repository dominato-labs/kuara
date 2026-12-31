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
import bisect
import fnmatch
import json
import math
import os
import re
import shutil
import stat

# Bandit B404: executes validated local/PATH UI binaries with explicit argv and shell=False.
import subprocess  # nosec B404
import sys
import tomllib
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


UI_EXTENSIONS = frozenset({".html", ".css", ".tsx", ".jsx", ".vue", ".svelte", ".astro"})
MARKUP_EXTENSIONS = frozenset({".html", ".tsx", ".jsx", ".vue", ".svelte", ".astro"})
_CONFIG_MAX_BYTES = 1_048_576
_MAX_SOURCE_BYTES = 2 * 1024 * 1024
_MAX_JSON_DEPTH = 64
_MAX_GRID_REPEAT_DEPTH = 16
_ALLOWED_COLOR_KEYS = frozenset({"colorSpace", "components", "alpha", "hex"})
_ALIAS_REF_RE = re.compile(r"\{([^{}]+)\}")
_PRIMITIVE_INDEX_NAMES = frozenset({"index.ts", "index.tsx", "index.js"})
_PRIMITIVE_EXPORT_DECL_RE = re.compile(
    r"\bexport\s+(?:default\s+)?(?:async\s+)?(?:function|const|let|var|class)\s+"
    r"(?:Button|Dialog|TabList|Tabs)\b"
)
_PRIMITIVE_EXPORT_BLOCK_RE = re.compile(r"\bexport\s*(?:type\s*)?\{[^}]*\}")
_PRIMITIVE_EXPORT_TYPE_BLOCK_RE = re.compile(r"export\s+type\s*\{")
_PRIMITIVE_NAME_RE = re.compile(r"\b(?:Button|Dialog|TabList|Tabs)\b")
_WAIVER_ID_PATTERN = r"[a-z0-9][a-z0-9-]*"
_WAIVER_BLOCK_RE = re.compile(rf"/\*\s*web-ui-sanity:\s*allow\s+({_WAIVER_ID_PATTERN})\s*\*/")
_WAIVER_HTML_RE = re.compile(rf"<!--\s*web-ui-sanity:\s*allow\s+({_WAIVER_ID_PATTERN})\s*-->")
_WAIVER_LINE_RE = re.compile(rf"//\s*web-ui-sanity:\s*allow\s+({_WAIVER_ID_PATTERN})(?=\s|$)")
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
INTERACTIVE_ROLES = frozenset(
    {
        "button",
        "link",
        "menuitem",
        "tab",
        "checkbox",
        "radio",
        "switch",
        "option",
        "treeitem",
        "gridcell",
        "combobox",
        "slider",
        "spinbutton",
        "textbox",
    }
)
_CLICK_ATTRS = frozenset({"onclick", "@click", "v-on:click"})
_CLICK_MODIFIER_PREFIXES = ("@click.", "v-on:click.")
_KEYBOARD_ATTRS = frozenset(
    {"onkeydown", "onkeyup", "@keydown", "@keyup", "v-on:keydown", "v-on:keyup"}
)
_KEYBOARD_MODIFIER_PREFIXES = ("@keydown.", "@keyup.", "v-on:keydown.", "v-on:keyup.")
_TW_CLASS_ATTRS = ("class", "classname", ":class", "v-bind:class")
_OUTLINE_CLASS_ATTRS = ("class", "classname")
_TW_TRANSITION_ALL_RE = re.compile(r"\btransition-all\b")
_TW_OUTLINE_NONE_RE = re.compile(r"\boutline-none\b")
_ZOOM_LOCK_RE = re.compile(
    r"\b(?:user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=\s*(?:1(?:\.0+)?|0(?:\.\d+)?))"
    r"(?=[\s,;]|$)",
    re.IGNORECASE,
)
_CSS_OUTLINE_NONE_RE = re.compile(r"\boutline\s*:\s*(?:none|0(?:px)?)(?=$|[\s;!}])", re.IGNORECASE)
_SECRET_NAME_RE = re.compile(
    r"(?:api[_-]?key|secret|password|passwd|access[_-]?token|private[_-]?key)",
    re.IGNORECASE,
)
_SEARCH_FILTER_RE = re.compile(r"(?:search|filter)", re.IGNORECASE)
_CSS_IMPORTANT_RE = re.compile(r"!\s*important\b", re.IGNORECASE)
_CSS_MEDIA_RE = re.compile(r"@media\b", re.IGNORECASE)
_CSS_REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion\s*:\s*reduce\b", re.IGNORECASE)
_CSS_RESPONSIVE_AT_RE = re.compile(r"@(?:media|container)\b", re.IGNORECASE)
_CSS_GRID_TEMPLATE_COLS_RE = re.compile(r"\bgrid-template-columns\s*:\s*([^;!}]+)", re.IGNORECASE)
_CSS_REPEAT_RE = re.compile(r"^repeat\(\s*([^,]+)\s*,(.*)\)$", re.IGNORECASE | re.DOTALL)
_CSS_MINMAX_RE = re.compile(r"^minmax\(\s*([^,]+)\s*,\s*([^)]+)\)$", re.IGNORECASE | re.DOTALL)
_CSS_RIGID_TRACK_RE = re.compile(r"\d+(?:\.\d+)?(?:px|rem|em|ch|vw|%|fr)\b", re.IGNORECASE)
_CSS_INTRINSIC_TRACK_WORDS = frozenset({"auto", "min-content", "max-content"})
_CSS_GRID_GLOBAL_WORDS = frozenset(
    {"none", "subgrid", "inherit", "initial", "unset", "revert", "revert-layer"}
)
_TIER_B_LIMIT_ATTR: dict[str, str] = {
    "ui-no-raw-primitive": "max_raw_primitives",
    "css-no-important": "max_css_important",
    "css-missing-responsive-collapse": "max_unresponsive_grids",
}

BIOME_TIMEOUT = 60
STYLELINT_TIMEOUT = 60
PLAYWRIGHT_TIMEOUT = 120


class ConfigError(ValueError):
    """Raised when `[web_ui]` configuration is unsafe or invalid."""


@dataclass(frozen=True, slots=True)
class WebUiBaseline:
    """Tier B shrink-only ratchet thresholds declared in `[web_ui.baseline]`."""

    max_raw_primitives: int = 0
    max_css_file_lines: int = 800
    max_css_important: int = 0
    max_unresponsive_grids: int = 0


@dataclass(frozen=True, slots=True)
class WebUiConfig:
    """Validated `[web_ui]` configuration from `.harness/config.toml` or `harness.toml`."""

    strict_csp: bool = False
    primitives_dir: str | None = None
    primitive_exempt_globs: tuple[str, ...] = ()
    baseline: WebUiBaseline = WebUiBaseline()


@dataclass(frozen=True, slots=True)
class Finding:
    """Single static or external tool finding."""

    path: str
    line: int
    rule: str
    message: str

    def format(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


def _read_fd_bytes_bounded(fd: int, max_bytes: int) -> bytes:
    """Read up to `max_bytes + 1` bytes from an open descriptor; reject non-regular files."""
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        raise OSError("path is not a regular file")
    limit = max_bytes + 1
    chunks: list[bytes] = []
    total = 0
    while total < limit:
        chunk = os.read(fd, min(65536, limit - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    data = b"".join(chunks)
    if len(data) > max_bytes:
        raise ValueError(f"file exceeds maximum size of {max_bytes} bytes")
    return data


def _read_bounded_text(path: Path, max_bytes: int | None = None) -> str:
    """Read a UTF-8 regular file without following symlinks, bounded by `max_bytes`."""
    limit = _MAX_SOURCE_BYTES if max_bytes is None else max_bytes
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        data = _read_fd_bytes_bounded(fd, limit)
    finally:
        os.close(fd)
    return data.decode("utf-8-sig")


def _read_contained_config_bytes(config_path: Path, resolved_root: Path) -> bytes:
    """Read a config file strictly inside `resolved_root` without following symlinks."""
    try:
        rel = config_path.relative_to(resolved_root)
    except ValueError as exc:
        raise ConfigError("config path escapes root") from exc

    cur = resolved_root
    for part in rel.parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            raise ConfigError(f"config directory component must not be a symlink: {part}")

    if config_path.is_symlink():
        raise ConfigError(f"config file must not be a symlink: {rel.as_posix()}")

    contained = _resolve_contained(config_path, resolved_root)
    if contained is None:
        raise ConfigError(f"config file escapes root or is not regular: {rel.as_posix()}")

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(contained, flags)
    except OSError as exc:
        raise ConfigError(f"cannot open config file {rel.as_posix()}") from exc

    try:
        try:
            return _read_fd_bytes_bounded(fd, _CONFIG_MAX_BYTES)
        except ValueError as exc:
            raise ConfigError(
                f"config file {rel.as_posix()} exceeds {_CONFIG_MAX_BYTES} bytes"
            ) from exc
        except OSError as exc:
            raise ConfigError(f"config file {rel.as_posix()} is not a regular file") from exc
    finally:
        os.close(fd)


def _parse_nonneg_int(table: dict[str, object], key: str, default: int) -> int:
    if key not in table:
        return default
    raw = table[key]
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise ConfigError(f"[web_ui.baseline].{key} must be a non-negative integer")
    return raw


def _validate_primitives_dir(raw_val: object, resolved_root: Path) -> str:
    if not isinstance(raw_val, str) or not raw_val.strip():
        raise ConfigError("[web_ui].primitives_dir must be a non-empty string")
    if raw_val.startswith(("/", "\\")) or (len(raw_val) >= 2 and raw_val[1] == ":"):
        raise ConfigError("[web_ui].primitives_dir must be a relative path inside root")
    p_raw = Path(raw_val)
    if p_raw.is_absolute() or ".." in p_raw.parts:
        raise ConfigError("[web_ui].primitives_dir must be a relative path inside root")
    cur = resolved_root
    for part in p_raw.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ConfigError("[web_ui].primitives_dir must not traverse symlinks")
    try:
        resolved_dir = (resolved_root / p_raw).resolve(strict=False)
    except OSError as exc:
        raise ConfigError("[web_ui].primitives_dir could not be resolved") from exc
    if not resolved_dir.is_relative_to(resolved_root):
        raise ConfigError("[web_ui].primitives_dir escapes root")
    normalized = p_raw.as_posix().rstrip("/")
    return normalized or "."


def _validate_exempt_globs(raw_val: object) -> tuple[str, ...]:
    if not isinstance(raw_val, list):
        raise ConfigError("[web_ui].primitive_exempt_globs must be a list of strings")
    items = cast(list[object], raw_val)
    out: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ConfigError("[web_ui].primitive_exempt_globs entries must be non-empty strings")
        if item.startswith(("/", "\\")) or (len(item) >= 2 and item[1] == ":"):
            raise ConfigError("[web_ui].primitive_exempt_globs must not contain absolute paths")
        segments = re.split(r"[\\/]", item)
        if ".." in segments:
            raise ConfigError("[web_ui].primitive_exempt_globs must not contain '..'")
        out.append(item.replace("\\", "/"))
    return tuple(out)


def load_web_ui_config(root: Path) -> WebUiConfig:
    """Load and validate `[web_ui]` config from `.harness/config.toml` or `harness.toml`."""
    resolved_root = root.resolve()
    harness_dir = resolved_root / ".harness"
    if harness_dir.is_symlink():
        raise ConfigError("config directory component must not be a symlink: .harness")

    harness_config = harness_dir / "config.toml"
    root_config = resolved_root / "harness.toml"
    config_path: Path | None = None
    if harness_config.exists() or harness_config.is_symlink():
        config_path = harness_config
    elif root_config.exists() or root_config.is_symlink():
        config_path = root_config

    if config_path is None:
        return WebUiConfig()

    rel_label = config_path.relative_to(resolved_root).as_posix()
    raw_bytes = _read_contained_config_bytes(config_path, resolved_root)
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ConfigError(f"config file {rel_label} is not valid UTF-8") from exc

    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {rel_label}") from exc

    raw_web_ui = parsed.get("web_ui")
    if raw_web_ui is None:
        return WebUiConfig()
    if not isinstance(raw_web_ui, dict):
        raise ConfigError("[web_ui] must be a table")
    web_ui = cast(dict[str, object], raw_web_ui)

    strict_csp = False
    if "strict_csp" in web_ui:
        raw_csp = web_ui["strict_csp"]
        if not isinstance(raw_csp, bool):
            raise ConfigError("[web_ui].strict_csp must be a boolean")
        strict_csp = raw_csp

    primitives_dir: str | None = None
    if "primitives_dir" in web_ui:
        primitives_dir = _validate_primitives_dir(web_ui["primitives_dir"], resolved_root)

    primitive_exempt_globs: tuple[str, ...] = ()
    if "primitive_exempt_globs" in web_ui:
        primitive_exempt_globs = _validate_exempt_globs(web_ui["primitive_exempt_globs"])

    raw_baseline = web_ui.get("baseline")
    if raw_baseline is None:
        baseline = WebUiBaseline()
    elif isinstance(raw_baseline, dict):
        bl = cast(dict[str, object], raw_baseline)
        baseline = WebUiBaseline(
            max_raw_primitives=_parse_nonneg_int(bl, "max_raw_primitives", 0),
            max_css_file_lines=_parse_nonneg_int(bl, "max_css_file_lines", 800),
            max_css_important=_parse_nonneg_int(bl, "max_css_important", 0),
            max_unresponsive_grids=_parse_nonneg_int(bl, "max_unresponsive_grids", 0),
        )
    else:
        raise ConfigError("[web_ui.baseline] must be a table")

    return WebUiConfig(
        strict_csp=strict_csp,
        primitives_dir=primitives_dir,
        primitive_exempt_globs=primitive_exempt_globs,
        baseline=baseline,
    )


def _exports_ui_primitive(text: str) -> bool:
    if _PRIMITIVE_EXPORT_DECL_RE.search(text) is not None:
        return True
    for block in _PRIMITIVE_EXPORT_BLOCK_RE.finditer(text):
        snippet = block.group(0)
        if _PRIMITIVE_EXPORT_TYPE_BLOCK_RE.match(snippet) is not None:
            continue
        if _PRIMITIVE_NAME_RE.search(snippet) is not None:
            return True
    return False


def detect_primitives_dir(root: Path) -> str | None:
    """Auto-detect `**/ui/index.{ts,tsx,js}` exporting Button, Dialog, TabList, or Tabs."""
    resolved_root = root.resolve()
    matches: list[str] = []
    for dirpath, dirnames, filenames in os.walk(resolved_root):
        base = Path(dirpath)
        rel_dir_parts = base.relative_to(resolved_root).parts
        excluded = IGNORE_DIRS | STATIC_EXCLUDED_DIRS
        if not rel_dir_parts:
            excluded = excluded | ROOT_EXCLUDED_DIRS
        dirnames[:] = sorted(d for d in dirnames if d not in excluded and d.lower() not in excluded)
        if not rel_dir_parts or rel_dir_parts[-1].lower() != "ui":
            continue
        for name in sorted(filenames):
            if name not in _PRIMITIVE_INDEX_NAMES:
                continue
            contained = _resolve_contained(base / name, resolved_root)
            if contained is None:
                continue
            try:
                content = _read_bounded_text(contained, _MAX_SOURCE_BYTES)
            except (OSError, ValueError):
                continue
            if _exports_ui_primitive(content):
                matches.append(contained.parent.relative_to(resolved_root).as_posix())
    return sorted(matches)[0] if matches else None


def extract_line_waivers(text: str) -> dict[int, set[str]]:
    """Extract explicit `web-ui-sanity: allow <rule-id>` directives indexed by 1-based line."""
    waivers: dict[int, set[str]] = {}
    for lineno, line in enumerate(text.splitlines(), start=1):
        if "web-ui-sanity: allow" not in line:
            continue
        found: set[str] = set()
        for pattern in (_WAIVER_BLOCK_RE, _WAIVER_HTML_RE, _WAIVER_LINE_RE):
            for match in pattern.finditer(line):
                found.add(match.group(1))
        if found:
            waivers[lineno] = found
    return waivers


def is_waived(waivers: dict[int, set[str]], line: int, rule: str) -> bool:
    """Return True when `rule` is explicitly waived on `line` or the immediately preceding line."""
    return rule in waivers.get(line, ()) or rule in waivers.get(line - 1, ())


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


def _has_focus_visible_context(block_stack: Sequence[str]) -> bool:
    return any(":focus-visible" in selector.lower() for selector in block_stack)


def _has_reduced_motion_context(block_stack: Sequence[str]) -> bool:
    return any(
        _CSS_MEDIA_RE.search(selector) is not None
        and _CSS_REDUCED_MOTION_RE.search(selector) is not None
        for selector in block_stack
    )


def _mask_css_strings_preserve_lines(text: str) -> str:
    """Replace characters inside quoted CSS strings with spaces, preserving newlines."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_quote: str | None = None
    while i < n:
        ch = text[i]
        if in_quote is not None:
            if ch == "\\" and i + 1 < n:
                out.append("\n" if text[i + 1] == "\n" else " ")
                out.append(" ")
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
                out.append(ch)
            else:
                out.append("\n" if ch == "\n" else " ")
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
        out.append(ch)
        i += 1
    return "".join(out)


def _split_css_track_tokens(value: str) -> list[str]:
    """Split CSS grid-template-columns value into top-level track tokens, skipping `[names]`."""
    tokens: list[str] = []
    buf: list[str] = []
    paren_depth = 0
    bracket_depth = 0
    for ch in value:
        if ch == "[":
            if bracket_depth == 0 and paren_depth == 0:
                tok = "".join(buf).strip()
                if tok:
                    tokens.append(tok)
                    buf = []
            bracket_depth += 1
            continue
        if ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
            continue
        if bracket_depth > 0:
            continue
        if ch == "(":
            paren_depth += 1
            buf.append(ch)
        elif ch == ")":
            paren_depth = max(0, paren_depth - 1)
            buf.append(ch)
        elif ch.isspace() and paren_depth == 0:
            tok = "".join(buf).strip()
            if tok:
                tokens.append(tok)
                buf = []
        else:
            buf.append(ch)
    tok = "".join(buf).strip()
    if tok:
        tokens.append(tok)
    return tokens


def _count_rigid_grid_tracks(value: str, _depth: int = 0) -> int:
    """Count explicit/rigid tracks in `grid-template-columns`, ignoring intrinsic/auto-fit."""
    if _depth >= _MAX_GRID_REPEAT_DEPTH:
        return 2
    low = value.lower()
    if "auto-fit" in low or "auto-fill" in low:
        return 0
    total = 0
    for token in _split_css_track_tokens(value):
        stripped = token.strip()
        tok_low = stripped.lower()
        if (
            not tok_low
            or tok_low in _CSS_GRID_GLOBAL_WORDS
            or tok_low in _CSS_INTRINSIC_TRACK_WORDS
            or tok_low.startswith("fit-content(")
        ):
            continue
        repeat_match = _CSS_REPEAT_RE.match(stripped)
        if repeat_match is not None:
            raw_count = repeat_match.group(1).strip()
            inner = repeat_match.group(2).strip()
            if raw_count.isdigit():
                digits = raw_count.lstrip("0")
                if not digits:
                    count = 0
                elif len(digits) > 6:
                    count = 2
                else:
                    count = int(digits)
                if count >= 2:
                    total += count * _count_rigid_grid_tracks(inner, _depth + 1)
            continue
        minmax_match = _CSS_MINMAX_RE.match(stripped)
        if minmax_match is not None:
            arg1 = minmax_match.group(1).strip()
            arg2 = minmax_match.group(2).strip()
            if (
                _CSS_RIGID_TRACK_RE.search(arg1) is not None
                or _CSS_RIGID_TRACK_RE.search(arg2) is not None
            ):
                total += 1
            continue
        if _CSS_RIGID_TRACK_RE.search(tok_low) is not None:
            total += 1
    return total


def _is_inside_dir(rel_path: str, directory: str) -> bool:
    norm_rel = rel_path.replace("\\", "/")
    while norm_rel.startswith("./"):
        norm_rel = norm_rel[2:]
    norm_dir = directory.replace("\\", "/").strip("/")
    if not norm_dir or norm_dir == ".":
        return True
    return norm_rel == norm_dir or norm_rel.startswith(f"{norm_dir}/")


def _match_glob_parts(rel_parts: Sequence[str], pat_parts: Sequence[str]) -> bool:
    """Linear-space DP glob matcher supporting `**`, `*`, and `?` per path segment."""
    m = len(rel_parts)
    n = len(pat_parts)
    dp = [False] * (n + 1)
    dp[n] = True
    for j in range(n - 1, -1, -1):
        if pat_parts[j] == "**":
            dp[j] = dp[j + 1]
    for i in range(m - 1, -1, -1):
        new_dp = [False] * (n + 1)
        for j in range(n - 1, -1, -1):
            pat = pat_parts[j]
            if pat == "**":
                new_dp[j] = new_dp[j + 1] or dp[j]
            elif fnmatch.fnmatchcase(rel_parts[i], pat):
                new_dp[j] = dp[j + 1]
        dp = new_dp
    return dp[0]


def _is_primitive_exempt(
    rel_path: str,
    primitives_dir: str,
    exempt_globs: Sequence[str],
) -> bool:
    if _is_inside_dir(rel_path, primitives_dir):
        return True
    norm_rel = rel_path.replace("\\", "/")
    while norm_rel.startswith("./"):
        norm_rel = norm_rel[2:]
    rel_parts = tuple(p for p in norm_rel.split("/") if p)
    if not rel_parts:
        return False
    for raw_glob in exempt_globs:
        norm_pat = raw_glob.replace("\\", "/")
        while norm_pat.startswith("./"):
            norm_pat = norm_pat[2:]
        pat_parts = tuple(p for p in norm_pat.split("/") if p)
        if not pat_parts:
            continue
        if len(pat_parts) == 1 and pat_parts[0] != "**":
            if fnmatch.fnmatchcase(rel_parts[-1], pat_parts[0]):
                return True
        elif _match_glob_parts(rel_parts, pat_parts):
            return True
    return False


def _check_css_parallel_budget(
    text: str,
    rel_path: str,
    file_name: str,
    max_lines: int,
) -> Finding | None:
    if fnmatch.fnmatchcase(file_name.lower(), "*tokens*.css"):
        return None
    line_count = len(text.splitlines())
    if line_count <= max_lines:
        return None
    waivers = extract_line_waivers(text)
    if is_waived(waivers, 1, "css-parallel-budget"):
        return None
    return Finding(
        rel_path,
        1,
        "css-parallel-budget",
        f"CSS file has {line_count} lines, exceeding max_css_file_lines={max_lines}",
    )


def apply_tier_b_ratchet(
    candidates: Sequence[Finding],
    baseline: WebUiBaseline,
) -> list[Finding]:
    """Emit Tier B findings only for rules whose unwaived count exceeds `[web_ui.baseline]`."""
    by_rule: dict[str, list[Finding]] = {}
    for item in candidates:
        by_rule.setdefault(item.rule, []).append(item)

    emitted: list[Finding] = []
    for rule, rule_findings in by_rule.items():
        limit_attr = _TIER_B_LIMIT_ATTR.get(rule)
        if limit_attr is None:
            emitted.extend(rule_findings)
            continue
        limit = cast(int, getattr(baseline, limit_attr))
        if len(rule_findings) > limit:
            emitted.extend(rule_findings)
    return emitted


def _offset_to_line(newline_offsets: list[int], offset: int) -> int:
    """Convert a 0-based character offset to a 1-based line number."""
    return bisect.bisect_right(newline_offsets, offset - 1) + 1


def _check_css_declaration(
    decl: str,
    decl_start_offset: int,
    newline_offsets: list[int],
    rel_path: str,
    block_stack: Sequence[str],
    findings: list[Finding],
    *,
    has_responsive_at_rule: bool = False,
    tier_b_out: list[Finding] | None = None,
) -> None:
    vh_match = _RAW_100VH_RE.search(decl)
    if vh_match is not None and _DVH_SVH_RE.search(decl) is None:
        lineno = _offset_to_line(newline_offsets, decl_start_offset + vh_match.start())
        findings.append(
            Finding(
                rel_path,
                lineno,
                "css-no-raw-100vh",
                "avoid raw `100vh` without `dvh` or `svh` in the same declaration",
            )
        )

    if not _has_focus_visible_context(block_stack):
        outline_match = _CSS_OUTLINE_NONE_RE.search(decl)
        if outline_match is not None:
            lineno = _offset_to_line(newline_offsets, decl_start_offset + outline_match.start())
            findings.append(
                Finding(
                    rel_path,
                    lineno,
                    "a11y-no-outline-none-naked",
                    "avoid removing focus outline without a matching :focus-visible selector",
                )
            )

    if tier_b_out is None:
        return

    masked_decl = _mask_css_strings_preserve_lines(decl)
    if not _has_reduced_motion_context(block_stack):
        for imp_match in _CSS_IMPORTANT_RE.finditer(masked_decl):
            lineno = _offset_to_line(newline_offsets, decl_start_offset + imp_match.start())
            tier_b_out.append(
                Finding(
                    rel_path,
                    lineno,
                    "css-no-important",
                    "avoid `!important` outside `@media (prefers-reduced-motion: reduce)`",
                )
            )

    if not has_responsive_at_rule:
        for grid_match in _CSS_GRID_TEMPLATE_COLS_RE.finditer(masked_decl):
            if _count_rigid_grid_tracks(grid_match.group(1)) >= 2:
                lineno = _offset_to_line(newline_offsets, decl_start_offset + grid_match.start())
                tier_b_out.append(
                    Finding(
                        rel_path,
                        lineno,
                        "css-missing-responsive-collapse",
                        "multi-column `grid-template-columns` lacks `@media` or `@container` rule",
                    )
                )


def scan_css_text(
    text: str,
    rel_path: str,
    *,
    tier_b_candidates: list[Finding] | None = None,
) -> list[Finding]:
    """Check CSS text for Tier A rules (and optional Tier B candidates) with block tracking."""
    waivers = extract_line_waivers(text)
    cleaned = _strip_css_comments_preserve_lines(text)
    newline_offsets = [idx for idx, ch in enumerate(cleaned) if ch == "\n"]
    findings: list[Finding] = []
    tier_b_out: list[Finding] | None = [] if tier_b_candidates is not None else None
    has_responsive_at_rule = False
    if tier_b_out is not None:
        has_responsive_at_rule = (
            _CSS_RESPONSIVE_AT_RE.search(_mask_css_strings_preserve_lines(cleaned)) is not None
        )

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

    # Track selector/block nesting `{ ... }` and split declarations while ignoring strings.
    block_stack: list[str] = []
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
        if ch == "{":
            block_stack.append(cleaned[decl_start_offset:i].strip())
            decl_start_offset = i + 1
        elif ch in (";", "}") or i == n:
            decl = cleaned[decl_start_offset:i]
            _check_css_declaration(
                decl,
                decl_start_offset,
                newline_offsets,
                rel_path,
                block_stack,
                findings,
                has_responsive_at_rule=has_responsive_at_rule,
                tier_b_out=tier_b_out,
            )
            if ch == "}" and block_stack:
                block_stack.pop()
            decl_start_offset = i + 1
        i += 1

    if tier_b_candidates is not None and tier_b_out is not None:
        tier_b_candidates.extend(f for f in tier_b_out if not is_waived(waivers, f.line, f.rule))

    return [f for f in findings if not is_waived(waivers, f.line, f.rule)]


class _JsonDepthError(ValueError):
    """Raised when JSON nesting exceeds `_MAX_JSON_DEPTH`."""

    def __init__(self, line: int) -> None:
        super().__init__(f"JSON nesting exceeds maximum depth of {_MAX_JSON_DEPTH}")
        self.line = line


@dataclass(frozen=True, slots=True)
class _JsonNode:
    value: object
    line: int


@dataclass(slots=True)
class _JsonObject:
    entries: dict[str, tuple[int, _JsonNode]]
    duplicates: list[tuple[str, int]]


class _JsonParser:
    """Bounded stdlib-only positional JSON parser recording 1-based line numbers."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._n = len(text)
        self._pos = 0
        self._line = 1
        self._decoder = json.JSONDecoder()

    def _skip_ws(self) -> None:
        text = self._text
        n = self._n
        pos = self._pos
        while pos < n and text[pos] in " \t\r\n":
            if text[pos] == "\n":
                self._line += 1
            pos += 1
        self._pos = pos

    def _parse_string(self) -> tuple[str, int]:
        start_line = self._line
        val, end = self._decoder.raw_decode(self._text, self._pos)
        self._pos = end
        return cast(str, val), start_line

    def _parse_object(self, depth: int) -> _JsonNode:
        if depth > _MAX_JSON_DEPTH:
            raise _JsonDepthError(self._line)
        obj_line = self._line
        self._pos += 1  # consume '{'
        entries: dict[str, tuple[int, _JsonNode]] = {}
        duplicates: list[tuple[str, int]] = []
        self._skip_ws()
        if self._pos < self._n and self._text[self._pos] == "}":
            self._pos += 1
            return _JsonNode(_JsonObject(entries, duplicates), obj_line)
        while True:
            self._skip_ws()
            key, key_line = self._parse_string()
            self._skip_ws()
            self._pos += 1  # consume ':'
            self._skip_ws()
            val_node = self._parse_value(depth + 1)
            if key in entries:
                duplicates.append((key, key_line))
            else:
                entries[key] = (key_line, val_node)
            self._skip_ws()
            ch = self._text[self._pos]
            self._pos += 1
            if ch == "}":
                break
        return _JsonNode(_JsonObject(entries, duplicates), obj_line)

    def _parse_array(self, depth: int) -> _JsonNode:
        if depth > _MAX_JSON_DEPTH:
            raise _JsonDepthError(self._line)
        arr_line = self._line
        self._pos += 1  # consume '['
        items: list[_JsonNode] = []
        self._skip_ws()
        if self._pos < self._n and self._text[self._pos] == "]":
            self._pos += 1
            return _JsonNode(items, arr_line)
        while True:
            self._skip_ws()
            items.append(self._parse_value(depth + 1))
            self._skip_ws()
            ch = self._text[self._pos]
            self._pos += 1
            if ch == "]":
                break
        return _JsonNode(items, arr_line)

    def _parse_value(self, depth: int) -> _JsonNode:
        self._skip_ws()
        ch = self._text[self._pos]
        if ch == "{":
            return self._parse_object(depth)
        if ch == "[":
            return self._parse_array(depth)
        val_line = self._line
        val, end = self._decoder.raw_decode(self._text, self._pos)
        self._pos = end
        return _JsonNode(val, val_line)

    def parse(self) -> _JsonNode:
        return self._parse_value(1)


def _safe_key(name: str, max_len: int = 64) -> str:
    cleaned = "".join(ch if ch.isprintable() and ch != "`" else "?" for ch in name)
    if len(cleaned) > max_len:
        return cleaned[:max_len] + "..."
    return cleaned


def _parse_json_located(text: str, rel_path: str) -> tuple[_JsonNode | None, list[Finding]]:
    try:
        json.loads(text)
    except RecursionError:
        return None, [
            Finding(
                rel_path,
                1,
                "dtcg-2025-resolver",
                f"JSON nesting exceeds maximum depth of {_MAX_JSON_DEPTH}",
            )
        ]
    except json.JSONDecodeError as exc:
        return None, [
            Finding(
                rel_path,
                exc.lineno or 1,
                "dtcg-token-schema",
                f"invalid JSON in token file ({exc.msg})",
            )
        ]

    try:
        node = _JsonParser(text).parse()
    except _JsonDepthError as exc:
        return None, [
            Finding(
                rel_path,
                exc.line,
                "dtcg-2025-resolver",
                f"JSON nesting exceeds maximum depth of {_MAX_JSON_DEPTH}",
            )
        ]
    return node, []


def _collect_duplicate_key_findings(
    node: _JsonNode,
    rel_path: str,
    findings: list[Finding],
) -> None:
    val = node.value
    if isinstance(val, _JsonObject):
        for dup_key, dup_line in val.duplicates:
            findings.append(
                Finding(
                    rel_path,
                    dup_line,
                    "dtcg-2025-resolver",
                    f"duplicate key `{_safe_key(dup_key)}` in JSON object",
                )
            )
        for _key_line, child_node in val.entries.values():
            _collect_duplicate_key_findings(child_node, rel_path, findings)
    elif isinstance(val, list):
        for item in cast(list[_JsonNode], val):
            _collect_duplicate_key_findings(item, rel_path, findings)


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_dtcg_color_object(
    color_obj: _JsonObject,
    *,
    rel_path: str,
    token_line: int,
    node_key: str,
    findings: list[Finding],
) -> None:
    label = _safe_key(node_key or "<root>")
    extra_keys = [k for k in color_obj.entries if k not in _ALLOWED_COLOR_KEYS]
    if extra_keys:
        findings.append(
            Finding(
                rel_path,
                token_line,
                "dtcg-2025-resolver",
                f"structured color token `{label}` contains unsupported keys",
            )
        )

    space_entry = color_obj.entries.get("colorSpace")
    if space_entry is None:
        findings.append(
            Finding(
                rel_path,
                token_line,
                "dtcg-2025-resolver",
                f"structured color token `{label}` is missing `colorSpace`",
            )
        )
    else:
        space_val = space_entry[1].value
        if not isinstance(space_val, str) or not space_val.strip():
            findings.append(
                Finding(
                    rel_path,
                    token_line,
                    "dtcg-2025-resolver",
                    f"structured color token `{label}` has invalid `colorSpace`",
                )
            )

    comp_entry = color_obj.entries.get("components")
    if comp_entry is None:
        findings.append(
            Finding(
                rel_path,
                token_line,
                "dtcg-2025-resolver",
                f"structured color token `{label}` is missing `components`",
            )
        )
    else:
        comp_val = comp_entry[1].value
        if not isinstance(comp_val, list) or not comp_val:
            findings.append(
                Finding(
                    rel_path,
                    token_line,
                    "dtcg-2025-resolver",
                    f"structured color token `{label}` has invalid `components`",
                )
            )
        else:
            for item_node in cast(list[_JsonNode], comp_val):
                item_val = item_node.value
                if item_val != "none" and not _is_finite_number(item_val):
                    findings.append(
                        Finding(
                            rel_path,
                            token_line,
                            "dtcg-2025-resolver",
                            f"structured color token `{label}` has invalid component value",
                        )
                    )
                    break

    alpha_entry = color_obj.entries.get("alpha")
    if alpha_entry is not None:
        alpha_val = alpha_entry[1].value
        if not _is_finite_number(alpha_val) or not (
            0.0 <= float(cast(int | float, alpha_val)) <= 1.0
        ):
            findings.append(
                Finding(
                    rel_path,
                    token_line,
                    "dtcg-2025-resolver",
                    f"structured color token `{label}` has invalid `alpha` (expected 0..1)",
                )
            )

    hex_entry = color_obj.entries.get("hex")
    if hex_entry is not None:
        hex_val = hex_entry[1].value
        if not isinstance(hex_val, str) or not hex_val.strip():
            findings.append(
                Finding(
                    rel_path,
                    token_line,
                    "dtcg-2025-resolver",
                    f"structured color token `{label}` has invalid `hex`",
                )
            )


def _validate_dtcg_node(
    node: _JsonObject,
    *,
    inherited_type: str | None,
    rel_path: str,
    node_key: str,
    node_line: int,
    token_path: str,
    token_lines: dict[str, int],
    group_root_map: dict[str, str],
    alias_refs: list[tuple[str, int, str]],
    findings: list[Finding],
    group_root_alias: str | None = None,
) -> None:
    if "$type" in node.entries:
        type_line, type_node = node.entries["$type"]
        raw_type = type_node.value
        if not isinstance(raw_type, str) or raw_type not in VALID_DTCG_TYPES:
            findings.append(
                Finding(
                    rel_path,
                    type_line,
                    "dtcg-token-schema",
                    "invalid DTCG `$type` value",
                )
            )
            return
        effective_type: str | None = raw_type
    else:
        effective_type = inherited_type

    child_entries = [(k, v) for k, v in node.entries.items() if not k.startswith("$")]

    if "$value" in node.entries:
        value_line, value_node = node.entries["$value"]
        value = value_node.value
        diag_line = node_line if node_key else value_line
        label = _safe_key(node_key or "<root>")

        if child_entries:
            findings.append(
                Finding(
                    rel_path,
                    diag_line,
                    "dtcg-2025-resolver",
                    f"hybrid DTCG node `{label}` cannot mix `$value` with child group keys",
                )
            )
            return

        if value is None or (isinstance(value, str) and not value.strip()):
            findings.append(
                Finding(
                    rel_path,
                    diag_line,
                    "dtcg-token-schema",
                    f"token `{label}` has empty `$value`",
                )
            )
        if effective_type is None or effective_type not in VALID_DTCG_TYPES:
            findings.append(
                Finding(
                    rel_path,
                    diag_line,
                    "dtcg-token-schema",
                    f"token `{label}` is missing a valid `$type`",
                )
            )
        elif effective_type == "color" and isinstance(value, _JsonObject):
            _validate_dtcg_color_object(
                value,
                rel_path=rel_path,
                token_line=diag_line,
                node_key=node_key,
                findings=findings,
            )

        if token_path:
            token_lines[token_path] = diag_line
        if group_root_alias is not None:
            token_lines[group_root_alias] = diag_line
            if token_path:
                group_root_map[group_root_alias] = token_path

        if isinstance(value, str) and value.strip():
            if ("{" * 2) in value or ("}" * 2) in value:
                findings.append(
                    Finding(
                        rel_path,
                        diag_line,
                        "dtcg-2025-resolver",
                        f"malformed double-brace alias syntax in token `{label}`",
                    )
                )
            else:
                for match in _ALIAS_REF_RE.finditer(value):
                    ref_target = match.group(1).strip()
                    alias_refs.append((token_path or "<root>", diag_line, ref_target))
        return

    has_root = "$root" in node.entries
    if has_root:
        root_line, root_node = node.entries["$root"]
        root_path = f"{token_path}.$root" if token_path else "$root"
        if isinstance(root_node.value, _JsonObject):
            _validate_dtcg_node(
                root_node.value,
                inherited_type=effective_type,
                rel_path=rel_path,
                node_key="$root",
                node_line=root_line,
                token_path=root_path,
                token_lines=token_lines,
                group_root_map=group_root_map,
                alias_refs=alias_refs,
                findings=findings,
                group_root_alias=token_path or None,
            )
        else:
            findings.append(
                Finding(
                    rel_path,
                    root_line,
                    "dtcg-token-schema",
                    "leaf `$root` must be a DTCG token object with `$value` and `$type`",
                )
            )

    if not child_entries and not has_root:
        findings.append(
            Finding(
                rel_path,
                node_line if node_key else 1,
                "dtcg-token-schema",
                f"token node `{_safe_key(node_key or '<root>')}` has no `$value` "
                "or child token groups",
            )
        )
        return

    for child_key, (child_line, child_node) in child_entries:
        child_path = f"{token_path}.{child_key}" if token_path else child_key
        if isinstance(child_node.value, _JsonObject):
            _validate_dtcg_node(
                child_node.value,
                inherited_type=effective_type,
                rel_path=rel_path,
                node_key=child_key,
                node_line=child_line,
                token_path=child_path,
                token_lines=token_lines,
                group_root_map=group_root_map,
                alias_refs=alias_refs,
                findings=findings,
            )
        else:
            findings.append(
                Finding(
                    rel_path,
                    child_line,
                    "dtcg-token-schema",
                    f"leaf `{_safe_key(child_key)}` must be a DTCG token object "
                    "with `$value` and `$type`",
                )
            )


def _resolve_dtcg_aliases(
    *,
    rel_path: str,
    token_lines: dict[str, int],
    group_root_map: dict[str, str],
    alias_refs: list[tuple[str, int, str]],
    findings: list[Finding],
) -> None:
    graph: dict[str, list[str]] = {}
    for src_path, src_line, ref_target in alias_refs:
        if not ref_target or ref_target not in token_lines:
            findings.append(
                Finding(
                    rel_path,
                    src_line,
                    "dtcg-2025-resolver",
                    f"unresolved DTCG alias target in token `{_safe_key(src_path)}`",
                )
            )
            continue
        canon_src = group_root_map.get(src_path, src_path)
        canon_target = group_root_map.get(ref_target, ref_target)
        targets = graph.setdefault(canon_src, [])
        if canon_target not in targets:
            targets.append(canon_target)

    # Iterative 3-color DFS (0 = unvisited, 1 = visiting, 2 = done) in deterministic order.
    color: dict[str, int] = {}
    reported_cycles: set[str] = set()
    for start in sorted(graph):
        if color.get(start, 0) != 0:
            continue
        stack: list[tuple[str, int]] = [(start, 0)]
        color[start] = 1
        while stack:
            curr, idx = stack[-1]
            neighbors = graph.get(curr, [])
            if idx < len(neighbors):
                stack[-1] = (curr, idx + 1)
                nxt = neighbors[idx]
                nxt_color = color.get(nxt, 0)
                if nxt_color == 1:
                    if curr not in reported_cycles:
                        reported_cycles.add(curr)
                        findings.append(
                            Finding(
                                rel_path,
                                token_lines.get(curr, 1),
                                "dtcg-2025-resolver",
                                f"circular DTCG alias detected at token `{_safe_key(curr)}`",
                            )
                        )
                elif nxt_color == 0 and nxt in graph:
                    color[nxt] = 1
                    stack.append((nxt, 0))
            else:
                color[curr] = 2
                stack.pop()


def scan_dtcg_text(text: str, rel_path: str) -> list[Finding]:
    """Validate DTCG 2025.10 token JSON syntax, schema, structured colors, aliases, and cycles."""
    root_node, parse_findings = _parse_json_located(text, rel_path)
    if root_node is None:
        return parse_findings

    if not isinstance(root_node.value, _JsonObject):
        return [
            Finding(
                rel_path,
                1,
                "dtcg-token-schema",
                "DTCG token file root must be a JSON object",
            )
        ]

    findings: list[Finding] = []
    _collect_duplicate_key_findings(root_node, rel_path, findings)

    token_lines: dict[str, int] = {}
    group_root_map: dict[str, str] = {}
    alias_refs: list[tuple[str, int, str]] = []

    _validate_dtcg_node(
        root_node.value,
        inherited_type=None,
        rel_path=rel_path,
        node_key="",
        node_line=root_node.line,
        token_path="",
        token_lines=token_lines,
        group_root_map=group_root_map,
        alias_refs=alias_refs,
        findings=findings,
    )
    _resolve_dtcg_aliases(
        rel_path=rel_path,
        token_lines=token_lines,
        group_root_map=group_root_map,
        alias_refs=alias_refs,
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


def _extract_static_attr(attrs: dict[str, str], name: str) -> str:
    """Return stripped attribute value, unwrapping simple JSX string literals `{'x'}`."""
    raw = attrs.get(name, "").strip()
    if len(raw) >= 4 and raw[0] == "{" and raw[-1] == "}":
        inner = raw[1:-1].strip()
        if len(inner) >= 2 and inner[0] in ('"', "'") and inner[-1] == inner[0]:
            return inner[1:-1].strip()
    return raw


def _has_click_handler(attrs: dict[str, str]) -> bool:
    return any(key in _CLICK_ATTRS or key.startswith(_CLICK_MODIFIER_PREFIXES) for key in attrs)


def _has_keyboard_handler(attrs: dict[str, str]) -> bool:
    return any(
        key in _KEYBOARD_ATTRS or key.startswith(_KEYBOARD_MODIFIER_PREFIXES) for key in attrs
    )


def _is_static_text_input(attrs: dict[str, str]) -> bool:
    """Return True when `<input>` omits `type` or declares static `type="text"`."""
    if "type" not in attrs:
        return ":type" not in attrs and "v-bind:type" not in attrs
    raw_type = attrs["type"].strip()
    if raw_type.startswith("{"):
        return False
    return raw_type.lower() in ("", "text")


def _check_markup_tag_tier_a(
    tag: str,
    tag_line: int,
    attrs: dict[str, str],
    rel_path: str,
    in_tablist: bool,
    findings: list[Finding],
) -> None:
    """Evaluate Tier A fail-closed rules on a single opening markup tag."""
    for attr_name in _TW_CLASS_ATTRS:
        attr_val = attrs.get(attr_name)
        if attr_val and _TW_TRANSITION_ALL_RE.search(attr_val) is not None:
            findings.append(
                Finding(
                    rel_path,
                    tag_line,
                    "tw-no-transition-all",
                    "avoid Tailwind `transition-all`; specify explicit transition properties",
                )
            )
            break

    for attr_name in _OUTLINE_CLASS_ATTRS:
        attr_val = attrs.get(attr_name)
        if (
            attr_val
            and _TW_OUTLINE_NONE_RE.search(attr_val) is not None
            and "focus-visible:" not in attr_val
        ):
            findings.append(
                Finding(
                    rel_path,
                    tag_line,
                    "a11y-no-outline-none-naked",
                    "avoid `outline-none` without a `focus-visible:` class in the same attribute",
                )
            )
            break

    if tag == "button" and in_tablist:
        role_val = _extract_static_attr(attrs, "role").lower()
        if _has_attr(attrs, "aria-pressed") or role_val != "tab":
            findings.append(
                Finding(
                    rel_path,
                    tag_line,
                    "a11y-tablist-children",
                    '<button> inside role="tablist" must declare role="tab" without aria-pressed',
                )
            )

    if tag in ("div", "span") and _has_click_handler(attrs):
        role_val = _extract_static_attr(attrs, "role").lower()
        if role_val not in INTERACTIVE_ROLES or not _has_keyboard_handler(attrs):
            findings.append(
                Finding(
                    rel_path,
                    tag_line,
                    "a11y-no-static-onclick",
                    "static element with click handler must declare an interactive role "
                    "and keyboard handler",
                )
            )

    if tag == "meta" and _extract_static_attr(attrs, "name").lower() == "viewport":
        content_val = attrs.get("content", "")
        if content_val and _ZOOM_LOCK_RE.search(content_val) is not None:
            findings.append(
                Finding(
                    rel_path,
                    tag_line,
                    "a11y-no-zoom-lock",
                    "viewport meta tag must not disable zoom "
                    "(user-scalable=no/0 or maximum-scale<=1)",
                )
            )

    if tag == "input" and _is_static_text_input(attrs):
        for attr_name in ("name", "id"):
            attr_val = attrs.get(attr_name, "")
            if (
                attr_val
                and _SECRET_NAME_RE.search(attr_val) is not None
                and _SEARCH_FILTER_RE.search(attr_val) is None
            ):
                findings.append(
                    Finding(
                        rel_path,
                        tag_line,
                        "ux-no-raw-secret-input",
                        'secret-like <input> must not use plaintext type="text" or omit type',
                    )
                )
                break


@dataclass
class _InteractiveEntry:
    tag: str
    line: int
    has_label: bool
    has_text: bool = False


def scan_markup_text(
    text: str,
    rel_path: str,
    *,
    strict_csp: bool = False,
    check_primitives: bool = False,
    tier_b_candidates: list[Finding] | None = None,
) -> list[Finding]:
    """Check HTML/JSX/TSX/Vue/Svelte/Astro text for WCAG and optional Tier B defects."""
    waivers = extract_line_waivers(text)
    findings: list[Finding] = []
    label_depth = 0
    label_for_ids: set[str] = set()
    recorded_inputs: list[tuple[int, dict[str, str], bool]] = []
    interactive_stack: list[_InteractiveEntry] = []
    open_tag_stack: list[tuple[str, bool]] = []
    tablist_depth = 0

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
                    if any(open_tag == tag for open_tag, _ in open_tag_stack):
                        while open_tag_stack:
                            open_tag, was_tablist = open_tag_stack.pop()
                            if was_tablist:
                                tablist_depth = max(0, tablist_depth - 1)
                            if open_tag == tag:
                                break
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
                    _check_markup_tag_tier_a(
                        tag,
                        tag_line,
                        attrs,
                        rel_path,
                        tablist_depth > 0,
                        findings,
                    )
                    if strict_csp and "style" in attrs:
                        findings.append(
                            Finding(
                                rel_path,
                                tag_line,
                                "csp-no-inline-style",
                                "inline `style` attribute is disallowed when `strict_csp = true`",
                            )
                        )
                    if (
                        check_primitives
                        and tier_b_candidates is not None
                        and (
                            tag in ("button", "dialog")
                            or _extract_static_attr(attrs, "role").lower() == "tablist"
                        )
                        and not is_waived(waivers, tag_line, "ui-no-raw-primitive")
                    ):
                        tier_b_candidates.append(
                            Finding(
                                rel_path,
                                tag_line,
                                "ui-no-raw-primitive",
                                "use shared UI primitive instead of raw `<button>`, `<dialog>`, "
                                'or `role="tablist"`',
                            )
                        )
                    if not is_void:
                        is_tablist = _extract_static_attr(attrs, "role").lower() == "tablist"
                        open_tag_stack.append((tag, is_tablist))
                        if is_tablist:
                            tablist_depth += 1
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

    findings = [f for f in findings if not is_waived(waivers, f.line, f.rule)]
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
        web_ui_config = load_web_ui_config(resolved_root)
    except ConfigError as exc:
        print(f"[web-ui-sanity] ERROR: {exc}", file=sys.stderr)
        return 2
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

    effective_primitives_dir: str | None = web_ui_config.primitives_dir
    if effective_primitives_dir is None and any(
        p.suffix.lower() in MARKUP_EXTENSIONS for p in ui_files
    ):
        effective_primitives_dir = detect_primitives_dir(resolved_root)

    findings: list[Finding] = []
    tier_b_candidates: list[Finding] = []
    for path in ui_files:
        rel_path = path.relative_to(resolved_root).as_posix()
        try:
            text = _read_bounded_text(path, _MAX_SOURCE_BYTES)
        except (OSError, ValueError) as exc:
            print(f"[web-ui-sanity] ERROR: cannot read {rel_path} ({exc})", file=sys.stderr)
            return 2
        suffix = path.suffix.lower()
        if suffix == ".css":
            findings.extend(scan_css_text(text, rel_path, tier_b_candidates=tier_b_candidates))
            budget_finding = _check_css_parallel_budget(
                text,
                rel_path,
                path.name,
                web_ui_config.baseline.max_css_file_lines,
            )
            if budget_finding is not None:
                findings.append(budget_finding)
        elif suffix in MARKUP_EXTENSIONS:
            check_primitives = effective_primitives_dir is not None and not _is_primitive_exempt(
                rel_path,
                effective_primitives_dir,
                web_ui_config.primitive_exempt_globs,
            )
            findings.extend(
                scan_markup_text(
                    text,
                    rel_path,
                    strict_csp=web_ui_config.strict_csp,
                    check_primitives=check_primitives,
                    tier_b_candidates=tier_b_candidates,
                )
            )

    for path in token_files:
        rel_path = path.relative_to(resolved_root).as_posix()
        try:
            text = _read_bounded_text(path, _MAX_SOURCE_BYTES)
        except (OSError, ValueError) as exc:
            print(f"[web-ui-sanity] ERROR: cannot read {rel_path} ({exc})", file=sys.stderr)
            return 2
        findings.extend(scan_dtcg_text(text, rel_path))

    findings.extend(apply_tier_b_ratchet(tier_b_candidates, web_ui_config.baseline))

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
