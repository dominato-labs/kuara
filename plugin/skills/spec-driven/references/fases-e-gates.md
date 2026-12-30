# Fases, Gates, Validador e Contrato de Saída (`spec-driven`)

Referência detalhada das fases `0` a `4`, critérios EARS, atomicidade de tarefas, validador `validate_spec.py` e painel opcional `spec-board-mcp`.

## 1. Validador de Specs e Painel Opcional (`spec-board-mcp`)

- **Com o kit local no repositório:** `python scripts/harness/validate_spec.py specs/<feature>`.
- **Sem o kit local:** utilitário do plugin `../../../scripts/validate_spec.py` (ou `<pasta-desta-skill>/../../scripts/validate_spec.py`), por exemplo `python <pasta-desta-skill>/../../scripts/validate_spec.py specs/<feature>`.
- **Resultado esperado:** `SPEC VALID`. Qualquer outra saída reprova o gate.
- **Painel opcional (`spec-board-mcp`):** uso **estritamente opcional** — apenas quando o servidor `spec-board-mcp` estiver instalado e habilitado pelo humano no ambiente, o coordenador aciona `open_spec_board` na transição de cada Gate (`1` a `4`) para exibir o estado estruturado da spec. Se ausente, o fluxo executa integralmente pelos documentos e sensores CLI sem erro nem degradação funcional, sem jamais criar ou editar arquivos de configuração MCP (`MCP09`).

## 2. Fase 0 — Preparação

1. Se o `Plan Mode` nativo estiver ativo, feche o plano via `exit_plan_mode` antes de gravar `specs/<feature>/`.
2. Escolha um nome kebab-case para a feature (por exemplo `exportar-relatorio`).
3. Crie `specs/<feature>/` na raiz do repositório.
4. Copie os modelos de `resources/` desta skill: [requirements.md](../resources/requirements.md), [design.md](../resources/design.md), [tasks.md](../resources/tasks.md) e [progress.md](../resources/progress.md). Para bug em caminho crítico, use também [bugfix.md](../resources/bugfix.md) (skill [fix-bug](../../fix-bug/SKILL.md)).
5. Delegue ao `researcher` o mapeamento de arquivos, contratos e riscos, em paralelo ao `planner` quando as perguntas forem independentes.

## 3. Fase 1 — Specify -> `requirements.md`

- Cada requisito tem `### Requisito <n>: <título>`, a linha `**História:** Como <papel>, quero <capacidade>, para <benefício>.` e `#### Critérios de Aceite` com critérios EARS numerados:
  - `QUANDO <gatilho>, o sistema DEVE <resposta>.`
  - `SE <condição indesejada>, ENTÃO o sistema DEVE <tratamento>.`
  - `ENQUANTO <estado>, o sistema DEVE <comportamento>.`
  - `ONDE <recurso opcional ativo>, o sistema DEVE <comportamento>.`
  - `O sistema DEVE <comportamento ubíquo>.`
- Cada critério é observável e testável: números, limites de tempo, códigos de retorno, mensagens exatas.
- Termos vagos reprovam o gate: rápido, adequado, fácil, amigável, intuitivo, eficiente, robusto, escalável, otimizado.
- Seção `## Fora de Escopo` obrigatória. Pergunte sobre qualquer ambiguidade; nunca invente escopo.
- **Gate 1:** validador imprime `SPEC VALID` e o usuário aprova explicitamente os requisitos.

## 4. Fase 2 — Design -> `design.md`

- Arquitetura (mermaid quando ajudar), componentes e contratos públicos, modelo de dados e tratamento de erros.
- Tabela de decisões (`D1`, `D2`, ...) com data, motivo e alternativa descartada. Apresente alternativas com prós e contras e deixe o usuário escolher.
- Seção `## Segurança` obrigatória: modelo de ameaças OWASP LLM/ASI/MCP desta mudança, uma linha por ameaça (ameaça -> controle -> gate ou teste que verifica), mais as ameaças consideradas e não cobertas, com motivo. O checklist é a regra `ai-security.md`.
- Estratégia de testes mapeando cada critério de aceite a um teste planejado.
- **Gate 2:** validador imprime `SPEC VALID` (ele confere `## Segurança`) e o usuário aprova explicitamente o design.

## 5. Fase 3 — Tasks -> `tasks.md`

- Fatias verticais pequenas; a tarefa de teste vem antes da implementação; cada tarefa tem demo ou comando de verificação.
- **Atomicidade obrigatória:** é proibido misturar trabalho de agente e ação humana no mesmo nó; isole ações humanas em tarefas dedicadas com `- _Executor: humano_` posicionadas antes das tarefas dependentes via `_Depende de:_`.
- `_Requisitos: 1.1, 1.2_` cita IDs de critérios existentes; `_Depende de: 1.1_` cita só tarefas anteriores (sem dependência para frente e sem ciclos).
- Tarefas opcionais são marcadas `- [ ]* <id>`; tarefa obrigatória nunca depende de opcional e tarefa `[x]` nunca depende de antecessor obrigatório pendente.
- **Gate 3:** validador imprime `SPEC VALID` e o usuário aprova explicitamente o plano.

## 6. Fase 4 — Implement

- Nunca delegue tarefa marcada com `- _Executor: humano_` ao `implementer`: ao alcançar um nó humano pendente, pause imediatamente no estado `WAITING_HUMAN`, instrua o usuário sobre a ação necessária e retome somente após `[x]`.
- Delegue ao `implementer` em `Model="Gemini Helium (High)"` uma tarefa por vez, em ordem, com as dependências concluídas e o caminho absoluto da worktree. O par TDD **Red -> Green** de cada tarefa (escreve o teste -> vê falhar -> implementa -> roda `verify --fast` verde) ocorre inteiro dentro do mesmo turno do `implementer` antes de encerrar.
- Se `verify --fast` falhar 1 vez no modelo leve, escale a 2ª tentativa para `Model="inherit"` (`pro`) levando o erro do sensor; na 2ª falha consecutiva da mesma abordagem, pare pelo ciclo anti-loop, registre em `progress.md` e mude a estratégia ou pergunte ao usuário.
- Entre tarefas: `python scripts/harness/verify.py --fast` verde antes de seguir (sem kit local, os testes e lint rápidos do projeto).
- Ao fim de cada tarefa, marque-a como `[x]` em `tasks.md`, atualize o bloco ativo de `progress.md` (paginação: mantenha o estado atual enxuto no topo) e faça `git commit` na branch de feature após `verify --fast` verde.
- Após a última tarefa: `python scripts/harness/verify.py` completo, `git diff --stat` relido e skill `review` com o `code-reviewer` em contexto novo, mais `security-auditor` se a mudança tocar autenticação, rede, entrada externa, segredos, permissões ou o harness.
- **Gate 4:** `verify` completo verde, `VEREDITO: PASS` do revisor independente e pedido explícito de permissão ao usuário antes de abrir o PR.

## 7. Memória de Progresso, Contrato de Saída e Checklist

- `specs/<feature>/progress.md` é a memória entre sessões (modelo em [resources/progress.md](../resources/progress.md)). Registre estado e decisões, nunca logs. Atualize ao fim de cada fase e antes de compactar o contexto; ao retomar, leia-o primeiro, junto com a spec.

### Contrato de Saída
- `requirements.md`, `design.md`, `tasks.md` e `progress.md` em `specs/<feature>/`.
- Saída real do validador em cada gate e registro da aprovação do usuário em `progress.md`.
- Saída real do `verify` completo e relatório do revisor independente com `VEREDITO: PASS`.

### Checklist
- [ ] Gates 1, 2 e 3 com `SPEC VALID` e aprovação explícita do usuário
- [ ] Cada critério de aceite rastreável até um teste
- [ ] `verify --fast` verde entre tarefas e `verify` completo verde no fim
- [ ] Nenhum arquivo fora do escopo e nenhum gate afrouxado
- [ ] Revisão feita em contexto independente do autor
