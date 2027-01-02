# Plano de Implementação: Disparo Cross-Repo de Sincronização Pós-Release do Catálogo

## Visão Geral

A implementação está fatiada em nove tarefas verticais sequenciais na worktree `wt-catalog-sync-dispatch` (`chore/catalog-sync-in-memory-token`), preservando `v0.19.0` sem bump SemVer (`0` edições em `harness/baseline.json`, `_PRODUCT_SURFACE_PREFIXES` ou `CHANGELOG.md`). Cada fatia de código segue TDD (`Red -> Green` no mesmo turno do `implementer`) e encerra com `verify.py --fast` verde.

## Tarefas

- [x] 1. Outputs do job `release`, job isolado `dispatch-catalog-sync` e testes estáticos de workflow
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 2.1, 3.1, 3.2, 4.2, 4.3_
  - Implementar outputs estruturados no job `release`, job isolado `dispatch-catalog-sync` e cobertura estática inicial em `tests/harness/test_workflows.py` e `tests/harness/test_release_workflow.py`, mantendo `harness/packs/github/templates/workflows/release.yml` intocado.
  - _Demo: `uv run pytest tests/harness/test_workflows.py tests/harness/test_release_workflow.py -q && uv run python scripts/harness/verify.py --fast`_

- [x] 2. Registro arquitetural `ADR-0020` e verificação documental
  - _Requisitos: 4.1, 4.4_
  - _Depende de: 1_
  - Criar `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` e teste documental determinístico em `tests/harness/test_release_workflow.py`.
  - _Demo: `uv run pytest tests/harness/test_release_workflow.py -q && uv run python scripts/harness/verify.py --fast`_

- [x] 3. Verificação completa inicial (`verify.py`) e primeira rodada de auditorias independentes
  - _Requisitos: 1.4, 3.1, 3.2, 4.2, 4.3, 4.4_
  - _Depende de: 2_
  - Executar `uv run python scripts/harness/verify.py` completo e auditorias independentes iniciais antes da revisão do Pull Request.
  - _Demo: `uv run python scripts/harness/verify.py`_

- [x] 4. Remediação de higiene OSS (destino exclusivamente via Environment + validação pré-token) e documentação de recuperação operacional (`D8`)
  - _Requisitos: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 4.1, 4.3_
  - _Depende de: 3_
  - Atualizar primeiro `tests/harness/test_release_workflow.py` (deve falhar contra o YAML/ADR anteriores) exigindo ausência de defaults literais `|| '...'` e de slugs internos de consumidor/App, step `id: prepare` validando configuração (`CATALOG_SYNC_APP_ID`, `CATALOG_SYNC_TARGET_OWNER`, `CATALOG_SYNC_TARGET_REPO`), pré-release (`*-*`) e regex/anti-traversal **antes** de `app_token` (`if: steps.prepare.outputs.ready == 'true'`), e documentação de recuperação operacional (`Re-run failed jobs` / reexecução individual do job falho vs. sincronização manual ou agendada no consumidor) no `ADR-0020`.
  - Atualizar `.github/workflows/release.yml` e `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` removendo todos os identificadores do consumidor/App e corrigindo a referência de visibilidade do consumidor.
  - _Demo: `uv run pytest tests/harness/test_workflows.py tests/harness/test_release_workflow.py -q && uv run python scripts/harness/verify.py --fast`_

- [x] 5. Revalidação completa (`verify.py`) e nova rodada de auditorias independentes (`code-reviewer` + `security-auditor`)
  - _Requisitos: 1.4, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 4.1, 4.2, 4.3, 4.4_
  - _Depende de: 4_
  - Executar `uv run python scripts/harness/verify.py` completo (`ALL GATES PASSED`), confirmar zero ocorrências de identificadores do consumidor em todo o diff `origin/main..HEAD` e obter `VEREDITO: PASS` atualizado de `code-reviewer` e `security-auditor`.
  - _Demo: `uv run python scripts/harness/verify.py`_

- [x] 6. Proteção de identificadores nos logs do Actions via secrets de Environment e validação de mascaramento com valores fictícios (`D9`)
  - _Requisitos: 2.1, 2.2, 2.4, 2.5, 2.6, 3.1, 4.1, 4.3_
  - _Depende de: 5_
  - Atualizar primeiro `tests/harness/test_release_workflow.py` (deve falhar contra o YAML/ADR anteriores) exigindo zero `vars.*` em `.github/workflows/release.yml`, leitura exclusiva de `secrets.CATALOG_SYNC_APP_ID`, `secrets.CATALOG_SYNC_APP_PRIVATE_KEY`, `secrets.CATALOG_SYNC_TARGET_OWNER` e `secrets.CATALOG_SYNC_TARGET_REPO` em `dispatch-catalog-sync`, validação numérica `^[1-9][0-9]*$` de `APP_ID` no step `prepare` e simulação de mascaramento com valores fictícios cobrindo `prepare` (configuração completa e skip parcial), `app_token` (`with:` e log da action) e `dispatch` (`env:` e endpoint), com controle negativo contra `vars.*`.
  - Atualizar `.github/workflows/release.yml` e `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` substituindo `vars.CATALOG_SYNC_*` por `secrets.CATALOG_SYNC_*` e registrando a proteção contra exposição nos logs públicos do runner e da action.
  - _Demo: `uv run pytest tests/harness/test_workflows.py tests/harness/test_release_workflow.py -q && uv run python scripts/harness/verify.py --fast`_

- [x] 7. Revalidação final (`verify.py`), fechamento do registro de progresso e auditorias independentes pós-`D9` (`code-reviewer` + `security-auditor`)
  - _Requisitos: 1.4, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 4.1, 4.2, 4.3, 4.4_
  - _Depende de: 6_
  - Executar `uv run python scripts/harness/verify.py` completo (`ALL GATES PASSED`), obter `VEREDITO: PASS` atualizado de `code-reviewer` e `security-auditor` em contexto novo, registrar a conclusão em `progress.md` / `tasks.md` e reconfirmar `verify.py` no commit final antes da abertura do PR complementar pós-#49.
  - _Demo: `uv run python scripts/harness/verify.py`_

- [x] 8. Omissão de `app-slug` em `$GITHUB_OUTPUT` via emissão direta de token pela API REST, verificação de logs de depuração (`ACTIONS_STEP_DEBUG`) e ajuste documental no `ADR-0020` (`D10`)
  - _Requisitos: 2.5, 2.6, 4.1, 4.2, 4.3_
  - _Depende de: 7_
  - Atualizar primeiro `tests/harness/test_workflows.py` e `tests/harness/test_release_workflow.py` (devem falhar contra o YAML/ADR anteriores) exigindo zero `uses:` e zero outputs `app-slug`/`token` em `dispatch-catalog-sync`, emissão de JWT RS256 em memória (`openssl`), mascaramento `::add-mask::` de `app_jwt`, `app_slug` e `install_token` (rejeitando `\r`/`\n`), revogação em `trap cleanup EXIT`, simulação de logs de depuração (`ACTIONS_STEP_DEBUG` / `##[debug]Set output`) com `app_slug` fictício distinto de `APP_ID` (mais controle negativo provando que `Set output app-slug = ...` vazaria sem a proteção) e distinção no `ADR-0020` entre `APP_ID`/`TARGET_*` vazios (`ready=false`, `exit 0`) e `APP_PRIVATE_KEY` ausente (`exit 1`).
  - Atualizar `.github/workflows/release.yml` e `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` substituindo `actions/create-github-app-token` pela etapa direta via API REST e ajustando a documentação operacional.
  - _Demo: `uv run pytest tests/harness/test_workflows.py tests/harness/test_release_workflow.py -q && uv run python scripts/harness/verify.py --fast`_

- [x] 9. Revalidação final pós-`D10` (`verify.py`), fechamento de `progress.md` e nova rodada de auditorias independentes (`code-reviewer` + `security-auditor`)
  - _Requisitos: 1.4, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 4.1, 4.2, 4.3, 4.4_
  - _Depende de: 8_
  - Executar `uv run python scripts/harness/verify.py` completo (`ALL GATES PASSED`), obter `VEREDITO: PASS` atualizado de `code-reviewer` e `security-auditor` em contexto novo, fechar `tasks.md` / `progress.md` e reconfirmar `verify.py` no commit final antes da abertura do PR complementar pós-#50.
  - _Demo: `uv run python scripts/harness/verify.py`_

## Notas

- Commits devem usar prefixos que não acionem bump SemVer em `release-version-bump` (`chore(ci): ...`, `docs(adr): ...`, `test(harness): ...`).
- Nenhum arquivo listado em `harness/baseline.json` ou sob `_PRODUCT_SURFACE_PREFIXES` pode ser modificado.
