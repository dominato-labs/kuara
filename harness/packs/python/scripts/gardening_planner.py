"""Deterministic Mikado planning engine (Node N1 - Zone 1).

Stdlib-only, Python >= 3.11, offline ($0.00 cost), zero network or LLM calls.
Reads N0 entropy reports (JSON v2.0), maintains the persistent Mikado DAG in
`.gardening/debt_ledger.json`, enforces anti-conflict guards, scans test mock
anchors, vetoes unsafe closures via `symtable`, blocks cross-repo boundaries,
selects optimal SCC cut edges deterministically, and emits an LLM01-safe
closed-schema `SurgicalTaskContract.json`.

Exit codes:
  0  Contract emitted, clean no-target exit, or regression recorded.
  2  Fail-closed CLI, config, schema, path traversal, cycle, or Cc/Cf error.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import functools
import json
import os
import re
import stat
import subprocess
import symtable
import sys
import tempfile
import tomllib
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn, cast

EXIT_OK = 0
EXIT_INVALID_INPUT = 2

ENTROPY_SCHEMA_VERSION = "2.0"
LEDGER_SCHEMA_VERSION = "1.0"
CONTRACT_SCHEMA_VERSION = "1.0"

GIT_TIMEOUT = 15
MAX_JSON_BYTES = 1_048_576
MAX_SOURCE_FILE_BYTES = 10_485_760
BINARY_SNIFF_BYTES = 8192

DEFAULT_COOLING_OFF_HOURS = 72
ACTIVE_WINDOW_DAYS = 14
GLOBAL_DRAFT_PR_BREAKER = 5
COCO_CANDIDATE_THRESHOLD = 10

DUAL_BUDGET_MAX_MOVE_LINES = 350
DUAL_BUDGET_MAX_CHURN_LINES = 75
DUAL_BUDGET_MAX_EFFECTIVE_LINES = 100.0
DUAL_BUDGET_MAX_FILES = 6

ROOT_MARKERS = (".harness/config.toml", "harness.toml", ".git")
DOTDIR_CONFIG_REL = ".harness/config.toml"
LEGACY_CONFIG_REL = "harness.toml"
DEFAULT_LEDGER_REL = ".gardening/debt_ledger.json"

DEFAULT_FROZEN_PATHS: tuple[str, ...] = (
    "contracts/**",
    "schemas/**",
    "openapi*.json",
    "openapi*.yaml",
    "proto/**",
    "*.schema.json",
    "*.sha256",
)

CROSS_REPO_KEYS = frozenset({"frozen_paths", "public_export_modules", "wire_snapshot_cmd"})
PYTHON_MODULE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
SAFE_NODE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/>-]{0,199}$")
SAFE_REASON_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
SAFE_PACKAGE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")

VALID_MOVEMENTS = frozenset(
    {
        "M1_EXTRACT_CLOSURE_ROUTER",
        "M2_BREAK_CYCLE_DIP",
        "M4_CONSOLIDATE_CLONES",
    }
)
VALID_LEDGER_STATUSES = frozenset(
    {
        "PENDING",
        "IN_PROGRESS",
        "DONE",
        "QUARANTINED",
        "BLOCKED_CROSS_REPO",
        "REVERTED",
    }
)
MUTATING_METHODS = frozenset(
    {
        "add",
        "append",
        "clear",
        "difference_update",
        "discard",
        "extend",
        "insert",
        "intersection_update",
        "pop",
        "popitem",
        "remove",
        "reverse",
        "setdefault",
        "sort",
        "symmetric_difference_update",
        "update",
    }
)

ENTROPY_ROOT_KEYS = frozenset(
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
LEDGER_ROOT_KEYS = frozenset({"schema_version", "nodes", "edges"})
LEDGER_NODE_KEYS = frozenset(
    {
        "status",
        "attempts",
        "movement",
        "target_files",
        "reason_code",
        "escalation",
        "reverted",
        "prereq_of",
    }
)
LEDGER_EDGE_KEYS = frozenset({"from", "to"})
ACTIVE_PRS_ROOT_KEYS = frozenset({"open_draft_prs", "active_branches_14d"})
OPEN_DRAFT_PR_KEYS = frozenset({"files", "domain_package", "number", "updated_at"})
ACTIVE_BRANCH_KEYS = frozenset({"files", "branch", "updated_at"})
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


class GardeningPlannerError(ValueError):
    """Fail-closed error for invalid inputs, schemas, paths, cycles, or Cc/Cf (exit 2)."""


@dataclass(frozen=True, slots=True)
class CrossRepoSettings:
    """Cross-repo contract shielding settings loaded from [gardening.cross_repo]."""

    frozen_paths: tuple[str, ...] = DEFAULT_FROZEN_PATHS
    public_export_modules: tuple[str, ...] = ()
    wire_snapshot_cmd: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ActivePrState:
    """Validated state from --active-prs-json."""

    open_draft_pr_count: int = 0
    locked_packages: frozenset[str] = frozenset()
    active_files: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class MockAnchor:
    """Immutable mock target anchor discovered in tests/**."""

    test_path: str
    line: int
    target: str
    kind: str
    unpreservable: bool = False


@dataclass(frozen=True, slots=True)
class CandidatePlan:
    """Normalized structural refactoring candidate before veto checks."""

    node_id: str
    movement: str
    domain_package: str
    target_files: tuple[str, ...]
    line_slices: tuple[dict[str, object], ...]
    metric_name: str
    metric_baseline: float
    target_qualname: str = ""
    target_lineno: int = 0
    target_end_lineno: int = 0
    target_modules: tuple[str, ...] = ()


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
        raise GardeningPlannerError("invalid relative path: empty or contains NUL")
    if _has_unsafe_unicode(path):
        raise GardeningPlannerError("invalid relative path: contains Cc/Cf Unicode control char")
    if path.startswith("/") or "\\" in path:
        raise GardeningPlannerError("invalid relative path: absolute path or backslash rejected")
    if len(path) >= 2 and path[1] == ":" and path[0].isalpha():
        raise GardeningPlannerError("invalid relative path: drive prefix rejected")
    if any(part == ".." for part in path.split("/")):
        raise GardeningPlannerError("invalid relative path: path traversal rejected")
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
            raise GardeningPlannerError("duplicate key rejected in JSON input")
        result[key] = value
    return result


def _assert_no_unsafe_unicode(value: object) -> None:
    """Fail-closed recursive check rejecting Unicode Cc/Cf in any JSON key or string."""
    if isinstance(value, str):
        if _has_unsafe_unicode(value):
            raise GardeningPlannerError("unsafe Unicode Cc/Cf character rejected in JSON payload")
        return
    if isinstance(value, list):
        for item in cast(list[object], value):
            _assert_no_unsafe_unicode(item)
        return
    if isinstance(value, dict):
        for key, item in cast(dict[object, object], value).items():
            if not isinstance(key, str):
                raise GardeningPlannerError("non-string key rejected in JSON payload")
            _assert_no_unsafe_unicode(key)
            _assert_no_unsafe_unicode(item)


def _read_json_anti_toctou(path: Path, max_bytes: int = MAX_JSON_BYTES) -> object:
    """Open regular non-symlink file, enforce size limit, and reject duplicate JSON keys."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise GardeningPlannerError(f"cannot open JSON file safely ({type(exc).__name__})") from exc

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise GardeningPlannerError("JSON input must be a regular file")
        if st.st_size > max_bytes:
            raise GardeningPlannerError("JSON input exceeds 1 MiB limit")
    except BaseException:
        os.close(fd)
        raise

    with os.fdopen(fd, "rb", closefd=True) as fh:
        raw_bytes = fh.read(max_bytes + 1)

    if len(raw_bytes) > max_bytes:
        raise GardeningPlannerError("JSON input exceeds 1 MiB limit")

    try:
        text = raw_bytes.decode("utf-8")
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys_hook)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GardeningPlannerError("malformed UTF-8 or JSON input") from exc

    _assert_no_unsafe_unicode(data)
    return data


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
        raise GardeningPlannerError(f"failed to write output JSON ({type(exc).__name__})") from exc
    finally:
        if tmp_path is not None and tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def _is_strict_non_neg_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _parse_iso_utc(raw: str, *, label: str) -> datetime:
    if _has_unsafe_unicode(raw) or not raw.strip():
        raise GardeningPlannerError(f"invalid {label}: empty or unsafe timestamp")
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise GardeningPlannerError(f"invalid {label}: expected ISO-8601 UTC timestamp") from exc
    if parsed.tzinfo is None:
        raise GardeningPlannerError(f"invalid {label}: timezone offset required")
    return parsed.astimezone(UTC)


def _parse_strict_non_neg_int_arg(raw: str, *, label: str) -> int:
    if not raw.isdigit():
        raise GardeningPlannerError(f"invalid {label}: expected non-negative integer")
    return int(raw)


def _load_cross_repo_settings(repo_root: Path, config_path: Path | None) -> CrossRepoSettings:
    if config_path is not None:
        target = config_path if config_path.is_absolute() else repo_root / config_path
        if not target.is_file():
            raise GardeningPlannerError("invalid config: file does not exist")
    else:
        dotdir = repo_root / DOTDIR_CONFIG_REL
        legacy = repo_root / LEGACY_CONFIG_REL
        if dotdir.is_file():
            target = dotdir
        elif legacy.is_file():
            target = legacy
        else:
            return CrossRepoSettings()

    try:
        data = tomllib.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise GardeningPlannerError(f"invalid config: {_sanitize_error(exc)}") from exc

    gardening = data.get("gardening")
    if not isinstance(gardening, dict):
        return CrossRepoSettings()
    cross_repo_raw = cast(dict[str, object], gardening).get("cross_repo")
    if cross_repo_raw is None:
        return CrossRepoSettings()
    if not isinstance(cross_repo_raw, dict):
        raise GardeningPlannerError("invalid config: gardening.cross_repo must be a table")
    cr_map = cast(dict[str, object], cross_repo_raw)
    unknown = set(cr_map.keys()) - CROSS_REPO_KEYS
    if unknown:
        raise GardeningPlannerError("invalid config: unknown key in gardening.cross_repo")

    frozen_paths = DEFAULT_FROZEN_PATHS
    if "frozen_paths" in cr_map:
        raw_fp = cr_map["frozen_paths"]
        if not isinstance(raw_fp, list):
            raise GardeningPlannerError("invalid config: frozen_paths must be a list")
        fp_items: list[str] = []
        for entry in cast(list[object], raw_fp):
            if not isinstance(entry, str):
                raise GardeningPlannerError("invalid config: frozen_paths entries must be strings")
            fp_items.append(_validate_rel_posix(entry))
        frozen_paths = tuple(fp_items)

    public_modules: tuple[str, ...] = ()
    if "public_export_modules" in cr_map:
        raw_pm = cr_map["public_export_modules"]
        if not isinstance(raw_pm, list):
            raise GardeningPlannerError("invalid config: public_export_modules must be a list")
        pm_items: list[str] = []
        for entry in cast(list[object], raw_pm):
            if not isinstance(entry, str) or PYTHON_MODULE_RE.fullmatch(entry) is None:
                raise GardeningPlannerError("invalid config: invalid public_export_modules entry")
            pm_items.append(entry)
        public_modules = tuple(pm_items)

    wire_cmd: tuple[str, ...] = ()
    if "wire_snapshot_cmd" in cr_map:
        raw_wc = cr_map["wire_snapshot_cmd"]
        if not isinstance(raw_wc, list):
            raise GardeningPlannerError("invalid config: wire_snapshot_cmd must be a list")
        wc_items: list[str] = []
        for entry in cast(list[object], raw_wc):
            if not isinstance(entry, str) or not entry or _has_unsafe_unicode(entry):
                raise GardeningPlannerError("invalid config: invalid wire_snapshot_cmd entry")
            wc_items.append(entry)
        wire_cmd = tuple(wc_items)

    return CrossRepoSettings(
        frozen_paths=frozen_paths,
        public_export_modules=public_modules,
        wire_snapshot_cmd=wire_cmd,
    )


def _domain_package(rel_path: str) -> str:
    norm = _normalize_rel_posix(rel_path)
    if norm.startswith("src/"):
        norm = norm[4:]
    parts = norm.split("/")
    if len(parts) <= 1:
        return parts[0].removesuffix(".py")
    if len(parts) == 2:
        return parts[0]
    return f"{parts[0]}.{parts[1]}"


def _module_name_from_path(rel_path: str) -> str:
    stripped = rel_path.removeprefix("src/") if rel_path.startswith("src/") else rel_path
    without_ext = stripped.removesuffix(".py")
    parts = without_ext.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else "__init__"


def _validate_dag_acyclic(nodes: dict[str, dict[str, object]], edges: list[dict[str, str]]) -> None:
    """Iterative 3-color DFS verifying the Mikado ledger contains zero cycles."""
    adj: dict[str, list[str]] = {node_id: [] for node_id in sorted(nodes)}
    for edge in edges:
        src = edge["from"]
        dst = edge["to"]
        if src not in nodes or dst not in nodes:
            raise GardeningPlannerError("invalid ledger: edge references unknown node")
        adj[src].append(dst)
    for node_id in adj:
        adj[node_id].sort()

    # 0 = unvisited, 1 = visiting, 2 = visited
    state: dict[str, int] = dict.fromkeys(nodes, 0)
    for start in sorted(nodes):
        if state[start] != 0:
            continue
        stack: list[tuple[str, int]] = [(start, 0)]
        state[start] = 1
        while stack:
            current, next_idx = stack[-1]
            neighbors = adj[current]
            if next_idx < len(neighbors):
                stack[-1] = (current, next_idx + 1)
                nxt = neighbors[next_idx]
                nxt_state = state[nxt]
                if nxt_state == 1:
                    raise GardeningPlannerError("invalid ledger: cycle detected in Mikado DAG")
                if nxt_state == 0:
                    state[nxt] = 1
                    stack.append((nxt, 0))
            else:
                state[current] = 2
                stack.pop()


def _load_ledger(path: Path) -> tuple[dict[str, dict[str, object]], list[dict[str, str]]]:
    if not path.exists() and not path.is_symlink():
        return {}, []
    raw_obj = _read_json_anti_toctou(path)
    if not isinstance(raw_obj, dict):
        raise GardeningPlannerError("invalid ledger: root must be a JSON object")
    raw = cast(dict[str, object], raw_obj)
    if frozenset(raw.keys()) != LEDGER_ROOT_KEYS:
        raise GardeningPlannerError("invalid ledger: unexpected root keys")
    if raw["schema_version"] != LEDGER_SCHEMA_VERSION:
        raise GardeningPlannerError("invalid ledger: unsupported schema_version")

    raw_nodes = raw["nodes"]
    raw_edges = raw["edges"]
    if not isinstance(raw_nodes, dict) or not isinstance(raw_edges, list):
        raise GardeningPlannerError("invalid ledger: nodes must be object and edges must be list")

    nodes: dict[str, dict[str, object]] = {}
    for node_id_obj, node_val in cast(dict[object, object], raw_nodes).items():
        if not isinstance(node_id_obj, str) or SAFE_NODE_ID_RE.fullmatch(node_id_obj) is None:
            raise GardeningPlannerError("invalid ledger: invalid node_id")
        if not isinstance(node_val, dict):
            raise GardeningPlannerError("invalid ledger: node value must be object")
        node_map = cast(dict[str, object], node_val)
        if frozenset(node_map.keys()) != LEDGER_NODE_KEYS:
            raise GardeningPlannerError("invalid ledger: unexpected node keys")
        status = node_map["status"]
        attempts = node_map["attempts"]
        movement = node_map["movement"]
        target_files = node_map["target_files"]
        reason_code = node_map["reason_code"]
        escalation = node_map["escalation"]
        reverted = node_map["reverted"]
        prereq_of = node_map["prereq_of"]

        if not isinstance(status, str) or status not in VALID_LEDGER_STATUSES:
            raise GardeningPlannerError("invalid ledger: invalid node status")
        if not _is_strict_non_neg_int(attempts):
            raise GardeningPlannerError("invalid ledger: attempts must be non-negative int")
        if not isinstance(movement, str) or (movement != "" and movement not in VALID_MOVEMENTS):
            raise GardeningPlannerError("invalid ledger: invalid movement code")
        if not isinstance(target_files, list):
            raise GardeningPlannerError("invalid ledger: target_files must be list")
        clean_files: list[str] = []
        for tf in cast(list[object], target_files):
            if not isinstance(tf, str):
                raise GardeningPlannerError("invalid ledger: target_files entries must be strings")
            clean_files.append(_validate_rel_posix(tf))
        if not isinstance(reason_code, str) or (
            reason_code != "" and SAFE_REASON_RE.fullmatch(reason_code) is None
        ):
            raise GardeningPlannerError("invalid ledger: invalid reason_code")
        if not isinstance(escalation, str) or (
            escalation != "" and SAFE_REASON_RE.fullmatch(escalation) is None
        ):
            raise GardeningPlannerError("invalid ledger: invalid escalation")
        if not isinstance(reverted, bool):
            raise GardeningPlannerError("invalid ledger: reverted must be boolean")
        if not isinstance(prereq_of, str) or (
            prereq_of != "" and SAFE_NODE_ID_RE.fullmatch(prereq_of) is None
        ):
            raise GardeningPlannerError("invalid ledger: invalid prereq_of")

        nodes[node_id_obj] = {
            "status": status,
            "attempts": cast(int, attempts),
            "movement": movement,
            "target_files": clean_files,
            "reason_code": reason_code,
            "escalation": escalation,
            "reverted": reverted,
            "prereq_of": prereq_of,
        }

    edges: list[dict[str, str]] = []
    for edge_obj in cast(list[object], raw_edges):
        if not isinstance(edge_obj, dict):
            raise GardeningPlannerError("invalid ledger: edge entry must be object")
        edge_map = cast(dict[str, object], edge_obj)
        if frozenset(edge_map.keys()) != LEDGER_EDGE_KEYS:
            raise GardeningPlannerError("invalid ledger: unexpected edge keys")
        src = edge_map["from"]
        dst = edge_map["to"]
        if (
            not isinstance(src, str)
            or not isinstance(dst, str)
            or SAFE_NODE_ID_RE.fullmatch(src) is None
            or SAFE_NODE_ID_RE.fullmatch(dst) is None
        ):
            raise GardeningPlannerError("invalid ledger: invalid edge endpoint")
        edges.append({"from": src, "to": dst})

    _validate_dag_acyclic(nodes, edges)
    return nodes, edges


def _save_ledger(
    path: Path,
    nodes: dict[str, dict[str, object]],
    edges: list[dict[str, str]],
) -> None:
    _validate_dag_acyclic(nodes, edges)
    sorted_nodes: dict[str, object] = {key: nodes[key] for key in sorted(nodes)}
    sorted_edges = sorted(edges, key=lambda e: (e["from"], e["to"]))
    payload: dict[str, object] = {
        "schema_version": LEDGER_SCHEMA_VERSION,
        "nodes": sorted_nodes,
        "edges": sorted_edges,
    }
    _atomic_write_json(path, payload)


def _ensure_ledger_node(
    nodes: dict[str, dict[str, object]],
    node_id: str,
    *,
    movement: str = "",
    target_files: Sequence[str] = (),
) -> dict[str, object]:
    if node_id not in nodes:
        nodes[node_id] = {
            "status": "PENDING",
            "attempts": 0,
            "movement": movement,
            "target_files": sorted(set(target_files)),
            "reason_code": "",
            "escalation": "",
            "reverted": False,
            "prereq_of": "",
        }
    return nodes[node_id]


def _record_regression(
    ledger_path: Path,
    node_id: str,
    reason_code: str,
) -> dict[str, object]:
    if SAFE_NODE_ID_RE.fullmatch(node_id) is None:
        raise GardeningPlannerError("invalid node_id")
    if SAFE_REASON_RE.fullmatch(reason_code) is None:
        raise GardeningPlannerError("invalid regression_reason")

    nodes, edges = _load_ledger(ledger_path)
    node = _ensure_ledger_node(nodes, node_id)
    attempts = cast(int, node["attempts"]) + 1
    node["attempts"] = attempts
    node["reverted"] = True
    node["reason_code"] = reason_code

    prereq_id: str | None = None
    if attempts >= 2:
        node["status"] = "QUARANTINED"
    else:
        node["status"] = "PENDING"
        prereq_id = f"{node_id}__prereq_{attempts}"
        if SAFE_NODE_ID_RE.fullmatch(prereq_id) is None:
            raise GardeningPlannerError("derived prerequisite node_id exceeds safe format")
        if prereq_id not in nodes:
            nodes[prereq_id] = {
                "status": "PENDING",
                "attempts": 0,
                "movement": node["movement"],
                "target_files": list(cast(list[str], node["target_files"])),
                "reason_code": reason_code,
                "escalation": "",
                "reverted": False,
                "prereq_of": node_id,
            }
        edge = {"from": node_id, "to": prereq_id}
        if edge not in edges:
            edges.append(edge)

    _save_ledger(ledger_path, nodes, edges)
    return {
        "action": "regression_recorded",
        "node_id": node_id,
        "status": node["status"],
        "attempts": attempts,
        "reverted": True,
        "prerequisite_node_id": prereq_id,
    }


def _load_active_prs(path: Path | None, now_utc: datetime) -> ActivePrState:
    if path is None:
        return ActivePrState()
    raw_obj = _read_json_anti_toctou(path)
    if not isinstance(raw_obj, dict):
        raise GardeningPlannerError("invalid active-prs-json: root must be object")
    raw = cast(dict[str, object], raw_obj)
    unknown = set(raw.keys()) - ACTIVE_PRS_ROOT_KEYS
    if unknown:
        raise GardeningPlannerError("invalid active-prs-json: unexpected root key")

    open_prs_raw = raw.get("open_draft_prs", [])
    branches_raw = raw.get("active_branches_14d", [])
    if not isinstance(open_prs_raw, list) or not isinstance(branches_raw, list):
        raise GardeningPlannerError(
            "invalid active-prs-json: open_draft_prs and active_branches_14d must be lists"
        )

    locked_packages: set[str] = set()
    active_files: set[str] = set()
    cutoff = now_utc - timedelta(days=ACTIVE_WINDOW_DAYS)

    for pr_obj in cast(list[object], open_prs_raw):
        if not isinstance(pr_obj, dict):
            raise GardeningPlannerError("invalid active-prs-json: open_draft_prs entry invalid")
        pr_map = cast(dict[str, object], pr_obj)
        if not set(pr_map.keys()).issubset(OPEN_DRAFT_PR_KEYS):
            raise GardeningPlannerError("invalid active-prs-json: unexpected open_draft_prs key")
        files_raw = pr_map.get("files", [])
        if not isinstance(files_raw, list):
            raise GardeningPlannerError("invalid active-prs-json: files must be list")
        for f_obj in cast(list[object], files_raw):
            if not isinstance(f_obj, str):
                raise GardeningPlannerError("invalid active-prs-json: file entry must be string")
            rel = _validate_rel_posix(f_obj)
            active_files.add(rel)
            locked_packages.add(_domain_package(rel))
        if "domain_package" in pr_map:
            pkg = pr_map["domain_package"]
            if not isinstance(pkg, str) or SAFE_PACKAGE_RE.fullmatch(pkg) is None:
                raise GardeningPlannerError("invalid active-prs-json: invalid domain_package")
            locked_packages.add(pkg)
        if "number" in pr_map and not _is_strict_non_neg_int(pr_map["number"]):
            raise GardeningPlannerError("invalid active-prs-json: invalid PR number")
        if "updated_at" in pr_map:
            upd = pr_map["updated_at"]
            if not isinstance(upd, str):
                raise GardeningPlannerError("invalid active-prs-json: invalid updated_at")
            _parse_iso_utc(upd, label="open_draft_prs.updated_at")

    for br_obj in cast(list[object], branches_raw):
        if not isinstance(br_obj, dict):
            raise GardeningPlannerError(
                "invalid active-prs-json: active_branches_14d entry invalid"
            )
        br_map = cast(dict[str, object], br_obj)
        if not set(br_map.keys()).issubset(ACTIVE_BRANCH_KEYS):
            raise GardeningPlannerError(
                "invalid active-prs-json: unexpected active_branches_14d key"
            )
        in_window = True
        if "updated_at" in br_map:
            upd = br_map["updated_at"]
            if not isinstance(upd, str):
                raise GardeningPlannerError("invalid active-prs-json: invalid updated_at")
            br_dt = _parse_iso_utc(upd, label="active_branches_14d.updated_at")
            in_window = br_dt >= cutoff
        files_raw = br_map.get("files", [])
        if not isinstance(files_raw, list):
            raise GardeningPlannerError("invalid active-prs-json: files must be list")
        for f_obj in cast(list[object], files_raw):
            if not isinstance(f_obj, str):
                raise GardeningPlannerError("invalid active-prs-json: file entry must be string")
            rel = _validate_rel_posix(f_obj)
            if in_window:
                active_files.add(rel)

    return ActivePrState(
        open_draft_pr_count=len(cast(list[object], open_prs_raw)),
        locked_packages=frozenset(locked_packages),
        active_files=frozenset(active_files),
    )


def _load_entropy_report(path: Path) -> dict[str, object]:
    raw_obj = _read_json_anti_toctou(path)
    if not isinstance(raw_obj, dict):
        raise GardeningPlannerError("invalid entropy report: root must be object")
    raw = cast(dict[str, object], raw_obj)
    if frozenset(raw.keys()) != ENTROPY_ROOT_KEYS:
        raise GardeningPlannerError("invalid entropy report: unexpected root keys")
    if raw["schema_version"] != ENTROPY_SCHEMA_VERSION:
        raise GardeningPlannerError("invalid entropy report: expected schema_version 2.0")

    files_raw = raw["files"]
    if not isinstance(files_raw, list):
        raise GardeningPlannerError("invalid entropy report: files must be list")
    for entry in cast(list[object], files_raw):
        if not isinstance(entry, dict):
            raise GardeningPlannerError("invalid entropy report: file entry must be object")
        f_map = cast(dict[str, object], entry)
        p_val = f_map.get("path")
        if not isinstance(p_val, str):
            raise GardeningPlannerError("invalid entropy report: missing file path")
        _validate_rel_posix(p_val)

    graph_raw = raw["dependency_graph"]
    if not isinstance(graph_raw, dict):
        raise GardeningPlannerError("invalid entropy report: dependency_graph must be object")
    graph_map = cast(dict[str, object], graph_raw)
    for mod_entry in cast(list[object], graph_map.get("modules", [])):
        if isinstance(mod_entry, dict):
            mp = cast(dict[str, object], mod_entry).get("path")
            if isinstance(mp, str):
                _validate_rel_posix(mp)
    for edge_entry in cast(list[object], graph_map.get("masked_scc_edges", [])):
        if isinstance(edge_entry, dict):
            sp = cast(dict[str, object], edge_entry).get("source_path")
            if isinstance(sp, str):
                _validate_rel_posix(sp)

    clones_raw = raw["clones"]
    if not isinstance(clones_raw, list):
        raise GardeningPlannerError("invalid entropy report: clones must be list")
    for clone_entry in cast(list[object], clones_raw):
        if not isinstance(clone_entry, dict):
            raise GardeningPlannerError("invalid entropy report: clone entry must be object")
        for occ in cast(list[object], cast(dict[str, object], clone_entry).get("occurrences", [])):
            if isinstance(occ, dict):
                op = cast(dict[str, object], occ).get("path")
                if isinstance(op, str):
                    _validate_rel_posix(op)

    return raw


def _git_last_commit_epoch(repo_root: Path, rel_path: str) -> int | None:
    if not (repo_root / ".git").exists():
        return None
    cmd = [
        "git",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.quotePath=false",
        "-C",
        str(repo_root),
        "log",
        "-1",
        "--format=%ct",
        "--",
        rel_path,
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
    except (subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode != 0:
        return None
    text = proc.stdout.decode("utf-8", errors="replace").strip()
    if not text or not text.isdigit():
        return None
    return int(text)


def _is_in_cooling_off(
    repo_root: Path,
    target_files: Sequence[str],
    *,
    cooling_off_hours: int,
    now_epoch: int,
) -> bool:
    if cooling_off_hours <= 0:
        return False
    min_age_seconds = cooling_off_hours * 3600
    for rel_path in target_files:
        commit_epoch = _git_last_commit_epoch(repo_root, rel_path)
        if commit_epoch is None:
            continue
        if (now_epoch - commit_epoch) < min_age_seconds:
            return True
    return False


def _resolve_import_target(
    current_module: str,
    current_is_init: bool,
    module_str: str | None,
    level: int,
    known_modules: set[str],
) -> str | None:
    if level == 0:
        if not module_str:
            return None
        candidate = module_str
    else:
        pkg_parts = current_module.split(".")
        if not current_is_init:
            pkg_parts = pkg_parts[:-1]
        up = level - 1
        base = [] if up >= len(pkg_parts) else pkg_parts[: len(pkg_parts) - up]
        if module_str:
            base.extend(module_str.split("."))
        candidate = ".".join(base)
    if candidate in known_modules:
        return candidate
    parts = candidate.split(".")
    while len(parts) > 1:
        parts.pop()
        prefix = ".".join(parts)
        if prefix in known_modules:
            return prefix
    return None


def _is_type_checking_guard(node: ast.If) -> bool:
    test = node.test
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return (
        isinstance(test, ast.Attribute)
        and test.attr == "TYPE_CHECKING"
        and isinstance(test.value, ast.Name)
        and test.value.id in {"typing", "typing_extensions"}
    )


def _collect_internal_edges_for_scc(
    repo_root: Path,
    scc_modules: set[str],
    mod_to_path: dict[str, str],
) -> list[tuple[str, str, str, int]]:
    """Collect directed internal edges (src_mod, dst_mod, src_path, line) within an SCC."""
    repo_resolved = repo_root.resolve()
    edges: dict[tuple[str, str], tuple[str, int]] = {}

    for src_mod in sorted(scc_modules):
        src_path = mod_to_path.get(src_mod)
        if src_path is None:
            continue
        source = _read_source_anti_toctou(repo_root / src_path, repo_resolved)
        if source is None:
            continue
        try:
            tree = ast.parse(source, filename=src_path)
        except (SyntaxError, ValueError):
            continue
        is_init = src_path.endswith("/__init__.py") or src_path == "__init__.py"

        def _walk_stmt(
            stmt: ast.stmt,
            *,
            _src_mod: str = src_mod,
            _src_path: str = src_path,
            _is_init: bool = is_init,
        ) -> None:
            if isinstance(stmt, ast.If) and _is_type_checking_guard(stmt):
                for else_stmt in stmt.orelse:
                    _walk_stmt(else_stmt)
                return
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    target = _resolve_import_target(_src_mod, _is_init, alias.name, 0, scc_modules)
                    if target is not None and target != _src_mod:
                        key = (_src_mod, target)
                        prev = edges.get(key)
                        if prev is None or stmt.lineno < prev[1]:
                            edges[key] = (_src_path, stmt.lineno)
                return
            if isinstance(stmt, ast.ImportFrom):
                base_target = _resolve_import_target(
                    _src_mod, _is_init, stmt.module, stmt.level, scc_modules
                )
                found_sub = False
                for alias in stmt.names:
                    if alias.name == "*":
                        continue
                    sub_name = f"{stmt.module}.{alias.name}" if stmt.module else alias.name
                    sub_target = _resolve_import_target(
                        _src_mod, _is_init, sub_name, stmt.level, scc_modules
                    )
                    if sub_target is not None and sub_target != _src_mod:
                        found_sub = True
                        key = (_src_mod, sub_target)
                        prev = edges.get(key)
                        if prev is None or stmt.lineno < prev[1]:
                            edges[key] = (_src_path, stmt.lineno)
                if not found_sub and base_target is not None and base_target != _src_mod:
                    key = (_src_mod, base_target)
                    prev = edges.get(key)
                    if prev is None or stmt.lineno < prev[1]:
                        edges[key] = (_src_path, stmt.lineno)
                return
            for child in ast.iter_child_nodes(stmt):
                if isinstance(child, ast.stmt):
                    _walk_stmt(child)

        for top_stmt in tree.body:
            _walk_stmt(top_stmt)

    return [(u, v, path, line) for (u, v), (path, line) in sorted(edges.items())]


def _collect_candidates(
    repo_root: Path,
    entropy_report: dict[str, object],
) -> list[CandidatePlan]:
    """Generate deterministic candidate plans for M2, M1, and M4."""
    candidates: list[CandidatePlan] = []
    graph = cast(dict[str, object], entropy_report["dependency_graph"])
    modules_list = cast(list[dict[str, object]], graph.get("modules", []))
    mod_to_path: dict[str, str] = {}
    mod_degree: dict[str, int] = {}
    for entry in modules_list:
        mod = cast(str, entry["module"])
        path = cast(str, entry["path"])
        ca = cast(int, entry["ca"])
        ce = cast(int, entry["ce"])
        mod_to_path[mod] = path
        mod_degree[mod] = ca + ce

    # 1) M2_BREAK_CYCLE_DIP — optimal SCC cut edge (min fan-in + fan-out, lexicographic tie-break)
    sccs_full = cast(list[list[str]], graph.get("sccs_full", []))
    masked_raw = cast(list[dict[str, object]], graph.get("masked_scc_edges", []))
    for scc in sccs_full:
        if len(scc) < 2:
            continue
        scc_set = set(scc)
        scc_edges = _collect_internal_edges_for_scc(repo_root, scc_set, mod_to_path)
        if not scc_edges:
            for item in masked_raw:
                u = cast(str, item["source_module"])
                v = cast(str, item["target_module"])
                if u in scc_set and v in scc_set:
                    scc_edges.append(
                        (u, v, cast(str, item["source_path"]), cast(int, item["line"]))
                    )
        if not scc_edges:
            continue
        scc_edges.sort(
            key=lambda e: (mod_degree.get(e[0], 0) + mod_degree.get(e[1], 0), e[0], e[1])
        )
        best_u, best_v, best_src_path, best_line = scc_edges[0]
        best_dst_path = mod_to_path.get(best_v, best_src_path)
        target_files = tuple(sorted({best_src_path, best_dst_path}))
        candidates.append(
            CandidatePlan(
                node_id=f"m2:{best_src_path}->{best_dst_path}",
                movement="M2_BREAK_CYCLE_DIP",
                domain_package=_domain_package(best_src_path),
                target_files=target_files,
                line_slices=(
                    {"path": best_src_path, "start_line": best_line, "end_line": best_line},
                ),
                metric_name="scc_module_count",
                metric_baseline=float(len(scc)),
                target_modules=tuple(sorted({best_u, best_v})),
            )
        )

    # 2) M1_EXTRACT_CLOSURE_ROUTER — Bumpy Roads or high CoCo functions
    m1_items: list[tuple[tuple[int, int, str, int, str], CandidatePlan]] = []
    for file_entry in cast(list[dict[str, object]], entropy_report.get("files", [])):
        rel_path = cast(str, file_entry["path"])
        mod_name = cast(str, file_entry["module"])
        for fn in cast(list[dict[str, object]], file_entry.get("functions", [])):
            coco = cast(int, fn["coco"])
            is_bumpy = bool(fn["is_bumpy_road"])
            if not is_bumpy and coco < COCO_CANDIDATE_THRESHOLD:
                continue
            qualname = cast(str, fn["qualname"])
            lineno = cast(int, fn["lineno"])
            end_lineno = cast(int, fn["end_lineno"])
            sort_key = (-coco, -int(is_bumpy), rel_path, lineno, qualname)
            m1_items.append(
                (
                    sort_key,
                    CandidatePlan(
                        node_id=f"m1:{rel_path}:{qualname}",
                        movement="M1_EXTRACT_CLOSURE_ROUTER",
                        domain_package=_domain_package(rel_path),
                        target_files=(rel_path,),
                        line_slices=(
                            {"path": rel_path, "start_line": lineno, "end_line": end_lineno},
                        ),
                        metric_name="coco",
                        metric_baseline=float(coco),
                        target_qualname=qualname,
                        target_lineno=lineno,
                        target_end_lineno=end_lineno,
                        target_modules=(mod_name,),
                    ),
                )
            )
    m1_items.sort(key=lambda pair: pair[0])
    candidates.extend(plan for _, plan in m1_items)

    # 3) M4_CONSOLIDATE_CLONES — Type-2 AST clone groups
    clones_raw = cast(list[dict[str, object]], entropy_report.get("clones", []))
    clone_total = float(len(clones_raw))
    m4_items: list[tuple[tuple[int, str], CandidatePlan]] = []
    for group in clones_raw:
        fp = cast(str, group["fingerprint"])
        node_count = cast(int, group["node_count"])
        occurrences = cast(list[dict[str, object]], group.get("occurrences", []))
        target_files = tuple(sorted({cast(str, occ["path"]) for occ in occurrences}))
        if not target_files or len(target_files) > DUAL_BUDGET_MAX_FILES:
            continue
        slices: tuple[dict[str, object], ...] = tuple(
            sorted(
                (
                    cast(
                        dict[str, object],
                        {
                            "path": cast(str, occ["path"]),
                            "start_line": cast(int, occ["lineno"]),
                            "end_line": cast(int, occ["end_lineno"]),
                        },
                    )
                    for occ in occurrences
                ),
                key=lambda s: (cast(str, s["path"]), cast(int, s["start_line"])),
            )
        )
        target_mods = tuple(sorted({_module_name_from_path(p) for p in target_files}))
        m4_items.append(
            (
                (-node_count, fp),
                CandidatePlan(
                    node_id=f"m4:{fp[:16]}",
                    movement="M4_CONSOLIDATE_CLONES",
                    domain_package=_domain_package(target_files[0]),
                    target_files=target_files,
                    line_slices=slices,
                    metric_name="clone_groups",
                    metric_baseline=clone_total,
                    target_modules=target_mods,
                ),
            )
        )
    m4_items.sort(key=lambda pair: pair[0])
    candidates.extend(plan for _, plan in m4_items)

    return candidates


def _resolve_dotted_name(node: ast.AST, import_aliases: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return import_aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        prefix = _resolve_dotted_name(node.value, import_aliases)
        if prefix is None:
            return None
        return f"{prefix}.{node.attr}"
    return None


def _is_patch_call(func: ast.AST, import_aliases: dict[str, str]) -> tuple[bool, bool]:
    """Return (is_patch, is_patch_object)."""
    dotted = _resolve_dotted_name(func, import_aliases)
    if dotted in {
        "mock.patch",
        "unittest.mock.patch",
        "patch",
    }:
        return True, False
    if dotted in {
        "mock.patch.object",
        "unittest.mock.patch.object",
        "patch.object",
    }:
        return True, True
    return False, False


def _is_monkeypatch_setattr(func: ast.AST) -> bool:
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "setattr"
        and isinstance(func.value, ast.Name)
        and func.value.id == "monkeypatch"
    )


def _scan_test_mock_anchors(repo_root: Path) -> list[MockAnchor]:
    """AST Mock-Target Scanner over tests/** detecting patch and monkeypatch targets."""
    tests_dir = repo_root / "tests"
    if not tests_dir.is_dir():
        return []
    repo_resolved = repo_root.resolve()
    anchors: list[MockAnchor] = []

    for dirpath_str, dirnames, filenames in os.walk(tests_dir, followlinks=False):
        dirpath = Path(dirpath_str)
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for name in sorted(filenames):
            if not name.endswith(".py"):
                continue
            file_path = dirpath / name
            if file_path.is_symlink():
                continue
            source = _read_source_anti_toctou(file_path, repo_resolved)
            if source is None:
                continue
            try:
                tree = ast.parse(source, filename=name)
            except (SyntaxError, ValueError):
                continue
            rel_path = _validate_rel_posix(file_path.relative_to(repo_root).as_posix())

            import_aliases: dict[str, str] = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        bound = alias.asname or alias.name.split(".")[0]
                        full = alias.name if alias.asname else alias.name.split(".")[0]
                        import_aliases[bound] = full
                elif isinstance(node, ast.ImportFrom) and node.module:
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        bound = alias.asname or alias.name
                        import_aliases[bound] = f"{node.module}.{alias.name}"

            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                is_patch, is_patch_obj = _is_patch_call(node.func, import_aliases)
                if is_patch and not is_patch_obj and node.args:
                    first = node.args[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        target = first.value
                        if _has_unsafe_unicode(target):
                            continue
                        anchors.append(
                            MockAnchor(
                                test_path=rel_path,
                                line=node.lineno,
                                target=target,
                                kind="mock_patch",
                                unpreservable="<locals>" in target,
                            )
                        )
                elif is_patch_obj and len(node.args) >= 2:
                    obj_name = _resolve_dotted_name(node.args[0], import_aliases)
                    attr_arg = node.args[1]
                    if (
                        obj_name is not None
                        and isinstance(attr_arg, ast.Constant)
                        and isinstance(attr_arg.value, str)
                    ):
                        target = f"{obj_name}.{attr_arg.value}"
                        if _has_unsafe_unicode(target):
                            continue
                        anchors.append(
                            MockAnchor(
                                test_path=rel_path,
                                line=node.lineno,
                                target=target,
                                kind="mock_patch",
                                unpreservable="<locals>" in target,
                            )
                        )
                elif _is_monkeypatch_setattr(node.func) and node.args:
                    first = node.args[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        target = first.value
                        if _has_unsafe_unicode(target):
                            continue
                        anchors.append(
                            MockAnchor(
                                test_path=rel_path,
                                line=node.lineno,
                                target=target,
                                kind="monkeypatch_setattr",
                                unpreservable="<locals>" in target,
                            )
                        )
                    elif len(node.args) >= 2:
                        obj_name = _resolve_dotted_name(first, import_aliases)
                        attr_arg = node.args[1]
                        if (
                            obj_name is not None
                            and isinstance(attr_arg, ast.Constant)
                            and isinstance(attr_arg.value, str)
                        ):
                            target = f"{obj_name}.{attr_arg.value}"
                            if _has_unsafe_unicode(target):
                                continue
                            anchors.append(
                                MockAnchor(
                                    test_path=rel_path,
                                    line=node.lineno,
                                    target=target,
                                    kind="monkeypatch_setattr",
                                    unpreservable="<locals>" in target,
                                )
                            )

    anchors.sort(key=lambda a: (a.test_path, a.line, a.target, a.kind))
    return anchors


def _matching_anchors_for_candidate(
    anchors: Sequence[MockAnchor],
    candidate: CandidatePlan,
) -> list[MockAnchor]:
    matched: list[MockAnchor] = []
    for anchor in anchors:
        for mod in candidate.target_modules:
            if anchor.target == mod or anchor.target.startswith(f"{mod}."):
                matched.append(anchor)
                break
    return matched


def _find_function_node(
    tree: ast.AST,
    qualname: str,
    lineno: int,
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    target_name = qualname.split(".")[-1]
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.lineno == lineno
            and node.name == target_name
        ):
            return node
    return None


def _find_symtable_for_function(
    root: symtable.SymbolTable,
    lineno: int,
    name: str,
) -> symtable.SymbolTable | None:
    if root.get_type() == "function" and root.get_lineno() == lineno and root.get_name() == name:
        return root
    for child in root.get_children():
        found = _find_symtable_for_function(child, lineno, name)
        if found is not None:
            return found
    return None


def _mutates_free_vars(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef, free_vars: set[str]
) -> bool:
    if not free_vars:
        return False
    for node in ast.walk(fn_node):
        if isinstance(node, ast.Nonlocal):
            return True
        if isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name) and node.target.id in free_vars:
                return True
            if (
                isinstance(node.target, (ast.Subscript, ast.Attribute))
                and isinstance(node.target.value, ast.Name)
                and node.target.value.id in free_vars
            ):
                return True
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.Delete)):
            targets = node.targets if isinstance(node, (ast.Assign, ast.Delete)) else [node.target]
            for tgt in targets:
                if (
                    isinstance(tgt, (ast.Subscript, ast.Attribute))
                    and isinstance(tgt.value, ast.Name)
                    and tgt.value.id in free_vars
                ):
                    return True
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in MUTATING_METHODS
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in free_vars
        ):
            return True
    return False


def _has_unsafe_closure_state(
    repo_root: Path,
    rel_path: str,
    qualname: str,
    lineno: int,
) -> bool:
    """Use symtable + AST to veto nonlocal or mutable state captured by closures."""
    repo_resolved = repo_root.resolve()
    source = _read_source_anti_toctou(repo_root / rel_path, repo_resolved)
    if source is None:
        return False
    try:
        tree = ast.parse(source, filename=rel_path)
        table = symtable.symtable(source, rel_path, "exec")
    except (SyntaxError, ValueError):
        return False

    fn_node = _find_function_node(tree, qualname, lineno)
    if fn_node is None:
        return False

    # Any nonlocal keyword within the candidate subtree triggers immediate veto.
    if any(isinstance(sub, ast.Nonlocal) for sub in ast.walk(fn_node)):
        return True

    fn_table = _find_symtable_for_function(table, fn_node.lineno, fn_node.name)
    if fn_table is None:
        return False

    # Inspect the function and all nested closure scopes for mutated free variables.
    def _check_scope(
        ast_scope: ast.FunctionDef | ast.AsyncFunctionDef,
        st_scope: symtable.SymbolTable,
    ) -> bool:
        free_vars = {sym.get_name() for sym in st_scope.get_symbols() if sym.is_free()}
        for sym in st_scope.get_symbols():
            if sym.is_free() and sym.is_assigned():
                return True
        if _mutates_free_vars(ast_scope, free_vars):
            return True
        for child_ast in ast.walk(ast_scope):
            if child_ast is ast_scope:
                continue
            if isinstance(child_ast, (ast.FunctionDef, ast.AsyncFunctionDef)):
                child_st = _find_symtable_for_function(st_scope, child_ast.lineno, child_ast.name)
                if child_st is not None and _check_scope(child_ast, child_st):
                    return True
        return False

    return _check_scope(fn_node, fn_table)


def _touches_cross_repo_boundary(
    candidate: CandidatePlan,
    cross_repo: CrossRepoSettings,
) -> bool:
    for rel_path in candidate.target_files:
        if _matches_any_glob(rel_path, cross_repo.frozen_paths):
            return True
    if cross_repo.public_export_modules:
        pub_set = set(cross_repo.public_export_modules)
        for mod in candidate.target_modules:
            if mod in pub_set:
                return True
    return False


def _is_blocked_by_prereq(
    node_id: str,
    nodes: dict[str, dict[str, object]],
    edges: Sequence[dict[str, str]],
) -> bool:
    for edge in edges:
        if edge["from"] == node_id:
            prereq = nodes.get(edge["to"])
            if prereq is None or prereq["status"] != "DONE":
                return True
    return False


def _build_contract(
    candidate: CandidatePlan,
    anchors: Sequence[MockAnchor],
    cross_repo: CrossRepoSettings,
) -> dict[str, object]:
    contract: dict[str, object] = {
        "schema_version": CONTRACT_SCHEMA_VERSION,
        "node_id": candidate.node_id,
        "movement": candidate.movement,
        "domain_package": candidate.domain_package,
        "target_files": list(candidate.target_files),
        "line_slices": list(candidate.line_slices),
        "metric_target": {
            "name": candidate.metric_name,
            "baseline_value": candidate.metric_baseline,
            "direction": "decrease",
        },
        "immutable_mock_anchors": [
            {
                "test_path": anchor.test_path,
                "line": anchor.line,
                "target": anchor.target,
                "kind": anchor.kind,
            }
            for anchor in anchors
        ],
        "cross_repo_guards": {
            "frozen_paths": list(cross_repo.frozen_paths),
            "public_export_modules": list(cross_repo.public_export_modules),
        },
        "dual_budget": {
            "max_move_lines": DUAL_BUDGET_MAX_MOVE_LINES,
            "max_churn_lines": DUAL_BUDGET_MAX_CHURN_LINES,
            "max_effective_lines": DUAL_BUDGET_MAX_EFFECTIVE_LINES,
            "max_files": DUAL_BUDGET_MAX_FILES,
        },
    }
    if frozenset(contract.keys()) != CONTRACT_ROOT_KEYS:
        raise GardeningPlannerError("internal contract schema error")
    _assert_no_unsafe_unicode(contract)
    return contract


def plan_next_target(
    repo_root: Path,
    *,
    entropy_report_path: Path,
    ledger_path: Path,
    config_path: Path | None = None,
    cooling_off_hours: int = DEFAULT_COOLING_OFF_HOURS,
    active_prs_path: Path | None = None,
    now_utc: datetime,
) -> tuple[dict[str, object] | None, dict[str, object]]:
    """Select the next eligible target or return (None, summary) cleanly."""
    if not repo_root.is_dir():
        raise GardeningPlannerError("invalid repo root: directory does not exist")
    if cooling_off_hours < 0:
        raise GardeningPlannerError("invalid cooling_off_hours: must be >= 0")

    cross_repo = _load_cross_repo_settings(repo_root, config_path)
    entropy_report = _load_entropy_report(entropy_report_path)
    nodes, edges = _load_ledger(ledger_path)
    pr_state = _load_active_prs(active_prs_path, now_utc)

    if pr_state.open_draft_pr_count >= GLOBAL_DRAFT_PR_BREAKER:
        return (
            None,
            {
                "status": "NO_TARGET",
                "reason": "GLOBAL_DRAFT_PR_BREAKER",
                "open_draft_prs": pr_state.open_draft_pr_count,
            },
        )

    candidates = _collect_candidates(repo_root, entropy_report)
    all_anchors = _scan_test_mock_anchors(repo_root)
    now_epoch = int(now_utc.timestamp())
    ledger_dirty = False
    vetoed_count = 0
    blocked_cross_repo = 0

    for candidate in candidates:
        existing = nodes.get(candidate.node_id)
        if existing is not None and existing["status"] in {
            "QUARANTINED",
            "BLOCKED_CROSS_REPO",
            "DONE",
            "REVERTED",
        }:
            continue
        if _is_blocked_by_prereq(candidate.node_id, nodes, edges):
            continue

        # Cross-repo boundary check (runs at $0.00 before issuing any contract).
        if _touches_cross_repo_boundary(candidate, cross_repo):
            node = _ensure_ledger_node(
                nodes,
                candidate.node_id,
                movement=candidate.movement,
                target_files=candidate.target_files,
            )
            node["status"] = "BLOCKED_CROSS_REPO"
            node["reason_code"] = "FROZEN_OR_PUBLIC_BOUNDARY"
            node["escalation"] = "cross-repo-handoff"
            ledger_dirty = True
            blocked_cross_repo += 1
            continue

        # Radar anti-conflict guards.
        if candidate.domain_package in pr_state.locked_packages:
            continue
        if any(path in pr_state.active_files for path in candidate.target_files):
            continue
        if _is_in_cooling_off(
            repo_root,
            candidate.target_files,
            cooling_off_hours=cooling_off_hours,
            now_epoch=now_epoch,
        ):
            continue

        # Symtable closure safety veto for M1 extractions.
        if candidate.movement == "M1_EXTRACT_CLOSURE_ROUTER" and _has_unsafe_closure_state(
            repo_root,
            candidate.target_files[0],
            candidate.target_qualname,
            candidate.target_lineno,
        ):
            node = _ensure_ledger_node(
                nodes,
                candidate.node_id,
                movement=candidate.movement,
                target_files=candidate.target_files,
            )
            node["status"] = "PENDING"
            node["reason_code"] = "SYMTABLE_NONLOCAL_OR_MUTABLE_CLOSURE"
            ledger_dirty = True
            vetoed_count += 1
            continue

        # AST Mock-Target Scanner anchors and unpreservable anchor veto.
        matched_anchors = _matching_anchors_for_candidate(all_anchors, candidate)
        if any(anchor.unpreservable for anchor in matched_anchors):
            node = _ensure_ledger_node(
                nodes,
                candidate.node_id,
                movement=candidate.movement,
                target_files=candidate.target_files,
            )
            node["status"] = "PENDING"
            node["reason_code"] = "UNPRESERVABLE_MOCK_ANCHOR"
            ledger_dirty = True
            vetoed_count += 1
            continue

        # Eligible target selected — emit LLM01-safe contract and persist IN_PROGRESS node.
        node = _ensure_ledger_node(
            nodes,
            candidate.node_id,
            movement=candidate.movement,
            target_files=candidate.target_files,
        )
        node["status"] = "IN_PROGRESS"
        node["movement"] = candidate.movement
        node["target_files"] = list(candidate.target_files)
        _save_ledger(ledger_path, nodes, edges)

        contract = _build_contract(candidate, matched_anchors, cross_repo)
        return (
            contract,
            {
                "status": "CONTRACT_EMITTED",
                "node_id": candidate.node_id,
                "movement": candidate.movement,
                "mock_anchors": len(matched_anchors),
            },
        )

    if ledger_dirty:
        _save_ledger(ledger_path, nodes, edges)

    return (
        None,
        {
            "status": "NO_TARGET",
            "reason": "NO_ELIGIBLE_CANDIDATE",
            "blocked_cross_repo": blocked_cross_repo,
            "vetoed": vetoed_count,
        },
    )


class _FailClosedArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise GardeningPlannerError(f"invalid arguments ({_sanitize_error(ValueError(message))})")


def _build_parser() -> _FailClosedArgumentParser:
    parser = _FailClosedArgumentParser(
        prog="gardening_planner.py",
        description="Deterministic Mikado planning engine (N1, JSON v1.0, LLM01-safe).",
    )
    parser.add_argument("--repo-root", default=None)
    parser.add_argument("--entropy-report", dest="entropy_report", default=None)
    parser.add_argument("--ledger", dest="ledger_path", default=None)
    parser.add_argument("--contract-out", dest="contract_out", default=None)
    parser.add_argument("--config", dest="config_path", default=None)
    parser.add_argument(
        "--cooling-off-hours",
        dest="cooling_off_hours",
        default=str(DEFAULT_COOLING_OFF_HOURS),
    )
    parser.add_argument("--active-prs-json", dest="active_prs_json", default=None)
    parser.add_argument("--record-regression", action="store_true", default=False)
    parser.add_argument("--node-id", dest="node_id", default=None)
    parser.add_argument("--regression-reason", dest="regression_reason", default="TEST_FAILURE")
    parser.add_argument("--now-utc", dest="now_utc", default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning 0 (ok) or 2 (fail-closed validation error)."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
        repo_root = Path(args.repo_root) if args.repo_root is not None else _resolve_repo_root()
        ledger_path = (
            Path(args.ledger_path)
            if args.ledger_path is not None
            else repo_root / DEFAULT_LEDGER_REL
        )
        cooling_off_hours = _parse_strict_non_neg_int_arg(
            cast(str, args.cooling_off_hours),
            label="cooling_off_hours",
        )
        now_utc = (
            _parse_iso_utc(cast(str, args.now_utc), label="now_utc")
            if args.now_utc is not None
            else datetime.now(UTC)
        )

        if args.record_regression:
            if not args.node_id:
                raise GardeningPlannerError("--node-id is required with --record-regression")
            result = _record_regression(
                ledger_path,
                cast(str, args.node_id),
                cast(str, args.regression_reason),
            )
            sys.stdout.write(json.dumps(result, indent=2) + "\n")
            return EXIT_OK

        if not args.entropy_report:
            raise GardeningPlannerError("--entropy-report is required in planning mode")

        config_path = Path(args.config_path) if args.config_path is not None else None
        active_prs_path = Path(args.active_prs_json) if args.active_prs_json is not None else None
        contract, summary = plan_next_target(
            repo_root,
            entropy_report_path=Path(args.entropy_report),
            ledger_path=ledger_path,
            config_path=config_path,
            cooling_off_hours=cooling_off_hours,
            active_prs_path=active_prs_path,
            now_utc=now_utc,
        )

        if contract is not None:
            if args.contract_out is not None:
                _atomic_write_json(Path(args.contract_out), contract)
                sys.stdout.write(json.dumps(summary, indent=2) + "\n")
            else:
                sys.stdout.write(json.dumps(contract, indent=2) + "\n")
        else:
            sys.stdout.write(json.dumps(summary, indent=2) + "\n")
    except GardeningPlannerError as exc:
        sys.stderr.write(f"GARDENING PLANNER ERROR: {_sanitize_error(exc)}\n")
        return EXIT_INVALID_INPUT
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
