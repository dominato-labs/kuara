"""Deterministic offline tests for gardening_planner.py (Node N1 - Zone 1)."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "harness" / "packs" / "python" / "scripts" / "gardening_planner.py"
ENTROPY_SCRIPT = REPO_ROOT / "harness" / "packs" / "python" / "scripts" / "gardening_entropy.py"

NOW_UTC = "2026-06-15T12:00:00Z"


def _run_planner(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )


def _run_entropy(repo_root: Path, out_path: Path) -> dict[str, object]:
    proc = subprocess.run(
        [
            sys.executable,
            str(ENTROPY_SCRIPT),
            "--repo-root",
            str(repo_root),
            "--output",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(out_path.read_text(encoding="utf-8"))


def _git_init_and_commit(
    repo: Path,
    files: dict[str, str],
    *,
    commit_epoch: int,
) -> None:
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test Author",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test Author",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_AUTHOR_DATE": f"{commit_epoch} +0000",
            "GIT_COMMITTER_DATE": f"{commit_epoch} +0000",
            "LC_ALL": "C",
        }
    )
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True, env=env)
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, capture_output=True, env=env)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", "synthetic commit"],
        check=True,
        capture_output=True,
        env=env,
    )


def _make_bumpy_function(name: str = "build_router") -> str:
    return (
        f"def {name}(a, b, c, d):\n"
        "    total = 0\n"
        "    if a:\n"
        "        for i in range(3):\n"
        "            if i > 0:\n"
        "                total += i\n"
        "            else:\n"
        "                total += 1\n"
        "    x = total + 1\n"
        "    if b:\n"
        "        for j in range(3):\n"
        "            if j > 1 and c:\n"
        "                total += j\n"
        "            elif d:\n"
        "                total -= 1\n"
        "    return total + x\n"
    )


def test_stdlib_only_imports() -> None:
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    stdlib = set(sys.stdlib_module_names)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    non_stdlib = sorted(imported - stdlib - {"__future__"})
    assert non_stdlib == []


def test_planner_invalid_inputs_and_anti_toctou_exit_2(tmp_path: Path) -> None:
    entropy_path = tmp_path / "entropy.json"
    entropy_path.write_text('{"schema_version": "2.0", "schema_version": "2.0"}', encoding="utf-8")
    proc = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--entropy-report",
            str(entropy_path),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 2

    # Oversized entropy report (> 1_048_576 bytes)
    big_path = tmp_path / "big.json"
    big_path.write_text('{"pad": "' + ("a" * 1_048_600) + '"}', encoding="utf-8")
    proc = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--entropy-report",
            str(big_path),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 2

    # Symlink rejected via O_NOFOLLOW
    target = tmp_path / "real.json"
    target.write_text("{}", encoding="utf-8")
    link = tmp_path / "link.json"
    link.symlink_to(target)
    proc = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--entropy-report",
            str(link),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 2

    # Duplicate key in ledger rejected
    valid_entropy = tmp_path / "valid_entropy.json"
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "mod.py").write_text(_make_bumpy_function(), encoding="utf-8")
    _run_entropy(tmp_path, valid_entropy)

    dup_ledger = tmp_path / "dup_ledger.json"
    dup_ledger.write_text(
        '{"schema_version": "1.0", "nodes": {}, "nodes": {}, "edges": []}',
        encoding="utf-8",
    )
    proc = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--entropy-report",
            str(valid_entropy),
            "--ledger",
            str(dup_ledger),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 2

    # Duplicate key in active-prs-json rejected
    dup_prs = tmp_path / "dup_prs.json"
    dup_prs.write_text(
        '{"open_draft_prs": [], "open_draft_prs": [], "active_branches_14d": []}',
        encoding="utf-8",
    )
    proc = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--entropy-report",
            str(valid_entropy),
            "--active-prs-json",
            str(dup_prs),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 2


def test_planner_rejects_cc_cf_unicode_and_bad_args(tmp_path: Path) -> None:
    bad_entropy = tmp_path / "bad_unicode.json"
    payload: dict[str, object] = {
        "schema_version": "2.0",
        "repo": {"git_history_available": False, "analyzed_files": 0},
        "summary": {
            "total_functions": 0,
            "bumpy_roads": 0,
            "scc_top_count": 0,
            "scc_full_count": 0,
            "masked_scc_edges": 0,
            "clone_groups": 0,
            "type_escapes_total": 0,
            "ingested_sensor_violations": 0,
        },
        "files": [{"path": "pkg/\u202emod.py"}],
        "dependency_graph": {
            "modules": [],
            "sccs_top": [],
            "sccs_full": [],
            "masked_scc_edges": [],
        },
        "clones": [],
        "ingested_sensors": [],
    }
    bad_entropy.write_text(json.dumps(payload), encoding="utf-8")
    proc = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--entropy-report",
            str(bad_entropy),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 2

    # Missing --node-id with --record-regression
    proc = _run_planner(["--repo-root", str(tmp_path), "--record-regression"])
    assert proc.returncode == 2


def test_mikado_regression_creates_prereq_and_quarantines_at_two_attempts(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / ".gardening" / "debt_ledger.json"
    node_id = "m1:pkg/router.py:build_router"

    # 1st failure -> Regressão = Novo Nó + Reversão Total
    proc1 = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--ledger",
            str(ledger),
            "--record-regression",
            "--node-id",
            node_id,
            "--regression-reason",
            "TEST_FAILURE",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc1.returncode == 0, proc1.stderr
    data1 = json.loads(ledger.read_text(encoding="utf-8"))
    assert data1["schema_version"] == "1.0"
    assert data1["nodes"][node_id]["attempts"] == 1
    assert data1["nodes"][node_id]["reverted"] is True
    prereq_id = f"{node_id}__prereq_1"
    assert prereq_id in data1["nodes"]
    assert data1["nodes"][prereq_id]["status"] == "PENDING"
    assert {"from": node_id, "to": prereq_id} in data1["edges"]

    # 2nd failure -> QUARANTINED
    proc2 = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--ledger",
            str(ledger),
            "--record-regression",
            "--node-id",
            node_id,
            "--regression-reason",
            "BUDGET_EXCEEDED",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc2.returncode == 0, proc2.stderr
    data2 = json.loads(ledger.read_text(encoding="utf-8"))
    assert data2["nodes"][node_id]["attempts"] == 2
    assert data2["nodes"][node_id]["status"] == "QUARANTINED"


def test_ledger_cycle_rejected_with_exit_2(tmp_path: Path) -> None:
    ledger = tmp_path / "cyclic_ledger.json"
    ledger.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "nodes": {
                    "a": {
                        "status": "PENDING",
                        "attempts": 0,
                        "movement": "",
                        "target_files": [],
                        "reason_code": "",
                        "escalation": "",
                        "reverted": False,
                        "prereq_of": "",
                    },
                    "b": {
                        "status": "PENDING",
                        "attempts": 0,
                        "movement": "",
                        "target_files": [],
                        "reason_code": "",
                        "escalation": "",
                        "reverted": False,
                        "prereq_of": "",
                    },
                },
                "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}],
            }
        ),
        encoding="utf-8",
    )
    proc = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--ledger",
            str(ledger),
            "--record-regression",
            "--node-id",
            "a",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 2


def test_cooling_off_72h_and_override_zero(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    # NOW_UTC = 2026-06-15T12:00:00Z -> epoch 1781524800
    now_epoch = 1781524800
    recent_epoch = now_epoch - (10 * 3600)  # 10 hours ago (< 72h)
    _git_init_and_commit(
        repo,
        {"pkg/__init__.py": "", "pkg/router.py": _make_bumpy_function()},
        commit_epoch=recent_epoch,
    )
    entropy_path = tmp_path / "entropy.json"
    _run_entropy(repo, entropy_path)
    contract_path = tmp_path / "contract.json"

    # Default 72h blocks recent file
    proc_blocked = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(contract_path),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc_blocked.returncode == 0, proc_blocked.stderr
    assert not contract_path.exists()

    # Override --cooling-off-hours 0 selects target
    proc_ok = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(contract_path),
            "--cooling-off-hours",
            "0",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc_ok.returncode == 0, proc_ok.stderr
    assert contract_path.exists()
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    assert contract["movement"] == "M1_EXTRACT_CLOSURE_ROUTER"


def test_active_prs_14d_mutex_per_package_and_global_breaker_5(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    old_epoch = 1781524800 - (200 * 3600)  # 200h ago (> 72h)
    _git_init_and_commit(
        repo,
        {
            "alpha/__init__.py": "",
            "alpha/mod_a.py": _make_bumpy_function("alpha_fn"),
            "beta/__init__.py": "",
            "beta/mod_b.py": _make_bumpy_function("beta_fn"),
        },
        commit_epoch=old_epoch,
    )
    entropy_path = tmp_path / "entropy.json"
    _run_entropy(repo, entropy_path)

    # 1) Active branch within 14d excludes alpha/mod_a.py -> picks beta/mod_b.py
    prs_branch = tmp_path / "prs_branch.json"
    prs_branch.write_text(
        json.dumps(
            {
                "open_draft_prs": [],
                "active_branches_14d": [
                    {
                        "branch": "feat/alpha-work",
                        "files": ["alpha/mod_a.py"],
                        "updated_at": "2026-06-10T12:00:00Z",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    c1 = tmp_path / "c1.json"
    p1 = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(c1),
            "--active-prs-json",
            str(prs_branch),
            "--ledger",
            str(tmp_path / "l1.json"),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert p1.returncode == 0, p1.stderr
    assert json.loads(c1.read_text(encoding="utf-8"))["target_files"] == ["beta/mod_b.py"]

    # 2) Mutex: 1 open Draft PR in package `alpha` blocks alpha/mod_a.py -> picks beta/mod_b.py
    prs_mutex = tmp_path / "prs_mutex.json"
    prs_mutex.write_text(
        json.dumps(
            {
                "open_draft_prs": [
                    {"number": 10, "domain_package": "alpha", "files": ["alpha/other.py"]}
                ],
                "active_branches_14d": [],
            }
        ),
        encoding="utf-8",
    )
    c2 = tmp_path / "c2.json"
    p2 = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(c2),
            "--active-prs-json",
            str(prs_mutex),
            "--ledger",
            str(tmp_path / "l2.json"),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert p2.returncode == 0, p2.stderr
    assert json.loads(c2.read_text(encoding="utf-8"))["target_files"] == ["beta/mod_b.py"]

    # 3) Global circuit breaker: >= 5 open Draft PRs blocks all selection
    prs_breaker = tmp_path / "prs_breaker.json"
    prs_breaker.write_text(
        json.dumps(
            {
                "open_draft_prs": [
                    {"number": i, "domain_package": f"other{i}", "files": [f"other{i}/x.py"]}
                    for i in range(5)
                ],
                "active_branches_14d": [],
            }
        ),
        encoding="utf-8",
    )
    c3 = tmp_path / "c3.json"
    p3 = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(c3),
            "--active-prs-json",
            str(prs_breaker),
            "--ledger",
            str(tmp_path / "l3.json"),
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert p3.returncode == 0, p3.stderr
    assert not c3.exists()


def test_mock_target_scanner_detects_patch_and_monkeypatch_anchors(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "router.py").write_text(_make_bumpy_function("build_router"), encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_router.py").write_text(
        "from unittest import mock\n"
        "import unittest.mock\n"
        "import pkg.router\n"
        "\n"
        "def test_a(monkeypatch):\n"
        "    with mock.patch('pkg.router.build_router'):\n"
        "        pass\n"
        "    with unittest.mock.patch('pkg.router.helper'):\n"
        "        pass\n"
        "    monkeypatch.setattr('pkg.router.FLAG', True)\n"
        "    monkeypatch.setattr(pkg.router, 'OTHER', 1)\n",
        encoding="utf-8",
    )

    entropy_path = tmp_path / "entropy.json"
    _run_entropy(repo, entropy_path)
    contract_path = tmp_path / "contract.json"
    proc = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(contract_path),
            "--cooling-off-hours",
            "0",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 0, proc.stderr
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    anchors = contract["immutable_mock_anchors"]
    targets = {(a["target"], a["kind"]) for a in anchors}
    assert ("pkg.router.build_router", "mock_patch") in targets
    assert ("pkg.router.helper", "mock_patch") in targets
    assert ("pkg.router.FLAG", "monkeypatch_setattr") in targets
    assert ("pkg.router.OTHER", "monkeypatch_setattr") in targets


def test_mock_target_scanner_vetoes_unpreservable_nested_anchor(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "router.py").write_text(_make_bumpy_function("build_router"), encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_router.py").write_text(
        "from unittest.mock import patch\n"
        "def test_nested():\n"
        "    with patch('pkg.router.build_router.<locals>.inner'):\n"
        "        pass\n",
        encoding="utf-8",
    )
    entropy_path = tmp_path / "entropy.json"
    _run_entropy(repo, entropy_path)
    contract_path = tmp_path / "contract.json"
    ledger_path = repo / ".gardening" / "debt_ledger.json"
    proc = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(contract_path),
            "--ledger",
            str(ledger_path),
            "--cooling-off-hours",
            "0",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 0, proc.stderr
    assert not contract_path.exists()
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    node = ledger["nodes"]["m1:pkg/router.py:build_router"]
    assert node["reason_code"] == "UNPRESERVABLE_MOCK_ANCHOR"


def test_symtable_vetoes_nonlocal_and_mutable_closure_state(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "stateful.py").write_text(
        "def make_counter(flag, limit):\n"
        "    count = 0\n"
        "    def step(x):\n"
        "        nonlocal count\n"
        "        if flag:\n"
        "            for i in range(limit):\n"
        "                if i > x:\n"
        "                    count += 1\n"
        "        if x > 0:\n"
        "            for j in range(limit):\n"
        "                if j == x:\n"
        "                    count += 2\n"
        "        return count\n"
        "    return step\n"
        "\n"
        "def make_collector(flag, limit):\n"
        "    items = []\n"
        "    def collect(x):\n"
        "        if flag:\n"
        "            for i in range(limit):\n"
        "                if i > x:\n"
        "                    items.append(i)\n"
        "        if x > 0:\n"
        "            for j in range(limit):\n"
        "                if j == x:\n"
        "                    items.append(j)\n"
        "        return items\n"
        "    return collect\n",
        encoding="utf-8",
    )

    entropy_path = tmp_path / "entropy.json"
    _run_entropy(repo, entropy_path)
    contract_path = tmp_path / "contract.json"
    ledger_path = repo / ".gardening" / "debt_ledger.json"

    proc = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(contract_path),
            "--ledger",
            str(ledger_path),
            "--cooling-off-hours",
            "0",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 0, proc.stderr
    assert not contract_path.exists()
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    counter_node = ledger["nodes"]["m1:pkg/stateful.py:make_counter"]
    collector_node = ledger["nodes"]["m1:pkg/stateful.py:make_collector"]
    assert counter_node["reason_code"] == "SYMTABLE_NONLOCAL_OR_MUTABLE_CLOSURE"
    assert collector_node["reason_code"] == "SYMTABLE_NONLOCAL_OR_MUTABLE_CLOSURE"


def test_scc_optimal_cut_edge_and_contract_schema(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "cyc").mkdir(parents=True)
    (repo / "cyc" / "__init__.py").write_text("", encoding="utf-8")
    # Cycle: a -> b -> c -> a; plus extra fan-out/fan-in on b via hub
    (repo / "cyc" / "hub.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "cyc" / "a.py").write_text(
        "import cyc.b\ndef fn_a():\n    return cyc.b\n", encoding="utf-8"
    )
    (repo / "cyc" / "b.py").write_text(
        "import cyc.c\nimport cyc.hub\ndef fn_b():\n    return cyc.c, cyc.hub\n",
        encoding="utf-8",
    )
    (repo / "cyc" / "c.py").write_text(
        "import cyc.a\ndef fn_c():\n    return cyc.a\n", encoding="utf-8"
    )
    # Edges and (ca + ce):
    # a: ca=1 (from c), ce=1 (to b) -> total 2
    # b: ca=1 (from a), ce=2 (to c, hub) -> total 3
    # c: ca=1 (from b), ce=1 (to a) -> total 2
    # Cut costs: (a,b)=5, (b,c)=5, (c,a)=4 -> optimal edge is (cyc.c -> cyc.a)!

    entropy_path = tmp_path / "entropy.json"
    _run_entropy(repo, entropy_path)
    contract_path = tmp_path / "contract.json"
    proc = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(contract_path),
            "--cooling-off-hours",
            "0",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 0, proc.stderr
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    assert set(contract.keys()) == {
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
    assert contract["schema_version"] == "1.0"
    assert contract["movement"] == "M2_BREAK_CYCLE_DIP"
    assert contract["node_id"] == "m2:cyc/c.py->cyc/a.py"
    assert contract["target_files"] == ["cyc/a.py", "cyc/c.py"]
    assert contract["dual_budget"] == {
        "max_move_lines": 350,
        "max_churn_lines": 75,
        "max_effective_lines": 100.0,
        "max_files": 6,
    }


def test_clone_movement_m4_contract_emitted(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "dup").mkdir(parents=True)
    (repo / "dup" / "__init__.py").write_text("", encoding="utf-8")
    block = (
        "def process_one(alpha, beta, gamma):\n"
        "    total = alpha + beta\n"
        "    if total > gamma:\n"
        "        result = total * 2 - gamma\n"
        "    else:\n"
        "        result = gamma - total + 1\n"
        "    return result + alpha\n"
    )
    block2 = (
        "def process_two(x_val, y_val, z_val):\n"
        "    acc = x_val + y_val\n"
        "    if acc > z_val:\n"
        "        out = acc * 5 - z_val\n"
        "    else:\n"
        "        out = z_val - acc + 9\n"
        "    return out + x_val\n"
    )
    (repo / "dup" / "one.py").write_text(block, encoding="utf-8")
    (repo / "dup" / "two.py").write_text(block2, encoding="utf-8")

    entropy_path = tmp_path / "entropy.json"
    entropy = _run_entropy(repo, entropy_path)
    clones = entropy["clones"]
    assert isinstance(clones, list) and len(cast(list[object], clones)) >= 1

    contract_path = tmp_path / "contract.json"
    proc = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(contract_path),
            "--cooling-off-hours",
            "0",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 0, proc.stderr
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    assert contract["movement"] == "M4_CONSOLIDATE_CLONES"
    assert contract["target_files"] == ["dup/one.py", "dup/two.py"]


def test_planner_blocks_cross_repo_frozen_path_with_handoff(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "contracts").mkdir(parents=True)
    (repo / "contracts" / "service.py").write_text(
        _make_bumpy_function("contract_fn"), encoding="utf-8"
    )
    (repo / "pkg").mkdir()
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "api.py").write_text(_make_bumpy_function("public_fn"), encoding="utf-8")

    # Config declaring pkg.api as public export (uses default frozen_paths contracts/**)
    cfg = tmp_path / "harness.toml"
    cfg.write_text(
        '[gardening.cross_repo]\npublic_export_modules = ["pkg.api"]\n',
        encoding="utf-8",
    )

    entropy_path = tmp_path / "entropy.json"
    _run_entropy(repo, entropy_path)
    contract_path = tmp_path / "contract.json"
    ledger_path = repo / ".gardening" / "debt_ledger.json"

    proc = _run_planner(
        [
            "--repo-root",
            str(repo),
            "--entropy-report",
            str(entropy_path),
            "--contract-out",
            str(contract_path),
            "--ledger",
            str(ledger_path),
            "--config",
            str(cfg),
            "--cooling-off-hours",
            "0",
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 0, proc.stderr
    assert not contract_path.exists()
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    frozen_node = ledger["nodes"]["m1:contracts/service.py:contract_fn"]
    assert frozen_node["status"] == "BLOCKED_CROSS_REPO"
    assert frozen_node["reason_code"] == "FROZEN_OR_PUBLIC_BOUNDARY"
    assert frozen_node["escalation"] == "cross-repo-handoff"

    public_node = ledger["nodes"]["m1:pkg/api.py:public_fn"]
    assert public_node["status"] == "BLOCKED_CROSS_REPO"
    assert public_node["escalation"] == "cross-repo-handoff"


@pytest.mark.parametrize("bad_hours", ["-1", "abc"])
def test_invalid_cooling_off_hours_exits_2(tmp_path: Path, bad_hours: str) -> None:
    proc = _run_planner(
        [
            "--repo-root",
            str(tmp_path),
            "--cooling-off-hours",
            bad_hours,
            "--now-utc",
            NOW_UTC,
        ]
    )
    assert proc.returncode == 2
