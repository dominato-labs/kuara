# Progresso: Onda P2-A — Reorganização dos 16 Packs em 3 Camadas, Desacoplamento MCP-03 e Pinning TOFU MCP-02

- **Feature:** `wave-p2a-packs-3layers-mcp02` em `specs/wave-p2a-packs-3layers-mcp02/`
- **Fase atual:** Review
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P2-A (`0.4.0 -> 0.5.0`, `ADR-0007`)
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Pesquisa de contratos, `requirements.md` (Gate 1 aprovado), `design.md` (Gate 2 aprovado), `tasks.md` (Gate 3 aprovado), Fatias `1.1..5.2` (`d43b72c`, `64a7339`, `087df82`, `f9f9f08`, `9aba834`), Fatia humana `6.1` (`baa4a12`, `harness/baseline.json` selado `31/31`) e Checkpoint final `7.1` (`verify.py` `15/15` `ALL GATES PASSED`, `code-reviewer` e `security-auditor` aprovados)
- **Em andamento:** Gate 4 (`Implement` / `Review`) concluído; pronto para revisão da sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d` e permissão de PR pelo usuário
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** Notificar a sessão coordenadora sobre a conclusão do Gate 4 (PR mantido fechado até permissão explícita do usuário)

## Gates

- [x] Gate 1 (Specify): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 2 (Design): sensor=`pass` (`SPEC VALID` com `## Segurança`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 3 (Tasks): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 4 (Implement): sensor=`pass` (`15/15 ALL GATES PASSED`) | review=`pass` (`code-reviewer` + `security-auditor`) | human=`approved` (`6.1` selado em `baa4a12`)

## Revisão Independente

- **code-reviewer:** VEREDITO: PASS (`0` blockers, `0` majors, 2 minors informativos)
- **security-auditor:** VEREDITO: PASS (`0` blockers, `0` majors, 2 minors informativos)
- **verify.py completo:** `ALL GATES PASSED (secrets, untrusted, controls, code-risks, specs, structure, ruff-format, ruff-lint, pyright, pytest, test-determinism, test-integrity, changelog-version-sync, release-version-bump, spec-board-mcp)` (15/15, exit `0`)

## Recall (Decisões Recentes)

- 2026-12-30 - Escopo fechado da Onda P2-A: 16 packs em 3 camadas (10 Core Packs, 2 Policies em `[policies.*]` e 3 packs em `packs-contrib`), `MCP-03` e `MCP-02` (`--verify-mcp-schemas` + `remote-https-unpinned`), bump `0.4.0 -> 0.5.0` e `ADR-0007`.
- 2026-12-30 - Todos os arquivos sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json`) permanecerão em fatia humana dedicada `- _Executor: humano_` em `tasks.md`.

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas vivem em `design.md` e `docs/adr/`.
