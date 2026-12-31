# Requisitos: Nova Skill `ux-ia-workspaces` e Evolução das Skills de Web UI (`#20`)

**Feature:** `web-ui-skills`
**Issue:** `dominato-labs/kuara#20`
**Base:** `main @ f3119e4` (`v0.10.0`, `ADR-0011` e `CTX-01 v2` publicados)

## Contexto

A Onda P4 (`ADR-0011`) identificou lacunas recorrentes em aplicações web B2B e agentic: empilhamento de 6 ou mais painéis simultâneos (`UX Slop`), esmagamento do palco central em breakpoints intermediários (`768px–1199px`), vazamento de superfícies escuras de sidebar desktop em listas mobile `100vw` no modo claro, truncamento de rascunhos de IA com `text-overflow: ellipsis` antes da revisão humana (`ASI09`), exposição de internals técnicos (`ETag`, `SHA-256`, env vars) na camada primária e criação descontrolada de primitivos crus fora do design system.

Esta especificação cria a `54ª` skill do Kûara (`ux-ia-workspaces`, `constellation`, `group = "web-ui"`) e evolui as `4` skills correlatas (`frontend-visual-craft`, `dtcg-design-tokens`, `dataviz-accessibility-darkmode` e `playwright-edge-synthetic`) com polaridade negativa dupla, conformidade AAIF/CTX-02 e calibração para o contrato público `catalog.v1` e para a onda paralela com `#21`.

## Requisitos

### Requisito 1: Criação da skill `ux-ia-workspaces` com referências estruturadas

**História:** Como desenvolvedor frontend ou agente operando sobre workspaces densos, quero uma skill dedicada de arquitetura de informação, orçamento espacial, colapso responsivo e revisão humana, para impedir empilhamento de painéis, quebra em tablets/mobile e falhas de ergonomia B2B/agentic.

#### Critérios de Aceite

1. O sistema DEVE conter `plugin/skills/ux-ia-workspaces/SKILL.md` redigido em PT-BR com tamanho `<= 5.000` bytes LF (alvo `~3.200 B`), frontmatter YAML AAIF válido (`<= 300` bytes LF) contendo `name: ux-ia-workspaces`, `license: MIT` e `description` com cláusula negativa em PT-BR, seção `## Quando NÃO usar` no corpo e `0` arquivos `.py` em `plugin/skills/ux-ia-workspaces/`.
2. O sistema DEVE conter `plugin/skills/ux-ia-workspaces/references/contrato-espacial-e-workspaces-densos.md` documentando o Contrato Espacial em 2 Passes (mapa de zonas em 4 linhas antes do código), teto de `<= 3` painéis simultâneos em `1280px`, proibição de drawers/assistentes inline empurrando o palco principal, exclusividade de representação (`Canvas | Tabela | Código` via `Tabs`), máximo de `1` CTA `primary` por superfície, `<= 4` ações visíveis por barra e agrupamento de filtros irmãos em controle segmentado único em trilho.
3. O sistema DEVE conter `plugin/skills/ux-ia-workspaces/references/colapso-responsivo-e-formularios.md` documentando as 4 faixas responsivas (`1440px+`, `1024–1199px`, `768–1023px`, `< 768px`), conversão de inspetores em overlay abaixo de `1200px`, modo claro genuíno em listas `100vw` no mobile, cabeçalhos densos em 2 faixas, preservação de ações críticas de conta/logout, handoff explícito para módulos exclusivos de desktop (proibindo `display: none !important` gerando tela branca), revisão humana `ASI09` sem reticências em rascunhos de IA antes de `Inserir`, `StickySaveBar`, ordem *list-first*, proibição de bloquear `paste` (WCAG 3.3.8), segredos mascarados com confirmação/Undo em ações destrutivas e isolamento de internals (`ETag`, `SHA-256`, env vars, flags sintéticas) em `<details>`.

### Requisito 2: Evolução de `frontend-visual-craft` e referência de primitivos, estado e CSS

**História:** Como engenheiro de interface, quero que `frontend-visual-craft` tenha frontmatter enxuto e diretrizes explícitas de reutilização de primitivos, nivelamento óptico, estado reativo e orçamento de CSS, para evitar duplicação de componentes crus e degradação de contexto.

#### Critérios de Aceite

1. O sistema DEVE enxugar o frontmatter YAML de `plugin/skills/frontend-visual-craft/SKILL.md` para `<= 360` bytes LF (alvo `~330 B`), preservando `name: frontend-visual-craft`, `license: MIT`, `compatibility`, cláusula negativa em PT-BR e `100%` de precisão e revocação em `tests/skill_evals/`.
2. O sistema DEVE adicionar a regra *Reuse Before Create* e o link relativo `./references/primitivos-estado-e-css.md` em `plugin/skills/frontend-visual-craft/SKILL.md`, mantendo o arquivo `<= 5.000` bytes LF, `0` scripts `.py`, zero ocorrências de `../` ou termos proibidos (`"antigravity"`, `".gemini"`, `"send_message"`, `"flash_lite"`), e preservando todos os termos dos 6 pilares verificados em `test_frontend_visual_craft_skill_structure_and_pillars`.
3. O sistema DEVE criar `plugin/skills/frontend-visual-craft/references/primitivos-estado-e-css.md` cobrindo variantes explícitas (`size`/`variant`), nivelamento óptico (`height` + `line-height: 1` + mesmo fluxo tipográfico em contadores inline), disciplina de estado reativo (`signals`/`computed` com `reset()` multi-tenant vs. `useState`), `AbortController` e orçamento contra CSS paralelo.

### Requisito 3: Evolução de `dtcg-design-tokens`, `dataviz-accessibility-darkmode` e `playwright-edge-synthetic`

**História:** Como mantenedor de sistemas de design e QA visual, quero atualizar as skills de tokens DTCG, dark mode e Playwright para DTCG `2025.10`, Tailwind v4, paridade mobile de modo claro e smoke visual em 3 viewports, para prevenir regressões de tema, contraste e layout em tablets e mobile.

#### Critérios de Aceite

1. O sistema DEVE atualizar `plugin/skills/dtcg-design-tokens/SKILL.md` (`<= 5.000` bytes LF) para o formato W3C DTCG `2025.10` (`{ colorSpace: "oklch", components: [L, C, H] }`), proibição de nó misto `$value` + filhos, pipeline Tailwind v4 (`:root`/`.dark` + `@theme inline` + `@custom-variant dark` + `@source` explícito) e contrato white-label seguro `var(--brand-override, oklch(...))` blindando tokens semânticos de segurança e HITL.
2. O sistema DEVE atualizar `plugin/skills/dataviz-accessibility-darkmode/SKILL.md` (`<= 5.000` bytes LF) para exigir `color-scheme: dark` em `<html>`, `<meta name="theme-color">`, cores explícitas em `<select>` nativo no dark mode e paridade de modo claro genuíno no mobile sem herdar superfícies escuras de sidebar desktop em `100vw`.
3. O sistema DEVE atualizar `plugin/skills/playwright-edge-synthetic/SKILL.md` (`<= 5.000` bytes LF) enxugando o frontmatter YAML para `<= 360` bytes LF (alvo `~340 B`) e expandindo o Smoke Visual para `3` viewports obrigatórios (`1280x800`, `768x1024`, `390x844`), validando `scrollWidth <= innerWidth`, largura mínima do palco central `>= 360px`, alvos `>= 24x24px` (WCAG 2.2 SC 2.5.8) e foco não obstruído (WCAG 2.2 SC 2.4.11), preservando todos os termos de hardening verificados por `test_web_ui_rule_and_playwright_skill_cover_hardening_checklists`.

### Requisito 4: Registro no catálogo, contrato público e sincronização verificada de gates

**História:** Como mantenedor do Kûara, quero que a `54ª` skill esteja integrada ao catálogo declarativo, ao pack `web-ui`, ao contrato público `catalog.v1`, às avaliações de triggers e aos testes de sincronização, para que `verify.py` feche integralmente verde sem antecipar bump de versão.

#### Critérios de Aceite

1. O sistema DEVE registrar `ux-ia-workspaces` em `harness/catalog.toml` com `regime = "constellation"`, `min_profile = 2`, `group = "web-ui"` e composição cruzada com as skills de `web-ui`, totalizando `54` skills (`26` `constellation`), e adicionar `ux-ia-workspaces` em `harness/packs/web-ui/pack.toml` (`4` skills no pack `web-ui`).
2. O sistema DEVE adicionar a entrada editorial de `ux-ia-workspaces` (`track_id = "web-apis"`) em `tools/public_catalog_editorial.pt-BR.toml` e regenerar `contracts/catalog.pt-BR.json` e `contracts/catalog.pt-BR.sha256` via `uv run python tools/public_catalog.py --write`.
3. O sistema DEVE atualizar os casos de trigger em `tests/skill_evals/cases.json` para `ux-ia-workspaces` mantendo `precision == 1.0` e `recall == 1.0` nas `54` skills, adicionar testes determinísticos cobrindo `ux-ia-workspaces` e as 4 skills evoluídas em `tests/harness/test_rule_content.py`, e sincronizar exclusivamente as referências e contagens `53 -> 54` (`25 -> 26` constellation, `3 -> 4` skills em `web-ui`) exigidas pelos gates (`plugin/plugin.json`, `docs/CATALOG.md`, `README.md`, `CONTRIBUTING.md`, `plugin/skills/harness-setup/references/perfis-e-camadas.md` e testes de catálogo/estrutura/polaridade/evals).
4. QUANDO `uv run python scripts/harness/verify.py` completo for executado após a última edição, o sistema DEVE retornar código `0` (`ALL GATES PASSED`), preservando a versão `0.10.0` e `CHANGELOG SANITY PASSED` (commits `chore(...)` / `docs(...)`, sem editar `CHANGELOG.md`).

## Fora de Escopo

- Editar `harness/packs/web-ui/scripts/check_web_ui.py` ou `tests/harness/test_pack_web_ui.py` (reservados à issue `#21` em onda paralela).
- Editar `harness/packs/web-ui/rules/ui_ux_design.md` ou `plugin/skills/review/` (reservados à issue `#22`).
- Aplicar bump SemVer `0.10.0 -> 0.11.0`, editar `CHANGELOG.md`, `pyproject.toml` ou `KIT_VERSION` (reservados à issue `#23`).
- Editar `scripts/harness/`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json` ou `MANAGER_MEMORY.md`.
- Utilizar termos barrados por `test_rule_content.py` (`"antigravity"`, `".gemini"`, `"send_message"`, `"flash_lite"`, `"../"` em `frontend-visual-craft`).
