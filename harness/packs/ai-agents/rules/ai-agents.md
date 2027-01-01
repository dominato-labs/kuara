---
trigger: model_decision
description: "Diretrizes de engenharia de IA e agentes em produção: API Claude (Messages API, Prompt Caching, Thinking, Tool Use), governança MCP (OWASP MCP03/MCP09/MCP10), RAG Authorization-First, context engineering, KV-Cache, memória CoALA, loop determinístico, protocolos AG-UI/CaMeL e evals pass^k."
---

# Engenharia de IA, MCP, RAG e Agentes em Produção

Regras de domínio consolidadas para integrações com LLMs (**API da Anthropic**), servidores e clientes **MCP**, pipelines **RAG** e **agentes/chatbots** em produção.

## 1. API Claude, Prompt Caching e Thinking

- **Messages API:** use exclusivamente `/v1/messages` via SDKs oficiais (`anthropic` ou `@anthropic-ai/sdk`), ordene prefixos estáticos antes do conteúdo volátil com `cache_control: {"type": "ephemeral"}` (`1024`/`2048` tokens mínimos) e aplique Exponential Backoff com Full Jitter para `429`/`529`.
- **Adaptive e Extended Thinking:** concilie **Adaptive Thinking** (`reasoning_effort`) e **Extended Thinking** legado (`budget_tokens` com `max_tokens > budget_tokens`, `temperature = 1.0`, sem JSON no bloco `thinking`); preserve blocos e assinaturas no histórico do turno e nunca force `tool_choice` com raciocínio estendido ativo ou na chamada final.
- **Tool Use:** valide `input_schema` estrito e retorne `tool_result` com `tool_use_id`.

## 2. Contexto, KV-Cache e Memória em Camadas

- **Prefixo estável e *append-only*:** ordene o prompt em estabilidade decrescente (sistema → esquemas JSON de ferramentas → documentação estática → histórico *append-only* → variáveis dinâmicas no sufixo). Nunca injete *timestamps* dinâmicos no início do *system prompt* e serialize chaves JSON de forma determinística para preservar o *KV-Cache*.
- **Erros no contexto:** mantenha tentativas falhadas e erros acionáveis no histórico recente; limpe apenas resultados obsoletos e volumosos (*tool result clearing*).
- **Escala de ferramentas:** acima de ~10–15 ferramentas ou >10K tokens de definições, adote *Tool Search* (`defer_loading: true`) e `input_examples` (1 a 5 exemplos); use *Code Mode* em microVM isolada (sem segredos em variáveis de ambiente e com *egress allowlist*) para resultados intermediários grandes.
- **Memória CoALA:** separe *Working Memory* (compacta, ≤ 25 KB / 200 linhas), *Episódica*, *Semântica* e *Procedimental*, com política explícita de TTL, invalidação bi-temporal ou consolidação offline controlada (*Dreaming*).

## 3. Orquestração, Loop Agêntico e Roteamento

- **Simplicidade primeiro:** use *workflows* determinísticos sempre que as etapas forem conhecidas; reserve loops agênticos para problemas abertos e só adote multi-agente sob saturação (>30–40 ações), isolamento estrito de credenciais/contexto ou subtarefas paralelas independentes com escrita *single-threaded*.
- **Handoffs tipados:** transfira controle entre agentes exclusivamente via contratos tipados com esquema validado, *span* próprio de observabilidade e limite `max_handoff`.
- **Governança externa do loop:** imponha em código fora do modelo `max_turns`, `maxCost`, teto de crédito na chave de API, ferramenta explícita de conclusão (`final_answer`) e detector determinístico de *doom loops* por *fingerprinting* canônico.
- **Execução durável e idempotência:** proteja ferramentas de escrita com *Run Store* / *checkpointing*, *intent ledger* e chaves de idempotência determinísticas; em *timeout*, reconcilie em leitura antes de reenviar.
- **Roteamento híbrido e cache semântico:** antes de chamar modelos de fronteira, aplique *Semantic Caching* no gateway (limiar típico 0,75–0,80) e *Cascade Routing* mantendo conteúdo controlado por usuários externos fora dos sinais do roteador.

## 4. RAG Seguro e Governança MCP (`OWASP LLM/ASI/MCP`)

- **Decisão econômica e Retrieval:** abaixo de ~20K tokens de documentação estática sem ACLs por usuário, prefira *Long Context* com *Prompt Caching*; acima desse patamar ou com permissões diferenciadas, implemente *Hybrid Search* + *Contextual Retrieval* + *Reranking*.
- **Authorization-First Retrieval (`LLM02`/`LLM08`):** aplique filtragem de ACL/tenant **antes** do cálculo de `top-K`, nunca pós-busca; segregue índices por sensibilidade e nunca exponha `ANTHROPIC_API_KEY` ou PII real em prompts, logs ou notebooks.
- **Governança MCP (`MCP03`/`MCP09`/`MCP10`):** fixe versões exatas sem `@latest` ou `npx -y`, mantenha escopo mínimo OAuth 2.1, sanitize logs STDIO e trate descrições/retornos de ferramentas como dado não confiável (`LLM01`/`ASI01`).

## 5. Protocolos, CaMeL, HITL e Avaliação (`pass^k`)

- **Pilha mínima:** priorize **MCP (`2026-07-28`, *stateless*)** com CIMD (sem DCR) e **AG-UI 1.0** para streaming no frontend (com re-sincronização por *snapshot* em quedas de SSE).
- **Separação controle vs. dados (CaMeL):** impeça em código que conteúdo recuperado (RAG, e-mails, retornos MCP) dirija parâmetros sensíveis de ferramentas.
- **HITL graduado por risco:** calibre aprovações (*Inform*, *Guardrailed*, *Recommend*, *Co-pilot/Maker-Checker*) exibindo ferramenta e parâmetros literais, com rejeição por padrão em *timeout*.
- **Avaliação (`pass^k`) e OTel GenAI:** meça `pass^k` tarefa a tarefa avaliando primeiro o *outcome* no ambiente; emita *spans* `invoke_agent`, `plan`, `chat` e `execute_tool` com W3C Trace Context em `_meta` nas chamadas MCP e transforme incidentes em testes de regressão.

## Skills Relacionadas

- Carregue `anthropic-claude-api` para Messages API, Prompt Caching, Adaptive/Extended Thinking, Tool Use e Message Batches API.
- Carregue `openai-responses-api` para Responses API, Agents SDK, cache de prefixo, compactação e validação de ferramentas.
- Carregue `mcp-governance` para auditoria OWASP `MCP03`/`MCP09`/`MCP10`, pinagem exata e higiene STDIO.
- Carregue `secure-rag-design` para arquitetura RAG com *Authorization-First Retrieval*, proveniência e mitigação `LLM01`/`LLM02`/`LLM08`.
- Carregue `chatbot-context-memory` para KV-Cache, Tool Search, Code Mode e memória CoALA/Dreaming.
- Carregue `chatbot-agent-loop` para *workflow* vs. agente, handoffs tipados, *doom loops*, idempotência e roteamento em cascata.
- Carregue `chatbot-protocols-hitl` para MCP `2026-07-28`, AG-UI/A2UI/A2A, isolamento CaMeL e HITL graduado.
- Carregue `chatbot-evals-llmops` para avaliação `pass^k`, evals em 4 camadas, observabilidade OTel GenAI e *eval harness*.
