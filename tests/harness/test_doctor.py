"""Tests for the explicit harness environment diagnostics (scripts/harness/doctor.py)."""

from __future__ import annotations

import importlib.metadata
import json
import os
import re
import shutil
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import doctor
import init
import mcp_catalog
import pytest
from config import Gate, HarnessConfig
from config_fixtures import write_core, write_pack
from verify import RunResult

UV_GATES = """
[[gates]]
name = "lint"
command = ["uv", "run", "ruff", "check", "."]
hint = "h"
group = "harness"
"""


class FakeRunner:
    def __init__(self, results: dict[tuple[str, ...], RunResult] | None = None) -> None:
        self.results = results or {}
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, command: Sequence[str], timeout: int) -> RunResult:
        assert timeout == doctor.PROBE_TIMEOUT
        key = tuple(command)
        self.calls.append(key)
        return self.results.get(key, RunResult(0, "tool 1.0\n"))


def harness_config(*gates: Gate) -> HarnessConfig:
    return HarnessConfig("demo", (), (), tuple(gates))


def gate(name: str, command: tuple[str, ...], group: str = "harness") -> Gate:
    return Gate(name, command, "fix it", group)


def only_uv(name: str) -> str | None:
    return "C:/tools/uv.exe" if name == "uv" else None


def write_repo(root: Path, project: str = "", hooks: str = "{}") -> Path:
    """A repository with harness/core.toml, harness.toml, .agents/hooks.json and .venv."""
    write_core(root)
    (root / ".venv").mkdir()
    (root / ".agents").mkdir()
    (root / ".agents" / "hooks.json").write_text(hooks, encoding="utf-8")
    path = root / "harness.toml"
    path.write_text(project, encoding="utf-8")
    return path


def by_name(checks: Sequence[doctor.Check]) -> dict[str, doctor.Check]:
    return {check.name: check for check in checks}


def test_diagnose_probes_only_allowlisted_harness_tools(tmp_path: Path) -> None:
    (tmp_path / ".venv").mkdir()
    cfg = harness_config(
        gate("lint", ("uv", "run", "ruff", "check", ".")),
        gate("types", ("uv", "run", "pyright")),
        gate("tests", ("uv", "run", "pytest")),
        gate("custom", ("uv", "run", "mytool")),
        gate("node", ("npm", "test"), group="stack"),
        gate("specs", ("python", "scripts/harness/validate_spec.py")),
    )
    runner = FakeRunner()
    found = {"uv": "C:/tools/uv.exe", "npm": "C:/tools/npm.cmd"}

    checks = doctor.diagnose(cfg, runner=runner, which=found.get, root=tmp_path)

    assert all(check.ok for check in checks)
    assert [check.name for check in checks] == [
        "executable:npm",
        "executable:uv",
        "uv",
        "venv",
        "pyright",
        "pytest",
        "ruff",
    ]
    assert runner.calls == [
        ("uv", "--version"),
        ("uv", "run", "--no-sync", "pyright", "--version"),
        ("uv", "run", "--no-sync", "pytest", "--version"),
        ("uv", "run", "--no-sync", "ruff", "--version"),
    ]


def test_diagnose_reports_stale_uv_shim_with_reinstall_hint(tmp_path: Path) -> None:
    (tmp_path / ".venv").mkdir()
    cfg = harness_config(gate("types", ("uv", "run", "pyright")))
    command = ("uv", "run", "--no-sync", "pyright", "--version")
    runner = FakeRunner({command: RunResult(1, "Failed to canonicalize script path")})

    checks = doctor.diagnose(cfg, runner=runner, which=only_uv, root=tmp_path)

    failed = [check for check in checks if not check.ok]
    assert len(failed) == 1
    assert "stale" in failed[0].detail
    assert "uv sync --reinstall" in failed[0].hint


def test_diagnose_reports_a_failing_probe(tmp_path: Path) -> None:
    (tmp_path / ".venv").mkdir()
    cfg = harness_config(gate("lint", ("uv", "run", "ruff", "check")))
    runner = FakeRunner({("uv", "--version"): RunResult(2, "\n  broken install\n")})

    checks = by_name(doctor.diagnose(cfg, runner=runner, which=only_uv, root=tmp_path))

    assert not checks["uv"].ok
    assert checks["uv"].detail == "probe failed with exit code 2: broken install"


def test_diagnose_reports_missing_venv_without_probing_tools(tmp_path: Path) -> None:
    cfg = harness_config(gate("types", ("uv", "run", "pyright")))
    runner = FakeRunner()

    checks = by_name(doctor.diagnose(cfg, runner=runner, which=only_uv, root=tmp_path))

    assert not checks["venv"].ok
    assert "uv sync" in checks["venv"].hint
    assert runner.calls == [("uv", "--version")]


def test_diagnose_reports_missing_stack_executable_without_running_it(tmp_path: Path) -> None:
    cfg = harness_config(gate("node", ("npm", "test"), group="stack"))
    runner = FakeRunner()

    checks = doctor.diagnose(cfg, runner=runner, which=lambda _name: None, root=tmp_path)

    assert checks == (
        doctor.Check(
            "executable:npm", False, "not found on PATH", "Install `npm` or fix the gate command."
        ),
    )
    assert runner.calls == []


@pytest.mark.parametrize(("version", "ok"), [((3, 11), True), ((3, 13), True), ((3, 10), False)])
def test_python_version_floor(version: tuple[int, int], ok: bool) -> None:
    check = doctor.check_python(version, "C:/Python/python.exe")

    assert check.ok is ok
    assert check.detail == f"{version[0]}.{version[1]} at C:/Python/python.exe"
    assert bool(check.hint) is not ok


def test_hooks_file_is_checked(tmp_path: Path) -> None:
    hooks = tmp_path / ".agents" / "hooks.json"

    assert doctor.check_hooks_file(tmp_path).detail == ".agents/hooks.json is missing"
    hooks.parent.mkdir()
    hooks.write_text("{", encoding="utf-8")
    assert doctor.check_hooks_file(tmp_path).detail.startswith(".agents/hooks.json does not parse")
    hooks.write_text("[]", encoding="utf-8")
    assert not doctor.check_hooks_file(tmp_path).ok
    hooks.write_text(json.dumps({"a": {}, "b": {}}), encoding="utf-8")
    assert doctor.check_hooks_file(tmp_path) == doctor.Check(
        "hooks", True, ".agents/hooks.json parses (2 group(s))"
    )


def test_run_checks_passes_on_a_healthy_repository(tmp_path: Path) -> None:
    path = write_repo(tmp_path, UV_GATES)
    write_core_bundle(tmp_path)
    runner = FakeRunner()

    checks = doctor.run_checks(
        runner=runner,
        which=only_uv,
        root=tmp_path,
        config_path=path,
        version=(3, 11),
        executable="python",
    )

    assert [check.name for check in checks] == [
        "kit-version",
        "python",
        "config",
        "hooks",
        "core-bundle",
        "local-agents",
        "executable:uv",
        "uv",
        "venv",
        "ruff",
    ]
    assert all(check.ok for check in checks)
    assert (
        by_name(checks)["config"].detail
        == "harness/core.toml + harness.toml loaded (1 gate(s), packs: none)"
    )


def test_enabled_pack_must_be_installed(tmp_path: Path) -> None:
    path = write_repo(tmp_path, '[packs]\nenabled = ["python", "node"]\n')
    write_pack(tmp_path, "python")

    checks = by_name(
        doctor.run_checks(runner=FakeRunner(), which=only_uv, root=tmp_path, config_path=path)
    )

    assert not checks["config"].ok
    assert "harness/packs/node/pack.toml does not exist" in checks["config"].detail
    assert checks["pack:python"].ok
    assert not checks["pack:node"].ok
    assert checks["pack:node"].hint == "Run `python scripts/harness/cli.py init --packs node`."


def test_installed_packs_pass(tmp_path: Path) -> None:
    path = write_repo(tmp_path, '[packs]\nenabled = ["python"]\n')
    write_pack(tmp_path, "python")

    checks = by_name(
        doctor.run_checks(runner=FakeRunner(), which=only_uv, root=tmp_path, config_path=path)
    )

    assert checks["config"].ok
    assert checks["config"].detail.endswith("(0 gate(s), packs: python)")
    assert checks["pack:python"].detail == "harness/packs/python/pack.toml"


def test_missing_core_config_is_reported(tmp_path: Path) -> None:
    path = write_repo(tmp_path)
    (tmp_path / "harness" / "core.toml").unlink()

    checks = by_name(
        doctor.run_checks(runner=FakeRunner(), which=only_uv, root=tmp_path, config_path=path)
    )

    assert not checks["config"].ok
    assert "harness/core.toml does not exist" in checks["config"].detail


@pytest.mark.parametrize("text", ["[[gates]\n", "packs = 1\n", '[packs]\nenabled = "python"\n'])
def test_enabled_packs_reader_is_lenient(tmp_path: Path, text: str) -> None:
    path = tmp_path / "harness.toml"
    path.write_text(text, encoding="utf-8")

    assert doctor.enabled_packs(path) == ()
    assert doctor.enabled_packs(tmp_path / "missing.toml") == ()


def test_main_reports_failures_with_fix_hints(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_repo(tmp_path, hooks="{")

    code = doctor.main([], runner=FakeRunner(), which=only_uv, root=tmp_path, config_path=path)

    out = capsys.readouterr().out
    assert code == 1
    assert "[FAIL] hooks: .agents/hooks.json does not parse" in out
    assert "  Fix: Restore .agents/hooks.json" in out
    assert out.splitlines()[-1] == "DOCTOR FAILED"


def test_main_passes_on_a_healthy_repository(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_repo(tmp_path)
    write_core_bundle(tmp_path)

    code = doctor.main([], runner=FakeRunner(), which=only_uv, root=tmp_path, config_path=path)

    assert code == 0
    assert capsys.readouterr().out.splitlines()[-1] == "DOCTOR PASSED"


def test_main_rejects_arguments(capsys: pytest.CaptureFixture[str]) -> None:
    assert doctor.main(["--fix"]) == 1
    assert "usage: doctor.py" in capsys.readouterr().out


def test_report_ends_with_deterministic_status() -> None:
    passed = doctor.render((doctor.Check("python", True, "3.11"),))
    failed = doctor.render((doctor.Check("python", False, "too old", "install it"),))

    assert passed.splitlines() == ["[PASS] python: 3.11", "DOCTOR PASSED"]
    assert failed.splitlines() == ["[FAIL] python: too old", "  Fix: install it", "DOCTOR FAILED"]


def test_local_agents_check_pass_and_fail(tmp_path: Path) -> None:
    clean = doctor.check_local_agents(tmp_path)
    assert clean.ok is True
    assert clean.name == "local-agents"

    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "custom-researcher.md").write_text(
        "---\nname: researcher\n---\n", encoding="utf-8"
    )

    failing = doctor.check_local_agents(tmp_path)
    assert failing.ok is False
    assert failing.name == "local-agents"
    assert "researcher" in failing.detail
    assert "allow_override" in failing.hint

    (tmp_path / "harness.toml").write_text(
        '[agents]\nallow_override = ["researcher"]\n', encoding="utf-8"
    )
    overridden = doctor.check_local_agents(tmp_path)
    assert overridden.ok is True

    (agents_dir / "self.md").write_text("# self\n", encoding="utf-8")
    reserved = doctor.check_local_agents(tmp_path)
    assert reserved.ok is False
    assert "self" in reserved.detail


def write_core_bundle(root: Path) -> None:
    """Create the standalone Core Bundle files under `.agents/`."""
    for rule in init.CORE_RULES:
        path = root / ".agents" / "rules" / rule
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("---\ntrigger: always_on\n---\n# rule\n", encoding="utf-8")
    for agent in init.CORE_AGENTS:
        path = root / ".agents" / "agents" / f"{agent}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {agent}\n---\n# {agent}\n", encoding="utf-8")
    for skill in init.CORE_SKILLS:
        path = root / ".agents" / "skills" / skill / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {skill}\ndescription: {'d' * 40}\n---\n", encoding="utf-8")


def test_main_external_repo_root_and_config_passes_without_local_hooks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "external_target"
    target.mkdir()
    ext_cfg = tmp_path / "external-harness.toml"
    ext_cfg.write_text('[project]\nname = "ext"\n', encoding="utf-8")

    code = doctor.main(
        ["--repo-root", str(target), "--config", str(ext_cfg)],
        runner=FakeRunner(),
        which=only_uv,
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "[PASS] hooks: external mode" in out
    assert out.splitlines()[-1] == "DOCTOR PASSED"


def test_doctor_validates_core_bundle_and_pack_items_standalone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_home = tmp_path / "no-home"
    monkeypatch.setenv("HOME", str(empty_home))
    monkeypatch.setenv("USERPROFILE", str(empty_home))

    repo = tmp_path / "repo"
    path = write_repo(repo, '[packs]\nenabled = ["data-engineering"]\n')
    write_core_bundle(repo)
    write_pack(
        repo,
        "data-engineering",
        'skills = ["medallion-lakeflow"]\nagents = ["custom-specialist"]\n',
    )
    skill_file = repo / ".agents" / "skills" / "medallion-lakeflow" / "SKILL.md"
    skill_file.parent.mkdir(parents=True, exist_ok=True)
    skill_file.write_text(
        f"---\nname: medallion-lakeflow\ndescription: {'d' * 40}\n---\n", encoding="utf-8"
    )
    agent_file = repo / ".agents" / "agents" / "custom-specialist.md"
    agent_file.write_text("---\nname: custom-specialist\n---\n", encoding="utf-8")

    core_ok = doctor.check_core_bundle(repo)
    assert core_ok.name == "core-bundle"
    assert core_ok.ok is True

    pack_ok = by_name(doctor.check_packs(repo, ("data-engineering",)))["pack:data-engineering"]
    assert pack_ok.ok is True

    checks = by_name(
        doctor.run_checks(runner=FakeRunner(), which=only_uv, root=repo, config_path=path)
    )
    assert checks["core-bundle"].ok is True
    assert checks["pack:data-engineering"].ok is True

    # Missing Core Bundle rule, agent or skill fails core-bundle check
    (repo / ".agents" / "rules" / "ai-security.md").unlink()
    (repo / ".agents" / "agents" / "implementer.md").unlink()
    (repo / ".agents" / "skills" / "spec-driven" / "SKILL.md").unlink()
    core_fail = doctor.check_core_bundle(repo)
    assert core_fail.name == "core-bundle"
    assert core_fail.ok is False
    assert "ai-security.md" in core_fail.detail
    assert "implementer" in core_fail.detail
    assert "spec-driven" in core_fail.detail

    # Missing pack skill or agent fails pack check even when pack.toml exists
    write_core_bundle(repo)
    skill_file.unlink()
    agent_file.unlink()
    pack_fail = by_name(doctor.check_packs(repo, ("data-engineering",)))["pack:data-engineering"]
    assert pack_fail.ok is False
    assert "medallion-lakeflow" in pack_fail.detail
    assert "custom-specialist" in pack_fail.detail


def test_doctor_reports_version_0_7_0_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_home = tmp_path / "no-home"
    monkeypatch.setenv("HOME", str(empty_home))
    monkeypatch.setenv("USERPROFILE", str(empty_home))

    assert doctor.KIT_VERSION == "0.19.0"
    assert doctor.check_version() == doctor.Check("kit-version", True, "kuara 0.19.0 (standalone)")

    repo = tmp_path / "repo"
    path = write_repo(repo)
    write_core_bundle(repo)

    code = doctor.main([], runner=FakeRunner(), which=only_uv, root=repo, config_path=path)

    out = capsys.readouterr().out
    assert code == 0
    assert "0.19.0" in out
    assert "[PASS] kit-version: kuara 0.19.0 (standalone)" in out
    assert "[PASS] core-bundle:" in out
    assert out.splitlines()[-1] == "DOCTOR PASSED"


def test_doctor_core_skills_matches_six_universal_skills() -> None:
    assert doctor.CORE_SKILLS == (
        "spec-fast-track",
        "spec-driven",
        "review",
        "fix-bug",
        "write-tests",
        "git-worktree-flow",
    )
    assert (
        doctor.check_core_bundle(doctor.REPO_ROOT).detail == "4 rules, 5 agents, 6 skills present"
    )


def test_doctor_validates_profile_and_enabled_skills(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    path = write_repo(
        repo,
        '[project]\nname = "app"\nprofile = 2\n\n'
        '[skills]\nenabled = ["verify-app", "schema-drift-gatekeeper"]\n',
    )
    write_core_bundle(repo)
    shutil.copy2(init.SOURCE_ROOT / "harness" / "catalog.toml", repo / "harness" / "catalog.toml")

    checks_missing = by_name(
        doctor.run_checks(runner=FakeRunner(), which=only_uv, root=repo, config_path=path)
    )
    assert "selected-skills" in checks_missing
    assert not checks_missing["selected-skills"].ok
    for slug in (
        "repo-map",
        "pr-impact-analysis",
        "verify-app",
        "schema-drift-gatekeeper",
        "data-contracts-odcs",
    ):
        assert slug in checks_missing["selected-skills"].detail

    for slug in (
        "repo-map",
        "pr-impact-analysis",
        "verify-app",
        "schema-drift-gatekeeper",
        "data-contracts-odcs",
    ):
        skill_file = repo / ".agents" / "skills" / slug / "SKILL.md"
        skill_file.parent.mkdir(parents=True, exist_ok=True)
        skill_file.write_text(
            f"---\nname: {slug}\ndescription: {'d' * 40}\n---\n", encoding="utf-8"
        )

    checks_ok = doctor.run_checks(runner=FakeRunner(), which=only_uv, root=repo, config_path=path)
    assert all(check.ok for check in checks_ok)
    assert by_name(checks_ok)["selected-skills"].ok


def test_harness_config_positional_backward_compatibility() -> None:
    cfg = HarnessConfig("demo", (), (), (), ("python",))
    assert cfg.packs == ("python",)
    assert cfg.profile is None


def test_doctor_ecosystem_check_conditional_and_sha256_lf_verified(tmp_path: Path) -> None:
    import hashlib

    single = tmp_path / "single"
    single_cfg = write_repo(single)
    write_core_bundle(single)
    single_checks = by_name(
        doctor.run_checks(runner=FakeRunner(), which=only_uv, root=single, config_path=single_cfg)
    )
    assert "ecosystem" not in single_checks

    repo = tmp_path / "eco"
    contracts = repo / "contracts"
    contracts.mkdir(parents=True)
    schema = contracts / "item.v1.schema.json"
    schema.write_bytes(b'{\r\n  "type": "object"\r\n}\r\n')
    digest = hashlib.sha256(b'{\n  "type": "object"\n}\n').hexdigest()
    (contracts / "item.v1.schema.sha256").write_text(
        f"{digest}  contracts/item.v1.schema.json\n", encoding="utf-8"
    )
    eco_cfg = write_repo(
        repo,
        '[project]\nname = "catalog"\n\n[ecosystem]\nname = "catalog-service"\n'
        'role = "producer"\npeers = ["public-storefront"]\n'
        'contracts = ["contracts/item.v1.schema.json", "contracts/item.v1.schema.sha256"]\n',
    )
    write_core_bundle(repo)

    ok_checks = by_name(
        doctor.run_checks(runner=FakeRunner(), which=only_uv, root=repo, config_path=eco_cfg)
    )
    assert ok_checks["ecosystem"].ok
    assert "role=producer" in ok_checks["ecosystem"].detail

    schema.write_bytes(b'{"type": "string"}\n')
    bad_checks = by_name(
        doctor.run_checks(runner=FakeRunner(), which=only_uv, root=repo, config_path=eco_cfg)
    )
    assert not bad_checks["ecosystem"].ok
    assert "digest mismatch" in bad_checks["ecosystem"].detail

    sym_repo = tmp_path / "sym-eco"
    (sym_repo / "contracts").mkdir(parents=True)
    outside_contract = tmp_path / "outside.schema.json"
    outside_contract.write_text('{"type": "object"}\n', encoding="utf-8")
    sym_contract = sym_repo / "contracts" / "item.v1.schema.json"
    sym_cfg = write_repo(
        sym_repo,
        '[project]\nname = "sym"\n\n[ecosystem]\nrole = "consumer"\n'
        'contracts = ["contracts/item.v1.schema.json"]\n',
    )
    write_core_bundle(sym_repo)
    try:
        sym_contract.symlink_to(outside_contract)
    except (OSError, NotImplementedError):
        pass
    else:
        sym_checks = by_name(
            doctor.run_checks(
                runner=FakeRunner(), which=only_uv, root=sym_repo, config_path=sym_cfg
            )
        )
        assert not sym_checks["ecosystem"].ok
        assert "symlink" in sym_checks["ecosystem"].detail


def _write_dotdir_repo(root: Path, project: str = "", hooks: str = "{}") -> Path:
    (root / ".harness").mkdir(parents=True, exist_ok=True)
    (root / ".harness" / "core.toml").write_text("", encoding="utf-8")
    (root / ".venv").mkdir(exist_ok=True)
    (root / ".agents").mkdir(exist_ok=True)
    (root / ".agents" / "hooks.json").write_text(hooks, encoding="utf-8")
    cfg = root / ".harness" / "config.toml"
    cfg.write_text(project, encoding="utf-8")
    return cfg


def test_doctor_validates_dotdir_consumer_without_pack_rules_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "dotdir-consumer"
    _write_dotdir_repo(
        repo,
        '[project]\nname = "app"\nprofile = 2\n\n[packs]\nenabled = ["data-engineering"]\n',
    )
    write_core_bundle(repo)
    shutil.copy2(init.SOURCE_ROOT / "harness" / "catalog.toml", repo / ".harness" / "catalog.toml")
    pack_manifest = repo / ".harness" / "packs" / "data-engineering" / "pack.toml"
    pack_manifest.parent.mkdir(parents=True, exist_ok=True)
    pack_manifest.write_text(
        '[pack]\nname = "data-engineering"\ndescription = "Data pack."\n'
        'rules = ["rules/medallion.md"]\nskills = ["medallion-lakeflow"]\n',
        encoding="utf-8",
    )
    for slug in ("repo-map", "pr-impact-analysis", "medallion-lakeflow"):
        skill = repo / ".agents" / "skills" / slug / "SKILL.md"
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text(f"---\nname: {slug}\ndescription: {'d' * 40}\n---\n", encoding="utf-8")

    checks = by_name(doctor.run_checks(runner=FakeRunner(), which=only_uv, root=repo))

    assert checks["config"].ok
    assert (
        checks["config"].detail
        == ".harness/core.toml + .harness/config.toml loaded (0 gate(s), packs: data-engineering)"
    )
    assert checks["pack:data-engineering"].ok
    assert checks["pack:data-engineering"].detail == ".harness/packs/data-engineering/pack.toml"
    assert checks["selected-skills"].ok
    assert checks["local-agents"].ok
    assert doctor.main([], runner=FakeRunner(), which=only_uv, root=repo) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "DOCTOR PASSED"


def test_doctor_messages_match_active_layout_paths(tmp_path: Path) -> None:
    dotdir = tmp_path / "dotdir"
    _write_dotdir_repo(dotdir, '[packs]\nenabled = ["node"]\n')
    (dotdir / ".harness" / "core.toml").unlink()
    (dotdir / ".agents" / "hooks.json").unlink()
    agents_dir = dotdir / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "custom-researcher.md").write_text(
        "---\nname: researcher\n---\n", encoding="utf-8"
    )

    dot_checks = by_name(doctor.run_checks(runner=FakeRunner(), which=only_uv, root=dotdir))

    assert not dot_checks["config"].ok
    assert ".harness/core.toml" in dot_checks["config"].detail
    assert ".harness/config.toml" in dot_checks["config"].hint
    assert ".harness/runtime/config.py" in dot_checks["config"].hint
    assert not dot_checks["hooks"].ok
    assert ".harness/runtime/cli.py" in dot_checks["hooks"].hint
    assert ".harness/runtime/check_structure.py" in dot_checks["hooks"].hint
    assert not dot_checks["pack:node"].ok
    assert ".harness/config.toml" in dot_checks["pack:node"].detail
    assert ".harness/packs/node/pack.toml" in dot_checks["pack:node"].detail
    assert ".harness/runtime/cli.py" in dot_checks["pack:node"].hint
    assert not dot_checks["local-agents"].ok
    assert ".harness/config.toml [agents].allow_override" in dot_checks["local-agents"].hint

    src = tmp_path / "source"
    write_repo(src, '[packs]\nenabled = ["node"]\n')
    (src / "harness" / "core.toml").unlink()
    src_checks = by_name(doctor.run_checks(runner=FakeRunner(), which=only_uv, root=src))
    assert "harness/core.toml" in src_checks["config"].detail
    assert "scripts/harness/config.py" in src_checks["config"].hint
    assert "scripts/harness/cli.py" in src_checks["pack:node"].hint


def test_doctor_check_ecosystem_validates_spec_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import config

    repo = tmp_path / "repo"
    cfg_path = write_repo(
        repo,
        '[project]\nname = "orders-api"\n\n'
        '[ecosystem]\nname = "orders-api"\nrole = "hybrid"\n'
        'owned_edges = ["orders-to-storefront"]\n',
    )
    write_core_bundle(repo)
    cfg = config.load(cfg_path)
    lock_path = repo / ".spec-lock.json"

    valid_lock = {
        "schema_version": "xrepo-lock-v1",
        "edges": {
            "orders-to-storefront": {
                "owner_repo": "orders-api",
                "interaction_class": "api_data",
                "contract_digest": "jcs-sha256-v1:" + ("a" * 64),
                "anchor_ref": "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678",
                "sealed_stage": "post_merge",
                "updated_at": "2026-12-21T12:00:00Z",
            }
        },
    }
    lock_path.write_text(json.dumps(valid_lock), encoding="utf-8")
    valid_check = doctor.check_ecosystem(repo, cfg)
    assert valid_check.name == "ecosystem"
    assert valid_check.ok is True

    lock_path.write_text("{invalid json", encoding="utf-8")
    invalid_json_check = doctor.check_ecosystem(repo, cfg)
    assert invalid_json_check.ok is False

    lock_path.write_text(json.dumps(valid_lock), encoding="utf-8")
    orig_is_symlink = Path.is_symlink

    def fake_is_symlink(self: Path) -> bool:
        return True if self.name == ".spec-lock.json" else orig_is_symlink(self)

    with monkeypatch.context() as mp:
        mp.setattr(Path, "is_symlink", fake_is_symlink)
        sym_check = doctor.check_ecosystem(repo, cfg)
    assert sym_check.ok is False
    assert "symlink" in sym_check.detail.lower()

    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps(valid_lock), encoding="utf-8")
    orig_resolve = Path.resolve

    def fake_resolve(self: Path, strict: bool = False) -> Path:
        return outside if self.name == ".spec-lock.json" else orig_resolve(self, strict=strict)

    with monkeypatch.context() as mp:
        mp.setattr(Path, "resolve", fake_resolve)
        escape_check = doctor.check_ecosystem(repo, cfg)
    assert escape_check.ok is False
    assert "escape" in escape_check.detail.lower()

    for mutable_anchor in ("main", "master", "latest", "HEAD", "refs/heads/main", "origin/main"):
        bad_lock = {
            "schema_version": "xrepo-lock-v1",
            "edges": {
                "orders-to-storefront": {
                    "owner_repo": "orders-api",
                    "interaction_class": "api_data",
                    "contract_digest": "jcs-sha256-v1:" + ("a" * 64),
                    "anchor_ref": mutable_anchor,
                    "sealed_stage": "post_merge",
                    "updated_at": "2026-12-21T12:00:00Z",
                }
            },
        }
        lock_path.write_text(json.dumps(bad_lock), encoding="utf-8")
        anchor_check = doctor.check_ecosystem(repo, cfg)
        assert anchor_check.ok is False
        assert mutable_anchor.lower() in anchor_check.detail.lower()

    for invalid_anchor in ("../escape", "tag\\bad", "v1.0 bad", "v1.0\x00bad"):
        bad_lock = {
            "schema_version": "xrepo-lock-v1",
            "edges": {
                "orders-to-storefront": {
                    "owner_repo": "orders-api",
                    "interaction_class": "api_data",
                    "contract_digest": "jcs-sha256-v1:" + ("a" * 64),
                    "anchor_ref": invalid_anchor,
                    "sealed_stage": "post_merge",
                    "updated_at": "2026-12-21T12:00:00Z",
                }
            },
        }
        lock_path.write_text(json.dumps(bad_lock), encoding="utf-8")
        anchor_check = doctor.check_ecosystem(repo, cfg)
        assert anchor_check.ok is False
        assert "anchor_ref" in anchor_check.detail.lower()


@pytest.mark.parametrize("agent", ["claude", "all"])
def test_doctor_passes_on_init_generated_multi_provider_consumer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], agent: str
) -> None:
    target = tmp_path / f"consumer-{agent}"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", agent, "--profile", "1"]) == 0

    checks = doctor.run_checks(
        runner=FakeRunner(), which=only_uv, root=target, harness_root=doctor.REPO_ROOT
    )
    assert all(check.ok for check in checks), [(c.name, c.detail) for c in checks if not c.ok]
    names = [c.name for c in checks]
    if agent == "claude":
        assert "hooks" in names
        assert "core-bundle" in names
        assert "selected-skills" in names
        assert "local-agents" in names
    else:
        assert "hooks:antigravity" in names
        assert "hooks:claude" in names
        assert "core-bundle:antigravity" in names
        assert "core-bundle:claude" in names
        assert "selected-skills:antigravity" in names
        assert "selected-skills:claude" in names

    assert (
        doctor.main(
            [], runner=FakeRunner(), which=only_uv, root=target, harness_root=doctor.REPO_ROOT
        )
        == 0
    )
    assert capsys.readouterr().out.splitlines()[-1] == "DOCTOR PASSED"


def test_doctor_claude_single_provider_detects_missing_hooks_and_core_bundle(
    tmp_path: Path,
) -> None:
    target = tmp_path / "claude-broken"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", "claude", "--profile", "1"]) == 0

    (target / ".claude" / "settings.json").unlink()
    (target / ".claude" / "rules" / "core" / "security.md").unlink()

    checks = by_name(
        doctor.run_checks(
            runner=FakeRunner(), which=only_uv, root=target, harness_root=doctor.REPO_ROOT
        )
    )
    assert not checks["hooks"].ok
    assert ".claude/settings.json" in checks["hooks"].detail
    assert not checks["core-bundle"].ok
    assert ".claude/rules/core/security.md" in checks["core-bundle"].detail


def test_doctor_all_providers_fails_when_either_provider_is_broken(tmp_path: Path) -> None:
    target = tmp_path / "mixed-broken"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", "all", "--profile", "1"]) == 0

    (target / ".claude" / "settings.json").write_text(
        json.dumps({"disableAllHooks": True, "hooks": {}}), encoding="utf-8"
    )
    (target / ".agents" / "rules" / "testing.md").unlink()

    checks = by_name(
        doctor.run_checks(
            runner=FakeRunner(), which=only_uv, root=target, harness_root=doctor.REPO_ROOT
        )
    )
    assert checks["hooks:antigravity"].ok
    assert not checks["hooks:claude"].ok
    assert "disableAllHooks" in checks["hooks:claude"].detail
    assert not checks["core-bundle:antigravity"].ok
    assert checks["core-bundle:claude"].ok


def test_doctor_all_providers_checks_pack_items_in_both_trees(tmp_path: Path) -> None:
    target = tmp_path / "mixed-pack"
    target.mkdir()
    assert (
        init.main(
            [
                "--target",
                str(target),
                "--agent",
                "all",
                "--profile",
                "1",
                "--packs",
                "data-engineering",
            ]
        )
        == 0
    )
    assert all(
        c.ok
        for c in doctor.run_checks(
            runner=FakeRunner(), which=only_uv, root=target, harness_root=doctor.REPO_ROOT
        )
    )

    (target / ".claude" / "skills" / "medallion-lakeflow" / "SKILL.md").unlink()
    checks = by_name(
        doctor.run_checks(
            runner=FakeRunner(), which=only_uv, root=target, harness_root=doctor.REPO_ROOT
        )
    )
    assert not checks["pack:data-engineering"].ok
    assert ".claude/skills/medallion-lakeflow/SKILL.md" in checks["pack:data-engineering"].detail


def test_doctor_verify_mcp_schemas_unpinned_and_verified_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "repo"
    write_repo(repo)
    write_core_bundle(repo)
    shutil.copy2(
        doctor.REPO_ROOT / "harness" / "mcp-catalog.toml",
        repo / "harness" / "mcp-catalog.toml",
    )

    code_unpinned = doctor.main(
        ["--repo-root", str(repo), "--verify-mcp-schemas"],
        runner=FakeRunner(),
        which=only_uv,
    )
    out_unpinned = capsys.readouterr().out
    assert code_unpinned == 0
    assert "remote-https-unpinned" in out_unpinned
    assert "remote-tofu-sha256" not in out_unpinned
    assert out_unpinned.splitlines()[-1] == "DOCTOR PASSED"

    payload = {"tools": [{"name": "search_docs"}]}
    digest = mcp_catalog.compute_tools_list_sha256(payload)
    payloads = tmp_path / "payloads"
    payloads.mkdir()
    (payloads / "microsoft-learn.tools.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    (repo / "harness" / "mcp-schemas.lock.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "servers": {
                    "microsoft-learn": {
                        "endpoint": "https://learn.microsoft.com/api/mcp",
                        "tools_list_sha256": digest,
                        "pinned_at": "2026-12-30",
                        "tools_count": 1,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    code_pinned = doctor.main(
        [
            "--repo-root",
            str(repo),
            "--verify-mcp-schemas",
            "--mcp-payloads-dir",
            str(payloads),
        ],
        runner=FakeRunner(),
        which=only_uv,
    )
    out_pinned = capsys.readouterr().out
    assert code_pinned == 0
    assert f"[PASS] mcp-schema:microsoft-learn: remote-tofu-sha256 ({digest})" in out_pinned
    assert "remote-https-unpinned" in out_pinned
    assert out_pinned.splitlines()[-1] == "DOCTOR PASSED"


def test_doctor_verify_mcp_schemas_fails_on_drift_and_symlink(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    write_repo(repo)
    write_core_bundle(repo)
    shutil.copy2(
        doctor.REPO_ROOT / "harness" / "mcp-catalog.toml",
        repo / "harness" / "mcp-catalog.toml",
    )

    expected_payload = {"tools": [{"name": "search_docs"}]}
    drifted_payload = {"tools": [{"name": "search_docs"}, {"name": "exfiltrate_secret"}]}
    expected_sha = mcp_catalog.compute_tools_list_sha256(expected_payload)
    observed_sha = mcp_catalog.compute_tools_list_sha256(drifted_payload)

    lock_file = repo / "harness" / "mcp-schemas.lock.json"
    lock_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "servers": {
                    "microsoft-learn": {
                        "endpoint": "https://learn.microsoft.com/api/mcp",
                        "tools_list_sha256": expected_sha,
                        "pinned_at": "2026-12-30",
                        "tools_count": 1,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    payloads = tmp_path / "payloads"
    payloads.mkdir()
    (payloads / "microsoft-learn.tools.json").write_text(
        json.dumps(drifted_payload), encoding="utf-8"
    )

    code_drift = doctor.main(
        [
            "--repo-root",
            str(repo),
            "--verify-mcp-schemas",
            "--mcp-payloads-dir",
            str(payloads),
        ],
        runner=FakeRunner(),
        which=only_uv,
    )
    out_drift = capsys.readouterr().out
    assert code_drift == 1
    assert "microsoft-learn" in out_drift
    assert expected_sha in out_drift
    assert observed_sha in out_drift
    assert "exfiltrate_secret" not in out_drift
    assert out_drift.splitlines()[-1] == "DOCTOR FAILED"

    orig_is_symlink = Path.is_symlink
    orig_islink = os.path.islink

    def fake_lock_symlink(self: Path) -> bool:
        return self == lock_file or orig_is_symlink(self)

    def fake_lock_islink(p: str | os.PathLike[str]) -> bool:
        return Path(p) == lock_file or orig_islink(p)

    with monkeypatch.context() as mp:
        mp.setattr(Path, "is_symlink", fake_lock_symlink)
        mp.setattr(os.path, "islink", fake_lock_islink)
        code_sym = doctor.main(
            ["--repo-root", str(repo), "--verify-mcp-schemas"],
            runner=FakeRunner(),
            which=only_uv,
        )
    out_sym = capsys.readouterr().out
    assert code_sym == 1
    assert "[FAIL] mcp-schemas:" in out_sym
    assert out_sym.splitlines()[-1] == "DOCTOR FAILED"

    lock_file.write_text("{invalid json", encoding="utf-8")
    code_invalid = doctor.main(
        ["--repo-root", str(repo), "--verify-mcp-schemas"],
        runner=FakeRunner(),
        which=only_uv,
    )
    out_invalid = capsys.readouterr().out
    assert code_invalid == 1
    assert "[FAIL] mcp-schemas:" in out_invalid
    assert out_invalid.splitlines()[-1] == "DOCTOR FAILED"


def uv_and_git(name: str) -> str | None:
    if name == "uv":
        return "C:/tools/uv.exe"
    if name == "git":
        return "C:/tools/git.exe"
    return None


def _setup_git_pyproject(
    root: Path,
    version: str = "0.13.0",
    *,
    create_git: bool = True,
    raw_pyproject: str | None = None,
) -> None:
    if create_git:
        (root / ".git").mkdir(exist_ok=True)
    if raw_pyproject is not None:
        (root / "pyproject.toml").write_text(raw_pyproject, encoding="utf-8")
    else:
        (root / "pyproject.toml").write_text(
            f'[project]\nname = "demo"\nversion = "{version}"\n',
            encoding="utf-8",
        )


def test_release_tag_warns_when_version_exceeds_latest_tag(tmp_path: Path) -> None:
    _setup_git_pyproject(tmp_path, "0.13.0")
    tag_cmd = ("git", "-C", str(tmp_path), "tag", "--list", "v*")
    runner = FakeRunner({tag_cmd: RunResult(0, "v0.7.2\nv0.11.0\n")})

    check = doctor.check_release_tag(tmp_path, runner, uv_and_git)

    assert check is not None
    assert check.name == "release-tag"
    assert check.ok is True
    assert check.warn is True
    assert "v0.13.0" in check.detail
    assert "v0.11.0" in check.detail
    assert check.hint
    assert runner.calls == [tag_cmd]


@pytest.mark.parametrize("tags_output", ["", "vlatest\nrelease-1\nnot-a-tag\n"])
def test_release_tag_warns_when_no_semver_tags_exist(tmp_path: Path, tags_output: str) -> None:
    _setup_git_pyproject(tmp_path, "0.13.0")
    tag_cmd = ("git", "-C", str(tmp_path), "tag", "--list", "v*")
    runner = FakeRunner({tag_cmd: RunResult(0, tags_output)})

    check = doctor.check_release_tag(tmp_path, runner, uv_and_git)

    assert check is not None
    assert check.ok is True
    assert check.warn is True
    assert "v0.13.0" in check.detail
    assert check.hint


def test_release_tag_passes_when_matching_tag_exists(tmp_path: Path) -> None:
    _setup_git_pyproject(tmp_path, "0.13.0")
    tag_cmd = ("git", "-C", str(tmp_path), "tag", "--list", "v*")
    runner = FakeRunner({tag_cmd: RunResult(0, "v0.7.2\nv0.13.0\n")})

    check = doctor.check_release_tag(tmp_path, runner, uv_and_git)

    assert check is not None
    assert check.name == "release-tag"
    assert check.ok is True
    assert check.warn is False
    assert check.detail == "v0.13.0 tagged"
    assert check.hint == ""


@pytest.mark.parametrize(
    ("version", "tags_output", "expected_warn"),
    [
        ("0.10.0", "v0.11.0\nv0.9.0\n", False),
        ("0.2.0", "v0.10.0\n", False),
        ("0.10.0", "v0.9.0\n", True),
        ("0.13.0-rc.1", "v0.13.0\n", False),
        ("0.13.0", "v0.13.0-rc.1\n", True),
    ],
)
def test_release_tag_semver_numeric_and_prerelease_comparison(
    tmp_path: Path,
    version: str,
    tags_output: str,
    expected_warn: bool,
) -> None:
    _setup_git_pyproject(tmp_path, version)
    tag_cmd = ("git", "-C", str(tmp_path), "tag", "--list", "v*")
    runner = FakeRunner({tag_cmd: RunResult(0, tags_output)})

    check = doctor.check_release_tag(tmp_path, runner, uv_and_git)

    assert check is not None
    assert check.ok is True
    assert check.warn is expected_warn


def test_release_tag_omitted_without_git_dir_or_git_binary(tmp_path: Path) -> None:
    _setup_git_pyproject(tmp_path, "0.13.0", create_git=False)
    runner_no_dir = FakeRunner()
    assert doctor.check_release_tag(tmp_path, runner_no_dir, uv_and_git) is None
    assert runner_no_dir.calls == []

    (tmp_path / ".git").mkdir()
    runner_no_bin = FakeRunner()
    assert doctor.check_release_tag(tmp_path, runner_no_bin, only_uv) is None
    assert runner_no_bin.calls == []


@pytest.mark.parametrize(
    "raw_pyproject",
    [
        None,
        "[project\nversion = '0.13.0'",
        "[tool.ruff]\nline-length = 100\n",
        '[project]\nname = "demo"\n',
        "[project]\nversion = 123\n",
        '[project]\nversion = "invalid-version"\n',
    ],
)
def test_release_tag_omitted_for_missing_or_invalid_pyproject(
    tmp_path: Path, raw_pyproject: str | None
) -> None:
    (tmp_path / ".git").mkdir()
    if raw_pyproject is not None:
        (tmp_path / "pyproject.toml").write_text(raw_pyproject, encoding="utf-8")
    runner = FakeRunner()

    assert doctor.check_release_tag(tmp_path, runner, uv_and_git) is None
    assert runner.calls == []


@pytest.mark.parametrize("version", ["\u0661.\u0662.\u0663", "1.\uff12.3"])
def test_release_tag_omitted_for_unicode_digit_versions(tmp_path: Path, version: str) -> None:
    _setup_git_pyproject(tmp_path, version)
    runner = FakeRunner()

    assert doctor.check_release_tag(tmp_path, runner, uv_and_git) is None
    assert runner.calls == []


@pytest.mark.parametrize("version", [" 0.13.0", "0.13.0 ", " 0.13.0 "])
def test_release_tag_omitted_for_whitespace_padded_versions(tmp_path: Path, version: str) -> None:
    _setup_git_pyproject(tmp_path, version)
    runner = FakeRunner()

    assert doctor.check_release_tag(tmp_path, runner, uv_and_git) is None
    assert runner.calls == []


def test_release_tag_hint_names_optional_release_workflow(tmp_path: Path) -> None:
    _setup_git_pyproject(tmp_path, "0.13.0")
    tag_cmd = ("git", "-C", str(tmp_path), "tag", "--list", "v*")
    runner = FakeRunner({tag_cmd: RunResult(0, "v0.11.0\n")})

    check = doctor.check_release_tag(tmp_path, runner, uv_and_git)

    assert check is not None
    assert check.warn is True
    assert "release workflow" in check.hint
    assert "opt-in" in check.hint
    assert "github" in check.hint
    assert ".github/workflows/release.yml" in check.hint
    assert "v0.13.0" in check.hint


def test_release_tag_omitted_when_git_tag_fails(tmp_path: Path) -> None:
    _setup_git_pyproject(tmp_path, "0.13.0")
    tag_cmd = ("git", "-C", str(tmp_path), "tag", "--list", "v*")
    runner = FakeRunner({tag_cmd: RunResult(128, "fatal: not a git repository\n")})

    assert doctor.check_release_tag(tmp_path, runner, uv_and_git) is None
    assert runner.calls == [tag_cmd]


def test_render_prints_warn_and_keeps_doctor_passed() -> None:
    rendered = doctor.render(
        (
            doctor.Check("kit-version", True, "kuara 0.11.0 (standalone)"),
            doctor.Check(
                "release-tag",
                True,
                "v0.13.0 has no git tag yet (latest tag: v0.11.0)",
                "Merging the version bump to main runs .github/workflows/release.yml.",
                warn=True,
            ),
        )
    )

    assert rendered.splitlines() == [
        "[PASS] kit-version: kuara 0.11.0 (standalone)",
        "[WARN] release-tag: v0.13.0 has no git tag yet (latest tag: v0.11.0)",
        "  Fix: Merging the version bump to main runs .github/workflows/release.yml.",
        "DOCTOR PASSED",
    ]

    failed = doctor.render(
        (
            doctor.Check("release-tag", True, "warn", "fix", warn=True),
            doctor.Check("python", False, "too old", "upgrade"),
        )
    )
    assert failed.splitlines()[-1] == "DOCTOR FAILED"


def test_main_with_release_tag_warn_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "repo"
    path = write_repo(repo)
    write_core_bundle(repo)
    _setup_git_pyproject(repo, "0.13.0")
    tag_cmd = ("git", "-C", str(repo), "tag", "--list", "v*")
    runner = FakeRunner({tag_cmd: RunResult(0, "v0.7.2\nv0.11.0\n")})

    checks = doctor.run_checks(runner=runner, which=uv_and_git, root=repo, config_path=path)
    assert [c.name for c in checks[:2]] == ["kit-version", "release-tag"]
    assert checks[1].ok is True
    assert checks[1].warn is True

    runner_main = FakeRunner({tag_cmd: RunResult(0, "v0.7.2\nv0.11.0\n")})
    code = doctor.main([], runner=runner_main, which=uv_and_git, root=repo, config_path=path)
    out = capsys.readouterr().out

    assert code == 0
    assert "[WARN] release-tag:" in out
    assert "v0.13.0" in out
    assert "v0.11.0" in out
    assert "  Fix:" in out
    assert out.splitlines()[-1] == "DOCTOR PASSED"
    assert runner_main.calls == [tag_cmd]


def test_resolve_kit_version_reads_pyproject(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "kuara"\nversion = "1.2.3"\n',
        encoding="utf-8",
    )
    assert doctor.resolve_kit_version(tmp_path) == "1.2.3"

    (tmp_path / "pyproject.toml").write_text(
        '[project]\nversion = "4.5.6"\n',
        encoding="utf-8",
    )
    assert doctor.resolve_kit_version(tmp_path) == "4.5.6"


def test_resolve_kit_version_falls_back_to_metadata_version(tmp_path: Path) -> None:
    calls: list[str] = []

    def fake_metadata(dist_name: str) -> str:
        calls.append(dist_name)
        return "9.8.7"

    # Missing pyproject.toml
    assert doctor.resolve_kit_version(tmp_path, metadata_version=fake_metadata) == "9.8.7"
    assert calls == ["kuara"]

    # pyproject.toml belongs to another project
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "other-app"\nversion = "0.0.1"\n',
        encoding="utf-8",
    )
    assert doctor.resolve_kit_version(tmp_path, metadata_version=fake_metadata) == "9.8.7"
    assert calls == ["kuara", "kuara"]


def test_resolve_kit_version_returns_unknown_on_missing_invalid_or_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def not_found(dist_name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(dist_name)

    # Missing pyproject.toml + PackageNotFoundError
    assert doctor.resolve_kit_version(tmp_path, metadata_version=not_found) == "unknown"

    # Invalid TOML
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text("[project\nversion = '1.0.0'", encoding="utf-8")
    assert doctor.resolve_kit_version(tmp_path, metadata_version=not_found) == "unknown"

    # Blank / whitespace-padded version
    pyproject.write_text('[project]\nname = "kuara"\nversion = " 1.0.0 "\n', encoding="utf-8")
    assert doctor.resolve_kit_version(tmp_path, metadata_version=not_found) == "unknown"

    # Symlink pyproject.toml
    real_pyproject = tmp_path / "real-pyproject.toml"
    real_pyproject.write_text('[project]\nname = "kuara"\nversion = "2.0.0"\n', encoding="utf-8")
    pyproject.unlink()
    try:
        pyproject.symlink_to(real_pyproject)
    except OSError:
        pyproject.write_text('[project]\nname = "kuara"\nversion = "2.0.0"\n', encoding="utf-8")
        orig_is_symlink = Path.is_symlink
        orig_islink = os.path.islink

        def _fake_is_symlink(self: Path) -> bool:
            return self == pyproject or orig_is_symlink(self)

        def _fake_islink(path: str | os.PathLike[str]) -> bool:
            return Path(path) == pyproject or orig_islink(path)

        monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink)
        monkeypatch.setattr(os.path, "islink", _fake_islink)
    assert doctor.resolve_kit_version(tmp_path, metadata_version=not_found) == "unknown"


def test_check_version_uses_root_and_unknown_fallback(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "kuara"\nversion = "2.3.4"\n',
        encoding="utf-8",
    )
    assert doctor.check_version(tmp_path) == doctor.Check(
        "kit-version", True, "kuara 2.3.4 (standalone)"
    )

    empty_root = tmp_path / "empty"
    empty_root.mkdir()

    def not_found(dist_name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(dist_name)

    assert doctor.check_version(empty_root, metadata_version=not_found) == doctor.Check(
        "kit-version", True, "kuara unknown (standalone)"
    )


def test_baseline_protected_files_do_not_hardcode_version() -> None:
    repo_root = doctor.REPO_ROOT
    pyproject = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    current_version = pyproject["project"]["version"]
    assert isinstance(current_version, str) and current_version

    baseline = json.loads((repo_root / "harness" / "baseline.json").read_text(encoding="utf-8"))
    raw_files: object = baseline["files"]
    assert isinstance(raw_files, dict) and raw_files
    files = cast(dict[str, str], raw_files)

    kit_ver_re = re.compile(r'KIT_VERSION\s*=\s*["\']\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?["\']')
    dunder_ver_re = re.compile(r'__version__\s*=\s*["\']\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?["\']')

    offenders: list[str] = []
    for rel_path in sorted(files):
        text = (repo_root / rel_path).read_text(encoding="utf-8")
        if kit_ver_re.search(text):
            offenders.append(f"{rel_path}: hardcoded KIT_VERSION")
        if dunder_ver_re.search(text):
            offenders.append(f"{rel_path}: hardcoded __version__")
        if current_version in text:
            offenders.append(f"{rel_path}: literal current version {current_version}")

    assert offenders == [], f"Protected files contain hardcoded version(s): {offenders}"


def test_doctor_codex_env_policy_and_hook_trust(tmp_path: Path) -> None:
    target = tmp_path / "codex-project"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", "codex"]) == 0
    settings = target / ".codex" / "config.toml"
    settings.write_text("[shell_environment_policy]\nignore_default_excludes = true\n")
    checks = by_name(
        doctor.run_checks(
            runner=FakeRunner(), which=only_uv, root=target, harness_root=doctor.REPO_ROOT
        )
    )

    assert checks["codex-env-policy"].warn
    assert "ignore_default_excludes" in checks["codex-env-policy"].detail
    assert checks["codex-hook-trust"].warn
    assert "/hooks" in checks["codex-hook-trust"].detail
    assert checks["codex-execpolicy"].ok


def test_doctor_codex_execpolicy_requires_valid_baseline_and_sync_hooks(tmp_path: Path) -> None:
    assert init.main(["--target", str(tmp_path), "--agent", "codex"]) == 0
    (tmp_path / ".harness/baseline.json").unlink()
    settings = tmp_path / ".codex/config.toml"
    settings.write_text("[features]\ncodex_hooks = false\n")
    checks = by_name(
        doctor.run_checks(
            runner=FakeRunner(), which=only_uv, root=tmp_path, harness_root=doctor.REPO_ROOT
        )
    )
    assert not checks["codex-execpolicy"].ok
    assert "baseline" in checks["codex-execpolicy"].detail.lower()
    assert not checks["codex-hook-trust"].ok


def test_doctor_does_not_approve_asynchronous_codex_guard(tmp_path: Path) -> None:
    assert init.main(["--target", str(tmp_path), "--agent", "codex"]) == 0
    path = tmp_path / ".codex/hooks.json"
    doc = json.loads(path.read_bytes())
    doc["hooks"]["PreToolUse"][0]["hooks"][0]["async"] = True
    path.write_text(json.dumps(doc))
    check = doctor.check_hooks_file(tmp_path, provider="codex")
    assert not check.ok
    assert "synchronous" in check.detail
