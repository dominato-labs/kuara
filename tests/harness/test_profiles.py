"""Opt-in stack packs (harness/packs/<name>/) load, merge and ship clean PT-BR rules."""

from __future__ import annotations

import re
import shutil
import tomllib
from pathlib import Path

import check_structure
import config
import pytest
from config import Pack

CORE_PACKS = (
    "python",
    "node",
    "web-ui",
    "web-bff",
    "data-engineering",
    "data-contracts",
    "api-contracts",
    "terraform",
    "ai-agents",
    "github",
)
CONTRIB_PACKS = ("azure-cloud", "databricks", "bi-pbip")
PACKS = (*CORE_PACKS, *CONTRIB_PACKS)
POLICIES = ("research", "release")
PACKS_DIR = config.REPO_ROOT / "harness" / "packs"
PACKS_CONTRIB_DIR = config.REPO_ROOT / "harness" / "packs-contrib"
POLICIES_DIR = config.REPO_ROOT / "harness" / "policies"
MAX_RULE_BYTES = 24_000
TRIGGERS = frozenset({"always_on", "glob", "model_decision", "manual"})
FRONTMATTER_KEYS = frozenset({"trigger", "globs", "description"})
YAML_INDICATORS = tuple("-?:,[]{}#&*!|>'\"%@`")
EXPECTED_GATES = {
    "python": (
        "py-format",
        "py-lint",
        "py-types",
        "py-tests",
        "py-audit",
        "py-determinism",
        "py-test-integrity",
        "py-comments",
        "py-alembic",
        "py-code-hygiene",
    ),
    "node": ("node-lint", "node-types", "node-tests", "node-audit", "node-dead-code"),
    "web-ui": ("web-ui-sanity",),
    "web-bff": ("bff-security",),
    "data-engineering": ("spark-antipatterns",),
    "databricks": ("dabs-sanity",),
    "data-contracts": ("data-contracts-sanity",),
    "api-contracts": ("contract-hashes", "openapi-lint"),
    "bi-pbip": ("pbip-sanity", "pbip-bpa"),
    "terraform": ("terraform-sanity",),
    "azure-cloud": (),
    "ai-agents": ("ai-agents-sanity",),
    "github": ("github-workflows-lint", "oss-hygiene"),
}
POLICY_GATES = {
    "research": (),
    "release": ("changelog-sanity", "version-bump"),
}
FAST_GATES = {
    "py-format",
    "py-lint",
    "py-determinism",
    "py-test-integrity",
    "py-comments",
    "py-alembic",
    "py-code-hygiene",
    "node-lint",
    "node-types",
    "web-ui-sanity",
    "bff-security",
    "spark-antipatterns",
    "dabs-sanity",
    "data-contracts-sanity",
    "contract-hashes",
    "openapi-lint",
    "pbip-sanity",
    "terraform-sanity",
    "ai-agents-sanity",
    "github-workflows-lint",
    "oss-hygiene",
    "changelog-sanity",
}
PT_PT_WORDS = re.compile(
    r"\b(?:ficheiros?|ecrãs?|utilizador(?:es|as?)?|telemóve(?:l|is)|registos?|equipas?"
    r"|partilh\w*|aceder|acedid\w*|guardar|rato|sítios?\s+web)\b",
    re.IGNORECASE,
)


def frontmatter(text: str) -> tuple[dict[str, str], list[str]]:
    """Parse the flat `key: value` frontmatter Antigravity reads; return (fields, problems)."""
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return {}, ["file must start with a `---` frontmatter line"]
    try:
        end = lines.index("---", 1)
    except ValueError:
        return {}, ["frontmatter has no closing `---`"]
    fields: dict[str, str] = {}
    problems: list[str] = []
    for line in lines[1:end]:
        if not line.strip():
            continue
        match = re.fullmatch(r"([A-Za-z_][\w-]*):(?: (.*))?", line)
        if match is None:
            problems.append(f"not a flat `key: value` line: {line!r}")
            continue
        key, value = match.group(1), (match.group(2) or "").strip()
        if key not in FRONTMATTER_KEYS:
            problems.append(f"unknown key `{key}`")
        if key in fields:
            problems.append(f"duplicate key `{key}`")
        if value[:1] in ('"', "'"):
            quote = value[0]
            inner = value[1:-1]
            escaped = inner.replace('\\"', "") if quote == '"' else inner.replace("''", "")
            if len(value) < 2 or value[-1] != quote or quote in escaped:
                problems.append(f"`{key}` has unbalanced quotes")
            value = inner
        elif ": " in value or " #" in value or value.startswith(YAML_INDICATORS):
            problems.append(f"`{key}` must be quoted: {value!r}")
        if not value:
            problems.append(f"`{key}` is empty")
        fields[key] = value
    trigger = fields.get("trigger", "")
    if trigger not in TRIGGERS:
        problems.append(f"trigger must be one of {sorted(TRIGGERS)}, got `{trigger}`")
    if trigger == "glob" and not fields.get("globs"):
        problems.append("trigger `glob` needs `globs`")
    if trigger == "model_decision" and not fields.get("description"):
        problems.append("trigger `model_decision` needs `description`")
    if not "\n".join(lines[end + 1 :]).strip():
        problems.append("rule body is empty")
    return fields, problems


def load(name: str) -> Pack:
    return config.load_pack(config.REPO_ROOT, name)


# GitHub Actions needs dollar-double-brace expressions (ADR-0012); only templates/workflows/*.yml
# are exempted, and only for complete expressions. Any other leak term still fails.
WORKFLOW_TEMPLATE_RE = re.compile(r"(?:^|/)templates/workflows/[^/]+\.yml$")
ACTIONS_EXPRESSION_RE = re.compile(r"\$\{\{\s*[A-Za-z0-9_.\-|' ]+\s*\}\}")


def _mask_workflow_expressions(rel_path: str, line: str) -> str:
    if WORKFLOW_TEMPLATE_RE.search(rel_path) is None:
        return line
    return ACTIONS_EXPRESSION_RE.sub("", line)


def pack_files() -> list[Path]:
    files: list[Path] = []
    for base in (PACKS_DIR, PACKS_CONTRIB_DIR, POLICIES_DIR):
        if base.is_dir():
            files.extend(
                path
                for path in base.rglob("*")
                if path.is_file() and "__pycache__" not in path.parts
            )
    return sorted(files)


def rule_paths() -> list[Path]:
    paths = [load(name).root / rule for name in PACKS for rule in load(name).rules]
    for policy in POLICIES:
        loaded = config.load_policy(config.REPO_ROOT, policy)
        paths.extend(loaded.root / rule for rule in loaded.rules)
    return paths


def test_every_supported_pack_ships() -> None:
    shipped_core = {path.name for path in PACKS_DIR.iterdir() if path.is_dir()}
    shipped_contrib = {path.name for path in PACKS_CONTRIB_DIR.iterdir() if path.is_dir()}
    shipped_policies = {path.name for path in POLICIES_DIR.iterdir() if path.is_dir()}

    assert shipped_core == set(CORE_PACKS) == config.CORE_PACKS
    assert shipped_contrib == set(CONTRIB_PACKS) == config.CONTRIB_PACKS
    assert shipped_policies == set(POLICIES) == config.POLICY_NAMES
    assert (shipped_core | shipped_contrib) == set(PACKS) == config.SUPPORTED_PACKS
    for retired_dir in (
        "ai-engineering",
        "chatbot-agents",
        "research-guard",
        "release-craft",
        "azure-cloud",
        "databricks",
        "bi-pbip",
    ):
        assert not (PACKS_DIR / retired_dir).exists()


@pytest.mark.parametrize("name", PACKS)
def test_pack_loads_with_stack_gates_only(name: str) -> None:
    pack = load(name)

    assert pack.name == name
    assert pack.description.strip()
    assert pack.rules or pack.skills or pack.agents, (
        "every pack ships rules, skills, or declarative agents"
    )
    assert tuple(gate.name for gate in pack.gates) == EXPECTED_GATES[name]
    assert all(gate.group == "stack" for gate in pack.gates)
    assert {gate.name for gate in pack.gates if gate.fast} == FAST_GATES & {
        gate.name for gate in pack.gates
    }
    assert all(gate.hint.strip() for gate in pack.gates)


@pytest.mark.parametrize("name", PACKS)
def test_pack_rules_folder_matches_declared_rules(name: str) -> None:
    pack = load(name)
    shipped = {f"rules/{path.name}" for path in (pack.root / "rules").glob("*.md")}

    assert shipped == set(pack.rules)


@pytest.mark.parametrize(
    "name",
    [
        "python",
        "node",
        "web-ui",
        "web-bff",
        "data-engineering",
        "databricks",
        "data-contracts",
        "api-contracts",
        "bi-pbip",
        "terraform",
        "ai-agents",
        "github",
    ],
)
def test_python_gate_scripts_exist(name: str) -> None:
    for gate in load(name).gates:
        if gate.command[0] == "python":
            assert (config.REPO_ROOT / gate.command[1]).is_file(), gate.name


def test_policy_gates_and_scripts_exist() -> None:
    for policy_name in POLICIES:
        pol = config.load_policy(config.REPO_ROOT, policy_name)
        assert pol.name == policy_name
        assert tuple(gate.name for gate in pol.gates) == POLICY_GATES[policy_name]
        for gate in pol.gates:
            assert gate.group == "stack"
            if gate.command[0] == "python":
                assert (config.REPO_ROOT / gate.command[1]).is_file(), gate.name


def test_api_contracts_gate_metadata() -> None:
    gates = {gate.name: gate for gate in load("api-contracts").gates}
    assert tuple(gates) == ("contract-hashes", "openapi-lint")

    assert gates["contract-hashes"].fast is True
    assert gates["contract-hashes"].timeout == 120
    assert gates["contract-hashes"].requires_glob == "contracts/**/*.sha256"

    assert gates["openapi-lint"].fast is True
    assert gates["openapi-lint"].timeout == 180
    assert (
        gates["openapi-lint"].requires_glob
        == "**/openapi*.y*ml, **/openapi*.json, contracts/**/*.y*ml"
    )


def test_python_pack_gates_require_matching_files() -> None:
    gates = {gate.name: gate for gate in load("python").gates}

    assert gates["py-audit"].requires_glob == "uv.lock"
    assert all(gate.requires_glob for gate in gates.values())
    assert all(gate.requires_glob == "package.json" for gate in load("node").gates)


def test_research_policy_registers_antigravity_pre_tool_hook() -> None:
    policy = config.load_policy(config.REPO_ROOT, "research")

    assert len(policy.hooks) == 1
    hook = policy.hooks[0]
    assert (hook.event, hook.matcher, hook.timeout) == ("PreToolUse", "", 30)
    assert '"' not in hook.command
    interpreter, script = hook.command.split()
    assert interpreter == "python"
    resolved = (config.REPO_ROOT / ".agents" / script).resolve()
    assert resolved == (policy.root / "scripts" / "research_guard.py").resolve()
    assert resolved.is_file()


@pytest.mark.parametrize("path", rule_paths(), ids=lambda path: path.name)
def test_rule_has_valid_frontmatter_and_size(path: Path) -> None:
    text = path.read_text(encoding="utf-8")

    _, problems = frontmatter(text)

    assert not problems, problems
    assert len(path.read_bytes()) < MAX_RULE_BYTES
    assert "\ufeff" not in text


@pytest.mark.parametrize("path", rule_paths(), ids=lambda path: path.name)
def test_rule_uses_brazilian_portuguese(path: Path) -> None:
    found = PT_PT_WORDS.findall(path.read_text(encoding="utf-8"))

    assert not found, f"PT-PT forms found (use PT-BR): {found}"


def test_web_ui_rule_states_wcag_contrast_ratios() -> None:
    fields, _ = frontmatter((PACKS_DIR / "web-ui" / "rules" / "ui_ux_design.md").read_text("utf-8"))
    text = (PACKS_DIR / "web-ui" / "rules" / "ui_ux_design.md").read_text(encoding="utf-8")

    assert fields["trigger"] == "glob"
    assert fields["globs"] == (
        "**/*.html, **/*.css, **/*.tsx, **/*.jsx, **/*.vue, "
        "**/*.svelte, **/*.astro, **/*tokens*.json"
    )
    assert "WCAG 2.2" in text
    assert "4.5:1" in text
    assert "3:1" in text


def test_python_rule_targets_python_files() -> None:
    fields, _ = frontmatter((PACKS_DIR / "python" / "rules" / "python.md").read_text("utf-8"))

    assert (fields["trigger"], fields["globs"]) == ("glob", "**/*.py")


def test_ai_agents_rule_uses_model_decision() -> None:
    text = (PACKS_DIR / "ai-agents" / "rules" / "ai-agents.md").read_text(encoding="utf-8")
    fields, problems = frontmatter(text)

    assert problems == []
    assert fields["trigger"] == "model_decision"
    assert bool(fields.get("description"))


@pytest.mark.parametrize(
    "path",
    pack_files(),
    ids=lambda path: path.relative_to(config.REPO_ROOT / "harness").as_posix(),
)
def test_pack_file_has_no_project_leaks(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    rel_path = path.relative_to(config.REPO_ROOT).as_posix()

    leaks = [
        term
        for line in text.splitlines()
        for term in check_structure.find_line_leaks(_mask_workflow_expressions(rel_path, line))
    ]
    assert not leaks, f"{path.name} mentions project-specific or other-IDE terms: {leaks}"


@pytest.mark.parametrize(
    ("rel_path", "line", "leaks"),
    [
        ("harness/packs/x/templates/workflows/a.yml", "  token: $" + "{{ github.token }}", False),
        ("harness/packs/x/templates/workflows/a.yml", "  name: {" + "{ placeholder }}", True),
        ("harness/packs/x/templates/workflows/a.yml", "  run: cat .kiro/x", True),
        ("harness/packs/x/rules/a.md", "  token: $" + "{{ github.token }}", True),
    ],
)
def test_workflow_expression_mask_only_exempts_actions_expressions_in_templates(
    rel_path: str, line: str, leaks: bool
) -> None:
    found = check_structure.find_line_leaks(_mask_workflow_expressions(rel_path, line))

    assert bool(found) is leaks, found


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("trigger: glob\n", "start with"),
        ("---\ntrigger: glob\n", "no closing"),
        ("---\ntrigger: glob\n---\nbody\n", "needs `globs`"),
        ("---\ntrigger: model_decision\n---\nbody\n", "needs `description`"),
        ("---\ntrigger: sometimes\n---\nbody\n", "trigger must be one of"),
        ("---\ntrigger: always_on\ndescription: Regras: tudo\n---\nbody\n", "must be quoted"),
        ("---\ntrigger: glob\nglobs: *.py\n---\nbody\n", "must be quoted"),
        ('---\ntrigger: always_on\ndescription: "aberta\n---\nbody\n', "unbalanced"),
        ("---\ntrigger: always_on\n  nested: x\n---\nbody\n", "flat"),
        ("---\ntrigger: always_on\nalias: x\n---\nbody\n", "unknown key"),
        ("---\ntrigger: always_on\n---\n\n", "body is empty"),
    ],
)
def test_frontmatter_validator_rejects_invalid_rules(text: str, problem: str) -> None:
    _, problems = frontmatter(text)

    assert any(problem in item for item in problems), problems


def test_frontmatter_validator_accepts_quoted_values() -> None:
    text = '---\ntrigger: glob\nglobs: "**/*.py"\ndescription: "Regras: Python"\n---\nCorpo\n'

    fields, problems = frontmatter(text)

    assert problems == []
    assert fields == {"trigger": "glob", "globs": "**/*.py", "description": "Regras: Python"}


def test_enabled_packs_merge_their_gates_after_core(tmp_path: Path) -> None:
    for name in CORE_PACKS:
        shutil.copytree(
            PACKS_DIR / name,
            tmp_path / "harness" / "packs" / name,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    for name in CONTRIB_PACKS:
        shutil.copytree(
            PACKS_CONTRIB_DIR / name,
            tmp_path / "harness" / "packs-contrib" / name,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    for policy in POLICIES:
        shutil.copytree(
            POLICIES_DIR / policy,
            tmp_path / "harness" / "policies" / policy,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    core = tmp_path / "harness" / "core.toml"
    core.write_text(
        '[[gates]]\nname = "secrets"\ncommand = ["python", "scripts/harness/check_secrets.py"]\n'
        'hint = "Remova o segredo."\ngroup = "core"\nfast = true\n',
        encoding="utf-8",
    )
    enabled = ", ".join(f'"{name}"' for name in PACKS)
    target = tmp_path / "harness.toml"
    target.write_text(
        f'[project]\nname = "demo"\n\n[packs]\nenabled = [{enabled}]\n\n'
        "[policies.research]\nenabled = true\n\n"
        "[policies.release]\nenabled = true\n\n"
        '[[gates]]\nname = "custom"\n'
        'command = ["make", "check"]\nhint = "Corrija."\ngroup = "stack"\n',
        encoding="utf-8",
    )

    cfg = config.load(target)

    names = [gate.name for gate in cfg.gates]
    assert cfg.packs == PACKS
    assert cfg.policies == config.PoliciesConfig(research=True, release=True)
    assert names == [
        "secrets",
        *EXPECTED_GATES["python"],
        *EXPECTED_GATES["node"],
        *EXPECTED_GATES["web-ui"],
        *EXPECTED_GATES["web-bff"],
        *EXPECTED_GATES["data-engineering"],
        *EXPECTED_GATES["data-contracts"],
        *EXPECTED_GATES["api-contracts"],
        *EXPECTED_GATES["terraform"],
        *EXPECTED_GATES["ai-agents"],
        *EXPECTED_GATES["github"],
        *EXPECTED_GATES["databricks"],
        *EXPECTED_GATES["bi-pbip"],
        *POLICY_GATES["release"],
        "custom",
    ]


def test_pack_gate_names_do_not_collide_with_repository_gates() -> None:
    def read(path: Path) -> dict[str, object]:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))

    core = config.parse(read(config.REPO_ROOT / "harness" / "core.toml"))
    project = config.parse(read(config.CONFIG_PATH))
    merged = config.merge(core, project)

    combined = config.merge_packs(merged, tuple(load(name) for name in PACKS))

    names = [gate.name for gate in combined.gates]
    assert len(names) == len(set(names))


def test_web_ui_rule_preserves_all_floors_and_adds_visual_craft_bridge() -> None:
    path = PACKS_DIR / "web-ui" / "rules" / "ui_ux_design.md"
    text = path.read_text(encoding="utf-8")
    fields, problems = frontmatter(text)

    assert problems == []
    assert len(path.read_bytes()) < MAX_RULE_BYTES
    assert fields["trigger"] == "glob"
    assert fields["globs"] == (
        "**/*.html, **/*.css, **/*.tsx, **/*.jsx, **/*.vue, "
        "**/*.svelte, **/*.astro, **/*tokens*.json"
    )

    required_floors_and_bridge = (
        "24x24",
        "4.5:1",
        "3:1",
        ":focus-visible",
        "prefers-reduced-motion",
        "clamp(",
        "calc(",
        'loading="lazy"',
        'fetchpriority="high"',
        "WebP",
        "AVIF",
        "<picture>",
        "aspect-ratio",
        "font-display: swap",
        "$value",
        "$type",
        "$description",
        "oklch",
        "Okabe-Ito",
        "Viridis",
        "Cividis",
        "APCA",
        "#000000",
        "#FFFFFF",
        "@layer components",
        "1280x800",
        "390x844",
        "frontend-visual-craft",
        "transition: all",
        "transition-all",
        "100vh",
        "chips",
        "badges",
        "cards aninhados",
        "ALL CAPS",
    )
    lowered = text.lower()
    missing = [term for term in required_floors_and_bridge if term.lower() not in lowered]
    assert missing == [], f"ui_ux_design.md missing floors or bridge terms: {missing}"


def test_factored_pack_boundaries_and_cohesion() -> None:
    web_ui = load("web-ui")
    assert web_ui.rules == ("rules/ui_ux_design.md",)
    assert web_ui.skills == (
        "dtcg-design-tokens",
        "dataviz-accessibility-darkmode",
        "frontend-visual-craft",
        "ux-ia-workspaces",
    )
    assert "__Host-" not in (PACKS_DIR / "web-ui" / "rules" / "ui_ux_design.md").read_text(
        encoding="utf-8"
    )

    web_bff = load("web-bff")
    assert web_bff.rules == ("rules/web-bff.md",)
    assert web_bff.skills == ("modular-monolith-bff", "auth-bff-oauth")
    web_bff_text = (PACKS_DIR / "web-bff" / "rules" / "web-bff.md").read_text(encoding="utf-8")
    for term in ("__Host-", "SameSite=Lax", "CSRF"):
        assert term in web_bff_text

    terraform = load("terraform")
    assert terraform.rules == ("rules/terraform.md",)
    assert terraform.skills == ("terraform-iac",)
    assert terraform.agents == ()

    azure_cloud = load("azure-cloud")
    assert azure_cloud.rules == ("rules/azure-cloud.md",)
    assert azure_cloud.agents == ()
    assert azure_cloud.skills == ("entra-fabric-oidc", "azure-terraform-waf")

    data_eng = load("data-engineering")
    assert data_eng.rules == ("rules/data-engineering.md",)
    assert data_eng.agents == ()
    assert data_eng.skills == ("medallion-lakeflow", "spark-delta-optimization")

    data_contracts = load("data-contracts")
    assert data_contracts.rules == ("rules/data-contracts.md",)
    assert data_contracts.agents == ()
    assert data_contracts.skills == ("data-contracts-odcs", "schema-drift-gatekeeper")

    ai_agents = load("ai-agents")
    assert ai_agents.rules == ("rules/ai-agents.md",)
    assert ai_agents.agents == ()
    assert ai_agents.skills == (
        "anthropic-claude-api",
        "openai-responses-api",
        "mcp-governance",
        "secure-rag-design",
        "chatbot-context-memory",
        "chatbot-agent-loop",
        "chatbot-protocols-hitl",
        "chatbot-evals-llmops",
    )
    assert len(ai_agents.skills) == len(set(ai_agents.skills)) == 8
    assert ai_agents.recommended_mcps == ("google-developer-knowledge",)

    research_pol = config.load_policy(config.REPO_ROOT, "research")
    assert research_pol.rules == ("rules/research-policy.md",)
    assert research_pol.skills == ()

    github = load("github")
    assert github.rules == ("rules/github.md",)
    assert github.agents == ()
    assert github.skills == ("pipeline-ci-cd", "issue-craft")


def test_all_packs_have_empty_agents_and_schema_keeps_optional_key() -> None:
    """Todos os packs têm agents == () mantendo 'agents' em PACK_META_KEYS."""
    assert "agents" in config.PACK_META_KEYS
    assert len(config.CORE_PACKS) == 10
    assert len(config.CONTRIB_PACKS) == 3
    assert len(config.POLICY_NAMES) == 2
    assert len(config.SUPPORTED_PACKS) == 13
    for name in sorted(config.SUPPORTED_PACKS):
        assert load(name).agents == (), f"pack `{name}` must have empty agents"


def test_invariants_55_skills_10_guards_4_hooks_preserved() -> None:
    import json

    import guards

    cat = config.load_catalog(config.REPO_ROOT)
    assert len(cat.skills) == 55
    skill_dirs = [p for p in (config.REPO_ROOT / "plugin" / "skills").iterdir() if p.is_dir()]
    assert len(skill_dirs) == 55
    core_cfg = config.parse(
        tomllib.loads((config.REPO_ROOT / "harness" / "core.toml").read_text(encoding="utf-8")),
        config_label="harness/core.toml",
    )
    assert len(core_cfg.controls.required_guards) == 10
    assert len(guards.ALL) == 9
    from typing import cast

    hooks_doc = cast(
        dict[str, object],
        json.loads((config.REPO_ROOT / ".agents" / "hooks.json").read_text(encoding="utf-8")),
    )
    wired_events = {
        event
        for group_val in hooks_doc.values()
        if isinstance(group_val, dict)
        for event in cast(dict[str, object], group_val)
    }
    assert wired_events == {"PreToolUse", "PostToolUse", "SessionStart", "Stop"}


@pytest.mark.parametrize(
    ("pack_name", "rule_rel", "expected_trigger", "expected_globs", "expected_skills"),
    [
        (
            "azure-cloud",
            "rules/azure-cloud.md",
            "model_decision",
            None,
            ("azure-terraform-waf", "entra-fabric-oidc"),
        ),
        (
            "ai-agents",
            "rules/ai-agents.md",
            "model_decision",
            None,
            (
                "anthropic-claude-api",
                "openai-responses-api",
                "mcp-governance",
                "secure-rag-design",
                "chatbot-context-memory",
                "chatbot-agent-loop",
                "chatbot-protocols-hitl",
                "chatbot-evals-llmops",
            ),
        ),
        (
            "github",
            "rules/github.md",
            "glob",
            ".github/workflows/*.yml, .github/workflows/*.yaml, "
            ".github/actions/**/action.yml, .github/actions/**/action.yaml",
            ("pipeline-ci-cd", "issue-craft"),
        ),
        (
            "data-contracts",
            "rules/data-contracts.md",
            "glob",
            "**/*odcs*.yaml, **/*odcs*.yml, **/datacontract*.yaml, **/datacontract*.yml, "
            "contracts/**/*.yaml, contracts/**/*.yml, schemas/**/*.yaml, schemas/**/*.yml",
            ("data-contracts-odcs", "schema-drift-gatekeeper"),
        ),
    ],
)
def test_new_domain_pack_rules_have_valid_frontmatter_and_skill_pointers(
    pack_name: str,
    rule_rel: str,
    expected_trigger: str,
    expected_globs: str | None,
    expected_skills: tuple[str, ...],
) -> None:
    pack = load(pack_name)
    assert rule_rel in pack.rules

    path = pack.root / rule_rel
    assert path.is_file(), f"missing rule file: {path}"
    assert len(path.read_bytes()) < MAX_RULE_BYTES

    text = path.read_text(encoding="utf-8")
    fields, problems = frontmatter(text)
    assert problems == []
    assert fields["trigger"] == expected_trigger
    if expected_globs is not None:
        assert fields["globs"] == expected_globs
    else:
        assert bool(fields.get("description"))

    for slug in expected_skills:
        assert slug in text, f"{rule_rel} missing skill pointer `{slug}`"


def test_bi_pbip_rule_expands_globs_and_points_to_skills() -> None:
    path = PACKS_CONTRIB_DIR / "bi-pbip" / "rules" / "bi-pbip.md"
    assert len(path.read_bytes()) < MAX_RULE_BYTES

    text = path.read_text(encoding="utf-8")
    fields, problems = frontmatter(text)
    assert problems == []
    assert fields["trigger"] == "glob"
    assert fields["globs"] == (
        "**/*.tmdl, **/*.pbip, **/*.pbir, **/report.json, "
        "**/page.json, **/visual.json, **/bookmarks.json"
    )

    for slug in ("powerbi-pbip-tmdl", "dataviz-accessibility-darkmode", "dtcg-design-tokens"):
        assert slug in text, f"bi-pbip.md missing skill pointer `{slug}`"

    for floor in (
        "Star Schema",
        "DIVIDE()",
        "Value.NativeQuery",
        "pbip-sanity",
        "Okabe-Ito",
        "4.5:1",
        "3:1",
    ):
        assert floor in text, f"bi-pbip.md missing preserved floor `{floor}`"


def test_data_engineering_rule_points_to_data_skills() -> None:
    path = PACKS_DIR / "data-engineering" / "rules" / "data-engineering.md"
    assert len(path.read_bytes()) < MAX_RULE_BYTES

    text = path.read_text(encoding="utf-8")
    fields, problems = frontmatter(text)
    assert problems == []
    assert (fields["trigger"], fields["globs"]) == ("glob", "**/*.py, **/*.ipynb, **/*.sql")

    for slug in ("medallion-lakeflow", "spark-delta-optimization", "dataops-ci-cd"):
        assert slug in text, f"data-engineering.md missing skill pointer `{slug}`"

    for floor in (
        ".toPandas()",
        "@pandas_udf",
        "CLUSTER BY",
        "assertDataFrameEqual",
        "StructType",
        "quarentena",
        "DLQ",
        "IS DISTINCT FROM",
    ):
        assert floor in text, f"data-engineering.md missing preserved floor `{floor}`"


def test_ai_agents_rule_points_to_all_eight_pack_skills() -> None:
    path = PACKS_DIR / "ai-agents" / "rules" / "ai-agents.md"
    assert len(path.read_bytes()) < MAX_RULE_BYTES

    text = path.read_text(encoding="utf-8")
    fields, problems = frontmatter(text)
    assert problems == []
    assert fields["trigger"] == "model_decision"
    assert bool(fields.get("description"))

    for slug in (
        "anthropic-claude-api",
        "openai-responses-api",
        "chatbot-context-memory",
        "chatbot-agent-loop",
        "chatbot-protocols-hitl",
        "chatbot-evals-llmops",
        "mcp-governance",
        "secure-rag-design",
    ):
        assert slug in text, f"ai-agents.md missing skill pointer `{slug}`"

    for floor in (
        "Messages API",
        "KV-Cache",
        "CoALA",
        "max_turns",
        "Adaptive Thinking",
        "Authorization-First Retrieval",
        "AG-UI 1.0",
        "CaMeL",
        "pass^k",
        "OTel GenAI",
    ):
        assert floor in text, f"ai-agents.md missing preserved floor `{floor}`"


def test_py_alembic_hint_is_in_pt_br() -> None:
    gate = next(g for g in load("python").gates if g.name == "py-alembic")

    assert "Fix Alembic revision" not in gate.hint
    assert "Corrija" in gate.hint


def test_api_contracts_and_github_packs_preserved() -> None:
    api_contracts = load("api-contracts")
    assert tuple(g.name for g in api_contracts.gates) == ("contract-hashes", "openapi-lint")
    assert api_contracts.skills == (
        "json-schema-cross-repo",
        "openapi-contract-first",
        "cross-repo-handoff",
    )

    github = load("github")
    assert tuple(g.name for g in github.gates) == ("github-workflows-lint", "oss-hygiene")
    assert github.skills == ("pipeline-ci-cd", "issue-craft")
