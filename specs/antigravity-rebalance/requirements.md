# Requisitos: Rebalanceamento de Primitivas Google Antigravity

## Introdução

O Google Antigravity evoluiu suas primitivas de orquestração, modelos e configuração de subagentes, mas descarta chaves de frontmatter desconhecidas silenciosamente. Esta especificação alinha o dialeto Antigravity (`scripts/harness/dialect.py`), os subagentes nativos (`plugin/agents/*.md`), a regra `plugin/rules/behavior.md`, a skill `plugin/skills/ecosystem-audit-triage/SKILL.md` e a documentação (`docs/agent-setup.md` e `docs/adr/0018-antigravity-primitives-rebalance.md`) exclusivamente ao que está comprovado na documentação oficial vigente (`antigravity.google/docs/`), liberando `/run-workflow` em modo estritamente somente leitura (`read-only`) e formalizando `commandExecutionPolicy` e o alinhamento de `Gemini Helium` sem enfraquecer guardas ou gates.

## Glossário

- **Dialeto Antigravity**: Adaptador `AntigravityDialect` em `scripts/harness/dialect.py` que define o contrato de eventos, modelos, ferramentas e frontmatter de subagentes para o Google Antigravity.
- **commandExecutionPolicy**: Propriedade oficial do frontmatter YAML de subagentes customizados do Antigravity (`antigravity.google/docs/subagents`) com valores permitidos `off`, `auto`, `eager` e `sandbox`.
- **Dynamic Workflows (`/run-workflow`)**: Primitiva oficial do Antigravity (`antigravity.google/docs/dynamic-workflows`) que executa um script Python para orquestrar fan-out paralelo ou pipelines sequenciais com saída estruturada em JSON Schema e limites em `with_budget`.
- **Fan-out somente leitura (`read-only`)**: Execução paralela restrita a leitura, triagem, auditoria e agregação com `workspace="inherit"`, sem escrita em arquivos nem mutação de repositório ou nuvem.

## Requisitos

### Requisito 1: Validação documental e contrato de schema do dialeto Antigravity

**História:** Como mantenedor do harness multi-provedor, quero que toda chave de frontmatter, política de execução e mapeamento de modelo do dialeto Antigravity esteja respaldada na documentação oficial vigente, para evitar descarte silencioso de chaves e desvios entre provedores.

#### Critérios de Aceite

1. QUANDO o dialeto Antigravity (`scripts/harness/dialect.py`) declarar o schema de frontmatter de subagentes, os valores permitidos de `commandExecutionPolicy` e os tiers de modelo de frontmatter, o sistema DEVE expor exclusivamente chaves e valores comprovados em `antigravity.google/docs/subagents` e `antigravity.google/docs/models` (`ANTIGRAVITY_AGENT_FRONTMATTER_KEYS` com exatamente as 14 chaves oficiais, `ANTIGRAVITY_COMMAND_EXECUTION_POLICIES` igual a `{"off", "auto", "eager", "sandbox"}` e `ANTIGRAVITY_AGENT_FRONTMATTER_MODELS` igual a `{"inherit", "flash", "pro"}`).
2. QUANDO o dialeto Antigravity expuser `subagent_command_execution_policy` e cada arquivo de `plugin/agents/*.md` declarar `commandExecutionPolicy`, o sistema DEVE atribuir `off` aos subagentes somente leitura sem shell (`researcher`, `planner`) e `sandbox` aos subagentes com ferramenta de shell (`implementer`, `code-reviewer`, `security-auditor`), proibindo os valores `eager` e `auto`, proibindo `mcpServers` e proibindo qualquer chave fora de `ANTIGRAVITY_AGENT_FRONTMATTER_KEYS`.
3. QUANDO `AntigravityDialect.transform_agent` e `ClaudeDialect.transform_agent` projetarem qualquer arquivo de `plugin/agents/*.md`, o sistema DEVE preservar `commandExecutionPolicy` na projeção Antigravity e omitir `commandExecutionPolicy` do frontmatter gerado para `.claude/agents/*.md`, preservando integralmente os campos válidos do dialeto Claude Code.

### Requisito 2: Liberação controlada de `/run-workflow` estritamente somente leitura

**História:** Como engenheiro que audita múltiplos arquivos ou repositórios no Antigravity, quero utilizar `/run-workflow` em modo estritamente somente leitura para triagem e agregação determinística, para reduzir poluição de contexto sem abrir brecha para escrita concorrente descontrolada.

#### Critérios de Aceite

1. QUANDO `plugin/rules/behavior.md` orientar sobre concorrência e fan-out no Google Antigravity, o documento DEVE autorizar `/run-workflow` exclusivamente para tarefas `read-only` exigindo `type_name="researcher"` (ou subagente somente leitura sem ferramentas de escrita/shell e com `commandExecutionPolicy: off`), proibindo `type_name="self"`, exigindo `workspace="inherit"`, saída em JSON Schema, modelo leve (`flash` ou `flash_lite`) e `with_budget` com callable (`lambda:` ou `async def`) definindo simultaneamente `max_tokens`, `max_agents` e `max_seconds` (observando que `total_tokens` inclui `cache_read_tokens` e proibindo engolir `BudgetExceeded` ou `asyncio.CancelledError`), mantendo a vedação à escrita concorrente no mesmo módulo via `/swarm` e preservando o teto de `1` `implementer` sequencial por vez.
2. QUANDO `plugin/skills/ecosystem-audit-triage/SKILL.md` descrever coleta e inspeção multi-repositório ou multi-arquivo, o documento DEVE recomendar `/run-workflow` estritamente em modo `read-only` com `type_name="researcher"` (proibindo `type_name="self"`), `workspace="inherit"`, `with_budget` com callable e os 3 limites (`max_tokens`, `max_agents`, `max_seconds`, observando `cache_read_tokens` e sem engolir `BudgetExceeded`/`asyncio.CancelledError`) e modelo leve (tier `fast`, ex.: `flash`) para triagem e agregação paralela, mantendo a proibição de edição de arquivos, criação de branches/worktrees ou uso de `/swarm` mutante.
3. QUANDO `docs/agent-setup.md` documentar modelos, subagentes e orquestração no Google Antigravity, o guia DEVE registrar a disponibilidade oficial verificada (`Gemini Helium` disponível em todos os planos; modelos nomeados `Gemini 3.x Flash` restritos ao plano Enterprise), a distinção entre os 3 domínios de `model` (frontmatter `.agents/agents/*.md`: `inherit`/`flash`/`pro`; `invoke_subagent`: `inherit`/`flash_lite`/`flash`/`pro` ou nome explícito como `Gemini Helium (High)`; `run_workflow` `agent(model=...)`: `"inherit"`/`"flash_lite"`/`"flash"`/`"pro"`), a matriz de `commandExecutionPolicy` (`off` vs `sandbox`, vedados `eager` e `auto`) e a política de `/run-workflow` estritamente `read-only` com `type_name="researcher"` (proibindo `type_name="self"`).

### Requisito 3: Registro arquitetural (ADR) e verificação determinística offline

**História:** Como revisor e mantenedor do repositório canônico, quero que a alteração em módulo protegido venha acompanhada de ADR dedicado e testes determinísticos offline, para manter rastreabilidade de integridade e zero regressões.

#### Critérios de Aceite

1. QUANDO `scripts/harness/dialect.py` for alterado para expor o contrato Antigravity rebalanceado, o repositório DEVE incluir o documento `docs/adr/0018-antigravity-primitives-rebalance.md` descrevendo as evidências da documentação oficial, o escopo exato da alteração em `dialect.py`, as alternativas descartadas e a pendência humana de selagem em `harness/baseline.json`.
2. QUANDO a suíte de testes determinísticos (`uv run pytest`) e os sensores de verificação (`uv run python scripts/harness/verify.py --fast` e `uv run pyright`) forem executados após a última edição, todos os comandos DEVEM encerrar com código de saída `0`, validando o schema Antigravity, `commandExecutionPolicy`, projeção Claude Code e diretivas `read-only` de `/run-workflow` sem rede real, sem relógio real, sem `sleep` e sem `skip`.

## Fora de Escopo

- Liberar `/swarm` ou escrita concorrente em múltiplos arquivos no mesmo módulo.
- Substituir guardas determinísticos `stdlib` por classificadores baseados em LLM.
- Editar `~/.gemini/config/`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `scripts/harness/check_structure.py`, `scripts/harness/init.py` ou `harness/baseline.json` (a selagem de `harness/baseline.json` fica isolada como tarefa de executor humano).
- Incremento de versão SemVer (`0.17.0 -> 0.18.0`), atualização de `CHANGELOG.md` e regeneração do catálogo público, que serão executados apenas após o merge da issue anterior na fila de PRs.
