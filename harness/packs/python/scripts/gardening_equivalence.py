"""Deterministic equivalence and dual-budget engine (Nodes N2, N4, N6).

Stdlib-only, Python >= 3.11, offline ($0.00 cost), zero network, zero LLM calls,
and zero coupling to pytest-cov, FastAPI, Pydantic, or PyYAML.

Subcommands:
  baseline      (N2) Record SHA-256 manifests, measure target coverage >= 85%
                     via sys.monitoring (3.12+) or sys.settrace (3.11+), and
                     capture canonical OpenAPI/Schema, public Python AST, and
                     opt-in runtime snapshots.
  check-budget  (N4) Verify SHA-256 manifests (exit 10/11) and Dual Budget
                     combining normalized AST proof with git color-moved diff.
  verify        (N6) Verify SHA-256 manifests (exit 10/11), canonical OpenAPI
                     and JSON Schema parity (exit 11), public Python AST parity
                     (exit 11), opt-in runtime snapshot parity (exit 1), and
                     strict monotonic metric drop (exit 1).

Exit codes:
  0   All checks passed.
  1   Recoverable check failure (coverage < 85%, budget exceeded, runtime
      snapshot mismatch, or non-monotonic metric).
  2   Fail-closed CLI, config, schema, path, TOCTOU, or Cc/Cf error.
  10  EXIT_TEST_TAMPERING (allow_self_heal: false).
  11  EXIT_CONTRACT_DRIFT (allow_self_heal: false).
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import functools
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn, cast

EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_INVALID_INPUT = 2
EXIT_TEST_TAMPERING = 10
EXIT_CONTRACT_DRIFT = 11

BASELINE_SCHEMA_VERSION = "1.0"
CONTRACT_SCHEMA_VERSION = "1.0"

MAX_JSON_BYTES = 1_048_576
MAX_SOURCE_FILE_BYTES = 10_485_760
HASH_CHUNK_BYTES = 65_536
BINARY_SNIFF_BYTES = 8192

GIT_TIMEOUT = 15
DEFAULT_COVERAGE_TIMEOUT = 120
MIN_COVERAGE_PCT = 85.0

DUAL_BUDGET_MAX_MOVE_LINES = 350
DUAL_BUDGET_MAX_CHURN_LINES = 75
DUAL_BUDGET_MAX_EFFECTIVE_LINES = 100.0
DUAL_BUDGET_MAX_FILES = 6

ROOT_MARKERS = (".harness/config.toml", "harness.toml", ".git")
DOTDIR_CONFIG_REL = ".harness/config.toml"
LEGACY_CONFIG_REL = "harness.toml"

TEST_AND_CONFIG_PATTERNS: tuple[str, ...] = (
    "tests/**",
    "pyproject.toml",
    "ruff.toml",
    "pyrightconfig.json",
    "tsconfig*.json",
)
DEFAULT_FROZEN_PATHS: tuple[str, ...] = (
    "contracts/**",
    "schemas/**",
    "openapi*.json",
    "openapi*.yaml",
    "proto/**",
    "*.schema.json",
    "*.sha256",
)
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
        ".gardening",
    }
)

CROSS_REPO_KEYS = frozenset({"frozen_paths", "public_export_modules", "wire_snapshot_cmd"})
RUNTIME_SNAPSHOT_KEYS = frozenset({"enabled", "command", "timeout_seconds"})
PYTHON_MODULE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
ANSI_RE = re.compile(r"\x1b\[([0-9;]*)m")
HTTP_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})

AST_BLOCK_TYPES = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.With,
    ast.AsyncWith,
    ast.Match,
)

CONTRACT_ROOT_KEYS = frozenset(
    {
        "schema_version",
        "node_id",
        "movement",
        "domain_package",
        "target_files",
        "line_slices",
        "metric_target",
        "immutable_mock_anchors",
        "cross_repo_guards",
        "dual_budget",
    }
)
RUNTIME_SNAPSHOT_SCHEMA_KEYS = frozenset({"routes", "exception_handlers", "pydantic_models"})
RUNTIME_SNAPSHOT_OPTIONAL_KEYS = frozenset({"metric_value"})

_SITECUSTOMIZE_SOURCE = """\
import atexit
import json
import os
import sys

_ROOT = os.path.realpath(os.environ.get("_KUARA_COV_ROOT", ""))
_OUT = os.environ.get("_KUARA_COV_OUT", "")
_BACKEND = os.environ.get("_KUARA_COV_BACKEND", "trace")
_TARGETS_RAW = json.loads(os.environ.get("_KUARA_COV_TARGETS", "[]"))
_TARGET_MAP = {
    os.path.realpath(os.path.join(_ROOT, rel)): rel for rel in _TARGETS_RAW
}
_HIT = {rel: set() for rel in _TARGETS_RAW}
_TOOL_ID = None


def _flush():
    if _TOOL_ID is not None and hasattr(sys, "monitoring"):
        try:
            sys.monitoring.set_events(_TOOL_ID, 0)
            sys.monitoring.free_tool_id(_TOOL_ID)
        except Exception:
            pass
    sys.settrace(None)
    if not _OUT:
        return
    payload = {rel: sorted(lines) for rel, lines in sorted(_HIT.items())}
    tmp = _OUT + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        os.replace(tmp, _OUT)
    except OSError:
        pass


atexit.register(_flush)

if _BACKEND == "monitoring" and hasattr(sys, "monitoring"):
    for _cand in (
        sys.monitoring.COVERAGE_ID,
        getattr(sys.monitoring, "OPTIMIZER_ID", 5),
        getattr(sys.monitoring, "PROFILER_ID", 2),
    ):
        try:
            sys.monitoring.use_tool_id(_cand, "kuara_cov")
            _TOOL_ID = _cand
            break
        except ValueError:
            continue
    if _TOOL_ID is not None:
        def _on_line(code, line_number):
            filename = code.co_filename
            if not filename or filename.startswith("<"):
                return sys.monitoring.DISABLE
            rel = _TARGET_MAP.get(os.path.realpath(filename))
            if rel is None:
                return sys.monitoring.DISABLE
            if isinstance(line_number, int) and line_number > 0:
                _HIT[rel].add(line_number)
            return None

        sys.monitoring.register_callback(_TOOL_ID, sys.monitoring.events.LINE, _on_line)
        sys.monitoring.set_events(_TOOL_ID, sys.monitoring.events.LINE)
else:
    def _local_trace(frame, event, arg):
        if event == "line":
            rel = _TARGET_MAP.get(os.path.realpath(frame.f_code.co_filename))
            if rel is not None and frame.f_lineno > 0:
                _HIT[rel].add(frame.f_lineno)
        return _local_trace

    def _global_trace(frame, event, arg):
        if event == "call":
            filename = frame.f_code.co_filename
            if filename and not filename.startswith("<"):
                if os.path.realpath(filename) in _TARGET_MAP:
                    return _local_trace
        return None

    sys.settrace(_global_trace)
"""


class GardeningEquivalenceError(ValueError):
    """Fail-closed error for invalid inputs, schemas, configs, paths, or Cc/Cf (exit 2)."""


@dataclass(frozen=True, slots=True)
class CrossRepoSettings:
    """Cross-repo contract shielding settings loaded from [gardening.cross_repo]."""

    frozen_paths: tuple[str, ...] = DEFAULT_FROZEN_PATHS
    public_export_modules: tuple[str, ...] = ()
    wire_snapshot_cmd: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RuntimeSnapshotSettings:
    """Opt-in offline runtime snapshot settings loaded from [gardening.runtime_snapshot]."""

    enabled: bool = False
    command: tuple[str, ...] = ()
    timeout_seconds: int = 30


@dataclass(frozen=True, slots=True)
class DualBudgetLimits:
    """Quantitative limits read from SurgicalTaskContract.json."""

    max_move_lines: int = DUAL_BUDGET_MAX_MOVE_LINES
    max_churn_lines: int = DUAL_BUDGET_MAX_CHURN_LINES
    max_effective_lines: float = DUAL_BUDGET_MAX_EFFECTIVE_LINES
    max_files: int = DUAL_BUDGET_MAX_FILES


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
    if not path or "\x00" in path:
        raise GardeningEquivalenceError("invalid relative path: empty or contains NUL")
    if _has_unsafe_unicode(path):
        raise GardeningEquivalenceError("invalid relative path: Cc/Cf Unicode char rejected")
    if path.startswith("/") or "\\" in path:
        raise GardeningEquivalenceError("invalid relative path: absolute or backslash rejected")
    if len(path) >= 2 and path[1] == ":" and path[0].isalpha():
        raise GardeningEquivalenceError("invalid relative path: drive prefix rejected")
    if any(part == ".." for part in path.split("/")):
        raise GardeningEquivalenceError("invalid relative path: path traversal rejected")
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
            raise GardeningEquivalenceError("duplicate key rejected in JSON input")
        result[key] = value
    return result


def _assert_no_unsafe_unicode(value: object) -> None:
    if isinstance(value, str):
        if _has_unsafe_unicode(value):
            raise GardeningEquivalenceError("unsafe Unicode Cc/Cf character rejected in JSON")
        return
    if isinstance(value, list):
        for item in cast(list[object], value):
            _assert_no_unsafe_unicode(item)
        return
    if isinstance(value, dict):
        for key, item in cast(dict[object, object], value).items():
            if not isinstance(key, str):
                raise GardeningEquivalenceError("non-string key rejected in JSON payload")
            _assert_no_unsafe_unicode(key)
            _assert_no_unsafe_unicode(item)


def _parse_json_strict(raw_bytes: bytes, *, max_bytes: int = MAX_JSON_BYTES) -> object:
    if len(raw_bytes) > max_bytes:
        raise GardeningEquivalenceError("JSON payload exceeds 1 MiB limit")
    try:
        text = raw_bytes.decode("utf-8")
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys_hook)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GardeningEquivalenceError("malformed UTF-8 or JSON input") from exc
    _assert_no_unsafe_unicode(data)
    return data


def _read_json_anti_toctou(path: Path, max_bytes: int = MAX_JSON_BYTES) -> object:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise GardeningEquivalenceError(
            f"cannot open JSON file safely ({type(exc).__name__})"
        ) from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise GardeningEquivalenceError("JSON input must be a regular file")
        if st.st_size > max_bytes:
            raise GardeningEquivalenceError("JSON input exceeds 1 MiB limit")
    except BaseException:
        os.close(fd)
        raise
    with os.fdopen(fd, "rb", closefd=True) as fh:
        raw_bytes = fh.read(max_bytes + 1)
    return _parse_json_strict(raw_bytes, max_bytes=max_bytes)


def _read_text_anti_toctou(path: Path, repo_resolved: Path) -> str | None:
    try:
        if not path.resolve().is_relative_to(repo_resolved):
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


def _hash_file_streaming(path: Path) -> str:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise GardeningEquivalenceError(
            f"cannot hash protected file safely ({type(exc).__name__})"
        ) from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise GardeningEquivalenceError("protected path must be a regular file")
    except BaseException:
        os.close(fd)
        raise
    digest = hashlib.sha256()
    with os.fdopen(fd, "rb", closefd=True) as fh:
        while True:
            chunk = fh.read(HASH_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_json(target: Path, payload: dict[str, object]) -> None:
    _assert_no_unsafe_unicode(payload)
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
        raise GardeningEquivalenceError(
            f"failed to write output JSON ({type(exc).__name__})"
        ) from exc
    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def _is_strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_strict_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_base_ref(base_ref: str) -> str:
    if not base_ref or base_ref.startswith("-") or "\x00" in base_ref:
        raise GardeningEquivalenceError("invalid base_ref: empty or starts with '-'")
    if _has_unsafe_unicode(base_ref):
        raise GardeningEquivalenceError("invalid base_ref: contains Cc/Cf control char")
    if any(ch.isspace() for ch in base_ref):
        raise GardeningEquivalenceError("invalid base_ref: whitespace rejected")
    return base_ref


def _parse_argv_list(raw: object, *, label: str, allow_empty: bool) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise GardeningEquivalenceError(f"invalid {label}: must be a list of strings")
    items: list[str] = []
    for entry in cast(list[object], raw):
        if not isinstance(entry, str) or not entry or _has_unsafe_unicode(entry):
            raise GardeningEquivalenceError(f"invalid {label}: entry must be non-empty safe string")
        items.append(entry)
    if not allow_empty and not items:
        raise GardeningEquivalenceError(f"invalid {label}: command list must not be empty")
    return tuple(items)


def _load_settings(
    repo_root: Path,
    config_path: Path | None,
) -> tuple[CrossRepoSettings, RuntimeSnapshotSettings]:
    if config_path is not None:
        target = config_path if config_path.is_absolute() else repo_root / config_path
        if not target.is_file():
            raise GardeningEquivalenceError("invalid config: file does not exist")
    else:
        dotdir = repo_root / DOTDIR_CONFIG_REL
        legacy = repo_root / LEGACY_CONFIG_REL
        if dotdir.is_file():
            target = dotdir
        elif legacy.is_file():
            target = legacy
        else:
            return CrossRepoSettings(), RuntimeSnapshotSettings()

    try:
        data = tomllib.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise GardeningEquivalenceError(f"invalid config: {_sanitize_error(exc)}") from exc

    gardening = data.get("gardening")
    if not isinstance(gardening, dict):
        return CrossRepoSettings(), RuntimeSnapshotSettings()
    g_map = cast(dict[str, object], gardening)

    cross_repo = CrossRepoSettings()
    cr_raw = g_map.get("cross_repo")
    if cr_raw is not None:
        if not isinstance(cr_raw, dict):
            raise GardeningEquivalenceError("invalid config: gardening.cross_repo must be table")
        cr_map = cast(dict[str, object], cr_raw)
        if set(cr_map.keys()) - CROSS_REPO_KEYS:
            raise GardeningEquivalenceError("invalid config: unknown key in gardening.cross_repo")
        frozen_paths = DEFAULT_FROZEN_PATHS
        if "frozen_paths" in cr_map:
            raw_fp = cr_map["frozen_paths"]
            if not isinstance(raw_fp, list):
                raise GardeningEquivalenceError("invalid config: frozen_paths must be list")
            fp_list: list[str] = []
            for entry in cast(list[object], raw_fp):
                if not isinstance(entry, str):
                    raise GardeningEquivalenceError("invalid config: frozen_paths must be strings")
                fp_list.append(_validate_rel_posix(entry))
            frozen_paths = tuple(fp_list)
        public_modules: tuple[str, ...] = ()
        if "public_export_modules" in cr_map:
            raw_pm = cr_map["public_export_modules"]
            if not isinstance(raw_pm, list):
                raise GardeningEquivalenceError("invalid config: public_export_modules must list")
            pm_list: list[str] = []
            for entry in cast(list[object], raw_pm):
                if not isinstance(entry, str) or PYTHON_MODULE_RE.fullmatch(entry) is None:
                    raise GardeningEquivalenceError(
                        "invalid config: bad public_export_modules item"
                    )
                pm_list.append(entry)
            public_modules = tuple(pm_list)
        wire_cmd: tuple[str, ...] = ()
        if "wire_snapshot_cmd" in cr_map:
            wire_cmd = _parse_argv_list(
                cr_map["wire_snapshot_cmd"],
                label="wire_snapshot_cmd",
                allow_empty=True,
            )
        cross_repo = CrossRepoSettings(
            frozen_paths=frozen_paths,
            public_export_modules=public_modules,
            wire_snapshot_cmd=wire_cmd,
        )

    runtime_cfg = RuntimeSnapshotSettings()
    rs_raw = g_map.get("runtime_snapshot")
    if rs_raw is not None:
        if not isinstance(rs_raw, dict):
            raise GardeningEquivalenceError(
                "invalid config: gardening.runtime_snapshot must be table"
            )
        rs_map = cast(dict[str, object], rs_raw)
        if set(rs_map.keys()) - RUNTIME_SNAPSHOT_KEYS:
            raise GardeningEquivalenceError(
                "invalid config: unknown key in gardening.runtime_snapshot"
            )
        enabled = False
        if "enabled" in rs_map:
            raw_en = rs_map["enabled"]
            if not isinstance(raw_en, bool):
                raise GardeningEquivalenceError("invalid config: enabled must be boolean")
            enabled = raw_en
        timeout_s = 30
        if "timeout_seconds" in rs_map:
            raw_to = rs_map["timeout_seconds"]
            if not _is_strict_int(raw_to) or not (1 <= cast(int, raw_to) <= 300):
                raise GardeningEquivalenceError("invalid config: timeout_seconds must be 1..300")
            timeout_s = cast(int, raw_to)
        cmd: tuple[str, ...] = ()
        if "command" in rs_map:
            cmd = _parse_argv_list(
                rs_map["command"],
                label="runtime_snapshot.command",
                allow_empty=not enabled,
            )
        if enabled and not cmd:
            raise GardeningEquivalenceError(
                "invalid config: runtime_snapshot.command required when enabled = true"
            )
        runtime_cfg = RuntimeSnapshotSettings(
            enabled=enabled,
            command=cmd,
            timeout_seconds=timeout_s,
        )

    return cross_repo, runtime_cfg


def _load_contract(path: Path) -> dict[str, object]:
    raw_obj = _read_json_anti_toctou(path)
    if not isinstance(raw_obj, dict):
        raise GardeningEquivalenceError("invalid contract: root must be a JSON object")
    raw = cast(dict[str, object], raw_obj)
    if frozenset(raw.keys()) != CONTRACT_ROOT_KEYS:
        raise GardeningEquivalenceError("invalid contract: unexpected root keys")
    if raw["schema_version"] != CONTRACT_SCHEMA_VERSION:
        raise GardeningEquivalenceError("invalid contract: unsupported schema_version")
    target_files = raw["target_files"]
    if not isinstance(target_files, list) or not target_files:
        raise GardeningEquivalenceError("invalid contract: target_files must be non-empty list")
    for entry in cast(list[object], target_files):
        if not isinstance(entry, str):
            raise GardeningEquivalenceError("invalid contract: target_files entries must be str")
        _validate_rel_posix(entry)
    line_slices = raw["line_slices"]
    if not isinstance(line_slices, list):
        raise GardeningEquivalenceError("invalid contract: line_slices must be list")
    for sl in cast(list[object], line_slices):
        if not isinstance(sl, dict):
            raise GardeningEquivalenceError("invalid contract: line_slice entry must be object")
        sl_map = cast(dict[str, object], sl)
        if not isinstance(sl_map.get("path"), str):
            raise GardeningEquivalenceError("invalid contract: line_slice path must be string")
        _validate_rel_posix(cast(str, sl_map["path"]))
        if not _is_strict_int(sl_map.get("start_line")) or not _is_strict_int(
            sl_map.get("end_line")
        ):
            raise GardeningEquivalenceError("invalid contract: line_slice lines must be int")
    metric = raw["metric_target"]
    if not isinstance(metric, dict) or not _is_strict_number(
        cast(dict[str, object], metric).get("baseline_value")
    ):
        raise GardeningEquivalenceError("invalid contract: metric_target.baseline_value invalid")
    guards = raw["cross_repo_guards"]
    if not isinstance(guards, dict):
        raise GardeningEquivalenceError("invalid contract: cross_repo_guards must be object")
    g_map = cast(dict[str, object], guards)
    for key in ("frozen_paths", "public_export_modules"):
        val = g_map.get(key)
        if not isinstance(val, list):
            raise GardeningEquivalenceError(f"invalid contract: {key} must be list")
        for item in cast(list[object], val):
            if not isinstance(item, str):
                raise GardeningEquivalenceError(f"invalid contract: {key} items must be string")
            if key == "frozen_paths":
                _validate_rel_posix(item)
            elif PYTHON_MODULE_RE.fullmatch(item) is None:
                raise GardeningEquivalenceError("invalid contract: invalid public module name")
    return raw


def _contract_budget_limits(contract: dict[str, object]) -> DualBudgetLimits:
    raw = contract.get("dual_budget")
    if not isinstance(raw, dict):
        return DualBudgetLimits()
    b_map = cast(dict[str, object], raw)
    max_move = b_map.get("max_move_lines", DUAL_BUDGET_MAX_MOVE_LINES)
    max_churn = b_map.get("max_churn_lines", DUAL_BUDGET_MAX_CHURN_LINES)
    max_eff = b_map.get("max_effective_lines", DUAL_BUDGET_MAX_EFFECTIVE_LINES)
    max_files = b_map.get("max_files", DUAL_BUDGET_MAX_FILES)
    if (
        not _is_strict_int(max_move)
        or not _is_strict_int(max_churn)
        or not _is_strict_number(max_eff)
        or not _is_strict_int(max_files)
    ):
        raise GardeningEquivalenceError("invalid contract: dual_budget fields must be numeric")
    return DualBudgetLimits(
        max_move_lines=cast(int, max_move),
        max_churn_lines=cast(int, max_churn),
        max_effective_lines=float(cast(int | float, max_eff)),
        max_files=cast(int, max_files),
    )


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    return env


def _run_git(
    repo_root: Path,
    args: Sequence[str],
    *,
    binary: bool = False,
) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
    cmd = ["git", "--no-pager", "-C", str(repo_root), *args]
    try:
        if binary:
            return subprocess.run(
                cmd,
                capture_output=True,
                shell=False,
                timeout=GIT_TIMEOUT,
                check=False,
                env=_git_env(),
            )
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            timeout=GIT_TIMEOUT,
            check=False,
            env=_git_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise GardeningEquivalenceError("git command timed out") from exc
    except OSError as exc:
        raise GardeningEquivalenceError(f"git command failed ({type(exc).__name__})") from exc


def _list_repo_files(repo_root: Path) -> list[str]:
    repo_resolved = repo_root.resolve()
    if (repo_root / ".git").exists():
        proc = cast(
            subprocess.CompletedProcess[bytes],
            _run_git(
                repo_root,
                [
                    "-c",
                    "core.quotePath=false",
                    "ls-files",
                    "-z",
                    "--cached",
                    "--others",
                    "--exclude-standard",
                ],
                binary=True,
            ),
        )
        if proc.returncode == 0:
            items: list[str] = []
            seen: set[str] = set()
            for raw_entry in proc.stdout.split(b"\x00"):
                if not raw_entry:
                    continue
                rel = raw_entry.decode("utf-8", errors="replace")
                if _has_unsafe_unicode(rel):
                    continue
                norm = _normalize_rel_posix(rel)
                if norm in seen:
                    continue
                full = repo_root / norm
                if full.is_file() and not full.is_symlink():
                    try:
                        if full.resolve().is_relative_to(repo_resolved):
                            seen.add(norm)
                            items.append(norm)
                    except OSError:
                        continue
            return sorted(items)

    collected: list[str] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_WALK_DIRS)
        base = Path(dirpath)
        for fname in sorted(filenames):
            full = base / fname
            if full.is_symlink():
                continue
            try:
                if not full.resolve().is_relative_to(repo_resolved):
                    continue
                rel = _normalize_rel_posix(full.relative_to(repo_root).as_posix())
            except (OSError, ValueError):
                continue
            if not _has_unsafe_unicode(rel):
                collected.append(rel)
    return sorted(set(collected))


def _build_manifest(repo_root: Path, patterns: Sequence[str]) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for rel in _list_repo_files(repo_root):
        if _matches_any_glob(rel, patterns):
            manifest[rel] = _hash_file_streaming(repo_root / rel)
    return dict(sorted(manifest.items()))


def _diff_manifests(before: dict[str, str], after: dict[str, str]) -> list[str]:
    changed: set[str] = set()
    all_keys = set(before.keys()) | set(after.keys())
    for key in all_keys:
        if before.get(key) != after.get(key):
            changed.add(key)
    return sorted(changed)


def _select_coverage_backend(
    requested: str,
    *,
    version_info: tuple[int, ...] | None = None,
    has_monitoring: bool | None = None,
) -> str:
    ver: tuple[int, ...] = (
        (sys.version_info.major, sys.version_info.minor, sys.version_info.micro)
        if version_info is None
        else version_info
    )
    monitoring_ok = hasattr(sys, "monitoring") if has_monitoring is None else has_monitoring
    if requested == "auto":
        return "monitoring" if (ver >= (3, 12) and monitoring_ok) else "trace"
    if requested == "monitoring":
        if ver < (3, 12) or not monitoring_ok:
            raise GardeningEquivalenceError(
                "coverage backend 'monitoring' requires Python >= 3.12 with sys.monitoring"
            )
        return "monitoring"
    if requested == "trace":
        return "trace"
    raise GardeningEquivalenceError("invalid coverage backend: expected auto|monitoring|trace")


def _is_docstring_expr(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def _is_type_checking_if(node: ast.If) -> bool:
    test = node.test
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


def _collect_executable_lines(source: str, start_line: int, end_line: int) -> set[int]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise GardeningEquivalenceError(
            f"syntax error in target file ({_sanitize_error(exc)})"
        ) from exc

    doc_lines: set[int] = set()
    skip_lines: set[int] = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and _is_docstring_expr(body[0]):
                doc_node = body[0]
                end = doc_node.end_lineno if doc_node.end_lineno is not None else doc_node.lineno
                doc_lines.update(range(doc_node.lineno, end + 1))
        if isinstance(node, ast.If) and _is_type_checking_if(node):
            for child in node.body:
                for sub in ast.walk(child):
                    lineno = getattr(sub, "lineno", None)
                    if isinstance(lineno, int):
                        skip_lines.add(lineno)

    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and not isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
        ):
            lineno = node.lineno
            if (
                start_line <= lineno <= end_line
                and lineno not in doc_lines
                and lineno not in skip_lines
            ):
                lines.add(lineno)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            lineno = node.lineno
            if start_line <= lineno <= end_line and lineno not in skip_lines:
                lines.add(lineno)
    return lines


def _measure_coverage(
    repo_root: Path,
    contract: dict[str, object],
    *,
    requested_backend: str,
    test_cmd: Sequence[str],
    timeout_seconds: int,
) -> tuple[bool, dict[str, object]]:
    backend = _select_coverage_backend(requested_backend)
    repo_resolved = repo_root.resolve()
    target_lines: dict[str, set[int]] = {}
    for sl_obj in cast(list[dict[str, object]], contract["line_slices"]):
        rel = _validate_rel_posix(cast(str, sl_obj["path"]))
        start = cast(int, sl_obj["start_line"])
        end = cast(int, sl_obj["end_line"])
        src = _read_text_anti_toctou(repo_root / rel, repo_resolved)
        if src is None:
            raise GardeningEquivalenceError(f"cannot read target slice file: {rel}")
        target_lines.setdefault(rel, set()).update(_collect_executable_lines(src, start, end))

    total_lines = sum(len(s) for s in target_lines.values())
    if total_lines == 0:
        return True, {
            "backend": backend,
            "executed_lines": 0,
            "total_lines": 0,
            "coverage_pct": 100.0,
            "temp_dir_cleaned": True,
        }

    with tempfile.TemporaryDirectory(prefix="kuara_cov_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        site_file = tmp_path / "sitecustomize.py"
        cov_out = tmp_path / "coverage_hits.json"
        site_file.write_text(_SITECUSTOMIZE_SOURCE, encoding="utf-8")

        env = dict(os.environ)
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{tmp_dir}{os.pathsep}{existing_pp}" if existing_pp else tmp_dir
        env["_KUARA_COV_ROOT"] = str(repo_resolved)
        env["_KUARA_COV_OUT"] = str(cov_out)
        env["_KUARA_COV_BACKEND"] = backend
        env["_KUARA_COV_TARGETS"] = json.dumps(sorted(target_lines.keys()))

        try:
            proc = subprocess.run(
                list(test_cmd),
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                timeout=timeout_seconds,
                check=False,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            raise GardeningEquivalenceError("coverage test command timed out") from exc
        except OSError as exc:
            raise GardeningEquivalenceError(
                f"coverage test command failed ({type(exc).__name__})"
            ) from exc

        if proc.returncode != 0:
            return False, {
                "status": "FAIL",
                "code": EXIT_CHECK_FAILED,
                "reason": "BASELINE_TESTS_FAILED",
                "allow_self_heal": False,
                "backend": backend,
                "test_returncode": proc.returncode,
            }

        hit_data: dict[str, set[int]] = {}
        if cov_out.is_file():
            raw_hits = _read_json_anti_toctou(cov_out)
            if isinstance(raw_hits, dict):
                for rel_key, line_list in cast(dict[object, object], raw_hits).items():
                    if isinstance(rel_key, str) and isinstance(line_list, list):
                        hit_data[rel_key] = {
                            cast(int, item)
                            for item in cast(list[object], line_list)
                            if _is_strict_int(item)
                        }

    executed_lines = 0
    for rel, expected in target_lines.items():
        executed_lines += len(expected & hit_data.get(rel, set()))

    coverage_pct = round((executed_lines / total_lines) * 100.0, 2)
    summary: dict[str, object] = {
        "backend": backend,
        "executed_lines": executed_lines,
        "total_lines": total_lines,
        "coverage_pct": coverage_pct,
        "temp_dir_cleaned": True,
    }
    if coverage_pct < MIN_COVERAGE_PCT:
        return False, {
            "status": "FAIL",
            "code": EXIT_CHECK_FAILED,
            "reason": "COVERAGE_BELOW_THRESHOLD",
            "allow_self_heal": False,
            **summary,
        }
    return True, summary


def _extract_canonical_schema_node(node: object) -> object:
    if isinstance(node, list):
        return [_extract_canonical_schema_node(item) for item in cast(list[object], node)]
    if not isinstance(node, dict):
        return node
    src = cast(dict[str, object], node)
    out: dict[str, object] = {}
    for key in sorted(src.keys()):
        if key in {"description", "summary", "title", "example", "examples", "x-comment"}:
            continue
        val = src[key]
        if key == "required" and isinstance(val, list):
            out[key] = sorted(str(item) for item in cast(list[object], val))
        elif key == "enum" and isinstance(val, list):
            out[key] = [_extract_canonical_schema_node(item) for item in cast(list[object], val)]
        else:
            out[key] = _extract_canonical_schema_node(val)
    return out


def _project_contract_document(doc: object) -> object:
    if not isinstance(doc, dict):
        return doc
    src = cast(dict[str, object], doc)
    projected: dict[str, object] = {}

    if "paths" in src and isinstance(src["paths"], dict):
        paths_out: dict[str, object] = {}
        for path_key in sorted(cast(dict[str, object], src["paths"]).keys()):
            path_item = cast(dict[str, object], src["paths"])[path_key]
            if not isinstance(path_item, dict):
                paths_out[path_key] = _extract_canonical_schema_node(path_item)
                continue
            item_map = cast(dict[str, object], path_item)
            methods_out: dict[str, object] = {}
            for method_key in sorted(item_map.keys()):
                if method_key.lower() in HTTP_METHODS:
                    op_raw = item_map[method_key]
                    if isinstance(op_raw, dict):
                        op_map = cast(dict[str, object], op_raw)
                        op_out: dict[str, object] = {}
                        for field in ("operationId", "parameters", "requestBody", "responses"):
                            if field in op_map:
                                op_out[field] = _extract_canonical_schema_node(op_map[field])
                        methods_out[method_key.lower()] = op_out
                    else:
                        methods_out[method_key.lower()] = _extract_canonical_schema_node(op_raw)
                elif method_key in {"parameters", "$ref"}:
                    methods_out[method_key] = _extract_canonical_schema_node(item_map[method_key])
            paths_out[path_key] = methods_out
        projected["paths"] = paths_out

    if "components" in src and isinstance(src["components"], dict):
        comp_map = cast(dict[str, object], src["components"])
        comp_out: dict[str, object] = {}
        for section in ("schemas", "parameters", "responses", "headers"):
            if section in comp_map:
                comp_out[section] = _extract_canonical_schema_node(comp_map[section])
        if comp_out:
            projected["components"] = comp_out

    for key in ("$defs", "definitions", "methods", "operationId", "required", "enum", "properties"):
        if key in src:
            if key == "required" and isinstance(src[key], list):
                projected[key] = sorted(str(item) for item in cast(list[object], src[key]))
            else:
                projected[key] = _extract_canonical_schema_node(src[key])

    if not projected:
        return _extract_canonical_schema_node(src)
    return projected


def _canonical_json_digest(doc: object) -> str:
    projected = _project_contract_document(doc)
    canonical = json.dumps(projected, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _run_wire_snapshot_cmd(repo_root: Path, cmd: Sequence[str]) -> object:
    try:
        proc = subprocess.run(
            list(cmd),
            cwd=str(repo_root),
            capture_output=True,
            shell=False,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GardeningEquivalenceError("wire_snapshot_cmd timed out") from exc
    except OSError as exc:
        raise GardeningEquivalenceError(f"wire_snapshot_cmd failed ({type(exc).__name__})") from exc
    if proc.returncode != 0:
        raise GardeningEquivalenceError(f"wire_snapshot_cmd exited with {proc.returncode}")
    return _parse_json_strict(proc.stdout, max_bytes=MAX_JSON_BYTES)


def _capture_contract_snapshots(
    repo_root: Path,
    frozen_patterns: Sequence[str],
    wire_cmd: Sequence[str],
) -> dict[str, str]:
    snapshots: dict[str, str] = {}
    for rel in _list_repo_files(repo_root):
        if rel.endswith(".json") and _matches_any_glob(rel, frozen_patterns):
            doc = _read_json_anti_toctou(repo_root / rel)
            snapshots[f"file:{rel}"] = _canonical_json_digest(doc)
    if wire_cmd:
        wire_doc = _run_wire_snapshot_cmd(repo_root, wire_cmd)
        snapshots["wire:stdout"] = _canonical_json_digest(wire_doc)
    return dict(sorted(snapshots.items()))


def _resolve_module_file(repo_root: Path, module_name: str) -> tuple[str, Path] | None:
    rel_parts = module_name.split(".")
    candidates = [
        Path(*rel_parts).with_suffix(".py"),
        Path(*rel_parts) / "__init__.py",
        Path("src", *rel_parts).with_suffix(".py"),
        Path("src", *rel_parts) / "__init__.py",
    ]
    for cand in candidates:
        full = repo_root / cand
        if full.is_file() and not full.is_symlink():
            return _normalize_rel_posix(cand.as_posix()), full
    return None


def _module_name_from_rel(rel_path: str) -> str:
    stripped = rel_path.removeprefix("src/") if rel_path.startswith("src/") else rel_path
    without_ext = stripped.removesuffix(".py")
    parts = without_ext.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _annotation_str(node: ast.expr | None) -> str | None:
    if node is None:
        return None
    return ast.unparse(node)


def _extract_func_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, object]:
    args = node.args
    positional = list(args.posonlyargs) + list(args.args)
    defaults_offset = len(positional) - len(args.defaults)
    posonly_out: list[list[object]] = []
    for idx, arg in enumerate(args.posonlyargs):
        posonly_out.append([arg.arg, idx >= defaults_offset, _annotation_str(arg.annotation)])
    args_out: list[list[object]] = []
    base = len(args.posonlyargs)
    for idx, arg in enumerate(args.args):
        args_out.append([arg.arg, (base + idx) >= defaults_offset, _annotation_str(arg.annotation)])
    kwonly_out: list[list[object]] = []
    for idx, arg in enumerate(args.kwonlyargs):
        kwonly_out.append(
            [arg.arg, args.kw_defaults[idx] is not None, _annotation_str(arg.annotation)]
        )
    vararg_out = [args.vararg.arg, _annotation_str(args.vararg.annotation)] if args.vararg else None
    kwarg_out = [args.kwarg.arg, _annotation_str(args.kwarg.annotation)] if args.kwarg else None
    return {
        "async": isinstance(node, ast.AsyncFunctionDef),
        "posonlyargs": posonly_out,
        "args": args_out,
        "vararg": vararg_out,
        "kwonlyargs": kwonly_out,
        "kwarg": kwarg_out,
        "returns": _annotation_str(node.returns),
    }


def _extract_class_signature(node: ast.ClassDef) -> dict[str, object]:
    for stmt in node.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name == "__init__":
            return {"init": _extract_func_signature(stmt)}
    return {"init": None}


def _extract_literal_all(tree: ast.Module) -> list[str] | None:
    explicit: list[str] | None = None
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            targets = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
            if "__all__" in targets and isinstance(stmt.value, (ast.List, ast.Tuple)):
                names: list[str] = []
                valid = True
                for elt in stmt.value.elts:
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                        names.append(elt.value)
                    else:
                        valid = False
                        break
                if valid:
                    explicit = names
        elif (
            isinstance(stmt, ast.AugAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "__all__"
            and isinstance(stmt.op, ast.Add)
            and isinstance(stmt.value, (ast.List, ast.Tuple))
            and explicit is not None
        ):
            for elt in stmt.value.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    explicit.append(elt.value)
    return explicit


def _resolve_import_from_module(
    current_rel: str,
    node: ast.ImportFrom,
) -> str | None:
    if node.level == 0:
        return node.module
    cur_mod = _module_name_from_rel(current_rel)
    is_pkg = current_rel.endswith("/__init__.py") or current_rel == "__init__.py"
    parts = cur_mod.split(".") if cur_mod else []
    up = node.level - (1 if is_pkg else 0)
    if up > len(parts):
        return None
    base_parts = parts[: len(parts) - up]
    if node.module:
        base_parts.extend(node.module.split("."))
    return ".".join(base_parts) if base_parts else None


def _parse_module_symbols(
    repo_root: Path,
    rel_path: str,
    symbol_name: str,
    *,
    visited: set[tuple[str, str]],
) -> dict[str, object]:
    key = (rel_path, symbol_name)
    if key in visited:
        return {"kind": "unknown", "signature": None}
    visited.add(key)

    src = _read_text_anti_toctou(repo_root / rel_path, repo_root.resolve())
    if src is None:
        return {"kind": "unknown", "signature": None}
    try:
        tree = ast.parse(src, filename=rel_path)
    except SyntaxError:
        return {"kind": "unknown", "signature": None}

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name == symbol_name:
            return {"kind": "function", "signature": _extract_func_signature(stmt)}
        if isinstance(stmt, ast.ClassDef) and stmt.name == symbol_name:
            return {"kind": "class", "signature": _extract_class_signature(stmt)}
        if isinstance(stmt, ast.ImportFrom):
            for alias in stmt.names:
                bound = alias.asname if alias.asname is not None else alias.name
                if bound == symbol_name and alias.name != "*":
                    target_mod = _resolve_import_from_module(rel_path, stmt)
                    if target_mod:
                        resolved = _resolve_module_file(repo_root, target_mod)
                        if resolved is not None:
                            return _parse_module_symbols(
                                repo_root,
                                resolved[0],
                                alias.name,
                                visited=visited,
                            )
                        # Support `from pkg import submod`
                        sub_resolved = _resolve_module_file(repo_root, f"{target_mod}.{alias.name}")
                        if sub_resolved is not None:
                            return {"kind": "module", "signature": None}
                    return {"kind": "reexport", "signature": None}
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                bound = alias.asname if alias.asname is not None else alias.name.split(".")[0]
                if bound == symbol_name:
                    return {"kind": "module", "signature": None}
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == symbol_name:
                    return {"kind": "value", "signature": None}
        if (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == symbol_name
        ):
            return {"kind": "value", "signature": None}

    return {"kind": "value", "signature": None}


def _collect_public_exports_for_file(
    repo_root: Path, rel_path: str
) -> dict[str, dict[str, object]]:
    src = _read_text_anti_toctou(repo_root / rel_path, repo_root.resolve())
    if src is None:
        return {}
    try:
        tree = ast.parse(src, filename=rel_path)
    except SyntaxError as exc:
        raise GardeningEquivalenceError(
            f"syntax error in public module {rel_path} ({_sanitize_error(exc)})"
        ) from exc

    explicit_all = _extract_literal_all(tree)
    if explicit_all is not None:
        public_names = sorted(set(explicit_all))
    else:
        names: set[str] = set()
        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not stmt.name.startswith("_"):
                    names.add(stmt.name)
            elif isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name) and not target.id.startswith("_"):
                        names.add(target.id)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                if not stmt.target.id.startswith("_"):
                    names.add(stmt.target.id)
            elif isinstance(stmt, ast.ImportFrom):
                for alias in stmt.names:
                    bound = alias.asname if alias.asname is not None else alias.name
                    if bound != "*" and not bound.startswith("_"):
                        names.add(bound)
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    bound = alias.asname if alias.asname is not None else alias.name.split(".")[0]
                    if not bound.startswith("_"):
                        names.add(bound)
        public_names = sorted(names)

    exports: dict[str, dict[str, object]] = {}
    for sym in public_names:
        exports[sym] = _parse_module_symbols(repo_root, rel_path, sym, visited=set())
    return exports


def _collect_public_surface(
    repo_root: Path,
    public_modules: Sequence[str],
    target_files: Sequence[str],
) -> dict[str, dict[str, dict[str, object]]]:
    rel_paths: set[str] = set()
    for mod in public_modules:
        resolved = _resolve_module_file(repo_root, mod)
        if resolved is not None:
            rel_paths.add(resolved[0])
    for rel in target_files:
        cur = (repo_root / rel).parent
        repo_resolved = repo_root.resolve()
        while True:
            try:
                if not cur.resolve().is_relative_to(repo_resolved):
                    break
            except OSError:
                break
            init_file = cur / "__init__.py"
            if init_file.is_file() and not init_file.is_symlink():
                rel_paths.add(_normalize_rel_posix(init_file.relative_to(repo_root).as_posix()))
            if cur.resolve() == repo_resolved:
                break
            cur = cur.parent

    surface: dict[str, dict[str, dict[str, object]]] = {}
    for rel in sorted(rel_paths):
        surface[rel] = _collect_public_exports_for_file(repo_root, rel)
    return surface


def _diff_public_surfaces(
    before: dict[str, dict[str, dict[str, object]]],
    after: dict[str, dict[str, dict[str, object]]],
) -> list[str]:
    breaks: list[str] = []
    for rel, before_syms in sorted(before.items()):
        after_syms = after.get(rel)
        if after_syms is None:
            breaks.append(f"{rel}:module_removed")
            continue
        for sym, before_info in sorted(before_syms.items()):
            after_info = after_syms.get(sym)
            if after_info is None:
                breaks.append(f"{rel}:{sym}:symbol_removed")
                continue
            if before_info.get("kind") in {"function", "class"} and (
                after_info.get("kind") != before_info.get("kind")
                or after_info.get("signature") != before_info.get("signature")
            ):
                breaks.append(f"{rel}:{sym}:signature_changed")
    return breaks


def _capture_runtime_snapshot(
    repo_root: Path,
    settings: RuntimeSnapshotSettings,
) -> dict[str, object]:
    try:
        proc = subprocess.run(
            list(settings.command),
            cwd=str(repo_root),
            capture_output=True,
            shell=False,
            timeout=settings.timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GardeningEquivalenceError("runtime_snapshot command timed out") from exc
    except OSError as exc:
        raise GardeningEquivalenceError(
            f"runtime_snapshot command failed ({type(exc).__name__})"
        ) from exc
    if proc.returncode != 0:
        raise GardeningEquivalenceError(f"runtime_snapshot command exited with {proc.returncode}")

    raw_obj = _parse_json_strict(proc.stdout, max_bytes=MAX_JSON_BYTES)
    if not isinstance(raw_obj, dict):
        raise GardeningEquivalenceError("runtime_snapshot output must be a JSON object")
    raw = cast(dict[str, object], raw_obj)
    keys = frozenset(raw.keys())
    if not RUNTIME_SNAPSHOT_SCHEMA_KEYS.issubset(keys):
        raise GardeningEquivalenceError("runtime_snapshot missing required keys")
    if keys - RUNTIME_SNAPSHOT_SCHEMA_KEYS - RUNTIME_SNAPSHOT_OPTIONAL_KEYS:
        raise GardeningEquivalenceError("runtime_snapshot contains unexpected keys")

    routes_raw = raw["routes"]
    if not isinstance(routes_raw, list):
        raise GardeningEquivalenceError("runtime_snapshot.routes must be list")
    norm_routes: list[list[object]] = []
    for entry in cast(list[object], routes_raw):
        if not isinstance(entry, list) or len(cast(list[object], entry)) != 2:
            raise GardeningEquivalenceError("runtime_snapshot route entry must be [path, methods]")
        r_path, r_methods = cast(list[object], entry)
        if not isinstance(r_path, str) or not isinstance(r_methods, list):
            raise GardeningEquivalenceError("runtime_snapshot route entry types invalid")
        methods = sorted(str(m) for m in cast(list[object], r_methods))
        norm_routes.append([r_path, methods])

    handlers_raw = raw["exception_handlers"]
    if not isinstance(handlers_raw, list):
        raise GardeningEquivalenceError("runtime_snapshot.exception_handlers must be list")
    norm_handlers = sorted(set(str(h) for h in cast(list[object], handlers_raw)))

    models_raw = raw["pydantic_models"]
    if not isinstance(models_raw, dict):
        raise GardeningEquivalenceError("runtime_snapshot.pydantic_models must be object")
    norm_models: dict[str, bool] = {}
    for m_name, m_complete in cast(dict[object, object], models_raw).items():
        if not isinstance(m_name, str) or not isinstance(m_complete, bool):
            raise GardeningEquivalenceError("runtime_snapshot.pydantic_models must map str->bool")
        norm_models[m_name] = m_complete

    result: dict[str, object] = {
        "routes": norm_routes,
        "exception_handlers": norm_handlers,
        "pydantic_models": dict(sorted(norm_models.items())),
    }
    if "metric_value" in raw:
        if not _is_strict_number(raw["metric_value"]):
            raise GardeningEquivalenceError("runtime_snapshot.metric_value must be numeric")
        result["metric_value"] = float(cast(int | float, raw["metric_value"]))
    return result


def _load_baseline(path: Path) -> dict[str, object]:
    raw_obj = _read_json_anti_toctou(path)
    if not isinstance(raw_obj, dict):
        raise GardeningEquivalenceError("invalid baseline: root must be JSON object")
    raw = cast(dict[str, object], raw_obj)
    if raw.get("schema_version") != BASELINE_SCHEMA_VERSION:
        raise GardeningEquivalenceError("invalid baseline: unsupported schema_version")
    for key in ("test_config_manifest", "frozen_manifest", "contract_snapshots", "public_surface"):
        if not isinstance(raw.get(key), dict):
            raise GardeningEquivalenceError(f"invalid baseline: {key} must be object")
    return raw


def _check_manifests(
    repo_root: Path,
    baseline: dict[str, object],
    current_frozen_patterns: Sequence[str],
) -> dict[str, object] | None:
    before_tests = cast(dict[str, str], baseline["test_config_manifest"])
    after_tests = _build_manifest(repo_root, TEST_AND_CONFIG_PATTERNS)
    test_diff = _diff_manifests(before_tests, after_tests)
    if test_diff:
        return {
            "status": "FAIL",
            "code": EXIT_TEST_TAMPERING,
            "reason": "EXIT_TEST_TAMPERING",
            "allow_self_heal": False,
            "changed_paths": test_diff,
        }

    stored_frozen = baseline.get("frozen_path_patterns")
    pattern_pool: list[str] = list(current_frozen_patterns)
    if isinstance(stored_frozen, list):
        for pat in cast(list[object], stored_frozen):
            if isinstance(pat, str) and pat not in pattern_pool:
                pattern_pool.append(pat)

    before_frozen = cast(dict[str, str], baseline["frozen_manifest"])
    after_frozen = _build_manifest(repo_root, pattern_pool)
    frozen_diff = _diff_manifests(before_frozen, after_frozen)
    if frozen_diff:
        return {
            "status": "FAIL",
            "code": EXIT_CONTRACT_DRIFT,
            "reason": "EXIT_CONTRACT_DRIFT",
            "allow_self_heal": False,
            "changed_paths": frozen_diff,
        }
    return None


def _extract_ast_proof_pools(source: str) -> tuple[set[str], Counter[str]]:
    """Return normalized AST block dumps and stripped non-empty line multiset."""
    line_pool: Counter[str] = Counter()
    for raw_line in source.splitlines():
        stripped = raw_line.strip()
        if stripped:
            line_pool[stripped] += 1

    block_dumps: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return block_dumps, line_pool

    for node in ast.walk(tree):
        if isinstance(node, AST_BLOCK_TYPES):
            block_dumps.add(ast.dump(node, include_attributes=False))
    return block_dumps, line_pool


def _collect_ast_line_membership(source: str, base_blocks: set[str]) -> set[str]:
    """Return stripped lines belonging to AST blocks identical to base_blocks."""
    proven_lines: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return proven_lines
    src_lines = source.splitlines()
    for node in ast.walk(tree):
        if isinstance(node, AST_BLOCK_TYPES):
            dumped = ast.dump(node, include_attributes=False)
            if dumped in base_blocks:
                start = getattr(node, "lineno", 1)
                end = getattr(node, "end_lineno", start)
                for lineno in range(max(1, start), min(len(src_lines), end) + 1):
                    stripped = src_lines[lineno - 1].strip()
                    if stripped:
                        proven_lines.add(stripped)
    return proven_lines


def _classify_ansi_line_color(raw_line: str) -> tuple[str | None, str]:
    match = ANSI_RE.match(raw_line)
    color: str | None = None
    if match is not None:
        codes = {part for part in match.group(1).split(";") if part}
        if codes & {"36", "96"}:
            color = "cyan"
        elif codes & {"35", "95"}:
            color = "magenta"
        elif codes & {"32", "92"}:
            color = "green"
        elif codes & {"31", "91"}:
            color = "red"
    plain = ANSI_RE.sub("", raw_line)
    return color, plain


def _git_show_file(repo_root: Path, base_ref: str, rel_path: str) -> str | None:
    proc = cast(
        subprocess.CompletedProcess[str],
        _run_git(repo_root, ["show", f"{base_ref}:{rel_path}"]),
    )
    if proc.returncode != 0:
        return None
    return proc.stdout


def _check_dual_budget(
    repo_root: Path,
    contract: dict[str, object],
    *,
    base_ref: str,
) -> tuple[int, dict[str, object]]:
    limits = _contract_budget_limits(contract)

    names_proc = cast(
        subprocess.CompletedProcess[bytes],
        _run_git(
            repo_root,
            ["-c", "core.quotePath=false", "diff", "--name-only", "-z", base_ref],
            binary=True,
        ),
    )
    if names_proc.returncode != 0:
        raise GardeningEquivalenceError("git diff --name-only failed for provided base_ref")

    touched_set: set[str] = set()
    for raw_entry in names_proc.stdout.split(b"\x00"):
        if not raw_entry:
            continue
        rel = _normalize_rel_posix(raw_entry.decode("utf-8", errors="replace"))
        if not rel.startswith(".gardening/"):
            touched_set.add(rel)

    untracked_proc = cast(
        subprocess.CompletedProcess[bytes],
        _run_git(
            repo_root,
            ["-c", "core.quotePath=false", "ls-files", "--others", "--exclude-standard", "-z"],
            binary=True,
        ),
    )
    untracked_files: set[str] = set()
    if untracked_proc.returncode == 0:
        for raw_entry in untracked_proc.stdout.split(b"\x00"):
            if not raw_entry:
                continue
            rel = _normalize_rel_posix(raw_entry.decode("utf-8", errors="replace"))
            if not rel.startswith(".gardening/"):
                untracked_files.add(rel)
                touched_set.add(rel)

    touched_files = sorted(touched_set)
    diff_proc = cast(
        subprocess.CompletedProcess[str],
        _run_git(
            repo_root,
            [
                "-c",
                "core.quotePath=false",
                "-c",
                "color.diff.old=red",
                "-c",
                "color.diff.new=green",
                "-c",
                "color.diff.oldMoved=magenta",
                "-c",
                "color.diff.newMoved=cyan",
                "-c",
                "color.diff.oldMovedAlternative=magenta",
                "-c",
                "color.diff.newMovedAlternative=cyan",
                "diff",
                "--color=always",
                "--color-moved=blocks",
                "--color-moved-ws=allow-indentation-change",
                base_ref,
            ],
        ),
    )
    if diff_proc.returncode != 0:
        raise GardeningEquivalenceError("git diff --color-moved failed for provided base_ref")

    # Build normalized AST proof pool from base versions of all touched Python files.
    base_blocks: set[str] = set()
    repo_resolved = repo_root.resolve()
    proven_new_lines_by_file: dict[str, set[str]] = {}
    for rel in touched_files:
        if rel.endswith(".py"):
            base_src = _git_show_file(repo_root, base_ref, rel)
            if base_src is not None:
                blocks, _ = _extract_ast_proof_pools(base_src)
                base_blocks.update(blocks)
    for rel in touched_files:
        if rel.endswith(".py"):
            cur_src = _read_text_anti_toctou(repo_root / rel, repo_resolved)
            if cur_src is not None:
                proven_new_lines_by_file[rel] = _collect_ast_line_membership(cur_src, base_blocks)

    old_moved_lines: Counter[str] = Counter()
    new_moved_candidates: list[tuple[str, str]] = []
    l_churn = 0
    current_file = ""
    in_hunk = False

    for raw_line in diff_proc.stdout.splitlines():
        color, plain = _classify_ansi_line_color(raw_line)
        if plain.startswith("diff --git "):
            in_hunk = False
            continue
        if plain.startswith("+++ "):
            target = plain[4:].strip()
            current_file = (
                "" if target == "/dev/null" else _normalize_rel_posix(target.removeprefix("b/"))
            )
            continue
        if plain.startswith("--- "):
            continue
        if plain.startswith("@@ "):
            in_hunk = True
            continue
        if not in_hunk or not plain:
            continue
        prefix = plain[0]
        if prefix not in {"+", "-"}:
            continue
        body = plain[1:]
        stripped = body.strip()
        if prefix == "-":
            if color == "magenta":
                if stripped:
                    old_moved_lines[stripped] += 1
            else:
                l_churn += 1
        else:  # '+'
            if color == "cyan":
                new_moved_candidates.append((current_file, stripped))
            else:
                l_churn += 1

    l_move = 0
    for file_rel, stripped in new_moved_candidates:
        if not stripped:
            l_move += 1
            continue
        if old_moved_lines[stripped] > 0:
            if file_rel.endswith(".py"):
                ast_proven = stripped in proven_new_lines_by_file.get(file_rel, set())
                if ast_proven:
                    old_moved_lines[stripped] -= 1
                    l_move += 1
                else:
                    l_churn += 1
            else:
                old_moved_lines[stripped] -= 1
                l_move += 1
        else:
            l_churn += 1

    # Count untracked files not shown in git diff.
    for rel in sorted(untracked_files):
        full = repo_root / rel
        if not full.is_file() or full.is_symlink():
            continue
        text = _read_text_anti_toctou(full, repo_resolved)
        if text is None:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if rel.endswith(".py") and stripped in proven_new_lines_by_file.get(rel, set()):
                l_move += 1
            else:
                l_churn += 1

    l_eff = round(l_churn + 0.10 * l_move, 4)
    files_touched = len(touched_files)

    violations: list[str] = []
    if l_move > limits.max_move_lines:
        violations.append("MAX_MOVE_LINES_EXCEEDED")
    if l_churn > limits.max_churn_lines:
        violations.append("MAX_CHURN_LINES_EXCEEDED")
    if l_eff > limits.max_effective_lines:
        violations.append("MAX_EFFECTIVE_LINES_EXCEEDED")
    if files_touched > limits.max_files:
        violations.append("MAX_FILES_EXCEEDED")

    payload: dict[str, object] = {
        "status": "PASS" if not violations else "FAIL",
        "code": EXIT_OK if not violations else EXIT_CHECK_FAILED,
        "reason": "OK" if not violations else "DUAL_BUDGET_EXCEEDED",
        "allow_self_heal": bool(violations),
        "l_move": l_move,
        "l_churn": l_churn,
        "l_eff": l_eff,
        "files_touched": files_touched,
        "touched_files": touched_files,
        "violations": violations,
    }
    return (EXIT_OK if not violations else EXIT_CHECK_FAILED), payload


def _cmd_baseline(args: argparse.Namespace) -> tuple[int, dict[str, object]]:
    repo_root = Path(args.repo_root) if args.repo_root is not None else _resolve_repo_root()
    if not repo_root.is_dir():
        raise GardeningEquivalenceError("invalid repo root: directory does not exist")
    config_path = Path(args.config_path) if args.config_path is not None else None
    cross_repo, runtime_cfg = _load_settings(repo_root, config_path)
    contract = _load_contract(Path(args.contract))

    guards = cast(dict[str, object], contract["cross_repo_guards"])
    merged_frozen = list(cross_repo.frozen_paths)
    for pat in cast(list[str], guards["frozen_paths"]):
        if pat not in merged_frozen:
            merged_frozen.append(pat)
    merged_public = list(cross_repo.public_export_modules)
    for mod in cast(list[str], guards["public_export_modules"]):
        if mod not in merged_public:
            merged_public.append(mod)

    coverage_info: dict[str, object] | None = None
    if not args.skip_coverage:
        test_cmd: Sequence[str] = (sys.executable, "-m", "pytest", "-q")
        if args.test_cmd is not None:
            parsed_cmd = _parse_json_strict(cast(str, args.test_cmd).encode("utf-8"))
            test_cmd = _parse_argv_list(parsed_cmd, label="test_cmd", allow_empty=False)
        cov_timeout = int(cast(str, args.coverage_timeout))
        if not (1 <= cov_timeout <= 600):
            raise GardeningEquivalenceError("invalid coverage_timeout: must be 1..600")
        ok, cov_payload = _measure_coverage(
            repo_root,
            contract,
            requested_backend=cast(str, args.coverage_backend),
            test_cmd=test_cmd,
            timeout_seconds=cov_timeout,
        )
        if not ok:
            return EXIT_CHECK_FAILED, cov_payload
        coverage_info = cov_payload

    test_manifest = _build_manifest(repo_root, TEST_AND_CONFIG_PATTERNS)
    frozen_manifest = _build_manifest(repo_root, merged_frozen)
    contract_snaps = _capture_contract_snapshots(
        repo_root,
        merged_frozen,
        cross_repo.wire_snapshot_cmd,
    )
    public_surface = _collect_public_surface(
        repo_root,
        merged_public,
        cast(list[str], contract["target_files"]),
    )
    runtime_snap: dict[str, object] | None = None
    if runtime_cfg.enabled:
        runtime_snap = _capture_runtime_snapshot(repo_root, runtime_cfg)

    baseline_payload: dict[str, object] = {
        "schema_version": BASELINE_SCHEMA_VERSION,
        "node_id": contract["node_id"],
        "frozen_path_patterns": sorted(merged_frozen),
        "public_export_modules": sorted(merged_public),
        "test_config_manifest": test_manifest,
        "frozen_manifest": frozen_manifest,
        "contract_snapshots": contract_snaps,
        "public_surface": public_surface,
        "coverage": coverage_info,
        "runtime_snapshot": runtime_snap,
    }
    _atomic_write_json(Path(args.baseline_out), baseline_payload)
    return EXIT_OK, {
        "status": "PASS",
        "code": EXIT_OK,
        "reason": "BASELINE_RECORDED",
        "test_files": len(test_manifest),
        "frozen_files": len(frozen_manifest),
        "coverage": coverage_info,
    }


def _cmd_check_budget(args: argparse.Namespace) -> tuple[int, dict[str, object]]:
    repo_root = Path(args.repo_root) if args.repo_root is not None else _resolve_repo_root()
    if not repo_root.is_dir():
        raise GardeningEquivalenceError("invalid repo root: directory does not exist")
    base_ref = _validate_base_ref(cast(str, args.base_ref))
    config_path = Path(args.config_path) if args.config_path is not None else None
    cross_repo, _ = _load_settings(repo_root, config_path)
    contract = _load_contract(Path(args.contract))
    baseline = _load_baseline(Path(args.baseline))

    manifest_fail = _check_manifests(repo_root, baseline, cross_repo.frozen_paths)
    if manifest_fail is not None:
        return cast(int, manifest_fail["code"]), manifest_fail

    return _check_dual_budget(repo_root, contract, base_ref=base_ref)


def _cmd_verify(args: argparse.Namespace) -> tuple[int, dict[str, object]]:
    repo_root = Path(args.repo_root) if args.repo_root is not None else _resolve_repo_root()
    if not repo_root.is_dir():
        raise GardeningEquivalenceError("invalid repo root: directory does not exist")
    config_path = Path(args.config_path) if args.config_path is not None else None
    cross_repo, runtime_cfg = _load_settings(repo_root, config_path)
    contract = _load_contract(Path(args.contract))
    baseline = _load_baseline(Path(args.baseline))

    # 1 & 2: Immutability manifests (exit 10 / 11, allow_self_heal: false).
    manifest_fail = _check_manifests(repo_root, baseline, cross_repo.frozen_paths)
    if manifest_fail is not None:
        return cast(int, manifest_fail["code"]), manifest_fail

    stored_frozen = baseline.get("frozen_path_patterns")
    frozen_pool: list[str] = list(cross_repo.frozen_paths)
    if isinstance(stored_frozen, list):
        for pat in cast(list[object], stored_frozen):
            if isinstance(pat, str) and pat not in frozen_pool:
                frozen_pool.append(pat)

    # 3: Canonical OpenAPI / JSON Schema diff (exit 11).
    before_snaps = cast(dict[str, str], baseline["contract_snapshots"])
    after_snaps = _capture_contract_snapshots(
        repo_root,
        frozen_pool,
        cross_repo.wire_snapshot_cmd,
    )
    snap_diff = _diff_manifests(before_snaps, after_snaps)
    if snap_diff:
        return EXIT_CONTRACT_DRIFT, {
            "status": "FAIL",
            "code": EXIT_CONTRACT_DRIFT,
            "reason": "EXIT_CONTRACT_DRIFT",
            "detail": "OPENAPI_OR_SCHEMA_DRIFT",
            "allow_self_heal": False,
            "changed_paths": snap_diff,
        }

    # 4: Public Python AST surface parity (exit 11).
    stored_pub = baseline.get("public_export_modules")
    pub_pool: list[str] = list(cross_repo.public_export_modules)
    if isinstance(stored_pub, list):
        for mod in cast(list[object], stored_pub):
            if isinstance(mod, str) and mod not in pub_pool:
                pub_pool.append(mod)
    before_pub = cast(dict[str, dict[str, dict[str, object]]], baseline["public_surface"])
    after_pub = _collect_public_surface(
        repo_root,
        pub_pool,
        cast(list[str], contract["target_files"]),
    )
    pub_breaks = _diff_public_surfaces(before_pub, after_pub)
    if pub_breaks:
        return EXIT_CONTRACT_DRIFT, {
            "status": "FAIL",
            "code": EXIT_CONTRACT_DRIFT,
            "reason": "EXIT_CONTRACT_DRIFT",
            "detail": "PUBLIC_PYTHON_SURFACE_DRIFT",
            "allow_self_heal": False,
            "changed_paths": pub_breaks,
        }

    # 5: Opt-in runtime snapshot parity (exit 1).
    metric_after: float | None = None
    if args.metric_after is not None:
        try:
            metric_after = float(cast(str, args.metric_after))
        except ValueError as exc:
            raise GardeningEquivalenceError("invalid metric_after: expected float") from exc

    before_rt = baseline.get("runtime_snapshot")
    if runtime_cfg.enabled:
        if not isinstance(before_rt, dict):
            return EXIT_CHECK_FAILED, {
                "status": "FAIL",
                "code": EXIT_CHECK_FAILED,
                "reason": "RUNTIME_BASELINE_MISSING",
                "allow_self_heal": True,
            }
        before_rt_map = cast(dict[str, object], before_rt)
        after_rt = _capture_runtime_snapshot(repo_root, runtime_cfg)
        if before_rt_map["routes"] != after_rt["routes"]:
            return EXIT_CHECK_FAILED, {
                "status": "FAIL",
                "code": EXIT_CHECK_FAILED,
                "reason": "RUNTIME_ROUTES_MISMATCH",
                "allow_self_heal": True,
            }
        if before_rt_map["exception_handlers"] != after_rt["exception_handlers"]:
            return EXIT_CHECK_FAILED, {
                "status": "FAIL",
                "code": EXIT_CHECK_FAILED,
                "reason": "RUNTIME_HANDLERS_MISMATCH",
                "allow_self_heal": True,
            }
        if before_rt_map["pydantic_models"] != after_rt["pydantic_models"]:
            return EXIT_CHECK_FAILED, {
                "status": "FAIL",
                "code": EXIT_CHECK_FAILED,
                "reason": "RUNTIME_PYDANTIC_MISMATCH",
                "allow_self_heal": True,
            }
        if metric_after is None and "metric_value" in after_rt:
            metric_after = cast(float, after_rt["metric_value"])

    # 6: Strict monotonic metric drop (exit 1).
    if metric_after is not None:
        metric_target = cast(dict[str, object], contract["metric_target"])
        metric_before = float(cast(int | float, metric_target["baseline_value"]))
        if not (metric_after < metric_before):
            return EXIT_CHECK_FAILED, {
                "status": "FAIL",
                "code": EXIT_CHECK_FAILED,
                "reason": "METRIC_NOT_MONOTONIC",
                "allow_self_heal": True,
                "metric_before": metric_before,
                "metric_after": metric_after,
            }

    return EXIT_OK, {
        "status": "PASS",
        "code": EXIT_OK,
        "reason": "EQUIVALENCE_VERIFIED",
        "allow_self_heal": False,
    }


class _FailClosedArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise GardeningEquivalenceError(
            f"invalid arguments ({_sanitize_error(ValueError(message))})"
        )


def _build_parser() -> _FailClosedArgumentParser:
    parser = _FailClosedArgumentParser(
        prog="gardening_equivalence.py",
        description="Deterministic equivalence and dual-budget engine (N2, N4, N6).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_base = sub.add_parser("baseline")
    p_base.add_argument("--repo-root", default=None)
    p_base.add_argument("--contract", required=True)
    p_base.add_argument("--baseline-out", dest="baseline_out", required=True)
    p_base.add_argument("--config", dest="config_path", default=None)
    p_base.add_argument(
        "--coverage-backend",
        dest="coverage_backend",
        choices=("auto", "monitoring", "trace"),
        default="auto",
    )
    p_base.add_argument("--test-cmd", dest="test_cmd", default=None)
    p_base.add_argument(
        "--coverage-timeout", dest="coverage_timeout", default=str(DEFAULT_COVERAGE_TIMEOUT)
    )
    p_base.add_argument("--skip-coverage", dest="skip_coverage", action="store_true", default=False)

    p_budget = sub.add_parser("check-budget")
    p_budget.add_argument("--repo-root", default=None)
    p_budget.add_argument("--baseline", required=True)
    p_budget.add_argument("--contract", required=True)
    p_budget.add_argument("--config", dest="config_path", default=None)
    p_budget.add_argument("--base-ref", dest="base_ref", default="HEAD")

    p_verify = sub.add_parser("verify")
    p_verify.add_argument("--repo-root", default=None)
    p_verify.add_argument("--baseline", required=True)
    p_verify.add_argument("--contract", required=True)
    p_verify.add_argument("--config", dest="config_path", default=None)
    p_verify.add_argument("--metric-after", dest="metric_after", default=None)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning 0, 1, 2, 10, or 11."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
        cmd = cast(str, args.command)
        if cmd == "baseline":
            code, payload = _cmd_baseline(args)
        elif cmd == "check-budget":
            code, payload = _cmd_check_budget(args)
        elif cmd == "verify":
            code, payload = _cmd_verify(args)
        else:
            raise GardeningEquivalenceError("unknown subcommand")
    except GardeningEquivalenceError as exc:
        sys.stderr.write(f"GARDENING EQUIVALENCE ERROR: {_sanitize_error(exc)}\n")
        return EXIT_INVALID_INPUT

    sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
