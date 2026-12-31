---
name: ux-ia-workspaces
license: MIT
description: "Arquitetura de informação, contrato espacial, colapso responsivo e revisão humana ASI09 para workspaces densos e formulários B2B. Não use para APIs backend, tokens DTCG ou gráficos."
---

# Arquitetura de Informação, Workspaces Densos e Formulários (`ux-ia-workspaces`)

Orienta decisões estruturais de UX/IA para aplicações B2B, editores multi-painel, consoles operacionais e formulários extensos com fluxos assistidos por IA. Compõe com `frontend-visual-craft`, `dtcg-design-tokens`, `dataviz-accessibility-darkmode`, `playwright-edge-synthetic` e `verify-app`.

- **Contrato espacial, exclusividade de visualização e orçamento de ações:** [Contrato Espacial e Workspaces Densos](./references/contrato-espacial-e-workspaces-densos.md)
- **Colapso multi-painel, modo mobile, revisão humana `ASI09` e formulários:** [Colapso Responsivo e Formulários](./references/colapso-responsivo-e-formularios.md)

## Quando NÃO usar

- Para APIs backend, ORMs, migrações, filas ou scripts sem interface web -> use `modular-monolith-bff` ou o pack da stack.
- Para estruturar arquivos W3C DTCG JSON de design tokens -> use `dtcg-design-tokens`.
- Para escalas cromáticas e acessibilidade exclusiva de gráficos -> use `dataviz-accessibility-darkmode`.
- Para direção de arte, tipografia fluida ou corte de ornamentos visuais isolados -> use `frontend-visual-craft`.

## Fluxo Obrigatório

1. **Contrato Espacial em 2 Passes antes do código:** redija o mapa de zonas em até `4 linhas` (navegação, palco principal, inspetor e barra contextual) antes de escrever HTML/CSS/TSX.
2. **Orçamento de painéis e ações:** mantenha `<= 3` painéis simultâneos em `1280px`; nunca deixe drawer ou assistente inline empurrar o palco principal. Limite a `1` CTA `primary` por superfície e `<= 4` ações visíveis por barra, agrupando filtros irmãos em um controle segmentado único.
3. **Exclusividade de representação:** representações concorrentes do mesmo recurso (`Canvas | Tabela | Código`) alternam via `Tabs` exclusivas, nunca empilhadas simultaneamente.
4. **Colapso responsivo em 4 faixas:** adapte de `1440px+` até `< 768px`, convertendo inspetores em `overlay` abaixo de `1200px`, mantendo `2 faixas` de cabeçalho limpas, preservando ações críticas de conta/`logout` e adotando handoff explícito para módulos desktop (proibido `display: none !important` gerando tela vazia).
5. **Revisão humana `ASI09` e formulários B2B:** exiba rascunhos de IA integralmente sem `text-overflow: ellipsis` antes do clique em `Inserir`. Em configurações longas, adote `StickySaveBar`, ordem *list-first*, `paste` sempre permitido (WCAG `3.3.8`), segredos mascarados com confirmação/`Undo` e metadados internos (`ETag`, `SHA-256`, flags sintéticas) dentro de `<details>`.

## Checklist Pré-Entrega

- [ ] Mapa de zonas (`2 Passes`, `4 linhas`) documentado e respeitado no layout.
- [ ] `<= 3` painéis ativos em `1280px`, `1` CTA `primary` por superfície e `<= 4` ações por barra.
- [ ] Transições de largura em `1440px+`, `1024–1199px`, `768–1023px` e `< 768px` sem perda de `logout` nem tela branca.
- [ ] Rascunhos assistidos por IA revisáveis por completo antes de `Inserir` (`ASI09`).
- [ ] Validação real nos viewports desktop, tablet e mobile via `verify-app` e `playwright-edge-synthetic`.
