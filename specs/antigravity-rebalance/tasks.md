# Plano de Implementação: Rebalanceamento de Primitivas Google Antigravity

## Visão Geral

O trabalho é dividido em duas fatias verticais TDD (`Red -> Green` completo dentro de cada tarefa do `implementer`, seguido de `verify.py --fast` verde e commit atômico na branch `feat/antigravity-rebalance`), um checkpoint final de sensores e revisão independente (`code-reviewer` + `security-auditor`), e um nó dedicado de executor humano para selagem de `harness/baseline.json`.

Regras do plano:

- As tarefas executam de cima para baixo; dependências apontam apenas para tarefas anteriores.
- A selagem de `harness/baseline.json` (`check_tamper.py --update`) é isolada em nó dedicado `- _Executor: humano_`.
- Nenhuma tarefa edita `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `scripts/harness/check_structure.py`, `scripts/harness/init.py` ou `harness/baseline.json`.
- O incremento de versão SemVer (`0.17.0 -> 0.18.0`), `CHANGELOG.md` e catálogo público ficam adiados para após o merge da issue anterior na fila de PRs.

## Tarefas

- [x] 1. Contrato de schema Antigravity e `commandExecutionPolicy`
  - [x] 1.1 TDD (Red -> Green): declarar constantes oficiais do frontmatter Antigravity e `subagent_command_execution_policy` em `scripts/harness/dialect.py`, adicionar `commandExecutionPolicy` (`off`/`sandbox`) em `plugin/agents/*.md` e cobrir com testes determinísticos offline em `tests/harness/test_dialect.py`
    - Escrever primeiro os testes `test_antigravity_frontmatter_schema_and_policy_constants`, `test_plugin_agents_antigravity_frontmatter_and_command_execution_policy` e `test_provider_agent_projection_preserves_or_omits_command_execution_policy` em `tests/harness/test_dialect.py` e vê-los falhar.
    - Implementar `ANTIGRAVITY_COMMAND_EXECUTION_POLICIES`, `ANTIGRAVITY_AGENT_FRONTMATTER_KEYS`, `ANTIGRAVITY_AGENT_FRONTMATTER_MODELS`, `_AG_SUBAGENT_COMMAND_EXECUTION_POLICY` e a propriedade `AntigravityDialect.subagent_command_execution_policy` em `scripts/harness/dialect.py`.
    - Adicionar `commandExecutionPolicy: off` em `plugin/agents/researcher.md` e `plugin/agents/planner.md`, e `commandExecutionPolicy: sandbox` em `plugin/agents/implementer.md`, `plugin/agents/code-reviewer.md` e `plugin/agents/security-auditor.md`.
    - Demo: `uv run pytest tests/harness/test_dialect.py -q && uv run python scripts/harness/verify.py --fast`
    - _Requisitos: 1.1, 1.2, 1.3_
- [x] 2. Liberação controlada de `/run-workflow` `read-only`, documentação oficial e ADR-0018
  - [x] 2.1 TDD (Red -> Green): atualizar `plugin/rules/behavior.md`, `plugin/skills/ecosystem-audit-triage/SKILL.md`, `docs/agent-setup.md` e criar `docs/adr/0018-antigravity-primitives-rebalance.md` com testes determinísticos offline em `tests/harness/test_dialect.py`
    - Escrever primeiro os testes `test_behavior_rule_authorizes_readonly_run_workflow_only`, `test_ecosystem_audit_triage_recommends_readonly_run_workflow`, `test_agent_setup_documents_antigravity_models_policy_and_run_workflow` e `test_adr_0018_present_with_required_sections` em `tests/harness/test_dialect.py` e vê-los falhar.
    - Atualizar `plugin/rules/behavior.md` e `plugin/skills/ecosystem-audit-triage/SKILL.md` autorizando `/run-workflow` estritamente `read-only` com `type_name="researcher"` (proibindo `type_name="self"`), `workspace="inherit"`, JSON Schema, modelo leve (`flash`/`flash_lite`) e `with_budget` com callable e 3 limites (`max_tokens`, `max_agents`, `max_seconds`, sem engolir `BudgetExceeded`/`asyncio.CancelledError`), mantendo a vedação a escrita concorrente e `/swarm` mutante.
    - Atualizar `docs/agent-setup.md` com a matriz de planos (`Gemini Helium` em todos os planos; `Gemini 3.x Flash` Enterprise-only), os 3 domínios de `model`, `commandExecutionPolicy` e `/run-workflow` `read-only`.
    - Criar `docs/adr/0018-antigravity-primitives-rebalance.md` com `Context`, `Decision`, `Consequences`, alternativas descartadas e pendência humana de selagem em `harness/baseline.json`.
    - Demo: `uv run pytest tests/harness/test_dialect.py -q && uv run python scripts/harness/verify.py --fast`
    - _Requisitos: 2.1, 2.2, 2.3, 3.1_
    - _Depende de: 1.1_
- [x] 3. Checkpoint de sensores automatizados e revisão independente
  - [x] 3.1 Executar `verify.py --fast`, `uv run pytest`, `uv run pyright`, reler `git diff --stat` e obter `VEREDITO: PASS` de `code-reviewer` e `security-auditor` em contexto novo
    - Demo: `uv run python scripts/harness/verify.py --fast && uv run pytest && uv run pyright`
    - _Requisitos: 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 3.1, 3.2_
    - _Depende de: 2.1_
- [x] 4. Selagem humana da baseline anti-tamper
  - [x] 4.1 Atualizar o digest de `scripts/harness/dialect.py` em `harness/baseline.json` via `uv run python scripts/harness/check_tamper.py --update` e validar `uv run python scripts/harness/check_tamper.py`
    - _Executor: humano_
    - Demo: `uv run python scripts/harness/check_tamper.py`
    - _Requisitos: 3.1, 3.2_
    - _Depende de: 3.1_

## Notas

- Bump de versão SemVer (`0.17.0 -> 0.18.0`), `CHANGELOG.md`, catálogo público e abertura de PR permanecem bloqueados na fila até o merge da issue anterior (`#12`).
