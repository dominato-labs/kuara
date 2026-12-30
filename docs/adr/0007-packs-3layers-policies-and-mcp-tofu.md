# ADR-0007: Packs em 3 Camadas, Policies Declarativas, Desacoplamento MCP-03 e Pinning TOFU MCP-02 (Onda P2-A)

- Date: 2026-12-30
- Status: Accepted

## Context

Após a refatoração estrutural e governança de frota da Onda P1-B (`ADR-0006`, `0.4.0`), uma auditoria dos `16` packs e do catálogo MCP identificou quatro problemas estruturais que exigem reorganização mantendo o runtime `stdlib-only` (`[project] dependencies = []`), as `52` skills em PT-BR, as `10` guardas obrigatórias em `harness/core.toml`, os `4` hooks em `.agents/hooks.json` e a governança humana estrita (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json`):

1. **Mistura de responsabilidades em `harness/packs/` e lacunas de detecção/gates:** os `16` packs conviviam em um único diretório, misturando packs agnósticos de tecnologia, packs específicos de fornecedor (`azure-cloud`, `databricks`, `bi-pbip`), políticas transversais (`research-guard`, `release-craft`) com custo indevido em `always_on`, e sobreposição entre `ai-engineering` e `chatbot-agents`. Além disso, `catalog.py` gerava falsos positivos/negativos (`*.py` avulsos, YAML Kubernetes sem ODCS, `"fabric"` genérico, ausência de `*.tofu` e `angular.json`), `node` não detectava múltiplos lockfiles e `web-bff` carecia de gate estático.
2. **Acoplamento cruzado de servidores MCP por vendor (`MCP-03`):** packs neutros recomendavam servidores MCP específicos de fornecedores externos (`microsoft-learn` em `terraform`; `databricks-devhub-docs` e `databricks-unity-gateway` em `data-engineering` e `data-contracts`).
3. **Classificação imprecisa de pinning MCP (`MCP-02`):** os `7` servidores remotos `streamable-http` declaravam `version_pinning_mode = "remote-tofu-sha256"` em `harness/mcp-catalog.toml` sem snapshot SHA-256 em disco nem mecanismo determinístico para verificar *drift* de `tools/list`.
4. **Cobertura anti-tamper e de release para novas camadas:** a criação de `harness/policies/` e `harness/packs-contrib/` exige proteção equivalente para `.harness/policies` e `.claude/rules/policies` em repositórios consumidores (`_guards_integrity.py`) e cobertura de prefixos em `check_changelog.py`.

## Decision

1. **`D1` / `D4` / `D5` — Reorganização dos 16 packs em 3 camadas e aliases retroativos:**
   - **Camada 1 — Core Packs (`harness/packs/`, `10`):** `python`, `node`, `web-ui`, `web-bff`, `terraform`, `data-engineering`, `data-contracts`, `api-contracts`, `ai-agents` (consolidação de `ai-engineering` + `chatbot-agents` com `7` skills únicas) e `github`.
   - **Camada 2 — Policies (`harness/policies/`, `2`):** `research` (`[policies.research]`) e `release` (`[policies.release]`), configuradas via `[policies]` (`enabled = false` por padrão), descritas em `policy.toml`, sem auto-recomendação em `catalog.py` e com `0` bytes `always_on` quando inativas.
   - **Camada 3 — Contrib Packs (`harness/packs-contrib/`, `3`):** `azure-cloud`, `databricks` e `bi-pbip`, empacotados automaticamente pelo backend `kuara._build_backend` (`TREE_ALLOWLIST = ("harness", "plugin")`), projetados em `.harness/packs/` pelo `init.py` e resolvidos por `resolve_pack_dir()` em `scripts/harness/config.py` e `_resolve_external_token()` em `scripts/harness/verify.py`.
   - **Compatibilidade retroativa:** `PACK_ALIASES` em `scripts/harness/config.py` aceita e deduplica silenciosamente `ai-engineering` e `chatbot-agents` para `("ai-agents",)`, e converte `research-guard` / `release-craft` para `PoliciesConfig(research=True, release=True)`.
   - *Alternativa descartada:* criar `packs-contrib/` na raiz do repositório ou quebrar os nomes legados com erro imediato — descartado por exigir alterações no `_build_backend.py` e quebrar consumidores Thin-Repo/vendored existentes.

2. **`D3` — Reforço dos Core Packs (`node`, `web-bff`, `python`, `terraform`) e heurísticas de `catalog.py`:**
   - Adicionar o runner multi-lockfile `harness/packs/node/scripts/run_node_gate.py` (`pnpm`, `yarn`, `bun`, `npm` via `detect_node_package_manager`, sem `shell=True` e com skip limpo para scripts opcionais ausentes) e o gate AST `stdlib-only` `bff-security` (`harness/packs/web-bff/scripts/check_bff_security.py`, regras `BFF-COOKIE-PREFIX`, `BFF-COOKIE-FLAGS`, `BFF-CSRF-DISABLED`, `BFF-JWT-STORAGE`).
   - Traduzir o `hint` de `py-alembic` para PT-BR, incluir `*.tofu` em `harness/packs/terraform/rules/terraform.md`, remover `**/*.py` de `harness/packs-contrib/databricks/rules/databricks.md` e corrigir as heurísticas de `recommend()` em `scripts/harness/catalog.py`.

3. **Desacoplamento de recomendações cruzadas de vendor (`MCP-03`):**
   - Remover `"microsoft-learn"` de `harness/packs/terraform/pack.toml` (mantido em `azure-cloud` e `bi-pbip`) e remover `"databricks-devhub-docs"` e `"databricks-unity-gateway"` de `harness/packs/data-engineering/pack.toml` e `harness/packs/data-contracts/pack.toml` (mantidos em `databricks`).

4. **`D6` — Classificação honesta e verificação TOFU determinística offline (`MCP-02`):**
   - Adicionar `"remote-https-unpinned"` a `PINNING_MODES` em `scripts/harness/mcp_catalog.py` e reclassificar os `7` servidores `streamable-http` em `harness/mcp-catalog.toml` para `"remote-https-unpinned"` enquanto não houver snapshot SHA-256 em disco.
   - Implementar `compute_tools_list_sha256`, `load_mcp_schemas_lock` (*fail-closed* contra symlinks, escape de `root`, lockfile `> 1 MiB` e hex inválido) e `verify_mcp_schemas`, além das flags `--verify-mcp-schemas` e `--mcp-payloads-dir` em `scripts/harness/doctor.py` (repassadas automaticamente por `kuara doctor` sem modificar `cli.py`).
   - *Alternativa descartada:* executar requisições HTTPS ao vivo em `doctor.py` — descartado por violar determinismo offline e introduzir risco de SSRF e exposição de credenciais.

5. **`D2` / `D7` — Expansão do perímetro anti-tamper, cobertura de release e selagem humana:**
   - Expandir `scripts/harness/_guards_integrity.py` (`_PRIVILEGED_PARENTS`, classificação de regras/policies e cobertura de remoção dinâmica) para bloquear escrita e mutação shell em `.harness/policies` e `.claude/rules/policies` em repositórios consumidores, em paridade com `.harness/packs` e `.claude/rules/packs`.
   - Atualizar `_MINOR_ADDED_PREFIXES` e `_PRODUCT_SURFACE_PREFIXES` em `harness/policies/release/scripts/check_changelog.py` para incluir `"harness/packs-contrib/"` e `"harness/policies/"` junto a `"harness/packs/"`.
   - Sincronizar o bump `0.4.0 -> 0.5.0` em manifestos, `README.md`, `docs/CATALOG.md` e `CHANGELOG.md`, isolando a atualização de `harness/baseline.json` na tarefa humana dedicada via `uv run python scripts/harness/check_tamper.py --update`.

## Consequences

- **Segurança e integridade:** `.harness/policies` e `.claude/rules/policies` passam a ter a mesma proteção *fail-closed* de `.harness/packs` e `.claude/rules/packs`; servidores MCP remotos sem hash em disco não exibem mais garantia enganosa `remote-tofu-sha256`; lockfiles e payloads `tools/list` são validados de forma passiva e *fail-closed* sem vazamento de headers ou conteúdo bruto.
- **Manutenibilidade e economia de contexto:** repositórios sem `[policies.research] enabled = true` economizam o custo integral `always_on` de `research-policy.md`; packs de vendor ficam segregados em `harness/packs-contrib/` sem poluir recomendações de projetos agnósticos; `ai-agents` elimina duplicação de skills de IA.
- **Proibições:** agentes não editam `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou `harness/baseline.json`; `doctor.py --verify-mcp-schemas` nunca realiza chamadas de rede ao vivo; novos servidores MCP além dos `14` existentes permanecem proibidos sem ADR dedicado.
