"""Static security checks of the repository's GitHub Actions workflows (stdlib text checks).

- only `ci.yml`, `release.yml`, and `seal-baseline.yml` exist
  (docs/adr/0012-release-automation-workflow.md,
  docs/adr/0022-workflow-dispatch-baseline-sealing.md);
- every external `uses:` is pinned to a full 40-hex commit SHA (local reusable workflows are
  restricted to `./.github/workflows/<name>.yml`);
- every workflow declares explicit top-level `permissions:`; `ci.yml` has read-only permissions
  and no `write` at all, `release.yml` grants only `contents: write` as a workflow/job
  permission (once, inside the `release` job), keeps `dispatch-catalog-sync` at `contents: read`
  with zero `uses:`, and restricts the second `write` line to the scoped installation-token
  request payload inside `dispatch-catalog-sync` (ADR-0012, ADR-0020), and `seal-baseline.yml`
  declares `permissions: {}` at top level, keeps `compute` at `contents: read` with no `write`,
  and grants only `contents: write` once inside the clean `publish` job protected by
  `environment: baseline-sealing` and zero `uses:` (ADR-0022);
- no `${{ ... }}` expression is interpolated inside a `run:` script;
- checkout does not persist credentials, `setup-uv` caches dependencies, and CI avoids
  duplicating `push` on `main`.
"""

import re
from pathlib import Path

import config
import pytest

ROOT = config.REPO_ROOT
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)", re.MULTILINE)
PINNED = re.compile(
    r"^(?:[\w.-]+/[\w./-]+@[0-9a-f]{40}|\./\.github/workflows/[A-Za-z0-9_-]+\.ya?ml)$"
)
RUN = re.compile(r"^(\s*)(?:-\s+)?run:\s*(.*)$")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def run_scripts(text: str) -> list[str]:
    """The body of every `run:` key, inline or block scalar."""
    lines = text.splitlines()
    scripts: list[str] = []
    index = 0
    while index < len(lines):
        match = RUN.match(lines[index])
        index += 1
        if not match:
            continue
        indent, rest = len(match.group(1)), match.group(2).strip()
        if rest not in ("|", ">", "|-", ">-"):
            scripts.append(rest)
            continue
        body: list[str] = []
        while index < len(lines) and (
            not lines[index].strip() or len(lines[index]) - len(lines[index].lstrip()) > indent
        ):
            body.append(lines[index])
            index += 1
        scripts.append("\n".join(body))
    return scripts


def test_only_the_declared_workflows_exist() -> None:
    assert [p.name for p in WORKFLOWS] == ["ci.yml", "release.yml", "seal-baseline.yml"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_commit_sha(path: Path) -> None:
    refs = [m.group(1) for line in read(path).splitlines() if (m := USES.match(line))]

    assert refs
    assert [ref for ref in refs if not PINNED.match(ref)] == []


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_declares_read_only_permissions(path: Path) -> None:
    text = read(path)
    write_lines = re.findall(r"(?m)^.*\bwrite\b.*$", text)

    if path.name == "seal-baseline.yml":
        assert re.search(r"(?m)^permissions:\s*\{\}\s*$", text)
        assert len(write_lines) == 1
        assert write_lines[0].strip() == "contents: write"
        compute_match = re.search(r"(?m)^  compute:\n((?:    .*\n|\s*\n)*)", text)
        assert compute_match is not None
        compute_block = compute_match.group(1)
        assert re.search(r"(?m)^    permissions:\n      contents: read$", compute_block)
        assert not re.search(r"(?m)^\s+contents:\s*write\s*$", compute_block)
        publish_match = re.search(r"(?m)^  publish:\n((?:    .*\n|\s*\n)*)", text)
        assert publish_match is not None
        publish_block = publish_match.group(1)
        assert re.search(r"(?m)^    environment:\s*baseline-sealing\s*$", publish_block)
        assert re.search(r"(?m)^    permissions:\n      contents: write$", publish_block)
        assert not USES.search(publish_block)
        for forbidden in ("write-all", "id-token", "packages:", "actions:"):
            assert forbidden not in text
        return

    assert re.search(r"(?m)^permissions:\s*\n\s+contents:\s*read\s*$", text)
    if path.name != "release.yml":
        assert not re.search(r"(?m)^\s+\w[\w-]*:\s*write\s*$", text)
        assert write_lines == []
        return
    assert len(write_lines) == 2
    assert write_lines[0].strip() == "contents: write"
    assert "'{repositories: [$repo], permissions: {contents: \"write\"}}'" in write_lines[1]
    assert re.search(
        r"(?m)^jobs:\n  release:\n(?:    .*\n)*?    permissions:\n      contents: write$", text
    )
    dispatch_match = re.search(r"(?m)^  dispatch-catalog-sync:\n((?:    .*\n|\s*\n)*)", text)
    assert dispatch_match is not None
    dispatch_block = dispatch_match.group(1)
    assert re.search(r"(?m)^    permissions:\n      contents: read$", dispatch_block)
    assert not re.search(r"(?m)^\s+contents:\s*write\s*$", dispatch_block)
    assert not USES.search(dispatch_block)
    assert "'{repositories: [$repo], permissions: {contents: \"write\"}}'" in dispatch_block
    for forbidden in ("write-all", "id-token", "packages:", "actions:"):
        assert forbidden not in text


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_expression_is_interpolated_into_a_run_script(path: Path) -> None:
    assert [script for script in run_scripts(read(path)) if "${{" in script] == []


def test_ci_checks_out_without_credentials_and_runs_the_full_verify() -> None:
    text = read(ROOT / ".github" / "workflows" / "ci.yml")
    scripts = run_scripts(text)

    assert "push:" not in text
    assert "pull_request:" in text
    assert "workflow_dispatch:" in text
    cron_match = re.search(r'(?m)^\s*-\s*cron:\s*"(\d+)\s+\d+\s+\*\s+\*\s+\d+"$', text)
    assert cron_match is not None
    assert int(cron_match.group(1)) not in (0, 15, 30, 45)
    assert "concurrency:" in text
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text
    assert "persist-credentials: false" in text
    assert "enable-cache: true" in text
    assert "uv sync --locked" in scripts
    assert "uv run python scripts/harness/verify.py" in scripts


def test_pinned_regex_rejects_local_traversal_and_non_workflow_paths() -> None:
    assert PINNED.match("./.github/workflows/ci.yml")
    assert not PINNED.match("./.github/workflows/../evil.yml")
    assert not PINNED.match("./actions/local/action.yml")
    assert not PINNED.match("actions/checkout@v4")


def test_run_scripts_reads_inline_and_block_scalars() -> None:
    text = "steps:\n  - run: echo one\n  - run: |\n      echo two\n      echo three\n  - name: x\n"

    assert run_scripts(text) == ["echo one", "      echo two\n      echo three"]
