"""Deterministic structural entropy engine (Node N0 - Zone 0).

Stdlib-only, Python >= 3.11, offline ($0.00 cost), zero network or LLM calls.
Computes an LLM01-safe closed-schema JSON v2.0 report containing:
  - Cognitive Complexity (CoCo) with closure/factory nesting penalty,
  - Bumpy Road detection (>= 2 distinct deep nested blocks at depth >= 2),
  - dual internal import graphs (G_top vs. G_full), Tarjan SCCs (size >= 2),
    Martin instability I = Ce / (Ca + Ce), and SM_MASKED_SCC_EDGE findings,
  - normalized AST Type-2 clones (>= 25 AST nodes),
  - type escape counts (Any, cast, # type: ignore, # type-escape:) and
    180-day git churn hotspots (graceful offline fallback without .git),
  - closed-schema sensor report emission (--emit-sensor-report) and
    anti-TOCTOU ingestion (--ingest-sensor-report).

Exit codes:
  0  Analysis completed cleanly.
  2  Fail-closed CLI, configuration, schema, path traversal, or Unicode Cc/Cf error.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import functools
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import tokenize
import tomllib
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn, cast

SCHEMA_VERSION = "2.0"
EXIT_OK = 0
EXIT_INVALID_INPUT = 2

GIT_TIMEOUT = 15
MAX_JSON_BYTES = 1_048_576
MAX_SOURCE_FILE_BYTES = 10_485_760
BINARY_SNIFF_BYTES = 8192
CLONE_MIN_NODES = 25
COCO_HIGH_THRESHOLD = 10

SENSOR_SOURCE = "gardening-entropy"
SENSOR_REPORT_KEYS = frozenset({"source", "by_rule", "exceptions"})
SAFE_SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SAFE_RULE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,63}$")

PY_TYPE_IGNORE_RE = re.compile(r"#\s*(?i:type)\s*:\s*(?i:ignore)\b(?:\s*\[[^\]]*\])?")
PY_TYPE_ESCAPE_RE = re.compile(r"#\s*(?i:type-escape)\s*:")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")

ROOT_MARKERS = (".harness/config.toml", "harness.toml", ".git")
DOTDIR_CONFIG_REL = ".harness/config.toml"
LEGACY_CONFIG_REL = "harness.toml"

SKIP_WALK_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "dist",
        "build",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".harness",
        ".agents",
        ".claude",
    }
)

DEFAULT_PROD_EXCLUDE: tuple[str, ...] = (
    ".git/**",
    ".venv/**",
    "venv/**",
    "node_modules/**",
    "dist/**",
    "build/**",
    "__pycache__/**",
    ".pytest_cache/**",
    ".ruff_cache/**",
    ".mypy_cache/**",
    ".harness/**",
    "harness.toml",
    ".agents/**",
    ".claude/**",
    "tests/**",
    "test/**",
    "**/tests/**",
    "**/test/**",
    "**/__tests__/**",
    "**/*.test.*",
    "**/*.spec.*",
    "**/test_*.py",
    "**/*_test.py",
    "docs/**",
    "specs/**",
    "*.lock",
    "**/*.lock",
)

CLONE_NODE_TYPES = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.With,
    ast.Match,
)

COMPOUND_DEPTH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.Try,
    ast.TryStar,
    ast.Match,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
)

EXPECTED_ROOT_KEYS = frozenset(
    {
        "schema_version",
        "repo",
        "summary",
        "files",
        "dependency_graph",
        "clones",
        "ingested_sensors",
    }
)


class GardeningEntropyError(ValueError):
    """Fail-closed error for invalid inputs, schemas, paths, or unsafe Unicode (exit 2)."""


@dataclass(frozen=True, slots=True)
class ProdScope:
    """Include/exclude glob patterns for production Python discovery."""

    prod_include: tuple[str, ...] = ()
    prod_exclude: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SensorReport:
    """Validated closed-schema sensor report."""

    source: str
    by_rule: dict[str, int]
    exceptions: int


@dataclass(frozen=True, slots=True)
class FunctionMetrics:
    """Cognitive complexity and Bumpy Road metrics for one Python function."""

    qualname: str
    lineno: int
    end_lineno: int
    coco: int
    closure_depth: int
    is_bumpy_road: bool
    bumpy_segments: int


@dataclass(frozen=True, slots=True)
class TypeEscapeCounts:
    """Per-file static type escape counters."""

    any_count: int = 0
    cast_count: int = 0
    type_ignore_count: int = 0
    type_escape_marker_count: int = 0

    @property
    def total(self) -> int:
        return (
            self.any_count
            + self.cast_count
            + self.type_ignore_count
            + self.type_escape_marker_count
        )


@dataclass(frozen=True, slots=True)
class ImportEdge:
    """Resolved internal module import edge with source line metadata."""

    source_module: str
    target_module: str
    source_path: str
    line: int
    is_top_level: bool


@dataclass(frozen=True, slots=True)
class CloneCandidate:
    """Normalized AST Type-2 subtree candidate."""

    fingerprint: str
    node_count: int
    path: str
    qualname: str
    lineno: int
    end_lineno: int


@dataclass(frozen=True, slots=True)
class _ParsedFile:
    """Parsed production Python file awaiting cross-file graph and clone aggregation."""

    rel_path: str
    module: str
    loc: int
    tree: ast.Module
    functions: tuple[FunctionMetrics, ...]
    type_escapes: TypeEscapeCounts
    clones: tuple[CloneCandidate, ...]


@dataclass(frozen=True, slots=True)
class _GlobToken:
    """Single compiled glob token for polynomial-time DP matching."""

    kind: str
    literal: str = ""
    negated: bool = False
    ranges: tuple[tuple[int, int], ...] = ()


def _has_unsafe_unicode(value: str) -> bool:
    return any(unicodedata.category(ch) in {"Cc", "Cf"} for ch in value)


def _sanitize_error(exc: Exception) -> str:
    cleaned = "".join(" " if unicodedata.category(ch) in {"Cc", "Cf"} else ch for ch in str(exc))
    compact = " ".join(cleaned.split())
    return compact[:200] if len(compact) > 200 else compact


def _normalize_rel_posix(rel_path: str) -> str:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.lstrip("/")


def _validate_rel_posix(path: str) -> str:
    """Validate relative POSIX path against traversal, absolute paths, and Cc/Cf."""
    if not path or "\x00" in path:
        raise GardeningEntropyError("invalid relative path: empty or contains NUL")
    if _has_unsafe_unicode(path):
        raise GardeningEntropyError("invalid relative path: contains Cc/Cf Unicode control char")
    if path.startswith("/") or "\\" in path:
        raise GardeningEntropyError("invalid relative path: absolute path or backslash rejected")
    if len(path) >= 2 and path[1] == ":" and path[0].isalpha():
        raise GardeningEntropyError("invalid relative path: drive prefix rejected")
    parts = path.split("/")
    if any(part == ".." for part in parts):
        raise GardeningEntropyError("invalid relative path: path traversal rejected")
    return _normalize_rel_posix(path)


def _parse_char_class(body: str) -> tuple[bool, tuple[tuple[int, int], ...]]:
    if not body:
        return False, ()
    negated = body[0] in ("!", "^")
    content = body[1:] if negated else body
    if not content:
        return False, ()
    ranges: list[tuple[int, int]] = []
    idx = 0
    length = len(content)
    while idx < length:
        if idx + 2 < length and content[idx + 1] == "-":
            lo = ord(content[idx])
            hi = ord(content[idx + 2])
            if lo <= hi:
                ranges.append((lo, hi))
            idx += 3
        else:
            code = ord(content[idx])
            ranges.append((code, code))
            idx += 1
    return negated, tuple(ranges)


@functools.lru_cache(maxsize=512)
def _compile_glob(pattern: str) -> tuple[_GlobToken, ...]:
    norm = _normalize_rel_posix(pattern)
    if norm.endswith("/"):
        norm = norm + "**"
    tokens: list[_GlobToken] = []
    idx = 0
    length = len(norm)
    while idx < length:
        if norm[idx : idx + 3] == "**/":
            if not tokens or tokens[-1].kind not in ("STARSTAR_SLASH", "STARSTAR"):
                tokens.append(_GlobToken("STARSTAR_SLASH"))
            idx += 3
            continue
        if norm[idx : idx + 2] == "**":
            if tokens and tokens[-1].kind == "STARSTAR_SLASH":
                tokens[-1] = _GlobToken("STARSTAR")
            elif not tokens or tokens[-1].kind != "STARSTAR":
                tokens.append(_GlobToken("STARSTAR"))
            idx += 2
            continue
        ch = norm[idx]
        if ch == "*":
            if not tokens or tokens[-1].kind != "STAR":
                tokens.append(_GlobToken("STAR"))
            idx += 1
            continue
        if ch == "?":
            tokens.append(_GlobToken("QMARK"))
            idx += 1
            continue
        if ch == "[":
            end = norm.find("]", idx + 1)
            if end != -1:
                negated, ranges = _parse_char_class(norm[idx + 1 : end])
                tokens.append(_GlobToken("CLASS", negated=negated, ranges=ranges))
                idx = end + 1
                continue
        tokens.append(_GlobToken("LIT", literal=ch))
        idx += 1
    return tuple(tokens)


def _match_glob(norm_path: str, pattern: str) -> bool:
    tokens = _compile_glob(pattern)
    n = len(norm_path)
    dp = [False] * (n + 1)
    dp[0] = True
    for token in tokens:
        nxt = [False] * (n + 1)
        kind = token.kind
        if kind == "LIT":
            lit = token.literal
            for j in range(n):
                if dp[j] and norm_path[j] == lit:
                    nxt[j + 1] = True
        elif kind == "QMARK":
            for j in range(n):
                if dp[j] and norm_path[j] != "/":
                    nxt[j + 1] = True
        elif kind == "CLASS":
            if token.ranges:
                neg = token.negated
                ranges = token.ranges
                for j in range(n):
                    if dp[j]:
                        ch = norm_path[j]
                        code = ord(ch)
                        hit = any(lo <= code <= hi for lo, hi in ranges)
                        if (ch != "/" and not hit) if neg else hit:
                            nxt[j + 1] = True
        elif kind == "STAR":
            for j in range(n + 1):
                if dp[j] or (j > 0 and nxt[j - 1] and norm_path[j - 1] != "/"):
                    nxt[j] = True
        elif kind == "STARSTAR":
            seen = False
            for j in range(n + 1):
                if dp[j]:
                    seen = True
                if seen:
                    nxt[j] = True
        else:  # STARSTAR_SLASH
            seen = False
            for j in range(n + 1):
                if dp[j]:
                    nxt[j] = True
                if seen and j > 0 and norm_path[j - 1] == "/":
                    nxt[j] = True
                if dp[j]:
                    seen = True
        if not any(nxt):
            return False
        dp = nxt
    return dp[n]


def _matches_any_glob(rel_path: str, patterns: Sequence[str]) -> bool:
    norm = _normalize_rel_posix(rel_path)
    return any(_match_glob(norm, pattern) for pattern in patterns)


def _is_prod_python_file(rel_path: str, scope: ProdScope) -> bool:
    if not rel_path.endswith(".py"):
        return False
    if _matches_any_glob(rel_path, DEFAULT_PROD_EXCLUDE):
        return False
    if scope.prod_exclude and _matches_any_glob(rel_path, scope.prod_exclude):
        return False
    return not (scope.prod_include and not _matches_any_glob(rel_path, scope.prod_include))


def _resolve_repo_root(start: Path | None = None) -> Path:
    origin = (Path.cwd() if start is None else start).resolve()
    for candidate in (origin, *origin.parents):
        if any((candidate / marker).exists() for marker in ROOT_MARKERS):
            return candidate
    return origin


def _no_duplicate_keys_hook(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise GardeningEntropyError("duplicate key rejected in JSON input")
        result[key] = value
    return result


def _read_json_anti_toctou(path: Path, max_bytes: int = MAX_JSON_BYTES) -> object:
    """Open regular non-symlink file, enforce size limit, and reject duplicate JSON keys."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise GardeningEntropyError(f"cannot open JSON file safely ({type(exc).__name__})") from exc

    raw_bytes: bytes
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise GardeningEntropyError("JSON input must be a regular file")
        if st.st_size > max_bytes:
            raise GardeningEntropyError("JSON input exceeds 1 MiB limit")
    except BaseException:
        os.close(fd)
        raise

    with os.fdopen(fd, "rb", closefd=True) as fh:
        raw_bytes = fh.read(max_bytes + 1)

    if len(raw_bytes) > max_bytes:
        raise GardeningEntropyError("JSON input exceeds 1 MiB limit")

    try:
        text = raw_bytes.decode("utf-8")
        return json.loads(text, object_pairs_hook=_no_duplicate_keys_hook)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GardeningEntropyError("malformed UTF-8 or JSON input") from exc


def _read_source_anti_toctou(path: Path, repo_resolved: Path) -> str | None:
    """Read a regular non-symlink UTF-8 source file strictly inside repo_resolved."""
    try:
        resolved = path.resolve()
        if not resolved.is_relative_to(repo_resolved):
            return None
    except OSError:
        return None

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_SOURCE_FILE_BYTES:
            os.close(fd)
            return None
    except OSError:
        os.close(fd)
        return None

    with os.fdopen(fd, "rb", closefd=True) as fh:
        raw = fh.read(MAX_SOURCE_FILE_BYTES + 1)

    if len(raw) > MAX_SOURCE_FILE_BYTES or b"\x00" in raw[:BINARY_SNIFF_BYTES]:
        return None
    return raw.decode("utf-8-sig", errors="replace")


def _atomic_write_json(target: Path, payload: dict[str, object]) -> None:
    """Atomically write UTF-8 JSON using a temp file in the target directory + os.replace."""
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        fd, raw_tmp = tempfile.mkstemp(
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
        )
        tmp_path = Path(raw_tmp)
        with os.fdopen(fd, "wb", closefd=True) as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
    except OSError as exc:
        raise GardeningEntropyError(f"failed to write output JSON ({type(exc).__name__})") from exc
    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def _assert_no_unsafe_unicode(value: object) -> None:
    """Fail-closed recursive check rejecting Unicode Cc/Cf in any JSON key or string."""
    if isinstance(value, str):
        if _has_unsafe_unicode(value):
            raise GardeningEntropyError("unsafe Unicode Cc/Cf character rejected in JSON payload")
        return
    if isinstance(value, list):
        for item in cast(list[object], value):
            _assert_no_unsafe_unicode(item)
        return
    if isinstance(value, dict):
        for key, item in cast(dict[object, object], value).items():
            if not isinstance(key, str):
                raise GardeningEntropyError("non-string key rejected in JSON payload")
            _assert_no_unsafe_unicode(key)
            _assert_no_unsafe_unicode(item)


def _is_strict_non_neg_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def parse_sensor_report(path: Path) -> SensorReport:
    """Parse and validate a closed-schema sensor report against the health_metrics contract."""
    data_obj = _read_json_anti_toctou(path, max_bytes=MAX_JSON_BYTES)
    _assert_no_unsafe_unicode(data_obj)

    if not isinstance(data_obj, dict):
        raise GardeningEntropyError("invalid sensor report: root must be a JSON object")
    data = cast(dict[str, object], data_obj)
    if frozenset(data.keys()) != SENSOR_REPORT_KEYS:
        raise GardeningEntropyError(
            "invalid sensor report: keys must be exactly source, by_rule, exceptions"
        )

    source = data["source"]
    if not isinstance(source, str) or SAFE_SOURCE_ID_RE.fullmatch(source) is None:
        raise GardeningEntropyError("invalid sensor report: invalid source identifier")

    raw_by_rule = data["by_rule"]
    if not isinstance(raw_by_rule, dict):
        raise GardeningEntropyError("invalid sensor report: by_rule must be an object")

    by_rule: dict[str, int] = {}
    for rule_id, count in cast(dict[object, object], raw_by_rule).items():
        if not isinstance(rule_id, str) or SAFE_RULE_ID_RE.fullmatch(rule_id) is None:
            raise GardeningEntropyError("invalid sensor report: invalid rule identifier")
        if not _is_strict_non_neg_int(count):
            raise GardeningEntropyError(
                "invalid sensor report: by_rule values must be non-negative integers"
            )
        by_rule[rule_id] = cast(int, count)

    exceptions = data["exceptions"]
    if not _is_strict_non_neg_int(exceptions):
        raise GardeningEntropyError(
            "invalid sensor report: exceptions must be a non-negative integer"
        )

    return SensorReport(
        source=source,
        by_rule=dict(sorted(by_rule.items())),
        exceptions=cast(int, exceptions),
    )


def _load_prod_scope(repo_root: Path, config_path: Path | None) -> ProdScope:
    if config_path is not None:
        target = config_path if config_path.is_absolute() else repo_root / config_path
        if not target.is_file():
            raise GardeningEntropyError("invalid config: file does not exist")
    else:
        dotdir = repo_root / DOTDIR_CONFIG_REL
        legacy = repo_root / LEGACY_CONFIG_REL
        if dotdir.is_file():
            target = dotdir
        elif legacy.is_file():
            target = legacy
        else:
            return ProdScope()

    try:
        raw_text = target.read_text(encoding="utf-8-sig")
        data = tomllib.loads(raw_text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise GardeningEntropyError(f"invalid config: {_sanitize_error(exc)}") from exc

    gardening = data.get("gardening")
    if not isinstance(gardening, dict):
        return ProdScope()
    g_map = cast(dict[str, object], gardening)

    def _glob_tuple(key: str) -> tuple[str, ...]:
        raw = g_map.get(key)
        if raw is None:
            return ()
        if not isinstance(raw, list):
            raise GardeningEntropyError(f"invalid config: gardening.{key} must be a list")
        items: list[str] = []
        for entry in cast(list[object], raw):
            if not isinstance(entry, str):
                raise GardeningEntropyError(
                    f"invalid config: gardening.{key} entries must be strings"
                )
            items.append(_validate_rel_posix(entry))
        return tuple(items)

    return ProdScope(
        prod_include=_glob_tuple("prod_include"),
        prod_exclude=_glob_tuple("prod_exclude"),
    )


def _run_git_bytes(repo_root: Path, args: Sequence[str]) -> tuple[int, bytes]:
    cmd = [
        "git",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.quotePath=false",
        "-c",
        "diff.external=",
        "-C",
        str(repo_root),
        *args,
    ]
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            shell=False,
            timeout=GIT_TIMEOUT,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GardeningEntropyError("git command timed out") from exc
    except OSError as exc:
        raise GardeningEntropyError(f"git command unavailable ({type(exc).__name__})") from exc
    return proc.returncode, proc.stdout


def _has_git_history(repo_root: Path) -> bool:
    if not (repo_root / ".git").exists():
        return False
    try:
        rc, out = _run_git_bytes(repo_root, ["rev-parse", "--is-inside-work-tree"])
    except GardeningEntropyError:
        return False
    return rc == 0 and out.decode("utf-8", errors="replace").strip() == "true"


def _discover_python_files(
    repo_root: Path,
    scope: ProdScope,
    git_available: bool,
) -> list[str]:
    repo_resolved = repo_root.resolve()
    discovered: list[str] = []

    if git_available:
        rc, out = _run_git_bytes(repo_root, ["ls-files", "-z"])
        if rc != 0:
            raise GardeningEntropyError(f"git ls-files failed (exit {rc})")
        for raw_entry in out.split(b"\x00"):
            if not raw_entry:
                continue
            try:
                rel_raw = raw_entry.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise GardeningEntropyError("git ls-files emitted non-UTF-8 path") from exc
            rel = _validate_rel_posix(rel_raw)
            if not _is_prod_python_file(rel, scope):
                continue
            candidate = repo_root / rel
            try:
                resolved = candidate.resolve()
                if not resolved.is_relative_to(repo_resolved):
                    raise GardeningEntropyError("tracked path escapes repository root")
            except OSError as exc:
                raise GardeningEntropyError("cannot resolve tracked path") from exc
            if candidate.is_symlink():
                continue
            if candidate.is_file():
                discovered.append(rel)
    else:
        for dirpath_str, dirnames, filenames in os.walk(repo_root, followlinks=False):
            dirpath = Path(dirpath_str)
            dirnames[:] = sorted(
                name
                for name in dirnames
                if name not in SKIP_WALK_DIRS and not (dirpath / name / ".git").exists()
            )
            for name in sorted(filenames):
                file_path = dirpath / name
                rel_raw = file_path.relative_to(repo_root).as_posix()
                rel = _validate_rel_posix(rel_raw)
                if not _is_prod_python_file(rel, scope):
                    continue
                if file_path.is_symlink():
                    continue
                try:
                    resolved = file_path.resolve()
                    if not resolved.is_relative_to(repo_resolved):
                        continue
                except OSError:
                    continue
                if file_path.is_file():
                    discovered.append(rel)

    return sorted(set(discovered))


def _collect_churn_180d(repo_root: Path, git_available: bool) -> dict[str, int]:
    if not git_available:
        return {}
    rc, out = _run_git_bytes(
        repo_root,
        ["log", "--since=180.days", "--name-only", "--pretty=format:"],
    )
    if rc != 0:
        return {}
    counts: dict[str, int] = {}
    for raw_line in out.splitlines():
        if not raw_line:
            continue
        try:
            text = raw_line.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if _has_unsafe_unicode(text):
            raise GardeningEntropyError("unsafe Unicode Cc/Cf character in git log path")
        try:
            rel = _validate_rel_posix(text)
        except GardeningEntropyError:
            continue
        counts[rel] = counts.get(rel, 0) + 1
    return counts


def _module_name_from_path(rel_path: str) -> str:
    stripped = rel_path.removeprefix("src/") if rel_path.startswith("src/") else rel_path
    without_ext = stripped.removesuffix(".py")
    parts = without_ext.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else "__init__"


def _strip_leading_docstring(body: Sequence[ast.stmt]) -> list[ast.stmt]:
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return list(body[1:])
    return list(body)


def _stmt_max_depth(node: ast.AST, depth: int = 0) -> int:
    """Compute maximum control/closure nesting depth within a statement subtree."""
    if isinstance(node, COMPOUND_DEPTH_NODES):
        next_depth = depth + 1
        best = next_depth
        for child in ast.iter_child_nodes(node):
            child_best = _stmt_max_depth(child, next_depth)
            if child_best > best:
                best = child_best
        return best
    if isinstance(node, ast.Lambda):
        next_depth = depth + 1
        best = next_depth
        child_best = _stmt_max_depth(node.body, next_depth)
        return child_best if child_best > best else best
    best = depth
    for child in ast.iter_child_nodes(node):
        child_best = _stmt_max_depth(child, depth)
        if child_best > best:
            best = child_best
    return best


def _count_bumpy_segments(body: Sequence[ast.stmt]) -> int:
    stmts = _strip_leading_docstring(body)
    segments = 0
    in_deep_block = False
    for stmt in stmts:
        depth = _stmt_max_depth(stmt, 0)
        if depth >= 2:
            if not in_deep_block:
                segments += 1
                in_deep_block = True
        else:
            in_deep_block = False
    return segments


def _collect_bound_names(fn: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> set[str]:
    names: set[str] = set()
    args = fn.args
    for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs):
        names.add(arg.arg)
    if args.vararg is not None:
        names.add(args.vararg.arg)
    if args.kwarg is not None:
        names.add(args.kwarg.arg)
    if not isinstance(fn, ast.Lambda):
        for stmt in fn.body:
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                    names.add(sub.id)
                elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.add(sub.name)
    return names


def _references_any_name(node: ast.AST, candidates: set[str]) -> bool:
    if not candidates:
        return False
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load) and sub.id in candidates:
            return True
    return False


def _count_bool_op_transitions(node: ast.BoolOp) -> int:
    """Count operator sequence transitions in a boolean expression tree."""
    transitions = 1
    current_op = type(node.op)
    stack: list[ast.expr] = list(node.values)
    while stack:
        item = stack.pop()
        if isinstance(item, ast.BoolOp):
            if type(item.op) is not current_op:
                transitions += 1
                current_op = type(item.op)
            stack.extend(item.values)
    return transitions


class _CoCoCalculator:
    """Deterministic Cognitive Complexity calculator with closure/factory nesting penalty."""

    def __init__(self, root_name: str, root_bound: set[str]) -> None:
        self.root_name = root_name
        self.score = 0
        self.max_closure_depth = 0
        self._enclosing_bound: list[set[str]] = [root_bound]

    def visit_body(
        self,
        stmts: Sequence[ast.stmt],
        *,
        nesting: int,
        loop_depth: int,
        closure_depth: int,
    ) -> None:
        for stmt in stmts:
            self._visit_stmt(
                stmt,
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )

    def _visit_expr(
        self,
        node: ast.expr | None,
        *,
        nesting: int,
        loop_depth: int,
        closure_depth: int,
        in_bool_op: bool = False,
    ) -> None:
        if node is None:
            return
        if isinstance(node, ast.BoolOp):
            if not in_bool_op:
                self.score += _count_bool_op_transitions(node)
            for val in node.values:
                self._visit_expr(
                    val,
                    nesting=nesting,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                    in_bool_op=True,
                )
            return
        if isinstance(node, ast.IfExp):
            self.score += 1 + nesting
            self._visit_expr(
                node.test,
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )
            self._visit_expr(
                node.body,
                nesting=nesting + 1,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )
            self._visit_expr(
                node.orelse,
                nesting=nesting + 1,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )
            return
        if isinstance(node, ast.Lambda):
            next_closure = closure_depth + 1
            if next_closure > self.max_closure_depth:
                self.max_closure_depth = next_closure
            outer_names: set[str] = {name for scope in self._enclosing_bound for name in scope}
            local_bound = _collect_bound_names(node)
            if _references_any_name(node.body, outer_names - local_bound):
                self.score += 1
            self._enclosing_bound.append(local_bound)
            self._visit_expr(
                node.body,
                nesting=nesting + 1,
                loop_depth=0,
                closure_depth=next_closure,
            )
            self._enclosing_bound.pop()
            return
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == self.root_name
        ):
            self.score += 1
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                self._visit_expr(
                    child,
                    nesting=nesting,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                    in_bool_op=False,
                )

    def _visit_if(
        self,
        node: ast.If,
        *,
        nesting: int,
        loop_depth: int,
        closure_depth: int,
        is_elif: bool,
    ) -> None:
        self.score += 1 if is_elif else (1 + nesting)
        self._visit_expr(
            node.test,
            nesting=nesting,
            loop_depth=loop_depth,
            closure_depth=closure_depth,
        )
        self.visit_body(
            node.body,
            nesting=nesting + 1,
            loop_depth=loop_depth,
            closure_depth=closure_depth,
        )
        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            self._visit_if(
                node.orelse[0],
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
                is_elif=True,
            )
        elif node.orelse:
            self.score += 1
            self.visit_body(
                node.orelse,
                nesting=nesting + 1,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )

    def _visit_stmt(
        self,
        stmt: ast.stmt,
        *,
        nesting: int,
        loop_depth: int,
        closure_depth: int,
    ) -> None:
        if isinstance(stmt, ast.If):
            self._visit_if(
                stmt,
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
                is_elif=False,
            )
            return
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            self.score += 1 + nesting
            self._visit_expr(
                stmt.iter,
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )
            self.visit_body(
                stmt.body,
                nesting=nesting + 1,
                loop_depth=loop_depth + 1,
                closure_depth=closure_depth,
            )
            if stmt.orelse:
                self.score += 1
                self.visit_body(
                    stmt.orelse,
                    nesting=nesting + 1,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )
            return
        if isinstance(stmt, ast.While):
            self.score += 1 + nesting
            self._visit_expr(
                stmt.test,
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )
            self.visit_body(
                stmt.body,
                nesting=nesting + 1,
                loop_depth=loop_depth + 1,
                closure_depth=closure_depth,
            )
            if stmt.orelse:
                self.score += 1
                self.visit_body(
                    stmt.orelse,
                    nesting=nesting + 1,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )
            return
        if isinstance(stmt, (ast.Try, ast.TryStar)):
            self.visit_body(
                stmt.body,
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )
            for handler in stmt.handlers:
                self.score += 1 + nesting
                self.visit_body(
                    handler.body,
                    nesting=nesting + 1,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )
            if stmt.orelse:
                self.score += 1
                self.visit_body(
                    stmt.orelse,
                    nesting=nesting + 1,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )
            if stmt.finalbody:
                self.visit_body(
                    stmt.finalbody,
                    nesting=nesting,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )
            return
        if isinstance(stmt, ast.Match):
            self.score += 1 + nesting
            self._visit_expr(
                stmt.subject,
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )
            for case in stmt.cases:
                is_wildcard = (
                    isinstance(case.pattern, ast.MatchAs)
                    and case.pattern.pattern is None
                    and case.pattern.name is None
                )
                if not is_wildcard:
                    self.score += 1
                self._visit_expr(
                    case.guard,
                    nesting=nesting + 1,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )
                self.visit_body(
                    case.body,
                    nesting=nesting + 1,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )
            return
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                self._visit_expr(
                    item.context_expr,
                    nesting=nesting,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )
            self.visit_body(
                stmt.body,
                nesting=nesting,
                loop_depth=loop_depth,
                closure_depth=closure_depth,
            )
            return
        if isinstance(stmt, (ast.Break, ast.Continue)):
            if loop_depth >= 2:
                self.score += 1
            return
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            next_closure = closure_depth + 1
            if next_closure > self.max_closure_depth:
                self.max_closure_depth = next_closure
            outer_names: set[str] = {name for scope in self._enclosing_bound for name in scope}
            local_bound = _collect_bound_names(stmt)
            if any(
                _references_any_name(inner_stmt, outer_names - local_bound)
                for inner_stmt in stmt.body
            ):
                self.score += 1
            self._enclosing_bound.append(local_bound)
            self.visit_body(
                _strip_leading_docstring(stmt.body),
                nesting=nesting + 1,
                loop_depth=0,
                closure_depth=next_closure,
            )
            self._enclosing_bound.pop()
            return
        if isinstance(stmt, ast.ClassDef):
            self.visit_body(
                stmt.body,
                nesting=nesting,
                loop_depth=0,
                closure_depth=closure_depth,
            )
            return
        for child in ast.iter_child_nodes(stmt):
            if isinstance(child, ast.expr):
                self._visit_expr(
                    child,
                    nesting=nesting,
                    loop_depth=loop_depth,
                    closure_depth=closure_depth,
                )


def _compute_function_metrics(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    qualname: str,
) -> FunctionMetrics:
    calc = _CoCoCalculator(node.name, _collect_bound_names(node))
    body = _strip_leading_docstring(node.body)
    calc.visit_body(body, nesting=0, loop_depth=0, closure_depth=0)
    bumpy_segments = _count_bumpy_segments(body)
    end_lineno = node.end_lineno if node.end_lineno is not None else node.lineno
    return FunctionMetrics(
        qualname=qualname,
        lineno=node.lineno,
        end_lineno=end_lineno,
        coco=calc.score,
        closure_depth=calc.max_closure_depth,
        is_bumpy_road=bumpy_segments >= 2,
        bumpy_segments=bumpy_segments,
    )


def _collect_functions(tree: ast.Module) -> tuple[FunctionMetrics, ...]:
    collected: list[FunctionMetrics] = []

    def _walk(body: Sequence[ast.stmt], prefix: str) -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                cls_prefix = f"{prefix}.{stmt.name}" if prefix else stmt.name
                _walk(stmt.body, cls_prefix)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{prefix}.{stmt.name}" if prefix else stmt.name
                collected.append(_compute_function_metrics(stmt, qualname))
                _walk(stmt.body, qualname)

    _walk(tree.body, "")
    return tuple(collected)


def _normalize_ast_node(node: ast.AST) -> str:
    """Serialize an AST subtree replacing identifiers and literals for Type-2 clone hashing."""
    if isinstance(node, ast.Constant):
        val = node.value
        if val is None:
            return "Const($LIT_NONE)"
        if isinstance(val, bool):
            return "Const($LIT_BOOL)"
        if isinstance(val, int):
            return "Const($LIT_INT)"
        if isinstance(val, float):
            return "Const($LIT_FLOAT)"
        if isinstance(val, complex):
            return "Const($LIT_COMPLEX)"
        if isinstance(val, bytes):
            return "Const($LIT_BYTES)"
        if isinstance(val, str):
            return "Const($LIT_STR)"
        return "Const($LIT_OTHER)"
    if isinstance(node, ast.Name):
        return f"Name($ID,{type(node.ctx).__name__})"
    if isinstance(node, ast.arg):
        return "arg($ID)"
    if isinstance(node, ast.ExceptHandler):
        parts = [_normalize_ast_node(stmt) for stmt in node.body]
        typ = _normalize_ast_node(node.type) if node.type is not None else "None"
        return f"ExceptHandler({typ},$ID,[{','.join(parts)}])"

    cls_name = type(node).__name__
    items: list[str] = []
    for field_name, field_value in ast.iter_fields(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and field_name == "name":
            items.append("name=$FN")
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and field_name == "body":
            stmts = _strip_leading_docstring(cast(list[ast.stmt], field_value))
            items.append(f"body=[{','.join(_normalize_ast_node(s) for s in stmts)}]")
            continue
        if isinstance(node, (ast.Global, ast.Nonlocal)) and field_name == "names":
            count = len(cast(list[str], field_value))
            items.append(f"names=[{','.join(['$ID'] * count)}]")
            continue
        if isinstance(field_value, ast.AST):
            items.append(f"{field_name}={_normalize_ast_node(field_value)}")
        elif isinstance(field_value, list):
            rendered: list[str] = []
            for elem in cast(list[object], field_value):
                if isinstance(elem, ast.AST):
                    rendered.append(_normalize_ast_node(elem))
                else:
                    rendered.append("$VAL")
            items.append(f"{field_name}=[{','.join(rendered)}]")
        elif field_value is None:
            items.append(f"{field_name}=None")
        else:
            items.append(f"{field_name}=$ATTR")
    return f"{cls_name}({','.join(items)})"


def _count_ast_nodes_stripped(node: ast.AST) -> int:
    total = 0
    stack: list[ast.AST] = [node]
    while stack:
        current = stack.pop()
        total += 1
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = _strip_leading_docstring(current.body)
            for field_name, field_value in ast.iter_fields(current):
                if field_name == "body":
                    stack.extend(body)
                elif isinstance(field_value, ast.AST):
                    stack.append(field_value)
                elif isinstance(field_value, list):
                    for elem in cast(list[object], field_value):
                        if isinstance(elem, ast.AST):
                            stack.append(elem)
        else:
            stack.extend(ast.iter_child_nodes(current))
    return total


def _collect_clone_candidates(tree: ast.Module, rel_path: str) -> tuple[CloneCandidate, ...]:
    candidates: list[CloneCandidate] = []

    def _visit(node: ast.AST, qualname: str) -> None:
        if isinstance(node, ast.ClassDef):
            cls_name = f"{qualname}.{node.name}" if qualname else node.name
            for child in node.body:
                _visit(child, cls_name)
            return

        current_qual = qualname
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            current_qual = f"{qualname}.{node.name}" if qualname else node.name

        if isinstance(node, CLONE_NODE_TYPES):
            node_count = _count_ast_nodes_stripped(node)
            if node_count >= CLONE_MIN_NODES:
                canonical = _normalize_ast_node(node)
                digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
                lineno = node.lineno
                end_lineno = node.end_lineno if node.end_lineno is not None else lineno
                candidates.append(
                    CloneCandidate(
                        fingerprint=digest,
                        node_count=node_count,
                        path=rel_path,
                        qualname=current_qual or "<module>",
                        lineno=lineno,
                        end_lineno=end_lineno,
                    )
                )

        for child in ast.iter_child_nodes(node):
            _visit(child, current_qual)

    for stmt in tree.body:
        _visit(stmt, "")
    return tuple(candidates)


def _group_maximal_clones(
    all_candidates: Sequence[CloneCandidate],
) -> list[dict[str, object]]:
    by_fp: dict[str, list[CloneCandidate]] = {}
    for cand in all_candidates:
        by_fp.setdefault(cand.fingerprint, []).append(cand)

    raw_groups: list[tuple[int, str, list[CloneCandidate]]] = []
    for fp, occs in by_fp.items():
        if len(occs) >= 2:
            deduped = sorted(
                set(occs),
                key=lambda c: (c.path, c.lineno, c.end_lineno, c.qualname),
            )
            if len(deduped) >= 2:
                raw_groups.append((deduped[0].node_count, fp, deduped))

    raw_groups.sort(key=lambda item: (-item[0], item[1]))

    kept_spans: list[tuple[str, int, int]] = []
    result: list[dict[str, object]] = []
    for node_count, fp, occs in raw_groups:
        all_contained = all(
            any(
                occ.path == k_path
                and occ.lineno >= k_start
                and occ.end_lineno <= k_end
                and (occ.lineno > k_start or occ.end_lineno < k_end)
                for k_path, k_start, k_end in kept_spans
            )
            for occ in occs
        )
        if all_contained:
            continue
        for occ in occs:
            kept_spans.append((occ.path, occ.lineno, occ.end_lineno))
        result.append(
            {
                "fingerprint": fp,
                "node_count": node_count,
                "occurrences": [
                    {
                        "path": occ.path,
                        "qualname": occ.qualname,
                        "lineno": occ.lineno,
                        "end_lineno": occ.end_lineno,
                    }
                    for occ in occs
                ],
            }
        )
    return result


def _count_type_escapes(source: str, tree: ast.Module) -> TypeEscapeCounts:
    any_aliases: set[str] = set()
    cast_aliases: set[str] = set()
    typing_mod_aliases: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {"typing", "typing_extensions"}:
                    typing_mod_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module in {"typing", "typing_extensions"}:
            for alias in node.names:
                local = alias.asname or alias.name
                if alias.name == "Any":
                    any_aliases.add(local)
                elif alias.name == "cast":
                    cast_aliases.add(local)

    any_count = 0
    cast_count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in any_aliases or node.id == "Any":
                any_count += 1
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            if (
                node.attr == "Any"
                and isinstance(node.value, ast.Name)
                and node.value.id in typing_mod_aliases
            ):
                any_count += 1
        elif isinstance(node, ast.Call):
            callee = node.func
            is_name_cast = isinstance(callee, ast.Name) and (
                callee.id in cast_aliases or callee.id == "cast"
            )
            is_attr_cast = (
                isinstance(callee, ast.Attribute)
                and callee.attr == "cast"
                and isinstance(callee.value, ast.Name)
                and callee.value.id in typing_mod_aliases
            )
            if is_name_cast or is_attr_cast:
                cast_count += 1

    type_ignore_count = 0
    type_escape_marker_count = 0
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type != tokenize.COMMENT:
                continue
            if PY_TYPE_IGNORE_RE.search(token.string):
                type_ignore_count += 1
            if PY_TYPE_ESCAPE_RE.search(token.string):
                type_escape_marker_count += 1
    except (tokenize.TokenError, IndentationError):
        pass

    return TypeEscapeCounts(
        any_count=any_count,
        cast_count=cast_count,
        type_ignore_count=type_ignore_count,
        type_escape_marker_count=type_escape_marker_count,
    )


def _is_type_checking_guard(test: ast.expr) -> bool:
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


def _resolve_import_targets(
    source_module: str,
    is_package_init: bool,
    node: ast.Import | ast.ImportFrom,
    known_modules: set[str],
) -> list[str]:
    targets: list[str] = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            name = alias.name
            if name in known_modules:
                targets.append(name)
            else:
                parts = name.split(".")
                for end in range(len(parts) - 1, 0, -1):
                    prefix = ".".join(parts[:end])
                    if prefix in known_modules:
                        targets.append(prefix)
                        break
        return targets

    base_parts = source_module.split(".") if is_package_init else source_module.split(".")[:-1]
    if node.level > 0:
        drop = node.level - 1
        if drop > len(base_parts):
            return []
        anchor = base_parts[: len(base_parts) - drop]
        prefix = ".".join([*anchor, node.module]) if node.module else ".".join(anchor)
    else:
        prefix = node.module or ""

    for alias in node.names:
        if alias.name == "*":
            if prefix and prefix in known_modules:
                targets.append(prefix)
            continue
        candidate = f"{prefix}.{alias.name}" if prefix else alias.name
        if candidate in known_modules:
            targets.append(candidate)
        elif prefix and prefix in known_modules:
            targets.append(prefix)
    return targets


def _collect_import_edges(
    parsed: _ParsedFile,
    known_modules: set[str],
) -> list[ImportEdge]:
    edges: list[ImportEdge] = []
    is_init = parsed.rel_path.endswith("/__init__.py") or parsed.rel_path == "__init__.py"

    def _emit(node: ast.Import | ast.ImportFrom, *, is_top_level: bool) -> None:
        for target in _resolve_import_targets(parsed.module, is_init, node, known_modules):
            if target != parsed.module:
                edges.append(
                    ImportEdge(
                        source_module=parsed.module,
                        target_module=target,
                        source_path=parsed.rel_path,
                        line=node.lineno,
                        is_top_level=is_top_level,
                    )
                )

    def _walk_stmt(stmt: ast.stmt, *, is_top_level: bool) -> None:
        if isinstance(stmt, ast.If) and _is_type_checking_guard(stmt.test):
            for else_stmt in stmt.orelse:
                _walk_stmt(else_stmt, is_top_level=False)
            return
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            _emit(stmt, is_top_level=is_top_level)
            return
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for child in stmt.body:
                _walk_stmt(child, is_top_level=False)
            return
        for child_node in ast.iter_child_nodes(stmt):
            if isinstance(child_node, ast.stmt):
                _walk_stmt(child_node, is_top_level=False)

    for top_stmt in parsed.tree.body:
        _walk_stmt(top_stmt, is_top_level=True)
    return edges


def _tarjan_sccs(nodes: Sequence[str], adj: dict[str, set[str]]) -> list[list[str]]:
    """Iterative deterministic Tarjan algorithm returning SCCs of size >= 2."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    tarjan_stack: list[str] = []
    sccs: list[list[str]] = []

    sorted_nodes = sorted(nodes)
    sorted_adj = {node: sorted(adj.get(node, set())) for node in sorted_nodes}

    for start in sorted_nodes:
        if start in indices:
            continue
        call_stack: list[tuple[str, int]] = [(start, 0)]
        indices[start] = index_counter
        lowlink[start] = index_counter
        index_counter += 1
        tarjan_stack.append(start)
        on_stack.add(start)

        while call_stack:
            v, next_idx = call_stack[-1]
            neighbors = sorted_adj[v]
            if next_idx < len(neighbors):
                call_stack[-1] = (v, next_idx + 1)
                w = neighbors[next_idx]
                if w not in indices:
                    indices[w] = index_counter
                    lowlink[w] = index_counter
                    index_counter += 1
                    tarjan_stack.append(w)
                    on_stack.add(w)
                    call_stack.append((w, 0))
                elif w in on_stack and indices[w] < lowlink[v]:
                    lowlink[v] = indices[w]
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    if lowlink[v] < lowlink[parent]:
                        lowlink[parent] = lowlink[v]
                if lowlink[v] == indices[v]:
                    component: list[str] = []
                    while True:
                        w = tarjan_stack.pop()
                        on_stack.remove(w)
                        component.append(w)
                        if w == v:
                            break
                    if len(component) >= 2:
                        sccs.append(sorted(component))

    sccs.sort()
    return sccs


def _build_dependency_graph(
    parsed_files: Sequence[_ParsedFile],
) -> tuple[dict[str, object], set[str], dict[str, int], dict[str, list[list[str]]]]:
    known_modules = {item.module for item in parsed_files}
    mod_to_path = {item.module: item.rel_path for item in parsed_files}

    g_top: dict[str, set[str]] = {m: set() for m in sorted(known_modules)}
    g_full: dict[str, set[str]] = {m: set() for m in sorted(known_modules)}
    edge_first_line: dict[tuple[str, str], tuple[str, int]] = {}

    for item in parsed_files:
        for edge in _collect_import_edges(item, known_modules):
            pair = (edge.source_module, edge.target_module)
            if edge.is_top_level:
                g_top[edge.source_module].add(edge.target_module)
            g_full[edge.source_module].add(edge.target_module)
            prev = edge_first_line.get(pair)
            if prev is None or edge.line < prev[1]:
                edge_first_line[pair] = (edge.source_path, edge.line)

    sccs_top = _tarjan_sccs(sorted(known_modules), g_top)
    sccs_full = _tarjan_sccs(sorted(known_modules), g_full)

    mod_to_scc_id: dict[str, int] = {}
    for scc_id, comp in enumerate(sccs_full):
        for mod in comp:
            mod_to_scc_id[mod] = scc_id

    in_degree: dict[str, int] = {m: 0 for m in known_modules}
    for src, targets in g_full.items():
        for dst in targets:
            if dst != src:
                in_degree[dst] = in_degree.get(dst, 0) + 1

    modules_info: list[dict[str, object]] = []
    for mod in sorted(known_modules):
        ca = in_degree.get(mod, 0)
        ce = len(g_full.get(mod, set()))
        instability = 0.0 if (ca + ce) == 0 else round(ce / (ca + ce), 4)
        modules_info.append(
            {
                "module": mod,
                "path": mod_to_path[mod],
                "ca": ca,
                "ce": ce,
                "instability": instability,
            }
        )

    masked_edges: list[dict[str, object]] = []
    masked_by_path: dict[str, int] = {}
    for src in sorted(g_full):
        top_targets = g_top.get(src, set())
        for dst in sorted(g_full[src]):
            if dst in top_targets:
                continue
            src_scc = mod_to_scc_id.get(src)
            dst_scc = mod_to_scc_id.get(dst)
            if src_scc is not None and src_scc == dst_scc:
                source_path, line = edge_first_line[(src, dst)]
                masked_edges.append(
                    {
                        "code": "SM_MASKED_SCC_EDGE",
                        "source_module": src,
                        "target_module": dst,
                        "source_path": source_path,
                        "line": line,
                    }
                )
                masked_by_path[source_path] = masked_by_path.get(source_path, 0) + 1

    masked_edges.sort(
        key=lambda e: (
            cast(str, e["source_module"]),
            cast(str, e["target_module"]),
            cast(int, e["line"]),
        )
    )

    graph_payload: dict[str, object] = {
        "modules": modules_info,
        "sccs_top": sccs_top,
        "sccs_full": sccs_full,
        "masked_scc_edges": masked_edges,
    }
    return (
        graph_payload,
        set(mod_to_scc_id.keys()),
        masked_by_path,
        {"top": sccs_top, "full": sccs_full},
    )


def _compute_entropy_score(
    *,
    max_coco: int,
    bumpy_road_count: int,
    in_scc: bool,
    masked_edges_count: int,
    clone_occurrences: int,
    type_escapes_total: int,
) -> float:
    score = (
        float(max_coco) * 1.0
        + float(bumpy_road_count) * 5.0
        + (10.0 if in_scc else 0.0)
        + float(masked_edges_count) * 8.0
        + float(clone_occurrences) * 4.0
        + float(type_escapes_total) * 2.0
    )
    return round(score, 4)


def _build_sensor_report(
    *,
    coco_high_count: int,
    bumpy_roads: int,
    scc_module_count: int,
    masked_scc_edges: int,
    clone_groups: int,
    type_escapes_total: int,
) -> dict[str, object]:
    return {
        "source": SENSOR_SOURCE,
        "by_rule": {
            "ast-clone-type2": clone_groups,
            "bumpy-road": bumpy_roads,
            "coco-high": coco_high_count,
            "scc-module": scc_module_count,
            "sm-masked-scc-edge": masked_scc_edges,
            "type-escape": type_escapes_total,
        },
        "exceptions": 0,
    }


def analyze_repository(
    repo_root: Path,
    *,
    config_path: Path | None = None,
    ingest_reports: Sequence[Path] = (),
) -> tuple[dict[str, object], dict[str, object]]:
    """Analyze repository Python files and return (entropy_report_v2, sensor_report)."""
    if not repo_root.is_dir():
        raise GardeningEntropyError("invalid repo root: directory does not exist")

    scope = _load_prod_scope(repo_root, config_path)
    ingested: list[SensorReport] = []
    seen_sources: set[str] = set()
    for raw_report_path in ingest_reports:
        target = raw_report_path if raw_report_path.is_absolute() else repo_root / raw_report_path
        report = parse_sensor_report(target)
        if report.source in seen_sources:
            raise GardeningEntropyError("invalid sensor report: duplicate source")
        seen_sources.add(report.source)
        ingested.append(report)

    git_available = _has_git_history(repo_root)
    rel_paths = _discover_python_files(repo_root, scope, git_available)
    churn_map = _collect_churn_180d(repo_root, git_available)
    repo_resolved = repo_root.resolve()

    parsed_files: list[_ParsedFile] = []
    all_clones: list[CloneCandidate] = []
    for rel_path in rel_paths:
        source = _read_source_anti_toctou(repo_root / rel_path, repo_resolved)
        if source is None:
            continue
        try:
            tree = ast.parse(source, filename=rel_path)
        except (SyntaxError, ValueError):
            continue
        module = _module_name_from_path(rel_path)
        loc = len(source.splitlines())
        functions = _collect_functions(tree)
        type_escapes = _count_type_escapes(source, tree)
        clones = _collect_clone_candidates(tree, rel_path)
        all_clones.extend(clones)
        parsed_files.append(
            _ParsedFile(
                rel_path=rel_path,
                module=module,
                loc=loc,
                tree=tree,
                functions=functions,
                type_escapes=type_escapes,
                clones=clones,
            )
        )

    clone_groups = _group_maximal_clones(all_clones)
    clone_occ_by_path: dict[str, int] = {}
    for group in clone_groups:
        for occ in cast(list[dict[str, object]], group["occurrences"]):
            occ_path = cast(str, occ["path"])
            clone_occ_by_path[occ_path] = clone_occ_by_path.get(occ_path, 0) + 1

    graph_payload, scc_modules, masked_by_path, sccs = _build_dependency_graph(parsed_files)

    total_functions = 0
    bumpy_roads_total = 0
    coco_high_count = 0
    type_escapes_total = 0
    files_payload: list[dict[str, object]] = []

    for item in parsed_files:
        total_functions += len(item.functions)
        file_bumpy = sum(1 for fn in item.functions if fn.is_bumpy_road)
        bumpy_roads_total += file_bumpy
        coco_high_count += sum(1 for fn in item.functions if fn.coco >= COCO_HIGH_THRESHOLD)
        max_coco = max((fn.coco for fn in item.functions), default=0)
        type_escapes_total += item.type_escapes.total

        entropy_score = _compute_entropy_score(
            max_coco=max_coco,
            bumpy_road_count=file_bumpy,
            in_scc=item.module in scc_modules,
            masked_edges_count=masked_by_path.get(item.rel_path, 0),
            clone_occurrences=clone_occ_by_path.get(item.rel_path, 0),
            type_escapes_total=item.type_escapes.total,
        )
        churn_180d = churn_map.get(item.rel_path, 0) if git_available else 0
        hotspot_score = round(entropy_score * churn_180d, 4)

        files_payload.append(
            {
                "path": item.rel_path,
                "module": item.module,
                "loc": item.loc,
                "churn_180d": churn_180d,
                "entropy_score": entropy_score,
                "hotspot_score": hotspot_score,
                "type_escapes": {
                    "any_count": item.type_escapes.any_count,
                    "cast_count": item.type_escapes.cast_count,
                    "type_ignore_count": item.type_escapes.type_ignore_count,
                    "type_escape_marker_count": item.type_escapes.type_escape_marker_count,
                },
                "functions": [
                    {
                        "qualname": fn.qualname,
                        "lineno": fn.lineno,
                        "end_lineno": fn.end_lineno,
                        "coco": fn.coco,
                        "closure_depth": fn.closure_depth,
                        "is_bumpy_road": fn.is_bumpy_road,
                        "bumpy_segments": fn.bumpy_segments,
                    }
                    for fn in item.functions
                ],
            }
        )

    ingested_violations = sum(sum(report.by_rule.values()) for report in ingested)
    masked_count = len(cast(list[dict[str, object]], graph_payload["masked_scc_edges"]))

    entropy_payload: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "repo": {
            "git_history_available": git_available,
            "analyzed_files": len(parsed_files),
        },
        "summary": {
            "total_functions": total_functions,
            "bumpy_roads": bumpy_roads_total,
            "scc_top_count": len(sccs["top"]),
            "scc_full_count": len(sccs["full"]),
            "masked_scc_edges": masked_count,
            "clone_groups": len(clone_groups),
            "type_escapes_total": type_escapes_total,
            "ingested_sensor_violations": ingested_violations,
        },
        "files": files_payload,
        "dependency_graph": graph_payload,
        "clones": clone_groups,
        "ingested_sensors": [
            {
                "source": report.source,
                "by_rule": report.by_rule,
                "exceptions": report.exceptions,
            }
            for report in sorted(ingested, key=lambda r: r.source)
        ],
    }

    sensor_payload = _build_sensor_report(
        coco_high_count=coco_high_count,
        bumpy_roads=bumpy_roads_total,
        scc_module_count=len(scc_modules),
        masked_scc_edges=masked_count,
        clone_groups=len(clone_groups),
        type_escapes_total=type_escapes_total,
    )

    if frozenset(entropy_payload.keys()) != EXPECTED_ROOT_KEYS:
        raise GardeningEntropyError("internal schema error: unexpected root keys")
    _assert_no_unsafe_unicode(entropy_payload)
    _assert_no_unsafe_unicode(sensor_payload)
    return entropy_payload, sensor_payload


class _FailClosedArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise GardeningEntropyError(f"invalid arguments ({_sanitize_error(ValueError(message))})")


def _build_parser() -> _FailClosedArgumentParser:
    parser = _FailClosedArgumentParser(
        prog="gardening_entropy.py",
        description="Deterministic structural entropy engine (N0, JSON v2.0, LLM01-safe).",
    )
    parser.add_argument("--repo-root", default=None)
    parser.add_argument("--output", dest="output_path", default=None)
    parser.add_argument("--emit-sensor-report", dest="emit_sensor_path", default=None)
    parser.add_argument(
        "--ingest-sensor-report",
        dest="ingest_sensor_paths",
        action="append",
        default=[],
    )
    parser.add_argument("--config", dest="config_path", default=None)
    parser.add_argument("--format", dest="output_format", default="json")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning 0 (ok) or 2 (fail-closed validation error)."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
        if args.output_format != "json":
            raise GardeningEntropyError("unsupported format (only 'json' is accepted)")
        repo_root = Path(args.repo_root) if args.repo_root is not None else _resolve_repo_root()
        config_path = Path(args.config_path) if args.config_path is not None else None
        ingest_paths = [Path(raw) for raw in cast(list[str], args.ingest_sensor_paths)]

        entropy_payload, sensor_payload = analyze_repository(
            repo_root,
            config_path=config_path,
            ingest_reports=ingest_paths,
        )

        if args.emit_sensor_path is not None:
            emit_target = Path(args.emit_sensor_path)
            _atomic_write_json(emit_target, sensor_payload)

        if args.output_path is not None:
            out_target = Path(args.output_path)
            _atomic_write_json(out_target, entropy_payload)
        else:
            sys.stdout.write(json.dumps(entropy_payload, indent=2) + "\n")
    except GardeningEntropyError as exc:
        sys.stderr.write(f"GARDENING ENTROPY ERROR: {_sanitize_error(exc)}\n")
        return EXIT_INVALID_INPUT
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
