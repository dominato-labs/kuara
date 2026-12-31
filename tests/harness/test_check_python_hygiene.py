"""Deterministic offline tests for harness/packs/python/scripts/check_python_hygiene.py."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import health_metrics

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "harness" / "packs" / "python" / "scripts" / "check_python_hygiene.py"
SENTINEL = "SENTINEL_COMMENT_TEXT_DO_NOT_ECHO_7731"


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test Author",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "Test Author",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return proc.stdout.strip()


def _init_repo(tmp_path: Path, files: dict[str, str] | None = None) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test Author")
    _git(repo, "config", "user.email", "test@example.invalid")
    if files:
        for rel, content in files.items():
            _write(repo / rel, content)
    else:
        _write(repo / "app" / "__init__.py", "")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial commit")
    return repo


def _run_gate(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def _make_branchy_func(name: str, branches: int, *, is_async: bool = False) -> str:
    keyword = "async def" if is_async else "def"
    lines = [f"{keyword} {name}(x: int) -> int:", "    total = 0"]
    for idx in range(branches):
        lines.append(f"    if x == {idx}:")
        lines.append(f"        total += {idx}")
    lines.append("    return total")
    return "\n".join(lines) + "\n"


def _make_many_nested_func(name: str, nested_count: int) -> str:
    lines = [f"def {name}(x: int) -> int:"]
    for idx in range(nested_count):
        lines.append(f"    def _h{idx}(v: int) -> int:")
        lines.append(f"        return v + {idx}")
    args = ", ".join(f"_h{idx}(x)" for idx in range(nested_count))
    lines.append(f"    return sum([{args}])")
    return "\n".join(lines) + "\n"


def _make_many_args_func(
    name: str,
    arg_count: int,
    *,
    is_async: bool = False,
    first_arg: str | None = None,
) -> str:
    params: list[str] = []
    if first_arg is not None:
        params.append(first_arg)
    params.extend(f"p{idx}: int" for idx in range(arg_count))
    keyword = "async def" if is_async else "def"
    return f"{keyword} {name}({', '.join(params)}) -> int:\n    return 0\n"


def test_script_is_stdlib_only_and_isolated_from_harness_scripts() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(SCRIPT_PATH))
    forbidden_modules = {p.stem for p in (REPO_ROOT / "scripts" / "harness").glob("*.py")}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in sys.stdlib_module_names, f"non-stdlib import: {alias.name}"
                assert top not in forbidden_modules, f"forbidden harness import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            top = node.module.split(".")[0]
            assert top in sys.stdlib_module_names, f"non-stdlib import: {node.module}"
            assert top not in forbidden_modules, f"forbidden harness import: {node.module}"


def test_find_root_layouts(tmp_path: Path) -> None:
    import check_python_hygiene as hygiene

    for marker in ("harness.toml", ".harness/config.toml", ".git"):
        layout = tmp_path / marker.replace("/", "_").replace(".", "dot_")
        marker_path = layout / marker
        if marker == ".git":
            marker_path.mkdir(parents=True)
        else:
            _write(marker_path, "")
        nested = layout / "src" / "pkg"
        nested.mkdir(parents=True)
        assert hygiene.find_root(nested) == layout.resolve()


def test_excludes_tests_migrations_and_harness_dirs(tmp_path: Path) -> None:
    import check_python_hygiene as hygiene

    excluded = [
        "tests/unit/test_a.py",
        "test/helpers.py",
        "pkg/tests/sample.py",
        "pkg/test/sample.py",
        "pkg/test_something.py",
        "pkg/something_test.py",
        "app/migrations/versions/0001_init.py",
        ".harness/scripts/check.py",
        ".agents/tools/run.py",
        ".claude/hooks/run.py",
        ".venv/lib/mod.py",
        "dist/pkg/mod.py",
        "build/pkg/mod.py",
        "__pycache__/mod.py",
        "README.md",
    ]
    for rel in excluded:
        assert not hygiene.is_production_py(rel), f"should be excluded: {rel}"

    included = [
        "app.py",
        "src/pkg/service.py",
        "app/migrations/env.py",
        "app/domain/ports.py",
    ]
    for rel in included:
        assert hygiene.is_production_py(rel), f"should be included: {rel}"

    repo = _init_repo(tmp_path)
    bad = "from typing import cast\n\ndef f(x: object) -> str:\n    return cast(str, x)\n"
    _write(repo / "tests" / "test_bad.py", bad)
    _write(repo / "app" / "migrations" / "versions" / "0001.py", bad)
    _write(repo / ".harness" / "extra.py", bad)
    proc = _run_gate(repo, "--all")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_ratchet_clean_tree_exits_zero(tmp_path: Path) -> None:
    repo = _init_repo(
        tmp_path, {"src/pkg/service.py": "def ok(x: int) -> int:\n    return x + 1\n"}
    )
    proc = _run_gate(repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_ratchet_outside_git_exits_zero(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    _write(plain / "mod.py", "def ok() -> int:\n    return 1\n")
    proc = _run_gate(plain)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_ratchet_base_ref_and_untracked(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path, {"src/pkg/clean.py": "def ok() -> int:\n    return 1\n"})
    _git(repo, "checkout", "-b", "feat/demo")
    _write(
        repo / "src" / "pkg" / "committed.py",
        "from typing import cast\n\ndef f(x: object) -> str:\n    return cast(str, x)\n",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "add cast")
    _write(
        repo / "src" / "pkg" / "untracked.py",
        "from typing import cast\n\ndef g(x: object) -> int:\n    return cast(int, x)\n",
    )
    proc = _run_gate(repo, "--base-ref", "main")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "src/pkg/committed.py:4: [unjustified-cast]" in proc.stdout
    assert "src/pkg/untracked.py:4: [unjustified-cast]" in proc.stdout


def test_ratchet_tracks_rename_without_false_positive_or_bypass(tmp_path: Path) -> None:
    legacy = _make_branchy_func("heavy", 26)
    repo = _init_repo(tmp_path, {"src/pkg/old_mod.py": legacy})
    _git(repo, "checkout", "-b", "feat/rename")
    _git(repo, "mv", "src/pkg/old_mod.py", "src/pkg/new_mod.py")
    _git(repo, "commit", "-m", "rename legacy module")

    proc_same = _run_gate(repo, "--base-ref", "main")
    assert proc_same.returncode == 0, proc_same.stdout + proc_same.stderr

    _write(repo / "src" / "pkg" / "new_mod.py", _make_branchy_func("heavy", 27))
    proc_worse = _run_gate(repo, "--base-ref", "main")
    assert proc_worse.returncode == 1, proc_worse.stdout + proc_worse.stderr
    assert "src/pkg/new_mod.py:1: [function-complexity-ratchet]" in proc_worse.stdout


def test_rule_unjustified_cast(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path, {"src/pkg/mod.py": "def base() -> None:\n    pass\n"})
    source = (
        "from typing import cast as typing_cast\n"
        "import typing as t\n"
        "\n"
        "def bad_sync(x: object) -> str:\n"
        "    return typing_cast(str, x)\n"
        "\n"
        "async def bad_async(x: object) -> int:\n"
        "    return t.cast(int, x)\n"
        "\n"
        "def short_escape(x: object) -> str:\n"
        "    # type-escape: too short\n"
        "    return t.cast(str, x)\n"
        "\n"
        "def narrowed_if(x: object) -> str:\n"
        "    if isinstance(x, str):\n"
        "        return typing_cast(str, x)\n"
        "    return ''\n"
        "\n"
        "def narrowed_guard(x: object) -> str:\n"
        "    if not isinstance(x, str):\n"
        "        raise TypeError('expected str')\n"
        "    return typing_cast(str, x)\n"
        "\n"
        "def narrowed_assert(x: object) -> str:\n"
        "    assert isinstance(x, str)\n"
        "    return t.cast(str, x)\n"
        "\n"
        "def valid_escape(x: object) -> str:\n"
        "    # type-escape: external SDK omits narrowed return type\n"
        "    return typing_cast(str, x)\n"
        "\n"
        "def late_isinstance(x: object) -> str:\n"
        "    y = t.cast(str, x)\n"
        "    if isinstance(x, str):\n"
        "        return y\n"
        "    return ''\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", source)
    proc = _run_gate(repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    lines = [line for line in proc.stdout.splitlines() if "[unjustified-cast]" in line]
    assert len(lines) == 4, proc.stdout
    assert any(":5: [unjustified-cast]" in line for line in lines)
    assert any(":8: [unjustified-cast]" in line for line in lines)
    assert any(":12: [unjustified-cast]" in line for line in lines)
    assert any(":33: [unjustified-cast]" in line for line in lines)


def test_rule_opaque_dict_boundary(tmp_path: Path) -> None:
    repo = _init_repo(
        tmp_path,
        {"src/pkg/mod.py": ("def untouched_legacy(data: dict[str, object]) -> None:\n    pass\n")},
    )
    source = (
        "from collections.abc import Mapping, MutableMapping\n"
        "from typing import Dict, Optional, Union, overload\n"
        "\n"
        "def untouched_legacy(data: dict[str, object]) -> None:\n"
        "    x = 1\n"
        "    _ = x\n"
        "\n"
        "def pub_dict(data: dict[str, object]) -> None:\n"
        "    pass\n"
        "\n"
        "def pub_legacy_dict(data: Dict[str, object]) -> None:\n"
        "    pass\n"
        "\n"
        "def pub_mapping(data: Mapping[str, object]) -> None:\n"
        "    pass\n"
        "\n"
        "def pub_mutable_mapping(data: MutableMapping[str, object]) -> None:\n"
        "    pass\n"
        "\n"
        "def pub_obj_obj() -> dict[object, object]:\n"
        "    return {}\n"
        "\n"
        "async def pub_union_opt("
        "data: dict[str, object] | None) -> Optional[Mapping[object, object]]:\n"
        "    return data\n"
        "\n"
        "def pub_forward_ref(data: 'Union[dict[str, object], None]') -> None:\n"
        "    pass\n"
        "\n"
        "def _private_ok(data: dict[str, object]) -> None:\n"
        "    pass\n"
        "\n"
        "def pub_escaped(data: dict[str, object]) -> None:  "
        "# type-escape: json payload passed through verbatim\n"
        "    pass\n"
        "\n"
        "def pub_short_escape(data: dict[str, object]) -> None:\n"
        "    # type-escape: short\n"
        "    pass\n"
        "\n"
        "@overload\n"
        "def pub_overloaded(x: int) -> int: ...\n"
        "\n"
        "def pub_overloaded(x: object) -> object:\n"
        "    return x\n"
        "\n"
        "class Box:\n"
        "    def __init__(self, payload: dict[str, object]) -> None:\n"
        "        self.payload = payload\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", source)
    proc = _run_gate(repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    lines = [line for line in proc.stdout.splitlines() if "[opaque-dict-boundary]" in line]
    assert "untouched_legacy" not in proc.stdout
    assert not any(":4:" in line for line in lines)
    assert not any(":29:" in line for line in lines)
    assert not any(":32:" in line for line in lines)
    assert not any(":45:" in line for line in lines)
    for expected_line in (8, 11, 14, 17, 20, 23, 26, 35):
        assert any(f":{expected_line}: [opaque-dict-boundary]" in line for line in lines), (
            f"missing line {expected_line}: {lines}"
        )


def test_rule_cycle_hiding_import(tmp_path: Path) -> None:
    repo = _init_repo(
        tmp_path,
        {
            "src/pkg/__init__.py": "",
            "src/pkg/other.py": "VALUE = 1\n",
            "src/pkg/mod.py": "def base() -> None:\n    pass\n",
        },
    )
    source = (
        "import typing as t\n"
        "from typing import TYPE_CHECKING\n"
        "\n"
        "def bad_internal() -> int:\n"
        "    from pkg.other import VALUE\n"
        "    return VALUE\n"
        "\n"
        "async def bad_relative() -> int:\n"
        "    from . import other\n"
        "    return other.VALUE\n"
        "\n"
        "def bad_import_stmt() -> int:\n"
        "    import pkg.other\n"
        "    return pkg.other.VALUE\n"
        "\n"
        "def short_escape() -> int:\n"
        "    # lazy-import: nope\n"
        "    from pkg.other import VALUE\n"
        "    return VALUE\n"
        "\n"
        "def stdlib_ok() -> str:\n"
        "    import json\n"
        "    return json.dumps({})\n"
        "\n"
        "def type_checking_ok() -> None:\n"
        "    if TYPE_CHECKING:\n"
        "        from pkg.other import VALUE\n"
        "        _ = VALUE\n"
        "    if t.TYPE_CHECKING:\n"
        "        import pkg.other\n"
        "        _ = pkg.other\n"
        "\n"
        "def valid_escape() -> int:\n"
        "    # lazy-import: optional bootstrap path breaks startup cycle\n"
        "    from pkg.other import VALUE\n"
        "    return VALUE\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", source)
    proc = _run_gate(repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    lines = [line for line in proc.stdout.splitlines() if "[cycle-hiding-import]" in line]
    assert len(lines) == 4, proc.stdout
    for expected_line in (5, 9, 13, 18):
        assert any(f":{expected_line}: [cycle-hiding-import]" in line for line in lines), lines


def test_rule_function_complexity_ratchet(tmp_path: Path) -> None:
    base_src = (
        _make_branchy_func("legacy_cc", 26)
        + "\n"
        + _make_many_nested_func("legacy_nested", 6)
        + "\n"
        + "def clean_fn() -> int:\n    return 1\n"
    )
    repo = _init_repo(tmp_path, {"src/pkg/mod.py": base_src})

    unchanged = (
        _make_branchy_func("legacy_cc", 26)
        + "\n"
        + _make_many_nested_func("legacy_nested", 6)
        + "\n"
        + "def clean_fn() -> int:\n    return 2\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", unchanged)
    proc_ok = _run_gate(repo)
    assert proc_ok.returncode == 0, proc_ok.stdout + proc_ok.stderr

    worsened = (
        _make_branchy_func("legacy_cc", 27)
        + "\n"
        + _make_many_nested_func("legacy_nested", 7)
        + "\n"
        + _make_branchy_func("new_async_cc", 26, is_async=True)
        + "\n"
        + _make_many_nested_func("new_nested", 6)
        + "\n"
        + "def outer_not_inflated(x: int) -> int:\n"
        + "    "
        + _make_branchy_func("inner", 20).replace("\n", "\n    ").rstrip()
        + "\n    return inner(x)\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", worsened)
    proc_fail = _run_gate(repo)
    assert proc_fail.returncode == 1, proc_fail.stdout + proc_fail.stderr
    lines = [
        line for line in proc_fail.stdout.splitlines() if "[function-complexity-ratchet]" in line
    ]
    assert len(lines) == 4, proc_fail.stdout


def test_rule_function_args_ratchet(tmp_path: Path) -> None:
    base_src = (
        _make_many_args_func("legacy_args", 12)
        + "\nclass Svc:\n"
        + "    def method_ok(self, "
        + ", ".join(f"a{i}: int" for i in range(10))
        + ") -> int:\n        return 0\n"
    )
    repo = _init_repo(tmp_path, {"src/pkg/mod.py": base_src})

    unchanged = (
        _make_many_args_func("legacy_args", 12)
        + "\nclass Svc:\n"
        + "    def method_ok(self, "
        + ", ".join(f"a{i}: int" for i in range(10))
        + ") -> int:\n        return 1\n"
        + "    @classmethod\n"
        + "    def cls_ok(cls, "
        + ", ".join(f"a{i}: int" for i in range(10))
        + ") -> int:\n        return 1\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", unchanged)
    proc_ok = _run_gate(repo)
    assert proc_ok.returncode == 0, proc_ok.stdout + proc_ok.stderr

    worsened = (
        _make_many_args_func("legacy_args", 13)
        + "\n"
        + _make_many_args_func("new_async_args", 11, is_async=True)
        + "\nclass Svc:\n"
        + "    @staticmethod\n"
        + "    def static_too_many(self, "
        + ", ".join(f"a{i}: int" for i in range(10))
        + ") -> int:\n        return 0\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", worsened)
    proc_fail = _run_gate(repo)
    assert proc_fail.returncode == 1, proc_fail.stdout + proc_fail.stderr
    lines = [line for line in proc_fail.stdout.splitlines() if "[function-args-ratchet]" in line]
    assert len(lines) == 3, proc_fail.stdout


def test_rule_private_port_protocol(tmp_path: Path) -> None:
    repo = _init_repo(
        tmp_path,
        {
            "src/pkg/mod.py": (
                "from typing import Protocol\n\nclass _LegacyPort(Protocol):\n    pass\n"
            )
        },
    )
    source = (
        "from typing import Generic, Protocol, TypeVar\n"
        "import typing as t\n"
        "\n"
        "T = TypeVar('T')\n"
        "\n"
        "class _LegacyPort(Protocol):\n"
        "    pass\n"
        "\n"
        "class _NewProto(Protocol):\n"
        "    pass\n"
        "\n"
        "class _NewGenericProto(t.Protocol, Generic[T]):\n"
        "    pass\n"
        "\n"
        "class _NewPort:\n"
        "    pass\n"
        "\n"
        "class _NewRepository:\n"
        "    pass\n"
        "\n"
        "class PublicPort(Protocol):\n"
        "    pass\n"
        "\n"
        "# type-escape: short\n"
        "class _ShortEscapePort:\n"
        "    pass\n"
        "\n"
        "# type-escape: internal test-only contract adapter wrapper\n"
        "class _ValidEscapePort(Protocol):\n"
        "    pass\n"
        "\n"
        "class __DunderPort__:\n"
        "    pass\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", source)
    proc = _run_gate(repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    lines = [line for line in proc.stdout.splitlines() if "[private-port-protocol]" in line]
    assert len(lines) == 5, proc.stdout
    for expected_line in (9, 12, 15, 18, 25):
        assert any(f":{expected_line}: [private-port-protocol]" in line for line in lines), lines


def test_overload_stubs_do_not_collide_or_count_as_metrics(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path, {"src/pkg/mod.py": "def base() -> None:\n    pass\n"})
    source = (
        "from typing import overload\n"
        "\n"
        "@overload\n"
        "def parse(x: str) -> int: ...\n"
        "\n"
        "@overload\n"
        "def parse(x: bytes) -> int: ...\n"
        "\n"
        "def parse(x: str | bytes) -> int:\n"
        "    return len(x)\n"
    )
    _write(repo / "src" / "pkg" / "mod.py", source)
    proc = _run_gate(repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_all_mode_and_sensor_report_and_no_comment_echo(tmp_path: Path) -> None:
    repo = _init_repo(
        tmp_path,
        {
            "src/pkg/legacy.py": (
                "from typing import cast\n\n"
                f"# {SENTINEL}\n"
                "def old_fn(x: object) -> str:\n"
                f"    # type-escape: {SENTINEL}\n"
                "    return cast(str, x)\n\n"
                "def unescaped(x: object) -> str:\n"
                f"    # type-escape: short\n"
                "    return cast(str, x)\n"
            )
        },
    )
    report_path = repo / "reports" / "hygiene.json"
    proc = _run_gate(repo, "--all", "--emit-sensor-report", "reports/hygiene.json")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert SENTINEL not in proc.stdout
    assert SENTINEL not in proc.stderr

    raw_json = report_path.read_text(encoding="utf-8")
    assert SENTINEL not in raw_json
    data = json.loads(raw_json)
    assert set(data.keys()) == {"source", "by_rule", "exceptions"}
    assert data["source"] == "py-code-hygiene"
    assert data["by_rule"] == {"unjustified-cast": 1}
    assert data["exceptions"] == 1

    parsed = health_metrics.parse_sensor_report(report_path)
    assert parsed.source == "py-code-hygiene"
    assert parsed.by_rule == {"unjustified-cast": 1}
    assert parsed.exceptions == 1


def test_cli_security_errors_exit_2(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path, {"src/pkg/ok.py": "def ok() -> int:\n    return 1\n"})
    outside = tmp_path / "outside.py"
    _write(outside, "def nope() -> int:\n    return 0\n")

    link = repo / "src" / "pkg" / "escape_link.py"
    link.symlink_to(outside)

    bad_ref = _run_gate(repo, "--base-ref", "--upload-pack=evil")
    assert bad_ref.returncode == 2, bad_ref.stdout + bad_ref.stderr

    traversal = _run_gate(repo, "--all", "../outside.py")
    assert traversal.returncode == 2, traversal.stdout + traversal.stderr

    symlink_escape = _run_gate(repo, "--all", "src/pkg/escape_link.py")
    assert symlink_escape.returncode == 2, symlink_escape.stdout + symlink_escape.stderr

    report_link = repo / "report_link.json"
    report_target = tmp_path / "real_report.json"
    report_link.symlink_to(report_target)
    symlink_report = _run_gate(repo, "--all", "--emit-sensor-report", "report_link.json")
    assert symlink_report.returncode == 2, symlink_report.stdout + symlink_report.stderr

    traversal_report = _run_gate(repo, "--all", "--emit-sensor-report", "../outside.json")
    assert traversal_report.returncode == 2, traversal_report.stdout + traversal_report.stderr


def test_syntax_error_fails_closed_exit_2(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path, {"src/pkg/bad.py": "def broken(:\n    pass\n"})
    proc = _run_gate(repo, "--all")
    assert proc.returncode == 2, proc.stdout + proc.stderr


def test_oversized_file_fails_exit_2(tmp_path: Path) -> None:
    huge = "x = 1\n" * (400_000)
    repo = _init_repo(tmp_path, {"src/pkg/huge.py": huge})
    proc = _run_gate(repo, "--all")
    assert proc.returncode == 2, proc.stdout + proc.stderr


def test_local_boy_scout_rule_documented_in_plugin_and_pack() -> None:
    targets = (
        "plugin/rules/behavior.md",
        "plugin/agents/implementer.md",
        "plugin/agents/code-reviewer.md",
        "plugin/skills/review/SKILL.md",
        "harness/packs/python/rules/python.md",
    )
    for rel in targets:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "Regra do Escoteiro Local" in text, rel
        assert re.search(r">\s*500`?\s+LOC", text), f"missing 500 LOC threshold in {rel}"
        assert re.search(r">\s*80`?\s+LOC", text), f"missing 80 LOC threshold in {rel}"
        assert re.search(r">\s*8`?\s+parâmetros", text), f"missing 8 parâmetros threshold in {rel}"
        lower = text.lower()
        assert "protocolos privados duplicados" in lower, rel
        assert re.search(r"lazy imports?[^\n]*ciclos?", lower), rel

    for rel in ("plugin/agents/code-reviewer.md", "plugin/skills/review/SKILL.md"):
        lower = (REPO_ROOT / rel).read_text(encoding="utf-8").lower()
        assert "extrapolação de escopo" in lower, rel

    py_rule = (REPO_ROOT / "harness/packs/python/rules/python.md").read_text(encoding="utf-8")
    assert "`py-code-hygiene`" in py_rule
    assert "# type-escape:" in py_rule
    assert "# lazy-import:" in py_rule


def test_doc_and_rule_size_budgets_and_lf() -> None:
    review_skill_raw = (REPO_ROOT / "plugin/skills/review/SKILL.md").read_bytes()
    assert b"\r\n" not in review_skill_raw
    assert len(review_skill_raw) <= 5_000

    for rel in ("plugin/rules/behavior.md", "harness/packs/python/rules/python.md"):
        raw = (REPO_ROOT / rel).read_bytes()
        assert b"\r\n" not in raw
        assert len(raw) < 24_000
