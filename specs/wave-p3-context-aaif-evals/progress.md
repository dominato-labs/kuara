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
- **Concluído:** Gates 1, 2 e 3 aprovados pelo coordenador; Fatia 1 (`1.1` e `1.2`) concluída (`plugin/rules/*.md` `24.638 B -> 17.436 B` LF em PT-BR, `_skill_bundle_text` atualizado e `245 passed` em `test_rule_content.py`); Fatia 2 (`2.1` Lote A — `11` maiores skills `<= 4.800 B` LF em PT-BR, polaridade negativa, `compatibility:` nas `8` elegíveis, `375 passed` e `verify.py --fast` verde); Fatia 3 (`3.1` Lote B — `11` skills restantes `<= 4.800 B` LF em PT-BR, `0/52` skills `> 5.000 B` LF, polaridade negativa, `compatibility:` nas `4` elegíveis, leitura de bundle ajustada em `test_mcp_catalog.py`/`test_init.py` para `harness-setup`, `test_rule_content.py` e `verify.py --fast` verdes); Fatia 4 (`4.1` e `4.2` Lote C — `tests/harness/test_skill_polarity.py` criado com Red confirmado e Green `52/52` skills em PT-BR com polaridade negativa, `<= 5.000 B` LF, `compatibility:` nas `21` elegíveis, frontmatter Perfil 2 + 7 packs `5.877 B <= 6.500 B`, `334 passed` e `verify.py --fast` verde)
- **Em andamento:** nenhum
- **Bloqueios e anti-loop:** nenhum
- **Próximo passo:** Avançar para Fatia 5 (`5.1` e `5.2` — Gate de orçamento agregado `CTX-01`, polaridade `CTX-02` e conformidade AAIF/`skills-ref` `CTX-03` em `scripts/harness/check_structure.py`)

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
