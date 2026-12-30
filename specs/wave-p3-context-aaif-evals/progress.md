# Progresso: wave-p3-context-aaif-evals

- **Feature:** `wave-p3-context-aaif-evals` em `specs/wave-p3-context-aaif-evals/`
- **Fase atual:** Implement
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** same-repo
- **Wave:** P3
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Gates 1–3; Fatias 1, 2, 3, 4, 5, 6 e 7 (`1.1`..`7.1` — suíte determinística offline `tests/skill_evals/` cobrindo `52/52` skills, `104` casos pos/neg, `5` casos `OBED-01`..`OBED-05`, `169` testes verdes, `export_promptfoo_config()`)
- **Em andamento:** nenhuma (pronto para Fatia 8)
- **Bloqueios e anti-loop:** `check_controls.py` sinaliza `scripts/harness/check_structure.py` e `scripts/harness/validate_spec.py` modificados até a selagem humana única em `8.2` (`check_tamper.py --update`) — esperado pelo plano
- **Próximo passo:** Executar Fatia 8 (`8.1` ADR-0009 + docs + bump `0.7.0`, depois `8.2` humano e `8.3` checkpoint final)

## Gates

- [x] Gate 1 (Specify): sensor=`PASS` | human=`APPROVED` (coordenador) — validador imprime `SPEC VALID` + aprovação explícita do coordenador
- [x] Gate 2 (Design): sensor=`PASS` | human=`APPROVED` (coordenador) — validador imprime `SPEC VALID` com `## Segurança` presente + aprovação explícita do coordenador
- [x] Gate 3 (Tasks): sensor=`PASS` | human=`APPROVED` (coordenador) — validador imprime `SPEC VALID` (dependências só para trás, sem ciclos) + aprovação explícita do coordenador
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` completo verde + `git diff --stat` relido + `VEREDITO: PASS` de `code-reviewer` e `security-auditor`

## Recall (Decisões Recentes)

- 2026-12-30 - Idioma PT-BR obrigatório em 52/52 skills, regras e 5 subagentes - decisão fechada (rejeição de tradução EN de `CTX-05`).
- 2026-12-30 - Medição empírica inicial (LF): Base `Quente + Morna` = `35.591 B` (`templates/AGENTS.md` `7.051 B` + 4 core rules `24.638 B` + 4 project templates `3.902 B`); Perfis base frontmatters = `2.122 B` / `2.620 B` / `3.098 B`; `22/52` skills `> 5.000 B`; `44/52` sem polaridade negativa no `description`; `51/52` sem cláusula no corpo; `0/52` com `compatibility:`; `databricks.md` já sem `**/*.py`.
- 2026-12-30 - `pytest`, `test-determinism` e `test-integrity` já varrem `tests/` inteiro; `validate_spec.py` permanece standalone `stdlib-only` materializado por `src/kuara/_build_backend.py`.

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas vivem em `design.md` e `docs/adr/0009-wave-p3-context-aaif-evals.md`.
