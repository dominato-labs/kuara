# Progresso: Sidecar JSON Opt-in para Transições de `tasks.md` (`spec-state.v1`)

- **Feature:** `spec-state-sidecar` em `specs/spec-state-sidecar/`
- **Fase atual:** Review
- **Última atualização:** 2026-12-31

Memória paginada entre sessões: mantenha o **Core State** enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`. Proibido registrar caminhos absolutos de host.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P5
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Gate 1, Gate 2, Gate 3, tarefas 1, 2, 3, 4 (selagem humana de `harness/baseline.json`) e 5 (merge `origin/main`, ADR `0015`, bump `0.15.0`, `verify.py` completo `ALL GATES PASSED`)
- **Em andamento:** auditoria independente final (`code-reviewer` + `security-auditor`) no SHA consolidado
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** após `VEREDITO: PASS` final dos revisores independentes, abrir Pull Request (`Closes #34`) e encaminhar para revisão no GitHub

## Gates

- [x] Gate 1 (Specify): sensor=`pass` | human=`approved` — `SPEC VALID: specs/spec-state-sidecar`
- [x] Gate 2 (Design): sensor=`pass` | human=`approved` — `SPEC VALID` + parecer externo `APROVADO COM AJUSTES` (4 ajustes incorporados)
- [x] Gate 3 (Tasks): sensor=`pass` | human=`approved` — `SPEC VALID: specs/spec-state-sidecar` + `verify.py --fast` verde
- [x] Gate 4 (Implement): sensor=`pass` | human=`approved` — `verify.py` completo `ALL GATES PASSED` (17/17 gates) + revisão independente (`VEREDITO: PASS`)

## Recall (Decisões Recentes)

- 2026-12-31 - Adotar sidecar JSON opt-in `spec-state.sidecar.json` derivado de `spec-state.v1`, preservando 100% retrocompatibilidade com specs sem sidecar e `packages/spec-board-mcp/`.

## Archival (Referências Frias)

- Issue #34 (`feat/spec-state-sidecar`), Onda P5. Aguarda fila de PRs da issue #32 antes de bump de versão, `CHANGELOG.md` e abertura de PR.
