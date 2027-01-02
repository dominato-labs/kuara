# Design: Selagem Humana de `harness/baseline.json` via `workflow_dispatch`

## Visão Geral e Arquitetura

O workflow `.github/workflows/seal-baseline.yml` provê um canal estritamente manual para que o mantenedor humano sele `harness/baseline.json` em uma branch de feature (`feat/*`, `fix/*`, `chore/*`) diretamente pela interface do GitHub, sem acesso a shell no container OpenBot, sem enfraquecer o `Guard 3` (`ASI03`) e sem expor `GITHUB_TOKEN` ou cache compartilhado durante a execução de scripts da branch alvo.

```mermaid
flowchart TD
    A["Humano aciona workflow_dispatch em main (branch, expected_sha obrigatorio)"] --> B{"github.ref == refs/heads/main?"}
    B -- Não --> Z["Job ignorado pelo GitHub Actions"]
    B -- Sim --> C["Step 1: Validar TARGET_BRANCH (<=128 chars) e EXPECTED_SHA (SHA-40) via env:"]
    C -- Inválido --> E1["Falha (exit 1) antes do checkout"]
    C -- Válido --> D["Step 2: actions/checkout da branch alvo (SHA-40, persist-credentials: false)"]
    D --> E["Step 3: Conferir HEAD == EXPECTED_SHA, fetch origin/main (GIT_CONFIG_*, core.hooksPath=/dev/null) e exigir ADR"]
    E -- Falha --> E2["Falha (exit 1) antes de executar scripts do harness"]
    E -- OK --> F["Step 4: python3 stdlib-only sem GH_TOKEN (check_tamper.py --update && check_controls.py)"]
    F --> H{"Step 5: git status --porcelain"}
    H -- Vazio --> OK0["No-op (exit 0, sem commit vazio)"]
    H -- Outro arquivo sujo --> E3["Abortar (exit 1, sem commit/push)"]
    H -- Apenas harness/baseline.json --> I["Commit (-c core.hooksPath=/dev/null) + push via GIT_CONFIG_* + ::add-mask::"]
```

## Componentes e Contratos

### 1. `.github/workflows/seal-baseline.yml`

- **Gatilho:** exclusivamente `workflow_dispatch:` com:
  - `branch`: `type: string`, `required: true`, descrição explicando o formato `feat|fix|chore/<slug>`.
  - `expected_sha`: `type: string`, `required: true`, descrição explicando a trava obrigatória anti-TOCTOU de 40 dígitos hexadecimais.
- **Permissões:**
  - Nível do workflow: `permissions: {}` (nenhuma permissão herdada por padrão).
  - Nível do job `seal`: `permissions:` com apenas `contents: write`.
  - Sem `env:` global no job (garante que `GH_TOKEN` nunca vaze para steps que executam código da branch alvo).
- **Concorrência e limites:**
  - `concurrency:` com `group: seal-baseline-${{ inputs.branch }}` e `cancel-in-progress: false` para serializar selagens na mesma branch sem interromper um push em andamento.
  - Job `seal`: `if: github.ref == 'refs/heads/main'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 10`.
- **Action externa única pinada por SHA-40:**
  - `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1` com `ref: ${{ inputs.branch }}`, `fetch-depth: 0`, `persist-credentials: false`.
  - Sem `astral-sh/setup-uv` e sem `enable-cache: true` (`FINOPS-003`): `check_tamper.py` e `check_controls.py` são 100% Python `stdlib-only` e executam diretamente no `python3` do `ubuntu-24.04` (Python 3.12).
- **Passo 1 (`Validate inputs`):**
  - Recebe `TARGET_BRANCH: ${{ inputs.branch }}` e `EXPECTED_SHA: ${{ inputs.expected_sha }}` via `env:`.
  - Valida em Python inline (`python3 - <<'PY'`):
    - `TARGET_BRANCH`: comprimento `<= 128`, casa com `^(feat|fix|chore)/[A-Za-z0-9._/-]+$`, rejeita `main`, `master`, `..`, `//`, `@{`, `/.`, prefixo `-`, sufixos `/`, `.`, `.lock`, e qualquer segmento iniciado por `.` ou terminado em `.lock`.
    - `EXPECTED_SHA`: obrigatório, casa exatamente com `^[0-9a-f]{40}$`.
  - Executa **antes** do `actions/checkout` para que nenhuma ref malformada seja passada ao checkout.
- **Passo 2 (`Checkout target branch`):**
  - `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` com `ref: ${{ inputs.branch }}`, `fetch-depth: 0`, `persist-credentials: false`.
- **Passo 3 (`Verify expected SHA and ADR presence`):**
  - Recebe `EXPECTED_SHA: ${{ inputs.expected_sha }}` e `GH_TOKEN: ${{ github.token }}` via `env:` do step.
  - Confere `head_sha="$(git -c core.hooksPath=/dev/null rev-parse HEAD)"`; se `head_sha != EXPECTED_SHA`, aborta com `exit 1` antes de qualquer execução de código da branch alvo.
  - Mascaramento e `git fetch`: monta `auth_header="$(printf 'x-access-token:%s' "${GH_TOKEN}" | base64 -w0)"`, emite `echo "::add-mask::${auth_header}"` e executa `git -c core.hooksPath=/dev/null fetch --no-tags origin refs/heads/main:refs/remotes/origin/main` passando `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=http.https://github.com/.extraheader` e `GIT_CONFIG_VALUE_0="AUTHORIZATION: basic ${auth_header}"` apenas no ambiente do comando (nunca em `argv`, nunca em `.git/config`).
  - Executa `git -c core.hooksPath=/dev/null diff --name-only --diff-filter=AM origin/main...HEAD -- docs/adr/` e exige ao menos um arquivo `docs/adr/*.md` diferente de `docs/adr/0000-template.md`; caso contrário, falha com `exit 1`.
- **Passo 4 (`Seal baseline and verify controls`):**
  - **Sem `GH_TOKEN` / `GITHUB_TOKEN` no `env:`**.
  - Executa:
    ```bash
    set -euo pipefail
    python3 scripts/harness/check_tamper.py --update
    python3 scripts/harness/check_controls.py
    ```
- **Passo 5 (`Commit and push sealed baseline`):**
  - Recebe `TARGET_BRANCH: ${{ inputs.branch }}` e `GH_TOKEN: ${{ github.token }}` via `env:` do step.
  - Inspeciona `git -c core.hooksPath=/dev/null status --porcelain`:
    - Vazio -> imprime aviso de no-op e encerra com `exit 0`.
    - Qualquer saída diferente de alteração exclusiva em `harness/baseline.json` (` M harness/baseline.json` ou `?? harness/baseline.json`) -> imprime os arquivos inesperados em `stderr` e encerra com `exit 1`.
  - Executa `git -c core.hooksPath=/dev/null add -- harness/baseline.json`.
  - Commita via `git -c core.hooksPath=/dev/null -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -m "chore(harness): seal baseline.json via workflow_dispatch"`.
  - Mascaramento e push: calcula `auth_header`, emite `echo "::add-mask::${auth_header}"` e executa `git -c core.hooksPath=/dev/null push origin "HEAD:refs/heads/${TARGET_BRANCH}"` com `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=http.https://github.com/.extraheader` e `GIT_CONFIG_VALUE_0="AUTHORIZATION: basic ${auth_header}"` (sem credencial em `argv`, sem `--force` e sem tocar `main`).

### 2. `docs/adr/0022-workflow-dispatch-baseline-sealing.md`

- Usa a numeração `0022` para evitar colisão com `docs/adr/0021-reviewers-v2-core.md` da spec paralela `reviewers-v2-core`.
- Documenta o contexto, a decisão (Opção A), as mudanças de controle em `tests/harness/test_workflows.py`, o modelo de segurança (`ASI03`, guarda `refs/heads/main`, anti-TOCTOU obrigatório `expected_sha`, isolamento `stdlib-only` sem cache/token no step de selagem, neutralização de `.git/hooks` via `core.hooksPath=/dev/null`, injeção de auth por `GIT_CONFIG_*`, exigência de ADR, commit exclusivo) e a consequência operacional do `GITHUB_TOKEN`: commits enviados por `GITHUB_TOKEN` não re-disparam automaticamente workflows `on: pull_request` no GitHub Actions (proteção anti-recursão da plataforma); o mantenedor reexecuta o CI pela opção "Re-run jobs" do PR ou via `workflow_dispatch` em `ci.yml`.

### 3. `tests/harness/test_workflows.py` e `tests/harness/test_seal_baseline_workflow.py`

- **`tests/harness/test_workflows.py`:** atualiza a lista exata de workflows declarados para `["ci.yml", "release.yml", "seal-baseline.yml"]` e valida para `seal-baseline.yml`: `permissions: {}` no nível do workflow, exatamente uma linha contendo `write` (`contents: write` no job `seal`), ausência de `write-all`, `id-token`, `packages:` e `actions:`, pinagem SHA-40 em todos os `uses:` e zero `${{` em blocos `run:`.
- **`tests/harness/test_seal_baseline_workflow.py`:** suíte determinística offline (`tmp_path`, sem rede) cobrindo `check_github_workflows.py` com `strict_finops=True`, todas as propriedades estruturais e de hardening do YAML, testes comportamentais da lógica de validação de `branch`/`expected_sha`/ADR/dirty-check executando os blocos extraídos do workflow contra repositórios Git temporários em `tmp_path`, e verificação do `ADR-0022`.

## Decisões Arquiteturais

| ID | Data | Decisão | Motivo | Alternativa Descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2027-01-02 | Acionamento exclusivo via `workflow_dispatch` com guarda `github.ref == 'refs/heads/main'` | Mantém decisão 100% humana (`ASI03`) e garante que apenas a definição mesclada em `main` executa a selagem. | Gatilho automático por label/comentário em PR (aumenta superfície de abuso e exige `pull_request_target`). |
| D2 | 2027-01-02 | Execução `stdlib-only` com `python3` direto (sem `setup-uv` e sem cache) + `GH_TOKEN` isolado fora do step de selagem | Elimina envenenamento de cache em job com `contents: write` (`FINOPS-003`), reduz supply chain a 1 action e evita exposição de token ao código da branch alvo. | Instalar `astral-sh/setup-uv` com `enable-cache: true` e `uv sync --locked`. |
| D3 | 2027-01-02 | Trava anti-TOCTOU obrigatória (`expected_sha` `required: true`) + push sem `--force` | Fecha completamente a janela TOCTOU entre revisão humana e checkout e impede sobrescrita concorrente. | Tornar `expected_sha` opcional (deixa janela aberta para push concorrente não revisado). |
| D4 | 2027-01-02 | Neutralização de hooks (`-c core.hooksPath=/dev/null`) + auth via `GIT_CONFIG_*` e `::add-mask::` | Impede que `.git/hooks/*` adulterados capturem o `GITHUB_TOKEN` e impede que o header base64 apareça em `argv`/`ps`. | Passar `-c http.extraheader=...` em linha de comando sem desabilitar `core.hooksPath`. |
| D5 | 2027-01-02 | Numeração `ADR-0022` e zero alterações em arquivos protegidos nem `CHANGELOG.md` | Evita colisão com `ADR-0021` (`reviewers-v2-core`) e permite que o PR passe 100% em `verify.py` sem selagem prévia nem bump de versão. | Usar `ADR-0021` ou criar helper em `scripts/harness/`. |

## Segurança

Modelo de ameaças alinhado às diretrizes `ai-security.md`, `security.md` e OWASP LLM/ASI/MCP:

| Ameaça | Controle | Gate / Teste |
| :--- | :--- | :--- |
| **ASI03 (Auto-selagem por agente ou elevação de privilégio)** | Gatilho exclusivamente `workflow_dispatch` (requer permissão humana de escrita no GitHub) + guarda `if: github.ref == 'refs/heads/main'` + preservação intacta do `Guard 3` no repositório. | `test_seal_baseline_workflow.py` (gatilho exclusivo e guarda `refs/heads/main`) + `check_controls.py` |
| **Injeção de shell via inputs (`LLM05` / GHA script injection)** | Zero interpolação `${{ ... }}` em blocos `run:`; `inputs.branch` e `inputs.expected_sha` entram somente via `env:` de step e passam por validação estrita (regex + `<= 128` chars + rejeição de `/.`, `..`, `//`, `@{`, `.lock`, `-`) antes do `actions/checkout`. | `test_workflows.py::test_no_expression_is_interpolated_into_a_run_script` + `check_github_workflows.py` (`strict_finops=True`) + `test_seal_baseline_workflow.py` |
| **TOCTOU / execução de código adulterado da branch alvo** | Input `expected_sha` **obrigatório** valida `HEAD` antes de rodar `check_tamper.py`; push sem `--force` falha se a branch avançar concorrentemente; step de selagem roda sem `GH_TOKEN` no `env:`. | `test_seal_baseline_workflow.py` (`expected_sha` obrigatório, teste positivo/negativo em `tmp_path`, isolamento de `GH_TOKEN` e ausência de `--force`) |
| **Sequestro de `.git/hooks` ou vazamento de token em `argv`** | Todos os comandos Git privilegiados (`fetch`, `commit`, `push`) usam `-c core.hooksPath=/dev/null`; header `AUTHORIZATION` entra apenas via `GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_0`/`GIT_CONFIG_VALUE_0` após `::add-mask::`. | `test_seal_baseline_workflow.py` (verificação explícita de `core.hooksPath=/dev/null`, `GIT_CONFIG_VALUE_0` e `::add-mask::`) |
| **Envenenamento de cache em job privilegiado (`FINOPS-003`)** | Execução direta `stdlib-only` com `python3` sem `astral-sh/setup-uv` e sem `enable-cache: true`. | `test_seal_baseline_workflow.py` + `check_github_workflows.py` (`strict_finops=True`) |
| **Escrita indevida em `main`/`master` ou ref traversal** | Regex estrita `^(feat|fix|chore)/[A-Za-z0-9._/-]+$` bloqueando `main`, `master`, `..`, `//`, `@{`, `/.`, `-`, `.lock` e push explícito em `HEAD:refs/heads/${TARGET_BRANCH}`. | `test_seal_baseline_workflow.py` (matriz de rejeição de nomes maliciosos) |
| **Selagem sem justificativa arquitetural** | Verificação obrigatória de pelo menos um ADR adicionado ou modificado em `docs/adr/*.md` (exceto `0000-template.md`) no diff `origin/main...HEAD`. | `test_seal_baseline_workflow.py` (teste em `tmp_path` sem ADR falha; com ADR passa) |
| **Commit poluidor ou exfiltração via arquivos extras** | Verificação de `git status --porcelain` permitindo exclusivamente alteração em `harness/baseline.json`; qualquer outro arquivo aborta com `exit 1`; sem alterações encerra em no-op (`exit 0`). | `test_seal_baseline_workflow.py` (cenários limpo, somente baseline, arquivo extra sujo) |
| **Exposição de credenciais (`LLM02` / Segredos)** | `persist-credentials: false` no `actions/checkout`; `GITHUB_TOKEN` efêmero apenas nos steps de rede; zero secrets/PATs novos. | `test_workflows.py` + `test_seal_baseline_workflow.py` + `check_secrets.py` |
| **Supply chain em GitHub Actions (`LLM03`)** | Única action externa (`actions/checkout`) pinada por SHA-40 completo. | `test_workflows.py::test_every_action_is_pinned_to_a_commit_sha` + `check_github_workflows.py` |

### Ameaças Consideradas e Não Cobertas

- **Código malicioso revisado e aprovado inadvertidamente pelo humano na branch alvo:** como `check_tamper.py --update` executa Python da branch alvo, o mantenedor deve revisar o diff do commit apontado por `expected_sha` antes de disparar o workflow. O impacto permanece contido pela ausência de `GH_TOKEN` no step de selagem, pela neutralização de `.git/hooks`, pela checagem estrita de `git status --porcelain` e pelo escopo mínimo do `GITHUB_TOKEN` (`contents: write`, sem secrets e sem `workflows: write`).
- **Re-disparo automático do CI após selagem:** intencionalmente não coberto porque exigiria um PAT ou GitHub App com escopo elevado; o mantenedor reexecuta o CI manualmente após o commit de selagem (documentado no `ADR-0022`).

## Estratégia de Testes

| Critério de Aceite | Teste Planejado |
| :--- | :--- |
| Req 1.1 (gatilho exclusivo `workflow_dispatch` e inputs obrigatórios `branch` e `expected_sha`) | `test_seal_baseline_workflow.py::test_workflow_trigger_and_inputs` |
| Req 1.2 (`permissions: {}` no topo e `contents: write` no job `seal`) | `test_workflows.py::test_workflow_declares_read_only_permissions` + `test_seal_baseline_workflow.py::test_permissions_and_hardening` |
| Req 1.3 (guarda `refs/heads/main`, `timeout-minutes: 10`, `concurrency`) | `test_seal_baseline_workflow.py::test_permissions_and_hardening` |
| Req 1.4 (`actions/checkout` SHA-40 com `persist-credentials: false`, sem `setup-uv`/cache) | `test_workflows.py::test_every_action_is_pinned_to_a_commit_sha` + `test_seal_baseline_workflow.py::test_actions_pinned_and_no_cache` |
| Req 1.5 (zero `${{` em `run:`, inputs via `env:` de step, sem `env:` global) | `test_workflows.py::test_no_expression_is_interpolated_into_a_run_script` + `test_seal_baseline_workflow.py::test_inputs_and_token_isolation` |
| Req 2.1–2.2 (validação estrita de `branch` <= 128 chars e `expected_sha` obrigatório) | `test_seal_baseline_workflow.py::test_input_validation_script_accepts_and_rejects_cases` |
| Req 2.3–2.4 (anti-TOCTOU `expected_sha` e exigência de ADR em `docs/adr/`) | `test_seal_baseline_workflow.py::test_expected_sha_and_adr_guard_behavior` |
| Req 3.1–3.4 (selagem `stdlib-only` sem token, no-op, bloqueio de arquivo sujo, `core.hooksPath=/dev/null`, `GIT_CONFIG_*`, sem `--force`) | `test_seal_baseline_workflow.py::test_seal_commit_guard_behavior` + `test_seal_baseline_workflow.py::test_push_uses_git_config_env_and_disables_hooks` |
| Req 4.1 (`ADR-0022`) | `test_seal_baseline_workflow.py::test_adr_0022_documents_security_and_github_token_behavior` |
| Req 4.2 (`test_workflows.py` atualizado) | `uv run pytest tests/harness/test_workflows.py` |
| Req 4.3 (`check_github_workflows.py` com `strict_finops=True`) | `test_seal_baseline_workflow.py::test_seal_workflow_passes_github_workflow_lint_strict_finops` |
| Req 4.4 (zero alterações protegidas e `verify.py` completo) | `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`) |
