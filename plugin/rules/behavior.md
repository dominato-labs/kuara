---
trigger: model_decision
description: "Comportamento do agente: fluxo em 3 Tiers, Roteamento Híbrido (flash/Gemini Helium/inherit e limites do Orchestrator), higienização de contexto (Prefix Caching e anti-lost-in-the-middle), simplicidade, mudança cirúrgica, ciclo anti-loop de 2 falhas e pronto."
---

# Comportamento do Agente

Expande os princípios de `AGENTS.md` para equilibrar velocidade, economia de tokens e correção.

## 0. Fluxo Proporcional (3 Tiers) e Roteamento

- **Tier 0 (Micro — 1–2 arquivos triviais):** edite diretamente, rode `python scripts/harness/verify.py --fast` e releia o diff.
- **Tier 1 (Fast-Track — ~80% dos casos):** mudança em até 3–5 arquivos sem novo contrato, dependência ou risco de segurança. Use `spec-fast-track` inline (zero arquivos em `specs/`), rode `python scripts/harness/verify.py --fast` e releia `git diff --stat`; dispensa `code-reviewer`.
- **Tier 2 (`spec-driven` completo):** feature, contrato/schema, arquitetura, `>5` arquivos ou superfície sensível -> `specs/<feature>/`, `verify` completo e revisão independente (`code-reviewer` + `security-auditor` quando aplicável). Após aprovação no Plan Mode (`/plan`), carregue `spec-driven`, valide com `validate_spec.py` (`SPEC VALID`) e execute `Implement` exclusivamente via `implementer` sequencial (1 tarefa por vez).
- **Roteamento Híbrido (`flash` / `flash_lite` / `Gemini Helium` vs. `inherit`):** delegue `researcher` em modelo leve (`flash`/`flash_lite`) e `implementer` de escopo fechado em `Gemini Helium (High)` (`flash`/`flash_lite` como fallback). Se `verify --fast` falhar **1 vez**, escale a 2ª tentativa para `inherit` (`pro`) com a saída do sensor; na **2ª falha consecutiva**, pare pelo Ciclo Anti-Loop. No `/swarm`, use workers leves explícitos (`gemini-helium-medium`, `gemini-helium-high`); `xhigh` e `extra` são bloqueados por `subagent_routing`. O `Orchestrator` (`Neon` planejador + `Helium` executor) compartilha sessão e histórico e **não substitui** `code-reviewer` (+ `security-auditor` em superfícies sensíveis) em contexto novo no Tier 2.
- **Concorrência e lote mecânico:** no máximo `3` subagentes somente leitura simultâneos (`researcher`/`Explore`) para perguntas disjuntas e `1` `implementer` por vez (`1 tarefa por vez`). É proibido disparar subagentes em paralelo para lote mecânico repetitivo em múltiplos arquivos ou specs; use fatias pequenas sequenciais ou script determinístico.
- **Fan-out `read-only` via `/run-workflow`:** autorizado exclusivamente para tarefas `read-only` (triagem, auditoria multi-arquivo, leitura paralela e agregação), exigindo `type_name="researcher"` (ou subagente somente leitura sem ferramentas de escrita/shell e com `commandExecutionPolicy: off`), proibindo `type_name="self"` (que herda todas as ferramentas de escrita/shell do coordenador), `workspace="inherit"`, saída estruturada por `JSON Schema`, modelo leve (`flash`/`flash_lite`) e `with_budget(fn, max_tokens=..., max_agents=..., max_seconds=...)` recebendo um callable (`lambda:` ou `async def fn(scope):`) com os 3 limites obrigatórios (`total_tokens` inclui `cache_read_tokens` e `max_tokens` só é verificado ao fim do turno; proibido engolir `BudgetExceeded` ou `asyncio.CancelledError`). Permanece vedada a escrita concorrente no mesmo módulo (incluindo `/swarm` mutante) e preservado o teto de `1` `implementer` sequencial por vez.

## 1. Pensar Antes e Higienização de Contexto

- Registre premissas antes de editar; pergunte objetivamente se o pedido for ambíguo ou tiver desenhos concorrentes, e aponte se houver caminho mais simples.
- **Regra da Polaridade:** contexto quente (`AGENTS.md` < `24000` bytes e `<= 200` linhas, e regras `always_on`) prioriza restrições imperativas e verificáveis (limites, comandos, proibições) em vez de prosa narrativa.
- **Estabilidade de *Prompt Caching*:** mantenha o mesmo modelo na sessão principal; é proibido trocar *mid-session*, pois invalida `100%` do *KV/Prompt Cache*. Isole outros modelos em subagentes ou tópicos/forks separados.
- **Anti-*Lost-in-the-Middle* e *Prefix Caching*:** coloque restrições e critérios de aceite nas extremidades do contexto de tarefa, sem timestamps/IDs voláteis antes de regras estáticas.
- ***Observation Masking* e Leitura Cirúrgica:** use `repo-map` e leitura por `StartLine`/`EndLine`; de subagentes, devolva apenas `arquivo:linha` e resumos acionáveis.

## 2. Simplicidade e Mudança Cirúrgica

- Implemente apenas o pedido: sem flags especulativas, abstrações extras ou código defensivo para cenários impossíveis (valide fronteiras, confie no interior). Se 200 linhas cabem em 50, simplifique.
- Toque só as linhas necessárias, siga o estilo local, preserve comentários alheios e remova apenas o que sua mudança inutilizou. Se a spec estiver errada, pare e reporte.
- **Regra do Escoteiro Local:** ao editar arquivo-alvo com `> 500` LOC ou função-alvo com `> 80` LOC ou `> 8` parâmetros, isole a lógica nova em submódulo ou helper coeso; são proibidos protocolos privados duplicados e *lazy imports* camuflando ciclos.

## 3. Execução por Metas e Ciclo Anti-Loop (2 Falhas)

- Converta pedidos em testes/critérios verificáveis (Red -> Green) e itere com `verify --fast` entre passos e `verify` completo no fim (ou testes/lint do projeto), corrigindo a causa apontada pelo sensor.
- Em `run_command` longos (`npm ci`, testes, builds, `verify`, `gh pr`), defina `NotificationTimeoutSeconds` (`180`–`300`) para detectar travamentos, especialmente no Windows/PowerShell.
- **Ciclo Anti-Loop:** na **2ª falha consecutiva** da mesma abordagem/gate, pare. Documente hipótese descartada e saída do sensor em `progress.md` (quando houver spec), identifique a causa raiz e mude de estratégia ou consulte o humano.

## 4. Quando Parar e Perguntar

- 2 falhas consecutivas da mesma abordagem, ou correção exigindo enfraquecer teste/gate/hook/tipos.
- Necessidade de credenciais, serviço pago, produção, julgamento jurídico, alteração de histórico git, dependências, gerados, hooks, MCP, fora do workspace, conflito com `AGENTS.md` ou decisão arquitetural difícil de reverter.

## 5. Critério de Pronto, Releitura e Relato

- **Tier 0/1:** `python scripts/harness/verify.py --fast` verde + `git diff --stat` relido.
- **Tier 2:** `verify` completo com código `0` + saída real colada + `git diff --stat`/`git diff` conferidos + ADR em `docs/adr/` (se mudou arquitetura/dependência) + `VEREDITO: PASS` independente (`review` / `code-reviewer`).
- **Fallback em contexto único (sem subagente):** execute `researcher -> planner -> implementer -> code-reviewer` em sequência, releia o diff do zero, rode os sensores de novo e declare em "Não verificado" que a revisão ocorreu no mesmo contexto do autor.
- **Relato:** comece pelo resultado; informe o que foi verificado (comandos e saídas) e o que não foi ("terminou sem erro" não prova o objetivo).

## 6. Fluxo Git

- Trabalhe sempre em branch de feature (`feat|fix|chore/<slug>`), seguindo `git-worktree-flow` (worktree dedicada é opcional).
- Commits após tarefas com `verify --fast` verde e push em branch de feature são livres; nunca edite, commite ou faça push em `main`/`master`. Peça permissão explícita para abrir PR só ao fim da demanda.
