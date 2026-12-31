# Plano de Implementação: `web-ui-rule-review` (`#22`)

## Visão Geral

Três fatias verticais em ordem: (1) paridade de globs regra x gate, (2) evolução do conteúdo da regra, (3) checklist inferencial de UI na `review`, seguidas do fechamento com `verify` completo. Cada fatia escreve os testes primeiro (Red), implementa (Green) e termina com `verify --fast` verde e commit `chore(...)` na branch de feature. Nenhum arquivo novo sob `plugin/skills/` ou `harness/packs/` (decisão D1).

## Tarefas

- [ ] 1. Paridade de globs entre `ui_ux_design.md` e o gate `web-ui-sanity`
  - Testes primeiro: adicionar `test_web_ui_rule_globs_match_sanity_gate_requires_glob` em `tests/harness/test_rule_content.py` (listas comparadas na ordem exata, sem `sorted`, 8 padrões sem duplicatas); atualizar a string exata em `tests/harness/test_pack_web_ui.py::test_web_ui_pack_registers_sanity_gate` e incluir `src/routes/Page.svelte` e `src/pages/index.astro` (devem rodar) e `scripts/tool.py` (deve pular) no parametrizado `test_web_ui_sanity_skip_reason_follows_requires_glob`; atualizar as 2 asserções exatas de `globs` em `tests/harness/test_profiles.py`. Ver falhar.
  - Implementar: frontmatter `globs` da regra e `requires_glob` em `harness/packs/web-ui/pack.toml` com `**/*.html, **/*.css, **/*.tsx, **/*.jsx, **/*.vue, **/*.svelte, **/*.astro, **/*tokens*.json`.
  - Verificação: `uv run pytest tests/harness/test_pack_web_ui.py tests/harness/test_profiles.py tests/harness/test_rule_content.py -q && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 1.1, 1.2_

- [ ] 2. Evoluir o conteúdo de `harness/packs/web-ui/rules/ui_ux_design.md`
  - Testes primeiro: adicionar `test_web_ui_rule_covers_closed_primitives_theming_collapse_and_asi09` em `tests/harness/test_rule_content.py` exigindo `< 10.000 B`, ausência de `__Host-` e dos termos proibidos, e os termos dos critérios 2.2 a 2.5 (`Reuse Before Create`, `Button`, `Tabs`, `Dialog`, `Input`, `Badge`, `src/ui/`, `line-height: 1`, `1.4.12`, `1.5`, `role="tablist"`, `role="tab"`, `@theme inline`, `.dark`, `color-scheme`, `<select>`, `100vw`, `768px`, `1199px`, `360px`, `1280x800`, `768x1024`, `390x844`, `ASI09`, `<details>`, `ETag`, `SHA-256`, `Undo`). Ver falhar.
  - Implementar as 4 seções do design (Primitivos Fechados; Tailwind v4, Theming e Modo Claro Mobile; Colapso Multi-Painel e Smoke em 3 Viewports; Higiene Operacional `ASI09`) preservando todos os termos já exigidos pelos testes existentes.
  - Verificação: `uv run pytest tests/harness/test_rule_content.py tests/harness/test_profiles.py -q && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 2.1, 2.2, 2.3, 2.4, 2.5_
  - _Depende de: 1_

- [ ] 3. Adicionar o checklist inferencial de UI em `plugin/skills/review/SKILL.md`
  - Testes primeiro: adicionar `test_review_skill_has_inferential_ui_checklist` em `tests/harness/test_rule_content.py` exigindo `<= 5.000 B` LF, nenhum arquivo além de `SKILL.md` e `references/checklist-auditoria-owasp.md` sob `plugin/skills/review/`, e os termos `PASS / REVISE`, `Contrato Espacial`, `2 passes`, `<= 3`, `<= 1`, `primary`, `exclusividade de representação`, `ui/`, `ETag` e `destrutiv`. Ver falhar.
  - Implementar o bloco `## Revisão Inferencial de UI (PASS / REVISE)` conforme o design.
  - Verificação: `uv run pytest tests/harness/test_rule_content.py tests/harness/test_check_python_hygiene.py -q && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 3.1, 3.2_
  - _Depende de: 2_

- [ ] 4. Fechamento: gate completo e diff
  - Rodar `uv run python scripts/harness/verify.py` (inclui `release-version-bump`), reler `git diff --stat origin/main...HEAD` confirmando ausência de `scripts/harness/`, baseline, `harness/core.toml`, `.agents/hooks.json`, `check_web_ui.py` e `CHANGELOG.md`; marcar tarefas e atualizar `progress.md`.
  - Verificação: `uv run python scripts/harness/verify.py` imprime `ALL GATES PASSED`
  - _Requisitos: 4.1, 4.2_
  - _Depende de: 3_
