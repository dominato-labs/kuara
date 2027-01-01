---
name: openai-responses-api
description: "Use para a OpenAI Responses API (/v1/responses e /v1/responses/compact), OpenAI Agents SDK, Prompt Caching, Structured Outputs, MCP e migração de Chat Completions ou Assistants API. Não use para Anthropic Messages API nem para configuração local do Codex CLI/IDE."
license: MIT
---

# OpenAI Responses API e Agents SDK

## Quando NÃO usar

- Para Anthropic Messages API, use `anthropic-claude-api`.
- Para configurar o Codex CLI/IDE, use `harness-setup`.

## Escolher a API e o modelo

- Use `POST /v1/responses` para novas integrações que precisam de ferramentas hospedadas, raciocínio entre turnos ou continuidade. Confirme os recursos de cada modelo ao migrar uma integração de Chat Completions.
- A Assistants API foi desligada em 26/08/2026. Migre Threads/Runs para Responses e escolha Conversations API ou estado controlado pela aplicação.
- Escolha o modelo pelo volume e pela complexidade. Comece com `gpt-6-luna` para extração e triagem, `gpt-6.2-sol` para fluxos com ferramentas e `gpt-6.3-astra` para raciocínio profundo quando a tarefa justificar o custo.

## Cache de prefixo no GPT-6.2+

- Coloque o contrato estático e os exemplos na primeira mensagem `developer` de `input`. Coloque dados de usuário e trechos recuperados depois do prefixo estável. No GPT-6.2+, o campo `instructions` de nível superior é anexado após `input` e cobrado sem desconto de cache.
- A partir de 1.024 tokens de prefixo, compare `input_tokens_details.cached_tokens` entre turnos. Use `prompt_cache_options={"mode": "implicit", "ttl": "30m"}` ou `"12h"` quando a taxa de reuso justificar o custo. Mantenha a chave de cache estável e preserve a autorização de dados na aplicação.
- Para ajustar o esforço de raciocínio sem mudar o prefixo em conversas compatíveis, use um item `configuration_update`. O endpoint independente de compactação rejeita históricos que contenham esse item.

## Estado, compactação e formatos

- Use `previous_response_id` para encadear respostas armazenadas. Os tokens anteriores da cadeia continuam tarifados como entrada. Compacte sessões longas com `POST /v1/responses/compact` e reapresente o `output` integral no turno seguinte.
- Em modo stateless ou sob Zero Data Retention (ZDR), envie `store=False` e preserve os itens de raciocínio opacos em `encrypted_content`. Trate a retenção da própria aplicação separadamente. Use `background=True` apenas em fluxos compatíveis com a política de retenção.
- Para Structured Outputs, use `text={"format": {"type": "json_schema", "name": "...", "strict": True, "schema": {...}}}`. Declare campos obrigatórios e `additionalProperties: false` em todos os objetos. Configure timeout e trate recusas ou respostas incompletas antes de aceitar o JSON.

## Agents SDK e segurança

- Valide entradas com guardrails bloqueantes antes do primeiro uso de ferramentas. Configure `RunConfig(run_handoff_input_guardrails=True)` em fluxos compatíveis que validam a entrada de cada agente após transferências. Valide a saída antes de exibir ou persistir dados.
- Use `ToolGuardrailFunctionOutput` para validação de chamadas e resultados de ferramentas locais. Limite nomes com `tool_filter`, tempo de chamada com `client_session_timeout_seconds` e repetição com `max_retry_attempts` em `MCPServerStreamableHttp`.
- `HostedMCPTool` executa no serviço Responses fora dos guardrails locais. Limite as operações no servidor, exija autorização para efeitos externos e trate todo conteúdo de MCP como dado externo.
- Defina `Runner.run(..., max_turns=...)` para limitar a execução e `RunConfig(trace_include_sensitive_data=False)` para reduzir a exposição de dados no tracing.

Consulte [exemplos em Python e fontes oficiais](references/responses-and-agents-sdk.md).
