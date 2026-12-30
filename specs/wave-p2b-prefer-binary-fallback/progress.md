# Progresso: Onda P2-B — Padrão "Prefer Binary, Fallback `stdlib`" (v0.6.0)

- **Feature:** `wave-p2b-prefer-binary-fallback` em `specs/wave-p2b-prefer-binary-fallback/`
- **Fase atual:** Review
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P2-B (`0.5.0 -> 0.6.0`, `ADR-0008`)
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Pesquisa de contratos, `requirements.md` (Gate 1 aprovado), `design.md` (Gate 2 aprovado), `tasks.md` (Gate 3 aprovado), Fatias `1.1..5.2` (`78efebc`, `931e88f`, `a05e859`, `32427ac`, `dd9de61`, `074f95a`, `5e211a2`, `23ff03a`, `374a818`, `afb26d3`, `1e5cc5c`), Fatia humana `6.1` (`0e9b672`, `harness/baseline.json` selado `31/31`), correções pós-auditoria (`733832a`) e Checkpoint final `7.1` (`verify.py` `15/15` `ALL GATES PASSED`, `code-reviewer` e `security-auditor` aprovados)
- **Em andamento:** Gate 4 (`Implement` / `Review`) concluído; pronto para revisão da sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d` e permissão de PR pelo usuário
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** Notificar a sessão coordenadora sobre a conclusão do Gate 4 (PR mantido fechado até permissão explícita do usuário)

## Gates

- [x] Gate 1 (Specify): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 2 (Design): sensor=`pass` (`SPEC VALID` com `## Segurança`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 3 (Tasks): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 4 (Implement): sensor=`pass` (`15/15 ALL GATES PASSED`) | review=`pass` (`code-reviewer` + `security-auditor`) | human=`approved` (`6.1` selado em `0e9b672`)

## Revisão Independente

- **code-reviewer:** VEREDITO: PASS (`0` blockers, `0` majors; achado `major` em `audit_deps.py` e `minor` em `check_web_ui.py` corrigidos e cobertos por testes de regressão em `733832a`)
- **security-auditor:** VEREDITO: PASS (`0` blockers, `0` majors; endurecimento `minor` em `check_web_ui.py` aplicado em `733832a`)
- **verify.py completo:** `ALL GATES PASSED (secrets, untrusted, controls, code-risks, specs, structure, ruff-format, ruff-lint, pyright, pytest, test-determinism, test-integrity, changelog-version-sync, release-version-bump, spec-board-mcp)` (15/15, exit `0`)

## Recall (Decisões Recentes)

- 2026-12-30 - Escopo fechado da Onda P2-B: padrão *Prefer Binary, Fallback `stdlib`* nos 9 domínios (`TOOL-01..09`), bump `0.5.0 -> 0.6.0` e `ADR-0008`, mantendo `stdlib-only`, 52 skills PT-BR, 3 camadas de packs/policies, 10 guardas e 4 hooks.
- 2026-12-30 - Decisão D1: helper autocontido + contrato transversal (`test_binary_tools_contract.py`), preservando `0` edições em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, com única selagem humana `6.1` de `harness/baseline.json` (`0e9b672`).

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas vivem em `design.md` e `docs/adr/0008-prefer-binary-fallback-stdlib.md`.
