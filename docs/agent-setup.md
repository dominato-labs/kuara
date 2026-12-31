# Setup de Hooks e Runtime — Google Antigravity

Este guia documenta os contratos medidos e oficiais do **Google Antigravity** (2.0, CLI e IDE) utilizados pelo kit `ai-harness`.

## Pré-requisitos Python

| Sistema | Requisito |
| :--- | :--- |
| Windows | `python` no `PATH`, versão `>= 3.11` |
| macOS / Linux | `python3` (ou `python`) no `PATH`, versão `>= 3.11` |

Sem Python `3.11+`, o dispatcher `scripts/harness/cli.py` (na fonte) ou `<alvo>/.harness/runtime/cli.py` (nos consumidores) falha fechado em `PreToolUse` (`{"decision": "deny", "reason": ...}`).

## Contrato de Execução em `.agents/hooks.json`

1. **CWD = `.agents/`:** o Antigravity executa o comando tendo a pasta `.agents/` como diretório de trabalho. Na fonte canônica os caminhos relativos usam `../scripts/harness/cli.py`; em repositórios consumidores projetados com `cli.py init` o layout consolidado usa `../.harness/runtime/cli.py`.
2. **Sem aspas duplas no comando (`ADR-0004`):** no Windows o Antigravity escapa `"` antes de passar ao `cmd /c`, quebrando launchers entre aspas. Use exatamente:
   - Consumidor: `python ../.harness/runtime/cli.py hook <evento> --agent antigravity`
   - Fonte canônica: `python ../scripts/harness/cli.py hook <evento> --agent antigravity`
   *(em ambientes Unix sem alias `python`, ajuste para `python3`)*.
3. **Estrutura dos eventos:**
   - Agrupados (`[{"matcher": "", "hooks": [...]}]`): `PreToolUse`, `PostToolUse`.
   - Planos (`[{"type": "command", "command": "..."}]`): `SessionStart`, `Stop` (`PreInvocation` e `PostInvocation` permanecem válidos em `dialect.KNOWN_EVENTS` para hooks de terceiros, mas não são mais instalados pelo kit por serem *no-op* — [ADR-0002](adr/0002-multi-provider-unified-runtime-and-packaging.md)).

## Contratos de Input / Output por Evento

| Evento | Particularidades CLI / IDE / 2.0 | Resposta Esperada |
| :--- | :--- | :--- |
| `PreToolUse` | Envia `toolCall.name` e `toolCall.args` (`TargetFile`, `AbsolutePath`, `AbsolutePaths`, `DirectoryPath`, `File`, `CommandLine`, `ReplacementChunks`, argumentos de subagentes como `TypeName`, `Model`, `Prompt`, `Role`, `action`, `brief`). | Negado: `{"decision": "deny", "reason": "..."}`. Confirmação (ex.: abertura de PR): `{"decision": "force_ask", "reason": "..."}` no Antigravity ou `hookSpecificOutput.permissionDecision = "ask"` no Claude Code. Permitido: **stdout vazio** com saída `0` (nunca emitir `{"decision": "allow"}`, pois pularia confirmações do usuário). |
| `PostToolUse` | Na IDE pode omitir `toolCall`; quando presente, possui o mesmo `toolCall` de `PreToolUse`. | `{}` (limpa antes o journal transacional de integridade em `cli.py`). |
| `SessionStart` | Ausente na IDE em versões anteriores; presente na CLI/2.0. | `{}` quando limpo; `{"injectSteps": [{"systemMessage": {"systemMessage": "..."}}]}` se houver aviso. |
| `PreInvocation` / `PostInvocation` | Metadados comuns + `invocationNum`, `initialNumSteps` (não instalados pelo kit por serem *no-op* — [ADR-0002](adr/0002-multi-provider-unified-runtime-and-packaging.md); aceitos em `dialect.KNOWN_EVENTS` para terceiros). | `{}` (padrão no dispatcher). |
| `Stop` | CLI envia `continuationActive` + `terminationReason` (`NO_TOOL_CALL`, `MAX_INVOCATIONS`, `USER_CANCELED`, `ERROR`, ...); pode incluir `fullyIdle` (`false` encerra a pausa sem rodar `verify --fast` e preserva `mutated`/`stop.count`; `true` ou ausente segue o fluxo padrão); IDE pode enviar `model_stop`, `max_steps_exceeded`, `error` sem `continuationActive`. | Encerrar: `{"decision": "stop"}`. Solicitar correção (`verify --fast`, máx. 2 tentativas): `{"decision": "continue", "reason": "..."}`. |

## Contrato de Ferramentas de Subagentes (`PreToolUse`)

O normalizador `scripts/harness/payload.py` mapeia ferramentas de invocação e orquestração de subagentes para `kind = "subagent"`:

- **Ferramentas Antigravity:** `invoke_subagent` (argumentos: `TypeName`, `Model`, `Prompt`, `Role`) e `swarm` (argumentos: `action`, `brief`, `model`). Fixtures de referência em `tests/fixtures/payloads/antigravity/invoke_subagent.json` e `tests/fixtures/payloads/antigravity/swarm.json`.
- **Ferramentas Claude Code (nativas):** `Agent` e `Task` (argumentos: `subagent_type`, `model`, `prompt`, `description`), suportadas diretamente pelo runtime unificado ([ADR-0002](adr/0002-multi-provider-unified-runtime-and-packaging.md)).

### Normalização no Dataclass `Event`

| Campo Normalizado | Origem no Payload | Propósito |
| :--- | :--- | :--- |
| `kind` | Fixado em `"subagent"` para ferramentas mapeadas | Ativa a inspeção em guardas de roteamento e integridade |
| `subagent_type` | `TypeName` ou `subagent_type` | Identifica o papel ou tipo do subagente (`researcher`, `implementer`, `self`, `general-purpose`, etc.) |
| `model` | `Model` ou `model` | Identificador do modelo solicitado (`flash`, `flash_lite`, `sonnet`, `haiku`, etc.) |
| `action` | `action` ou `Action` | Ação solicitada na ferramenta `swarm` (`status`, `models`, `title`, `kill`, `add`, `model`) |
| `content` | Agregação recursiva de todas as strings dos argumentos (`_all_strings`) | Submete todo o texto dos argumentos ao scanner de segredos |

### Guardas Aplicadas em `PreToolUse`

1. **Varredura de Segredos (`secret_in_write`, Guarda 1):** inspeciona o campo `content` acumulado. Se contiver credenciais literais, chaves privadas, senhas ou tokens de API, a chamada é bloqueada antes de sair da sessão.
2. **Roteamento e Governança de Modelos (`subagent_routing`, Guarda 7):**
   - **Antigravity (`invoke_subagent`):** subagentes nativos (`self`, `research`) e o subagente `researcher` exigem modelo leve explícito (`flash`, `flash_lite` ou `gemini-helium-low/medium/high`, incluindo `Gemini Helium (Low/Medium/High)` e `gemini-4-helium-*`), bloqueando variantes `xhigh`/`extra`, `inherit` e modelos pesados. O subagente `implementer` exige `flash`, `flash_lite`, `gemini-helium-low/medium/high` ou `inherit` (para escalada de Tier autorizada). Outros subagentes (`planner`, `code-reviewer`, arquitetos) são permitidos.
   - **Antigravity (`swarm`):** ações somente leitura e controle de ciclo de vida (`status`, `models`, `title`, `kill`) são liberadas; ações mutantes (`add` e `model`) exigem modelo leve/médio explícito (`gemini-helium-low/medium/high`, `gemini-4-hydrogen-low/medium/high`, `gemini-4-neon-low/medium`, `claude-sonnet-5-5-low/medium`, `haiku` ou `flash`/`flash_lite`) e bloqueiam variantes `xhigh`/`extra`, `inherit`, `opus`, `pro`, `carbon`, `orchestrator` e `argon`.
   - **Claude Code (`Agent`, `Task`):** subagentes nativos (`general-purpose`, `Explore`, `Plan`, `claude`) exigem modelo leve explícito (`sonnet` ou `haiku`); modelo ausente ou pesado (`fable`, `opus`, `pro`, `inherit`) resulta em bloqueio com código de saída `2` e motivo em `stderr`.
   - **Falha Fechada:** payload sem tipo identificável (ou `swarm` sem ação) gera erro de leitura (`PayloadError`) e encerra com bloqueio determinístico em menos de 100 ms sem chamadas de rede. Detalhes em [ADR-0001](adr/0001-kuara-bootstrap-and-tamper-baseline.md) e [ADR-0003](adr/0003-context-profiles-packs-and-mcp-governance.md).

## Modelos, `commandExecutionPolicy` e `/run-workflow` (Doc Oficial)

Referência verificada na documentação oficial do Google Antigravity (`antigravity.google/docs/models`, `antigravity.google/docs/subagents` e `antigravity.google/docs/dynamic-workflows`).

### Disponibilidade de modelos por plano

- **Disponível em todos os planos (Free, Plus, Pro, Ultra e Enterprise):** `Gemini Helium` (executor padrão do `Orchestrator`) e `Gemini Hydrogen`.
- **Restritos ao plano Enterprise:** modelos nomeados `Gemini 3.8 Flash`, `Gemini 3.7 Flash`, `Gemini 3.6 Flash` e `Gemini 3.1 Pro` (não use `Gemini 3.x Flash` como padrão em templates multi-plano).

### Os 3 domínios distintos de `model`

| Domínio | Valores aceitos | Observação |
| :--- | :--- | :--- |
| Frontmatter `.agents/agents/*.md` | `inherit` \| `flash` \| `pro` | Aceita apenas os 3 tiers de frontmatter; chaves desconhecidas são descartadas silenciosamente. |
| `invoke_subagent(Model=...)` | `inherit` \| `flash_lite` \| `flash` \| `pro` \| nome explícito (ex.: `Gemini Helium (High)`) | Suporta nomes explícitos de runtime conforme o plano e as guardas em `subagent_routing`. |
| `run_workflow` (`agent(model=...)`) | `"inherit"` \| `"flash_lite"` \| `"flash"` \| `"pro"` | Não aceita nomes explícitos de runtime; use `"flash"` ou `"flash_lite"` em fan-out `read-only`. |

### Matriz de `commandExecutionPolicy` (`plugin/agents/*.md`)

A propriedade oficial `commandExecutionPolicy` aceita `off`, `auto`, `eager` e `sandbox` (padrão `sandbox`). No kit Kûara, `eager` e `auto` são vedados:

| Subagente | Política no kit | Justificativa |
| :--- | :--- | :--- |
| `researcher`, `planner` | `off` | Somente leitura, sem ferramenta de shell. |
| `implementer`, `code-reviewer`, `security-auditor` | `sandbox` | Ferramenta de shell confinada à sandbox de SO. |

### Política de `/run-workflow` (estritamente `read-only`)

O uso de `/run-workflow` no kit é restrito a fan-out `read-only` (triagem, auditoria multi-arquivo e agregação), exigindo:

- `type_name="researcher"` (ou subagente somente leitura sem ferramentas de escrita/shell e com `commandExecutionPolicy: off`), vedado `type_name="self"`;
- `workspace="inherit"`, saída estruturada em JSON Schema e modelo leve (`"flash"`/`"flash_lite"`);
- `with_budget(fn, max_tokens=..., max_agents=..., max_seconds=...)` com callable e os 3 limites obrigatórios (observando que `total_tokens` inclui `cache_read_tokens` e `max_tokens` só é verificado ao fim do turno; sem engolir `BudgetExceeded` ou `asyncio.CancelledError`);
- manutenção da vedação à escrita concorrente no mesmo módulo e a `/swarm` mutante.

## Recuperação de Integridade (`30s`)

Edições em módulos protegidos (`scripts/harness/hook.py`, `guards.py`, `payload.py`, `config.py`, etc.) gravam um snapshot temporário antes da escrita. Se o próximo hook falhar ao importar `hook`, `cli.py` restaura os bytes anteriores e retorna mensagem informativa bloqueando a chamada com segurança (`ADR-0008`). `scripts/harness/cli.py` é raiz de recuperação (`ADR-0009`).

## Inspeção de Novos Payloads

Para depurar ou registrar novos formatos de ferramenta no Antigravity, aponte temporariamente um hook local em ambiente de teste para `tools/dump_hook_payload.py`.

## Adoção em repositório existente

Use estas regras ao instalar o kit num repositório que já tem hooks, specs ou regras próprias. O roteiro de migração completo, com estas regras, está em `plugin/skills/harness-setup/resources/adocao.md`.

1. **Propriedade dos hooks.** O kit é dono só dos grupos `harness-*` e `pack-<nome>` de `.agents/hooks.json`. Os outros grupos são do projeto, e o `init` os preserva. Quando o arquivo já tem grupos do projeto, o relatório do `init` mostra `merge`. O status `conflict` aparece só quando uma entrada do kit foi alterada ou quando um pack foi retirado de `--packs`. Nesse caso, nada é gravado sem `--force`; com `--force`, o `init` troca só as entradas do kit (inclusive atualizando comandos legados `scripts/harness/` para `<alvo>/.harness/runtime/`). O tamper (`scripts/harness/check_tamper.py` na fonte; `<alvo>/.harness/runtime/check_tamper.py` no consumidor) calcula o hash só das entradas do kit, então editar um grupo do projeto não gera alerta.
2. **Sem aspas duplas.** Nenhum comando de hook contém aspas duplas (`ADR-0004`), inclusive os comandos dos grupos do projeto. O `check_structure.py` reprova o arquivo quando encontra uma.
3. **Specs legadas.** Mova as specs que não seguem o formato do kit para uma pasta `specs/_<nome>/` (exemplo: `_legado`). O `validate_spec.py --all` pula toda pasta de `specs/` cujo nome começa com `_`.
4. **Templates opcionais.** Para manter regras próprias, liste em `[init] skip_templates`, no `<alvo>/.harness/config.toml` (ou `harness.toml` em legado antes da migração), os templates que o `init` não deve gravar. Os nomes aceitos são `product`, `structure`, `tech` e `anti-patterns`. Um nome fora dessa lista reprova o `init` e o `verify.py`. A chave vale a partir do `init` seguinte: o arquivo `.agents/rules/<nome>.md` aparece com status `skipped` e não é lido nem alterado. O `AGENTS.md` nunca é pulado.

   ```toml
   [init]
   skip_templates = ["product", "anti-patterns"]
   ```
