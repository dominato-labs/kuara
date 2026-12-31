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
- **Concluído:** Gate 1, Gate 2, Gate 3, tarefa 1, tarefa 2, tarefa 3 (`SKILL.md` 4475 B, `STRUCTURE VALID`, ADR-0014)
- **Em andamento:** revisão independente (`code-reviewer` + `security-auditor`)
- **Bloqueios e anti-loop:** nenhum (aguarda selagem humana da tarefa 4 e fila de PRs da #32 para tarefa 5)
- **Próximo passo:** concluir revisão independente, publicar branch `feat/spec-state-sidecar` e pausar em `WAITING_HUMAN` na tarefa 4 até selagem de `harness/baseline.json` e fechamento da fila da #32

## Gates

- [x] Gate 1 (Specify): sensor=`pass` | human=`approved` — `SPEC VALID: specs/spec-state-sidecar`
- [x] Gate 2 (Design): sensor=`pass` | human=`approved` — `SPEC VALID` + parecer externo `APROVADO COM AJUSTES` (4 ajustes incorporados)
- [x] Gate 3 (Tasks): sensor=`pass` | human=`approved` — `SPEC VALID: specs/spec-state-sidecar` + `verify.py --fast` verde
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` verde + `git diff --stat` relido + `VEREDITO: PASS` dos revisores independentes

## Recall (Decisões Recentes)

- 2026-12-31 - Adotar sidecar JSON opt-in `spec-state.sidecar.json` derivado de `spec-state.v1`, preservando 100% retrocompatibilidade com specs sem sidecar e `packages/spec-board-mcp/`.

## Archival (Referências Frias)

- Issue #34 (`feat/spec-state-sidecar`), Onda P5. Aguarda fila de PRs da issue #32 antes de bump de versão, `CHANGELOG.md` e abertura de PR.
