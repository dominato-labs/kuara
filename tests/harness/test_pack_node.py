"""Unit tests for the node pack multi-lockfile gate runner (run_node_gate.py)."""

from __future__ import annotations

import importlib.util
import json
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
    tmp_path: Path, gate: str, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write_package_json(tmp_path, scripts={"build": "tsc"})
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
