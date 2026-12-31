"""Offline tests for release workflow, opt-in template, and release docs."""

from __future__ import annotations

import importlib.util
import re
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

    assert "secrets." not in text
    assert f"GH_TOKEN: {EXPR_OPEN} github.token {EXPR_CLOSE}" in text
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
