"""Cross-cutting contract tests for Prefer Binary, Fallback stdlib (TOOL-01..TOOL-09)."""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

import pytest
from test_security_fitness import local_modules, non_stdlib_imports

REPO_ROOT = Path(__file__).resolve().parents[2]

TOOL_SCRIPTS: tuple[tuple[str, str], ...] = (
    ("TOOL-01", "harness/packs/github/scripts/check_github_workflows.py"),
    ("TOOL-02", "scripts/harness/check_secrets.py"),
    ("TOOL-03", "harness/packs/python/scripts/run_typecheck.py"),
    ("TOOL-03", "harness/packs/python/scripts/audit_deps.py"),
    ("TOOL-04", "harness/packs/node/scripts/run_node_gate.py"),
    ("TOOL-05", "harness/packs/web-ui/scripts/check_web_ui.py"),
    ("TOOL-06", "harness/packs/terraform/scripts/check_terraform_sanity.py"),
    ("TOOL-07", "harness/packs/api-contracts/scripts/check_openapi_contracts.py"),
    ("TOOL-08", "harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py"),
    ("TOOL-09", "harness/packs/ai-agents/scripts/check_ai_agents.py"),
)
SCRIPT_IDS = [f"{domain}:{rel}" for domain, rel in TOOL_SCRIPTS]

NODE_DOMAIN_SCRIPTS: tuple[tuple[str, str], ...] = (
    ("TOOL-04", "harness/packs/node/scripts/run_node_gate.py"),
    ("TOOL-05", "harness/packs/web-ui/scripts/check_web_ui.py"),
    ("TOOL-09", "harness/packs/ai-agents/scripts/check_ai_agents.py"),
)
NODE_IDS = [f"{domain}:{rel}" for domain, rel in NODE_DOMAIN_SCRIPTS]

_RUNNER_CALL_NAMES = frozenset({"run_tool", "exec_fn", "runner"})
_BANNED_COMMAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("npx -y", re.compile(r"(?:^|\s)npx\s+(?:-y|--yes)(?:\s|$)", re.IGNORECASE)),
    ("uvx", re.compile(r"(?:^|\s)uvx(?:\s|$)", re.IGNORECASE)),
    ("pip install", re.compile(r"(?:^|\s)pip\s+install(?:\s|$)", re.IGNORECASE)),
    ("@latest", re.compile(r"@latest\b", re.IGNORECASE)),
)


class ResolveNodeBinaryFn(Protocol):
    def __call__(
        self,
        name: str,
        root: Path,
        *,
        which: Callable[[str], str | None] | None = None,
        is_windows: bool | None = None,
    ) -> str | None: ...


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _load_module(domain: str, rel_path: str) -> ModuleType:
    path = REPO_ROOT / rel_path
    mod_name = f"_binary_contract_{domain.lower().replace('-', '_')}_{path.stem}"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module spec for {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _load_resolve_node_binary(domain: str, rel_path: str) -> tuple[ModuleType, ResolveNodeBinaryFn]:
    mod = _load_module(domain, rel_path)
    return mod, cast(ResolveNodeBinaryFn, mod.resolve_node_binary)


def _is_re_compile_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "compile"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "re"
    )


def _is_subprocess_run_call(node: ast.Call) -> bool:
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "run"
        and isinstance(func.value, ast.Name)
        and func.value.id == "subprocess"
    )


def _is_runner_call(node: ast.Call) -> bool:
    if _is_subprocess_run_call(node):
        return True
    func = node.func
    return isinstance(func, ast.Name) and func.id in _RUNNER_CALL_NAMES


def _extract_string_fragments(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return [
            part.value
            for part in node.values
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
        ]
    return []


def _check_tokens_for_banned_patterns(tokens: list[str], lineno: int) -> list[str]:
    violations: list[str] = []
    joined = " ".join(tokens)
    for label, pattern in _BANNED_COMMAND_PATTERNS:
        if pattern.search(joined):
            violations.append(f"line {lineno}: banned command pattern `{label}` in {tokens!r}")
    return violations


def find_banned_command_invocations(source: str) -> list[str]:
    """Find npx -y, uvx, pip install, or @latest in command sequences and runner calls."""
    tree = ast.parse(source)
    parent_map: dict[int, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[id(child)] = parent

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)):
            parent = parent_map.get(id(node))
            if isinstance(parent, ast.Compare) and any(
                isinstance(op, (ast.In, ast.NotIn)) for op in parent.ops
            ):
                continue
            if parent is not None and _is_re_compile_call(parent):
                continue
            tokens: list[str] = []
            for elt in node.elts:
                tokens.extend(_extract_string_fragments(elt))
            if tokens:
                violations.extend(_check_tokens_for_banned_patterns(tokens, node.lineno))
        elif isinstance(node, ast.Call) and _is_runner_call(node):
            tokens = []
            for arg in node.args:
                tokens.extend(_extract_string_fragments(arg))
            for kw in node.keywords:
                tokens.extend(_extract_string_fragments(kw.value))
            if tokens:
                violations.extend(_check_tokens_for_banned_patterns(tokens, node.lineno))
    return violations


def _module_numeric_constants(tree: ast.Module) -> dict[str, int | float]:
    constants: dict[str, int | float] = {}
    for stmt in tree.body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, (int, float))
            and not isinstance(stmt.value.value, bool)
        ):
            constants[stmt.targets[0].id] = stmt.value.value
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.value is not None
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, (int, float))
            and not isinstance(stmt.value.value, bool)
        ):
            constants[stmt.target.id] = stmt.value.value
    return constants


def find_subprocess_run_violations(source: str) -> tuple[int, list[str]]:
    """Verify every subprocess.run(...) passes explicit shell=False and valid timeout=."""
    tree = ast.parse(source)
    constants = _module_numeric_constants(tree)
    call_count = 0
    violations: list[str] = []

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _is_subprocess_run_call(node)):
            continue
        call_count += 1
        kw_map = {kw.arg: kw.value for kw in node.keywords if kw.arg is not None}

        shell_node = kw_map.get("shell")
        if shell_node is None:
            violations.append(f"line {node.lineno}: missing explicit shell=False")
        elif not (isinstance(shell_node, ast.Constant) and shell_node.value is False):
            violations.append(f"line {node.lineno}: shell must be literal False")

        timeout_node = kw_map.get("timeout")
        if timeout_node is None:
            violations.append(f"line {node.lineno}: missing timeout keyword argument")
        elif isinstance(timeout_node, ast.Constant):
            val = timeout_node.value
            if not (isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0):
                violations.append(f"line {node.lineno}: timeout constant must be > 0 (got {val!r})")
        elif isinstance(timeout_node, ast.Name):
            if timeout_node.id in constants and constants[timeout_node.id] <= 0:
                violations.append(
                    f"line {node.lineno}: timeout constant {timeout_node.id} must be > 0"
                )
        else:
            violations.append(f"line {node.lineno}: unsupported dynamic timeout expression")

    return call_count, violations


def test_canonical_domain_scripts_exist() -> None:
    assert len(TOOL_SCRIPTS) == 10
    assert {domain for domain, _ in TOOL_SCRIPTS} == {f"TOOL-0{i}" for i in range(1, 10)}
    missing = [rel for _, rel in TOOL_SCRIPTS if not (REPO_ROOT / rel).is_file()]
    assert missing == [], f"missing domain scripts: {missing}"


@pytest.mark.parametrize(("domain", "rel_path"), TOOL_SCRIPTS, ids=SCRIPT_IDS)
def test_no_banned_installers_or_latest_in_domain_scripts(domain: str, rel_path: str) -> None:
    del domain
    violations = find_banned_command_invocations(_read_text(REPO_ROOT / rel_path))
    assert not violations, (
        f"prohibited installer/unpinned command usage in {rel_path}: {violations}"
    )


@pytest.mark.parametrize(("domain", "rel_path"), TOOL_SCRIPTS, ids=SCRIPT_IDS)
def test_subprocess_run_uses_explicit_shell_false_and_timeout(domain: str, rel_path: str) -> None:
    del domain
    count, violations = find_subprocess_run_violations(_read_text(REPO_ROOT / rel_path))
    assert count >= 1, f"expected at least one subprocess.run call in {rel_path}"
    assert not violations, f"unsafe subprocess.run in {rel_path}: {violations}"


@pytest.mark.parametrize(("domain", "rel_path"), TOOL_SCRIPTS, ids=SCRIPT_IDS)
def test_domain_scripts_import_only_stdlib_or_allowed_local(domain: str, rel_path: str) -> None:
    del domain
    path = REPO_ROOT / rel_path
    violations = non_stdlib_imports(_read_text(path), local_modules(path, REPO_ROOT))
    assert not violations, f"non-stdlib imports in {rel_path}: {violations}"


def test_banned_command_detector_catches_patterns_without_false_positives() -> None:
    bad_source = (
        'subprocess.run(["npx", "-y", "promptfoo"], shell=False, timeout=60)\n'
        'run_tool(["uvx", "zizmor"], cwd=root, timeout=60)\n'
        'cmd = ["pip", "install", "ruff"]\n'
        'cmd2 = ["pkg@latest"]\n'
    )
    violations = find_banned_command_invocations(bad_source)
    assert len(violations) == 4

    safe_source = (
        'PATTERN = re.compile(r"\\bnpx\\s+" + r"-y\\b")\n'
        'if w in ("npx", "pnpx", "bunx", "uvx"):\n'
        "    pass\n"
    )
    assert find_banned_command_invocations(safe_source) == []


@pytest.mark.parametrize(("domain", "rel_path"), NODE_DOMAIN_SCRIPTS, ids=NODE_IDS)
def test_resolve_node_binary_windows_prefers_cmd_then_exe_then_bare(
    domain: str,
    rel_path: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod, resolve_fn = _load_resolve_node_binary(domain, rel_path)

    proj = tmp_path / "proj"
    bin_dir = proj / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    cmd_bin = bin_dir / "tool.cmd"
    exe_bin = bin_dir / "tool.exe"
    bare_bin = bin_dir / "tool"
    cmd_bin.write_text("@echo off\n", encoding="utf-8")
    exe_bin.write_text("exe\n", encoding="utf-8")
    bare_bin.write_text("#!/bin/sh\n", encoding="utf-8")

    assert resolve_fn("tool", proj, is_windows=True) == str(cmd_bin.resolve())
    monkeypatch.setattr(mod.os, "name", "nt")
    assert resolve_fn("tool", proj) == str(cmd_bin.resolve())

    cmd_bin.unlink()
    assert resolve_fn("tool", proj, is_windows=True) == str(exe_bin.resolve())

    exe_bin.unlink()
    assert resolve_fn("tool", proj, is_windows=True) == str(bare_bin.resolve())


@pytest.mark.parametrize(("domain", "rel_path"), NODE_DOMAIN_SCRIPTS, ids=NODE_IDS)
def test_resolve_node_binary_posix_uses_bare_and_ignores_windows_shims(
    domain: str,
    rel_path: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod, resolve_fn = _load_resolve_node_binary(domain, rel_path)

    proj = tmp_path / "proj"
    bin_dir = proj / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    cmd_bin = bin_dir / "tool.cmd"
    exe_bin = bin_dir / "tool.exe"
    bare_bin = bin_dir / "tool"
    cmd_bin.write_text("@echo off\n", encoding="utf-8")
    exe_bin.write_text("exe\n", encoding="utf-8")
    bare_bin.write_text("#!/bin/sh\n", encoding="utf-8")

    assert resolve_fn("tool", proj, is_windows=False) == str(bare_bin.resolve())
    monkeypatch.setattr(mod.os, "name", "posix")
    assert resolve_fn("tool", proj) == str(bare_bin.resolve())

    bare_bin.unlink()
    assert resolve_fn("tool", proj, which=lambda n: f"/usr/bin/{n}", is_windows=False) == (
        "/usr/bin/tool"
    )


@pytest.mark.parametrize("is_windows", [True, False], ids=["win", "posix"])
@pytest.mark.parametrize(("domain", "rel_path"), NODE_DOMAIN_SCRIPTS, ids=NODE_IDS)
def test_resolve_node_binary_rejects_escaping_symlink(
    domain: str,
    rel_path: str,
    is_windows: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, resolve_fn = _load_resolve_node_binary(domain, rel_path)

    proj = tmp_path / "proj"
    bin_dir = proj / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()

    candidate_name = "tool.cmd" if is_windows else "tool"
    local_candidate = bin_dir / candidate_name
    local_candidate.write_text("local\n", encoding="utf-8")
    outside_target = outside / candidate_name
    outside_target.write_text("outside\n", encoding="utf-8")
    real_outside = outside_target.resolve()

    orig_resolve = Path.resolve

    def fake_resolve(self: Path, strict: bool = False) -> Path:
        if self == local_candidate:
            return real_outside
        return orig_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", fake_resolve)

    assert resolve_fn("tool", proj, which=lambda n: f"/usr/bin/{n}", is_windows=is_windows) == (
        "/usr/bin/tool"
    )
    assert resolve_fn("tool", proj, which=lambda _n: None, is_windows=is_windows) is None


@pytest.mark.parametrize(("domain", "rel_path"), NODE_DOMAIN_SCRIPTS, ids=NODE_IDS)
def test_resolve_node_binary_falls_back_to_which_and_returns_none(
    domain: str,
    rel_path: str,
    tmp_path: Path,
) -> None:
    _, resolve_fn = _load_resolve_node_binary(domain, rel_path)

    proj = tmp_path / "empty_proj"
    proj.mkdir()

    assert resolve_fn("tool", proj, which=lambda n: f"/opt/bin/{n}", is_windows=False) == (
        "/opt/bin/tool"
    )
    assert resolve_fn("tool", proj, which=lambda _n: None, is_windows=True) is None


def test_pyproject_has_zero_runtime_and_build_dependencies() -> None:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8-sig"))
    assert data["project"]["dependencies"] == []
    assert data["build-system"]["requires"] == []


def test_plugin_has_exactly_53_skills() -> None:
    skills = sorted((REPO_ROOT / "plugin" / "skills").glob("*/SKILL.md"))
    assert len(skills) == 53


def test_harness_has_exactly_three_pack_and_policy_layers() -> None:
    harness_dir = REPO_ROOT / "harness"
    expected_layers = ("packs", "packs-contrib", "policies")
    for layer in expected_layers:
        layer_path = harness_dir / layer
        assert layer_path.is_dir(), f"missing harness layer: {layer}"
        manifests = (
            list(layer_path.glob("*/pack.toml"))
            if layer != "policies"
            else list(layer_path.glob("*/policy.toml"))
        )
        assert len(manifests) >= 1, f"expected manifests in harness/{layer}"

    pack_or_policy_dirs = sorted(
        d.name
        for d in harness_dir.iterdir()
        if d.is_dir() and (d.name.startswith("packs") or d.name.startswith("policies"))
    )
    assert pack_or_policy_dirs == list(expected_layers)


def test_core_toml_has_exactly_10_required_guards() -> None:
    data = tomllib.loads((REPO_ROOT / "harness" / "core.toml").read_text(encoding="utf-8-sig"))
    controls = cast(dict[str, object], data["controls"])
    raw_guards = controls["required_guards"]
    assert isinstance(raw_guards, list)
    guards = cast(list[object], raw_guards)
    assert len(guards) == 10


def test_hooks_json_has_exactly_4_hook_events() -> None:
    data = json.loads((REPO_ROOT / ".agents" / "hooks.json").read_text(encoding="utf-8-sig"))
    assert isinstance(data, dict)
    typed_data = cast(dict[str, object], data)
    events: list[str] = []
    for group in typed_data.values():
        assert isinstance(group, dict)
        typed_group = cast(dict[str, object], group)
        events.extend(typed_group.keys())
    assert len(events) == 4
    assert len(set(events)) == 4
