# Design: Evolução da regra `ui_ux_design.md`, paridade de globs e checklist inferencial de UI em `review` (`#22`)

**Feature:** `web-ui-rule-review`
**Issue:** `dominato-labs/kuara#22`
**ADR de referência:** `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md` (CTX-01 v2)

## Arquitetura e Superfície de Mudança

A entrega atua apenas em camadas declarativas de conhecimento (Markdown e TOML) e na suíte de testes. Nenhum arquivo é criado sob `plugin/skills/` ou `harness/packs/`; apenas arquivos existentes são editados. Runtime (`scripts/harness/`), baseline de integridade, `harness/core.toml`, hooks e `check_web_ui.py` ficam intocados.

```mermaid
flowchart LR
  A["ui_ux_design.md (frontmatter globs + 4 seções)"] --> T["tests/harness/test_rule_content.py"]
  B["web-ui/pack.toml (requires_glob)"] --> P["tests/harness/test_pack_web_ui.py"]
  A --> R["tests/harness/test_profiles.py (globs)"]
  A --> X["teste de paridade regra x gate"]
  B --> X
  C["review/SKILL.md (bloco UI PASS/REVISE)"] --> T
  T --> V["verify.py (ALL GATES PASSED)"]
  P --> V
  R --> V
  X --> V
```

## Componentes e Contratos

### 1. Paridade de globs (Requisito 1)

- Contrato único (8 padrões, mesma ordem, separador `, `): `**/*.html, **/*.css, **/*.tsx, **/*.jsx, **/*.vue, **/*.svelte, **/*.astro, **/*tokens*.json`.
- `ui_ux_design.md`: frontmatter `globs` passa a essa string.
- `pack.toml`: `requires_glob` do gate `web-ui-sanity` passa a essa string. O motor `verify.skip_reason` já aceita CSV (coberto por `test_run_gates_csv_requires_glob_skips_and_triggers`), então não há mudança de runtime.
- O sensor `check_web_ui.py` já inclui `.svelte` e `.astro` em `UI_EXTENSIONS`/`MARKUP_EXTENSIONS` (`harness/packs/web-ui/scripts/check_web_ui.py:52-53`); hoje o gate é pulado em repositórios só com esses formatos, embora o sensor saiba analisá-los. A ampliação fecha essa lacuna sem tocar o sensor.
- Novo teste de paridade compara as duas strings normalizadas (split por vírgula + `strip`) como listas **na ordem exata** (sem `sorted`), coerente com o critério 1.1, e exige 8 padrões sem duplicatas.

### 2. Conteúdo da regra (Requisito 2)

Orçamento: arquivo atual `5.030 B`; alvo final `<= 9.000 B` (margem para o teto de `10.000 B` e muito abaixo de `24.000 B`). Edições:

- **Nova seção `## Primitivos Fechados (Reuse Before Create)`:** reutilizar `Button`, `Tabs`, `Dialog`, `Input` e `Badge`/`Tag` de `src/ui/` (quando existente), alturas niveladas e `line-height: 1` **apenas em controles compactos de linha única** (`Button`, `Tabs`, `Badge`/`Tag`), nunca em texto corrido ou labels multilinha, que suportam `line-height >= 1.5` sem clipping (WCAG 2.2 SC 1.4.12); proibir `<button>`, `<dialog>` ou `role="tablist"` paralelos nas features; proibir botões de ação sem `role="tab"` dentro de `role="tablist"`.
- **Seção `## Estilização (Tailwind v4) e Smoke Visual` reescrita como `## Tailwind v4, Theming e Modo Claro Mobile`:** mantém `@layer components`; adiciona `@theme inline` com tokens semânticos dinâmicos em `:root`/`.dark`, `color-scheme` sincronizado em `<html>`, cores explícitas em `<select>` nativo e superfícies claras reais em listas/sidebars `100vw` abaixo de `768px` no tema claro.
- **Nova seção `## Colapso Multi-Painel e Smoke em 3 Viewports`:** layouts `3+` colunas declaram colapso intermediário em `<= 1199px`, palco central `>= 360px`; smoke obrigatório em `1280x800`, `768x1024` e `390x844`, preservando os termos `clipping`, `overflow` e `Scroll Anchoring`.
- **Nova seção `## Higiene Operacional (ASI09)`:** proibir truncamento por reticências (`text-overflow: ellipsis`) em rascunhos de IA sujeitos à aprovação humana; recolher `ETag`, digests `SHA-256` e nomes de variáveis de ambiente em `<details>`; confirmação ou Undo em mutações destrutivas.
- Ponte para a skill `ux-ia-workspaces` citada pelo nome (sem caminho relativo), como já ocorre com `frontend-visual-craft`.

### 3. Checklist inferencial de UI em `review` (Requisito 3)

- `SKILL.md` atual: `3.414 B` LF. Novo bloco `## Revisão Inferencial de UI (PASS / REVISE)` com ~`1.000 B`, alvo final `<= 4.600 B` LF, aplicado somente quando o diff tocar arquivos cobertos pelo contrato de globs do Requisito 1. Itens: Contrato Espacial em 2 passes (mapa de zonas antes do código), `<= 3` painéis simultâneos, `<= 1` CTA `primary` por superfície, exclusividade de representação (uma visão por vez via `Tabs`), reuso de `ui/` sem primitivos paralelos, ausência de `ETag`/hashes/env vars na camada primária, confirmação ou Undo em ações destrutivas. `REVISE` vira achado `major` no veredito final.
- Nenhum arquivo novo em `references/` (evita `needs_minor` no gate `release-version-bump`).

### 4. Testes (atualizações estritamente necessárias)

- `tests/harness/test_pack_web_ui.py`: atualizar a string exata de `requires_glob` e adicionar `*.svelte`, `*.astro` ao parametrizado de `skip_reason`.
- `tests/harness/test_profiles.py`: atualizar as 2 asserções exatas de `globs` (linhas de `test_web_ui_rule_states_wcag_contrast_ratios` e `test_web_ui_rule_preserves_all_floors_and_adds_visual_craft_bridge`).
- `tests/harness/test_rule_content.py`: novos testes `test_web_ui_rule_globs_match_sanity_gate_requires_glob`, `test_web_ui_rule_covers_closed_primitives_theming_collapse_and_asi09` e `test_review_skill_has_inferential_ui_checklist`.

## Decisões

| ID | Data | Decisão | Motivo | Alternativa descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2026-12-31 | Apenas editar arquivos existentes e usar commits `chore(...)`/`test(...)`/`docs(...)`, sem bump de versão | `check_changelog.py --require-bump` só exige MINOR para arquivos **adicionados** em `plugin/skills/`/`harness/packs/` ou commits `feat`; bump exigiria editar `scripts/harness/doctor.py` e ressselar a baseline (ação humana) e colidiria com a onda paralela `#35` em `doctor.py`. Precedente: `#21` (PR `#29`) | Bump `0.11.0 -> 0.12.0` com selagem da baseline |
| D2 | 2026-12-31 | Checklist de UI no próprio `SKILL.md` da `review` | Cabe com folga em `<= 5.000 B` LF e evita arquivo novo em `references/` (D1) | Novo `references/checklist-ui-inferencial.md` |
| D3 | 2026-12-31 | Paridade verificada por teste comparando as listas na ordem exata | Teste determinístico barato que impede nova divergência futura | Derivar um valor do outro em runtime (mudaria `config.py`) |
| D4 | 2026-12-31 | Atualizar asserções exatas antigas de globs em vez de removê-las | Mantém a força dos testes (nenhuma asserção afrouxada), só troca o valor esperado | Apagar as asserções exatas |

## Tratamento de Erros

- Divergência de globs: o teste de paridade falha exibindo padrões ausentes em cada lado.
- Estouro de bytes: testes existentes (`< 24.000 B`, `MAX_RULE_BYTES`) e o novo teste (`< 10.000 B` na regra, `<= 5.000 B` LF no `SKILL.md`) falham com o tamanho medido.

## Segurança

| Ameaça | Controle | Gate / Teste que Verifica |
| :--- | :--- | :--- |
| **LLM01 (conteúdo hostil em Markdown sempre-ativo)** | Regra e skill são diretrizes declarativas sem caracteres invisíveis, bidi, comentários ocultos ou instruções ao agente fora do propósito | Gate `untrusted` (`check_untrusted.py`) + revisão independente |
| **LLM02 / EchoLeak** | Nenhuma URL remota, imagem Markdown, credencial ou PII nos documentos; regra orienta recolher `ETag`, `SHA-256` e nomes de env vars em `<details>` e nunca valores | Gates `secrets` e `untrusted` + guarda `exfil_url` |
| **ASI09 (exploração da confiança humano-agente em UI)** | Regra proíbe truncamento por reticências em rascunhos de IA sob aprovação humana e exige confirmação ou Undo em mutações destrutivas; `review` audita esses itens com `PASS / REVISE` | `test_web_ui_rule_covers_closed_primitives_theming_collapse_and_asi09` e `test_review_skill_has_inferential_ui_checklist` |
| **ASI03 (integridade do próprio harness)** | Zero edição em `scripts/harness/`, baseline, `harness/core.toml`, `.agents/hooks.json` e `check_web_ui.py`; asserções antigas atualizadas sem afrouxar (D4) | Gates `controls`, `tamper`, `test-integrity` + `security-auditor` |
| **Regressão de cobertura do gate (`requires_glob`)** | Ampliação do conjunto de padrões (só adiciona `svelte`/`astro`); nenhum padrão removido | `test_web_ui_sanity_skip_reason_follows_requires_glob` + teste de paridade |
| **Cobertura parcial de `.svelte`/`.astro`** | O sensor faz análise estática de markup/CSS/a11y (sem parser específico de framework); a lacuna semântica é complementada pela revisão inferencial `PASS / REVISE` da `review` | `test_review_skill_has_inferential_ui_checklist` + revisão independente |
| **LLM10 (orçamento de contexto)** | Regra sempre-ativa `< 10.000 B`, `SKILL.md` `<= 5.000 B` LF, alinhado ao CTX-01 v2 | Testes de tamanho em `test_rule_content.py`/`test_profiles.py` + gate `structure` |

**Ameaças consideradas e não aplicáveis:**

- **LLM05:** nenhum código de runtime novo nem saída de modelo interpolada em comando.
- **LLM08:** sem índices vetoriais ou RAG.
- **MCP03 / MCP09 / MCP10:** nenhum servidor MCP adicionado ou reconfigurado.

## Estratégia de Testes

| Critério | Teste / Sensor |
| :--- | :--- |
| 1.1 | `test_web_ui_rule_globs_match_sanity_gate_requires_glob` + `test_web_ui_pack_registers_sanity_gate` + asserções de `test_profiles.py` |
| 1.2 | `test_web_ui_sanity_skip_reason_follows_requires_glob` (casos `*.svelte`, `*.astro`, `*tokens*.json`, `README.md`, `*.py`) |
| 2.1 | `test_web_ui_rule_covers_closed_primitives_theming_collapse_and_asi09` (`< 10.000 B`) + testes existentes de hardening, visual craft e pisos |
| 2.2 (inclui escopo de `line-height: 1` e `SC 1.4.12`), 2.3, 2.4, 2.5 | `test_web_ui_rule_covers_closed_primitives_theming_collapse_and_asi09` |
| 3.1, 3.2 | `test_review_skill_has_inferential_ui_checklist` + `test_registry_mentions_defer_to_agents_md` + gate `structure` |
| 4.1, 4.2 | `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`) + `git diff --stat` revisado |
