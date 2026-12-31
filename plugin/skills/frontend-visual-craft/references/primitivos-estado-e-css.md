# Primitivos Canônicos, Estado Reativo e Orçamento de CSS (`frontend-visual-craft`)

Complemento técnico dos 6 pilares para evitar proliferação de componentes crus, desalinhamento óptico, vazamento de estado entre tenants, condições de corrida assíncronas e camadas de CSS paralelo.

## 1. Reuse Before Create e variantes explícitas (`size`/`variant`)

- **Reutilize antes de criar:** antes de introduzir um novo botão, campo, modal, tabela ou badge, inspecione os primitivos canônicos existentes em `src/ui/`.
- **Evolua por contrato tipado:** quando faltar variação visual ou dimensional, adicione variantes explícitas (`size`, `variant`) no próprio primitivo canônico em vez de copiar markup ou sobrescrever estilos com classes avulsas.
- **Superfície mínima:** evite props booleanas concorrentes que permitam combinações inválidas (prefira `variant="primary" | "secondary" | "ghost"` e `size="sm" | "md" | "lg"`).

## 2. Nivelamento óptico em controles e contadores inline

- **Altura e ritmo explícitos:** em botões, chips interativos, badges semânticos e campos alinhados na mesma linha, declare `height` explícito combinado com `line-height: 1` (alinhamento central via Flexbox/Grid) para evitar desvios sub-pixel entre famílias tipográficas ou plataformas.
- **Contadores inline no mesmo fluxo:** contadores inline (ex.: `Mensagens 12`, abas com total ou filtros com contagem) devem compartilhar o mesmo fluxo tipográfico do rótulo (`display: inline-flex`, `align-items: center`, `font-variant-numeric: tabular-nums`), sem deslocamentos verticais com `top`/`margin` mágicos nem caixas desalinhadas.

## 3. Disciplina de estado reativo e isolamento multi-tenant

- **Estado compartilhado (`signals`/`computed`):** use `signals` para estado reativo de domínio/sessão e `computed` para derivações puras e determinísticas. Não duplique valores derivados em efeitos manuais de sincronização.
- **Reset explícito em multi-tenant:** todo módulo com estado reativo global ou em escopo de workspace deve expor `reset()` explícito e invocá-lo em logout e troca de tenant/conta, impedindo vazamento de dados de um tenant para outro.
- **`useState` estritamente local:** restrinja `useState` a estado efêmero e local de formulário ou UI (rascunho não submetido, abertura de popover, aba local, foco temporário).

## 4. Cancelamento determinístico com `AbortController`

- **Requisições e efeitos assíncronos:** toda busca, carregamento ou efeito disparado por mudança de filtro, rota, tenant ou entrada de usuário deve receber um `AbortSignal` criado via `AbortController`.
- **Limpeza no teardown:** cancele a requisição pendente no cleanup do efeito ou antes de disparar nova chamada equivalente, evitando que respostas antigas sobrescrevam estado atual.
- **Tratamento de aborto:** ignore `AbortError` como cancelamento esperado; nunca exiba toast ou estado de erro falso para abortos determinísticos.

## 5. Orçamento contra CSS paralelo

- **Fonte única de verdade:** proibido criar camadas de CSS paralelo fora dos tokens e primitivos canônicos do design system (ex.: folhas avulsas redefinindo cores, raios, espaçamentos ou estados de hover/focus já governados por tokens).
- **Sem cascata concorrente:** evite seletores genéricos de tag, `!important` corretivo ou duplicação de utilitários concorrendo com a camada base. Qualquer exceção estrutural precisa ser promovida ao primitivo em `src/ui/`.
- **Revisão pré-entrega:** ao concluir uma tela, confirme no diff que não surgiram estilos locais duplicando propriedades já resolvidas pelos tokens ou variantes existentes.
