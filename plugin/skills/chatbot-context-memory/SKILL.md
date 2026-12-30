---
name: chatbot-context-memory
license: MIT
description: "Engenharia de contexto e memória para chatbots em produção: KV-Cache hit rate, operações Write/Select/Compress/Isolate, Tool Search, Code Mode, memória CoALA em 4 camadas, invalidação bi-temporal e Dreaming. Não use para orquestração de loops/cache semântico (use chatbot-agent-loop) ou ACL vetorial de RAG (use secure-rag-design)."
---

# Engenharia de Contexto e Memória em Chatbots

Guia operacional para projetar a janela de atenção, o *KV-Cache* e a memória persistente de chatbots agênticos, combinando arquitetura defensiva de contexto e memória virtual.

Consulte tabela CoALA, anti-padrões de prefixo e exemplos completos em [Arquitetura de Memória CoALA](references/arquitetura-memoria-coala.md).

## Quando NÃO usar

- Para projetar loop determinístico, idempotência ou *Cascade Routing* -> use [chatbot-agent-loop](../chatbot-agent-loop/SKILL.md).
- Para controle de acesso ACL pré-`top-K` em bases vetoriais RAG -> use [secure-rag-design](../secure-rag-design/SKILL.md).
- Para protocolos MCP/AG-UI, isolamento CaMeL ou pausas HITL -> use [chatbot-protocols-hitl](../chatbot-protocols-hitl/SKILL.md).

## 1. As 4 Operações de Context Engineering

- **Write:** persista planos (`todo.md`/estado) fora da janela.
- **Select:** injete só o pertinente ao turno via recuperação híbrida ou carregamento sob demanda.
- **Compress:** limpe resultados antigos (*tool result clearing*) e comprima preservando *recall* (extrativo antes de abstrativo).
- **Isolate:** delegue explorações ruidosas a subagentes ou *sandboxes*, retornando resumo destilado (`1.000–2.000` tokens).

## 2. Disciplina de KV-Cache e Atenção

- **Ordem estrita por estabilidade:** (1) Instruções de sistema (*Goldilocks zone*) → (2) JSON de ferramentas (chaves determinísticas) → (3) Base estática → (4) Histórico *append-only* → (5) Variáveis dinâmicas (*timestamps*, IDs) **somente no sufixo**.
- Nunca mute definições de ferramentas no meio da sessão; use mascaramento de *logits* por prefixo ou *Tool Search*.
- Em `> 50` chamadas: reescreva plano curto ao fim contra *lost-in-the-middle*, **mantenha erros acionáveis no contexto** e varie estrutura de observações em lote.

## 3. Escala de Ferramentas (>10–15 Tools ou >10K Tokens)

- Ative **Tool Search** (`defer_loading: true`, 3–5 ferramentas frequentes + busca), anexe `input_examples` (1–5 exemplos) e use **Code Mode** em microVM isolada (zero segredos em `env`, *egress allowlist*) para agregações intermediárias.

## 4. Memória CoALA (4 Camadas) e *Dreaming*

Separe **Working (Core)** (`<= 25 KB / 200` linhas), **Episódica** (TTL por usuário/sessão), **Semântica** (**Mem0** B2C ou **Zep/Graphiti** bi-temporal B2B) e **Procedimental** (*skills*/*Letta*). Execute consolidação offline (**Dreaming**) com teto de tamanho e validação de recuperação superior antes de promover.
