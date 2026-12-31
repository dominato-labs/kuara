# Design: Nova Skill `ux-ia-workspaces` e Evolução das Skills de Web UI (`#20`)

**Feature:** `web-ui-skills`
**Issue:** `dominato-labs/kuara#20`
**ADR de referência:** `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md` (`D2`, `D3`, `D5`)

## Arquitetura e Superfície de Mudança

A entrega atua exclusivamente na camada de conhecimento de skills (`plugin/skills/`), nos manifestos declarativos de catálogo (`harness/catalog.toml`, `harness/packs/web-ui/pack.toml`), na camada editorial/contrato público (`tools/public_catalog_editorial.pt-BR.toml`, `contracts/catalog.pt-BR.json`, `contracts/catalog.pt-BR.sha256`), na documentação sincronizada exigida por testes (`plugin/plugin.json`, `docs/CATALOG.md`, `README.md`, `CONTRIBUTING.md`, `plugin/skills/harness-setup/references/perfis-e-camadas.md`) e na suíte determinística de testes e evals (`tests/`). Nenhum arquivo de runtime (`scripts/harness/`), baseline (`harness/baseline.json`) ou sensor de pack (`check_web_ui.py`) é tocado, preservando isolamento estrito com a issue `#21` em paralelo.

```mermaid
flowchart LR
  A["plugin/skills/ux-ia-workspaces/"] --> B["harness/catalog.toml (54 skills)"]
  A --> C["harness/packs/web-ui/pack.toml (4 skills)"]
  B --> D["tools/public_catalog_editorial.pt-BR.toml"]
  D --> E["contracts/catalog.pt-BR.json + .sha256"]
  F["4 skills web-ui/playwright evoluídas"] --> G["tests/harness/test_rule_content.py"]
  A --> G
  A --> H["tests/skill_evals/cases.json (54 skills)"]
  B --> I["Docs & manifestos sincronizados (README, CATALOG, plugin.json)"]
  E --> J["verify.py (ALL GATES PASSED)"]
  G --> J
  H --> J
  I --> J
```

## Componentes e Contratos

### 1. Nova skill `plugin/skills/ux-ia-workspaces/`
- **`SKILL.md` (`<= 5.000 B` LF, alvo `~3.200 B`):**
  - Frontmatter YAML AAIF (`<= 300 B` LF): `name: ux-ia-workspaces`, `license: MIT`, `description` em PT-BR com polaridade negativa explícita (ex.: *"Não use para APIs backend, definição de tokens DTCG ou gráficos isolados."*).
  - Corpo: resumo acionável do Contrato Espacial em 2 Passes (4 linhas), orçamento de painéis e ações, colapso responsivo em 4 faixas, revisão humana `ASI09` e links relativos `./references/contrato-espacial-e-workspaces-densos.md` e `./references/colapso-responsivo-e-formularios.md` (zero `../`, zero scripts `.py`), mais seção `## Quando NÃO usar`.
- **`references/contrato-espacial-e-workspaces-densos.md`:**
  - Contrato Espacial em 2 Passes (mapa de zonas em 4 linhas antes do código);
  - Teto de `<= 3` painéis simultâneos em `1280px`;
  - Proibição de drawers ou assistentes inline empurrando o palco principal;
  - Exclusividade de representação (`Canvas | Tabela | Código` via `Tabs`);
  - Orçamento de ações: máximo `1` CTA `primary` por superfície (IBM Carbon / `no-slop-ui`), `<= 4` ações visíveis por barra, filtros irmãos em controle segmentado único em trilho.
- **`references/colapso-responsivo-e-formularios.md`:**
  - Colapso multi-painel em 4 faixas: `1440px+`, `1024–1199px`, `768–1023px`, `< 768px`;
  - Inspetores convertidos em overlay abaixo de `1200px`;
  - Modo claro genuíno no mobile em listas `100vw` (sem herdar fundo escuro de sidebar desktop);
  - Cabeçalhos densos organizados em 2 faixas limpas;
  - Preservação de ações críticas de conta/logout;
  - Handoff explícito para módulos exclusivos de desktop (proibido `display: none !important` gerando tela branca);
  - Revisão humana `ASI09`: rascunhos gerados por IA exibidos integralmente sem `text-overflow: ellipsis` / reticências antes de `Inserir`;
  - Formulários e higiene operacional: `StickySaveBar` em configurações longas, ordem *list-first*, proibição de bloquear `paste` (WCAG 3.3.8), segredos mascarados com confirmação/Undo em ações destrutivas, e internals (`ETag`, `SHA-256`, env vars, flags sintéticas) restritos a `<details>`.

### 2. Evolução de `plugin/skills/frontend-visual-craft/`
- **`SKILL.md`:**
  - Frontmatter enxugado de `506 B` para `~330 B` LF (`<= 360 B`), mantendo `name`, `license: MIT`, `compatibility` curta e `description` com os sinais exigidos por `cases.json` (`composição visual`, `tipografia fluida`, `interfaces web`, `crítica visual` e negativa para `APIs backend`, `pipelines de dados`, `design tokens`).
  - Adição da diretriz **Reuse Before Create** e do link relativo `./references/primitivos-estado-e-css.md` (sem `../`).
  - Preservação integral dos 6 pilares e de todos os termos exigidos por `test_frontend_visual_craft_skill_structure_and_pillars`.
- **`references/primitivos-estado-e-css.md`:**
  - Variantes explícitas de primitivos (`size`/`variant`) em `src/ui/` (Reuse Before Create);
  - Nivelamento óptico (`height` explícito + `line-height: 1` + mesmo fluxo tipográfico em contadores inline);
  - Disciplina de estado reativo: `signals`/`computed` com `reset()` explícito em troca de tenant (multi-tenant) vs. `useState` local de formulário/UI efêmera;
  - Cancelamento determinístico com `AbortController` em requisições e efeitos assíncronos;
  - Orçamento contra CSS paralelo (proibição de duplicar camadas de estilo fora dos tokens/primitivos canônicos).

### 3. Evolução das 3 skills correlatas
- **`plugin/skills/dtcg-design-tokens/SKILL.md`:**
  - Atualização do formato canônico de cor para **W3C DTCG `2025.10`**: objeto estruturado `{ "colorSpace": "oklch", "components": [L, C, H] }`, com nota de compatibilidade de gamut (CSSWG #9449: manter cores dentro do gamut sRGB ou validar contraste WCAG 2.2 `>= 4.5:1` sobre o sRGB final para evitar *channel clipping*);
  - Proibição explícita de nó misto (`$value` no mesmo objeto que tokens filhos);
  - Pipeline **Tailwind v4**: variáveis CSS em `:root` / `.dark`, ponte `@theme inline`, `@custom-variant dark` e `@source` explícito;
  - Contrato **white-label seguro**: `var(--brand-override, oklch(...))` restrito a tokens de marca/acento, blindando tokens semânticos de segurança, alerta e HITL (`status.danger.*`, `status.warning.*`, `hitl.*`) contra sobrescrita de tenant, e injetado via stylesheet externa validada ou CSSOM sob CSP estrita (`style-src-attr 'none'`, proibindo CSS livre com `url()`/`@import` contra *Blind CSS Exfiltration*).
- **`plugin/skills/dataviz-accessibility-darkmode/SKILL.md`:**
  - Adição de `color-scheme: dark` em `<html>` para controles nativos e scrollbars coerentes;
  - `<meta name="theme-color">` sincronizado com a superfície do tema ativo;
  - Cores explícitas (`background-color`, `color`) em `<select>` e `<option>` nativos no dark mode;
  - Paridade de modo claro real no mobile: listas e painéis `100vw` no modo claro nunca herdam superfícies escuras da sidebar desktop.
- **`plugin/skills/playwright-edge-synthetic/SKILL.md`:**
  - Frontmatter enxugado de `499 B` para `~340 B` LF (`<= 360 B`), preservando `compatibility` e todos os sinais de `cases.json` (`Playwright`, `bypassCSP`, `page.clock`, `@smoke`, e negativa para `testes unitários`, `gravação de vídeo`).
  - Expansão da seção `## 4. Smoke Visual, CI Otimizado e Sintético @smoke` para **3 viewports obrigatórios**: `1280x800` (desktop), `768x1024` (tablet) e `390x844` (mobile), executando contra o build real com `bypassCSP: false`, validando `scrollWidth <= innerWidth`, largura mínima do palco central `>= 360px`, tamanho mínimo de alvos interativos `>= 24x24px` (WCAG 2.2 SC 2.5.8), foco visível não obstruído (WCAG 2.2 SC 2.4.11) e ausência de elementos presos em `opacity: 0` sob `prefers-reduced-motion: reduce`, mantendo integralmente `clipping`, `overflow`, `Scroll Anchoring`, `APIRequestContext`, `maxRedirects: 0`, `headersArray()` e `--trace=retain-on-failure`.

### 4. Catálogo, Contrato Público e Sincronização de Contagens
- `harness/catalog.toml`: registrar `[skills.ux-ia-workspaces]` (`regime = "constellation"`, `min_profile = 2`, `group = "web-ui"`, `composes_with = ["frontend-visual-craft", "dtcg-design-tokens", "dataviz-accessibility-darkmode", "playwright-edge-synthetic", "verify-app"]`, `tags = ["ux", "ia", "workspaces", "responsive", "forms", "hitl"]`) e adicionar `"ux-ia-workspaces"` em `composes_with` de `frontend-visual-craft`.
- `harness/packs/web-ui/pack.toml`: incluir `"ux-ia-workspaces"` em `skills` (`4` skills).
- `tools/public_catalog_editorial.pt-BR.toml`: adicionar `[skills.ux-ia-workspaces]` em `track_id = "web-apis"` com `name`, `summary`, `problem_solved`, `when_to_use`.
- Regenerar `contracts/catalog.pt-BR.json` e `contracts/catalog.pt-BR.sha256` via `uv run python tools/public_catalog.py --write`.
- Sincronizar contagem `53 -> 54` (`25 -> 26` constellation, `3 -> 4` skills no pack `web-ui`) em `plugin/plugin.json`, `docs/CATALOG.md`, `README.md`, `CONTRIBUTING.md`, `plugin/skills/harness-setup/references/perfis-e-camadas.md` e nos testes que afirmam contagem exata, mantendo `version = 0.10.0` intacta.

## Decisões de Design

| ID | Data | Decisão | Motivo | Alternativa Descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2026-12-31 | Isolar o detalhamento de `ux-ia-workspaces` em `references/contrato-espacial-e-workspaces-densos.md` e `references/colapso-responsivo-e-formularios.md` mantendo `SKILL.md` em `~3.200 B` LF | Cumpre `CTX-02`/`CTX-03` (`SKILL.md <= 5.000 B` LF e carregamento progressivo) sem diluir regras críticas | Colocar todo o conteúdo em `SKILL.md` (estouraria `5.000 B` LF e inflaria o contexto quente) |
| D2 | 2026-12-31 | Sincronizar `docs/CATALOG.md`, `README.md`, `CONTRIBUTING.md`, `plugin/plugin.json` e `harness-setup` para `54` skills sem alterar versão (`0.10.0`) nem `CHANGELOG.md` | `test_readme_sync.py` roda dentro de `verify.py` e falha se `catalog.toml` divergir de `docs/CATALOG.md`, `README.md` ou `plugin.json`; preservar `0.10.0` e usar commits `chore(...)`/`docs(...)` satisfaz `release-version-bump` até a `#23` | Deixar `test_readme_sync.py` quebrado ou antecipar bump `0.11.0` na `#20` (quebraria `verify.py` ou colidiria com `#23`) |
| D3 | 2026-12-31 | Manter links internos de `frontend-visual-craft/SKILL.md` estritamente em `./references/...` sem `../` | `test_frontend_visual_craft_skill_structure_and_pillars` afirma `assert "../" not in text` | Referenciar skills irmãs com caminhos `../<skill>/SKILL.md` |
| D4 | 2026-12-31 | Bloquear sobrescrita white-label em tokens semânticos de segurança/HITL no `dtcg-design-tokens` | Impede que customização visual de tenant mascare alertas destrutivos, erros críticos ou prompts de aprovação humana (`ASI09`) | Permitir override irrestrito em todos os tokens semânticos |

## Segurança

Modelo de ameaças OWASP LLM/ASI/MCP aplicável a esta entrega de skills, catálogo e contratos:

| Ameaça | Controle | Gate / Teste que Verifica |
| :--- | :--- | :--- |
| **LLM01 (Prompt Injection / Conteúdo Hostil em Markdown)** | Skills e referências escritas estritamente como diretrizes declarativas sem caracteres invisíveis, bidi ou instruções maliciosas; `frontend-visual-craft` mantém lembrete explícito de tratar DOM/CSS como dado não confiável | Gate `untrusted` (`scripts/harness/check_untrusted.py`) + `test_rule_content.py` |
| **LLM02 / EchoLeak (Vazamento de PII, Segredos e Exfiltração Zero-Click)** | Proibição de URLs remotas de imagem/exfiltração, credenciais ou PII nos novos documentos; `ux-ia-workspaces` orienta mascaramento de segredos em UI e ocultação de internals (`ETag`, `SHA-256`, env vars) em `<details>` | Gates `secrets` (`check_secrets.py`) e `untrusted` + guarda `exfil_url` |
| **ASI03 (Integridade do Próprio Harness / Separação de Deveres)** | Zero alterações em `scripts/harness/`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json` ou `check_web_ui.py`; zero afrouxamento de asserções nos testes | Gates `controls` (`check_controls.py`), `tamper` (`check_tamper.py`) e revisão independente |
| **ASI09 (Human-Agent Trust Exploitation em UI Agentic)** | `ux-ia-workspaces` exige revisão humana integral de rascunhos de IA sem truncamento com reticências (`text-overflow: ellipsis`) antes de `Inserir`, e `dtcg-design-tokens` blinda tokens de segurança/HITL contra override white-label | Testes de conteúdo em `tests/harness/test_rule_content.py` cobrindo termos `ASI09`, `Inserir` e blindagem HITL |
| **Integridade de Catálogo Público e Determinismo (`catalog.v1`)** | Regeneração determinística de `contracts/catalog.pt-BR.json` e sidecar `.sha256` via `tools/public_catalog.py --write` sem timestamps ou caminhos absolutos locais | Gate `public-catalog` + `tests/harness/test_public_catalog.py` |

**Ameaças consideradas e não aplicáveis a esta mudança:**
- **LLM05 / Injeção em código executável:** a entrega não adiciona código runtime em `scripts/harness/` nem executa saída de modelo (apenas Markdown, TOML, JSON gerado e testes determinísticos Python).
- **LLM08 (RAG / Vetores):** não há alteração em índices vetoriais ou pipelines de recuperação.
- **MCP03 / MCP09 / MCP10:** nenhum servidor MCP é adicionado, removido ou reconfigurado.

## Estratégia de Testes

| Critério de Aceite | Teste / Sensor Planejado |
| :--- | :--- |
| 1.1, 1.2, 1.3 (`ux-ia-workspaces`) | Novo teste `test_ux_ia_workspaces_skill_structure_and_references` em `tests/harness/test_rule_content.py` + `tests/harness/test_skill_polarity.py` + gate `structure` |
| 2.1, 2.2, 2.3 (`frontend-visual-craft`) | `test_frontend_visual_craft_skill_structure_and_pillars` expandido/novo teste para frontmatter `<= 360 B`, *Reuse Before Create* e `references/primitivos-estado-e-css.md` + `tests/skill_evals/test_skill_triggers.py` |
| 3.1, 3.2, 3.3 (`dtcg`, `dataviz`, `playwright`) | Novos testes de conteúdo em `tests/harness/test_rule_content.py` (DTCG `2025.10`, Tailwind v4, white-label HITL; `color-scheme: dark`, `theme-color`, `<select>`, mobile modo claro; frontmatter `<= 360 B` e 3 viewports + WCAG 2.2 SC 2.5.8 / SC 2.4.11) + `test_web_ui_rule_and_playwright_skill_cover_hardening_checklists` |
| 4.1, 4.2, 4.3 (`catalog.toml`, `pack.toml`, `public_catalog`, evals, docs) | `test_config.py`, `test_profiles.py`, `test_public_catalog.py`, `test_readme_sync.py`, `test_check_structure.py`, `test_binary_tools_contract.py`, `test_version_sync.py`, `tests/skill_evals/test_skill_triggers.py`, `tests/skill_evals/test_rule_obedience.py` |
| 4.4 (`verify.py` completo e `release-version-bump`) | `uv run python scripts/harness/verify.py` retornando `0` (`ALL GATES PASSED`, incluindo `public-catalog` e `release-version-bump`) |
