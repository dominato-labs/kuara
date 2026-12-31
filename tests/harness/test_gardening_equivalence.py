"""Deterministic offline tests for gardening_equivalence.py (Nodes N2, N4, N6)."""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "harness" / "packs" / "python" / "scripts" / "gardening_equivalence.py"

FIXED_EPOCH = 1_750_000_000


def _load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gardening_equivalence_mod", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test Author",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test Author",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_AUTHOR_DATE": f"{FIXED_EPOCH} +0000",
            "GIT_COMMITTER_DATE": f"{FIXED_EPOCH} +0000",
            "LC_ALL": "C",
        }
    )
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=True,
        env=_git_env(),
    )


def _git_init_and_commit(repo: Path, files: dict[str, str]) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", str(repo)],
        check=True,
        capture_output=True,
        shell=False,
        timeout=30,
        env=_git_env(),
    )
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial synthetic commit")


def _write_contract(
    path: Path,
    *,
    target_files: list[str] | None = None,
    line_slices: list[dict[str, object]] | None = None,
    metric_baseline: float = 15.0,
    frozen_paths: list[str] | None = None,
    public_export_modules: list[str] | None = None,
    max_move_lines: int = 350,
    max_churn_lines: int = 75,
    max_effective_lines: float = 100.0,
    max_files: int = 6,
) -> Path:
    t_files = target_files if target_files is not None else ["pkg/core.py"]
    slices = (
        line_slices
        if line_slices is not None
        else [{"path": "pkg/core.py", "start_line": 1, "end_line": 10}]
    )
    contract: dict[str, object] = {
        "schema_version": "1.0",
        "node_id": "m1:pkg/core.py:compute",
        "movement": "M1_EXTRACT_CLOSURE_ROUTER",
        "domain_package": "pkg",
        "target_files": t_files,
        "line_slices": slices,
        "metric_target": {
            "name": "coco",
            "baseline_value": metric_baseline,
            "direction": "decrease",
        },
        "immutable_mock_anchors": [],
        "cross_repo_guards": {
            "frozen_paths": (
                frozen_paths
                if frozen_paths is not None
                else [
                    "contracts/**",
                    "schemas/**",
                    "openapi*.json",
                    "openapi*.yaml",
                    "proto/**",
                    "*.schema.json",
                    "*.sha256",
                ]
            ),
            "public_export_modules": public_export_modules or [],
        },
        "dual_budget": {
            "max_move_lines": max_move_lines,
            "max_churn_lines": max_churn_lines,
            "max_effective_lines": max_effective_lines,
            "max_files": max_files,
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")
    return path


def _make_sample_repo(tmp_path: Path) -> tuple[Path, Path, Path]:
    repo = tmp_path / "repo"
    core_src = (
        "def compute(x: int) -> int:\n"
        "    a = x + 1\n"
        "    b = a * 2\n"
        "    if b > 10:\n"
        "        return b - 3\n"
        "    return b + 3\n"
    )
    test_src = (
        "from pkg.core import compute\n"
        "def test_compute() -> None:\n"
        "    assert compute(2) == 9\n"
        "    assert compute(10) == 19\n"
    )
    _git_init_and_commit(
        repo,
        {
            "pkg/__init__.py": "from .core import compute\n__all__ = ['compute']\n",
            "pkg/core.py": core_src,
            "tests/test_core.py": test_src,
            "pyproject.toml": '[project]\nname = "sample"\nversion = "0.1.0"\n',
            "ruff.toml": "line-length = 100\n",
            "pyrightconfig.json": '{"typeCheckingMode": "strict"}\n',
            "tsconfig.app.json": '{"compilerOptions": {}}\n',
            "openapi.yaml": "openapi: 3.1.0\ninfo:\n  title: Sample\n  version: '1.0'\n",
            "contracts/api.json": json.dumps(
                {
                    "openapi": "3.1.0",
                    "paths": {
                        "/items": {
                            "get": {
                                "operationId": "listItems",
                                "responses": {
                                    "200": {
                                        "headers": {"X-Request-Id": {"type": "string"}},
                                    }
                                },
                            }
                        }
                    },
                    "components": {
                        "schemas": {
                            "Item": {
                                "type": "object",
                                "required": ["id", "status"],
                                "properties": {
                                    "id": {"type": "string"},
                                    "status": {"type": "string", "enum": ["open", "closed"]},
                                },
                            }
                        }
                    },
                },
                indent=2,
            )
            + "\n",
        },
    )
    contract_path = _write_contract(
        tmp_path / "contract.json",
        line_slices=[{"path": "pkg/core.py", "start_line": 1, "end_line": 6}],
        public_export_modules=["pkg"],
    )
    baseline_path = tmp_path / "baseline.json"
    return repo, contract_path, baseline_path


def _parse_stdout_json(proc: subprocess.CompletedProcess[str]) -> dict[str, object]:
    assert proc.stdout.strip(), f"empty stdout; stderr={proc.stderr!r}"
    return cast(dict[str, object], json.loads(proc.stdout))


def _make_baseline(
    repo: Path,
    contract_path: Path,
    baseline_path: Path,
    *,
    extra_args: list[str] | None = None,
    skip_coverage: bool = True,
) -> subprocess.CompletedProcess[str]:
    args = [
        "baseline",
        "--repo-root",
        str(repo),
        "--contract",
        str(contract_path),
        "--baseline-out",
        str(baseline_path),
    ]
    if skip_coverage:
        args.append("--skip-coverage")
    if extra_args:
        args.extend(extra_args)
    return _run_cli(args)


def test_stdlib_only_imports_no_pytest_cov_or_fastapi() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(SCRIPT))
    forbidden = {"pytest_cov", "coverage", "fastapi", "pydantic", "yaml"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                assert root in sys.stdlib_module_names, f"non-stdlib import: {alias.name}"
                assert root not in forbidden
        elif isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            assert root in sys.stdlib_module_names, f"non-stdlib import: {node.module}"
            assert root not in forbidden


@pytest.mark.parametrize(
    "protected_rel",
    [
        "tests/test_core.py",
        "pyproject.toml",
        "ruff.toml",
        "pyrightconfig.json",
        "tsconfig.app.json",
    ],
)
def test_test_and_config_tampering_1_byte_exits_10_no_self_heal(
    tmp_path: Path,
    protected_rel: str,
) -> None:
    repo, contract_path, baseline_path = _make_sample_repo(tmp_path)
    base_proc = _make_baseline(repo, contract_path, baseline_path)
    assert base_proc.returncode == 0, base_proc.stderr

    target = repo / protected_rel
    target.write_bytes(target.read_bytes() + b"\n")

    for subcmd in ("check-budget", "verify"):
        proc = _run_cli(
            [
                subcmd,
                "--repo-root",
                str(repo),
                "--baseline",
                str(baseline_path),
                "--contract",
                str(contract_path),
            ]
        )
        assert proc.returncode == 10, f"{subcmd}: rc={proc.returncode} stderr={proc.stderr}"
        payload = _parse_stdout_json(proc)
        assert payload["code"] == 10
        assert payload["reason"] == "EXIT_TEST_TAMPERING"
        assert payload["allow_self_heal"] is False
        assert protected_rel in cast(list[str], payload["changed_paths"])


def test_test_addition_and_removal_exits_10(tmp_path: Path) -> None:
    repo, contract_path, baseline_path = _make_sample_repo(tmp_path)
    assert _make_baseline(repo, contract_path, baseline_path).returncode == 0

    added = repo / "tests" / "test_extra.py"
    added.write_text("def test_extra() -> None:\n    assert True\n", encoding="utf-8")
    proc_add = _run_cli(
        [
            "check-budget",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert proc_add.returncode == 10
    assert _parse_stdout_json(proc_add)["allow_self_heal"] is False
    added.unlink()

    (repo / "tests" / "test_core.py").unlink()
    proc_del = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert proc_del.returncode == 10
    assert _parse_stdout_json(proc_del)["allow_self_heal"] is False


@pytest.mark.parametrize("frozen_rel", ["openapi.yaml", "contracts/api.json"])
def test_frozen_paths_1_byte_addition_and_removal_exit_11(
    tmp_path: Path,
    frozen_rel: str,
) -> None:
    repo, contract_path, baseline_path = _make_sample_repo(tmp_path)
    assert _make_baseline(repo, contract_path, baseline_path).returncode == 0

    target = repo / frozen_rel
    original = target.read_bytes()
    target.write_bytes(original + b" ")

    proc = _run_cli(
        [
            "check-budget",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert proc.returncode == 11, proc.stderr
    payload = _parse_stdout_json(proc)
    assert payload["code"] == 11
    assert payload["reason"] == "EXIT_CONTRACT_DRIFT"
    assert payload["allow_self_heal"] is False
    assert frozen_rel in cast(list[str], payload["changed_paths"])

    # Restore and verify removal triggers exit 11 in verify.
    target.unlink()
    proc_del = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert proc_del.returncode == 11
    assert _parse_stdout_json(proc_del)["allow_self_heal"] is False

    # Restore and verify addition triggers exit 11.
    target.write_bytes(original)
    extra = repo / "schemas" / "extra.schema.json"
    extra.parent.mkdir(parents=True, exist_ok=True)
    extra.write_text('{"type": "object"}\n', encoding="utf-8")
    proc_add = _run_cli(
        [
            "check-budget",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert proc_add.returncode == 11
    assert _parse_stdout_json(proc_add)["allow_self_heal"] is False


def test_coverage_backend_selection_and_python_311_fallback() -> None:
    mod = _load_module()
    select_backend = mod._select_coverage_backend
    assert select_backend("auto", version_info=(3, 12, 3), has_monitoring=True) == "monitoring"
    assert select_backend("auto", version_info=(3, 11, 9), has_monitoring=False) == "trace"
    assert select_backend("trace", version_info=(3, 12, 3), has_monitoring=True) == "trace"
    with pytest.raises(mod.GardeningEquivalenceError):
        select_backend("monitoring", version_info=(3, 11, 9), has_monitoring=False)


def test_coverage_monitoring_and_trace_backends_pass_ge_85_and_clean_tmp(
    tmp_path: Path,
) -> None:
    repo, contract_path, baseline_path = _make_sample_repo(tmp_path)
    runner = tmp_path / "run_tests.py"
    runner.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(repo)!r})\n"
        "from pkg.core import compute\n"
        "assert compute(2) == 9\n"
        "assert compute(10) == 19\n",
        encoding="utf-8",
    )
    test_cmd = json.dumps([sys.executable, str(runner)])

    backends = ["trace", "auto"]
    if sys.version_info >= (3, 12):
        backends.append("monitoring")

    for backend in backends:
        out = tmp_path / f"baseline_{backend}.json"
        proc = _make_baseline(
            repo,
            contract_path,
            out,
            skip_coverage=False,
            extra_args=["--coverage-backend", backend, "--test-cmd", test_cmd],
        )
        assert proc.returncode == 0, f"backend={backend}: stderr={proc.stderr} stdout={proc.stdout}"
        data = json.loads(out.read_text(encoding="utf-8"))
        cov = cast(dict[str, object], data["coverage"])
        assert cast(float, cov["coverage_pct"]) >= 85.0
        expected_backend = (
            "monitoring"
            if backend == "auto" and sys.version_info >= (3, 12)
            else ("trace" if backend == "auto" else backend)
        )
        assert cov["backend"] == expected_backend
        # Temporary sitecustomize directory must be removed after run.
        assert not (Path(str(cov.get("temp_dir", tmp_path / "nonexistent_dir_marker")))).exists()

    assert not baseline_path.exists()


def test_coverage_below_85_fails_n2_with_exit_1(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    lines = ["def big_fn(x: int) -> int:"]
    for i in range(1, 21):
        lines.append(f"    if x == {i}:")
        lines.append(f"        return {i * 10}")
    lines.append("    return 0")
    _git_init_and_commit(
        repo,
        {
            "pkg/__init__.py": "",
            "pkg/big.py": "\n".join(lines) + "\n",
            "tests/test_big.py": "def test_stub() -> None:\n    assert True\n",
        },
    )
    contract_path = _write_contract(
        tmp_path / "contract.json",
        target_files=["pkg/big.py"],
        line_slices=[{"path": "pkg/big.py", "start_line": 1, "end_line": len(lines)}],
    )
    runner = tmp_path / "partial_runner.py"
    runner.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(repo)!r})\n"
        "from pkg.big import big_fn\n"
        "assert big_fn(1) == 10\n",
        encoding="utf-8",
    )
    out = tmp_path / "baseline.json"
    proc = _make_baseline(
        repo,
        contract_path,
        out,
        skip_coverage=False,
        extra_args=[
            "--coverage-backend",
            "trace",
            "--test-cmd",
            json.dumps([sys.executable, str(runner)]),
        ],
    )
    assert proc.returncode == 1, proc.stderr
    payload = _parse_stdout_json(proc)
    assert payload["code"] == 1
    assert payload["reason"] == "COVERAGE_BELOW_THRESHOLD"
    assert cast(float, payload["coverage_pct"]) < 85.0


def test_check_budget_rejects_flag_injection_base_ref(tmp_path: Path) -> None:
    repo, contract_path, baseline_path = _make_sample_repo(tmp_path)
    assert _make_baseline(repo, contract_path, baseline_path).returncode == 0

    proc = _run_cli(
        [
            "check-budget",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
            "--base-ref",
            "--output=/tmp/evil",
        ]
    )
    assert proc.returncode == 2


def test_dual_budget_approves_moved_block_within_limits(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    moved_body = "\n".join(f"    v{i} = x + {i}" for i in range(1, 26))
    src_a = f"def alpha(x: int) -> int:\n{moved_body}\n    return v25\n"
    _git_init_and_commit(
        repo,
        {
            "pkg/__init__.py": "",
            "pkg/a.py": src_a,
            "pkg/b.py": "def beta() -> int:\n    return 0\n",
            "tests/test_a.py": "def test_ok() -> None:\n    assert True\n",
        },
    )
    contract_path = _write_contract(
        tmp_path / "contract.json",
        target_files=["pkg/a.py", "pkg/b.py"],
        line_slices=[{"path": "pkg/a.py", "start_line": 1, "end_line": 27}],
    )
    baseline_path = tmp_path / "baseline.json"
    assert _make_baseline(repo, contract_path, baseline_path).returncode == 0

    # Move alpha verbatim from pkg/a.py to pkg/b.py and leave a thin import.
    (repo / "pkg/a.py").write_text("from .b import alpha\n", encoding="utf-8")
    (repo / "pkg/b.py").write_text(
        "def beta() -> int:\n    return 0\n\n" + src_a,
        encoding="utf-8",
    )
    proc = _run_cli(
        [
            "check-budget",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
            "--base-ref",
            "HEAD",
        ]
    )
    assert proc.returncode == 0, f"stdout={proc.stdout} stderr={proc.stderr}"
    payload = _parse_stdout_json(proc)
    assert payload["status"] == "PASS"
    assert cast(int, payload["l_move"]) > 0
    assert cast(int, payload["l_move"]) <= 350
    assert cast(int, payload["l_churn"]) <= 75
    assert cast(float, payload["l_eff"]) <= 100.0
    assert cast(int, payload["files_touched"]) <= 6


def test_dual_budget_fails_when_exceeding_churn_or_move_or_eff_or_files(
    tmp_path: Path,
) -> None:
    # Case 1: L_churn > 75
    repo1 = tmp_path / "r1"
    _git_init_and_commit(
        repo1,
        {"pkg/m.py": "x = 0\n", "tests/test_m.py": "def test_m() -> None:\n    assert True\n"},
    )
    c1 = _write_contract(
        tmp_path / "c1.json",
        target_files=["pkg/m.py"],
        line_slices=[{"path": "pkg/m.py", "start_line": 1, "end_line": 1}],
    )
    b1 = tmp_path / "b1.json"
    assert _make_baseline(repo1, c1, b1).returncode == 0
    (repo1 / "pkg/m.py").write_text(
        "\n".join(f"x_{i} = {i}" for i in range(80)) + "\n",
        encoding="utf-8",
    )
    p1 = _run_cli(
        ["check-budget", "--repo-root", str(repo1), "--baseline", str(b1), "--contract", str(c1)]
    )
    assert p1.returncode == 1
    d1 = _parse_stdout_json(p1)
    assert d1["allow_self_heal"] is True
    assert cast(int, d1["l_churn"]) > 75

    # Case 2: L_move > 350
    repo2 = tmp_path / "r2"
    big_body = "\n".join(f"    v{i} = x + {i}" for i in range(1, 360))
    big_fn = f"def huge(x: int) -> int:\n{big_body}\n    return v359\n"
    _git_init_and_commit(
        repo2,
        {
            "pkg/a.py": big_fn,
            "pkg/b.py": "y = 1\n",
            "tests/test_m.py": "def test_m() -> None:\n    assert True\n",
        },
    )
    c2 = _write_contract(
        tmp_path / "c2.json",
        target_files=["pkg/a.py", "pkg/b.py"],
        line_slices=[{"path": "pkg/a.py", "start_line": 1, "end_line": 362}],
    )
    b2 = tmp_path / "b2.json"
    assert _make_baseline(repo2, c2, b2).returncode == 0
    (repo2 / "pkg/a.py").write_text("from .b import huge\n", encoding="utf-8")
    (repo2 / "pkg/b.py").write_text("y = 1\n\n" + big_fn, encoding="utf-8")
    p2 = _run_cli(
        ["check-budget", "--repo-root", str(repo2), "--baseline", str(b2), "--contract", str(c2)]
    )
    assert p2.returncode == 1
    d2 = _parse_stdout_json(p2)
    assert cast(int, d2["l_move"]) > 350

    # Case 3: L_eff > 100 while L_churn <= 75 and L_move <= 350
    repo3 = tmp_path / "r3"
    eff_body = "\n".join(f"    v{i} = x + {i}" for i in range(1, 305))
    eff_fn = f"def mover(x: int) -> int:\n{eff_body}\n    return v304\n"
    _git_init_and_commit(
        repo3,
        {
            "pkg/a.py": eff_fn,
            "pkg/b.py": "y = 1\n",
            "tests/test_m.py": "def test_m() -> None:\n    assert True\n",
        },
    )
    c3 = _write_contract(
        tmp_path / "c3.json",
        target_files=["pkg/a.py", "pkg/b.py"],
        line_slices=[{"path": "pkg/a.py", "start_line": 1, "end_line": 307}],
    )
    b3 = tmp_path / "b3.json"
    assert _make_baseline(repo3, c3, b3).returncode == 0
    (repo3 / "pkg/a.py").write_text("from .b import mover\n", encoding="utf-8")
    churn_lines = "\n".join(f"c_{i} = {i}" for i in range(72))
    (repo3 / "pkg/b.py").write_text(f"{churn_lines}\n\n{eff_fn}", encoding="utf-8")
    p3 = _run_cli(
        ["check-budget", "--repo-root", str(repo3), "--baseline", str(b3), "--contract", str(c3)]
    )
    assert p3.returncode == 1
    d3 = _parse_stdout_json(p3)
    assert cast(int, d3["l_move"]) <= 350
    assert cast(int, d3["l_churn"]) <= 75
    assert cast(float, d3["l_eff"]) > 100.0

    # Case 4: > 6 files touched
    repo4 = tmp_path / "r4"
    files = {f"pkg/f{i}.py": f"v = {i}\n" for i in range(7)}
    files["tests/test_m.py"] = "def test_m() -> None:\n    assert True\n"
    _git_init_and_commit(repo4, files)
    c4 = _write_contract(
        tmp_path / "c4.json",
        target_files=["pkg/f0.py"],
        line_slices=[{"path": "pkg/f0.py", "start_line": 1, "end_line": 1}],
    )
    b4 = tmp_path / "b4.json"
    assert _make_baseline(repo4, c4, b4).returncode == 0
    for i in range(7):
        (repo4 / f"pkg/f{i}.py").write_text(f"v = {i + 10}\n", encoding="utf-8")
    p4 = _run_cli(
        ["check-budget", "--repo-root", str(repo4), "--baseline", str(b4), "--contract", str(c4)]
    )
    assert p4.returncode == 1
    assert cast(int, _parse_stdout_json(p4)["files_touched"]) == 7


@pytest.mark.parametrize(
    "mutation",
    [
        "operation_id",
        "paths",
        "methods",
        "components_schema",
        "required",
        "enum",
        "status_code",
        "headers",
        "defs",
    ],
)
def test_wire_snapshot_openapi_schema_drift_exits_11(tmp_path: Path, mutation: str) -> None:
    repo, contract_path, baseline_path = _make_sample_repo(tmp_path)
    snap_data = tmp_path / "wire_snapshot.json"
    base_doc: dict[str, object] = {
        "openapi": "3.1.0",
        "paths": {
            "/items": {
                "get": {
                    "operationId": "listItems",
                    "responses": {
                        "200": {"headers": {"X-Trace": {"type": "string"}}},
                    },
                }
            }
        },
        "components": {
            "schemas": {
                "Item": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {"status": {"type": "string", "enum": ["a", "b"]}},
                }
            }
        },
        "$defs": {"Tag": {"type": "string"}},
    }
    snap_data.write_text(json.dumps(base_doc), encoding="utf-8")
    emitter = tmp_path / "emit_wire.py"
    emitter.write_text(
        f"from pathlib import Path\nprint(Path({str(snap_data)!r}).read_text(encoding='utf-8'))\n",
        encoding="utf-8",
    )
    cfg = repo / "harness.toml"
    cfg.write_text(
        "[gardening.cross_repo]\n"
        f"wire_snapshot_cmd = [{json.dumps(sys.executable)}, {json.dumps(str(emitter))}]\n",
        encoding="utf-8",
    )
    _git(repo, "add", "harness.toml")
    _git(repo, "commit", "-m", "add harness config")

    assert (
        _make_baseline(
            repo, contract_path, baseline_path, extra_args=["--config", str(cfg)]
        ).returncode
        == 0
    )

    mutated = json.loads(json.dumps(base_doc))
    if mutation == "operation_id":
        mutated["paths"]["/items"]["get"]["operationId"] = "listAllItems"
    elif mutation == "paths":
        mutated["paths"]["/v2/items"] = mutated["paths"].pop("/items")
    elif mutation == "methods":
        mutated["paths"]["/items"]["post"] = mutated["paths"]["/items"].pop("get")
    elif mutation == "components_schema":
        mutated["components"]["schemas"]["Item"]["properties"]["extra"] = {"type": "integer"}
    elif mutation == "required":
        mutated["components"]["schemas"]["Item"]["required"] = ["id", "status"]
    elif mutation == "enum":
        mutated["components"]["schemas"]["Item"]["properties"]["status"]["enum"] = ["a", "b", "c"]
    elif mutation == "status_code":
        mutated["paths"]["/items"]["get"]["responses"]["201"] = mutated["paths"]["/items"]["get"][
            "responses"
        ].pop("200")
    elif mutation == "headers":
        mutated["paths"]["/items"]["get"]["responses"]["200"]["headers"]["X-New"] = {
            "type": "string"
        }
    elif mutation == "defs":
        mutated["$defs"]["Tag"] = {"type": "integer"}
    snap_data.write_text(json.dumps(mutated), encoding="utf-8")

    proc = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
            "--config",
            str(cfg),
        ]
    )
    assert proc.returncode == 11, (
        f"mutation={mutation}: rc={proc.returncode} stdout={proc.stdout} stderr={proc.stderr}"
    )
    payload = _parse_stdout_json(proc)
    assert payload["code"] == 11
    assert payload["reason"] == "EXIT_CONTRACT_DRIFT"
    assert payload["allow_self_heal"] is False


def test_public_python_all_and_reexport_signature_parity_and_drift_exit_11(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    _git_init_and_commit(
        repo,
        {
            "pkg/__init__.py": "from .impl import foo as bar\n__all__ = ['bar']\n",
            "pkg/impl.py": (
                "def foo(a: int, b: str = 'x', *, flag: bool = False) -> int:\n    return a\n"
            ),
            "pkg/implicit.py": (
                "def pub_fn(x: int) -> int:\n    return x\n\ndef _priv() -> None:\n    pass\n"
            ),
            "tests/test_pkg.py": "def test_ok() -> None:\n    assert True\n",
        },
    )
    contract_path = _write_contract(
        tmp_path / "contract.json",
        target_files=["pkg/impl.py"],
        line_slices=[{"path": "pkg/impl.py", "start_line": 1, "end_line": 2}],
        public_export_modules=["pkg", "pkg.implicit"],
    )
    baseline_path = tmp_path / "baseline.json"
    assert _make_baseline(repo, contract_path, baseline_path).returncode == 0

    # Safe refactor: move body to helper preserving re-export and signature -> PASS.
    (repo / "pkg/impl.py").write_text(
        "def _helper(val: int) -> int:\n    return val\n\n"
        "def foo(a: int, b: str = 'x', *, flag: bool = False) -> int:\n    return _helper(a)\n",
        encoding="utf-8",
    )
    ok_proc = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert ok_proc.returncode == 0, f"stdout={ok_proc.stdout} stderr={ok_proc.stderr}"

    # Break 1: remove default on re-exported foo -> exit 11.
    (repo / "pkg/impl.py").write_text(
        "def foo(a: int, b: str, *, flag: bool = False) -> int:\n    return a\n",
        encoding="utf-8",
    )
    fail_sig = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert fail_sig.returncode == 11
    assert _parse_stdout_json(fail_sig)["allow_self_heal"] is False

    # Restore impl and Break 2: drop symbol from __all__ -> exit 11.
    (repo / "pkg/impl.py").write_text(
        "def foo(a: int, b: str = 'x', *, flag: bool = False) -> int:\n    return a\n",
        encoding="utf-8",
    )
    (repo / "pkg/__init__.py").write_text(
        "from .impl import foo as bar\n__all__ = []\n", encoding="utf-8"
    )
    fail_all = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert fail_all.returncode == 11

    # Restore __init__ and Break 3: remove implicit public symbol (no __all__) -> exit 11.
    (repo / "pkg/__init__.py").write_text(
        "from .impl import foo as bar\n__all__ = ['bar']\n", encoding="utf-8"
    )
    (repo / "pkg/implicit.py").write_text("def _priv() -> None:\n    pass\n", encoding="utf-8")
    fail_impl = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
        ]
    )
    assert fail_impl.returncode == 11


def test_runtime_snapshot_route_order_handlers_pydantic_and_monotonic_drop(
    tmp_path: Path,
) -> None:
    repo, contract_path, baseline_path = _make_sample_repo(tmp_path)
    snap_file = tmp_path / "runtime_snap.json"
    base_snap = {
        "routes": [["/items/me", ["GET"]], ["/items/{id}", ["GET", "POST"]]],
        "exception_handlers": ["ValueError", "KeyError"],
        "pydantic_models": {"ItemModel": True, "OrderModel": True},
    }
    snap_file.write_text(json.dumps(base_snap), encoding="utf-8")
    emitter = tmp_path / "emit_runtime.py"
    emitter.write_text(
        f"from pathlib import Path\nprint(Path({str(snap_file)!r}).read_text(encoding='utf-8'))\n",
        encoding="utf-8",
    )
    cfg = repo / "harness.toml"
    cfg.write_text(
        "[gardening.runtime_snapshot]\n"
        "enabled = true\n"
        f"command = [{json.dumps(sys.executable)}, {json.dumps(str(emitter))}]\n"
        "timeout_seconds = 15\n",
        encoding="utf-8",
    )
    _git(repo, "add", "harness.toml")
    _git(repo, "commit", "-m", "enable runtime snapshot")

    assert (
        _make_baseline(
            repo, contract_path, baseline_path, extra_args=["--config", str(cfg)]
        ).returncode
        == 0
    )

    # Strict monotonic drop passes (10.0 < 15.0).
    ok_proc = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
            "--config",
            str(cfg),
            "--metric-after",
            "10.0",
        ]
    )
    assert ok_proc.returncode == 0, f"stdout={ok_proc.stdout} stderr={ok_proc.stderr}"

    # Equal metric fails monotonic check (15.0 >= 15.0).
    eq_proc = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
            "--config",
            str(cfg),
            "--metric-after",
            "15.0",
        ]
    )
    assert eq_proc.returncode == 1
    assert _parse_stdout_json(eq_proc)["reason"] == "METRIC_NOT_MONOTONIC"

    # Inverted route order fails N6 (exit 1).
    inv = dict(base_snap)
    inv["routes"] = [["/items/{id}", ["GET", "POST"]], ["/items/me", ["GET"]]]
    snap_file.write_text(json.dumps(inv), encoding="utf-8")
    inv_proc = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
            "--config",
            str(cfg),
            "--metric-after",
            "9.0",
        ]
    )
    assert inv_proc.returncode == 1
    assert _parse_stdout_json(inv_proc)["reason"] == "RUNTIME_ROUTES_MISMATCH"

    # Changed exception handlers fails N6 (exit 1).
    bad_handlers = dict(base_snap)
    bad_handlers["exception_handlers"] = ["ValueError"]
    snap_file.write_text(json.dumps(bad_handlers), encoding="utf-8")
    h_proc = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
            "--config",
            str(cfg),
            "--metric-after",
            "9.0",
        ]
    )
    assert h_proc.returncode == 1
    assert _parse_stdout_json(h_proc)["reason"] == "RUNTIME_HANDLERS_MISMATCH"

    # Changed __pydantic_complete__ fails N6 (exit 1).
    bad_models = dict(base_snap)
    bad_models["pydantic_models"] = {"ItemModel": True, "OrderModel": False}
    snap_file.write_text(json.dumps(bad_models), encoding="utf-8")
    m_proc = _run_cli(
        [
            "verify",
            "--repo-root",
            str(repo),
            "--baseline",
            str(baseline_path),
            "--contract",
            str(contract_path),
            "--config",
            str(cfg),
            "--metric-after",
            "9.0",
        ]
    )
    assert m_proc.returncode == 1
    assert _parse_stdout_json(m_proc)["reason"] == "RUNTIME_PYDANTIC_MISMATCH"


def test_anti_toctou_json_rejects_duplicate_keys_oversized_symlink_and_cc(
    tmp_path: Path,
) -> None:
    repo, contract_path, baseline_path = _make_sample_repo(tmp_path)

    # Duplicate key
    dup = tmp_path / "dup.json"
    dup.write_text('{"schema_version": "1.0", "schema_version": "1.0"}\n', encoding="utf-8")
    assert _make_baseline(repo, dup, baseline_path).returncode == 2

    # Oversized > 1 MiB
    big = tmp_path / "big.json"
    big.write_text("{" + ('"a":1,' * 200_000) + '"b":1}', encoding="utf-8")
    assert _make_baseline(repo, big, baseline_path).returncode == 2

    # Symlink rejected (O_NOFOLLOW)
    sym = tmp_path / "sym.json"
    sym.symlink_to(contract_path)
    assert _make_baseline(repo, sym, baseline_path).returncode == 2

    # Unsafe Unicode Cc/Cf rejected
    cc = tmp_path / "cc.json"
    content = contract_path.read_text(encoding="utf-8").replace("compute", "comp\\u202eute")
    cc.write_text(content, encoding="utf-8")
    assert _make_baseline(repo, cc, baseline_path).returncode == 2
