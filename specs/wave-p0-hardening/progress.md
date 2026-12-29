# Progresso: wave-p0-hardening

- **Feature:** `wave-p0-hardening` em `specs/wave-p0-hardening/`
- **Fase atual:** Implement
- **Última atualização:** 2026-12-29

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P0
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Gates 1-3 aprovados (`SPEC VALID`); Fatia 1 (`1.1` e `1.2` — `LIC-01`..`LIC-03`), Fatia 2 (`2.1` e `2.2` — `MCP-01` e `MCP-04`), Fatia 3 (`3.1` e `3.2` — `ADR-0004`), Fatia 4 (`4.1` e `4.2` — `SEC-01`..`SEC-06` em `scripts/harness/guards.py`), Fatia 5 (`5.1` e `5.2` — `SEC-07` em `scripts/harness/hook.py`), Fatia 6 (`6.1` e `6.2` — `SEC-08` parte agente em `scripts/harness/config.py`, `scripts/harness/guards.py` e `scripts/harness/hook.py`) e Fatia 7 (`7.1` e `7.2` — bump SemVer sincronizado `0.1.0 -> 0.2.0`) concluídas (`check_tamper.py` acusa exclusivamente `scripts/harness/config.py`, `scripts/harness/doctor.py`, `scripts/harness/guards.py` e `scripts/harness/hook.py`, selagem humana em `8.2`)
- **Em andamento:** pausa humana `WAITING_HUMAN` nas tarefas `8.1` e `8.2`
- **Bloqueios e anti-loop:** nenhum (pausa humana consolidada nos nós `8.1` e `8.2` com `- _Executor: humano_`)
- **Próximo passo:** pausa humana (`WAITING_HUMAN`) na Fatia 8 — `8.1` (`SEC-07` em `scripts/harness/cli.py` + `[subagent_routing]` em `harness/core.toml`) e `8.2` (`check_tamper.py --update` para selar `harness/baseline.json`)

## Gates

- [x] Gate 1 (Specify): sensor=`PASS` (`SPEC VALID`) | human=`APPROVED` (2026-12-29) — validador imprime `SPEC VALID` + aprovação explícita do usuário
- [x] Gate 2 (Design): sensor=`PASS` (`SPEC VALID`) | human=`APPROVED` (2026-12-29) — validador imprime `SPEC VALID` com `## Segurança` presente + aprovação explícita do usuário
- [x] Gate 3 (Tasks): sensor=`PASS` (`SPEC VALID`) | human=`APPROVED` (2026-12-29) — validador imprime `SPEC VALID` (dependências só para trás, sem ciclos) + aprovação explícita do usuário
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` completo verde + `git diff --stat` relido + `VEREDITO: PASS` do revisor independente

## Recall (Decisões Recentes)

- 2026-12-29 - Branch `feat/wave-p0-hardening` criada na worktree `wave_p0_hardening` - Segue `AGENTS.md` e preserva `main` intacta.
- 2026-12-29 - Gate 1 (`requirements.md`) aprovado pelo usuário com `SPEC VALID` - 7 requisitos / 34 critérios EARS fechados.
- 2026-12-29 - Gate 2 (`design.md`) aprovado pelo usuário com `SPEC VALID` e `verify.py --fast` verde.
- 2026-12-29 - `tasks.md` estruturado em 9 fatias verticais (18 tarefas, TDD estrito e pausa humana consolidada em `8.1` e `8.2` para `cli.py`, `harness/core.toml` e `harness/baseline.json`) e validado com `SPEC VALID`.
- 2026-12-29 - Fatia 1 (`1.1` e `1.2` — `LIC-01`..`LIC-03`) concluída: PEP 639 (`Metadata-Version: 2.4`, `License-Expression: MIT`, `License-File: LICENSE`, `<dist-info>/licenses/LICENSE`, `LICENSE` no sdist), `plugin/plugin.json` com `license`/`repository`/`homepage` e `license: MIT` nas 52 `SKILL.md` (versão mantida em `0.1.0`).
- 2026-12-29 - Fatia 2 (`2.1` e `2.2` — `MCP-01` e `MCP-04`) concluída: `spec-board-mcp` atualizado para `kuara` e trio RO adicionado (`dbhub`, `sentry-mcp`, `linear-readonly` -> 14 servidores: 13 first-party + `context7`), sem editar `scripts/harness/mcp_catalog.py` nem gravar configs MCP do usuário.
- 2026-12-29 - Fatia 3 (`3.1` e `3.2` — `ADR-0004`) concluída: `docs/adr/0004-wave-p0-security-hardening-and-declarative-routing.md` criado em PT-BR (`Status: Accepted`) documentando `SEC-01`..`SEC-08`, `LIC-01`..`LIC-03`, `MCP-01`/`MCP-04`, bump `0.2.0` e selagem humana via `check_tamper.py --update`, com teste `test_adr_0004_documents_wave_p0_controls` e `verify.py --fast` verde.
- 2026-12-29 - Fatia 4 (`4.1` e `4.2` — `SEC-01`..`SEC-06`) concluída: endurecimento de `data_egress` (`-X` colado/`DELETE`, prefixos longos `curl`, `_is_loopback_only_target` com parser de flags e `is_pwsh`, `_wget_upload`, `_parse_inline_node` + `_inline_http_egress`), `dangerous_shell` (`rm.exe`, `/s/q` colado, prefixos PowerShell `-r`..`-recurse` + `-fo`..`-force` preservando `-f`/`-Filter` e `-Recurse:$false`) e `exfil_url` (bloqueio de `?`/`#` em embeds remotos fora de loopback em `write`), com paridade *fail-closed* Antigravity/Claude e fixtures de teste montadas por concatenação. `check_tamper.py` acusa exclusivamente `scripts/harness/guards.py` (selagem humana em `8.2`).
- 2026-12-29 - Fatia 5 (`5.1` e `5.2` — `SEC-07` parte agente) concluída: `default_state_dir()`, `validate_state_dir()` e `ensure_secure_state_dir()` adicionados em `scripts/harness/hook.py` (POSIX `kuara-<uid>` com `0o700` e `lstat()`, Windows `kuara` sem `os.getuid()`, `_NATIVE_PATH` para evitar `NotImplementedError` sob `monkeypatch` de `os.name`, e proteção de `_acquire_verify_lock`, `_touch_flag`, `_clear_flag`, `_read_count`, `_write_count` e `run()` com resposta *fail-closed* em `PreToolUse` nos dois dialetos e erro explícito em não-`pre`). Compatibilidade `0o700` adicionada em `tests/harness/conftest.py` (POSIX) e `mkdir(mode=0o700)` em `test_hook.py`/`test_hook_lifecycle.py`. `check_tamper.py` acusa exclusivamente `scripts/harness/guards.py` e `scripts/harness/hook.py` (selagem humana em `8.2`).
- 2026-12-29 - Fatia 6 (`6.1` e `6.2` — `SEC-08` parte agente) concluída: `SubagentRoutingConfig`, `CORE_KEYS`/`TOP_LEVEL_KEYS` com `"subagent_routing"`, validação de tokens/esquema, mesclagem aditiva segura com rejeição de conflito pesado vs leve (`"inherit"`, `heavy_model_tokens`, `heavy_swarm_tokens`) e `load_subagent_routing(config_path, root=REPO_ROOT)` adicionados em `scripts/harness/config.py`; `subagent_routing(event, config_path=None)` em `scripts/harness/guards.py` parametrizado com falha fechada em `ConfigError`/`OSError` após retorno rápido para não-`subagent`; `handle_pre` e `run` em `scripts/harness/hook.py` passando `config_path` apenas a `guards.subagent_routing`. `harness/core.toml` preservado intacto (edição humana em `8.1`). Testes `test_config.py::test_sec08_subagent_routing_additive_merge_and_conflict_rejection` e `test_subagent_routing.py` criados e verdes; `check_tamper.py` acusa exclusivamente `scripts/harness/config.py`, `scripts/harness/guards.py` e `scripts/harness/hook.py` (selagem humana em `8.2`).
- 2026-12-29 - Fatia 7 (`7.1` e `7.2` — bump SemVer `0.1.0 -> 0.2.0`) concluída: testes (`test_version_sync.py` desacoplado do `0.1.0` histórico do `ADR-0001`, `test_packaging_cli.py`, `test_doctor.py`) atualizados primeiro (Red -> Green); `CHANGELOG.md` (`## [0.2.0] - 2026-12-29`), `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `scripts/harness/doctor.py`, `README.md` e entrada local em `uv.lock` sincronizados para `0.2.0` (`packages/spec-board-mcp/package.json` preservado em `0.1.0` conforme D1). `check_changelog.py --check-version-sync --require-bump` verde; `check_tamper.py` acusa exclusivamente `scripts/harness/config.py`, `scripts/harness/doctor.py`, `scripts/harness/guards.py` e `scripts/harness/hook.py`. Próximo passo: `WAITING_HUMAN` nas tarefas `8.1` e `8.2`.

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas vivem em `design.md` e `docs/adr/`. Mova entregas antigas para resumo condensado se este arquivo ultrapassar 80 linhas.
