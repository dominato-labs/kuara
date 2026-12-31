# Colapso Responsivo, Revisão Humana `ASI09` e Formulários B2B

Regras operacionais para adaptar workspaces densos entre desktop e mobile, proteger decisões assistidas por IA contra aprovação cega e estruturar formulários longos de configuração e gestão.

## 1. Matriz de Colapso Multi-Painel em 4 Faixas

| Faixa de Viewport | Arranjo dos Painéis | Comportamento Obrigatório |
| :--- | :--- | :--- |
| **`1440px+`** | Até 3 painéis lado a lado (navegação + palco + inspetor) | Leitura confortável com largura útil preservada no palco principal e inspetor ancorado. |
| **`1024–1199px`** | Navegação + palco; inspetor fora do fluxo principal | Abaixo de `1200px`, todo inspetor ou painel secundário é convertido em `overlay` dispensável (`Escape` e botão de fechar), nunca comprimindo o palco. |
| **`768–1023px`** | Palco em coluna cheia; navegação recolhida | Navegação e inspetor abrem via `overlay` com backdrop e foco preso; `Tabs` permanecem acessíveis sem quebrar em várias linhas caóticas. |
| **`< 768px`** | Fluxo único em largura total (`100vw`) | Listas em modo claro genuíno quando a leitura mobile exigir alto conforto diurno, ocupando `100vw` com margens enxutas e alvos de toque confortáveis. |

- **Regra de inspetor:** abaixo de `1200px`, converta inspetores persistentes em `overlay` para evitar colunas estreitas ilegíveis e rolagem horizontal.
- **Cabeçalhos densos:** reorganize barras superiores complexas em no máximo `2 faixas` limpas (identidade/ações críticas na faixa 1; navegação/contexto ou filtros na faixa 2).
- **Ações críticas de conta preservadas:** nunca esconda ou remova o acesso a perfil, troca de workspace ou `logout` durante o colapso responsivo (menu acessível de conta permanece sempre visível).
- **Handoff explícito para módulos exclusivos de desktop:** se uma tela (ex.: editor avançado de grafo ou matriz densa) não for utilizável em telas pequenas, exiba uma mensagem clara de handoff explicando como continuar no desktop e oferecendo leitura resumida ou exportação. É **proibido** usar `display: none !important` para esconder o módulo inteiro deixando tela branca ou espaço morto.

## 2. Revisão Humana `ASI09` (Human-in-the-Loop para Saídas de IA)

Para mitigar **OWASP ASI09** (*Human-Agent Trust Exploitation* / aprovação cega de conteúdo gerado):

- **Sem truncamento em prévia:** rascunhos, respostas sugeridas, diffs ou textos gerados por IA destinados à aprovação humana devem ser exibidos **integralmente** antes da ação de confirmação (`Inserir`, *Aplicar* ou *Enviar*). É proibido aplicar `text-overflow: ellipsis`, *line-clamp* oculto ou reticências que escondam parte do payload que o usuário vai confirmar.
- **Botão explícito `Inserir`:** mantenha separação clara entre rascunho sugerido e conteúdo salvo/publicado; a gravação só ocorre após revisão visível e clique deliberado em `Inserir` (ou equivalente inequívoco).
- **Destaque de impacto:** sinalize quando o texto proposto altera destinatários, valores, permissões ou comandos antes da confirmação.

## 3. Formulários Longos, Configurações e Segurança de Interação

- **`StickySaveBar`:** em páginas longas de configuração ou formulários extensos com múltiplas seções, use uma `StickySaveBar` persistente no rodapé sempre que houver alterações não salvas (*dirty state*), exibindo contagem de pendências, *Descartar* e CTA primário único de salvar.
- **Ordem *list-first*:** em telas de gestão de registros, comece pela lista pesquisável e filtrável (*list-first*); crie/edite em rota dedicada, painel lateral em `overlay` ou seção clara após a seleção, em vez de empurrar a tabela para baixo com um formulário gigante fixo no topo.
- **Colagem sempre permitida (`paste`):** é proibido bloquear eventos de `paste` em campos de senha, código MFA, tokens ou identificadores longos (violação **WCAG 2.2 SC `3.3.8`** — *Accessible Authentication*).
- **Segredos mascarados e reversibilidade:** campos sensíveis permanecem mascarados por padrão com revelação explícita temporária. Ações destrutivas ou de descarte exigem confirmação clara (proporcional ao impacto) ou suporte a **`Undo`** imediato antes da efetivação definitiva.
- **Internals restritos a `<details>`:** metadados técnicos de diagnóstico ou infraestrutura — como `ETag`, digests `SHA-256`, nomes de variáveis de ambiente e flags sintéticas de teste — não poluem a leitura principal de negócio; encapsule-os em blocos expansíveis `<details>` (`<summary>Detalhes técnicos</summary>`).
