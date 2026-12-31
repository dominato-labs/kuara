# Contrato Espacial e Workspaces Densos

Diretrizes de arquitetura de informação e contenção estrutural para consoles B2B, editores, painéis operacionais e telas multi-painel antes de implementar layout em código.

## 1. Contrato Espacial em 2 Passes

Antes de editar componentes ou folhas de estilo, execute dois passes explícitos:

1. **Passe 1 — Mapa de zonas em até `4 linhas`:** declare o papel de cada área estável da tela em texto curto antes de gerar código.
   - Linha 1: *Cabeçalho / contexto global* (identidade, escopo ativo, navegação primária e ações de conta).
   - Linha 2: *Navegação lateral* (árvore, filtros globais ou troca de workspace — recolhível em telas estreitas).
   - Linha 3: *Palco principal* (recurso em edição, lista *list-first* ou visualização ativa exclusiva).
   - Linha 4: *Inspetor / barra contextual* (detalhes do item selecionado, propriedades ou `StickySaveBar`).
2. **Passe 2 — Orçamento e colapso:** valide a contagem máxima de painéis em `1280px`, a prioridade das ações por superfície e o comportamento exato de colapso antes de criar markup.

## 2. Teto de Painéis e Proteção do Palco Principal

- **Teto em `1280px`:** permita no máximo `<= 3` painéis simultâneos visíveis (ex.: navegação + palco principal + inspetor). Uma quarta coluna (feed, histórico, chat ou propriedades secundárias) exige sobreposição, aba ou abertura sob demanda.
- **Drawers e assistentes sem deslocar o palco:** é proibido abrir drawers, painéis de ajuda ou assistentes inline empurrando (`push/reflow`) o palco principal e espremendo tabelas, editores ou fluxos de trabalho. Painéis auxiliares acima do orçamento abrem como sobreposição focada ou dentro de uma aba dedicada.
- **Largura mínima útil:** o palco principal sempre preserva área de leitura confortável para o domínio; se não couber ao lado do inspetor, o inspetor recolhe primeiro.

## 3. Exclusividade de Representação (`Tabs`)

Quando um mesmo recurso admite múltiplas representações concorrentes (ex.: `Canvas`, `Tabela` e `Código`), nunca as empilhe ou exiba lado a lado em `1280px`:

- Use um grupo explícito de `Tabs` mutuamente exclusivas no topo do palco principal (`role="tablist"`, teclado com setas).
- Preserve estado de seleção, filtros e rolagem ao alternar entre `Canvas`, `Tabela` e `Código`.
- Exiba apenas uma representação ativa por vez para manter foco cognitivo e evitar competição de barras de rolagem internas.

## 4. Orçamento de Ações e Contenção de Controles

Baseado nos princípios de hierarquia de **IBM Carbon** e contenção **no-slop-ui**:

- **Ação primária única:** no máximo `1` botão/CTA `primary` por superfície visível (seção, modal ou barra de ferramentas). Ações irmãs usam estilo secundário, *ghost* ou menu contextual.
- **Teto por barra:** mantenha `<= 4` ações visíveis por barra de ferramentas ou cabeçalho de painel. Ações menos frequentes vão para um menu overflow explícito (*Mais ações*).
- **Filtros irmãos em controle segmentado:** agrupamentos mutuamente exclusivos de filtro ou modo (ex.: `Todos | Pendentes | Concluídos`) usam um único `controle segmentado` em trilho contínuo, em vez de botões soltos ou chips dispersos.
- **Sem botões redundantes:** não duplique a mesma ação primária no cabeçalho global e no topo imediato do palco sem motivo operacional real.
