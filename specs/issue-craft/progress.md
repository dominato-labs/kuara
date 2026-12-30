# Progresso: issue-craft

- **Feature:** `issue-craft` em `specs/issue-craft/`
- **Fase atual:** Review
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** n/a
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Gates 1, 2 e 3 aprovados pelo usuário (`requirements.md`, `design.md`, `tasks.md`); Fatia 1 (`1.1`, `1.2`); Fatia 2 (`2.1`, `2.2`); Tarefa `3.1` (bump `0.8.0`); Tarefa `3.2` (selagem humana autorizada de `harness/baseline.json` — `TAMPER CHECK PASSED (31 file(s) verified)`)
- **Em andamento:** Tarefa `3.3` (Checkpoint final: `verify.py` completo + revisões independentes `code-reviewer` e `security-auditor`)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** Concluir `verify.py` completo, obter `VEREDITO: PASS` independente e pedir permissão para abrir o PR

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
