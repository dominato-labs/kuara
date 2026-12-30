"""Unit tests for the node pack multi-lockfile gate runner (run_node_gate.py)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "harness" / "packs" / "node" / "scripts" / "run_node_gate.py"


def _load_module() -> ModuleType:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("run_node_gate", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_node_gate"] = module
    spec.loader.exec_module(module)
    return module


def _no_which(_name: str) -> str | None:
    return None


def _prefix_which(name: str) -> str | None:
    return f"/usr/local/bin/{name}"


def _biome_which(_name: str) -> str | None:
    return "/usr/bin/biome"


def _write_package_json(root: Path, scripts: dict[str, str] | None = None) -> None:
    payload: dict[str, object] = {"name": "demo-node-app", "version": "1.0.0"}
    if scripts is not None:
        payload["scripts"] = scripts
    (root / "package.json").write_text(json.dumps(payload), encoding="utf-8")


@pytest.mark.parametrize(
    ("lockfile", "expected_pm"),
    [
        ("pnpm-lock.yaml", "pnpm"),
        ("yarn.lock", "yarn"),
        ("bun.lock", "bun"),
        ("bun.lockb", "bun"),
        ("package-lock.json", "npm"),
        (None, "npm"),
    ],
)
def test_detect_package_manager_by_lockfile(
    tmp_path: Path, lockfile: str | None, expected_pm: str
) -> None:
    mod = _load_module()
    _write_package_json(tmp_path)
    if lockfile is not None:
        (tmp_path / lockfile).write_text("", encoding="utf-8")

    assert mod.detect_package_manager(tmp_path) == expected_pm


@pytest.mark.parametrize("gate", ["lint", "typecheck", "test"])
def test_skips_without_false_positive_when_script_missing(
    tmp_path: Path, gate: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write_package_json(tmp_path, scripts={"build": "tsc"})
    monkeypatch.setattr(shutil, "which", _no_which)
    called: list[list[str]] = []

    def fake_runner(argv: Sequence[str], cwd: Path, timeout: int) -> int:
        called.append(list(argv))
        return 0

    rc = mod.main([gate, "--root", str(tmp_path)], runner=fake_runner)
    out = capsys.readouterr().out

    assert rc == 0
    assert "[node-gate] SKIP:" in out
    assert gate in out
    assert called == []


@pytest.mark.parametrize(
    ("lockfile", "expected_pm"),
    [
        ("pnpm-lock.yaml", "pnpm"),
        ("yarn.lock", "yarn"),
        ("bun.lock", "bun"),
        ("package-lock.json", "npm"),
    ],
)
@pytest.mark.parametrize("exit_code", [0, 2])
def test_executes_declared_script_and_forwards_returncode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    lockfile: str,
    expected_pm: str,
    exit_code: int,
) -> None:
    mod = _load_module()
    _write_package_json(
        tmp_path, scripts={"lint": "eslint .", "typecheck": "tsc", "test": "vitest"}
    )
    (tmp_path / lockfile).write_text("", encoding="utf-8")
    monkeypatch.setattr(shutil, "which", _no_which)
    invocations: list[tuple[list[str], Path | str | None, bool]] = []

    def fake_subprocess_run(
        argv: Sequence[str],
        *,
        cwd: Path | str | None = None,
        shell: bool = False,
        timeout: int | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        invocations.append((list(argv), cwd, shell))
        assert timeout is not None and timeout > 0
        assert check is False
        return subprocess.CompletedProcess(list(argv), exit_code)

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)

    rc = mod.main(["lint", "--root", str(tmp_path)])

    assert rc == exit_code
    assert len(invocations) == 1
    argv, cwd, shell = invocations[0]
    assert argv == [expected_pm, "run", "lint"]
    assert Path(str(cwd)).resolve() == tmp_path.resolve()
    assert shell is False


@pytest.mark.parametrize(
    ("lockfile", "expected_argv", "expected_exit"),
    [
        ("pnpm-lock.yaml", ["pnpm", "audit", "--audit-level=high"], 0),
        ("package-lock.json", ["npm", "audit", "--audit-level=high"], 1),
        ("yarn.lock", ["yarn", "audit", "--level", "high"], 0),
    ],
)
def test_audit_dispatches_per_package_manager(
    tmp_path: Path,
    lockfile: str,
    expected_argv: list[str],
    expected_exit: int,
) -> None:
    mod = _load_module()
    _write_package_json(tmp_path)
    (tmp_path / lockfile).write_text("", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_runner(argv: Sequence[str], cwd: Path, timeout: int) -> int:
        calls.append(list(argv))
        return expected_exit

    rc = mod.main(["audit", "--root", str(tmp_path)], runner=fake_runner)

    assert rc == expected_exit
    assert calls == [expected_argv]


@pytest.mark.parametrize("lockfile", ["bun.lock", "bun.lockb"])
def test_audit_skips_informatively_for_bun(
    tmp_path: Path, lockfile: str, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write_package_json(tmp_path)
    (tmp_path / lockfile).write_text("", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_runner(argv: Sequence[str], cwd: Path, timeout: int) -> int:
        calls.append(list(argv))
        return 1

    rc = mod.main(["audit", "--root", str(tmp_path)], runner=fake_runner)
    out = capsys.readouterr().out

    assert rc == 0
    assert "[node-gate] SKIP:" in out
    assert "bun" in out.lower()
    assert calls == []


def test_load_package_scripts_rejects_symlink_and_run_gate_returns_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text('{"scripts": {"lint": "eslint ."}}', encoding="utf-8")
    pkg = root / "package.json"
    try:
        pkg.symlink_to(outside)
    except (OSError, NotImplementedError):
        pkg.write_text('{"scripts": {"lint": "eslint ."}}', encoding="utf-8")
        real_is_symlink = Path.is_symlink

        def fake_is_symlink(self: Path) -> bool:
            if self == pkg:
                return True
            return real_is_symlink(self)

        monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)

    with pytest.raises(ValueError, match="symlink"):
        mod.load_package_scripts(root)

    rc = mod.main(["lint", "--root", str(root)], which=_no_which)
    err = capsys.readouterr().err
    assert rc == 1
    assert "[node-gate] ERROR:" in err


def test_load_package_scripts_rejects_outside_resolved_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text('{"scripts": {"lint": "eslint ."}}', encoding="utf-8")
    pkg = root / "package.json"
    pkg.write_text('{"scripts": {"lint": "eslint ."}}', encoding="utf-8")

    real_resolve = Path.resolve

    def fake_resolve(self: Path, strict: bool = False) -> Path:
        if self == pkg:
            return real_resolve(outside, strict=strict)
        return real_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", fake_resolve)

    with pytest.raises(ValueError, match="outside"):
        mod.load_package_scripts(root)

    rc = mod.main(["lint", "--root", str(root)], which=_no_which)
    err = capsys.readouterr().err
    assert rc == 1
    assert "[node-gate] ERROR:" in err


def test_load_package_scripts_rejects_oversized_package_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    assert mod.MAX_PACKAGE_JSON_BYTES == 1_000_000
    pkg = tmp_path / "package.json"
    padding = " " * (mod.MAX_PACKAGE_JSON_BYTES + 1 - 2)
    pkg.write_text("{" + padding + "}", encoding="utf-8")

    with pytest.raises(ValueError, match="1000000|1_000_000|size"):
        mod.load_package_scripts(tmp_path)

    rc = mod.main(["lint", "--root", str(tmp_path)], which=_no_which)
    err = capsys.readouterr().err
    assert rc == 1
    assert "[node-gate] ERROR:" in err


def test_resolve_node_binary_windows_candidates_order(tmp_path: Path) -> None:
    mod = _load_module()
    bin_dir = tmp_path / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)

    raw_file = bin_dir / "biome"
    raw_file.write_text("", encoding="utf-8")
    assert mod.resolve_node_binary("biome", tmp_path, which=_no_which, is_windows=True) == str(
        raw_file.resolve()
    )

    exe_file = bin_dir / "biome.exe"
    exe_file.write_text("", encoding="utf-8")
    assert mod.resolve_node_binary("biome", tmp_path, which=_no_which, is_windows=True) == str(
        exe_file.resolve()
    )

    cmd_file = bin_dir / "biome.cmd"
    cmd_file.write_text("", encoding="utf-8")
    assert mod.resolve_node_binary("biome", tmp_path, which=_no_which, is_windows=True) == str(
        cmd_file.resolve()
    )


def test_resolve_node_binary_posix_candidates_and_path_fallback(tmp_path: Path) -> None:
    mod = _load_module()
    bin_dir = tmp_path / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "oxlint.cmd").write_text("", encoding="utf-8")

    assert (
        mod.resolve_node_binary(
            "oxlint",
            tmp_path,
            which=_prefix_which,
            is_windows=False,
        )
        == "/usr/local/bin/oxlint"
    )

    posix_bin = bin_dir / "oxlint"
    posix_bin.write_text("", encoding="utf-8")
    assert mod.resolve_node_binary(
        "oxlint",
        tmp_path,
        which=_prefix_which,
        is_windows=False,
    ) == str(posix_bin.resolve())


def test_resolve_node_binary_rejects_symlink_escaping_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    root = tmp_path / "repo"
    bin_dir = root / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    outside_bin = tmp_path / "evil-biome"
    outside_bin.write_text("", encoding="utf-8")
    link = bin_dir / "biome"
    try:
        link.symlink_to(outside_bin)
    except (OSError, NotImplementedError):
        link.write_text("", encoding="utf-8")
        real_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == link:
                return real_resolve(outside_bin, strict=strict)
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    assert mod.resolve_node_binary("biome", root, which=_no_which, is_windows=False) is None
    assert (
        mod.resolve_node_binary("biome", root, which=_biome_which, is_windows=False)
        == "/usr/bin/biome"
    )


def test_lint_prefers_biome_over_oxlint_and_package_script(tmp_path: Path) -> None:
    mod = _load_module()
    _write_package_json(tmp_path, scripts={"lint": "eslint ."})
    bin_dir = tmp_path / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    biome_bin = bin_dir / ("biome.cmd" if sys.platform == "win32" else "biome")
    biome_bin.write_text("", encoding="utf-8")
    oxlint_bin = bin_dir / ("oxlint.cmd" if sys.platform == "win32" else "oxlint")
    oxlint_bin.write_text("", encoding="utf-8")
    calls: list[tuple[list[str], Path, int]] = []

    def fake_runner(argv: Sequence[str], cwd: Path, timeout: int) -> int:
        calls.append((list(argv), cwd, timeout))
        return 0

    rc = mod.main(
        ["lint", "--root", str(tmp_path)],
        which=_no_which,
        runner=fake_runner,
    )

    assert rc == 0
    assert calls == [([str(biome_bin.resolve()), "check", "."], tmp_path.resolve(), 300)]


def test_lint_uses_oxlint_when_biome_absent_even_without_lint_script(tmp_path: Path) -> None:
    mod = _load_module()
    _write_package_json(tmp_path, scripts={})
    calls: list[tuple[list[str], Path, int]] = []

    def fake_which(name: str) -> str | None:
        if name == "oxlint":
            return "/usr/local/bin/oxlint"
        return None

    def fake_runner(argv: Sequence[str], cwd: Path, timeout: int) -> int:
        calls.append((list(argv), cwd, timeout))
        return 1

    rc = mod.main(
        ["lint", "--root", str(tmp_path)],
        which=fake_which,
        runner=fake_runner,
    )

    assert rc == 1
    assert calls == [(["/usr/local/bin/oxlint", "."], tmp_path.resolve(), 300)]


@pytest.mark.parametrize("exit_code", [0, 1])
def test_dead_code_runs_knip_when_present_and_forwards_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    mod = _load_module()
    _write_package_json(tmp_path)
    bin_dir = tmp_path / "node_modules" / ".bin"
    bin_dir.mkdir(parents=True)
    knip_bin = bin_dir / ("knip.cmd" if sys.platform == "win32" else "knip")
    knip_bin.write_text("", encoding="utf-8")
    invocations: list[tuple[list[str], Path | str | None, bool, int | None]] = []

    def fake_subprocess_run(
        argv: Sequence[str],
        *,
        cwd: Path | str | None = None,
        shell: bool = False,
        timeout: int | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        invocations.append((list(argv), cwd, shell, timeout))
        assert check is False
        return subprocess.CompletedProcess(list(argv), exit_code)

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)

    rc = mod.main(["dead-code", "--root", str(tmp_path)], which=_no_which)

    assert rc == exit_code
    assert invocations == [([str(knip_bin.resolve())], tmp_path.resolve(), False, 300)]


def test_dead_code_skips_when_knip_absent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write_package_json(tmp_path)
    calls: list[list[str]] = []

    def fake_runner(argv: Sequence[str], cwd: Path, timeout: int) -> int:
        calls.append(list(argv))
        return 1

    rc = mod.main(
        ["dead-code", "--root", str(tmp_path)],
        which=_no_which,
        runner=fake_runner,
    )
    out = capsys.readouterr().out

    assert rc == 0
    assert "[node-gate] SKIP: knip not found in node_modules/.bin or PATH" in out
    assert calls == []


def test_script_forbids_npx_y_and_at_latest() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    assert "npx -y" not in source
    assert "@latest" not in source
    assert "shell=True" not in source
