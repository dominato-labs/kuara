"""Tests for deterministic catalog discovery and recommendation (scripts/harness/catalog.py)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, cast

import catalog
import config
import pytest

REPO_ROOT = config.REPO_ROOT

FULL_CATALOG_TOML = """
[profiles.1]
name = "essential"
description = "Scripts, CLIs and small libraries."
skills = []

[profiles.2]
name = "standard"
description = "Microservices, APIs, BFFs and web apps."
skills = ["repo-map", "pr-impact-analysis"]

[profiles.3]
name = "platform"
description = "Lakehouses, modular monoliths and multi-domain platforms."
skills = ["repo-map", "pr-impact-analysis", "create-specialist"]

[packs.python]
category = "stack"

[packs.node]
category = "stack"

[packs.web-ui]
category = "stack"

[packs.web-bff]
category = "stack"

[packs.terraform]
category = "stack"

[packs.azure-cloud]
category = "stack"

[packs.research-guard]
category = "security"

[packs.data-engineering]
category = "domain"

[packs.data-contracts]
category = "domain"

[packs.bi-pbip]
category = "domain"

[packs.ai-engineering]
category = "domain"

[packs.chatbot-agents]
category = "domain"

[packs.github]
category = "ci"

[skills.spec-fast-track]
regime = "core"
min_profile = 1

[skills.spec-driven]
regime = "core"
min_profile = 1

[skills.review]
regime = "core"
min_profile = 1

[skills.fix-bug]
regime = "core"
min_profile = 1

[skills.write-tests]
regime = "core"
min_profile = 1

[skills.git-worktree-flow]
regime = "core"
min_profile = 1

[skills.repo-map]
regime = "profile"
min_profile = 2

[skills.pr-impact-analysis]
regime = "profile"
min_profile = 2

[skills.create-specialist]
regime = "profile"
min_profile = 3

[skills.dtcg-design-tokens]
regime = "constellation"
min_profile = 2
group = "web-ui"

[skills.modular-monolith-bff]
regime = "constellation"
min_profile = 2
group = "web-bff"

[skills.auth-bff-oauth]
regime = "constellation"
min_profile = 2
group = "web-bff"

[skills.terraform-iac]
regime = "constellation"
min_profile = 2
group = "terraform"

[skills.entra-fabric-oidc]
regime = "constellation"
min_profile = 2
group = "azure-cloud"

[skills.medallion-lakeflow]
regime = "constellation"
min_profile = 2
group = "data-engineering"

[skills.data-contracts-odcs]
regime = "constellation"
min_profile = 2
group = "data-contracts"

[skills.powerbi-pbip-tmdl]
regime = "constellation"
min_profile = 2
group = "bi-pbip"

[skills.pipeline-ci-cd]
regime = "constellation"
min_profile = 2
group = "github"

[skills.verify-app]
regime = "standalone"
min_profile = 1
detect_hints = ["playwright.config.ts", "playwright.config.js"]

[skills.streamlit-production]
regime = "standalone"
min_profile = 1
detect_hints = ["streamlit"]

[skills.dataops-ci-cd]
regime = "standalone"
min_profile = 2
detect_hints = ["databricks.yml", "delta-spark"]

[skills.pr-via-rest-api]
regime = "standalone"
min_profile = 1

[skills.harness-setup]
regime = "meta"
min_profile = 1
detect_hints = ["harness.toml", "AGENTS.md"]
"""


def make_full_source(tmp_path: Path) -> Path:
    source = tmp_path / "full-source"
    (source / "harness").mkdir(parents=True)
    (source / "harness" / "catalog.toml").write_text(FULL_CATALOG_TOML, encoding="utf-8")
    return source


def make_target(tmp_path: Path, name: str = "target-repo") -> Path:
    target = tmp_path / name
    target.mkdir(parents=True)
    return target


def write_files(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def snapshot_files(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def make_web_bff_target(tmp_path: Path) -> Path:
    target = make_target(tmp_path, "web-bff-app")
    package_json = json.dumps(
        {
            "name": "web-bff-app",
            "dependencies": {
                "react": "19.0.0",
                "next": "15.0.0",
                "next-auth": "5.0.0",
            },
        }
    )
    write_files(
        target,
        {
            "package.json": package_json,
            "playwright.config.ts": "export default {};\n",
            ".github/workflows/ci.yml": "name: CI\non: [push]\n",
        },
    )
    return target


def make_lakehouse_pbip_target(tmp_path: Path) -> Path:
    target = make_target(tmp_path, "lakehouse-platform")
    write_files(
        target,
        {
            "pyproject.toml": (
                '[project]\nname = "lakehouse"\ndependencies = ["pyspark", "delta-spark"]\n'
            ),
            "contracts/orders.odcs.yaml": "version: 1.0\nkind: DataContract\n",
            "reports/sales.pbip": '{"version": "1.0"}\n',
            "docs/context/catalog.md": "# Data Catalog\n",
        },
    )
    return target


def make_terraform_azure_target(tmp_path: Path) -> Path:
    target = make_target(tmp_path, "infra-azure")
    write_files(
        target,
        {
            "main.tf": ('provider "azurerm" {\n  features {}\n}\nprovider "azuread" {}\n'),
        },
    )
    return target


def test_list_text_includes_all_profiles_packs_and_skills_without_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    expected = config.load_catalog(REPO_ROOT)

    code = catalog.main(["list"], source=REPO_ROOT, cwd=tmp_path)
    captured = capsys.readouterr()

    assert code == 0
    assert list(tmp_path.iterdir()) == []
    assert captured.out == catalog.render_catalog(REPO_ROOT)
    for level, profile in expected.profiles.items():
        assert str(level) in captured.out
        assert profile.name in captured.out
    for pack_name in expected.packs:
        assert pack_name in captured.out
    for slug, skill in expected.skills.items():
        assert slug in captured.out
        assert skill.regime in captured.out


def test_list_json_matches_loaded_catalog_exactly(
    capsys: pytest.CaptureFixture[str],
) -> None:
    expected = config.load_catalog(REPO_ROOT)

    code = catalog.main(["list", "--json"], source=REPO_ROOT)
    captured = capsys.readouterr()

    assert code == 0
    assert captured.out == catalog.render_catalog(REPO_ROOT, as_json=True)
    payload = cast(dict[str, Any], json.loads(captured.out))
    assert set(payload["profiles"].keys()) == {"1", "2", "3"}
    assert set(payload["packs"].keys()) == set(expected.packs.keys())
    assert set(payload["skills"].keys()) == set(expected.skills.keys())
    for slug, skill in expected.skills.items():
        assert payload["skills"][slug]["regime"] == skill.regime


def test_recommend_simple_python_repo_returns_profile_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path, "simple-py")
    (target / ".git").mkdir()
    write_files(target, {"pyproject.toml": '[project]\nname = "tiny-cli"\nversion = "0.1.0"\n'})
    before = snapshot_files(target)

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert rec.profile == 1
    assert "python" in rec.packs
    assert "--packs python" in rec.suggested_command
    assert "cli.py init" in rec.suggested_command
    assert "pr-via-rest-api" not in rec.skills
    assert rec.reasons["python"]
    assert snapshot_files(target) == before

    code = catalog.main(["recommend", "--target", str(target)], source=REPO_ROOT)
    captured = capsys.readouterr()
    assert code == 0
    assert "python" in captured.out
    assert rec.suggested_command in captured.out


def test_recommend_web_bff_github_on_repo_and_full_catalog(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_web_bff_target(tmp_path)

    rec_repo = catalog.inspect_target(REPO_ROOT, target)
    assert rec_repo.profile >= 2
    assert {"node", "web-ui", "github"} <= set(rec_repo.packs)
    assert "verify-app" in rec_repo.skills
    for item in (*rec_repo.packs, *rec_repo.skills):
        assert rec_repo.reasons.get(item)

    full_source = make_full_source(tmp_path)
    rec_full = catalog.inspect_target(full_source, target)
    assert rec_full.profile >= 2
    assert {"node", "web-ui", "web-bff", "github"} <= set(rec_full.packs)
    assert "verify-app" in rec_full.skills
    for item in (*rec_full.packs, *rec_full.skills):
        assert rec_full.reasons.get(item)

    code = catalog.main(["recommend", "--target", str(target), "--json"], source=full_source)
    captured = capsys.readouterr()
    assert code == 0
    payload = cast(dict[str, Any], json.loads(captured.out))
    assert payload["profile"] == rec_full.profile
    assert set(payload["packs"]) == set(rec_full.packs)
    assert set(payload["skills"]) == set(rec_full.skills)
    assert payload["suggested_command"] == rec_full.suggested_command
    for item in (*rec_full.packs, *rec_full.skills):
        assert payload["reasons"][item]


def test_recommend_lakehouse_contracts_pbip_returns_profile_three(tmp_path: Path) -> None:
    target = make_lakehouse_pbip_target(tmp_path)

    rec_repo = catalog.inspect_target(REPO_ROOT, target)
    assert rec_repo.profile == 3
    assert {"python", "data-engineering", "bi-pbip"} <= set(rec_repo.packs)

    full_source = make_full_source(tmp_path)
    rec_full = catalog.inspect_target(full_source, target)
    assert rec_full.profile == 3
    assert {"python", "data-engineering", "data-contracts", "bi-pbip"} <= set(rec_full.packs)
    for item in (*rec_full.packs, *rec_full.skills):
        assert rec_full.reasons.get(item)


def test_recommend_terraform_azure_detects_iac_and_cloud_packs(tmp_path: Path) -> None:
    target = make_terraform_azure_target(tmp_path)

    rec_repo = catalog.inspect_target(REPO_ROOT, target)
    assert "terraform" in rec_repo.packs
    assert rec_repo.reasons.get("terraform")

    full_source = make_full_source(tmp_path)
    rec_full = catalog.inspect_target(full_source, target)
    assert {"terraform", "azure-cloud"} <= set(rec_full.packs)
    assert rec_full.reasons.get("terraform")
    assert rec_full.reasons.get("azure-cloud")


def test_recommend_deduplicates_items_and_excludes_meta_skills(tmp_path: Path) -> None:
    target = make_target(tmp_path, "streamlit-repo")
    write_files(
        target,
        {
            "pyproject.toml": '[project]\nname = "dash"\ndependencies = ["streamlit"]\n',
            "harness.toml": '[project]\nname = "dash"\n',
            "AGENTS.md": "# Repo\n",
        },
    )

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert len(rec.packs) == len(set(rec.packs))
    assert len(rec.skills) == len(set(rec.skills))
    assert "python" in rec.packs
    assert "streamlit-production" in rec.skills
    assert "harness-setup" not in rec.skills


def test_recommend_resolves_relative_target_against_cwd(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path, "rel-app")
    write_files(target, {"package.json": '{"name": "rel-app"}\n'})

    code = catalog.main(
        ["recommend", "--target", "rel-app", "--json"], source=REPO_ROOT, cwd=tmp_path
    )
    captured = capsys.readouterr()

    assert code == 0
    payload = cast(dict[str, Any], json.loads(captured.out))
    assert "node" in payload["packs"]


def test_recommend_fails_for_missing_or_file_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "does-not-exist"
    file_target = tmp_path / "plain.txt"
    file_target.write_text("not a directory\n", encoding="utf-8")

    with pytest.raises(catalog.CatalogError):
        catalog.inspect_target(REPO_ROOT, missing)
    with pytest.raises(catalog.CatalogError):
        catalog.inspect_target(REPO_ROOT, file_target)

    assert catalog.main(["recommend", "--target", str(missing)], source=REPO_ROOT) == 1
    out_missing = capsys.readouterr()
    assert "HARNESS CATALOG FAILED" in out_missing.out + out_missing.err

    assert catalog.main(["recommend", "--target", str(file_target)], source=REPO_ROOT) == 1
    out_file = capsys.readouterr()
    assert "HARNESS CATALOG FAILED" in out_file.out + out_file.err


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["invalid-subcommand"],
        ["list", "--unknown-flag"],
        ["recommend"],
        ["recommend", "--target", ".", "--bogus"],
    ],
)
def test_main_rejects_invalid_cli_arguments(
    argv: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = catalog.main(argv, source=REPO_ROOT, cwd=tmp_path)
    captured = capsys.readouterr()

    assert code == 1
    assert "HARNESS CATALOG FAILED" in captured.out + captured.err


@pytest.mark.parametrize("manifest_name", ["pyproject.toml", "package.json"])
def test_recommend_rejects_symlinked_manifest(
    manifest_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = make_target(tmp_path, "symlink-repo")
    manifest = target / manifest_name
    manifest.write_text("name = 'demo'\n", encoding="utf-8")

    orig_is_symlink = Path.is_symlink
    orig_islink = os.path.islink

    def fake_is_symlink(self: Path) -> bool:
        return self == manifest or orig_is_symlink(self)

    def fake_islink(path: str | os.PathLike[str]) -> bool:
        return Path(path) == manifest or orig_islink(path)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    monkeypatch.setattr(os.path, "islink", fake_islink)

    with pytest.raises(catalog.CatalogError, match=r"(?i)symlink"):
        catalog.inspect_target(REPO_ROOT, target)

    code = catalog.main(["recommend", "--target", str(target)], source=REPO_ROOT)
    captured = capsys.readouterr()
    assert code == 1
    assert "HARNESS CATALOG FAILED" in captured.out + captured.err


def test_recommend_truncates_oversized_manifest_at_262144_bytes(tmp_path: Path) -> None:
    assert catalog.MAX_MANIFEST_BYTES == 262_144

    target = make_target(tmp_path, "huge-manifest")
    prefix = '[project]\nname = "bounded"\n'
    padding = "#" * (catalog.MAX_MANIFEST_BYTES + 128)
    tail = '\ndependencies = ["pyspark", "delta-spark"]\n'
    write_files(target, {"pyproject.toml": f"{prefix}{padding}\n{tail}"})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert rec.profile == 1
    assert "python" in rec.packs
    assert "data-engineering" not in rec.packs


def test_recommend_api_contracts_and_new_standalone_skills(tmp_path: Path) -> None:
    target = make_target(tmp_path, "contracts-pg-e2e")
    write_files(
        target,
        {
            "pyproject.toml": '[project]\nname = "api"\ndependencies = ["alembic", "pgvector"]\n',
            "package.json": (
                '{"devDependencies": '
                '{"@playwright/test": "1.49.0", "openapi-typescript": "7.4.0"}}\n'
            ),
            "playwright.config.ts": "export default {};\n",
            "contracts/item.v1.schema.json": '{"type": "object"}\n',
            "contracts/item.v1.schema.sha256": "a" * 64 + "  contracts/item.v1.schema.json\n",
        },
    )

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "api-contracts" in rec.packs
    assert "data-contracts" not in rec.packs
    assert "postgres-ci-integration" in rec.skills
    assert "playwright-edge-synthetic" in rec.skills


def test_render_catalog_includes_external_requirements_in_json_and_text(tmp_path: Path) -> None:
    catalog_path = tmp_path / "harness" / "catalog.toml"
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(
        "[skills.video-demo]\n"
        'regime = "standalone"\n'
        "min_profile = 1\n"
        'external_requirements = ["ffmpeg", "playwright>=1.66", "ffmpeg"]\n\n'
        "[skills.plain-demo]\n"
        'regime = "constellation"\n'
        "min_profile = 2\n"
        'group = "python"\n',
        encoding="utf-8",
    )

    rendered_json = catalog.render_catalog(tmp_path, as_json=True)
    payload = cast(dict[str, Any], json.loads(rendered_json))
    assert payload["skills"]["video-demo"]["external_requirements"] == [
        "ffmpeg",
        "playwright>=1.66",
    ]
    assert payload["skills"]["plain-demo"]["external_requirements"] == []

    rendered_text = catalog.render_catalog(tmp_path, as_json=False)
    lines = rendered_text.splitlines()
    video_line = next(line for line in lines if "video-demo" in line)
    plain_line = next(line for line in lines if "plain-demo" in line)
    assert "[standalone, min_profile=1, req=ffmpeg, playwright>=1.66]" in video_line
    assert "[constellation, min_profile=2, group=python]" in plain_line
    assert "req=" not in plain_line


def test_recommend_release_craft_from_changelog_keeps_profile_one(tmp_path: Path) -> None:
    target = make_target(tmp_path, "changelog-only")
    write_files(
        target,
        {
            "CHANGELOG.md": "# Changelog\n\n## [1.0.0] - 2026-12-15\n\n### Added\n\n- Initial.\n",
        },
    )

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert rec.profile == 1
    assert "release-craft" not in rec.packs
    assert "release" not in rec.packs


def test_recommend_product_video_tutorial_from_video_harness_dir(tmp_path: Path) -> None:
    target = make_target(tmp_path, "web-video")
    write_files(
        target,
        {
            "package.json": '{"dependencies": {"react": "19.0.0"}}\n',
            ".video-harness/brand.profile.yaml": 'surface: "react-spa"\n',
        },
    )

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "product-video-tutorial" in rec.skills
    assert ".video-harness/" in rec.reasons["product-video-tutorial"]


def test_recommend_ecosystem_skills_only_when_ecosystem_contracts_exist(tmp_path: Path) -> None:
    eco_target = make_target(tmp_path, "ecosystem-repo")
    write_files(
        eco_target,
        {
            "docs/context/ecosystem-contracts.md": "# Ecosystem Contracts\n",
            ".github/workflows/ci.yml": "name: CI\non: [push]\n",
        },
    )

    eco_rec = catalog.inspect_target(REPO_ROOT, eco_target)
    assert "ecosystem-audit-triage" in eco_rec.skills
    assert "ecosystem-delivery-orchestrator" in eco_rec.skills
    assert "docs/context/ecosystem-contracts.md" in eco_rec.reasons["ecosystem-audit-triage"]
    assert (
        "docs/context/ecosystem-contracts.md" in eco_rec.reasons["ecosystem-delivery-orchestrator"]
    )

    single_target = make_target(tmp_path, "single-github-repo")
    write_files(
        single_target,
        {
            ".github/workflows/ci.yml": "name: CI\non: [push]\n",
            "pyproject.toml": '[project]\nname = "single-svc"\nversion = "0.1.0"\n',
        },
    )

    single_rec = catalog.inspect_target(REPO_ROOT, single_target)
    assert "ecosystem-audit-triage" not in single_rec.skills
    assert "ecosystem-delivery-orchestrator" not in single_rec.skills


def test_recommend_does_not_auto_select_explainer_video_without_hints(tmp_path: Path) -> None:
    target = make_target(tmp_path, "docs-and-readme-repo")
    write_files(
        target,
        {
            "README.md": "# Projeto de Exemplo\n",
            "docs/architecture.md": "# Arquitetura\n",
            "pyproject.toml": '[project]\nname = "sample-lib"\nversion = "0.1.0"\n',
        },
    )

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "explainer-video" not in rec.skills
    assert "explainer-video" not in rec.reasons


def test_databricks_registered_in_pack_eval_order_and_platform_packs() -> None:
    assert "databricks" in catalog.PACK_EVAL_ORDER
    assert "databricks" in catalog.PLATFORM_PACKS


def test_recommend_databricks_from_databricks_yml(tmp_path: Path) -> None:
    target = make_target(tmp_path, "dab-repo")
    write_files(target, {"databricks.yml": "bundle:\n  name: analytics\n"})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert rec.profile >= 2
    assert "databricks" in rec.packs
    assert rec.reasons.get("databricks")


@pytest.mark.parametrize(
    "dep",
    ["databricks-sdk", "databricks-connect", "dbt-databricks", "databricks-labs-dqx"],
)
@pytest.mark.parametrize("manifest_kind", ["pyproject.toml", "requirements.txt"])
def test_recommend_databricks_from_dependency(tmp_path: Path, dep: str, manifest_kind: str) -> None:
    target = make_target(tmp_path, f"dbx-{dep}-{manifest_kind}")
    if manifest_kind == "pyproject.toml":
        content = f'[project]\nname = "dbx-job"\ndependencies = ["{dep}"]\n'
    else:
        content = f"{dep}==1.0.0\n"
    write_files(target, {manifest_kind: content})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "python" in rec.packs
    assert "databricks" in rec.packs
    assert rec.reasons.get("databricks")


def test_recommend_databricks_coexists_with_data_engineering_and_data_contracts(
    tmp_path: Path,
) -> None:
    target = make_target(tmp_path, "lakehouse-dab")
    write_files(
        target,
        {
            "databricks.yml": "bundle:\n  name: lakehouse\n",
            "pyproject.toml": '[project]\nname = "lakehouse"\ndependencies = ["pyspark"]\n',
            "contracts/orders.odcs.yaml": "apiVersion: v3.2.0\nkind: DataContract\n",
        },
    )

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert rec.profile == 3
    assert {"python", "data-engineering", "databricks", "data-contracts"} <= set(rec.packs)
    assert len(rec.packs) == len(set(rec.packs))
    assert len(rec.skills) == len(set(rec.skills))
    for pack_name in ("databricks", "data-engineering", "data-contracts"):
        assert rec.reasons.get(pack_name)


def test_recommend_ignores_harness_runtime_python_files(tmp_path: Path) -> None:
    target = make_target(tmp_path, "node-with-harness")
    write_files(
        target,
        {
            "package.json": '{"name": "web-app"}\n',
            ".harness/runtime/verify.py": "# runtime\n",
            ".harness/packs/research-guard/scripts/research_guard.py": "# pack\n",
        },
    )

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "node" in rec.packs
    assert "python" not in rec.packs


def test_recommend_python_ignores_loose_py_without_manifest(tmp_path: Path) -> None:
    target = make_target(tmp_path, "loose-py-only")
    write_files(target, {"scripts/helper.py": "print('hello')\n"})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "python" not in rec.packs


@pytest.mark.parametrize(
    ("manifest_rel", "content"),
    [
        ("poetry.lock", "[[package]]\nname = 'click'\n"),
        ("Pipfile", "[packages]\nclick = '*'\n"),
        ("pyproject.toml", '[project]\nname = "demo"\nversion = "0.1.0"\n'),
        ("requirements.txt", "click==8.1.7\n"),
        ("requirements-dev.txt", "pytest==8.3.0\n"),
        ("setup.py", "from setuptools import setup\nsetup(name='demo')\n"),
        ("setup.cfg", "[metadata]\nname = demo\n"),
    ],
)
def test_recommend_python_detects_poetry_lock_and_pipfile(
    tmp_path: Path, manifest_rel: str, content: str
) -> None:
    target = make_target(tmp_path, f"py-{manifest_rel.replace('.', '-')}")
    write_files(target, {manifest_rel: content})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "python" in rec.packs
    assert rec.reasons.get("python")


@pytest.mark.parametrize(
    ("lockfiles", "expected_manager"),
    [
        (["pnpm-lock.yaml"], "pnpm"),
        (["yarn.lock"], "yarn"),
        (["bun.lock"], "bun"),
        (["bun.lockb"], "bun"),
        (["package-lock.json"], "npm"),
        ([], "npm"),
        (["package-lock.json", "pnpm-lock.yaml"], "pnpm"),
        (["bun.lock", "yarn.lock"], "yarn"),
    ],
)
def test_detect_node_package_manager_lockfiles(
    tmp_path: Path, lockfiles: list[str], expected_manager: str
) -> None:
    target = make_target(tmp_path, "node-lockfiles")
    write_files(target, {"package.json": '{"name": "app"}\n'})
    for lockfile in lockfiles:
        write_files(target, {lockfile: "{}\n"})

    assert catalog.detect_node_package_manager(target) == expected_manager


@pytest.mark.parametrize(
    ("case_name", "files"),
    [
        ("angular-dep", {"package.json": '{"dependencies": {"@angular/core": "19.0.0"}}\n'}),
        ("angular-json", {"package.json": '{"name": "ng-app"}\n', "angular.json": "{}\n"}),
        ("external-html", {"pages/index.html": "<html><body>Hi</body></html>\n"}),
        ("external-jsx", {"widgets/Card.jsx": "export function Card() { return <div />; }\n"}),
    ],
)
def test_recommend_web_ui_angular_and_external_html_jsx(
    tmp_path: Path, case_name: str, files: dict[str, str]
) -> None:
    target = make_target(tmp_path, f"webui-{case_name}")
    write_files(target, files)

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "web-ui" in rec.packs
    assert rec.reasons.get("web-ui")


@pytest.mark.parametrize(
    ("case_name", "files"),
    [
        (
            "bff-dir-fastapi",
            {
                "pyproject.toml": '[project]\nname = "svc"\ndependencies = ["fastapi"]\n',
                "bff/routes.py": "# bff\n",
            },
        ),
        (
            "routes-dir-express",
            {
                "package.json": '{"dependencies": {"express": "4.21.0"}}\n',
                "routes/session.js": "// routes\n",
            },
        ),
        (
            "app-api-fastapi",
            {
                "pyproject.toml": '[project]\nname = "svc"\ndependencies = ["fastapi"]\n',
                "app/api/auth.py": "# api\n",
            },
        ),
        (
            "next-auth-only",
            {"package.json": '{"dependencies": {"next-auth": "5.0.0"}}\n'},
        ),
        (
            "authlib-only",
            {"pyproject.toml": '[project]\nname = "svc"\ndependencies = ["authlib"]\n'},
        ),
        (
            "python-jose-only",
            {"requirements.txt": "python-jose==3.3.0\n"},
        ),
    ],
)
def test_recommend_web_bff_standalone_backend(
    tmp_path: Path, case_name: str, files: dict[str, str]
) -> None:
    target = make_target(tmp_path, f"bff-{case_name}")
    write_files(target, files)

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "web-ui" not in rec.packs
    assert "web-bff" in rec.packs
    assert rec.reasons.get("web-bff")


def test_recommend_terraform_detects_tofu_files(tmp_path: Path) -> None:
    target = make_target(tmp_path, "opentofu-only")
    write_files(target, {"main.tofu": 'terraform {\n  required_version = ">= 1.8.0"\n}\n'})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "terraform" in rec.packs
    assert rec.reasons.get("terraform")


@pytest.mark.parametrize(
    ("case_name", "files"),
    [
        ("databricks-yml", {"databricks.yml": "bundle:\n  name: analytics\n"}),
        ("databricks-sdk", {"pyproject.toml": '[project]\ndependencies = ["databricks-sdk"]\n'}),
        ("databricks-connect", {"requirements.txt": "databricks-connect==15.4.0\n"}),
        ("dbt-databricks", {"pyproject.toml": '[project]\ndependencies = ["dbt-databricks"]\n'}),
    ],
)
def test_recommend_data_engineering_ignores_databricks_only(
    tmp_path: Path, case_name: str, files: dict[str, str]
) -> None:
    target = make_target(tmp_path, f"dbx-only-{case_name}")
    write_files(target, files)

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "databricks" in rec.packs
    assert "data-engineering" not in rec.packs


@pytest.mark.parametrize(
    ("rel_path", "content"),
    [
        ("schemas/deploy.yaml", "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: app\n"),
        ("contracts/service.yml", "apiVersion: v1\nkind: Service\nmetadata:\n  name: svc\n"),
        ("schemas/Chart.yaml", "apiVersion: v2\nname: mychart\nversion: 0.1.0\n"),
    ],
)
def test_recommend_data_contracts_ignores_k8s_yaml_without_odcs(
    tmp_path: Path, rel_path: str, content: str
) -> None:
    target = make_target(tmp_path, "k8s-yaml")
    write_files(target, {rel_path: content})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "data-contracts" not in rec.packs


@pytest.mark.parametrize(
    ("rel_path", "content"),
    [
        ("schemas/orders.yaml", "apiVersion: v3.0.0\nkind: DataContract\nid: orders\n"),
        ("contracts/users.yml", "dataContractSpecification: 1.1.0\nid: users\n"),
    ],
)
def test_recommend_data_contracts_detects_odcs_markers(
    tmp_path: Path, rel_path: str, content: str
) -> None:
    target = make_target(tmp_path, "odcs-yaml")
    write_files(target, {rel_path: content})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "data-contracts" in rec.packs
    assert rec.reasons.get("data-contracts")


@pytest.mark.parametrize(
    ("manifest_rel", "content"),
    [
        ("pyproject.toml", '[project]\nname = "agent"\ndependencies = ["openai"]\n'),
        ("pyproject.toml", '[project]\nname = "agent"\ndependencies = ["google-genai"]\n'),
        ("package.json", '{"dependencies": {"@google/genai": "0.8.0"}}\n'),
        ("requirements.txt", "litellm==1.60.0\n"),
        ("pyproject.toml", '[project]\nname = "agent"\ndependencies = ["pydantic-ai"]\n'),
        ("pyproject.toml", '[project]\nname = "agent"\ndependencies = ["smolagents"]\n'),
        ("package.json", '{"dependencies": {"mastra": "0.4.0"}}\n'),
        ("package.json", '{"dependencies": {"@ai-sdk/openai": "1.1.0"}}\n'),
    ],
)
def test_recommend_ai_agents_new_sdks(tmp_path: Path, manifest_rel: str, content: str) -> None:
    target = make_target(tmp_path, "ai-sdk")
    write_files(target, {manifest_rel: content})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "ai-agents" in rec.packs
    assert rec.reasons.get("ai-agents")


def test_recommend_does_not_auto_enable_research_or_release_policies(tmp_path: Path) -> None:
    target = make_target(tmp_path, "policies-signals")
    write_files(
        target,
        {
            "docs/links.txt": "https://example.dev/spec\n",
            "CHANGELOG.md": "# Changelog\n\n## [0.1.0] - 2026-12-30\n",
        },
    )

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "research" not in rec.packs
    assert "research-guard" not in rec.packs
    assert "release" not in rec.packs
    assert "release-craft" not in rec.packs


@pytest.mark.parametrize(
    ("manifest_rel", "content"),
    [
        ("package.json", '{"name": "canvas-app", "dependencies": {"fabric": "6.0.0"}}\n'),
        ("package.json", '{"name": "canvas-app", "dependencies": {"fabric.js": "5.3.0"}}\n'),
        (
            "pyproject.toml",
            '[project]\nname = "hyperledger-fabric-client"\ndescription = "Hyperledger Fabric"\n',
        ),
    ],
)
def test_recommend_azure_ignores_generic_fabric_word(
    tmp_path: Path, manifest_rel: str, content: str
) -> None:
    target = make_target(tmp_path, "generic-fabric")
    write_files(target, {manifest_rel: content})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "azure-cloud" not in rec.packs


@pytest.mark.parametrize(
    ("manifest_rel", "content"),
    [
        (
            "main.tf",
            "terraform {\n  required_providers {\n"
            '    fabric = { source = "microsoft/fabric" }\n  }\n}\n',
        ),
        ("main.tf", 'resource "fabric_workspace" "analytics" {\n  display_name = "analytics"\n}\n'),
        ("requirements.txt", "fabric-cicd==0.1.15\n"),
        ("main.tf", 'provider "azurerm" {\n  features {}\n}\n'),
        ("main.tf", 'provider "azuread" {}\n'),
        ("main.tofu", 'provider "azapi" {}\n'),
        (
            ".github/workflows/deploy.yml",
            "jobs:\n  deploy:\n    steps:\n      - uses: azure/login@v2\n",
        ),
    ],
)
def test_recommend_azure_detects_explicit_azure_and_ms_fabric(
    tmp_path: Path, manifest_rel: str, content: str
) -> None:
    target = make_target(tmp_path, "azure-ms-fabric")
    write_files(target, {manifest_rel: content})

    rec = catalog.inspect_target(REPO_ROOT, target)

    assert "azure-cloud" in rec.packs
    assert rec.reasons.get("azure-cloud")
