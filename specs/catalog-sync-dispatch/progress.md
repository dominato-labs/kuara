# Progresso: catalog-sync-dispatch

- **Feature:** `catalog-sync-dispatch` em `specs/catalog-sync-dispatch/`
- **Fase atual:** Implement
- **Última atualização:** 2027-01-02

Memória paginada entre sessões: mantenha o **Core State** enxuto no topo para retomadas rápidas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** n/a
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Worktree / Branch:** `wt-catalog-sync-dispatch` (`chore/catalog-sync-dispatch`)
- **Concluído:** Gates 1 (`Specify`), 2 (`Design`), 3 (`Tasks`) e Tarefas 1, 2, 3 e 4 (`D8`)
- **Em andamento:** Tarefa 5 (`verify.py` completo e reauditoria independente `code-reviewer` + `security-auditor`)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** executar `verify.py` completo, confirmar zero identificadores do consumidor em `git diff origin/main..HEAD` e obter `VEREDITO: PASS` atualizado dos dois auditores independentes

## Gates

- [x] Gate 1 (Specify): sensor=`pass` (`SPEC VALID`) | human=`approved` — aprovado pela governança permanente da spec em thread
- [x] Gate 2 (Design): sensor=`pass` (`SPEC VALID` com `## Segurança`) | human=`approved` — revisão arquitetural `APROVADO` (`D7` e remediação de higiene `D8` incorporadas)
- [x] Gate 3 (Tasks): sensor=`pass` (`SPEC VALID`) | human=`approved` — plano atualizado com Tarefas 4 e 5 validado por `validate_spec.py`
- [-] Gate 4 (Implement): sensor=`pending` | human=`pending` — revalidação após remediação `D8` do PR #48

## Recall (Decisões Recentes)

- 2027-01-02 - Parametrizar destino exclusivamente por `vars.CATALOG_SYNC_TARGET_OWNER` / `vars.CATALOG_SYNC_TARGET_REPO` sem defaults literais e validar entradas no step `prepare` antes de emitir o token (`D8`) - remove identificadores do consumidor do repositório público e documenta recuperação via reexecução isolada do job falho.
- 2027-01-01 - Isolar `dispatch-catalog-sync` em segundo job read-only com `environment: catalog-dispatch` e GitHub App efêmero - preserva `ADR-0012` no job `release`, evita PAT estático e mantém o template do pack `github` inalterado sem bump SemVer sobre `0.19.0`.

## Archival (Referências Frias)

- `docs/adr/0010-public-catalog-contract.md` e `docs/adr/0012-release-automation-workflow.md`.
