# Plano de Implementação: wave-p0-hardening

## Visão Geral

O trabalho da Onda P0 está fatiado em `9` fatias verticais ordenadas para maximizar a execução com `verify.py --fast` em código `0` e concentrar todas as ações exclusivas do mantenedor humano em um único bloco consolidado (`8.1` e `8.2`):

1. **Fatias 1 a 3 (sem edição em arquivos monitorados por `harness/baseline.json`):** licenciamento MIT + empacotamento PEP 639 (`LIC-01`..`LIC-03`), catálogo MCP somente leitura (`MCP-01` e `MCP-04`) e registro do `ADR-0004`. Todas encerram com `uv run python scripts/harness/verify.py --fast` em código `0` (`ALL GATES PASSED`).
2. **Fatias 4 a 7 (edições de agente em `scripts/harness/*.py` monitorados por `baseline.json`):** hardening `SEC-01`..`SEC-06` em `guards.py`, isolamento POSIX de `STATE_DIR` (`SEC-07`) em `hook.py`, roteamento declarativo `[subagent_routing]` (`SEC-08`) em `config.py`/`guards.py`/`hook.py` e bump SemVer sincronizado `0.1.0 -> 0.2.0` (`doctor.py` e manifestos). Como `controls` (`check_tamper.py`) acusa alterações pendentes em arquivos monitorados até a selagem humana (`8.2`), cada fatia valida `pytest`, `ruff format --check .`, `ruff check .`, `pyright` e os demais sensores sem enfraquecer nenhum gate, confirmando que `check_tamper.py` reporta exclusivamente os arquivos alterados nesta spec.
3. **Fatia 8 (bloco humano consolidado com `- _Executor: humano_`):** aplicação humana de `SEC-07` na raiz de recuperação `scripts/harness/cli.py` e declaração explícita de `[subagent_routing]` em `harness/core.toml` (`8.1`), seguida pela selagem de `harness/baseline.json` via `check_tamper.py --update` (`8.2`).
4. **Fatia 9 (convergência pós-pausa humana e Gate 4):** testes de convergência `cli.py` <-> `hook.py` e `[subagent_routing]` em `harness/core.toml` real com `verify.py --fast` verde (`9.1`), seguidos por `verify.py` completo (`ALL GATES PASSED`), inspeção de `git diff --stat` e auditoria independente via `code-reviewer` e `security-auditor` (`9.2`).

Regras do plano:

- As tarefas rodam estritamente de cima para baixo (`1` tarefa por vez em ordem sequencial na fase Implement), com dependências apontando apenas para trás, sem ciclos.
- **Atomicidade de executor:** nenhum nó mistura trabalho de agente e ação humana; `8.1` e `8.2` declaram `- _Executor: humano_` e antecedem todas as tarefas dependentes via `_Depende de:_`.
- Nenhuma tarefa obrigatória depende de tarefa opcional (todas as tarefas deste plano são obrigatórias).
- Em cada fatia de código, o teste determinístico que falha precede a implementação (TDD).
- Todos os 34 critérios (`1.1`..`7.4`) de `specs/wave-p0-hardening/requirements.md` estão rastreados em `_Requisitos:_`.

## Tarefas

- [x] 1. Licenciamento MIT e Empacotamento PEP 639 (`LIC-01`..`LIC-03`, mantendo versão `0.1.0` até a Fatia 7)
  - [x] 1.1 Escrever testes de metadados PEP 639, `plugin/plugin.json` e `license: MIT` nas 52 skills (devem falhar)
    - Atualizar `tests/harness/test_packaging_cli.py` com `test_pyproject_pep639_metadata_and_zero_runtime_deps`, asserções PEP 639 (`Metadata-Version: 2.4`, `License-Expression: MIT`, `License-File: LICENSE`, `Author`, `Project-URL`, `Classifier`, `<dist-info>/licenses/LICENSE` no wheel/RECORD/`prepare_metadata_for_build_*`, `LICENSE` no sdist e rejeição de symlink em `LICENSE`) e atualização da fixture `_create_fake_source`.
    - Adicionar em `tests/harness/test_version_sync.py` os testes `test_plugin_json_mit_metadata` e `test_all_52_skills_declare_mit_license`.
    - Demo: `uv run pytest tests/harness/test_packaging_cli.py tests/harness/test_version_sync.py -q` (deve falhar nos novos casos antes da implementação)
    - _Requisitos: 5.1, 5.2, 5.3, 5.4, 5.5_
  - [x] 1.2 Implementar `LIC-01`..`LIC-03` em `pyproject.toml`, `src/kuara/_build_backend.py`, `plugin/plugin.json` e nas 52 `plugin/skills/*/SKILL.md`
    - Declarar `license = "MIT"`, `license-files = ["LICENSE"]`, `authors` e `classifiers` (sem `License :: ...`, conforme PEP 639) em `pyproject.toml`, mantendo `dependencies = []` e `requires = []`.
    - Atualizar `src/kuara/_build_backend.py` para emitir `Metadata-Version: 2.4`, gravar `<dist-info>/licenses/LICENSE` preservando subdiretórios em `_write_metadata_dir` e no `RECORD`, incluir `LICENSE` no sdist e preservar determinismo byte a byte `stdlib-only`.
    - Adicionar `"license"`, `"repository"` e `"homepage"` em `plugin/plugin.json` e `license: MIT` no frontmatter YAML de todas as `52` skills em `plugin/skills/*/SKILL.md`.
    - Demo: `uv run pytest tests/harness/test_packaging_cli.py tests/harness/test_version_sync.py -q` e `uv run python scripts/harness/verify.py --fast`
    - _Requisitos: 5.1, 5.2, 5.3, 5.4, 5.5_
    - _Depende de: 1.1_

- [x] 2. Correção e Expansão Read-Only do Catálogo MCP (`MCP-01` e `MCP-04`)
  - [x] 2.1 Atualizar e adicionar testes em `tests/harness/test_mcp_catalog.py` para `spec-board-mcp` e o trio RO `MCP-04` (devem falhar)
    - Adicionar `test_mcp01_spec_board_uses_kuara_refs`, atualizar o inventário esperado para `14` servidores (`13` first-party + `context7`) com `dbhub`, `sentry-mcp` e `linear-readonly`, aceitar `verified_at` em `("2026-12-21", "2026-12-29")`, e adicionar `test_mcp04_new_servers_pass_validator_and_mcp02_audit` e `test_mcp_catalog_validation_never_writes_user_configs`.
    - Demo: `uv run pytest tests/harness/test_mcp_catalog.py -q` (deve falhar antes da atualização de `harness/mcp-catalog.toml`)
    - _Requisitos: 6.1, 6.2, 6.3, 6.4_
    - _Depende de: 1.2_
  - [x] 2.2 Atualizar `harness/mcp-catalog.toml` com `MCP-01` e as 3 novas entradas RO (`dbhub`, `sentry-mcp`, `linear-readonly`)
    - Corrigir `spec-board-mcp` (`maintainer = "kuara"`, `official_docs_url = "https://github.com/MatheusR0drigues/kuara"`, `verified_at = "2026-12-29"`, snippets `/path/to/kuara/packages/spec-board-mcp/dist/server.mjs`).
    - Adicionar `dbhub` (`@bytebase/dbhub@2.9.0` com `--config .harness/dbhub.readonly.toml`), `sentry-mcp` (`@sentry/mcp-server@4.9.0` com `--skills=inspect`) e `linear-readonly` (`https://mcp.linear.app/mcp/readonly`), sem alterar `scripts/harness/mcp_catalog.py` nem gravar qualquer arquivo `mcp_config.json`/`.mcp.json`.
    - Demo: `uv run pytest tests/harness/test_mcp_catalog.py -q` e `uv run python scripts/harness/verify.py --fast`
    - _Requisitos: 6.1, 6.2, 6.3, 6.4_
    - _Depende de: 2.1_

- [ ] 3. Registro Arquitetural dos Controles da Onda P0 (`ADR-0004`)
  - [ ] 3.1 Escrever teste em `tests/harness/test_version_sync.py` validando a presença e o conteúdo do `ADR-0004` (deve falhar)
    - Adicionar `test_adr_0004_documents_wave_p0_controls` exigindo `docs/adr/0004-wave-p0-security-hardening-and-declarative-routing.md` com `Status: Accepted` e referências explícitas a `guards.py`, `hook.py`, `cli.py`, `config.py`, `harness/core.toml` e `doctor.py`.
    - Demo: `uv run pytest tests/harness/test_version_sync.py::test_adr_0004_documents_wave_p0_controls -q` (deve falhar antes da criação do ADR)
    - _Requisitos: 7.2_
    - _Depende de: 2.2_
  - [ ] 3.2 Redigir `docs/adr/0004-wave-p0-security-hardening-and-declarative-routing.md`
    - Documentar contexto, decisões (`D1`..`D6`), impactos nos arquivos monitorados por `harness/baseline.json` e consequências de segurança e governança.
    - Demo: `uv run pytest tests/harness/test_version_sync.py -q` e `uv run python scripts/harness/verify.py --fast`
    - _Requisitos: 7.2_
    - _Depende de: 3.1_

- [ ] 4. Hardening das Guardas `data_egress`, `dangerous_shell` e `exfil_url` (`SEC-01`..`SEC-06`)
  - [ ] 4.1 Escrever testes de regressão para `SEC-01`..`SEC-06` e paridade *fail-closed* Antigravity/Claude (devem falhar)
    - Adicionar em `tests/harness/test_guards.py` os testes `test_sec01_curl_attached_method_and_delete_blocked`, `test_sec01_curl_long_upload_prefixes_blocked`, `test_sec02_loopback_only_target_rejects_mixed_and_non_http`, `test_sec03_wget_method_and_body_flags_blocked`, `test_sec04_inline_python_and_node_http_egress`, `test_sec05_rm_exe_recursive_force_blocked`, `test_sec05_cmd_attached_sq_switches_blocked`, `test_sec05_remove_item_pwsh_abbreviations`, `test_sec06_exfil_url_blocks_remote_embed_query_and_fragment` e `test_sec06_exfil_url_preserves_static_remote_and_local_refs`.
    - Adicionar em `tests/harness/test_hook.py` os testes `test_sec01_to_sec04_dual_dialect_fail_closed` e `test_sec05_sec06_dual_dialect_fail_closed`.
    - Demo: `uv run pytest tests/harness/test_guards.py tests/harness/test_hook.py -k "sec01 or sec02 or sec03 or sec04 or sec05 or sec06" -q` (deve falhar antes da implementação)
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_
    - _Depende de: 3.2_
  - [ ] 4.2 Implementar `SEC-01`..`SEC-06` em `scripts/harness/guards.py`
    - Endurecer `_curl_upload`, `_CURL_UPLOAD_SHORT_PREFIXES`/`_CURL_UPLOAD_LONG_PREFIXES`, `_is_loopback_only_target` (com parser de flags com valor e `--url`), `_wget_upload`, `_parse_inline_node` + `_inline_http_egress` (reaproveitando `_parse_inline_python`), `dangerous_shell` (`rm.exe`, `/s/q` colado, prefixos PowerShell `-r`..`-recurse` + `-fo`..`-force` preservando `-f`/`-Filter`) e `exfil_url` (bloqueio de `?`/`#` em embeds remotos fora de loopback em `write`, preservando imagens remotas estáticas sem `?`/`#`).
    - Executar `pytest`, `ruff format --check .`, `ruff check .`, `pyright`, `check_secrets.py`, `check_untrusted.py`, `check_code_risks.py`, `check_structure.py` e confirmar que `check_tamper.py` acusa apenas `scripts/harness/guards.py`.
    - Demo: `uv run pytest tests/harness/test_guards.py tests/harness/test_hook.py -q`, `uv run ruff check .` e `uv run pyright`
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_
    - _Depende de: 4.1_

- [ ] 5. Isolamento POSIX de `STATE_DIR` por UID em `scripts/harness/hook.py` (`SEC-07` parte agente)
  - [ ] 5.1 Escrever testes determinísticos de `STATE_DIR` POSIX (`0o700` + `lstat`) e Windows em `tests/harness/test_hook.py` (devem falhar)
    - Adicionar `test_sec07_posix_state_dir_uid_and_mode_0700`, `test_sec07_posix_state_dir_lstat_validates_owner_and_perms`, `test_sec07_posix_state_dir_rejects_symlink_wrong_uid_and_group_bits` (incluindo *fail-closed* em `PreToolUse` nos dois dialetos) e `test_sec07_windows_state_dir_without_getuid` usando monkeypatch de `os.name`, `os.getuid` e `os.lstat`.
    - Demo: `uv run pytest tests/harness/test_hook.py -k "sec07" -q` (deve falhar antes da implementação)
    - _Requisitos: 3.1, 3.2, 3.3, 3.4_
    - _Depende de: 4.2_
  - [ ] 5.2 Implementar `default_state_dir`, `validate_state_dir` e `ensure_secure_state_dir` em `scripts/harness/hook.py`
    - Resolver `STATE_DIR` para `Path(tempfile.gettempdir()) / f"kuara-{os.getuid()}"` em POSIX (`0o700` + validação `lstat()` rejeitando symlink, não-diretório, `st_uid != os.getuid()` e `(st_mode & 0o077) != 0`) e `Path(tempfile.gettempdir()) / "kuara"` no Windows, protegendo todas as leituras e escritas de lock, contador e flags em `hook.py` em modo *fail-closed*.
    - Validar `pytest tests/harness/test_hook.py tests/harness/test_hook_lifecycle.py`, `ruff` e `pyright`.
    - Demo: `uv run pytest tests/harness/test_hook.py tests/harness/test_hook_lifecycle.py -q`, `uv run ruff check .` e `uv run pyright`
    - _Requisitos: 3.1, 3.2, 3.3, 3.4_
    - _Depende de: 5.1_

- [ ] 6. Roteamento Declarativo `[subagent_routing]` em `config.py`, `guards.py` e `hook.py` (`SEC-08` parte agente)
  - [ ] 6.1 Escrever testes de schema, mesclagem aditiva segura, `config_path` e *fail-closed* para `[subagent_routing]` (devem falhar)
    - Adicionar em `tests/harness/test_config.py` o teste `test_sec08_subagent_routing_additive_merge_and_conflict_rejection` cobrindo extensão aditiva em `harness.toml`, rejeição de chaves/tipos inválidos e `ConfigError` quando token leve colidir com baseline pesada/bloqueada.
    - Criar `tests/harness/test_subagent_routing.py` com `test_sec08_core_toml_matches_baseline_behavior`, `test_sec08_guard_and_hook_respect_config_path` e `test_sec08_invalid_config_fails_closed` (ambos os dialetos).
    - Demo: `uv run pytest tests/harness/test_config.py tests/harness/test_subagent_routing.py -k "sec08" -q` (deve falhar antes da implementação)
    - _Requisitos: 4.1, 4.2, 4.3, 4.4_
    - _Depende de: 5.2_
  - [ ] 6.2 Implementar `SubagentRoutingConfig`, mesclagem aditiva em `scripts/harness/config.py` e integração em `guards.py` e `hook.py`
    - Adicionar `SubagentRoutingConfig`, `"subagent_routing"` em `CORE_KEYS` e `TOP_LEVEL_KEYS`, validação de tokens, mesclagem aditiva com detecção de conflitos em `merge()` e `load_subagent_routing(config_path, root=REPO_ROOT)` em `scripts/harness/config.py` (usando defaults canônicos quando `core.toml` de fixtures mínimas omitir a tabela, e sempre falhando com `ConfigError` em sintaxe/esquema/conflito inválido).
    - Conectar `subagent_routing(event, config_path=None)` em `scripts/harness/guards.py` e a resolução de `config_path` em `scripts/harness/hook.py` mantendo falha fechada em `ConfigError`.
    - Validar `pytest tests/harness/test_config.py tests/harness/test_subagent_routing.py tests/harness/test_guards.py tests/harness/test_hook.py`, `ruff` e `pyright`.
    - Demo: `uv run pytest tests/harness/test_config.py tests/harness/test_subagent_routing.py tests/harness/test_guards.py tests/harness/test_hook.py -q`, `uv run ruff check .` e `uv run pyright`
    - _Requisitos: 4.1, 4.2, 4.3, 4.4_
    - _Depende de: 6.1_

- [ ] 7. Bump SemVer Sincronizado `0.1.0 -> 0.2.0`
  - [ ] 7.1 Atualizar testes de sincronização de versão e empacotamento para `0.2.0` (devem falhar antes do bump dos manifestos)
    - Atualizar `EXPECTED_VERSION = "0.2.0"` em `tests/harness/test_version_sync.py` (desacoplando a asserção histórica `"0.1.0"` de `docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md`) e em `tests/harness/test_packaging_cli.py`.
    - Demo: `uv run pytest tests/harness/test_version_sync.py tests/harness/test_packaging_cli.py -q` (deve falhar por divergência `0.1.0` vs `0.2.0` antes da tarefa 7.2)
    - _Requisitos: 7.1_
    - _Depende de: 6.2_
  - [ ] 7.2 Atualizar `CHANGELOG.md`, `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `scripts/harness/doctor.py` e `README.md` para `0.2.0`
    - Adicionar a seção `## [0.2.0] - 2026-12-29` no topo do `CHANGELOG.md` (Keep a Changelog 1.1.0) e sincronizar a versão `0.2.0` em todos os manifestos listados (preservando `packages/spec-board-mcp/package.json` em `0.1.0`).
    - Validar `pytest tests/harness/test_version_sync.py tests/harness/test_packaging_cli.py`, `check_changelog.py --check-version-sync --require-bump`, `ruff` e `pyright`.
    - Demo: `uv run pytest tests/harness/test_version_sync.py tests/harness/test_packaging_cli.py -q` e `uv run python harness/packs/release-craft/scripts/check_changelog.py --check-version-sync --require-bump`
    - _Requisitos: 7.1_
    - _Depende de: 7.1_

- [ ] 8. Pausa Humana Consolidada: Edição de Arquivos Privilegiados e Selagem da Baseline Anti-Tamper
  - [ ] 8.1 Aplicar `SEC-07` (`STATE_DIR` POSIX `kuara-<uid>`, `0o700` + `lstat`) em `scripts/harness/cli.py` e declarar `[subagent_routing]` em `harness/core.toml`
    - _Executor: humano_
    - Atualizar `scripts/harness/cli.py` (raiz de recuperação protegida pelo `ADR-0001`, sintaxe compatível Python 3.6+) com `default_state_dir()`, `validate_state_dir()` e `ensure_secure_state_dir()` convergentes com `scripts/harness/hook.py` (POSIX `kuara-<uid>` com `0o700` e `lstat()`; Windows `kuara`), protegendo `prepare_integrity_snapshot`, `clear_integrity_snapshot` e `recover_integrity_snapshot`.
    - Adicionar a tabela explícita `[subagent_routing]` em `harness/core.toml` conforme especificado em `specs/wave-p0-hardening/design.md`.
    - Demo: `uv run python scripts/harness/check_structure.py`, `uv run ruff check scripts/harness/cli.py` e `uv run pyright scripts/harness/cli.py`
    - _Requisitos: 3.1, 3.2, 3.3, 3.4, 3.5, 4.1_
    - _Depende de: 7.2_
  - [ ] 8.2 Selar a baseline anti-tamper `harness/baseline.json` executando `check_tamper.py --update`
    - _Executor: humano_
    - Revisar os diffs dos arquivos monitorados (`scripts/harness/guards.py`, `scripts/harness/hook.py`, `scripts/harness/cli.py`, `scripts/harness/config.py`, `scripts/harness/doctor.py` e `harness/core.toml`), executar `uv run python scripts/harness/check_tamper.py --update` e confirmar `uv run python scripts/harness/check_tamper.py` com código `0`.
    - Demo: `uv run python scripts/harness/check_tamper.py --update` e `uv run python scripts/harness/check_tamper.py`
    - _Requisitos: 7.3_
    - _Depende de: 8.1_

- [ ] 9. Convergência Pós-Pausa Humana, Verificação Completa e Auditoria Independente (Gate 4)
  - [ ] 9.1 Adicionar e executar testes de convergência pós-pausa humana e validar `verify.py --fast` verde
    - Adicionar em `tests/harness/test_integrity.py` o teste `test_sec07_cli_and_hook_state_dir_converge` validando convergência exata `cli.STATE_DIR == hook.STATE_DIR` (POSIX e Windows) e recusa de `STATE_DIR` adulterado em `cli.py`.
    - Adicionar em `tests/harness/test_subagent_routing.py` a asserção de que o `harness/core.toml` real do repositório declara explicitamente a seção `[subagent_routing]` com todas as 8 listas canônicas.
    - Executar `uv run python scripts/harness/verify.py --fast` confirmando `exit 0` (`ALL GATES PASSED`, agora incluindo `controls` / `check_tamper.py`).
    - Demo: `uv run pytest tests/harness/test_integrity.py tests/harness/test_subagent_routing.py -q` e `uv run python scripts/harness/verify.py --fast`
    - _Requisitos: 3.5, 4.1, 7.3_
    - _Depende de: 8.2_
  - [ ] 9.2 Executar `verify.py` completo, revisar `git diff --stat` e concluir auditoria independente (`code-reviewer` e `security-auditor`)
    - Executar `uv run python scripts/harness/verify.py` (suíte completa, `exit 0` e `ALL GATES PASSED`) e inspecionar `git diff --stat` confirmando ausência de arquivos fora de escopo, segredos ou sensores enfraquecidos.
    - Acionar em contexto independente os subagentes `code-reviewer` e `security-auditor`, corrigir eventuais achados `blocker`/`major` (reacionando pausa humana de `check_tamper.py --update` caso alguma correção altere arquivo monitorado) e reexecutar `uv run python scripts/harness/verify.py` até obter `ALL GATES PASSED` e `VEREDITO: PASS` de ambos os auditores.
    - Demo: `uv run python scripts/harness/verify.py` e `git diff --stat`
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 3.3, 3.4, 3.5, 4.1, 4.2, 4.3, 4.4, 5.1, 5.2, 5.3, 5.4, 5.5, 6.1, 6.2, 6.3, 6.4, 7.1, 7.2, 7.3, 7.4_
    - _Depende de: 9.1_

## Notas

- **Etapa 4 fora de escopo:** nenhuma tarefa altera `~/.gemini/config/` ou arquivos `mcp_config.json`/`.mcp.json`/`claude_desktop_config.json` do usuário.
- **Pull Request e release externo:** somente após conclusão da tarefa `9.2` com `ALL GATES PASSED` e `VEREDITO: PASS` independente de `code-reviewer` e `security-auditor`, o coordenador solicita permissão explícita do humano antes de abrir PR ou publicar tag/release.
