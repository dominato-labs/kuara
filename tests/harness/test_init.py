"""Tests for the local kit installer (scripts/harness/init.py, `cli.py init`)."""

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import check_structure
import check_tamper
import cli
import config
import dialect
import doctor
import init
import pytest

SOURCE = init.SOURCE_ROOT
OMITTED_RUNTIME = frozenset({"init.py", "catalog.py", "fleet.py"})
KIT_SCRIPTS = sorted(
    p.name for p in (SOURCE / "scripts" / "harness").glob("*.py") if p.name not in OMITTED_RUNTIME
)
PROJECT_OWNED = (
    "AGENTS.md",
    ".harness/config.toml",
    ".agents/rules/anti-patterns.md",
    ".agents/rules/product.md",
    ".agents/rules/structure.md",
    ".agents/rules/tech.md",
    "docs/adr/0000-template.md",
)


def make_target(tmp_path: Path, name: str = "projeto-demo") -> Path:
    target = tmp_path / name
    target.mkdir()
    (target / ".git").mkdir()  # anchors validate_spec's repository discovery inside tmp_path
    return target


def run_init(target: Path, *args: str) -> int:
    return init.main(["--target", str(target), *args], source=SOURCE, cwd=target)


def files_under(root: Path) -> set[str]:
    return {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


def test_init_projects_the_complete_local_kit(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--vendored") == 0

    for name in KIT_SCRIPTS:
        copied = target / ".harness" / "runtime" / name
        assert copied.read_bytes() == (SOURCE / "scripts" / "harness" / name).read_bytes()
    for omitted in sorted(OMITTED_RUNTIME):
        assert not (target / ".harness" / "runtime" / omitted).exists()
    core_text = (target / ".harness" / "core.toml").read_text(encoding="utf-8")
    assert ".harness/runtime/" in core_text
    assert "scripts/harness/" not in core_text
    assert (target / ".agents" / "hooks.json").read_bytes() == init.render_hooks(
        SOURCE, (), vendored=True
    )
    for relative in PROJECT_OWNED:
        assert (target / relative).is_file(), relative
    assert not (target / ".harness" / "packs").exists()
    assert not (target / "scripts").exists()
    assert not (target / "harness").exists()
    assert not (target / "harness.toml").exists()


def test_init_projects_exactly_the_kit_and_no_repository_history(tmp_path: Path) -> None:
    """Requisito 1.3: ADRs 0001+, research and local [untrusted] exemptions stay in ai-harness."""
    target = make_target(tmp_path)

    assert run_init(target, "--vendored") == 0

    expected = {f".harness/runtime/{name}" for name in KIT_SCRIPTS}
    expected |= {
        ".harness/core.toml",
        ".harness/baseline.json",
        ".harness/catalog.toml",
        ".agents/hooks.json",
        *(f".harness/project/{name}" for name in PROJECT_RULE_FILES),
        *PROJECT_OWNED,
    }
    if (SOURCE / "harness" / "mcp-catalog.toml").is_file():
        expected.add(".harness/mcp-catalog.toml")
    expected |= {f".agents/rules/{name}" for name in CORE_RULE_FILES}
    expected |= {f".agents/agents/{name}" for name in CORE_AGENT_FILES}
    expected |= {
        f".agents/skills/{skill}/{p.relative_to(SOURCE / 'plugin' / 'skills' / skill).as_posix()}"
        for skill in CORE_SKILL_DIRS
        for p in (SOURCE / "plugin" / "skills" / skill).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix not in {".pyc", ".pyo"}
    }
    assert files_under(target) == expected
    cfg = config.load(target / ".harness" / "config.toml")
    assert cfg.untrusted.exempt_paths == ()
    assert cfg.exempt_paths == ()


def test_plugin_carries_no_repository_history_or_research() -> None:
    plugin = SOURCE / "plugin"
    files = [p.relative_to(plugin).as_posix().lower() for p in plugin.rglob("*") if p.is_file()]
    history = {"adr", "docs", "research", "specs", "raw"}

    assert [f for f in files if history & set(f.split("/")[:-1])] == []
    assert [f for f in files if Path(f).name.startswith(("0001-", "adr-"))] == []


def test_init_never_generates_distribution_artifacts(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--packs", "python,node,web-ui,research-guard") == 0

    written = files_under(target)
    assert ".harness/lock.toml" not in written
    assert ".github/workflows/propagate.yml" not in written
    assert not any(path.startswith(".github/") for path in written)
    assert not any(part in path for path in written for part in (".claude", ".kiro", ".codex"))


def test_rendered_harness_toml_names_the_project_and_enables_the_packs(tmp_path: Path) -> None:
    target = make_target(tmp_path, "meu-servico")

    assert run_init(target, "--packs", "python,web-ui") == 0

    cfg = config.load(target / ".harness" / "config.toml", harness_root=SOURCE)
    assert cfg.project_name == "meu-servico"
    assert cfg.packs == ("python", "web-ui")
    assert any(gate.name == "py-lint" for gate in cfg.gates)


def test_render_harness_toml_accepts_a_crlf_template(tmp_path: Path) -> None:
    """A Windows checkout (core.autocrlf=true) must not hide the `$`-anchored placeholders."""
    template = (SOURCE / "harness" / "templates" / "harness.toml").read_bytes()
    source = tmp_path / "source"
    (source / "harness" / "templates").mkdir(parents=True)
    crlf = template.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    (source / "harness" / "templates" / "harness.toml").write_bytes(crlf)

    rendered = init.render_harness_toml(source, "meu-servico", ("python",))

    assert b"\r" not in rendered
    assert b'name = "meu-servico"\n' in rendered
    assert b'enabled = ["python"]\n' in rendered


def test_only_the_requested_packs_are_installed(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--packs", "python") == 0

    assert (target / ".harness" / "packs" / "python" / "pack.toml").is_file()
    assert not (target / ".harness" / "packs" / "python" / "rules").exists()
    assert (target / ".agents" / "rules" / "python.md").is_file()
    assert not (target / ".harness" / "packs" / "node").exists()
    assert not (target / ".harness" / "packs" / "research-guard").exists()
    assert not (target / "harness").exists()
    assert not any(p.suffix == ".pyc" for p in (target / ".harness").rglob("*"))


def test_pack_hooks_are_registered_without_double_quotes(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--packs", "research-guard") == 0

    data = json.loads((target / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    entry = data["policy-research"]["PreToolUse"][0]
    command = entry["hooks"][0]["command"]
    assert entry["matcher"] == ""
    assert command.startswith("python ../.harness/policies/research/")
    assert '"' not in command
    assert (target / ".agents" / Path(command.split()[1])).resolve().is_file()
    links = (target / "docs" / "links.txt").read_text(encoding="utf-8")
    assert all(line.startswith("#") for line in links.splitlines() if line.strip())
    assert data["harness-guards"] == template_hooks()["harness-guards"]


def test_init_accepts_legacy_ai_pack_aliases(tmp_path: Path) -> None:
    target = make_target(tmp_path, "legacy-ai")

    assert run_init(target, "--packs", "ai-engineering,chatbot-agents") == 0

    cfg = config.load(target / ".harness" / "config.toml", harness_root=SOURCE)
    assert cfg.packs == ("ai-agents",)
    assert (target / ".harness" / "packs" / "ai-agents" / "pack.toml").is_file()
    assert not (target / ".harness" / "packs" / "ai-engineering").exists()
    assert not (target / ".harness" / "packs" / "chatbot-agents").exists()
    assert (target / ".agents" / "rules" / "ai-agents.md").is_file()
    assert (target / ".agents" / "skills" / "anthropic-claude-api" / "SKILL.md").is_file()
    assert (target / ".agents" / "skills" / "chatbot-context-memory" / "SKILL.md").is_file()
    assert check_structure.check_all(target) == []


def test_terraform_pack_init_projects_rule_and_hook(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--packs", "terraform") == 0

    assert (target / ".harness" / "packs" / "terraform" / "pack.toml").is_file()
    assert not (target / ".harness" / "packs" / "terraform" / "rules").exists()
    assert (target / ".agents" / "rules" / "terraform.md").is_file()
    data = json.loads((target / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    entry = data["pack-terraform"]["PreToolUse"][0]
    command = entry["hooks"][0]["command"]
    assert entry["matcher"] == ""
    assert command == "python ../.harness/packs/terraform/scripts/terraform_guard.py"
    assert '"' not in command
    assert (target / ".agents" / Path(command.split()[1])).resolve().is_file()
    assert check_structure.check_all(target) == []


@pytest.mark.parametrize(
    "packs",
    [
        (),
        ("python", "node", "web-ui", "research-guard", "data-engineering", "bi-pbip", "terraform"),
    ],
)
def test_projected_repository_passes_check_structure(tmp_path: Path, packs: tuple[str]) -> None:
    target = make_target(tmp_path)
    args = ("--packs", ",".join(packs)) if packs else ()

    assert run_init(target, *args) == 0

    assert check_structure.check_all(target) == []


def test_projected_repository_passes_its_core_gates(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--vendored", "--packs", "python,research-guard") == 0

    completed = subprocess.run(
        [sys.executable, str(target / ".harness" / "runtime" / "verify.py"), "--group", "core"],
        cwd=target,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "ALL GATES PASSED" in completed.stdout


def test_dry_run_reports_the_plan_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--vendored", "--packs", "node", "--dry-run") == 0

    out = capsys.readouterr().out
    assert "dry-run" in out
    assert "create: .harness/runtime/cli.py" in out
    assert "create: .harness/packs/node/pack.toml" in out
    assert files_under(target) == set()


def test_second_run_is_idempotent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = make_target(tmp_path)
    assert run_init(target) == 0
    capsys.readouterr()

    assert run_init(target) == 0

    out = capsys.readouterr().out
    assert "create:" not in out
    assert "overwrite:" not in out
    assert "HARNESS INIT DONE: 0 file(s) written" in out


def test_changed_kit_file_is_a_conflict_and_nothing_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--vendored") == 0
    guards = target / ".harness" / "runtime" / "guards.py"
    guards.write_text("# local edit\n", encoding="utf-8")
    (target / ".harness" / "core.toml").unlink()
    capsys.readouterr()

    assert run_init(target, "--vendored") == 1

    out = capsys.readouterr().out
    assert "conflict: .harness/runtime/guards.py" in out
    assert "nothing was written" in out
    assert guards.read_text(encoding="utf-8") == "# local edit\n"
    assert not (target / ".harness" / "core.toml").exists()


def test_force_overwrites_kit_files_but_keeps_project_files(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--vendored") == 0
    guards = target / ".harness" / "runtime" / "guards.py"
    guards.write_text("# local edit\n", encoding="utf-8")
    agents = target / "AGENTS.md"
    agents.write_text("# Contrato do projeto\n", encoding="utf-8")

    assert run_init(target, "--vendored", "--force") == 0

    assert guards.read_bytes() == (SOURCE / "scripts" / "harness" / "guards.py").read_bytes()
    assert agents.read_text(encoding="utf-8") == "# Contrato do projeto\n"


def test_kept_harness_toml_warns_about_packs_it_does_not_enable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    (target / ".harness").mkdir()
    (target / ".harness" / "config.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")

    assert run_init(target, "--packs", "node") == 0

    out = capsys.readouterr().out
    assert "kept: .harness/config.toml" in out
    assert 'add "node" to [packs].enabled' in out
    assert (target / ".harness" / "config.toml").read_text(
        encoding="utf-8"
    ) == '[project]\nname = "x"\n'


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--packs", "rust"], "unsupported pack `rust`"),
        (["--packs"], "--packs needs a value"),
        (["--bogus"], "unknown argument `--bogus`"),
    ],
)
def test_invalid_arguments_fail_with_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str], message: str
) -> None:
    target = make_target(tmp_path)

    assert run_init(target, *args) == 1

    assert message in capsys.readouterr().out
    assert files_under(target) == set()


def test_missing_target_is_rejected(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_init(tmp_path / "missing") == 1
    assert "not an existing directory" in capsys.readouterr().out


def test_the_kit_source_is_never_a_target(capsys: pytest.CaptureFixture[str]) -> None:
    assert init.main(["--dry-run"], source=SOURCE, cwd=SOURCE) == 1
    assert "own source repository" in capsys.readouterr().out


def test_a_folder_inside_the_kit_source_is_never_a_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "kit"
    inner = source / "tests" / "sandbox"
    inner.mkdir(parents=True)

    assert init.main(["--target", str(inner), "--dry-run"], source=source, cwd=inner) == 1

    assert "own source repository" in capsys.readouterr().out


def test_global_antigravity_config_is_never_a_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "home"
    target = home / ".gemini" / "config"
    target.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)

    assert run_init(target) == 1

    assert "~/.gemini/" in capsys.readouterr().out
    assert files_under(target) == set()


def test_cli_dispatches_init(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = make_target(tmp_path)

    assert cli.main(["init", "--target", str(target), "--dry-run"]) == 0

    assert "HARNESS INIT (dry-run" in capsys.readouterr().out


# Hooks-file merge (Requisito 1, specs/kit-adoption-compat). Synthetic third-party entries only.
HOOKS_REL = ".agents/hooks.json"
HOOKS_TEMPLATE = SOURCE / "harness" / "templates" / "hooks.antigravity.json"
THIRD_PARTY_GROUP: dict[str, Any] = {
    "PreToolUse": [
        {
            "matcher": "",
            "hooks": [{"type": "command", "command": "python ../tools/meu_hook.py", "timeout": 10}],
        }
    ]
}
UNKNOWN_TOP_LEVEL: dict[str, Any] = {"owner": "time-dados", "notes": ["a", "b"]}


def template_hooks() -> dict[str, Any]:
    return json.loads(init.render_hooks(SOURCE, ()).decode("utf-8"))


def read_hooks(target: Path) -> dict[str, Any]:
    return json.loads((target / HOOKS_REL).read_text(encoding="utf-8"))


def write_hooks(target: Path, doc: object, indent: int = 2) -> None:
    path = target / HOOKS_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(doc, indent=indent) + "\n").encode("utf-8"))


def with_third_party(doc: dict[str, Any]) -> dict[str, Any]:
    return {**doc, "meu-grupo": copy.deepcopy(THIRD_PARTY_GROUP)}


def kit_groups(doc: dict[str, Any]) -> dict[str, Any]:
    return {name: doc[name] for name in template_hooks() if name in doc}


def snapshot(root: Path) -> dict[str, bytes]:
    return {relative: (root / relative).read_bytes() for relative in files_under(root)}


def test_init_creates_hooks_file_when_absent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    packs = init.load_packs(SOURCE, ("research-guard",))

    assert run_init(target, "--packs", "research-guard") == 0

    assert f"create: {HOOKS_REL}" in capsys.readouterr().out
    assert (target / HOOKS_REL).read_bytes() == init.render_hooks(SOURCE, packs)


@pytest.mark.parametrize("args", [(), ("--force",)], ids=["without-force", "with-force"])
def test_init_merges_hooks_file_when_kit_entries_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    target = make_target(tmp_path)
    write_hooks(target, {"meu-grupo": THIRD_PARTY_GROUP, "x-meta": UNKNOWN_TOP_LEVEL})

    assert run_init(target, *args) == 0

    assert f"merge: {HOOKS_REL}" in capsys.readouterr().out
    doc = read_hooks(target)
    assert doc["meu-grupo"] == THIRD_PARTY_GROUP
    assert doc["x-meta"] == UNKNOWN_TOP_LEVEL
    assert kit_groups(doc) == template_hooks()
    assert list(doc) == [*template_hooks(), "meu-grupo", "x-meta"]


def test_init_reports_unchanged_when_hooks_file_matches_merge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    assert run_init(target) == 0
    write_hooks(target, with_third_party(template_hooks()), indent=4)
    before = (target / HOOKS_REL).read_bytes()
    written: list[Path] = []
    # The spy wraps the private writer the design names (Requisito 1.5); no public seam exists.
    original_write = init._atomic_write  # pyright: ignore[reportPrivateUsage]

    def spy(path: Path, data: bytes) -> None:
        written.append(path)
        original_write(path, data)

    monkeypatch.setattr(init, "_atomic_write", spy)
    capsys.readouterr()

    assert run_init(target) == 0

    assert f"unchanged: {HOOKS_REL}" in capsys.readouterr().out
    assert target / HOOKS_REL not in written
    assert (target / HOOKS_REL).read_bytes() == before


def test_init_force_twice_is_idempotent_with_third_party_entries(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    write_hooks(target, {"meu-grupo": THIRD_PARTY_GROUP})
    assert run_init(target, "--force") == 0
    first_hooks = (target / HOOKS_REL).read_bytes()
    first_baseline = (target / ".harness" / "baseline.json").read_bytes()
    capsys.readouterr()

    assert run_init(target, "--force") == 0

    out = capsys.readouterr().out
    assert f"unchanged: {HOOKS_REL}" in out
    assert "unchanged: .harness/baseline.json" in out
    assert (target / HOOKS_REL).read_bytes() == first_hooks
    assert (target / ".harness" / "baseline.json").read_bytes() == first_baseline
    assert read_hooks(target)["meu-grupo"] == THIRD_PARTY_GROUP


def _change_command(doc: dict[str, Any]) -> None:
    doc["harness-guards"]["PreToolUse"][0]["hooks"][0]["command"] += " --extra"


def _change_timeout(doc: dict[str, Any]) -> None:
    doc["harness-stop"]["Stop"][0]["timeout"] = 5


def _change_matcher(doc: dict[str, Any]) -> None:
    doc["harness-guards"]["PreToolUse"][0]["matcher"] = "run_command"


def _change_type(doc: dict[str, Any]) -> None:
    doc["harness-session-start"]["SessionStart"][0]["type"] = "http"


def _change_group_content(doc: dict[str, Any]) -> None:
    doc["harness-post"]["Stop"] = copy.deepcopy(doc["harness-stop"]["Stop"])


def _duplicate_entry(doc: dict[str, Any]) -> None:
    doc["harness-stop"]["Stop"].append(copy.deepcopy(doc["harness-stop"]["Stop"][0]))


KIT_ENTRY_CHANGES = pytest.mark.parametrize(
    "change",
    [
        _change_command,
        _change_timeout,
        _change_matcher,
        _change_type,
        _change_group_content,
        _duplicate_entry,
    ],
    ids=["command", "timeout", "matcher", "type", "group-content", "duplicate"],
)


@KIT_ENTRY_CHANGES
def test_init_reports_conflict_when_kit_entry_differs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[dict[str, Any]], None],
) -> None:
    target = make_target(tmp_path)
    assert run_init(target) == 0
    doc = with_third_party(template_hooks())
    change(doc)
    write_hooks(target, doc)
    (target / ".harness" / "catalog.toml").unlink()
    before = snapshot(target)
    capsys.readouterr()

    assert run_init(target) == 1

    out = capsys.readouterr().out
    assert f"conflict: {HOOKS_REL}" in out
    assert "nothing was written" in out
    assert snapshot(target) == before


@KIT_ENTRY_CHANGES
def test_init_force_replaces_only_kit_entries(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[dict[str, Any]], None],
) -> None:
    target = make_target(tmp_path)
    assert run_init(target) == 0
    doc = {**with_third_party(template_hooks()), "x-meta": copy.deepcopy(UNKNOWN_TOP_LEVEL)}
    change(doc)
    write_hooks(target, doc)
    capsys.readouterr()

    assert run_init(target, "--force") == 0

    assert f"merge: {HOOKS_REL}" in capsys.readouterr().out
    merged = read_hooks(target)
    assert kit_groups(merged) == template_hooks()
    assert merged["meu-grupo"] == THIRD_PARTY_GROUP
    assert merged["x-meta"] == UNKNOWN_TOP_LEVEL


@pytest.mark.parametrize(
    ("args", "code", "status", "pack_group_kept"),
    [
        (("--packs", "none", "--force"), 0, "merge", False),
        (("--packs", "none"), 1, "conflict", True),
    ],
    ids=["with-force", "without-force"],
)
def test_init_handles_retired_pack_entries(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    args: tuple[str, ...],
    code: int,
    status: str,
    pack_group_kept: bool,
) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--packs", "terraform") == 0
    write_hooks(target, with_third_party(read_hooks(target)))
    capsys.readouterr()

    assert run_init(target, *args) == code

    assert f"{status}: {HOOKS_REL}" in capsys.readouterr().out
    doc = read_hooks(target)
    assert ("pack-terraform" in doc) is pack_group_kept
    assert doc["meu-grupo"] == THIRD_PARTY_GROUP


@pytest.mark.parametrize("args", [(), ("--force",)], ids=["without-force", "with-force"])
@pytest.mark.parametrize("content", [b"{not json\n", b"[]\n"], ids=["invalid-json", "top-list"])
def test_init_fails_on_invalid_hooks_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes, args: tuple[str, ...]
) -> None:
    target = make_target(tmp_path)
    (target / ".agents").mkdir()
    (target / HOOKS_REL).write_bytes(content)

    assert run_init(target, *args) == 1

    failures = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("HARNESS INIT FAILED:")
    ]
    assert any(HOOKS_REL in line for line in failures)
    assert files_under(target) == {HOOKS_REL}
    assert (target / HOOKS_REL).read_bytes() == content


@pytest.mark.parametrize("args", [(), ("--force",)], ids=["without-force", "with-force"])
def test_init_fails_on_duplicate_key_in_hooks_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    target = make_target(tmp_path)
    content = b'{"meu-grupo": {}, "meu-grupo": {}}\n'
    (target / ".agents").mkdir()
    (target / HOOKS_REL).write_bytes(content)

    assert run_init(target, *args) == 1

    failures = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("HARNESS INIT FAILED:")
    ]
    assert failures == [f"HARNESS INIT FAILED: {HOOKS_REL}: duplicate key `meu-grupo`"]
    assert files_under(target) == {HOOKS_REL}
    assert (target / HOOKS_REL).read_bytes() == content


def test_init_dry_run_lists_merge(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = make_target(tmp_path)
    write_hooks(target, {"meu-grupo": THIRD_PARTY_GROUP})
    before = snapshot(target)

    assert run_init(target, "--dry-run") == 0

    assert f"merge: {HOOKS_REL}" in capsys.readouterr().out
    assert snapshot(target) == before


def summary_line(report: str) -> str:
    return next(line for line in report.splitlines() if line.startswith("Summary: "))


def test_report_summary_counts_merge(tmp_path: Path) -> None:
    actions = [
        init.Action("AGENTS.md", "create", b""),
        init.Action(HOOKS_REL, "merge", b""),
    ]

    report = init.render_report(tmp_path, actions, init.Options(target=tmp_path))

    assert summary_line(report) == (
        "Summary: 1 create, 0 overwrite, 0 unchanged, 0 kept, 0 conflict, 1 merge, "
        "0 migrate, 0 remove, 0 skipped"
    )


def test_report_summary_counts_skipped(tmp_path: Path) -> None:
    actions = [
        init.Action(".agents/rules/product.md", "skipped", b""),
        init.Action("AGENTS.md", "unchanged", b""),
    ]

    report = init.render_report(tmp_path, actions, init.Options(target=tmp_path))

    assert summary_line(report) == (
        "Summary: 0 create, 0 overwrite, 1 unchanged, 0 kept, 0 conflict, 0 merge, "
        "0 migrate, 0 remove, 1 skipped"
    )


def test_report_summary_counts_migrate_and_remove(tmp_path: Path) -> None:
    actions = [
        init.Action(".harness/config.toml", "migrate", b""),
        init.Action("harness.toml", "remove", b""),
    ]

    report = init.render_report(tmp_path, actions, init.Options(target=tmp_path))

    assert summary_line(report) == (
        "Summary: 0 create, 0 overwrite, 0 unchanged, 0 kept, 0 conflict, 0 merge, "
        "1 migrate, 1 remove, 0 skipped"
    )


# [init] skip_templates (Requisito 8, specs/kit-adoption-compat).
RULE_FILES = {
    "anti-patterns": ".agents/rules/anti-patterns.md",
    "product": ".agents/rules/product.md",
    "structure": ".agents/rules/structure.md",
    "tech": ".agents/rules/tech.md",
}


def report_lines(out: str) -> set[str]:
    return {line.strip() for line in out.splitlines()}


@pytest.mark.parametrize(
    ("args", "written"), [((), True), (("--dry-run",), False)], ids=["apply", "dry-run"]
)
def test_init_skips_templates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...], written: bool
) -> None:
    target = make_target(tmp_path)
    (target / ".harness").mkdir()
    (target / ".harness" / "config.toml").write_text(
        '[init]\nskip_templates = ["product", "tech"]\n', encoding="utf-8"
    )

    assert run_init(target, *args) == 0

    lines = report_lines(capsys.readouterr().out)
    assert f"skipped: {RULE_FILES['product']}" in lines
    assert f"skipped: {RULE_FILES['tech']}" in lines
    assert not (target / RULE_FILES["product"]).exists()
    assert not (target / RULE_FILES["tech"]).exists()
    assert f"create: {RULE_FILES['structure']}" in lines
    assert f"create: {RULE_FILES['anti-patterns']}" in lines
    assert (target / RULE_FILES["structure"]).is_file() is written
    assert (target / RULE_FILES["anti-patterns"]).is_file() is written


@pytest.mark.parametrize(
    "seed",
    [
        {".harness/config.toml": '[project]\nname = "x"\n'},
        {".harness/config.toml": "[init]\n"},
        {},
    ],
    ids=["init-table-absent", "skip-key-absent", "no-config-toml"],
)
def test_init_without_skip_templates_behaves_as_before(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], seed: dict[str, str]
) -> None:
    target = make_target(tmp_path)
    for relative, text in seed.items():
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    assert run_init(target) == 0

    out = capsys.readouterr().out
    lines = report_lines(out)
    assert "skipped:" not in out
    for name, relative in RULE_FILES.items():
        assert f"create: {relative}" in lines
        template = SOURCE / "harness" / "templates" / f"{name}.md"
        # Calls the internal renderer specified for consumer projection; no public seam exists.
        expected = init._render_project_template(  # pyright: ignore[reportPrivateUsage]
            template.read_bytes()
        )
        assert (target / relative).read_bytes() == expected


def test_init_fails_on_invalid_skip_templates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    (target / ".harness").mkdir()
    (target / ".harness" / "config.toml").write_text(
        '[init]\nskip_templates = ["product", "AGENTS"]\n', encoding="utf-8"
    )
    before = snapshot(target)

    assert run_init(target) == 1

    failures = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("HARNESS INIT FAILED: [init] skip_templates")
    ]
    assert any("`AGENTS`" in line for line in failures)
    assert snapshot(target) == before


def test_init_fails_on_invalid_target_toml(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    (target / ".harness").mkdir()
    (target / ".harness" / "config.toml").write_text("[init\nskip_templates = \n", encoding="utf-8")
    before = snapshot(target)

    assert run_init(target) == 1

    out = capsys.readouterr().out
    assert any(
        line.startswith("HARNESS INIT FAILED: .harness/config.toml is not valid TOML (")
        for line in out.splitlines()
    )
    assert snapshot(target) == before


CORE_RULE_FILES = frozenset({"security.md", "ai-security.md", "behavior.md", "testing.md"})
PROJECT_RULE_FILES = frozenset({"anti-patterns.md", "product.md", "structure.md", "tech.md"})
CORE_AGENT_FILES = frozenset(
    {
        "researcher.md",
        "planner.md",
        "implementer.md",
        "code-reviewer.md",
        "security-auditor.md",
    }
)
CORE_SKILL_DIRS = frozenset(
    {
        "spec-fast-track",
        "spec-driven",
        "review",
        "fix-bug",
        "write-tests",
        "git-worktree-flow",
    }
)


def test_init_standalone_has_no_global_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    target = make_target(tmp_path)

    assert run_init(target, "--mode", "hybrid") == 1
    assert "unknown argument `--mode`" in capsys.readouterr().out
    assert files_under(target) == set()

    assert run_init(target) == 0
    assert (target / ".agents" / "rules" / "security.md").is_file()
    assert (target / ".agents" / "agents" / "researcher.md").is_file()
    assert (target / ".agents" / "skills" / "spec-driven" / "SKILL.md").is_file()
    assert not (fake_home / ".gemini").exists()
    assert not (fake_home / ".claude").exists()


def test_init_projects_exact_core_bundle(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target) == 0

    rules_dir = target / ".agents" / "rules"
    agents_dir = target / ".agents" / "agents"
    skills_dir = target / ".agents" / "skills"
    assert {p.name for p in rules_dir.iterdir() if p.is_file()} == (
        CORE_RULE_FILES | PROJECT_RULE_FILES
    )
    assert not (rules_dir / "AGENTS.md").exists()
    assert {p.name for p in agents_dir.iterdir() if p.is_file()} == CORE_AGENT_FILES
    assert {p.name for p in skills_dir.iterdir() if p.is_dir()} == CORE_SKILL_DIRS

    for rule in CORE_RULE_FILES:
        assert (rules_dir / rule).read_bytes() == init._rewrite_consumer_markdown(  # pyright: ignore[reportPrivateUsage]
            (SOURCE / "plugin" / "rules" / rule).read_bytes(), f".agents/rules/{rule}"
        )
    manifest = dialect.load_agent_manifest(SOURCE / "harness" / "agents.toml")
    adapter = dialect.get_dialect("antigravity")
    for agent_file in CORE_AGENT_FILES:
        path = SOURCE / "plugin" / "agents" / agent_file
        prompt = adapter.compile_agent(path.stem, path.read_text(encoding="utf-8"), manifest)
        assert (agents_dir / agent_file).read_bytes() == init._rewrite_consumer_markdown(  # pyright: ignore[reportPrivateUsage]
            prompt.encode(), f".agents/agents/{agent_file}"
        )
    for skill in CORE_SKILL_DIRS:
        expected_files = {
            p.relative_to(SOURCE / "plugin" / "skills" / skill).as_posix()
            for p in (SOURCE / "plugin" / "skills" / skill).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix not in {".pyc", ".pyo"}
        }
        actual_files = {
            p.relative_to(skills_dir / skill).as_posix()
            for p in (skills_dir / skill).rglob("*")
            if p.is_file()
        }
        assert actual_files == expected_files
        for rel in expected_files:
            raw = (SOURCE / "plugin" / "skills" / skill / rel).read_bytes()
            dest = f".agents/skills/{skill}/{rel}"
            expected = (
                init._rewrite_consumer_markdown(raw, dest)  # pyright: ignore[reportPrivateUsage]
                if rel.endswith(".md")
                else raw
            )
            assert (skills_dir / skill / rel).read_bytes() == expected


def test_init_preserves_adr0016_layers(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target) == 0

    assert (
        check_structure.parse_front_matter((target / "AGENTS.md").read_text(encoding="utf-8"))
        is None
    )
    for rule in ("security.md", "ai-security.md"):
        meta = check_structure.parse_front_matter(
            (target / ".agents" / "rules" / rule).read_text(encoding="utf-8")
        )
        assert meta is not None
        assert meta.get("trigger") == "always_on"

    behavior_meta = check_structure.parse_front_matter(
        (target / ".agents" / "rules" / "behavior.md").read_text(encoding="utf-8")
    )
    assert behavior_meta is not None
    assert behavior_meta.get("trigger") == "model_decision"

    testing_meta = check_structure.parse_front_matter(
        (target / ".agents" / "rules" / "testing.md").read_text(encoding="utf-8")
    )
    assert testing_meta is not None
    assert testing_meta.get("trigger") in {"glob", "model_decision"}

    for skill in CORE_SKILL_DIRS:
        skill_meta = check_structure.parse_front_matter(
            (target / ".agents" / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
        )
        assert skill_meta is not None
        assert skill_meta.get("name") == skill

    for agent_file in CORE_AGENT_FILES:
        agent_meta = check_structure.parse_front_matter(
            (target / ".agents" / "agents" / agent_file).read_text(encoding="utf-8")
        )
        assert agent_meta is not None
        assert agent_meta.get("subagent") == "true"
        assert agent_meta.get("mainAgent") == "false"


def test_init_force_overwrites_kit_owned_and_keeps_project_owned(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--packs", "bi-pbip") == 0

    kit_owned_paths = (
        ".agents/rules/security.md",
        ".agents/agents/researcher.md",
        ".agents/skills/spec-driven/SKILL.md",
        ".agents/skills/powerbi-pbip-tmdl/SKILL.md",
    )
    for rel in kit_owned_paths:
        (target / rel).write_text("# local override\n", encoding="utf-8")

    project_edits = {
        "AGENTS.md": "# Contrato local\n",
        ".harness/config.toml": '[project]\nname = "custom"\n',
        ".agents/rules/product.md": "---\ntrigger: always_on\n---\n# Produto local\n",
        ".agents/rules/tech.md": "---\ntrigger: always_on\n---\n# Tech local\n",
        ".agents/rules/structure.md": "---\ntrigger: always_on\n---\n# Estrutura local\n",
        ".agents/rules/anti-patterns.md": "---\ntrigger: always_on\n---\n# Erros locais\n",
    }
    for rel, content in project_edits.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    assert run_init(target, "--packs", "bi-pbip") == 1
    assert run_init(target, "--packs", "bi-pbip", "--force") == 0

    expected_sources = {
        ".agents/rules/security.md": SOURCE / "plugin" / "rules" / "security.md",
        ".agents/skills/spec-driven/SKILL.md": (
            SOURCE / "plugin" / "skills" / "spec-driven" / "SKILL.md"
        ),
        ".agents/skills/powerbi-pbip-tmdl/SKILL.md": (
            SOURCE / "plugin" / "skills" / "powerbi-pbip-tmdl" / "SKILL.md"
        ),
    }
    for rel, src_path in expected_sources.items():
        assert (target / rel).read_bytes() == init._rewrite_consumer_markdown(  # pyright: ignore[reportPrivateUsage]
            src_path.read_bytes(), rel
        )

    researcher = (target / ".agents/agents/researcher.md").read_text(encoding="utf-8")
    assert '"read_file"' in researcher
    assert "model: flash" in researcher
    assert "# " in researcher

    for rel, content in project_edits.items():
        assert (target / rel).read_text(encoding="utf-8") == content


@pytest.mark.parametrize(
    ("packs", "shared_skill", "expected_agents"),
    [
        (
            ("bi-pbip", "web-ui"),
            "dataviz-accessibility-darkmode",
            (),
        ),
        (
            ("ai-engineering", "chatbot-agents"),
            "mcp-governance",
            (),
        ),
    ],
    ids=["bi-pbip+web-ui", "ai-engineering+chatbot-agents"],
)
def test_init_deduplicates_shared_pack_skills(
    tmp_path: Path,
    packs: tuple[str, ...],
    shared_skill: str,
    expected_agents: tuple[str, ...],
) -> None:
    target = make_target(tmp_path)

    actions = init.plan(SOURCE, init.Options(target=target, packs=packs))
    paths = [action.path for action in actions]
    shared_path = f".agents/skills/{shared_skill}/SKILL.md"
    assert len(paths) == len(set(paths))
    assert paths.count(shared_path) == 1

    assert run_init(target, "--packs", ",".join(packs)) == 0
    assert (target / shared_path).read_bytes() == init._rewrite_consumer_markdown(  # pyright: ignore[reportPrivateUsage]
        (SOURCE / "plugin" / "skills" / shared_skill / "SKILL.md").read_bytes(),
        shared_path,
    )
    assert expected_agents == ()
    assert {p.name for p in (target / ".agents" / "agents").iterdir() if p.is_file()} == (
        CORE_AGENT_FILES
    )


def test_init_rejects_symlink_escape_in_plugin_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    shutil.copytree(SOURCE / "scripts" / "harness", source / "scripts" / "harness")
    shutil.copytree(SOURCE / "harness", source / "harness")
    shutil.copytree(SOURCE / "plugin", source / "plugin")
    (source / "docs" / "adr").mkdir(parents=True)
    shutil.copy2(SOURCE / init.ADR_TEMPLATE, source / init.ADR_TEMPLATE)

    escape_file = source / "plugin" / "skills" / "spec-fast-track" / "escape.md"
    escape_file.write_text("# escaped\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("outside secret\n", encoding="utf-8")

    orig_is_symlink = Path.is_symlink
    orig_islink = os.path.islink
    orig_resolve = Path.resolve

    def fake_is_symlink(self: Path) -> bool:
        return self == escape_file or orig_is_symlink(self)

    def fake_islink(path: str | os.PathLike[str]) -> bool:
        return Path(path) == escape_file or orig_islink(path)

    def fake_resolve(self: Path, strict: bool = False) -> Path:
        return outside if self == escape_file else orig_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    monkeypatch.setattr(os.path, "islink", fake_islink)
    monkeypatch.setattr(Path, "resolve", fake_resolve)

    target = make_target(tmp_path)
    with pytest.raises(init.InitError, match=r"(?i)symlink|outside|escape"):
        init.plan(source, init.Options(target=target))
    assert files_under(target) == set()


def test_init_projects_six_core_skills_and_catalog_toml(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert init.CORE_SKILLS == (
        "spec-fast-track",
        "spec-driven",
        "review",
        "fix-bug",
        "write-tests",
        "git-worktree-flow",
    )
    assert run_init(target) == 0
    assert (target / ".harness" / "catalog.toml").read_bytes() == (
        SOURCE / "harness" / "catalog.toml"
    ).read_bytes()
    for optional_skill in ("verify-app", "harness-setup", "repo-map", "pr-impact-analysis"):
        assert not (target / ".agents" / "skills" / optional_skill).exists()


def test_init_catalog_and_recommend_modes_print_output_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert init.main(["--catalog"], source=SOURCE, cwd=tmp_path) == 0
    catalog_out = capsys.readouterr().out
    for expected in ("essential", "standard", "platform", "spec-driven"):
        assert expected in catalog_out
    assert files_under(tmp_path) == set()

    assert init.main(["--catalog", "--json"], source=SOURCE, cwd=tmp_path) == 0
    catalog_json = json.loads(capsys.readouterr().out)
    assert {"profiles", "packs", "skills"} <= set(catalog_json)
    assert files_under(tmp_path) == set()

    target = make_target(tmp_path)
    (target / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")

    assert (
        init.main(["--recommend", "--target", str(target), "--json"], source=SOURCE, cwd=tmp_path)
        == 0
    )
    rec_json = json.loads(capsys.readouterr().out)
    assert {"profile", "packs", "skills", "suggested_command"} <= set(rec_json)
    assert "python" in rec_json["packs"]
    assert files_under(target) == {"pyproject.toml"}

    assert init.main(["--catalog", "--force"], source=SOURCE, cwd=tmp_path) == 1
    assert "HARNESS INIT FAILED" in capsys.readouterr().out

    assert (
        init.main(
            ["--recommend", "--target", str(target), "--sync-config"], source=SOURCE, cwd=tmp_path
        )
        == 1
    )
    assert "HARNESS INIT FAILED" in capsys.readouterr().out


def test_init_profile_two_and_three_project_profile_skills_and_write_config(
    tmp_path: Path,
) -> None:
    target = make_target(tmp_path, "app-p2")
    assert run_init(target, "--profile", "2") == 0

    for skill in (*CORE_SKILL_DIRS, "repo-map", "pr-impact-analysis"):
        assert (target / ".agents" / "skills" / skill / "SKILL.md").is_file()
    assert not (target / ".agents" / "skills" / "create-specialist").exists()
    assert config.load(target / ".harness" / "config.toml", harness_root=SOURCE).profile == 2
    assert "profile = 2" in (target / ".harness" / "config.toml").read_text(encoding="utf-8")
    assert check_tamper.verify(target) == []
    assert doctor.main([], root=target, harness_root=SOURCE) == 0

    target = make_target(tmp_path, "app-p3")
    assert run_init(target, "--profile", "3") == 0

    for skill in (*CORE_SKILL_DIRS, "repo-map", "pr-impact-analysis", "create-specialist"):
        assert (target / ".agents" / "skills" / skill / "SKILL.md").is_file()
    assert config.load(target / ".harness" / "config.toml", harness_root=SOURCE).profile == 3
    assert "profile = 3" in (target / ".harness" / "config.toml").read_text(encoding="utf-8")


def test_init_skills_resolves_transitive_requires_skills_and_exclude_skills(
    tmp_path: Path,
) -> None:
    target = make_target(tmp_path, "app-transitive")
    assert run_init(target, "--skills", "schema-drift-gatekeeper") == 0

    assert (target / ".agents" / "skills" / "schema-drift-gatekeeper" / "SKILL.md").is_file()
    assert (target / ".agents" / "skills" / "data-contracts-odcs" / "SKILL.md").is_file()
    assert config.load(target / ".harness" / "config.toml", harness_root=SOURCE).skills == (
        "schema-drift-gatekeeper",
    )
    assert check_tamper.verify(target) == []

    target = make_target(tmp_path, "app-exclude")
    assert (
        run_init(
            target,
            "--profile",
            "2",
            "--skills",
            "verify-app",
            "--exclude-skills",
            "pr-impact-analysis",
        )
        == 0
    )

    assert (target / ".agents" / "skills" / "repo-map" / "SKILL.md").is_file()
    assert (target / ".agents" / "skills" / "verify-app" / "SKILL.md").is_file()
    assert not (target / ".agents" / "skills" / "pr-impact-analysis").exists()
    assert check_tamper.verify(target) == []


@pytest.mark.parametrize(
    "args",
    [
        ("--profile", "4"),
        ("--skills", "unknown-skill"),
        ("--skills", "harness-setup"),
        ("--exclude-skills", "spec-driven"),
        ("--skills", "schema-drift-gatekeeper", "--exclude-skills", "data-contracts-odcs"),
    ],
    ids=[
        "invalid-profile",
        "unknown-skill",
        "meta-skill",
        "exclude-core-skill",
        "exclude-required-skill",
    ],
)
def test_init_rejects_invalid_profile_unknown_meta_or_protected_exclusions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    target = make_target(tmp_path)

    assert run_init(target, *args) == 1
    assert "HARNESS INIT FAILED:" in capsys.readouterr().out
    assert files_under(target) == set()


def test_init_upgrade_preserves_existing_harness_toml_selection_when_flags_omitted(
    tmp_path: Path,
) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--profile", "2", "--packs", "python", "--skills", "verify-app") == 0

    verify_skill = target / ".agents" / "skills" / "verify-app" / "SKILL.md"
    verify_skill.write_text("# local edit\n", encoding="utf-8")

    assert run_init(target, "--force") == 0

    assert (target / ".harness" / "packs" / "python" / "pack.toml").is_file()
    for skill in ("repo-map", "pr-impact-analysis", "verify-app"):
        assert (target / ".agents" / "skills" / skill / "SKILL.md").is_file()
    assert verify_skill.read_bytes() == init._rewrite_consumer_markdown(  # pyright: ignore[reportPrivateUsage]
        (SOURCE / "plugin" / "skills" / "verify-app" / "SKILL.md").read_bytes(),
        ".agents/skills/verify-app/SKILL.md",
    )
    cfg = config.load(target / ".harness" / "config.toml", harness_root=SOURCE)
    assert cfg.profile == 2
    assert cfg.packs == ("python",)
    assert cfg.skills == ("verify-app",)
    assert check_tamper.verify(target) == []


def test_init_sync_config_patches_existing_harness_toml_preserving_comments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--packs", "python") == 0

    harness_toml = target / ".harness" / "config.toml"
    custom_block = (
        "\n# comentario-do-projeto\n"
        "[[gates]]\n"
        'name = "custom-check"\n'
        'command = ["python", "-V"]\n'
        'hint = "Install Python"\n'
        'group = "stack"\n'
    )
    before_text = harness_toml.read_text(encoding="utf-8") + custom_block
    harness_toml.write_text(before_text, encoding="utf-8")
    capsys.readouterr()

    assert (
        run_init(
            target,
            "--profile",
            "2",
            "--packs",
            "python,node",
            "--skills",
            "verify-app",
            "--force",
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "kept: .harness/config.toml" in out
    assert "WARNING: .harness/config.toml was kept" in out
    assert harness_toml.read_text(encoding="utf-8") == before_text

    assert (
        run_init(
            target,
            "--profile",
            "2",
            "--packs",
            "python,node",
            "--skills",
            "verify-app",
            "--sync-config",
            "--force",
        )
        == 0
    )
    synced_text = harness_toml.read_text(encoding="utf-8")
    assert "# comentario-do-projeto" in synced_text
    assert 'name = "custom-check"' in synced_text
    cfg = config.load(harness_toml, harness_root=SOURCE)
    assert cfg.profile == 2
    assert cfg.packs == ("python", "node")
    assert cfg.skills == ("verify-app",)
    assert any(g.name == "custom-check" for g in cfg.gates)


def test_harness_toml_template_declares_determinism_section_with_lf() -> None:
    import tomllib

    raw = (SOURCE / "harness" / "templates" / "harness.toml").read_bytes()
    assert b"\r\n" not in raw
    data = tomllib.loads(raw.decode("utf-8"))
    assert data["determinism"] == {"include": [], "exempt_paths": []}


def test_init_dotdir_creates_harness_motor_artifacts(tmp_path: Path) -> None:
    target = make_target(tmp_path, "motor-dotdir")

    assert run_init(target, "--vendored", "--packs", "python") == 0

    assert (target / ".harness" / "config.toml").is_file()
    assert (target / ".harness" / "core.toml").is_file()
    assert (target / ".harness" / "baseline.json").is_file()
    assert (target / ".harness" / "catalog.toml").is_file()
    assert (target / ".harness" / "runtime" / "cli.py").is_file()
    assert (target / ".harness" / "runtime" / "verify.py").is_file()
    assert (target / ".harness" / "packs" / "python" / "pack.toml").is_file()
    assert check_tamper.verify(target) == []


def test_init_dotdir_projects_catalog_toml(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target) == 0

    assert (target / ".harness" / "catalog.toml").read_bytes() == (
        SOURCE / "harness" / "catalog.toml"
    ).read_bytes()
    assert not (target / "harness" / "catalog.toml").exists()


def test_init_dotdir_omits_init_and_catalog_from_runtime(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--vendored") == 0

    runtime_dir = target / ".harness" / "runtime"
    assert not (runtime_dir / "init.py").exists()
    assert not (runtime_dir / "catalog.py").exists()
    assert (runtime_dir / "verify.py").is_file()


def test_init_dotdir_pack_omits_rules_dir_and_rewrites_pack_toml(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    source_policy_bytes = (
        SOURCE / "harness" / "policies" / "research" / "policy.toml"
    ).read_bytes()

    assert run_init(target, "--packs", "python,research-guard") == 0

    assert not (target / ".harness" / "packs" / "python" / "rules").exists()
    assert not (target / ".harness" / "policies" / "research" / "rules").exists()
    assert (target / ".agents" / "rules" / "python.md").is_file()
    assert (target / ".agents" / "rules" / "research-policy.md").is_file()
    assert (
        target / ".harness" / "policies" / "research" / "scripts" / "research_guard.py"
    ).is_file()
    py_pack = (target / ".harness" / "packs" / "python" / "pack.toml").read_text(encoding="utf-8")
    rg_policy = (target / ".harness" / "policies" / "research" / "policy.toml").read_text(
        encoding="utf-8"
    )
    assert ".harness/packs/python/scripts/" in py_pack
    assert not re.search(r"(?<![.\w/])harness/packs/python/scripts/", py_pack)
    assert "../.harness/policies/research/scripts/research_guard.py" in rg_policy
    assert not re.search(r"(?<![.\w/])harness/policies/research/", rg_policy)
    assert (
        SOURCE / "harness" / "policies" / "research" / "policy.toml"
    ).read_bytes() == source_policy_bytes


def test_init_dotdir_creates_zero_root_scripts_or_harness_dirs(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--packs", "python,terraform") == 0

    assert not (target / "scripts").exists()
    assert not (target / "harness").exists()
    assert not (target / "harness.toml").exists()


@pytest.mark.parametrize(
    ("profile_args", "expect_adr"),
    [
        (("--profile", "1"), False),
        (("--profile", "2"), True),
        (("--profile", "3"), True),
        ((), True),
    ],
    ids=["profile-1", "profile-2", "profile-3", "profile-default"],
)
def test_init_dotdir_adr_template_by_profile(
    tmp_path: Path, profile_args: tuple[str, ...], expect_adr: bool
) -> None:
    target = make_target(tmp_path)

    assert run_init(target, *profile_args) == 0

    assert (target / "docs" / "adr" / "0000-template.md").is_file() is expect_adr
    assert check_structure.check_all(target) == []


def test_init_dotdir_profile_1_preserves_existing_adr_template(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    adr_path = target / "docs" / "adr" / "0000-template.md"
    adr_path.parent.mkdir(parents=True)
    adr_path.write_text("# Custom ADR\n", encoding="utf-8")

    assert run_init(target, "--profile", "1") == 0

    assert adr_path.read_text(encoding="utf-8") == "# Custom ADR\n"


def test_init_rewrites_core_toml_commands_to_dotdir_runtime() -> None:
    import tomllib

    raw = (SOURCE / "harness" / "core.toml").read_bytes()
    # Calls the internal helper specified in design.md; no public seam exists.
    rewritten = init._rewrite_core_toml(raw)  # pyright: ignore[reportPrivateUsage]
    text = rewritten.decode("utf-8")

    assert "scripts/harness/" not in text
    assert ".harness/runtime/" in text
    parsed = config.parse(tomllib.loads(text))
    assert all(
        gate.command[1].startswith(".harness/runtime/")
        for gate in parsed.gates
        if len(gate.command) > 1 and gate.command[0] == "python"
    )

    with pytest.raises(init.InitError):
        # Calls the internal helper specified in design.md; no public seam exists.
        init._rewrite_core_toml(b"[[gates]\nbroken = true\n")  # pyright: ignore[reportPrivateUsage]


def test_init_rewrites_pack_toml_commands_without_mutating_source() -> None:
    import tomllib

    pack_path = SOURCE / "harness" / "packs" / "api-contracts" / "pack.toml"
    before = pack_path.read_bytes()
    # Calls the internal helper specified in design.md; no public seam exists.
    rewritten = init._rewrite_pack_toml(before, "api-contracts")  # pyright: ignore[reportPrivateUsage]
    text = rewritten.decode("utf-8")

    assert not re.search(r"(?<![.\w/])harness/packs/api-contracts/", text)
    assert ".harness/packs/api-contracts/" in text
    assert isinstance(tomllib.loads(text), dict)
    assert pack_path.read_bytes() == before

    with pytest.raises(init.InitError):
        # Calls the internal helper specified in design.md; no public seam exists.
        init._rewrite_pack_toml(b"[pack\nbroken = 1\n", "python")  # pyright: ignore[reportPrivateUsage]


def _seed_legacy_consumer(target: Path, *, harness_toml_text: str | None = None) -> None:
    (target / "scripts" / "harness").mkdir(parents=True)
    for py_file in (SOURCE / "scripts" / "harness").glob("*.py"):
        (target / "scripts" / "harness" / py_file.name).write_bytes(py_file.read_bytes())
    (target / "harness").mkdir(parents=True)
    (target / "harness" / "core.toml").write_bytes((SOURCE / "harness" / "core.toml").read_bytes())
    (target / "harness" / "baseline.json").write_text(
        '{"version": 2, "files": {}}\n', encoding="utf-8"
    )
    (target / "harness" / "catalog.toml").write_bytes(
        (SOURCE / "harness" / "catalog.toml").read_bytes()
    )
    rg_legacy_dir = target / "harness" / "packs" / "research-guard"
    shutil.copytree(
        SOURCE / "harness" / "policies" / "research",
        rg_legacy_dir,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (rg_legacy_dir / "policy.toml").rename(rg_legacy_dir / "pack.toml")
    cfg_text = (
        harness_toml_text
        if harness_toml_text is not None
        else '[project]\nname = "legado"\n\n[packs]\nenabled = ["research-guard"]\n'
    )
    (target / "harness.toml").write_bytes(cfg_text.encode("utf-8"))
    (target / "tools").mkdir(parents=True, exist_ok=True)
    (target / "tools" / "meu_hook.py").write_text("import sys\n\nsys.exit(0)\n", encoding="utf-8")
    hooks_tpl = json.loads(
        (SOURCE / "harness" / "templates" / "hooks.antigravity.json").read_text("utf-8")
    )
    rg_cmd = "python ../harness/packs/research-guard/scripts/research_guard.py"
    legacy_hooks = {
        **hooks_tpl,
        "pack-research-guard": {
            "PreToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": rg_cmd,
                            "timeout": 30,
                        }
                    ],
                }
            ]
        },
        "meu-grupo": copy.deepcopy(THIRD_PARTY_GROUP),
    }
    write_hooks(target, legacy_hooks)


def test_init_detects_legacy_layout_and_plans_migration(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    _seed_legacy_consumer(target)

    actions = init.plan(
        SOURCE,
        init.Options(
            target=target,
            policies=config.PoliciesConfig(research=True),
            policies_explicit=True,
            force=True,
        ),
    )
    by_path = {action.path: action.status for action in actions}

    assert by_path[".harness/config.toml"] == "migrate"
    assert by_path["harness.toml"] == "remove"
    assert by_path["harness/core.toml"] == "remove"
    assert by_path["harness/baseline.json"] == "remove"
    assert by_path["harness/catalog.toml"] == "remove"
    assert by_path["scripts/harness/cli.py"] == "remove"
    assert by_path["scripts/harness/init.py"] == "remove"
    assert by_path["harness/packs/research-guard/pack.toml"] == "remove"
    assert by_path["harness/packs/research-guard/rules/research-policy.md"] == "remove"
    assert by_path[".agents/hooks.json"] == "merge"


def test_init_migrates_harness_toml_byte_for_byte_with_comments(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    legacy_text = (
        "# comentario importante do cliente\r\n"
        "[project]\r\n"
        'name = "legado"\r\n'
        "profile = 2\r\n\r\n"
        "[packs]\r\n"
        'enabled = ["research-guard"]\r\n'
    )
    _seed_legacy_consumer(target, harness_toml_text=legacy_text)
    expected_bytes = legacy_text.encode("utf-8")

    assert run_init(target, "--force") == 0

    assert (target / ".harness" / "config.toml").read_bytes() == expected_bytes
    assert not (target / "harness.toml").exists()
    assert config.load(target / ".harness" / "config.toml", harness_root=SOURCE).profile == 2


def test_init_never_overwrites_existing_dotdir_config_even_with_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    _seed_legacy_consumer(target, harness_toml_text='[project]\nname = "antigo"\n')
    (target / ".harness").mkdir()
    existing_bytes = b'# ja migrado\n[project]\nname = "novo"\n'
    (target / ".harness" / "config.toml").write_bytes(existing_bytes)
    capsys.readouterr()

    assert run_init(target, "--force") == 0

    out = capsys.readouterr().out
    assert "kept: .harness/config.toml" in out
    assert (target / ".harness" / "config.toml").read_bytes() == existing_bytes


def test_init_migration_preserves_third_party_hooks_and_upgrades_kit_hooks(
    tmp_path: Path,
) -> None:
    target = make_target(tmp_path)
    _seed_legacy_consumer(target)

    # Without --force, legacy kit hook paths conflict and write nothing.
    assert run_init(target, "--packs", "research-guard") == 1
    assert (target / "harness.toml").is_file()

    # With --force, kit/pack hooks upgrade to ../.harness/ and third-party hooks stay intact.
    assert run_init(target, "--vendored", "--packs", "research-guard", "--force") == 0
    doc = read_hooks(target)
    assert doc["meu-grupo"] == THIRD_PARTY_GROUP
    pre_cmd = doc["harness-guards"]["PreToolUse"][0]["hooks"][0]["command"]
    pack_cmd = doc["policy-research"]["PreToolUse"][0]["hooks"][0]["command"]
    assert pre_cmd == "python ../.harness/runtime/cli.py hook pre --agent antigravity"
    assert pack_cmd == "python ../.harness/policies/research/scripts/research_guard.py"
    assert check_structure.check_all(target) == []


def test_init_migration_removes_only_kit_owned_and_keeps_project_files(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    _seed_legacy_consumer(target)
    (target / "scripts" / "custom.py").write_text("print('custom')\n", encoding="utf-8")
    (target / "scripts" / "harness" / "custom_local.py").write_text(
        "# local script\n", encoding="utf-8"
    )
    (target / "harness" / "notas.txt").write_text("notas do projeto\n", encoding="utf-8")

    assert run_init(target, "--packs", "research-guard", "--force") == 0

    assert (target / "scripts" / "custom.py").read_text(encoding="utf-8") == "print('custom')\n"
    assert (target / "scripts" / "harness" / "custom_local.py").read_text(
        encoding="utf-8"
    ) == "# local script\n"
    assert (target / "harness" / "notas.txt").read_text(encoding="utf-8") == "notas do projeto\n"
    assert not (target / "scripts" / "harness" / "cli.py").exists()
    assert not (target / "harness" / "core.toml").exists()
    assert not (target / "harness" / "baseline.json").exists()
    assert not (target / "harness" / "packs").exists()
    assert not (target / "harness.toml").exists()


def test_init_migration_dry_run_makes_zero_fs_changes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    _seed_legacy_consumer(target)
    before = snapshot(target)
    capsys.readouterr()

    assert run_init(target, "--packs", "research-guard", "--force", "--dry-run") == 0

    out = capsys.readouterr().out
    assert "migrate: .harness/config.toml" in out
    assert "remove: harness.toml" in out
    assert "remove: scripts/harness/cli.py" in out
    assert snapshot(target) == before


def test_init_migration_with_sync_config_migrates_and_patches_dotdir_config(
    tmp_path: Path,
) -> None:
    target = make_target(tmp_path)
    _seed_legacy_consumer(
        target,
        harness_toml_text=(
            "# comentario preservado\n"
            "[project]\n"
            'name = "legado"\n\n'
            "[packs]\n"
            'enabled = ["research-guard"]\n'
        ),
    )

    assert run_init(target, "--profile", "2", "--packs", "python", "--sync-config", "--force") == 0

    assert not (target / "harness.toml").exists()
    text = (target / ".harness" / "config.toml").read_text(encoding="utf-8")
    assert "# comentario preservado" in text
    cfg = config.load(target / ".harness" / "config.toml", harness_root=SOURCE)
    assert cfg.profile == 2
    assert cfg.packs == ("python",)


def test_init_antigravity_dotdir_tree_structure(tmp_path: Path) -> None:
    target = make_target(tmp_path)

    assert run_init(target, "--vendored", "--packs", "python") == 0

    assert (target / "AGENTS.md").is_file()
    assert (target / ".agents" / "hooks.json").is_file()
    assert (target / ".agents" / "rules" / "security.md").is_file()
    assert (target / ".agents" / "rules" / "python.md").is_file()
    assert (target / ".agents" / "agents" / "implementer.md").is_file()
    assert (target / ".agents" / "skills" / "spec-driven" / "SKILL.md").is_file()
    assert (target / ".harness" / "config.toml").is_file()
    assert (target / ".harness" / "core.toml").is_file()
    assert (target / ".harness" / "baseline.json").is_file()
    assert (target / ".harness" / "runtime" / "cli.py").is_file()
    assert check_structure.check_all(target) == []


def test_init_rewrites_installed_markdown_paths_preserving_cli_init_and_legacy_docs(
    tmp_path: Path,
) -> None:
    target = make_target(tmp_path)

    rc = init.main(
        [
            "--target",
            str(target),
            "--profile",
            "2",
            "--packs",
            "python,api-contracts,ai-engineering,research-guard,github,terraform",
        ],
        source=SOURCE,
        cwd=target,
    )
    assert rc == 0

    ai_security = (target / ".agents" / "rules" / "ai-security.md").read_text(encoding="utf-8")
    assert ".harness/core.toml" in ai_security
    assert ".harness/baseline.json" in ai_security
    assert ".harness/config.toml" in ai_security
    assert not re.search(r"(?<![.\w/:])harness/core\.toml\b", ai_security)
    assert not re.search(r"(?<![.\w/:])harness/baseline\.json\b", ai_security)
    assert not re.search(r"(?<![.\w/:])harness\.toml\b", ai_security)

    for pack_rule in ("api-contracts.md", "github.md", "terraform.md"):
        rule_text = (target / ".agents" / "rules" / pack_rule).read_text(encoding="utf-8")
        assert ".harness/packs/" in rule_text
        assert not re.search(r"(?<![.\w/:])harness/packs/", rule_text)
    terraform_text = (target / ".agents" / "rules" / "terraform.md").read_text(encoding="utf-8")
    assert ".harness/config.toml" in terraform_text
    assert not re.search(r"(?<![.\w/:])harness\.toml\b", terraform_text)

    auditor = (target / ".agents" / "agents" / "security-auditor.md").read_text(encoding="utf-8")
    assert ".harness/runtime/check_secrets.py" in auditor
    assert ".harness/baseline.json" in auditor
    assert not re.search(r"(?<![.\w/:])scripts/harness/", auditor)
    assert not re.search(r"(?<![.\w/:])harness/baseline\.json\b", auditor)

    mcp_skill = (target / ".agents" / "skills" / "mcp-governance" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    assert ".harness/mcp-catalog.toml" in mcp_skill
    assert not re.search(r"(?<![.\w/:])harness/mcp-catalog\.toml\b", mcp_skill)

    setup_files = dict(init.extra_skill_files(SOURCE, ("harness-setup",)))
    adocao = setup_files[".agents/skills/harness-setup/resources/adocao.md"].decode("utf-8")
    i03_line = next(line for line in adocao.splitlines() if line.startswith("| I-03 |"))
    i06_line = next(line for line in adocao.splitlines() if line.startswith("| I-06 |"))
    i10_line = next(line for line in adocao.splitlines() if line.startswith("| I-10 |"))
    assert "harness/core.toml" in i03_line
    assert ".harness/core.toml" not in i03_line
    assert "<ai-harness>/scripts/harness/validate_spec.py" in i06_line
    assert "scripts/harness/" in i10_line
    assert ".harness/runtime/" not in i10_line
    assert "`.harness/config.toml` (`harness.toml` em legado)" in adocao
    assert "(e um `harness.toml` legado é migrado byte a byte para `.harness/config.toml`)" in (
        adocao
    )
    assert "Se o `harness.toml` do Alvo ainda declarar" in adocao

    setup_skill = setup_files[".agents/skills/harness-setup/SKILL.md"].decode("utf-8")
    setup_fluxo = setup_files[
        ".agents/skills/harness-setup/references/fluxo-e-diagnostico.md"
    ].decode("utf-8")
    assert "<ai-harness>/scripts/harness/cli.py init" in setup_skill
    assert "(ou `harness.toml` legado, migrado automaticamente para `.harness/config.toml`)" in (
        f"{setup_skill}\n{setup_fluxo}"
    )

    sample = (
        b"Run `python scripts/harness/cli.py init --force` once.\r\n"
        b"Run `python scripts/harness/cli.py verify` in CI.\r\n"
        b"Keep origin/main:harness/core.toml ../scripts/harness/x.py "
        b"<ai-harness>/scripts/harness/cli.py .harness/runtime/verify.py "
        b".harness/packs/python/pack.toml unchanged.\r\n"
        b"Paths: harness/pbip-sanity-baseline.json harness/catalog.toml "
        b"harness/mcp-catalog.toml harness/baseline.json harness/core.toml "
        b"harness/packs/python/pack.toml harness.toml\r\n"
    )
    rewrite_md = init._rewrite_consumer_markdown  # pyright: ignore[reportPrivateUsage]
    rewritten = rewrite_md(sample, ".agents/rules/sample.md")
    decoded = rewritten.decode("utf-8")
    assert "python scripts/harness/cli.py init --force" in decoded
    assert "python .harness/runtime/cli.py verify" in decoded
    assert "origin/main:harness/core.toml" in decoded
    assert "../scripts/harness/x.py" in decoded
    assert "<ai-harness>/scripts/harness/cli.py" in decoded
    assert ".harness/runtime/verify.py" in decoded
    assert ".harness/packs/python/pack.toml" in decoded
    assert ".harness/pbip-sanity-baseline.json" in decoded
    assert ".harness/catalog.toml" in decoded
    assert ".harness/mcp-catalog.toml" in decoded
    assert ".harness/baseline.json" in decoded
    assert ".harness/core.toml" in decoded
    assert "harness.toml" not in decoded.replace(".harness/config.toml", "")
    assert ".harness/config.toml" in decoded
    assert "\r\n" in decoded
    assert rewrite_md(rewritten, ".agents/rules/sample.md") == rewritten

    with pytest.raises(init.InitError):
        rewrite_md(b"\xff\xfeinvalid", ".agents/rules/bad.md")


def test_init_migrates_pbip_sanity_baseline_atomically_and_guards_existing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    legacy_bytes = (
        b'{\r\n  "version": 1,\r\n  "entries": [\r\n'
        b'    {"path": "M.tmdl", "measure": "Pct", "rule": "dax-divide"}\r\n'
        b"  ]\r\n}\r\n"
    )

    # 1) Legacy layout with harness/pbip-sanity-baseline.json (without --packs bi-pbip):
    #    --dry-run writes nothing; --force migrates bytes and removes legacy & empty harness/.
    target_mig = make_target(tmp_path, "migrate")
    _seed_legacy_consumer(target_mig)
    (target_mig / "harness" / "pbip-sanity-baseline.json").write_bytes(legacy_bytes)
    before_dry = snapshot(target_mig)
    capsys.readouterr()

    assert run_init(target_mig, "--force", "--dry-run") == 0
    dry_out = capsys.readouterr().out
    assert "migrate: .harness/pbip-sanity-baseline.json" in dry_out
    assert "remove: harness/pbip-sanity-baseline.json" in dry_out
    assert snapshot(target_mig) == before_dry

    assert run_init(target_mig, "--force") == 0
    mig_out = capsys.readouterr().out
    assert "migrate: .harness/pbip-sanity-baseline.json" in mig_out
    assert "remove: harness/pbip-sanity-baseline.json" in mig_out
    assert (target_mig / ".harness" / "pbip-sanity-baseline.json").read_bytes() == legacy_bytes
    assert not (target_mig / "harness" / "pbip-sanity-baseline.json").exists()
    assert not (target_mig / "harness").exists()

    # 2) Both exist with identical bytes: keep destination, remove only legacy without warning.
    target_same = make_target(tmp_path, "identical")
    _seed_legacy_consumer(target_same)
    (target_same / ".harness").mkdir()
    (target_same / "harness" / "pbip-sanity-baseline.json").write_bytes(legacy_bytes)
    (target_same / ".harness" / "pbip-sanity-baseline.json").write_bytes(legacy_bytes)
    capsys.readouterr()

    assert run_init(target_same, "--force") == 0
    same_out = capsys.readouterr().out
    assert "remove: harness/pbip-sanity-baseline.json" in same_out
    assert "WARNING:" not in same_out
    assert (target_same / ".harness" / "pbip-sanity-baseline.json").read_bytes() == legacy_bytes
    assert not (target_same / "harness" / "pbip-sanity-baseline.json").exists()

    # 3) Both exist with divergent bytes (even with --force): keep both unchanged and emit WARNING:.
    target_div = make_target(tmp_path, "divergent")
    _seed_legacy_consumer(target_div)
    (target_div / ".harness").mkdir()
    legacy_div = (
        b'{"version": 1, "entries": ['
        b'{"path": "A.tmdl", "measure": "OldHidden", "rule": "dax-divide"}]}\n'
    )
    dotdir_div = (
        b'{"version": 1, "entries": ['
        b'{"path": "B.tmdl", "measure": "NewHidden", "rule": "dax-iferror"}]}\n'
    )
    (target_div / "harness" / "pbip-sanity-baseline.json").write_bytes(legacy_div)
    (target_div / ".harness" / "pbip-sanity-baseline.json").write_bytes(dotdir_div)
    capsys.readouterr()

    assert run_init(target_div, "--force") == 0
    div_out = capsys.readouterr().out
    warning_lines = [
        line
        for line in div_out.splitlines()
        if line.startswith("WARNING:") and "pbip-sanity-baseline.json" in line
    ]
    assert warning_lines
    assert "OldHidden" not in div_out
    assert "NewHidden" not in div_out
    assert (target_div / "harness" / "pbip-sanity-baseline.json").read_bytes() == legacy_div
    assert (target_div / ".harness" / "pbip-sanity-baseline.json").read_bytes() == dotdir_div

    # 4) apply() guard: refuse removing legacy baseline if target baseline does not exist on disk.
    target_guard = make_target(tmp_path, "apply_guard")
    (target_guard / "harness").mkdir()
    (target_guard / "harness" / "pbip-sanity-baseline.json").write_bytes(legacy_bytes)
    with pytest.raises(init.InitError, match="pbip-sanity-baseline.json"):
        init.apply(target_guard, [init.Action("harness/pbip-sanity-baseline.json", "remove", b"")])
    assert (target_guard / "harness" / "pbip-sanity-baseline.json").read_bytes() == legacy_bytes

    # 5) Symlink guard on legacy or target baseline fails with InitError without mutation.
    orig_is_symlink = Path.is_symlink

    target_sym_legacy = make_target(tmp_path, "sym_legacy")
    (target_sym_legacy / "harness").mkdir()
    sym_legacy_path = target_sym_legacy / "harness" / "pbip-sanity-baseline.json"
    sym_legacy_path.write_bytes(legacy_bytes)

    def _fake_is_symlink_legacy(self: Path) -> bool:
        return True if self == sym_legacy_path else orig_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink_legacy)
    before_sym_legacy = snapshot(target_sym_legacy)
    with pytest.raises(init.InitError, match="symlink"):
        init.plan(SOURCE, init.Options(target=target_sym_legacy, force=True))
    assert snapshot(target_sym_legacy) == before_sym_legacy

    target_sym_dotdir = make_target(tmp_path, "sym_dotdir")
    (target_sym_dotdir / "harness").mkdir()
    (target_sym_dotdir / "harness" / "pbip-sanity-baseline.json").write_bytes(legacy_bytes)
    (target_sym_dotdir / ".harness").mkdir()
    sym_dotdir_path = target_sym_dotdir / ".harness" / "pbip-sanity-baseline.json"
    sym_dotdir_path.write_bytes(legacy_bytes)

    def _fake_is_symlink_dotdir(self: Path) -> bool:
        return True if self == sym_dotdir_path else orig_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink_dotdir)
    before_sym_dotdir = snapshot(target_sym_dotdir)
    with pytest.raises(init.InitError, match="symlink"):
        init.plan(SOURCE, init.Options(target=target_sym_dotdir, force=True))
    assert snapshot(target_sym_dotdir) == before_sym_dotdir


def _find_legacy_consumer_md_violations(
    rel_path: str, text: str, *, allow_claude: bool = False
) -> list[str]:
    violations: list[str] = []
    if "..harness/" in text:
        violations.append(f"{rel_path}: contains '..harness/'")
    if ".harness/.harness/" in text:
        violations.append(f"{rel_path}: contains '.harness/.harness/'")
    if allow_claude:
        if ".claude/rules/project/project/" in text:
            violations.append(f"{rel_path}: contains '.claude/rules/project/project/'")
        if ".claude/rules/core/core/" in text:
            violations.append(f"{rel_path}: contains '.claude/rules/core/core/'")

    is_adocao = rel_path.endswith("/harness-setup/resources/adocao.md")
    patterns = (
        ("scripts/harness/", re.compile(r"(?<![.\w/:])scripts/harness/(?!cli\.py\s+init\b)")),
        ("harness/packs/", re.compile(r"(?<![.\w/:])harness/packs/")),
        ("harness/core.toml", re.compile(r"(?<![.\w/:])harness/core\.toml\b")),
        ("harness/baseline.json", re.compile(r"(?<![.\w/:])harness/baseline\.json\b")),
        ("harness/catalog.toml", re.compile(r"(?<![.\w/:])harness/catalog\.toml\b")),
        ("harness/mcp-catalog.toml", re.compile(r"(?<![.\w/:])harness/mcp-catalog\.toml\b")),
        (
            "harness/pbip-sanity-baseline.json",
            re.compile(r"(?<![.\w/:])harness/pbip-sanity-baseline\.json\b"),
        ),
        ("harness.toml", re.compile(r"(?<![.\w/:])harness\.toml\b")),
    )
    for idx, line in enumerate(text.splitlines(), start=1):
        lowered = line.lower()
        for label, pattern in patterns:
            if pattern.search(line) is None:
                continue
            if is_adocao and label == "harness/core.toml" and line.startswith("| I-03 |"):
                continue
            if is_adocao and label == "scripts/harness/" and line.startswith("| I-10 |"):
                continue
            if label == "harness.toml" and (
                ".harness/config.toml" in line
                or (
                    is_adocao
                    and (
                        line.startswith(("| I-03 |", "| I-10 |"))
                        or "legado" in lowered
                        or "ainda declarar" in lowered
                    )
                )
            ):
                continue
            violations.append(f"{rel_path}:{idx}: legacy `{label}` in {line.strip()}")
    return violations


def test_init_all_packs_and_skills_no_legacy_refs_and_idempotent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Install all 13 packs, both policies and all non-meta skills, verify no leaks, init x2."""
    all_packs = sorted(config.SUPPORTED_PACKS)
    assert len(all_packs) == 13
    cat = config.load_catalog(SOURCE)
    non_meta_skills = sorted(name for name, spec in cat.skills.items() if spec.regime != "meta")
    assert len(non_meta_skills) >= 40

    target = make_target(tmp_path, "all-packs-skills")
    assert (
        run_init(
            target,
            "--profile",
            "3",
            "--packs",
            ",".join([*all_packs, "research-guard", "release-craft"]),
            "--skills",
            ",".join(non_meta_skills),
        )
        == 0
    )

    installed_mds = {
        p.relative_to(target).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted((target / ".agents").rglob("*.md"))
        if p.is_file()
    }
    setup_mds = {
        rel: raw.decode("utf-8")
        for rel, raw in init.extra_skill_files(SOURCE, ("harness-setup",))
        if rel.endswith(".md")
    }
    assert ".agents/skills/harness-setup/SKILL.md" in setup_mds

    violations = [
        v
        for rel, text in sorted({**installed_mds, **setup_mds}.items())
        for v in _find_legacy_consumer_md_violations(rel, text)
    ]
    assert violations == []
    assert check_structure.check_references(target) == []

    capsys.readouterr()
    assert (
        run_init(
            target,
            "--profile",
            "3",
            "--packs",
            ",".join([*all_packs, "research-guard", "release-craft"]),
            "--skills",
            ",".join(non_meta_skills),
        )
        == 0
    )
    second_out = capsys.readouterr().out
    summary = next(line for line in second_out.splitlines() if line.startswith("Summary:"))
    for zero_bucket in (
        "0 create",
        "0 overwrite",
        "0 conflict",
        "0 merge",
        "0 migrate",
        "0 remove",
    ):
        assert zero_bucket in summary, second_out


def test_template_includes_gardening_comment_block() -> None:
    import tomllib

    template_path = SOURCE / "harness" / "templates" / "harness.toml"
    text = template_path.read_text(encoding="utf-8")

    commented_lines = [line for line in text.splitlines() if line.lstrip().startswith("#")]
    commented = "\n".join(commented_lines)

    assert "# [gardening]" in commented
    assert "# [gardening.baseline]" in commented
    for expected in (
        "window_days = 30",
        "zero_audit_days = 7",
        "top_hotspots = 15",
        'gardening_branch_prefixes = ["gardening/"]',
        "max_files_per_commit = 4",
        "max_lines_per_commit = 100",
        "max_waivers = 0",
        "max_suppressions = 0",
        "max_boundary_exceptions = 0",
    ):
        assert expected in commented, f"template missing commented gardening entry `{expected}`"

    rendered = init.render_harness_toml(SOURCE, "meu-servico", ("python",))
    decoded = rendered.decode("utf-8")
    assert 'name = "meu-servico"\n' in decoded
    assert 'enabled = ["python"]\n' in decoded
    assert "# [gardening]" in decoded
    assert "# [gardening.baseline]" in decoded

    parsed = tomllib.loads(decoded)
    assert "gardening" not in parsed
    assert parsed["project"]["name"] == "meu-servico"
    assert parsed["packs"]["enabled"] == ["python"]


# Multi-provider projection (unified-multi-provider, Tarefa 3).


def test_init_agent_claude_projects_single_dotdir_and_claude_layout(tmp_path: Path) -> None:
    target = make_target(tmp_path, "proj-claude")

    assert (
        run_init(target, "--vendored", "--agent", "claude", "--packs", "python,research-guard") == 0
    )

    assert (target / ".harness" / "runtime" / "cli.py").is_file()
    assert (target / ".harness" / "core.toml").is_file()
    assert (target / ".harness" / "config.toml").is_file()
    assert (target / ".harness" / "baseline.json").is_file()
    assert (target / ".harness" / "packs" / "python" / "pack.toml").is_file()
    assert (target / ".harness" / "policies" / "research" / "policy.toml").is_file()

    assert not (target / ".agents").exists()
    assert (target / "AGENTS.md").is_file()
    assert (target / "CLAUDE.md").read_text(encoding="utf-8") == "@AGENTS.md\n"

    for rule in CORE_RULE_FILES:
        assert (target / ".claude" / "rules" / "core" / rule).is_file()
    for rule in PROJECT_RULE_FILES:
        assert (target / ".claude" / "rules" / "project" / rule).is_file()
    assert (target / ".claude" / "rules" / "packs" / "python.md").is_file()
    assert (target / ".claude" / "rules" / "policies" / "research-policy.md").is_file()
    for agent_file in CORE_AGENT_FILES:
        assert (target / ".claude" / "agents" / agent_file).is_file()
    for skill in CORE_SKILL_DIRS:
        assert (target / ".claude" / "skills" / skill / "SKILL.md").is_file()
    assert (target / ".claude" / "settings.json").is_file()

    cfg = config.load(target / ".harness" / "config.toml")
    assert cfg.providers == ("claude",)

    baseline = json.loads((target / ".harness" / "baseline.json").read_text(encoding="utf-8"))
    assert baseline["version"] == 2
    assert ".claude/settings.json" in baseline["files"]
    assert ".agents/hooks.json" not in baseline["files"]
    assert ".harness/core.toml" in baseline["files"]
    assert ".harness/runtime/cli.py" in baseline["files"]


def test_init_agent_all_shares_single_dotdir_and_projects_three_providers(tmp_path: Path) -> None:
    target = make_target(tmp_path, "proj-all")

    assert run_init(target, "--vendored", "--agent=all", "--packs", "python,research-guard") == 0

    assert (target / ".harness" / "runtime" / "cli.py").is_file()
    assert (target / ".harness" / "packs" / "python" / "pack.toml").is_file()
    assert (target / "AGENTS.md").is_file()
    assert (target / "CLAUDE.md").read_text(encoding="utf-8") == "@AGENTS.md\n"
    assert (target / ".agents" / "hooks.json").is_file()
    assert (target / ".agents" / "rules" / "security.md").is_file()
    assert (target / ".agents" / "rules" / "python.md").is_file()
    assert (target / ".agents" / "agents" / "implementer.md").is_file()
    assert (target / ".claude" / "settings.json").is_file()
    assert (target / ".claude" / "rules" / "core" / "security.md").is_file()
    assert (target / ".claude" / "rules" / "packs" / "python.md").is_file()
    assert (target / ".claude" / "rules" / "project" / "product.md").is_file()
    assert (target / ".claude" / "agents" / "implementer.md").is_file()
    assert (target / ".claude" / "skills" / "spec-driven" / "SKILL.md").is_file()

    cfg = config.load(target / ".harness" / "config.toml")
    assert cfg.providers == ("antigravity", "claude", "codex")

    baseline = json.loads((target / ".harness" / "baseline.json").read_text(encoding="utf-8"))
    assert baseline["version"] == 2
    assert ".agents/hooks.json" in baseline["files"]
    assert ".claude/settings.json" in baseline["files"]
    assert ".harness/core.toml" in baseline["files"]
    assert ".harness/runtime/cli.py" in baseline["files"]
    assert list(baseline["files"]) == sorted(baseline["files"])


def test_init_claude_transforms_rules_agents_and_pack_hooks(tmp_path: Path) -> None:
    target = make_target(tmp_path, "proj-claude-transform")

    assert (
        run_init(target, "--vendored", "--agent", "claude", "--packs", "python,research-guard") == 0
    )

    sec = (target / ".claude" / "rules" / "core" / "security.md").read_text(encoding="utf-8")
    assert "trigger:" not in sec
    assert "globs:" not in sec

    testing = (target / ".claude" / "rules" / "core" / "testing.md").read_text(encoding="utf-8")
    assert "trigger:" not in testing
    assert "globs:" not in testing
    if testing.startswith("---"):
        assert "paths:" in testing

    anti = (target / ".claude" / "rules" / "project" / "anti-patterns.md").read_text(
        encoding="utf-8"
    )
    assert '".claude/rules/project/anti-patterns.md"' in anti

    py_rule = (target / ".claude" / "rules" / "packs" / "python.md").read_text(encoding="utf-8")
    assert "trigger:" not in py_rule
    assert "globs:" not in py_rule
    assert ".harness/packs/" in py_rule or "python" in py_rule.lower()

    implementer = (target / ".claude" / "agents" / "implementer.md").read_text(encoding="utf-8")
    assert "subagent:" not in implementer
    assert "mainAgent:" not in implementer
    assert "send_message" not in implementer
    assert "model: sonnet" in implementer
    assert "tools: Read, Grep, Glob, Edit, MultiEdit, Write, Bash" in implementer

    researcher = (target / ".claude" / "agents" / "researcher.md").read_text(encoding="utf-8")
    assert "model: haiku" in researcher
    assert "send_message" not in researcher

    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    pre_groups = settings["hooks"]["PreToolUse"]
    pre_cmds = [h["command"] for g in pre_groups for h in g["hooks"]]
    assert 'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" hook pre --agent claude' in (
        pre_cmds
    )
    assert (
        'python "${CLAUDE_PROJECT_DIR}/.harness/policies/research/scripts/research_guard.py"'
        " --agent claude"
    ) in pre_cmds
    for event_name, cli_event in (
        ("PostToolUse", "post"),
        ("SessionStart", "session-start"),
        ("Stop", "stop"),
    ):
        cmds = [h["command"] for g in settings["hooks"][event_name] for h in g["hooks"]]
        assert (
            f'python "${{CLAUDE_PROJECT_DIR}}/.harness/runtime/cli.py" hook {cli_event}'
            " --agent claude"
        ) in cmds


def test_init_claude_respects_skip_templates_and_keeps_project_files(tmp_path: Path) -> None:
    target = make_target(tmp_path, "proj-claude-skip")
    (target / ".harness").mkdir()
    (target / ".harness" / "config.toml").write_text(
        '[project]\nname = "skip"\nproviders = ["claude"]\n\n'
        '[init]\nskip_templates = ["product"]\n',
        encoding="utf-8",
    )

    assert run_init(target, "--agent", "claude") == 0
    assert not (target / ".claude" / "rules" / "project" / "product.md").exists()
    assert (target / ".claude" / "rules" / "project" / "tech.md").is_file()

    claude_md = target / "CLAUDE.md"
    claude_md.write_text("@AGENTS.md\n# Nota local\n", encoding="utf-8")
    assert run_init(target, "--agent", "claude", "--force") == 0
    assert claude_md.read_text(encoding="utf-8") == "@AGENTS.md\n# Nota local\n"


def test_init_claude_settings_merge_and_conflict_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path, "proj-claude-merge")
    settings_path = target / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True)
    initial_doc = {
        "permissions": {"allow": ["Read"]},
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": "echo third-party", "timeout": 5}],
                }
            ]
        },
    }
    settings_path.write_text(json.dumps(initial_doc, indent=2) + "\n", encoding="utf-8")

    assert run_init(target, "--vendored", "--agent", "claude") == 0
    out = capsys.readouterr().out
    assert "merge: .claude/settings.json" in out
    merged = json.loads(settings_path.read_text(encoding="utf-8"))
    assert merged["permissions"] == {"allow": ["Read"]}
    pre_cmds = [h["command"] for g in merged["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert "echo third-party" in pre_cmds
    assert 'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" hook pre --agent claude' in (
        pre_cmds
    )

    # Simulate conflict on kit handler without --force: zero mutations.
    for group in merged["hooks"]["PreToolUse"]:
        for handler in group["hooks"]:
            if ".harness/runtime/cli.py" in handler.get("command", ""):
                handler["timeout"] = 99
    settings_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    (target / ".harness" / "core.toml").unlink()
    before = snapshot(target)
    capsys.readouterr()

    assert run_init(target, "--vendored", "--agent", "claude") == 1
    conflict_out = capsys.readouterr().out
    assert "conflict: .claude/settings.json" in conflict_out
    assert "nothing was written" in conflict_out
    assert snapshot(target) == before

    # With --force, only the kit handler is reset; third-party entries remain intact.
    assert run_init(target, "--vendored", "--agent", "claude", "--force") == 0
    fixed = json.loads(settings_path.read_text(encoding="utf-8"))
    assert fixed["permissions"] == {"allow": ["Read"]}
    all_cmds = [h["command"] for g in fixed["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert "echo third-party" in all_cmds
    kit_pre = [
        h
        for g in fixed["hooks"]["PreToolUse"]
        for h in g["hooks"]
        if ".harness/runtime/cli.py" in h.get("command", "")
    ]
    assert len(kit_pre) == 1
    assert kit_pre[0]["timeout"] == 30


def test_init_omitted_agent_preserves_existing_claude_and_all_on_sync_config(
    tmp_path: Path,
) -> None:
    target_claude = make_target(tmp_path, "keep-claude")
    assert run_init(target_claude, "--agent", "claude", "--packs", "python") == 0
    cfg_path = target_claude / ".harness" / "config.toml"
    cfg_path.write_text(
        "# comentario-preservado\n" + cfg_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    assert run_init(target_claude, "--packs", "python,node", "--sync-config", "--force") == 0
    assert not (target_claude / ".agents").exists()
    assert (target_claude / ".claude" / "settings.json").is_file()
    text = cfg_path.read_text(encoding="utf-8")
    assert "# comentario-preservado" in text
    assert config.load(cfg_path, harness_root=SOURCE).providers == ("claude",)

    target_all = make_target(tmp_path, "keep-all")
    assert run_init(target_all, "--agent", "all") == 0
    assert run_init(target_all, "--profile", "2", "--sync-config", "--force") == 0
    cfg_all = config.load(target_all / ".harness" / "config.toml", harness_root=SOURCE)
    assert cfg_all.providers == ("antigravity", "claude", "codex")
    assert cfg_all.profile == 2

    # Detect from directory alone when config.toml has no [project].providers key.
    target_dir_only = make_target(tmp_path, "detect-dir-claude")
    (target_dir_only / ".claude").mkdir()
    assert run_init(target_dir_only) == 0
    assert not (target_dir_only / ".agents").exists()
    assert (target_dir_only / ".claude" / "settings.json").is_file()
    assert config.load(
        target_dir_only / ".harness" / "config.toml", harness_root=SOURCE
    ).providers == ("claude",)

    target_auto_both = make_target(tmp_path, "detect-auto-both")
    (target_auto_both / ".agents").mkdir()
    (target_auto_both / ".claude").mkdir()
    assert run_init(target_auto_both, "--agent", "auto") == 0
    assert (target_auto_both / ".agents" / "hooks.json").is_file()
    assert (target_auto_both / ".claude" / "settings.json").is_file()
    assert config.load(
        target_auto_both / ".harness" / "config.toml", harness_root=SOURCE
    ).providers == (
        "antigravity",
        "claude",
    )


def test_init_sync_config_updates_providers_preserving_comments(tmp_path: Path) -> None:
    target = make_target(tmp_path, "upgrade-to-all")
    assert run_init(target, "--agent", "antigravity") == 0
    cfg_path = target / ".harness" / "config.toml"
    cfg_path.write_text(
        "# header-comentario\n" + cfg_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    assert run_init(target, "--agent", "all", "--sync-config", "--force") == 0
    text = cfg_path.read_text(encoding="utf-8")
    assert "# header-comentario" in text
    assert config.load(cfg_path, harness_root=SOURCE).providers == (
        "antigravity",
        "claude",
        "codex",
    )
    assert (target / ".claude" / "settings.json").is_file()
    assert (target / "CLAUDE.md").read_text(encoding="utf-8") == "@AGENTS.md\n"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--agent", "cursor"], "unsupported --agent `cursor`"),
        (["--agent=cursor"], "unsupported --agent `cursor`"),
        (["--agent"], "--agent needs a value"),
        (["--catalog", "--agent", "claude"], "--catalog and --recommend cannot be combined"),
    ],
)
def test_init_rejects_invalid_agent_arguments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str], message: str
) -> None:
    target = make_target(tmp_path)

    assert run_init(target, *args) == 1
    assert message in capsys.readouterr().out
    assert files_under(target) == set()


def test_global_claude_config_is_never_a_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "home"
    target = home / ".claude" / "settings"
    target.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)

    assert run_init(target, "--agent", "claude") == 1
    assert "~/.claude/" in capsys.readouterr().out
    assert files_under(target) == set()

    custom_cfg = tmp_path / "custom_claude_cfg"
    custom_cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom_cfg))
    assert run_init(custom_cfg, "--agent", "claude") == 1
    assert "$CLAUDE_CONFIG_DIR" in capsys.readouterr().out
    assert files_under(custom_cfg) == set()


def test_init_claude_rejects_symlink_settings_or_claude_md(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = make_target(tmp_path, "proj-claude-sym")
    settings_path = target / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text("{}\n", encoding="utf-8")
    outside = tmp_path / "outside.json"
    outside.write_text("{}\n", encoding="utf-8")
    orig_is_symlink = Path.is_symlink
    orig_resolve = Path.resolve

    def fake_is_symlink(self: Path) -> bool:
        return self == settings_path or orig_is_symlink(self)

    def fake_resolve(self: Path, strict: bool = False) -> Path:
        return outside if self == settings_path else orig_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    monkeypatch.setattr(Path, "resolve", fake_resolve)

    with pytest.raises(init.InitError, match=r"(?i)symlink|outside"):
        init.plan(SOURCE, init.Options(target=target, agent="claude", agent_explicit=True))
    assert files_under(target) == {".claude/settings.json"}


def test_init_next_steps_matches_projected_providers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target_cl = make_target(tmp_path, "next-claude")
    assert run_init(target_cl, "--agent", "claude") == 0
    out_cl = capsys.readouterr().out
    assert ".claude/rules/project/{product,tech,structure}.md" in out_cl
    assert ".agents/rules/{product,tech,structure}.md" not in out_cl

    target_all = make_target(tmp_path, "next-all")
    assert run_init(target_all, "--agent", "all") == 0
    out_all = capsys.readouterr().out
    assert ".agents/rules/{product,tech,structure}.md" in out_all
    assert ".claude/rules/project/{product,tech,structure}.md" in out_all


@pytest.mark.parametrize("agent", ["claude", "all"])
def test_init_all_packs_and_skills_claude_and_all_no_legacy_refs_and_idempotent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], agent: str
) -> None:
    all_packs = sorted(config.SUPPORTED_PACKS)
    assert len(all_packs) == 13
    cat = config.load_catalog(SOURCE)
    non_meta_skills = sorted(name for name, spec in cat.skills.items() if spec.regime != "meta")
    assert len(non_meta_skills) >= 40

    providers = ("claude",) if agent == "claude" else ("antigravity", "claude")
    target = make_target(tmp_path, f"all-packs-skills-{agent}")
    args = (
        "--agent",
        agent,
        "--profile",
        "3",
        "--packs",
        ",".join([*all_packs, "research-guard", "release-craft"]),
        "--skills",
        ",".join(non_meta_skills),
    )
    assert run_init(target, *args) == 0

    installed_mds: dict[str, str] = {}
    for root_dir in (".claude", ".agents") if agent == "all" else (".claude",):
        for path in sorted((target / root_dir).rglob("*.md")):
            if path.is_file():
                installed_mds[path.relative_to(target).as_posix()] = path.read_text(
                    encoding="utf-8"
                )
    setup_mds = {
        rel: raw.decode("utf-8")
        for rel, raw in init.extra_skill_files(SOURCE, ("harness-setup",), providers=providers)
        if rel.endswith(".md")
    }
    assert ".claude/skills/harness-setup/SKILL.md" in setup_mds

    all_mds = {**installed_mds, **setup_mds}
    violations = [
        v
        for rel, text in sorted(all_mds.items())
        for v in _find_legacy_consumer_md_violations(rel, text, allow_claude=True)
    ]

    # Literal project/core rule files are rewritten to rules/{project,core}/ by dialect.py;
    # brace/placeholder forms (`{product,tech,structure}.md`, `<camada>.md`) remain a known
    # gap in _adapt_claude_paths and are not asserted here.
    flat_project_literal_re = re.compile(
        r"(?<![.\w/:])\.claude/rules/(?:product|tech|structure|anti-patterns)\.md\b"
    )
    flat_core_re = re.compile(
        r"(?<![.\w/:])\.claude/rules/(?:security|ai-security|behavior|testing)\.md\b"
    )
    for rel, text in sorted(all_mds.items()):
        if not rel.startswith(".claude/"):
            continue
        is_adocao = rel.endswith("/harness-setup/resources/adocao.md")
        for idx, line in enumerate(text.splitlines(), start=1):
            lowered = line.lower()
            if flat_project_literal_re.search(line) is not None and not (
                is_adocao and (line.startswith("| M-06 |") or "antigo" in lowered)
            ):
                violations.append(f"{rel}:{idx}: unmapped flat project rule in {line.strip()}")
            if flat_core_re.search(line) is not None:
                violations.append(f"{rel}:{idx}: unmapped flat core rule in {line.strip()}")

    assert violations == []
    # Installing all 51 non-meta skills simultaneously legitimately exceeds the 6500 B
    # consumer frontmatter budget (CTX-01); every other structural check must stay clean.
    structure_errors = check_structure.check_all(target)
    budget_errors = [err for err in structure_errors if err.startswith("context budget:")]
    non_budget_errors = [err for err in structure_errors if not err.startswith("context budget:")]
    assert non_budget_errors == []
    assert budget_errors
    assert check_tamper.verify(target) == []

    capsys.readouterr()
    assert run_init(target, *args) == 0
    second_out = capsys.readouterr().out
    summary = next(line for line in second_out.splitlines() if line.startswith("Summary:"))
    for zero_bucket in (
        "0 create",
        "0 overwrite",
        "0 conflict",
        "0 merge",
        "0 migrate",
        "0 remove",
    ):
        assert zero_bucket in summary, second_out


# --- Fatia 5: Thin-Repo padrão, --vendored e fonte canônica .harness/project/ (P1.2 + ARCH-01) ---


def test_init_default_thin_repo_skips_runtime_and_writes_kuara_hooks(tmp_path: Path) -> None:
    target = make_target(tmp_path, "thin-ag")

    assert run_init(target, "--packs", "research-guard") == 0

    assert not (target / ".harness" / "runtime").exists()
    assert not (target / ".harness" / "core.toml").exists()
    assert (target / ".harness" / "config.toml").is_file()
    assert (target / ".harness" / "baseline.json").is_file()
    assert (target / ".harness" / "catalog.toml").is_file()
    assert (
        target / ".harness" / "policies" / "research" / "scripts" / "research_guard.py"
    ).is_file()
    assert not (target / ".harness" / "packs" / "python").exists()
    for stem in ("anti-patterns", "product", "structure", "tech"):
        assert (target / ".harness" / "project" / f"{stem}.md").is_file()

    hooks_raw = (target / ".agents" / "hooks.json").read_text(encoding="utf-8")
    ag_hooks = json.loads(hooks_raw)
    assert (
        ag_hooks["harness-guards"]["PreToolUse"][0]["hooks"][0]["command"]
        == "kuara hook pre --agent antigravity"
    )
    assert (
        ag_hooks["harness-post"]["PostToolUse"][0]["hooks"][0]["command"]
        == "kuara hook post --agent antigravity"
    )
    assert (
        ag_hooks["harness-session-start"]["SessionStart"][0]["command"]
        == "kuara hook session-start --agent antigravity"
    )
    assert ag_hooks["harness-stop"]["Stop"][0]["command"] == "kuara hook stop --agent antigravity"
    assert (
        ag_hooks["policy-research"]["PreToolUse"][0]["hooks"][0]["command"]
        == "python ../.harness/policies/research/scripts/research_guard.py"
    )
    assert check_structure.check_all(target) == []
    assert check_tamper.verify(target) == []

    target_cl = make_target(tmp_path, "thin-cl")
    assert run_init(target_cl, "--agent", "claude", "--packs", "research-guard") == 0
    assert not (target_cl / ".harness" / "runtime").exists()
    assert not (target_cl / ".harness" / "core.toml").exists()
    settings = json.loads((target_cl / ".claude" / "settings.json").read_text(encoding="utf-8"))
    for event_name, cli_event in (
        ("PreToolUse", "pre"),
        ("PostToolUse", "post"),
        ("SessionStart", "session-start"),
        ("Stop", "stop"),
    ):
        cmds = [h["command"] for g in settings["hooks"][event_name] for h in g["hooks"]]
        assert f"kuara hook {cli_event} --agent claude" in cmds
    assert check_structure.check_all(target_cl) == []
    assert check_tamper.verify(target_cl) == []


def test_init_vendored_copies_runtime_and_wires_runtime_cli_hooks(tmp_path: Path) -> None:
    target = make_target(tmp_path, "vendored-all")

    assert run_init(target, "--vendored", "--agent", "all", "--packs", "research-guard") == 0

    for name in KIT_SCRIPTS:
        assert (target / ".harness" / "runtime" / name).read_bytes() == (
            SOURCE / "scripts" / "harness" / name
        ).read_bytes()
    assert (target / ".harness" / "core.toml").is_file()
    assert (
        target / ".harness" / "policies" / "research" / "scripts" / "research_guard.py"
    ).is_file()

    ag_hooks = json.loads((target / ".agents" / "hooks.json").read_text(encoding="utf-8"))
    assert (
        ag_hooks["harness-guards"]["PreToolUse"][0]["hooks"][0]["command"]
        == "python ../.harness/runtime/cli.py hook pre --agent antigravity"
    )
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    pre_cmds = [h["command"] for g in settings["hooks"]["PreToolUse"] for h in g["hooks"]]
    assert (
        'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" hook pre --agent claude' in pre_cmds
    )
    assert check_structure.check_all(target) == []
    assert check_tamper.verify(target) == []


def test_init_creates_canonical_project_rules_and_never_overwrites_on_force(
    tmp_path: Path,
) -> None:
    target = make_target(tmp_path, "canonical-rules")

    assert run_init(target) == 0

    for stem in ("anti-patterns", "product", "structure", "tech"):
        canon_path = target / ".harness" / "project" / f"{stem}.md"
        mirror_path = target / ".agents" / "rules" / f"{stem}.md"
        assert canon_path.is_file()
        assert mirror_path.is_file()
        canon_text = canon_path.read_text(encoding="utf-8")
        assert not canon_text.lstrip().startswith("---")
        assert check_structure.parse_front_matter(canon_text) is None
        assert "scripts/harness/" not in canon_text
        mirror_text = mirror_path.read_text(encoding="utf-8")
        assert check_structure.parse_front_matter(mirror_text) is not None
        assert check_structure.body_of(mirror_text).strip() == canon_text.strip()

    custom_canon = "# Produto Customizado\n\nEscopo definido pelo time.\n"
    custom_mirror = "---\ntrigger: always_on\ndescription: Custom\n---\n\n" + custom_canon
    (target / ".harness" / "project" / "product.md").write_text(custom_canon, encoding="utf-8")
    (target / ".agents" / "rules" / "product.md").write_text(custom_mirror, encoding="utf-8")

    assert run_init(target, "--force") == 0
    assert (target / ".harness" / "project" / "product.md").read_text(
        encoding="utf-8"
    ) == custom_canon
    assert (target / ".agents" / "rules" / "product.md").read_text(
        encoding="utf-8"
    ) == custom_mirror

    # If canonical exists first (e.g. Claude init + user edit) and Antigravity is added later,
    # the new Antigravity mirror is initialized from canonical .harness/project/*.md.
    target_late = make_target(tmp_path, "canonical-late-ag")
    assert run_init(target_late, "--agent", "claude") == 0
    edited = "# Produto Editado Antes do AG\n\nTexto canonico.\n"
    (target_late / ".harness" / "project" / "product.md").write_text(edited, encoding="utf-8")

    assert run_init(target_late, "--agent", "all", "--sync-config", "--force") == 0
    late_mirror = (target_late / ".agents" / "rules" / "product.md").read_text(encoding="utf-8")
    assert check_structure.body_of(late_mirror).strip() == edited.strip()
    assert check_structure.check_project_rules_parity(target_late) == []
    assert check_structure.check_all(target_late) == []


def test_init_claude_project_rules_use_at_imports_and_pass_structure(tmp_path: Path) -> None:
    target = make_target(tmp_path, "claude-at-imports")

    assert run_init(target, "--agent", "claude") == 0

    for stem in ("product", "tech", "structure"):
        ptr_path = target / ".claude" / "rules" / "project" / f"{stem}.md"
        assert ptr_path.read_text(encoding="utf-8") == f"@../../../.harness/project/{stem}.md\n"
    anti_path = target / ".claude" / "rules" / "project" / "anti-patterns.md"
    assert anti_path.read_text(encoding="utf-8") == (
        '---\npaths:\n  - ".claude/rules/project/anti-patterns.md"\n---\n\n'
        "@../../../.harness/project/anti-patterns.md\n"
    )
    assert check_structure.check_claude_rules(target) == []
    assert check_structure.check_references(target) == []
    assert check_structure.check_all(target) == []

    # Never overwritten on --force
    custom_ptr = "@../../../.harness/project/product.md\n# Nota local\n"
    (target / ".claude" / "rules" / "project" / "product.md").write_text(
        custom_ptr, encoding="utf-8"
    )
    assert run_init(target, "--agent", "claude", "--force") == 0
    assert (target / ".claude" / "rules" / "project" / "product.md").read_text(
        encoding="utf-8"
    ) == custom_ptr


def test_init_skip_templates_and_legacy_layout_backward_compat(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path, "skip-all")
    (target / ".harness").mkdir()
    (target / ".harness" / "config.toml").write_text(
        '[project]\nname = "skip-all"\nproviders = ["antigravity", "claude"]\n\n'
        '[init]\nskip_templates = ["product", "tech"]\n',
        encoding="utf-8",
    )

    assert run_init(target, "--agent", "all") == 0
    out = capsys.readouterr().out
    for skipped_stem in ("product", "tech"):
        assert not (target / ".harness" / "project" / f"{skipped_stem}.md").exists()
        assert not (target / ".agents" / "rules" / f"{skipped_stem}.md").exists()
        assert not (target / ".claude" / "rules" / "project" / f"{skipped_stem}.md").exists()
        assert f"skipped: .harness/project/{skipped_stem}.md" in out
    assert (target / ".harness" / "project" / "structure.md").is_file()
    assert (target / ".harness" / "project" / "anti-patterns.md").is_file()
    assert check_structure.check_rules(target) == []
    assert check_structure.check_claude_rules(target) == []
    assert check_structure.check_project_rules_parity(target) == []
    assert check_structure.check_hooks(target) == []

    # Legacy isolated layout without .harness/project/ remains valid and preserves project rules.
    legacy = make_target(tmp_path, "legacy-no-project-dir")
    (legacy / ".agents" / "rules").mkdir(parents=True)
    custom_legacy_product = "---\ntrigger: always_on\n---\n\n# Produto Legado\n"
    (legacy / ".agents" / "rules" / "product.md").write_text(
        custom_legacy_product, encoding="utf-8"
    )
    assert check_structure.check_project_rules_parity(legacy) == []
    assert run_init(legacy) == 0
    assert (legacy / ".agents" / "rules" / "product.md").read_text(
        encoding="utf-8"
    ) == custom_legacy_product


def test_codex_projection_and_managed_config_are_idempotent(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    settings = target / ".codex/config.toml"
    settings.parent.mkdir()
    manual = (
        b'# keep this comment\nmodel = "gpt-local"\n'
        b"[features]\nomit_skill_descriptions = false\ncustom_feature = true\n"
        b"[shell_environment_policy]\nignore_default_excludes = false\n"
        b'[mcp_servers.reader]\nurl = "https://example.org/mcp"\n'
    )
    settings.write_bytes(manual)
    manual_agents = "# Team guidance\n"
    (target / "AGENTS.md").write_text(manual_agents)
    opts = init.parse_args(
        ["--target", str(target), "--agent", "all", "--packs", "python"], tmp_path
    )

    plan = init.plan(SOURCE, opts)
    paths = [action.path for action in plan]
    assert paths.count("AGENTS.md") == 1
    assert paths.count(".agents/skills/spec-driven/SKILL.md") == 1
    assert settings.read_bytes() == manual
    init.apply(target, plan)

    hooks = json.loads((target / ".codex/hooks.json").read_bytes())
    assert set(hooks["hooks"]) == {
        "PreToolUse",
        "PostToolUse",
        "Stop",
        "SessionStart",
        "PreCompact",
    }
    assert hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"] == "kuara hook pre --agent codex"
    assert (target / ".codex/instructions/core/security.md").is_file()
    assert (target / ".codex/instructions/packs/python.md").is_file()
    definition = tomllib.loads((target / ".codex/agents/researcher.toml").read_text())
    assert definition["model"] == "gpt-6-luna"
    assert definition["features"]["shell_tool"] is False
    after = settings.read_bytes()
    assert after.endswith(manual)
    before_data = tomllib.loads(manual.decode())
    after_data = tomllib.loads(after.decode())
    assert all(after_data[key] == value for key, value in before_data.items())
    assert after_data["project_doc_max_bytes"] == 65_536
    assert (target / "AGENTS.md").read_text() == manual_agents
    assert init.plan(SOURCE, opts)
    assert run_init(target, "--agent", "all", "--packs", "python") == 0
    assert settings.read_bytes() == after
    assert check_tamper.verify(target) == []
    rules = target / ".codex/rules/kuara.rules"
    rules.write_bytes(rules.read_bytes() + b"# changed\n")
    assert any(".codex/rules/kuara.rules" in error for error in check_tamper.verify(target))


@pytest.mark.parametrize(
    ("manual", "error"),
    [
        ("[features]\nother = true\n", "features.omit_skill_descriptions"),
        ("[features]\nomit_skill_descriptions = true\n", "features.omit_skill_descriptions"),
        (
            "[shell_environment_policy]\nignore_default_excludes = true\n",
            "shell_environment_policy.ignore_default_excludes",
        ),
        ("# >>> kuara managed start >>>\nmodel = 42\n", "managed block"),
        (
            'text = """\n# >>> kuara managed start >>>\nproject_doc_max_bytes = 42\n'
            '# <<< kuara managed end <<<\n"""\n',
            "managed block",
        ),
    ],
)
def test_codex_rejects_invalid_managed_config_before_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], manual: str, error: str
) -> None:
    target = make_target(tmp_path)
    settings = target / ".codex/config.toml"
    settings.parent.mkdir()
    settings.write_text(manual)

    assert run_init(target, "--agent", "codex") == 1

    assert error in capsys.readouterr().out
    assert settings.read_text() == manual
    assert not (target / ".harness").exists()
    assert not (target / "AGENTS.md").exists()


def test_codex_only_projects_shared_skills_without_antigravity(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--agent", "codex", "--skills", "verify-app") == 0
    settings = tomllib.loads((target / ".codex/config.toml").read_text())
    assert settings["features"]["hooks"]
    assert settings["features"]["omit_skill_descriptions"] is False
    assert settings["shell_environment_policy"]["ignore_default_excludes"] is False
    assert (target / ".agents/skills/verify-app/SKILL.md").is_file()
    assert not (target / ".agents/hooks.json").exists()
    assert config.load(target / ".harness/config.toml").providers == ("codex",)
    assert run_init(target, "--agent", "auto") == 0


def test_codex_runtime_refuses_global_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    user_config = tmp_path / ".codex"
    user_config.mkdir()
    alias = tmp_path / "config-link"
    alias.symlink_to(user_config, target_is_directory=True)
    monkeypatch.setenv("CODEX_HOME", "~/config-link")
    with pytest.raises(init.InitError, match="global OpenAI Codex"):
        init.check_target(SOURCE, user_config)


def test_codex_project_structure_rejects_hook_and_agent_drift(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--agent", "codex") == 0
    assert check_structure.check_all(target) == []
    file = target / ".codex" / "hooks.json"
    doc = json.loads(file.read_bytes())
    handler = doc["hooks"]["PreToolUse"][0]["hooks"][0]
    handler["onFailure"] = "block"
    doc["hooks"]["PreToolUse"][0]["matcher"] = "Bash"
    del doc["hooks"]["Stop"]
    file.write_text(json.dumps(doc))
    profile = target / ".codex" / "agents" / "researcher.toml"
    profile.write_text(profile.read_text().replace("shell_tool = false", "shell_tool = true"))

    errors = check_structure.check_all(target)
    assert any("onFailure" in error for error in errors)
    assert any("matcher" in error for error in errors)
    assert any("Stop" in error for error in errors)
    assert any("researcher.toml" in error and "shell_tool" in error for error in errors)


def test_codex_guidance_counts_each_selected_ancestor_in_bytes(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--agent", "codex") == 0
    nested = target / "src"
    nested.mkdir()
    (target / "AGENTS.md").write_text("é" * 10_000, encoding="utf-8")
    (nested / "AGENTS.md").write_text("é" * 12_000, encoding="utf-8")
    override = nested / "AGENTS.override.md"
    override.write_text("é" * 6384, encoding="utf-8")
    assert check_structure.check_codex_guidance(target) == []

    with override.open("a", encoding="utf-8") as stream:
        stream.write("x")
    assert any(
        "32768" in error and "src/AGENTS.override.md" in error
        for error in check_structure.check_codex_guidance(target)
    )


@pytest.mark.parametrize("in_monorepo", (False, True))
def test_codex_vendored_hook_uses_local_runtime_from_subfolder(
    tmp_path: Path,
    in_monorepo: bool,
) -> None:
    import shlex

    if in_monorepo:
        (tmp_path / ".git").mkdir()
        target = tmp_path / "components" / "backend"
        target.mkdir(parents=True)
    else:
        target = make_target(tmp_path)
    assert run_init(target, "--agent", "codex", "--vendored") == 0
    nested = target / "src" / "pkg"
    nested.mkdir(parents=True)
    handler = json.loads((target / ".codex/hooks.json").read_bytes())["hooks"]["PreToolUse"][0][
        "hooks"
    ][0]
    argv = shlex.split(handler["command"])
    assert argv[0] == "python"
    completed = subprocess.run(
        [sys.executable, *argv[1:]],
        cwd=nested,
        capture_output=True,
        text=True,
        input=json.dumps(
            {
                "tool_name": "apply_patch",
                "cwd": str(nested),
                "tool_input": {
                    "command": (
                        f"*** Begin Patch\n*** Add File: {target / '.codex/a.toml'}\n"
                        "+x = 1\n*** End Patch"
                    )
                },
            }
        ),
        check=False,
        timeout=20,
    )
    assert completed.returncode == 2
    assert "privileged_config" in completed.stderr
    assert check_structure.check_all(target) == []
    assert check_tamper.verify(target) == []


def test_codex_projection_prunes_only_owned_orphans_after_all_providers(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    assert (
        run_init(target, "--agent", "all", "--sync-config", "--skills", "verify-app,issue-craft")
        == 0
    )
    kept = target / ".claude/skills/issue-craft/SKILL.md"
    kept.write_bytes(kept.read_bytes() + b"\nPersonal update.\n")
    kept_assets = set(kept.parent.rglob("*.md"))
    assert kept_assets - {kept}
    extended = target / ".agents/skills/issue-craft"
    added = extended / "references/user-context.md"
    added.parent.mkdir(exist_ok=True)
    added.write_text("Manual reference", encoding="utf-8")
    manual = target / ".agents/skills/handwritten/SKILL.md"
    manual.parent.mkdir()
    manual.write_text("manual content", encoding="utf-8")
    assert (
        run_init(
            target, "--agent", "all", "--sync-config", "--exclude-skills", "verify-app,issue-craft"
        )
        == 0
    )
    for directory in (".agents/skills", ".claude/skills"):
        assert not (target / directory / "verify-app").exists()
    assert b"Personal update" in kept.read_bytes()
    assert all(path.is_file() for path in kept_assets)
    assert (extended / "SKILL.md").is_file()
    assert added.is_file()
    assert manual.read_text(encoding="utf-8") == "manual content"


def test_codex_init_rejects_disabled_native_hook_alias(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = make_target(tmp_path)
    cfg = target / ".codex/config.toml"
    cfg.parent.mkdir()
    old = b"[features]\ncodex_hooks = false\nomit_skill_descriptions = false\n"
    cfg.write_bytes(old)
    assert run_init(target, "--agent", "codex") == 1
    assert "features.codex_hooks" in capsys.readouterr().out
    assert cfg.read_bytes() == old


def test_codex_orphan_plan_rejects_untrusted_ownership_claim(tmp_path: Path) -> None:
    target = make_target(tmp_path)
    assert run_init(target, "--agent", "all", "--sync-config") == 0
    manual = target / ".agents/skills/manual/SKILL.md"
    manual.parent.mkdir()
    manual.write_text("# Manual skill")
    inventory = target / ".harness/projection.json"
    current = json.loads(inventory.read_bytes())
    path = manual.relative_to(target).as_posix()
    current[path] = check_tamper.digest_bytes(manual.read_bytes())
    inventory.write_text(json.dumps(current))
    options = init.parse_args(["--target", str(target), "--agent", "all", "--sync-config"], target)
    assert path not in {
        action.path for action in init.plan(SOURCE, options) if action.status == "remove"
    }
