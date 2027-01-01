"""Tests for synchronized Kûara versioning, community files, and foundational ADRs."""

from __future__ import annotations

import json
import tomllib
from typing import cast

import config
import doctor

from kuara import __version__ as pkg_version

REPO_ROOT = config.REPO_ROOT
EXPECTED_VERSION = "0.19.0"
BOOTSTRAP_VERSION = "0.1.0"


def _read_json(rel_path: str) -> dict[str, object]:
    return cast(
        dict[str, object],
        json.loads((REPO_ROOT / rel_path).read_text(encoding="utf-8")),
    )


def test_all_manifests_match_current_version() -> None:
    pyproject_data = cast(
        dict[str, object],
        tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")),
    )
    project_section = cast(dict[str, object], pyproject_data["project"])
    pyproject_version = project_section["version"]

    plugin_version = _read_json("plugin/plugin.json")["version"]
    claude_plugin_version = _read_json(".claude-plugin/plugin.json")["version"]
    ag_plugin_version = _read_json(".antigravity-plugin/plugin.json")["version"]
    gemini_ext_version = _read_json("gemini-extension.json")["version"]

    marketplace_data = _read_json(".claude-plugin/marketplace.json")
    marketplace_meta = cast(dict[str, object], marketplace_data["metadata"])
    marketplace_plugins = cast(list[dict[str, object]], marketplace_data["plugins"])
    marketplace_meta_version = marketplace_meta["version"]
    marketplace_plugin_version = marketplace_plugins[0]["version"]

    uv_lock_data = cast(
        dict[str, object],
        tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8")),
    )
    uv_lock_packages = cast(list[dict[str, object]], uv_lock_data["package"])
    uv_lock_kuara_versions = [
        pkg["version"] for pkg in uv_lock_packages if pkg.get("name") == "kuara"
    ]
    assert len(uv_lock_kuara_versions) == 1
    uv_lock_version = uv_lock_kuara_versions[0]

    versions = {
        "pyproject.toml": pyproject_version,
        "src/kuara/__init__.py:__version__": pkg_version,
        "plugin/plugin.json": plugin_version,
        ".claude-plugin/plugin.json": claude_plugin_version,
        ".claude-plugin/marketplace.json:metadata.version": marketplace_meta_version,
        ".claude-plugin/marketplace.json:plugins[0].version": marketplace_plugin_version,
        ".antigravity-plugin/plugin.json": ag_plugin_version,
        "gemini-extension.json": gemini_ext_version,
        ".codex-plugin/plugin.json": _read_json(".codex-plugin/plugin.json")["version"],
        "plugin/.codex-plugin/plugin.json": _read_json("plugin/.codex-plugin/plugin.json")[
            "version"
        ],
        "scripts/harness/doctor.py:KIT_VERSION": doctor.KIT_VERSION,
        "uv.lock:kuara": uv_lock_version,
    }
    assert len(set(versions.values())) == 1, f"Version mismatch across manifests: {versions}"
    for label, found in versions.items():
        assert found == EXPECTED_VERSION, f"{label} has {found}, expected {EXPECTED_VERSION}"
    readme_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"**{EXPECTED_VERSION}**" in readme_text


def test_opensource_community_files_present_in_canonical() -> None:
    contributing_path = REPO_ROOT / "CONTRIBUTING.md"
    assert contributing_path.is_file()
    contributing_text = contributing_path.read_text(encoding="utf-8")
    assert contributing_text.strip()
    assert "verify.py" in contributing_text
    assert "uv sync" in contributing_text
    assert "docs/adr/" in contributing_text

    security_path = REPO_ROOT / "SECURITY.md"
    assert security_path.is_file()
    security_text = security_path.read_text(encoding="utf-8")
    assert security_text.strip()
    assert "docs/llm-threat-model.md" in security_text
    assert "vulnerab" in security_text.lower()
    assert "segredo" in security_text.lower() or "secret" in security_text.lower()

    changelog_path = REPO_ROOT / "CHANGELOG.md"
    assert changelog_path.is_file()
    changelog_text = changelog_path.read_text(encoding="utf-8")
    assert changelog_text.strip()
    assert "# Changelog" in changelog_text
    assert f"## [{EXPECTED_VERSION}]" in changelog_text


def test_install_with_agent_exists_and_covers_1_prompt_setup() -> None:
    guide_path = REPO_ROOT / "INSTALL_WITH_AGENT.md"
    assert guide_path.is_file(), "missing INSTALL_WITH_AGENT.md"
    guide_text = guide_path.read_text(encoding="utf-8")
    for token in (
        "--recommend",
        "--profile",
        "--packs",
        "--skills",
        "tools/install.py",
        "antigravity",
        "claude",
        "--agent codex --vendored",
        "kuara doctor",
        "kuara verify",
    ):
        assert token in guide_text, f"INSTALL_WITH_AGENT.md misses {token}"
    assert "openbot" not in guide_text.lower()


def test_stop_fully_idle_docs_and_behavior_rule() -> None:
    agent_setup_path = REPO_ROOT / "docs" / "agent-setup.md"
    agent_setup_lines = agent_setup_path.read_text(encoding="utf-8").splitlines()
    stop_lines = [line for line in agent_setup_lines if line.startswith("| `Stop` |")]
    assert len(stop_lines) == 1
    assert "fullyIdle" in stop_lines[0]

    behavior_path = REPO_ROOT / "plugin" / "rules" / "behavior.md"
    behavior_bytes = behavior_path.read_bytes()
    assert len(behavior_bytes) < 24000
    behavior_text = behavior_bytes.decode("utf-8")
    assert "NotificationTimeoutSeconds" in behavior_text
    assert "Windows" in behavior_text


def test_foundational_adrs_exist_and_document_invariants() -> None:
    adr_0001 = REPO_ROOT / "docs" / "adr" / "0001-kuara-bootstrap-and-tamper-baseline.md"
    assert adr_0001.is_file()
    adr_0001_text = adr_0001.read_text(encoding="utf-8")
    for term in (
        "# ADR-0001",
        "Status: Accepted",
        "scripts/harness/cli.py",
        "harness/baseline.json",
        "check_tamper.py --update",
        BOOTSTRAP_VERSION,
    ):
        assert term in adr_0001_text, f"ADR-0001 misses {term}"

    adr_0002 = REPO_ROOT / "docs" / "adr" / "0002-multi-provider-unified-runtime-and-packaging.md"
    assert adr_0002.is_file()
    adr_0002_text = adr_0002.read_text(encoding="utf-8")
    for term in (
        "# ADR-0002",
        "Status: Accepted",
        "DialectAdapter",
        "kuara._build_backend",
        "fullyIdle",
    ):
        assert term in adr_0002_text, f"ADR-0002 misses {term}"

    adr_0003 = REPO_ROOT / "docs" / "adr" / "0003-context-profiles-packs-and-mcp-governance.md"
    assert adr_0003.is_file()
    adr_0003_text = adr_0003.read_text(encoding="utf-8")
    for term in (
        "# ADR-0003",
        "Status: Accepted",
        "harness/mcp-catalog.toml",
        "spec-state.v1",
        "dabs-sanity",
    ):
        assert term in adr_0003_text, f"ADR-0003 misses {term}"


def test_plugin_json_mit_metadata() -> None:
    plugin_data = cast(
        dict[str, object],
        json.loads((REPO_ROOT / "plugin" / "plugin.json").read_text(encoding="utf-8")),
    )
    assert plugin_data.get("license") == "MIT"
    assert plugin_data.get("repository") == "https://github.com/dominato-labs/kuara"
    assert plugin_data.get("homepage") == "https://github.com/dominato-labs/kuara"


def test_all_55_skills_declare_mit_license() -> None:
    skill_files = sorted((REPO_ROOT / "plugin" / "skills").glob("*/SKILL.md"))
    assert len(skill_files) == 55
    missing: list[str] = []
    for skill_path in skill_files:
        text = skill_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        if not lines or lines[0].strip() != "---":
            missing.append(skill_path.parent.name)
            continue
        try:
            end_idx = lines[1:].index("---") + 1
        except ValueError:
            missing.append(skill_path.parent.name)
            continue
        frontmatter = lines[1:end_idx]
        if not any(line.strip() == "license: MIT" for line in frontmatter):
            missing.append(skill_path.parent.name)
    assert missing == [], f"Skills missing `license: MIT` frontmatter: {missing}"


def test_adr_0004_documents_wave_p0_controls() -> None:
    adr_0004 = (
        REPO_ROOT / "docs" / "adr" / "0004-wave-p0-security-hardening-and-declarative-routing.md"
    )
    assert adr_0004.is_file(), f"missing {adr_0004.relative_to(REPO_ROOT)}"
    text = adr_0004.read_text(encoding="utf-8")
    for term in (
        "# ADR-0004",
        "- Date: 2026-12-29",
        "- Status: Accepted",
        "## Context",
        "## Decision",
        "## Consequences",
        "scripts/harness/guards.py",
        "scripts/harness/hook.py",
        "scripts/harness/cli.py",
        "scripts/harness/config.py",
        "harness/core.toml",
        "scripts/harness/doctor.py",
        "harness/baseline.json",
        "check_tamper.py --update",
    ):
        assert term in text, f"ADR-0004 misses {term}"


def test_adr_0005_documents_wave_p1a_controls() -> None:
    adr_0005 = (
        REPO_ROOT / "docs" / "adr" / "0005-wave-p1a-marketplace-thin-repo-and-single-source.md"
    )
    assert adr_0005.is_file(), f"missing {adr_0005.relative_to(REPO_ROOT)}"
    text = adr_0005.read_text(encoding="utf-8")
    for term in (
        "# ADR-0005",
        "- Date: 2026-12-29",
        "- Status: Accepted",
        "## Context",
        "## Decision",
        "## Consequences",
        ".claude-plugin/marketplace.json",
        ".claude-plugin/plugin.json",
        ".antigravity-plugin/plugin.json",
        "gemini-extension.json",
        "Thin-Repo",
        "--vendored",
        "kuara hook",
        ".harness/project/",
        "src/kuara/_build_backend.py",
        "src/kuara/cli.py",
        "scripts/harness/cli.py",
        "harness/baseline.json",
        "check_tamper.py --update",
    ):
        assert term in text, f"ADR-0005 misses {term}"


def test_adr_0006_documents_wave_p1b_controls() -> None:
    adr_0006 = REPO_ROOT / "docs" / "adr" / "0006-wave-p1b-arch-refactor-and-fleet.md"
    assert adr_0006.is_file(), f"missing {adr_0006.relative_to(REPO_ROOT)}"
    text = adr_0006.read_text(encoding="utf-8")
    for term in (
        "# ADR-0006",
        "- Date: 2026-12-30",
        "- Status: Accepted",
        "## Context",
        "## Decision",
        "## Consequences",
        "ARCH-02",
        "ARCH-05",
        "ARCH-06",
        "ARCH-07a",
        "ARCH-07b",
        "D1",
        "D2",
        "D3",
        "D4",
        "D5",
        "D6",
        "D7",
        "_shell_tokens.py",
        "_guards_paths.py",
        "_guards_shell.py",
        "_guards_secrets.py",
        "_guards_egress.py",
        "_guards_integrity.py",
        "_guards_workflow.py",
        "fleet.py",
        "_facade()",
        "lazy import",
        "packages/spec-board-mcp/dist/",
        "kuara fleet",
        "scripts/harness/cli.py",
        "src/kuara/cli.py",
        "harness/baseline.json",
        "check_tamper.py --update",
    ):
        assert term in text, f"ADR-0006 misses {term}"
