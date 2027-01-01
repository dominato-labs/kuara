"""Tests for the Antigravity structure gate (scripts/harness/check_structure.py)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import cast

import check_structure as cs
import config
import pytest
from config_fixtures import write_pack
from test_check_hooks import write_hook_configs

SECTIONS = "\n\n".join(cs.REQUIRED_SECTIONS)
SKILL = (
    "---\nname: {name}\ndescription: {description}\n---\n\n# Skill\n\n"
    "## Quando NÃO usar\n\n- Fora deste escopo.\n"
)
LONG_DESCRIPTION = (
    "Faz uma coisa. Use quando o usuario pedir essa coisa. Nao use para outros dominios."
)
AGENT = """---
name: {name}
description: {description}
subagent: true
mainAgent: false
tools: {tools}
---

# {name}

Ao concluir, envie o relatorio ao coordenador via `send_message` com VEREDITO PASS ou FAIL
e severidades [blocker | major | minor].
"""
AGENT_TOOLS = {
    "researcher": "[read_file]",
    "planner": "[read_file, search_web]",
    "implementer": "[read_file, edit_file, write_file, run_command, manage_task]",
    "code-reviewer": "[read_file, run_command, manage_task]",
    "security-auditor": "[read_file, run_command, manage_task]",
}
PLUGIN_SKILL = (
    "---\nname: spec-driven\ndescription: {description}\n---\n\n# Spec\n\n"
    "Valide com `../../scripts/validate_spec.py specs/x` e veja "
    "[o scanner](../../scripts/check_secrets.py#uso).\n\n"
    "## Quando NÃO usar\n\n- Fora deste escopo.\n"
)


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def agent(name: str, tools: str | None = None, description: str = LONG_DESCRIPTION) -> str:
    return AGENT.format(name=name, description=description, tools=tools or AGENT_TOOLS[name])


def make_plugin(root: Path) -> Path:
    manifest = {
        "name": "kuara",
        "displayName": "Kûara",
        "version": "0.1.0",
        "description": "Regras, skills e subagentes do harness.",
    }
    write(root, "plugin/plugin.json", json.dumps(manifest))
    write(root, "plugin/rules/global-contract.md", "# AGENTS.md\n\nMapa operacional universal.\n")
    write(root, "plugin/rules/security.md", "---\ntrigger: always_on\n---\n\n# Seguranca\n")
    write(
        root,
        "plugin/rules/testing.md",
        '---\ntrigger: glob\nglobs: "tests/**, **/test_*.*"\n---\n\n# Testes\n',
    )
    write(
        root,
        "plugin/skills/spec-driven/SKILL.md",
        PLUGIN_SKILL.format(description=LONG_DESCRIPTION),
    )
    write(root, "plugin/skills/spec-driven/resources/tasks.md", "# Tarefas\n")
    for name in cs.SHARED_SCRIPTS:
        write(root, f"scripts/harness/{name}", f"# canonical {name}\n")
    for name in AGENT_TOOLS:
        write(root, f"plugin/agents/{name}.md", agent(name))
    return root


def make_repo(root: Path) -> Path:
    write(root, "AGENTS.md", f"# AGENTS.md\n\n{SECTIONS}\n")
    write(root, cs.AGENTS_TEMPLATE, f"# AGENTS.md\n\n{SECTIONS}\n")
    write(
        root,
        ".agents/skills/demo/SKILL.md",
        SKILL.format(name="demo", description=LONG_DESCRIPTION),
    )
    write(root, ".agents/rules/security.md", "---\ntrigger: always_on\n---\n\n# Security\n")
    write(root, "docs/guide.md", "Veja `.agents/rules/security.md` e `specs/<feature>/`.\n")
    write_pack(root, "python")
    write_hook_configs(root)
    make_plugin(root)
    _write_native_manifests(root, version="0.1.0")
    for slug in sorted(cs.CORE_SKILL_NAMES - {"spec-driven"}):
        write(
            root,
            f"plugin/skills/{slug}/SKILL.md",
            SKILL.format(name=slug, description=LONG_DESCRIPTION),
        )
    catalog_body = "\n".join(
        f'[skills.{slug}]\nregime = "core"\n' for slug in sorted(cs.CORE_SKILL_NAMES)
    )
    write(root, "harness/catalog.toml", catalog_body)
    return root


def test_minimal_repo_is_valid(tmp_path: Path) -> None:
    assert cs.check_all(make_repo(tmp_path)) == []


def test_optional_directories_may_be_absent(tmp_path: Path) -> None:
    write(tmp_path, "AGENTS.md", SECTIONS)
    write_hook_configs(tmp_path)

    assert cs.check_all(tmp_path) == []


def test_parse_front_matter_strips_quotes_and_requires_first_line() -> None:
    meta = cs.parse_front_matter('---\na: "x, y"\nb: z\n  c: nested\n---\nbody')

    assert meta == {"a": "x, y", "b": "z"}
    assert cs.parse_front_matter("\n---\na: b\n---\n") is None
    assert cs.parse_front_matter("---\na: b\n") is None


def test_body_of_drops_the_front_matter() -> None:
    assert cs.body_of("---\na: b\n---\nline one\nline two") == "line one\nline two"
    assert cs.body_of("no front matter") == "no front matter"


def test_agents_md_missing_is_reported(tmp_path: Path) -> None:
    assert cs.check_agents_md(tmp_path) == ["AGENTS.md: file is missing"]


def test_agents_md_too_long_is_reported(tmp_path: Path) -> None:
    text = SECTIONS + "\n" * cs.AGENTS_MAX_LINES
    write(tmp_path, "AGENTS.md", text)

    errors = cs.check_agents_md(tmp_path)

    assert len(errors) == 1
    assert errors[0].startswith(f"AGENTS.md: {len(text.splitlines())} lines; the limit is 200.")


def test_agents_md_at_the_limit_is_valid(tmp_path: Path) -> None:
    filler = cs.AGENTS_MAX_LINES - len(SECTIONS.splitlines())
    write(tmp_path, "AGENTS.md", SECTIONS + "\nlinha" * filler)

    assert len((tmp_path / "AGENTS.md").read_text(encoding="utf-8").splitlines()) == 200
    assert cs.check_agents_md(tmp_path) == []


def test_agents_md_missing_section_is_reported(tmp_path: Path) -> None:
    write(tmp_path, "AGENTS.md", SECTIONS.replace("## Fluxo de Trabalho", "## Fluxo"))

    assert cs.check_agents_md(tmp_path) == ["AGENTS.md: missing section `## Fluxo de Trabalho`"]


def test_agents_md_accepts_unaccented_sections(tmp_path: Path) -> None:
    write(tmp_path, "AGENTS.md", cs.fold_accents(SECTIONS))

    assert "Topologia do Repositorio" in cs.fold_accents(SECTIONS)
    assert cs.check_agents_md(tmp_path) == []


def test_agents_template_obeys_the_same_contract(tmp_path: Path) -> None:
    write(tmp_path, cs.AGENTS_TEMPLATE, SECTIONS.replace("## Stack", "## Pilha"))

    assert cs.check_agents_template(tmp_path) == [
        "harness/templates/AGENTS.md: missing section `## Stack`"
    ]
    assert cs.check_agents_template(tmp_path / "empty") == []


def test_agents_md_does_not_resolve_imports(tmp_path: Path) -> None:
    write(tmp_path, "AGENTS.md", "@x.md\n")
    write(tmp_path, "x.md", f"# Contrato\n\n{SECTIONS}\n")

    assert cs.check_agents_md(tmp_path) == [
        f"AGENTS.md: missing section `{section}`" for section in cs.REQUIRED_SECTIONS
    ]


@pytest.mark.parametrize(
    ("folder", "text", "message"),
    [
        ("demo", "# no front matter\n", "must start with a `---` front-matter block"),
        ("demo", SKILL.format(name="other", description=LONG_DESCRIPTION), "must equal the folder"),
        ("Bad_Name", SKILL.format(name="Bad_Name", description=LONG_DESCRIPTION), "lowercase"),
        ("a" * 65, SKILL.format(name="a" * 65, description=LONG_DESCRIPTION), "max 64"),
        ("demo", SKILL.format(name="demo", description="short"), "description must be 30-1024"),
    ],
)
def test_invalid_skill_is_reported(tmp_path: Path, folder: str, text: str, message: str) -> None:
    write(tmp_path, f".agents/skills/{folder}/SKILL.md", text)

    assert any(message in e for e in cs.check_skills(tmp_path))


@pytest.mark.parametrize(
    ("length", "valid"), [(29, False), (30, True), (1024, True), (1025, False)]
)
def test_skill_description_bounds(tmp_path: Path, length: int, valid: bool) -> None:
    prefix = "Nao use fora. "
    description = prefix + "d" * (length - len(prefix))
    write(
        tmp_path,
        ".agents/skills/demo/SKILL.md",
        SKILL.format(name="demo", description=description),
    )

    assert (cs.check_skills(tmp_path) == []) is valid


@pytest.mark.parametrize(
    ("value", "valid"),
    [
        ("Revisa uma spec: sensores primeiro", False),
        ("* comeca com indicador", False),
        ("valor # comentario", False),
        ("termina com dois pontos:", False),
        ('"Revisa uma spec: sensores primeiro"', True),
        ("Texto simples - com hifens, virgulas (e parenteses).", True),
    ],
)
def test_front_matter_values_must_be_valid_yaml_scalars(value: str, valid: bool) -> None:
    problems = cs.yaml_problems(f"---\nname: demo\ndescription: {value}\n---\n")

    assert (problems == []) is valid


def test_skill_with_invalid_yaml_is_reported(tmp_path: Path) -> None:
    text = SKILL.format(name="demo", description=LONG_DESCRIPTION + " Nota: dois pontos.")
    write(tmp_path, ".agents/skills/demo/SKILL.md", text)

    assert any("invalid YAML: `description` must be quoted" in e for e in cs.check_skills(tmp_path))


def test_skill_folder_without_skill_md_is_reported(tmp_path: Path) -> None:
    (tmp_path / ".agents" / "skills" / "empty").mkdir(parents=True)

    assert cs.check_skills(tmp_path) == [".agents/skills/empty: SKILL.md is missing"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("# none\n", "must start with a `---` front-matter block"),
        ("---\ntrigger: sometimes\n---\n", "trigger must be one of"),
        ("---\ntrigger: model_decision\n---\n", "needs a `description`"),
        ("---\ntrigger: glob\ndescription: d\n---\n", "needs `globs`"),
        ("---\ntrigger: always_on\ndescription: Regra: sem aspas\n---\n", "invalid YAML"),
    ],
)
def test_invalid_rule_is_reported(tmp_path: Path, text: str, message: str) -> None:
    write(tmp_path, ".agents/rules/r.md", text)

    assert any(message in e for e in cs.check_rules(tmp_path))


@pytest.mark.parametrize(("extra", "valid"), [(-1, True), (0, False), (1, False)])
def test_rule_must_stay_below_the_byte_limit(tmp_path: Path, extra: int, valid: bool) -> None:
    header = "---\ntrigger: always_on\n---\n"
    body = "x" * (cs.RULE_MAX_BYTES + extra - len(header))
    write(tmp_path, ".agents/rules/big.md", header + body)

    errors = cs.check_rules(tmp_path)

    assert (errors == []) is valid
    if not valid:
        assert errors == [
            f".agents/rules/big.md: {cs.RULE_MAX_BYTES + extra} bytes; a rule must stay below "
            "24000 bytes"
        ]


def test_missing_referenced_path_is_reported(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write(root, "scripts/harness/real.py", "")
    write(
        root,
        ".agents/rules/security.md",
        "---\ntrigger: always_on\n---\nVeja `scripts/harness/real.py`, `scripts/harness/ghost.py`,"
        " `tests/x.py::test_a`, `specs/<feature>/` e `plugin/skills/*/SKILL.md`.\n",
    )

    assert cs.check_references(root) == [
        ".agents/rules/security.md: references missing paths: scripts/harness/ghost.py, tests/x.py"
    ]


def test_references_in_docs_and_readme_are_checked(tmp_path: Path) -> None:
    write(tmp_path, "README.md", "Veja `docs/ghost.md`.\n")
    write(tmp_path, "docs/guide.md", "Veja `harness/packs/`.\n")

    assert cs.check_references(tmp_path) == [
        "README.md: references missing paths: docs/ghost.md",
        "docs/guide.md: references missing paths: harness/packs/",
    ]


def test_markdown_links_and_context_contracts_references_are_checked(tmp_path: Path) -> None:
    write(
        tmp_path,
        "AGENTS.md",
        "Veja [catalogo](docs/context/ghost.md), [docs](https://example.com) "
        "e `contracts/missing.yaml`.\n",
    )
    write(
        tmp_path,
        "docs/context/overview.md",
        "Esquema em `schemas/missing.json` e [guia](missing.md).\n",
    )

    assert cs.check_references(tmp_path) == [
        "AGENTS.md: references missing paths: contracts/missing.yaml, docs/context/ghost.md",
        "docs/context/overview.md: references missing paths: missing.md, schemas/missing.json",
    ]

    write(tmp_path, "docs/context/catalog.md", "# Catalog\n")
    write(tmp_path, "contracts/orders.yaml", "version: 1\n")
    write(
        tmp_path,
        "AGENTS.md",
        "Veja [catalogo](docs/context/catalog.md), [docs](https://example.com), "
        "[modelo](docs/context/<arquivo>.md) e `contracts/orders.yaml`.\n",
    )
    (tmp_path / "docs" / "context" / "overview.md").unlink()

    assert cs.check_references(tmp_path) == []


def test_invalid_pack_is_reported(tmp_path: Path) -> None:
    write_pack(tmp_path, "python")
    write_pack(
        tmp_path,
        "node",
        '[[gates]]\nname = "x"\ncommand = ["x"]\nhint = "h"\ngroup = "core"\n',
    )
    write(tmp_path, "harness/packs/web-ui/rules/ui.md", "# sem manifesto\n")

    errors = cs.check_packs(tmp_path)

    assert len(errors) == 1
    assert errors[0].startswith("harness/packs/node/pack.toml: ")
    assert 'must use group = "stack"' in errors[0]


def test_unsupported_pack_folder_is_reported(tmp_path: Path) -> None:
    write(tmp_path, "harness/packs/rust/pack.toml", '[pack]\nname = "rust"\ndescription = "d"\n')

    assert any("unsupported pack `rust`" in e for e in cs.check_packs(tmp_path))


def test_repo_packs_and_rules_validate_cleanly() -> None:
    assert cs.check_packs(config.REPO_ROOT) == []


def test_terraform_rule_globs_include_tofu() -> None:
    rule_path = config.REPO_ROOT / "harness" / "packs" / "terraform" / "rules" / "terraform.md"
    meta = cs.parse_front_matter(rule_path.read_text(encoding="utf-8"))

    assert meta is not None
    assert "**/*.tofu" in meta.get("globs", "")


def test_plugin_checks_only_run_when_the_manifest_exists(tmp_path: Path) -> None:
    write(tmp_path, "plugin/mcp_config.json", "{}")

    assert cs.check_plugin(tmp_path) == []


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        ("{", "not valid JSON"),
        ("[]", "must be a JSON object"),
        ('{"name": "other", "displayName": "d", "version": "1", "description": "d"}', '"name"'),
        ('{"name": "kuara", "displayName": "d", "version": "1"}', '"description"'),
        (
            '{"name": "kuara", "displayName": "", "version": "1", "description": "d"}',
            "displayName",
        ),
    ],
)
def test_invalid_plugin_manifest_is_reported(tmp_path: Path, manifest: str, message: str) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/plugin.json", manifest)

    errors = cs.check_plugin(root)

    assert len(errors) == 1
    assert errors[0].startswith("plugin/plugin.json: ")
    assert message in errors[0]


@pytest.mark.parametrize(
    ("rel", "message"),
    [
        ("plugin/mcp_config.json", "MCP servers are configured manually"),
        ("plugin/skills/review/mcp_config.json", "MCP servers are configured manually"),
        ("plugin/hooks.json", "hooks live in .agents/hooks.json"),
        ("plugin/.claude/settings.json", "other-IDE content"),
        ("plugin/rules/.kiro/steering.md", "other-IDE content"),
    ],
)
def test_forbidden_plugin_files_are_reported(tmp_path: Path, rel: str, message: str) -> None:
    root = make_plugin(tmp_path)
    write(root, rel, "{}")

    assert any(message in e for e in cs.check_plugin(root))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("---\ntrigger: always_on\n---\n# AGENTS.md\n", "must not have YAML front matter"),
        ("# AGENTS.md\n" + "linha\n" * 200, "201 lines; the limit is 200"),
    ],
)
def test_invalid_plugin_agents_md_is_reported(tmp_path: Path, text: str, message: str) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/rules/global-contract.md", text)

    errors = cs.check_plugin(root)

    assert len(errors) == 1
    assert message in errors[0]


def test_missing_plugin_agents_md_is_reported(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    (root / "plugin/rules/global-contract.md").unlink()

    assert cs.check_plugin(root) == ["plugin/rules/global-contract.md: file is missing"]


def test_plugin_rules_follow_the_rule_contract(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/rules/behavior.md", "---\ntrigger: model_decision\n---\n")
    write(root, "plugin/rules/big.md", "---\ntrigger: always_on\n---\n" + "x" * cs.RULE_MAX_BYTES)

    errors = cs.check_plugin(root)

    assert errors == [
        "plugin/rules/behavior.md: trigger model_decision needs a `description`",
        f"plugin/rules/big.md: {cs.RULE_MAX_BYTES + 27} bytes; a rule must stay below 24000 bytes",
    ]


def test_plugin_skill_description_bounds_are_enforced(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    write(
        root,
        "plugin/skills/spec-driven/SKILL.md",
        PLUGIN_SKILL.format(description="Nao use curta."),
    )

    errors = cs.check_plugin(root)

    assert len(errors) == 1
    assert "plugin/skills/spec-driven/SKILL.md: description must be 30-1024" in errors[0]


def test_python_files_inside_plugin_skills_are_reported(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/skills/spec-driven/scripts/validate_spec.py", "")

    assert cs.check_plugin(root) == [
        "plugin/skills/spec-driven/scripts/validate_spec.py: scripts live once in "
        "plugin/scripts/, never inside a skill"
    ]


@pytest.mark.parametrize(
    ("reference", "message"),
    [
        ("`../../scripts/ghost.py`", "`../../scripts/ghost.py` does not exist"),
        ("[guia](../review/SKILL.md)", "`../review/SKILL.md` does not exist"),
        ("`../../../scripts/harness/verify.py --fast`", "escapes plugin/"),
    ],
)
def test_broken_relative_skill_references_are_reported(
    tmp_path: Path, reference: str, message: str
) -> None:
    root = make_plugin(tmp_path)
    write(root, "scripts/harness/verify.py", "")
    skill = root / "plugin/skills/spec-driven/SKILL.md"
    skill.write_text(skill.read_text(encoding="utf-8") + f"\nVeja {reference}.\n", encoding="utf-8")

    errors = cs.check_plugin(root)

    assert len(errors) == 1
    assert errors[0].startswith("plugin/skills/spec-driven/SKILL.md: ")
    assert message in errors[0]


def test_relative_reference_placeholders_are_ignored() -> None:
    text = (
        "`../<pasta>/x.md` [a](../*.md) `../ok.md` `../run.py --all` "
        "`python ../scripts/harness/cli.py hook pre --agent antigravity`"
    )

    refs = cs._relative_refs(text)  # pyright: ignore[reportPrivateUsage]

    assert refs == {"../ok.md", "../run.py"}


@pytest.mark.parametrize(
    ("name", "tools", "message"),
    [
        (
            "implementer",
            "[read_file, search_web]",
            "tools search_web are not allowed for `implementer`",
        ),
        ("planner", "[read_file, edit_file]", "tools edit_file are not allowed for `planner`"),
        ("code-reviewer", "[read_file, write_file]", "tools write_file are not allowed"),
        ("security-auditor", "[read_file, edit_file]", "not allowed for `security-auditor`"),
        ("planner", "read_file", "must be a non-empty inline YAML list"),
        ("planner", "[]", "must be a non-empty inline YAML list"),
        ("planner", "[read_file, ]", "must be a non-empty inline YAML list"),
    ],
)
def test_agent_tool_set_violations_are_reported(
    tmp_path: Path, name: str, tools: str, message: str
) -> None:
    root = make_plugin(tmp_path)
    write(root, f"plugin/agents/{name}.md", agent(name, tools))

    errors = cs.check_plugin(root)

    assert len(errors) == 1
    assert errors[0].startswith(f"plugin/agents/{name}.md: ")
    assert message in errors[0]


def test_researcher_with_run_command_is_reported(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/agents/researcher.md", agent("researcher", "[read_file, run_command]"))

    assert cs.check_plugin(root) == [
        "plugin/agents/researcher.md: researcher must stay read-only; remove write/shell tools "
        "run_command"
    ]


def test_researcher_with_extra_read_tool_is_still_restricted(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/agents/researcher.md", agent("researcher", "[read_file, search_web]"))

    assert cs.check_plugin(root) == [
        "plugin/agents/researcher.md: tools search_web are not allowed for `researcher` "
        "(allowed: read_file)"
    ]


def test_unknown_agent_may_use_any_known_tool_only(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/agents/docs-writer.md", agent("docs-writer", "[read_file, write_file]"))
    write(root, "plugin/agents/rogue.md", agent("rogue", "[read_file, browser_subagent]"))

    assert cs.check_plugin(root) == [
        "plugin/agents/rogue.md: tools browser_subagent are not allowed for `rogue` (allowed: "
        "edit_file, manage_task, read_file, run_command, search_web, write_file)"
    ]


def test_plugin_agent_without_model_passes(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    text = agent("docs-reader", "[read_file]")
    write(root, "plugin/agents/docs-reader.md", text)

    assert "model" not in text
    assert cs.check_plugin(root) == []


@pytest.mark.parametrize(
    ("model", "expected_errors"),
    [
        ("inherit", []),
        ("flash", []),
        ("flash_lite", []),
        ("pro", []),
        (
            "",
            [
                "plugin/agents/docs-reader.md: model `` must be one of "
                "flash, flash_lite, inherit, pro"
            ],
        ),
        (
            "sonnet",
            [
                "plugin/agents/docs-reader.md: model `sonnet` must be one of "
                "flash, flash_lite, inherit, pro"
            ],
        ),
        (
            "gemini-helium-medium",
            [
                "plugin/agents/docs-reader.md: model `gemini-helium-medium` must be one of "
                "flash, flash_lite, inherit, pro"
            ],
        ),
        (
            "invalid",
            [
                "plugin/agents/docs-reader.md: model `invalid` must be one of "
                "flash, flash_lite, inherit, pro"
            ],
        ),
    ],
)
def test_plugin_agent_model_validation(
    tmp_path: Path, model: str, expected_errors: list[str]
) -> None:
    """Requisito 4.3: optional `model:` frontmatter must be in AGENT_MODELS."""
    root = make_plugin(tmp_path)
    text = agent("docs-reader", "[read_file]").replace(
        "mainAgent: false\n", f"mainAgent: false\nmodel: {model}\n"
    )
    write(root, "plugin/agents/docs-reader.md", text)

    assert cs.check_plugin(root) == expected_errors


# The Antigravity dialect has no documented MCP tool name for agent front matter; the
# `mcp_<server>_<tool>` form only appears in synthetic hook payloads (test_guards.py).
# Requisito 5.6 upstream: a reviewer with any tool outside its read matrix keeps failing.
@pytest.mark.parametrize("tool", ["search_web", "mcp_github_get_file_contents"])
@pytest.mark.parametrize("name", ["code-reviewer", "security-auditor"])
def test_reviewer_with_mcp_tool_fails(tmp_path: Path, name: str, tool: str) -> None:
    root = make_plugin(tmp_path)
    write(root, f"plugin/agents/{name}.md", agent(name, f"[read_file, {tool}]"))

    assert cs.check_plugin(root) == [
        f"plugin/agents/{name}.md: tools {tool} are not allowed for `{name}` "
        "(allowed: manage_task, read_file, run_command)"
    ]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("name: planner", "name: other", "name `other` must equal the file name `planner`"),
        ("subagent: true", "subagent: false", "needs `subagent: true`"),
        ("mainAgent: false\n", "", "needs `mainAgent: false`"),
        (f"description: {LONG_DESCRIPTION}", "description: curta", "description must be 30-1024"),
        (f"description: {LONG_DESCRIPTION}", "description: Planeja: tudo", "invalid YAML"),
        ("via `send_message`", "ao final", "return its report to the caller"),
    ],
)
def test_invalid_agent_front_matter_and_body_are_reported(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/agents/planner.md", agent("planner").replace(old, new))

    errors = cs.check_plugin(root)

    assert any(message in e for e in errors), errors


@pytest.mark.parametrize("name", sorted(cs.RESERVED_AGENT_NAMES))
def test_reserved_agent_names_are_reported(tmp_path: Path, name: str) -> None:
    root = make_plugin(tmp_path)
    write(root, f"plugin/agents/{name}.md", agent(name, "[read_file]"))

    assert cs.check_plugin(root) == [
        f"plugin/agents/{name}.md: name `{name}` collides with a built-in Antigravity agent"
    ]


def test_auditor_without_verdict_vocabulary_is_reported(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    text = agent("code-reviewer").replace("PASS ou FAIL", "aprovado").replace("minor", "leve")
    write(root, "plugin/agents/code-reviewer.md", text)

    assert cs.check_plugin(root) == [
        "plugin/agents/code-reviewer.md: auditor prompt must use the verdict vocabulary PASS | "
        "FAIL and [blocker | major | minor]; missing PASS, FAIL, minor"
    ]


def test_check_plugin_scripts_forbids_duplicates_and_resolves_skill_refs(
    tmp_path: Path,
) -> None:
    root = make_plugin(tmp_path / "valid")
    assert cs.check_plugin(root) == []

    # Duplicated shared scripts in plugin/scripts/ must fail in source checkout
    dup_root = make_plugin(tmp_path / "duplicate")
    write(dup_root, "plugin/scripts/check_secrets.py", "# duplicate\n")
    write(dup_root, "plugin/scripts/validate_spec.py", "# duplicate\n")
    dup_errors = cs._check_plugin_scripts(dup_root / "plugin", dup_root)  # pyright: ignore[reportPrivateUsage]
    assert len(dup_errors) == 2
    assert any("plugin/scripts/check_secrets.py" in e for e in dup_errors)
    assert any("plugin/scripts/validate_spec.py" in e for e in dup_errors)

    # Missing canonical script in scripts/harness/ fails both _check_plugin_scripts and skill refs
    missing_root = make_plugin(tmp_path / "missing_canonical")
    (missing_root / "scripts/harness/validate_spec.py").unlink()
    missing_script_errors = cs._check_plugin_scripts(  # pyright: ignore[reportPrivateUsage]
        missing_root / "plugin", missing_root
    )
    assert missing_script_errors == ["scripts/harness/validate_spec.py: canonical copy is missing"]
    missing_skill_errors = cs._check_plugin_skills(  # pyright: ignore[reportPrivateUsage]
        missing_root / "plugin", missing_root
    )
    assert missing_skill_errors == [
        "plugin/skills/spec-driven/SKILL.md: `../../scripts/validate_spec.py` does not exist"
    ]

    # Escapes outside plugin/ must stay blocked even when targeting scripts/harness/
    escape_root = make_plugin(tmp_path / "escape")
    skill = escape_root / "plugin/skills/spec-driven/SKILL.md"
    skill.write_text(
        skill.read_text(encoding="utf-8") + "\nVeja `../../../scripts/harness/validate_spec.py`.\n",
        encoding="utf-8",
    )
    escape_errors = cs._check_plugin_skills(  # pyright: ignore[reportPrivateUsage]
        escape_root / "plugin", escape_root
    )
    assert any("escapes plugin/" in e for e in escape_errors), escape_errors


@pytest.mark.parametrize(
    ("rel", "line", "term"),
    [
        ("plugin/agents/planner.md", "Copie para `.ki" + "ro/agents/`.", ".kiro"),
        ("harness/templates/anti-patterns.md", "## AP-" + "003 - regressao", "ap-003"),
        ("harness/templates/product.md", "Projeto {" + "{nome}}", "{{"),
    ],
)
def test_leak_terms_are_reported(tmp_path: Path, rel: str, line: str, term: str) -> None:
    root = make_plugin(tmp_path)
    target = root / rel
    previous = target.read_text(encoding="utf-8") if target.is_file() else ""
    write(root, rel, previous + line + "\n")
    number = len((previous + line).splitlines())

    errors = cs.check_leaks(root)

    assert errors == [
        f"{rel}:{number}: private-domain, other-IDE or unresolved placeholder reference: {term}"
    ]


@pytest.mark.parametrize(
    ("rel", "line", "term"),
    [
        ("plugin/rules/security.md", "Exemplo do projeto CanaryProject.", "canaryproject"),
        (
            "plugin/skills/spec-driven/resources/tasks.md",
            "Veja `src/canary-dir/`.",
            "src/canary-dir/",
        ),
        ("harness/templates/tech.md", "Pipeline canary-pipeline", "canary-pipeline"),
    ],
)
def test_private_token_hashes_are_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rel: str, line: str, term: str
) -> None:
    digest = hashlib.sha256(term.encode("utf-8")).hexdigest()
    monkeypatch.setattr(cs, "PRIVATE_TOKEN_HASHES", cs.PRIVATE_TOKEN_HASHES | {digest})
    root = make_plugin(tmp_path)
    target = root / rel
    previous = target.read_text(encoding="utf-8") if target.is_file() else ""
    write(root, rel, previous + line + "\n")
    number = len((previous + line).splitlines())

    errors = cs.check_leaks(root)

    assert errors == [
        f"{rel}:{number}: private-domain, other-IDE or unresolved placeholder reference: {term}"
    ]


def test_leak_scan_covers_plugin_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    digest = hashlib.sha256(b"canary-client").hexdigest()
    monkeypatch.setattr(cs, "PRIVATE_TOKEN_HASHES", cs.PRIVATE_TOKEN_HASHES | {digest})
    root = make_plugin(tmp_path)
    write(root, "plugin/plugin.json", '{"description": "porta do canary-client"}')

    assert cs.check_leaks(root) == [
        "plugin/plugin.json:1: private-domain, other-IDE or unresolved placeholder reference: "
        "canary-client"
    ]


def test_private_token_hashes_contains_six_sha256_digests() -> None:
    assert len(cs.PRIVATE_TOKEN_HASHES) == 6
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in cs.PRIVATE_TOKEN_HASHES)


def test_clean_plugin_and_templates_have_no_leaks(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    write(root, "harness/templates/AGENTS.md", "Use o Claude Code apenas como referencia.\n")

    assert cs.check_leaks(root) == []


def test_main_prints_problems_and_hint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cs.main([], root=tmp_path)

    out = capsys.readouterr().out
    assert code == 1
    assert "STRUCTURE INVALID: 2 problem(s)" in out
    assert "  AGENTS.md: file is missing" in out
    assert "--- fix hint ---" in out


def test_main_reports_valid_structure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cs.main([], root=make_repo(tmp_path))

    assert code == 0
    assert capsys.readouterr().out.strip() == "STRUCTURE VALID"


def test_repository_agents_md_and_template_are_valid() -> None:
    assert cs.check_agents_md(cs.REPO_ROOT) == []
    assert cs.check_agents_template(cs.REPO_ROOT) == []
    assert len((cs.REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines()) <= 150


def test_repository_templates_have_no_leaks() -> None:
    templates = cs.REPO_ROOT / "harness" / "templates"

    assert [e for e in cs.check_leaks(cs.REPO_ROOT) if e.startswith("harness/templates/")] == []
    assert templates.is_dir()


def test_local_agent_collision_is_reported(tmp_path: Path) -> None:
    write(tmp_path, ".agents/agents/researcher.md", "# researcher\n")
    write(tmp_path, ".agents/agents/custom.md", "---\nname: implementer\n---\n# custom\n")
    write(tmp_path, ".agents/agents/self.md", "# self agent\n")
    write(tmp_path, ".agents/agents/helper.md", "---\nname: browser\n---\n# helper\n")
    write(tmp_path, ".agents/agents/PLANNER.md", "# uppercase planner\n")

    errors = cs.check_local_agents(tmp_path)

    assert any(
        ".agents/agents/researcher.md" in e and "collides with global agent `researcher`" in e
        for e in errors
    ), errors
    assert any(
        ".agents/agents/custom.md" in e and "collides with global agent `implementer`" in e
        for e in errors
    ), errors
    assert any(
        ".agents/agents/self.md" in e and "collides with reserved agent `self`" in e for e in errors
    ), errors
    assert any(
        ".agents/agents/helper.md" in e and "collides with reserved agent `browser`" in e
        for e in errors
    ), errors
    assert any(
        ".agents/agents/PLANNER.md" in e and "collides with global agent `planner`" in e
        for e in errors
    ), errors


def test_allow_override_accepts_declared_collision(tmp_path: Path) -> None:
    write(tmp_path, ".agents/agents/researcher.md", "---\nname: researcher\n---\n# researcher\n")
    write(tmp_path, "harness.toml", '[agents]\nallow_override = ["researcher"]\n')

    assert cs.check_local_agents(tmp_path) == []

    # Reserved names remain blocked even if listed in allow_override
    write(tmp_path, ".agents/agents/self.md", "---\nname: self\n---\n# self\n")
    write(tmp_path, "harness.toml", '[agents]\nallow_override = ["researcher", "self"]\n')

    errors = cs.check_local_agents(tmp_path)
    assert len(errors) == 1
    assert "collides with reserved agent `self`" in errors[0]


def test_agents_template_is_self_sufficient() -> None:
    text = (cs.REPO_ROOT / cs.AGENTS_TEMPLATE).read_text(encoding="utf-8")
    lowered = " ".join(text.lower().split())

    assert "plugin global" not in lowered
    assert "~/.gemini" not in lowered
    assert "~/.claude" not in lowered
    assert ".harness/project/" in text
    assert ".codex/instructions/core/" in text
    assert ".agents/skills" in text
    assert "ai-agents" in text
    assert "github" in text
    assert cs.check_agents_template(cs.REPO_ROOT) == []


def test_local_specialist_architect_does_not_collide_with_global_agents(tmp_path: Path) -> None:
    """Requisito 1.4: especialista local *-architect não colide com GLOBAL_AGENT_NAMES."""
    write(
        tmp_path,
        ".agents/agents/databricks-architect.md",
        "---\nname: databricks-architect\n---\n# databricks\n",
    )

    assert cs.local_agent_collisions(tmp_path) == []
    assert cs.check_local_agents(tmp_path) == []


def test_kit_owned_agents_do_not_trigger_collision(tmp_path: Path) -> None:
    for name in sorted(config.CORE_AGENT_NAMES):
        write(tmp_path, f".agents/agents/{name}.md", f"---\nname: {name}\n---\n# {name}\n")
    write_pack(tmp_path, "data-engineering", 'agents = ["custom-specialist"]\n')
    write_pack(tmp_path, "github", 'agents = ["unenabled-specialist"]\n')
    write(tmp_path, "harness.toml", '[packs]\nenabled = ["data-engineering"]\n')
    write(
        tmp_path,
        ".agents/agents/custom-specialist.md",
        "---\nname: custom-specialist\n---\n# custom\n",
    )
    write(
        tmp_path,
        ".agents/agents/databricks-architect.md",
        "---\nname: databricks-architect\n---\n# databricks\n",
    )

    kit_agents = cs._kit_agents(tmp_path)  # pyright: ignore[reportPrivateUsage]
    assert "custom-specialist" in kit_agents
    assert "unenabled-specialist" not in kit_agents
    assert cs.local_agent_collisions(tmp_path) == []
    assert cs.check_local_agents(tmp_path) == []

    write(
        tmp_path,
        ".agents/agents/custom-reviewer.md",
        "---\nname: researcher\n---\n# custom researcher\n",
    )

    errors = cs.local_agent_collisions(tmp_path)
    assert len(errors) == 1
    assert ".agents/agents/custom-reviewer.md" in errors[0]
    assert "researcher" in errors[0]


def test_reserved_and_undeclared_agent_collisions_fail(tmp_path: Path) -> None:
    write(tmp_path, "AGENTS.md", SECTIONS)
    write_hook_configs(tmp_path)
    write(tmp_path, "harness.toml", '[agents]\nallow_override = ["self"]\n')
    write(tmp_path, ".agents/agents/self.md", "---\nname: self\n---\n# self\n")

    reserved_errors = cs.local_agent_collisions(tmp_path)
    assert len(reserved_errors) == 1
    assert "collides with reserved agent `self`" in reserved_errors[0]
    assert cs.main([], root=tmp_path) == 1

    (tmp_path / ".agents" / "agents" / "self.md").unlink()
    write(tmp_path, "harness.toml", "")
    write(
        tmp_path,
        ".agents/agents/custom-planner.md",
        "---\nname: planner\n---\n# planner\n",
    )

    undeclared_errors = cs.local_agent_collisions(tmp_path)
    assert len(undeclared_errors) == 1
    assert "collides with global agent `planner`" in undeclared_errors[0]
    assert cs.main([], root=tmp_path) == 1


def test_check_references_allows_illustrative_paths_in_standalone_target(tmp_path: Path) -> None:
    write(tmp_path, "AGENTS.md", SECTIONS)
    write_hook_configs(tmp_path)
    write(
        tmp_path,
        ".agents/rules/behavior.md",
        '---\ntrigger: model_decision\ndescription: "Regra de fluxo"\n---\nVeja `specs/`.\n',
    )
    write(
        tmp_path,
        ".agents/rules/testing.md",
        '---\ntrigger: glob\nglobs: "tests/**"\n---\nVeja `tests/harness/`.\n',
    )
    write(
        tmp_path,
        ".agents/skills/harness-setup/SKILL.md",
        SKILL.format(name="harness-setup", description=LONG_DESCRIPTION)
        + "\nVeja `specs/`, `contracts/`, `schemas/`, `docs/context/`, "
        "[especialista](../create-specialist/SKILL.md).\n",
    )
    write(
        tmp_path,
        ".agents/skills/spec-driven/SKILL.md",
        SKILL.format(name="spec-driven", description=LONG_DESCRIPTION) + "\nVeja `specs/`.\n",
    )

    assert cs.check_references(tmp_path) == []
    assert cs.check_all(tmp_path) == []

    write(tmp_path, "README.md", "Veja `docs/ghost.md`.\n")
    assert cs.check_references(tmp_path) == ["README.md: references missing paths: docs/ghost.md"]


CATALOG_CORE_SKILLS = (
    "spec-fast-track",
    "spec-driven",
    "review",
    "fix-bug",
    "write-tests",
    "git-worktree-flow",
)


def _render_catalog_toml(
    *,
    core_overrides: dict[str, str] | None = None,
    extra_skills: dict[str, str] | None = None,
) -> str:
    lines = [
        "[profiles.1]",
        'name = "essential"',
        'description = "Perfil minimo."',
        "skills = []",
        "",
        "[packs.demo]",
        'category = "stack"',
        "",
    ]
    overrides = core_overrides or {}
    for slug in CATALOG_CORE_SKILLS:
        lines.append(f"[skills.{slug}]")
        lines.append(overrides.get(slug, 'regime = "core"'))
        lines.append("")
    extras = extra_skills or {
        "skill-a": 'regime = "standalone"',
        "skill-b": 'regime = "standalone"',
    }
    for slug, body in extras.items():
        lines.append(f"[skills.{slug}]")
        lines.append(body)
        lines.append("")
    return "\n".join(lines)


def _make_catalog_fixture(
    root: Path,
    *,
    skill_folders: tuple[str, ...] = (*CATALOG_CORE_SKILLS, "skill-a", "skill-b"),
    core_overrides: dict[str, str] | None = None,
    extra_skills: dict[str, str] | None = None,
) -> Path:
    write(
        root,
        "plugin/plugin.json",
        json.dumps(
            {
                "name": "kuara",
                "displayName": "Kûara",
                "version": "0.1.0",
                "description": "Catalog test fixture.",
            }
        ),
    )
    for slug in skill_folders:
        write(
            root,
            f"plugin/skills/{slug}/SKILL.md",
            SKILL.format(name=slug, description=LONG_DESCRIPTION),
        )
    write(
        root,
        "harness/catalog.toml",
        _render_catalog_toml(core_overrides=core_overrides, extra_skills=extra_skills),
    )
    return root


def test_check_catalog_passes_on_canonical_repo() -> None:
    assert cs.check_catalog(cs.REPO_ROOT) == []


def test_check_catalog_skips_standalone_without_plugin_and_catalog(tmp_path: Path) -> None:
    assert cs.check_catalog(tmp_path) == []


def test_check_catalog_flags_missing_catalog_when_plugin_exists(tmp_path: Path) -> None:
    write(
        tmp_path,
        "plugin/plugin.json",
        json.dumps(
            {
                "name": "kuara",
                "displayName": "Kûara",
                "version": "0.1.0",
                "description": "d",
            }
        ),
    )

    errors = cs.check_catalog(tmp_path)

    assert any("harness/catalog.toml" in error for error in errors), errors


def test_check_catalog_detects_orphans_missing_folders_broken_edges_and_cycles(
    tmp_path: Path,
) -> None:
    clean = _make_catalog_fixture(tmp_path / "clean")
    assert cs.check_catalog(clean) == []

    orphan = _make_catalog_fixture(
        tmp_path / "orphan",
        skill_folders=(*CATALOG_CORE_SKILLS, "skill-a", "skill-b", "orphan-skill"),
    )
    orphan_errors = cs.check_catalog(orphan)
    assert any("orphan-skill" in error for error in orphan_errors), orphan_errors

    missing_folder = _make_catalog_fixture(
        tmp_path / "missing-folder",
        extra_skills={
            "skill-a": 'regime = "standalone"',
            "skill-b": 'regime = "standalone"',
            "missing-skill-folder": 'regime = "standalone"',
        },
    )
    missing_errors = cs.check_catalog(missing_folder)
    assert any("missing-skill-folder" in error for error in missing_errors), missing_errors

    broken_requires = _make_catalog_fixture(
        tmp_path / "broken-requires",
        extra_skills={
            "skill-a": 'regime = "standalone"\nrequires_skills = ["ghost-skill"]',
            "skill-b": 'regime = "standalone"',
        },
    )
    broken_req_errors = cs.check_catalog(broken_requires)
    assert any("ghost-skill" in error for error in broken_req_errors), broken_req_errors

    broken_composes = _make_catalog_fixture(
        tmp_path / "broken-composes",
        extra_skills={
            "skill-a": 'regime = "standalone"',
            "skill-b": 'regime = "standalone"\ncomposes_with = ["ghost-skill"]',
        },
    )
    broken_comp_errors = cs.check_catalog(broken_composes)
    assert any("ghost-skill" in error for error in broken_comp_errors), broken_comp_errors

    cycle = _make_catalog_fixture(
        tmp_path / "cycle",
        extra_skills={
            "skill-a": 'regime = "standalone"\nrequires_skills = ["skill-b"]',
            "skill-b": 'regime = "standalone"\nrequires_skills = ["skill-a"]',
        },
    )
    cycle_errors = cs.check_catalog(cycle)
    assert any("cycle" in error.lower() for error in cycle_errors), cycle_errors

    core_mismatch = _make_catalog_fixture(
        tmp_path / "core-mismatch",
        core_overrides={"review": 'regime = "standalone"'},
    )
    core_errors = cs.check_catalog(core_mismatch)
    assert any("core" in error.lower() for error in core_errors), core_errors

    pack_missing = _make_catalog_fixture(tmp_path / "pack-missing")
    write_pack(pack_missing, "demo", 'skills = ["missing-pack-skill"]\n')
    pack_errors = cs.check_catalog(pack_missing)
    assert any("missing-pack-skill" in error for error in pack_errors), pack_errors


def _write_dotdir_hooks(root: Path, *, legacy_pre: bool = False) -> None:
    write(root, ".harness/runtime/cli.py", "# stub\n")
    write(root, ".harness/config.toml", '[project]\nname = "consumer"\nprofile = 1\n')
    hooks_doc: dict[str, object] = {}
    for event, cli_event in cs.HOOK_EVENTS.items():
        cli_path = (
            "../scripts/harness/cli.py"
            if legacy_pre and event == "PreToolUse"
            else "../.harness/runtime/cli.py"
        )
        handler: dict[str, object] = {
            "type": "command",
            "command": f"python {cli_path} hook {cli_event} --agent antigravity",
            "timeout": 30,
        }
        entry: dict[str, object] = (
            {"matcher": "", "hooks": [handler]} if event in cs.TOOL_EVENTS else handler
        )
        hooks_doc[f"harness-{cli_event}"] = {event: [entry]}
    write(root, ".agents/hooks.json", json.dumps(hooks_doc, indent=2))


def test_check_references_accepts_dotdir_refs_and_rejects_missing(tmp_path: Path) -> None:
    write(tmp_path, ".harness/config.toml", '[project]\nname = "app"\n')
    write(tmp_path, ".harness/runtime/verify.py", "# verify\n")
    write(
        tmp_path,
        "AGENTS.md",
        f"{SECTIONS}\n\nVeja `.harness/config.toml` e `.harness/runtime/verify.py`.\n",
    )

    assert cs.check_references(tmp_path) == []

    write(tmp_path, "AGENTS.md", f"{SECTIONS}\n\nVeja `.harness/runtime/ghost.py`.\n")
    assert cs.check_references(tmp_path) == [
        "AGENTS.md: references missing paths: .harness/runtime/ghost.py"
    ]


def test_check_references_allows_docs_adr_in_standalone_profile_1(tmp_path: Path) -> None:
    write(tmp_path, "AGENTS.md", SECTIONS)
    _write_dotdir_hooks(tmp_path)
    write(
        tmp_path,
        ".agents/rules/security.md",
        "---\ntrigger: always_on\n---\nRegistre excecoes em `docs/adr/`.\n",
    )
    write(
        tmp_path,
        ".agents/skills/spec-driven/SKILL.md",
        SKILL.format(name="spec-driven", description=LONG_DESCRIPTION)
        + "\nUse `docs/adr/0000-template.md` e [ADRs](docs/adr/).\n",
    )

    assert cs.check_references(tmp_path) == []
    assert cs.check_all(tmp_path) == []

    write(
        tmp_path,
        ".agents/rules/product.md",
        "---\ntrigger: always_on\n---\nVeja `docs/adr/missing.md`.\n",
    )
    assert cs.check_references(tmp_path) == [
        ".agents/rules/product.md: references missing paths: docs/adr/missing.md"
    ]


def test_check_hooks_validates_per_active_layout(tmp_path: Path) -> None:
    dotdir_ok = tmp_path / "dotdir_ok"
    _write_dotdir_hooks(dotdir_ok)
    assert cs.check_hooks(dotdir_ok) == []

    dotdir_legacy = tmp_path / "dotdir_legacy"
    _write_dotdir_hooks(dotdir_legacy, legacy_pre=True)
    write(dotdir_legacy, "scripts/harness/cli.py", "# stale legacy\n")
    legacy_errors = cs.check_hooks(dotdir_legacy)
    assert any("../.harness/runtime/cli.py" in e for e in legacy_errors), legacy_errors
    assert any("missing harness events: PreToolUse" in e for e in legacy_errors), legacy_errors

    source_wrong = tmp_path / "source_wrong"
    write_hook_configs(source_wrong)
    write(source_wrong, ".harness/runtime/cli.py", "# stray\n")
    hooks_path = source_wrong / ".agents" / "hooks.json"
    bad_doc = json.loads(hooks_path.read_text(encoding="utf-8"))
    bad_doc["harness-pre"]["PreToolUse"][0]["hooks"][0]["command"] = (
        "python ../.harness/runtime/cli.py hook pre --agent antigravity"
    )
    hooks_path.write_text(json.dumps(bad_doc, indent=2), encoding="utf-8")
    # Remove .harness/runtime so detect_layout sees SOURCE_LAYOUT, keeping file absent
    (source_wrong / ".harness" / "runtime" / "cli.py").unlink()
    (source_wrong / ".harness" / "runtime").rmdir()
    (source_wrong / ".harness").rmdir()
    source_errors = cs.check_hooks(source_wrong)
    assert any("missing harness events: PreToolUse" in e for e in source_errors), source_errors


def test_check_packs_catalog_and_local_agents_in_dotdir_consumer(tmp_path: Path) -> None:
    write(
        tmp_path,
        ".harness/config.toml",
        '[project]\nname = "app"\nprofile = 1\n\n[packs]\nenabled = ["data-engineering"]\n',
    )
    write(tmp_path, ".harness/core.toml", "")
    write(tmp_path, ".harness/catalog.toml", _render_catalog_toml())
    write(
        tmp_path,
        ".harness/packs/data-engineering/pack.toml",
        '[pack]\nname = "data-engineering"\ndescription = "Data pack."\n'
        'rules = ["rules/medallion.md"]\nskills = ["skill-a"]\n'
        'agents = ["databricks-architect"]\n',
    )
    write(
        tmp_path,
        ".agents/agents/databricks-architect.md",
        "---\nname: databricks-architect\n---\n# databricks\n",
    )

    assert cs._enabled_pack_names(tmp_path) == ("data-engineering",)  # pyright: ignore[reportPrivateUsage]
    assert cs.check_packs(tmp_path) == []
    assert cs.check_catalog(tmp_path) == []
    assert cs.check_local_agents(tmp_path) == []

    write(
        tmp_path,
        ".harness/packs/node/pack.toml",
        '[pack]\nname = "node"\ndescription = "Node"\n'
        '[[gates]]\nname = "x"\ncommand = ["x"]\nhint = "h"\ngroup = "core"\n',
    )
    pack_errors = cs.check_packs(tmp_path)
    assert len(pack_errors) == 1
    assert pack_errors[0].startswith(".harness/packs/node/pack.toml: ")


def test_check_structure_rejects_legacy_paths_in_dotdir_consumer_kit_md(tmp_path: Path) -> None:
    """Req 1.7: dotdir consumers must reject legacy source paths in kit-owned Markdown."""
    consumer = tmp_path / "dotdir_consumer"
    write(consumer, ".harness/config.toml", '[project]\nname = "app"\nprofile = 1\n')
    write(consumer, ".harness/core.toml", "")
    write(consumer, ".harness/runtime/verify.py", "# verify\n")
    write(
        consumer,
        ".agents/rules/python.md",
        "---\ntrigger: always_on\n---\n\nRode `scripts/harness/verify.py`.\n",
    )
    write(
        consumer,
        ".agents/skills/demo/SKILL.md",
        SKILL.format(name="demo", description=LONG_DESCRIPTION) + "\nVeja `harness/core.toml`.\n",
    )

    errors = cs.check_references(consumer)
    assert any(
        err.startswith(".agents/rules/python.md:") and "scripts/harness/verify.py" in err
        for err in errors
    ), errors
    assert any(
        err.startswith(".agents/skills/demo/SKILL.md:") and "harness/core.toml" in err
        for err in errors
    ), errors

    canonical = make_repo(tmp_path / "canonical")
    write(canonical, "harness/core.toml", "")
    write(canonical, "scripts/harness/verify.py", "# verify\n")
    write(
        canonical,
        ".agents/rules/python.md",
        "---\ntrigger: always_on\n---\n\nRode `scripts/harness/verify.py`.\n",
    )
    write(
        canonical,
        ".agents/skills/demo/SKILL.md",
        SKILL.format(name="demo", description=LONG_DESCRIPTION) + "\nVeja `harness/core.toml`.\n",
    )
    assert cs.check_references(canonical) == []


def test_sha256_token_cache_and_leak_detection_parity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    term = "canary-repeat"
    digest = hashlib.sha256(term.encode("utf-8")).hexdigest()
    monkeypatch.setattr(cs, "PRIVATE_TOKEN_HASHES", cs.PRIVATE_TOKEN_HASHES | {digest})
    cs._sha256_token.cache_clear()  # pyright: ignore[reportPrivateUsage]  # Req 3.4: verify LRU cache

    line = (
        "alpha beta alpha beta canary-repeat canary-repeat "
        "src/canary-repeat/ src/canary-repeat/ `.ki" + "ro/steering`"
    )
    first = cs.find_line_leaks(line)
    second = cs.find_line_leaks(line)

    info = cs._sha256_token.cache_info()  # pyright: ignore[reportPrivateUsage]  # Req 3.4: verify LRU cache
    assert info.maxsize == 4096
    assert info.hits > 0
    assert info.currsize > 0
    assert first == second == [".kiro", "canary-repeat"]
    assert cs.find_line_leaks("alpha beta alpha beta") == []


def test_check_all_consolidated_walks_preserve_all_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_repo(tmp_path)
    write(root, "plugin/hooks.json", "{}")
    write(root, "plugin/.cl" + "aude/extra.md", "# other ide\n")
    write(root, "plugin/mcp_config.json", "{}")
    write(root, "plugin/skills/spec-driven/scripts/bad.py", "x = 1\n")
    write(root, "plugin/agents/planner.md", agent("planner") + "\nVeja .cl" + "aude.\n")
    write(root, "harness/packs/python/README.md", "Projeto {" + "{nome}}\n")
    write(root, "harness/packs/bad-pack/pack.toml", '[pack]\nname = "wrong"\ndescription = "x"\n')

    expected = [error for check in cs.CHECKS for error in check(root)]

    rglob_targets: list[Path] = []
    real_rglob = Path.rglob

    def spy_rglob(self: Path, pattern: str, **kwargs: object) -> object:
        if self in (root / "plugin", root / "plugin" / "skills", root / "harness" / "packs"):
            rglob_targets.append(self)
        return real_rglob(self, pattern, **kwargs)  # type: ignore[call-overload]  # Req 3.4: forward Path.rglob in spy

    monkeypatch.setattr(Path, "rglob", spy_rglob)
    actual = cs.check_all(root)

    assert actual == expected
    assert rglob_targets == []
    assert any("plugin/hooks.json" in e for e in actual), actual
    assert any("plugin/.cl" + "aude" in e for e in actual), actual
    assert any("plugin/mcp_config.json" in e for e in actual), actual
    assert any("plugin/skills/spec-driven/scripts/bad.py" in e for e in actual), actual
    assert any("harness/packs/python/README.md" in e for e in actual), actual
    assert any("harness/packs/bad-pack/pack.toml" in e for e in actual), actual


@pytest.mark.parametrize(
    ("target", "size", "valid"),
    [
        (target, size, valid)
        for target in (
            "AGENTS.md",
            "harness/templates/AGENTS.md",
            "plugin/rules/global-contract.md",
        )
        for size, valid in ((23999, True), (24000, False), (24001, False))
    ],
)
def test_agents_md_template_and_plugin_must_stay_below_24000_bytes(
    tmp_path: Path, target: str, size: int, valid: bool
) -> None:
    if target == "plugin/rules/global-contract.md":
        make_plugin(tmp_path)
        header = "# AGENTS.md\n\n"
        check_fn = cs.check_plugin
    elif target == "harness/templates/AGENTS.md":
        header = f"# AGENTS.md\n\n{SECTIONS}\n"
        check_fn = cs.check_agents_template
    else:
        header = f"# AGENTS.md\n\n{SECTIONS}\n"
        check_fn = cs.check_agents_md

    pad = size - len(header.encode("utf-8"))
    assert pad > 0
    content = header + ("a" * pad)
    assert len(content.encode("utf-8")) == size
    assert len(content.splitlines()) <= 200
    write(tmp_path, target, content)

    errors = check_fn(tmp_path)
    if valid:
        assert errors == []
    else:
        assert len(errors) == 1
        assert target in errors[0]
        assert f"{size} bytes" in errors[0]
        assert "24000" in errors[0]

    over_lines = header + "linha\n" * 200
    assert len(over_lines.encode("utf-8")) < 24000
    assert len(over_lines.splitlines()) > 200
    write(tmp_path, target, over_lines)
    line_errors = check_fn(tmp_path)
    assert len(line_errors) == 1
    assert "the limit is 200" in line_errors[0]


@pytest.mark.parametrize(
    "target",
    [".agents/rules/r.md", "plugin/rules/r.md", "harness/packs/python/rules/r.md"],
)
@pytest.mark.parametrize(
    ("front_matter", "valid"),
    [
        ("---\ntrigger: glob\ndescription: d\n---\n", False),
        ('---\ntrigger: glob\nglobs: ""\n---\n', False),
        ('---\ntrigger: glob\nglobs: "   "\n---\n', False),
        ('---\ntrigger: glob\nglobs: ", "\n---\n', False),
        ('---\ntrigger: glob\nglobs: "*.py, , *.ts"\n---\n', False),
        ('---\ntrigger: glob\nglobs: "*.py,"\n---\n', False),
        ("---\ntrigger: glob\nglobs: **/*.py\n---\n", False),
        ("---\ntrigger: glob\nglobs: *.ts\n---\n", False),
        ("---\ntrigger: glob\nglobs: [a-z]*.py\n---\n", False),
        ("---\ntrigger: glob\nglobs: {src,app}/**/*.py\n---\n", False),
        ("---\ntrigger: glob\nglobs: []\n---\n", False),
        ('---\ntrigger: glob\nglobs: "**/*.py"\n---\n', True),
        ('---\ntrigger: glob\nglobs: "tests/**, **/test_*.*"\n---\n', True),
        ("---\ntrigger: glob\nglobs: 'src/**/*.ts, app/**/*.tsx'\n---\n", True),
    ],
)
def test_glob_rules_reject_empty_items_and_unquoted_yaml_wildcards(
    tmp_path: Path, target: str, front_matter: str, valid: bool
) -> None:
    if target.startswith("plugin/"):
        make_plugin(tmp_path)
        check_fn = cs.check_plugin
    elif target.startswith("harness/packs/"):
        write_pack(tmp_path, "python")
        check_fn = cs.check_packs
    else:
        check_fn = cs.check_rules

    write(tmp_path, target, front_matter + "# Rule\n")
    errors = check_fn(tmp_path)

    if valid:
        assert errors == []
    else:
        assert errors, f"expected error for {target} with {front_matter!r}"
        assert any(target in err for err in errors), errors


def _write_claude_hooks_dotdir(
    root: Path, *, disable_all: bool = False, extra_hooks: dict[str, object] | None = None
) -> None:
    write(root, ".harness/runtime/cli.py", "# stub\n")
    write(
        root,
        ".harness/config.toml",
        '[project]\nname = "claude-app"\nprofile = 1\nproviders = ["claude"]\n',
    )
    hooks: dict[str, object] = {
        "PreToolUse": [
            {
                "matcher": "",
                "hooks": [
                    {
                        "type": "command",
                        "command": (
                            'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" '
                            "hook pre --agent claude"
                        ),
                        "timeout": 30,
                    }
                ],
            }
        ],
        "PostToolUse": [
            {
                "matcher": "",
                "hooks": [
                    {
                        "type": "command",
                        "command": (
                            'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" '
                            "hook post --agent claude"
                        ),
                        "timeout": 60,
                    }
                ],
            }
        ],
        "SessionStart": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": (
                            'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" '
                            "hook session-start --agent claude"
                        ),
                        "timeout": 30,
                    }
                ]
            }
        ],
        "Stop": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": (
                            'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" '
                            "hook stop --agent claude"
                        ),
                        "timeout": 300,
                    }
                ]
            }
        ],
        "PreCompact": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": (
                            'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" '
                            "hook pre-compact --agent claude"
                        ),
                        "timeout": 30,
                    }
                ]
            }
        ],
        "InstructionsLoaded": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": (
                            'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" '
                            "hook instructions-loaded --agent claude"
                        ),
                        "timeout": 15,
                    }
                ]
            }
        ],
    }
    if extra_hooks:
        hooks.update(extra_hooks)
    doc: dict[str, object] = {"hooks": hooks}
    if disable_all:
        doc["disableAllHooks"] = True
    write(root, ".claude/settings.json", json.dumps(doc, indent=2))


def test_claude_textual_reference_allowed_in_templates_while_plugin_dir_blocked(
    tmp_path: Path,
) -> None:
    root = make_plugin(tmp_path)
    write(root, "harness/templates/AGENTS.md", "Suporte nativo a `.claude/settings.json`.\n")
    write(root, "plugin/skills/spec-driven/resources/notes.md", "Use `.claude/rules/`.\n")
    assert cs.check_leaks(root) == []

    write(root, "plugin/.claude/settings.json", "{}")
    assert any("other-IDE content" in e for e in cs.check_plugin(root))


def test_check_claude_md_resolves_imports_and_blocks_traversal(tmp_path: Path) -> None:
    write(tmp_path, "AGENTS.md", f"# AGENTS.md\n\n{SECTIONS}\n")
    write(tmp_path, "CLAUDE.md", "@AGENTS.md\n")
    assert cs.check_claude_md(tmp_path) == []

    write(tmp_path, "CLAUDE.md", "@../outside.md\n")
    errors = cs.check_claude_md(tmp_path)
    assert any("escapes the repository root" in e for e in errors)

    outside = tmp_path / "outside.md"
    outside.write_text("# secret\n", encoding="utf-8")
    link_dir = tmp_path / "repo"
    write(link_dir, "AGENTS.md", f"# AGENTS.md\n\n{SECTIONS}\n")
    sym = link_dir / "linked.md"
    try:
        sym.symlink_to(outside)
    except (OSError, NotImplementedError):
        pass
    else:
        write(link_dir, "CLAUDE.md", "@AGENTS.md\n@linked.md\n")
        sym_errors = cs.check_claude_md(link_dir)
        assert any("symbolic link" in e for e in sym_errors)


def test_check_claude_rules_enforces_paths_and_forbids_antigravity_keys(tmp_path: Path) -> None:
    write(tmp_path, ".claude/rules/core/security.md", "# Plain rule\n")
    write(
        tmp_path,
        ".claude/rules/packs/python.md",
        '---\npaths:\n  - "**/*.py"\n---\n\n# Python\n',
    )
    assert cs.check_claude_rules(tmp_path) == []

    write(
        tmp_path,
        ".claude/rules/core/bad-trigger.md",
        "---\ntrigger: always_on\n---\n\n# Bad\n",
    )
    write(
        tmp_path,
        ".claude/rules/core/bad-globs.md",
        '---\nglobs: "**/*.py"\n---\n\n# Bad\n',
    )
    write(
        tmp_path,
        ".claude/rules/packs/unquoted.md",
        "---\npaths:\n  - **/*.py\n---\n\n# Unquoted\n",
    )
    write(
        tmp_path,
        ".claude/rules/project/huge.md",
        "x" * cs.RULE_MAX_BYTES,
    )
    errors = cs.check_claude_rules(tmp_path)
    assert any("bad-trigger.md" in e and "trigger is forbidden" in e for e in errors)
    assert any("bad-globs.md" in e and "globs is forbidden" in e for e in errors)
    assert any("unquoted.md" in e and "must be quoted" in e for e in errors)
    assert any("huge.md" in e and "24000 bytes" in e for e in errors)


def test_check_claude_agents_enforces_models_tools_and_forbids_antigravity_fields(
    tmp_path: Path,
) -> None:
    valid_reviewer = (
        "---\n"
        "name: code-reviewer\n"
        f"description: {LONG_DESCRIPTION}\n"
        "model: inherit\n"
        "tools: Read, Grep, Glob, Bash\n"
        "---\n\n"
        "Emita VEREDITO PASS ou FAIL com [blocker | major | minor].\n"
    )
    write(tmp_path, ".claude/agents/code-reviewer.md", valid_reviewer)
    assert cs.check_claude_agents(tmp_path) == []

    bad_agent = (
        "---\n"
        "name: security-auditor\n"
        f"description: {LONG_DESCRIPTION}\n"
        "subagent: true\n"
        "mainAgent: false\n"
        "model: flash\n"
        "tools: Read, Grep, Glob, Bash, mcp__github__list_issues\n"
        "---\n\n"
        "Envie via send_message com PASS ou FAIL e [blocker | major | minor].\n"
    )
    write(tmp_path, ".claude/agents/security-auditor.md", bad_agent)
    errors = cs.check_claude_agents(tmp_path)
    assert any("subagent" in e for e in errors)
    assert any("mainAgent" in e for e in errors)
    assert any("model `flash`" in e for e in errors)
    assert any("mcp__github__list_issues" in e for e in errors)
    assert any("send_message" in e for e in errors)


def test_check_claude_hooks_and_disable_all_hooks(tmp_path: Path) -> None:
    ok_root = tmp_path / "ok"
    _write_claude_hooks_dotdir(ok_root)
    assert cs.check_claude_hooks(ok_root) == []
    assert cs.check_hooks(ok_root) == []

    disabled_root = tmp_path / "disabled"
    _write_claude_hooks_dotdir(disabled_root, disable_all=True)
    errors = cs.check_claude_hooks(disabled_root)
    assert any("disableAllHooks is true" in e for e in errors)

    pack_root = tmp_path / "pack"
    write(
        pack_root,
        ".harness/policies/research/scripts/research_guard.py",
        "# stub\n",
    )
    _write_claude_hooks_dotdir(
        pack_root,
        extra_hooks={
            "PreToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": (
                                'python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" '
                                "hook pre --agent claude"
                            ),
                            "timeout": 30,
                        }
                    ],
                },
                {
                    "matcher": "WebSearch|WebFetch",
                    "hooks": [
                        {
                            "type": "command",
                            "command": (
                                'python "${CLAUDE_PROJECT_DIR}/'
                                '.harness/policies/research/scripts/research_guard.py" '
                                "--agent claude"
                            ),
                            "timeout": 30,
                        }
                    ],
                },
            ]
        },
    )
    assert cs.check_claude_hooks(pack_root) == []


@pytest.mark.parametrize("agent", ["claude", "all"])
def test_init_generated_consumer_passes_check_structure(tmp_path: Path, agent: str) -> None:
    import init

    target = tmp_path / f"consumer-{agent}"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", agent, "--profile", "1"]) == 0
    assert cs.check_all(target) == []
    assert cs.main([], root=target) == 0


def test_claude_md_enforces_24000_byte_cap(tmp_path: Path) -> None:
    import init

    target = tmp_path / "consumer-claude-cap"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", "claude", "--profile", "1"]) == 0

    claude_md = target / "CLAUDE.md"
    prefix = f"# CLAUDE.md\n\n{SECTIONS}\n\n"
    prefix_bytes = len(prefix.encode("utf-8"))
    below = prefix + "x" * (cs.AGENTS_MAX_BYTES - prefix_bytes - 2) + "\n"
    assert len(below.encode("utf-8")) == cs.AGENTS_MAX_BYTES - 1
    assert len(below.splitlines()) <= cs.AGENTS_MAX_LINES
    claude_md.write_text(below, encoding="utf-8", newline="\n")
    assert cs.check_claude_md(target) == []
    assert cs.check_all(target) == []

    at_cap = prefix + "x" * (cs.AGENTS_MAX_BYTES - prefix_bytes - 1) + "\n"
    assert len(at_cap.encode("utf-8")) == cs.AGENTS_MAX_BYTES
    assert len(at_cap.splitlines()) <= cs.AGENTS_MAX_LINES
    claude_md.write_text(at_cap, encoding="utf-8", newline="\n")
    errors = cs.check_all(target)
    assert any("CLAUDE.md" in err and "24000 bytes" in err for err in errors), errors


def test_claude_rules_reject_invalid_paths_frontmatters_and_accept_valid(tmp_path: Path) -> None:
    import init

    target = tmp_path / "consumer-claude-paths"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", "claude", "--profile", "1"]) == 0

    invalid_frontmatters = (
        "---\npaths: []\n---\n\n# Rule\n",
        "---\npaths:\n---\n\n# Rule\n",
        '---\npaths:\n  - ""\n---\n\n# Rule\n',
        '---\npaths:\n  - "   "\n---\n\n# Rule\n',
        "---\npaths:\n  - **/*.py\n---\n\n# Rule\n",
        "---\npaths: [**/*.py]\n---\n\n# Rule\n",
        "---\npaths:\n  - [a-z]*.py\n---\n\n# Rule\n",
        "---\npaths:\n  - {src,app}/**\n---\n\n# Rule\n",
    )
    valid_frontmatters = (
        '---\npaths:\n  - "**/*.py"\n---\n\n# Rule\n',
        '---\npaths:\n  - ".claude/rules/project/anti-patterns.md"\n---\n\n# Rule\n',
        '---\npaths: [".claude/rules/project/anti-patterns.md"]\n---\n\n# Rule\n',
    )

    for folder in (".claude/rules/packs", ".claude/rules/project"):
        rule_file = target / folder / "scoped-sample.md"
        rule_file.parent.mkdir(parents=True, exist_ok=True)
        for bad in invalid_frontmatters:
            rule_file.write_text(bad, encoding="utf-8", newline="\n")
            errors = cs.check_all(target)
            assert errors, f"{folder} unexpectedly accepted:\n{bad}"
            assert any("scoped-sample.md" in err for err in errors), errors
        for good in valid_frontmatters:
            rule_file.write_text(good, encoding="utf-8", newline="\n")
            assert cs.check_all(target) == [], f"{folder} rejected valid rule:\n{good}"
        rule_file.unlink()


def test_claude_agent_tool_matrix_and_case_insensitive_collision(tmp_path: Path) -> None:
    import init

    target = tmp_path / "consumer-claude-agents"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", "claude", "--profile", "1"]) == 0
    assert cs.check_all(target) == []

    agents_dir = target / ".claude" / "agents"
    researcher = agents_dir / "researcher.md"
    orig_researcher = researcher.read_text(encoding="utf-8")
    researcher.write_text(
        orig_researcher.replace("tools: Read, Grep, Glob", "tools: Read, Grep, Glob, Bash"),
        encoding="utf-8",
        newline="\n",
    )
    bad_bash = cs.check_all(target)
    assert any("researcher" in err and "Bash" in err for err in bad_bash), bad_bash

    researcher.write_text(
        orig_researcher.replace("tools: Read, Grep, Glob", "tools: Read, Write"),
        encoding="utf-8",
        newline="\n",
    )
    bad_write = cs.check_all(target)
    assert any("researcher" in err and "Write" in err for err in bad_write), bad_write
    researcher.write_text(orig_researcher, encoding="utf-8", newline="\n")

    planner = agents_dir / "planner.md"
    orig_planner = planner.read_text(encoding="utf-8")
    planner.write_text(
        orig_planner.replace(
            "tools: Read, Grep, Glob, WebSearch, WebFetch",
            "tools: Read, Grep, Glob, Edit",
        ),
        encoding="utf-8",
        newline="\n",
    )
    bad_planner = cs.check_all(target)
    assert any("planner" in err and "Edit" in err for err in bad_planner), bad_planner
    planner.write_text(orig_planner, encoding="utf-8", newline="\n")

    # Unlink first so case-insensitive filesystems (NTFS/APFS) create `PLANNER.md`
    # instead of overwriting `planner.md` while keeping the lowercase directory entry.
    planner.unlink()
    (agents_dir / "PLANNER.md").write_text(
        orig_planner.replace("name: planner", "name: PLANNER"),
        encoding="utf-8",
        newline="\n",
    )
    colliding = cs.check_all(target)
    assert any(
        "planner" in err.lower() and ("collides" in err or "allow_override" in err)
        for err in colliding
    ), colliding

    cfg_path = target / ".harness" / "config.toml"
    cfg_text = cfg_path.read_text(encoding="utf-8")
    cfg_path.write_text(
        cfg_text + '\n[agents]\nallow_override = ["planner"]\n',
        encoding="utf-8",
        newline="\n",
    )
    assert cs.check_all(target) == []


def test_claude_hooks_reject_legacy_scripts_harness_cli_in_dotdir_consumer(
    tmp_path: Path,
) -> None:
    import init

    target = tmp_path / "consumer-claude-legacy-hook"
    target.mkdir()
    assert init.main(["--target", str(target), "--agent", "claude", "--profile", "1"]) == 0
    assert cs.check_all(target) == []

    settings_path = target / ".claude" / "settings.json"
    settings_doc = json.loads(settings_path.read_text(encoding="utf-8"))
    settings_doc["hooks"]["Stop"][0]["hooks"][0]["command"] = (
        'python "${CLAUDE_PROJECT_DIR}/scripts/harness/cli.py" hook stop --agent claude'
    )
    settings_path.write_text(json.dumps(settings_doc, indent=2) + "\n", encoding="utf-8")

    errors = cs.check_all(target)
    assert any(
        ".claude/settings.json" in err and "Stop" in err and ".harness/runtime/cli.py" in err
        for err in errors
    ), errors


def _write_native_manifests(root: Path, *, version: str = "0.2.0") -> None:
    write(
        root,
        ".claude-plugin/marketplace.json",
        json.dumps(
            {
                "name": "kuara",
                "owner": {
                    "name": "Matheus Rodrigues",
                    "url": "https://github.com/MatheusR0drigues",
                },
                "metadata": {
                    "version": version,
                    "description": "Harness multi-provedor Kûara.",
                },
                "plugins": [
                    {
                        "name": "kuara",
                        "source": "./",
                        "version": version,
                        "description": "Plugin Kûara.",
                        "license": "MIT",
                        "repository": "https://github.com/dominato-labs/kuara",
                    }
                ],
            },
            indent=2,
        ),
    )
    write(
        root,
        ".claude-plugin/plugin.json",
        json.dumps(
            {
                "name": "kuara",
                "version": version,
                "description": "Plugin Kûara para Claude Code.",
                "license": "MIT",
                "repository": "https://github.com/dominato-labs/kuara",
                "homepage": "https://github.com/dominato-labs/kuara",
                "skills": "./plugin/skills",
                "agents": "./plugin/agents",
            },
            indent=2,
        ),
    )
    write(
        root,
        ".antigravity-plugin/plugin.json",
        json.dumps(
            {
                "name": "kuara",
                "displayName": "Kûara",
                "version": version,
                "description": "Plugin Kûara para Google Antigravity.",
                "license": "MIT",
                "repository": "https://github.com/dominato-labs/kuara",
                "homepage": "https://github.com/dominato-labs/kuara",
                "rules": "./plugin/rules",
                "skills": "./plugin/skills",
                "agents": "./plugin/agents",
            },
            indent=2,
        ),
    )
    write(
        root,
        "gemini-extension.json",
        json.dumps(
            {
                "name": "kuara",
                "version": version,
                "description": "Extensão Kûara para Gemini CLI.",
                "license": "MIT",
                "repository": "https://github.com/dominato-labs/kuara",
                "homepage": "https://github.com/dominato-labs/kuara",
                "contextFileName": "AGENTS.md",
            },
            indent=2,
        ),
    )

    for filename, skills in (
        (".codex-plugin/plugin.json", "./plugin/skills"),
        ("plugin/.codex-plugin/plugin.json", "./skills"),
    ):
        write(
            root,
            filename,
            json.dumps(
                {
                    "name": "kuara",
                    "version": version,
                    "description": "Plugin Kûara para Codex.",
                    "skills": skills,
                    "license": "MIT",
                    "homepage": cs.CANONICAL_REPO_URL,
                    "repository": cs.CANONICAL_REPO_URL,
                }
            ),
        )
    write(
        root,
        ".agents/plugins/marketplace.json",
        json.dumps(
            {
                "name": "kuara",
                "plugins": [
                    {
                        "name": "kuara",
                        "source": {"source": "local", "path": "./plugin"},
                        "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                    }
                ],
            },
            indent=2,
        ),
    )


def _has_mcp_servers_key(obj: object) -> bool:
    if isinstance(obj, dict):
        table = cast(dict[str, object], obj)
        for key, value in table.items():
            if key.lower() == "mcpservers" or _has_mcp_servers_key(value):
                return True
    elif isinstance(obj, list):
        for item in cast(list[object], obj):
            if _has_mcp_servers_key(item):
                return True
    return False


def test_native_root_manifests_exist_with_valid_metadata_and_no_mcp() -> None:
    expected_url = "https://github.com/dominato-labs/kuara"
    expected_owner_url = "https://github.com/MatheusR0drigues"
    expected_version = "0.19.0"
    manifest_rels = (
        ".claude-plugin/marketplace.json",
        ".claude-plugin/plugin.json",
        ".antigravity-plugin/plugin.json",
        "gemini-extension.json",
    )

    parsed: dict[str, dict[str, object]] = {}
    for rel_path in manifest_rels:
        path = cs.REPO_ROOT / rel_path
        assert path.is_file(), f"missing native manifest: {rel_path}"
        raw_text = path.read_text(encoding="utf-8")
        assert "{{" not in raw_text and "}}" not in raw_text, f"placeholder in {rel_path}"
        assert "mcp_config.json" not in raw_text.lower()
        assert ".mcp.json" not in raw_text.lower()
        data = json.loads(raw_text)
        assert isinstance(data, dict), f"{rel_path} must be JSON object"
        table = cast(dict[str, object], data)
        assert not _has_mcp_servers_key(table), f"mcpServers forbidden in {rel_path}"
        parsed[rel_path] = table

    marketplace = parsed[".claude-plugin/marketplace.json"]
    assert marketplace["name"] == "kuara"
    owner = cast(dict[str, object], marketplace["owner"])
    assert isinstance(owner["name"], str) and owner["name"].strip()
    assert owner["url"] == expected_owner_url
    metadata = cast(dict[str, object], marketplace["metadata"])
    assert metadata["version"] == expected_version
    assert isinstance(metadata["description"], str) and metadata["description"].strip()
    plugins = cast(list[dict[str, object]], marketplace["plugins"])
    assert len(plugins) >= 1
    assert plugins[0]["name"] == "kuara"
    assert plugins[0]["source"] == "./"
    assert plugins[0]["version"] == expected_version
    assert plugins[0]["license"] == "MIT"
    assert plugins[0]["repository"] == expected_url

    claude_manifest = parsed[".claude-plugin/plugin.json"]
    assert claude_manifest["name"] == "kuara"
    assert claude_manifest["version"] == expected_version
    assert claude_manifest["license"] == "MIT"
    assert claude_manifest["repository"] == expected_url
    assert claude_manifest["homepage"] == expected_url
    assert claude_manifest["skills"] == "./plugin/skills"
    assert claude_manifest["agents"] == "./plugin/agents"

    ag_manifest = parsed[".antigravity-plugin/plugin.json"]
    assert ag_manifest["name"] == "kuara"
    assert isinstance(ag_manifest["displayName"], str) and ag_manifest["displayName"].strip()
    assert ag_manifest["version"] == expected_version
    assert ag_manifest["license"] == "MIT"
    assert ag_manifest["repository"] == expected_url
    assert ag_manifest["homepage"] == expected_url
    assert ag_manifest["rules"] == "./plugin/rules"
    assert ag_manifest["skills"] == "./plugin/skills"
    assert ag_manifest["agents"] == "./plugin/agents"

    gemini_manifest = parsed["gemini-extension.json"]
    assert gemini_manifest["name"] == "kuara"
    assert gemini_manifest["version"] == expected_version
    assert gemini_manifest["license"] == "MIT"
    assert gemini_manifest["repository"] == expected_url
    assert gemini_manifest["homepage"] == expected_url
    assert gemini_manifest["contextFileName"] == "AGENTS.md"

    assert cs.check_native_manifests(cs.REPO_ROOT) == []


def test_check_native_manifests_rejects_missing_fields_mcp_and_leaks(tmp_path: Path) -> None:
    root = make_plugin(tmp_path / "valid")
    write(
        root,
        "plugin/plugin.json",
        json.dumps(
            {
                "name": "kuara",
                "displayName": "Kûara",
                "version": "0.2.0",
                "description": "d",
            }
        ),
    )
    _write_native_manifests(root, version="0.2.0")
    assert cs.check_native_manifests(root) == []

    leak_rel_paths = {p.relative_to(root).as_posix() for p in cs.leak_files(root)}
    assert {
        ".claude-plugin/marketplace.json",
        ".claude-plugin/plugin.json",
        ".antigravity-plugin/plugin.json",
        "gemini-extension.json",
    } <= leak_rel_paths

    # 1) Invalid JSON
    bad_json = make_plugin(tmp_path / "bad_json")
    _write_native_manifests(bad_json, version="0.1.0")
    write(bad_json, "gemini-extension.json", "{")
    json_errors = cs.check_native_manifests(bad_json)
    assert any("gemini-extension.json" in e and "valid JSON" in e for e in json_errors), json_errors

    # 2) Missing required fields
    missing_field = make_plugin(tmp_path / "missing_field")
    _write_native_manifests(missing_field, version="0.1.0")
    write(
        missing_field,
        ".claude-plugin/plugin.json",
        json.dumps(
            {
                "name": "kuara",
                "version": "0.1.0",
                "description": "Plugin",
                "license": "MIT",
                "repository": "https://github.com/dominato-labs/kuara",
                "homepage": "https://github.com/dominato-labs/kuara",
            }
        ),
    )
    missing_errors = cs.check_native_manifests(missing_field)
    assert any(".claude-plugin/plugin.json" in e and "skills" in e for e in missing_errors), (
        missing_errors
    )

    # 3) Nested mcpServers at depth
    nested_mcp = make_plugin(tmp_path / "nested_mcp")
    _write_native_manifests(nested_mcp, version="0.1.0")
    mp_doc = json.loads(
        (nested_mcp / ".claude-plugin/marketplace.json").read_text(encoding="utf-8")
    )
    mp_doc["plugins"][0]["mcpServers"] = {"rogue": {"command": "npx"}}
    write(nested_mcp, ".claude-plugin/marketplace.json", json.dumps(mp_doc))
    mcp_errors = cs.check_native_manifests(nested_mcp)
    assert any("mcpServers" in e for e in mcp_errors), mcp_errors

    # 4) Invalid canonical URL + leak detection
    bad_url = make_plugin(tmp_path / "bad_url")
    _write_native_manifests(bad_url, version="0.1.0")
    write(
        bad_url,
        ".antigravity-plugin/plugin.json",
        json.dumps(
            {
                "name": "kuara",
                "displayName": "Kûara",
                "version": "0.1.0",
                "description": "Desc com {{placeholder}}",
                "license": "MIT",
                "repository": "https://example.com/rogue",
                "homepage": "https://github.com/dominato-labs/kuara",
                "rules": "./plugin/rules",
                "skills": "./plugin/skills",
                "agents": "./plugin/agents",
            }
        ),
    )
    url_errors = cs.check_native_manifests(bad_url)
    assert any(".antigravity-plugin/plugin.json" in e and "repository" in e for e in url_errors), (
        url_errors
    )
    leak_errors = cs.check_leaks(bad_url)
    assert any(".antigravity-plugin/plugin.json" in e for e in leak_errors), leak_errors


# --- Fatia 5: check_hooks dual-mode e paridade .harness/project/ (P1.2 + ARCH-01) ---


def test_check_hooks_accepts_thin_repo_vendored_and_plugin_root(tmp_path: Path) -> None:
    def _write_ag_hooks(root: Path, cmd_tpl: str) -> None:
        doc: dict[str, object] = {}
        for group, event, cli_event in (
            ("harness-guards", "PreToolUse", "pre"),
            ("harness-post", "PostToolUse", "post"),
            ("harness-session-start", "SessionStart", "session-start"),
            ("harness-stop", "Stop", "stop"),
        ):
            handler: dict[str, object] = {
                "type": "command",
                "command": cmd_tpl.format(cli_event=cli_event),
                "timeout": 30,
            }
            entry: object = (
                {"matcher": "", "hooks": [handler]} if event in cs.TOOL_EVENTS else handler
            )
            doc[group] = {event: [entry]}
        write(root, ".agents/hooks.json", json.dumps(doc, indent=2))

    def _write_cl_hooks(
        root: Path, cmd_tpl: str, *, extra_pre: dict[str, object] | None = None
    ) -> None:
        hooks: dict[str, object] = {
            "PreToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": cmd_tpl.replace("{cli_event}", "pre"),
                            "timeout": 30,
                        }
                    ],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": cmd_tpl.replace("{cli_event}", "post"),
                            "timeout": 60,
                        }
                    ],
                }
            ],
            "SessionStart": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": cmd_tpl.replace("{cli_event}", "session-start"),
                            "timeout": 30,
                        }
                    ]
                }
            ],
            "Stop": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": cmd_tpl.replace("{cli_event}", "stop"),
                            "timeout": 300,
                        }
                    ]
                }
            ],
            "PreCompact": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": cmd_tpl.replace("{cli_event}", "pre-compact"),
                            "timeout": 30,
                        }
                    ]
                }
            ],
            "InstructionsLoaded": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": cmd_tpl.replace("{cli_event}", "instructions-loaded"),
                            "timeout": 15,
                        }
                    ]
                }
            ],
        }
        if extra_pre is not None:
            cast(list[object], hooks["PreToolUse"]).append(extra_pre)
        write(root, ".claude/settings.json", json.dumps({"hooks": hooks}, indent=2))

    # 1) Antigravity Thin-Repo
    ag_thin = tmp_path / "ag_thin"
    write(ag_thin, ".harness/config.toml", '[project]\nname = "ag-thin"\n')
    _write_ag_hooks(ag_thin, "kuara hook {cli_event} --agent antigravity")
    assert cs.check_hooks(ag_thin) == []

    # 2) Antigravity rejects double quotes even on kuara hook
    ag_quoted = tmp_path / "ag_quoted"
    write(ag_quoted, ".harness/config.toml", '[project]\nname = "ag-quoted"\n')
    _write_ag_hooks(ag_quoted, 'kuara hook "{cli_event}" --agent antigravity')
    quoted_errors = cs.check_hooks(ag_quoted)
    assert any("double quotes" in e for e in quoted_errors), quoted_errors

    # 3) Antigravity --vendored
    ag_vendored = tmp_path / "ag_vendored"
    _write_dotdir_hooks(ag_vendored)
    assert cs.check_hooks(ag_vendored) == []

    # 4) Claude Thin-Repo + pack hook (CLAUDE_PACK_HOOK_COMMAND_RE)
    cl_thin = tmp_path / "cl_thin"
    write(
        cl_thin,
        ".harness/config.toml",
        '[project]\nname = "cl-thin"\nproviders = ["claude"]\n',
    )
    write(cl_thin, ".harness/policies/research/scripts/research_guard.py", "# stub\n")
    _write_cl_hooks(
        cl_thin,
        "kuara hook {cli_event} --agent claude",
        extra_pre={
            "matcher": "WebSearch|WebFetch",
            "hooks": [
                {
                    "type": "command",
                    "command": (
                        'python "${CLAUDE_PROJECT_DIR}/'
                        '.harness/policies/research/scripts/research_guard.py" --agent claude'
                    ),
                    "timeout": 30,
                }
            ],
        },
    )
    assert cs.check_hooks(cl_thin) == []

    # 5) Claude Plugin Root (${CLAUDE_PLUGIN_ROOT})
    cl_plugin = tmp_path / "cl_plugin"
    write(
        cl_plugin,
        ".harness/config.toml",
        '[project]\nname = "cl-plugin"\nproviders = ["claude"]\n',
    )
    _write_cl_hooks(
        cl_plugin,
        'python "${CLAUDE_PLUGIN_ROOT}/scripts/harness/cli.py" hook {cli_event} --agent claude',
    )
    assert cs.check_hooks(cl_plugin) == []

    # 6) Claude --vendored
    cl_vendored = tmp_path / "cl_vendored"
    _write_claude_hooks_dotdir(cl_vendored)
    assert cs.check_hooks(cl_vendored) == []


def test_check_project_rules_parity_detects_mirror_drift(tmp_path: Path) -> None:
    # Backward compat: without .harness/project/ returns []
    legacy = tmp_path / "legacy"
    write(legacy, ".agents/rules/product.md", "---\ntrigger: always_on\n---\n\n# Legado\n")
    assert cs.check_project_rules_parity(legacy) == []

    # Matching canonical and mirror (CRLF vs LF normalized)
    synced = tmp_path / "synced"
    write(synced, "AGENTS.md", f"# AGENTS.md\n\n{SECTIONS}\n")
    write(synced, ".harness/config.toml", '[project]\nname = "synced"\n')
    write(
        synced,
        ".harness/project/product.md",
        "# Produto\n\nEscopo oficial.\n",
    )
    write(
        synced,
        ".agents/rules/product.md",
        "---\ntrigger: always_on\ndescription: Produto\n---\r\n\r\n"
        "# Produto\r\n\r\nEscopo oficial.\r\n",
    )
    assert cs.check_project_rules_parity(synced) == []

    # Drift detected with diagnostic mentioning both files
    write(
        synced,
        ".agents/rules/product.md",
        "---\ntrigger: always_on\ndescription: Produto\n---\n\n# Produto\n\nDivergente.\n",
    )
    parity_errors = cs.check_project_rules_parity(synced)
    assert parity_errors == [
        ".agents/rules/product.md: body differs from canonical "
        ".harness/project/product.md (sync both files)"
    ]
    assert any(".harness/project/product.md" in e for e in cs.check_all(synced))


def test_catalog_doc_lists_all_10_python_gates() -> None:
    import tomllib

    python_pack = config.load_pack(cs.REPO_ROOT, "python")
    expected_gates = [gate.name for gate in python_pack.gates]
    assert len(expected_gates) == 10
    assert "py-alembic" in expected_gates
    assert "py-code-hygiene" in expected_gates

    catalog_text = (cs.REPO_ROOT / "docs" / "CATALOG.md").read_text(encoding="utf-8")
    python_row = next(
        (line for line in catalog_text.splitlines() if line.startswith("| `python` |")),
        "",
    )
    assert python_row, "docs/CATALOG.md must contain a row for `python`"
    cells = [cell.strip() for cell in python_row.strip("|").split("|")]
    assert len(cells) >= 5
    listed_gates = re.findall(r"`([a-z0-9-]+)`", cells[4])
    assert len(listed_gates) == 10
    assert set(listed_gates) == set(expected_gates)
    assert "py-alembic" in listed_gates
    assert "py-code-hygiene" in listed_gates

    # Verify tomllib still parses pack.toml cleanly for gate count consistency
    raw_pack = tomllib.loads(
        (cs.REPO_ROOT / "harness" / "packs" / "python" / "pack.toml").read_text(encoding="utf-8")
    )
    assert len(cast(list[object], raw_pack["gates"])) == 10


def test_readme_references_rules_github_md() -> None:
    readme_text = (cs.REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "rules/github.md" in readme_text
    assert "github-ci.md" not in readme_text


def test_adr_0007_exists_and_invariants_preserved() -> None:
    import tomllib

    adr_matches = sorted((cs.REPO_ROOT / "docs" / "adr").glob("0007-*.md"))
    assert len(adr_matches) == 1, f"Expected a single docs/adr/0007-*.md, found: {adr_matches}"
    adr_text = adr_matches[0].read_text(encoding="utf-8")
    assert "# ADR-0007" in adr_text
    assert "Status: Accepted" in adr_text

    skills = sorted((cs.REPO_ROOT / "plugin" / "skills").glob("*/SKILL.md"))
    assert len(skills) == 55

    core_toml = tomllib.loads((cs.REPO_ROOT / "harness" / "core.toml").read_text(encoding="utf-8"))
    controls = cast(dict[str, object], core_toml["controls"])
    required_guards = cast(list[str], controls["required_guards"])
    assert len(required_guards) == 10

    hooks_doc = cast(
        dict[str, object],
        json.loads((cs.REPO_ROOT / ".agents" / "hooks.json").read_text(encoding="utf-8")),
    )
    assert len(hooks_doc) == 4

    pyproject = tomllib.loads((cs.REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = cast(dict[str, object], pyproject["project"])
    assert project["dependencies"] == []


# --- Fatia 5: Orçamento Agregado (CTX-01), Polaridade (CTX-02) e AAIF/skills-ref (CTX-03) ---


def _write_hot_warm_base(root: Path, *, extra_bytes: int = 0) -> None:
    files = (
        "harness/templates/AGENTS.md",
        "plugin/rules/ai-security.md",
        "plugin/rules/behavior.md",
        "plugin/rules/security.md",
        "plugin/rules/testing.md",
        "harness/templates/product.md",
        "harness/templates/tech.md",
        "harness/templates/structure.md",
        "harness/templates/anti-patterns.md",
    )
    base_chunk = "# Regra\n\nConteudo.\n"
    for rel_path in files[:-1]:
        write(root, rel_path, base_chunk)
    used = len(base_chunk.encode("utf-8")) * (len(files) - 1)
    target_last = cs.CONTEXT_HOT_WARM_MAX_BYTES + extra_bytes - used
    assert target_last > 0
    # Use CRLF on disk to verify LF normalization ignores CR bytes.
    last_path = root / files[-1]
    last_path.parent.mkdir(parents=True, exist_ok=True)
    last_path.write_bytes(("x" * (target_last - 1) + "\r\n").encode("utf-8"))


def test_context_budget_base_hot_warm_passes_and_rejects_overflow(tmp_path: Path) -> None:
    under = tmp_path / "at_limit"
    _write_hot_warm_base(under, extra_bytes=0)
    assert cs.check_context_budget(under) == []

    over = tmp_path / "over_limit"
    _write_hot_warm_base(over, extra_bytes=1)
    errors = cs.check_context_budget(over)
    assert len(errors) == 1
    assert "48001" in errors[0]
    assert "48000" in errors[0]


def test_context_budget_profile_frontmatters_passes_and_rejects_overflow(tmp_path: Path) -> None:
    def _build_profile_repo(root: Path, *, extra_desc_len: int) -> None:
        make_plugin(root)
        for slug in sorted(cs.CORE_SKILL_NAMES - {"spec-driven"}):
            write(
                root,
                f"plugin/skills/{slug}/SKILL.md",
                SKILL.format(name=slug, description=LONG_DESCRIPTION),
            )
        write(
            root,
            "plugin/skills/repo-map/SKILL.md",
            SKILL.format(name="repo-map", description=LONG_DESCRIPTION),
        )
        write(
            root,
            "plugin/skills/pr-impact-analysis/SKILL.md",
            SKILL.format(name="pr-impact-analysis", description=LONG_DESCRIPTION),
        )
        huge_desc = "Nao use fora do escopo. " + ("a" * extra_desc_len)
        write(
            root,
            "plugin/skills/create-specialist/SKILL.md",
            SKILL.format(name="create-specialist", description=huge_desc),
        )
        catalog = [
            '[profiles.1]\nname = "essential"\ndescription = "Minimo"\nskills = []',
            '[profiles.2]\nname = "standard"\ndescription = "Padrao"\n'
            'skills = ["repo-map", "pr-impact-analysis"]',
            '[profiles.3]\nname = "platform"\ndescription = "Plataforma"\n'
            'skills = ["repo-map", "pr-impact-analysis", "create-specialist"]',
            *[f'[skills.{slug}]\nregime = "core"' for slug in sorted(cs.CORE_SKILL_NAMES)],
            '[skills.repo-map]\nregime = "profile"',
            '[skills.pr-impact-analysis]\nregime = "profile"',
            '[skills.create-specialist]\nregime = "profile"',
        ]
        write(root, "harness/catalog.toml", "\n\n".join(catalog) + "\n")

    ok_root = tmp_path / "ok"
    _build_profile_repo(ok_root, extra_desc_len=100)
    assert cs.check_context_budget(ok_root) == []

    over_root = tmp_path / "over"
    _build_profile_repo(over_root, extra_desc_len=6_000)
    errors = cs.check_context_budget(over_root)
    assert any("profile 3" in err and "6500" in err for err in errors), errors


def test_context_budget_consumer_skills_rejects_frontmatter_overflow(tmp_path: Path) -> None:
    def _seed_skill_dir(root: Path, base_rel: str, count: int, desc_len: int) -> None:
        desc = "Nao use fora do escopo. " + ("b" * desc_len)
        for idx in range(count):
            slug = f"skill-{idx:02d}"
            write(root, f"{base_rel}/{slug}/SKILL.md", SKILL.format(name=slug, description=desc))

    # Both .agents/skills and .claude/skills under 6500 B individually (even > 6500 B combined) pass
    split_ok = tmp_path / "split_ok"
    _seed_skill_dir(split_ok, ".agents/skills", 6, 600)
    _seed_skill_dir(split_ok, ".claude/skills", 6, 600)
    assert cs.check_context_budget(split_ok) == []

    # Overflow only in .agents/skills/ fails naming .agents/skills/
    agents_over = tmp_path / "agents_over"
    _seed_skill_dir(agents_over, ".agents/skills", 10, 650)
    _seed_skill_dir(agents_over, ".claude/skills", 2, 100)
    ag_errors = cs.check_context_budget(agents_over)
    assert len(ag_errors) == 1
    assert ".agents/skills/" in ag_errors[0]
    assert "6500" in ag_errors[0]

    # Overflow only in .claude/skills/ fails naming .claude/skills/
    claude_over = tmp_path / "claude_over"
    _seed_skill_dir(claude_over, ".agents/skills", 2, 100)
    _seed_skill_dir(claude_over, ".claude/skills", 10, 650)
    cl_errors = cs.check_context_budget(claude_over)
    assert len(cl_errors) == 1
    assert ".claude/skills/" in cl_errors[0]
    assert "6500" in cl_errors[0]


def _seed_exact_frontmatter_dir(root: Path, base_rel: str, total_bytes: int) -> None:
    remaining = total_bytes
    idx = 0
    while remaining > 0:
        slug = f"skill-{idx:02d}"
        header = f"---\nname: {slug}\ndescription: "
        footer = "\n---\n"
        overhead = len(header.encode("utf-8")) + len(footer.encode("utf-8"))
        chunk_bytes = remaining if remaining <= 1_000 else 500
        desc_len = chunk_bytes - overhead
        assert desc_len >= 1
        desc = "x" * desc_len
        write(
            root,
            f"{base_rel}/{slug}/SKILL.md",
            f"{header}{desc}{footer}\n# Skill\n\n## Quando NÃO usar\n\n- Fora deste escopo.\n",
        )
        remaining -= chunk_bytes
        idx += 1


@pytest.mark.parametrize(
    ("config_rel", "profile", "expected_limit"),
    [
        (".harness/config.toml", 1, 6_500),
        (".harness/config.toml", 2, 9_500),
        (".harness/config.toml", 3, 14_500),
        ("harness.toml", 1, 6_500),
        ("harness.toml", 2, 9_500),
        ("harness.toml", 3, 14_500),
    ],
)
def test_context_budget_consumer_scales_by_profile(
    tmp_path: Path, config_rel: str, profile: int, expected_limit: int
) -> None:
    cfg = f"[project]\nprofile = {profile}\n"

    # Both directories exactly at expected_limit simultaneously pass (measured independently).
    at_limit = tmp_path / "at_limit"
    write(at_limit, config_rel, cfg)
    _seed_exact_frontmatter_dir(at_limit, ".agents/skills", expected_limit)
    _seed_exact_frontmatter_dir(at_limit, ".claude/skills", expected_limit)
    assert cs.check_context_budget(at_limit) == []

    # +1 byte overflow only in .agents/skills/.
    agents_over = tmp_path / "agents_over"
    write(agents_over, config_rel, cfg)
    _seed_exact_frontmatter_dir(agents_over, ".agents/skills", expected_limit + 1)
    _seed_exact_frontmatter_dir(agents_over, ".claude/skills", expected_limit)
    ag_errors = cs.check_context_budget(agents_over)
    assert len(ag_errors) == 1
    assert ".agents/skills/" in ag_errors[0]
    assert str(expected_limit + 1) in ag_errors[0]
    assert str(expected_limit) in ag_errors[0]
    assert f"profile {profile}" in ag_errors[0]

    # +1 byte overflow only in .claude/skills/.
    claude_over = tmp_path / "claude_over"
    write(claude_over, config_rel, cfg)
    _seed_exact_frontmatter_dir(claude_over, ".agents/skills", expected_limit)
    _seed_exact_frontmatter_dir(claude_over, ".claude/skills", expected_limit + 1)
    cl_errors = cs.check_context_budget(claude_over)
    assert len(cl_errors) == 1
    assert ".claude/skills/" in cl_errors[0]
    assert str(expected_limit + 1) in cl_errors[0]
    assert str(expected_limit) in cl_errors[0]
    assert f"profile {profile}" in cl_errors[0]


def test_context_budget_consumer_profile_fail_closed_and_precedence(tmp_path: Path) -> None:
    def _assert_fail_closed_to_profile_1(case_root: Path) -> None:
        _seed_exact_frontmatter_dir(case_root, ".agents/skills", 6_500)
        assert cs.check_context_budget(case_root) == []

        over_root = case_root.parent / f"{case_root.name}_over"
        for child in case_root.iterdir():
            target = over_root / child.name
            target.parent.mkdir(parents=True, exist_ok=True)
            if child.is_symlink():
                target.symlink_to(child.readlink())
            elif child.name == ".agents":
                continue
            elif child.is_dir():
                target.mkdir()
                for sub in child.iterdir():
                    (target / sub.name).write_bytes(sub.read_bytes())
            else:
                target.write_bytes(child.read_bytes())
        _seed_exact_frontmatter_dir(over_root, ".agents/skills", 6_501)
        errors = cs.check_context_budget(over_root)
        assert len(errors) == 1, f"{case_root.name}: {errors}"
        assert ".agents/skills/" in errors[0]
        assert "6501" in errors[0]
        assert "6500" in errors[0]
        assert "profile 1" in errors[0]

    # Missing manifest.
    missing = tmp_path / "missing"
    missing.mkdir()
    _assert_fail_closed_to_profile_1(missing)

    # [project] without profile key, invalid types/values, and malformed TOML.
    invalid_configs = {
        "no_profile_key": "[project]\nname = 'demo'\n",
        "bool_true": "[project]\nprofile = true\n",
        "str_value": '[project]\nprofile = "2"\n',
        "zero": "[project]\nprofile = 0\n",
        "four": "[project]\nprofile = 4\n",
        "malformed_toml": "[project\nprofile = 3\n",
    }
    for name, content in invalid_configs.items():
        case = tmp_path / name
        write(case, ".harness/config.toml", content)
        _assert_fail_closed_to_profile_1(case)

    # Symlink on config file pointing outside repo root.
    external_cfg = tmp_path / "external_config.toml"
    external_cfg.write_text("[project]\nprofile = 3\n", encoding="utf-8")
    symlink_file = tmp_path / "symlink_file"
    symlink_file.mkdir()
    (symlink_file / "harness.toml").symlink_to(external_cfg)
    _assert_fail_closed_to_profile_1(symlink_file)

    # Symlink on intermediate .harness/ directory pointing outside repo root.
    external_dir = tmp_path / "external_harness"
    write(external_dir, "config.toml", "[project]\nprofile = 3\n")
    symlink_dir = tmp_path / "symlink_dir"
    symlink_dir.mkdir()
    (symlink_dir / ".harness").symlink_to(external_dir)
    _assert_fail_closed_to_profile_1(symlink_dir)

    # Precedence: .harness/config.toml (profile 3) overrides harness.toml (profile 1).
    dotdir_wins_high = tmp_path / "dotdir_wins_high"
    write(dotdir_wins_high, ".harness/config.toml", "[project]\nprofile = 3\n")
    write(dotdir_wins_high, "harness.toml", "[project]\nprofile = 1\n")
    _seed_exact_frontmatter_dir(dotdir_wins_high, ".agents/skills", 14_500)
    assert cs.check_context_budget(dotdir_wins_high) == []

    # Precedence: .harness/config.toml (profile 1) overrides harness.toml (profile 3).
    dotdir_wins_low = tmp_path / "dotdir_wins_low"
    write(dotdir_wins_low, ".harness/config.toml", "[project]\nprofile = 1\n")
    write(dotdir_wins_low, "harness.toml", "[project]\nprofile = 3\n")
    _seed_exact_frontmatter_dir(dotdir_wins_low, ".agents/skills", 6_501)
    prec_errors = cs.check_context_budget(dotdir_wins_low)
    assert len(prec_errors) == 1
    assert "6500" in prec_errors[0]
    assert "profile 1" in prec_errors[0]


def test_databricks_rule_rejects_python_glob_regression(tmp_path: Path) -> None:
    assert cs.check_context_budget(cs.REPO_ROOT) == []

    bad = tmp_path / "bad_databricks"
    write(
        bad,
        "harness/packs-contrib/databricks/rules/databricks.md",
        '---\ntrigger: glob\nglobs: "databricks.yml, **/*.py, **/*.sql"\n---\n\n# Databricks\n',
    )
    errors = cs.check_context_budget(bad)
    assert len(errors) == 1
    assert "databricks.md" in errors[0]
    assert "**/*.py" in errors[0]


def test_skill_missing_negative_polarity_is_reported(tmp_path: Path) -> None:
    no_desc_polarity = (
        "---\n"
        "name: demo\n"
        "description: Executa validacao deterministica de contratos de dados.\n"
        "---\n\n"
        "# Demo\n\n"
        "## Quando NÃO usar\n\n"
        "- Fora deste escopo.\n"
    )
    no_body_polarity = (
        "---\n"
        "name: demo\n"
        "description: Valida contratos. Nao use para scripts genericos.\n"
        "---\n\n"
        "# Demo\n\n"
        "## Uso\n\n"
        "- Execute sempre.\n"
    )

    ag_desc = tmp_path / "ag_desc"
    write(ag_desc, ".agents/skills/demo/SKILL.md", no_desc_polarity)
    assert any("demo" in err and "description" in err for err in cs.check_skills(ag_desc))

    cl_body = tmp_path / "cl_body"
    write(cl_body, ".claude/skills/demo/SKILL.md", no_body_polarity)
    assert any("demo" in err and "body" in err for err in cs.check_claude_skills(cl_body))

    pl_desc = make_plugin(tmp_path / "pl_desc")
    write(
        pl_desc,
        "plugin/skills/spec-driven/SKILL.md",
        no_desc_polarity.replace("name: demo", "name: spec-driven"),
    )
    assert any("spec-driven" in err and "description" in err for err in cs.check_plugin(pl_desc))


def test_skill_aaif_limits_and_allowed_keys(tmp_path: Path) -> None:
    assert cs.SKILL_MAX_BYTES == 5_000
    assert cs.COMPATIBILITY_MAX == 500
    expected_allowed_keys = frozenset(
        {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
    )
    assert expected_allowed_keys == cs.AAIF_ALLOWED_FRONTMATTER_KEYS

    # 1) Exact 5000 B LF passes; 5001 B LF fails (with CRLF ignored)
    header = (
        "---\n"
        "name: demo\n"
        f"description: {LONG_DESCRIPTION}\n"
        "---\n\n"
        "# Demo\n\n"
        "## Quando NÃO usar\n\n"
        "- Fora de escopo.\n\n"
    )
    exact_pad = cs.SKILL_MAX_BYTES - len(header.encode("utf-8"))
    exact_root = tmp_path / "exact_5000"
    exact_file = exact_root / ".agents" / "skills" / "demo" / "SKILL.md"
    exact_file.parent.mkdir(parents=True)
    exact_file.write_bytes((header + ("z" * (exact_pad - 1)) + "\r\n").encode("utf-8"))
    assert cs.check_skills(exact_root) == []

    over_root = tmp_path / "over_5000"
    write(over_root, ".agents/skills/demo/SKILL.md", header + ("z" * (exact_pad + 1)))
    over_errors = cs.check_skills(over_root)
    assert any("5001" in err and "5000" in err for err in over_errors), over_errors

    # 2) Disallowed frontmatter key fails
    bad_key_root = tmp_path / "bad_key"
    write(
        bad_key_root,
        ".agents/skills/demo/SKILL.md",
        "---\n"
        "name: demo\n"
        f"description: {LONG_DESCRIPTION}\n"
        "author: someone\n"
        "---\n\n"
        "## Quando NÃO usar\n\n- Nao use fora.\n",
    )
    key_errors = cs.check_skills(bad_key_root)
    assert any("author" in err for err in key_errors), key_errors

    # 3) compatibility > 500 chars fails, == 500 passes
    compat_ok = tmp_path / "compat_ok"
    write(
        compat_ok,
        ".agents/skills/demo/SKILL.md",
        "---\n"
        "name: demo\n"
        f"description: {LONG_DESCRIPTION}\n"
        f"compatibility: {'c' * 500}\n"
        "---\n\n"
        "## Quando NÃO usar\n\n- Nao use fora.\n",
    )
    assert cs.check_skills(compat_ok) == []

    compat_over = tmp_path / "compat_over"
    write(
        compat_over,
        ".agents/skills/demo/SKILL.md",
        "---\n"
        "name: demo\n"
        f"description: {LONG_DESCRIPTION}\n"
        f"compatibility: {'c' * 501}\n"
        "---\n\n"
        "## Quando NÃO usar\n\n- Nao use fora.\n",
    )
    compat_errors = cs.check_skills(compat_over)
    assert any("compatibility" in err and "500" in err for err in compat_errors), compat_errors

    # 4) Broken link in references/*.md fails in _check_plugin_skills / check_plugin
    broken_ref_root = make_plugin(tmp_path / "broken_ref")
    write(
        broken_ref_root,
        "plugin/skills/spec-driven/references/guia.md",
        "# Guia\n\nVeja [ausente](../../scripts/ghost.py) e [quebrado](../missing.md).\n",
    )
    ref_errors = cs.check_plugin(broken_ref_root)
    assert any("references/guia.md" in err and "ghost.py" in err for err in ref_errors), ref_errors
    assert any("references/guia.md" in err and "missing.md" in err for err in ref_errors), (
        ref_errors
    )


def test_skills_ref_prefer_binary_and_fallback_stdlib(tmp_path: Path) -> None:
    folder = tmp_path / "demo"
    write(
        tmp_path,
        "demo/SKILL.md",
        SKILL.format(name="demo", description=LONG_DESCRIPTION),
    )
    raw_lf_bytes = len((folder / "SKILL.md").read_bytes().replace(b"\r\n", b"\n"))
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    meta = cs.parse_front_matter(text)
    assert meta is not None
    body = cs.body_of(text)

    # 1) Binary absent -> fallback stdlib OK
    assert cs.resolve_skills_ref_binary(which=lambda _name: None) is None
    assert (
        cs.validate_skill_aaif(
            folder,
            meta,
            body,
            raw_lf_bytes=raw_lf_bytes,
            which=lambda _name: None,
        )
        == []
    )

    # 2) Binary present returning 0 -> OK and verified safe argv/flags
    calls: list[tuple[list[str], dict[str, object]]] = []

    def ok_runner(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout="OK\n", stderr="")

    assert (
        cs.validate_skill_aaif(
            folder,
            meta,
            body,
            raw_lf_bytes=raw_lf_bytes,
            which=lambda name: "/usr/local/bin/skills-ref" if name == "skills-ref" else None,
            runner=ok_runner,
        )
        == []
    )
    assert len(calls) == 1
    assert calls[0][0] == ["/usr/local/bin/skills-ref", "validate", str(folder)]
    assert calls[0][1]["shell"] is False
    assert calls[0][1]["timeout"] == 30
    assert calls[0][1]["capture_output"] is True
    assert calls[0][1]["text"] is True
    assert calls[0][1]["check"] is False

    # 3) Binary returning 1 -> reports error with slug
    def fail_runner(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=argv, returncode=1, stdout="", stderr="invalid frontmatter"
        )

    fail_errors = cs.validate_skill_aaif(
        folder,
        meta,
        body,
        raw_lf_bytes=raw_lf_bytes,
        which=lambda _name: "/usr/local/bin/skills-ref",
        runner=fail_runner,
    )
    assert len(fail_errors) == 1
    assert "demo" in fail_errors[0]
    assert "invalid frontmatter" in fail_errors[0]

    # 4) subprocess.TimeoutExpired -> reports error with slug without crashing
    def timeout_runner(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=argv, timeout=30)

    timeout_errors = cs.validate_skill_aaif(
        folder,
        meta,
        body,
        raw_lf_bytes=raw_lf_bytes,
        which=lambda _name: "/usr/local/bin/skills-ref",
        runner=timeout_runner,
    )
    assert len(timeout_errors) == 1
    assert "demo" in timeout_errors[0]
    assert "timed out" in timeout_errors[0].lower() or "timeout" in timeout_errors[0].lower()


# --- Fatia 6: Camada fria docs/solutions/ (P3.3) ---


def test_docs_solutions_structure_is_valid() -> None:
    solutions_dir = cs.REPO_ROOT / "docs" / "solutions"
    readme_path = solutions_dir / "README.md"
    template_path = solutions_dir / "_template.md"

    assert readme_path.is_file(), "docs/solutions/README.md is missing"
    assert template_path.is_file(), "docs/solutions/_template.md is missing"

    readme_text = readme_path.read_text(encoding="utf-8")
    template_text = template_path.read_text(encoding="utf-8")

    assert "AAAA-MM-DD" in readme_text
    assert "researcher" in readme_text
    assert "planner" in readme_text
    assert "PII" in readme_text
    assert "segredo" in readme_text.lower()

    for heading in ("Sintoma", "Causa Raiz", "Solução Aplicada", "Verificação", "Prevenção"):
        assert heading in template_text, f"docs/solutions/_template.md missing `{heading}`"

    assert cs.check_references(cs.REPO_ROOT) == []
    assert cs.check_all(cs.REPO_ROOT) == []


def test_codex_paths_are_supported_migration_guidance() -> None:
    assert cs.find_line_leaks("Conferir .codex/hooks.json") == []


def test_native_manifests_codex_share_release_without_hooks_or_mcp(tmp_path: Path) -> None:
    codex_manifests = (
        ".codex-plugin/plugin.json",
        "plugin/.codex-plugin/plugin.json",
        ".agents/plugins/marketplace.json",
    )
    source = cs.REPO_ROOT
    for name in codex_manifests:
        assert (source / name).is_file()
    assert cs.check_native_manifests(source) == []

    for name in (*cs.NATIVE_MANIFEST_FILES, "plugin/plugin.json"):
        write(tmp_path, name, (source / name).read_text(encoding="utf-8"))
    for name in codex_manifests[:2]:
        plugin_doc = json.loads((tmp_path / name).read_bytes())
        assert plugin_doc["version"] == "0.19.0"
    market_path = codex_manifests[2]
    catalog = json.loads((tmp_path / market_path).read_bytes())
    assert catalog["plugins"][0]["source"] == {"source": "local", "path": "./plugin"}
    catalog["plugins"][0]["source"]["path"] = "./"
    catalog["plugins"][0]["hooks"] = []
    catalog["plugins"][0]["mcpServers"] = {}
    write(tmp_path, market_path, json.dumps(catalog))
    errors = cs.check_native_manifests(tmp_path)
    for needle in ("./plugin", "hooks", "mcpServers"):
        assert any(market_path in error and needle in error for error in errors)


def test_codex_execpolicy_validates_native_rule_examples(tmp_path: Path) -> None:
    source = (cs.REPO_ROOT / "harness/templates/kuara.codex.rules").read_text(encoding="utf-8")
    path = tmp_path / "kuara.rules"
    path.write_text(source.replace('match = ["gh pr create --title feat"', 'match = ["gh pr list"'))
    assert any("match" in error for error in cs.check_codex_execpolicy(path, tmp_path))


def test_codex_guidance_counts_hidden_project_directories(tmp_path: Path) -> None:
    import init

    assert init.main(["--target", str(tmp_path), "--agent", "codex"]) == 0
    path = tmp_path / ".workspace/AGENTS.md"
    path.parent.mkdir()
    path.write_text("A" * 32768)
    assert any(".workspace/AGENTS.md" in error for error in cs.check_codex_guidance(tmp_path))


def test_plugin_rejects_portable_mcp_and_structured_resource_placeholders(tmp_path: Path) -> None:
    root = make_plugin(tmp_path)
    write(root, "plugin/mcp.json", '{"mcpServers": {}}')
    write(root, "plugin/skills/example/resources/config.toml", 'name = "{{user-skill}}"')
    errors = [*cs.check_plugin(root), *cs.check_leaks(root)]
    assert any("plugin/mcp.json" in error for error in errors)
    assert any("config.toml" in error and "placeholder" in error for error in errors)
