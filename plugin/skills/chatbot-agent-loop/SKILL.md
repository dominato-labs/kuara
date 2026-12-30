---
name: chatbot-agent-loop
license: MIT
description: "Orquestração, loop determinístico, execução durável e model routing para chatbots: escolha Workflow vs Agente, handoffs tipados, detecção de doom loops, idempotência, Semantic Caching e Cascade Routing. Não use para gestão de memória/KV-Cache (use chatbot-context-memory) ou protocolos/HITL (use chatbot-protocols-hitl)."
---

# Loop Agêntico, Orquestração e Roteamento de Modelos

Diretrizes práticas para desenhar a topologia de orquestração, blindar o ciclo `Modelo → Ferramenta → Observação` em código determinístico e otimizar custo/latência por turno.

Consulte os 7 padrões, detalhes de idempotência e cascata de cache em [Orquestração e Roteamento](references/orquestracao-e-roteamento.md).

## Quando NÃO usar

- Para otimização de janela de atenção, *KV-Cache*, *Tool Search* ou memória CoALA -> use [chatbot-context-memory](../chatbot-context-memory/SKILL.md).
- Para seleção de protocolos (MCP, AG-UI, A2UI), padrão CaMeL e níveis HITL -> use [chatbot-protocols-hitl](../chatbot-protocols-hitl/SKILL.md).
- Para métricas `pass^k`, evals em 4 camadas e telemetria OTel GenAI -> use [chatbot-evals-llmops](../chatbot-evals-llmops/SKILL.md).

## 1. Workflow vs. Agente e Critério Multi-Agente

- **Regra de fronteira:** use **Workflow** determinístico quando as etapas forem conhecidas de antemão; reserve **Agentes** para fluxos abertos dependentes de resultados intermediários.
- **Multi-Agente só com evidência:** só fragmente após saturação (`> 30–40` ações sem *Tool Search*), isolamento estrito de credenciais/contexto ou subtarefas paralelas independentes (mantendo **escritas de estado *single-threaded***).
- **Handoffs:** exija contrato tipado com schema validado, *span* próprio e limite `max_handoff`.

## 2. Adaptive Thinking e Governança contra *Doom Loops*

- Parametrize via `reasoning_effort` (preservando `redactedContent` e assinaturas no histórico); **nunca force `tool_choice`** com raciocínio estendido ativo.
- **Defesas determinísticas:** fingerprinting canônico de argumentos JSON após observar retorno (escada progressiva até bloqueio/escalonamento), tetos independentes (`max_turns`, tempo, `maxCost` + teto na API key), ferramenta explícita de término (`final_answer`) e erros estruturados acionáveis (sem *stack traces*).

## 3. Execução Durável e Idempotência em Escritas

- Persista cada passo antes de avançar (Temporal, LangGraph/Agent Framework *checkpointing* ou *Run Store* relacional).
- **Intent Ledger + Reconciliação:** gere chave determinística `(tool_name, hash(canonical_args), thread_id, attempt_bucket)` e **proíba reenvio cego após timeout** — execute reconciliação *read-only* antes de tentar novamente. Aplique *fail-fast* em `401`, *backoff* com *jitter* `±10%`, respeito a `Retry-After` e *circuit breaker* compartilhado.

## 4. Semantic Caching e Cascade Routing

Combine **Gateway de Cache Semântico** (HNSW cosseno `0,75–0,80`) -> **Filtro Lógico Determinístico** (ACL/plano) -> **Cascade Routing** (faixa `~0,3–0,8` escala para modelo forte), sem nunca alimentar o roteador com texto externo não confiável.
