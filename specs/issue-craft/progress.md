# Progresso: issue-craft

- **Feature:** `issue-craft` em `specs/issue-craft/`
- **Fase atual:** Implement
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** n/a
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Gates 1, 2 e 3 aprovados pelo usuário (`requirements.md`, `design.md`, `tasks.md`); Fatia 1 (`1.1` Red -> `1.2` Green — skill `issue-craft`, referências, catálogo, pack `github` e evals `52 -> 53`); Fatia 2 (`2.1` Red -> `2.2` Green — 3 templates opt-in `.github/ISSUE_TEMPLATE/`, scaffolder `stdlib-only` e testes determinísticos offline); Tarefa `3.1` (bump SemVer `0.7.3 -> 0.8.0` sincronizado nos 10 manifestos, `uv.lock` e 3 testes de versão)
- **Em andamento:** `WAITING_HUMAN` — aguardando selagem humana de `harness/baseline.json` no nó `3.2` (`check_tamper.py --update`)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** `WAITING_HUMAN` para executar o nó `3.2` (`uv run python scripts/harness/check_tamper.py --update`) e selar `harness/baseline.json`, seguindo então para o checkpoint final `3.3`

## Gates

- [x] Gate 1 (Specify): sensor=`PASS` | human=`APPROVED` (2026-12-30) — validador imprimiu `SPEC VALID: specs/issue-craft` + aprovação explícita do usuário
- [x] Gate 2 (Design): sensor=`PASS` | human=`APPROVED` (2026-12-30) — validador imprimiu `SPEC VALID: specs/issue-craft` com `## Segurança` presente + aprovação explícita do usuário (D1 confirmada: script opt-in sem tocar `init.py`)
- [x] Gate 3 (Tasks): sensor=`PASS` | human=`APPROVED` (2026-12-30) — validador imprimiu `SPEC VALID: specs/issue-craft` + aprovação explícita do usuário
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` completo verde + `git diff --stat` relido + `VEREDITO: PASS` do revisor independente

## Recall (Decisões Recentes)

- 2026-12-30 - `SKILL_MAX_BYTES = 5_000` B LF (`ADR-0009`) confirmado em `scripts/harness/check_structure.py`: `SKILL.md` enxuto com detalhamento em `references/*.md` e polaridade negativa obrigatória.
- 2026-12-30 - Adição de skill em `plugin/skills/` aciona `release-version-bump` MINOR (`0.7.3 -> 0.8.0`) e exigirá nó dedicado `- _Executor: humano_` para selar `harness/baseline.json` (`check_tamper.py --update`).

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas viverão em `design.md` e `docs/adr/`.
