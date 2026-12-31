# ADR-0018: Rebalanceamento de Primitivas Google Antigravity (`commandExecutionPolicy`, Schema de Frontmatter e `/run-workflow` `read-only`)

- Date: 2026-12-31
- Status: Accepted

## Context

- O Google Antigravity descarta silenciosamente chaves desconhecidas no frontmatter YAML de subagentes customizados (`.agents/agents/*.md`), exigindo alinhamento estrito com a documentação oficial vigente para evitar desvios entre o contrato do Kûara e o comportamento real do runtime.
- A validação prévia na documentação oficial (`antigravity.google/docs/`, verificada em `2026-12-31`) confirmou três fatos arquiteturais determinantes:
  - **Modelos (`antigravity.google/docs/models`):** `Gemini Helium` (e `Gemini Hydrogen`) estão disponíveis em **todos os planos** (Free, Plus, Pro, Ultra e Enterprise), enquanto os modelos nomeados `Gemini 3.8 Flash`, `Gemini 3.7 Flash`, `Gemini 3.6 Flash` e `Gemini 3.1 Pro` são exclusivos do plano **Enterprise**.
  - **Frontmatter de subagentes (`antigravity.google/docs/subagents`):** há exatamente `14` chaves oficiais (`name`, `description`, `tools`, `excludeDefaultComponents`, `mainAgent`, `subagent`, `model`, `commandExecutionPolicy`, `mcpServers`, `skills`, `plugins`, `rules`, `agents`, `hooks`). A propriedade `model` no frontmatter aceita apenas `inherit`, `flash` ou `pro` (domínio distinto de `invoke_subagent(Model=...)` e de `run_workflow` `agent(model=...)`). A propriedade `commandExecutionPolicy` aceita `off`, `auto`, `eager` e `sandbox` (padrão `sandbox`).
  - **Dynamic Workflows (`antigravity.google/docs/dynamic-workflows`):** `/run-workflow` está disponível em todos os planos para orquestração via Python com `workspace="inherit"`, saída estruturada em JSON Schema e controle de orçamento via `with_budget(fn, max_tokens=..., max_agents=..., max_seconds=...)`.
- `scripts/harness/dialect.py` integra o perímetro anti-tamper selado em `harness/baseline.json`; portanto, qualquer adição ao contrato público do dialeto exige ADR explícito e posterior selagem humana da baseline.

## Decision

Formalizar o contrato oficial do dialeto Antigravity e liberar `/run-workflow` estritamente em modo `read-only` com alteração cirúrgica, `stdlib-only` e `100%` offline, sem quebrar compatibilidade com o dialeto Claude Code:

1. **Superfície mínima protegida (`scripts/harness/dialect.py`):**
   - Declarar `ANTIGRAVITY_COMMAND_EXECUTION_POLICIES` (`{"off", "auto", "eager", "sandbox"}`), `ANTIGRAVITY_AGENT_FRONTMATTER_KEYS` (exatamente as `14` chaves oficiais) e `ANTIGRAVITY_AGENT_FRONTMATTER_MODELS` (`{"inherit", "flash", "pro"}`).
   - Declarar `_AG_SUBAGENT_COMMAND_EXECUTION_POLICY` e expor a propriedade `AntigravityDialect.subagent_command_execution_policy`, atribuindo `off` a `researcher` e `planner`, e `sandbox` a `implementer`, `code-reviewer` e `security-auditor`.
   - Manter `_AG_TIER_MODELS` e `_AG_SUBAGENT_MODELS` alinhados com `Gemini Helium (High)` (`balanced`/`implementer`) e `flash` (`fast`/`researcher`), sem referenciar `Gemini 3.x Flash`.
   - Não alterar `scripts/harness/check_structure.py`, `scripts/harness/init.py`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` nem o protocolo `DialectAdapter`.

2. **Declaração de `commandExecutionPolicy` nos subagentes (`plugin/agents/*.md`):**
   - Declarar `commandExecutionPolicy: off` em `researcher.md` e `planner.md`, e `commandExecutionPolicy: sandbox` em `implementer.md`, `code-reviewer.md` e `security-auditor.md` (`eager` e `auto` permanecem vedados).
   - Preservar `commandExecutionPolicy` em `AntigravityDialect.transform_agent` e omiti-lo na projeção `ClaudeDialect.transform_agent` para `.claude/agents/*.md`.

3. **Liberação controlada de `/run-workflow` (`plugin/rules/behavior.md` e `plugin/skills/ecosystem-audit-triage/SKILL.md`):**
   - Autorizar `/run-workflow` exclusivamente para fan-out `read-only` exigindo `type_name="researcher"` (ou subagente somente leitura sem ferramentas de escrita/shell e com `commandExecutionPolicy: off`), proibindo `type_name="self"`.
   - Exigir `workspace="inherit"`, saída estruturada em JSON Schema, modelo leve (`flash`/`flash_lite`) e `with_budget(fn, max_tokens=..., max_agents=..., max_seconds=...)` recebendo callable (`lambda:` ou `async def`) com os 3 limites obrigatórios (observando que `total_tokens` inclui `cache_read_tokens` e `max_tokens` só é checado ao fim do turno) e proibição de engolir `BudgetExceeded` ou `asyncio.CancelledError`.
   - Manter intacta a vedação à escrita concorrente no mesmo módulo, a `/swarm` mutante e ao uso paralelo de múltiplos `implementer`.

4. **Documentação oficial (`docs/agent-setup.md`):**
   - Registrar a matriz de disponibilidade de modelos por plano, os 3 domínios distintos de `model`, a matriz de `commandExecutionPolicy` e as restrições de `/run-workflow` `read-only`.

5. **Integridade anti-tamper e fronteira humana:**
   - Deixar `harness/baseline.json` intacto durante a implementação; a atualização do digest de `scripts/harness/dialect.py` (`uv run python scripts/harness/check_tamper.py --update`) é executada exclusivamente em tarefa humana dedicada após revisão independente.

## Consequences

- **Menor privilégio verificável (`ASI02`/`ASI03`):** subagentes somente leitura passam a declarar explicitamente `commandExecutionPolicy: off`, subagentes com shell operam em `sandbox` e `eager`/`auto` ficam vedados.
- **Compatibilidade multi-plano e multi-provedor:** `Gemini Helium` permanece como padrão disponível em todos os planos e `commandExecutionPolicy` não vaza para o frontmatter de `.claude/agents/*.md`.
- **Fan-out `read-only` com teto de custo (`LLM10`):** `/run-workflow` pode acelerar triagem e agregação multi-arquivo sem expor escrita concorrente nem execução sem `with_budget`.
- **Superfície protegida mínima:** apenas `1` arquivo protegido (`scripts/harness/dialect.py`) exige selagem humana em `harness/baseline.json`.
- **Limites explícitos:** o comportamento em runtime do binário proprietário do Google Antigravity não é testado pela suíte offline do Kûara; a validação se baseia na documentação oficial vigente e em testes determinísticos offline em `tests/harness/test_dialect.py`.

### Alternativas descartadas

- **Trocar `flash` por `Gemini 3.8 Flash`:** descartada porque `Gemini 3.x Flash` é restrito ao plano Enterprise e não é valor válido no frontmatter `.agents/agents/*.md` (`inherit`/`flash`/`pro`).
- **Usar `commandExecutionPolicy: auto` ou `eager`:** descartada por ampliar execução automática de shell fora da sandbox de SO (`ASI02`/`ASI03`).
- **Estender `scripts/harness/check_structure.py` ou `DialectAdapter`:** descartada por ampliar desnecessariamente a superfície protegida em `harness/baseline.json` e acoplar conceito exclusivo do Antigravity ao protocolo multi-provedor.
- **Liberar `/run-workflow` com `workspace="branch"` ou `type_name="self"`:** descartada por herdar ferramentas de escrita/shell do coordenador e permitir escrita concorrente fora do escopo aprovado.
