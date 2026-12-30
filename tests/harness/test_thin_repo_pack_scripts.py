"""E2E regression tests for all runtime-dependent pack/policy scripts in Thin-Repo mode."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import check_structure
import config
import pytest
import verify

from kuara import cli

REPO_ROOT = config.REPO_ROOT
SCRIPTS_DIR = REPO_ROOT / "scripts" / "harness"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _make_fake_isolated_kuara_env(tmp_path: Path) -> dict[str, str]:
    """Create a synthetic uv-tool-like kuara installation directory and isolated env.

    Simulates a user running `python .harness/packs/...` with a Python interpreter
    that does NOT have `kuara` on `sys.path`, while `kuara` is installed in an
    isolated tool venv (`UV_TOOL_DIR/kuara/...`).
    """
    uv_tools = tmp_path / "uv_tools"
    kit_harness = (
        uv_tools / "kuara" / "Lib" / "site-packages" / "kuara" / "_kit" / "scripts" / "harness"
    )
    kit_harness.mkdir(parents=True)
    for mod_name in ("check_secrets.py", "_shell_tokens.py", "config.py"):
        shutil.copy2(SCRIPTS_DIR / mod_name, kit_harness / mod_name)

    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"PYTHONPATH", "KUARA_HARNESS_ROOT", "UV_TOOL_DIR"}
    }
    env["UV_TOOL_DIR"] = str(uv_tools)
    env["PYTHONUTF8"] = "1"
    return env


def _bootstrap_thin_repo(consumer: Path) -> None:
    consumer.mkdir(parents=True, exist_ok=True)
    packs = ",".join(
        [
            "python",
            "github",
            "terraform",
            "api-contracts",
            "web-ui",
            "web-bff",
            "data-contracts",
            "data-engineering",
            "ai-agents",
            "bi-pbip",
            "databricks",
            "research-guard",
            "release-craft",
        ]
    )
    rc = cli.main(
        [
            "init",
            "--target",
            str(consumer),
            "--agent",
            "antigravity",
            "--profile",
            "2",
            "--packs",
            packs,
        ]
    )
    assert rc == 0
    assert not (consumer / ".harness" / "runtime").exists()
    assert not (consumer / ".harness" / "core.toml").exists()

    # Minimal valid artifacts so each pack gate actually runs and validates content.
    payload = (
        '{"$id": "sample.schema.json", "title": "Sample", "version": "1.0.0", '
        '"type": "object", "properties": {"id": {"type": "string"}}}\n'
    )
    _write(consumer / "contracts" / "sample.schema.json", payload)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    _write(
        consumer / "contracts" / "sample.schema.json.sha256",
        f"{digest}  contracts/sample.schema.json\n",
    )

    _write(
        consumer / ".github" / "workflows" / "ci.yml",
        (
            "name: CI\n"
            "on:\n"
            "  pull_request:\n"
            "permissions:\n"
            "  contents: read\n"
            "concurrency:\n"
            "  group: ci-${{ github.ref }}\n"
            "  cancel-in-progress: true\n"
            "jobs:\n"
            "  test:\n"
            "    runs-on: ubuntu-24.04\n"
            "    timeout-minutes: 10\n"
            "    steps:\n"
            "      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683\n"
            "        with:\n"
            "          persist-credentials: false\n"
        ),
    )
    _write(
        consumer / "src" / "etl.py",
        "def transform(items: list[int]) -> list[int]:\n    return items\n",
    )
    _write(
        consumer / "databricks.yml",
        "bundle:\n  name: demo\ntargets:\n  dev:\n    default: true\n",
    )
    _write(
        consumer / "index.html",
        '<html lang="pt-BR"><body><main>OK</main></body></html>\n',
    )


def test_thin_repo_pack_scripts_run_via_kuara_verify(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    consumer = tmp_path / "thin_consumer"
    _bootstrap_thin_repo(consumer)
    capsys.readouterr()

    # Run all stack pack gates via kuara verify (Thin-Repo mode)
    rc = cli.main(["verify", "--group", "stack"], cwd=consumer)
    out = capsys.readouterr().out
    assert rc == 0, f"kuara verify --group stack failed:\n{out}"
    assert verify.SUCCESS_BANNER in out


def test_thin_repo_pack_scripts_run_directly_without_kuara_on_sys_path(
    tmp_path: Path,
) -> None:
    consumer = tmp_path / "thin_direct"
    _bootstrap_thin_repo(consumer)
    isolated_env = _make_fake_isolated_kuara_env(tmp_path)

    # All 5 check_secrets-dependent pack scripts + check_github_workflows.py
    direct_scripts = [
        consumer / ".harness" / "packs" / "api-contracts" / "scripts" / "check_contract_hashes.py",
        consumer / ".harness" / "packs" / "data-contracts" / "scripts" / "check_data_contracts.py",
        (
            consumer
            / ".harness"
            / "packs"
            / "data-engineering"
            / "scripts"
            / "check_spark_antipatterns.py"
        ),
        consumer / ".harness" / "packs" / "bi-pbip" / "scripts" / "check_pbip_sanity.py",
        consumer / ".harness" / "packs" / "databricks" / "scripts" / "check_dabs_sanity.py",
        consumer / ".harness" / "packs" / "github" / "scripts" / "check_github_workflows.py",
    ]
    for script in direct_scripts:
        assert script.is_file(), f"missing projected script: {script}"
        proc = subprocess.run(
            [sys.executable, "-S", str(script)],
            cwd=consumer,
            env=isolated_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, (
            f"Direct execution failed for {script.name} (rc={proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )

    # PreToolUse hook terraform_guard.py (runs with cwd=.agents/ and isolated Python)
    tf_guard = consumer / ".harness" / "packs" / "terraform" / "scripts" / "terraform_guard.py"
    assert tf_guard.is_file()
    safe_payload = json.dumps(
        {
            "toolCall": {"name": "run_command", "args": {"CommandLine": "terraform plan"}},
            "conversationId": "conv-thin-direct",
        }
    )
    tf_proc = subprocess.run(
        [sys.executable, "-S", str(tf_guard)],
        cwd=consumer / ".agents",
        input=safe_payload,
        env=isolated_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert tf_proc.returncode == 0, f"stderr={tf_proc.stderr}"
    assert tf_proc.stdout.strip() == "", f"unexpected deny in thin-repo hook: {tf_proc.stdout}"


def test_thin_repo_fix_hints_mention_kuara_instead_of_missing_runtime(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    thin = tmp_path / "thin_hint"
    _write(thin / ".harness" / "config.toml", '[project]\nname = "x"\n')

    # 1. check_structure.main on DOTDIR_LAYOUT mentions kuara hook in fix hint
    rc_struct = check_structure.main(["--repo-root", str(thin)])
    out_struct = capsys.readouterr().out
    assert rc_struct == 1
    assert "kuara hook" in out_struct

    # 2. config.resolve_pack_dir in Thin-Repo suggests `kuara init --packs`
    with pytest.raises(config.ConfigError) as exc_info:
        config.resolve_pack_dir(thin, "github")
    assert "kuara init --packs github" in str(exc_info.value)

    # 3. verify.main on invalid Thin-Repo config points to kuara reference, not missing runtime
    _write(thin / ".harness" / "config.toml", "not valid toml = [\n")
    rc = verify.main(
        ["--repo-root", str(thin)],
        harness_root=REPO_ROOT,
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "kuara" in out.lower()


def test_thin_repo_kuara_harness_root_env_resolves_without_uv_tool_dir(
    tmp_path: Path,
) -> None:
    consumer = tmp_path / "thin_env_root"
    _bootstrap_thin_repo(consumer)

    fake_root = tmp_path / "custom_harness_root"
    kit_harness = fake_root / "scripts" / "harness"
    kit_harness.mkdir(parents=True)
    for mod_name in ("check_secrets.py", "_shell_tokens.py", "config.py"):
        shutil.copy2(SCRIPTS_DIR / mod_name, kit_harness / mod_name)

    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"PYTHONPATH", "UV_TOOL_DIR", "APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME"}
    }
    env["KUARA_HARNESS_ROOT"] = str(fake_root)
    env["PYTHONUTF8"] = "1"
    env["HOME"] = str(tmp_path / "empty_home")
    env["USERPROFILE"] = str(tmp_path / "empty_home")
    env["PATH"] = ""

    for script in (
        consumer / ".harness" / "packs" / "api-contracts" / "scripts" / "check_contract_hashes.py",
        consumer / ".harness" / "packs" / "github" / "scripts" / "check_github_workflows.py",
    ):
        proc = subprocess.run(
            [sys.executable, "-S", str(script)],
            cwd=consumer,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, f"{script.name}: {proc.stdout}\n{proc.stderr}"


def test_thin_repo_pack_scripts_fail_closed_when_runtime_absent(
    tmp_path: Path,
) -> None:
    consumer = tmp_path / "thin_no_runtime"
    _bootstrap_thin_repo(consumer)

    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "PYTHONPATH",
            "KUARA_HARNESS_ROOT",
            "UV_TOOL_DIR",
            "APPDATA",
            "LOCALAPPDATA",
            "XDG_DATA_HOME",
        }
    }
    env["PYTHONUTF8"] = "1"
    env["HOME"] = str(tmp_path / "empty_home")
    env["USERPROFILE"] = str(tmp_path / "empty_home")
    env["PATH"] = ""

    script = (
        consumer / ".harness" / "packs" / "api-contracts" / "scripts" / "check_contract_hashes.py"
    )
    proc = subprocess.run(
        [sys.executable, "-S", str(script)],
        cwd=consumer,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert proc.returncode == 1
    assert "harness runtime not found" in (proc.stdout + proc.stderr)
