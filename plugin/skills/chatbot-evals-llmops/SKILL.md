---
name: chatbot-evals-llmops
license: MIT
description: "Avaliação contínua e LLMOps para chatbots: métrica de consistência pass^k, avaliação em 4 camadas de tool calling, higiene de eval harness, OpenTelemetry GenAI e playbook de adoção em 5 marcos. Não use para orquestração de runtime/cache (use chatbot-agent-loop) ou protocolos HITL/CaMeL (use chatbot-protocols-hitl)."
---

# Avaliação Contínua (`pass^k`), OTel GenAI e LLMOps

Diretrizes para medir confiabilidade em produção, instrumentar telemetria neutra contra *vendor lock-in* e evoluir chatbots sem sobre-engenharia prematura.

Consulte fórmulas, detalhes de *spans* OTel e o playbook de 5 marcos em [Métricas, Evals e OTel](references/metricas-evals-e-otel.md).

## Quando NÃO usar

- Para projetar loop determinístico, idempotência ou *Cascade Routing* -> use [chatbot-agent-loop](../chatbot-agent-loop/SKILL.md).
- Para definir protocolos MCP/AG-UI, padrão CaMeL ou pausas HITL -> use [chatbot-protocols-hitl](../chatbot-protocols-hitl/SKILL.md).
- Para configurar contexto, *KV-Cache* e memória CoALA -> use [chatbot-context-memory](../chatbot-context-memory/SKILL.md).

## 1. Consistência (`pass^k`) e 4 Camadas de *Tool Calling*

- **Métrica `pass^k`:** avalie probabilidade de $k$ sucessos consecutivos calculada **tarefa a tarefa** ($n \ge k$) antes da média global. Priorize verificadores determinísticos de *outcome* no estado do ambiente antes da trajetória/texto.
- **4 camadas:** (1) **Seleção** (com *irrelevance bucket*), (2) **Argumentos** (JSON Schema + semântica), (3) **Groundedness** no retorno real e (4) **Recuperação de erro** (`4xx`/`5xx`/timeout).
- **Higiene de harness:** isole *trials* com versões fixadas, audite casos com `0%` de aprovação, avalie 1 dimensão por chamada no *LLM-as-a-judge* (alternando ordem e calibrando com humanos) e construa gates de CI com casos reais de produção (BFCL v4 / τ²-bench apenas como filtro inicial).

## 2. Observabilidade OpenTelemetry GenAI

- Instrumente hierarquia de *spans* **OTel GenAI**: raiz `invoke_agent` -> filhos `plan`, `chat` e `execute_tool` (propagando W3C Trace Context em `params._meta` no MCP).
- Conecte *traces* a avaliadores *online* (Langfuse, Arize Phoenix, DeepEval, RAGAS, promptfoo), monitorando custo/token, *KV-Cache*, *Semantic Caching* e TTFT.

## 3. Playbook Progressivo (5 Marcos)

Avance apenas sob evidência de métrica: (1) **Agente único limitado** -> (2) **RAG híbrido com ACL pré-`top-K`** -> (3) **Tool Search / Code Mode + memória CoALA** -> (4) **Escritas idempotentes + HITL + CaMeL** -> (5) **AG-UI 1.0 + Cascade Routing + regressão de incidentes em `pass^k`**.
