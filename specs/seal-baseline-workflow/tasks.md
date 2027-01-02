# Plano de Tarefas: Selagem Humana de `harness/baseline.json` via `workflow_dispatch`

## Tarefas

- [x] 1. Documentar decisão arquitetural em `docs/adr/0022-workflow-dispatch-baseline-sealing.md`
  - Redigir `ADR-0022` seguindo o formato de `docs/adr/0012-release-automation-workflow.md`, registrando contexto, decisão (Opção A), preservação do `Guard 3` (`ASI03`), anti-TOCTOU obrigatório por `expected_sha`, guarda `refs/heads/main`, isolamento `stdlib-only` sem cache/token no step de selagem, neutralização de `.git/hooks` (`core.hooksPath=/dev/null`) e autenticação por `GIT_CONFIG_*`, exigência de ADR no diff, comportamento do `GITHUB_TOKEN` (não re-disparo de checks `on: pull_request` e procedimento de reexecução do CI) e atualização controlada de `tests/harness/test_workflows.py`.
  - Verificação: `uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 4.1, 4.4_

- [x] 2. Implementar `.github/workflows/seal-baseline.yml` e atualizar `tests/harness/test_workflows.py`
  - Atualizar `tests/harness/test_workflows.py` primeiro (Red -> Green) para declarar exatamente `["ci.yml", "release.yml", "seal-baseline.yml"]`, validar `permissions: {}` no topo e `contents: write` exclusivamente no job `seal` para `seal-baseline.yml` (mantendo `contents: read` para `ci.yml` e `release.yml`), manter proibição de `write-all`, `id-token`, `packages:` e `actions:`, pinagem SHA-40 e ausência de `${{` em `run:`.
  - Criar `.github/workflows/seal-baseline.yml` seguindo integralmente o design aprovado no Gate 2 (gatilho exclusivo `workflow_dispatch`, inputs obrigatórios `branch` e `expected_sha`, `permissions: {}`, `concurrency` com `cancel-in-progress: false`, job `seal` com `if: github.ref == 'refs/heads/main'`, `timeout-minutes: 10`, `permissions: contents: write`, validação Python pré-checkout, `actions/checkout` SHA-40 com `persist-credentials: false`, conferência de `HEAD == EXPECTED_SHA` e ADR em `docs/adr/` contra `origin/main`, selagem `python3` stdlib-only sem `GH_TOKEN`, commit exclusivo de `harness/baseline.json` com `-c core.hooksPath=/dev/null` e push via `GIT_CONFIG_*` + `::add-mask::` sem `--force`).
  - Verificação: `uv run pytest tests/harness/test_workflows.py -q && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 4.2, 4.4_
  - _Depende de: 1_

- [x] 3. Criar suíte determinística offline `tests/harness/test_seal_baseline_workflow.py`
  - Escrever testes offline determinísticos cobrindo: lint de `.github/workflows/seal-baseline.yml` via `harness/packs/github/scripts/check_github_workflows.py` com `strict_finops=True` (`0` violações), gatilho exclusivo `workflow_dispatch`, inputs obrigatórios `branch` e `expected_sha`, guarda `refs/heads/main`, `permissions: {}` no topo e `contents: write` apenas no job `seal`, ausência de `setup-uv` e cache, isolamento de `GH_TOKEN` fora do step de selagem, uso de `core.hooksPath=/dev/null`, `GIT_CONFIG_*` e `::add-mask::`, zero `${{` em `run:`, execução da lógica de validação de branch (`<= 128` chars, rejeição de `main`, `master`, `..`, `//`, `@{`, `/.`, `-`, `.lock`, `/` final) e `expected_sha`, execução comportamental em `tmp_path` sem rede das guardas de `expected_sha`, exigência de ADR em `docs/adr/` e checagem de `git status --porcelain` (no-op, apenas `harness/baseline.json`, arquivo extra sujo), e validação das seções essenciais do `ADR-0022`.
  - Verificação: `uv run pytest tests/harness/test_seal_baseline_workflow.py tests/harness/test_workflows.py -q && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 4.1, 4.3, 4.4_
  - _Depende de: 2_
