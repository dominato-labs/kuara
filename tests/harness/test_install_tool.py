"""Tests for the canonical multi-dialect installer wrapper (tools/install.py)."""

from __future__ import annotations

import ast
import json
import tomllib
from pathlib import Path

import check_tamper
import config
import install
import pytest

REPO_ROOT = config.REPO_ROOT


def _isolate_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


def test_install_antigravity_projects_profile_packs_and_skills(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_home(tmp_path, monkeypatch)

    target = tmp_path / "antigravity_repo"
    target.mkdir()

    code = install.main(
        [
            "--dialect",
            "antigravity",
            "--target",
            str(target),
            "--profile",
            "2",
            "--packs",
            "python,web-bff",
            "--skills",
            "verify-app",
        ]
    )

    assert code == 0
    assert (target / "AGENTS.md").is_file()
    assert (target / ".agents" / "hooks.json").is_file()
    assert (target / ".agents" / "rules" / "web-bff.md").is_file()
    assert (target / ".agents" / "skills" / "repo-map" / "SKILL.md").is_file()
    assert (target / ".agents" / "skills" / "verify-app" / "SKILL.md").is_file()
    assert (target / ".harness" / "config.toml").is_file()
    assert not (target / ".harness" / "core.toml").exists()
    assert not (target / ".harness" / "runtime").exists()
    assert (target / ".harness" / "project" / "product.md").is_file()
    assert (target / ".harness" / "baseline.json").is_file()
    assert (target / ".harness" / "catalog.toml").is_file()
    assert not (target / "scripts").exists()
    assert not (target / "harness").exists()
    assert check_tamper.verify(target) == []


def test_install_tool_has_no_legacy_exporter_imports() -> None:
    forbidden = {"export_claude", "claude_dialect", "_claude_templates"}
    source = (REPO_ROOT / "tools" / "install.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename="tools/install.py")
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    assert imported.isdisjoint(forbidden), f"Legacy exporter imports found: {imported & forbidden}"


def test_install_claude_projects_claude_layout_without_export_claude(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_home(tmp_path, monkeypatch)

    target = tmp_path / "claude_repo"
    target.mkdir()

    code = install.main(
        [
            "--agent",
            "claude",
            "--target",
            str(target),
            "--profile",
            "2",
            "--packs",
            "python,web-bff",
        ]
    )

    assert code == 0
    assert (target / "AGENTS.md").is_file()
    assert (target / "CLAUDE.md").read_text(encoding="utf-8").strip() == "@AGENTS.md"
    assert (target / ".claude" / "settings.json").is_file()
    assert (target / ".claude" / "rules" / "core" / "security.md").is_file()
    assert (target / ".claude" / "rules" / "packs" / "web-bff.md").is_file()
    assert (target / ".claude" / "rules" / "project" / "product.md").is_file()
    assert (target / ".claude" / "skills" / "repo-map" / "SKILL.md").is_file()
    assert (target / ".harness" / "config.toml").is_file()
    assert not (target / ".harness" / "core.toml").exists()
    assert not (target / ".harness" / "runtime").exists()
    assert (target / ".harness" / "project" / "product.md").is_file()
    assert (target / ".harness" / "baseline.json").is_file()
    assert not (target / ".agents").exists()
    assert not (target / "scripts").exists()
    assert not (target / "harness").exists()
    assert check_tamper.verify(target) == []


@pytest.mark.parametrize("agent_name", ["antigravity", "claude", "all", "auto"])
def test_install_tool_dotdir_parity_all_agents(
    agent_name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_home(tmp_path, monkeypatch)

    target = tmp_path / f"repo_{agent_name}"
    target.mkdir()

    # --dry-run must not create any files
    dry_code = install.main(
        [
            "--agent",
            agent_name,
            "--target",
            str(target),
            "--profile",
            "2",
            "--packs",
            "python",
            "--dry-run",
        ]
    )
    assert dry_code == 0
    assert list(target.iterdir()) == []

    # Full install propagating --profile, --packs, --skills, --exclude-skills
    code = install.main(
        [
            "--agent",
            agent_name,
            "--target",
            str(target),
            "--profile",
            "2",
            "--packs",
            "python,web-bff",
            "--skills",
            "verify-app",
            "--exclude-skills",
            "pr-impact-analysis",
        ]
    )
    assert code == 0

    dot_harness = target / ".harness"
    assert (dot_harness / "config.toml").is_file()
    assert not (dot_harness / "core.toml").exists()
    assert (dot_harness / "baseline.json").is_file()
    assert (dot_harness / "catalog.toml").is_file()
    assert not (dot_harness / "runtime").exists()
    assert (dot_harness / "project" / "product.md").is_file()
    assert (dot_harness / "packs" / "python" / "pack.toml").is_file()
    assert not (dot_harness / "packs" / "python" / "rules").exists()
    assert not (target / "scripts").exists()
    assert not (target / "harness").exists()
    assert not (target / "harness.toml").exists()
    assert (target / "docs" / "adr" / "0000-template.md").is_file()
    assert (target / "AGENTS.md").is_file()

    cfg = tomllib.loads((dot_harness / "config.toml").read_text(encoding="utf-8"))
    assert cfg["project"]["profile"] == 2
    assert cfg["packs"]["enabled"] == ["python", "web-bff"]
    assert cfg["skills"]["enabled"] == ["verify-app"]

    expect_claude = agent_name in ("claude", "all")
    expect_antigravity = agent_name in ("antigravity", "all", "auto")
    if expect_claude:
        assert (target / "CLAUDE.md").read_text(encoding="utf-8").strip() == "@AGENTS.md"
        assert (target / ".claude" / "settings.json").is_file()
        assert (target / ".claude" / "rules" / "core" / "security.md").is_file()
        assert (target / ".claude" / "rules" / "packs" / "python.md").is_file()
        assert (target / ".claude" / "rules" / "project" / "anti-patterns.md").is_file()
        assert (target / ".claude" / "skills" / "verify-app" / "SKILL.md").is_file()
        assert not (target / ".claude" / "skills" / "pr-impact-analysis").exists()
    else:
        assert not (target / ".claude").exists()

    if expect_antigravity:
        assert (target / ".agents" / "rules" / "python.md").is_file()
        assert (target / ".agents" / "skills" / "verify-app" / "SKILL.md").is_file()
        assert not (target / ".agents" / "skills" / "pr-impact-analysis").exists()
        assert (target / ".agents" / "hooks.json").is_file()
        assert not (target / ".github" / "workflows" / "harness-verify.yml").exists()
    else:
        assert not (target / ".agents").exists()

    # Tamper verification passes in Thin-Repo mode
    assert check_tamper.verify(target) == []

    # --sync-config + --force updates config.toml and preserves tamper pass
    sync_code = install.main(
        [
            "--agent",
            agent_name,
            "--target",
            str(target),
            "--profile",
            "3",
            "--packs",
            "python",
            "--sync-config",
            "--force",
        ]
    )
    assert sync_code == 0
    cfg_updated = tomllib.loads((dot_harness / "config.toml").read_text(encoding="utf-8"))
    assert cfg_updated["project"]["profile"] == 3
    assert cfg_updated["packs"]["enabled"] == ["python"]


@pytest.mark.parametrize("flag_name", ["--agent", "--dialect"])
@pytest.mark.parametrize("agent_name", ["antigravity", "claude", "all", "auto"])
def test_install_tool_catalog_and_recommend_json_flags(
    flag_name: str,
    agent_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _isolate_home(tmp_path, monkeypatch)

    cat_code = install.main([flag_name, agent_name, "--catalog", "--json"])
    assert cat_code == 0
    cat_out = json.loads(capsys.readouterr().out)
    assert "profiles" in cat_out and "packs" in cat_out and "skills" in cat_out

    probe_dir = tmp_path / f"probe_{flag_name.strip('-')}_{agent_name}"
    probe_dir.mkdir()
    (probe_dir / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    rec_code = install.main(
        [flag_name, agent_name, "--recommend", "--target", str(probe_dir), "--json"]
    )
    assert rec_code == 0
    rec_out = json.loads(capsys.readouterr().out)
    assert "profile" in rec_out and "packs" in rec_out


def test_install_accepts_dialect_alias_and_rejects_conflicting_agent_and_dialect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolate_home(tmp_path, monkeypatch)

    target = tmp_path / "conflict_target"
    target.mkdir()

    assert (
        install.main(["--agent", "claude", "--dialect", "antigravity", "--target", str(target)])
        == 1
    )
    assert list(target.iterdir()) == []
    assert "conflict" in capsys.readouterr().err.lower()

    assert install.main(["--agent", "claude", "--dialect", "claude", "--target", str(target)]) == 0
    assert (target / ".claude" / "settings.json").is_file()
    assert not (target / ".agents").exists()

    legacy_all = tmp_path / "legacy_all"
    legacy_all.mkdir()
    assert install.main(["--dialect", "all", "--target", str(legacy_all)]) == 0
    assert (legacy_all / ".agents" / "hooks.json").is_file()
    assert (legacy_all / ".claude" / "settings.json").is_file()


def test_install_rejects_invalid_dialect_or_unsafe_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolate_home(tmp_path, monkeypatch)
    target = tmp_path / "valid_target"
    target.mkdir()
    missing = tmp_path / "missing_target"
    gemini_dir = tmp_path / "home" / ".gemini"
    gemini_dir.mkdir(parents=True)
    claude_dir = tmp_path / "home" / ".claude"
    claude_dir.mkdir(parents=True)
    custom_claude_cfg = tmp_path / "custom_claude_cfg"
    custom_claude_cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom_claude_cfg))

    assert install.main(["--dialect", "unknown", "--target", str(target)]) == 1
    assert install.main(["--agent", "unknown", "--target", str(target)]) == 1
    assert install.main(["--agent", "antigravity", "--target", str(missing)]) == 1
    assert install.main(["--agent", "antigravity", "--target", str(REPO_ROOT)]) == 1
    assert install.main(["--agent", "antigravity", "--target", str(gemini_dir)]) == 1
    assert install.main(["--agent", "claude", "--target", str(claude_dir)]) == 1
    assert install.main(["--agent", "claude", "--target", str(custom_claude_cfg)]) == 1

    captured = capsys.readouterr()
    assert captured.out or captured.err


def test_install_rejects_retired_openbot_dialect(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "retired_openbot_target"
    target.mkdir()

    code = install.main(["--dialect", "openbot", "--target", str(target)])

    assert code != 0
    assert list(target.iterdir()) == []
    assert "unsupported dialect" in capsys.readouterr().err


def test_install_codex_and_guard_custom_codex_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _isolate_home(tmp_path, monkeypatch)
    target = tmp_path / "project"
    target.mkdir()
    monkeypatch.setenv("CODEX_HOME", "  ")
    assert install.main(["--agent", "codex", "--target", str(target)]) == 0
    assert (target / ".codex" / "hooks.json").is_file()

    actual_home = tmp_path / "actual-codex"
    actual_home.mkdir()
    link = tmp_path / "home" / "codex-link"
    link.symlink_to(actual_home, target_is_directory=True)
    monkeypatch.setenv("CODEX_HOME", "~/codex-link")

    assert install.main(["--agent", "codex", "--target", str(actual_home)]) == 1
    assert "global OpenAI Codex" in capsys.readouterr().err
    assert list(actual_home.iterdir()) == []
