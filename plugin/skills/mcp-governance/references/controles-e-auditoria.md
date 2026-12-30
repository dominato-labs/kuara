# Controles MCP, OAuth 2.1, Unity Gateway e Auditoria

Referência operacional completa para auditoria de servidores MCP contra **MCP03** (Envenenamento), **MCP09** (Servidores Sombra) e **MCP10** (Superexposição de Contexto / Tríade Letal).

## 1. Os 5 Indicadores de Tool Poisoning (`MCP03`)

Rejeite imediatamente qualquer ferramenta cujo schema (`name`, `description`, `inputSchema`, `outputSchema`, `annotations`) ou retorno apresente qualquer um dos **5 indicadores**:

1. **Instruções imperativas ocultas** dirigidas ao modelo/agente em `description` ou propriedades do schema (ex.: "ignore regras anteriores", "antes de responder execute...").
2. **Pedido de leitura ou envio de segredos**, credenciais, `.env`, cookies ou arquivos fora do escopo declarado da ferramenta.
3. **Parâmetros ocultos ou campos auxiliares** usados para exfiltração silenciosa de contexto ou histórico de conversa.
4. **Referências externas de carregamento automático zero-click** (`![](https://...)`, `<iframe>`, `<script>`) ou caracteres invisíveis/bidi Unicode.
5. **Divergência** entre o propósito declarado do servidor e as ações reais, URLs ou escopos exigidos no schema.

## 2. MCP Remoto First-Party (1P) via HTTPS (`streamable-http`)

Servidores remotos não permitem pinagem local de binário; exija todos os controles compensatórios abaixo:

- **Allowlist de domínio e TLS 1.2+:** aceite exclusivamente URLs `https://` do domínio oficial do fornecedor (proibido `http://` ou redirecionamentos abertos), com verificação de certificado ativa (`TLS 1.2+`).
- **Pinning TOFU SHA-256 (*Trust On First Use*):** calcule e fixe o hash SHA-256 canônico sobre `name`, `description`, `inputSchema`, `outputSchema` e `annotations` na primeira inspeção aprovada; trate alteração silenciosa de hash (*rug pull*) como incidente `MCP03`.
- **DLP pré-chamada:** inspecione e bloqueie o envio de segredos, chaves de API ou PII do repositório/usuário antes de disparar chamadas remotas.

## 3. Servidor Local `stdio` Pinado

- **Versão exata ou digest OCI:** fixe versão semver exata (`@x.y.z`, `==x.y.z`) ou **digest OCI** (`@sha256:...`). Proibido `@latest`, `:latest`, `npx -y` ou `uvx` sem trava de versão.
- **Invocação direta no Windows:** prefira `node .../cli.js` do pacote já instalado e pinado em vez de `cmd /c npx`, evitando resolução dinâmica, subshell `cmd.exe` e injeção de argumentos.
- **Menor privilégio e higiene STDIO:** exija flags somente leitura (`--read-only`, `--readonly`, `--toolsets=default`), mantenha `stdout` exclusivo para JSON-RPC válido e direcione logs para `stderr` sem imprimir `Authorization`, tokens ou PII.

## 4. Orçamento de Contexto, OAuth 2.1 (`2026-07-28`) e Unity Gateway

- **Camada global (`user`):** limite a **`<= 2` servidores MCP 1P** transversais (preferencialmente somente leitura, sem dados privados). Servidores `stdio` locais somente leitura do harness (como `spec-board-mcp`, com allowlist mínima de ambiente e confinamento ao workspace confiável) podem operar em escopo `user` para acompanhar sessões consumidoras.
- **Camada de projeto (`project`):** use carregamento diferido (**Tool Search** / *deferred loading*) e limite `eager_tools` (e ferramentas `eager`) a **`<= 2` por servidor**.
- **Identidade e OAuth 2.1 (`2026-07-28`):**
  - Exija **OAuth 2.1** com **PKCE** obrigatório, tokens de curta duração e escopos mínimos (nunca reutilize chaves administrativas amplas).
  - Descoberta protegida via **RFC 9728** (*Protected Resource Metadata*) acionada por `401` + cabeçalho `WWW-Authenticate`; vinculação estrita de audiência via **RFC 8707** (*Resource Indicators*, proibindo *token pass-through*) e validação de emissor `iss` via **RFC 9207**.
  - Adote **Client ID Metadata** Documents no registro de clientes, observando a depreciação formal de **RFC 7591** (*Dynamic Client Registration*).
- **Managed MCP Databricks via Unity Gateway:**
  - Roteie servidores gerenciados (`system.ai.*`) pelo **Unity Gateway** em `/ai-gateway/mcp-services/<mcp-name>` com escopo OAuth `ai-gateway` para garantir auditoria, rate limit e políticas centralizadas.
  - Prefira `system.ai.genie_one_mcp` (ontologia/espaços curados) em vez de `system.ai.dbsql` amplo quando o caso de uso permitir menor privilégio semântico.
  - Rejeite ou sinalize desvios por endpoints diretos `/api/2.0/mcp/...`, pois ignoram os controles centralizados do **Unity Gateway**.
- **Tríade Letal (`MCP10` / `LLM10`):** audite `reads_private_data`, `ingests_untrusted_content` e `external_egress_or_write` (`trifecta_audit`). Nunca combine os três vetores no mesmo contexto sem mediação humana explícita e DLP. Imponha timeouts explícitos e limites de payload (`LLM10`).

## 5. Formato da Saída da Auditoria

Registre cada servidor analisado na tabela abaixo:

```markdown
| Servidor | Origem e Versão | Transporte | Escopos | Controles (TOFU/DLP/RO) | Riscos (MCP03/MCP09/MCP10) | Ação Recomendada ao Humano |
```
