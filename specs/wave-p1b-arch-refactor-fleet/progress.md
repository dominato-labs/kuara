# Progresso: wave-p1b-arch-refactor-fleet

- **Feature:** `wave-p1b-arch-refactor-fleet` em `specs/wave-p1b-arch-refactor-fleet/`
- **Fase atual:** Implement (Fatia 8 — Bump SemVer sincronizado `0.3.0 -> 0.4.0` em andamento)
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P1-B
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Gates 1–3 aprovados; Fatia 1 (`599612d`, `ADR-0006`); Fatia 2 (`d7ef6e0`, `ARCH-02`); Fatia 3 (`e17a8ff`, `ARCH-05`); Fatia 4 (`99efd5a`, `ARCH-06` `payload.py`); Fatia 5 (`bbd52c6`, `ARCH-06` `guards.py`); Fatia 6 (`691c4b9`, `ARCH-07a` `spec-board-mcp`); Fatia 7 (`ARCH-07b`, `fleet.py` + `init.py`, 131 testes + `ruff` + `pyright` verdes)
- **Em andamento:** Fatia 8 (`8.1`–`8.2` — Bump SemVer sincronizado `0.3.0 -> 0.4.0` nos 12 arquivos monitorados + constantes de teste)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** Concluir Fatia 8 com commit atômico, rodar sensores pré-selagem e pausar em `WAITING_HUMAN` antes da Fatia 9 (`9.1`/`9.2`), notificando o coordenador `72129a32-89e8-46d2-9bdb-2104c5edeb3d`

## Gates

- [x] Gate 1 (Specify): sensor=`PASS` (`SPEC VALID`) | human=`APPROVED` (delegado ao coordenador `72129a32-89e8-46d2-9bdb-2104c5edeb3d` pelo usuário em 2026-12-30) — validador imprime `SPEC VALID` + aprovação explícita do coordenador/usuário
- [x] Gate 2 (Design): sensor=`PASS` (`SPEC VALID`) | human=`APPROVED` (delegado ao coordenador `72129a32-89e8-46d2-9bdb-2104c5edeb3d` pelo usuário em 2026-12-30) — validador imprime `SPEC VALID` com `## Segurança` presente + aprovação explícita do coordenador/usuário
- [x] Gate 3 (Tasks): sensor=`PASS` (`SPEC VALID`) | human=`APPROVED` (delegado ao coordenador `72129a32-89e8-46d2-9bdb-2104c5edeb3d` pelo usuário em 2026-12-30) — validador imprime `SPEC VALID` (dependências só para trás, sem ciclos) + aprovação explícita do coordenador/usuário
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` completo verde + `git diff --stat` relido + `VEREDITO: PASS` do revisor independente

## Recall (Decisões Recentes)

- 2026-12-29 - Worktree `C:\Users\mathe\Documents\GitHub\wt-kuara-wave-p1b` na branch `feat/wave-p1b-arch-refactor-fleet` (base `main` `8aae699`, `v0.3.0`) - Escopo fechado em `ARCH-02`, `ARCH-05`, `ARCH-06`, `ARCH-07a`, `ARCH-07b`, bump `0.4.0` e `ADR-0006`.
- 2026-12-29 - Pesquisa de contratos confirmou: (a) exatamente 3 arquivos duplicam parsing shell (`guards.py`, `terraform_guard.py`, `check_github_workflows.py`; `check_data_contracts.py` faz parsing YAML); (b) em Thin-Repo, `terraform_guard.py` roda sem `.harness/runtime/`, exigindo estratégia determinística de resolução de `_shell_tokens.py`; (c) `_is_nested_harness_subpackage` bloqueia subpacotes sob `scripts/harness/`, exigindo módulos planos `scripts/harness/_*.py`; (d) novos módulos `scripts/harness/_*.py` entram em `harness/baseline.json` e `_PROTECTED_FILENAMES` (`cli.py`) na fatia humana consolidada junto com o despacho mínimo `fleet` em `src/kuara/cli.py`.

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas viverão em `design.md` e `docs/adr/0006-*.md`.
