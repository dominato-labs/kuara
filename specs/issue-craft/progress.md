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
- **Concluído:** Gates 1, 2, 3 e 4; todas as 3 fatias (`1.1`, `1.2`, `2.1`, `2.2`, `3.1`, `3.2` selagem humana autorizada de `harness/baseline.json`, `3.3` checkpoint final `verify.py` `15/15` + revisões independentes)
- **Em andamento:** nenhum (branch `feat/issue-craft` pronta para abertura de PR mediante permissão do usuário)
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** Solicitar permissão explícita ao usuário para abrir o Pull Request de `feat/issue-craft` (`v0.8.0`) contra `main`

## Gates

- [x] Gate 1 (Specify): sensor=`PASS` | human=`APPROVED` (2026-12-30) — validador imprimiu `SPEC VALID: specs/issue-craft` + aprovação explícita do usuário
- [x] Gate 2 (Design): sensor=`PASS` | human=`APPROVED` (2026-12-30) — validador imprimiu `SPEC VALID: specs/issue-craft` com `## Segurança` presente + aprovação explícita do usuário (D1 confirmada: script opt-in sem tocar `init.py`)
- [x] Gate 3 (Tasks): sensor=`PASS` | human=`APPROVED` (2026-12-30) — validador imprimiu `SPEC VALID: specs/issue-craft` + aprovação explícita do usuário
- [x] Gate 4 (Implement): sensor=`PASS` (`verify.py` `15/15` `ALL GATES PASSED`) | review=`VEREDITO: PASS` (`code-reviewer` + `security-auditor`)

## Auditoria Independente (Gate 4)

- `code-reviewer` (contexto independente, commit `bb7c29d`): VEREDITO: PASS (`verify.py` `15/15` `ALL GATES PASSED`, `check_tamper.py` `31 file(s) verified`, `0` blockers/majors, `2` minors não bloqueantes, `0` alterações em arquivos protegidos).
- `security-auditor` (contexto independente, diff `main..HEAD`): VEREDITO: PASS (`0` blockers/majors, `1` minor residual de TOCTOU local, OWASP LLM/ASI/MCP verificado, `SECRET SCAN PASSED`, `UNTRUSTED CONTENT SCAN PASSED`, `CODE RISK SCAN PASSED`, `CONTROLS INTACT`, `TAMPER CHECK PASSED`).

## Recall (Decisões Recentes)

- 2026-12-30 - `SKILL_MAX_BYTES = 5_000` B LF (`ADR-0009`) confirmado em `scripts/harness/check_structure.py`: `SKILL.md` enxuto com detalhamento em `references/*.md` e polaridade negativa obrigatória.
- 2026-12-30 - Adição de skill em `plugin/skills/` aciona `release-version-bump` MINOR (`0.7.3 -> 0.8.0`) e exigirá nó dedicado `- _Executor: humano_` para selar `harness/baseline.json` (`check_tamper.py --update`).

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas viverão em `design.md` e `docs/adr/`.
