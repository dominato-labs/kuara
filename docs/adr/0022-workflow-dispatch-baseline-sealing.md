# ADR-0022: Selagem Humana de `harness/baseline.json` via Workflow `seal-baseline.yml`

- Date: 2027-01-02
- Status: Accepted

## Context

- No repositório canônico **Kûara** (`kuara`), `harness/baseline.json` protege os arquivos críticos do harness (`scripts/harness/*.py`, `harness/core.toml`, `.agents/hooks.json` e `src/kuara/cli.py`), e a guarda `Guard 3` (`ASI03`) proíbe que agentes de IA atualizem essa baseline por conta própria.
- Quando um Pull Request altera legitimamente um arquivo protegido acompanhado de ADR em `docs/adr/`, o mantenedor humano precisava abrir um terminal local ou shell administrativo para rodar `check_tamper.py --update`, commitar e fazer push na branch de feature.
- O contrato de `tests/harness/test_workflows.py` permitia apenas `ci.yml` e `release.yml` (`ADR-0012` e `ADR-0020`). Introduzir um terceiro workflow com permissão de escrita controlada muda esse contrato e exige ADR dedicado.
- A numeração `0022` evita colisão com `docs/adr/0021-reviewers-v2-core.md`, mantido em spec paralela.

## Decision

Adicionar `.github/workflows/seal-baseline.yml` acionado exclusivamente via `workflow_dispatch` a partir de `main`, separando a computação da baseline em um job somente leitura (`compute`) da publicação em um runner limpo protegido por aprovação humana obrigatória (`publish`, `environment: baseline-sealing`), sem credenciais estáticas (PAT) nem alteração em arquivos protegidos.

1. **Separação estrita de jobs (`compute` vs. `publish`):**
   - **Job `compute`** (`if: github.ref == 'refs/heads/main'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 10`, `permissions: contents: read`): valida `branch` (`<= 128` chars, `^(feat|fix|chore)/[A-Za-z0-9._/-]+$`, rejeitando `main`, `master`, `..`, `//`, `@{`, `/.`, `-`, `.lock`, `/` final e segmentos ocultos ou `.lock`) e `expected_sha` (`required: true`, `^[0-9a-f]{40}$`) antes do checkout; executa `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (`v7.0.1`) com `ref: refs/heads/${{ inputs.branch }}`, `fetch-depth: 0` e `persist-credentials: false`; confere `HEAD == EXPECTED_SHA` e a presença de ao menos um ADR adicionado/modificado em `docs/adr/*.md` (excluindo `0000-template.md`) em `origin/main...HEAD`; executa `python3 scripts/harness/check_tamper.py --update` e `python3 scripts/harness/check_controls.py` em step **sem `GH_TOKEN`/`GITHUB_TOKEN`**, sem `astral-sh/setup-uv` e sem cache compartilhado (`FINOPS-003`); confirma que apenas `harness/baseline.json` foi alterado (no-op se vazio, abort se houver outro arquivo sujo); valida o esquema JSON v2 e exporta apenas `changed`, `baseline_b64` e `baseline_sha256` em `$GITHUB_OUTPUT`.
   - **Job `publish`** (`needs: compute`, `if: github.ref == 'refs/heads/main' && needs.compute.outputs.changed == 'true'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 5`, `environment: baseline-sealing`, `permissions: contents: write`): roda em **runner limpo** com **zero `uses:`** (nunca faz checkout da branch alvo nem executa código dela); revalida `TARGET_BRANCH`, `EXPECTED_SHA`, `BASELINE_SHA256` e o esquema JSON v2 de `BASELINE_B64`; cria um repositório Git temporário isolado com `-c core.hooksPath=/dev/null -c core.fsmonitor=false` e autenticação efêmera via `GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_0`/`GIT_CONFIG_VALUE_0` mascarada com `::add-mask::`.
2. **Aprovação humana obrigatória (`environment: baseline-sealing`):** o disparo `workflow_dispatch` também pode ser acionado via API REST por credenciais autorizadas. Vincular o job `publish` ao GitHub Environment `baseline-sealing` (configurado no repositório com revisores humanos obrigatórios e deployment branches restrito a `main`) garante pausa explícita até aprovação humana antes de qualquer escrita com `contents: write`.
3. **Publicação atômica condicional ao SHA remoto exato:** além da conferência de `HEAD == EXPECTED_SHA` no checkout do job `compute`, o job `publish` consulta `git ls-remote --heads origin "refs/heads/${TARGET_BRANCH}"` exigindo que a referência exista e aponte exatamente para `EXPECTED_SHA`, cria o commit filho direto de `EXPECTED_SHA` contendo exclusivamente `harness/baseline.json` (`chore(harness): seal baseline.json via workflow_dispatch`, autor `github-actions[bot]`) e publica via `git push --force-with-lease="refs/heads/${TARGET_BRANCH}:${EXPECTED_SHA}" origin "HEAD:refs/heads/${TARGET_BRANCH}"`. Essa operação compare-and-swap atômica rejeita branch removida, avançada ou recuada e garante fast-forward estrito (nunca sobrescreve histórico).
4. **Hardening de fluxo e entradas:** `permissions: {}` no topo do workflow, `concurrency` por branch com `cancel-in-progress: false`, zero expressões `${{ ... }}` em blocos `run:`, zero `env:` global em jobs e zero novos secrets ou PATs.

### Mudanças de controle

- **Contrato de workflows (`tests/harness/test_workflows.py`):** passa de `["ci.yml", "release.yml"]` para exatamente `["ci.yml", "release.yml", "seal-baseline.yml"]`. `ci.yml` e `release.yml` preservam integralmente seus contratos anteriores; `seal-baseline.yml` exige topo `permissions: {}`, `permissions: contents: read` no job `compute` (zero `write`), `environment: baseline-sealing`, `permissions: contents: write` e zero `uses:` no job `publish`, exatamente uma linha contendo `write` no arquivo inteiro, proibição de `write-all`, `id-token`, `packages:` e `actions:`, pinagem SHA-40 e zero `${{` em blocos `run:`.
- **Integridade do harness (`Guard 3` / `ASI03`):** nenhum arquivo listado em `harness/baseline.json` é modificado neste PR; `Guard 3` permanece ativo impedindo auto-selagem por agentes.

## Consequences

- Mantenedores humanos passam a selar `harness/baseline.json` direto pela interface do GitHub com isolamento completo entre execução da branch alvo (`compute`) e publicação privilegiada (`publish`), sob aprovação humana obrigatória no environment `baseline-sealing`.
- **Pré-requisito administrativo no GitHub:** o mantenedor deve criar o GitHub Environment `baseline-sealing` com revisores humanos obrigatórios e política de deployment branches restrita exclusivamente a `main`.
- **Comportamento do `GITHUB_TOKEN` e procedimento correto de CI após a selagem:** por proteção anti-recursão do GitHub Actions, commits publicados com o `GITHUB_TOKEN` padrão **não** disparam automaticamente workflows `on: pull_request` (`ci.yml`). Além disso, usar **"Re-run jobs"** em uma execução anterior do PR **não** avalia o novo commit selado porque reutiliza o SHA original daquela execução. Após a selagem, o mantenedor deve iniciar uma nova execução do CI sobre o **novo commit selado** — fechando e reabrindo o Pull Request (o que dispara o evento `pull_request` `reopened` no novo HEAD) ou enviando um push autenticado como usuário — e conferir explicitamente na aba **Checks** do PR que o job `verify` passou vinculado ao **SHA exato do commit de selagem** antes do merge manual.

### Alternativas descartadas

- **Executar selagem e `git push` no mesmo job com `contents: write`:** compartilhava runner e filesystem entre código Python da branch alvo e credencial de escrita; substituído pelo isolamento em dois jobs (`compute` read-only -> `publish` em runner limpo).
- **Confiar apenas em `workflow_dispatch` sem GitHub Environment protegido:** permitia disparo por API sem aprovação humana adicional; mitigado com `environment: baseline-sealing`.
- **`git push` simples sem condição de SHA remoto:** não impediria escrita caso a branch remota fosse recuada ou recriada após o checkout; substituído por `ls-remote` + `--force-with-lease=<ref>:<expected_sha>` sobre commit filho direto de `EXPECTED_SHA`.
- **PAT ou GitHub App com `contents: write` para re-disparar CI automaticamente:** introduz credencial extra e superfície de rotação desnecessária; mantido `GITHUB_TOKEN` efêmero com reexecução explícita no novo SHA.
- **Usar `astral-sh/setup-uv` com cache compartilhado:** desnecessário pois `check_tamper.py` e `check_controls.py` são `stdlib-only`, e evitado pelo risco de envenenamento de cache (`FINOPS-003`).
