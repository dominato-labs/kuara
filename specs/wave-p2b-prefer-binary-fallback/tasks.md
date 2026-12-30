# Plano de Implementação: Onda P2-B — Padrão "Prefer Binary, Fallback `stdlib`" (v0.6.0)

## Visão Geral

Este plano fatiado implementa os **Requisitos 1 a 10** (`1.1..10.7`) e o design aprovado da **Onda P2-B** (`0.5.0 -> 0.6.0`, `ADR-0008`) em 7 blocos verticais sequenciais, mantendo o runtime `stdlib-only` (`[project] dependencies = []`, `[build-system] requires = []`), as `52` skills em PT-BR, as `3` camadas (`packs`, `packs-contrib`, `policies`), os `10` guardas *fail-closed*, os `4` hooks e a governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json`):

1. **Bloco 1 — `TOOL-01` (`github`) e `TOOL-02` (`secrets`)**: `zizmor`/`actionlint` em `check_github_workflows.py` e `gitleaks`/`trufflehog` estritamente offline em `check_secrets.py`.
2. **Bloco 2 — `TOOL-03` (`python`) e `TOOL-04` (`node`)**: `run_typecheck.py` (`ty -> basedpyright -> pyright`), `osv-scanner` em `audit_deps.py`, hardening de `package.json`, `biome`/`oxlint` e `knip` (`node-dead-code`).
3. **Bloco 3 — `TOOL-05` (`web-ui`) e `TOOL-06` (`terraform`)**: gate híbrido `web-ui-sanity` e `tflint`/`trivy config` + `*.tofu` em `check_terraform_sanity.py`.
4. **Bloco 4 — `TOOL-07` (`api-contracts`), `TOOL-08` (`bi-pbip`) e `TOOL-09` (`ai-agents`)**: gates dedicados `openapi-lint` (`vacuum`/`oasdiff`), `pbip-bpa` (`TabularEditor3`/`TabularEditor`) e `ai-agents-sanity` (`promptfoo` local + schemas estáticos).
5. **Bloco 5 — Contrato Transversal, Documentação, `ADR-0008` e Bump `0.5.0 -> 0.6.0`**: suíte transversal `test_binary_tools_contract.py`, `ADR-0008`, `README.md`, `docs/CATALOG.md`, `CHANGELOG.md` e bump sincronizado de versão.
6. **Bloco 6 — Selagem Humana (`- _Executor: humano_`)**: único nó humano para regenerar `harness/baseline.json` via `check_tamper.py --update`.
7. **Bloco 7 — Checkpoint Final e Revisão Independente**: `verify.py` completo (`15/15`), releitura de `git diff --stat` e auditoria independente (`code-reviewer` + `security-auditor`).

Regras do plano:

- Em cada fatia de implementação (`1.1` a `5.1`), o `implementer` executa o ciclo **TDD Red -> Green** completo no mesmo turno: escreve primeiro os testes determinísticos offline (falhando antes da mudança), implementa a funcionalidade com helper autocontido (Decisão D1) e executa a verificação antes de avançar.
- As dependências (`_Depende de:_`) apontam exclusivamente para trás, sem ciclos e sem tarefas opcionais.
- Durante os blocos `1` a `4` e a tarefa `5.1`, a versão do repositório permanece `0.5.0` para manter `changelog-version-sync` verde; o bump sincronizado `0.5.0 -> 0.6.0` ocorre exclusivamente em `5.2`.
- **Atomicidade de executor:** a tarefa `6.1` é o único nó `- _Executor: humano_` e antecede `7.1` via `_Depende de: 6.1_`. Após `1.2` (`check_secrets.py`) e `5.2` (`doctor.py`), apenas `check_tamper` aguarda a selagem humana em `6.1`.

## Tarefas

- [x] 1. Bloco 1 — `TOOL-01` (`github`) e `TOOL-02` (`secrets`)
  - [x] 1.1 `TOOL-01` (`github`): Integrar `zizmor` e `actionlint` opcionais em `harness/packs/github/scripts/check_github_workflows.py` (TDD Red -> Green)
    - **TDD Red:** atualizar `tests/harness/test_pack_github.py` com testes determinísticos offline cobrindo: `zizmor` (`--offline --format plain`) e/ou `actionlint` presentes via `which`/`runner` injetados reportando violação (`exit 1`), execução obrigatória contínua de `FINOPS-001..010` e `AGENT-CI-001..004` mesmo com binários presentes, fallback `stdlib` completo com `PATH` vazio + aviso informativo (`exit 0` quando limpo), e falha explícita em `TimeoutExpired`/`OSError` sem `npx -y`/`uvx`.
    - **Green:** evoluir `harness/packs/github/scripts/check_github_workflows.py` com helper autocontido (`resolve_native_binary`, `run_tool` com `argv` em lista, `shell=False`, `timeout=60` e `# Bandit B603` justificado), mantendo intactas todas as regras `stdlib` (`no-tab`, `unpinned-action`, `permissions-write-all`, `missing-permissions`, `checkout-persist-credentials`, `FINOPS-001..010`, `AGENT-CI-001..004` e `# workflow-lint: allow`).
    - _Verificação: `uv run pytest tests/harness/test_pack_github.py -q && uv run ruff check harness/packs/github/scripts/check_github_workflows.py tests/harness/test_pack_github.py && uv run pyright harness/packs/github/scripts/check_github_workflows.py tests/harness/test_pack_github.py && uv run python scripts/harness/verify.py --fast`_
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 10.1, 10.2, 10.5_
  - [x] 1.2 `TOOL-02` (`secrets`): Integrar `gitleaks` e `trufflehog` estritamente offline em `scripts/harness/check_secrets.py` (TDD Red -> Green)
    - **TDD Red:** atualizar `tests/harness/test_check_secrets.py` (e confirmar build standalone em `tests/harness/test_packaging_cli.py`) cobrindo: `gitleaks` (`detect --no-git --source ... --report-format json --report-path <tmp> --no-banner --exit-code 0`, tratando arquivo JSON ausente, vazio, `null` ou `[]` como `0` achados), `trufflehog` (`filesystem --no-verification --no-update --json`, NDJSON offline sem rede), pós-filtragem obrigatória por `[secrets]` (`target_rel_set`, `exempt_paths`, `secret-scan: allow`, `safe_values`/`safe_patterns`), deduplicação por `(path, line)`, ausência do valor bruto do segredo no stdout, flag `--no-external-tools`, fallback `stdlib` com `PATH` vazio, `scan_text`/`secret_in_write` 100% em memória sem subprocessos, e build via `src/kuara/_build_backend.py` sem cópia versionada em `plugin/scripts/`.
    - **Green:** evoluir `scripts/harness/check_secrets.py` (100% `stdlib-only`, sem novos imports fora da stdlib, `tempfile.TemporaryDirectory()` limpo em `finally`, `shell=False`, `timeout=60`, `# Bandit B603` justificado), preservando `scan_text()` e `scripts/harness/_guards_secrets.py` intactos.
    - _Verificação: `uv run pytest tests/harness/test_check_secrets.py tests/harness/test_packaging_cli.py -q && uv run ruff check scripts/harness/check_secrets.py tests/harness/test_check_secrets.py && uv run pyright scripts/harness/check_secrets.py tests/harness/test_check_secrets.py && uv run python scripts/harness/check_secrets.py`_
    - _Requisitos: 2.1, 2.2, 2.3, 2.4, 10.1, 10.2, 10.5_
    - _Depende de: 1.1_

- [x] 2. Bloco 2 — `TOOL-03` (`python`) e `TOOL-04` (`node`)
  - [x] 2.1 `TOOL-03` (`python`): Criar `run_typecheck.py` (`ty -> basedpyright -> pyright`) e integrar `osv-scanner` preferencial em `audit_deps.py` (TDD Red -> Green)
    - **TDD Red:** atualizar `tests/harness/test_pack_python.py` cobrindo: `run_typecheck.py` com `--checker auto|ty|basedpyright|pyright`, ordem `ty -> basedpyright -> pyright` (`uv run pyright` quando `uv` + `pyproject.toml`/`uv.lock` existirem, senão `pyright`), códigos de saída (`0`/`1`/`2`) e timeout; `audit_deps.py` com `osv-scanner` JSON convertido para `ReportedVulnerability` aplicando integralmente waivers `[[audit.exceptions]]` (`id`, `reason >= 10`, `expires_at <= 90`, `only_when_unfixed`, `adr`, `package`), fallback `pip-audit` com `osv-scanner` ausente, falha explícita offline (`exit 1`) e preservação intacta dos 4 scripts `stdlib` (`check_test_determinism.py`, `check_test_integrity.py`, `verificar_comentarios.py`, `check_alembic_migrations.py`).
    - **Green:** criar `harness/packs/python/scripts/run_typecheck.py` (`stdlib-only`, `shell=False`, `timeout=300`), atualizar o comando do gate `py-types` em `harness/packs/python/pack.toml` (mantendo os 9 nomes em `EXPECTED_GATES["python"]`) e evoluir `harness/packs/python/scripts/audit_deps.py` para suportar `osv-scanner` preferencial + fallback `pip-audit` compartilhando o mesmo motor de waivers.
    - _Verificação: `uv run pytest tests/harness/test_pack_python.py tests/harness/test_profiles.py -q && uv run ruff check harness/packs/python/scripts tests/harness/test_pack_python.py && uv run pyright harness/packs/python/scripts tests/harness/test_pack_python.py`_
    - _Requisitos: 3.1, 3.2, 3.3, 3.4, 10.1, 10.2, 10.5_
    - _Depende de: 1.2_
  - [x] 2.2 `TOOL-04` (`node`): Hardening em `load_package_scripts`, `biome`/`oxlint` preferenciais em `node-lint` e gate `node-dead-code` (`knip`) (TDD Red -> Green)
    - **TDD Red:** atualizar `tests/harness/test_pack_node.py` e `EXPECTED_GATES["node"]` em `tests/harness/test_profiles.py` cobrindo: rejeição com `ValueError` (`exit 1`) em `load_package_scripts` para `package.json` symlink, escape de `resolved_root` ou tamanho `> 1_000_000` bytes; `node-lint` com `biome` e `oxlint` via `node_modules/.bin/` (Windows `.cmd`/`.exe` + POSIX, rejeitando symlink externo) e `PATH`, fallback para script `lint` de `package.json`, e `[node-gate] SKIP` (`exit 0`) quando ambos ausentes; `node-dead-code` com `knip` presente (`exit 0`/`1`) e ausente (`SKIP`, `exit 0`); proibição absoluta de `npx -y` e `@latest`.
    - **Green:** evoluir `harness/packs/node/scripts/run_node_gate.py` com `MAX_PACKAGE_JSON_BYTES = 1_000_000`, hardening de `load_package_scripts`, `resolve_node_binary` anti-symlink, `biome -> oxlint -> package.json` em `lint`, subcomando `dead-code` (`knip`, `timeout=300`), e registrar `node-dead-code` (`fast = false`, `timeout = 300`, `requires_glob = "package.json"`) em `harness/packs/node/pack.toml`.
    - _Verificação: `uv run pytest tests/harness/test_pack_node.py tests/harness/test_profiles.py -q && uv run ruff check harness/packs/node/scripts/run_node_gate.py tests/harness/test_pack_node.py tests/harness/test_profiles.py && uv run pyright harness/packs/node/scripts/run_node_gate.py tests/harness/test_pack_node.py tests/harness/test_profiles.py`_
    - _Requisitos: 4.1, 4.2, 4.3, 4.4, 10.1, 10.2, 10.5_
    - _Depende de: 2.1_

- [x] 3. Bloco 3 — `TOOL-05` (`web-ui`) e `TOOL-06` (`terraform`)
  - [x] 3.1 `TOOL-05` (`web-ui`): Criar gate híbrido `web-ui-sanity` em `harness/packs/web-ui/scripts/check_web_ui.py` (TDD Red -> Green)
    - **TDD Red:** criar `tests/harness/test_pack_web_ui.py` e atualizar `EXPECTED_GATES["web-ui"]` e `FAST_GATES` em `tests/harness/test_profiles.py` cobrindo: registro de `web-ui-sanity` em `harness/packs/web-ui/pack.toml` com `requires_glob = "**/*.html, **/*.css, **/*.tsx, **/*.jsx, **/*.vue, **/*tokens*.json"` e `SKIPPED` quando sem arquivos correspondentes; invocação de `biome`, `stylelint` e `playwright`+`@axe-core/playwright` locais validados anti-symlink com `shell=False` e `timeout` explícito; analisador estático `stdlib-only` em fallback (CSS `transition: all` e `100vh` sem `dvh`/`svh`, DTCG `*tokens*.json` com `$value`/`$type`, HTML/JSX/TSX/Vue `<img>` sem `alt`, `<html>` sem `lang`, `<button>`/`<a>` sem rótulo acessível, `<input>` sem label) reportando `arquivo:linha: [regra] mensagem` (`exit 1`) e `exit 0` quando limpo.
    - **Green:** criar `harness/packs/web-ui/scripts/check_web_ui.py` (`stdlib-only`, `resolve_node_binary` anti-symlink, validação de `<root>/node_modules/@axe-core/playwright` contido em `resolved_root`, analisador estático CSS/DTCG/a11y sempre ativo) e registrar o gate `web-ui-sanity` (`group = "stack"`, `fast = true`, `timeout = 180`) em `harness/packs/web-ui/pack.toml`.
    - _Verificação: `uv run pytest tests/harness/test_pack_web_ui.py tests/harness/test_profiles.py -q && uv run ruff check harness/packs/web-ui/scripts/check_web_ui.py tests/harness/test_pack_web_ui.py tests/harness/test_profiles.py && uv run pyright harness/packs/web-ui/scripts/check_web_ui.py tests/harness/test_pack_web_ui.py tests/harness/test_profiles.py`_
    - _Requisitos: 5.1, 5.2, 5.3, 5.4, 10.1, 10.2, 10.5_
    - _Depende de: 2.2_
  - [x] 3.2 `TOOL-06` (`terraform`): Suporte a `*.tofu` e `tflint`/`trivy config` opcionais em `harness/packs/terraform/scripts/check_terraform_sanity.py` (TDD Red -> Green)
    - **TDD Red:** atualizar `tests/harness/test_terraform_pack.py` cobrindo: inspeção de arquivos `*.tf` e `*.tofu`, `requires_glob = "**/*.tf, **/*.tofu"` em `harness/packs/terraform/pack.toml`, execução de `tflint --format compact` e `trivy config --exit-code 1 --severity HIGH,CRITICAL` quando presentes no `PATH` (`exit 1` em violação ou timeout), preservação obrigatória de `TF001..TF004` e `# tf-sanity: ignore <motivo>` em ambos os modos (binário e fallback `PATH` vazio), e integridade 100% `stdlib-only` *fail-closed* de `harness/packs/terraform/scripts/terraform_guard.py`.
    - **Green:** evoluir `harness/packs/terraform/scripts/check_terraform_sanity.py` para coletar `*.tf` + `*.tofu` e invocar `tflint`/`trivy config` opcionais (`shell=False`, `timeout=60`, `# Bandit B603`), atualizar `requires_glob = "**/*.tf, **/*.tofu"` em `harness/packs/terraform/pack.toml` e manter `terraform_guard.py` intocado.
    - _Verificação: `uv run pytest tests/harness/test_terraform_pack.py tests/harness/test_profiles.py -q && uv run ruff check harness/packs/terraform/scripts/check_terraform_sanity.py tests/harness/test_terraform_pack.py && uv run pyright harness/packs/terraform/scripts/check_terraform_sanity.py tests/harness/test_terraform_pack.py`_
    - _Requisitos: 6.1, 6.2, 6.3, 6.4, 10.1, 10.2, 10.5_
    - _Depende de: 3.1_

- [x] 4. Bloco 4 — `TOOL-07` (`api-contracts`), `TOOL-08` (`bi-pbip`) e `TOOL-09` (`ai-agents`)
  - [x] 4.1 `TOOL-07` (`api-contracts`): Criar gate `openapi-lint` (`vacuum` + `oasdiff breaking` + fallback `stdlib`) preservando `check_contract_hashes.py` (TDD Red -> Green)
    - **TDD Red:** criar `tests/harness/test_pack_api_contracts.py` e atualizar `EXPECTED_GATES["api-contracts"]` e `FAST_GATES` em `tests/harness/test_profiles.py` cobrindo: `vacuum lint` presente/ausente, `oasdiff breaking` com spec base identificável (`--base` ou `<stem>.base.<ext>`) e aviso limpo quando sem base, fallback estático `stdlib` validando OpenAPI JSON/YAML (`openapi`/`swagger`, `info`, `paths`), tratamento de timeout/erro, e preservação integral de `check_contract_hashes.py` (`--write`, LF, falha em divergência de `.sha256`).
    - **Green:** criar `harness/packs/api-contracts/scripts/check_openapi_contracts.py` (`stdlib-only`, `shell=False`, `timeout=60`, `# Bandit B603`), registrar `openapi-lint` (`group = "stack"`, `fast = true`, `timeout = 180`, `requires_glob = "**/openapi*.y*ml, **/openapi*.json, contracts/**/*.y*ml"`) em `harness/packs/api-contracts/pack.toml` e manter `check_contract_hashes.py` intacto.
    - _Verificação: `uv run pytest tests/harness/test_pack_api_contracts.py tests/harness/test_domain_packs.py tests/harness/test_profiles.py -q && uv run ruff check harness/packs/api-contracts/scripts/check_openapi_contracts.py tests/harness/test_pack_api_contracts.py && uv run pyright harness/packs/api-contracts/scripts/check_openapi_contracts.py tests/harness/test_pack_api_contracts.py`_
    - _Requisitos: 7.1, 7.2, 7.3, 7.4, 10.1, 10.2, 10.5_
    - _Depende de: 3.2_
  - [x] 4.2 `TOOL-08` (`bi-pbip`): Criar gate complementar `pbip-bpa` (`TabularEditor3`/`TabularEditor`) preservando `check_pbip_sanity.py` (TDD Red -> Green)
    - **TDD Red:** criar `tests/harness/test_pack_bi_pbip.py` e atualizar `EXPECTED_GATES["bi-pbip"]` em `tests/harness/test_profiles.py` (sem incluir `pbip-bpa` em `FAST_GATES`) cobrindo: descoberta `TabularEditor3 -> TabularEditor` via `which` executando `[te_bin, model_dir, "-TMDL", "-A"]` (e `--bpa-rules`) com `shell=False` e `timeout=300`, `SKIP` informativo com `exit 0` quando ausentes (Linux zero-.NET), falha em violação ou timeout, e preservação integral de `check_pbip_sanity.py` (TMDL tab, `dax-divide`/`dax-iferror`/`dax-var-return`, `$schema` PBIR, PII em filtros JSON, baseline DAX).
    - **Green:** criar `harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py` (`stdlib-only`), registrar `pbip-bpa` (`group = "stack"`, `fast = false`, `timeout = 300`, `requires_glob = "**/*.tmdl, **/*.pbip"`) em `harness/packs-contrib/bi-pbip/pack.toml` e manter `check_pbip_sanity.py` intacto.
    - _Verificação: `uv run pytest tests/harness/test_pack_bi_pbip.py tests/harness/test_domain_packs.py tests/harness/test_profiles.py -q && uv run ruff check harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py tests/harness/test_pack_bi_pbip.py && uv run pyright harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py tests/harness/test_pack_bi_pbip.py`_
    - _Requisitos: 8.1, 8.2, 8.3, 10.1, 10.2, 10.5_
    - _Depende de: 4.1_
  - [x] 4.3 `TOOL-09` (`ai-agents`): Criar gate `ai-agents-sanity` (`promptfoo` local + schemas estáticos) preservando `check_ai_query_guard.py` (TDD Red -> Green)
    - **TDD Red:** criar `tests/harness/test_pack_ai_agents.py` e atualizar `EXPECTED_GATES["ai-agents"]` e `FAST_GATES` em `tests/harness/test_profiles.py` cobrindo: invocação de `promptfoo eval --no-progress-bar -c <config>` somente quando binário local validado anti-symlink E `promptfooconfig.*` existirem (nunca `npx`/`npx -y`/`promptfoo@latest`), aviso informativo + fallback estático `stdlib` quando qualquer um estiver ausente, validação estrita de `tools*.json`/`*.tools.json`/`*.agent.json` (JSON válido, `name`/`description`/`parameters|inputSchema`, rejeição de `npx -y`, `@latest`, `shell=True` e segredos literais), e preservação integral de `scripts/harness/check_ai_query_guard.py`.
    - **Green:** criar `harness/packs/ai-agents/scripts/check_ai_agents.py` (`stdlib-only`, `resolve_node_binary` anti-symlink, `shell=False`, `timeout=240`, `# Bandit B603`), registrar `ai-agents-sanity` (`group = "stack"`, `fast = true`, `timeout = 300`, `requires_glob = "**/promptfooconfig.*, **/tools*.json, **/*.tools.json, **/*.agent.json"`) em `harness/packs/ai-agents/pack.toml` e manter `scripts/harness/check_ai_query_guard.py` intacto.
    - _Verificação: `uv run pytest tests/harness/test_pack_ai_agents.py tests/harness/test_check_ai_query_guard.py tests/harness/test_profiles.py -q && uv run ruff check harness/packs/ai-agents/scripts/check_ai_agents.py tests/harness/test_pack_ai_agents.py && uv run pyright harness/packs/ai-agents/scripts/check_ai_agents.py tests/harness/test_pack_ai_agents.py`_
    - _Requisitos: 9.1, 9.2, 9.3, 9.4, 10.1, 10.2, 10.5_
    - _Depende de: 4.2_

- [x] 5. Bloco 5 — Contrato Transversal, Documentação, `ADR-0008` e Bump `0.5.0 -> 0.6.0` (pré-humano)
  - [x] 5.1 Criar suíte transversal `tests/harness/test_binary_tools_contract.py` validando todos os 9 domínios e invariantes do harness
    - Inspecionar via AST/regex todos os scripts dos 9 domínios (`TOOL-01` a `TOOL-09`) verificando: ausência de `npx -y`, `uvx`, `pip install`, `@latest` e `shell=True`; presença de `timeout` numérico explícito em toda chamada `subprocess.run`; ausência de imports fora da stdlib.
    - Validar comportamentalmente o helper `resolve_node_binary` nos domínios Node (`TOOL-04`, `TOOL-05`, `TOOL-09`) em simulação Windows (`.cmd`, `.exe`) e POSIX, incluindo rejeição de symlink escapando de `resolved_root`.
    - Verificar invariantes transversais: `[project] dependencies = []` e `[build-system] requires = []` em `pyproject.toml`, `52` skills em PT-BR, `3` camadas (`packs`, `packs-contrib`, `policies`), `10` guardas *fail-closed*, `4` hooks em `.agents/hooks.json`, e `0` alterações nos arquivos sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`).
    - _Verificação: `uv run pytest tests/harness/test_binary_tools_contract.py tests/harness/test_security_fitness.py tests/harness/test_check_structure.py -q && uv run ruff check tests/harness/test_binary_tools_contract.py && uv run pyright tests/harness/test_binary_tools_contract.py`_
    - _Requisitos: 10.1, 10.2, 10.3, 10.4, 10.5_
    - _Depende de: 4.3_
  - [x] 5.2 Redigir `ADR-0008`, atualizar documentação (`README.md`, `docs/CATALOG.md`, `CHANGELOG.md`) e executar o bump sincronizado `0.5.0 -> 0.6.0`
    - Criar `docs/adr/0008-prefer-binary-fallback-stdlib.md` documentando o padrão **Prefer Binary, Fallback `stdlib`**, a Decisão D1 (helper autocontido + contrato transversal), a matriz dos 9 domínios (`TOOL-01`..`TOOL-09`) e os controles de segurança.
    - Atualizar `README.md`, `docs/CATALOG.md` (novos gates `node-dead-code`, `web-ui-sanity`, `openapi-lint`, `pbip-bpa`, `ai-agents-sanity`, `run_typecheck.py` e `*.tofu`) e `CHANGELOG.md` (seção `[0.6.0]`).
    - Aplicar o bump sincronizado `0.5.0 -> 0.6.0` em `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py` (`KIT_VERSION = "0.6.0"`) e testes de versão (`tests/harness/test_packaging_cli.py`, `tests/harness/test_doctor.py` e demais referências verificadas por `version-bump`).
    - _Verificação: `uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run python scripts/harness/check_structure.py && uv run python harness/policies/release/scripts/check_changelog.py --check-version-sync --require-bump`_
    - _Requisitos: 10.3, 10.6_
    - _Depende de: 5.1_

- [x] 6. Bloco 6 — Selagem humana da baseline anti-tamper (`ADR-0001`, `ADR-0005`, `ADR-0006`)
  - [x] 6.1 Selar `harness/baseline.json` via `uv run python scripts/harness/check_tamper.py --update`
    - _Executor: humano_
    - Confirmar via `git diff --stat` que houve `0` linhas editadas em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.
    - Executar `uv run python scripts/harness/check_tamper.py --update` para selar os hashes atualizados de `scripts/harness/check_secrets.py` (`TOOL-02`) e `scripts/harness/doctor.py` (`KIT_VERSION = "0.6.0"`).
    - _Verificação: `uv run python scripts/harness/check_tamper.py`_
    - _Requisitos: 10.4_
    - _Depende de: 5.2_

- [x] 7. Bloco 7 — Checkpoint Final e Revisão Independente
  - [x] 7.1 Executar `verify.py` completo (`15/15`), revisar `git diff --stat`, conduzir auditoria independente (`code-reviewer` + `security-auditor`) e registrar evidência final
    - Executar `uv run python scripts/harness/verify.py` após a última edição e confirmar `15/15` gates verdes (`ALL GATES PASSED`, código `0`).
    - Releitura completa de `git diff --stat` confirmando zero arquivos fora do escopo, `0` linhas alteradas por agentes nos arquivos sob governança humana e zero segredos ou enfraquecimento de sensores.
    - Conduzir revisão independente em contexto novo com `code-reviewer` e `security-auditor` até obter `VEREDITO: PASS` em ambos e registrar a evidência final em `specs/wave-p2b-prefer-binary-fallback/progress.md`.
    - _Verificação: `uv run python scripts/harness/verify.py`_
    - _Requisitos: 10.4, 10.7_
    - _Depende de: 6.1_

## Notas

- **Arquivos sob governança humana (`0` edições por agentes):** `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json` (selado exclusivamente pelo humano na tarefa `6.1`).
- **Fora de escopo desta onda:** Onda P3 (`CTX-01`..`CTX-05`, `skills-ref`, `tests/skill_evals/`, Delta Specs), Etapa 4 (deploy global em `~/.gemini/config/` ou `~/.claude/`), instalação automática de binários (`npx -y`, `uvx`, `pip install`, `@latest`) e adição de dependências de runtime em `pyproject.toml`.
- **Disciplina de testes:** todo teste deve ser 100% determinístico e offline (`tmp_path`, `monkeypatch` em `shutil.which`, runners injetados, sem rede real, sem relógio real, sem `sleep`, sem `skip`).
