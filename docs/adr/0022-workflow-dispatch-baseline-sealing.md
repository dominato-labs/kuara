# ADR-0022: Selagem Humana de `harness/baseline.json` via `workflow_dispatch`

- Date: 2027-01-02
- Status: Accepted

## Context

- No repositório canônico **Kûara** (`dominato-labs/kuara`), a baseline anti-tamper `harness/baseline.json` protege os arquivos críticos do harness (`scripts/harness/*.py`, `harness/core.toml`, `.agents/hooks.json` e `src/kuara/cli.py`).
- A guarda `Guard 3` (`ASI03`) proíbe que agentes de IA atualizem `harness/baseline.json` por conta própria. Quando um Pull Request altera legitimamente um arquivo protegido com o devido ADR em `docs/adr/`, o mantenedor humano precisava acessar um terminal local ou ambiente de execução para rodar `check_tamper.py --update`, commitar e fazer push na branch de feature.
- O contrato em `tests/harness/test_workflows.py` permitia apenas `["ci.yml", "release.yml"]`, com `release.yml` sendo o único workflow com `contents: write` restrito ao job `release`. Adicionar um workflow de selagem com permissão de escrita exige atualização controlada desse contrato e registro formal em ADR.
- A numeração `ADR-0022` evita colisão com `ADR-0021` (reservado para a frente paralela `reviewers-v2-core`).

## Decision

Permitir que o mantenedor humano sele `harness/baseline.json` em uma branch de feature diretamente pela interface do GitHub por meio do workflow manual `.github/workflows/seal-baseline.yml`, preservando o `Guard 3` (`ASI03`), sem novos secrets ou PATs, sem cache compartilhado no job privilegiado e sem alterar arquivos protegidos pela baseline.

1. **Gatilho manual exclusivo e guarda de branch (`ASI03`):** `.github/workflows/seal-baseline.yml` declara exclusivamente `workflow_dispatch:` com os inputs obrigatórios `branch` (`type: string`, `required: true`) e `expected_sha` (`type: string`, `required: true`), sem gatilhos `push`, `pull_request`, `pull_request_target`, `schedule` ou `workflow_call`. O job `seal` exige `if: github.ref == 'refs/heads/main'`, garantindo que a selagem permaneça 100% humana (requer permissão de escrita no repositório para disparar o workflow) e que apenas a definição mesclada em `main` seja executada.
2. **Menor privilégio e limites operacionais:** `permissions: {}` no nível do workflow (nenhuma permissão herdada por padrão) e `permissions:` com exclusivamente `contents: write` no job `seal` (sem `write-all`, `id-token`, `packages:` ou `actions:`). O workflow define `concurrency:` com `cancel-in-progress: false` (serializando selagens na mesma branch sem interromper push em andamento), `runs-on: ubuntu-24.04` e `timeout-minutes: 10`. Não há `env:` global no job.
3. **Validação estrita de entradas e anti-TOCTOU obrigatório:** antes do checkout da branch alvo, um step dedicado recebe `TARGET_BRANCH` e `EXPECTED_SHA` via `env:` e valida:
   - `TARGET_BRANCH`: comprimento máximo de `128` caracteres, padrão `^(feat|fix|chore)/[A-Za-z0-9._/-]+$`, rejeitando `main`, `master`, `..`, `//`, `@{`, `/.`, prefixo `-`, sufixos `/`, `.` ou `.lock` e qualquer segmento iniciado por `.` ou terminado em `.lock`.
   - `EXPECTED_SHA`: obrigatório (`required: true`), padrão `^[0-9a-f]{40}$`. Após o checkout, o workflow confirma que `HEAD` coincide exatamente com `EXPECTED_SHA`; em caso de divergência, encerra com código `1` antes de executar qualquer script da branch alvo, fechando a janela TOCTOU entre revisão humana e execução.
4. **Action externa única pinada por SHA-40 e zero interpolação em `run:`:** o único `uses:` permitido é `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (`v7.0.1`) com `persist-credentials: false` e `fetch-depth: 0`. Nenhuma expressão `${{ ... }}` aparece em blocos `run:`; todos os valores dinâmicos entram exclusivamente via `env:` no nível de step.
5. **Isolamento `stdlib-only` sem cache e sem token no step de selagem (`FINOPS-003`):** `check_tamper.py --update` e `check_controls.py` rodam diretamente no `python3` do runner, sem `astral-sh/setup-uv` e sem `enable-cache: true`, eliminando risco de envenenamento de cache em job com `contents: write`. O step de selagem e validação é executado sem `GH_TOKEN` nem `GITHUB_TOKEN` no seu bloco `env:`, evitando exposição de credencial ao código Python da branch alvo.
6. **Exigência de ADR no diff:** após conferir `EXPECTED_SHA` e atualizar `origin/main` via fetch autenticado, o workflow exige que `git diff --name-only --diff-filter=AM origin/main...HEAD -- docs/adr/` contenha ao menos um arquivo `docs/adr/*.md` diferente de `docs/adr/0000-template.md`. Sem ADR, aborta com código `1` antes de selar.
7. **Neutralização de `.git/hooks`, autenticação efêmera e commit exclusivo:** todos os comandos Git privilegiados (`rev-parse`, `fetch`, `diff`, `status`, `add`, `commit`, `push`) usam `-c core.hooksPath=/dev/null` para neutralizar hooks potencialmente adulterados no repositório. A autenticação para `fetch` e `push` usa apenas o `GITHUB_TOKEN` efêmero do job: o header base64 é mascarado com `::add-mask::` e injetado exclusivamente em memória via `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=http.https://github.com/.extraheader` e `GIT_CONFIG_VALUE_0`, sem expor credencial em `argv` e sem gravar em `.git/config`. Após a selagem:
   - Se `git status --porcelain` estiver vazio, o workflow encerra com código `0` (no-op, sem commit vazio nem push).
   - Se qualquer arquivo diferente de `harness/baseline.json` estiver modificado, adicionado, deletado ou não rastreado, o workflow aborta com código `1` sem commit nem push.
   - Com alteração exclusiva em `harness/baseline.json`, cria commit sob a identidade `github-actions[bot]` com mensagem `chore(harness): seal baseline.json via workflow_dispatch` e executa push sem `--force` nem `--force-with-lease`, explicitamente para `HEAD:refs/heads/${TARGET_BRANCH}` (nunca para `main`).
8. **Escopo restrito ao repositório canônico:** este workflow é interno de manutenção e não é projetado nem distribuído pelo `init` ou por `harness/packs/github/templates/`. Não altera arquivos protegidos por `harness/baseline.json`, não altera a superfície de produto e não exige bump de versão nem edição de `CHANGELOG.md`.

### Mudanças de controle

- **Contrato de workflows (`tests/harness/test_workflows.py`):** passa de `["ci.yml", "release.yml"]` para exatamente `["ci.yml", "release.yml", "seal-baseline.yml"]`. `ci.yml` permanece estritamente read-only (`permissions: contents: read`); `release.yml` mantém `permissions: contents: read` no topo e `contents: write` apenas no job `release`; `seal-baseline.yml` exige `permissions: {}` no topo e exatamente uma linha com `write` (`contents: write` no job `seal`), mantendo a proibição de `write-all`, `id-token`, `packages:` e `actions:`. As checagens de pinagem SHA-40 em todos os `uses:` e ausência de `${{` em blocos `run:` passam a cobrir também `seal-baseline.yml`.
- **Suíte dedicada (`tests/harness/test_seal_baseline_workflow.py`):** verifica de forma determinística e offline a conformidade com `harness/packs/github/scripts/check_github_workflows.py` (`strict_finops=True`), hardening do YAML, validação de `branch`/`expected_sha`/ADR/dirty-check em repositórios Git temporários e presença deste ADR.
- **Preservação do `Guard 3` (`ASI03`):** nenhuma regra de `Guard 3`, hook local, gate de `scripts/harness/`, `harness/core.toml` ou `.agents/hooks.json` é afrouxada ou modificada. O `GITHUB_TOKEN` não habilita auto-selagem por agentes.

## Consequences

- O mantenedor humano consegue selar `harness/baseline.json` em branches de feature revisadas diretamente pela interface do GitHub, sem abrir terminal local, mantendo trilha auditável de execução e exigência de ADR.
- **Comportamento do `GITHUB_TOKEN` e reexecução do CI:** por proteção anti-recursão do GitHub Actions, commits enviados com `GITHUB_TOKEN` não re-disparam automaticamente workflows `on: pull_request`. Após a selagem, o mantenedor deve reexecutar o CI manualmente usando "Re-run jobs" no Pull Request ou disparando `workflow_dispatch` em `ci.yml` para validar o novo SHA da branch.
- Como `check_tamper.py --update` executa código Python da branch alvo, o mantenedor continua responsável por revisar o diff apontado por `expected_sha` antes de acionar o workflow. O risco residual é contido pela ausência de `GH_TOKEN` no step de selagem, pela neutralização de `.git/hooks`, pela restrição de commit exclusivo a `harness/baseline.json` e pelo escopo mínimo do `GITHUB_TOKEN`.
- Qualquer novo workflow, ampliação de permissão ou ação externa adicional continua bloqueado por `tests/harness/test_workflows.py` e exige novo ADR.

### Alternativas descartadas

- **Gatilho automático por label ou comentário em Pull Request:** exigiria `pull_request_target` ou automação acoplada a eventos externos, ampliando a superfície de abuso e enfraquecendo a natureza estritamente humana do `Guard 3` (`ASI03`).
- **`expected_sha` opcional:** deixaria aberta uma janela TOCTOU para push concorrente não revisado entre a decisão humana e o checkout da branch alvo.
- **Instalar `astral-sh/setup-uv` com `enable-cache: true`:** adicionaria dependência externa desnecessária para scripts `stdlib-only` e introduziria superfície de envenenamento de cache em job com `contents: write` (`FINOPS-003`).
- **Passar `-c http.extraheader=...` em `argv` sem desabilitar `core.hooksPath`:** exporia a credencial em listagens de processo e permitiria captura por `.git/hooks/*` adulterados na branch alvo.
- **PAT ou GitHub App para re-disparar automaticamente `on: pull_request`:** introduziria credenciais estáticas ou segredos extras com escopo elevado e exigência de rotação, desproporcionais ao ganho operacional.
- **Distribuir o workflow para repositórios consumidores via `kuara init` ou templates:** imporia um workflow com `contents: write` sem decisão explícita de cada mantenedor.
