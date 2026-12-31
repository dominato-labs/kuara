# ADR-0014: Governança MCP Aditiva para a Especificação `2026-07-28`

- Date: 2026-12-31
- Status: Accepted

## Context

- A especificação Model Context Protocol (MCP) `2026-07-28` (AAIF / Linux Foundation) introduziu:
  - descoberta *sessionless* de capacidades via `server/discover` (`SEP-2575`), anterior ao handshake `initialize`, retornando versões suportadas, `capabilities`, `instructions` e identidade do servidor;
  - *Client ID Metadata Documents* (CIMD, `SEP-991`), nos quais o `client_id` é uma URL `https://` que hospeda os metadados JSON do cliente (sinalizado por `client_id_metadata_document_supported: true`), como mecanismo preferencial de registro OAuth 2.1 em substituição ao *Dynamic Client Registration* (DCR, `RFC 7591`);
  - *Multi Round-Trip Requests* (MRTR, `SEP-2322`), modelo *stateless* com `resultType: "input_required"`, `inputRequests`, token opaco `requestState` e retomada via `inputResponses`.
- Servidores baseados nas revisões anteriores continuam coexistindo no ecossistema: as 14 entradas atuais de `harness/mcp-catalog.toml` utilizam `protocol_revision = "2025-03-26"`, e os controles vigentes de segurança do repositório incorporam a revisão `2025-11-25` (`URL Mode Elicitation` `SEP-1036`, proibição de *Form Mode* para segredos/pagamentos e *hash pinning* TOFU `SHA-256` sobre `tools/list`).
- A absorção da revisão `2026-07-28` no Kûara precisa ser estritamente aditiva e retrocompatível, mantendo o runtime `100%` offline e `stdlib-only`, sem enfraquecer sensores nem violar os orçamentos de contexto das regras e skills.
- `scripts/harness/mcp_catalog.py` integra o perímetro anti-tamper monitorado por `harness/baseline.json`; portanto, sua evolução exige justificativa arquitetural explícita e selagem humana posterior da baseline.

## Decision

Adotar de forma estritamente aditiva a governança da especificação MCP `2026-07-28` nas camadas normativa, operacional e de auditoria passiva offline (`stdlib-only`), preservando `100%` dos controles de `2025-11-25` e a validade integral das 14 entradas existentes em `harness/mcp-catalog.toml` (`2025-03-26`).

1. **Camada normativa (`plugin/rules/ai-security.md`):** acrescentar, na seção `MCP03 / MCP09 / MCP10`, diretrizes concisas para:
   - `server/discover` (`SEP-2575`), tratando `instructions`, `capabilities` e metadados *sessionless* como dado não confiável sujeito a injeção (`LLM01` / `MCP03`);
   - preferência por CIMD (`SEP-991`, URL `https://`, `client_id_metadata_document_supported`) com validação anti-SSRF/HTTPS sobre DCR (`RFC 7591`), proibindo DCR sem autorização humana explícita;
   - MRTR `input_required` (`SEP-2322`), exigindo teto explícito de rodadas (`1..10`) contra loops ilimitados (`LLM10`) e consentimento humano explícito (`ASI02`) antes de submeter `inputResponses` sensíveis com `requestState`.
   Todos os invariantes de `2025-11-25` (`URL Mode Elicitation` `SEP-1036`, `elicitation/create` `mode: "url"`, `URLElicitationRequiredError` `-32042`, `notifications/elicitation/complete`, TOFU `SHA-256` em `tools/list`, proibição de `@latest`/`npx -y` e ausência de configuração MCP no plugin) permanecem intactos, respeitando os tetos de bytes (`< 24.000` B por regra e `Hot + Warm <= 48.000` B).

2. **Camada operacional (`plugin/skills/mcp-governance/`):** atualizar `SKILL.md` (mantendo `<= 5.000` B LF e `0` arquivos `.py`) com o checklist executivo dual `2025-11-25 + 2026-07-28` e detalhar métodos, campos, mitigação anti-SSRF de CIMD e limites de MRTR em `references/controles-e-auditoria.md`.

3. **Camada de auditoria passiva offline (`scripts/harness/mcp_catalog.py`):** estender o módulo existente (`100%` offline, `0` chamadas de rede, `0` mutações em disco e `stdlib-only`):
   - **Campos opcionais aditivos no catálogo (`McpServerEntry`):** `discovery_method` (`{"initialize", "server/discover"}`, padrão `"initialize"`), `client_registration` (`{"none", "pre-registered", "cimd", "dcr"}`, padrão `"none"`), `dcr_authorized` (`bool`, padrão `False`), `mrtr_max_rounds` (`int | None` em `1..10`, rejeitando `bool`, padrão `None`) e `require_explicit_consent` (`bool`, padrão `True`). `client_registration = "dcr"` sem `dcr_authorized = true` é rejeitado na validação do catálogo.
   - **Validação estática anti-SSRF em `_is_valid_cimd_url`:** usando apenas `urllib.parse.urlparse` e `ipaddress`, exige esquema `https`, `hostname` não vazio, `path` não vazio e diferente de `/`, ausência de segmentos dot-path (`.` ou `..`), ausência de `fragment` e `userinfo`, e rejeita `localhost`, domínios `.local`/`.internal` e IPs literais privados, loopback, link-local, multicast, reservados ou não especificados.
   - **Governança de protocolo em `_audit_server_protocol_governance`:** acionada tanto por `audit_mcp_configs` quanto por `audit_mcp_metadata`, sinalizando:
     - DCR não autorizado (`client_registration = "dcr"`, `dynamic_client_registration = true` ou presença de `registration_endpoint` sem `client_id_metadata_document_supported = true` nem `dcr_authorized = true`), evitando falso positivo quando `client_registration = "pre-registered"`;
     - URL CIMD inválida em `_is_valid_cimd_url`;
     - MRTR habilitado (`mrtr_enabled` / `input_required` / `capabilities.mrtr`) sem `mrtr_max_rounds` válido (`1..10`) ou com `require_explicit_consent = false`.
   - **Nova função pública offline `audit_mcp_metadata(...)`:** analisa payloads JSON/dict já carregados em memória (`server/discover`, metadados OAuth AS, configuração MRTR e pin TOFU), executa `_audit_server_protocol_governance`, reutiliza `check_untrusted.scan_text` sobre `instructions` (raiz ou `discover.instructions`) para detectar injeção (`mcp03`) e, quando `require_tofu_pin=True`, exige `tools_list_sha256` em formato SHA-256 válido (ou `version_pinning_mode == "remote-tofu-sha256"` com digest válido).

4. **Integridade anti-tamper e fronteira humana:** manter intocados pelo agente `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json`. A atualização da baseline (`uv run python scripts/harness/check_tamper.py --update`) é executada exclusivamente pelo humano após revisão do diff de `scripts/harness/mcp_catalog.py`.

## Consequences

- **Retrocompatibilidade preservada:** as 14 entradas atuais de `harness/mcp-catalog.toml` (`2025-03-26`) e configurações válidas de `2025-11-25` permanecem aceitas sem falsos positivos, incluindo servidores `pre-registered` com `registration_endpoint` declarado.
- **Defesa em profundidade offline:** riscos de `server/discover` (`LLM01`/`MCP03`), DCR sem autorização (`MCP09`), URLs CIMD inseguras/SSRF (`LLM05`/`MCP04`), loops MRTR (`LLM10`) e ausência de consentimento (`ASI02`) passam a ser detectados de forma determinística, sem rede e sem escrita em disco.
- **Custo controlado de integridade:** a alteração em `scripts/harness/mcp_catalog.py` é justificada por este ADR e exige uma única selagem humana de `harness/baseline.json` antes do fechamento do gate completo (`verify.py`). Nenhum outro arquivo protegido pelo anti-tamper ou raiz de recuperação (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`) é alterado.
- **Limites explícitos do escopo estático:** validação SSRF em tempo de execução no fetch real de documentos CIMD pelo Authorization Server OAuth e verificação criptográfica online de `server/discover` não são executadas pelo kit offline do Kûara; permanecem cobertas de forma normativa em `plugin/rules/ai-security.md` e `plugin/skills/mcp-governance/references/controles-e-auditoria.md`.
- **Proibições mantidas:** continua proibido versionar `mcp_config.json`, `.agents/mcp_config.json` ou `.mcp.json` no plugin, remover ou afrouxar controles de `2025-11-25` ou editar `harness/baseline.json` via agente.

### Alternativas consideradas (D1..D5 de `specs/mcp-2026-07/design.md`)

- **D1 — Tornar os campos `2026-07-28` obrigatórios no schema do catálogo:** descartada porque quebraria os 14 servidores existentes (`2025-03-26`) e consumidores `2025-11-25` sem ganho de segurança. Optou-se por campos estritamente opcionais com defaults seguros (`initialize`, `none`, `require_explicit_consent=True`).
- **D2 — Criar novo script separado em `scripts/harness/` para metadados offline:** descartada porque ampliaria desnecessariamente a superfície de arquivos monitorados em `harness/baseline.json`. Optou-se por expor `audit_mcp_metadata(...)` junto à extensão de `audit_mcp_configs(...)` em `scripts/harness/mcp_catalog.py`.
- **D3 — Implementar heurística própria de regex para escanear `instructions` de `server/discover`:** descartada pelo risco de divergência e manutenção dupla. Optou-se por reutilizar `check_untrusted.scan_text` como fonte única de detecção anti-injeção (`LLM01`/`MCP03`).
- **D4 — Permitir rodadas MRTR ilimitadas ou sem validação explícita de teto:** descartada porque expõe o agente a consumo ilimitado (`LLM10`) e auto-aprovação silenciosa (`ASI02`). Optou-se pelo teto determinístico `MAX_MRTR_ROUNDS = 10` e pela rejeição de `require_explicit_consent = false` quando MRTR está ativo.
- **D5 — Editar `harness/baseline.json` pelo agente ou remover `mcp_catalog.py` da baseline:** descartada por violar a fronteira de integridade do harness (`ASI03`) e enfraquecer `check_tamper.py`. Optou-se por registrar este ADR e isolar a selagem humana de `harness/baseline.json` como tarefa dedicada (`- _Executor: humano_`).
