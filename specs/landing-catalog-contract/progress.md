# Progresso: landing-catalog-contract

- **Feature:** `landing-catalog-contract` em `specs/landing-catalog-contract/`
- **Fase atual:** Implement -> WAITING_HUMAN (Tarefa `3.2`: selagem de `harness/baseline.json`)
- **Última atualização:** 2026-12-31

Memória paginada entre sessões: mantenha o **Core State** enxuto no topo para retomadas econômicas; decisões consolidadas vivem em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** n/a
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Issue:** `dominato-labs/kuara#10`
- **Concluído:** Gates 1, 2 e 3 (`SPEC VALID` + aprovação humana Gate 2), todas as tarefas de agente (`1.1`, `2.1`, `3.1` + endurecimento pós-auditoria `e72d1f9`) e revisões independentes (`code-reviewer` e `security-auditor`: ambos `VEREDITO: PASS`, `0` achados abertos)
- **Em andamento:** `WAITING_HUMAN` na Tarefa `3.2` (`uv run python scripts/harness/check_tamper.py --update` por causa de `KIT_VERSION = "0.9.0"` em `scripts/harness/doctor.py`)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** Após selagem humana em `3.2` e `verify.py` completo em `3.3`, solicitar aprovação explícita para abrir o PR de `feat/public-catalog-contract` contra `main`

## Gates

- [x] Gate 1 (Specify): sensor=`PASS` (`SPEC VALID: specs/landing-catalog-contract`) | human=`N/A` (aprovado pela sessão principal conforme modelo híbrido)
- [x] Gate 2 (Design): sensor=`PASS` (`SPEC VALID: specs/landing-catalog-contract`) | librarian=`APROVADO COM AJUSTES` (4 ajustes incorporados) | human=`APPROVED` (2026-12-31)
- [x] Gate 3 (Tasks): sensor=`PASS` (`SPEC VALID: specs/landing-catalog-contract`) | human=`N/A` (aprovado pela sessão principal conforme modelo híbrido)
- [ ] Gate 4 (Implement): agent_tasks=`PASS` | review=`VEREDITO: PASS` (`code-reviewer` + `security-auditor`) | human_seal=`WAITING_HUMAN` (Tarefa `3.2`)

## Auditoria Independente (Gate 4)

- `security-auditor` (contexto independente): **`VEREDITO: PASS`** (`0` blockers/majors; `2` minors corrigidos e verificados em `e72d1f9`, OWASP LLM/ASI/MCP validado).
- `code-reviewer` (contexto independente, revalidação sobre `e72d1f9`): **`VEREDITO: PASS`** (`0` blockers/majors/minors remanescentes, 45/45 testes em `test_public_catalog.py`, `PUBLIC CATALOG CHECK PASSED`, `CONTRACT HASHES CHECK PASSED`, `CHANGELOG SANITY PASSED`, `pyright 0 errors`, `ruff` limpo; único item em `check_tamper.py`: `scripts/harness/doctor.py` aguardando Tarefa humana `3.2`).

## Recall (Decisões Recentes)

- 2026-12-31 - `main @ 0cd93be` está em `v0.8.0` com `53` skills (inclui `issue-craft`), `10` Core Packs em `harness/packs/`, `6` gates e `10` guardas em `harness/core.toml`, `5` regras em `plugin/rules/` e `5` subagentes em `plugin/agents/`.
- 2026-12-31 - `harness/baseline.json` protege `scripts/harness/*.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, mas não inclui `tools/` nem `contracts/`. Posicionar gerador/validador em `tools/` evita mutação de `scripts/harness/`; entretanto, o bump MINOR `0.8.0 -> 0.9.0` exigido por `release-version-bump` altera `scripts/harness/doctor.py`, exigindo nó `- _Executor: humano_` para `check_tamper.py --update`.
