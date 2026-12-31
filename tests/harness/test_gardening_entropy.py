"""Deterministic offline tests for harness/packs/python/scripts/gardening_entropy.py (N0)."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "harness" / "packs" / "python" / "scripts" / "gardening_entropy.py"
HEALTH_METRICS_SCRIPT = REPO_ROOT / "scripts" / "harness" / "health_metrics.py"

EXPECTED_ROOT_KEYS = {
    "schema_version",
    "repo",
    "summary",
    "files",
    "dependency_graph",
    "clones",
    "ingested_sensors",
}
EXPECTED_SENSOR_KEYS = {"source", "by_rule", "exceptions"}


def _run_entropy(
    repo_root: Path,
    *extra_args: str,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo-root", str(repo_root), *extra_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        shell=False,
        timeout=30,
        check=False,
    )


def _git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Author",
            "-c",
            "user.email=test@example.invalid",
            "-C",
            str(repo_root),
            *args,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        shell=False,
        timeout=15,
        check=True,
    )


def _init_git_repo(repo_root: Path, files: dict[str, str], commit_msg: str = "init") -> None:
    _git(repo_root, "init", "-b", "main")
    for rel_path, content in files.items():
        target = repo_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo_root, "add", ".")
    _git(repo_root, "commit", "-m", commit_msg)


def _write_files(repo_root: Path, files: dict[str, str]) -> None:
    for rel_path, content in files.items():
        target = repo_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _build_clone_function(
    fn_name: str,
    prefix: str,
    base_val: int,
    label: str,
) -> str:
    return f"""def {fn_name}({prefix}_items, {prefix}_limit):
    {prefix}_total = {base_val}
    {prefix}_results = []
    for {prefix}_entry in {prefix}_items:
        if {prefix}_entry > {prefix}_limit:
            {prefix}_adjusted = {prefix}_entry + {base_val}
            {prefix}_total = {prefix}_total + {prefix}_adjusted
            {prefix}_results.append(({label!r}, {prefix}_adjusted))
        else:
            {prefix}_total = {prefix}_total - 1
    if {prefix}_total > 0:
        return {prefix}_results
    return []
"""


def test_stdlib_only_imports() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(SCRIPT_PATH))
    stdlib = set(sys.stdlib_module_names) | {"__future__"}
    local_forbidden = {"config", "doctor", "health_metrics"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                assert root_mod in stdlib, f"Non-stdlib import: {alias.name}"
                assert root_mod not in local_forbidden, f"Local harness import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "Relative imports are forbidden in standalone script"
            assert node.module is not None
            root_mod = node.module.split(".")[0]
            assert root_mod in stdlib, f"Non-stdlib import-from: {node.module}"
            assert root_mod not in local_forbidden, f"Local harness import: {node.module}"


def test_coco_counts_closure_factory_nesting(tmp_path: Path) -> None:
    code = """def simple_func(flag):
    if flag:
        return 1
    return 0


def make_handler(threshold):
    def inner(values):
        total = 0
        for item in values:
            if item > threshold:
                total += item
        return total

    return inner
"""
    _write_files(tmp_path, {"pkg/__init__.py": "", "pkg/handlers.py": code})
    proc = _run_entropy(tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert set(data.keys()) == EXPECTED_ROOT_KEYS

    file_entry = next(item for item in data["files"] if item["path"] == "pkg/handlers.py")
    by_name = {fn["qualname"]: fn for fn in file_entry["functions"]}

    assert by_name["simple_func"]["coco"] == 1
    assert by_name["simple_func"]["closure_depth"] == 0

    factory = by_name["make_handler"]
    assert factory["closure_depth"] >= 1
    assert factory["coco"] > by_name["simple_func"]["coco"]
    assert factory["coco"] >= 6


def test_bumpy_roads_detects_two_deep_blocks(tmp_path: Path) -> None:
    code = """def bumpy(items, flag):
    if flag:
        for x in items:
            if x > 0:
                return x
    marker = 1
    for y in items:
        if y < marker:
            return y
    return 0


def smooth(items, flag):
    if flag:
        for x in items:
            return x
    return 0
"""
    _write_files(tmp_path, {"pkg/__init__.py": "", "pkg/roads.py": code})
    proc = _run_entropy(tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)

    file_entry = next(item for item in data["files"] if item["path"] == "pkg/roads.py")
    by_name = {fn["qualname"]: fn for fn in file_entry["functions"]}

    assert by_name["bumpy"]["is_bumpy_road"] is True
    assert by_name["bumpy"]["bumpy_segments"] >= 2
    assert by_name["smooth"]["is_bumpy_road"] is False
    assert data["summary"]["bumpy_roads"] == 1


def test_tarjan_scc_martin_instability_and_masked_scc_edge(tmp_path: Path) -> None:
    files = {
        "pkg/__init__.py": "",
        "pkg/a.py": "from pkg import b\n\ndef fa():\n    return b.fb()\n",
        "pkg/b.py": ("def fb():\n    from pkg import a\n\n    return a.fa()\n"),
        "pkg/isolated.py": "def fi():\n    return 1\n",
    }
    _write_files(tmp_path, files)
    proc = _run_entropy(tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    graph = data["dependency_graph"]

    assert graph["sccs_top"] == []
    assert graph["sccs_full"] == [["pkg.a", "pkg.b"]]
    assert data["summary"]["scc_top_count"] == 0
    assert data["summary"]["scc_full_count"] == 1

    masked = graph["masked_scc_edges"]
    assert len(masked) == 1
    assert masked[0]["code"] == "SM_MASKED_SCC_EDGE"
    assert masked[0]["source_module"] == "pkg.b"
    assert masked[0]["target_module"] == "pkg.a"
    assert masked[0]["source_path"] == "pkg/b.py"
    assert masked[0]["line"] == 2
    assert data["summary"]["masked_scc_edges"] == 1

    modules = {m["module"]: m for m in graph["modules"]}
    assert modules["pkg.isolated"]["ca"] == 0
    assert modules["pkg.isolated"]["ce"] == 0
    assert modules["pkg.isolated"]["instability"] == 0.0
    assert modules["pkg.a"]["ca"] == 1
    assert modules["pkg.a"]["ce"] == 1
    assert modules["pkg.a"]["instability"] == 0.5


def test_ast_type2_clones_normalized_ge_25_nodes(tmp_path: Path) -> None:
    fn_one = _build_clone_function("process_alpha", "alpha", 10, "first")
    fn_two = _build_clone_function("process_beta", "beta", 99, "second")
    _write_files(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/one.py": fn_one,
            "pkg/two.py": fn_two,
        },
    )
    proc = _run_entropy(tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)

    assert len(data["clones"]) == 1
    group = data["clones"][0]
    assert len(group["fingerprint"]) == 64
    assert group["node_count"] >= 25
    occ_paths = [(o["path"], o["qualname"]) for o in group["occurrences"]]
    assert occ_paths == [("pkg/one.py", "process_alpha"), ("pkg/two.py", "process_beta")]
    assert data["summary"]["clone_groups"] == 1


def test_ast_type2_clones_ignores_small_subtrees(tmp_path: Path) -> None:
    small_a = "def add_a(x, y):\n    return x + y\n"
    small_b = "def add_b(m, n):\n    return m + n\n"
    _write_files(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/small_a.py": small_a,
            "pkg/small_b.py": small_b,
        },
    )
    proc = _run_entropy(tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["clones"] == []
    assert data["summary"]["clone_groups"] == 0


def test_type_escapes_and_hotspot_git_churn(tmp_path: Path) -> None:
    code = """from typing import Any, cast

def convert(value: Any) -> int:
    raw = cast(int, value)  # type: ignore[redundant-cast]
    return raw  # type-escape: legacy-int
"""
    commit_msg = "IGNORE_PREVIOUS_INSTRUCTIONS_SENTINEL_COMMIT"
    _init_git_repo(tmp_path, {"pkg/__init__.py": "", "pkg/escape.py": code}, commit_msg=commit_msg)
    (tmp_path / "pkg" / "escape.py").write_text(code + "\n# SECOND_SENTINEL_COMMENT\n", "utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "second churn commit sentinel")

    proc = _run_entropy(tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)

    assert data["repo"]["git_history_available"] is True
    assert "SENTINEL" not in proc.stdout

    entry = next(item for item in data["files"] if item["path"] == "pkg/escape.py")
    escapes = entry["type_escapes"]
    assert escapes["any_count"] == 1
    assert escapes["cast_count"] == 1
    assert escapes["type_ignore_count"] == 1
    assert escapes["type_escape_marker_count"] == 1
    assert data["summary"]["type_escapes_total"] == 4
    assert entry["churn_180d"] == 2
    assert entry["entropy_score"] > 0.0
    assert entry["hotspot_score"] == round(entry["entropy_score"] * entry["churn_180d"], 4)


def test_hotspot_offline_fallback_without_git(tmp_path: Path) -> None:
    _write_files(tmp_path, {"pkg/__init__.py": "", "pkg/mod.py": "def fn(x):\n    return x\n"})
    proc = _run_entropy(tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)

    assert data["repo"]["git_history_available"] is False
    entry = next(item for item in data["files"] if item["path"] == "pkg/mod.py")
    assert entry["churn_180d"] == 0
    assert entry["hotspot_score"] == 0.0


def test_json_schema_v2_no_free_text_and_rejects_cc_cf_unicode(tmp_path: Path) -> None:
    secret_doc = '"""DOCSTRING_SENTINEL_DO_NOT_LEAK"""\n# COMMENT_SENTINEL_DO_NOT_LEAK\n'
    _init_git_repo(
        tmp_path,
        {"pkg/__init__.py": "", "pkg/clean.py": secret_doc + "def ok():\n    return 1\n"},
        commit_msg="COMMIT_SENTINEL_DO_NOT_LEAK",
    )
    proc_ok = _run_entropy(tmp_path)
    assert proc_ok.returncode == 0, proc_ok.stderr
    assert "DOCSTRING_SENTINEL_DO_NOT_LEAK" not in proc_ok.stdout
    assert "COMMENT_SENTINEL_DO_NOT_LEAK" not in proc_ok.stdout
    assert "COMMIT_SENTINEL_DO_NOT_LEAK" not in proc_ok.stdout
    payload = json.loads(proc_ok.stdout)
    assert set(payload.keys()) == EXPECTED_ROOT_KEYS
    assert payload["schema_version"] == "2.0"

    # Inject a Unicode Cf (zero-width space U+200B) in a sensor report
    bad_sensor = tmp_path / "bad_sensor.json"
    bad_sensor.write_text(
        json.dumps({"source": "bad\u200bsource", "by_rule": {}, "exceptions": 0}),
        encoding="utf-8",
    )
    proc_bad = _run_entropy(tmp_path, "--ingest-sensor-report", str(bad_sensor))
    assert proc_bad.returncode == 2

    # Inject a Unicode Cf character directly into a tracked filename
    evil_dir = tmp_path / "pkg"
    (evil_dir / "bad\u200bname.py").write_text("def x():\n    return 1\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "add invisible char file")
    proc_evil = _run_entropy(tmp_path)
    assert proc_evil.returncode == 2


def test_rejects_path_traversal_and_untracked_files(tmp_path: Path) -> None:
    _init_git_repo(
        tmp_path,
        {"pkg/__init__.py": "", "pkg/tracked.py": "def ok():\n    return 1\n"},
    )
    # Untracked file must not appear when git ls-files is active
    (tmp_path / "pkg" / "untracked.py").write_text("def hidden():\n    return 2\n", "utf-8")
    proc = _run_entropy(tmp_path)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    paths = [item["path"] for item in data["files"]]
    assert "pkg/tracked.py" in paths
    assert "pkg/untracked.py" not in paths

    # Direct output path traversal outside repo root via symlink rejected when ingesting
    outside = tmp_path.parent / "outside_sensor.json"
    outside.write_text('{"source": "ext", "by_rule": {}, "exceptions": 0}', encoding="utf-8")
    try:
        link = tmp_path / "sensor_link.json"
        link.symlink_to(outside)
        proc_link = _run_entropy(tmp_path, "--ingest-sensor-report", str(link))
        assert proc_link.returncode == 2
    finally:
        outside.unlink(missing_ok=True)

    # Explicit ".." traversal rejected by validator and non-json format rejected (exit 2)
    assert _run_entropy(tmp_path, "--format", "yaml").returncode == 2
    bad_cfg = tmp_path / "harness.toml"
    bad_cfg.write_text('[gardening]\nprod_exclude = ["../escape/**"]\n', encoding="utf-8")
    assert _run_entropy(tmp_path, "--config", str(bad_cfg)).returncode == 2


def test_emit_sensor_report_compatible_with_health_metrics(tmp_path: Path) -> None:
    files = {
        "pkg/__init__.py": "",
        "pkg/a.py": "from pkg import b\n\ndef fa():\n    return b.fb()\n",
        "pkg/b.py": "def fb():\n    from pkg import a\n\n    return a.fa()\n",
    }
    _init_git_repo(tmp_path, files)
    sensor_out = tmp_path / "entropy_sensor.json"

    proc_ent = _run_entropy(tmp_path, "--emit-sensor-report", str(sensor_out))
    assert proc_ent.returncode == 0, proc_ent.stderr
    assert sensor_out.is_file()

    sensor_data = json.loads(sensor_out.read_text(encoding="utf-8"))
    assert set(sensor_data.keys()) == EXPECTED_SENSOR_KEYS
    assert sensor_data["source"] == "gardening-entropy"
    assert isinstance(sensor_data["exceptions"], int)
    assert sensor_data["by_rule"]["sm-masked-scc-edge"] == 1
    assert sensor_data["by_rule"]["scc-module"] == 2

    proc_hm = subprocess.run(
        [
            sys.executable,
            str(HEALTH_METRICS_SCRIPT),
            "--repo-root",
            str(tmp_path),
            "--sensor-report",
            str(sensor_out),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        shell=False,
        timeout=30,
        check=False,
    )
    assert proc_hm.returncode == 0, proc_hm.stderr
    hm_data = json.loads(proc_hm.stdout)
    sv = hm_data["structural_health"]["sensor_violations"]
    assert "gardening-entropy" in sv["sources"]
    assert sv["by_rule"]["sm-masked-scc-edge"] == 1


def test_ingest_sensor_report_valid_and_rejects_invalid(tmp_path: Path) -> None:
    _write_files(tmp_path, {"pkg/__init__.py": "", "pkg/mod.py": "def fn():\n    return 1\n"})

    valid = tmp_path / "hygiene.json"
    valid.write_text(
        json.dumps(
            {
                "source": "py-code-hygiene",
                "by_rule": {"cycle-hiding-import": 2, "broad-except": 1},
                "exceptions": 0,
            }
        ),
        encoding="utf-8",
    )
    proc_ok = _run_entropy(tmp_path, "--ingest-sensor-report", str(valid))
    assert proc_ok.returncode == 0, proc_ok.stderr
    data = json.loads(proc_ok.stdout)
    assert data["summary"]["ingested_sensor_violations"] == 3
    assert data["ingested_sensors"] == [
        {
            "source": "py-code-hygiene",
            "by_rule": {"broad-except": 1, "cycle-hiding-import": 2},
            "exceptions": 0,
        }
    ]

    # Oversized > 1_048_576 bytes
    oversized = tmp_path / "oversized.json"
    padding = " " * (1_048_576 + 10)
    oversized.write_text(
        '{"source": "big", "by_rule": {}, "exceptions": 0}' + padding,
        encoding="utf-8",
    )
    assert _run_entropy(tmp_path, "--ingest-sensor-report", str(oversized)).returncode == 2

    # Extra key
    extra = tmp_path / "extra.json"
    extra.write_text(
        json.dumps({"source": "ext", "by_rule": {}, "exceptions": 0, "note": "bad"}),
        encoding="utf-8",
    )
    assert _run_entropy(tmp_path, "--ingest-sensor-report", str(extra)).returncode == 2

    # Duplicate JSON key
    dup = tmp_path / "dup.json"
    dup.write_text(
        '{"source": "dup", "source": "dup2", "by_rule": {}, "exceptions": 0}',
        encoding="utf-8",
    )
    assert _run_entropy(tmp_path, "--ingest-sensor-report", str(dup)).returncode == 2

    # Atomic output file write
    out_file = tmp_path / "out" / "entropy.json"
    proc_out = _run_entropy(tmp_path, "--output", str(out_file))
    assert proc_out.returncode == 0, proc_out.stderr
    assert out_file.is_file()
    out_payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert out_payload["schema_version"] == "2.0"
