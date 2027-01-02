"""Offline tests for .github/workflows/seal-baseline.yml and ADR-0022."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Protocol, cast

import config
import pytest

WORKFLOW_LINT_SCRIPT = (
    config.REPO_ROOT / "harness" / "packs" / "github" / "scripts" / "check_github_workflows.py"
)
SEAL_WORKFLOW_PATH = config.REPO_ROOT / ".github" / "workflows" / "seal-baseline.yml"
ADR_0022_PATH = config.REPO_ROOT / "docs" / "adr" / "0022-workflow-dispatch-baseline-sealing.md"

CHECKOUT_ACTION_REF = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
# Built at runtime so this test never embeds literal double opening braces (LEAK_TERMS).
EXPR_OPEN = "$" + "{" + "{"
EXPR_CLOSE = "}" + "}"
RUN_KEY_RE = re.compile(r"^(?P<indent>\s*)(?:-\s+)?run:\s*(?P<rhs>.*)$")
USES_RE = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)", re.MULTILINE)
VALID_SHA = "a1b2c3d4" * 5


class _ViolationProto(Protocol):
    rel: str
    line: int
    rule: str
    message: str
    severity: str

    def format(self) -> str: ...


class _WorkflowLintModule(Protocol):
    def lint_workflow_text(
        self,
        text: str,
        rel: str,
        *,
        strict_finops: bool = False,
    ) -> list[_ViolationProto]: ...


def _load_lint_module() -> _WorkflowLintModule:
    assert WORKFLOW_LINT_SCRIPT.is_file(), f"missing script: {WORKFLOW_LINT_SCRIPT}"
    spec = importlib.util.spec_from_file_location("check_github_workflows", WORKFLOW_LINT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_github_workflows"] = module
    spec.loader.exec_module(module)
    return cast(_WorkflowLintModule, module)


def _extract_run_blocks(text: str) -> list[str]:
    """Extract inline and block-scalar `run:` script bodies by indentation."""
    blocks: list[str] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        match = RUN_KEY_RE.match(lines[i])
        if match is None:
            i += 1
            continue
        base_indent = len(match.group("indent"))
        rhs = match.group("rhs").strip()
        if rhs.startswith(("|", ">")):
            block_lines: list[str] = []
            block_indent: int | None = None
            i += 1
            while i < len(lines):
                raw = lines[i]
                if not raw.strip():
                    block_lines.append("")
                    i += 1
                    continue
                curr_indent = len(raw) - len(raw.lstrip(" "))
                if curr_indent <= base_indent:
                    break
                if block_indent is None:
                    block_indent = curr_indent
                block_lines.append(raw[block_indent:] if len(raw) >= block_indent else raw.lstrip())
                i += 1
            blocks.append("\n".join(block_lines))
        else:
            blocks.append(rhs)
            i += 1
    return blocks


def _section_block(text: str, header: str) -> str:
    """Extract lines belonging to a top-level or indented YAML mapping block."""
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if line.strip() == header:
            header_indent = len(line) - len(line.lstrip(" "))
            collected = [line]
            for next_line in lines[idx + 1 :]:
                if not next_line.strip():
                    collected.append(next_line)
                    continue
                curr_indent = len(next_line) - len(next_line.lstrip(" "))
                if curr_indent <= header_indent:
                    break
                collected.append(next_line)
            return "\n".join(collected)
    return ""


def _extract_steps(job_text: str) -> list[str]:
    """Split a job YAML mapping's `steps:` list into individual step text blocks."""
    steps_block = _section_block(job_text, "steps:")
    if not steps_block:
        return []
    lines = steps_block.splitlines()[1:]
    steps: list[str] = []
    current: list[str] = []
    step_indent: int | None = None
    for line in lines:
        stripped = line.lstrip(" ")
        if stripped.startswith("- "):
            indent = len(line) - len(stripped)
            if step_indent is None:
                step_indent = indent
            if indent == step_indent:
                if current:
                    steps.append("\n".join(current))
                current = [line]
                continue
        if current:
            current.append(line)
    if current:
        steps.append("\n".join(current))
    return steps


def _step_by_name(job_text: str, name: str) -> str:
    """Return the single step block matching `- name: <name>`."""
    matches = [
        step
        for step in _extract_steps(job_text)
        if re.search(rf"(?m)^\s*-\s+name:\s*{re.escape(name)}\s*$", step)
    ]
    assert len(matches) == 1, f"expected exactly one step named {name!r}, found {len(matches)}"
    return matches[0]


def _seal_job_text() -> str:
    text = SEAL_WORKFLOW_PATH.read_text(encoding="utf-8")
    job = _section_block(_section_block(text, "jobs:"), "seal:")
    assert job, "missing `seal` job"
    return job


def _fake_token() -> str:
    """Construct a synthetic token at runtime so secret scanners stay silent."""
    return "fake" + "-gh-token"


def _isolated_env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    env.update(extra)
    return env


def _run_git(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Maintainer",
            "-c",
            "user.email=maintainer@example.invalid",
            *args,
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=check,
        timeout=15,
    )


def _setup_local_repo_with_origin(
    tmp_path: Path,
    *,
    branch: str = "feat/test-seal",
) -> tuple[Path, Path, str]:
    """Create a local bare origin repository and clone with `main` and a feature branch."""
    env = _isolated_env(tmp_path)
    origin = tmp_path / "origin.git"
    repo = tmp_path / "repo"

    _run_git(["init", "--bare", str(origin)], cwd=tmp_path, env=env)
    _run_git(["symbolic-ref", "HEAD", "refs/heads/main"], cwd=origin, env=env)
    _run_git(["clone", str(origin), str(repo)], cwd=tmp_path, env=env)
    _run_git(["checkout", "-b", "main"], cwd=repo, env=env)

    (repo / "README.md").write_text("initial\n", encoding="utf-8")
    (repo / "docs" / "adr").mkdir(parents=True)
    (repo / "docs" / "adr" / "0000-template.md").write_text("# Template\n", encoding="utf-8")
    (repo / "harness").mkdir(parents=True)
    (repo / "harness" / "baseline.json").write_text('{"version": 1}\n', encoding="utf-8")

    _run_git(["add", "."], cwd=repo, env=env)
    _run_git(["commit", "-m", "chore: initial commit"], cwd=repo, env=env)
    _run_git(["push", "-u", "origin", "main"], cwd=repo, env=env)

    _run_git(["checkout", "-b", branch], cwd=repo, env=env)
    (repo / "README.md").write_text("feature change\n", encoding="utf-8")
    _run_git(["add", "README.md"], cwd=repo, env=env)
    _run_git(["commit", "-m", "feat: branch change without ADR"], cwd=repo, env=env)
    _run_git(["push", "-u", "origin", branch], cwd=repo, env=env)

    head_sha = _run_git(["rev-parse", "HEAD"], cwd=repo, env=env).stdout.strip()
    return origin, repo, head_sha


def test_seal_workflow_passes_github_workflow_lint_strict_finops() -> None:
    assert SEAL_WORKFLOW_PATH.is_file(), f"missing workflow file: {SEAL_WORKFLOW_PATH}"
    mod = _load_lint_module()
    text = SEAL_WORKFLOW_PATH.read_text(encoding="utf-8")
    violations = mod.lint_workflow_text(
        text,
        ".github/workflows/seal-baseline.yml",
        strict_finops=True,
    )
    assert violations == [], [v.format() for v in violations]


def test_workflow_trigger_and_inputs() -> None:
    text = SEAL_WORKFLOW_PATH.read_text(encoding="utf-8")
    on_block = _section_block(text, "on:")
    assert on_block, "missing top-level `on:` trigger block"

    dispatch_block = _section_block(on_block, "workflow_dispatch:")
    assert dispatch_block, "missing `workflow_dispatch:` trigger"
    for forbidden_trigger in (
        "push:",
        "pull_request:",
        "pull_request_target:",
        "schedule:",
        "workflow_call:",
    ):
        assert re.search(rf"(?m)^\s*{re.escape(forbidden_trigger)}", on_block) is None, (
            f"unexpected trigger {forbidden_trigger!r}"
        )

    inputs_block = _section_block(dispatch_block, "inputs:")
    branch_block = _section_block(inputs_block, "branch:")
    expected_sha_block = _section_block(inputs_block, "expected_sha:")
    assert branch_block, "missing `branch` input"
    assert expected_sha_block, "missing `expected_sha` input"

    for input_name, block in (("branch", branch_block), ("expected_sha", expected_sha_block)):
        assert re.search(r"(?m)^\s+required:\s*true\s*$", block) is not None, (
            f"input {input_name!r} must be required"
        )
        assert re.search(r"(?m)^\s+type:\s*string\s*$", block) is not None, (
            f"input {input_name!r} must have type string"
        )


def test_permissions_and_hardening() -> None:
    text = SEAL_WORKFLOW_PATH.read_text(encoding="utf-8")

    assert re.search(r"(?m)^permissions:\s*\{\}\s*$", text) is not None
    write_lines = re.findall(r"(?m)^.*\bwrite\b.*$", text)
    assert len(write_lines) == 1
    assert write_lines[0].strip() == "contents: write"

    for forbidden in ("write-all", "id-token", "packages:", "actions:"):
        assert forbidden not in text

    concurrency_block = _section_block(text, "concurrency:")
    assert concurrency_block, "missing `concurrency:` block"
    assert "cancel-in-progress: false" in concurrency_block

    seal_job = _seal_job_text()
    assert re.search(r"(?m)^    permissions:\n      contents: write$", seal_job) is not None
    job_lines = [line.strip() for line in seal_job.splitlines()]
    assert "if: github.ref == 'refs/heads/main'" in job_lines
    assert job_lines.index("if: github.ref == 'refs/heads/main'") < job_lines.index("steps:")
    assert "runs-on: ubuntu-24.04" in job_lines
    assert "timeout-minutes: 10" in job_lines


def test_actions_pinned_and_no_cache() -> None:
    text = SEAL_WORKFLOW_PATH.read_text(encoding="utf-8")
    refs = USES_RE.findall(text)
    assert refs == [CHECKOUT_ACTION_REF]

    seal_job = _seal_job_text()
    checkout_step = _step_by_name(seal_job, "Checkout target branch")
    assert "persist-credentials: false" in checkout_step
    assert "fetch-depth: 0" in checkout_step

    for forbidden in ("astral-sh/setup-uv", "uv sync", "enable-cache"):
        assert forbidden not in text

    seal_step = _step_by_name(seal_job, "Seal baseline and verify controls")
    seal_run = _extract_run_blocks(seal_step)[0]
    assert "python3 scripts/harness/check_tamper.py --update" in seal_run
    assert "python3 scripts/harness/check_controls.py" in seal_run


def test_inputs_and_token_isolation() -> None:
    text = SEAL_WORKFLOW_PATH.read_text(encoding="utf-8")
    run_blocks = _extract_run_blocks(text)
    assert len(run_blocks) >= 4
    for block in run_blocks:
        for line in block.splitlines():
            assert EXPR_OPEN not in line, f"expression found inside run block: {line}"

    seal_job = _seal_job_text()
    # Job-level `env:` is forbidden so tokens never leak into steps running branch code.
    assert re.search(r"(?m)^    env:", seal_job) is None

    seal_step = _step_by_name(seal_job, "Seal baseline and verify controls")
    assert "env:" not in seal_step
    assert "GH_TOKEN" not in seal_step
    assert "GITHUB_TOKEN" not in seal_step

    verify_step = _step_by_name(seal_job, "Verify expected SHA and ADR presence")
    commit_step = _step_by_name(seal_job, "Commit and push sealed baseline")
    for step_name, step_text in (
        ("Verify expected SHA and ADR presence", verify_step),
        ("Commit and push sealed baseline", commit_step),
    ):
        assert "core.hooksPath=/dev/null" in step_text, f"missing hooksPath disable in {step_name}"
        assert "GIT_CONFIG_COUNT=1" in step_text, f"missing GIT_CONFIG_COUNT in {step_name}"
        assert "GIT_CONFIG_KEY_0=" in step_text, f"missing GIT_CONFIG_KEY_0 in {step_name}"
        assert "GIT_CONFIG_VALUE_0=" in step_text, f"missing GIT_CONFIG_VALUE_0 in {step_name}"
        assert "::add-mask::" in step_text, f"missing ::add-mask:: in {step_name}"
        assert f"GH_TOKEN: {EXPR_OPEN} github.token {EXPR_CLOSE}" in step_text

    assert "--force" not in text
    assert "--force-with-lease" not in text
    assert 'push origin "HEAD:refs/heads/${TARGET_BRANCH}"' in commit_step


def test_input_validation_script_accepts_and_rejects_cases(tmp_path: Path) -> None:
    seal_job = _seal_job_text()
    validate_step = _step_by_name(seal_job, "Validate inputs")
    run_script = _extract_run_blocks(validate_step)[0]
    match = re.search(r"(?s)python3 - <<'PY'\n(.*?)\nPY\s*$", run_script)
    assert match is not None, "could not extract inline Python validator"
    py_script = match.group(1)

    def _run_validator(branch: str, expected_sha: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", py_script],
            cwd=tmp_path,
            env={"TARGET_BRANCH": branch, "EXPECTED_SHA": expected_sha},
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )

    for valid_branch in (
        "feat/reviewers-v2-core",
        "fix/bug-123",
        "chore/docs/sub_1.0",
    ):
        res = _run_validator(valid_branch, VALID_SHA)
        assert res.returncode == 0, f"expected valid branch {valid_branch!r}, stderr={res.stderr}"

    invalid_branches = (
        "",
        "main",
        "master",
        "feat/../evil",
        "feat//a",
        "feat/a@{1}",
        "-feat/a",
        "feat/a/",
        "feat/a.",
        "feat/a.lock",
        "feat/.hidden",
        "feat/" + "a" * 130,
        "other/branch",
        "feat/bad name",
        "feat/bad\nname",
    )
    for bad_branch in invalid_branches:
        res = _run_validator(bad_branch, VALID_SHA)
        assert res.returncode == 1, f"expected rejection for branch {bad_branch!r}"
        assert res.stderr.strip(), f"expected stderr message for branch {bad_branch!r}"

    invalid_shas = (
        "",
        "a" * 39,
        "a" * 41,
        "A" * 40,
        "g" * 40,
    )
    for bad_sha in invalid_shas:
        res = _run_validator("feat/reviewers-v2-core", bad_sha)
        assert res.returncode == 1, f"expected rejection for expected_sha {bad_sha!r}"
        assert res.stderr.strip(), f"expected stderr message for expected_sha {bad_sha!r}"


def test_expected_sha_and_adr_guard_behavior(tmp_path: Path) -> None:
    seal_job = _seal_job_text()
    verify_step = _step_by_name(seal_job, "Verify expected SHA and ADR presence")
    verify_script = _extract_run_blocks(verify_step)[0]

    _, repo, head_sha = _setup_local_repo_with_origin(tmp_path)
    base_env = _isolated_env(tmp_path, GH_TOKEN=_fake_token())

    def _run_verify(expected_sha: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-c", verify_script],
            cwd=repo,
            env={**base_env, "EXPECTED_SHA": expected_sha},
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )

    # Divergent expected_sha fails immediately before running ADR check.
    wrong_sha_res = _run_verify("0" * 40)
    assert wrong_sha_res.returncode == 1
    assert "does not match expected_sha" in wrong_sha_res.stderr

    # Matching SHA without any ADR in diff fails.
    no_adr_res = _run_verify(head_sha)
    assert no_adr_res.returncode == 1
    assert "at least one ADR" in no_adr_res.stderr

    # Updating only docs/adr/0000-template.md still fails.
    (repo / "docs" / "adr" / "0000-template.md").write_text(
        "# Template updated\n", encoding="utf-8"
    )
    _run_git(["add", "docs/adr/0000-template.md"], cwd=repo, env=base_env)
    _run_git(["commit", "-m", "docs: update ADR template only"], cwd=repo, env=base_env)
    template_only_sha = _run_git(["rev-parse", "HEAD"], cwd=repo, env=base_env).stdout.strip()
    template_res = _run_verify(template_only_sha)
    assert template_res.returncode == 1
    assert "at least one ADR" in template_res.stderr

    # Adding a real ADR file passes.
    (repo / "docs" / "adr" / "0099-test.md").write_text("# ADR-0099: Test\n", encoding="utf-8")
    _run_git(["add", "docs/adr/0099-test.md"], cwd=repo, env=base_env)
    _run_git(["commit", "-m", "docs: add ADR-0099"], cwd=repo, env=base_env)
    with_adr_sha = _run_git(["rev-parse", "HEAD"], cwd=repo, env=base_env).stdout.strip()
    adr_ok_res = _run_verify(with_adr_sha)
    assert adr_ok_res.returncode == 0, adr_ok_res.stderr


def test_seal_commit_guard_behavior(tmp_path: Path) -> None:
    seal_job = _seal_job_text()
    commit_step = _step_by_name(seal_job, "Commit and push sealed baseline")
    commit_script = _extract_run_blocks(commit_step)[0]

    branch = "feat/test-seal"
    origin, repo, initial_sha = _setup_local_repo_with_origin(tmp_path, branch=branch)
    env = _isolated_env(tmp_path, TARGET_BRANCH=branch, GH_TOKEN=_fake_token())
    main_sha_before = _run_git(
        ["rev-parse", "refs/heads/main"],
        cwd=origin,
        env=env,
    ).stdout.strip()

    def _run_commit_step() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-c", commit_script],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )

    # Scenario 1: clean tree -> no-op exit 0, no new commit.
    clean_res = _run_commit_step()
    assert clean_res.returncode == 0, clean_res.stderr
    assert "already up to date" in clean_res.stdout
    assert _run_git(["rev-parse", "HEAD"], cwd=repo, env=env).stdout.strip() == initial_sha

    # Scenario 2: baseline modified + extra untracked file -> abort exit 1, no commit.
    baseline_path = repo / "harness" / "baseline.json"
    baseline_path.write_text('{"version": 2}\n', encoding="utf-8")
    extra_path = repo / "extra.txt"
    extra_path.write_text("unexpected\n", encoding="utf-8")

    dirty_res = _run_commit_step()
    assert dirty_res.returncode == 1
    assert "Unexpected working tree changes" in dirty_res.stderr
    assert _run_git(["rev-parse", "HEAD"], cwd=repo, env=env).stdout.strip() == initial_sha
    assert (
        _run_git(["rev-parse", f"refs/heads/{branch}"], cwd=origin, env=env).stdout.strip()
        == initial_sha
    )

    # Scenario 3: only harness/baseline.json modified -> commit + push under github-actions[bot].
    extra_path.unlink()
    seal_res = _run_commit_step()
    assert seal_res.returncode == 0, seal_res.stderr
    assert "::add-mask::" in seal_res.stdout

    sealed_sha = _run_git(["rev-parse", "HEAD"], cwd=repo, env=env).stdout.strip()
    assert sealed_sha != initial_sha
    assert (
        _run_git(["rev-parse", f"refs/heads/{branch}"], cwd=origin, env=env).stdout.strip()
        == sealed_sha
    )
    assert (
        _run_git(["rev-parse", "refs/heads/main"], cwd=origin, env=env).stdout.strip()
        == main_sha_before
    )

    commit_meta = _run_git(
        ["log", "-1", "--format=%s%n%an%n%ae"],
        cwd=repo,
        env=env,
    ).stdout.splitlines()
    assert commit_meta == [
        "chore(harness): seal baseline.json via workflow_dispatch",
        "github-actions[bot]",
        "41898282+github-actions[bot]@users.noreply.github.com",
    ]


@pytest.mark.parametrize(
    "token",
    [
        "# ADR-0022:",
        "- Status: Accepted",
        "## Context",
        "## Decision",
        "## Consequences",
        "ASI03",
        "expected_sha",
        "refs/heads/main",
        "core.hooksPath=/dev/null",
        "GIT_CONFIG_",
        "GITHUB_TOKEN",
        "on: pull_request",
        "tests/harness/test_workflows.py",
    ],
)
def test_adr_0022_documents_security_and_github_token_behavior(token: str) -> None:
    assert ADR_0022_PATH.is_file(), f"missing ADR: {ADR_0022_PATH}"
    text = ADR_0022_PATH.read_text(encoding="utf-8")
    assert token in text, f"missing required ADR-0022 content: {token!r}"
