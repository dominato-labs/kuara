# Plano de Tarefas: `web-ui-skills` (`dominato-labs/kuara#20`)

- [x] 1. Evoluir `plugin/skills/frontend-visual-craft/` e cobrir com testes determinísticos
  - Escrever/expandir testes em `tests/harness/test_rule_content.py` (Red -> Green) verificando frontmatter `<= 360` bytes LF (`~330 B`), regra *Reuse Before Create*, presença e conteúdo de `references/primitivos-estado-e-css.md` (variantes `size`/`variant`, nivelamento óptico `height` + `line-height: 1`, `signals`/`computed` + `reset()` multi-tenant vs `useState`, `AbortController`, CSS paralelo), ausência de `../` e preservação integral dos 6 pilares.
  - Enxugar o frontmatter de `plugin/skills/frontend-visual-craft/SKILL.md`, adicionar *Reuse Before Create* + link `./references/primitivos-estado-e-css.md` e criar `plugin/skills/frontend-visual-craft/references/primitivos-estado-e-css.md`.
  - Verificação: `uv run pytest tests/harness/test_rule_content.py -k frontend_visual_craft && uv run pytest tests/skill_evals/test_skill_triggers.py -k frontend-visual-craft && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 2.1, 2.2, 2.3_

- [x] 2. Evoluir `dtcg-design-tokens`, `dataviz-accessibility-darkmode` e `playwright-edge-synthetic` com testes determinísticos
  - Adicionar testes determinísticos em `tests/harness/test_rule_content.py` (Red -> Green) cobrindo: DTCG `2025.10` (`colorSpace`/`components`), proibição de nó misto, gamut sRGB/WCAG, Tailwind v4 (`@theme inline`, `@custom-variant dark`, `@source`), white-label seguro `var(--brand-override, oklch(...))` + CSP `style-src-attr 'none'` e blindagem HITL; `color-scheme: dark`, `<meta name="theme-color">`, `<select>` nativo no dark mode e modo claro mobile `100vw`; frontmatter de `playwright-edge-synthetic` `<= 360` bytes LF (`~340 B`) e 3 viewports (`1280x800`, `768x1024`, `390x844`), `scrollWidth <= innerWidth`, `>= 360px`, `24x24px` (WCAG 2.2 SC 2.5.8), foco não obstruído (SC 2.4.11), `bypassCSP: false` e `prefers-reduced-motion: reduce` sem `opacity: 0`.
  - Atualizar `plugin/skills/dtcg-design-tokens/SKILL.md`, `plugin/skills/dataviz-accessibility-darkmode/SKILL.md` e `plugin/skills/playwright-edge-synthetic/SKILL.md` mantendo todos `<= 5.000` bytes LF e preservando polaridade negativa e sinais de trigger.
  - Verificação: `uv run pytest tests/harness/test_rule_content.py -k "dtcg or dataviz or playwright" && uv run pytest tests/skill_evals/test_skill_triggers.py && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 3.1, 3.2, 3.3_
  - _Depende de: 1_

- [x] 3. Criar `plugin/skills/ux-ia-workspaces/`, registrar no catálogo/pack `web-ui`, regenerar `contracts/catalog.pt-BR.*` e sincronizar testes/evals/docs
  - Adicionar `test_ux_ia_workspaces_skill_structure_and_references` em `tests/harness/test_rule_content.py` (Red -> Green) verificando `<= 5.000 B` LF, frontmatter `<= 300 B` LF com polaridade negativa em PT-BR, `## Quando NÃO usar`, `0` scripts `.py`, e os conteúdos obrigatórios de `references/contrato-espacial-e-workspaces-densos.md` e `references/colapso-responsivo-e-formularios.md` (incluindo `ASI09`, `Inserir`, `StickySaveBar`, WCAG 3.3.8, `<details>`).
  - Criar `plugin/skills/ux-ia-workspaces/SKILL.md`, `plugin/skills/ux-ia-workspaces/references/contrato-espacial-e-workspaces-densos.md` e `plugin/skills/ux-ia-workspaces/references/colapso-responsivo-e-formularios.md`.
  - Registrar `ux-ia-workspaces` (`constellation`, `min_profile = 2`, `group = "web-ui"`) em `harness/catalog.toml`, incluir em `harness/packs/web-ui/pack.toml` (`4` skills), adicionar entrada editorial em `tools/public_catalog_editorial.pt-BR.toml` (`track_id = "web-apis"`) e regenerar `contracts/catalog.pt-BR.json` + `contracts/catalog.pt-BR.sha256` via `uv run python tools/public_catalog.py --write`.
  - Adicionar caso de trigger em `tests/skill_evals/cases.json` e sincronizar exclusivamente as referências e contagens `53 -> 54` (`25 -> 26` constellation, `3 -> 4` web-ui) exigidas por `verify.py` (`plugin/plugin.json`, `docs/CATALOG.md`, `README.md`, `CONTRIBUTING.md`, `plugin/skills/harness-setup/references/perfis-e-camadas.md` e testes de contagem/catálogo/polaridade/evals), sem alterar versão `0.10.0` nem `CHANGELOG.md`.
  - Verificação: `uv run python scripts/harness/verify.py`
  - _Requisitos: 1.1, 1.2, 1.3, 4.1, 4.2, 4.3, 4.4_
  - _Depende de: 2_
