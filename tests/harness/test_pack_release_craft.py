"""Testes unitarios para o pack release-craft e o gate check_changelog.py."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import config
import pytest

REPO_ROOT = config.REPO_ROOT
SCRIPT_PATH = REPO_ROOT / "harness" / "policies" / "release" / "scripts" / "check_changelog.py"


def _load_changelog_module() -> ModuleType:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("check_changelog", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_changelog"] = module
    spec.loader.exec_module(module)
    return module


def test_release_craft_pack_and_skills_load_cleanly() -> None:
    pack = config.load_policy(REPO_ROOT, "release")
    assert pack.name == "release"
    assert pack.rules == ("rules/release-craft.md",)
    assert pack.skills == ("conventional-commits-pr", "changelog-patch-notes")
    assert len(pack.gates) == 2
    sanity, bump = pack.gates
    assert sanity.name == "changelog-sanity"
    assert sanity.group == "stack"
    assert sanity.fast is True
    assert sanity.requires_glob == "CHANGELOG.md"
    assert sanity.command == (
        "python",
        "harness/policies/release/scripts/check_changelog.py",
        "--check-version-sync",
    )
    assert bump.name == "version-bump"
    assert bump.group == "stack"
    assert bump.fast is False
    assert bump.requires_glob == "CHANGELOG.md"
    assert bump.command == (
        "python",
        "harness/policies/release/scripts/check_changelog.py",
        "--check-version-sync",
        "--require-bump",
    )

    alias_pack = config.load_pack(REPO_ROOT, "release-craft")
    assert alias_pack == pack


def test_check_changelog_covers_packs_contrib_and_policies_prefixes(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    for prefix in ("harness/packs/", "harness/packs-contrib/", "harness/policies/"):
        assert prefix in mod._MINOR_ADDED_PREFIXES
        assert prefix in mod._PRODUCT_SURFACE_PREFIXES

    _write_versioned_repo(tmp_path, "0.4.0")
    for added in (
        "harness/packs-contrib/databricks/pack.toml",
        "harness/policies/release/policy.toml",
    ):
        runner = _fake_git(
            diff_files=added,
            added_files=added,
            base_changelog="## [0.4.0] - 2026-12-15\n\n### Added\n\n- Init.\n",
        )
        code, msg = mod.check_repo(
            tmp_path, check_version_sync=True, require_bump=True, git_runner=runner
        )
        assert code == 1
        assert "MINOR" in msg


def test_check_changelog_passes_when_changelog_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_changelog_module()
    code = mod.main(["--repo-root", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert "SKIPPED" in captured.out or "PASSED" in captured.out


def test_check_changelog_accepts_valid_english_and_ptbr_changelogs(tmp_path: Path) -> None:
    mod = _load_changelog_module()

    en_root = tmp_path / "en"
    en_root.mkdir()
    (en_root / "CHANGELOG.md").write_text(
        "# Changelog\n\n"
        "## [Unreleased]\n\n"
        "### Added\n\n"
        "- Support new `--dry-run` summary.\n\n"
        "## [1.2.0] - 2026-12-15\n\n"
        "### Changed\n\n"
        "- Tighten schema checks.\n\n"
        "### Security\n\n"
        "- Reject symlinks on export.\n",
        encoding="utf-8",
    )
    assert mod.main(["--repo-root", str(en_root)]) == 0

    pt_root = tmp_path / "pt"
    pt_root.mkdir()
    (pt_root / "CHANGELOG.md").write_text(
        "# Changelog\n\n"
        "## [0.6.2] - 2026-12-15\n\n"
        "### Adicionado\n\n"
        "- Novo pack `release-craft`.\n\n"
        "### Corrigido\n\n"
        "- Ajuste no parser UTF-8.\n\n"
        "### Segurança\n\n"
        "- Bloqueio de caminho fora da raiz.\n",
        encoding="utf-8",
    )
    assert mod.main(["--repo-root", str(pt_root)]) == 0


@pytest.mark.parametrize(
    ("content", "expected_msg"),
    [
        ("## [1.0.0] - 2026-12-15\n\n### Added\n\n- Item.\n", "# Changelog"),
        (
            "# Changelog\n\n## [1.0.0] - 2026-12-15\n\n### Added\n\n- One.\n\n"
            "## [1.0.0] - 2026-12-14\n\n### Fixed\n\n- Two.\n",
            "duplicate",
        ),
        (
            "# Changelog\n\n## [1.0.0] - 2026-12-15\n\n"
            "## [0.9.0] - 2026-12-01\n\n### Added\n\n- Ok.\n",
            "empty",
        ),
        (
            "# Changelog\n\n## [1.0.0] - 2026-12-15\n\n### Aleatorio\n\n- Item.\n",
            "subsection",
        ),
        (
            "# Changelog\n\n## [1.0] - 2026-12-15\n\n### Added\n\n- Item.\n",
            "version",
        ),
        (
            "# Changelog\n\n## [1.0.0] - 15/12/2026\n\n### Added\n\n- Item.\n",
            "date",
        ),
    ],
)
def test_check_changelog_rejects_invalid_changelogs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str, expected_msg: str
) -> None:
    mod = _load_changelog_module()
    (tmp_path / "CHANGELOG.md").write_text(content, encoding="utf-8")
    code = mod.main(["--repo-root", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 1
    assert expected_msg.lower() in (captured.out + captured.err).lower()


def test_check_changelog_rejects_symlinked_changelog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_changelog_module()
    repo = tmp_path / "repo"
    repo.mkdir()
    link = repo / "CHANGELOG.md"
    link.write_text("# Changelog\n\n## [1.0.0] - 2026-12-15\n\n### Added\n\n- X.\n")

    def fake_is_symlink(self: Path) -> bool:
        return self == link

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    code = mod.main(["--repo-root", str(repo)])
    captured = capsys.readouterr()
    assert code == 1
    assert "symlink" in (captured.out + captured.err).lower()


def _write_versioned_repo(
    root: Path, version: str, *, changelog_version: str | None = None
) -> None:
    cl_ver = changelog_version or version
    (root / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [Unreleased]\n\n### Added\n\n- Pending item.\n\n"
        f"## [{cl_ver}] - 2026-12-15\n\n### Adicionado\n\n- Release `{cl_ver}`.\n",
        encoding="utf-8",
    )
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "demo"\nversion = "{version}"\n', encoding="utf-8"
    )
    (root / "package.json").write_text(
        f'{{\n  "name": "demo",\n  "version": "{version}"\n}}\n', encoding="utf-8"
    )
    (root / "plugin").mkdir(parents=True, exist_ok=True)
    (root / "plugin" / "plugin.json").write_text(
        f'{{\n  "name": "demo",\n  "version": "{version}"\n}}\n', encoding="utf-8"
    )
    (root / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (root / ".claude-plugin" / "plugin.json").write_text(
        f'{{\n  "name": "demo",\n  "version": "{version}"\n}}\n', encoding="utf-8"
    )
    (root / "scripts" / "harness").mkdir(parents=True, exist_ok=True)
    (root / "scripts" / "harness" / "doctor.py").write_text(
        f'KIT_VERSION = "{version}"\n', encoding="utf-8"
    )
    (root / "README.md").write_text(
        f"# demo\n\nHarness versão **{version}** ([CHANGELOG](CHANGELOG.md)).\n",
        encoding="utf-8",
    )


def _fake_git(
    *,
    base_ref: str = "origin/main",
    base_sha: str = "aaa111",
    head_sha: str = "bbb222",
    commits: str = "",
    diff_files: str = "",
    added_files: str = "",
    unstaged_files: str = "",
    staged_files: str = "",
    base_changelog: str = "",
    base_pyproject: str = "",
    base_doctor: str = "",
    is_git_repo: bool = True,
) -> Callable[[list[str], Path], subprocess.CompletedProcess[str]]:
    def _runner(args: list[str], repo_root: Path) -> subprocess.CompletedProcess[str]:
        def _res(rc: int = 0, out: str = "") -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                args=["git", *args], returncode=rc, stdout=out, stderr=""
            )

        if not is_git_repo:
            return _res(128, "")
        if args == ["rev-parse", "--verify", base_ref]:
            return _res(0, f"{base_sha}\n")
        if args[:2] == ["rev-parse", "--verify"]:
            return _res(1, "")
        if args == ["rev-parse", "HEAD"]:
            return _res(0, f"{head_sha}\n")
        if args == ["merge-base", base_ref, "HEAD"]:
            return _res(0, f"{base_sha}\n")
        if args == ["log", "--format=%s%n%b", f"{base_sha}..HEAD"]:
            return _res(0, commits)
        if args == ["diff", "--name-only", f"{base_sha}...HEAD"]:
            return _res(0, diff_files)
        if args == ["diff", "--name-only", "--diff-filter=A", f"{base_sha}...HEAD"]:
            return _res(0, added_files)
        if args == ["diff", "--name-only", "HEAD"]:
            return _res(0, unstaged_files)
        if args == ["diff", "--name-only", "--cached"]:
            return _res(0, staged_files)
        if args == ["show", f"{base_sha}:CHANGELOG.md"]:
            return _res(0 if base_changelog else 128, base_changelog)
        if args == ["show", f"{base_sha}:pyproject.toml"]:
            return _res(0 if base_pyproject else 128, base_pyproject)
        if args == ["show", f"{base_sha}:scripts/harness/doctor.py"]:
            return _res(0 if base_doctor else 128, base_doctor)
        if args[:1] == ["show"]:
            return _res(128, "")
        return _res(1, "")

    return _runner


def test_check_changelog_rejects_oversized_and_root_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_changelog_module()
    oversized = tmp_path / "big"
    oversized.mkdir()
    (oversized / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [1.0.0] - 2026-12-15\n\n### Added\n\n- " + ("x" * 1_048_600),
        encoding="utf-8",
    )
    code = mod.main(["--repo-root", str(oversized)])
    captured = capsys.readouterr()
    assert code == 1
    assert "too large" in (captured.out + captured.err).lower()

    escaped = tmp_path / "esc"
    outside = tmp_path / "outside"
    escaped.mkdir()
    outside.mkdir()
    target = escaped / "CHANGELOG.md"
    outside_file = outside / "CHANGELOG.md"
    target.write_text("# Changelog\n", encoding="utf-8")
    outside_file.write_text("# Changelog\n", encoding="utf-8")

    orig_resolve = Path.resolve

    def fake_resolve(self: Path, strict: bool = False) -> Path:
        if self == target:
            return outside_file
        return orig_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", fake_resolve)
    code, msg = mod.check_repo(escaped)
    assert code == 1
    assert "escapes repository root" in msg


def test_check_version_sync_passes_when_all_manifests_match(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    _write_versioned_repo(tmp_path, "0.7.0")
    code, msg = mod.check_repo(tmp_path, check_version_sync=True)
    assert code == 0, msg
    assert "PASSED" in msg


def test_check_changelog_ignores_retired_claude_templates_file(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    _write_versioned_repo(tmp_path, "0.27.0")
    (tmp_path / "tools").mkdir(parents=True, exist_ok=True)
    (tmp_path / "tools" / "_claude_templates.py").write_text(
        'ROOT_PLUGIN_JSON = \'{\\n  "version": "0.1.0"\\n}\'\n'
        'PLUGIN_MANIFEST_JSON = \'{\\n  "version": "0.1.0"\\n}\'\n',
        encoding="utf-8",
    )
    code, msg = mod.check_repo(tmp_path, check_version_sync=True)
    assert (code, msg) == (0, "CHANGELOG SANITY PASSED")


def test_release_version_sync_includes_nested_codex_manifest(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    _write_versioned_repo(tmp_path, "0.18.1")
    manifest = tmp_path / "plugin" / ".codex-plugin" / "plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"version": "0.18.0"}')
    code, message = mod.check_repo(tmp_path, check_version_sync=True)
    assert code == 1
    assert "plugin/.codex-plugin/plugin.json" in message


def test_check_version_sync_rejects_mismatch_and_unreleased_only(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    _write_versioned_repo(tmp_path, "0.7.0", changelog_version="0.6.2")
    code, msg = mod.check_repo(tmp_path, check_version_sync=True)
    assert code == 1
    assert "pyproject.toml" in msg
    assert "0.6.2" in msg
    assert "0.7.0" in msg

    unrel = tmp_path / "unrel"
    unrel.mkdir()
    (unrel / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- Pending.\n", encoding="utf-8"
    )
    (unrel / "pyproject.toml").write_text('[project]\nversion = "0.7.0"\n', encoding="utf-8")
    code2, msg2 = mod.check_repo(unrel, check_version_sync=True)
    assert code2 == 1
    assert "unreleased" in msg2.lower() or "no released semver" in msg2.lower()


def test_require_bump_passes_outside_git_or_clean_base_head(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    _write_versioned_repo(tmp_path, "0.6.2")

    code_non_git, msg_non_git = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(is_git_repo=False),
    )
    assert code_non_git == 0, msg_non_git

    code_same, msg_same = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(base_sha="aaa111", head_sha="aaa111"),
    )
    assert code_same == 0, msg_same


def test_require_bump_allows_pure_docs_or_chore_without_bump(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    _write_versioned_repo(tmp_path, "0.6.2")
    code, msg = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(
            commits="docs: clarify guide\ntest(harness): add unit test\n",
            diff_files="README.md\ntests/harness/test_x.py\n",
            base_changelog="# Changelog\n\n## [0.6.2] - 2026-12-15\n\n### Fixed\n\n- Prev.\n",
            base_pyproject='[project]\nversion = "0.6.2"\n',
        ),
    )
    assert code == 0, msg


def test_require_bump_enforces_minor_for_feat_or_new_capability(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    base_cl = "# Changelog\n\n## [0.6.2] - 2026-12-15\n\n### Fixed\n\n- Prev.\n"
    base_py = '[project]\nversion = "0.6.2"\n'

    # Sem bump algum -> falha exigindo minor
    _write_versioned_repo(tmp_path, "0.6.2")
    code_same, msg_same = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(
            commits="feat(packs): add release-craft\n",
            diff_files="harness/packs/release-craft/pack.toml\n",
            added_files="harness/packs/release-craft/pack.toml\n",
            base_changelog=base_cl,
            base_pyproject=base_py,
        ),
    )
    assert code_same == 1
    assert "minor" in msg_same.lower()

    # Apenas patch (0.6.3) em feat -> falha exigindo minor
    _write_versioned_repo(tmp_path, "0.6.3")
    code_patch, msg_patch = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(
            commits="feat: new feature\n",
            diff_files="plugin/skills/new-skill/SKILL.md\n",
            added_files="plugin/skills/new-skill/SKILL.md\n",
            base_changelog=base_cl,
            base_pyproject=base_py,
        ),
    )
    assert code_patch == 1
    assert "minor" in msg_patch.lower()

    # Adição de skill mesmo com commit chore -> exige minor e passa com 0.7.0
    _write_versioned_repo(tmp_path, "0.7.0")
    code_ok, msg_ok = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(
            commits="chore: register new skill\n",
            diff_files="plugin/skills/new-skill/SKILL.md\nCHANGELOG.md\n",
            added_files="plugin/skills/new-skill/SKILL.md\n",
            base_changelog=base_cl,
            base_pyproject=base_py,
        ),
    )
    assert code_ok == 0, msg_ok


def test_require_bump_enforces_patch_for_product_fix_or_changelog_edit(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    base_cl = "# Changelog\n\n## [0.6.2] - 2026-12-15\n\n### Fixed\n\n- Prev.\n"
    base_py = '[project]\nversion = "0.6.2"\n'

    # fix em produto sem bump -> falha
    _write_versioned_repo(tmp_path, "0.6.2")
    code_fail, msg_fail = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(
            commits="fix(guards): handle edge case\n",
            diff_files="scripts/harness/guards.py\n",
            base_changelog=base_cl,
            base_pyproject=base_py,
        ),
    )
    assert code_fail == 1
    assert "patch" in msg_fail.lower() or "bump" in msg_fail.lower()

    # CHANGELOG.md editado no working tree sem bump -> falha
    code_cl, msg_cl = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(
            commits="chore: update notes\n",
            unstaged_files="CHANGELOG.md\n",
            base_changelog=base_cl,
            base_pyproject=base_py,
        ),
    )
    assert code_cl == 1
    assert "0.6.2" in msg_cl

    # fix em produto com patch 0.6.3 -> passa
    _write_versioned_repo(tmp_path, "0.6.3")
    code_ok, msg_ok = mod.check_repo(
        tmp_path,
        check_version_sync=True,
        require_bump=True,
        git_runner=_fake_git(
            commits="fix(guards): handle edge case\n",
            diff_files="scripts/harness/guards.py\nCHANGELOG.md\n",
            base_changelog=base_cl,
            base_pyproject=base_py,
        ),
    )
    assert code_ok == 0, msg_ok


def test_version_sync_covers_native_manifests_marketplace_and_package_init(
    tmp_path: Path,
) -> None:
    mod = _load_changelog_module()
    _write_versioned_repo(tmp_path, "0.2.0")
    (tmp_path / ".antigravity-plugin").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".antigravity-plugin" / "plugin.json").write_text(
        '{\n  "name": "kuara",\n  "version": "0.2.0"\n}\n',
        encoding="utf-8",
    )
    (tmp_path / "gemini-extension.json").write_text(
        '{\n  "name": "kuara",\n  "version": "0.2.0"\n}\n',
        encoding="utf-8",
    )
    (tmp_path / ".claude-plugin" / "marketplace.json").write_text(
        '{\n  "name": "kuara",\n  "metadata": {"version": "0.2.0"},\n'
        '  "plugins": [{"name": "kuara", "version": "0.2.0"}]\n}\n',
        encoding="utf-8",
    )
    (tmp_path / "src" / "kuara").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src" / "kuara" / "__init__.py").write_text(
        '"""Package."""\n\n__version__ = "0.2.0"\n',
        encoding="utf-8",
    )

    versions, errors = mod._collect_manifest_versions(tmp_path.resolve())
    assert errors == []
    assert versions["gemini-extension.json"] == "0.2.0"
    assert versions[".claude-plugin/plugin.json"] == "0.2.0"
    assert versions[".antigravity-plugin/plugin.json"] == "0.2.0"
    assert versions["src/kuara/__init__.py"] == "0.2.0"
    assert versions[".claude-plugin/marketplace.json:metadata.version"] == "0.2.0"
    assert versions[".claude-plugin/marketplace.json:plugins[0].version"] == "0.2.0"
    assert mod.check_repo(tmp_path, check_version_sync=True) == (0, "CHANGELOG SANITY PASSED")
    versions, errors = mod._collect_manifest_versions(tmp_path.resolve())
    assert errors == []
    assert "scripts/harness/doctor.py" not in versions

    # Drift in gemini-extension.json, src/kuara/__init__.py, and marketplace.json fails sync
    (tmp_path / "gemini-extension.json").write_text(
        '{"name": "kuara", "version": "0.1.0"}\n', encoding="utf-8"
    )
    code_gem, msg_gem = mod.check_repo(tmp_path, check_version_sync=True)
    assert code_gem == 1
    assert "gemini-extension.json" in msg_gem
    (tmp_path / "gemini-extension.json").write_text(
        '{"name": "kuara", "version": "0.2.0"}\n', encoding="utf-8"
    )

    (tmp_path / "src" / "kuara" / "__init__.py").write_text(
        '__version__ = "0.1.0"\n', encoding="utf-8"
    )
    code_init, msg_init = mod.check_repo(tmp_path, check_version_sync=True)
    assert code_init == 1
    assert "src/kuara/__init__.py" in msg_init
    (tmp_path / "src" / "kuara" / "__init__.py").write_text(
        '__version__ = "0.2.0"\n', encoding="utf-8"
    )

    (tmp_path / ".claude-plugin" / "marketplace.json").write_text(
        '{"name": "kuara", "metadata": {"version": "0.2.0"}, '
        '"plugins": [{"name": "kuara", "version": "0.1.0"}]}\n',
        encoding="utf-8",
    )
    code_mp, msg_mp = mod.check_repo(tmp_path, check_version_sync=True)
    assert code_mp == 1
    assert ".claude-plugin/marketplace.json" in msg_mp

    # _extract_version_from_blob and _read_base_version coverage
    assert (
        mod._extract_version_from_blob("gemini-extension.json", '{"version": "0.2.0"}') == "0.2.0"
    )
    assert (
        mod._extract_version_from_blob(".antigravity-plugin/plugin.json", '{"version": "0.2.0"}')
        == "0.2.0"
    )
    assert (
        mod._extract_version_from_blob(".claude-plugin/plugin.json", '{"version": "0.2.0"}')
        == "0.2.0"
    )
    assert (
        mod._extract_version_from_blob(
            ".claude-plugin/marketplace.json",
            '{"metadata": {"version": "0.2.0"}, "plugins": [{"version": "0.2.0"}]}',
        )
        == "0.2.0"
    )
    assert mod._extract_version_from_blob("src/kuara/__init__.py", '__version__ = "0.2.0"\n') == (
        "0.2.0"
    )

    def _only_blob(target_rel: str, content: str):
        def _runner(args: list[str], repo_root: Path) -> subprocess.CompletedProcess[str]:
            if args == ["show", f"aaa111:{target_rel}"]:
                return subprocess.CompletedProcess(
                    args=["git", *args], returncode=0, stdout=content, stderr=""
                )
            return subprocess.CompletedProcess(
                args=["git", *args], returncode=128, stdout="", stderr=""
            )

        return _runner

    assert (
        mod._read_base_version(
            "aaa111",
            tmp_path.resolve(),
            _only_blob("gemini-extension.json", '{"version": "0.2.0"}'),
        )
        == "0.2.0"
    )
    assert (
        mod._read_base_version(
            "aaa111",
            tmp_path.resolve(),
            _only_blob(
                ".claude-plugin/marketplace.json",
                '{"metadata": {"version": "0.2.0"}, "plugins": []}',
            ),
        )
        == "0.2.0"
    )
    assert (
        mod._read_base_version(
            "aaa111",
            tmp_path.resolve(),
            _only_blob("src/kuara/__init__.py", '__version__ = "0.2.0"\n'),
        )
        == "0.2.0"
    )


def test_version_sync_allows_dynamic_doctor_and_catches_manifest_drift(tmp_path: Path) -> None:
    mod = _load_changelog_module()
    _write_versioned_repo(tmp_path, "0.12.0")
    (tmp_path / "src" / "kuara").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src" / "kuara" / "__init__.py").write_text(
        '__version__ = "0.12.0"\n', encoding="utf-8"
    )
    (tmp_path / "scripts" / "harness" / "doctor.py").write_text(
        "KIT_VERSION: str = resolve_kit_version(REPO_ROOT)\n", encoding="utf-8"
    )

    assert mod.check_repo(tmp_path, check_version_sync=True) == (0, "CHANGELOG SANITY PASSED")
    versions, errors = mod._collect_manifest_versions(tmp_path.resolve())
    assert errors == []
    assert "scripts/harness/doctor.py" not in versions

    # Even if doctor.py carries a stale literal, check_changelog no longer reads it;
    # every real manifest must still match CHANGELOG.md.
    for rel_path, stale_content, expected_label in (
        ("pyproject.toml", '[project]\nname = "demo"\nversion = "0.11.0"\n', "pyproject.toml"),
        ("src/kuara/__init__.py", '__version__ = "0.11.0"\n', "src/kuara/__init__.py"),
        ("plugin/plugin.json", '{"name": "demo", "version": "0.11.0"}\n', "plugin/plugin.json"),
        ("README.md", "# demo\n\nHarness versão **0.11.0**.\n", "README.md"),
    ):
        target = tmp_path / rel_path
        original = target.read_text(encoding="utf-8")
        target.write_text(stale_content, encoding="utf-8")
        code, msg = mod.check_repo(tmp_path, check_version_sync=True)
        target.write_text(original, encoding="utf-8")
        assert code == 1, f"expected failure for drifted {rel_path}"
        assert expected_label in msg
