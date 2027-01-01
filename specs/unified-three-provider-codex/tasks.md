# Plano de Implementação: Arquitetura Multi-Provedor Unificada e Provedor OpenAI Codex

## Visão Geral

Execução fatiada em 3 ondas TDD (`Red -> Green` com `verify.py --fast` ao fim de cada sub-tarefa), seguida de revisão independente (`code-reviewer` + `security-auditor`) e nó exclusivo de executor humano para selagem de `harness/baseline.json`.

## Tarefas

- [x] 1. Onda 1A — Núcleo declarativo `ProviderCapabilities`, `CodexDialect` e parser `apply_patch`
  - [x] 1.1 TDD (Red -> Green): estender `SUPPORTED_PROVIDERS` em `scripts/harness/config.py`, criar `harness/agents.toml`, implementar `ProviderCapabilities` e `CodexDialect` em `scripts/harness/dialect.py` e cobrir em `tests/harness/test_dialect.py`
    - Demo: `uv run pytest tests/harness/test_dialect.py -q`
    - _Requisitos: 1.1, 1.2_
  - [x] 1.2 TDD (Red -> Green): implementar `_extract_apply_patch`, suporte a `exec_command`/`spawn_agent`/`followup_task` em `scripts/harness/payload.py` e despacho polimórfico (*fail-closed* `exit 2` em `ask`/`block`, `PreCompact`, `Stop`) em `scripts/harness/hook.py` e `src/kuara/cli.py`
    - Demo: `uv run pytest tests/harness/test_payload.py tests/harness/test_hook.py -q`
    - _Requisitos: 2.1, 2.2, 2.3_
    - _Depende de: 1.1_
  - [x] 1.3 TDD (Red -> Green): estender `privileged_config` para `.codex/**` e `~/.codex` (`$CODEX_HOME`) em `scripts/harness/_guards_integrity.py`, adicionar `_check_codex_subagent_routing` em `scripts/harness/_guards_workflow.py` e incluir `.codex/` em `scripts/harness/validate_spec.py`
    - Demo: `uv run pytest tests/harness/test_guards.py tests/harness/test_subagent_routing.py tests/harness/test_validate_spec.py -q`
    - _Requisitos: 2.2, 2.4_
    - _Depende de: 1.2_
- [x] 2. Onda 1B — Projeção deduplicada `init.py`, neutralização de `plugin/` e validadores `check_structure.py`
  - [x] 2.1 TDD (Red -> Green): remover `\.codex\b` de `LEAK_TERMS` em `scripts/harness/check_structure.py`, adicionar templates `hooks.codex.json`, `config.codex.toml` e `kuara.codex.rules` em `harness/templates/`, implementar projeção deduplicada e merge TOML validado por `tomllib.loads` em `scripts/harness/init.py` e proteger `--target` em `tools/install.py`
    - Demo: `uv run pytest tests/harness/test_init.py tests/harness/test_install_tool.py -q`
    - _Requisitos: 1.3, 3.1_
    - _Depende de: 1.3_
  - [x] 2.2 TDD (Red -> Green): neutralizar vocabulário Antigravity-only em `plugin/rules/` (renomeando `plugin/rules/AGENTS.md` para `global-contract.md`), `plugin/agents/*.md` e `plugin/skills/`, e adicionar validadores de árvore `.codex/` e teto `32768` B em `scripts/harness/check_structure.py`
    - Demo: `uv run pytest tests/harness/test_check_structure.py tests/harness/test_rule_content.py -q`
    - _Requisitos: 1.2, 1.3_
    - _Depende de: 2.1_
- [x] 3. Onda 2 — Governança MCP (`snippets.codex`), diagnósticos `doctor.py` e Manifestos de Marketplace
  - [x] 3.1 TDD (Red -> Green): adicionar `"codex"` a `SNIPPET_CLIENTS` em `scripts/harness/mcp_catalog.py`, popular `[servers.snippets.codex]` em `harness/mcp-catalog.toml` e estender `scripts/harness/doctor.py` para auditar `.codex/config.toml` (`[mcp_servers]`, `shell_environment_policy.ignore_default_excludes`) e `.codex/rules/kuara.rules`
    - Demo: `uv run pytest tests/harness/test_mcp_catalog.py tests/harness/test_doctor.py tests/harness/test_doctor_mcp_audit.py -q`
    - _Requisitos: 3.2_
    - _Depende de: 2.2_
  - [x] 3.2 TDD (Red -> Green): adicionar `.codex-plugin/plugin.json`, `plugin/.codex-plugin/plugin.json` e `.agents/plugins/marketplace.json` (`"path": "./plugin"`), registrá-los em `NATIVE_MANIFEST_FILES` (`check_structure.py`) e sincronizador SemVer de `release`
    - Demo: `uv run pytest tests/harness/test_version_sync.py tests/harness/test_smoke.py -q`
    - _Requisitos: 3.3_
    - _Depende de: 3.1_
- [x] 4. Onda 3 — Skill `openai-responses-api` (Pack `ai-agents`), ADR-0019 e Verificação Integral
  - [x] 4.1 TDD (Red -> Green): criar `plugin/skills/openai-responses-api/SKILL.md` + `references/responses-and-agents-sdk.md`, registrar em `harness/catalog.toml` e `harness/packs/ai-agents/pack.toml`, adicionar casos em `tests/skill_evals/cases.json` e gravar `docs/adr/0019-unified-three-provider-architecture-and-openai-codex.md`
    - Demo: `uv run pytest tests/skill_evals/ tests/harness/test_pack_ai_agents.py -q`
    - _Requisitos: 4.1, 4.2_
    - _Depende de: 3.2_
  - [x] 4.2 Executar `validate_spec.py --all`, `verify.py --fast`, `uv run pytest`, `uv run pyright` e obter `VEREDITO: PASS` de `code-reviewer` e `security-auditor` em contexto isolado
    - Demo: `uv run python scripts/harness/validate_spec.py --all && uv run python scripts/harness/verify.py --fast && uv run pytest && uv run pyright`
    - _Requisitos: 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 4.1, 4.2_
    - _Depende de: 4.1_
- [x] 5. Selagem humana da baseline anti-tamper
  - [x] 5.1 Revisar diffs dos módulos protegidos em `scripts/harness/` e `src/kuara/cli.py`, executar `uv run python scripts/harness/check_tamper.py --update` e confirmar `TAMPER CHECK PASSED`
    - _Executor: humano_
    - Demo: `uv run python scripts/harness/check_tamper.py`
    - _Requisitos: 4.2_
    - _Depende de: 4.2_
