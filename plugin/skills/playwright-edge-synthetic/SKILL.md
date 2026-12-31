---
name: playwright-edge-synthetic
license: MIT
compatibility: "Requer Node.js e @playwright/test (Chromium)."
description: "E2E e sintético Playwright: bypassCSP: false, page.clock para AbortController, tsconfig.e2e.json, APIRequestContext e cron @smoke. Não use para testes unitários ou gravação de vídeo."
---

# Playwright de Borda, CSP Estrita e Monitoramento Sintético

Use esta skill para configurar testes E2E determinísticos, inspeção HTTP de fronteira e monitoramento sintético `@smoke` com `@playwright/test`.

## Quando NÃO usar

- Para testes unitários determinísticos ou suítes Python offline -> use [write-tests](../write-tests/SKILL.md).
- Para gravação de vídeo tutorial ou explicativo -> use [product-video-tutorial](../product-video-tutorial/SKILL.md) ou [explainer-video](../explainer-video/SKILL.md).

## 1. Fidelidade de Borda e Paridade CSP (`script-src 'self'`)

- Defina explicitamente `bypassCSP: false` em `playwright.config.ts`.
- Registre listeners em `page.on("pageerror")` e `page.on("console")` nos fixtures base para reprovar o teste imediatamente diante de qualquer violação de Content Security Policy (`script-src 'self'`).

## 2. Determinismo Temporal e Isolamento TypeScript

- **Sem `waitForTimeout`:** para testar limites exatos de `AbortController` e hidratação assíncrona de rotas (`#/rota/<slug>`), instale `await page.clock.install()` e `pauseAt()` **antes** de `page.goto()`, combinando com `page.route()` para simular timeout infinito, HTTP `503` ou JSON corrompido (validando estado pendente em `T - 1ms` e fallback estático em `T`).
- Use atributos observáveis (`data-*-status`) para sincronizar a hidratação assíncrona.
- **Isolamento de tipos:** mantenha `tsconfig.e2e.json` exclusivo para `e2e/**/*.ts` e `playwright.config.ts`, sem importar `vitest/globals`.

## 3. Fronteira HTTP/BFF via `APIRequestContext`

- Use `APIRequestContext` com `maxRedirects: 0` para inspecionar redirecionamentos OAuth e validação de `state`.
- Leia `response.headersArray()` para auditar múltiplos cabeçalhos `Set-Cookie` brutos, garantindo cookies `__Host-` ou `__session` host-only (sem `Domain=`, com `Secure; HttpOnly; SameSite=Lax; Path=/`).
- Valide rejeição HTTP `403` para mutações (`POST`/`PATCH`/`DELETE`) com `Origin` cross-site ou sem cabeçalho CSRF customizado.

## 4. Smoke Visual, CI Otimizado e Sintético `@smoke`

- Execute smoke visual contra o build real com `bypassCSP: false` nos **3 viewports obrigatórios**: `1280x800` (desktop), `768x1024` (tablet) e `390x844` (mobile).
- Em cada viewport, valide: `scrollWidth <= innerWidth` (sem `overflow` horizontal indevido), largura mínima do palco central `>= 360px`, ausência de clipping em elementos interativos, alvos interativos `>= 24x24px` (WCAG 2.2 SC `2.5.8`), foco visível não obstruído (WCAG 2.2 SC `2.4.11`), estabilidade de *Scroll Anchoring* após mutações dinâmicas do DOM e nenhum elemento preso em `opacity: 0` sob `prefers-reduced-motion: reduce`.
- No CI, instale apenas o Chromium (`npx playwright install --with-deps chromium`) sem cache de binários do navegador.
- Configure `retries: process.env.CI ? 1 : 0` e `trace: "retain-on-failure"` (ou passe `--trace=retain-on-failure` no CLI), condicionando `actions/upload-artifact` a `if: failure()` com `retention-days: 7`.
- Agende o workflow sintético `@smoke` somente leitura em minuto primo/ímpar fora de pico (`23 */6 * * *`) acompanhado de `workflow_dispatch`.
