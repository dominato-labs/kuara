# Requisitos: Evolução da regra `ui_ux_design.md`, paridade de globs e checklist inferencial de UI em `review` (`#22`)

**Feature:** `web-ui-rule-review`
**Issue:** `dominato-labs/kuara#22`
**Base:** `main @ 8c95381` (`v0.11.0`, `ADR-0011` e `CTX-01 v2` publicados)

## Contexto

A regra sempre-ativa de front-end (`harness/packs/web-ui/rules/ui_ux_design.md`) e o sensor inferencial (`plugin/skills/review/`) ainda não refletem os invariantes anti-AI-slop consolidados na `#20` (skill `ux-ia-workspaces`): primitivos fechados, colapso multi-painel, modo claro mobile real, revisão humana sem truncamento (`ASI09`) e Contrato Espacial em 2 passes. Além disso, o frontmatter `globs` da regra (`html, css, tsx, jsx, vue`) diverge do `requires_glob` do gate `web-ui-sanity` (`html, css, tsx, jsx, vue, *tokens*.json`) e nenhum dos dois cobre `svelte` e `astro`.

## Requisitos

### Requisito 1: Paridade exata de globs entre regra e gate

**História:** Como mantenedor de um projeto com o pack `web-ui`, quero que a regra de UI e o gate `web-ui-sanity` disparem exatamente no mesmo conjunto de arquivos, para que nenhum arquivo de interface fique coberto por um e ignorado pelo outro.

#### Critérios de Aceite

1. O sistema DEVE declarar no frontmatter `globs` de `harness/packs/web-ui/rules/ui_ux_design.md` e no `requires_glob` do gate `web-ui-sanity` em `harness/packs/web-ui/pack.toml` exatamente a mesma string `**/*.html, **/*.css, **/*.tsx, **/*.jsx, **/*.vue, **/*.svelte, **/*.astro, **/*tokens*.json` (8 padrões, mesma ordem).
2. QUANDO um repositório contiver apenas um arquivo `*.svelte`, `*.astro` ou `*tokens*.json`, o sistema DEVE executar o gate `web-ui-sanity` (`verify.skip_reason` retorna `None`); QUANDO contiver apenas `README.md` ou `*.py`, o sistema DEVE pular o gate.

### Requisito 2: Evolução do conteúdo da regra `ui_ux_design.md`

**História:** Como agente que edita interfaces web, quero que a regra sempre-ativa traga os invariantes de primitivos fechados, theming Tailwind v4, colapso multi-painel e higiene operacional, para não gerar UI duplicada, quebrada em tablets/mobile ou que esconda conteúdo de revisão humana.

#### Critérios de Aceite

1. O sistema DEVE manter `harness/packs/web-ui/rules/ui_ux_design.md` com tamanho `< 10.000` bytes (teto absoluto `< 24.000` bytes), sem a string `__Host-` e sem os termos proibidos `antigravity`, `.gemini`, `send_message` e `flash_lite`, preservando todos os termos já exigidos por `test_web_ui_rule_and_playwright_skill_cover_hardening_checklists`, `test_frontend_visual_craft_skill_structure_and_pillars` e `test_web_ui_rule_preserves_all_floors_and_adds_visual_craft_bridge`.
2. O sistema DEVE conter na regra a seção de **Primitivos Fechados** (*Reuse Before Create*) citando `Button`, `Tabs`, `Dialog`, `Input`, `Badge`, `src/ui/`, `line-height: 1` restrito a controles compactos de linha única com a ressalva `SC 1.4.12` (`line-height >= 1.5` em texto corrido), a proibição de `<button>`, `<dialog>` e `role="tablist"` paralelos nas features e a proibição de botões de ação sem `role="tab"` dentro de `role="tablist"`.
3. O sistema DEVE conter na regra as diretivas de theming `@theme inline`, `:root`/`.dark`, `color-scheme` sincronizado em `<html>`, cores explícitas em `<select>` nativo e superfícies claras reais em listas/sidebars `100vw` abaixo de `768px` no tema claro.
4. O sistema DEVE conter na regra o colapso intermediário de layouts com `3+` colunas em `<= 1199px` mantendo palco central `>= 360px` e o smoke visual obrigatório nos 3 viewports `1280x800`, `768x1024` e `390x844`.
5. O sistema DEVE conter na regra a higiene operacional `ASI09`: proibição de truncamento por reticências em rascunhos de IA sujeitos à aprovação humana, `ETag`, digests `SHA-256` e nomes de variáveis de ambiente recolhidos em `<details>`, e confirmação ou Undo em mutações destrutivas.

### Requisito 3: Checklist inferencial de UI na skill `review`

**História:** Como revisor independente, quero um bloco conciso de revisão inferencial de UI com veredito `PASS / REVISE`, para auditar mudanças de interface com os mesmos invariantes da regra sem depender só de sensores determinísticos.

#### Critérios de Aceite

1. O sistema DEVE conter em `plugin/skills/review/SKILL.md` um bloco de revisão inferencial de UI com veredito `PASS / REVISE` que audita: Contrato Espacial em 2 passes, `<= 3` painéis, `<= 1` CTA `primary`, exclusividade de representação, reuso de `ui/`, ausência de `ETag`/hashes na camada primária e confirmação em ações destrutivas.
2. O sistema DEVE manter `plugin/skills/review/SKILL.md` com `<= 5.000` bytes LF e sem criar arquivos novos sob `plugin/skills/review/`.

### Requisito 4: Integridade dos gates

**História:** Como dono do repositório, quero que a entrega passe no gate completo sem tocar runtime, baseline ou versão, para não colidir com outras ondas.

#### Critérios de Aceite

1. QUANDO a entrega estiver concluída, o sistema DEVE fazer `uv run python scripts/harness/verify.py` sair com código `0` e imprimir `ALL GATES PASSED`, incluindo `release-version-bump`.
2. SE alguma tarefa exigir alteração em `scripts/harness/`, `harness/baseline.json`, `harness/core.toml`, `.agents/hooks.json` ou `check_web_ui.py`, ENTÃO o sistema DEVE interromper a entrega e reportar ao dono antes de qualquer edição nesses arquivos.

## Fora de Escopo

- Editar `harness/packs/web-ui/scripts/check_web_ui.py` (`#21`), criar skills (`#20`) ou atualizar `tests/skill_evals/cases.json` / bump `0.8.0 -> 0.9.0` do pack (`KUA-UI-05`).
- Bump de versão do produto, `CHANGELOG.md`, `scripts/harness/doctor.py` e `harness/baseline.json`.
- Arquivos de `.github/workflows/` e `harness/packs/github/` (onda paralela `#35`).
