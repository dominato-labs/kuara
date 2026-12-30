# Design: Onda P2-A — Reorganização dos 16 Packs em 3 Camadas, Desacoplamento MCP-03 e Pinning TOFU MCP-02

## Visão Geral

O **Kûara** (`kuara`) organiza atualmente 16 packs no mesmo diretório `harness/packs/`, mistura packs agnósticos de tecnologia com packs específicos de vendor e políticas transversais, apresenta falsos positivos e falsos negativos nas heurísticas de `catalog.py`, associa servidores MCP de fornecedores específicos a packs neutros (`MCP-03`) e declara `version_pinning_mode = "remote-tofu-sha256"` para 7 servidores `streamable-http` sem snapshot SHA-256 gravado em disco (`MCP-02`).

Este design atende integralmente aos **Requisitos 1 a 9** (`1.1..9.4`) de `specs/wave-p2a-packs-3layers-mcp02/requirements.md`, respeitando as restrições estruturais do repositório:

- Runtime `stdlib-only` em Python `>= 3.11` (`[project] dependencies = []`), sem imports de terceiros em `scripts/harness/` nem nos scripts dos packs/policies.
- Preservação integral de `52` skills em PT-BR, `10` guardas *fail-closed* e `4` hooks.
- Governança humana estrita: `0` edições por agente em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json` (atualizado exclusivamente pelo humano na única fatia `- _Executor: humano_` via `check_tamper.py --update`).
- Compatibilidade retroativa completa para consumidores Thin-Repo e `--vendored`, incluindo aliases legados (`ai-engineering`, `chatbot-agents`, `research-guard`, `release-craft`) e projeção transparente dos packs de contribuição.

## Arquitetura

```mermaid
flowchart TD
  Cfg["harness.toml / .harness/config.toml<br/>[packs] + [policies]"] --> Loader["scripts/harness/config.py<br/>resolve_pack_dir + PACK_ALIASES + PoliciesConfig"]
  Loader --> L1["Camada 1: Core Packs (10)<br/>harness/packs/&lt;name&gt;/pack.toml"]
  Loader --> L2["Camada 2: Policies (2)<br/>harness/policies/&lt;policy&gt;/policy.toml"]
  Loader --> L3["Camada 3: Contrib Packs (3)<br/>harness/packs-contrib/&lt;name&gt;/pack.toml"]

  Catalog["scripts/harness/catalog.py<br/>recommend + detect_node_package_manager"] --> L1
  Catalog --> L3

  Init["scripts/harness/init.py<br/>Thin-Repo e --vendored"] --> ConsumerPacks[".harness/packs/&lt;name&gt;/"]
  Init --> ConsumerPolicies[".harness/policies/&lt;policy&gt;/"]

  Verify["scripts/harness/verify.py<br/>_resolve_external_token"] --> L1
  Verify --> L2
  Verify --> L3

  McpCat["scripts/harness/mcp_catalog.py<br/>verify_mcp_schemas + compute_tools_list_sha256"] --> Lockfile["harness/mcp-schemas.lock.json<br/>ou .harness/mcp-schemas.lock.json"]
  Doctor["scripts/harness/doctor.py<br/>--verify-mcp-schemas"] --> McpCat
```

### Mapa de Componentes no Repositório

| Camada / Área | Caminho no repositório | Responsabilidade |
| :--- | :--- | :--- |
| Camada 1 — Core Packs (10) | `harness/packs/{python,node,web-ui,web-bff,terraform,data-engineering,data-contracts,api-contracts,ai-agents,github}/` | Packs oficiais agnósticos de vendor, com regras, skills e gates `stdlib-only`. |
| Camada 2 — Policies (2) | `harness/policies/{research,release}/` | Políticas declarativas opt-in ativadas por `[policies.research]` e `[policies.release]` (ou aliases legados), com `0` bytes `always_on` quando inativas. |
| Camada 3 — Contrib Packs (3) | `harness/packs-contrib/{azure-cloud,databricks,bi-pbip}/` | Packs especializados de vendor, empacotados no `.whl`/sdist via `TREE_ALLOWLIST = ("harness", "plugin")` sem alterar `_build_backend.py`. |
| Configuração e Resolução | `scripts/harness/config.py` | Schema de `[policies]`, constantes de camadas (`CORE_PACKS`, `CONTRIB_PACKS`, `POLICY_NAMES`, `PACK_ALIASES`) e `resolve_pack_dir()`. |
| Catálogo e Heurísticas | `scripts/harness/catalog.py`, `harness/catalog.toml` | Recomendação read-only sem falsos positivos/negativos e `detect_node_package_manager()`. |
| Projeção e Execução | `scripts/harness/init.py`, `scripts/harness/verify.py`, `scripts/harness/check_structure.py`, `scripts/harness/_guards_integrity.py` | Projeção Thin-Repo/`--vendored`, resolução de caminhos externos em gates, validação estrutural/leaks nas 3 camadas e proteção anti-tamper de `.harness/policies` e `.claude/rules/policies`. |
| Gates de Stack e Release | `harness/packs/node/scripts/run_node_gate.py`, `harness/packs/web-bff/scripts/check_bff_security.py`, `harness/policies/release/scripts/check_changelog.py` | Runner multi-lockfile para `node`, gate AST `stdlib-only` de segurança BFF (`bff-security`) e atualização de `_MINOR_ADDED_PREFIXES`/`_PRODUCT_SURFACE_PREFIXES` para cobrir `harness/packs-contrib/` e `harness/policies/`. |
| Catálogo e TOFU MCP | `harness/mcp-catalog.toml`, `scripts/harness/mcp_catalog.py`, `scripts/harness/doctor.py` | Classificação honesta `remote-https-unpinned` vs `remote-tofu-sha256` e verificação determinística via `--verify-mcp-schemas`. |
| Dogfooding e Governança | `harness.toml`, `docs/adr/0007-packs-3layers-policies-and-mcp-tofu.md`, `README.md`, `docs/CATALOG.md`, `CHANGELOG.md` | Atualização dos gates de release do Kûara, ADR da onda, documentação e bump sincronizado para `0.5.0`. |

## Componentes e Contratos

| Componente | Interface pública (assinatura, entradas, saídas, erros) | Requisitos |
| :--- | :--- | :--- |
| `scripts/harness/config.py` | `CORE_PACKS: frozenset[str]` (10 itens), `CONTRIB_PACKS: frozenset[str]` (3 itens), `POLICY_NAMES: frozenset[str]` (`{"research", "release"}`), `PACK_ALIASES: Mapping[str, str]`, `PoliciesConfig(research: bool = False, release: bool = False)`. `Layout` ganha `packs_contrib_rel: Path` e `policies_rel: Path`. `resolve_pack_dir(root: Path, name: str, layout: Layout \| None = None) -> Path`: resolve Core, Contrib ou Policy (via alias ou nome canônico); lança `ConfigError` se desconhecido ou inexistente. `load_config(...)` aceita `[policies]` em `TOP_LEVEL_KEYS`, resolve aliases legados e deduplica `ai-engineering` + `chatbot-agents` em `("ai-agents",)`. | 4.1, 4.3, 5.1, 5.3, 5.4, 5.5, 6.1 |
| `scripts/harness/catalog.py` | `detect_node_package_manager(root: Path) -> Literal["pnpm", "yarn", "bun", "npm"]`: ordem determinística `pnpm-lock.yaml` -> `yarn.lock` -> `bun.lock`/`bun.lockb` -> `package-lock.json`/`npm`. `recommend(target: Path, ...) -> Recommendation`: corrige heurísticas de `python` (exige manifesto incluindo `poetry.lock`/`Pipfile`), `web-ui` (Angular + `.html`/`.jsx` fora de `src/`/`app/`), `web-bff` (independente de `web-ui`), `terraform` (`*.tofu`), `data-engineering` (sem `databricks*`), `data-contracts` (exige marcador ODCS em YAML), `ai-agents` (novos SDKs de IA), `azure-cloud` (remove `"fabric"` genérico, inclui `microsoft/fabric`, `fabric_workspace`, `fabric-cicd`, `azurerm`, `azuread`, `azapi`, `azure/login`) e não auto-recomenda `research`/`release`. | 1.1, 1.2, 2.1, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 4.2, 5.2, 6.2, 6.3 |
| `scripts/harness/init.py` | Aceita `--packs` com nomes Core, Contrib e aliases legados (`ai-engineering`, `chatbot-agents`, `research-guard`, `release-craft`) e preserva/gera `[policies.research]` / `[policies.release]` em `.harness/config.toml` ou `harness.toml`. Projeta packs Core e Contrib em `.harness/packs/<name>/` (mantendo cobertura de `_guards_integrity.py`) e policies ativas em `.harness/policies/<policy>/`. Quando `[policies.research]` inativo, não projeta `research-policy.md`. | 4.3, 5.1, 5.3, 5.4, 5.5, 6.1 |
| `scripts/harness/verify.py` | `_resolve_external_token(token: str, harness_root: Path, ...) -> str`: além de `harness/packs/` e `.harness/packs/`, redireciona tokens iniciados por `harness/packs-contrib/`, `harness/policies/` e `.harness/policies/` para `harness_root` em modo Thin-Repo, mantendo segurança de caminho contido na raiz. | 5.1, 5.4, 5.5, 6.1 |
| `scripts/harness/check_structure.py` | `check_packs(root: Path)` valida os 3 diretórios (`harness/packs/`, `harness/packs-contrib/`, `harness/policies/`), exige `pack.toml` (Camadas 1 e 3) e `policy.toml` (Camada 2), zero duplicação de skills em `ai-agents` e integridade das `52` skills. `check_leaks(root: Path)` varre também `harness/packs-contrib/**/*.{md,toml}` e `harness/policies/**/*.{md,toml}`. | 4.1, 5.1, 6.1, 9.1 |
| `scripts/harness/_guards_integrity.py` | Expande o perímetro de proteção (`privileged_config` / `harness_integrity`, `L114-116`, `L301-303`, `L821-835`) para bloquear escrita e mutação shell em `.harness/policies` e `.claude/rules/policies` em repositórios consumidores, em paridade com `.harness/packs` e `.claude/rules/packs`. | 5.1, 5.4, 5.5, 9.1, 9.2 |
| `harness/policies/release/scripts/check_changelog.py` | Atualiza `_MINOR_ADDED_PREFIXES` e `_PRODUCT_SURFACE_PREFIXES` (`:70-71`) para incluir `"harness/packs-contrib/"` e `"harness/policies/"` além de `"harness/packs/"`, garantindo que adições/alterações nas Camadas 2 e 3 continuem acionando o gate `release-version-bump`. | 5.5, 6.1, 9.3 |
| `harness/packs/node/scripts/run_node_gate.py` | CLI `python harness/packs/node/scripts/run_node_gate.py <lint\|typecheck\|test\|audit> [--root PATH]`. Detecta lockfile (`pnpm`, `yarn`, `bun`, `npm`). Para `lint`/`typecheck`/`test`, verifica `package.json["scripts"]`; se ausente, imprime `[node-gate] SKIP: script '<name>' not declared in package.json` e retorna `0`. Para `audit`, executa `<pm> audit --audit-level=high` (`yarn audit --level high`; em `bun` sem suporte retorna `0` com aviso). Nunca usa `shell=True`; sempre passa `argv` em lista e `timeout`. | 2.1, 2.2 |
| `harness/packs/web-bff/scripts/check_bff_security.py` | CLI `python harness/packs/web-bff/scripts/check_bff_security.py [--root PATH]`. Gate `bff-security` (`group = "stack"`, `fast = true`, `timeout = 60`). Analisa `.py` via `ast.parse` e `.js/.ts/.jsx/.tsx/.mjs/.cjs` via análise estruturada `stdlib-only` (ignorando comentários, `node_modules`, `.venv`, `tests/fixtures`). Regras: `BFF-COOKIE-PREFIX`, `BFF-COOKIE-FLAGS`, `BFF-CSRF-DISABLED`, `BFF-JWT-STORAGE`. Retorna `0` quando conforme ou sem superfície BFF; retorna `1` com `arquivo:linha [REGRA] mensagem` em violação. | 2.5 |
| `scripts/harness/mcp_catalog.py` | Adiciona `"remote-https-unpinned"` a `PINNING_MODES`. Expõe `compute_tools_list_sha256(payload: Mapping[str, object]) -> str` (JSON canônico `sort_keys=True, separators=(",", ":"), ensure_ascii=False` + SHA-256 hex lowercase), `load_mcp_schemas_lock(root: Path, lock_path: Path \| None = None) -> McpSchemasLock` (*fail-closed*: rejeita symlinks, escape de `root`, arquivo `> 1 MiB` e hex inválido) e `verify_mcp_schemas(root: Path, *, catalog: McpCatalog, lock_path: Path \| None = None, payloads_dir: Path \| None = None, include_user: bool = False) -> tuple[McpSchemaVerificationResult, ...]`. | 7.1, 7.2, 7.3, 8.1, 8.2, 8.3, 8.4 |
| `scripts/harness/doctor.py` | Adiciona flags `--verify-mcp-schemas` (`action="store_true"`) e `--mcp-payloads-dir PATH` (opcional, leitura local determinística de `<server_id>.tools.json`). Emite checks por servidor remoto reportando `remote-https-unpinned` ou `remote-tofu-sha256`; em caso de `drift` (ou lockfile corrompido/inseguro), imprime `server_id`, `expected_sha256` e `observed_sha256` e encerra com código `1`. Repasse via `kuara doctor --verify-mcp-schemas` já suportado por `src/kuara/cli.py:135-145` e `scripts/harness/cli.py:531-534`. | 8.1, 8.2, 8.3, 8.4, 9.2 |

## Modelo de Dados

### 1. Seção `[policies]` em `harness.toml` / `.harness/config.toml`

```toml
[policies.research]
enabled = false

[policies.release]
enabled = false
```

```python
@dataclass(frozen=True, slots=True)
class PoliciesConfig:
    research: bool = False
    release: bool = False
```

- `TOP_LEVEL_KEYS` inclui `"policies"`.
- `POLICIES_KEYS = frozenset({"research", "release"})`; cada subseção aceita exclusivamente `{"enabled"}` do tipo `bool` (padrão `False`).
- `HarnessConfig` inclui `policies: PoliciesConfig = PoliciesConfig()`.
- Aliases em `[packs].enabled`:
  - `"ai-engineering"` ou `"chatbot-agents"` -> normalizado e deduplicado para `"ai-agents"`.
  - `"research-guard"` -> ativa `policies.research = True` (sem duplicar na lista de packs Core/Contrib).
  - `"release-craft"` -> ativa `policies.release = True`.

### 2. Manifesto de Policy (`harness/policies/<policy>/policy.toml`)

Usa o mesmo schema estrutural validado de `pack.toml` (`[policy]` ou `[pack]` com `name`, `description`, `rules`, `skills`, `agents`, `recommended_mcps`, mais `[[gates]]` e `[[hooks]]`), permitindo reuso direto dos parsers de `Gate` e `Hook` em `config.py` sem duplicação de código:

- `harness/policies/research/policy.toml`: declara `rules = ["research-policy.md"]` e hook `research_guard.py`.
- `harness/policies/release/policy.toml`: declara `rules = ["release-craft.md"]`, `skills = ["conventional-commits-pr", "changelog-patch-notes"]` e os 2 gates `changelog-sanity` e `version-bump` apontando para `harness/policies/release/scripts/check_changelog.py`.

### 3. Lockfile TOFU de Schemas MCP (`harness/mcp-schemas.lock.json` / `.harness/mcp-schemas.lock.json`)

```json
{
  "schema_version": 1,
  "servers": {
    "github-mcp": {
      "endpoint": "https://api.githubcopilot.com/mcp/",
      "tools_list_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "pinned_at": "2026-12-30",
      "tools_count": 12
    }
  }
}
```

```python
@dataclass(frozen=True, slots=True)
class McpSchemaPin:
    server_id: str
    endpoint: str
    tools_list_sha256: str  # ^[0-9a-f]{64}$
    pinned_at: str  # ^\d{4}-\d{2}-\d{2}$
    tools_count: int  # >= 0


@dataclass(frozen=True, slots=True)
class McpSchemaVerificationResult:
    server_id: str
    classification: Literal["remote-tofu-sha256", "remote-https-unpinned"]
    status: Literal["verified", "unpinned", "drift", "invalid_lock"]
    expected_sha256: str | None
    observed_sha256: str | None
    detail: str
```

### 4. Regras de Diagnóstico do Gate `bff-security`

| Código | Condição detectada | Ação |
| :--- | :--- | :--- |
| `BFF-COOKIE-PREFIX` | Cookie com nome indicando sessão/auth (`session`, `sid`, `auth`, `token`, `access_token`, `refresh_token`, case-insensitive) definido sem prefixo `__Host-`. | Falha (`exit 1`) com `arquivo:linha [BFF-COOKIE-PREFIX]`. |
| `BFF-COOKIE-FLAGS` | Chamada `set_cookie` / `res.cookie` / `cookies.set` com `httponly=False`/`httpOnly: false`, `secure=False`/`secure: false`, omissão de `httponly` ou `secure`, ou `samesite="none"` sem `secure=True`. | Falha (`exit 1`) com `arquivo:linha [BFF-COOKIE-FLAGS]`. |
| `BFF-CSRF-DISABLED` | Decorador/chamada `@csrf_exempt`/`csrf_exempt(...)`, atribuição `WTF_CSRF_ENABLED = False`, ou opção explícita `csrf: false`. | Falha (`exit 1`) com `arquivo:linha [BFF-CSRF-DISABLED]`. |
| `BFF-JWT-STORAGE` | `localStorage.setItem` ou `sessionStorage.setItem` gravando chave correspondente a `token`, `jwt`, `access_token`, `refresh_token` ou `id_token`. | Falha (`exit 1`) com `arquivo:linha [BFF-JWT-STORAGE]`. |

## Tratamento de Erros

| Cenário de falha | Sinalização | Comportamento e higiene |
| :--- | :--- | :--- |
| Chave desconhecida em `[policies]` ou tipo diferente de `bool` em `enabled` | `ConfigError` (`exit 1` na CLI) | Mensagem objetiva citando apenas caminho relativo e nome da chave; nunca imprime valores de variáveis de ambiente. |
| Pack inexistente em `[packs].enabled` ou `--packs` | `ConfigError` (`exit 1`) | Lista apenas os identificadores válidos (Core, Contrib e aliases conhecidos). |
| Lockfile MCP ausente durante `--verify-mcp-schemas` | `status = "unpinned"`, `classification = "remote-https-unpinned"`, `exit 0` | Reporta explicitamente que os servidores remotos não possuem pin TOFU em disco, sem falso positivo de erro nem falsa garantia `remote-tofu-sha256`. |
| Lockfile MCP é symlink, escapa de `root`, excede `1 MiB`, JSON inválido ou SHA-256 malformado | `McpCatalogError` / `status = "invalid_lock"`, `exit 1` | Falha fechada (*fail-closed*) sem seguir symlinks nem truncar arquivo malicioso. |
| Divergência de hash `tools/list` contra lockfile TOFU | `status = "drift"`, `exit 1` | Imprime `server_id`, `expected_sha256` e `observed_sha256`; nunca imprime conteúdo bruto de payloads ou headers de autenticação. |
| `package.json` ausente de script `lint`/`typecheck`/`test` no pack `node` | Aviso `[node-gate] SKIP: ...`, `exit 0` | Evita falso positivo em projetos sem o script opcional; erros reais de execução do script retornam o `returncode` original (não-zero). |
| Arquivo `.py` com `SyntaxError` em `check_bff_security.py` | Diagnóstico `arquivo:linha [BFF-SYNTAX]`, `exit 1` | Falha determinística sem stack trace bruto. |
| Tentativa de leitura de arquivo `> MAX_MANIFEST_BYTES` em `catalog.py` ou symlink em diretório inspecionado | Ignorado com segurança (sem travar e sem seguir symlink) | Mantém a operação estritamente read-only e limitada em memória/tempo. |

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Posicionar a Camada 1 em `harness/packs/` (10 Core), a Camada 2 em `harness/policies/` (2 Policies) e a Camada 3 em `harness/packs-contrib/` (3 Contrib), mantendo projeção de packs em `.harness/packs/` e policies em `.harness/policies/` (e regras de policy em `.claude/rules/policies/`), ambos protegidos por `_guards_integrity.py`. | 2026-12-30 | Aprovado no Gate 1; `src/kuara/_build_backend.py:23` define `TREE_ALLOWLIST = ("harness", "plugin")`, empacotando automaticamente as 3 camadas sem alterar `_build_backend.py` e fechando a superfície anti-tamper em `_guards_integrity.py`. | Criar `packs-contrib/` na raiz do repositório - exigiria expandir `TREE_ALLOWLIST` em `_build_backend.py` e duplicar lógica de empacotamento/relocação no wheel. |
| D2 | Atualizar `harness.toml` do Kûara e `_MINOR_ADDED_PREFIXES`/`_PRODUCT_SURFACE_PREFIXES` em `check_changelog.py` na mesma fatia atômica da migração de `release-craft` para `harness/policies/release/`, mantendo versão `0.4.0` nas fatias intermediárias e realizando o bump sincronizado `0.4.0 -> 0.5.0` apenas na fatia final pré-humana. | 2026-12-30 | Aprovado no Gate 1; garante que `changelog-version-sync` permaneça verde em `verify --fast` durante todas as fatias intermediárias e que `release-version-bump` cubra `harness/packs-contrib/` e `harness/policies/` no `verify` completo final. | Manter `release-craft` duplicado durante a migração ou manter apenas `"harness/packs/"` em `check_changelog.py` - causaria duplicação ou ponto cego no gate `release-version-bump`. |
| D3 | Implementar `check_bff_security.py` (gate `bff-security`, `fast = true`) baseado em AST `stdlib-only` para `web-bff` e `run_node_gate.py` multi-lockfile para os 4 gates de `node` (`node-lint`, `node-types`, `node-tests`, `node-audit`). | 2026-12-30 | Aprovado no Gate 1; atende `Req 2.1`, `2.2` e `2.5` mantendo `dependencies = []`, preservando os nomes de gates em `EXPECTED_GATES` e eliminando falsos positivos quando scripts opcionais não existem. | Usar ESLint/Semgrep externo para `web-bff` ou comandos `npm run` fixos em `node` - violaria `stdlib-only` (Onda P2-B) ou quebraria projetos `pnpm`/`yarn`/`bun` e projetos sem `typecheck`. |
| D4 | Fundir `ai-engineering` e `chatbot-agents` em `harness/packs/ai-agents/` com 7 skills únicas e resolver aliases legados (`ai-engineering`, `chatbot-agents`, `research-guard`, `release-craft`) com deduplicação silenciosa em `config.py`. | 2026-12-30 | Aprovado no Gate 1; elimina duplicação de skills/regras de IA mantendo 100% de compatibilidade retroativa com repositórios consumidores já configurados. | Deprecar com erro imediato os nomes antigos - quebraria projetos consumidores existentes ao atualizar para `0.5.0`. |
| D5 | Introduzir a seção `[policies]` (`[policies.research]`, `[policies.release]`) em `config.py`, `init.py`, `verify.py`, `catalog.py` e `check_structure.py`, com padrão `enabled = false`, zero auto-recomendação e zero bytes `always_on` quando inativa. | 2026-12-30 | Aprovado no Gate 1; remove falsos positivos de `docs/links.txt` e `CHANGELOG.md` e elimina custo de contexto `always_on` para quem não usa política de pesquisa. | Manter `research-guard` e `release-craft` como packs comuns em `harness/packs/` - manteria políticas transversais misturadas com packs de stack e custo `always_on` indevido. |
| D6 | Adicionar `"remote-https-unpinned"` a `PINNING_MODES`, atualizar os 7 servidores `streamable-http` em `harness/mcp-catalog.toml` para `"remote-https-unpinned"` e implementar verificação TOFU determinística em disco (`--verify-mcp-schemas` + `--mcp-payloads-dir` opcional) em `mcp_catalog.py` e `doctor.py`. | 2026-12-30 | Aprovado no Gate 1; elimina falsa garantia `remote-tofu-sha256` sem hash em disco e permite detecção determinística offline de *drift* de schema sem alterar `cli.py` (que já repassa `rest` a `doctor.main`). | Realizar chamadas HTTP ao vivo durante `doctor.py` - violaria determinismo, introduziria dependência de rede em CI e risco de SSRF/credenciais. |
| D7 | Isolar a atualização de `harness/baseline.json` (`check_tamper.py --update`, selando `catalog.py`, `config.py`, `init.py`, `verify.py`, `check_structure.py`, `_guards_integrity.py`, `mcp_catalog.py` e `doctor.py`) na única fatia `- _Executor: humano_` próxima ao fim de `tasks.md`, acompanhada de `docs/adr/0007-packs-3layers-policies-and-mcp-tofu.md`, mantendo zero alterações em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`. | 2026-12-30 | Aprovado no Gate 1; cumpre estritamente `ADR-0001`, `ADR-0005`, `ADR-0006` e a regra de atomicidade de executor sem ampliar superfície de arquivos protegidos. | Alterar `baseline.json` por agente ou adicionar wrappers em `cli.py` - violaria a governança humana e a raiz de recuperação (`ADR-0009`). |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM01 / ASI01 injeção de prompt indireta | Regras em `harness/packs/`, `harness/packs-contrib/` e `harness/policies/` e payloads `tools/list` lidos em `--verify-mcp-schemas`. | `check_untrusted.py` continua varrendo todas as regras versionadas; `check_leaks` inclui `packs-contrib` e `policies`; payloads `tools/list` são tratados estritamente como JSON passivo para cálculo de SHA-256 (nunca interpolados em prompt ou shell). | Gate `check-untrusted`, `check-structure` e testes em `tests/harness/test_mcp_catalog.py`. |
| LLM02 vazamento de segredo ou PII | Diagnósticos de `doctor.py --verify-mcp-schemas`, `check_bff_security.py` e `run_node_gate.py`. | Saídas exibem apenas `server_id`, hashes SHA-256 e `arquivo:linha [REGRA]`; nunca imprimem headers `Authorization`, valores de variáveis de ambiente, cookies ou conteúdo de payloads. | Gate `check-secrets` e testes em `tests/harness/test_doctor.py` e `tests/harness/test_pack_web_bff.py`. |
| LLM05 / Command Injection | Execução de gerenciador de pacotes em `run_node_gate.py` e leitura de lockfile/payloads em `mcp_catalog.py`. | `subprocess.run` usa exclusivamente lista `argv` fixa derivada de allowlist (`pnpm`, `yarn`, `bun`, `npm`) sem `shell=True` e com `timeout` explícito; `check_bff_security.py` usa apenas `ast.parse` e análise estática (sem `eval`/`exec`). | Gate `check-code-risks` e testes unitários em `tests/harness/test_pack_node.py` e `tests/harness/test_pack_web_bff.py`. |
| ASI02 / ASI03 agência ou privilégio excessivo | Atualização de `harness/baseline.json`, acesso a arquivos protegidos sob governança humana (`cli.py`, `core.toml`, `hooks.json`) e possível adulteração de scripts/regras de policies projetados em `.harness/policies/` e `.claude/rules/policies/` em repositórios consumidores. | `0` linhas editadas por agente nos 5 arquivos protegidos; atualização de `baseline.json` isolada em tarefa dedicada `- _Executor: humano_` + `ADR-0007`; `_guards_integrity.py` expandido para bloquear escrita e mutação shell em `.harness/policies` e `.claude/rules/policies` em paridade com `.harness/packs` e `.claude/rules/packs`. | Gates `check-tamper`, `check-controls`, verificação de `git diff` e teste de regressão em `tests/harness/test_guards.py`. |
| MCP02 / MCP03 envenenamento e *drift* de schema MCP | Servidores `streamable-http` declarados como `remote-tofu-sha256` sem hash em disco e recomendações cruzadas de servidores de vendor em packs neutros. | Classificação honesta `remote-https-unpinned` quando ausente snapshot em disco; verificação SHA-256 canônica *fail-closed* (rejeitando symlinks, path traversal e arquivos `> 1 MiB`) em `--verify-mcp-schemas`; remoção de `microsoft-learn` de `terraform` e `databricks-*` de `data-engineering`/`data-contracts`. | Testes determinísticos em `tests/harness/test_mcp_catalog.py` e `tests/harness/test_doctor.py`. |
| MCP09 / MCP10 Shadow MCP e Over-Sharing | Catálogo `harness/mcp-catalog.toml` e ativação de regras `always_on`. | Nenhum servidor novo adicionado (mantidos os `14` auditados); `[policies.research]` desativado por padrão evita `research-policy.md` em `always_on`. | `tests/harness/test_mcp_catalog.py`, `tests/harness/test_policies.py` e `check-structure`. |
| Path Traversal / Symlink Attack | Leitura de `mcp-schemas.lock.json`, `payloads_dir`, `resolve_pack_dir` e varredura de `catalog.py`. | Validação *fail-closed* de caminho relativo contido em `root`, rejeição de symlink em qualquer componente (`is_symlink()`/`resolve()`), limite de tamanho `1 MiB` no lockfile e `MAX_MANIFEST_BYTES` em `catalog.py`. | `tests/harness/test_mcp_catalog.py`, `tests/harness/test_config.py`, `tests/harness/test_catalog.py`. |

Considerado e não coberto: verificação ativa de rede (fetch HTTPS ao vivo de `tools/list` contra servidores MCP remotos) - mantida fora desta entrega para preservar o determinismo offline do runtime `stdlib-only`, evitar SSRF e não exigir credenciais OAuth/PAT em `doctor.py`; o usuário ou pipeline externo grava o snapshot e `doctor.py --verify-mcp-schemas` verifica a integridade localmente.

## Estratégia de Testes

Todos os testes são determinísticos (`tmp_path`, fakes, sem rede real, sem relógio real, sem `sleep`), criam fixtures de `state_dir` com permissão explícita `mode=0o700` onde aplicável e não utilizam `# type: ignore` sem justificativa escrita (`>= 10` caracteres, conforme `test-integrity`).

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| 1.1 | Unitário | `tests/harness/test_catalog.py::test_recommend_python_ignores_loose_py_without_manifest` | Repositório sintético em `tmp_path` com `scripts/helper.py` sem manifesto -> `python` ausente. |
| 1.2 | Unitário | `tests/harness/test_catalog.py::test_recommend_python_detects_poetry_lock_and_pipfile` | Casos parametrizados para `poetry.lock`, `Pipfile`, `pyproject.toml`, `requirements.txt`, `setup.py`, `setup.cfg`. |
| 1.3 | Unitário | `tests/harness/test_profiles.py::test_python_alembic_hint_is_pt_br` | Carrega `harness/packs/python/pack.toml` e verifica ausência de frases em inglês no `hint` de `py-alembic`. |
| 1.4 | Unitário | `tests/harness/test_check_structure.py::test_catalog_doc_lists_all_9_python_gates` | Verifica que `docs/CATALOG.md` lista exatamente os `9` gates declarados em `harness/packs/python/pack.toml`, incluindo `py-alembic`. |
| 2.1 | Unitário | `tests/harness/test_catalog.py::test_detect_node_package_manager_lockfiles` e `tests/harness/test_pack_node.py::test_run_node_gate_dispatches_by_lockfile` | Parametrizado para `pnpm-lock.yaml`, `yarn.lock`, `bun.lock`, `bun.lockb`, `package-lock.json` usando runner fake injetado. |
| 2.2 | Unitário | `tests/harness/test_pack_node.py::test_run_node_gate_skips_missing_optional_scripts` | `package.json` sem `lint`/`typecheck` retorna `0` com aviso `[node-gate] SKIP:`. |
| 2.3 | Unitário | `tests/harness/test_catalog.py::test_recommend_web_ui_angular_and_external_html_jsx` | Testa `@angular/core`, `angular.json`, `pages/index.html` e `widgets/Card.jsx` fora de `src/`/`app/`. |
| 2.4 | Unitário | `tests/harness/test_catalog.py::test_recommend_web_bff_standalone_backend` | Backend com `bff/` + `fastapi` ou `next-auth` sem indicadores `web-ui` recomenda `web-bff`. |
| 2.5 | Unitário | `tests/harness/test_pack_web_bff.py::test_check_bff_security_detects_violations_and_accepts_compliant` e `tests/harness/test_profiles.py` | Testa `BFF-COOKIE-PREFIX`, `BFF-COOKIE-FLAGS`, `BFF-CSRF-DISABLED`, `BFF-JWT-STORAGE` em `.py` e `.ts/.js`, código conforme (`0`) e registro de `bff-security` em `EXPECTED_GATES["web-bff"]` / `FAST_GATES["web-bff"]`. |
| 3.1 | Unitário | `tests/harness/test_catalog.py::test_recommend_terraform_detects_tofu_files` e `tests/harness/test_check_structure.py::test_terraform_rule_globs_include_tofu` | Verifica `*.tofu` sem `*.tf` e frontmatter `globs` de `harness/packs/terraform/rules/terraform.md`. |
| 3.2 | Unitário | `tests/harness/test_catalog.py::test_recommend_data_engineering_ignores_databricks_only` | Repositório com apenas `databricks.yml` ou `databricks-sdk` recomenda `databricks` e não `data-engineering`. |
| 3.3 | Unitário | `tests/harness/test_catalog.py::test_recommend_data_contracts_ignores_k8s_yaml_without_odcs` | `schemas/deploy.yaml` e `contracts/service.yml` com `kind: Deployment` não recomendam `data-contracts`. |
| 3.4 | Unitário | `tests/harness/test_catalog.py::test_recommend_data_contracts_detects_odcs_markers` | YAML com `apiVersion` + `kind: DataContract` ou `dataContractSpecification` recomenda `data-contracts`. |
| 3.5 | Unitário | `tests/harness/test_profiles.py::test_api_contracts_and_github_packs_preserved` e `tests/harness/test_check_structure.py::test_readme_references_rules_github_md` | Confirma gates/skills intactos de `api-contracts` e `github` e referência `rules/github.md` em `README.md`. |
| 4.1 | Unitário | `tests/harness/test_profiles.py::test_ai_agents_pack_has_zero_duplicate_skills` | Verifica exatamente 7 skills únicas em `harness/packs/ai-agents/pack.toml` e ausência de `ai-engineering/` e `chatbot-agents/` como diretórios ativos. |
| 4.2 | Unitário | `tests/harness/test_catalog.py::test_recommend_ai_agents_new_sdks` | Parametrizado para `openai`, `google-genai`, `@google/genai`, `litellm`, `pydantic-ai`, `smolagents`, `mastra`, `@ai-sdk/`. |
| 4.3 | Integração | `tests/harness/test_config.py::test_legacy_ai_pack_aliases_deduplicate_to_ai_agents` e `tests/harness/test_init.py::test_init_accepts_legacy_ai_pack_aliases` | Testa `["ai-engineering", "chatbot-agents"]` em `harness.toml`/`.harness/config.toml` e `--packs` resolvendo uma única vez para `("ai-agents",)` com `exit 0`. |
| 5.1 | Unitário | `tests/harness/test_policies.py::test_policies_section_accepted_across_config_init_verify_structure` | Valida `[policies.research]` e `[policies.release]` em `config.py`, `init.py`, `verify.py`, `catalog.py` e `check_structure.py` (e rejeição de chave inválida). |
| 5.2 | Unitário | `tests/harness/test_catalog.py::test_recommend_does_not_auto_enable_research_or_release_policies` | Repositório com `docs/links.txt` avulso e `CHANGELOG.md` simples não recomenda `research` nem `release`. |
| 5.3 | Integração | `tests/harness/test_policies.py::test_research_policy_disabled_adds_zero_always_on_bytes` | Inicialização sem `[policies.research] enabled = true` não projeta `research-policy.md` (`0` bytes em `always_on`). |
| 5.4 | Integração | `tests/harness/test_policies.py::test_research_policy_enabled_by_section_or_legacy_alias` e `tests/harness/test_guards.py::test_guards_protect_harness_policies_and_claude_rules_policies` | Ativação via `[policies.research] enabled = true` e via alias `research-guard` executa `research_guard.py` (com `state_dir` `mode=0o700`), projeta `research-policy.md`, e `_guards_integrity.py` bloqueia escrita/mutação shell em `.harness/policies` e `.claude/rules/policies`. |
| 5.5 | Integração | `tests/harness/test_policies.py::test_release_policy_enabled_by_section_or_legacy_alias` e `tests/harness/test_pack_release_craft.py::test_check_changelog_covers_packs_contrib_and_policies_prefixes` | Ativação via `[policies.release] enabled = true` e via alias `release-craft` executa `changelog-sanity` e `version-bump`, disponibiliza `conventional-commits-pr` e `changelog-patch-notes`, e confirma cobertura de `harness/packs-contrib/` e `harness/policies/` em `_MINOR_ADDED_PREFIXES`/`_PRODUCT_SURFACE_PREFIXES`. |
| 6.1 | Integração | `tests/harness/test_packs_contrib.py::test_contrib_packs_resolved_in_init_verify_build_and_structure` | Testa `azure-cloud`, `databricks` e `bi-pbip` em `--packs`, `recommend`, Thin-Repo, `--vendored`, `_build_backend.py` (lista de arquivos no wheel), `check_structure.py` e `check_leaks`. |
| 6.2 | Unitário | `tests/harness/test_catalog.py::test_recommend_azure_ignores_generic_fabric_word` | Repositório com `fabric.js` / Hyperledger Fabric sem identificadores Azure não recomenda `azure-cloud`. |
| 6.3 | Unitário | `tests/harness/test_catalog.py::test_recommend_azure_detects_explicit_azure_and_ms_fabric` | Parametrizado para `microsoft/fabric`, `fabric_workspace`, `fabric-cicd`, `azurerm`, `azuread`, `azapi`, `azure/login`. |
| 6.4 | Unitário | `tests/harness/test_pack_databricks.py::test_databricks_rule_globs_exclude_generic_py` | Atualiza e valida que `harness/packs-contrib/databricks/rules/databricks.md` não contém `**/*.py` no frontmatter `globs:`. |
| 6.5 | Unitário | `tests/harness/test_pack_bi_pbip.py::test_bi_pbip_contrib_preserves_gate_rule_and_skills` | Confirma `pbip-sanity`, regra e skills de `harness/packs-contrib/bi-pbip/` sem regressão. |
| 7.1 | Unitário | `tests/harness/test_mcp_catalog.py::test_terraform_does_not_recommend_microsoft_learn` | Verifica ausência de `microsoft-learn` em `terraform/pack.toml` e presença em `azure-cloud` e `bi-pbip`. |
| 7.2 | Unitário | `tests/harness/test_mcp_catalog.py::test_data_packs_do_not_recommend_databricks_mcps` | Verifica ausência de `databricks-devhub-docs` e `databricks-unity-gateway` em `data-engineering` e `data-contracts`, e presença em `databricks`. |
| 7.3 | Suíte | `uv run pytest tests/harness/test_mcp_catalog.py -q` | Execução integral da suíte MCP-03 com código `0`. |
| 8.1 | Unitário | `tests/harness/test_mcp_catalog.py::test_remote_https_without_lockfile_classified_unpinned` | Verifica que todos os 7 servidores `streamable-http` sem snapshot em disco são classificados como `remote-https-unpinned` (nunca `remote-tofu-sha256`). |
| 8.2 | Unitário | `tests/harness/test_mcp_catalog.py::test_remote_https_with_matching_tofu_pin_classified_tofu` | Cria lockfile TOFU válido + payload `tools/list` coincidente em `tmp_path` e valida `classification == "remote-tofu-sha256"`, `status == "verified"`. |
| 8.3 | Integração | `tests/harness/test_doctor.py::test_doctor_verify_mcp_schemas_fails_on_drift_and_symlink` | Executa `doctor.main(["--verify-mcp-schemas", "--mcp-payloads-dir", ...])` com payload divergente -> imprime `server_id`, `expected_sha256`, `observed_sha256` e retorna `1`; também valida rejeição *fail-closed* de symlink e lockfile `> 1 MiB`. |
| 8.4 | Suíte | `uv run pytest tests/harness/test_doctor.py tests/harness/test_mcp_catalog.py -q` | Garante 100% de execução offline e determinística (sem rede, sem `sleep`, sem relógio real). |
| 9.1 | Gate / Unitário | `tests/harness/test_check_structure.py` + `check_structure.py` + `pyproject.toml` | Verifica exatamente `52` skills em PT-BR, `10` guardas, `4` hooks e `[project] dependencies = []`. |
| 9.2 | Verificação Git / Gate | `git diff --name-only` + `check_tamper.py` | Confirma `0` linhas alteradas por agentes em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json` (atualizado apenas pelo humano na fatia final). |
| 9.3 | Gate / Unitário | `changelog-version-sync` + `release-version-bump` + verificação de `docs/adr/0007-*.md`, `README.md`, `docs/CATALOG.md` | Confirma ADR-0007 presente, documentação sincronizada com 3 camadas e versão `0.5.0` coerente em todos os manifestos. |
| 9.4 | Gate Completo | `uv run python scripts/harness/verify.py` | Todos os `15/15` gates retornam `ALL GATES PASSED` com código `0` após a última edição. |
