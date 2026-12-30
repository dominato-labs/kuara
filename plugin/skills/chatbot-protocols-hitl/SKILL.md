---
name: chatbot-protocols-hitl
license: MIT
description: "Protocolos e segurança para chatbots em produção: MCP stateless 2026-07-28, pilha AG-UI/A2UI/MCP Apps/A2A, riscos OWASP ASI01-ASI10, isolamento CaMeL e HITL graduado por risco. Não use para auditoria de catálogo MCP do ambiente local (use mcp-governance) nem para métricas evals/OTel (use chatbot-evals-llmops)."
---

# Protocolos Modernos (MCP / AG-UI), Segurança CaMeL e HITL

Guia para integrar ferramentas, streaming de frontend e controles de segurança por design em chatbots agênticos, alinhado ao **OWASP Top 10 for Agentic Applications (2026)** e à especificação **MCP `2026-07-28`**.

Consulte tabelas de seleção, detalhes de cabeçalhos e matriz completa em [Protocolos e Isolamento HITL](references/protocolos-e-isolamento-hitl.md).

## Quando NÃO usar

- Para auditar configurações MCP do ambiente de desenvolvimento ou catálogo do harness -> use [mcp-governance](../mcp-governance/SKILL.md).
- Para projetar orquestração de loop/cache ou contexto/memória -> use [chatbot-agent-loop](../chatbot-agent-loop/SKILL.md) ou [chatbot-context-memory](../chatbot-context-memory/SKILL.md).
- Para avaliação `pass^k` e observabilidade OTel GenAI -> use [chatbot-evals-llmops](../chatbot-evals-llmops/SKILL.md).

## 1. Pilha de Protocolos (Mínimo Viável)

- **Base obrigatória:** **MCP (`2026-07-28`)** para ferramentas/dados + **AG-UI 1.0** para streaming SSE/WebSocket, JSON Patch (RFC 6902) e pausas HITL (implemente re-sincronização por *snapshot* e idempotência em aprovações na reconexão SSE).
- **Camadas opcionais sob demanda:** **A2UI** (UI declarativa em catálogo aprovado sem JS remoto), **MCP Apps (SEP-1865)** (widgets em *iframe* isolado com CSP) e **A2A (`v1.0.1+`)** (federação opaca entre agentes externos).

## 2. MCP `2026-07-28` (*Stateless Core*)

Combine com [mcp-governance](../mcp-governance/SKILL.md):

- Elimine `Mcp-Session-Id` e *handshake* `initialize`/`initialized`; negocie capacidades em `_meta` por requisição com `Mcp-Method`, `Mcp-Name` e W3C Trace Context.
- Use MRTR (`InputRequiredResult`) sem coletar senhas em *Form mode*; para tarefas longas use `io.modelcontextprotocol/tasks` com `tasks/get` (sem `tasks/list`).
- Em **OAuth 2.1**, **DCR foi depreciado**: adote **CIMD** validando `iss` (RFC 9207) e audiência (RFC 8707/9728).

## 3. Segurança Agêntica (OWASP ASI01–ASI10) e Padrão CaMeL

- **Padrão CaMeL:** isole **Privileged LLM (P-LLM)** (planejamento simbólico sobre entrada confiável) de **Quarantined LLM (Q-LLM)** (sem ferramentas; extrai apenas esquema tipado de fontes externas), propagando etiquetas de capacidade e validando políticas determinísticas em código antes de qualquer chamada.
- **ASI02–ASI08:** *allowlist* e *pinning* MCP, tokens curtos por tarefa, microVM sem segredos em *env* para *Code Mode*, proveniência/TTL na memória, autenticação mútua e *kill switch* testado.

## 4. HITL Graduado por Risco

Evite fadiga de aprovação (~93% de *rubber-stamping*) classificando ações em 4 níveis: **1. Inform** (*undo* + log), **2. Guardrailed** (tetos impostos em código), **3. Recommend** (cartão com ferramenta literal, parâmetros, evidência e **rejeição em *timeout***) e **4. Co-pilot / Maker-Checker** (dupla aprovação ou bloqueio total). Só promova fluxos de *Recommend* para *Guardrailed* após **>95% de aprovação limpa** sustentada em produção.
