# ADR-0008: Padrão Prefer Binary, Fallback `stdlib` nos 9 Domínios de Gates (Onda P2-B)

- Date: 2026-12-30
- Status: Accepted

## Context

Após a reorganização em 3 camadas e governança MCP da Onda P2-A (`ADR-0007`, `0.5.0`), os gates de stack e domínio do **Kûara** (`kuara`) operavam majoritariamente via heurísticas puras em Python ou dependiam de scripts declarados em `package.json`. Esse modelo garantia portabilidade imediata, mas deixava de aproveitar analisadores especializados de alta precisão (`zizmor`, `actionlint`, `gitleaks`, `trufflehog`, `ty`, `basedpyright`, `osv-scanner`, `biome`, `oxlint`, `knip`, `stylelint`, `playwright` + `@axe-core/playwright`, `tflint`, `trivy`, `vacuum`, `oasdiff`, `TabularEditor3`/`TabularEditor`, `promptfoo`) quando já instalados localmente no ambiente do projeto ou em CI.

Ao mesmo tempo, o padrão precisa preservar integralmente os invariantes do Kûara:
- runtime estritamente `stdlib-only` (`[project] dependencies = []`, `[build-system] requires = []`);
- operação determinística *zero-install* sem invocação automática de instaladores ou gerenciadores remotos (`npx -y`, `uvx`, `pip install`, `@latest`);
- preservação de todas as regras exclusivas do Kûara (ex.: `FINOPS-001..010`, `AGENT-CI-001..004`, `TF001..TF004`, `pbip-sanity`, waivers `[[audit.exceptions]]` e filtros `[secrets]`);
- `52` skills em PT-BR, `3` camadas (`packs`, `packs-contrib`, `policies`), `10` guardas *fail-closed* e `4` hooks em `.agents/hooks.json`;
- governança humana estrita sobre `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json`.

## Decision

1. **`D1` — Padrão *Prefer Binary, Fallback `stdlib`* com Helper Autocontido e Contrato Transversal:**
   - Adotar o fluxo uniforme em duas camadas nos `9` domínios (`TOOL-01`..`TOOL-09`): (a) descoberta segura e execução delimitada de binários externos opcionais quando já presentes; e (b) execução garantida das regras exclusivas do Kûara e/ou do verificador `stdlib-only` no fallback (ou `SKIP` informativo em etapas puramente complementares como `node-dead-code` e `pbip-bpa`).
   - Em vez de criar um módulo compartilhado `scripts/harness/_binary_tools.py`, cada script de pack e `scripts/harness/check_secrets.py` implementa um helper leve autocontido (~25–35 linhas `stdlib-only`). Isso preserva `scripts/harness/cli.py` (`_PROTECTED_FILENAMES`) intocado sob governança humana, mantém `plugin/scripts/check_secrets.py` 100% standalone via `src/kuara/_build_backend.py` e respeita `tests/harness/test_security_fitness.py` (que proíbe imports estáticos de `scripts/harness/` nos scripts de pack).
   - O contrato uniforme de todos os `9` domínios é validado transversalmente por `tests/harness/test_binary_tools_contract.py` (inspeção AST/regex de `shell=False`, `timeout` numérico explícito, imports 100% `stdlib`, ausência de `npx -y`/`uvx`/`pip install`/`@latest` e testes comportamentais de `resolve_node_binary` em Windows/POSIX e anti-symlink).
   - *Alternativa descartada:* centralizar em `scripts/harness/_binary_tools.py` — exigiria editar `scripts/harness/cli.py`, alterar `src/kuara/_build_backend.py` e usar `importlib` dinâmico nos packs.

2. **Matriz dos 9 Domínios (`TOOL-01`..`TOOL-09`):**

| ID | Domínio / Pack | Script(s) e Gate(s) | Binário(s) Preferenciais | Fallback `stdlib` / Regras Preservadas |
| :--- | :--- | :--- | :--- | :--- |
| `TOOL-01` | `github` | `harness/packs/github/scripts/check_github_workflows.py` (`github-workflows-lint`) | `zizmor --offline --format plain`, `actionlint` (`timeout=60`) | Verificador `stdlib` sempre ativo (`no-tab`, `unpinned-action`, `permissions-write-all`, `missing-permissions`, `checkout-persist-credentials`, `FINOPS-001..010`, `AGENT-CI-001..004`, `# workflow-lint: allow`). |
| `TOOL-02` | `secrets` | `scripts/harness/check_secrets.py` (`secrets`) | `gitleaks detect --no-git`, `trufflehog filesystem --no-verification --no-update --json` (`timeout=60`, opt-out `--no-external-tools`) | Scanner `stdlib` sempre ativo + pós-filtragem por `[secrets]` (`target_rel_set`, `exempt_paths`, `secret-scan: allow`, `safe_values`/`safe_patterns`), deduplicação `(path, line)` e `scan_text()`/`secret_in_write` 100% em memória. |
| `TOOL-03` | `python` | `harness/packs/python/scripts/run_typecheck.py` (`py-types`), `harness/packs/python/scripts/audit_deps.py` (`py-audit`) | `ty -> basedpyright -> pyright` (`--checker auto\|ty\|basedpyright\|pyright`, `timeout=300`); `osv-scanner` (`timeout=600`) | Fallback `pyright` (`uv run pyright` ou `pyright`), fallback `pip-audit` compartilhando waivers `[[audit.exceptions]]`, falha explícita offline e 4 scripts `stdlib` (`check_test_determinism.py`, `check_test_integrity.py`, `verificar_comentarios.py`, `check_alembic_migrations.py`) intactos. |
| `TOOL-04` | `node` | `harness/packs/node/scripts/run_node_gate.py` (`node-lint`, `node-dead-code`) | `biome` -> `oxlint` (`node-lint`); `knip` (`node-dead-code`, `fast = false`, `timeout=300`) | Hardening de `load_package_scripts` (`MAX_PACKAGE_JSON_BYTES = 1_000_000`, rejeição de symlink e path escape), fallback para script `lint` de `package.json` ou `[node-gate] SKIP`. |
| `TOOL-05` | `web-ui` | `harness/packs/web-ui/scripts/check_web_ui.py` (`web-ui-sanity`, `fast = true`, `timeout=180`) | `biome`, `stylelint`, `playwright` + `@axe-core/playwright` (local contido em `resolved_root`) | Analisador estático `stdlib` sempre ativo: CSS (`transition: all`, `100vh` sem `dvh`/`svh`), DTCG (`*tokens*.json` com `$value`/`$type`) e a11y HTML/JSX/TSX/Vue (`img` sem `alt`, `html` sem `lang`, botão/link vazio, `input` sem label). |
| `TOOL-06` | `terraform` | `harness/packs/terraform/scripts/check_terraform_sanity.py` (`terraform-sanity`) | `tflint --format compact`, `trivy config --exit-code 1 --severity HIGH,CRITICAL` (`timeout=60`) | Inspeção de `*.tf` e `*.tofu` (`requires_glob = "**/*.tf, **/*.tofu"`), `TF001..TF004` + `# tf-sanity: ignore` sempre ativos e `terraform_guard.py` intacto. |
| `TOOL-07` | `api-contracts` | `harness/packs/api-contracts/scripts/check_openapi_contracts.py` (`openapi-lint`, `fast = true`, `timeout=180`) | `vacuum lint`, `oasdiff breaking` quando houver spec base (`timeout=60`) | Validador estático `stdlib` OpenAPI JSON/YAML (`openapi`/`swagger`, `info`, `paths`) sempre ativo; `check_contract_hashes.py` (`contract-hashes`) intacto. |
| `TOOL-08` | `bi-pbip` | `harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py` (`pbip-bpa`, `fast = false`, `timeout=300`) | `TabularEditor3` -> `TabularEditor` (`-TMDL -A` / `--bpa-rules`) | `SKIP` informativo (`exit 0`) quando ausente (Linux zero-.NET); `check_pbip_sanity.py` (`pbip-sanity`, `fast = true`) intacto. |
| `TOOL-09` | `ai-agents` | `harness/packs/ai-agents/scripts/check_ai_agents.py` (`ai-agents-sanity`, `fast = true`, `timeout=300`) | `promptfoo eval --no-progress-bar -c` (somente se binário local validado E `promptfooconfig.*` existirem) | Validação estática `stdlib` de `tools*.json`, `*.tools.json` e `*.agent.json` (JSON válido, campos obrigatórios, bloqueio de `npx -y`, `@latest`, `shell=True` e segredos literais); `scripts/harness/check_ai_query_guard.py` intacto. |

3. **Controles de Segurança e Execução Determinística (`TOOL-01`..`TOOL-09`):**
   - **Descoberta Node (`resolve_node_binary`):** procura primeiro em `<root>/node_modules/.bin/` na ordem Windows (`<name>.cmd`, `<name>.exe`, `<name>`) ou POSIX (`<name>`), exigindo `candidate.resolve(strict=True).is_file()` e `is_relative_to(resolved_root)` (anti-symlink escape) antes do fallback para `shutil.which(name)`.
   - **Descoberta nativa (`resolve_native_binary`):** usa estritamente `shutil.which(name)` (nunca busca em `node_modules/.bin/`).
   - **Subprocessos delimitados:** todas as invocações usam `subprocess.run(list(argv), ..., shell=False, timeout=<N>, check=False)` com `# Bandit B603` justificado, proibição absoluta de `npx -y`, `uvx`, `pip install` e `@latest`, e falha explícita em `TimeoutExpired`/`OSError`.
   - **Segredos estritamente offline (`TOOL-02`):** `gitleaks detect --no-git` (com `tempfile.TemporaryDirectory()` limpo em `finally`) e `trufflehog filesystem --no-verification --no-update --json`, sem saída bruta do segredo no `stdout`.

4. **Governança Humana e Bump Sincronizado `0.5.0 -> 0.6.0`:**
   - **Zero edições por agentes** em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.
   - Atualização de `harness/baseline.json` isolada na tarefa humana (`- _Executor: humano_`) via `uv run python scripts/harness/check_tamper.py --update` após alterações em `scripts/harness/check_secrets.py` (`TOOL-02`) e `scripts/harness/doctor.py` (`KIT_VERSION = "0.6.0"`).
   - Bump sincronizado `0.5.0 -> 0.6.0` em `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `docs/CATALOG.md` e `CHANGELOG.md`.

## Consequences

- **Profundidade com zero-install:** ambientes locais e CIs com binários especializados instalados ganham análise avançada sem custo de configuração, enquanto ambientes mínimos continuam 100% funcionais com os verificadores `stdlib-only` e todas as regras exclusivas do Kûara ativas.
- **Segurança da cadeia de suprimentos e fronteiras:** contenção de symlinks em `node_modules/.bin/`, execução offline de `gitleaks`/`trufflehog`, bloqueio de `npx -y`/`uvx`/`pip install`/`@latest` e `timeout` explícito mitigam `ASI02`, `LLM02`, `LLM05`, `LLM10` e `CWE-59`/`CWE-22`.
- **Proibições:** nenhum script de gate pode adicionar dependências em `pyproject.toml`, disparar downloads automáticos em runtime ou alterar os arquivos protegidos sob governança humana; `harness/baseline.json` é selado exclusivamente pelo mantenedor humano via `check_tamper.py --update`.
