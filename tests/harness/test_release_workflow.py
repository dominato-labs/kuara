"""Offline tests for release workflow, opt-in template, and release docs."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from typing import Protocol, cast

import check_structure
import config
import pytest

WORKFLOW_LINT_SCRIPT = (
    config.REPO_ROOT / "harness" / "packs" / "github" / "scripts" / "check_github_workflows.py"
)
RELEASE_WORKFLOW_PATH = config.REPO_ROOT / ".github" / "workflows" / "release.yml"
RELEASE_TEMPLATE_PATH = (
    config.REPO_ROOT / "harness" / "packs" / "github" / "templates" / "workflows" / "release.yml"
)
GITHUB_RULE_PATH = config.REPO_ROOT / "harness" / "packs" / "github" / "rules" / "github.md"
RELEASE_CRAFT_RULE_PATH = (
    config.REPO_ROOT / "harness" / "policies" / "release" / "rules" / "release-craft.md"
)
ADR_0020_PATH = config.REPO_ROOT / "docs" / "adr" / "0020-cross-repo-catalog-sync-dispatch.md"

# Built at runtime so this test never embeds literal double opening braces (LEAK_TERMS).
EXPR_OPEN = "$" + "{" + "{"
EXPR_CLOSE = "}" + "}"
CHECKOUT_SHA40_RE = re.compile(r"uses:\s*actions/checkout@[0-9a-f]{40}\b")
RUN_KEY_RE = re.compile(r"^(?P<indent>\s*)(?:-\s+)?run:\s*(?P<rhs>.*)$")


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


def _parse_simple_mapping(block: str) -> dict[str, str]:
    """Parse indented `key: value` lines inside a YAML mapping block (skipping header)."""
    mapping: dict[str, str] = {}
    for line in block.splitlines()[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        mapping[key.strip()] = value.strip()
    return mapping


WORKFLOW_CASES = [
    pytest.param(RELEASE_WORKFLOW_PATH, id="repo-workflow"),
    pytest.param(RELEASE_TEMPLATE_PATH, id="pack-template"),
]


@pytest.mark.parametrize("workflow_path", WORKFLOW_CASES)
def test_release_workflow_passes_strict_finops_lint(workflow_path: Path) -> None:
    assert workflow_path.is_file(), f"missing workflow file: {workflow_path}"
    mod = _load_lint_module()
    text = workflow_path.read_text(encoding="utf-8")
    violations = mod.lint_workflow_text(text, ".github/workflows/release.yml", strict_finops=True)
    assert violations == [], [v.format() for v in violations]


@pytest.mark.parametrize("workflow_path", WORKFLOW_CASES)
def test_release_workflow_triggers_and_dispatch(workflow_path: Path) -> None:
    text = workflow_path.read_text(encoding="utf-8")
    on_block = _section_block(text, "on:")
    assert on_block, "missing top-level `on:` trigger block"

    push_block = _section_block(on_block, "push:")
    assert "main" in push_block
    assert "branches:" in push_block
    assert "paths:" in push_block
    assert "pyproject.toml" in push_block
    assert "CHANGELOG.md" in push_block

    dispatch_block = _section_block(on_block, "workflow_dispatch:")
    assert dispatch_block, "missing `workflow_dispatch:` trigger"
    draft_block = _section_block(dispatch_block, "draft:")
    assert "type: boolean" in draft_block
    assert "default: false" in draft_block


@pytest.mark.parametrize("workflow_path", WORKFLOW_CASES)
def test_release_workflow_permissions_concurrency_timeout_and_checkout(
    workflow_path: Path,
) -> None:
    text = workflow_path.read_text(encoding="utf-8")

    top_perms = _section_block(text, "permissions:")
    assert "contents: read" in top_perms
    assert "write-all" not in text

    jobs_block = _section_block(text, "jobs:")
    release_job = _section_block(jobs_block, "release:")
    assert release_job, "missing `release` job"
    job_perms = _section_block(release_job, "permissions:")
    assert "contents: write" in job_perms
    assert "timeout-minutes:" in release_job

    concurrency_block = _section_block(text, "concurrency:")
    assert "cancel-in-progress: false" in concurrency_block
    assert re.search(r"(?m)^\s+group:\s*release\s*$", concurrency_block) is not None
    assert EXPR_OPEN not in concurrency_block

    assert CHECKOUT_SHA40_RE.search(text) is not None
    assert "persist-credentials: false" in text


@pytest.mark.parametrize("workflow_path", WORKFLOW_CASES)
def test_release_workflow_no_expr_in_run_and_no_secrets(workflow_path: Path) -> None:
    text = workflow_path.read_text(encoding="utf-8")
    run_blocks = _extract_run_blocks(text)
    assert len(run_blocks) >= 2
    for block in run_blocks:
        for line in block.splitlines():
            assert EXPR_OPEN not in line, f"expression found inside run block: {line}"

    release_job = _section_block(_section_block(text, "jobs:"), "release:")
    assert release_job, "missing `release` job"
    assert "secrets." not in release_job
    assert "vars." not in release_job
    assert "vars." not in text
    assert f"GH_TOKEN: {EXPR_OPEN} github.token {EXPR_CLOSE}" in release_job

    if workflow_path == RELEASE_TEMPLATE_PATH:
        assert "secrets." not in text
    else:
        expected_secrets = [
            "secrets.CATALOG_SYNC_APP_ID",
            "secrets.CATALOG_SYNC_TARGET_OWNER",
            "secrets.CATALOG_SYNC_TARGET_REPO",
            "secrets.CATALOG_SYNC_APP_ID",
            "secrets.CATALOG_SYNC_APP_PRIVATE_KEY",
            "secrets.CATALOG_SYNC_TARGET_OWNER",
            "secrets.CATALOG_SYNC_TARGET_REPO",
        ]
        secret_refs = re.findall(r"\bsecrets\.[A-Za-z0-9_.-]+", text)
        assert secret_refs == expected_secrets
        dispatch_job = _section_block(_section_block(text, "jobs:"), "dispatch-catalog-sync:")
        assert dispatch_job, "missing `dispatch-catalog-sync` job"
        assert re.findall(r"\bsecrets\.[A-Za-z0-9_.-]+", dispatch_job) == expected_secrets

    assert f"{EXPR_OPEN} github.repository {EXPR_CLOSE}" not in text
    assert f"{EXPR_OPEN} github.sha {EXPR_CLOSE}" not in text
    script = "\n".join(run_blocks)
    assert "${GITHUB_REPOSITORY}" in script
    assert "${GITHUB_SHA}" in script
    assert "${REPO}" not in script
    assert "${TARGET_SHA}" not in script


@pytest.mark.parametrize("workflow_path", WORKFLOW_CASES)
def test_release_workflow_idempotency_order_and_flags(workflow_path: Path) -> None:
    text = workflow_path.read_text(encoding="utf-8")
    run_blocks = _extract_run_blocks(text)
    release_script = "\n".join(run_blocks)

    idx_releases = release_script.find("/releases")
    idx_tag_name = release_script.find("tag_name")
    idx_git_ref = release_script.find("git/ref/tags")
    idx_http_404 = release_script.find("HTTP 404")
    idx_git_tags = release_script.find("git/tags")
    idx_git_refs = release_script.find("git/refs")
    idx_create = release_script.find("gh release create")

    positions = [
        idx_releases,
        idx_tag_name,
        idx_git_ref,
        idx_http_404,
        idx_git_tags,
        idx_git_refs,
        idx_create,
    ]
    assert all(pos >= 0 for pos in positions), f"missing expected API steps: {positions}"
    assert idx_releases < idx_git_ref < idx_http_404 < idx_git_tags < idx_git_refs < idx_create
    assert idx_tag_name < idx_git_ref

    assert "--verify-tag" in release_script
    assert "--draft" in release_script
    assert "--prerelease" in release_script


@pytest.mark.parametrize("workflow_path", WORKFLOW_CASES)
def test_release_job_is_guarded_to_main_branch(workflow_path: Path) -> None:
    text = workflow_path.read_text(encoding="utf-8")
    release_job = _section_block(_section_block(text, "jobs:"), "release:")
    assert release_job, "missing `release` job"
    job_lines = [line.strip() for line in release_job.splitlines()]
    assert "if: github.ref == 'refs/heads/main'" in job_lines
    assert job_lines.index("if: github.ref == 'refs/heads/main'") < job_lines.index("steps:")


@pytest.mark.parametrize("workflow_path", WORKFLOW_CASES)
def test_release_workflow_verifies_existing_tag_commit(workflow_path: Path) -> None:
    text = workflow_path.read_text(encoding="utf-8")
    script = "\n".join(_extract_run_blocks(text))

    assert "grep -q" not in script
    assert "--jq '.object.type + \" \" + .object.sha'" in script
    idx_ref = script.find("git/ref/tags/${tag}")
    idx_404 = script.find('[[ "${ref_err}" == *"HTTP 404"* ]]')
    idx_create_tag = script.find('git/tags" -f tag=')
    idx_type = script.find('"${obj_type}" = "tag"')
    idx_deref = script.find('git/tags/${obj_sha}" --jq .object.sha')
    idx_compare = script.find('"${obj_sha}" != "${GITHUB_SHA}"')
    idx_create = script.find("gh release create")
    positions = [idx_ref, idx_404, idx_create_tag, idx_type, idx_deref, idx_compare, idx_create]
    assert all(pos >= 0 for pos in positions), f"missing tag commit checks: {positions}"
    assert idx_ref < idx_404 < idx_create_tag < idx_type < idx_deref < idx_compare < idx_create
    mismatch_branch = script[idx_compare:idx_create]
    assert "exit 1" in mismatch_branch
    assert ">&2" in mismatch_branch


def test_release_template_draft_input_only_forces_draft() -> None:
    script = "\n".join(_extract_run_blocks(RELEASE_TEMPLATE_PATH.read_text(encoding="utf-8")))
    assert '[ "${DRAFT}" = "true" ] || [ "${RELEASE_DEFAULT_DRAFT}" = "true" ]' in script
    assert "${DRAFT:-" not in script


def test_release_template_defaults_and_opt_in_header() -> None:
    text = RELEASE_TEMPLATE_PATH.read_text(encoding="utf-8")
    assert ".github/workflows/release.yml" in text
    assert "opt-in" in text.lower()
    assert (
        "RELEASE_NOTES_SCRIPT: .harness/policies/release/scripts/extract_release_notes.py" in text
    )
    assert 'RELEASE_DEFAULT_DRAFT: "false"' in text
    assert '"$RELEASE_NOTES_SCRIPT"' in text
    assert "RELEASE_DEFAULT_DRAFT" in "\n".join(_extract_run_blocks(text))


def test_release_job_declares_outputs_and_blocks_draft_or_existing() -> None:
    text = RELEASE_WORKFLOW_PATH.read_text(encoding="utf-8")
    release_job = _section_block(_section_block(text, "jobs:"), "release:")
    assert release_job, "missing `release` job"

    outputs = _parse_simple_mapping(_section_block(release_job, "outputs:"))
    assert outputs == {
        "published": f"{EXPR_OPEN} steps.publish.outputs.published {EXPR_CLOSE}",
        "tag": f"{EXPR_OPEN} steps.publish.outputs.tag {EXPR_CLOSE}",
        "version": f"{EXPR_OPEN} steps.notes.outputs.version {EXPR_CLOSE}",
        "commit_sha": f"{EXPR_OPEN} steps.publish.outputs.commit_sha {EXPR_CLOSE}",
    }

    publish_steps = [
        step
        for step in _extract_steps(release_job)
        if re.search(r"(?m)^\s+id:\s*publish\s*$", step)
    ]
    assert len(publish_steps) == 1, "expected exactly one step with `id: publish`"
    publish_runs = _extract_run_blocks(publish_steps[0])
    assert len(publish_runs) == 1
    script = publish_runs[0]

    existing_match = re.search(r'(?ms)if \[ -n "\$\{existing\}" \]; then\n(.*?)\nfi', script)
    assert existing_match is not None, "missing existing-release guard"
    existing_branch = existing_match.group(1)
    assert '>> "$GITHUB_OUTPUT"' in existing_branch
    for entry in ("published=false", "tag=${tag}", "commit_sha=${GITHUB_SHA}"):
        assert entry in existing_branch
    assert existing_branch.find("published=false") < existing_branch.find("exit 0")

    idx_create = script.find("gh release create")
    assert idx_create >= 0
    post_create = script[idx_create:]
    assert '[ "${DRAFT}" = "true" ]' in post_create
    assert "published=false" in post_create
    assert "published=true" in post_create
    assert post_create.find("published=false") < post_create.find("published=true")
    assert "tag=${tag}" in post_create
    assert "commit_sha=${GITHUB_SHA}" in post_create
    assert '>> "$GITHUB_OUTPUT"' in post_create


def test_dispatch_catalog_sync_job_security_invariants() -> None:
    text = RELEASE_WORKFLOW_PATH.read_text(encoding="utf-8")
    dispatch_job = _section_block(_section_block(text, "jobs:"), "dispatch-catalog-sync:")
    assert dispatch_job, "missing `dispatch-catalog-sync` job"

    job_lines = [line.strip() for line in dispatch_job.splitlines()]
    expected_if = (
        "if: github.ref == 'refs/heads/main'"
        " && github.repository == 'dominato-labs/kuara'"
        " && needs.release.outputs.published == 'true'"
    )
    assert "needs: release" in job_lines
    assert expected_if in job_lines
    assert "runs-on: ubuntu-24.04" in job_lines
    assert "timeout-minutes: 5" in job_lines
    assert "environment: catalog-dispatch" in job_lines

    perms = _section_block(dispatch_job, "permissions:")
    assert _parse_simple_mapping(perms) == {"contents": "read"}
    assert "actions/checkout" not in dispatch_job
    assert "vars." not in dispatch_job
    assert all("||" not in ln for ln in dispatch_job.splitlines() if EXPR_OPEN in ln)

    assert "actions/create-github-app-token" not in text
    assert "app-slug" not in text
    assert not re.search(r"(?m)^\s*(?:-\s+)?uses:\s*", dispatch_job)

    steps = _extract_steps(dispatch_job)
    assert len(steps) == 2

    prepare_step = steps[0]
    prepare_lines = [ln.strip() for ln in prepare_step.splitlines()]
    assert "id: prepare" in prepare_lines
    assert not any(ln.startswith("uses:") for ln in prepare_lines)
    prepare_env_block = _section_block(prepare_step, "env:")
    assert "||" not in prepare_env_block
    prepare_env = _parse_simple_mapping(prepare_env_block)
    assert prepare_env == {
        "APP_ID": f"{EXPR_OPEN} secrets.CATALOG_SYNC_APP_ID {EXPR_CLOSE}",
        "TAG": f"{EXPR_OPEN} needs.release.outputs.tag {EXPR_CLOSE}",
        "VERSION": f"{EXPR_OPEN} needs.release.outputs.version {EXPR_CLOSE}",
        "COMMIT_SHA": f"{EXPR_OPEN} needs.release.outputs.commit_sha {EXPR_CLOSE}",
        "TARGET_OWNER": f"{EXPR_OPEN} secrets.CATALOG_SYNC_TARGET_OWNER {EXPR_CLOSE}",
        "TARGET_REPO": f"{EXPR_OPEN} secrets.CATALOG_SYNC_TARGET_REPO {EXPR_CLOSE}",
    }

    dispatch_step = steps[1]
    assert "if: steps.prepare.outputs.ready == 'true'" in [
        ln.strip() for ln in dispatch_step.splitlines()
    ]
    dispatch_env_block = _section_block(dispatch_step, "env:")
    assert "||" not in dispatch_env_block
    dispatch_env = _parse_simple_mapping(dispatch_env_block)
    assert dispatch_env == {
        "APP_ID": f"{EXPR_OPEN} secrets.CATALOG_SYNC_APP_ID {EXPR_CLOSE}",
        "APP_PRIVATE_KEY": f"{EXPR_OPEN} secrets.CATALOG_SYNC_APP_PRIVATE_KEY {EXPR_CLOSE}",
        "TAG": f"{EXPR_OPEN} needs.release.outputs.tag {EXPR_CLOSE}",
        "VERSION": f"{EXPR_OPEN} needs.release.outputs.version {EXPR_CLOSE}",
        "COMMIT_SHA": f"{EXPR_OPEN} needs.release.outputs.commit_sha {EXPR_CLOSE}",
        "TARGET_OWNER": f"{EXPR_OPEN} secrets.CATALOG_SYNC_TARGET_OWNER {EXPR_CLOSE}",
        "TARGET_REPO": f"{EXPR_OPEN} secrets.CATALOG_SYNC_TARGET_REPO {EXPR_CLOSE}",
    }


def test_dispatch_catalog_sync_validation_and_payload() -> None:
    text = RELEASE_WORKFLOW_PATH.read_text(encoding="utf-8")
    dispatch_job = _section_block(_section_block(text, "jobs:"), "dispatch-catalog-sync:")
    assert dispatch_job, "missing `dispatch-catalog-sync` job"

    steps = _extract_steps(dispatch_job)
    assert len(steps) == 2

    prepare_step = steps[0]
    prepare_runs = _extract_run_blocks(prepare_step)
    assert len(prepare_runs) == 1
    prepare_script = prepare_runs[0]
    assert EXPR_OPEN not in prepare_script
    assert "set -euo pipefail" in prepare_script

    missing_cfg_match = re.search(
        r'(?ms)if \[ -z "\$\{APP_ID\}" \] \|\| \[ -z "\$\{TARGET_OWNER\}" \] '
        r'\|\| \[ -z "\$\{TARGET_REPO\}" \]; then\n(.*?)\nfi',
        prepare_script,
    )
    assert missing_cfg_match is not None, "missing Environment variables guard"
    missing_cfg_branch = missing_cfg_match.group(1)
    assert "::warning::" in missing_cfg_branch
    assert 'echo "ready=false" >> "$GITHUB_OUTPUT"' in missing_cfg_branch
    assert missing_cfg_branch.find("ready=false") < missing_cfg_branch.find("exit 0")

    idx_prerelease = prepare_script.find("*-*")
    idx_tag_re = prepare_script.find(r"^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")
    idx_ready_true = prepare_script.find('echo "ready=true" >> "$GITHUB_OUTPUT"')
    assert idx_prerelease >= 0
    assert idx_tag_re >= 0
    assert idx_ready_true >= 0
    assert idx_prerelease < idx_tag_re < idx_ready_true

    prerelease_segment = prepare_script[idx_prerelease:idx_tag_re]
    assert "::warning::" in prerelease_segment
    assert 'echo "ready=false" >> "$GITHUB_OUTPUT"' in prerelease_segment
    assert prerelease_segment.find("ready=false") < prerelease_segment.find("exit 0")

    assert "^[1-9][0-9]*$" in prepare_script
    idx_app_id_re = prepare_script.find("^[1-9][0-9]*$")
    assert idx_app_id_re < idx_ready_true
    assert "^[0-9a-f]{40}$" in prepare_script
    assert "^[A-Za-z0-9_.-]+$" in prepare_script
    assert '*".."*' in prepare_script
    assert '"." | ".."' in prepare_script or ("'.'" in prepare_script and "'..'" in prepare_script)
    assert '[ "${TAG}" = "v${VERSION}" ]' in prepare_script
    assert prepare_script.rfind('echo "ready=true" >> "$GITHUB_OUTPUT"') > prepare_script.find(
        '*".."*'
    )

    dispatch_step = steps[1]
    assert "if: steps.prepare.outputs.ready == 'true'" in [
        ln.strip() for ln in dispatch_step.splitlines()
    ]

    env_map = _parse_simple_mapping(_section_block(dispatch_step, "env:"))
    assert env_map == {
        "APP_ID": f"{EXPR_OPEN} secrets.CATALOG_SYNC_APP_ID {EXPR_CLOSE}",
        "APP_PRIVATE_KEY": f"{EXPR_OPEN} secrets.CATALOG_SYNC_APP_PRIVATE_KEY {EXPR_CLOSE}",
        "TAG": f"{EXPR_OPEN} needs.release.outputs.tag {EXPR_CLOSE}",
        "VERSION": f"{EXPR_OPEN} needs.release.outputs.version {EXPR_CLOSE}",
        "COMMIT_SHA": f"{EXPR_OPEN} needs.release.outputs.commit_sha {EXPR_CLOSE}",
        "TARGET_OWNER": f"{EXPR_OPEN} secrets.CATALOG_SYNC_TARGET_OWNER {EXPR_CLOSE}",
        "TARGET_REPO": f"{EXPR_OPEN} secrets.CATALOG_SYNC_TARGET_REPO {EXPR_CLOSE}",
    }

    run_blocks = _extract_run_blocks(dispatch_step)
    assert len(run_blocks) == 1
    script = run_blocks[0]
    assert EXPR_OPEN not in script
    assert "set -euo pipefail" in script
    assert "umask 077" in script
    assert "GITHUB_OUTPUT" not in script
    assert "GITHUB_ENV" not in script

    idx_key_check = script.find('[ -n "${APP_PRIVATE_KEY}" ]')
    idx_trap = script.find("trap cleanup EXIT")
    idx_revoke = script.find("https://api.github.com/installation/token")
    idx_sign = script.find("openssl dgst -sha256 -binary -sign")
    idx_inst = script.find(
        "https://api.github.com/repos/${TARGET_OWNER}/${TARGET_REPO}/installation"
    )
    idx_mask_slug = script.find('echo "::add-mask::${app_slug}"')
    idx_unset_slug = script.find("unset app_slug")
    idx_access_tokens = script.find(
        "https://api.github.com/app/installations/${installation_id}/access_tokens"
    )
    idx_mask_token = script.find('echo "::add-mask::${install_token}"')
    idx_api = script.find("gh api")
    assert all(
        pos >= 0
        for pos in (
            idx_key_check,
            idx_trap,
            idx_revoke,
            idx_sign,
            idx_inst,
            idx_mask_slug,
            idx_unset_slug,
            idx_access_tokens,
            idx_mask_token,
            idx_api,
        )
    )
    assert "DELETE" in script[:idx_revoke]
    assert idx_key_check < idx_sign < idx_inst < idx_mask_slug < idx_unset_slug
    assert idx_unset_slug < idx_access_tokens < idx_mask_token < idx_api
    assert "*$'\\n'*" in script and "*$'\\r'*" in script
    assert "'{repositories: [$repo], permissions: {contents: \"write\"}}'" in script
    assert "--write-out" not in script

    expected_payload = (
        'jq -n --arg tag "$TAG" --arg version "$VERSION" --arg commit_sha "$COMMIT_SHA"'
        ' \'{event_type: "kuara-catalog-release",'
        " client_payload: {tag: $tag, version: $version, commit_sha: $commit_sha}}'"
        ' | gh api "repos/${TARGET_OWNER}/${TARGET_REPO}/dispatches" --method POST --input -'
    )
    normalized_script = " ".join(script.split())
    assert expected_payload in normalized_script


@pytest.mark.parametrize(
    ("http_status", "curl_exit", "dispatch_exit", "warns"),
    [
        ("204", 0, 0, False),
        ("200", 0, 0, True),
        ("500", 0, 0, True),
        ("000", 28, 0, True),
        ("204", 18, 0, True),
        ("204", 0, 1, False),
        ("500", 0, 1, True),
    ],
)
def test_dispatch_catalog_sync_revocation_preserves_dispatch_result(
    tmp_path: Path, http_status: str, curl_exit: int, dispatch_exit: int, warns: bool
) -> None:
    text = RELEASE_WORKFLOW_PATH.read_text(encoding="utf-8")
    job = _section_block(_section_block(text, "jobs:"), "dispatch-catalog-sync:")
    script = _extract_run_blocks(_extract_steps(job)[1])[0]
    cleanup, separator, _ = script[script.index("cleanup() {") :].partition("trap cleanup EXIT")
    assert separator

    response_file = tmp_path / "response"
    response_file.touch()
    stub = r"""
set -euo pipefail
resp_file=$1
install_token=fixture-credential
curl() {
  printf 'DELETE\n' >> calls
  [[ " $* " == *" --request DELETE "* ]] || return 99
  [[ "${!#}" == https://api.github.com/installation/token ]] || return 99
  [[ " $* " == *" --output /dev/null "* ]] || return 99
  if [[ " $* " == *" -w %{http_code} "* ]]; then
    printf '%s' "$http_status"
  fi
  return "$curl_exit"
}
http_status=$2
curl_exit=$3
dispatch() {
  printf 'POST\n' >> calls
  return "$1"
}
"""
    result = subprocess.run(
        [
            "bash",
            "--noprofile",
            "--norc",
            "-c",
            stub + cleanup + separator + '\ndispatch "$4"\n',
            "test-workflow",
            str(response_file),
            http_status,
            str(curl_exit),
            str(dispatch_exit),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == dispatch_exit
    assert not response_file.exists()
    assert (tmp_path / "calls").read_text(encoding="utf-8") == "POST\nDELETE\n"
    assert result.stderr == ""
    expected_warning = "::warning::Could not confirm GitHub App installation token revocation.\n"
    assert result.stdout == (expected_warning if warns else "")


def test_dispatch_catalog_sync_masks_dummy_identifiers_across_all_steps() -> None:
    text = RELEASE_WORKFLOW_PATH.read_text(encoding="utf-8")
    dispatch_job = _section_block(_section_block(text, "jobs:"), "dispatch-catalog-sync:")
    assert dispatch_job, "missing `dispatch-catalog-sync` job"

    steps = _extract_steps(dispatch_job)
    assert len(steps) == 2

    prepare_env_map = _parse_simple_mapping(_section_block(steps[0], "env:"))
    dispatch_env_map = _parse_simple_mapping(_section_block(steps[1], "env:"))

    prepare_script = _extract_run_blocks(steps[0])[0]
    dispatch_script = _extract_run_blocks(steps[1])[0]

    assert "GITHUB_OUTPUT" not in dispatch_script
    assert "GITHUB_ENV" not in dispatch_script

    allowed_mask_lines = {
        'echo "::add-mask::${app_jwt}"',
        'echo "::add-mask::${app_slug}"',
        'echo "::add-mask::${install_token}"',
    }
    sensitive_idents = (
        "APP_ID",
        "APP_PRIVATE_KEY",
        "TARGET_OWNER",
        "TARGET_REPO",
        "app_slug",
        "app_jwt",
        "install_token",
    )
    for line in prepare_script.splitlines():
        stripped = line.strip()
        if "$GITHUB_OUTPUT" in stripped:
            assert stripped in {
                'echo "ready=false" >> "$GITHUB_OUTPUT"',
                'echo "ready=true" >> "$GITHUB_OUTPUT"',
            }, f"unexpected GITHUB_OUTPUT write: {stripped}"
        if "echo" in stripped or "::warning::" in stripped or ">&2" in stripped:
            for ident in sensitive_idents:
                assert f"${ident}" not in stripped and f"${{{ident}}}" not in stripped, (
                    f"sensitive identifier interpolated in log output: {stripped}"
                )

    found_mask_lines: set[str] = set()
    for line in dispatch_script.splitlines():
        stripped = line.strip()
        if stripped in allowed_mask_lines:
            found_mask_lines.add(stripped)
            continue
        if "echo" in stripped or "::warning::" in stripped or ">&2" in stripped:
            for ident in sensitive_idents:
                assert f"${ident}" not in stripped and f"${{{ident}}}" not in stripped, (
                    f"sensitive identifier interpolated in log output: {stripped}"
                )
    assert found_mask_lines == allowed_mask_lines

    expr_re = re.compile(re.escape(EXPR_OPEN) + r"\s*([A-Za-z0-9_.-]+)\s*" + re.escape(EXPR_CLOSE))

    def _resolve_mapping(
        mapping: dict[str, str],
        *,
        secrets_ctx: dict[str, str],
        vars_ctx: dict[str, str],
        outputs_ctx: dict[str, str],
        masked_values: set[str],
    ) -> dict[str, str]:
        resolved: dict[str, str] = {}
        for key, raw_value in mapping.items():

            def _replace(match: re.Match[str]) -> str:
                ref = match.group(1)
                if ref.startswith("secrets."):
                    val = secrets_ctx.get(ref.removeprefix("secrets."), "")
                    if val:
                        masked_values.add(val)
                    return val
                if ref.startswith("vars."):
                    return vars_ctx.get(ref.removeprefix("vars."), "")
                if ref.startswith("needs.release.outputs."):
                    return outputs_ctx.get(ref.removeprefix("needs.release.outputs."), "")
                return match.group(0)

            resolved[key] = expr_re.sub(_replace, raw_value)
        return resolved

    def _mask_log(raw_log: str, masked_values: set[str]) -> str:
        masked = raw_log
        for value in sorted(masked_values, key=len, reverse=True):
            masked = masked.replace(value, "***")
        return masked

    def _simulate_runner_events(
        commands: list[tuple[str, str]],
        masked_values: set[str],
    ) -> list[str]:
        """Simulate ActionCommandManager (::add-mask::) and FileCommandManager (GITHUB_OUTPUT)."""
        debug_lines: list[str] = []
        for kind, payload in commands:
            if kind == "add-mask":
                # ActionCommandManager registers the secret before logging Processed debug output.
                masked_values.add(payload)
                debug_lines.append(f"##[debug]Processed: ::add-mask::{payload}")
            elif kind == "output":
                name, value = payload.split("=", 1)
                debug_lines.append(f"##[debug]Set output {name} = {value}")
        return debug_lines

    app_id = "984321"
    app_slug = "example-internal-catalog-app"
    owner = "example-org-alpha"
    repo = "example-catalog-consumer"
    priv_key = "fake" + "-pem-material"
    app_jwt = "fake" + "-app-jwt"
    inst_token = "fake" + "-install-token"
    tag = "v0.19.0"
    version = "0.19.0"
    commit_sha = "a" * 40

    outputs_ctx = {"tag": tag, "version": version, "commit_sha": commit_sha}

    # Scenario 1: full configuration across both steps, including ACTIONS_STEP_DEBUG=true logs.
    full_secrets = {
        "CATALOG_SYNC_APP_ID": app_id,
        "CATALOG_SYNC_TARGET_OWNER": owner,
        "CATALOG_SYNC_TARGET_REPO": repo,
        "CATALOG_SYNC_APP_PRIVATE_KEY": priv_key,
    }
    full_masked: set[str] = set()
    prep_env = _resolve_mapping(
        prepare_env_map,
        secrets_ctx=full_secrets,
        vars_ctx={},
        outputs_ctx=outputs_ctx,
        masked_values=full_masked,
    )
    disp_env = _resolve_mapping(
        dispatch_env_map,
        secrets_ctx=full_secrets,
        vars_ctx={},
        outputs_ctx=outputs_ctx,
        masked_values=full_masked,
    )
    step0_debug = _simulate_runner_events([("output", "ready=true")], full_masked)
    step1_debug = _simulate_runner_events(
        [
            ("add-mask", app_jwt),
            ("add-mask", app_slug),
            ("add-mask", inst_token),
        ],
        full_masked,
    )
    full_log_lines = [
        "env:",
        *(f"  {k}: {v}" for k, v in prep_env.items()),
        *step0_debug,
        "env:",
        *(f"  {k}: {v}" for k, v in disp_env.items()),
        *step1_debug,
        f"gh api repos/{disp_env['TARGET_OWNER']}/{disp_env['TARGET_REPO']}/dispatches",
    ]
    full_masked_log = _mask_log("\n".join(full_log_lines), full_masked)
    for sensitive in (app_id, app_slug, owner, repo, priv_key, app_jwt, inst_token):
        assert sensitive not in full_masked_log
    for expected_masked in (
        "  APP_ID: ***",
        "  APP_PRIVATE_KEY: ***",
        "  TARGET_OWNER: ***",
        "  TARGET_REPO: ***",
        "##[debug]Set output ready = true",
        "##[debug]Processed: ::add-mask::***",
        "gh api repos/***/***/dispatches",
    ):
        assert expected_masked in full_masked_log, f"expected masked line: {expected_masked}"
    assert "Set output app-slug" not in full_masked_log
    assert "Set output token" not in full_masked_log
    assert tag in full_masked_log
    assert version in full_masked_log
    assert commit_sha in full_masked_log

    # Scenario 2: partial configuration that skips inside `prepare`.
    partial_secrets = {
        "CATALOG_SYNC_APP_ID": app_id,
        "CATALOG_SYNC_TARGET_OWNER": owner,
        "CATALOG_SYNC_TARGET_REPO": "",
    }
    partial_masked: set[str] = set()
    partial_prep_env = _resolve_mapping(
        prepare_env_map,
        secrets_ctx=partial_secrets,
        vars_ctx={},
        outputs_ctx=outputs_ctx,
        masked_values=partial_masked,
    )
    warning_match = re.search(r'(?m)^\s*echo\s+"(::warning::[^"]+)"\s*$', prepare_script)
    assert warning_match is not None, "missing ::warning:: line in prepare script"
    partial_log = "\n".join(
        [
            "env:",
            *(f"  {k}: {v}" for k, v in partial_prep_env.items()),
            warning_match.group(1),
        ]
    )
    partial_masked_log = _mask_log(partial_log, partial_masked)
    assert app_id not in partial_masked_log
    assert owner not in partial_masked_log
    assert "  APP_ID: ***" in partial_masked_log
    assert "  TARGET_OWNER: ***" in partial_masked_log

    # Scenario 3: negative control confirming `vars.*` would remain unmasked.
    neg_masked: set[str] = set()
    neg_env = _resolve_mapping(
        {"TARGET_REPO": f"{EXPR_OPEN} vars.CATALOG_SYNC_TARGET_REPO {EXPR_CLOSE}"},
        secrets_ctx={},
        vars_ctx={"CATALOG_SYNC_TARGET_REPO": repo},
        outputs_ctx=outputs_ctx,
        masked_values=neg_masked,
    )
    neg_log = _mask_log(f"  TARGET_REPO: {neg_env['TARGET_REPO']}", neg_masked)
    assert repo in neg_log
    assert neg_masked == set()

    # Scenario 4: negative control confirming ACTIONS_STEP_DEBUG exposes unmasked `app-slug`.
    legacy_masked: set[str] = {app_id}
    legacy_debug = _simulate_runner_events([("output", f"app-slug={app_slug}")], legacy_masked)
    legacy_log = _mask_log("\n".join(legacy_debug), legacy_masked)
    assert f"##[debug]Set output app-slug = {app_slug}" in legacy_log


def test_pack_template_stays_agnostic_without_catalog_dispatch() -> None:
    text = RELEASE_TEMPLATE_PATH.read_text(encoding="utf-8")
    for forbidden in (
        "dispatch-catalog-sync",
        "catalog-dispatch",
        "CATALOG_SYNC_",
        "create-github-app-token",
    ):
        assert forbidden not in text, f"unexpected coupling token in pack template: {forbidden}"


@pytest.mark.parametrize(
    "doc_path",
    [
        pytest.param(GITHUB_RULE_PATH, id="github-rule"),
        pytest.param(RELEASE_CRAFT_RULE_PATH, id="release-craft-rule"),
    ],
)
def test_release_docs_cover_template_draft_and_token_limits(doc_path: Path) -> None:
    assert doc_path.is_file(), f"missing rule doc: {doc_path}"
    text = doc_path.read_text(encoding="utf-8")
    lowered = text.lower()
    if doc_path == RELEASE_CRAFT_RULE_PATH:
        # Policy docs are projected without the `github` pack: no resolvable pack path refs.
        assert "`release.yml`" in text
        assert "pack `github`" in text
        assert "templates/workflows" in text
        assert [ref for ref in check_structure.PATH_REF.findall(text) if "packs/" in ref] == []
    else:
        assert "templates/workflows/release.yml" in text
    assert "draft" in lowered or "rascunho" in lowered
    assert "GITHUB_TOKEN" in text
    assert "tag rulesets" in lowered
    assert "RELEASE_DEFAULT_DRAFT" in text
    assert "só força rascunho" in text
    assert "refs/heads/main" in text


def test_adr_0020_records_cross_repo_catalog_sync_dispatch() -> None:
    assert ADR_0020_PATH.is_file(), f"missing ADR: {ADR_0020_PATH}"
    text = ADR_0020_PATH.read_text(encoding="utf-8")
    lowered = text.lower()

    for heading_or_meta in (
        "# ADR-0020:",
        "- Date: 2027-01-01",
        "- Status: Accepted",
        "## Context",
        "## Decision",
        "### Recuperação operacional",
        "## Consequences",
    ):
        assert heading_or_meta in text, f"missing required ADR section/meta: {heading_or_meta}"

    assert "vars.CATALOG_SYNC_" not in text
    for token in (
        "kuara-catalog-release",
        "dispatch-catalog-sync",
        "catalog-dispatch",
        "CATALOG_SYNC_APP_ID",
        "CATALOG_SYNC_TARGET_OWNER",
        "CATALOG_SYNC_TARGET_REPO",
        "secrets.CATALOG_SYNC_APP_ID",
        "secrets.CATALOG_SYNC_TARGET_OWNER",
        "secrets.CATALOG_SYNC_TARGET_REPO",
        "secrets.CATALOG_SYNC_APP_PRIVATE_KEY",
        "actions/create-github-app-token",
        "ACTIONS_STEP_DEBUG",
        "app-slug",
        "/installation/token",
        "CATALOG_SYNC_APP_PRIVATE_KEY",
        "ready == 'true'",
        "github.repository == 'dominato-labs/kuara'",
        "harness/packs/github/templates/workflows/release.yml",
        "tests/harness/test_workflows.py",
        "contents: write",
        "Re-run failed jobs",
    ):
        assert token in text, f"missing required ADR detail: {token}"

    assert "draft" in lowered
    assert "pré-release" in lowered or "prerelease" in lowered
    assert "fork" in lowered
    assert "recuperação operacional" in lowered
    assert "mascar" in lowered
    assert "{" + "{" not in text, "ADR must not contain literal double opening braces"
