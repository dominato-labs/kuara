# Requisitos: wave-p1b-arch-refactor-fleet

## Introdução

A Onda P1-B do Kûara (`v0.3.0 -> v0.4.0`, governada pelo `ADR-0006`) executa cinco frentes de refatoração arquitetural e governança multi-repositório mantendo 100% do contrato de segurança *fail-closed*, do runtime `stdlib-only` e da compatibilidade com consumidores Antigravity e Claude Code: (1) substituição das cadeias `.replace()` em `scripts/harness/dialect.py` por tabelas semânticas declarativas (`ARCH-02`); (2) consolidação da segmentação e tokenização shell duplicada em `scripts/harness/_shell_tokens.py` (`ARCH-05`); (3) fatiamento de `scripts/harness/guards.py` em módulos planos por domínio com *lazy import* em `scripts/harness/hook.py` e redução de complexidade ciclomática para `<= 20` (`ARCH-06`); (4) modularização de `packages/spec-board-mcp/src/ui/shell.ts` com preservação dos artefatos `dist/` e aderência a `harness/mcp-catalog.toml` (`ARCH-07a`); e (5) introdução do subcomando `kuara fleet` (`status` e `upgrade`) em `scripts/harness/fleet.py` (`ARCH-07b`), acompanhado da sincronização de versão `0.4.0` e de uma única fatia humana consolidada para arquivos sob governança humana.

## Glossário

- **Tabela semântica declarativa**: Estrutura imutável de mapeamento em `scripts/harness/dialect.py` que declara explicitamente regras de tradução de caminhos, ferramentas, modelos/tiers e diretivas entre os dialetos Antigravity e Claude Code.
- **Módulo plano**: Arquivo Python diretamente sob `scripts/harness/` (por exemplo, `scripts/harness/_shell_tokens.py` e `scripts/harness/_guards_*.py`), sem criação de subdiretórios ou subpacotes sob `scripts/harness/`.
- **Consumidor Thin-Repo**: Repositório de projeto inicializado no modo padrão do Kûara sem cópia local de `.harness/runtime/`, delegando o runtime ao pacote `kuara` instalado.
- **Consumidor `--vendored`**: Repositório de projeto inicializado com cópia embarcada do runtime em `.harness/runtime/`.
- **Complexidade ciclomática**: Métrica determinística calculada sobre a AST de cada função Python (`1 + número de desvios de fluxo`: `if`, `elif`, `for`, `async for`, `while`, `except`, `with`, `async with`, operadores booleanos `and`/`or`, `assert`, compreensões com filtro e casos `match`/`case`).
- **Fatia humana consolidada**: Tarefa única e contígua em `tasks.md` marcada com `- _Executor: humano_` que agrupa todas as alterações em arquivos sob governança exclusiva do humano (`scripts/harness/cli.py`, `src/kuara/cli.py`, eventual `harness/core.toml` e atualização de `harness/baseline.json`).
- **Perímetro anti-tamper**: Conjunto de arquivos protegidos por `harness/baseline.json` (`check_tamper.py`), `guards.harness_integrity` (`_RUNTIME_PREFIXES`) e `_PROTECTED_FILENAMES` em `scripts/harness/cli.py`.
- **Arquivos `project-owned`**: Arquivos pertencentes ao repositório consumidor (como `AGENTS.md`, `harness.toml`, `.harness/project/*.md`, `docs/`, código de aplicação e `specs/`) que não podem ser sobrescritos silenciosamente por `kuara fleet upgrade`.

## Requisitos

### Requisito 1: Tabela semântica declarativa de tradução de dialetos (`ARCH-02`)

**História:** Como mantenedor do Kûara, quero substituir as cadeias `.replace()` de `scripts/harness/dialect.py` por tabelas semânticas declarativas imutáveis, para eliminar traduções implícitas e garantir cobertura determinística de todos os modelos, ferramentas e caminhos entre Antigravity e Claude Code.

#### Critérios de Aceite

1. QUANDO `scripts/harness/dialect.py` transformar caminhos, ferramentas, agentes ou skills para o dialeto Claude Code (`_adapt_claude_paths`, `_adapt_claude_tools`, `ClaudeDialect.transform_agent` e `ClaudeDialect.transform_skill_markdown`), o módulo DEVE aplicar regras definidas em tabelas semânticas declarativas imutáveis (`tuple` ou `MappingProxyType`) cobrindo caminhos `.agents/` para `.claude/`, ferramentas Antigravity para Claude, modelos/tiers (`Gemini Helium`, `flash`, `flash_lite`, `inherit`), remoção de `send_message` e adaptações de `AGENTS.md`.
2. QUANDO os testes existentes em `tests/harness/test_dialect.py` e `tests/harness/test_init.py` forem executados sobre o módulo refatorado, o tradutor DEVE produzir 100% das traduções esperadas para Antigravity e Claude Code com zero regressões e zero referências residuais a ferramentas ou modelos do dialeto de origem nos artefatos convertidos.
3. QUANDO a suíte `tests/harness/test_dialect.py` executar o teste determinístico de cobertura de tradução, o teste DEVE inspecionar todos os modelos, ferramentas e caminhos conhecidos do dialeto Antigravity presentes em `plugin/` e `scripts/harness/dialect.py` e DEVE falhar SE qualquer item conhecido não possuir regra declarada na tabela semântica ou não traduzir para o equivalente esperado no dialeto Claude.
4. ENQUANTO o módulo `scripts/harness/dialect.py` permanecer em produção, ele DEVE importar apenas módulos da biblioteca padrão do Python (`stdlib-only`) e passar em `uv run pyright` no modo `strict` com zero erros.

### Requisito 2: Módulo `stdlib-only` compartilhado de tokenização shell (`ARCH-05`)

**História:** Como engenheiro de segurança do harness, quero consolidar a segmentação e tokenização de comandos shell em `scripts/harness/_shell_tokens.py`, para eliminar a duplicação entre o núcleo de guardas e os scripts de pack com comportamento idêntico em todos os modos de instalação.

#### Critérios de Aceite

1. QUANDO comandos shell forem analisados pelo harness ou pelos packs consumidores, `scripts/harness/_shell_tokens.py` DEVE fornecer funções `stdlib-only` em módulo plano para: segmentação top-level por `;`, `&&`, `||`, `|`, `&` e `\n` respeitando aspas, escapes, `$(...)` e backticks; tokenização tolerante a aspas desbalanceadas; extração de subshells `$(...)` e backticks; remoção de aspas externas; e *unwrap* de wrappers e palavras-chave shell.
2. QUANDO o código de `scripts/harness/guards.py` (ou submódulo `_guards_shell.py`), `harness/packs/terraform/scripts/terraform_guard.py` e `harness/packs/github/scripts/check_github_workflows.py` executar análise de comandos shell, os 3 módulos DEVEM importar e reutilizar `scripts/harness/_shell_tokens.py`, removendo as implementações duplicadas de parsing shell nesses arquivos.
3. QUANDO `harness/packs/terraform/scripts/terraform_guard.py` ou `harness/packs/github/scripts/check_github_workflows.py` for executado em qualquer um dos 4 contextos — (a) checkout fonte do Kûara, (b) consumidor `--vendored` com `.harness/runtime/_shell_tokens.py`, (c) consumidor Thin-Repo padrão sem `.harness/runtime/` no repositório consumidor, ou (d) invocação standalone direta via `python` ou `importlib.util.spec_from_file_location` — o script DEVE resolver `_shell_tokens` sem lançar `ModuleNotFoundError` e executar todas as validações com resultado idêntico.
4. SE um comando shell contiver aspas desbalanceadas, subshells aninhadas `$(...)` ou backticks, ENTÃO `scripts/harness/_shell_tokens.py` DEVE retornar os segmentos e tokens extraídos sem lançar exceção não tratada, permitindo que as guardas avaliem o comando em modo *fail-closed*.

### Requisito 3: Fatiamento de `guards.py` por domínio, *lazy import* em `hook.py` e redução de complexidade (`ARCH-06`)

**História:** Como mantenedor do runtime de hooks, quero fatiar `scripts/harness/guards.py` em módulos planos por domínio, carregar domínios sob demanda em `scripts/harness/hook.py` e decompor funções de alta complexidade, para manter os controles *fail-closed* auditáveis, com complexidade ciclomática limitada e sem regressão de contratos internos.

#### Critérios de Aceite

1. QUANDO `scripts/harness/guards.py` for fatiado por domínio, todos os novos módulos DEVEM ser arquivos planos sob `scripts/harness/_guards_*.py`, sem criação de nenhum subdiretório ou subpacote sob `scripts/harness/`.
2. QUANDO código de produção ou testes importarem `scripts/harness/guards.py`, o módulo DEVE preservar integralmente todos os símbolos públicos (`ALL`, `CONFIRM`, `REPO_ROOT`, `FULL_WRITE_TOOLS`, `repo_relative` e as `10` guardas *fail-closed*) e os símbolos internos e pontos de *monkeypatch* usados por `hook.py` e `tests/harness/` (`guards.os`, `guards.config`, `_is_windows`, `_strip_win32_device_prefix`, `_normalize_input_path`, `_worktree_info`, `_safe_secret_settings`, `_is_privileged_target`, `_git_command`, `_parse_commands`, `_command_verb`, `_unwrap_wrapper`).
3. QUANDO `scripts/harness/hook.py` processar um evento de leitura ou edição pura (`Read`, `Edit` ou `Write` sem invocação de comando shell), o despachante DEVE utilizar *lazy import* para não carregar em `sys.modules` os módulos exclusivos de análise shell, git ou egress, preservando integralmente a ordem das `10` guardas, a semântica *fail-closed* e a aprovação de `tests/harness/test_guards.py`, `tests/harness/test_hook.py` e `tests/harness/test_check_controls.py`.
4. QUANDO um teste AST determinístico medir a complexidade ciclomática das funções em `scripts/harness/payload.py` (`parse`) e nos módulos de `guards` (`_removal_and_destinations`, `_touches_protected_module`, `_is_privileged_target`, `_privileged_shell_reason`, `_parse_commands`, `_shell_sensitive_target`, `subagent_routing` e seus helpers extraídos), cada função avaliada DEVE possuir complexidade ciclomática `<= 20`, com zero enfraquecimento das regras de bloqueio ou confirmação.
5. QUANDO novos módulos planos `scripts/harness/_*.py` forem adicionados ao runtime, todos eles DEVEM estar protegidos pelo perímetro anti-tamper: registrados em `harness/baseline.json` (validado por `check_tamper.py`), cobertos por `guards.harness_integrity` via `_RUNTIME_PREFIXES` e incluídos em `_PROTECTED_FILENAMES` em `scripts/harness/cli.py` na fatia humana consolidada.

### Requisito 4: Modularização de `packages/spec-board-mcp/src/ui/shell.ts` e coerência com `mcp-catalog.toml` (`ARCH-07a`)

**História:** Como mantenedor do `spec-board-mcp`, quero modularizar `packages/spec-board-mcp/src/ui/shell.ts` em arquivos coesos mantendo o contrato público, a CSP restritiva e o bundle `dist/` sincronizado com `harness/mcp-catalog.toml`, para reduzir o acoplamento da UI sem comprometer o isolamento de segurança.

#### Critérios de Aceite

1. QUANDO `packages/spec-board-mcp/src/ui/shell.ts` for modularizado em submódulos sob `packages/spec-board-mcp/src/ui/`, `shell.ts` DEVE manter inalterados todos os exports públicos atuais (`validateSpecState`, `parseToolResultState`, `snapshotSignature`, `normalizeSyncLedger`, `formatUiWorkspaceLine`, `renderSpecBoard`, `createSpecBoardController` e tipos públicos associados).
2. ENQUANTO os módulos de UI sob `packages/spec-board-mcp/src/ui/` e o artefato `packages/spec-board-mcp/dist/app.html` forem compilados e inspecionados, o código DEVE conter zero ocorrências de `innerHTML`, `outerHTML`, `eval` ou `new Function` e DEVE preservar a diretiva CSP `default-src 'none'`.
3. QUANDO `node packages/spec-board-mcp/scripts/verify.mjs` e `uv run pytest tests/harness/test_mcp_catalog.py` forem executados após o build, ambos DEVEM retornar código de saída `0`, confirmando `tsc --noEmit`, `build.mjs`, `node --test`, `smoke.mjs` e a coerência entre `packages/spec-board-mcp/dist/server.mjs`, `packages/spec-board-mcp/dist/app.html` e `harness/mcp-catalog.toml` (`pinned_artifact`, snippets apontando para `dist/server.mjs` e `read_only_enforced = true`).

### Requisito 5: Subcomando `kuara fleet` para auditoria e upgrade multi-repositório (`ARCH-07b`)

**História:** Como operador que gerencia múltiplos repositórios com o Kûara, quero executar `kuara fleet status` e `kuara fleet upgrade` para auditar o estado do harness em lote e aplicar atualizações seguras em modo `--dry-run` padrão ou `--apply` explícito.

#### Critérios de Aceite

1. QUANDO `kuara fleet status` for executado com `--repos <dir...>`, `--manifest <toml|json>` ou `--root <dir>`, `scripts/harness/fleet.py` (`stdlib-only`) DEVE inspecionar cada repositório informado e reportar modo (`thin-repo`, `vendored` ou `unmanaged`), versão instalada versus versão do kit, provedores ativos, status de integridade/tamper e pendência de atualização, em saída tabular legível por padrão ou em JSON determinístico quando `--json` for informado.
2. QUANDO `kuara fleet upgrade` for executado sem `--apply` (ou com `--dry-run`), o comando DEVE operar estritamente em modo somente leitura, listar o plano exato de atualização por repositório sem criar, alterar ou remover arquivos em disco e retornar código de saída `0` quando todos os alvos forem válidos.
3. QUANDO `kuara fleet upgrade --apply` for executado sobre repositórios gerenciados válidos, o comando DEVE aplicar a atualização preservando integralmente arquivos `project-owned` e respeitando o modo (`thin-repo` ou `vendored`) e os provedores configurados de cada consumidor, sem executar `git push`, `git reset --hard`, `git clean` nem alterar arquivos protegidos do repositório fonte do Kûara.
4. SE qualquer caminho fornecido via `--repos`, `--manifest` ou `--root` for inexistente, apontar para arquivo não-diretório ou constituir symlink quebrado, ENTÃO `scripts/harness/fleet.py` DEVE registrar o erro daquela entrada no relatório sem interromper o processamento dos demais repositórios e DEVE finalizar com código de saída diferente de `0`.
5. ONDE `scripts/harness/fleet.py` criar ou utilizar um diretório de estado (`state_dir`), o diretório DEVE ser criado com permissão restrita ao proprietário (`mode=0o700`), e a suíte `tests/harness/test_fleet.py` DEVE cobrir todos os subcomandos e casos de erro de forma determinística usando `tmp_path` e sem chamadas de rede real.
6. QUANDO o despacho CLI de `kuara fleet` for integrado em `src/kuara/cli.py`, a alteração nesse arquivo DEVE restringir-se ao ramo mínimo de despacho (`elif command == "fleet":`) e à atualização de `USAGE`, isolada exclusivamente na fatia humana consolidada (`- _Executor: humano_`).

### Requisito 6: Governança, `ADR-0006`, bump `0.3.0 -> 0.4.0`, fatia humana única e verificação integral

**História:** Como mantenedor do Kûara, quero que todas as decisões arquiteturais e de perímetro de controle fiquem registradas no `ADR-0006`, que o bump `0.4.0` fique sincronizado em todos os manifestos e que todas as edições sob governança humana ocorram em uma única fatia contígua antes da verificação final, para garantir rastreabilidade e aprovação auditável.

#### Critérios de Aceite

1. QUANDO o conjunto de mudanças da Onda P1-B for concluído, o repositório DEVE conter um documento `docs/adr/0006-*.md` descrevendo as decisões arquiteturais, alternativas descartadas e alterações no perímetro de controle das frentes `ARCH-02`, `ARCH-05`, `ARCH-06`, `ARCH-07a` e `ARCH-07b`.
2. QUANDO o bump de versão `0.3.0 -> 0.4.0` for aplicado na fatia final pré-humana, todos os 12 arquivos monitorados (`pyproject.toml`, `src/kuara/__init__.py`, `CHANGELOG.md`, `plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `uv.lock` e `tests/harness/test_check_structure.py`) DEVEM estar sincronizados em `0.4.0`, mantendo o gate `changelog-version-sync` com código `0` em todas as fatias intermediárias e na conclusão.
3. QUANDO `tasks.md` for planejado e executado, todas as edições em arquivos sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, eventual `harness/core.toml` e atualização de `harness/baseline.json` via `uv run python scripts/harness/check_tamper.py --update`) DEVEM ser agrupadas em uma única fatia contígua com `- _Executor: humano_`, sem nenhuma tarefa de agente misturada a ações humanas.
4. QUANDO `uv run python scripts/harness/verify.py` for executado após a conclusão da fatia humana consolidada, o comando DEVE imprimir `ALL GATES PASSED` com código de saída `0`, preservando `52` skills em PT-BR, `16` packs, `10` guardas *fail-closed*, `4` hooks e runtime `stdlib-only` (`[project] dependencies = []` e `[build-system] requires = []`).
5. QUANDO a auditoria independente final for executada por `code-reviewer` e `security-auditor` em contexto isolado sobre o diff completo, ambos os subagentes DEVEM emitir `VEREDITO: PASS` antes de qualquer solicitação de abertura de Pull Request.

## Fora de Escopo

- **Ondas P2 e P3 (`PACK-*`, `TOOL-*`, `MCP-02`, `MCP-03`, `CTX-*`)**: Novos packs, novas ferramentas auxiliares, expansões adicionais do protocolo MCP e otimizações de contexto ficam reservados às ondas seguintes do roadmap.
- **Tradução para inglês**: Internacionalização de regras, skills, documentação ou templates do Kûara não faz parte desta entrega; todo o conteúdo permanece em PT-BR (mantendo identificadores de código e mensagens dos sensores em inglês).
- **Etapa 4, publicação externa e PR automático**: Instalação no diretório global (`~/.gemini/config/`), publicação em registries (PyPI/npm/marketplace) e abertura automática de Pull Request são ações externas ou sujeitas a permissão explícita separada do humano.
- **Edição por agentes de arquivos sob governança humana**: Agentes nunca editam `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou `harness/baseline.json`; essas alterações ocorrem exclusivamente na fatia humana consolidada (`- _Executor: humano_`).
- **Refatoração dos 11 scripts de pack sem parsing shell**: Scripts de pack que não realizam segmentação/tokenização shell (como `check_data_contracts.py`, que executa parsing YAML) não são alterados por `ARCH-05`.
