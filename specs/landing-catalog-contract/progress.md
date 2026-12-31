# Progresso: landing-catalog-contract

- **Feature:** `landing-catalog-contract` em `specs/landing-catalog-contract/`
- **Fase atual:** Review / PR (todos os gates verdes e autorizados pelo dono)
- **Última atualização:** 2026-12-31

Memória paginada entre sessões: mantenha o **Core State** enxuto no topo para retomadas econômicas; decisões consolidadas vivem em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** n/a
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Issue:** `dominato-labs/kuara#10`
- **Concluído:** Gates 1, 2, 3 e 4 (`SPEC VALID`, selagem autorizada de `harness/baseline.json` na Tarefa `3.2`, `verify.py` completo `16/16 ALL GATES PASSED` na Tarefa `3.3`, revisões independentes `code-reviewer` + `security-auditor` com `VEREDITO: PASS`)
- **Em andamento:** Abertura do Pull Request (`Closes #10`) via `github-app-dominato` e encaminhamento ao GitHub (Revisor)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** Aguardar revisão/merge condicional do GitHub (Revisor) conforme `.github/release-risk-policy.json` de `origin/main`

## Gates

- [x] Gate 1 (Specify): sensor=`PASS` (`SPEC VALID: specs/landing-catalog-contract`) | human=`N/A` (aprovado pela sessão principal conforme modelo híbrido)
- [x] Gate 2 (Design): sensor=`PASS` (`SPEC VALID: specs/landing-catalog-contract`) | librarian=`APROVADO COM AJUSTES` (4 ajustes incorporados) | human=`APPROVED` (2026-12-31)
- [x] Gate 3 (Tasks): sensor=`PASS` (`SPEC VALID: specs/landing-catalog-contract`) | human=`N/A` (aprovado pela sessão principal conforme modelo híbrido)
- [x] Gate 4 (Implement): sensor=`PASS` (`verify.py` `16/16 ALL GATES PASSED`) | review=`VEREDITO: PASS` (`code-reviewer` + `security-auditor`) | human_seal=`DONE` (autorizado pelo dono em 2026-12-31)

## Auditoria Independente (Gate 4)

- `security-auditor` (contexto independente): **`VEREDITO: PASS`** (`0` blockers/majors; `2` minors corrigidos e verificados em `e72d1f9`, OWASP LLM/ASI/MCP validado).
- `code-reviewer` (contexto independente, revalidação sobre `e72d1f9`): **`VEREDITO: PASS`** (`0` blockers/majors/minors remanescentes, 45/45 testes em `test_public_catalog.py`, `PUBLIC CATALOG CHECK PASSED`, `CONTRACT HASHES CHECK PASSED`, `CHANGELOG SANITY PASSED`, `pyright 0 errors`, `ruff` limpo; único item em `check_tamper.py`: `scripts/harness/doctor.py` aguardando Tarefa humana `3.2`).

## Recall (Decisões Recentes)

- 2026-12-31 - `main @ 0cd93be` está em `v0.8.0` com `53` skills (inclui `issue-craft`), `10` Core Packs em `harness/packs/`, `6` gates e `10` guardas em `harness/core.toml`, `5` regras em `plugin/rules/` e `5` subagentes em `plugin/agents/`.
- 2026-12-31 - `harness/baseline.json` protege `scripts/harness/*.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, mas não inclui `tools/` nem `contracts/`. Posicionar gerador/validador em `tools/` evita mutação de `scripts/harness/`; entretanto, o bump MINOR `0.8.0 -> 0.9.0` exigido por `release-version-bump` altera `scripts/harness/doctor.py`, exigindo nó `- _Executor: humano_` para `check_tamper.py --update`.
