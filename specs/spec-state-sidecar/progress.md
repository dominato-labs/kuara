# Progresso: Sidecar JSON Opt-in para Transições de `tasks.md` (`spec-state.v1`)

- **Feature:** `spec-state-sidecar` em `specs/spec-state-sidecar/`
- **Fase atual:** Implement
- **Última atualização:** 2026-12-31

Memória paginada entre sessões: mantenha o **Core State** enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`. Proibido registrar caminhos absolutos de host.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P5
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Gate 1, Gate 2, Gate 3, tarefa 1 (52 testes), tarefa 2 (224 testes Python + 70 testes/smoke `spec-board-mcp` verdes)
- **Em andamento:** tarefa 3 (documentação em `plugin/skills/spec-driven/` e ADR `0014-spec-state-sidecar-v1.md`)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** concluir tarefa 3 via `implementer`, rodar revisão independente (`code-reviewer` + `security-auditor`) e pausar em `WAITING_HUMAN` na tarefa 4 (selagem de `harness/baseline.json`) e fila da #32

## Gates

- [x] Gate 1 (Specify): sensor=`pass` | human=`approved` — `SPEC VALID: specs/spec-state-sidecar`
- [x] Gate 2 (Design): sensor=`pass` | human=`approved` — `SPEC VALID` + parecer externo `APROVADO COM AJUSTES` (4 ajustes incorporados)
- [x] Gate 3 (Tasks): sensor=`pass` | human=`approved` — `SPEC VALID: specs/spec-state-sidecar` + `verify.py --fast` verde
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` verde + `git diff --stat` relido + `VEREDITO: PASS` dos revisores independentes

## Recall (Decisões Recentes)

- 2026-12-31 - Adotar sidecar JSON opt-in `spec-state.sidecar.json` derivado de `spec-state.v1`, preservando 100% retrocompatibilidade com specs sem sidecar e `packages/spec-board-mcp/`.

## Archival (Referências Frias)

- Issue #34 (`feat/spec-state-sidecar`), Onda P5. Aguarda fila de PRs da issue #32 antes de bump de versão, `CHANGELOG.md` e abertura de PR.
