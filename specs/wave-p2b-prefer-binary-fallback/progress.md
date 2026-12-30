# Progresso: Onda P2-B — Padrão "Prefer Binary, Fallback `stdlib`" (v0.6.0)

- **Feature:** `wave-p2b-prefer-binary-fallback` em `specs/wave-p2b-prefer-binary-fallback/`
- **Fase atual:** Implement
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P2-B (`0.5.0 -> 0.6.0`, `ADR-0008`)
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Mapeamento de contratos; `requirements.md` (Gate 1); `design.md` (Gate 2); `tasks.md` (Gate 3); Tarefas `1.1`..`5.2` (todos os 9 domínios `TOOL-01..09`, `test_binary_tools_contract.py`, `ADR-0008`, documentação e bump sincronizado `0.5.0 -> 0.6.0`)
- **Em andamento:** `WAITING_HUMAN` aguardando `6.1` (`uv run python scripts/harness/check_tamper.py --update`)
- **Bloqueios e anti-loop:** `tests/harness/test_issue_46_bi_pbip_fast.py:61` (`assert len(pack.gates) == 1`) precisa ajuste para `2` (regra da tarefa `4.2`, que adicionou `pbip-bpa` em `bi-pbip`); `26` testes de tamper (`test_check_controls`, `test_check_tamper`, `test_hook_lifecycle`) aguardam selagem humana em `6.1`.
- **Próximo passo:** Resolver achado `test_issue_46_bi_pbip_fast.py:61` e executar `6.1` (`- _Executor: humano_`: `uv run python scripts/harness/check_tamper.py --update`), seguido de `7.1` (`verify.py` + revisão independente)

## Gates

- [x] Gate 1 (Specify): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 2 (Design): sensor=`pass` (`SPEC VALID` com `## Segurança`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 3 (Tasks): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` completo verde + `git diff --stat` relido + `VEREDITO: PASS` do revisor independente

## Recall (Decisões Recentes)

- 2026-12-30 - Escopo fechado da Onda P2-B: padrão *Prefer Binary, Fallback `stdlib`* nos 9 domínios (`TOOL-01..09`), bump `0.5.0 -> 0.6.0` e `ADR-0008`, mantendo `stdlib-only`, 52 skills PT-BR, 3 camadas de packs/policies, 10 guardas e 4 hooks.
- 2026-12-30 - Controles sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json`) terão `0` linhas editadas por agentes e ficarão agrupados em fatia humana `- _Executor: humano_` em `tasks.md`.

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas vivem em `design.md` e `docs/adr/`.
