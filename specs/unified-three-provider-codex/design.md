# Design: Arquitetura Multi-Provedor Unificada e Provedor OpenAI Codex

## Visão Geral

Este design atende integralmente os requisitos `1.1`–`4.2` substituindo o modelo atual de transpilação textual Antigravity->Claude por uma arquitetura orientada a capacidades (`ProviderCapabilities`) que projeta **Google Antigravity**, **Claude Code** e **OpenAI Codex** a partir de uma única base neutra, `stdlib-only` e `100%` offline.

## Arquitetura

```mermaid
flowchart TD
  Neutral["Fonte Neutra: plugin/{rules,skills,agents} + harness/agents.toml"] --> Adapter["scripts/harness/dialect.py (ProviderCapabilities)"]
  Adapter --> AG["AntigravityDialect (.agents/hooks.json, .agents/rules/, .agents/agents/*.md, .agents/skills/)"]
  Adapter --> CC["ClaudeDialect (.claude/settings.json, CLAUDE.md, .claude/rules/, .claude/agents/*.md, .claude/skills/)"]
  Adapter --> CX["CodexDialect (.codex/hooks.json, .codex/rules/kuara.rules, .codex/config.toml, .codex/agents/*.toml, .agents/skills/)"]
  CX --> Payload["scripts/harness/payload.py (_extract_apply_patch + spawn_agent)"]
  Payload --> Hook["scripts/harness/hook.py (polimórfico: exit 2 em ask/deny, PreCompact, Stop JSON)"]
```

## Componentes e Contratos

| Componente | Interface e Contrato | Requisitos |
| :--- | :--- | :--- |
| `scripts/harness/config.py` | `SUPPORTED_PROVIDERS = ("antigravity", "claude", "codex")`; `resolve_repo_root` com busca ascendente segura até `.harness/` ou `.codex/`; `SubagentRoutingConfig.light_codex_tokens` | `1.1`, `2.2`, `2.3` |
| `scripts/harness/dialect.py` | `ProviderCapabilities`, `CodexDialect`, compilador de `harness/agents.toml` para `.md` (Antigravity/Claude) e `.toml` (Codex), protocolo polimórfico de respostas de hook | `1.1`, `1.2`, `2.3` |
| `scripts/harness/payload.py` | `AGENTS = ("antigravity", "claude", "codex")`; `_extract_apply_patch(raw: str) -> tuple[tuple[str, ...], str]`; suporte a `exec_command`, `spawn_agent`, `followup_task` | `2.1`, `2.2` |
| `scripts/harness/hook.py` & `src/kuara/cli.py` | Despacho polimórfico via adaptador; `ask(..., agent="codex")` retorna `Response(2, stderr=...)` (*fail-closed*); `PreCompact` + `SessionStart(source=="compact")` ativos para `codex` | `2.3` |
| `scripts/harness/_guards_integrity.py` & `_guards_workflow.py` | Proteção de `.codex/{hooks.json,config.toml,rules,agents,instructions}` e `~/.codex` / `$CODEX_HOME`; `_check_codex_subagent_routing` | `2.2`, `2.4` |
| `scripts/harness/init.py` & `tools/install.py` | Plano deduplicado por caminho + SHA-256 (`.agents/skills/`, `AGENTS.md`); emissão de `.codex/rules/kuara.rules`; merge delimitado em `.codex/config.toml` validado por `tomllib.loads`; bloqueio de `--target` em `~/.codex` / `$CODEX_HOME` | `3.1` |
| `scripts/harness/mcp_catalog.py` & `doctor.py` | `SNIPPET_CLIENTS` com `"codex"`; auditoria passiva de `[mcp_servers]` e `shell_environment_policy.ignore_default_excludes` em `.codex/config.toml` | `3.2` |
| `scripts/harness/check_structure.py` & `validate_spec.py` | Remoção de `\.codex\b` em `LEAK_TERMS`; validação de `.codex-plugin/plugin.json`, `plugin/.codex-plugin/plugin.json` e `.agents/plugins/marketplace.json`; teto `32768` B; `.codex/` em `PROTECTED_PATH_PREFIXES` | `1.3`, `3.3` |
| `plugin/skills/openai-responses-api/` | `SKILL.md` (`<= 5000` B LF, polaridade negativa) + `references/responses-and-agents-sdk.md` | `4.1` |

## Tratamento de Erros

- `apply_patch` sem cabeçalho `*** Add/Update/Delete File:` ou `*** Move to:` válido lança `PayloadError` em `PreToolUse`, fazendo `hook.py` bloquear a chamada com `exit 2` e mensagem em `stderr`.
- Merge do bloco gerenciado em `.codex/config.toml` que produza erro em `tomllib.loads` (por exemplo, chave raiz duplicada inserida manualmente pelo usuário) lança `InitError` antes de qualquer gravação em disco.
- Divergência de hash SHA-256 caso dois provedores tentem projetar conteúdos diferentes para o mesmo caminho compartilhado lança `InitError` determinístico durante a montagem do plano em `init.py`.

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Neutralizar `plugin/` com verbos de capacidade e compilar subagentes via `harness/agents.toml`. | 2027-01-01 | Elimina fragilidade de regex em PT-BR e corrige consumo direto via Marketplace (`obra/superpowers`, `compound-engineering PR #2228`). | Criar `_CODEX_TOOL_MAP` por regex - descartada por corromper prosa e não funcionar fora do `init.py`. |
| D2 | Retornar `exit 2` em `hook.ask(agent="codex")` e projetar `.codex/rules/kuara.rules` com `decision = "prompt"`. | 2027-01-01 | Doc oficial (`developers.openai.com/codex/hooks`): `permissionDecision: "ask"` não é suportado e falha aberto. | Emitir `permissionDecision: "ask"` - descartada por permitir abertura de PR sem aprovação humana. |
| D3 | Gerenciar `.codex/config.toml` via bloco delimitado validado por `tomllib.loads` e isolar hooks em `.codex/hooks.json`. | 2027-01-01 | Preserva invariante `stdlib-only` (`ADR-0002`) sem destruir comentários ou `[mcp_servers]` do desenvolvedor. | Sobrescrever `.codex/config.toml` inteiro ou adicionar `tomli-w` - descartada por perda de dados do usuário ou quebra do `stdlib-only`. |
| D4 | Apontar `.agents/plugins/marketplace.json` para `"./plugin"` e manter `plugin/plugin.json` sem `$schema` externo. | 2027-01-01 | O registro local aponta para o pacote distribuível em `./plugin`, com SemVer obtido do manifesto desse diretório. `plugin/plugin.json` preserva as oito chaves existentes. | Apontar para a raiz do repositório distribuiria o pacote inteiro. |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| ASI02 / ASI03 agência excessiva ou bypass de guarda | Edição de arquivo sensível/protegido via `apply_patch` ou bypass de `pr_confirmation` por retorno `"ask"` não suportado no Codex. | Parser `_extract_apply_patch` *fail-closed* extraindo todos os caminhos (inclusive origem e destino de `Move to`); `hook.ask(agent="codex")` retorna `exit 2`; `.codex/rules/kuara.rules` impõe `decision = "prompt"`/`"forbidden"` *in-process*; `_guards_integrity.py` protege `.codex/` e `~/.codex/`. | `test_payload_apply_patch_*`, `test_hook_codex_*`, `test_privileged_config_codex_*` e `verify.py --fast` |
| LLM01 injeção de prompt indireta | Conteúdo hostil em `specs/*/progress.md` reinjetado pós-compactação ou auto-ingestão indevida de `AGENTS.md` interno do plugin. | Reuso integral do sanitizador anti-LLM01/anti-EchoLeak (`4096` B, `O_NOFOLLOW`) de `PreCompact` -> `SessionStart(source=="compact")`; renomeação de `plugin/rules/AGENTS.md` para `global-contract.md`. | `untrusted` (`check_untrusted.py`) + `test_hook_codex_pre_compact_sanitization` |
| LLM02 vazamento de segredos em ambiente/MCP | `shell_environment_policy.ignore_default_excludes = true` (default Codex) ou segredos literais em `[mcp_servers]` / `apply_patch`. | `secret_in_write` inspeciona linhas `+` de `apply_patch` e argumentos `mcp__*`; `mcp_catalog.py` exige `env_vars`/`env_http_headers`; `doctor.py` alerta quando `ignore_default_excludes` não é `false`. | `secrets` (`check_secrets.py`), `test_mcp_catalog_codex_snippets` e `test_doctor_codex_env_policy` |
| LLM10 consumo excessivo de tokens/carteira | Subagentes de pesquisa despachados em `gpt-6.3-astra` ou com esforço `xhigh`/`max`/`ultra`, ou truncamento silencioso acima de `32 KiB`. | `_check_codex_subagent_routing` restringe `researcher`/`explorer` a modelos leves (`gpt-6-luna`/`terra`/`sol`); `check_structure.py` valida teto de `32768` B; `config.codex.toml` explicita `[features] omit_skill_descriptions = false`. | `test_subagent_routing_codex_*` e `structure` (`check_structure.py`) |
| MCP09 shadow MCP servers | Inclusão de `mcpServers` ou `hooks` não auditados nos manifestos de marketplace do Codex. | `check_native_manifests` barra `mcpServers`, `.mcp.json`, `mcp_config.json` e `hooks` nos manifestos distribuíveis. | `structure` (`check_structure.py`) + `test_native_manifests_codex` |

O contrato publicado de `PreToolUse` não expõe uma aprovação humana vinculada ao comando. `permission_mode` descreve o modo da sessão. Quando `pr_confirmation` disparar no Codex, a resposta bloqueia a chamada e encaminha a operação para execução humana. A regra nativa `prompt` permanece como defesa adicional nos comandos cobertos quando a camada de projeto estiver confiável. O desenho não depende de uma segunda execução do hook após aprovação nem declara cobertura para ferramentas fora dos hooks documentados.

A mesclagem de `.codex/config.toml` começa pela leitura do TOML externo ao bloco. O bloco único é emitido antes do conteúdo manual, com chaves pontuadas e sem cabeçalhos de tabela. Assim, uma chave raiz gerenciada continua na raiz e as chaves raiz manuais seguintes mantêm seu escopo. Acrescentar chaves raiz depois de uma tabela TOML as colocaria dentro dela. Se `features` ou `shell_environment_policy` já existir fora do bloco, o gerador omite essa tabela quando o valor manual esperado estiver presente (`omit_skill_descriptions = false` ou `ignore_default_excludes = false`). Se o valor estiver ausente ou divergente, o gerador retorna `InitError` com a chave a ajustar, sem alterar o arquivo. A validação com `tomllib.loads` compara a configuração externa antes e depois e rejeita mudança de valor ou escopo.

A guarda inclui `.codex`, `.codex/rules`, `.codex/agents`, `.codex/instructions` e suas pastas `core`, `packs` e `policies` em `_PRIVILEGED_PARENTS`, bloqueando mutações dos diretórios que contêm os controles. A guarda e os validadores de destino em `init.py` e `tools/install.py` ignoram `CODEX_HOME` vazio ou com apenas espaços, expandem `~` e resolvem symlinks antes de comparar com o destino, sem deixar de proteger o diretório Codex global padrão.

Toda resposta Codex com `exit 2` inclui um motivo não vazio em `stderr`. Para `Stop`, o Kûara emite apenas `decision` e `reason` quando pede continuação e usa saída vazia para encerrar. Para `PostToolUse`, usa saída vazia no sucesso e, quando necessário, somente campos de aviso documentados, sem `updatedMCPToolOutput`. Testes de contrato em `test_hook.py` verificam essas respostas e o motivo de bloqueio.

Os recursos desabilitados nos perfis de pesquisa e planejamento reduzem as ferramentas disponíveis. As permissões do pai continuam valendo e a cobertura do hook depende do cliente e da revisão de confiança do projeto.

## Estratégia de Testes

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| 1.1, 1.2, 1.3 | Unitário | `tests/harness/test_dialect.py`, `tests/harness/test_check_structure.py` | Verifica `ProviderCapabilities`, compilação `.md`/`.toml` dos 5 subagentes e orçamento `32768` B |
| 2.1, 2.2, 2.3, 2.4 | Unitário | `tests/harness/test_payload.py`, `tests/harness/test_hook.py`, `tests/harness/test_guards.py` | Cobre `apply_patch` (add/update/delete/move/malformed), `spawn_agent`, `exit 2` em `ask`, `PreCompact` e proteção de `.codex/` |
| 3.1, 3.2, 3.3 | Integração offline | `tests/harness/test_init.py`, `tests/harness/test_doctor_mcp_audit.py`, `tests/harness/test_mcp_catalog.py` | Valida deduplicação de `.agents/skills/` em `--agent all`, merge de `.codex/config.toml` preservando comentários e manifestos Codex |
| 4.1, 4.2 | Avaliação / Gate | `tests/skill_evals/test_skill_triggers.py` + `verify.py --fast` | Valida teto `<= 5000` B LF, polaridade negativa e triggers da skill `openai-responses-api` |
