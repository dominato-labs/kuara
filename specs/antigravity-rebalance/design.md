# Design: Rebalanceamento de Primitivas Google Antigravity

## Visão Geral

Este design atende integralmente os requisitos `1.1`, `1.2`, `1.3`, `2.1`, `2.2`, `2.3`, `3.1` e `3.2` com alteração cirúrgica, `stdlib-only` e `100%` offline.

A validação prévia na documentação oficial vigente do Google Antigravity (`antigravity.google/docs/`, verificada em `2026-12-31`) confirmou:

1. **Modelos (`antigravity.google/docs/models`):** `Gemini Helium` está disponível em **todos os planos** (Free, Google AI Plus, Google AI Pro, Google AI Ultra e Enterprise) e é o executor padrão do `Orchestrator`. Já os modelos nomeados `Gemini 3.8 Flash`, `Gemini 3.7 Flash`, `Gemini 3.6 Flash` e `Gemini 3.1 Pro` são **exclusivos do plano Enterprise**.
2. **Frontmatter de subagentes (`antigravity.google/docs/subagents`):** as 14 chaves oficiais são `name`, `description`, `tools`, `excludeDefaultComponents`, `mainAgent`, `subagent`, `model`, `commandExecutionPolicy`, `mcpServers`, `skills`, `plugins`, `rules`, `agents` e `hooks`. A propriedade `model` no frontmatter aceita apenas os tiers `inherit`, `flash` ou `pro` (distintos dos identificadores de runtime aceitos por `invoke_subagent`, como `Gemini Helium (High)`). A propriedade `commandExecutionPolicy` é oficial com valores `off`, `auto`, `eager` e `sandbox` (padrão `sandbox`).
3. **Dynamic Workflows (`antigravity.google/docs/dynamic-workflows` e `choosing-an-agent-pattern`):** `/run-workflow` está disponível em **todos os planos** (App, CLI e SDK), executa um script Python com `parallel()`, `pipeline()`, `phase()`, `agent(prompt, schema, role, type_name, workspace, model)` e `with_budget(max_tokens, max_agents, max_seconds)`, sem quadro compartilhado e com saída estruturada em JSON Schema.

Como `_AG_TIER_MODELS` e `_AG_SUBAGENT_MODELS` em `scripts/harness/dialect.py` já alinham `balanced`/`implementer` com `Gemini Helium (High)` e `fast`/`researcher` com `flash` (sem referenciar `Gemini 3.x Flash`), não há quebra de contrato existente: a mudança formaliza o schema oficial de frontmatter e `commandExecutionPolicy` em `dialect.py` e `plugin/agents/*.md`, libera `/run-workflow` estritamente em modo `read-only` na regra e na skill de auditoria, e registra as evidências em `docs/agent-setup.md` e `docs/adr/0018-antigravity-primitives-rebalance.md`.

## Arquitetura

```mermaid
flowchart LR
  Docs["Doc oficial Antigravity (models, subagents, dynamic-workflows)"] --> Dialect["scripts/harness/dialect.py (schema + commandExecutionPolicy)"]
  Docs --> Agents["plugin/agents/*.md (off / sandbox)"]
  Docs --> Policy["plugin/rules/behavior.md + ecosystem-audit-triage/SKILL.md (/run-workflow read-only)"]
  Docs --> Guide["docs/agent-setup.md + docs/adr/0018"]
  Dialect --> Tests["tests/harness/test_dialect.py (offline determinístico)"]
  Agents --> Tests
  Agents --> ClaudeProj["ClaudeDialect.transform_agent (omite commandExecutionPolicy)"]
  ClaudeProj --> Tests
  Policy --> Tests
```

Componentes e localização:

- `scripts/harness/dialect.py`: único módulo protegido sob `scripts/harness/` tocado; declara as constantes oficiais do frontmatter Antigravity e expõe `subagent_command_execution_policy` em `AntigravityDialect`.
- `plugin/agents/*.md`: declara `commandExecutionPolicy: off` em `researcher.md` e `planner.md`, e `commandExecutionPolicy: sandbox` em `implementer.md`, `code-reviewer.md` e `security-auditor.md`.
- `plugin/rules/behavior.md`: autoriza `/run-workflow` exclusivamente para fan-out `read-only` exigindo `type_name="researcher"` (ou outro subagente sem tools de escrita/shell e com `commandExecutionPolicy: off`, proibindo `type_name="self"`), `workspace="inherit"`, modelo leve (`flash`/`flash_lite`), JSON Schema e `with_budget` com callable (`lambda:` ou `async def`) definindo simultaneamente `max_tokens`, `max_agents` e `max_seconds` (alertando que `total_tokens` inclui `cache_read_tokens` e proibindo engolir `BudgetExceeded`/`asyncio.CancelledError`), preservando a vedação a `/swarm` mutante e a escrita concorrente no mesmo módulo.
- `plugin/skills/ecosystem-audit-triage/SKILL.md`: recomenda `/run-workflow` estritamente `read-only` com `type_name="researcher"` (vedado `type_name="self"`), `workspace="inherit"`, `with_budget` com callable e 3 limites obrigatórios (`max_tokens`, `max_agents`, `max_seconds`) e modelo leve para triagem e inspeção paralela multi-arquivo/multi-repositório.
- `docs/agent-setup.md`: documenta a matriz de disponibilidade de modelos por plano, os 3 domínios distintos de `model` (frontmatter `.agents/agents/*.md`, `invoke_subagent(Model=...)` e `run_workflow` `agent(model=...)`), `commandExecutionPolicy` e o uso controlado de `/run-workflow`.
- `docs/adr/0018-antigravity-primitives-rebalance.md`: registra a decisão arquitetural, a superfície mínima em `scripts/harness/dialect.py` e a selagem humana pendente de `harness/baseline.json`.
- `tests/harness/test_dialect.py`: adiciona testes unitários determinísticos offline cobrindo todos os critérios `1.1`–`3.2`.

## Componentes e Contratos

| Componente | Interface pública (assinatura, entradas, saídas, erros) | Requisitos |
| :--- | :--- | :--- |
| `scripts/harness/dialect.py` | Constantes `ANTIGRAVITY_COMMAND_EXECUTION_POLICIES: frozenset[str]`, `ANTIGRAVITY_AGENT_FRONTMATTER_KEYS: frozenset[str]`, `ANTIGRAVITY_AGENT_FRONTMATTER_MODELS: frozenset[str]`; propriedade `AntigravityDialect.subagent_command_execution_policy -> Mapping[str, str]` | `1.1`, `1.2` |
| `plugin/agents/*.md` | Frontmatter YAML com `commandExecutionPolicy: off` (`researcher`, `planner`) ou `commandExecutionPolicy: sandbox` (`implementer`, `code-reviewer`, `security-auditor`) | `1.1`, `1.2` |
| `ClaudeDialect.transform_agent` | `(name: str, text: str) -> str`; reconstrói frontmatter Claude sem propagar `commandExecutionPolicy` | `1.3` |
| `plugin/rules/behavior.md` | Seção `## 0` com diretiva de `/run-workflow` estritamente `read-only` (`workspace="inherit"`, `with_budget`, `flash`/`flash_lite`, JSON Schema) e manutenção do bloqueio a escrita concorrente | `2.1` |
| `plugin/skills/ecosystem-audit-triage/SKILL.md` | Seção `## 2` recomendando `/run-workflow` `read-only` para triagem/agregação paralela | `2.2` |
| `docs/agent-setup.md` | Seção de modelos por plano, `commandExecutionPolicy` e `/run-workflow` `read-only` | `2.3` |
| `docs/adr/0018-antigravity-primitives-rebalance.md` | ADR-0018 formalizando o rebalanceamento e a selagem humana de `harness/baseline.json` | `3.1` |
| `tests/harness/test_dialect.py` | Testes determinísticos offline validando constantes, frontmatter de `plugin/agents/*.md`, projeção Claude e regras `read-only` | `1.1`, `1.2`, `1.3`, `2.1`, `2.2`, `3.2` |

## Modelo de Dados

Constantes imutáveis em `scripts/harness/dialect.py`:

```python
ANTIGRAVITY_COMMAND_EXECUTION_POLICIES: frozenset[str] = frozenset(
    {"off", "auto", "eager", "sandbox"}
)
ANTIGRAVITY_AGENT_FRONTMATTER_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "description",
        "tools",
        "excludeDefaultComponents",
        "mainAgent",
        "subagent",
        "model",
        "commandExecutionPolicy",
        "mcpServers",
        "skills",
        "plugins",
        "rules",
        "agents",
        "hooks",
    }
)
ANTIGRAVITY_AGENT_FRONTMATTER_MODELS: frozenset[str] = frozenset({"inherit", "flash", "pro"})
_AG_SUBAGENT_COMMAND_EXECUTION_POLICY: Mapping[str, str] = MappingProxyType(
    {
        "researcher": "off",
        "planner": "off",
        "implementer": "sandbox",
        "code-reviewer": "sandbox",
        "security-auditor": "sandbox",
    }
)
```

## Tratamento de Erros

- Chaves desconhecidas ou políticas inválidas (`eager` ou valor fora de `ANTIGRAVITY_COMMAND_EXECUTION_POLICIES`) em `plugin/agents/*.md` falham nos testes unitários de `tests/harness/test_dialect.py` com mensagem explícita identificando o arquivo e a chave/valor violador.
- `scripts/harness/check_structure.py` continua validando YAML, `name`, `description`, `subagent`, `mainAgent`, `model`, `tools` e vocabulário de veredito sem precisar ser alterado.
- Como `scripts/harness/dialect.py` está no perímetro de `harness/baseline.json`, `check_tamper.py` apontará divergência apenas desse arquivo até a selagem humana (`uv run python scripts/harness/check_tamper.py --update`), registrada em tarefa dedicada `- _Executor: humano_`.

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Manter `_AG_TIER_MODELS` e `_AG_SUBAGENT_MODELS` com `Gemini Helium (High)` (`balanced`/`implementer`) e `flash` (`fast`/`researcher`), sem referenciar `Gemini 3.x Flash`. | 2026-12-31 | Evidência oficial (`antigravity.google/docs/models`): `Gemini Helium` disponível em todos os planos; `Gemini 3.x Flash` restrito a Enterprise. | Trocar `flash` por `Gemini 3.8 Flash` - descartada por indisponibilidade fora do plano Enterprise e por não ser valor válido de frontmatter (`inherit`/`flash`/`pro`). |
| D2 | Declarar `commandExecutionPolicy: off` para `researcher`/`planner` e `sandbox` para `implementer`/`code-reviewer`/`security-auditor`, proibindo `eager`. | 2026-12-31 | Evidência oficial (`antigravity.google/docs/subagents`) + menor privilégio (`ASI02`/`ASI03`). | Usar `auto` ou `eager` - descartada por ampliar execução automática fora da sandbox de SO. |
| D3 | Restringir a superfície protegida em `scripts/harness/` apenas a `scripts/harness/dialect.py`, sem alterar `check_structure.py`, `init.py` ou `DialectAdapter`. | 2026-12-31 | Mudança cirúrgica e menor impacto em `harness/baseline.json` (1 arquivo protegido em vez de 3). | Estender `check_structure.py` e o protocolo `DialectAdapter` - descartada por ampliar superfície anti-tamper e acoplar atributo específico do Antigravity ao protocolo multi-provedor. |
| D4 | Liberar `/run-workflow` apenas para fan-out `read-only` (`workspace="inherit"`, `with_budget`, `flash`/`flash_lite`, JSON Schema), mantendo proibição de escrita concorrente e `/swarm` mutante. | 2026-12-31 | Alinhamento com escopo da issue #33 e controle de custo/agência (`LLM10`, `ASI02`). | Liberar `/run-workflow` com `workspace="branch"` para edição paralela - descartada por risco de conflitos e regressão de controle de escopo. |
| D5 | Reservar `docs/adr/0018-antigravity-primitives-rebalance.md` e adiar bump de versão/CHANGELOG/catálogo para após o merge da issue anterior na fila. | 2026-12-31 | Evitar colisão de número de ADR (`0017`) e conflito de release na fila de PRs críticos. | Criar ADR-0017 ou antecipar release `v0.18.0` - descartada por colisão garantida com a branch à frente na fila. |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM01 / ASI01 injeção de prompt indireta | Dados lidos em fan-out paralelo via `/run-workflow` na triagem multi-arquivo ou multi-repositório. | Regras exigem tratamento estrito como dado passivo e saída limitada por JSON Schema; `check_untrusted.py` monitora arquivos versionados. | `untrusted` (`check_untrusted.py`) + teste de diretiva `read-only` em `tests/harness/test_dialect.py` |
| LLM02 vazamento de segredo ou PII | Exposição acidental de credenciais, caminhos absolutos ou termos internos em specs, ADR ou regras. | Varredura de segredos e higiene OSS obrigatória em todo arquivo alterado. | `secrets` (`check_secrets.py`) + `repo-oss-hygiene` (`check_oss_hygiene.py`) |
| LLM10 consumo ilimitado (denial-of-wallet) | Fan-out sem teto de agentes, tempo ou tokens em `/run-workflow`, ou captura indevida de cancelamento de orçamento (`BudgetExceeded`/`asyncio.CancelledError`). | `plugin/rules/behavior.md` e `ecosystem-audit-triage/SKILL.md` exigem `with_budget` recebendo callable (`lambda:` ou `async def`) com os 3 limites obrigatórios (`max_tokens`, `max_agents`, `max_seconds`, observando que `total_tokens` inclui `cache_read_tokens`), proibição de engolir `BudgetExceeded`/`asyncio.CancelledError` e modelo leve (`flash`/`flash_lite`). | Teste unitário em `tests/harness/test_dialect.py` validando exigência de `with_budget`, callable, 3 limites e não-supressão de `BudgetExceeded` |
| ASI02 / ASI03 agência ou privilégio excessivo | Subagentes somente leitura com execução automática de shell (`eager`/`auto`), `type_name="self"` em `/run-workflow` herdando tools de escrita/shell do coordenador, escrita paralela via `/run-workflow`/`/swarm`, ou alteração não autorizada de baseline anti-tamper. | `commandExecutionPolicy: off` em `researcher`/`planner`, `sandbox` nos demais (nunca `eager` nem `auto`); `/run-workflow` restrito a `read-only` exigindo `type_name="researcher"` (vedado `type_name="self"`) e `workspace="inherit"`; `harness/baseline.json` selado exclusivamente por humano. | Testes de `commandExecutionPolicy`, `ANTIGRAVITY_AGENT_FRONTMATTER_KEYS`, paridade de projeção e diretiva `type_name="researcher"` em `tests/harness/test_dialect.py` + `structure` + tarefa `- _Executor: humano_` |
| MCP03 / MCP09 ferramenta envenenada ou servidor não aprovado | Inclusão indevida de `mcpServers` nos subagentes do plugin. | Nenhum arquivo de `plugin/agents/*.md` declara `mcpServers`; nenhuma configuração MCP é criada ou alterada. | `structure` (`check_structure.py`) + inspeção de chaves em `tests/harness/test_dialect.py` |

Considerado e não coberto: validação comportamental em tempo de execução do binário proprietário do Google Antigravity - fora de escopo porque a suíte do Kûara é estritamente determinística e offline; mitigada pela validação prévia direta na documentação oficial (`antigravity.google/docs/`).

## Estratégia de Testes

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| 1.1 | Unitário | `test_antigravity_frontmatter_schema_and_policy_constants` | Valida exatidão das 14 chaves oficiais, 4 políticas válidas e 3 tiers de frontmatter em `dialect.py` |
| 1.2 | Unitário | `test_plugin_agents_antigravity_frontmatter_and_command_execution_policy` | Lê `plugin/agents/*.md`, rejeita chaves desconhecidas e `mcpServers`, exige `off` em `researcher`/`planner`, `sandbox` nos demais e proíbe `eager` e `auto` |
| 1.3 | Unitário | `test_provider_agent_projection_preserves_or_omits_command_execution_policy` | Valida que `AntigravityDialect.transform_agent` preserva `commandExecutionPolicy` e `ClaudeDialect.transform_agent` o omite em `.claude/agents/*.md` |
| 2.1 | Unitário | `test_behavior_rule_authorizes_readonly_run_workflow_only` | Verifica presença de `/run-workflow`, `read-only`, `workspace="inherit"`, `with_budget` e vedação à escrita concorrente em `plugin/rules/behavior.md` |
| 2.2 | Unitário | `test_ecosystem_audit_triage_recommends_readonly_run_workflow` | Verifica recomendação `read-only` de `/run-workflow` com `with_budget` e vedação a mutações em `plugin/skills/ecosystem-audit-triage/SKILL.md` |
| 2.3 | Unitário | `test_agent_setup_documents_antigravity_models_policy_and_run_workflow` | Verifica documentação de `Gemini Helium`, restrição Enterprise de `Gemini 3.x Flash`, `commandExecutionPolicy` e `/run-workflow` em `docs/agent-setup.md` |
| 3.1 | Unitário | `test_adr_0018_present_with_required_sections` | Verifica existência de `docs/adr/0018-antigravity-primitives-rebalance.md` com `Context`, `Decision`, `Consequences` e referência a `harness/baseline.json` |
| 3.2 | Integração local | `uv run python scripts/harness/verify.py --fast && uv run pytest && uv run pyright` | Execução real após última edição, código de saída `0`, determinística e offline |
