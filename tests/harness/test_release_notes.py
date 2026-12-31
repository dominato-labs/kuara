"""Tests for the stdlib-only release notes extractor (extract_release_notes.py)."""

from __future__ import annotations

import ast
import importlib.util
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, cast

import config
import pytest

SCRIPT_PATH = (
    config.REPO_ROOT / "harness" / "policies" / "release" / "scripts" / "extract_release_notes.py"
)


class _ReleaseNotesModule(Protocol):
    def read_project_version(self, text: str) -> str | None: ...

    def extract_section(self, changelog: str, version: str) -> str | None: ...

    def main(self, argv: Sequence[str] | None = None) -> int: ...


def _load_module() -> _ReleaseNotesModule:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("extract_release_notes", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["extract_release_notes"] = module
    spec.loader.exec_module(module)
    return cast(_ReleaseNotesModule, module)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_extract_section_with_and_without_date_trims_blanks_and_links() -> None:
    mod = _load_module()
    changelog = (
        "# Changelog\n\n"
        "## [0.2.0]\n\n\n"
        "### Added\n"
        "- Undated release item.\n\n\n"
        "[0.2.0]: https://example.com/v0.2.0\n\n"
        "## [0.1.0] - 2026-01-15\n\n"
        "### Fixed\n"
        "- Dated release item.\n\n"
        "[0.1.0]: https://example.com/v0.1.0\n"
        "[legacy]: https://example.com/legacy\n"
    )

    assert mod.extract_section(changelog, "0.2.0") == "### Added\n- Undated release item."
    assert mod.extract_section(changelog, "0.1.0") == "### Fixed\n- Dated release item."


def test_extract_section_ignores_h2_inside_code_fences() -> None:
    mod = _load_module()
    changelog = (
        "# Changelog\n\n"
        "## [0.3.0] - 2026-02-01\n\n"
        "### Added\n"
        "- Example snippet:\n\n"
        "```markdown\n"
        "## [0.0.9] - 2025-01-01\n"
        "- Not a section boundary.\n"
        "```\n\n"
        "~~~\n"
        "## [0.0.8]\n"
        "~~~\n\n"
        "- Final bullet after fences.\n\n"
        "## [0.2.0] - 2026-01-20\n\n"
        "- Older version.\n"
    )

    expected = (
        "### Added\n"
        "- Example snippet:\n\n"
        "```markdown\n"
        "## [0.0.9] - 2025-01-01\n"
        "- Not a section boundary.\n"
        "```\n\n"
        "~~~\n"
        "## [0.0.8]\n"
        "~~~\n\n"
        "- Final bullet after fences."
    )
    assert mod.extract_section(changelog, "0.3.0") == expected


def test_extract_section_multiple_versions_exact_match() -> None:
    mod = _load_module()
    changelog = (
        "# Changelog\n\n"
        "## [0.10.1] - 2026-03-03\n"
        "- Patch item.\n\n"
        "## [0.10.0] - 2026-03-02\n"
        "- Target minor item.\n\n"
        "## [0.1.0] - 2026-01-01\n"
        "- Initial item.\n"
    )

    assert mod.extract_section(changelog, "0.10.0") == "- Target minor item."
    assert mod.extract_section(changelog, "0.10.1") == "- Patch item."
    assert mod.extract_section(changelog, "0.1.0") == "- Initial item."


def test_extract_section_absent_vs_empty() -> None:
    mod = _load_module()
    changelog = (
        "# Changelog\n\n"
        "## [0.2.0] - 2026-02-01\n\n"
        "   \n"
        "[0.2.0]: https://example.com/v0.2.0\n\n"
        "## [0.1.0] - 2026-01-01\n"
        "- Content.\n"
    )

    assert mod.extract_section(changelog, "0.9.9") is None
    assert mod.extract_section(changelog, "0.2.0") == ""


def test_read_project_version() -> None:
    mod = _load_module()
    assert mod.read_project_version('[project]\nname = "kuara"\nversion = "0.11.0"\n') == "0.11.0"
    assert mod.read_project_version('[project]\nname = "kuara"\n') is None
    assert mod.read_project_version("[broken toml") is None


def test_extract_section_info_string_inside_fence_does_not_close() -> None:
    mod = _load_module()
    changelog = (
        "# Changelog\n\n"
        "## [0.4.0]\n\n"
        "```\n"
        "```python\n"
        "## [0.0.7]\n"
        "```\n\n"
        "- After fence.\n\n"
        "## [0.3.0]\n"
        "- Older.\n"
    )

    expected = "```\n```python\n## [0.0.7]\n```\n\n- After fence."
    assert mod.extract_section(changelog, "0.4.0") == expected


def test_extract_section_longer_fence_needs_matching_length_and_char() -> None:
    mod = _load_module()
    changelog = (
        "# Changelog\n\n"
        "## [0.4.0]\n\n"
        "````markdown\n"
        "```\n"
        "~~~~\n"
        "## [0.0.7]\n"
        "   `````\n\n"
        "- After fence.\n\n"
        "## [0.3.0]\n"
        "- Older.\n"
    )

    expected = "````markdown\n```\n~~~~\n## [0.0.7]\n   `````\n\n- After fence."
    assert mod.extract_section(changelog, "0.4.0") == expected


def test_extract_section_indented_four_spaces_is_not_a_fence() -> None:
    mod = _load_module()
    changelog = "## [0.4.0]\n\n    ```\n- Body.\n\n## [0.3.0]\n- Older.\n"

    assert mod.extract_section(changelog, "0.4.0") == "    ```\n- Body."


def test_extract_section_indented_four_spaces_is_not_an_h2_heading() -> None:
    mod = _load_module()
    changelog = (
        "# Changelog\n\n"
        "## [0.4.0]\n\n"
        "- list:\n\n"
        "      ## not heading\n"
        "- after\n\n"
        "    ## [0.4.0]\n"
        "- still in body\n\n"
        "   ## [0.3.0]\n"
        "- Older.\n"
    )

    expected = "- list:\n\n      ## not heading\n- after\n\n    ## [0.4.0]\n- still in body"
    assert mod.extract_section(changelog, "0.4.0") == expected
    assert mod.extract_section("# Changelog\n\n    ## [0.5.0]\n- Body.\n", "0.5.0") is None


def test_extract_section_unterminated_fence_raises() -> None:
    mod = _load_module()
    changelog = "# Changelog\n\n## [0.4.0]\n\n- Body.\n\n```\n## [0.3.0]\n- Older.\n"

    with pytest.raises(ValueError, match="unterminated code fence"):
        mod.extract_section(changelog, "0.4.0")


def test_main_unterminated_fence_exits_1_without_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    changelog = _write(
        tmp_path / "CHANGELOG.md", "# Changelog\n\n## [0.4.0]\n\n~~~\nSECRET_BODY_MARKER\n"
    )
    out_file = tmp_path / "notes.md"

    rc = mod.main(["--changelog", str(changelog), "--version", "0.4.0", "--output", str(out_file)])
    captured = capsys.readouterr()

    assert rc == 1
    assert captured.err == "release-notes: unterminated code fence\n"
    assert not out_file.exists()


@pytest.mark.parametrize("bad_version", ["\u0661.\u0662.\u0663", "1.\uff12.3", " 0.1.0 ", "0.1.0 "])
def test_main_unicode_digits_and_padded_versions_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bad_version: str
) -> None:
    mod = _load_module()
    # The section for the exact bad version exists, so only SemVer validation can reject it.
    changelog = _write(tmp_path / "CHANGELOG.md", f"# Changelog\n\n## [{bad_version}]\n- Body.\n")
    pyproject = _write(tmp_path / "pyproject.toml", f'[project]\nversion = "{bad_version}"\n')

    rc_cli = mod.main(["--changelog", str(changelog), "--version", bad_version])
    err_cli = capsys.readouterr().err
    rc_py = mod.main(["--changelog", str(changelog), "--pyproject", str(pyproject)])
    err_py = capsys.readouterr().err

    assert rc_cli == 1
    assert err_cli == "release-notes: invalid or missing SemVer version\n"
    assert rc_py == 1
    assert err_py == "release-notes: invalid or missing SemVer version\n"


def test_main_symlinked_inputs_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    mod = _load_module()
    changelog = _write(tmp_path / "real" / "CHANGELOG.md", "# Changelog\n\n## [0.1.0]\n- Ok.\n")
    pyproject = _write(tmp_path / "real" / "pyproject.toml", '[project]\nversion = "0.1.0"\n')
    changelog_link = tmp_path / "CHANGELOG.md"
    pyproject_link = tmp_path / "pyproject.toml"
    os.symlink(changelog, changelog_link)
    os.symlink(pyproject, pyproject_link)

    rc_cl = mod.main(["--changelog", str(changelog_link), "--version", "0.1.0"])
    err_cl = capsys.readouterr()
    rc_py = mod.main(["--changelog", str(changelog), "--pyproject", str(pyproject_link)])
    err_py = capsys.readouterr()

    assert rc_cl == 2
    assert err_cl.out == ""
    assert err_cl.err.startswith("release-notes:")
    assert rc_py == 2
    assert err_py.out == ""
    assert err_py.err.startswith("release-notes:")


def test_main_symlinked_outputs_exit_2_without_touching_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    changelog = _write(tmp_path / "CHANGELOG.md", "# Changelog\n\n## [0.1.0]\n- Ok.\n")
    target = _write(tmp_path / "target.txt", "untouched\n")
    out_link = tmp_path / "notes.md"
    gh_link = tmp_path / "gh_output.txt"
    os.symlink(target, out_link)
    os.symlink(target, gh_link)

    rc_out = mod.main(
        ["--changelog", str(changelog), "--version", "0.1.0", "--output", str(out_link)]
    )
    err_out = capsys.readouterr().err
    rc_gh = mod.main(
        [
            "--changelog",
            str(changelog),
            "--version",
            "0.1.0",
            "--output",
            str(tmp_path / "ok.md"),
            "--github-output",
            str(gh_link),
        ]
    )
    err_gh = capsys.readouterr().err

    assert rc_out == 2
    assert err_out.startswith("release-notes:")
    assert rc_gh == 2
    assert err_gh.startswith("release-notes:")
    assert target.read_text(encoding="utf-8") == "untouched\n"


def test_main_reads_pyproject_and_prints_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    pyproject = _write(tmp_path / "pyproject.toml", '[project]\nversion = "1.2.3-rc.1"\n')
    changelog = _write(
        tmp_path / "CHANGELOG.md",
        "# Changelog\n\n## [1.2.3-rc.1] - 2026-04-01\n\n### Changed\n- Prerelease note.\n",
    )

    rc = mod.main(["--changelog", str(changelog), "--pyproject", str(pyproject)])
    captured = capsys.readouterr()

    assert rc == 0
    assert captured.out == "### Changed\n- Prerelease note.\n"
    assert captured.err == ""


def test_main_writes_output_and_appends_github_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    changelog = _write(
        tmp_path / "CHANGELOG.md",
        "# Changelog\n\n## [0.10.0] - 2026-03-02\n\n- Release body.\n",
    )
    out_file = tmp_path / "out" / "notes.md"
    gh_out = _write(tmp_path / "github_output.txt", "prev=ok\n")

    rc = mod.main(
        [
            "--changelog",
            str(changelog),
            "--version",
            "0.10.0",
            "--output",
            str(out_file),
            "--github-output",
            str(gh_out),
        ]
    )
    captured = capsys.readouterr()

    assert rc == 0
    assert captured.out == ""
    assert captured.err == ""
    assert out_file.read_text(encoding="utf-8") == "- Release body.\n"
    assert gh_out.read_text(encoding="utf-8") == "prev=ok\nversion=0.10.0\n"


@pytest.mark.parametrize(
    ("version", "changelog_body"),
    [
        ("0.9.9", "## [0.1.0] - 2026-01-01\n\n- SECRET_BODY_MARKER\n"),
        ("0.1.0", "## [0.1.0] - 2026-01-01\n\n   \n\n## [0.0.1]\n- SECRET_BODY_MARKER\n"),
    ],
)
def test_main_missing_or_empty_section_exits_1_without_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    version: str,
    changelog_body: str,
) -> None:
    mod = _load_module()
    changelog = _write(tmp_path / "CHANGELOG.md", f"# Changelog\n\n{changelog_body}")
    out_file = tmp_path / "notes.md"
    gh_out = tmp_path / "gh_output.txt"

    rc = mod.main(
        [
            "--changelog",
            str(changelog),
            "--version",
            version,
            "--output",
            str(out_file),
            "--github-output",
            str(gh_out),
        ]
    )
    captured = capsys.readouterr()

    assert rc == 1
    assert captured.out == ""
    assert captured.err.startswith("release-notes:")
    assert "SECRET_BODY_MARKER" not in captured.err
    assert not out_file.exists()
    assert not gh_out.exists()


@pytest.mark.parametrize("bad_version", ["v0.1.0", "1.2", "1.2.3+meta", "0.1.0; echo pwn"])
def test_main_invalid_semver_cli_and_pyproject_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bad_version: str
) -> None:
    mod = _load_module()
    changelog = _write(tmp_path / "CHANGELOG.md", "# Changelog\n\n## [0.1.0]\n- Body.\n")
    pyproject = _write(tmp_path / "pyproject.toml", f'[project]\nversion = "{bad_version}"\n')

    rc_cli = mod.main(["--changelog", str(changelog), "--version", bad_version])
    err_cli = capsys.readouterr().err
    rc_py = mod.main(["--changelog", str(changelog), "--pyproject", str(pyproject)])
    err_py = capsys.readouterr().err

    assert rc_cli == 1
    assert err_cli.startswith("release-notes:")
    assert rc_py == 1
    assert err_py.startswith("release-notes:")


def test_main_io_errors_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    mod = _load_module()
    valid_changelog = _write(tmp_path / "ok.md", "# Changelog\n\n## [0.1.0]\n- Ok.\n")

    rc_missing_cl = mod.main(["--changelog", str(tmp_path / "missing.md"), "--version", "0.1.0"])
    err_missing_cl = capsys.readouterr().err
    assert rc_missing_cl == 2
    assert err_missing_cl.startswith("release-notes:")

    rc_missing_py = mod.main(
        ["--changelog", str(valid_changelog), "--pyproject", str(tmp_path / "missing.toml")]
    )
    err_missing_py = capsys.readouterr().err
    assert rc_missing_py == 2
    assert err_missing_py.startswith("release-notes:")

    dir_path = tmp_path / "dir"
    dir_path.mkdir()
    rc_dir = mod.main(["--changelog", str(dir_path), "--version", "0.1.0"])
    err_dir = capsys.readouterr().err
    assert rc_dir == 2
    assert err_dir.startswith("release-notes:")

    oversized = tmp_path / "big.md"
    oversized.write_bytes(b"a" * (1_048_576 + 1))
    rc_big = mod.main(["--changelog", str(oversized), "--version", "0.1.0"])
    err_big = capsys.readouterr().err
    assert rc_big == 2
    assert err_big.startswith("release-notes:")

    bad_utf8 = tmp_path / "bad_utf8.md"
    bad_utf8.write_bytes(b"\xff\xfe\x00\x01")
    rc_utf8 = mod.main(["--changelog", str(bad_utf8), "--version", "0.1.0"])
    err_utf8 = capsys.readouterr().err
    assert rc_utf8 == 2
    assert err_utf8.startswith("release-notes:")


def test_extractor_is_stdlib_only_without_subprocess_or_eval() -> None:
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))
    imported: set[str] = set()
    called_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            called_names.add(node.func.id)

    allowed = {
        "__future__",
        "argparse",
        "collections",
        "os",
        "pathlib",
        "re",
        "stat",
        "sys",
        "tomllib",
        "typing",
    }
    assert imported <= allowed
    assert "subprocess" not in imported
    assert "scripts" not in imported
    assert {"eval", "exec"}.isdisjoint(called_names)
