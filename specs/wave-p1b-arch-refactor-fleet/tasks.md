# Plano de Implementação: wave-p1b-arch-refactor-fleet

## Visão Geral

Plano sequencial em 10 fatias verticais TDD para a Onda P1-B do Kûara (`v0.3.0 -> v0.4.0`, `ADR-0006`), preservando runtime `stdlib-only`, segurança *fail-closed*, compatibilidade Antigravity e Claude Code e governança humana isolada:

1. Fatia 1 (`ADR-0006`): registro arquitetural e de perímetro de controle sem editar arquivos monitorados por `baseline.json`.
2. Fatia 2 (`ARCH-02`): tabelas semânticas declarativas imutáveis em `scripts/harness/dialect.py`.
3. Fatia 3 (`ARCH-05`): consolidação `stdlib-only` em `scripts/harness/_shell_tokens.py` e migração dos 3 consumidores (`guards`/`_guards_shell`, `terraform_guard.py`, `check_github_workflows.py`).
4. Fatia 4 (`ARCH-06` Parte A): decomposição de `scripts/harness/payload.py::parse` para complexidade ciclomática `<= 20`.
5. Fatia 5 (`ARCH-06` Parte B): fatiamento de `scripts/harness/guards.py` em 6 módulos planos `scripts/harness/_guards_*.py`, CC `<= 20` e *lazy import* por domínio em `guards.py` / `hook.py`.
6. Fatia 6 (`ARCH-07a`): modularização de `packages/spec-board-mcp/src/ui/shell.ts` em 10 módulos coesos, build `dist/` e coerência com `harness/mcp-catalog.toml`.
7. Fatia 7 (`ARCH-07b`): criação de `scripts/harness/fleet.py` (`status` e `upgrade`) e inclusão de `"fleet.py"` em `OMITTED_CONSUMER_SCRIPTS` em `scripts/harness/init.py`.
8. Fatia 8 (Bump SemVer `0.3.0 -> 0.4.0`): atualização sincronizada dos 12 arquivos monitorados (última fatia pré-humana).
9. Fatia 9 (Fatia humana consolidada): única parada `- _Executor: humano_` agrupando `scripts/harness/cli.py`, `src/kuara/cli.py` e selagem de `harness/baseline.json`.
10. Fatia 10 (Convergência pós-selagem e Gate 4): testes pós-humanos, `verify.py` completo (`15/15`) e auditorias independentes (`code-reviewer` e `security-auditor`).

Regras do plano:

- As tarefas executam de cima para baixo; `_Depende de:_` aponta exclusivamente para tarefas anteriores, sem ciclos e sem tarefas opcionais (`*`).
- **Atomicidade de executor:** ações exclusivas de pessoas são isoladas na Fatia 9 (`9.1` e `9.2`) com `- _Executor: humano_`; nenhum nó mistura trabalho de agente e ação humana.
- TDD obrigatório: cada fatia de código começa por testes que falham antes da implementação e termina com os sensores verdes.

## Tarefas

- [x] 1. Fatia 1 — `ADR-0006` (governança arquitetural sem editar arquivos monitorados por `baseline.json`)
  - [x] 1.1 Escrever teste de presença e cobertura do `ADR-0006` em `tests/harness/test_version_sync.py` (deve falhar)
    - Adicionar caso de teste determinístico verificando que `docs/adr/0006-wave-p1b-arch-refactor-and-fleet.md` existe e documenta as decisões `D1..D7`, as frentes `ARCH-02`, `ARCH-05`, `ARCH-06`, `ARCH-07a`, `ARCH-07b`, módulos planos e perímetro anti-tamper.
    - _Arquivos: `tests/harness/test_version_sync.py`_
    - _Verificação: `uv run pytest tests/harness/test_version_sync.py -q` (deve falhar antes da criação do ADR)_
    - Demo: `uv run pytest tests/harness/test_version_sync.py -q` falha apontando ausência de `docs/adr/0006-wave-p1b-arch-refactor-and-fleet.md`.
    - _Requisitos: 6.1_
  - [x] 1.2 Redigir `docs/adr/0006-wave-p1b-arch-refactor-and-fleet.md` e validar com `verify --fast`
    - Criar `docs/adr/0006-wave-p1b-arch-refactor-and-fleet.md` documentando contexto, decisões `D1..D7`, alternativas descartadas, frentes `ARCH-02`, `ARCH-05`, `ARCH-06`, `ARCH-07a`, `ARCH-07b`, restrição de módulos planos sob `scripts/harness/` e atualização do perímetro anti-tamper na fatia humana consolidada.
    - _Arquivos: `docs/adr/0006-wave-p1b-arch-refactor-and-fleet.md`_
    - _Verificação: `uv run pytest tests/harness/test_version_sync.py -q && uv run python scripts/harness/verify.py --fast`_
    - Demo: `uv run python scripts/harness/verify.py --fast` imprime `ALL GATES PASSED` com código `0`.
    - _Requisitos: 6.1_
    - _Depende de: 1.1_

- [ ] 2. Fatia 2 — `ARCH-02`: Tabela semântica declarativa em `scripts/harness/dialect.py`
  - [ ] 2.1 Escrever testes de imutabilidade e cobertura declarativa em `tests/harness/test_dialect.py` (devem falhar)
    - Adicionar `test_claude_translation_tables_are_immutable_and_declarative` (validando `tuple` / `MappingProxyType` e uso de `_TranslationRule` + `_apply_translation_rules`) e `test_claude_translation_covers_all_known_antigravity_symbols` (inspecionando `_AG_TIER_MODELS`, `_AG_SUBAGENT_MODELS`, `_AG_SUBAGENT_TOOLS`, ferramentas e caminhos reais em `plugin/`).
    - _Arquivos: `tests/harness/test_dialect.py`_
    - _Verificação: `uv run pytest tests/harness/test_dialect.py -q` (novos testes devem falhar antes da refatoração)_
    - Demo: `uv run pytest tests/harness/test_dialect.py -q` reporta falha nos 2 novos testes por ausência das tabelas declarativas imutáveis.
    - _Requisitos: 1.1, 1.2, 1.3_
    - _Depende de: 1.2_
  - [ ] 2.2 Refatorar `scripts/harness/dialect.py` para tabelas semânticas declarativas imutáveis
    - Substituir as cadeias `.replace()` em `_adapt_claude_paths`, `_adapt_claude_tools`, `ClaudeDialect.transform_agent` e `ClaudeDialect.transform_skill_markdown` por `_TranslationRule`, `_apply_translation_rules` e tabelas imutáveis (`_CLAUDE_PATH_RULES`, `_CLAUDE_TOOL_MAP` como `MappingProxyType`, `_CLAUDE_TOOL_POST_RULES`, `_CLAUDE_IMPLEMENTER_MODEL_RULES`, `_CLAUDE_COMMON_MODEL_RULES`, `_CLAUDE_SEND_MESSAGE_RULES`, `_CLAUDE_AGENTS_MD_RULES`), preservando `stdlib-only` e 100% da saída esperada.
    - _Arquivos: `scripts/harness/dialect.py`_
    - _Verificação: `uv run pytest tests/harness/test_dialect.py tests/harness/test_init.py -q && uv run ruff check . && uv run pyright && uv run python scripts/harness/check_structure.py && uv run python harness/packs/release-craft/scripts/check_changelog.py --check-version-sync`_
    - Demo: todos os testes de dialeto e init, `ruff`, `pyright`, `check_structure.py` e `check_changelog.py --check-version-sync` retornam código `0`.
    - _Requisitos: 1.1, 1.2, 1.3, 1.4_
    - _Depende de: 2.1_

- [ ] 3. Fatia 3 — `ARCH-05`: Módulo `stdlib-only` `scripts/harness/_shell_tokens.py` + 3 consumidores
  - [ ] 3.1 Criar `tests/harness/test_shell_tokens.py` cobrindo API, 3 consumidores, 4 contextos e anti-symlink (deve falhar)
    - Escrever testes determinísticos em `tmp_path` para: segmentação top-level (`;`, `&&`, `||`, `|`, `&`, `\n`), tokenização, `tokenize_words`, extração de subshells `$(...)`/backticks, `strip_outer_quotes`, `unwrap_wrapper`, `keyword_body`, `command_verb`, `split_shell_lines`; aspas desbalanceadas e subshells aninhadas sem exceção; ausência de parsers duplicados nos 3 consumidores; resolução `_load_shell_tokens()` nos 4 contextos (checkout fonte, `--vendored`, Thin-Repo via `kuara.cli.resolve_source_root()`, standalone/`spec_from_file_location`) e rejeição de symlink escapando da raiz autorizada.
    - _Arquivos: `tests/harness/test_shell_tokens.py`_
    - _Verificação: `uv run pytest tests/harness/test_shell_tokens.py -q` (deve falhar antes da criação de `_shell_tokens.py`)_
    - Demo: `uv run pytest tests/harness/test_shell_tokens.py -q` falha por ausência de `scripts/harness/_shell_tokens.py`.
    - _Requisitos: 2.1, 2.2, 2.3, 2.4_
    - _Depende de: 2.2_
  - [ ] 3.2 Criar `scripts/harness/_shell_tokens.py` e migrar os 3 consumidores (`guards.py`, `terraform_guard.py`, `check_github_workflows.py`)
    - Implementar o módulo plano `stdlib-only` `scripts/harness/_shell_tokens.py`, migrar `scripts/harness/guards.py` (preparando o reúso por `_guards_shell.py`), `harness/packs/terraform/scripts/terraform_guard.py` e `harness/packs/github/scripts/check_github_workflows.py` para usar `_shell_tokens` / `_load_shell_tokens()` com validação anti-symlink e remover implementações duplicadas de parsing shell.
    - _Arquivos: `scripts/harness/_shell_tokens.py`, `scripts/harness/guards.py`, `harness/packs/terraform/scripts/terraform_guard.py`, `harness/packs/github/scripts/check_github_workflows.py`_
    - _Verificação: `uv run pytest tests/harness/test_shell_tokens.py tests/harness/test_terraform_pack.py tests/harness/test_pack_github.py tests/harness/test_guards.py -q && uv run ruff check . && uv run pyright`_
    - Demo: `test_shell_tokens.py`, `test_terraform_pack.py`, `test_pack_github.py`, `test_guards.py`, `ruff` e `pyright` passam com código `0`.
    - _Requisitos: 2.1, 2.2, 2.3, 2.4_
    - _Depende de: 3.1_

- [ ] 4. Fatia 4 — `ARCH-06` Parte A: Redução de complexidade ciclomática em `scripts/harness/payload.py` (`CC <= 20`)
  - [ ] 4.1 Adicionar teste AST determinístico de complexidade ciclomática para `payload.py::parse` e helpers (deve falhar)
    - Adicionar teste em `tests/harness/test_payload.py` medindo a complexidade ciclomática via `ast` de `payload.py::parse` e de seus helpers internos, exigindo `CC <= 20` para cada função.
    - _Arquivos: `tests/harness/test_payload.py`_
    - _Verificação: `uv run pytest tests/harness/test_payload.py -q` (novo teste AST deve falhar sobre `payload.py::parse` atual)_
    - Demo: `uv run pytest tests/harness/test_payload.py -q` acusa `CC > 20` em `payload.py::parse`.
    - _Requisitos: 3.4_
    - _Depende de: 3.2_
  - [ ] 4.2 Decompor `scripts/harness/payload.py::parse` em helpers coesos com `CC <= 20`
    - Extrair `_parse_raw_json`, `_extract_tool_call`, `_normalize_search_tool`, `_normalize_shell_or_subagent` e `_validate_pre_event` preservando integralmente a assinatura `parse(agent: str, event: str, raw: str) -> Event`, todos os contratos de evento e o comportamento *fail-closed*.
    - _Arquivos: `scripts/harness/payload.py`_
    - _Verificação: `uv run pytest tests/harness/test_payload.py tests/harness/test_hook.py -q && uv run ruff check . && uv run pyright`_
    - Demo: `test_payload.py`, `test_hook.py`, `ruff` e `pyright` passam com `CC <= 20` em todas as funções de `payload.py`.
    - _Requisitos: 3.4_
    - _Depende de: 4.1_

- [ ] 5. Fatia 5 — `ARCH-06` Parte B: Fatiamento de `guards.py` em 6 módulos planos `_guards_*.py`, `CC <= 20` e *lazy import*
  - [ ] 5.1 Escrever testes estruturais, de complexidade AST e de *lazy import* em `test_guards.py` e `test_hook.py` (devem falhar)
    - Adicionar em `tests/harness/test_guards.py`: `test_guard_modules_are_flat_under_scripts_harness` (6 módulos `_guards_*.py` planos e zero subdiretórios sob `scripts/harness/`) e `test_cyclomatic_complexity_within_limit` (`CC <= 20` em `_removal_and_destinations`, `_touches_protected_module`, `_is_privileged_target`, `_privileged_shell_reason`, `_parse_commands`, `_shell_sensitive_target`, `subagent_routing` e helpers extraídos). Adicionar em `tests/harness/test_hook.py`: `test_read_and_write_events_lazy_load_guards` comprovando que eventos `Read`/`Edit`/`Write` puros não carregam `_guards_shell`, `_guards_egress` ou `_guards_workflow` em `sys.modules`.
    - _Arquivos: `tests/harness/test_guards.py`, `tests/harness/test_hook.py`_
    - _Verificação: `uv run pytest tests/harness/test_guards.py tests/harness/test_hook.py -q` (novos testes devem falhar antes do fatiamento)_
    - Demo: `test_guards.py` e `test_hook.py` falham nos 3 novos testes por ausência dos módulos planos `_guards_*.py` e do *lazy import*.
    - _Requisitos: 3.1, 3.2, 3.3, 3.4_
    - _Depende de: 4.2_
  - [ ] 5.2 Fatiar `scripts/harness/guards.py` nos 6 módulos planos `_guards_*.py` com `_facade()`, `CC <= 20` e *lazy import*
    - Criar `scripts/harness/_guards_paths.py` (com `_facade()` via `sys.modules.get("guards")`), `_guards_shell.py` (usando `_shell_tokens`), `_guards_secrets.py`, `_guards_egress.py` (usando `_shell_tokens`), `_guards_integrity.py` e `_guards_workflow.py`; transformar `scripts/harness/guards.py` em fachada 100% retrocompatível preservando `ALL` (9), `CONFIRM` (1), exports e pontos de monkeypatch com wrappers *lazy* checando `event.kind` antes do import; ajustar `scripts/harness/hook.py` se necessário para *lazy import* limpo.
    - _Arquivos: `scripts/harness/guards.py`, `scripts/harness/_guards_paths.py`, `scripts/harness/_guards_shell.py`, `scripts/harness/_guards_secrets.py`, `scripts/harness/_guards_egress.py`, `scripts/harness/_guards_integrity.py`, `scripts/harness/_guards_workflow.py`, `scripts/harness/hook.py`_
    - _Verificação: `uv run pytest tests/harness/test_guards.py tests/harness/test_hook.py tests/harness/test_check_controls.py -q && uv run ruff check . && uv run pyright`_
    - Demo: `test_guards.py`, `test_hook.py`, `test_check_controls.py`, `ruff` e `pyright` passam com código `0`, zero subdiretórios sob `scripts/harness/`, `CC <= 20` e *lazy import* comprovado.
    - _Requisitos: 3.1, 3.2, 3.3, 3.4_
    - _Depende de: 5.1_

- [ ] 6. Fatia 6 — `ARCH-07a`: Modularização de `packages/spec-board-mcp/src/ui/shell.ts` + build `dist/` + `mcp-catalog.toml`
  - [ ] 6.1 Adicionar teste estrutural e de segurança em `packages/spec-board-mcp/test/ui.test.mjs` (deve falhar)
    - Adicionar teste verificando a presença dos 10 arquivos sob `packages/spec-board-mcp/src/ui/` (`types`, `state`, `dom`, `header`, `tab-overview`, `tab-tasks`, `tab-specs`, `tab-progress`, `controller`, `shell`), zero ocorrências de `innerHTML`, `outerHTML`, `eval` ou `new Function` em `src/ui/` e preservação integral de todos os exports públicos de `shell.ts`.
    - _Arquivos: `packages/spec-board-mcp/test/ui.test.mjs`_
    - _Verificação: `node --test packages/spec-board-mcp/test/ui.test.mjs` (deve falhar antes da modularização)_
    - Demo: `node --test packages/spec-board-mcp/test/ui.test.mjs` falha acusando ausência dos submódulos sob `packages/spec-board-mcp/src/ui/`.
    - _Requisitos: 4.1, 4.2, 4.3_
    - _Depende de: 5.2_
  - [ ] 6.2 Modularizar `packages/spec-board-mcp/src/ui/shell.ts` nos 10 arquivos, compilar `dist/` e validar `verify.mjs` + catálogo MCP
    - Extrair `types.ts`, `state.ts`, `dom.ts`, `header.ts`, `tab-overview.ts`, `tab-tasks.ts`, `tab-specs.ts`, `tab-progress.ts` e `controller.ts` mantendo `shell.ts` como fachada com todos os exports públicos inalterados, builders DOM seguros (`createElement`/`textContent`/`setAttribute`) e CSP `default-src 'none'`; gerar `dist/server.mjs` e `dist/app.html` via `scripts/verify.mjs` e validar aderência com `harness/mcp-catalog.toml`.
    - _Arquivos: `packages/spec-board-mcp/src/ui/types.ts`, `packages/spec-board-mcp/src/ui/state.ts`, `packages/spec-board-mcp/src/ui/dom.ts`, `packages/spec-board-mcp/src/ui/header.ts`, `packages/spec-board-mcp/src/ui/tab-overview.ts`, `packages/spec-board-mcp/src/ui/tab-tasks.ts`, `packages/spec-board-mcp/src/ui/tab-specs.ts`, `packages/spec-board-mcp/src/ui/tab-progress.ts`, `packages/spec-board-mcp/src/ui/controller.ts`, `packages/spec-board-mcp/src/ui/shell.ts`_
    - _Verificação: `node packages/spec-board-mcp/scripts/verify.mjs && uv run pytest tests/harness/test_mcp_catalog.py -q`_
    - Demo: `node packages/spec-board-mcp/scripts/verify.mjs` (`tsc --noEmit`, `build.mjs`, `node --test`, `smoke.mjs`) e `test_mcp_catalog.py` retornam código `0`.
    - _Requisitos: 4.1, 4.2, 4.3_
    - _Depende de: 6.1_

- [ ] 7. Fatia 7 — `ARCH-07b`: `scripts/harness/fleet.py` + `OMITTED_CONSUMER_SCRIPTS` em `scripts/harness/init.py`
  - [ ] 7.1 Criar `tests/harness/test_fleet.py` cobrindo `status`, `upgrade`, erros de path e `state_dir` `0o700` (deve falhar)
    - Escrever suíte determinística em `tmp_path` sem rede real cobrindo: `fleet status` (`--repos`, `--manifest` TOML/JSON, `--root`, modos `thin-repo`/`vendored`/`unmanaged`, tabela e `--json`), `fleet upgrade` (`--dry-run` padrão com verificação de zero escrita por hashes antes/depois, `--apply` preservando `project-owned`, respeitando modo e provedores, bloqueando `SOURCE_LAYOUT` e zero invocações `git`), tratamento de caminho inexistente / arquivo não-diretório / symlink quebrado (registra erro, continua demais repos e retorna `!= 0`) e criação de `state_dir` com `mode=0o700` e rejeição de symlink.
    - _Arquivos: `tests/harness/test_fleet.py`_
    - _Verificação: `uv run pytest tests/harness/test_fleet.py -q` (deve falhar antes da criação de `fleet.py`)_
    - Demo: `uv run pytest tests/harness/test_fleet.py -q` falha por ausência de `scripts/harness/fleet.py`.
    - _Requisitos: 5.1, 5.2, 5.3, 5.4, 5.5_
    - _Depende de: 6.2_
  - [ ] 7.2 Implementar `scripts/harness/fleet.py` (`stdlib-only`) e adicionar `"fleet.py"` a `OMITTED_CONSUMER_SCRIPTS` em `scripts/harness/init.py`
    - Implementar `scripts/harness/fleet.py` reutilizando `init.plan`, `init.apply`, `init._existing_providers`, `init._existing_selection`, `config.detect_layout`, `check_tamper.verify` e `doctor.KIT_VERSION`, com `--dry-run` padrão, bloqueio de `SOURCE_LAYOUT`, `state_dir` com `0o700`, zero chamadas `git` e tipagem estrita; adicionar `"fleet.py"` a `OMITTED_CONSUMER_SCRIPTS` em `scripts/harness/init.py`.
    - _Arquivos: `scripts/harness/fleet.py`, `scripts/harness/init.py`_
    - _Verificação: `uv run pytest tests/harness/test_fleet.py tests/harness/test_init.py -q && uv run ruff check . && uv run pyright`_
    - Demo: `test_fleet.py`, `test_init.py`, `ruff` e `pyright` retornam código `0`.
    - _Requisitos: 5.1, 5.2, 5.3, 5.4, 5.5_
    - _Depende de: 7.1_

- [ ] 8. Fatia 8 — Bump SemVer sincronizado `0.3.0 -> 0.4.0` (última fatia pré-humana)
  - [ ] 8.1 Atualizar versão esperada em `tests/harness/test_check_structure.py` para `0.4.0` (deve falhar)
    - Alterar `expected_version = "0.4.0"` em `tests/harness/test_check_structure.py` e comprovar falha antes da sincronização dos demais manifestos.
    - _Arquivos: `tests/harness/test_check_structure.py`_
    - _Verificação: `uv run pytest tests/harness/test_check_structure.py -q` (deve falhar acusando divergência `0.3.0 != 0.4.0`)_
    - Demo: `uv run pytest tests/harness/test_check_structure.py -q` falha sinalizando que os manifestos ainda estão em `0.3.0`.
    - _Requisitos: 6.2_
    - _Depende de: 7.2_
  - [ ] 8.2 Aplicar bump sincronizado `0.3.0 -> 0.4.0` nos 12 arquivos monitorados e validar sensores de versão
    - Atualizar para `0.4.0` (incluindo seção `0.4.0` em `CHANGELOG.md` e `uv lock` para `uv.lock`) todos os 12 arquivos monitorados: `pyproject.toml`, `src/kuara/__init__.py`, `CHANGELOG.md`, `plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `uv.lock` e `tests/harness/test_check_structure.py`.
    - _Arquivos: `pyproject.toml`, `src/kuara/__init__.py`, `CHANGELOG.md`, `plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `uv.lock`, `tests/harness/test_check_structure.py`_
    - _Verificação: `uv run python harness/packs/release-craft/scripts/check_changelog.py --check-version-sync && uv run python scripts/harness/check_structure.py && uv run pytest tests/harness/test_version_sync.py tests/harness/test_check_structure.py -q && uv run ruff check . && uv run pyright`_
    - Demo: `check_changelog.py --check-version-sync`, `check_structure.py`, `test_version_sync.py`, `test_check_structure.py`, `ruff` e `pyright` retornam código `0` com todos os 12 arquivos em `0.4.0`.
    - _Requisitos: 6.2_
    - _Depende de: 8.1_

- [ ] 9. Fatia 9 — Única fatia humana consolidada (arquivos sob governança humana e selagem anti-tamper)
  - [ ] 9.1 Atualizar `scripts/harness/cli.py` (Python 3.6-safe) e `src/kuara/cli.py` (`fleet` dispatch)
    - Incluir `_shell_tokens.py`, `_guards_paths.py`, `_guards_shell.py`, `_guards_secrets.py`, `_guards_egress.py`, `_guards_integrity.py` e `_guards_workflow.py` em `_PROTECTED_FILENAMES` em `scripts/harness/cli.py` (preservando compatibilidade Python 3.6-safe); adicionar `fleet` em `USAGE` e ramo mínimo `elif command == "fleet": return _run_fleet_subcommand(...)` em `src/kuara/cli.py`.
    - _Executor: humano_
    - _Arquivos: `scripts/harness/cli.py`, `src/kuara/cli.py`_
    - _Verificação: `uv run ruff check scripts/harness/cli.py src/kuara/cli.py && uv run pyright scripts/harness/cli.py src/kuara/cli.py && uv run kuara fleet --help`_
    - Demo: `uv run kuara fleet --help` exibe o uso de `status`/`upgrade` com código `0` e `_PROTECTED_FILENAMES` lista os 7 novos módulos `_*.py`.
    - _Requisitos: 3.5, 5.6, 6.3_
    - _Depende de: 8.2_
  - [ ] 9.2 Selar `harness/baseline.json` via `check_tamper.py --update`
    - Executar `uv run python scripts/harness/check_tamper.py --update` para registrar os hashes SHA-256 atualizados (incluindo os novos módulos planos `_shell_tokens.py`, `_guards_*.py` e `fleet.py`) e validar `uv run python scripts/harness/check_tamper.py` com código `0`.
    - _Executor: humano_
    - _Arquivos: `harness/baseline.json`_
    - _Verificação: `uv run python scripts/harness/check_tamper.py --update && uv run python scripts/harness/check_tamper.py`_
    - Demo: `uv run python scripts/harness/check_tamper.py` retorna código `0` com todos os módulos do runtime selados em `harness/baseline.json`.
    - _Requisitos: 3.5, 6.3_
    - _Depende de: 9.1_

- [ ] 10. Fatia 10 — Convergência pós-selagem humana e Gate 4
  - [ ] 10.1 Adicionar testes de convergência pós-humana (`test_kuara_fleet_dispatch` e `test_new_runtime_modules_are_protected`) e rodar `verify --fast`
    - Adicionar `tests/harness/test_packaging_cli.py::test_kuara_fleet_dispatch` (validando despacho `kuara fleet --help` e `kuara fleet status` via `src/kuara/cli.py`) e `tests/harness/test_guards.py::test_new_runtime_modules_are_protected` (confirmando os 7 novos módulos `_*.py` em `cli.PROTECTED_MODULES`, `_RUNTIME_PREFIXES` e `harness/baseline.json`); executar `uv run python scripts/harness/verify.py --fast`.
    - _Arquivos: `tests/harness/test_packaging_cli.py`, `tests/harness/test_guards.py`_
    - _Verificação: `uv run pytest tests/harness/test_packaging_cli.py tests/harness/test_guards.py -q && uv run python scripts/harness/verify.py --fast`_
    - Demo: `uv run python scripts/harness/verify.py --fast` imprime `ALL GATES PASSED` com código `0`.
    - _Requisitos: 3.5, 5.6, 6.4_
    - _Depende de: 9.2_
  - [ ] 10.2 Executar `verify.py` completo (`15/15`), revisar `git diff --stat` e obter `VEREDITO: PASS` independente (`code-reviewer` e `security-auditor`)
    - Rodar `uv run python scripts/harness/verify.py` completo e `node packages/spec-board-mcp/scripts/verify.mjs`, inspecionar `git diff --stat` confirmando zero arquivos fora de escopo ou enfraquecimento de sensores, acionar `code-reviewer` e `security-auditor` em contexto isolado sobre o diff completo até ambos emitirem `VEREDITO: PASS` e registrar as evidências em `specs/wave-p1b-arch-refactor-fleet/progress.md`.
    - _Arquivos: `specs/wave-p1b-arch-refactor-fleet/progress.md`_
    - _Verificação: `uv run python scripts/harness/verify.py && node packages/spec-board-mcp/scripts/verify.mjs && git diff --stat`_
    - Demo: `uv run python scripts/harness/verify.py` imprime `ALL GATES PASSED` (`15/15`, código `0`) e `code-reviewer` + `security-auditor` emitem `VEREDITO: PASS` registrados em `progress.md`.
    - _Requisitos: 6.4, 6.5_
    - _Depende de: 10.1_

## Notas

- **Arquivos fora da autonomia do agente:** `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json` não são editados por agentes; todas as alterações necessárias nesses arquivos estão consolidadas exclusivamente nas tarefas `9.1` e `9.2` (`- _Executor: humano_`).
- **Artefatos de build do `spec-board-mcp`:** `packages/spec-board-mcp/dist/server.mjs` e `packages/spec-board-mcp/dist/app.html` são gerados e verificados por `node packages/spec-board-mcp/scripts/verify.mjs`, permanecendo ignorados no Git conforme `.gitignore`.
- **Etapa 4 e Pull Request:** instalação global em `~/.gemini/config/`, publicação externa e abertura de Pull Request ficam fora desta execução e exigem permissão explícita do humano após o Gate 4.
