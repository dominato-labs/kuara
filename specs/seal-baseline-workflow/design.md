# Design: Selagem Humana de `harness/baseline.json` via `workflow_dispatch`

## Visão Geral e Arquitetura

O workflow `.github/workflows/seal-baseline.yml` separa estritamente a **computação** da baseline (onde o código da branch alvo é executado em um job `compute` com `permissions: contents: read`) da **publicação** do commit (em um job `publish` isolado, em runner limpo sem `uses:`, protegido pelo GitHub Environment `baseline-sealing` com aprovação humana obrigatória e única permissão `contents: write`).

```mermaid
flowchart TD
    A["Disparo workflow_dispatch em main (branch, expected_sha)"] --> B{"github.ref == refs/heads/main?"}
    B -- Não --> Z["Jobs ignorados"]
    B -- Sim --> C["Job compute (contents: read): validar TARGET_BRANCH e EXPECTED_SHA"]
    C --> D["actions/checkout refs/heads/branch (SHA-40, persist-credentials: false)"]
    D --> E["Conferir HEAD == EXPECTED_SHA, fetch origin/main e exigir ADR"]
    E --> F["Step sem GH_TOKEN: python3 check_tamper.py --update && check_controls.py"]
    F --> G{"git status --porcelain"}
    G -- Vazio --> NOOP["changed=false (exit 0; publish ignorado)"]
    G -- Outro arquivo sujo --> FAIL1["Falha (exit 1)"]
    G -- Apenas harness/baseline.json --> H["Validar schema JSON v2 e exportar baseline_b64 + baseline_sha256"]
    H --> I["GitHub Environment baseline-sealing: aprovacao humana obrigatoria"]
    I --> J["Job publish (runner limpo, zero uses:, contents: write)"]
    J --> K["Revalidar inputs, SHA-256 e schema JSON v2"]
    K --> L["Repo Git temporario limpo + ls-remote == EXPECTED_SHA"]
    L --> M["Validar baseline vs EXPECTED_SHA via trusted-main/scripts/harness/check_tamper.py + guarda anti-symlink"]
    M --> N["Commit filho de EXPECTED_SHA + push --force-with-lease=ref:EXPECTED_SHA via GIT_CONFIG_*"]
```

## Componentes e Contratos

### 1. `.github/workflows/seal-baseline.yml`

- **Gatilho:** exclusivamente `workflow_dispatch:` com:
  - `branch`: `type: string`, `required: true`.
  - `expected_sha`: `type: string`, `required: true`.
- **Permissões e concorrência:**
  - Nível do workflow: `permissions: {}`.
  - `concurrency:` com `group: seal-baseline-${{ inputs.branch }}` e `cancel-in-progress: false`.
  - Sem `env:` global em nenhum job.
- **Job 1: `compute`** (`if: github.ref == 'refs/heads/main'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 10`, `permissions: contents: read`):
  - **Outputs:** `changed`, `baseline_b64`, `baseline_sha256`.
  - **Step 1 (`Validate inputs`):** recebe `TARGET_BRANCH` e `EXPECTED_SHA` via `env:`; valida `TARGET_BRANCH` (`<= 128` chars, `^(feat|fix|chore)/[A-Za-z0-9._/-]+$`, rejeita `main`, `master`, `..`, `//`, `@{`, `/.`, `-`, `.lock`, `/` final, segmentos iniciados por `.` ou terminados em `.lock`) e `EXPECTED_SHA` (`^[0-9a-f]{40}$`) antes do checkout.
  - **Step 2 (`Checkout target branch`):** `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1` com `ref: refs/heads/${{ inputs.branch }}`, `fetch-depth: 0`, `persist-credentials: false`. Sem `setup-uv` e sem cache (`FINOPS-003`).
  - **Step 3 (`Verify expected SHA and ADR presence`):** confere `HEAD == EXPECTED_SHA`, faz `git fetch` de `origin/main` via `GIT_CONFIG_*` + `::add-mask::` + `-c core.hooksPath=/dev/null -c core.fsmonitor=false` e exige ao menos um arquivo `docs/adr/*.md` (excluindo `docs/adr/0000-template.md`) em `origin/main...HEAD`.
  - **Step 4 (`Seal baseline and verify controls`):** **sem `GH_TOKEN` / `GITHUB_TOKEN` no `env:`**; executa `python3 scripts/harness/check_tamper.py --update` e `python3 scripts/harness/check_controls.py`.
  - **Step 5 (`Validate and export sealed baseline`, `id: export`):** verifica `git -c core.hooksPath=/dev/null -c core.fsmonitor=false status --porcelain`:
    - Vazio -> grava `changed=false` em `$GITHUB_OUTPUT` e `exit 0`.
    - Qualquer arquivo diferente de `harness/baseline.json` -> `exit 1`.
    - Apenas `harness/baseline.json` -> valida em Python o JSON v2 (`version == 2`, `files` dict não vazio, chaves monitoradas válidas sem `..` ou prefixo `/`, digests `^[0-9a-f]{64}$`, tamanho `<= 65536` bytes), calcula `baseline_b64` e `baseline_sha256` e grava `changed=true`, `baseline_b64` e `baseline_sha256` em `$GITHUB_OUTPUT`.
- **Job 2: `publish`** (`needs: compute`, `if: github.ref == 'refs/heads/main' && needs.compute.outputs.changed == 'true'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 5`, `environment: baseline-sealing`, `permissions: contents: write`):
  - **Runner limpo e zero `uses:`:** não faz `actions/checkout` da branch alvo nem executa nenhum código vindo da branch alvo.
  - **Step único (`Verify remote SHA and publish sealed baseline`):** recebe `TARGET_BRANCH`, `EXPECTED_SHA`, `BASELINE_B64`, `BASELINE_SHA256` e `GH_TOKEN: ${{ github.token }}` via `env:` do step.
    1. Revalida em Python (`python3 - <<'PY'`): formato de `TARGET_BRANCH` e `EXPECTED_SHA`, decodificação estrita de `BASELINE_B64`, integridade `sha256(decoded) == BASELINE_SHA256` e esquema JSON v2 estrito (`version == 2`, `files` dict não vazio, caminhos monitorados válidos e digests `^[0-9a-f]{64}$`), gravando o payload validado em arquivo temporário fora do workspace com `umask 077`.
    2. Inicializa um repositório Git temporário limpo (`mktemp -d`), usando `-c core.hooksPath=/dev/null -c core.fsmonitor=false` em todos os comandos Git e autenticação efêmera via `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=http.https://github.com/.extraheader`, `GIT_CONFIG_VALUE_0="AUTHORIZATION: basic ${auth_header}"` após `::add-mask::${auth_header}`.
    3. Consulta `git ls-remote --heads origin "refs/heads/${TARGET_BRANCH}"`: se vazio (branch removida) ou SHA remoto diferente de `EXPECTED_SHA` (branch avançada ou recuada) -> falha com `exit 1`.
    4. Faz `git fetch --no-tags --depth=1 origin "${EXPECTED_SHA}"` e `git checkout --detach "${EXPECTED_SHA}"`, verifica `git rev-parse HEAD == EXPECTED_SHA`, busca `refs/heads/main` em um diretório isolado separado (`${work_dir}/trusted-main`), valida o conjunto completo de caminhos monitorados e todos os digests da baseline contra a árvore Git de `EXPECTED_SHA` importando `check_tamper` exclusivamente de `${work_dir}/trusted-main/scripts/harness` (nunca da branch alvo), recusa symlinks em `harness` ou `harness/baseline.json`, grava **somente** `harness/baseline.json` a partir do arquivo validado, confirma que `git status --porcelain` indica alteração exclusiva em `harness/baseline.json`, e commita com `-c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -m "chore(harness): seal baseline.json via workflow_dispatch"`.
    5. Executa `git push --force-with-lease="refs/heads/${TARGET_BRANCH}:${EXPECTED_SHA}" origin "HEAD:refs/heads/${TARGET_BRANCH}"`: compare-and-swap atômico no protocolo Git que rejeita atomicamente qualquer remoção, avanço ou recuo concorrente da branch remota; como o commit local tem `parent == EXPECTED_SHA`, o único caso aceito é fast-forward estrito a partir de `EXPECTED_SHA`.

### 2. `docs/adr/0022-workflow-dispatch-baseline-sealing.md`

- Registra a arquitetura de dois jobs isolados (`compute` read-only + `publish` em runner limpo), a obrigatoriedade do GitHub Environment `baseline-sealing` com revisores humanos obrigatórios restrito à branch `main`, a trava anti-TOCTOU de ponta a ponta (checkout + publicação atômica via `--force-with-lease=<ref>:<expected_sha>`), e o procedimento correto de CI pós-selagem:
  - Como pushes feitos por `GITHUB_TOKEN` não disparam o evento `pull_request` no GitHub Actions, e `"Re-run jobs"` em um run antigo reutiliza o SHA anterior (não o commit selado), o mantenedor deve iniciar uma nova execução sobre o **novo commit selado** (aprovando uma execução nova já pendente na aba **Checks** do PR, estado previsto pelo GitHub para eventos `pull_request`, fechando e reabrindo o PR para gerar um novo evento `pull_request` `reopened` no HEAD selado, ou efetuando um commit/push autenticado como usuário) e conferir explicitamente na aba **Checks** do PR que o job `verify` passou vinculado ao SHA exato do commit selado antes do merge manual.

### 3. `tests/harness/test_workflows.py` e `tests/harness/test_seal_baseline_workflow.py`

- **`tests/harness/test_workflows.py`:** lista `["ci.yml", "release.yml", "seal-baseline.yml"]`; para `seal-baseline.yml`, valida `permissions: {}` no topo, `permissions: contents: read` no job `compute` (zero `write`), `environment: baseline-sealing`, `permissions: contents: write` e zero `uses:` no job `publish`, exatamente `1` linha com `write` no arquivo inteiro, e ausência de `write-all`, `id-token`, `packages:` e `actions:`.
- **`tests/harness/test_seal_baseline_workflow.py`:** testes offline determinísticos cobrindo `check_github_workflows.py` (`strict_finops=True`), arquitetura de 2 jobs, environment `baseline-sealing`, validação de entradas/ADR/dirty-check/schema JSON v2 e execução real do script de publicação do job `publish` contra `origin` bare local em `tmp_path` nos 4 cenários: sucesso no `EXPECTED_SHA` exato, falha em branch removida, falha em branch avançada e falha em branch recuada (além de payload JSON inválido e divergência de `BASELINE_SHA256`).

## Decisões Arquiteturais

| ID | Data | Decisão | Motivo | Alternativa Descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2027-01-02 | Separar `compute` (`contents: read`) e `publish` (runner limpo, zero `uses:`, `contents: write`) | Impede que código Python da branch alvo compartilhe runner, filesystem ou estado com a publicação privilegiada. | Executar selagem e push no mesmo job com `contents: write`. |
| D2 | 2027-01-02 | Proteger `publish` com `environment: baseline-sealing` (revisores humanos obrigatórios em `main`) | Garante aprovação humana explícita mesmo que uma credencial autorizada dispare `workflow_dispatch` via API REST. | Confiar apenas em `workflow_dispatch` + `if: github.ref == 'refs/heads/main'`. |
| D3 | 2027-01-02 | Transferir apenas `baseline_b64` + `baseline_sha256` validados via outputs de job (sem artifacts) | Elimina `actions/upload-artifact`/`download-artifact`, mantém `actions/checkout` como única action e restringe a interface ao JSON v2 validado. | Usar artifacts entre jobs ou refazer checkout da branch alvo no job privilegiado. |
| D4 | 2027-01-02 | Publicação atômica via `ls-remote` + `git push --force-with-lease="refs/heads/${TARGET_BRANCH}:${EXPECTED_SHA}"` | Garante compare-and-swap exato no servidor Git (rejeita branch removida, avançada ou recuada) mantendo fast-forward estrito. | `git push` simples sem condição de SHA remoto (aceitaria branch recuada ou recriada). |
| D5 | 2027-01-02 | Numeração `ADR-0022`, execução `stdlib-only` sem cache e zero alterações em arquivos protegidos | Evita colisão com `ADR-0021`, elimina cache poisoning (`FINOPS-003`) e permite `verify.py` 100% verde sem selagem prévia. | Usar `setup-uv` com cache ou alterar `scripts/harness/*` neste PR. |

## Segurança

| Ameaça | Controle | Gate / Teste |
| :--- | :--- | :--- |
| **Comprometimento do runner privilegiado por código da branch alvo (`ASI03`)** | Separação total em 2 jobs: `compute` executa `check_tamper.py` / `check_controls.py` com `permissions: contents: read` e sem `GH_TOKEN` no step; `publish` roda em runner limpo (zero `uses:`, nunca executa código da branch alvo) aceitando somente JSON v2 validado + conferência de `BASELINE_SHA256`. | `test_workflows.py` + `test_seal_baseline_workflow.py` (separação de jobs, zero `uses:` em `publish`, rejeição de JSON/SHA-256 inválido) |
| **Disparo automatizado via API REST `workflow_dispatch` (`ASI02` / `ASI03`)** | `environment: baseline-sealing` obrigatório no job `publish` (configurado no GitHub com revisores humanos obrigatórios e restrição à branch `main`) + `if: github.ref == 'refs/heads/main'`. | `test_workflows.py` + `test_seal_baseline_workflow.py` |
| **TOCTOU no checkout ou na publicação (branch removida, avançada ou recuada)** | `expected_sha` obrigatório conferido após checkout em `compute`, revalidado via `git ls-remote` em `publish` e travado atomicamente por `git push --force-with-lease="refs/heads/${TARGET_BRANCH}:${EXPECTED_SHA}"` sobre commit filho direto de `EXPECTED_SHA`. | `test_seal_baseline_workflow.py` (testes reais em `tmp_path`: sucesso no SHA exato, falha em branch removida, avançada e recuada) |
| **Injeção de shell via inputs (`LLM05` / GHA script injection)** | Zero `${{ ... }}` em blocos `run:`; inputs e outputs entram exclusivamente via `env:` de step e são validados em `compute` e revalidados em `publish` (`<= 128` chars, regex estrita). | `test_workflows.py::test_no_expression_is_interpolated_into_a_run_script` + `check_github_workflows.py` (`strict_finops=True`) + `test_seal_baseline_workflow.py` |
| **Sequestro de `.git/hooks` ou vazamento de token (`LLM02`)** | `persist-credentials: false`, `-c core.hooksPath=/dev/null -c core.fsmonitor=false`, `::add-mask::` no header base64 e autenticação via `GIT_CONFIG_*` apenas em memória; zero secrets/PATs novos. | `test_seal_baseline_workflow.py` + `check_secrets.py` |
| **Envenenamento de cache em workflow sensível (`FINOPS-003` / `LLM03`)** | Execução `stdlib-only` com `python3`, sem `astral-sh/setup-uv` nem `enable-cache: true`; única action `actions/checkout` pinada por SHA-40 completo com `ref: refs/heads/...`. | `test_workflows.py` + `test_seal_baseline_workflow.py` + `check_github_workflows.py` |
| **Selagem sem justificativa arquitetural ou commit poluidor** | Exigência de ADR em `docs/adr/*.md` (exceto `0000-template.md`) em `origin/main...HEAD`; `git status --porcelain` permite exclusivamente `harness/baseline.json` em `compute` e em `publish`. | `test_seal_baseline_workflow.py` |

### Ameaças Consideradas e Não Cobertas

- **Aprovação humana inadvertida de uma branch comprometida:** o mantenedor humano aprova a execução no environment `baseline-sealing` após revisar o diff do commit apontado por `expected_sha`; além disso, `publish` valida o esquema JSON v2 estrito e confere o conjunto completo de caminhos monitorados e todos os digests contra a árvore Git de `EXPECTED_SHA` usando `scripts/harness/check_tamper.py` obtido de `refs/heads/main`, escrevendo exclusivamente em `harness/baseline.json` na branch de feature (nunca em `main`, sem `workflows: write` e sem secrets).
- **Re-disparo automático do CI após selagem:** intencionalmente não coberto para evitar PATs/Apps privilegiados; o procedimento correto de reexecução no novo SHA selado está documentado no `ADR-0022`.

## Estratégia de Testes

| Critério de Aceite | Teste Planejado |
| :--- | :--- |
| Req 1.1–1.5 (gatilho, 2 jobs `compute`/`publish`, `environment: baseline-sealing`, `permissions`, `actions/checkout` SHA-40, zero `${{` em `run:`) | `test_workflows.py` + `test_seal_baseline_workflow.py::test_workflow_trigger_and_inputs`, `test_two_job_isolation_permissions_and_environment`, `test_actions_pinned_and_no_cache`, `test_inputs_and_token_isolation` |
| Req 2.1–2.4 (validação `branch`/`expected_sha`, anti-TOCTOU no checkout, ADR em `docs/adr/`) | `test_seal_baseline_workflow.py::test_input_validation_script_accepts_and_rejects_cases`, `test_expected_sha_and_adr_guard_behavior` |
| Req 3.1–3.4 (selagem sem token, no-op, dirty-check, exportação JSON v2 + SHA-256) | `test_seal_baseline_workflow.py::test_compute_export_guard_behavior` |
| Req 3.5 (publicação em runner limpo com CAS `--force-with-lease`: SHA exato, branch removida, avançada, recuada, JSON/SHA-256 inválido) | `test_seal_baseline_workflow.py::test_publish_conditional_on_exact_remote_sha` |
| Req 4.1–4.4 (`ADR-0022` com procedimento correto de CI pós-selagem, `check_github_workflows.py --strict-finops`, `verify.py` completo) | `test_seal_baseline_workflow.py::test_adr_0022_documents_security_and_ci_retrigger`, `test_seal_workflow_passes_github_workflow_lint_strict_finops` + `uv run python scripts/harness/verify.py` |
