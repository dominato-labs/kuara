"""Tests for Layer 3 Contrib Packs (harness/packs-contrib/{azure-cloud,databricks,bi-pbip})."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path
from typing import Any

import catalog
import check_structure
import config
import init
import pytest
import verify

REPO_ROOT = config.REPO_ROOT
CONTRIB_NAMES = ("azure-cloud", "databricks", "bi-pbip")


def _load_build_backend() -> Any:
    path = REPO_ROOT / "src" / "kuara" / "_build_backend.py"
    spec = importlib.util.spec_from_file_location("kuara_build_backend_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["kuara_build_backend_test"] = module
    spec.loader.exec_module(module)
    return module


def _make_repo(tmp_path: Path, name: str) -> Path:
    target = tmp_path / name
    target.mkdir(parents=True, exist_ok=True)
    (target / ".git").mkdir()
    return target


def test_contrib_packs_constants_and_resolve_pack_dir() -> None:
    assert len(config.CORE_PACKS) == 10
    assert frozenset(CONTRIB_NAMES) == config.CONTRIB_PACKS
    assert frozenset({"research", "release"}) == config.POLICY_NAMES
    assert config.SUPPORTED_PACKS == config.CORE_PACKS | config.CONTRIB_PACKS
    assert len(config.SUPPORTED_PACKS) == 13

    for name in CONTRIB_NAMES:
        resolved = config.resolve_pack_dir(REPO_ROOT, name)
        assert resolved == REPO_ROOT / "harness" / "packs-contrib" / name
        assert (resolved / "pack.toml").is_file()
        assert not (REPO_ROOT / "harness" / "packs" / name).exists()
        pack = config.load_pack(REPO_ROOT, name)
        assert pack.name == name
        assert pack.root == resolved


@pytest.mark.parametrize("vendored", [False, True])
def test_contrib_packs_resolved_in_init_thin_repo_and_vendored(
    tmp_path: Path, vendored: bool
) -> None:
    target = _make_repo(tmp_path, f"contrib-vendored-{vendored}")
    args = [
        "--target",
        str(target),
        "--agent",
        "all",
        "--packs",
        ",".join(CONTRIB_NAMES),
    ]
    if vendored:
        args.append("--vendored")

    assert init.main(args, source=REPO_ROOT, cwd=target) == 0

    for name in CONTRIB_NAMES:
        manifest = target / ".harness" / "packs" / name / "pack.toml"
        assert manifest.is_file()
        text = manifest.read_text(encoding="utf-8")
        assert "harness/packs-contrib/" not in text
        assert (target / ".agents" / "rules" / f"{name}.md").is_file()
        assert (target / ".claude" / "rules" / "packs" / f"{name}.md").is_file()

    assert (
        target / ".harness" / "packs" / "databricks" / "scripts" / "check_dabs_sanity.py"
    ).is_file()
    assert (
        target / ".harness" / "packs" / "bi-pbip" / "scripts" / "check_pbip_sanity.py"
    ).is_file()
    assert check_structure.check_all(target) == []


def test_contrib_packs_resolved_in_verify_and_recommend(tmp_path: Path) -> None:
    resolved_dabs = verify.resolve_command(
        ["python", "harness/packs-contrib/databricks/scripts/check_dabs_sanity.py"],
        repo_root=tmp_path,
        harness_root=REPO_ROOT,
    )
    assert (
        Path(resolved_dabs[1]).resolve()
        == (
            REPO_ROOT
            / "harness"
            / "packs-contrib"
            / "databricks"
            / "scripts"
            / "check_dabs_sanity.py"
        ).resolve()
    )

    resolved_pbip = verify.resolve_command(
        ["python", ".harness/packs/bi-pbip/scripts/check_pbip_sanity.py"],
        repo_root=tmp_path,
        harness_root=REPO_ROOT,
    )
    assert (
        Path(resolved_pbip[1]).resolve()
        == (
            REPO_ROOT / "harness" / "packs-contrib" / "bi-pbip" / "scripts" / "check_pbip_sanity.py"
        ).resolve()
    )

    sample = _make_repo(tmp_path, "contrib-recommend")
    (sample / "databricks.yml").write_text("bundle:\n  name: analytics\n", encoding="utf-8")
    (sample / "main.tf").write_text('provider "azurerm" {}\n', encoding="utf-8")
    (sample / "model.tmdl").write_text("table Sales\n", encoding="utf-8")

    rec = catalog.inspect_target(REPO_ROOT, sample)
    assert {"azure-cloud", "databricks", "bi-pbip"} <= set(rec.packs)


def test_contrib_packs_and_policies_included_in_wheel_and_sdist() -> None:
    backend = _load_build_backend()
    meta = backend._load_meta(REPO_ROOT)
    wheel_files = set(backend._collect_wheel_files(REPO_ROOT, meta).keys())
    sdist_files = set(backend._collect_sdist_files(REPO_ROOT, meta).keys())

    for name in CONTRIB_NAMES:
        assert f"kuara/_kit/harness/packs-contrib/{name}/pack.toml" in wheel_files
        assert f"harness/packs-contrib/{name}/pack.toml" in sdist_files
    for policy in ("research", "release"):
        assert f"kuara/_kit/harness/policies/{policy}/policy.toml" in wheel_files
        assert f"harness/policies/{policy}/policy.toml" in sdist_files


def test_check_structure_and_leaks_cover_packs_contrib(tmp_path: Path) -> None:
    assert check_structure.check_packs(REPO_ROOT) == []
    assert check_structure.check_leaks(REPO_ROOT) == []

    sandbox = tmp_path / "leak_repo"
    shutil.copytree(REPO_ROOT / "harness" / "templates", sandbox / "harness" / "templates")
    bad_contrib = sandbox / "harness" / "packs-contrib" / "azure-cloud"
    bad_contrib.mkdir(parents=True)
    (bad_contrib / "pack.toml").write_text(
        '[pack]\nname = "azure-cloud"\ndescription = "Leak .kiro test"\n',
        encoding="utf-8",
    )
    leaks = check_structure.check_leaks(sandbox)
    assert any("harness/packs-contrib/azure-cloud/pack.toml" in err for err in leaks)
