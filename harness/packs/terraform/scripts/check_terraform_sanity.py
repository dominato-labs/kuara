"""Static sanity gate for Terraform/OpenTofu (.tf/.tofu) files (stdlib-only)."""

from __future__ import annotations

import argparse
import os
import re
import shutil

# Bandit B404: executes optional PATH linters (tflint/trivy) with explicit argv and shell=False.
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

IGNORE_DIRS = frozenset({".git", ".terraform"})
TERRAFORM_SUFFIXES = frozenset({".tf", ".tofu"})
EXTERNAL_LINTER_TIMEOUT = 60

_IGNORE_MARKER_RE = re.compile(r"#\s*tf-sanity:\s*ignore\s+(?=.*\w)\S")

_TF001_AZUREAD_RE = re.compile(
    r"\b(?:azuread_application_password"
    r"|azuread_service_principal_password"
    r"|azuread_application_certificate"
    r"|azuread_service_principal_certificate)\b"
)
_TF001_RANDOM_PW_RE = re.compile(r'\bresource\s+"random_password"')
_TF002_REMOTE_STATE_RE = re.compile(r'\bdata\s+"terraform_remote_state"')
_TF003_ANY_CIDR_RE = re.compile(r"0\.0\.0\.0/0")
_TF003_IPV4_RE = re.compile(r"\bipv4_enabled\s*=\s*true\b")
_TF003_PUBLIC_IAM_RE = re.compile(r'"(?:allUsers|allAuthenticatedUsers)"')
_TF004_OBJECT_ADMIN_RE = re.compile(r'"roles/storage\.objectAdmin"')

_PROJECT_IAM_TYPES = (
    "google_project_iam_member",
    "google_project_iam_binding",
    "google_project_iam_policy",
)
_FIREWALL_BLOCK_TOKENS = (
    "firewall",
    "security_group",
    "security_rule",
    "network_security",
    "rdp",
    "ingress",
)
_EGRESS_OR_ROUTE_TOKENS = (
    "egress",
    "aws_route",
    "google_compute_route",
    "azurerm_route",
)
_INGRESS_ATTR_TOKENS = (
    "source_ranges",
    "source_address_prefix",
    "source_address_prefixes",
)


@dataclass(frozen=True, slots=True)
class Finding:
    """Single static analysis finding in a Terraform file."""

    path: str
    line: int
    rule_id: str
    message: str


def _scan_hcl_line(line: str, *, in_block_comment: bool) -> tuple[str, str, bool, int, int]:
    """Split an HCL line into code and trailing comment, counting braces outside strings."""
    out: list[str] = []
    comment = ""
    i = 0
    n = len(line)
    in_string = False
    escaped = False
    opens = 0
    closes = 0

    while i < n:
        ch = line[i]
        nxt = line[i + 1] if i + 1 < n else ""

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue

        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == "#":
            comment = line[i:]
            break
        if ch == "/" and nxt == "/":
            comment = line[i:]
            break
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        if ch == "{":
            opens += 1
        elif ch == "}":
            closes += 1

        out.append(ch)
        i += 1

    return "".join(out), comment, in_block_comment, opens, closes


def _in_project_iam_block(block_stack: list[tuple[int, str]]) -> bool:
    for _, header in block_stack:
        if any(f'"{res_type}"' in header for res_type in _PROJECT_IAM_TYPES):
            return True
    return False


def _in_firewall_or_rdp_context(code_line: str, block_stack: list[tuple[int, str]]) -> bool:
    headers = [header for _, header in block_stack]
    if any(token in header for header in headers for token in _EGRESS_OR_ROUTE_TOKENS):
        return "rdp" in code_line.lower()
    if any(token in header for header in headers for token in _FIREWALL_BLOCK_TOKENS):
        return True
    lowered = code_line.lower()
    return any(token in lowered for token in _INGRESS_ATTR_TOKENS) or "rdp" in lowered


def _is_suppressed(raw_line: str, *, in_block_comment: bool = False) -> bool:
    _, comment_text, _, _, _ = _scan_hcl_line(raw_line, in_block_comment=in_block_comment)
    return _IGNORE_MARKER_RE.search(comment_text) is not None


def _scan_text(text: str, display_path: str) -> list[Finding]:
    findings: list[Finding] = []
    in_block_comment = False
    brace_depth = 0
    block_stack: list[tuple[int, str]] = []
    pending_header = ""

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        was_in_block_comment = in_block_comment
        code_line, _, in_block_comment, opens, closes = _scan_hcl_line(
            raw_line, in_block_comment=in_block_comment
        )
        stripped = code_line.strip()
        suppressed = _is_suppressed(raw_line, in_block_comment=was_in_block_comment)

        # Temporarily inspect context including header on the current line if a block opens here.
        effective_stack = list(block_stack)
        if opens > 0:
            header_text = stripped.split("{", 1)[0].strip().lower()
            if not header_text and pending_header:
                header_text = pending_header
            effective_stack.append((brace_depth + 1, header_text))

        if stripped and not suppressed:
            if _TF001_AZUREAD_RE.search(code_line) or _TF001_RANDOM_PW_RE.search(code_line):
                findings.append(
                    Finding(
                        path=display_path,
                        line=line_no,
                        rule_id="TF001",
                        message=(
                            "Secret or certificate generation in Terraform state is forbidden; "
                            "use OIDC/WIF or ephemeral blocks."
                        ),
                    )
                )

            if _TF002_REMOTE_STATE_RE.search(code_line):
                findings.append(
                    Finding(
                        path=display_path,
                        line=line_no,
                        rule_id="TF002",
                        message=(
                            'data "terraform_remote_state" couples state files; '
                            "use native data sources or Parameter Manager."
                        ),
                    )
                )

            tf003_hit = (
                _TF003_ANY_CIDR_RE.search(code_line)
                and _in_firewall_or_rdp_context(code_line, effective_stack)
            ) or bool(_TF003_IPV4_RE.search(code_line) or _TF003_PUBLIC_IAM_RE.search(code_line))

            if tf003_hit:
                findings.append(
                    Finding(
                        path=display_path,
                        line=line_no,
                        rule_id="TF003",
                        message=(
                            "Public exposure detected (0.0.0.0/0 firewall/RDP, "
                            "ipv4_enabled = true, or allUsers/allAuthenticatedUsers)."
                        ),
                    )
                )

            if _TF004_OBJECT_ADMIN_RE.search(code_line) and _in_project_iam_block(effective_stack):
                findings.append(
                    Finding(
                        path=display_path,
                        line=line_no,
                        rule_id="TF004",
                        message=(
                            "Project-level roles/storage.objectAdmin is over-privileged; "
                            "scope permissions to google_storage_bucket_iam_*."
                        ),
                    )
                )

        if opens > 0:
            header_text = stripped.split("{", 1)[0].strip().lower()
            if not header_text and pending_header:
                header_text = pending_header
            pending_header = ""
            for step in range(1, opens + 1):
                block_stack.append((brace_depth + step, header_text))
        elif stripped and "=" not in stripped and closes == 0:
            pending_header = stripped.lower()
        elif stripped:
            pending_header = ""

        brace_depth = max(0, brace_depth + opens - closes)
        while block_stack and block_stack[-1][0] > brace_depth:
            block_stack.pop()

    return findings


def scan_file(path: Path, *, display_path: str | None = None) -> list[Finding]:
    """Scan a single `.tf` file and return all findings."""
    text = path.read_text(encoding="utf-8")
    shown = display_path if display_path is not None else path.as_posix()
    return _scan_text(text, shown)


def _iter_tf_files(root: Path, *, boundary: Path | None = None) -> list[Path]:
    root_resolved = root.resolve()
    boundary_resolved = boundary.resolve() if boundary is not None else root_resolved
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root_resolved):
        current_dir = Path(dirpath)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in IGNORE_DIRS and not (current_dir / name / ".git").exists()
        )
        for filename in sorted(filenames):
            if Path(filename).suffix not in TERRAFORM_SUFFIXES:
                continue
            candidate = current_dir / filename
            if not candidate.resolve().is_relative_to(boundary_resolved):
                continue
            files.append(candidate)
    return files


def _relative_display(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def scan_root(root: Path) -> list[Finding]:
    """Recursively scan `.tf`/`.tofu` files under `root`, ignoring `.terraform/` and `.git/`."""
    findings: list[Finding] = []
    root_resolved = root.resolve()
    for tf_path in _iter_tf_files(root_resolved, boundary=root_resolved):
        rel = _relative_display(tf_path, root_resolved)
        findings.extend(scan_file(tf_path, display_path=rel))
    return findings


def _collect_targets(root: Path, paths: Sequence[Path]) -> list[Path]:
    root_resolved = root.resolve()
    if not paths:
        return _iter_tf_files(root_resolved, boundary=root_resolved)

    collected: list[Path] = []
    for item in paths:
        target = (item if item.is_absolute() else (root_resolved / item)).resolve()
        if not target.is_relative_to(root_resolved):
            continue
        if any(part in IGNORE_DIRS for part in target.relative_to(root_resolved).parts):
            continue
        if target.is_file() and target.suffix in TERRAFORM_SUFFIXES:
            collected.append(target)
        elif target.is_dir():
            collected.extend(_iter_tf_files(target, boundary=root_resolved))
    return collected


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Result from running an optional native Terraform/OpenTofu binary."""

    tool: str
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    error: str | None = None


class ToolRunner(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


def resolve_native_binary(
    name: str,
    *,
    which: Callable[[str], str | None] = shutil.which,
) -> str | None:
    """Resolve an external native binary strictly via `which` (never node_modules)."""
    return which(name)


def run_tool(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    """Execute an external tool with an argv list, shell=False, and explicit timeout."""
    # Bandit B603: argv is built from which-resolved binary and root path; shell=False.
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


def run_external_terraform_linters(
    root: Path,
    *,
    which: Callable[[str], str | None] = shutil.which,
    runner: ToolRunner | None = None,
    timeout: int = EXTERNAL_LINTER_TIMEOUT,
) -> list[ToolResult]:
    """Run optional `tflint` and `trivy` binaries when available in PATH."""
    specs: tuple[tuple[str, list[str]], ...] = (
        ("tflint", ["--format", "compact"]),
        ("trivy", ["config", "--exit-code", "1", "--severity", "HIGH,CRITICAL", str(root)]),
    )
    exec_fn = run_tool if runner is None else runner
    results: list[ToolResult] = []
    for tool, tool_args in specs:
        binary = resolve_native_binary(tool, which=which)
        if binary is None:
            continue
        argv = [binary, *tool_args]
        try:
            completed = exec_fn(argv, cwd=root, timeout=timeout)
        except subprocess.TimeoutExpired:
            results.append(
                ToolResult(
                    tool=tool,
                    returncode=1,
                    stdout="",
                    stderr="",
                    timed_out=True,
                    error=f"{tool} timed out after {timeout}s",
                )
            )
            continue
        except OSError as exc:
            results.append(
                ToolResult(
                    tool=tool,
                    returncode=1,
                    stdout="",
                    stderr="",
                    timed_out=False,
                    error=f"{tool} failed to execute ({type(exc).__name__}: {exc})",
                )
            )
            continue
        results.append(
            ToolResult(
                tool=tool,
                returncode=int(completed.returncode),
                stdout=completed.stdout,
                stderr=completed.stderr,
            )
        )
    return results


def _format_external_failures(results: Sequence[ToolResult]) -> list[str]:
    failures: list[str] = []
    for res in results:
        if res.error is not None:
            failures.append(f"[terraform-sanity] ERROR: {res.error}")
        elif res.returncode != 0:
            lines = [
                line.strip() for line in f"{res.stdout}\n{res.stderr}".splitlines() if line.strip()
            ]
            if lines:
                failures.extend(f"[{res.tool}] {line}" for line in lines)
            else:
                failures.append(f"[{res.tool}] exited with code {res.returncode}")
    return failures


def main(
    argv: Sequence[str] | None = None,
    *,
    which: Callable[[str], str | None] = shutil.which,
    runner: ToolRunner | None = None,
) -> int:
    """CLI entrypoint for `check_terraform_sanity.py`."""
    parser = argparse.ArgumentParser(
        description="Static sanity checks for Terraform/OpenTofu (.tf/.tofu) files."
    )
    parser.add_argument("paths", nargs="*", type=Path, help="Target files or directories.")
    parser.add_argument("--root", type=Path, default=None, help="Repository root directory.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    root = (args.root or Path.cwd()).resolve()
    targets = _collect_targets(root, args.paths)

    findings: list[Finding] = []
    had_error = False

    for tf_path in targets:
        rel = _relative_display(tf_path, root)
        try:
            findings.extend(scan_file(tf_path, display_path=rel))
        except (OSError, UnicodeDecodeError) as exc:
            print(
                f"ERROR: {rel}: cannot read file ({type(exc).__name__})",
                file=sys.stderr,
            )
            had_error = True

    external_failures: list[str] = []
    if targets:
        external_results = run_external_terraform_linters(root, which=which, runner=runner)
        if not external_results:
            print("[terraform-sanity] INFO: tflint/trivy not found; stdlib checks active")
        external_failures = _format_external_failures(external_results)

    for finding in findings:
        print(
            f"[terraform-sanity] {finding.path}:{finding.line}: "
            f"{finding.rule_id} {finding.message}",
            file=sys.stderr,
        )

    for failure in external_failures:
        print(failure, file=sys.stderr)

    if had_error or findings or external_failures:
        return 1

    print("TERRAFORM SANITY CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
