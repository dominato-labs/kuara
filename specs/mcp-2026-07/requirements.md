# Requisitos: Governança MCP Aditiva para a Especificação `2026-07-28` (`mcp-2026-07`)

## Introdução

A especificação Model Context Protocol (MCP) `2026-07-28` (AAIF / Linux Foundation) introduziu a descoberta *sessionless* de capacidades (`server/discover`, SEP-2575), *Client ID Metadata Documents* (CIMD, SEP-991) como mecanismo preferencial de registro de cliente sobre *Dynamic Client Registration* (DCR, RFC 7591) e *Multi Round-Trip Requests* (MRTR, SEP-2322, `resultType: "input_required"`).

Como servidores baseados nas revisões `2025-03-26` e `2025-11-25` continuam coexistindo no ecossistema, a absorção no Kûara (issue `dominato-labs/kuara#32`) deve ser estritamente **aditiva e retrocompatível**, preservando integralmente os controles vigentes de `2025-11-25` (`URL Mode Elicitation` SEP-1036, proibição de *Form Mode* para credenciais e *hash pinning* TOFU SHA-256 sobre `tools/list`).

## Glossário

- **`server/discover` (SEP-2575)**: Método JSON-RPC *sessionless* anterior ao handshake `initialize` que retorna versões de protocolo suportadas, `capabilities`, `instructions` e identidade do servidor.
- **CIMD (SEP-991 — *Client ID Metadata Documents*)**: Mecanismo de registro de clientes OAuth 2.1 em que o `client_id` é uma URL `https://` hospedando o documento JSON de metadados do cliente; sinalizado no Authorization Server Metadata via `client_id_metadata_document_supported: true`.
- **DCR (RFC 7591 — *Dynamic Client Registration*)**: Registro dinâmico legado com estado no servidor de autorização, formalmente depreciado em favor de CIMD na revisão `2026-07-28`.
- **MRTR (SEP-2322 — *Multi Round-Trip Requests*)**: Modelo *stateless* de interação em múltiplas rodadas no qual o servidor retorna `InputRequiredResult` (`resultType: "input_required"`, `inputRequests`, token opaco `requestState`) e o cliente retoma a chamada enviando `inputResponses` junto do `requestState` intacto.
- **`URL Mode Elicitation` (SEP-1036)**: Fluxo da revisão `2025-11-25` (`elicitation/create` com `mode: "url"`, erro `URLElicitationRequiredError` código `-32042` e `notifications/elicitation/complete`) que mantém senhas, tokens, OAuth e pagamentos fora do contexto do modelo.
- **TOFU SHA-256 (*Trust On First Use*)**: Fixação do digest `SHA-256` canônico sobre o catálogo `tools/list` (`name`, `description`, `inputSchema`, `outputSchema`, `annotations`) para detectar alterações silenciosas (*rug pull* / `MCP03`).

## Requisitos

### Requisito 1: Evolução Aditiva de `plugin/rules/ai-security.md` (`2025-11-25` + `2026-07-28`)

**História:** Como mantenedor de repositórios protegidos pelo Kûara, quero que `plugin/rules/ai-security.md` incorpore as salvaguardas da revisão MCP `2026-07-28` sem remover os controles de `2025-11-25`, para proteger agentes contra riscos de descoberta *sessionless*, registro DCR inseguro e loops MRTR mantendo compatibilidade com servidores existentes.

#### Critérios de Aceite

1. O arquivo `plugin/rules/ai-security.md` DEVE documentar, na seção `MCP03 / MCP09 / MCP10`:
   - `server/discover` (`SEP-2575`), tratando `instructions` e metadados de descoberta como dado não confiável sujeito a injeção (`LLM01` / `MCP03`);
   - preferência explícita por **CIMD (`SEP-991`)** via URL `https://` (`client_id_metadata_document_supported`) sobre **DCR (`RFC 7591`)**, proibindo DCR sem autorização humana explícita e exigindo validação anti-SSRF/HTTPS;
   - salvaguardas para **MRTR `input_required` (`SEP-2322`)** (`InputRequiredResult`, `inputRequests`, `requestState`, `inputResponses`): limite explícito de rodadas contra loops ilimitados (`LLM10`) e consentimento humano explícito (`ASI02`) antes de submeter respostas sensíveis.
2. O arquivo `plugin/rules/ai-security.md` DEVE preservar `100%` dos invariantes vigentes de `2025-11-25` e de governança MCP: `URL Mode Elicitation` (`SEP-1036`), proibição de *Form Mode* para senhas, API keys, OAuth, tokens ou pagamentos, `elicitation/create` com `mode: "url"`, `URLElicitationRequiredError` (`-32042`), `notifications/elicitation/complete`, *hash pinning* `SHA-256` sobre `tools/list`, proibição de `@latest`/`npx -y` e proibição de configuração MCP no plugin.
3. O arquivo `plugin/rules/ai-security.md` DEVE permanecer estritamente abaixo de `24.000` bytes e dentro do orçamento combinado `Hot + Warm <= 48.000` bytes validado por `scripts/harness/check_structure.py`.

### Requisito 2: Evolução Aditiva da Skill `plugin/skills/mcp-governance/`

**História:** Como auditor ou engenheiro revisando integrações MCP, quero um checklist operacional unificado `2025-11-25 + 2026-07-28` na skill `mcp-governance`, para avaliar servidores das duas revisões sem lacunas de segurança nem violação do orçamento de tokens da skill.

#### Critérios de Aceite

1. O arquivo `plugin/skills/mcp-governance/SKILL.md` DEVE documentar o checklist operacional aditivo cobrindo `server/discover` (`SEP-2575`), CIMD (`SEP-991`) preferencial sobre DCR (`RFC 7591`), MRTR `input_required` (`SEP-2322`, limite de rodadas e consentimento humano `ASI02`), preservando `URL Mode Elicitation` (`SEP-1036`), TOFU `SHA-256`, os 5 indicadores de *Tool Poisoning*, `stdio` pinado, Unity Gateway e `trifecta_audit`.
2. O arquivo `plugin/skills/mcp-governance/SKILL.md` DEVE permanecer com `<= 5.000` bytes LF e o diretório `plugin/skills/mcp-governance/` DEVE manter `0` arquivos `.py`, delegando o detalhamento normativo para `plugin/skills/mcp-governance/references/controles-e-auditoria.md`.
3. O arquivo `plugin/skills/mcp-governance/references/controles-e-auditoria.md` DEVE detalhar os nomes exatos de métodos e campos de `2026-07-28` (`server/discover`, `client_id_metadata_document_supported`, `resultType: "input_required"`, `inputRequests`, `requestState`, `inputResponses`), os controles de `2025-11-25` (`elicitation/create` `mode: "url"`, `-32042`, `notifications/elicitation/complete`, TOFU `SHA-256`) e o checklist comparativo de auditoria para servidores `2025-11-25` e `2026-07-28`.

### Requisito 3: Auditoria Passiva Offline Aditiva em `scripts/harness/mcp_catalog.py`

**História:** Como operador de segurança do harness, quero que `scripts/harness/mcp_catalog.py` valide metadados aditivos de `2026-07-28` (`server/discover`, CIMD vs. DCR, MRTR) de forma `100%` offline e retrocompatível, para sinalizar configurações inseguras sem quebrar catálogos ou clientes `2025-03-26` / `2025-11-25`.

#### Critérios de Aceite

1. O módulo `scripts/harness/mcp_catalog.py` DEVE permanecer `100%` `stdlib-only`, passivo e offline (`0` chamadas de rede, `0` mutações em disco) e aceitar aditivamente entradas do catálogo em `2025-03-26`, `2025-11-25` e `2026-07-28`, preservando validade integral das 14 entradas existentes em `harness/mcp-catalog.toml`.
2. QUANDO uma entrada de `harness/mcp-catalog.toml` declarar os campos opcionais aditivos de `2026-07-28` (`discovery_method` em `{"initialize", "server/discover"}`, `client_registration` em `{"none", "pre-registered", "cimd", "dcr"}`, `mrtr_max_rounds` inteiro em `1..10`, `require_explicit_consent` booleano), o validador DEVE aceitar valores válidos e rejeitar valores fora do domínio, além de rejeitar `client_registration = "dcr"` quando `dcr_authorized` não estiver explicitamente definido como `true`.
3. QUANDO `audit_mcp_configs` ou a função passiva offline de auditoria de metadados (`audit_mcp_metadata`) inspecionar configurações ou metadados MCP no padrão `2025-11-25` ou `2026-07-28`, o validador DEVE:
   - aceitar configurações `2025-11-25` válidas sem falsos positivos;
   - sinalizar (`ok=False`) uso de DCR (`registration_endpoint`, `client_registration = "dcr"` ou `dynamic_client_registration = true`) sem `client_id_metadata_document_supported = true` e sem autorização explícita (`dcr_authorized = true`);
   - sinalizar (`ok=False`) `client_id` CIMD que não seja URL `https://` válida;
   - sinalizar (`ok=False`) habilitação de MRTR (`input_required` / `mrtr_enabled`) com ausência de `mrtr_max_rounds` válido (`1..10`) ou com `require_explicit_consent = false`;
   - sinalizar (`ok=False`) ausência de *hash pinning* TOFU (`tools_list_sha256` / `remote-tofu-sha256`) em metadados de servidor remoto quando o modo estrito estiver ativo, ou padrões suspeitos de injeção (`check_untrusted`) em `instructions` de `server/discover`.
4. A alteração em `scripts/harness/mcp_catalog.py` DEVE ser registrada em ADR dedicado (`docs/adr/0014-mcp-2026-07-additive-governance.md`), mantendo intocados pelo agente `harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, com a selagem de `harness/baseline.json` (`check_tamper.py --update`) isolada como tarefa humana (`- _Executor: humano_`).

### Requisito 4: Testes Determinísticos Offline e Integridade dos Gates

**História:** Como mantenedor do Kûara, quero cobertura determinística offline de todos os critérios `2025-11-25` e `2026-07-28`, para prevenir regressões na governança MCP e garantir todos os sensores verdes.

#### Critérios de Aceite

1. A suíte `tests/harness/test_rule_content.py` DEVE verificar a presença dos termos normativos `2026-07-28` (`server/discover`, `SEP-991`, `CIMD`, `SEP-2322`, `input_required`) e a preservação dos termos `2025-11-25` (`2025-11-25`, `SEP-1036`, `elicitation/create`, `-32042`, `tools/list`) em `plugin/rules/ai-security.md` e `plugin/skills/mcp-governance/`, além do teto `<= 5.000` bytes LF de `SKILL.md`.
2. A suíte `tests/harness/test_mcp_catalog.py` DEVE incluir testes determinísticos offline (`tmp_path`, sem rede real, sem relógio real, sem `sleep`, sem `skip`) cobrindo: retrocompatibilidade `2025-03-26`/`2025-11-25`, campos aditivos `2026-07-28` no catálogo, rejeição de DCR não autorizado, validação de CIMD HTTPS, limites/consentimento MRTR (`input_required`), auditoria de `server/discover` (`instructions` malicioso via `check_untrusted`) e ausência de mutação em disco.
3. Os sensores `ruff`, `pyright` (strict), `pytest`, `check_secrets`, `check_untrusted`, `check_code_risks`, `validate_spec`, `check_structure` e `repo-oss-hygiene` DEVEM concluir com código `0`, e `uv run python scripts/harness/verify.py` completo DEVE concluir com `ALL GATES PASSED` (`exit 0`) após a selagem humana de `harness/baseline.json` (e atualização de release pós-fila).

## Fora de Escopo

- Criar, versionar ou modificar `mcp_config.json`, `.agents/mcp_config.json` ou `.mcp.json` (proibido pelo contrato do plugin e `MCP09`).
- Remover ou afrouxar qualquer controle de `2025-11-25` (`URL Mode Elicitation` SEP-1036, TOFU `SHA-256`, proibição de `@latest`/`npx -y`).
- Alterar `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou editar `harness/baseline.json` via agente.
- Realizar chamadas de rede reais nos testes ou na auditoria passiva.
- Executar bump de versão, `CHANGELOG.md`, regeneração do catálogo público ou abertura de Pull Request antes da liberação da fila de `critical_paths` (issue `#23`).
