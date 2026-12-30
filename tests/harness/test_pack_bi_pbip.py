"""Tests for the bi-pbip Contrib Pack under harness/packs-contrib/bi-pbip/."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol, cast

import check_structure
import config
import pytest
import verify

REPO_ROOT = config.REPO_ROOT
PACK_DIR = REPO_ROOT / "harness" / "packs-contrib" / "bi-pbip"
RULE_PATH = PACK_DIR / "rules" / "bi-pbip.md"
SCRIPT_PATH = PACK_DIR / "scripts" / "check_pbip_sanity.py"
BPA_SCRIPT_PATH = PACK_DIR / "scripts" / "check_tabular_editor.py"
MAX_RULE_BYTES = 24_000


class _RunnerProto(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


class _TabularEditorModule(Protocol):
    def resolve_tabular_editor(
        self,
        *,
        which: Callable[[str], str | None] | None = None,
    ) -> str | None: ...

    def discover_model_dirs(
        self,
        root: Path,
        explicit_paths: Sequence[str] = (),
    ) -> list[Path]: ...

    def main(
        self,
        argv: Sequence[str] | None = None,
        *,
        which: Callable[[str], str | None] | None = None,
        runner: _RunnerProto | None = None,
    ) -> int: ...


def _load_pbip_mod() -> Any:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("check_pbip_sanity_contrib", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_pbip_sanity_contrib"] = module
    spec.loader.exec_module(module)
    return module


def _load_te_mod() -> _TabularEditorModule:
    assert BPA_SCRIPT_PATH.is_file(), f"missing script: {BPA_SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("check_tabular_editor", BPA_SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_tabular_editor"] = module
    spec.loader.exec_module(module)
    return cast(_TabularEditorModule, module)


def _no_which(_name: str) -> str | None:
    return None


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_bi_pbip_contrib_manifest_rule_and_skills() -> None:
    assert not (REPO_ROOT / "harness" / "packs" / "bi-pbip").exists()
    assert PACK_DIR.is_dir()

    pack = config.load_pack(REPO_ROOT, "bi-pbip")
    assert pack.name == "bi-pbip"
    assert pack.root == PACK_DIR
    assert pack.rules == ("rules/bi-pbip.md",)
    assert pack.skills == ("powerbi-pbip-tmdl", "dataviz-accessibility-darkmode")
    assert pack.recommended_mcps == ("microsoft-learn", "powerbi-authoring-ro")
    assert pack.agents == ()

    gates = {gate.name: gate for gate in pack.gates}
    assert tuple(gates) == ("pbip-sanity", "pbip-bpa")

    sanity = gates["pbip-sanity"]
    assert sanity.fast is True
    assert sanity.group == "stack"
    assert sanity.timeout == 120
    assert sanity.requires_glob == ""
    assert sanity.command == (
        "python",
        "harness/packs-contrib/bi-pbip/scripts/check_pbip_sanity.py",
        "--changed-only",
    )
    assert SCRIPT_PATH.is_file()

    bpa = gates["pbip-bpa"]
    assert bpa.fast is False
    assert bpa.group == "stack"
    assert bpa.timeout == 300
    assert bpa.requires_glob == "**/*.tmdl, **/*.pbip"
    assert bpa.command == (
        "python",
        "harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py",
    )
    assert any(word in bpa.hint.lower() for word in ("corrija", "bpa", "tabular"))
    assert BPA_SCRIPT_PATH.is_file()

    assert RULE_PATH.is_file()
    assert len(RULE_PATH.read_bytes()) < MAX_RULE_BYTES
    text = RULE_PATH.read_text(encoding="utf-8")
    meta = check_structure.parse_front_matter(text)
    assert meta is not None
    assert meta.get("trigger") == "glob"
    assert check_structure.check_rule_file(RULE_PATH, REPO_ROOT) == []
    for skill in pack.skills:
        assert skill in text
        assert (REPO_ROOT / "plugin" / "skills" / skill / "SKILL.md").is_file()


def test_bi_pbip_contrib_pbip_sanity_gate_execution(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_pbip_mod()

    valid_tmdl = tmp_path / "Sales.tmdl"
    valid_tmdl.write_text(
        "table Sales\n\tmeasure Total = SUM(Sales[Amount])\n",
        encoding="utf-8",
    )
    assert mod.main(["--root", str(tmp_path)]) == 0
    assert "PBIP SANITY CHECK PASSED" in capsys.readouterr().out

    bad_tmdl = tmp_path / "Bad.tmdl"
    bad_tmdl.write_text(
        "table Bad\n  measure Total = SUM(Bad[Amount])\n",
        encoding="utf-8",
    )
    assert mod.main(["--root", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "Bad.tmdl:2:" in err

    bad_tmdl.unlink()
    synthetic_email = "ana" + "@exemplo.com"
    visual = tmp_path / "visual.json"
    visual.write_text(
        '{"filters": [{"value": "' + synthetic_email + '"}]}',
        encoding="utf-8",
    )
    assert mod.main(["--root", str(tmp_path)]) == 1
    err2 = capsys.readouterr().err
    assert "visual.json:" in err2


@pytest.mark.parametrize(
    ("rel_path", "should_run"),
    [
        ("README.md", False),
        ("src/app.py", False),
        ("Sales.Report/definition/visual.json", False),
        ("Sales.SemanticModel/definition/model.tmdl", True),
        ("definition/tables/Sales.tmdl", True),
        ("Project.pbip", True),
    ],
)
def test_pbip_bpa_skip_reason_follows_requires_glob(
    tmp_path: Path, rel_path: str, should_run: bool
) -> None:
    pack = config.load_pack(REPO_ROOT, "bi-pbip")
    gate = next(g for g in pack.gates if g.name == "pbip-bpa")
    _write(tmp_path / rel_path, "model\n")

    reason = verify.skip_reason(gate, tmp_path)

    if should_run:
        assert reason is None
    else:
        assert reason is not None


def test_pbip_bpa_resolves_tabular_editor_3_before_tabular_editor() -> None:
    mod = _load_te_mod()

    both = mod.resolve_tabular_editor(
        which=lambda name: {
            "TabularEditor3": "C:/Tools/TabularEditor3.exe",
            "TabularEditor": "C:/Tools/TabularEditor.exe",
        }.get(name)
    )
    only_te2 = mod.resolve_tabular_editor(
        which=lambda name: "C:/Tools/TabularEditor.exe" if name == "TabularEditor" else None
    )
    neither = mod.resolve_tabular_editor(which=_no_which)

    assert both == "C:/Tools/TabularEditor3.exe"
    assert only_te2 == "C:/Tools/TabularEditor.exe"
    assert neither is None


def test_pbip_bpa_skips_cleanly_when_binary_absent_in_zero_dotnet_ci(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_te_mod()
    _write(
        tmp_path / "Sales.SemanticModel" / "definition" / "tables" / "Sales.tmdl",
        "table Sales\n\tmeasure Total = 1\n",
    )

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0
    assert (
        "[pbip-bpa] SKIP: TabularEditor3/TabularEditor not found in PATH "
        "(zero-.NET fallback active)"
    ) in out


def test_pbip_bpa_skips_when_no_tmdl_model_dir_in_scope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_te_mod()
    _write(tmp_path / "Sales.pbip", '{"version": "1.0"}\n')
    _write(tmp_path / "Sales.Report" / "definition" / "report.json", "{}\n")
    calls: list[list[str]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/TabularEditor" if name == "TabularEditor" else None,
        runner=fake_runner,
    )
    out = capsys.readouterr().out

    assert rc == 0
    assert calls == []
    assert "[pbip-bpa] SKIP" in out


def test_pbip_bpa_runs_on_definition_and_semantic_model_dirs_with_optional_bpa_rules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_te_mod()
    model_a = tmp_path / "definition"
    _write(model_a / "model.tmdl", "model Model\n\tculture: pt-BR\n")
    model_b = tmp_path / "Sales.SemanticModel" / "definition"
    _write(model_b / "tables" / "Sales.tmdl", "table Sales\n\tmeasure M = 1\n")
    bpa_rules = _write(tmp_path / "bpa-rules.json", '[{"ID": "RULE_1"}]\n')

    calls: list[tuple[list[str], Path, int]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append((list(argv), cwd, timeout))
        return subprocess.CompletedProcess(list(argv), 0, stdout="0 violations\n", stderr="")

    rc = mod.main(
        ["--root", str(tmp_path), "--bpa-rules", "bpa-rules.json"],
        which=lambda name: "C:/TE/TabularEditor3.exe" if name == "TabularEditor3" else None,
        runner=fake_runner,
    )
    out = capsys.readouterr().out

    assert rc == 0
    assert "PBIP BPA CHECK PASSED" in out
    assert calls == [
        (
            [
                "C:/TE/TabularEditor3.exe",
                str(model_b.resolve()),
                "-TMDL",
                "-A",
                str(bpa_rules.resolve()),
            ],
            tmp_path.resolve(),
            300,
        ),
        (
            [
                "C:/TE/TabularEditor3.exe",
                str(model_a.resolve()),
                "-TMDL",
                "-A",
                str(bpa_rules.resolve()),
            ],
            tmp_path.resolve(),
            300,
        ),
    ]


def test_pbip_bpa_without_bpa_rules_passes_tmdl_and_analyze_flags_only(
    tmp_path: Path,
) -> None:
    mod = _load_te_mod()
    model_dir = tmp_path / "Sales.SemanticModel" / "definition"
    _write(model_dir / "model.tmdl", "model Model\n")
    calls: list[tuple[list[str], Path, int]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append((list(argv), cwd, timeout))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/TabularEditor" if name == "TabularEditor" else None,
        runner=fake_runner,
    )

    assert rc == 0
    assert calls == [
        (
            ["/usr/bin/TabularEditor", str(model_dir.resolve()), "-TMDL", "-A"],
            tmp_path.resolve(),
            300,
        )
    ]


def test_pbip_bpa_fails_on_violations_timeout_and_oserror(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_te_mod()
    _write(tmp_path / "Sales.SemanticModel" / "definition" / "model.tmdl", "model Model\n")

    def which_fn(name: str) -> str | None:
        return "/usr/bin/TabularEditor3" if name == "TabularEditor3" else None

    def fail_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            list(argv), 1, stdout="Measure [X] violates BPA rule\n", stderr=""
        )

    assert mod.main(["--root", str(tmp_path)], which=which_fn, runner=fail_runner) == 1
    assert "violates BPA rule" in capsys.readouterr().err

    def timeout_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(list(argv), timeout)

    assert mod.main(["--root", str(tmp_path)], which=which_fn, runner=timeout_runner) == 1
    assert "timed out" in capsys.readouterr().err

    def oserror_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        raise OSError("exec failed")

    assert mod.main(["--root", str(tmp_path)], which=which_fn, runner=oserror_runner) == 1
    assert "failed to execute" in capsys.readouterr().err


def test_pbip_bpa_default_runner_uses_shell_false_and_timeout_300(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_te_mod()
    model_dir = tmp_path / "definition"
    _write(model_dir / "model.tmdl", "model Model\n")
    seen: list[tuple[list[str], Path | str | None, bool, int | None]] = []

    def fake_subprocess_run(
        argv: Sequence[str],
        *,
        cwd: Path | str | None = None,
        capture_output: bool = False,
        text: bool = False,
        encoding: str | None = None,
        errors: str | None = None,
        shell: bool = False,
        timeout: int | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        seen.append((list(argv), cwd, shell, timeout))
        assert capture_output is True
        assert text is True
        assert check is False
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/TabularEditor" if name == "TabularEditor" else None,
    )

    assert rc == 0
    assert seen == [
        (
            ["/usr/bin/TabularEditor", str(model_dir.resolve()), "-TMDL", "-A"],
            tmp_path.resolve(),
            False,
            300,
        )
    ]


def test_pbip_bpa_rejects_bpa_rules_path_traversal_and_external_symlink(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_te_mod()
    project = tmp_path / "project"
    _write(project / "definition" / "model.tmdl", "model Model\n")
    outside = _write(tmp_path / "outside-bpa.json", "[]\n")

    assert (
        mod.main(
            ["--root", str(project), "--bpa-rules", "../outside-bpa.json"],
            which=lambda name: "/usr/bin/TabularEditor" if name == "TabularEditor" else None,
        )
        == 1
    )
    assert "escapes root" in capsys.readouterr().err

    link = project / "linked-bpa.json"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        _write(link, "[]\n")
        real_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == link:
                return real_resolve(outside, strict=strict)
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    assert (
        mod.main(
            ["--root", str(project), "--bpa-rules", "linked-bpa.json"],
            which=lambda name: "/usr/bin/TabularEditor" if name == "TabularEditor" else None,
        )
        == 1
    )
    assert "escapes root" in capsys.readouterr().err
