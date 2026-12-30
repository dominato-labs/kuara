"""End-to-end adoption of the kit by an existing Antigravity project (Requisito 12).

A synthetic adopter repository (Fixture de adotante) is created under pytest's temporary
directories with `git init`: a third-party hooks group, a git-ignored folder holding a file the
untrusted scanner would reject, and a legacy spec folder outside the validator format. The
kit is projected with this repository's `cli.py init --force` and the target's own sensors run
as subprocesses from the target. Everything is local: `git` and `sys.executable` only.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_CLI = REPO_ROOT / "scripts" / "harness" / "cli.py"
HOOKS_REL = ".agents/hooks.json"
HOOKS_TAMPER = f"modified protected harness file: {HOOKS_REL}"
THIRD_PARTY_NAME = "meu-grupo"
THIRD_PARTY_GROUP: dict[str, Any] = {
    "PreToolUse": [
        {
            "matcher": "",
            "hooks": [{"type": "command", "command": "python ../tools/meu_hook.py", "timeout": 10}],
        }
    ]
}
IGNORED_NOTE = "ignored/nota.md"
LEGACY_SPEC = "specs/_legado/requirements.md"
GIT_TIMEOUT = 60
RUN_TIMEOUT = 300
SECOND_RUN_DONE = "HARNESS INIT DONE: 0 file(s) written"
SENSORS = (
    ("check_structure.py",),
    ("check_controls.py",),
    ("check_untrusted.py",),
    ("validate_spec.py", "--all"),
)

Doc = dict[str, Any]


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, timeout=GIT_TIMEOUT, check=True
    )


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=RUN_TIMEOUT,
        check=False,
    )


def _run_init(target: Path) -> subprocess.CompletedProcess[str]:
    return _run(target, str(SOURCE_CLI), "init", "--target", str(target), "--vendored", "--force")


def _run_sensor(target: Path, script: str, *args: str) -> subprocess.CompletedProcess[str]:
    return _run(target, f".harness/runtime/{script}", *args)


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _read_hooks(target: Path) -> Doc:
    return cast(Doc, json.loads((target / HOOKS_REL).read_text(encoding="utf-8")))


def build_antigravity_adopter(root: Path) -> Path:
    """Fixture de adotante, Antigravity dialect (Requisito 12.1), before any `init`."""
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    hooks = {THIRD_PARTY_NAME: copy.deepcopy(THIRD_PARTY_GROUP)}
    _write(root, HOOKS_REL, json.dumps(hooks, indent=2) + "\n")
    _write(root, "tools/meu_hook.py", "import sys\n\nsys.exit(0)\n")
    _write(root, ".gitignore", "ignored/\n")
    # A zero-width space the untrusted scanner reports, built at runtime (no literal in this file).
    _write(root, IGNORED_NOTE, f"# Nota local\n\nTexto{chr(0x200B)}oculto.\n")
    _write(root, LEGACY_SPEC, "# Spec antiga\n\nTexto livre, sem criterios EARS.\n")
    return root


@pytest.fixture
def antigravity_adopter(tmp_path: Path) -> Path:
    return build_antigravity_adopter(tmp_path / "projeto-adotante")


@pytest.fixture(scope="module")
def adopted(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The adopter after `init --force`, with every file staged; tests only read it."""
    target = build_antigravity_adopter(tmp_path_factory.mktemp("adoption") / "projeto-adotante")
    proc = _run_init(target)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    _git(target, "add", "-A")
    return target


@pytest.fixture
def adopted_copy(adopted: Path, tmp_path: Path) -> Path:
    """A private copy of the adopted target for tests that change it."""
    copy_root = tmp_path / "projeto-adotante"
    shutil.copytree(adopted, copy_root, ignore=shutil.ignore_patterns("__pycache__"))
    return copy_root


def _change_kit_timeout(target: Path) -> None:
    doc = _read_hooks(target)
    doc["harness-guards"]["PreToolUse"][0]["hooks"][0]["timeout"] = 1
    _write(target, HOOKS_REL, json.dumps(doc, indent=2) + "\n")


def test_fixture_ignored_file_fails_when_explicit(adopted: Path) -> None:
    proc = _run_sensor(adopted, "check_untrusted.py", IGNORED_NOTE)

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert IGNORED_NOTE in proc.stdout


def test_init_force_twice_writes_nothing(antigravity_adopter: Path) -> None:
    first = _run_init(antigravity_adopter)
    assert first.returncode == 0, first.stdout + first.stderr

    second = _run_init(antigravity_adopter)

    assert second.returncode == 0, second.stdout + second.stderr
    assert SECOND_RUN_DONE in second.stdout


def test_init_keeps_project_content(antigravity_adopter: Path) -> None:
    before = _read_hooks(antigravity_adopter)[THIRD_PARTY_NAME]

    proc = _run_init(antigravity_adopter)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _read_hooks(antigravity_adopter)[THIRD_PARTY_NAME] == before


@pytest.mark.parametrize("sensor", SENSORS, ids=lambda sensor: sensor[0])
def test_sensors_pass_after_init(adopted: Path, sensor: tuple[str, ...]) -> None:
    script, *args = sensor

    proc = _run_sensor(adopted, script, *args)

    assert proc.returncode == 0, f"{script} failed:\n{proc.stdout}\n{proc.stderr}"


def test_tamper_passes_after_init(adopted: Path) -> None:
    assert not (adopted / "scripts").exists()
    assert not (adopted / "harness").exists()
    assert (adopted / ".harness" / "config.toml").is_file()
    assert (adopted / ".harness" / "core.toml").is_file()
    assert (adopted / ".harness" / "baseline.json").is_file()
    proc = _run_sensor(adopted, "check_tamper.py")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "TAMPER CHECK PASSED" in proc.stdout


def test_controls_fail_on_kit_timeout_change(adopted_copy: Path) -> None:
    _change_kit_timeout(adopted_copy)

    proc = _run_sensor(adopted_copy, "check_controls.py")

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert HOOKS_TAMPER in proc.stdout


@pytest.mark.integration
def test_verify_controls_gate_fails_on_kit_change(adopted_copy: Path) -> None:
    _change_kit_timeout(adopted_copy)

    proc = _run_sensor(adopted_copy, "verify.py", "--group", "core")

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "GATE FAILED: controls" in proc.stdout
