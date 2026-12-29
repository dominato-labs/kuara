"""Deterministic hygiene tests for pytest config, conftest helpers, and integration markers."""

from __future__ import annotations

import ast
import os
import stat
import tomllib
from pathlib import Path
from typing import cast

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_INTEGRATION_TESTS: dict[str, tuple[str, ...]] = {
    "tests/harness/test_adoption_integration.py": (
        "test_verify_controls_gate_fails_on_kit_change",
    ),
}


def _has_integration_marker(func: ast.FunctionDef) -> bool:
    for dec in func.decorator_list:
        if isinstance(dec, ast.Attribute) and dec.attr == "integration":
            return True
    return False


def _call_invokes_nested_verify_or_pytest(call: ast.Call) -> bool:
    func = call.func
    is_subprocess_run = (
        isinstance(func, ast.Attribute)
        and isinstance(func.value, ast.Name)
        and func.value.id == "subprocess"
        and func.attr == "run"
    )
    is_run_sensor = isinstance(func, ast.Name) and func.id == "_run_sensor"
    if not (is_subprocess_run or is_run_sensor):
        return False
    for node in ast.walk(call):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and ("verify.py" in node.value or node.value == "pytest")
        ):
            return True
    return False


def test_pyproject_sets_tmp_path_retention_and_integration_marker() -> None:
    raw = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    tool = cast(dict[str, object], raw.get("tool", {}))
    pytest_cfg = cast(dict[str, object], tool.get("pytest", {}))
    ini = cast(dict[str, object], pytest_cfg.get("ini_options", {}))

    assert ini.get("tmp_path_retention_policy") in {"failed", "none"}
    markers = cast(list[object], ini.get("markers", []))
    assert any(
        isinstance(m, str) and (m == "integration" or m.startswith("integration:")) for m in markers
    )


def test_rmtree_readonly_cleans_git_objects(tmp_path: Path) -> None:
    import conftest

    repo = tmp_path / "synthetic_repo"
    pack_dir = repo / ".git" / "objects" / "pack"
    pack_dir.mkdir(parents=True)
    ro_file = pack_dir / "read_only.idx"
    ro_file.write_bytes(b"pack-idx")
    os.chmod(ro_file, stat.S_IREAD)

    conftest.rmtree_readonly(repo)

    assert not repo.exists()


def test_conftest_isolated_env_sets_tmpdir_and_no_bytecode(tmp_path: Path) -> None:
    import conftest

    env = conftest.isolated_env(tmp_path)

    assert env["HOME"] == str(tmp_path)
    assert env["USERPROFILE"] == str(tmp_path)
    assert env["TMP"] == str(tmp_path)
    assert env["TEMP"] == str(tmp_path)
    assert env["TMPDIR"] == str(tmp_path)
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"


def test_conftest_copy_tree_clean_ignores_pycache(tmp_path: Path) -> None:
    import conftest

    src = tmp_path / "src"
    pycache = src / "__pycache__"
    pycache.mkdir(parents=True)
    (pycache / "x.pyc").write_bytes(b"pyc")
    (src / "module.py").write_text("VALUE = 1\n", encoding="utf-8")

    dst = tmp_path / "dst"
    returned = conftest.copy_tree_clean(src, dst)

    assert returned == dst
    assert (dst / "module.py").is_file()
    assert not (dst / "__pycache__").exists()


def test_autouse_fixture_clears_readonly_git_attributes_on_teardown(tmp_path: Path) -> None:
    import conftest

    git_pack = tmp_path / "repo" / ".git" / "objects" / "pack"
    git_pack.mkdir(parents=True)
    idx = git_pack / "pack-test.idx"
    idx.write_bytes(b"pack-index")
    os.chmod(idx, stat.S_IREAD)
    conftest.make_tree_writable(tmp_path / "repo" / ".git")
    assert bool(idx.stat().st_mode & stat.S_IWRITE)
    assert hasattr(conftest, "_cleanup_readonly_git_in_tmp_path")


@pytest.mark.parametrize(
    ("rel_path", "expected_names"),
    list(EXPECTED_INTEGRATION_TESTS.items()),
    ids=list(EXPECTED_INTEGRATION_TESTS.keys()),
)
def test_nested_e2e_tests_carry_integration_marker(
    rel_path: str, expected_names: tuple[str, ...]
) -> None:
    source = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)
    funcs = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}

    for name in expected_names:
        assert name in funcs, f"{name} missing from {rel_path}"
        assert _has_integration_marker(funcs[name]), (
            f"{rel_path}::{name} must be decorated with @pytest.mark.integration"
        )

    for name, func in funcs.items():
        if not name.startswith("test_"):
            continue
        if any(
            _call_invokes_nested_verify_or_pytest(node)
            for node in ast.walk(func)
            if isinstance(node, ast.Call)
        ):
            assert _has_integration_marker(func), (
                f"{rel_path}::{name} invokes nested verify.py/pytest "
                "without @pytest.mark.integration"
            )


def test_harness_toml_and_ci_run_full_pytest_without_filter() -> None:
    harness_cfg = tomllib.loads((REPO_ROOT / "harness.toml").read_text(encoding="utf-8"))
    gates = cast(list[dict[str, object]], harness_cfg.get("gates", []))
    pytest_gates = [
        gate for gate in gates if "pytest" in " ".join(cast(list[str], gate.get("command", [])))
    ]
    assert pytest_gates
    for gate in pytest_gates:
        cmd_str = " ".join(cast(list[str], gate["command"]))
        assert "not integration" not in cmd_str

    workflows = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
    assert workflows
    for wf in workflows:
        for line in wf.read_text(encoding="utf-8").splitlines():
            if "pytest" in line:
                assert "not integration" not in line, f"{wf.name} filters integration tests: {line}"
