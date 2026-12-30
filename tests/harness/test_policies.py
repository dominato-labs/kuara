"""Tests for Layer 2 policies ([policies.research], [policies.release]) and legacy aliases."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import cast

import catalog
import check_structure
import config
import init
import pytest
import verify
from config_fixtures import write_core

REPO_ROOT = config.REPO_ROOT


def _make_repo(tmp_path: Path, name: str = "policy-demo") -> Path:
    target = tmp_path / name
    target.mkdir(parents=True, exist_ok=True)
    (target / ".git").mkdir()
    return target


def _make_state_dir(tmp_path: Path) -> Path:
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(state_dir, 0o700)
    return state_dir


def test_policies_config_schema_validation_and_defaults(tmp_path: Path) -> None:
    write_core(tmp_path)
    cfg_path = tmp_path / "harness.toml"
    cfg_path.write_text('[project]\nname = "demo"\n', encoding="utf-8")

    default_cfg = config.load(cfg_path)
    assert default_cfg.policies == config.PoliciesConfig(research=False, release=False)

    pol_dir = tmp_path / "harness" / "policies" / "research"
    pol_dir.mkdir(parents=True)
    (pol_dir / "policy.toml").write_text(
        '[policy]\nname = "research"\ndescription = "Research policy."\n',
        encoding="utf-8",
    )
    cfg_path.write_text(
        '[project]\nname = "demo"\n\n'
        "[policies.research]\nenabled = true\n\n"
        "[policies.release]\nenabled = false\n",
        encoding="utf-8",
    )
    parsed_cfg = config.load(cfg_path)
    assert parsed_cfg.policies == config.PoliciesConfig(research=True, release=False)


@pytest.mark.parametrize(
    ("toml_snippet", "expected_error"),
    [
        ("[policies.unknown]\nenabled = true\n", "unknown key"),
        ("[policies.research]\nextra = 1\n", "unknown key"),
        ('[policies.research]\nenabled = "yes"\n', "boolean"),
        ("[policies.release]\nenabled = 1\n", "boolean"),
    ],
)
def test_policies_config_rejects_invalid_keys_and_non_bool(
    tmp_path: Path, toml_snippet: str, expected_error: str
) -> None:
    write_core(tmp_path)
    cfg_path = tmp_path / "harness.toml"
    cfg_path.write_text(f'[project]\nname = "demo"\n\n{toml_snippet}', encoding="utf-8")

    with pytest.raises(config.ConfigError, match=expected_error):
        config.load(cfg_path)


def test_research_policy_disabled_adds_zero_always_on_bytes(tmp_path: Path) -> None:
    target_ag = _make_repo(tmp_path, "ag-no-research")
    assert init.main(["--target", str(target_ag)], source=REPO_ROOT, cwd=target_ag) == 0

    assert not (target_ag / ".agents" / "rules" / "research-policy.md").exists()
    assert not (target_ag / ".harness" / "policies" / "research").exists()
    assert not (target_ag / "docs" / "links.txt").exists()
    hooks_doc = json.loads((target_ag / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    assert "policy-research" not in hooks_doc
    assert "pack-research-guard" not in hooks_doc
    assert check_structure.check_all(target_ag) == []

    target_cl = _make_repo(tmp_path, "cl-no-research")
    assert (
        init.main(
            ["--target", str(target_cl), "--agent", "claude"],
            source=REPO_ROOT,
            cwd=target_cl,
        )
        == 0
    )
    assert not (target_cl / ".claude" / "rules" / "policies" / "research-policy.md").exists()
    assert not (target_cl / ".harness" / "policies" / "research").exists()
    assert check_structure.check_all(target_cl) == []


@pytest.mark.parametrize("activation", ["section", "legacy_alias"])
def test_research_policy_enabled_by_section_or_legacy_alias(
    tmp_path: Path, activation: str, capsys: pytest.CaptureFixture[str]
) -> None:
    import importlib.util
    import sys

    state_dir = _make_state_dir(tmp_path)
    assert state_dir.is_dir()

    target = _make_repo(tmp_path, f"res-{activation}")
    if activation == "section":
        (target / ".harness").mkdir(parents=True)
        (target / ".harness" / "config.toml").write_text(
            '[project]\nname = "demo"\nproviders = ["antigravity", "claude"]\n\n'
            "[policies.research]\nenabled = true\n",
            encoding="utf-8",
        )
        rc = init.main(["--target", str(target), "--agent", "all"], source=REPO_ROOT, cwd=target)
    else:
        rc = init.main(
            ["--target", str(target), "--agent", "all", "--packs", "research-guard"],
            source=REPO_ROOT,
            cwd=target,
        )
    assert rc == 0

    policy_toml = target / ".harness" / "policies" / "research" / "policy.toml"
    guard_script = target / ".harness" / "policies" / "research" / "scripts" / "research_guard.py"
    ag_rule = target / ".agents" / "rules" / "research-policy.md"
    cl_rule = target / ".claude" / "rules" / "policies" / "research-policy.md"
    links_file = target / "docs" / "links.txt"

    assert policy_toml.is_file()
    assert guard_script.is_file()
    assert ag_rule.is_file()
    assert cl_rule.is_file()
    assert links_file.is_file()

    cfg_text = (target / ".harness" / "config.toml").read_text(encoding="utf-8")
    assert "research-guard" not in cfg_text

    hooks_doc = json.loads((target / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    ag_cmd = hooks_doc["policy-research"]["PreToolUse"][0]["hooks"][0]["command"]
    assert ag_cmd == "python ../.harness/policies/research/scripts/research_guard.py"
    assert '"' not in ag_cmd

    cl_settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    pre_groups = cast(list[dict[str, object]], cl_settings["hooks"]["PreToolUse"])
    cl_cmds = [
        str(h["command"]) for g in pre_groups for h in cast(list[dict[str, object]], g["hooks"])
    ]
    assert (
        'python "${CLAUDE_PROJECT_DIR}/.harness/policies/research/scripts/research_guard.py" '
        "--agent claude"
    ) in cl_cmds

    assert check_structure.check_all(target) == []

    # Execute projected research_guard.py against synthetic payloads.
    links_file.write_text("https://docs.example.dev/\n", encoding="utf-8")
    spec = importlib.util.spec_from_file_location(f"rg_{activation}", guard_script)
    assert spec is not None and spec.loader is not None
    rg_mod = importlib.util.module_from_spec(spec)
    sys.modules[f"rg_{activation}"] = rg_mod
    spec.loader.exec_module(rg_mod)

    capsys.readouterr()
    search_payload = json.dumps(
        {
            "toolCall": {"name": "search_web", "args": {"query": "test"}},
            "conversationId": "c1",
            "workspacePaths": [str(target)],
        }
    )
    assert rg_mod.main([], target, stdin=search_payload) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "deny"

    allowed_payload = json.dumps(
        {
            "toolCall": {"name": "read_url_content", "args": {"Url": "https://docs.example.dev/a"}},
            "conversationId": "c1",
            "workspacePaths": [str(target)],
        }
    )
    assert rg_mod.main([], target, stdin=allowed_payload) == 0
    assert capsys.readouterr().out == ""

    denied_payload = json.dumps(
        {
            "toolCall": {"name": "read_url_content", "args": {"Url": "https://evil.example.net/"}},
            "conversationId": "c1",
            "workspacePaths": [str(target)],
        }
    )
    assert rg_mod.main([], target, stdin=denied_payload) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "deny"

    write_links_payload = json.dumps(
        {
            "toolCall": {"name": "write_to_file", "args": {"TargetFile": str(links_file)}},
            "conversationId": "c1",
            "workspacePaths": [str(target)],
        }
    )
    assert rg_mod.main([], target, stdin=write_links_payload) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "ask"


@pytest.mark.parametrize("activation", ["section", "legacy_alias"])
def test_release_policy_enabled_by_section_or_legacy_alias(tmp_path: Path, activation: str) -> None:
    target = _make_repo(tmp_path, f"rel-{activation}")
    if activation == "section":
        (target / ".harness").mkdir(parents=True)
        (target / ".harness" / "config.toml").write_text(
            '[project]\nname = "demo"\n\n[policies.release]\nenabled = true\n',
            encoding="utf-8",
        )
        assert init.main(["--target", str(target)], source=REPO_ROOT, cwd=target) == 0
    else:
        assert (
            init.main(
                ["--target", str(target), "--packs", "release-craft"], source=REPO_ROOT, cwd=target
            )
            == 0
        )

    cfg = config.load(target / ".harness" / "config.toml", harness_root=REPO_ROOT)
    assert cfg.policies.release is True
    assert cfg.packs == ()
    gate_names = [gate.name for gate in cfg.gates]
    assert "changelog-sanity" in gate_names
    assert "version-bump" in gate_names

    assert (target / ".harness" / "policies" / "release" / "policy.toml").is_file()
    assert (
        target / ".harness" / "policies" / "release" / "scripts" / "check_changelog.py"
    ).is_file()
    assert (target / ".agents" / "rules" / "release-craft.md").is_file()
    assert (target / ".agents" / "skills" / "conventional-commits-pr" / "SKILL.md").is_file()
    assert (target / ".agents" / "skills" / "changelog-patch-notes" / "SKILL.md").is_file()
    assert check_structure.check_all(target) == []


def test_verify_and_catalog_and_structure_integrate_policies(tmp_path: Path) -> None:
    resolved = verify.resolve_command(
        ["python", "harness/policies/release/scripts/check_changelog.py", "--check-version-sync"],
        repo_root=tmp_path,
        harness_root=REPO_ROOT,
    )
    assert (
        Path(resolved[1]).resolve()
        == (
            REPO_ROOT / "harness" / "policies" / "release" / "scripts" / "check_changelog.py"
        ).resolve()
    )

    resolved_dot = verify.resolve_command(
        ["python", ".harness/policies/research/scripts/research_guard.py"],
        repo_root=tmp_path,
        harness_root=REPO_ROOT,
    )
    assert (
        Path(resolved_dot[1]).resolve()
        == (
            REPO_ROOT / "harness" / "policies" / "research" / "scripts" / "research_guard.py"
        ).resolve()
    )

    # catalog.py never auto-recommends policies even when docs/links.txt + CHANGELOG.md exist.
    target = _make_repo(tmp_path, "signals-only")
    (target / "docs").mkdir()
    (target / "docs" / "links.txt").write_text("https://example.dev/\n", encoding="utf-8")
    (target / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    rec = catalog.inspect_target(REPO_ROOT, target)
    assert "research-guard" not in rec.packs
    assert "release-craft" not in rec.packs
    assert "research" not in rec.packs
    assert "release" not in rec.packs

    assert check_structure.check_packs(REPO_ROOT) == []
    assert check_structure.check_leaks(REPO_ROOT) == []
