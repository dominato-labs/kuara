# Progresso: catalog-sync-dispatch

- **Feature:** `catalog-sync-dispatch` em `specs/catalog-sync-dispatch/`
- **Fase atual:** Implement
- **Última atualização:** 2027-01-01

Memória paginada entre sessões: mantenha o **Core State** enxuto no topo para retomadas rápidas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** n/a
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Worktree / Branch:** `wt-catalog-sync-dispatch` (`chore/catalog-sync-dispatch`)
- **Concluído:** Gates 1 (`Specify`), 2 (`Design`), 3 (`Tasks`) e Tarefa 1 (`.github/workflows/release.yml` + testes estáticos)
- **Em andamento:** Tarefa 2 (`docs/adr/0020-cross-repo-catalog-sync-dispatch.md` + teste documental)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** concluir a Tarefa 2 com `verify.py --fast` verde, registrar commit e avançar para a Tarefa 3 (`verify.py` completo + auditorias independentes)

## Gates

- [x] Gate 1 (Specify): sensor=`pass` (`SPEC VALID`) | human=`approved` — aprovado pela governança permanente da spec em thread
- [x] Gate 2 (Design): sensor=`pass` (`SPEC VALID` com `## Segurança`) | human=`approved` — revisão arquitetural `APROVADO` (recomendações D7 incorporadas) e aprovado pela governança da thread
- [x] Gate 3 (Tasks): sensor=`pass` (`SPEC VALID`) | human=`approved` — aprovado pela governança permanente da spec em thread
- [-] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify.py` completo verde + `VEREDITO: PASS` independente

## Recall (Decisões Recentes)

- 2027-01-01 - Isolar `dispatch-catalog-sync` em segundo job read-only com `environment: catalog-dispatch` e GitHub App efêmero - preserva `ADR-0012` no job `release`, evita PAT estático e mantém o template do pack `github` inalterado sem bump SemVer sobre `0.19.0`.

## Archival (Referências Frias)

- `docs/adr/0010-public-catalog-contract.md` e `docs/adr/0012-release-automation-workflow.md`.
