# Design: Governança MCP Aditiva para a Especificação `2026-07-28` (`mcp-2026-07`)

## Visão Geral e Arquitetura

A atualização aditiva de governança MCP evolui três superfícies complementares do repositório `kuara` sem quebrar consumidores ou servidores nas revisões `2025-03-26` e `2025-11-25`:

1. **Camada normativa sempre carregada (`plugin/rules/ai-security.md`)**: adiciona diretrizes concisas para `server/discover` (`SEP-2575`), CIMD (`SEP-991`) preferencial sobre DCR (`RFC 7591`) e MRTR `input_required` (`SEP-2322`), preservando `100%` dos controles de `2025-11-25` (`URL Mode Elicitation` `SEP-1036` e TOFU `SHA-256`) e o orçamento de bytes (`< 24.000` B por regra, `Hot + Warm <= 48.000` B).
2. **Camada operacional sob demanda (`plugin/skills/mcp-governance/`)**: mantém `SKILL.md` compacto (`<= 5.000` B LF, `0` `.py`) com resumo executivo dual `2025-11-25 + 2026-07-28` e detalha métodos, campos, mitigação anti-SSRF de CIMD e limites de MRTR em `references/controles-e-auditoria.md`.
3. **Camada de auditoria passiva offline (`scripts/harness/mcp_catalog.py`)**: estende o validador do catálogo e o auditor passivo (`stdlib-only`, `0` chamadas de rede, `0` escritas em disco) com campos opcionais `2026-07-28`, checagens de DCR/CIMD/MRTR em `audit_mcp_configs` e a função dedicada `audit_mcp_metadata(...)` para payloads offline de `server/discover`, metadados OAuth AS/CIMD e configuração MRTR/TOFU.

```mermaid
flowchart TD
    A["Especificação MCP 2025-11-25 + 2026-07-28"] --> B["plugin/rules/ai-security.md"]
    A --> C["plugin/skills/mcp-governance/"]
    A --> D["scripts/harness/mcp_catalog.py"]
    D --> E["Catálogo TOML (campos opcionais aditivos)"]
    D --> F["audit_mcp_configs (configs locais passivas)"]
    D --> G["audit_mcp_metadata (payloads offline discover/OAuth/MRTR/TOFU)"]
    G --> H["check_untrusted.scan_text (server/discover instructions)"]
    D --> I["docs/adr/0014 + Selagem Humana de harness/baseline.json"]
```

## Componentes e Contratos Públicos

### 1. `plugin/rules/ai-security.md`

- Na seção `## MCP03 / MCP09 / MCP10: Envenenamento, Shadow MCP e Over-Sharing`, acrescenta três pontos objetivos sem remover nem alterar o sentido dos pontos existentes:
  - **`server/discover` (`MCP 2026-07-28` / `SEP-2575`):** trate `instructions`, `capabilities` e metadados de descoberta *sessionless* como dado não confiável (`LLM01` / `MCP03`), sujeitos aos mesmos filtros anti-injeção de `tools/list`.
  - **CIMD (`SEP-991`) vs. DCR (`RFC 7591`):** prefira *Client ID Metadata Documents* (`client_id` como URL `https://`, sinalizado por `client_id_metadata_document_supported`) com validação anti-SSRF/HTTPS; proíba DCR (`RFC 7591`) sem autorização humana explícita.
  - **MRTR `input_required` (`SEP-2322`):** imponha limite explícito de rodadas (`1..10`) contra loops ilimitados (`LLM10`) e consentimento humano explícito (`ASI02`) antes de devolver `inputResponses` sensíveis com `requestState`, mantendo a proibição de *Form Mode* para credenciais/pagamentos (`SEP-1036`).
- Orçamento: crescimento estimado de ~700 bytes sobre os `5.765` bytes atuais (`~6.500` B, amplamente abaixo de `24.000` B e dentro de `Hot + Warm <= 48.000` B).

### 2. `plugin/skills/mcp-governance/`

- `plugin/skills/mcp-governance/SKILL.md` (`<= 5.000` B LF, atualmente `3.757` B):
  - Atualiza a seção de OAuth 2.1 / Protocolo para cobrir explicitamente `2025-11-25` (`URL Mode Elicitation` `SEP-1036` + TOFU `SHA-256`) e `2026-07-28` (`server/discover` `SEP-2575`, CIMD `SEP-991` sobre DCR `RFC 7591` e MRTR `input_required` `SEP-2322` com teto de rodadas e consentimento `ASI02`).
  - Mantém o cabeçalho, os 5 indicadores de *Tool Poisoning*, `stdio` pinado, Unity Gateway, `trifecta_audit` e o formato de saída da auditoria.
- `plugin/skills/mcp-governance/references/controles-e-auditoria.md`:
  - Adiciona seção dedicada **Checklist Operacional Aditivo (`2025-11-25` + `2026-07-28`)** com:
    - `2025-11-25`: `elicitation/create` (`mode: "url"`), `URLElicitationRequiredError` (`-32042`), `notifications/elicitation/complete`, proibição de *Form Mode* para segredos/pagamentos, TOFU `SHA-256` sobre `tools/list`.
    - `2026-07-28`: `server/discover` (`SEP-2575` — sanitização de `instructions`), CIMD (`SEP-991` — `client_id` HTTPS, `client_id_metadata_document_supported`, controles anti-SSRF no AS, depreciação de DCR `RFC 7591`) e MRTR (`SEP-2322` — `InputRequiredResult`, `resultType: "input_required"`, `inputRequests`, `requestState`, `inputResponses`, limite de rodadas anti-`LLM10` e consentimento humano `ASI02`).

### 3. `scripts/harness/mcp_catalog.py` (Offline, `stdlib-only`)

- **Constantes aditivas:**
  - `DISCOVERY_METHODS = frozenset({"initialize", "server/discover"})`
  - `CLIENT_REGISTRATION_MODES = frozenset({"none", "pre-registered", "cimd", "dcr"})`
  - `MAX_MRTR_ROUNDS = 10`
- **Campos opcionais em `McpServerEntry` (com defaults retrocompatíveis):**
  - `discovery_method: str = "initialize"`
  - `client_registration: str = "none"`
  - `dcr_authorized: bool = False`
  - `mrtr_max_rounds: int | None = None`
  - `require_explicit_consent: bool = True`
- **Validação aditiva no catálogo (`_parse_and_validate_catalog`):**
  - Nenhum campo novo é obrigatório, garantindo `100%` de retrocompatibilidade com `harness/mcp-catalog.toml` (`2025-03-26`) e entradas `2025-11-25`.
  - Quando declarados:
    - `discovery_method` deve estar em `DISCOVERY_METHODS`.
    - `client_registration` deve estar em `CLIENT_REGISTRATION_MODES`.
    - `dcr_authorized` deve ser booleano; se `client_registration == "dcr"` e `not dcr_authorized`, falha de validação exigindo CIMD (`SEP-991`) ou autorização explícita.
    - `mrtr_max_rounds`, se presente, deve ser `int` (não `bool`) em `1 <= mrtr_max_rounds <= MAX_MRTR_ROUNDS`.
    - `require_explicit_consent`, se presente, deve ser `bool`.
- **Auditoria passiva estendida em `audit_mcp_configs`:**
  - Preserva integralmente os achados existentes (`mcp01`, `mcp02`, `mcp04`, `mcp09-info`, `mcp10`, `schema`).
  - Adiciona o helper dedicado `_is_valid_cimd_url(url: object) -> bool` (`stdlib-only`, `urlparse` + `ipaddress`) para conformidade estrita com `SEP-991` e mitigação estática anti-SSRF:
    - exige esquema `https` e `hostname` não vazio;
    - exige `path` não vazio e diferente de `/` (rejeitando raiz vazia), sem segmentos dot-path (`"."` ou `".."`);
    - proíbe `fragment` (`#...`) e `userinfo` (`username`/`password`);
    - rejeita `localhost`, domínios terminados em `.local` ou `.internal`, e endereços IP literais privados, loopback, link-local, multicast, reservados ou não especificados (`ipaddress.ip_address`).
  - Delega a checagem aditiva de cada `srv_cfg` a um helper privado `_audit_server_protocol_governance(srv_cfg, ...)`:
    - **DCR não autorizado (`category="mcp-auth"`, `ok=False`):** detecta `clientRegistration`/`client_registration == "dcr"`, `dynamicClientRegistration`/`dynamic_client_registration is True` ou `registration_endpoint`/`registrationEndpoint` presente quando `client_registration`/`clientRegistration != "pre-registered"`, sem `client_id_metadata_document_supported is True` (`clientIdMetadataDocumentSupported is True`) e sem `dcr_authorized is True` (`dcrAuthorized is True`).
    - **CIMD URL inválida (`category="mcp-auth"`, `ok=False`):** quando `clientRegistration`/`client_registration == "cimd"` (ou existir `client_id_metadata_url`/`clientIdMetadataUrl`), exige que a URL (`client_id`/`clientId` ou `client_id_metadata_url`/`clientIdMetadataUrl`) passe em `_is_valid_cimd_url(...)`.
    - **MRTR sem teto ou sem consentimento (`category="mcp-mrtr"`, `ok=False`):** quando `mrtrEnabled`/`mrtr_enabled`/`inputRequired`/`input_required` estiver ativo (`True`), exige `mrtrMaxRounds`/`mrtr_max_rounds` inteiro estrito (`isinstance(v, int) and not isinstance(v, bool)`) em `1..MAX_MRTR_ROUNDS` e rejeita `requireExplicitConsent`/`require_explicit_consent is False`.
- **Nova API pública offline `audit_mcp_metadata(...)`:**
  ```python
  def audit_mcp_metadata(
      metadata: Mapping[str, object],
      *,
      server_id: str,
      path: str = "<metadata>",
      require_tofu_pin: bool = False,
  ) -> tuple[McpAuditFinding, ...]:
  ```
  - Opera estritamente em memória sobre payloads JSON/dict já carregados offline (ex.: saída capturada de `server/discover`, metadados OAuth AS RFC 8414/9728, metadados de cliente/MRTR e pin TOFU):
    1. Executa `_audit_server_protocol_governance(...)` (DCR, CIMD HTTPS, MRTR `mrtr_max_rounds` e `require_explicit_consent`, inclusive quando `capabilities.mrtr` for truthy).
    2. Inspeciona `instructions` (raiz ou em `discover.instructions`) via `check_untrusted.scan_text(...)`; se houver achado, emite `McpAuditFinding(category="mcp03", ok=False, ...)`.
    3. Quando `require_tofu_pin=True`, exige `tools_list_sha256` casando `SHA256_HEX_RE` (ou `version_pinning_mode == "remote-tofu-sha256"` com digest válido); na ausência, emite `McpAuditFinding(category="mcp03", ok=False, ...)`.

### 4. ADR e Integridade Anti-Tamper

- `docs/adr/0014-mcp-2026-07-additive-governance.md` documenta a absorção aditiva de `2026-07-28`, o motivo da modificação de `scripts/harness/mcp_catalog.py` e a exigência de selagem humana de `harness/baseline.json`.
- O agente nunca edita `harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` nem `.agents/hooks.json`. A execução de `uv run python scripts/harness/check_tamper.py --update` fica isolada em tarefa `- _Executor: humano_`.

## Decisões Arquiteturais

| ID | Data | Decisão | Motivo | Alternativa Descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2026-12-31 | Campos `2026-07-28` em `harness/mcp-catalog.toml` são estritamente opcionais com defaults seguros (`initialize`, `none`, `require_explicit_consent=True`) | Preserva `100%` de retrocompatibilidade com os 14 servidores existentes (`2025-03-26`) e consumidores `2025-11-25` | Tornar campos obrigatórios no schema v1 (quebraria catálogos existentes sem necessidade) |
| D2 | 2026-12-31 | Expor `audit_mcp_metadata(metadata, ...)` além de estender `audit_mcp_configs(...)` em `scripts/harness/mcp_catalog.py` | Permite auditar offline payloads de `server/discover` e metadados OAuth AS/CIMD/MRTR sem abrir rede nem alterar a assinatura de `audit_mcp_configs` | Criar novo script separado em `scripts/harness/` (aumentaria superfície monitorada por `baseline.json` sem ganho) |
| D3 | 2026-12-31 | Reutilizar `check_untrusted.scan_text` para auditar `instructions` de `server/discover` | Mantém fonte única de padrões anti-injeção (`LLM01`/`MCP03`) sem duplicar regexes | Criar heurística paralela ad-hoc em `mcp_catalog.py` (risco de divergência e manutenção dupla) |
| D4 | 2026-12-31 | Impor teto determinístico `MAX_MRTR_ROUNDS = 10` e exigir `require_explicit_consent` não-`False` quando MRTR ativo | Mitiga loops ilimitados (`LLM10`) e auto-aprovação silenciosa (`ASI02`) mantendo flexibilidade para fluxos legítimos de 1–10 rodadas | Permitir rodadas ilimitadas ou teto arbitrário sem validação |
| D5 | 2026-12-31 | Isolar selagem de `harness/baseline.json` como nó `- _Executor: humano_` e registrar `ADR-0014` | Respeita a fronteira de integridade do harness (`ASI03`) sem enfraquecer `check_tamper.py` | Editar `harness/baseline.json` pelo agente ou isentar `mcp_catalog.py` do baseline (proibido) |

## Segurança

| Ameaça (OWASP LLM / ASI / MCP) | Controle Implementado | Gate / Teste que Verifica |
| :--- | :--- | :--- |
| `LLM01` / `ASI01` / `MCP03` (injeção via `server/discover` `instructions` ou *Tool Poisoning*) | Diretriz explícita em `ai-security.md` e `mcp-governance` + varredura de `instructions` com `check_untrusted.scan_text` em `audit_mcp_metadata` | `check_untrusted`, `test_mcp_catalog.py` (payload `server/discover` malicioso), `test_rule_content.py` |
| `LLM02` / `EchoLeak` / `SEP-1036` (vazamento de credenciais em *Form Mode* ou carregamento zero-click) | Preservação integral de `URL Mode Elicitation` (`mode: "url"`, `-32042`, `notifications/elicitation/complete`) e proibição de *Form Mode* para segredos/pagamentos | `test_rule_content.py` (invariantes `2025-11-25`), `check_secrets` |
| `LLM05` / `MCP04` (URL CIMD insegura `http://`, dot-path/fragment/userinfo ou SSRF em descoberta) | Validação estrita `_is_valid_cimd_url` (`https://`, path não vazio sem dot-path, sem fragment/userinfo, bloqueio de `localhost`/IPs privados/loopback/link-local) + recomendação anti-SSRF/allowlist em `ai-security.md` e `mcp-governance` | `test_mcp_catalog.py` (rejeição de CIMD `http://`, raiz `/`, fragment, userinfo, dot-path e loopback/link-local), `check_code_risks` |
| `LLM10` (consumo ilimitado / loop infinito em MRTR `input_required`) | Teto determinístico `1 <= mrtr_max_rounds <= 10` validado no catálogo, em `audit_mcp_configs` e em `audit_mcp_metadata` | `test_mcp_catalog.py` (rejeição de `mrtr_max_rounds` ausente, `<= 0` ou `> 10`) |
| `ASI02` (auto-aprovação silenciosa em MRTR `input_required`) | Regra normativa + rejeição de `require_explicit_consent = false` quando MRTR estiver habilitado | `test_mcp_catalog.py` + `test_rule_content.py` |
| `ASI03` (adulteração dos próprios sensores do harness) | ADR-0014 documentando alteração em `mcp_catalog.py`; agente nunca toca `baseline.json`, `cli.py`, `core.toml` ou `hooks.json`; selagem em nó humano | `check_controls` / `check_tamper.py`, `harness_integrity` |
| `MCP09` (Shadow MCP / DCR não autorizado / `mcp_config.json` no plugin) | Rejeição de DCR (`RFC 7591`) sem CIMD nem `dcr_authorized = true`; proibição contínua de `mcp_config.json` no plugin e `@latest`/`npx -y` | `test_mcp_catalog.py`, `check_structure.py` |
| `MCP10` (Tríade Letal / over-sharing de escopos) | Preservação integral de `compute_trifecta`, `MAX_EAGER_TOOLS = 2` e orçamento de contexto | `test_mcp_catalog.py`, `check_structure.py` |

**Ameaças consideradas e não cobertas neste escopo:**
- **Validação SSRF em tempo de execução no servidor de autorização OAuth (fetch real de documento CIMD):** fora de escopo pois `kuara` é um harness estático/offline e não implementa um Authorization Server OAuth em runtime; mitigada de forma normativa em `ai-security.md` e `mcp-governance/references/controles-e-auditoria.md`.
- **Verificação criptográfica online de `server/discover` em endpoints remotos:** fora de escopo pelo requisito estrito de auditoria `100%` offline (zero rede); coberta pela auditoria passiva de snapshots capturados em disco/memória via `audit_mcp_metadata` e `verify_mcp_schemas`.

## Estratégia de Testes

| Critério | Teste Planejado | Arquivo |
| :--- | :--- | :--- |
| `1.1`, `1.2`, `1.3` | Verificar termos `2026-07-28` (`server/discover`, `SEP-991`, `CIMD`, `SEP-2322`, `input_required`) e invariantes `2025-11-25` (`2025-11-25`, `SEP-1036`, `elicitation/create`, `-32042`, `tools/list`) em `plugin/rules/ai-security.md` + `check_structure.py` para tetos de bytes | `tests/harness/test_rule_content.py` |
| `2.1`, `2.2`, `2.3` | Verificar `mcp-governance/SKILL.md` (`<= 5.000` B LF, `0` `.py`) e `references/controles-e-auditoria.md` cobrindo `2025-11-25` + `2026-07-28` | `tests/harness/test_rule_content.py` |
| `3.1`, `3.2` | Validar retrocompatibilidade de `harness/mcp-catalog.toml` (`2025-03-26`), aceitação de entradas `2025-11-25` e `2026-07-28` com campos opcionais e rejeição de DCR sem `dcr_authorized` ou `mrtr_max_rounds` fora de `1..10` | `tests/harness/test_mcp_catalog.py` |
| `3.3` | Testar `audit_mcp_configs` e `audit_mcp_metadata` offline: `2025-11-25` limpo, DCR não autorizado bloqueado, CIMD `http://` bloqueado, MRTR sem `mrtr_max_rounds` ou com `require_explicit_consent=False` bloqueado, `server/discover` `instructions` com injeção detectado via `check_untrusted`, `require_tofu_pin=True` sem digest bloqueado e zero escrita em disco | `tests/harness/test_mcp_catalog.py` |
| `3.4`, `4.1`, `4.2`, `4.3` | Verificar existência de `docs/adr/0014-mcp-2026-07-additive-governance.md`, `pytest`, `ruff`, `pyright`, `validate_spec`, `check_structure`, `repo-oss-hygiene` e `verify.py` pós-selagem humana | `tests/harness/test_mcp_catalog.py` + sensores CLI |
