"""Static AST/text security gate for web-bff repositories (stdlib-only)."""

from __future__ import annotations

import argparse
import ast
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

TEST_EXCLUDED_DIRS = frozenset({"tests", "test", "__tests__"})
EXCLUDED_DIRS = (
    frozenset(
        {
            ".git",
            ".venv",
            "venv",
            "node_modules",
            "__pycache__",
            ".pytest_cache",
            ".ruff_cache",
            ".mypy_cache",
            ".harness",
            "dist",
            "build",
            ".next",
            "coverage",
        }
    )
    | TEST_EXCLUDED_DIRS
)
PYTHON_EXTS = frozenset({".py"})
WEB_EXTS = frozenset({".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"})

_AUTH_COOKIE_RE = re.compile(
    r"(?:session|auth|token|access_token|refresh_token|(?:^|[_-])sid(?:$|[_-]))",
    re.IGNORECASE,
)
_JWT_STORAGE_KEY_RE = re.compile(
    r"(?:access_token|refresh_token|id_token|jwt|token)",
    re.IGNORECASE,
)
_STORAGE_CALL_RE = re.compile(
    r"\b(?:localStorage|sessionStorage)\s*\.\s*setItem\s*\(\s*(['\"`])([^'\"`\r\n]+)\1"
)
_JS_CSRF_FALSE_RE = re.compile(r"\bcsrf\s*:\s*false\b")
_JS_COOKIE_CALL_RE = re.compile(
    r"(?:\b(?:res|reply|c|ctx|response)\s*\.\s*(?:cookie|setCookie)"
    r"|\bcookies\s*(?:\(\s*\))?\s*\.\s*set"
    r"|\bsetCookie)\s*\("
)
_JS_OBJ_NAME_RE = re.compile(r"\bname\s*:\s*(['\"])([^'\"\r\n]+)\1")
_JS_HTTPONLY_RE = re.compile(r"\bhttponly\s*:\s*([A-Za-z_]\w*)", re.IGNORECASE)
_JS_SECURE_RE = re.compile(r"\bsecure\s*:\s*([A-Za-z_]\w*)", re.IGNORECASE)
_JS_SAMESITE_NONE_RE = re.compile(r"\bsamesite\s*:\s*(['\"])none\1", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Finding:
    path: str
    line: int
    rule: str
    message: str

    def format(self) -> str:
        return f"{self.path}:{self.line} [{self.rule}] {self.message}"


def _is_auth_cookie_name(name: str) -> bool:
    return bool(_AUTH_COOKIE_RE.search(name))


def _is_sensitive_storage_key(key: str) -> bool:
    return bool(_JWT_STORAGE_KEY_RE.search(key))


def _is_test_path(parts: tuple[str, ...]) -> bool:
    if not parts:
        return False
    if any(part in TEST_EXCLUDED_DIRS for part in parts[:-1]):
        return True
    name_lower = parts[-1].lower()
    if name_lower.endswith(".py"):
        return (
            name_lower.startswith("test_")
            or name_lower.endswith("_test.py")
            or name_lower == "conftest.py"
        )
    return ".test." in name_lower or ".spec." in name_lower


def _relative_display(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _iter_source_files(root: Path) -> list[Path]:
    root_resolved = root.resolve()
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root_resolved):
        current = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames if d not in EXCLUDED_DIRS and not (current / d / ".git").exists()
        )
        for filename in sorted(filenames):
            candidate = current / filename
            if candidate.suffix.lower() not in PYTHON_EXTS | WEB_EXTS:
                continue
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if not resolved.is_relative_to(root_resolved):
                continue
            rel_parts = resolved.relative_to(root_resolved).parts
            if _is_test_path(rel_parts):
                continue
            files.append(resolved)
    return files


def _collect_targets(root: Path, raw_paths: Sequence[Path]) -> list[Path]:
    root_resolved = root.resolve()
    if not raw_paths:
        return _iter_source_files(root_resolved)
    collected: list[Path] = []
    for item in raw_paths:
        candidate = item if item.is_absolute() else root_resolved / item
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if not resolved.is_relative_to(root_resolved):
            continue
        rel_parts = resolved.relative_to(root_resolved).parts
        if any(part in EXCLUDED_DIRS for part in rel_parts) or _is_test_path(rel_parts):
            continue
        if resolved.is_file() and resolved.suffix.lower() in PYTHON_EXTS | WEB_EXTS:
            collected.append(resolved)
        elif resolved.is_dir():
            for sub in _iter_source_files(resolved):
                if not _is_test_path(sub.relative_to(root_resolved).parts):
                    collected.append(sub)
    return collected


def _str_constant(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _bool_constant(node: ast.expr | None) -> bool | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return node.value
    return None


def _is_csrf_exempt_expr(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id == "csrf_exempt"
    if isinstance(node, ast.Attribute):
        return node.attr == "csrf_exempt"
    if isinstance(node, ast.Call):
        return _is_csrf_exempt_expr(node.func)
    return False


def _is_python_cookie_call(func: ast.expr) -> bool:
    if isinstance(func, ast.Name):
        return func.id in {"set_cookie", "set_signed_cookie"}
    if isinstance(func, ast.Attribute):
        if func.attr in {"set_cookie", "set_signed_cookie"}:
            return True
        if func.attr == "set" and isinstance(func.value, ast.Name):
            return "cookie" in func.value.id.lower()
        if func.attr == "set" and isinstance(func.value, ast.Attribute):
            return "cookie" in func.value.attr.lower()
    return False


class _PythonBffVisitor(ast.NodeVisitor):
    def __init__(self, display_path: str) -> None:
        self.display_path = display_path
        self.findings: list[Finding] = []

    def _add(self, line: int, rule: str, message: str) -> None:
        self.findings.append(Finding(self.display_path, line, rule, message))

    def _check_decorators(self, decorators: Sequence[ast.expr]) -> None:
        for dec in decorators:
            if _is_csrf_exempt_expr(dec):
                self._add(
                    dec.lineno, "BFF-CSRF-DISABLED", "CSRF exempt decorator disables protection."
                )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._check_decorators(node.decorator_list)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._check_decorators(node.decorator_list)
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._check_decorators(node.decorator_list)
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        if _bool_constant(node.value) is False:
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "WTF_CSRF_ENABLED":
                    self._add(
                        node.lineno,
                        "BFF-CSRF-DISABLED",
                        "WTF_CSRF_ENABLED = False disables CSRF protection.",
                    )
                elif (
                    isinstance(target, ast.Subscript)
                    and _str_constant(target.slice) == "WTF_CSRF_ENABLED"
                ):
                    self._add(
                        node.lineno,
                        "BFF-CSRF-DISABLED",
                        "WTF_CSRF_ENABLED disabled in config.",
                    )
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if (
            isinstance(node.target, ast.Name)
            and node.target.id == "WTF_CSRF_ENABLED"
            and _bool_constant(node.value) is False
        ):
            self._add(
                node.lineno,
                "BFF-CSRF-DISABLED",
                "WTF_CSRF_ENABLED = False disables CSRF protection.",
            )
        self.generic_visit(node)

    def visit_Dict(self, node: ast.Dict) -> None:
        for key, value in zip(node.keys, node.values, strict=True):
            if _str_constant(key) == "WTF_CSRF_ENABLED" and _bool_constant(value) is False:
                self._add(
                    key.lineno if key is not None else node.lineno,
                    "BFF-CSRF-DISABLED",
                    "WTF_CSRF_ENABLED disabled in config dictionary.",
                )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if _is_csrf_exempt_expr(node.func):
            self._add(node.lineno, "BFF-CSRF-DISABLED", "csrf_exempt() disables CSRF protection.")

        for kw in node.keywords:
            if kw.arg in {"csrf", "csrf_protect"} and _bool_constant(kw.value) is False:
                self._add(
                    node.lineno,
                    "BFF-CSRF-DISABLED",
                    f"{kw.arg}=False disables CSRF protection.",
                )

        if _is_python_cookie_call(node.func):
            self._inspect_cookie_call(node)

        self.generic_visit(node)

    def _inspect_cookie_call(self, node: ast.Call) -> None:
        kw_map: dict[str, ast.expr] = {}
        has_star_kwargs = False
        for kw in node.keywords:
            if kw.arg is None:
                has_star_kwargs = True
            else:
                kw_map[kw.arg.lower()] = kw.value

        cookie_name = _str_constant(kw_map.get("key") or kw_map.get("name"))
        if cookie_name is None and node.args:
            cookie_name = _str_constant(node.args[0])

        if (
            cookie_name is not None
            and _is_auth_cookie_name(cookie_name)
            and not cookie_name.startswith("__Host-")
        ):
            self._add(
                node.lineno,
                "BFF-COOKIE-PREFIX",
                f"Auth/session cookie '{cookie_name}' must use the '__Host-' prefix.",
            )

        httponly_expr = kw_map.get("httponly")
        secure_expr = kw_map.get("secure")
        samesite_expr = kw_map.get("samesite")

        httponly_val = _bool_constant(httponly_expr)
        secure_val = _bool_constant(secure_expr)
        samesite_val = _str_constant(samesite_expr)

        flag_issues: list[str] = []
        if httponly_expr is None:
            if not has_star_kwargs:
                flag_issues.append("missing httponly=True")
        elif httponly_val is False:
            flag_issues.append("httponly=False")

        if secure_expr is None:
            if not has_star_kwargs:
                flag_issues.append("missing secure=True")
        elif secure_val is False:
            flag_issues.append("secure=False")

        if (
            samesite_val is not None
            and samesite_val.lower() == "none"
            and secure_val is not True
            and "missing secure=True" not in flag_issues
            and "secure=False" not in flag_issues
        ):
            flag_issues.append("samesite='none' requires secure=True")

        if flag_issues:
            self._add(
                node.lineno,
                "BFF-COOKIE-FLAGS",
                "Insecure cookie flags: " + ", ".join(flag_issues) + ".",
            )


def _scan_python_text(source: str, display_path: str) -> list[Finding]:
    try:
        tree = ast.parse(source, filename=display_path)
    except SyntaxError as exc:
        return [
            Finding(
                display_path,
                exc.lineno or 1,
                "BFF-SYNTAX",
                f"Could not parse Python file: {exc.msg}",
            )
        ]
    visitor = _PythonBffVisitor(display_path)
    visitor.visit(tree)
    return visitor.findings


def _strip_js_comments(source: str, *, mask_strings: bool = False) -> str:
    """Replace JS/TS comments with spaces preserving newlines and line numbers."""
    out: list[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            out.append(quote)
            i += 1
            escaped = False
            while i < n:
                cur = source[i]
                if escaped:
                    out.append(cur if not mask_strings else ("\n" if cur == "\n" else " "))
                    escaped = False
                    i += 1
                    continue
                if cur == "\\":
                    out.append(cur if not mask_strings else " ")
                    escaped = True
                    i += 1
                    continue
                if cur == quote:
                    out.append(quote)
                    i += 1
                    break
                out.append(cur if not mask_strings else ("\n" if cur == "\n" else " "))
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_balanced_parens(text: str, open_idx: int) -> str | None:
    depth = 0
    i = open_idx
    n = len(text)
    in_quote: str | None = None
    escaped = False
    while i < n:
        ch = text[i]
        if in_quote is not None:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : i]
        i += 1
    return None


def _split_top_level_args(arg_text: str) -> list[str]:
    args: list[str] = []
    current: list[str] = []
    paren = 0
    brace = 0
    bracket = 0
    in_quote: str | None = None
    escaped = False
    for ch in arg_text:
        if in_quote is not None:
            current.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"', "`"):
            in_quote = ch
            current.append(ch)
            continue
        if ch == "(":
            paren += 1
        elif ch == ")":
            paren = max(0, paren - 1)
        elif ch == "{":
            brace += 1
        elif ch == "}":
            brace = max(0, brace - 1)
        elif ch == "[":
            bracket += 1
        elif ch == "]":
            bracket = max(0, bracket - 1)
        elif ch == "," and paren == 0 and brace == 0 and bracket == 0:
            item = "".join(current).strip()
            if item:
                args.append(item)
            current.clear()
            continue
        current.append(ch)
    tail = "".join(current).strip()
    if tail:
        args.append(tail)
    return args


def _unquote_js_literal(arg: str) -> str | None:
    stripped = arg.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ("'", '"'):
        return stripped[1:-1]
    return None


def _scan_web_text(source: str, display_path: str) -> list[Finding]:
    findings: list[Finding] = []
    clean = _strip_js_comments(source, mask_strings=False)
    masked = _strip_js_comments(source, mask_strings=True)

    for match in _STORAGE_CALL_RE.finditer(clean):
        key = match.group(2)
        if _is_sensitive_storage_key(key):
            line = clean[: match.start()].count("\n") + 1
            findings.append(
                Finding(
                    display_path,
                    line,
                    "BFF-JWT-STORAGE",
                    f"Sensitive token key '{key}' must not be stored in Web Storage.",
                )
            )

    for match in _JS_CSRF_FALSE_RE.finditer(masked):
        line = masked[: match.start()].count("\n") + 1
        findings.append(
            Finding(
                display_path,
                line,
                "BFF-CSRF-DISABLED",
                "Explicit `csrf: false` disables CSRF protection.",
            )
        )

    for match in _JS_COOKIE_CALL_RE.finditer(clean):
        open_idx = match.end() - 1
        inner = _extract_balanced_parens(clean, open_idx)
        if inner is None:
            continue
        line = clean[: match.start()].count("\n") + 1
        args = _split_top_level_args(inner)
        if not args:
            continue

        cookie_name: str | None = None
        options_obj: str | None = None
        has_dynamic_options = False

        if args[0].startswith("{"):
            options_obj = args[0]
            name_match = _JS_OBJ_NAME_RE.search(options_obj)
            if name_match is not None:
                cookie_name = name_match.group(2)
        else:
            arg0_str = _unquote_js_literal(args[0])
            if arg0_str is not None:
                cookie_name = arg0_str
                if len(args) >= 3:
                    if args[2].startswith("{"):
                        options_obj = args[2]
                    else:
                        has_dynamic_options = True
            elif len(args) >= 2:
                arg1_str = _unquote_js_literal(args[1])
                if arg1_str is not None:
                    cookie_name = arg1_str
                if len(args) >= 4:
                    if args[3].startswith("{"):
                        options_obj = args[3]
                    else:
                        has_dynamic_options = True

        if (
            cookie_name is not None
            and _is_auth_cookie_name(cookie_name)
            and not cookie_name.startswith("__Host-")
        ):
            findings.append(
                Finding(
                    display_path,
                    line,
                    "BFF-COOKIE-PREFIX",
                    f"Auth/session cookie '{cookie_name}' must use the '__Host-' prefix.",
                )
            )

        if options_obj is not None:
            has_spread = "..." in _strip_js_comments(options_obj, mask_strings=True)
            httponly_match = _JS_HTTPONLY_RE.search(options_obj)
            secure_match = _JS_SECURE_RE.search(options_obj)
            samesite_none = _JS_SAMESITE_NONE_RE.search(options_obj) is not None

            httponly_val = httponly_match.group(1).lower() if httponly_match else None
            secure_val = secure_match.group(1).lower() if secure_match else None

            flag_issues: list[str] = []
            if httponly_val is None:
                if not has_spread:
                    flag_issues.append("missing httpOnly: true")
            elif httponly_val == "false":
                flag_issues.append("httpOnly: false")

            if secure_val is None:
                if not has_spread:
                    flag_issues.append("missing secure: true")
            elif secure_val == "false":
                flag_issues.append("secure: false")

            if (
                samesite_none
                and secure_val != "true"
                and "missing secure: true" not in flag_issues
                and "secure: false" not in flag_issues
            ):
                flag_issues.append("sameSite: 'none' requires secure: true")

            if flag_issues:
                findings.append(
                    Finding(
                        display_path,
                        line,
                        "BFF-COOKIE-FLAGS",
                        "Insecure cookie flags: " + ", ".join(flag_issues) + ".",
                    )
                )
        elif not has_dynamic_options:
            findings.append(
                Finding(
                    display_path,
                    line,
                    "BFF-COOKIE-FLAGS",
                    "Insecure cookie flags: missing options object with httpOnly and secure.",
                )
            )

    return findings


def scan_file(path: Path, *, display_path: str | None = None) -> list[Finding]:
    """Scan a single `.py` or JS/TS file for BFF security violations."""
    shown = display_path if display_path is not None else path.as_posix()
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() in PYTHON_EXTS:
        return _scan_python_text(text, shown)
    return _scan_web_text(text, shown)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Static security checks for web-bff boundaries.")
    parser.add_argument("paths", nargs="*", type=Path, help="Target files or directories.")
    parser.add_argument("--root", type=Path, default=None, help="Repository root directory.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2

    root = (args.root or Path.cwd()).resolve()
    targets = _collect_targets(root, args.paths)
    findings: list[Finding] = []
    had_error = False

    for target in targets:
        rel = _relative_display(target, root)
        try:
            findings.extend(scan_file(target, display_path=rel))
        except (OSError, UnicodeDecodeError) as exc:
            print(f"ERROR: {rel}: cannot read file ({type(exc).__name__})", file=sys.stderr)
            had_error = True

    for finding in findings:
        print(finding.format())

    if had_error or findings:
        return 1

    print(f"BFF SECURITY CHECK PASSED: {len(targets)} file(s) checked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
