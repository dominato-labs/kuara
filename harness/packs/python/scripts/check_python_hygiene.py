"""Differential AST hygiene gate for production Python code (stdlib only, Python >= 3.11).

Default mode runs a Git differential ratchet comparing the base reference AST against HEAD and the
working tree (including untracked files). Legacy debt is not flagged unless a change introduces a
new violation or worsens an existing complexity/parameter metric.

Rules:
  unjustified-cast             typing.cast / typing_extensions.cast without prior isinstance
  opaque-dict-boundary         public signature exposing dict/Mapping[str|object, object]
  cycle-hiding-import          internal import inside a function body outside TYPE_CHECKING
  function-complexity-ratchet  CC > 25 or nested_defs > 5 (new, or increased over base)
  function-args-ratchet        arg_count > 10 excluding self/cls (new, or increased over base)
  private-port-protocol        new private Protocol / *Port / *Repository class

Valid escape markers (`len(reason.strip()) >= 10`) are accepted on line L or L - 1:
  # type-escape: <reason>
  # lazy-import: <reason>

Exit codes:
  0  clean (or outside a comparable Git repository in ratchet mode)
  1  one or more hygiene violations
  2  usage, security, syntax, oversized-file, or irrecoverable Git error
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import tokenize
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

ROOT_MARKERS = (".harness/config.toml", "harness.toml", ".git")
EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "dist",
        "build",
    }
)
EXCLUDED_SCOPE_DIRS = frozenset({".harness", ".agents", ".claude", "tests", "test"})
DEFAULT_BASE_CANDIDATES = ("origin/main", "main", "origin/master", "master")
GIT_TIMEOUT = 30
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_SENSOR_REPORT_BYTES = 1_048_576
SENSOR_SOURCE = "py-code-hygiene"
MIN_ESCAPE_REASON_LEN = 10
MAX_CC = 25
MAX_NESTED_DEFS = 5
MAX_ARGS = 10

SAFE_GIT_REF_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/~^-]{0,200}$")
COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
TYPE_ESCAPE_RE = re.compile(r"^#\s*type-escape\s*:\s*(?P<reason>.*)$")
LAZY_IMPORT_RE = re.compile(r"^#\s*lazy-import\s*:\s*(?P<reason>.*)$")

TYPING_MODULES = frozenset({"typing", "typing_extensions"})
MAPPING_MODULES = frozenset({"typing", "typing_extensions", "collections.abc"})
OPAQUE_CONTAINERS = frozenset(
    {
        "dict",
        "builtins.dict",
        "typing.Dict",
        "typing_extensions.Dict",
        "typing.Mapping",
        "typing_extensions.Mapping",
        "collections.abc.Mapping",
        "typing.MutableMapping",
        "typing_extensions.MutableMapping",
        "collections.abc.MutableMapping",
    }
)
OPAQUE_KEYS = frozenset({"str", "builtins.str", "object", "builtins.object"})
OPAQUE_VALUES = frozenset({"object", "builtins.object"})
WRAPPER_BASES = frozenset(
    {
        "Optional",
        "typing.Optional",
        "typing_extensions.Optional",
        "Union",
        "typing.Union",
        "typing_extensions.Union",
        "Annotated",
        "typing.Annotated",
        "typing_extensions.Annotated",
        "Final",
        "typing.Final",
        "typing_extensions.Final",
        "ClassVar",
        "typing.ClassVar",
        "typing_extensions.ClassVar",
        "Required",
        "typing.Required",
        "typing_extensions.Required",
        "NotRequired",
        "typing.NotRequired",
        "typing_extensions.NotRequired",
        "list",
        "builtins.list",
        "List",
        "typing.List",
        "typing_extensions.List",
        "set",
        "builtins.set",
        "Set",
        "typing.Set",
        "typing_extensions.Set",
        "frozenset",
        "builtins.frozenset",
        "FrozenSet",
        "typing.FrozenSet",
        "typing_extensions.FrozenSet",
        "tuple",
        "builtins.tuple",
        "Tuple",
        "typing.Tuple",
        "typing_extensions.Tuple",
        "Sequence",
        "typing.Sequence",
        "typing_extensions.Sequence",
        "collections.abc.Sequence",
        "Iterable",
        "typing.Iterable",
        "typing_extensions.Iterable",
        "collections.abc.Iterable",
    }
)
CAST_NAMES = frozenset({"typing.cast", "typing_extensions.cast"})
OVERLOAD_NAMES = frozenset({"overload", "typing.overload", "typing_extensions.overload"})
PROTOCOL_NAMES = frozenset({"Protocol", "typing.Protocol", "typing_extensions.Protocol"})
TYPE_CHECKING_NAMES = frozenset(
    {"TYPE_CHECKING", "typing.TYPE_CHECKING", "typing_extensions.TYPE_CHECKING"}
)
STATICMETHOD_NAMES = frozenset({"staticmethod", "builtins.staticmethod"})
PRIVATE_CONTRACT_SUFFIXES = ("Port", "Repository")


class HygieneError(Exception):
    """Fatal usage, security, parsing, or Git error mapped to exit code 2."""


@dataclass(frozen=True, slots=True)
class Violation:
    path: str
    line: int
    rule: str
    detail: str

    def render(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.detail}"


@dataclass(frozen=True, slots=True)
class DiffTarget:
    rel_posix: str
    base_rel_posix: str | None
    changed_lines: frozenset[int] | None


@dataclass(frozen=True, slots=True)
class FunctionMetrics:
    qualname: str
    lineno: int
    end_lineno: int
    cc: int
    nested_defs: int
    arg_count: int
    signature_lines: frozenset[int]


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    violations: tuple[Violation, ...]
    valid_escapes: int


@dataclass(slots=True)
class ImportTable:
    module_aliases: dict[str, str]
    symbol_aliases: dict[str, str]

    def copy(self) -> ImportTable:
        return ImportTable(
            module_aliases=dict(self.module_aliases),
            symbol_aliases=dict(self.symbol_aliases),
        )

    def record_import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname:
                self.module_aliases[alias.asname] = alias.name
            else:
                head = alias.name.split(".")[0]
                self.module_aliases[head] = head

    def record_import_from(self, node: ast.ImportFrom) -> None:
        if node.level != 0 or not node.module:
            return
        for alias in node.names:
            if alias.name == "*":
                continue
            local = alias.asname or alias.name
            self.symbol_aliases[local] = f"{node.module}.{alias.name}"

    def resolve_dotted(self, dotted: str) -> str:
        if not dotted:
            return ""
        if dotted in self.symbol_aliases:
            return self.symbol_aliases[dotted]
        head, sep, rest = dotted.partition(".")
        if head in self.symbol_aliases:
            base = self.symbol_aliases[head]
            return f"{base}{sep}{rest}" if sep else base
        if head in self.module_aliases:
            base = self.module_aliases[head]
            return f"{base}{sep}{rest}" if sep else base
        return dotted

    def resolve_expr(self, node: ast.expr) -> str:
        dotted = _dotted(node)
        return self.resolve_dotted(dotted) if dotted else ""


@dataclass(frozen=True, slots=True)
class _FunctionRecord:
    node: ast.FunctionDef | ast.AsyncFunctionDef
    metrics: FunctionMetrics
    is_public: bool
    imports: ImportTable


@dataclass(frozen=True, slots=True)
class _ClassRecord:
    node: ast.ClassDef
    qualname: str
    imports: ImportTable


@dataclass(frozen=True, slots=True)
class _ParsedModule:
    tree: ast.Module
    functions: dict[str, _FunctionRecord]
    classes: dict[str, _ClassRecord]
    escape_markers: dict[int, frozenset[str]]
    valid_escapes: int


def find_root(start: Path | None = None) -> Path:
    """Closest folder at or above `start` (default: cwd) holding a harness or Git marker."""
    origin = (Path.cwd() if start is None else start).resolve()
    for candidate in (origin, *origin.parents):
        if any((candidate / marker).exists() for marker in ROOT_MARKERS):
            return candidate
    return origin


def _is_safe_rel_posix(rel_posix: str) -> bool:
    if not rel_posix or rel_posix.startswith("/") or "\\" in rel_posix:
        return False
    if CTRL_CHARS_RE.search(rel_posix) is not None:
        return False
    if len(rel_posix) >= 2 and rel_posix[1] == ":" and rel_posix[0].isalpha():
        return False
    parts = rel_posix.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def is_production_py(rel_posix: str) -> bool:
    """Return True when `rel_posix` is a production Python source file in scope."""
    norm = rel_posix.replace("\\", "/")
    if norm.startswith("./"):
        norm = norm[2:]
    if not _is_safe_rel_posix(norm) or not norm.endswith(".py"):
        return False
    parts = norm.split("/")
    dirs = parts[:-1]
    filename = parts[-1]
    if any(part in EXCLUDED_DIRS or part in EXCLUDED_SCOPE_DIRS for part in dirs):
        return False
    if filename.startswith("test_") or filename.endswith("_test.py"):
        return False
    return not (len(parts) >= 3 and parts[-3] == "migrations" and parts[-2] == "versions")


def _validate_git_ref(ref: str) -> str:
    if (
        not ref
        or ref.startswith("-")
        or CTRL_CHARS_RE.search(ref) is not None
        or ".." in ref
        or "@{" in ref
        or "//" in ref
        or ref.endswith((".", "/", ".lock"))
        or SAFE_GIT_REF_RE.fullmatch(ref) is None
    ):
        raise HygieneError("invalid --base-ref format")
    return ref


def _run_git(root: Path, args: Sequence[str]) -> subprocess.CompletedProcess[bytes]:
    cmd = [
        "git",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.quotepath=false",
        *args,
    ]
    try:
        return subprocess.run(
            cmd,
            cwd=root,
            capture_output=True,
            shell=False,
            timeout=GIT_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HygieneError("git command timed out") from exc
    except OSError as exc:
        raise HygieneError("git executable is unavailable") from exc


def _resolve_commit_sha(root: Path, ref: str) -> str | None:
    proc = _run_git(root, ["rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"])
    if proc.returncode != 0:
        return None
    sha = proc.stdout.decode("utf-8", errors="replace").strip()
    return sha if COMMIT_SHA_RE.fullmatch(sha) is not None else None


def resolve_base_ref(root: Path, base_ref: str | None) -> str | None:
    """Resolve the base commit SHA for ratchet diffing, or None when no Git base applies."""
    if base_ref is not None:
        safe_ref = _validate_git_ref(base_ref)
        inside = _run_git(root, ["rev-parse", "--is-inside-work-tree"])
        if inside.returncode != 0:
            raise HygieneError("--base-ref requires a Git repository")
        target_sha = _resolve_commit_sha(root, safe_ref)
        if target_sha is None:
            raise HygieneError("--base-ref does not resolve to a commit")
        merge_base = _run_git(root, ["merge-base", "HEAD", target_sha])
        if merge_base.returncode == 0:
            mb_sha = merge_base.stdout.decode("utf-8", errors="replace").strip()
            if COMMIT_SHA_RE.fullmatch(mb_sha) is not None:
                return mb_sha
        return target_sha

    if not (root / ".git").exists():
        return None
    try:
        inside = _run_git(root, ["rev-parse", "--is-inside-work-tree"])
    except HygieneError:
        return None
    if inside.returncode != 0 or inside.stdout.strip() != b"true":
        return None
    head_sha = _resolve_commit_sha(root, "HEAD")
    if head_sha is None:
        return None
    for candidate in DEFAULT_BASE_CANDIDATES:
        cand_sha = _resolve_commit_sha(root, candidate)
        if cand_sha is None:
            continue
        merge_base = _run_git(root, ["merge-base", "HEAD", cand_sha])
        if merge_base.returncode == 0:
            mb_sha = merge_base.stdout.decode("utf-8", errors="replace").strip()
            if COMMIT_SHA_RE.fullmatch(mb_sha) is not None:
                return mb_sha
    return head_sha


def _parse_name_status_z(raw: bytes) -> dict[str, tuple[str, str | None]]:
    """Map current relative path -> (status_letter, base_rel_posix or None)."""
    entries: dict[str, tuple[str, str | None]] = {}
    tokens = raw.decode("utf-8", errors="strict").split("\x00")
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        if not status:
            idx += 1
            continue
        code = status[0]
        if code in ("R", "C"):
            if idx + 2 >= len(tokens):
                raise HygieneError("malformed git diff --name-status output")
            old_path = tokens[idx + 1]
            new_path = tokens[idx + 2]
            entries[new_path] = (code, old_path)
            idx += 3
        else:
            if idx + 1 >= len(tokens):
                raise HygieneError("malformed git diff --name-status output")
            path = tokens[idx + 1]
            base_path = None if code == "A" else path
            entries[path] = (code, base_path)
            idx += 2
    return entries


def _parse_diff_hunks(raw: bytes) -> dict[str, set[int]]:
    """Map current relative path -> set of 1-based new/modified line numbers."""
    changed: dict[str, set[int]] = {}
    current_path: str | None = None
    text = raw.decode("utf-8", errors="replace")
    for line in text.splitlines():
        if line.startswith("diff --git "):
            current_path = None
        elif line.startswith("+++ b/"):
            current_path = line[6:]
            changed.setdefault(current_path, set())
        elif line.startswith("+++ /dev/null"):
            current_path = None
        elif current_path is not None and line.startswith("@@ "):
            match = HUNK_HEADER_RE.match(line)
            if match is None:
                continue
            start = int(match.group(1))
            count_text = match.group(2)
            count = 1 if count_text is None else int(count_text)
            if count > 0:
                changed[current_path].update(range(start, start + count))
    return changed


def collect_diff_targets(root: Path, base_sha: str) -> dict[str, DiffTarget]:
    """Collect production Python files changed since `base_sha`, plus untracked files."""
    common_flags = [
        "diff",
        "-M",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--diff-filter=AMR",
    ]
    status_proc = _run_git(root, [*common_flags, "--name-status", "-z", base_sha, "--"])
    if status_proc.returncode != 0:
        raise HygieneError("git diff --name-status failed")
    try:
        status_map = _parse_name_status_z(status_proc.stdout)
    except UnicodeDecodeError as exc:
        raise HygieneError("git diff emitted non-UTF-8 path") from exc

    hunk_proc = _run_git(root, [*common_flags, "-U0", base_sha, "--"])
    if hunk_proc.returncode != 0:
        raise HygieneError("git diff -U0 failed")
    hunk_map = _parse_diff_hunks(hunk_proc.stdout)

    targets: dict[str, DiffTarget] = {}
    for rel_posix, (code, base_rel) in status_map.items():
        if not is_production_py(rel_posix):
            continue
        if code == "A":
            changed_lines: frozenset[int] | None = None
        else:
            changed_lines = frozenset(hunk_map.get(rel_posix, set()))
        targets[rel_posix] = DiffTarget(
            rel_posix=rel_posix,
            base_rel_posix=base_rel,
            changed_lines=changed_lines,
        )

    untracked_proc = _run_git(
        root,
        ["ls-files", "-z", "--others", "--exclude-standard", "--", "*.py"],
    )
    if untracked_proc.returncode != 0:
        raise HygieneError("git ls-files failed")
    try:
        untracked_tokens = untracked_proc.stdout.decode("utf-8", errors="strict").split("\x00")
    except UnicodeDecodeError as exc:
        raise HygieneError("git ls-files emitted non-UTF-8 path") from exc
    for rel_posix in untracked_tokens:
        if not rel_posix or not is_production_py(rel_posix):
            continue
        targets[rel_posix] = DiffTarget(
            rel_posix=rel_posix,
            base_rel_posix=None,
            changed_lines=None,
        )
    return dict(sorted(targets.items()))


def _read_base_source(root: Path, base_sha: str, base_rel_posix: str) -> str:
    if not _is_safe_rel_posix(base_rel_posix):
        raise HygieneError("unsafe base path reported by git")
    proc = _run_git(root, ["show", f"{base_sha}:{base_rel_posix}"])
    if proc.returncode != 0:
        raise HygieneError(f"failed to read base revision for {base_rel_posix}")
    if len(proc.stdout) > MAX_SOURCE_BYTES:
        raise HygieneError(f"{base_rel_posix}: base file exceeds 2 MiB limit")
    try:
        return proc.stdout.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HygieneError(f"{base_rel_posix}: base file is not valid UTF-8") from exc


def _read_current_source(path: Path, rel_posix: str) -> str:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise HygieneError(f"{rel_posix}: cannot stat file") from exc
    if size > MAX_SOURCE_BYTES:
        raise HygieneError(f"{rel_posix}: file exceeds 2 MiB limit")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise HygieneError(f"{rel_posix}: cannot read file") from exc
    if len(raw) > MAX_SOURCE_BYTES:
        raise HygieneError(f"{rel_posix}: file exceeds 2 MiB limit")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HygieneError(f"{rel_posix}: file is not valid UTF-8") from exc


def _dir_has_python(directory: Path) -> bool:
    if (directory / "__init__.py").is_file():
        return True
    try:
        for child in directory.iterdir():
            if child.is_file() and child.suffix == ".py":
                return True
            if (
                child.is_dir()
                and child.name not in EXCLUDED_DIRS
                and (child / "__init__.py").is_file()
            ):
                return True
    except OSError:
        return False
    return False


def discover_internal_roots(root: Path) -> frozenset[str]:
    """Discover top-level internal package/module names under `root` and `root/src`."""
    roots: set[str] = set()
    scan_dirs: list[Path] = [root]
    src_dir = root / "src"
    if src_dir.is_dir():
        scan_dirs.append(src_dir)
    for base in scan_dirs:
        try:
            entries = sorted(base.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            name = entry.name
            if name.startswith(".") or name in EXCLUDED_DIRS or name in EXCLUDED_SCOPE_DIRS:
                continue
            if entry.is_file() and entry.suffix == ".py":
                stem = entry.stem
                if (
                    not stem.startswith("test_")
                    and not stem.endswith("_test")
                    and stem != "conftest"
                ):
                    roots.add(stem)
            elif entry.is_dir() and _dir_has_python(entry):
                roots.add(name)
    return frozenset(roots - sys.stdlib_module_names)


def _dotted(node: ast.expr) -> str:
    parts: list[str] = []
    current = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return ""
    parts.append(current.id)
    return ".".join(reversed(parts))


def _scan_tokens(
    source: str,
    rel_posix: str,
) -> tuple[dict[int, frozenset[str]], int, list[tuple[int, int, str]]]:
    """Extract valid escape markers per line, total valid count, and signature token stream."""
    markers: dict[int, set[str]] = {}
    valid_count = 0
    tokens: list[tuple[int, int, str]] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT:
                type_match = TYPE_ESCAPE_RE.match(tok.string)
                if (
                    type_match is not None
                    and len(type_match.group("reason").strip()) >= MIN_ESCAPE_REASON_LEN
                ):
                    markers.setdefault(tok.start[0], set()).add("type-escape")
                    valid_count += 1
                lazy_match = LAZY_IMPORT_RE.match(tok.string)
                if (
                    lazy_match is not None
                    and len(lazy_match.group("reason").strip()) >= MIN_ESCAPE_REASON_LEN
                ):
                    markers.setdefault(tok.start[0], set()).add("lazy-import")
                    valid_count += 1
            elif tok.type == tokenize.OP and tok.string in ("(", ")", "[", "]", "{", "}", ":"):
                tokens.append((tok.start[0], tok.start[1], tok.string))
    except tokenize.TokenError as exc:
        line = 0
        if len(exc.args) > 1 and isinstance(exc.args[1], tuple):
            pos = cast(tuple[object, ...], exc.args[1])
            if pos and isinstance(pos[0], int):
                line = pos[0]
        raise HygieneError(f"{rel_posix}:{line}: tokenization error") from exc
    frozen_markers = {line: frozenset(kinds) for line, kinds in markers.items()}
    return frozen_markers, valid_count, tokens


def _has_marker(markers: dict[int, frozenset[str]], lines: Sequence[int], kind: str) -> bool:
    return any(line > 0 and kind in markers.get(line, frozenset()) for line in lines)


def _signature_lines(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    op_tokens: list[tuple[int, int, str]],
) -> frozenset[int]:
    depth = 0
    end_line = node.lineno
    start_pos = (node.lineno, node.col_offset)
    for tok_line, tok_col, tok_text in op_tokens:
        if (tok_line, tok_col) < start_pos:
            continue
        if tok_text in ("(", "[", "{"):
            depth += 1
        elif tok_text in (")", "]", "}"):
            depth = max(0, depth - 1)
        elif tok_text == ":" and depth == 0:
            end_line = tok_line
            break
    return frozenset(range(node.lineno, end_line + 1))


def _is_overload_stub(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    imports: ImportTable,
) -> bool:
    return any(imports.resolve_expr(dec) in OVERLOAD_NAMES for dec in node.decorator_list)


def _is_staticmethod(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    imports: ImportTable,
) -> bool:
    return any(imports.resolve_expr(dec) in STATICMETHOD_NAMES for dec in node.decorator_list)


def _count_args(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    is_method: bool,
    imports: ImportTable,
) -> int:
    args = node.args
    positional = list(args.posonlyargs) + list(args.args)
    if (
        is_method
        and not _is_staticmethod(node, imports)
        and positional
        and positional[0].arg in ("self", "cls")
    ):
        positional = positional[1:]
    count = len(positional) + len(args.kwonlyargs)
    if args.vararg is not None:
        count += 1
    if args.kwarg is not None:
        count += 1
    return count


def _measure_body(
    body: Sequence[ast.stmt],
    imports: ImportTable,
) -> tuple[int, int]:
    """Compute (cyclomatic_complexity, nested_defs) without descending into nested def/class."""
    cc = 1
    nested_defs = 0
    stack: list[ast.AST] = list(body)
    while stack:
        current = stack.pop()
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not _is_overload_stub(current, imports):
                nested_defs += 1
            continue
        if isinstance(current, ast.ClassDef):
            continue
        if isinstance(
            current,
            (
                ast.If,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.ExceptHandler,
                ast.IfExp,
                ast.match_case,
            ),
        ):
            cc += 1
        elif isinstance(current, ast.BoolOp):
            cc += max(0, len(current.values) - 1)
        elif isinstance(current, ast.comprehension):
            cc += len(current.ifs)
        stack.extend(ast.iter_child_nodes(current))
    return cc, nested_defs


def _is_type_checking_guard(test: ast.expr, imports: ImportTable) -> bool:
    return imports.resolve_expr(test) in TYPE_CHECKING_NAMES


def _collect_module_imports(tree: ast.Module) -> ImportTable:
    """Collect module-level imports (including inside top-level if TYPE_CHECKING blocks)."""
    table = ImportTable(module_aliases={}, symbol_aliases={})

    def walk_stmts(stmts: Sequence[ast.stmt]) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.Import):
                table.record_import(stmt)
            elif isinstance(stmt, ast.ImportFrom):
                table.record_import_from(stmt)
            elif isinstance(stmt, ast.If):
                walk_stmts(stmt.body)
                walk_stmts(stmt.orelse)
            elif isinstance(stmt, ast.Try):
                walk_stmts(stmt.body)
                for handler in stmt.handlers:
                    walk_stmts(handler.body)
                walk_stmts(stmt.orelse)
                walk_stmts(stmt.finalbody)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                walk_stmts(stmt.body)

    walk_stmts(tree.body)
    return table


def _collect_scope_imports(
    stmts: Sequence[ast.stmt],
    base_imports: ImportTable,
) -> ImportTable:
    """Copy `base_imports` and extend with non-nested imports within a function body."""
    table = base_imports.copy()
    stack: list[ast.AST] = list(stmts)
    while stack:
        current = stack.pop()
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(current, ast.Import):
            table.record_import(current)
        elif isinstance(current, ast.ImportFrom):
            table.record_import_from(current)
        stack.extend(ast.iter_child_nodes(current))
    return table


def _index_module(source: str, rel_posix: str, *, is_base: bool) -> _ParsedModule:
    try:
        tree = ast.parse(source, filename=rel_posix)
    except SyntaxError as exc:
        label = "syntax error in base file" if is_base else "syntax error"
        raise HygieneError(f"{rel_posix}:{exc.lineno or 0}: {label}") from exc

    markers, valid_escapes, op_tokens = _scan_tokens(source, rel_posix)
    module_imports = _collect_module_imports(tree)
    functions: dict[str, _FunctionRecord] = {}
    classes: dict[str, _ClassRecord] = {}
    seen_fn_counts: dict[str, int] = {}
    seen_cls_counts: dict[str, int] = {}

    def unique_key(base: str, counts: dict[str, int]) -> str:
        idx = counts.get(base, 0) + 1
        counts[base] = idx
        return base if idx == 1 else f"{base}#{idx}"

    def walk_body(
        stmts: Sequence[ast.stmt],
        prefix: str,
        *,
        in_class: bool,
        in_function: bool,
        imports: ImportTable,
    ) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if _is_overload_stub(stmt, imports):
                    continue
                if in_function:
                    raw_qual = f"{prefix}.<locals>.{stmt.name}"
                elif prefix:
                    raw_qual = f"{prefix}.{stmt.name}"
                else:
                    raw_qual = stmt.name
                qualname = unique_key(raw_qual, seen_fn_counts)
                fn_imports = _collect_scope_imports(stmt.body, imports)
                cc, nested_defs = _measure_body(stmt.body, fn_imports)
                arg_count = _count_args(stmt, is_method=in_class, imports=imports)
                sig_lines = _signature_lines(stmt, op_tokens)
                metrics = FunctionMetrics(
                    qualname=qualname,
                    lineno=stmt.lineno,
                    end_lineno=stmt.end_lineno or stmt.lineno,
                    cc=cc,
                    nested_defs=nested_defs,
                    arg_count=arg_count,
                    signature_lines=sig_lines,
                )
                functions[qualname] = _FunctionRecord(
                    node=stmt,
                    metrics=metrics,
                    is_public=not stmt.name.startswith("_"),
                    imports=fn_imports,
                )
                walk_body(stmt.body, qualname, in_class=False, in_function=True, imports=fn_imports)
            elif isinstance(stmt, ast.ClassDef):
                if in_function:
                    raw_qual = f"{prefix}.<locals>.{stmt.name}"
                elif prefix:
                    raw_qual = f"{prefix}.{stmt.name}"
                else:
                    raw_qual = stmt.name
                qualname = unique_key(raw_qual, seen_cls_counts)
                classes[qualname] = _ClassRecord(node=stmt, qualname=qualname, imports=imports)
                walk_body(stmt.body, qualname, in_class=True, in_function=False, imports=imports)
            elif isinstance(stmt, ast.If):
                walk_body(
                    stmt.body,
                    prefix,
                    in_class=in_class,
                    in_function=in_function,
                    imports=imports,
                )
                walk_body(
                    stmt.orelse,
                    prefix,
                    in_class=in_class,
                    in_function=in_function,
                    imports=imports,
                )
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith)):
                walk_body(
                    stmt.body,
                    prefix,
                    in_class=in_class,
                    in_function=in_function,
                    imports=imports,
                )
                if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                    walk_body(
                        stmt.orelse,
                        prefix,
                        in_class=in_class,
                        in_function=in_function,
                        imports=imports,
                    )
            elif isinstance(stmt, ast.Try):
                walk_body(
                    stmt.body,
                    prefix,
                    in_class=in_class,
                    in_function=in_function,
                    imports=imports,
                )
                for handler in stmt.handlers:
                    walk_body(
                        handler.body,
                        prefix,
                        in_class=in_class,
                        in_function=in_function,
                        imports=imports,
                    )
                walk_body(
                    stmt.orelse,
                    prefix,
                    in_class=in_class,
                    in_function=in_function,
                    imports=imports,
                )
                walk_body(
                    stmt.finalbody,
                    prefix,
                    in_class=in_class,
                    in_function=in_function,
                    imports=imports,
                )
            elif isinstance(stmt, ast.Match):
                for case in stmt.cases:
                    walk_body(
                        case.body,
                        prefix,
                        in_class=in_class,
                        in_function=in_function,
                        imports=imports,
                    )

    walk_body(tree.body, "", in_class=False, in_function=False, imports=module_imports)
    return _ParsedModule(
        tree=tree,
        functions=functions,
        classes=classes,
        escape_markers=markers,
        valid_escapes=valid_escapes,
    )


def _contains_isinstance(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if (
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id == "isinstance"
        ):
            return True
    return False


def _always_terminates(stmts: Sequence[ast.stmt]) -> bool:
    if not stmts:
        return False
    last = stmts[-1]
    if isinstance(last, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
        return True
    if isinstance(last, ast.If) and last.orelse:
        return _always_terminates(last.body) and _always_terminates(last.orelse)
    return False


def _find_unjustified_casts(
    rel_posix: str,
    tree: ast.Module,
    escape_markers: dict[int, frozenset[str]],
    changed_lines: frozenset[int] | None,
) -> list[Violation]:
    violations: list[Violation] = []
    module_imports = _collect_module_imports(tree)

    def is_cast_call(node: ast.Call, imports: ImportTable) -> bool:
        return imports.resolve_expr(node.func) in CAST_NAMES

    def scan_expr(node: ast.expr, imports: ImportTable, seen_isinstance: bool) -> None:
        if isinstance(node, ast.Call):
            if is_cast_call(node, imports) and not seen_isinstance:
                in_diff = changed_lines is None or node.lineno in changed_lines
                if in_diff and not _has_marker(
                    escape_markers, (node.lineno, node.lineno - 1), "type-escape"
                ):
                    violations.append(
                        Violation(
                            rel_posix,
                            node.lineno,
                            "unjustified-cast",
                            "typing.cast without prior isinstance narrowing or # type-escape",
                        )
                    )
            scan_expr(node.func, imports, seen_isinstance)
            for arg in node.args:
                scan_expr(arg, imports, seen_isinstance)
            for kw in node.keywords:
                scan_expr(kw.value, imports, seen_isinstance)
        elif isinstance(node, ast.IfExp):
            scan_expr(node.test, imports, seen_isinstance)
            body_seen = seen_isinstance or _contains_isinstance(node.test)
            scan_expr(node.body, imports, body_seen)
            scan_expr(node.orelse, imports, seen_isinstance)
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            running_seen = seen_isinstance
            for val in node.values:
                scan_expr(val, imports, running_seen)
                if _contains_isinstance(val):
                    running_seen = True
        elif isinstance(node, ast.Lambda):
            scan_expr(node.body, imports, False)
        else:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.expr):
                    scan_expr(child, imports, seen_isinstance)

    def scan_block(
        stmts: Sequence[ast.stmt],
        imports: ImportTable,
        seen_isinstance: bool,
    ) -> bool:
        current_seen = seen_isinstance
        for stmt in stmts:
            if isinstance(stmt, ast.Import):
                imports.record_import(stmt)
            elif isinstance(stmt, ast.ImportFrom):
                imports.record_import_from(stmt)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_imports = imports.copy()
                scan_block(stmt.body, fn_imports, False)
            elif isinstance(stmt, ast.ClassDef):
                scan_block(stmt.body, imports.copy(), False)
            elif isinstance(stmt, ast.Assert):
                scan_expr(stmt.test, imports, current_seen)
                if stmt.msg is not None:
                    scan_expr(stmt.msg, imports, current_seen)
                if _contains_isinstance(stmt.test):
                    current_seen = True
            elif isinstance(stmt, ast.If):
                scan_expr(stmt.test, imports, current_seen)
                test_has = _contains_isinstance(stmt.test)
                scan_block(stmt.body, imports, current_seen or test_has)
                scan_block(stmt.orelse, imports, current_seen)
                if test_has and _always_terminates(stmt.body):
                    current_seen = True
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                scan_expr(stmt.iter, imports, current_seen)
                scan_block(stmt.body, imports, current_seen)
                scan_block(stmt.orelse, imports, current_seen)
            elif isinstance(stmt, ast.While):
                scan_expr(stmt.test, imports, current_seen)
                scan_block(stmt.body, imports, current_seen or _contains_isinstance(stmt.test))
                scan_block(stmt.orelse, imports, current_seen)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    scan_expr(item.context_expr, imports, current_seen)
                scan_block(stmt.body, imports, current_seen)
            elif isinstance(stmt, ast.Try):
                scan_block(stmt.body, imports, current_seen)
                for handler in stmt.handlers:
                    scan_block(handler.body, imports, current_seen)
                scan_block(stmt.orelse, imports, current_seen)
                scan_block(stmt.finalbody, imports, current_seen)
            elif isinstance(stmt, ast.Match):
                scan_expr(stmt.subject, imports, current_seen)
                for case in stmt.cases:
                    scan_block(case.body, imports, current_seen)
            else:
                for child in ast.iter_child_nodes(stmt):
                    if isinstance(child, ast.expr):
                        scan_expr(child, imports, current_seen)
        return current_seen

    scan_block(tree.body, module_imports, False)
    return violations


def _is_opaque_annotation(node: ast.expr, imports: ImportTable) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            parsed = ast.parse(node.value, mode="eval")
        except SyntaxError:
            return False
        return _is_opaque_annotation(parsed.body, imports)

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _is_opaque_annotation(node.left, imports) or _is_opaque_annotation(
            node.right, imports
        )

    if isinstance(node, ast.Tuple):
        return any(_is_opaque_annotation(elt, imports) for elt in node.elts)

    if isinstance(node, ast.Subscript):
        base_name = imports.resolve_expr(node.value)
        if (
            base_name in OPAQUE_CONTAINERS
            and isinstance(node.slice, ast.Tuple)
            and len(node.slice.elts) == 2
        ):
            key_name = imports.resolve_expr(node.slice.elts[0])
            val_name = imports.resolve_expr(node.slice.elts[1])
            if key_name in OPAQUE_KEYS and val_name in OPAQUE_VALUES:
                return True
        if base_name in WRAPPER_BASES:
            return _is_opaque_annotation(node.slice, imports)
    return False


def _find_opaque_dict_boundaries(
    rel_posix: str,
    current: _ParsedModule,
    base_functions: set[str],
    changed_lines: frozenset[int] | None,
) -> list[Violation]:
    violations: list[Violation] = []
    for qualname, record in current.functions.items():
        if not record.is_public:
            continue
        is_new = qualname not in base_functions
        sig_changed = (
            changed_lines is None or is_new or bool(record.metrics.signature_lines & changed_lines)
        )
        if not sig_changed:
            continue
        fn = record.node
        annotations: list[ast.expr] = []
        all_args = [
            *fn.args.posonlyargs,
            *fn.args.args,
            *fn.args.kwonlyargs,
        ]
        if fn.args.vararg is not None:
            all_args.append(fn.args.vararg)
        if fn.args.kwarg is not None:
            all_args.append(fn.args.kwarg)
        for arg in all_args:
            if arg.annotation is not None:
                annotations.append(arg.annotation)
        if fn.returns is not None:
            annotations.append(fn.returns)

        for ann in annotations:
            if not _is_opaque_annotation(ann, record.imports):
                continue
            ann_line = ann.lineno or fn.lineno
            if _has_marker(
                current.escape_markers,
                (ann_line, ann_line - 1, fn.lineno, fn.lineno - 1),
                "type-escape",
            ):
                continue
            violations.append(
                Violation(
                    rel_posix,
                    ann_line,
                    "opaque-dict-boundary",
                    "public signature exposes opaque mapping type; "
                    "use TypedDict/dataclass or # type-escape",
                )
            )
            break
    return violations


def _is_internal_import(
    stmt: ast.Import | ast.ImportFrom,
    internal_roots: frozenset[str],
) -> bool:
    if isinstance(stmt, ast.ImportFrom):
        if stmt.level > 0:
            return True
        if not stmt.module:
            return False
        top = stmt.module.split(".")[0]
        return top in internal_roots and top not in sys.stdlib_module_names
    for alias in stmt.names:
        top = alias.name.split(".")[0]
        if top in internal_roots and top not in sys.stdlib_module_names:
            return True
    return False


def _find_cycle_hiding_imports(
    rel_posix: str,
    tree: ast.Module,
    escape_markers: dict[int, frozenset[str]],
    changed_lines: frozenset[int] | None,
    internal_roots: frozenset[str],
) -> list[Violation]:
    violations: list[Violation] = []
    module_imports = _collect_module_imports(tree)

    def walk_stmts(
        stmts: Sequence[ast.stmt],
        *,
        in_function: bool,
        in_type_checking: bool,
        imports: ImportTable,
    ) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                if in_function and not in_type_checking:
                    in_diff = changed_lines is None or stmt.lineno in changed_lines
                    if (
                        in_diff
                        and _is_internal_import(stmt, internal_roots)
                        and not _has_marker(
                            escape_markers, (stmt.lineno, stmt.lineno - 1), "lazy-import"
                        )
                    ):
                        violations.append(
                            Violation(
                                rel_posix,
                                stmt.lineno,
                                "cycle-hiding-import",
                                "internal import inside function body; "
                                "move to top or add # lazy-import",
                            )
                        )
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk_stmts(
                    stmt.body,
                    in_function=True,
                    in_type_checking=in_type_checking,
                    imports=imports,
                )
            elif isinstance(stmt, ast.ClassDef):
                walk_stmts(
                    stmt.body,
                    in_function=in_function,
                    in_type_checking=in_type_checking,
                    imports=imports,
                )
            elif isinstance(stmt, ast.If):
                guard_tc = in_type_checking or _is_type_checking_guard(stmt.test, imports)
                walk_stmts(
                    stmt.body,
                    in_function=in_function,
                    in_type_checking=guard_tc,
                    imports=imports,
                )
                walk_stmts(
                    stmt.orelse,
                    in_function=in_function,
                    in_type_checking=in_type_checking,
                    imports=imports,
                )
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith)):
                walk_stmts(
                    stmt.body,
                    in_function=in_function,
                    in_type_checking=in_type_checking,
                    imports=imports,
                )
                if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                    walk_stmts(
                        stmt.orelse,
                        in_function=in_function,
                        in_type_checking=in_type_checking,
                        imports=imports,
                    )
            elif isinstance(stmt, ast.Try):
                walk_stmts(
                    stmt.body,
                    in_function=in_function,
                    in_type_checking=in_type_checking,
                    imports=imports,
                )
                for handler in stmt.handlers:
                    walk_stmts(
                        handler.body,
                        in_function=in_function,
                        in_type_checking=in_type_checking,
                        imports=imports,
                    )
                walk_stmts(
                    stmt.orelse,
                    in_function=in_function,
                    in_type_checking=in_type_checking,
                    imports=imports,
                )
                walk_stmts(
                    stmt.finalbody,
                    in_function=in_function,
                    in_type_checking=in_type_checking,
                    imports=imports,
                )
            elif isinstance(stmt, ast.Match):
                for case in stmt.cases:
                    walk_stmts(
                        case.body,
                        in_function=in_function,
                        in_type_checking=in_type_checking,
                        imports=imports,
                    )

    walk_stmts(tree.body, in_function=False, in_type_checking=False, imports=module_imports)
    return violations


def _find_function_ratchets(
    rel_posix: str,
    current_functions: dict[str, _FunctionRecord],
    base_functions: dict[str, _FunctionRecord],
) -> list[Violation]:
    violations: list[Violation] = []
    for qualname, record in current_functions.items():
        cur = record.metrics
        base_rec = base_functions.get(qualname)
        if base_rec is None:
            if cur.cc > MAX_CC:
                violations.append(
                    Violation(
                        rel_posix,
                        cur.lineno,
                        "function-complexity-ratchet",
                        f"new function has CC={cur.cc} (max {MAX_CC}); extract cohesive helper",
                    )
                )
            if cur.nested_defs > MAX_NESTED_DEFS:
                violations.append(
                    Violation(
                        rel_posix,
                        cur.lineno,
                        "function-complexity-ratchet",
                        f"new function has nested_defs={cur.nested_defs} "
                        f"(max {MAX_NESTED_DEFS}); extract helper",
                    )
                )
            if cur.arg_count > MAX_ARGS:
                violations.append(
                    Violation(
                        rel_posix,
                        cur.lineno,
                        "function-args-ratchet",
                        f"new function has {cur.arg_count} parameters "
                        f"(max {MAX_ARGS}); group into a dataclass",
                    )
                )
        else:
            prev = base_rec.metrics
            if cur.cc > MAX_CC and cur.cc > prev.cc:
                violations.append(
                    Violation(
                        rel_posix,
                        cur.lineno,
                        "function-complexity-ratchet",
                        f"legacy function CC increased {prev.cc} -> {cur.cc} "
                        f"(max {MAX_CC}); extract helper",
                    )
                )
            if cur.nested_defs > MAX_NESTED_DEFS and cur.nested_defs > prev.nested_defs:
                violations.append(
                    Violation(
                        rel_posix,
                        cur.lineno,
                        "function-complexity-ratchet",
                        f"legacy function nested_defs increased "
                        f"{prev.nested_defs} -> {cur.nested_defs} (max {MAX_NESTED_DEFS})",
                    )
                )
            if cur.arg_count > MAX_ARGS and cur.arg_count > prev.arg_count:
                violations.append(
                    Violation(
                        rel_posix,
                        cur.lineno,
                        "function-args-ratchet",
                        f"legacy function parameters increased "
                        f"{prev.arg_count} -> {cur.arg_count} (max {MAX_ARGS})",
                    )
                )
    return violations


def _is_dunder(name: str) -> bool:
    return name.startswith("__") and name.endswith("__") and len(name) > 4


def _inherits_protocol(node: ast.ClassDef, imports: ImportTable) -> bool:
    for base in node.bases:
        target = base.value if isinstance(base, ast.Subscript) else base
        if imports.resolve_expr(target) in PROTOCOL_NAMES:
            return True
    return False


def _find_private_port_protocols(
    rel_posix: str,
    current: _ParsedModule,
    base_classes: set[str],
) -> list[Violation]:
    violations: list[Violation] = []
    for qualname, record in current.classes.items():
        if qualname in base_classes:
            continue
        cls = record.node
        if not cls.name.startswith("_") or _is_dunder(cls.name):
            continue
        if not (
            cls.name.endswith(PRIVATE_CONTRACT_SUFFIXES) or _inherits_protocol(cls, record.imports)
        ):
            continue
        if _has_marker(current.escape_markers, (cls.lineno, cls.lineno - 1), "type-escape"):
            continue
        violations.append(
            Violation(
                rel_posix,
                cls.lineno,
                "private-port-protocol",
                "private Protocol/Port/Repository class duplicates a contract; "
                "promote or add # type-escape",
            )
        )
    return violations


def analyze_source(
    rel_posix: str,
    current_src: str,
    *,
    base_src: str | None,
    changed_lines: frozenset[int] | None,
    internal_roots: frozenset[str],
) -> AnalysisResult:
    """Run all 6 AST hygiene rules on one production Python module."""
    current = _index_module(current_src, rel_posix, is_base=False)
    base = _index_module(base_src, rel_posix, is_base=True) if base_src is not None else None
    base_functions: dict[str, _FunctionRecord] = base.functions if base is not None else {}
    base_classes: set[str] = set(base.classes.keys()) if base is not None else set()

    violations: list[Violation] = []
    violations.extend(
        _find_unjustified_casts(rel_posix, current.tree, current.escape_markers, changed_lines)
    )
    violations.extend(
        _find_opaque_dict_boundaries(rel_posix, current, set(base_functions.keys()), changed_lines)
    )
    violations.extend(
        _find_cycle_hiding_imports(
            rel_posix, current.tree, current.escape_markers, changed_lines, internal_roots
        )
    )
    violations.extend(_find_function_ratchets(rel_posix, current.functions, base_functions))
    violations.extend(_find_private_port_protocols(rel_posix, current, base_classes))
    violations.sort(key=lambda v: (v.line, v.rule, v.detail))
    return AnalysisResult(violations=tuple(violations), valid_escapes=current.valid_escapes)


def _discover_production_files(root: Path, scan_paths: Sequence[Path]) -> list[tuple[Path, str]]:
    root_resolved = root.resolve()
    collected: dict[str, Path] = {}
    for target in scan_paths:
        if target.is_file():
            try:
                rel = target.resolve().relative_to(root_resolved).as_posix()
            except ValueError as exc:
                raise HygieneError("path escapes repository root") from exc
            if is_production_py(rel):
                collected[rel] = target
            continue
        for dirpath, dirnames, filenames in os.walk(target, followlinks=False):
            base = Path(dirpath)
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d not in EXCLUDED_DIRS
                and d not in EXCLUDED_SCOPE_DIRS
                and not (base / d).is_symlink()
                and not (base / d / ".git").exists()
            )
            for name in sorted(filenames):
                if not name.endswith(".py"):
                    continue
                candidate = base / name
                if candidate.is_symlink():
                    continue
                try:
                    rel = candidate.resolve().relative_to(root_resolved).as_posix()
                except ValueError:
                    continue
                if is_production_py(rel):
                    collected[rel] = candidate
    return [(collected[rel], rel) for rel in sorted(collected)]


def _validate_cli_paths(root: Path, raw_paths: Sequence[str]) -> list[Path]:
    root_resolved = root.resolve()
    resolved_targets: list[Path] = []
    for raw in raw_paths:
        if not raw or "\x00" in raw:
            raise HygieneError("invalid path argument")
        raw_path = Path(raw)
        candidate = raw_path if raw_path.is_absolute() else root / raw_path
        try:
            resolved = candidate.resolve()
            resolved.relative_to(root_resolved)
        except (OSError, ValueError) as exc:
            raise HygieneError("path escapes repository root") from exc
        if not resolved.exists():
            raise HygieneError(f"path does not exist: {raw}")
        resolved_targets.append(resolved)
    return resolved_targets


def _validate_report_path(root: Path, raw_path: str) -> Path:
    if not raw_path or "\x00" in raw_path:
        raise HygieneError("invalid --emit-sensor-report path")
    candidate_raw = Path(raw_path)
    out = candidate_raw if candidate_raw.is_absolute() else root / candidate_raw
    if out.is_symlink():
        raise HygieneError("--emit-sensor-report path must not be a symlink")
    if not candidate_raw.is_absolute():
        root_resolved = root.resolve()
        try:
            out.parent.resolve().relative_to(root_resolved)
            out.resolve().relative_to(root_resolved)
        except (OSError, ValueError) as exc:
            raise HygieneError("--emit-sensor-report path escapes repository root") from exc
    if out.exists() and out.is_dir():
        raise HygieneError("--emit-sensor-report path must be a file")
    return out


def write_sensor_report(path: Path, violations: Sequence[Violation], exceptions: int) -> None:
    """Write closed-schema JSON sensor report atomically (<= 1 MiB, UTF-8)."""
    if path.is_symlink():
        raise HygieneError("--emit-sensor-report path must not be a symlink")
    by_rule: dict[str, int] = {}
    for violation in violations:
        by_rule[violation.rule] = by_rule.get(violation.rule, 0) + 1
    payload = {
        "by_rule": dict(sorted(by_rule.items())),
        "exceptions": max(0, exceptions),
        "source": SENSOR_SOURCE,
    }
    encoded = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if len(encoded) > MAX_SENSOR_REPORT_BYTES:
        raise HygieneError("sensor report exceeds 1 MiB limit")

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".py-code-hygiene-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, path)
    except OSError as exc:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise HygieneError("failed to write sensor report") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Differential AST hygiene gate for production Python code."
    )
    parser.add_argument(
        "--base-ref",
        default=None,
        metavar="REF",
        help="Git base reference for differential ratchet mode.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Scan all production Python files instead of only the Git diff.",
    )
    parser.add_argument(
        "--emit-sensor-report",
        default=None,
        metavar="PATH",
        help="Write a closed-schema JSON sensor report (<= 1 MiB).",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Optional explicit files or directories inside the repository root.",
    )
    return parser


def main(argv: Sequence[str] | None = None, root: Path | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2

    repo = find_root() if root is None else root.resolve()
    try:
        report_path = (
            _validate_report_path(repo, str(args.emit_sensor_report))
            if args.emit_sensor_report is not None
            else None
        )
        cli_targets = _validate_cli_paths(repo, list(args.paths)) if args.paths else []
        internal_roots = discover_internal_roots(repo)

        violations: list[Violation] = []
        valid_escapes = 0

        if args.all or (cli_targets and args.base_ref is None):
            scan_roots = cli_targets if cli_targets else [repo]
            files = _discover_production_files(repo, scan_roots)
            for abs_path, rel_posix in files:
                src = _read_current_source(abs_path, rel_posix)
                res = analyze_source(
                    rel_posix,
                    src,
                    base_src=None,
                    changed_lines=None,
                    internal_roots=internal_roots,
                )
                violations.extend(res.violations)
                valid_escapes += res.valid_escapes
        else:
            base_sha = resolve_base_ref(repo, args.base_ref)
            if base_sha is None:
                if report_path is not None:
                    write_sensor_report(report_path, (), 0)
                print("PY-CODE-HYGIENE PASSED: no comparable Git base.")
                return 0
            diff_targets = collect_diff_targets(repo, base_sha)
            allowed_rels: set[str] | None = None
            if cli_targets:
                allowed_rels = {rel for _, rel in _discover_production_files(repo, cli_targets)}
            for rel_posix, target in diff_targets.items():
                if allowed_rels is not None and rel_posix not in allowed_rels:
                    continue
                abs_path = repo / rel_posix
                if not abs_path.is_file() or abs_path.is_symlink():
                    continue
                current_src = _read_current_source(abs_path, rel_posix)
                base_src = (
                    _read_base_source(repo, base_sha, target.base_rel_posix)
                    if target.base_rel_posix is not None
                    else None
                )
                res = analyze_source(
                    rel_posix,
                    current_src,
                    base_src=base_src,
                    changed_lines=target.changed_lines,
                    internal_roots=internal_roots,
                )
                violations.extend(res.violations)
                valid_escapes += res.valid_escapes

        violations.sort(key=lambda v: (v.path, v.line, v.rule, v.detail))
        if report_path is not None:
            write_sensor_report(report_path, violations, valid_escapes)
    except HygieneError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not violations:
        print("PY-CODE-HYGIENE PASSED")
        return 0
    for violation in violations:
        print(violation.render())
    return 1


if __name__ == "__main__":
    sys.exit(main())
