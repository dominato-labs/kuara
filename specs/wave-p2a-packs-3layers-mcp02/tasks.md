# Plano de Implementação: Onda P2-A — Reorganização dos 16 Packs em 3 Camadas, Desacoplamento MCP-03 e Pinning TOFU MCP-02

## Visão Geral

Este plano fatiado implementa os **Requisitos 1 a 9** (`1.1..9.4`) e o design aprovado da **Onda P2-A** em 7 fatias verticais sequenciais, mantendo o runtime `stdlib-only` (`[project] dependencies = []`), as `52` skills em PT-BR, `10` guardas *fail-closed*, `4` hooks e a governança humana (`ADR-0001`, `ADR-0005`, `ADR-0006`):

1. **Core Packs independentes do runtime**: ajustes de `python`, `node`, `web-bff`, `terraform` (`*.tofu`) e desacoplamento `MCP-03` com `verify.py --fast` verde na versão `0.4.0`.
2. **Migração atômica das 3 Camadas**: consolidação `ai-agents`, migração para `harness/policies/` e `harness/packs-contrib/`, ampliação de `_guards_integrity.py`, atualização de `check_changelog.py` e `harness.toml`, e adaptação de `config.py`, `init.py`, `verify.py` e `check_structure.py`.
3. **Heurísticas em `catalog.py`**: correção de falsos positivos e falsos negativos (`PACK-01`..`PACK-16`) e `detect_node_package_manager()`.
4. **Pinning TOFU real (`MCP-02`)**: classificação `remote-https-unpinned` vs `remote-tofu-sha256` e `--verify-mcp-schemas` offline determinístico em `mcp_catalog.py` e `doctor.py`.
5. **Documentação, `ADR-0007` e bump `0.4.0 -> 0.5.0`**: atualização sincronizada de documentação, ADR e todos os manifestos de versão.
6. **Selagem humana da baseline anti-tamper**: único nó `- _Executor: humano_` para `check_tamper.py --update`.
7. **Checkpoint final**: `verify.py` completo (`15/15`) e auditoria independente (`code-reviewer` + `security-auditor`).

Regras do plano:

- As tarefas executam de cima para baixo; `_Depende de:_` referencia apenas tarefas anteriores, sem ciclos e sem dependência para frente.
- Em toda fatia de implementação, a sub-tarefa de testes TDD vem antes da implementação.
- **Atomicidade de executor:** a tarefa `6.1` é o único nó `- _Executor: humano_` e antecede `7.1` via `_Depende de: 6.1_`.
- Durante as fatias `1` a `4`, a versão do repositório permanece `0.4.0` para manter `changelog-version-sync` verde; o bump sincronizado para `0.5.0` ocorre exclusivamente na fatia `5`.

## Tarefas

- [x] 1. Core Packs independentes do runtime (`python`, `node`, `web-bff`, `terraform` globs e `MCP-03`)
  - [x] 1.1 Escrever testes TDD para tradução `py-alembic`, gates multi-lockfile de `node`, gate AST `bff-security`, glob `*.tofu` em `terraform.md` e desacoplamento `MCP-03` (devem falhar antes da implementação)
    - Criar `tests/harness/test_pack_node.py` cobrindo detecção de lockfiles (`pnpm-lock.yaml`, `yarn.lock`, `bun.lock`, `bun.lockb`, `package-lock.json`) com runner fake sem rede e skip sem falso positivo (`exit 0`) quando `lint`/`typecheck`/`test` não estiverem em `package.json`.
    - Criar `tests/harness/test_pack_web_bff.py` cobrindo `check_bff_security.py` em código `.py` e `.ts/.js` para violações `BFF-COOKIE-PREFIX`, `BFF-COOKIE-FLAGS`, `BFF-CSRF-DISABLED`, `BFF-JWT-STORAGE` (`exit 1`) e código conforme (`exit 0`).
    - Atualizar `tests/harness/test_profiles.py` validando `hint` de `py-alembic` em PT-BR (sem frases em inglês), preservação dos gates/skills de `api-contracts` e `github`, e registro de `bff-security` em `EXPECTED_GATES["web-bff"]` e `FAST_GATES["web-bff"]`.
    - Atualizar `tests/harness/test_check_structure.py` validando inclusão de `*.tofu` no frontmatter `globs` de `harness/packs/terraform/rules/terraform.md`.
    - Atualizar `tests/harness/test_mcp_catalog.py` validando `MCP-03`: ausência de `"microsoft-learn"` em `terraform/pack.toml` (mantido em `azure-cloud` e `bi-pbip`) e ausência de `"databricks-devhub-docs"` e `"databricks-unity-gateway"` em `data-engineering/pack.toml` e `data-contracts/pack.toml` (mantidos em `databricks`).
    - _Requisitos: 1.3, 2.1, 2.2, 2.5, 3.1, 3.5, 7.1, 7.2, 7.3_
  - [x] 1.2 Implementar ajustes de Core Packs independentes do runtime e desacoplamento `MCP-03`
    - Traduzir o campo `hint` do gate `py-alembic` em `harness/packs/python/pack.toml` para PT-BR.
    - Criar `harness/packs/node/scripts/run_node_gate.py` (`stdlib-only`, `argv` em lista sem `shell=True`, `timeout` explícito, skip `[node-gate] SKIP:` com `exit 0` para script ausente) e atualizar `harness/packs/node/pack.toml` preservando os nomes dos 4 gates (`node-lint`, `node-types`, `node-tests`, `node-audit`).
    - Criar `harness/packs/web-bff/scripts/check_bff_security.py` (análise AST `.py` e análise estática `.js/.ts/.jsx/.tsx/.mjs/.cjs` 100% `stdlib-only`) e declarar o gate `bff-security` (`group = "stack"`, `fast = true`, `timeout = 60`) em `harness/packs/web-bff/pack.toml`.
    - Incluir `*.tofu` no frontmatter `globs` de `harness/packs/terraform/rules/terraform.md`.
    - Remover `"microsoft-learn"` de `harness/packs/terraform/pack.toml` e remover `"databricks-devhub-docs"` e `"databricks-unity-gateway"` de `harness/packs/data-engineering/pack.toml` e `harness/packs/data-contracts/pack.toml`.
    - _Demo: `uv run python scripts/harness/verify.py --fast` (exit `0`, versão mantida em `0.4.0`)_
    - _Requisitos: 1.3, 2.1, 2.2, 2.5, 3.1, 3.5, 7.1, 7.2, 7.3_
    - _Depende de: 1.1_

- [x] 2. Migração atômica das 3 Camadas (`ai-agents`, `harness/policies/`, `harness/packs-contrib/`, `_guards_integrity.py`, `check_changelog.py` e `harness.toml`)
  - [x] 2.1 Escrever testes TDD para Camada 1 (`ai-agents`), Camada 2 (`[policies]`), Camada 3 (`packs-contrib`), integridade anti-tamper e cobertura de `check_changelog.py` (devem falhar antes da implementação)
    - Criar `tests/harness/test_policies.py` cobrindo validação de `[policies.research]` e `[policies.release]` em `config.py`, `init.py`, `verify.py`, `catalog.py` e `check_structure.py`, rejeição de chaves/tipos inválidos, `0` bytes de `research-policy.md` em `always_on` quando desabilitado, ativação por `enabled = true` e pelos aliases legados `research-guard` (`state_dir` com `mode=0o700`) e `release-craft`.
    - Criar `tests/harness/test_packs_contrib.py` cobrindo resolução transparente de `azure-cloud`, `databricks` e `bi-pbip` em `--packs`, `recommend`, Thin-Repo, `--vendored`, empacotamento `_build_backend.py` (lista do `.whl`/sdist), `check_structure.py` e `check_leaks`.
    - Atualizar `tests/harness/test_guards.py` verificando que `_guards_integrity.py` bloqueia escrita direta e mutação shell em `.harness/policies` e `.claude/rules/policies` em repositórios consumidores.
    - Atualizar `tests/harness/test_pack_release_craft.py` cobrindo `harness/packs-contrib/` e `harness/policies/` em `_MINOR_ADDED_PREFIXES` e `_PRODUCT_SURFACE_PREFIXES` de `harness/policies/release/scripts/check_changelog.py`.
    - Atualizar `tests/harness/test_pack_databricks.py` verificando ausência de `**/*.py` em `globs:` de `harness/packs-contrib/databricks/rules/databricks.md` e criar/atualizar `tests/harness/test_pack_bi_pbip.py` preservando `pbip-sanity`, regra e skills sem regressão.
    - Atualizar `tests/harness/test_profiles.py`, `tests/harness/test_config.py` e `tests/harness/test_init.py` cobrindo `ai-agents` com `0` skills duplicadas (7 skills únicas), ausência de `ai-engineering/` e `chatbot-agents/` como diretórios ativos, deduplicação silenciosa dos aliases legados `ai-engineering` + `chatbot-agents` -> `("ai-agents",)` e preservação das `52` skills em PT-BR, `10` guardas e `4` hooks.
    - _Requisitos: 4.1, 4.3, 5.1, 5.3, 5.4, 5.5, 6.1, 6.4, 6.5, 9.1_
    - _Depende de: 1.2_
  - [x] 2.2 Executar a migração atômica das 3 Camadas e atualizar runtime, guardas e dogfooding
    - Criar `harness/packs/ai-agents/` consolidando regras, agentes e as 7 skills únicas (`mcp-governance`, `secure-rag-design`, `anthropic-claude-api` e 4 skills `chatbot-*`) e remover `harness/packs/ai-engineering/` e `harness/packs/chatbot-agents/`.
    - Mover `harness/packs/research-guard/` -> `harness/policies/research/` (`policy.toml`) e `harness/packs/release-craft/` -> `harness/policies/release/` (`policy.toml`), atualizando `_MINOR_ADDED_PREFIXES` e `_PRODUCT_SURFACE_PREFIXES` em `harness/policies/release/scripts/check_changelog.py` para incluir `"harness/packs-contrib/"` e `"harness/policies/"`, e atualizando os gates e `include` de `harness.toml` na mesma fatia.
    - Mover `azure-cloud`, `databricks` (removendo `**/*.py` do frontmatter `globs:` de `rules/databricks.md`) e `bi-pbip` de `harness/packs/` para `harness/packs-contrib/`.
    - Atualizar `harness/catalog.toml`, `scripts/harness/config.py` (`CORE_PACKS`, `CONTRIB_PACKS`, `POLICY_NAMES`, `PACK_ALIASES`, `PoliciesConfig`, `TOP_LEVEL_KEYS`, `Layout`, `resolve_pack_dir`), `scripts/harness/init.py` (projeção `.harness/packs/` e `.harness/policies/` e `0` bytes `always_on` quando `[policies.research]` inativo), `scripts/harness/verify.py` (`_resolve_external_token` cobrindo `packs-contrib` e `policies`), `scripts/harness/check_structure.py` (`check_packs` e `check_leaks` nas 3 camadas) e `scripts/harness/_guards_integrity.py` (proteção de `.harness/policies` e `.claude/rules/policies`).
    - _Demo: `uv run pytest`, `uv run ruff check .`, `uv run pyright`, `uv run python scripts/harness/check_structure.py` e `uv run python harness/policies/release/scripts/check_changelog.py --check-version-sync` (todos verdes na versão `0.4.0`; apenas `check_tamper` aguardando a fatia humana `6.1`)_
    - _Requisitos: 4.1, 4.3, 5.1, 5.3, 5.4, 5.5, 6.1, 6.4, 6.5, 9.1_
    - _Depende de: 2.1_

- [x] 3. Heurísticas de recomendação em `catalog.py` (`PACK-01`..`PACK-16`)
  - [x] 3.1 Escrever testes TDD em `tests/harness/test_catalog.py` para todas as heurísticas e `detect_node_package_manager` (devem falhar antes da implementação)
    - Cobrir `python` (ignorar `*.py` avulsos sem manifesto; detectar `poetry.lock`, `Pipfile` e demais manifestos), `node` (`detect_node_package_manager` para `pnpm-lock.yaml`, `yarn.lock`, `bun.lock`, `bun.lockb`, `package-lock.json`), `web-ui` (`@angular/core`, `angular.json`, `.html`/`.jsx` fora de `src/`/`app/`), `web-bff` (repositório backend independente sem `web-ui`), `terraform` (`*.tofu` com ou sem `*.tf`), `data-engineering` (não recomendar apenas por `databricks.yml`/`databricks*`), `data-contracts` (rejeitar YAML Kubernetes/Helm sem marcador ODCS; aceitar `apiVersion` + `kind: DataContract` ou `dataContractSpecification`), `ai-agents` (`openai`, `google-genai`, `@google/genai`, `litellm`, `pydantic-ai`, `smolagents`, `mastra`, `@ai-sdk/`), políticas (`docs/links.txt` e `CHANGELOG.md` não recomendam `research`/`release`) e `azure-cloud` (rejeitar `"fabric"` genérico; aceitar `microsoft/fabric`, `fabric_workspace`, `fabric-cicd`, `azurerm`, `azuread`, `azapi`, `azure/login`).
    - _Requisitos: 1.1, 1.2, 2.1, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 4.2, 5.2, 6.2, 6.3_
    - _Depende de: 2.2_
  - [x] 3.2 Implementar heurísticas revisadas e `detect_node_package_manager` em `scripts/harness/catalog.py`
    - Atualizar `scripts/harness/catalog.py` preservando operação estritamente read-only, limites `MAX_MANIFEST_BYTES` e proteção contra symlinks, eliminando falsos positivos/negativos em `recommend()` e expondo `detect_node_package_manager(root: Path)`.
    - _Demo: `uv run pytest tests/harness/test_catalog.py -q`, `uv run ruff check scripts/harness/catalog.py tests/harness/test_catalog.py`, `uv run pyright scripts/harness/catalog.py tests/harness/test_catalog.py`_
    - _Requisitos: 1.1, 1.2, 2.1, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 4.2, 5.2, 6.2, 6.3_
    - _Depende de: 3.1_

- [x] 4. Pinning TOFU real (`--verify-mcp-schemas`) e classificação honesta `remote-https-unpinned` (`MCP-02`)
  - [x] 4.1 Escrever testes TDD determinísticos offline em `tests/harness/test_mcp_catalog.py` e `tests/harness/test_doctor.py` (devem falhar antes da implementação)
    - Cobrir em `tests/harness/test_mcp_catalog.py` a classificação `remote-https-unpinned` para os 7 servidores `streamable-http` sem snapshot em disco, a classificação `remote-tofu-sha256` quando o hash SHA-256 canônico do payload `tools/list` coincidir com `mcp-schemas.lock.json`, a detecção de *drift* com `server_id`, `expected_sha256` e `observed_sha256`, e a rejeição *fail-closed* de symlink, path traversal e lockfile `> 1 MiB`.
    - Cobrir em `tests/harness/test_doctor.py` a execução offline de `doctor.main(["--verify-mcp-schemas", "--mcp-payloads-dir", ...])` retornando `0` em cenário válido/unpinned e `1` em *drift* ou lockfile inválido, sem qualquer chamada de rede, relógio real ou `sleep`.
    - _Requisitos: 8.1, 8.2, 8.3, 8.4_
    - _Depende de: 3.2_
  - [x] 4.2 Implementar classificação honesta e verificação TOFU em `harness/mcp-catalog.toml`, `scripts/harness/mcp_catalog.py` e `scripts/harness/doctor.py`
    - Atualizar os 7 servidores `streamable-http` em `harness/mcp-catalog.toml` para `version_pinning_mode = "remote-https-unpinned"`.
    - Adicionar `"remote-https-unpinned"` a `PINNING_MODES` e implementar `compute_tools_list_sha256`, `load_mcp_schemas_lock` (*fail-closed* contra symlink, escape de `root`, tamanho `> 1 MiB` e hex inválido) e `verify_mcp_schemas` em `scripts/harness/mcp_catalog.py`.
    - Adicionar `--verify-mcp-schemas` e `--mcp-payloads-dir` em `scripts/harness/doctor.py` (repassados automaticamente por `kuara doctor` sem alterar `cli.py`), reportando `server_id`, `expected_sha256` e `observed_sha256` sem vazar payloads ou credenciais.
    - _Demo: `uv run pytest tests/harness/test_mcp_catalog.py tests/harness/test_doctor.py -q`, `uv run ruff check .`, `uv run pyright`_
    - _Requisitos: 8.1, 8.2, 8.3, 8.4_
    - _Depende de: 4.1_

- [ ] 5. Documentação, `ADR-0007` e Bump Sincronizado `0.4.0 -> 0.5.0`
  - [ ] 5.1 Escrever testes de documentação e sincronia em `tests/harness/test_check_structure.py` (devem falhar antes da implementação)
    - Adicionar testes verificando que `docs/CATALOG.md` lista exatamente todos os `9` gates do pack `python` (incluindo `py-alembic`), que `README.md` referencia `rules/github.md` (sem `github-ci.md`), que `docs/adr/0007-*.md` existe e que as invariantes (`52` skills, `10` guardas, `4` hooks, `dependencies = []`) permanecem intactas.
    - _Requisitos: 1.4, 3.5, 9.1, 9.3_
    - _Depende de: 4.2_
  - [ ] 5.2 Criar `ADR-0007`, atualizar documentação e executar o bump sincronizado `0.4.0 -> 0.5.0`
    - Criar `docs/adr/0007-packs-3layers-policies-and-mcp-tofu.md` documentando as 3 camadas, `MCP-03`, `MCP-02` e a expansão anti-tamper em `_guards_integrity.py`.
    - Atualizar `README.md` (corrigindo `rules/github.md` e refletindo a taxonomia de 3 camadas), `docs/CATALOG.md` (todos os `9` gates de `python`, Core Packs, Policies e `packs-contrib`) e `CHANGELOG.md` (entrada `0.5.0`).
    - Aplicar o bump sincronizado `0.4.0 -> 0.5.0` em todos os arquivos verificados por `changelog-version-sync` (`pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md` e testes de versão).
    - _Demo: `uv run pytest`, `uv run ruff check .`, `uv run pyright`, `uv run python scripts/harness/check_structure.py`, `uv run python harness/policies/release/scripts/check_changelog.py --check-version-sync --require-bump`_
    - _Requisitos: 1.4, 3.5, 9.1, 9.3_
    - _Depende de: 5.1_

- [ ] 6. Selagem humana da baseline anti-tamper (`ADR-0001`, `ADR-0005`, `ADR-0006`)
  - [ ] 6.1 Atualizar `harness/baseline.json` executando `uv run python scripts/harness/check_tamper.py --update`
    - _Executor: humano_
    - Confirmar `0` edições em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.
    - Selar os hashes atualizados dos 8 módulos editados em `scripts/harness/` (`catalog.py`, `config.py`, `init.py`, `verify.py`, `check_structure.py`, `_guards_integrity.py`, `mcp_catalog.py`, `doctor.py`).
    - _Demo: `uv run python scripts/harness/check_tamper.py` (exit `0`)_
    - _Requisitos: 9.2, 9.4_
    - _Depende de: 5.2_

- [ ] 7. Checkpoint final: `verify.py` completo (`15/15`) e auditoria independente (`code-reviewer` + `security-auditor`)
  - [ ] 7.1 Executar `verify.py` completo, revisar `git diff --stat`, obter auditoria independente e registrar evidência final em `progress.md`
    - Executar `uv run python scripts/harness/verify.py` após a última edição e confirmar `15/15` gates com `ALL GATES PASSED` e código `0`.
    - Releitura completa de `git diff --stat` confirmando zero arquivos fora do escopo, `0` linhas alteradas nos arquivos de governança humana pelos agentes e zero segredos ou enfraquecimento de sensores.
    - Obter `VEREDITO: PASS` independente do `code-reviewer` e do `security-auditor` em contexto novo e registrar a evidência final em `specs/wave-p2a-packs-3layers-mcp02/progress.md`.
    - _Demo: `uv run python scripts/harness/verify.py` (`15/15` `ALL GATES PASSED`, exit `0`)_
    - _Requisitos: 9.1, 9.2, 9.3, 9.4_
    - _Depende de: 6.1_

## Notas

- **Arquivos sob governança humana (`0` edições por agentes):** `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json` (atualizado exclusivamente pelo humano na tarefa `6.1`).
- **Fora de escopo desta onda:** Onda P2-B (`TOOL-01`..`TOOL-09`), Onda P3 (`CTX-01`..`CTX-05`), instalação global do plugin em `~/.gemini/config/` ou `~/.claude/` (Etapa 4) e adição de novos servidores além dos `14` existentes em `harness/mcp-catalog.toml`.
- **Restrições de testes:** todo teste deve ser 100% determinístico e offline (`tmp_path`, fakes, sem rede, sem relógio real, sem `sleep`); fixtures de `state_dir` usam `mode=0o700` e nenhum `# type: ignore` é permitido sem justificativa `>= 10` caracteres.
