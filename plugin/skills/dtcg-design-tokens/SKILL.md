---
name: dtcg-design-tokens
license: MIT
description: "Design Tokens W3C DTCG ($value, $type, $description) em 3 camadas (Primitivo, Semântico, Componente), OKLCH, aliases simples e SemVer. Não use para layout CSS ou gráficos."
---

# Design Tokens Padrão W3C DTCG

Estrutura agnóstica de plataforma para definir, versionar e distribuir decisões visuais (cores, tipografia, espaçamento, elevação e temas Claro/Escuro) entre CSS, temas BI/PBIP, Figma e frameworks web.

## Quando NÃO usar

- Para composição visual, motion ou crítica de interface web -> use [frontend-visual-craft](../frontend-visual-craft/SKILL.md).
- Para escolha de paletas categóricas/contínuas em gráficos e dashboards -> use [dataviz-accessibility-darkmode](../dataviz-accessibility-darkmode/SKILL.md).

## Formato Canônico W3C DTCG (2025.10)

- Utilize estritamente as chaves reservadas com prefixo `$`:
  - `$value`: valor concreto ou referência de alias em **chaves simples**, por exemplo `"{color.neutral.900}"` (nunca use chaves duplas).
  - `$type`: tipo explícito (`color`, `dimension`, `fontFamily`, `fontWeight`, `duration`, `number`), herdável pelo grupo pai quando uniforme.
  - `$description`: intenção de uso ou regra de acessibilidade associada ao token.
- **Proibido nó misto:** nunca declare `$value` no mesmo objeto JSON que tokens filhos; separe o token base (ex.: `color.brand.default`) do grupo de variações (`color.brand.hover`).
- No padrão **W3C DTCG `2025.10`**, represente cores como objeto estruturado `{ "colorSpace": "oklch", "components": [L, C, H] }` para interpolação perceptual uniforme entre temas claro e escuro.
- **Compatibilidade de gamut:** mantenha os componentes dentro do gamut `sRGB` para evitar *channel clipping* (CSSWG #9449) e valide contraste WCAG 2.2 `>= 4.5:1` sobre o valor `sRGB` final compilado.

## Arquitetura em 3 Camadas

1. **Camada 1 — Tokens Primitivos (Escala Bruta):**
   - Valores brutos sem significado de interface (ex.: `color.slate.950`, `space.4`). Nunca são referenciados diretamente por telas ou componentes de negócio.

2. **Camada 2 — Tokens Semânticos (Intenção e Tema):**
   - Mapeiam papel visual e acessibilidade usando aliases `{...}` para a camada primitiva (ex.: `surface.canvas`, `surface.elevated`, `text.primary`, `status.danger.fg`).
   - É nesta camada que ocorrem as trocas entre **Light Mode**, **Dark Mode** e alto contraste mantendo os contratos de contraste WCAG/APCA.

3. **Camada 3 — Tokens de Componente (Opcional e Restrita):**
   - Sobrescritas locais quando um componente específico precisa de isolamento sem poluir os semânticos globais (ex.: `button.primary.bg` apontando para `{accent.solid}`).

## Pipeline Tailwind v4

- Publique variáveis CSS semânticas em `:root` e `.dark`, conecte-as aos utilitários via `@theme inline` e declare `@custom-variant dark (&:where(.dark, .dark *));` para troca determinística de tema.
- Declare `@source` explícito apontando para os diretórios que consomem classes/tokens (pacotes, templates ou apps em monorepo) para evitar purga silenciosa ou varredura acidental.

## White-Label Seguro

- Restrinja customização por tenant a `var(--brand-override, oklch(...))` apenas em tokens de marca e acento.
- **Blindagem de segurança e `HITL`:** proíba sobrescrita de tokens semânticos de alerta, erro crítico e aprovação humana (`status.danger.*`, `status.warning.*`, `hitl.*`), impedindo mascaramento de ações destrutivas.
- Injete overrides via stylesheet externa validada ou CSSOM sob CSP estrita (`style-src-attr 'none'`), proibindo CSS livre com `url()` ou `@import` contra exfiltração.

## Governança e Versionamento SemVer

- Trate o pacote de tokens como contrato versionado (**SemVer**):
  - `MAJOR`: remoção ou renomeação de token semântico público ou mudança drástica de papel.
  - `MINOR`: novos tokens semânticos ou novos temas compatíveis.
  - `PATCH`: ajuste fino de calibração de valor preservando nome, tipo e contraste mínimo.
- Valide em build que todos os aliases `{caminho.do.token}` resolvem sem ciclos antes de gerar CSS variables (`--token`) ou JSON de tema Power BI.
