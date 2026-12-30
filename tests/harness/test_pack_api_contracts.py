"""Tests for the api-contracts pack OpenAPI lint gate (check_openapi_contracts.py)."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol, cast

import config
import pytest
import verify

SCRIPT_PATH = (
    config.REPO_ROOT
    / "harness"
    / "packs"
    / "api-contracts"
    / "scripts"
    / "check_openapi_contracts.py"
)


class _RunnerProto(Protocol):
    def __call__(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]: ...


class _OpenApiModule(Protocol):
    def discover_specs(
        self,
        root: Path,
        explicit_paths: Sequence[str] = (),
        *,
        base_path: Path | None = None,
    ) -> list[tuple[Path, Path | None]]: ...

    def main(
        self,
        argv: Sequence[str] | None = None,
        *,
        which: Callable[[str], str | None] | None = None,
        runner: _RunnerProto | None = None,
    ) -> int: ...


def _load_module() -> _OpenApiModule:
    assert SCRIPT_PATH.is_file(), f"missing script: {SCRIPT_PATH}"
    spec = importlib.util.spec_from_file_location("check_openapi_contracts", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_openapi_contracts"] = module
    spec.loader.exec_module(module)
    return cast(_OpenApiModule, module)


def _no_which(_name: str) -> str | None:
    return None


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


VALID_YAML = (
    "openapi: 3.1.0\n"
    "info:\n"
    "  title: Orders API\n"
    "  version: 1.0.0\n"
    "paths:\n"
    "  /orders:\n"
    "    get:\n"
    "      summary: List orders\n"
)

VALID_SWAGGER_JSON = json.dumps(
    {
        "swagger": "2.0",
        "info": {"title": "Legacy API", "version": "1.0"},
        "paths": {"/health": {"get": {"responses": {"200": {"description": "OK"}}}}},
    },
    indent=2,
)


def test_api_contracts_pack_registers_openapi_lint_and_preserves_contract_hashes() -> None:
    pack = config.load_pack(config.REPO_ROOT, "api-contracts")
    gates = {gate.name: gate for gate in pack.gates}

    assert tuple(pack.gates[i].name for i in range(len(pack.gates))) == (
        "contract-hashes",
        "openapi-lint",
    )

    ch_gate = gates["contract-hashes"]
    assert ch_gate.group == "stack"
    assert ch_gate.fast is True
    assert ch_gate.timeout == 120
    assert ch_gate.requires_glob == "contracts/**/*.sha256"
    assert ch_gate.command == (
        "python",
        "harness/packs/api-contracts/scripts/check_contract_hashes.py",
    )

    oa_gate = gates["openapi-lint"]
    assert oa_gate.group == "stack"
    assert oa_gate.fast is True
    assert oa_gate.timeout == 180
    assert oa_gate.requires_glob == "**/openapi*.y*ml, **/openapi*.json, contracts/**/*.y*ml"
    assert oa_gate.command == (
        "python",
        "harness/packs/api-contracts/scripts/check_openapi_contracts.py",
    )
    assert any(word in oa_gate.hint.lower() for word in ("corrija", "contrato", "openapi"))


@pytest.mark.parametrize(
    ("rel_path", "should_run"),
    [
        ("README.md", False),
        ("src/app.py", False),
        ("contracts/orders.schema.json", False),
        ("openapi.yaml", True),
        ("docs/api/openapi.v1.json", True),
        ("contracts/orders.yml", True),
        ("contracts/v1/users.yaml", True),
    ],
)
def test_openapi_lint_skip_reason_follows_requires_glob(
    tmp_path: Path, rel_path: str, should_run: bool
) -> None:
    pack = config.load_pack(config.REPO_ROOT, "api-contracts")
    gate = next(g for g in pack.gates if g.name == "openapi-lint")
    _write(tmp_path / rel_path, "{}\n")

    reason = verify.skip_reason(gate, tmp_path)

    if should_run:
        assert reason is None
    else:
        assert reason is not None


def test_discovery_excludes_base_ignored_dirs_and_escaping_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    project = tmp_path / "project"
    spec_main = _write(project / "contracts" / "orders.yaml", VALID_YAML)
    spec_base = _write(project / "contracts" / "orders.base.yaml", VALID_YAML)
    spec_json = _write(project / "api" / "openapi.v1.json", VALID_SWAGGER_JSON)
    _write(project / "api" / "openapi.v1.base.json", VALID_SWAGGER_JSON)

    # Ignored directories must never be collected
    _write(project / ".git" / "openapi.yaml", VALID_YAML)
    _write(project / ".venv" / "openapi.yaml", VALID_YAML)
    _write(project / "node_modules" / "pkg" / "openapi.yaml", VALID_YAML)

    outside = tmp_path / "outside.yaml"
    _write(outside, VALID_YAML)
    link = project / "contracts" / "evil.yaml"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        _write(link, VALID_YAML)
        real_resolve = Path.resolve

        def fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == link:
                return real_resolve(outside, strict=strict)
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    pairs = mod.discover_specs(project)

    assert pairs == [
        (spec_json.resolve(), (project / "api" / "openapi.v1.base.json").resolve()),
        (spec_main.resolve(), spec_base.resolve()),
    ]


def test_discovery_pairs_explicit_base_flag(tmp_path: Path) -> None:
    mod = _load_module()
    spec = _write(tmp_path / "openapi.yaml", VALID_YAML)
    explicit_base = _write(tmp_path / "snapshots" / "v0.yaml", VALID_YAML)

    pairs = mod.discover_specs(tmp_path, base_path=Path("snapshots/v0.yaml"))

    assert pairs == [(spec.resolve(), explicit_base.resolve())]


def test_prefer_binary_runs_vacuum_and_oasdiff_with_base(tmp_path: Path) -> None:
    mod = _load_module()
    spec = _write(tmp_path / "contracts" / "orders.yaml", VALID_YAML)
    base = _write(tmp_path / "contracts" / "orders.base.yaml", VALID_YAML)

    calls: list[tuple[list[str], Path, int]] = []

    def fake_which(name: str) -> str | None:
        return {"vacuum": "/usr/bin/vacuum", "oasdiff": "/usr/bin/oasdiff"}.get(name)

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append((list(argv), cwd, timeout))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(["--root", str(tmp_path)], which=fake_which, runner=fake_runner)

    assert rc == 0
    assert calls == [
        (["/usr/bin/vacuum", "lint", str(spec.resolve())], tmp_path.resolve(), 60),
        (
            ["/usr/bin/oasdiff", "breaking", str(base.resolve()), str(spec.resolve())],
            tmp_path.resolve(),
            60,
        ),
    ]


def test_prefer_binary_oasdiff_without_base_emits_info_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "openapi.yaml", VALID_YAML)
    calls: list[list[str]] = []

    def fake_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/oasdiff" if name == "oasdiff" else None,
        runner=fake_runner,
    )
    out = capsys.readouterr().out

    assert rc == 0
    assert calls == []
    assert "[openapi-lint] INFO:" in out


@pytest.mark.parametrize("tool_name", ["vacuum", "oasdiff"])
def test_prefer_binary_fails_on_nonzero_timeout_and_oserror(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tool_name: str
) -> None:
    mod = _load_module()
    _write(tmp_path / "openapi.yaml", VALID_YAML)
    _write(tmp_path / "openapi.base.yaml", VALID_YAML)

    def which_fn(name: str) -> str | None:
        return f"/usr/bin/{tool_name}" if name == tool_name else None

    def fail_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(argv), 1, stdout="breaking violation\n", stderr="")

    assert mod.main(["--root", str(tmp_path)], which=which_fn, runner=fail_runner) == 1
    assert tool_name in capsys.readouterr().err

    def timeout_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(list(argv), timeout)

    assert mod.main(["--root", str(tmp_path)], which=which_fn, runner=timeout_runner) == 1
    assert "timed out" in capsys.readouterr().err

    def oserror_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        raise OSError("exec error")

    assert mod.main(["--root", str(tmp_path)], which=which_fn, runner=oserror_runner) == 1
    assert "failed to execute" in capsys.readouterr().err


def test_default_runner_uses_shell_false_and_timeout_60(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    spec = _write(tmp_path / "openapi.yaml", VALID_YAML)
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
        which=lambda name: "/usr/bin/vacuum" if name == "vacuum" else None,
    )

    assert rc == 0
    assert seen == [
        (["/usr/bin/vacuum", "lint", str(spec.resolve())], tmp_path.resolve(), False, 60)
    ]


def test_stdlib_fallback_passes_valid_json_and_yaml_with_info_notice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "openapi.yaml", VALID_YAML)
    _write(tmp_path / "api" / "openapi.v2.json", VALID_SWAGGER_JSON)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    out = capsys.readouterr().out

    assert rc == 0
    assert "[openapi-lint] INFO:" in out


@pytest.mark.parametrize(
    ("rel_path", "content", "expected_rule"),
    [
        ("openapi.json", "{broken json", "openapi-json-syntax"),
        ("openapi.json", json.dumps({"info": {}, "paths": {}}), "openapi-version"),
        ("openapi.json", json.dumps({"openapi": "3.1.0", "paths": {}}), "openapi-info"),
        ("openapi.json", json.dumps({"openapi": "3.1.0", "info": {}}), "openapi-paths"),
        (
            "openapi.yaml",
            "openapi: 3.1.0\n\tinfo:\n  title: Bad\npaths: {}\n",
            "openapi-yaml-syntax",
        ),
        ("openapi.yaml", "info:\n  title: No version\npaths: {}\n", "openapi-version"),
        ("openapi.yaml", "openapi: 3.1.0\npaths: {}\n", "openapi-info"),
        ("contracts/api.yml", "openapi: 3.1.0\ninfo:\n  title: X\n", "openapi-paths"),
    ],
)
def test_stdlib_fallback_rejects_malformed_specs_with_file_line_rule(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    rel_path: str,
    content: str,
    expected_rule: str,
) -> None:
    mod = _load_module()
    _write(tmp_path / rel_path, content)

    rc = mod.main(["--root", str(tmp_path)], which=_no_which)
    err = capsys.readouterr().err

    assert rc == 1
    assert f"{rel_path}:" in err
    assert f"[{expected_rule}]" in err


def test_stdlib_checks_still_run_even_when_vacuum_returns_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_module()
    _write(tmp_path / "openapi.yaml", "openapi: 3.1.0\ninfo:\n  title: Missing paths\n")

    def clean_runner(
        argv: Sequence[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(argv), 0, stdout="", stderr="")

    rc = mod.main(
        ["--root", str(tmp_path)],
        which=lambda name: "/usr/bin/vacuum" if name == "vacuum" else None,
        runner=clean_runner,
    )
    err = capsys.readouterr().err

    assert rc == 1
    assert "openapi.yaml:1: [openapi-paths]" in err


def test_contract_hashes_remains_intact_alongside_openapi_lint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hash_script = (
        config.REPO_ROOT
        / "harness"
        / "packs"
        / "api-contracts"
        / "scripts"
        / "check_contract_hashes.py"
    )
    spec = importlib.util.spec_from_file_location("check_contract_hashes_intact", hash_script)
    assert spec is not None and spec.loader is not None
    hash_mod = importlib.util.module_from_spec(spec)
    sys.modules["check_contract_hashes_intact"] = hash_mod
    spec.loader.exec_module(hash_mod)

    (tmp_path / ".git").mkdir()
    schema = _write(tmp_path / "contracts" / "order.v1.schema.json", '{"type": "object"}\r\n')
    assert hash_mod.main(["--root", str(tmp_path), "--write", str(schema)]) == 0
    capsys.readouterr()

    sidecar = tmp_path / "contracts" / "order.v1.schema.sha256"
    assert sidecar.is_file()
    assert hash_mod.main(["--root", str(tmp_path)]) == 0
    capsys.readouterr()

    schema.write_text('{"type": "array"}\n', encoding="utf-8")
    assert hash_mod.main(["--root", str(tmp_path)]) == 1
    assert "SHA-256 mismatch" in capsys.readouterr().err
