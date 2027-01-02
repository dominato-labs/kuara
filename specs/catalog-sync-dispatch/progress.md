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
- **Worktree / Branch:** `wt-catalog-sync-dispatch` (`chore/catalog-sync-in-memory-token`)
- **Concluído:** Gates 1 (`Specify`), 2 (`Design`), 3 (`Tasks`), 4 (`Implement`) e Tarefas 1 a 9 (`D8`, `D9` e `D10` concluídas)
- **Em andamento:** revalidação do PR #51 após correção do tratamento de falhas de revogação
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** confirmar o novo parecer de release e o check `verify` antes do merge manual

## Gates

- [x] Gate 1 (Specify): sensor=`pass` (`SPEC VALID`) | human=`approved` — aprovado pela governança permanente da spec em thread
- [x] Gate 2 (Design): sensor=`pass` (`SPEC VALID` com `## Segurança`) | human=`approved` — revisão arquitetural `APROVADO` (`D7`, `D8`, `D9` e `D10` incorporadas)
- [x] Gate 3 (Tasks): sensor=`pass` (`SPEC VALID`) | human=`approved` — plano atualizado com Tarefas 4 a 9 validado por `validate_spec.py`
- [x] Gate 4 (Implement): sensor=`pass` (`ALL GATES PASSED`, 17 gates) | human=`approved` — auditorias independentes `code-reviewer` e `security-auditor` aprovadas com VEREDITO: PASS pós-`D10`

## Recall (Decisões Recentes)

- PR #51 - O `cleanup` descartava a resposta de revogação e ocultava erros de transporte. Agora, o sucesso requer HTTP `204` com transporte bem-sucedido. Outros resultados geram aviso sem dados sensíveis e preservam o código de saída original. A resposta da emissão usa arquivo temporário de acesso restrito, removido após a leitura.

- 2027-01-02 - Substituir `actions/create-github-app-token` por emissão e revogação direta do token de instalação pela API REST sem gravar `app-slug` nem `token` em `$GITHUB_OUTPUT`, mascarando `app_slug`/`app_jwt`/`install_token` via `::add-mask::` e distinguindo a ausência de `CATALOG_SYNC_APP_PRIVATE_KEY` no `ADR-0020` (`D10`) - elimina exposição de `app-slug` em `##[debug]Set output` sob `ACTIONS_STEP_DEBUG`.

- 2027-01-02 - Migrar `CATALOG_SYNC_APP_ID`, `CATALOG_SYNC_TARGET_OWNER` e `CATALOG_SYNC_TARGET_REPO` de `vars.*` para `secrets.*` no Environment `catalog-dispatch` e testar mascaramento com valores fictícios (`D9`) - impede impressão dos identificadores no cabeçalho `env:` do runner antes de `prepare` e nos logs de `actions/create-github-app-token`.
- 2027-01-02 - Parametrizar destino exclusivamente no Environment `catalog-dispatch` sem defaults literais e validar entradas no step `prepare` antes de emitir o token (`D8`) - remove identificadores do consumidor do repositório público e documenta recuperação via reexecução isolada do job falho.
- 2027-01-01 - Isolar `dispatch-catalog-sync` em segundo job read-only com `environment: catalog-dispatch` e GitHub App efêmero - preserva `ADR-0012` no job `release`, evita PAT estático e mantém o template do pack `github` inalterado sem bump SemVer sobre `0.19.0`.

## Archival (Referências Frias)

- `docs/adr/0010-public-catalog-contract.md` e `docs/adr/0012-release-automation-workflow.md`.
