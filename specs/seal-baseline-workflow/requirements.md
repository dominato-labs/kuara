# Requisitos: Selagem Humana de `harness/baseline.json` via `workflow_dispatch`

## Introdução

No repositório canônico **Kûara** (`dominato-labs/kuara`), a baseline anti-tamper `harness/baseline.json` protege os arquivos críticos do harness (`scripts/harness/*.py`, `harness/core.toml`, `.agents/hooks.json` e `src/kuara/cli.py`), e a guarda `Guard 3` (`ASI03`) impede que agentes de IA atualizem esse arquivo por conta própria. Quando um Pull Request altera legitimamente um arquivo protegido com o devido ADR em `docs/adr/`, o mantenedor humano precisava abrir um terminal local ou no container para executar `check_tamper.py --update`, commitar e fazer push na branch de feature. Esta especificação introduz o workflow manual `.github/workflows/seal-baseline.yml` acionado exclusivamente por `workflow_dispatch` a partir da branch `main`, permitindo que o mantenedor humano sele `harness/baseline.json` em uma branch de feature diretamente pela interface do GitHub, preservando o `Guard 3` (`ASI03`), sem credenciais estáticas (PAT), sem cache compartilhado no job privilegiado, sem tocar arquivos protegidos por `harness/baseline.json` e sem bump de versão.

## Glossário

- **Workflow `seal-baseline.yml`**: arquivo `.github/workflows/seal-baseline.yml` executado sob demanda pelo mantenedor humano via `workflow_dispatch` a partir de `refs/heads/main`.
- **Branch de feature alvo (`inputs.branch`)**: nome da branch remota (`feat/*`, `fix/*` ou `chore/*`) cuja cópia de `harness/baseline.json` será recalculada e selada.
- **SHA esperado (`inputs.expected_sha`)**: hash Git SHA-40 obrigatório fornecido pelo mantenedor para travar a ponta exata da branch alvo contra alteração concorrente (TOCTOU) antes da selagem.
- **Selagem da baseline**: execução direta `stdlib-only` de `python3 scripts/harness/check_tamper.py --update` seguida de validação imediata por `python3 scripts/harness/check_controls.py` e commit exclusivo de `harness/baseline.json`.
- **Contrato de workflows (`tests/harness/test_workflows.py`)**: suíte estática de segurança que restringe os workflows permitidos no repositório, suas permissões, pinagem SHA-40 e ausência de interpolação `${{ ... }}` em blocos `run:`.

## Requisitos

### Requisito 1: Gatilho manual, controle de permissão e guarda de execução em `main`

**História:** Como mantenedor humano do Kûara, quero acionar a selagem de `harness/baseline.json` exclusivamente de forma manual via `workflow_dispatch` rodando a definição confiável de `main`, para impedir que agentes ou branches não revisadas acionem ou alterem o workflow de selagem.

#### Critérios de Aceite

1. O arquivo `.github/workflows/seal-baseline.yml` DEVE declarar exclusivamente o gatilho `workflow_dispatch:` com os inputs obrigatórios `branch` (tipo `string`, `required: true`) e `expected_sha` (tipo `string`, `required: true`), sem gatilhos `push`, `pull_request`, `pull_request_target`, `schedule` ou `workflow_call`.
2. `.github/workflows/seal-baseline.yml` DEVE declarar `permissions: {}` no nível do workflow (zero permissões herdadas por padrão) e `permissions:` contendo exclusivamente `contents: write` no job `seal`, sem `write-all`, `id-token`, `packages:` ou `actions:`.
3. O job `seal` DEVE declarar `if: github.ref == 'refs/heads/main'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 10` e bloco `concurrency:` com `cancel-in-progress: false` para impedir execução a partir de branches não mescladas e evitar cancelamento no meio do push.
4. O workflow `.github/workflows/seal-baseline.yml` DEVE usar exclusivamente `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (`v7.0.1`) pinada por SHA-40 completo com `persist-credentials: false`, sem `astral-sh/setup-uv`, sem cache compartilhado (`enable-cache: true`) e sem outras actions externas.
5. Nenhum bloco `run:` em `.github/workflows/seal-baseline.yml` DEVE conter interpolação `${{ ... }}`; todos os valores provenientes de `inputs.*` e `github.token` DEVEM ser repassados exclusivamente por meio de blocos `env:` no nível de step (nunca em `env:` global do job).

### Requisito 2: Validação estrita de entradas, anti-TOCTOU obrigatório e exigência de ADR

**História:** Como mantenedor do Kûara, quero que o workflow rejeite nomes de branch inválidos, divergência do SHA esperado obrigatório e branches sem ADR em `docs/adr/`, para garantir que apenas commits revisados de branches de feature documentadas tenham sua baseline selada.

#### Critérios de Aceite

1. QUANDO o job `seal` iniciar a etapa de validação de entradas (antes de fazer checkout da branch alvo), o workflow DEVE validar `TARGET_BRANCH` contra o padrão `^(feat|fix|chore)/[A-Za-z0-9._/-]+$` com comprimento máximo de `128` caracteres e rejeitar com código de saída `1` qualquer valor que seja `main` ou `master`, que contenha `..`, `//`, `@{` ou `/.`, que comece por `-`, que termine em `/`, `.` ou `.lock`, ou que contenha segmentos iniciados por `.` ou terminados em `.lock`.
2. SE `EXPECTED_SHA` estiver vazio ou não corresponder ao padrão `^[0-9a-f]{40}$`, ENTÃO o step de validação de entradas DEVE encerrar com código de saída `1` antes de efetuar checkout ou executar scripts da branch alvo.
3. QUANDO o commit `HEAD` da branch alvo após o checkout divergir do valor de `EXPECTED_SHA`, o workflow DEVE falhar com código de saída `1` sem executar `check_tamper.py --update` nem criar commit.
4. QUANDO o diff entre `origin/main` e `HEAD` da branch alvo (`git diff --name-only --diff-filter=AM origin/main...HEAD -- docs/adr/`) não contiver ao menos um arquivo `docs/adr/*.md` (excluindo `docs/adr/0000-template.md`), o workflow DEVE falhar com código de saída `1` com mensagem explícita referenciando a obrigatoriedade de ADR antes de executar a selagem.

### Requisito 3: Selagem `stdlib-only` isolada, commit exclusivo e push seguro via `GITHUB_TOKEN`

**História:** Como mantenedor do Kûara, quero que o workflow recalcule e valide a baseline sem credenciais no ambiente de execução dos scripts da branch alvo, neutralize `.git/hooks`, garanta que somente `harness/baseline.json` foi modificado e publique o commit usando apenas `GITHUB_TOKEN` efêmero via `GIT_CONFIG_*`, para evitar vazamento de credenciais, sequestro de hooks ou pushes forçados.

#### Critérios de Aceite

1. QUANDO as validações de branch, SHA esperado e ADR passarem, o workflow DEVE executar `python3 scripts/harness/check_tamper.py --update` e `python3 scripts/harness/check_controls.py` em step dedicado sem `GH_TOKEN` nem `GITHUB_TOKEN` no seu bloco `env:`.
2. QUANDO `git status --porcelain` estiver vazio após a execução de `check_tamper.py --update` e `check_controls.py`, o workflow DEVE encerrar com código de saída `0` sem criar commit vazio e sem executar `git push`.
3. SE `git status --porcelain` listar qualquer arquivo diferente de `harness/baseline.json` (modificado, adicionado, deletado ou não rastreado), ENTÃO o workflow DEVE abortar com código de saída `1` sem criar commit e sem executar `git push`.
4. QUANDO `git status --porcelain` indicar alteração exclusiva em `harness/baseline.json`, o workflow DEVE fazer `git add -- harness/baseline.json`, criar commit com `-c core.hooksPath=/dev/null` e mensagem exata `chore(harness): seal baseline.json via workflow_dispatch` sob identidade `github-actions[bot]`, mascarar o header base64 via `::add-mask::` e executar `git -c core.hooksPath=/dev/null push` com `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=http.https://github.com/.extraheader` e `GIT_CONFIG_VALUE_0` em memória (sem expor credencial em `argv`, sem gravar em `.git/config`, sem `--force`, sem `--force-with-lease` e explicitamente para `HEAD:refs/heads/${TARGET_BRANCH}`, nunca para `main`), sem introduzir novos secrets ou PATs.

### Requisito 4: Governança (`ADR-0022`), conformidade de sensores e testes determinísticos offline

**História:** Como mantenedor do Kûara, quero que o novo workflow com permissão `contents: write` seja documentado em ADR (sem colisão com `ADR-0021`) e verificado por testes estáticos offline sem alterar arquivos protegidos do harness nem exigir bump de versão, para manter a auditabilidade e permitir uso imediato após o merge.

#### Critérios de Aceite

1. A decisão arquitetural DEVE ser documentada em `docs/adr/0022-workflow-dispatch-baseline-sealing.md`, cobrindo a preservação do `Guard 3` (`ASI03`), a proteção anti-TOCTOU obrigatória por `expected_sha`, a guarda `github.ref == 'refs/heads/main'`, o isolamento `stdlib-only` sem cache nem token no step de selagem, a neutralização de `.git/hooks` via `core.hooksPath=/dev/null` e `GIT_CONFIG_*`, a exigência de ADR no diff, o comportamento do `GITHUB_TOKEN` quanto ao não re-disparo automático de checks `on: pull_request` (e como reexecutar o CI após a selagem) e a atualização controlada do contrato em `tests/harness/test_workflows.py`.
2. `tests/harness/test_workflows.py` DEVE declarar exatamente `["ci.yml", "release.yml", "seal-baseline.yml"]`, validar `permissions: {}` no topo e `contents: write` apenas no job `seal` para `seal-baseline.yml` (mantendo `permissions: contents: read` para `ci.yml` e `release.yml`), manter a proibição de `write-all`, `id-token`, `packages:` e `actions:`, e aplicar as checagens de pinagem SHA-40 e ausência de `${{` em `run:` também a `seal-baseline.yml`.
3. `tests/harness/test_seal_baseline_workflow.py` DEVE verificar de forma determinística e offline: conformidade de `.github/workflows/seal-baseline.yml` com `harness/packs/github/scripts/check_github_workflows.py` (`strict_finops=True` com `0` violações), gatilho exclusivo `workflow_dispatch`, inputs obrigatórios `branch` e `expected_sha`, guarda `refs/heads/main`, `permissions: {}` no topo e `contents: write` no job `seal`, uso exclusivo de `actions/checkout` pinado por SHA-40 com `persist-credentials: false` (sem `setup-uv` nem cache), isolamento de `GH_TOKEN` fora do step de selagem, uso de `core.hooksPath=/dev/null` e `GIT_CONFIG_*`, zero interpolação `${{` em `run:`, comportamento da lógica de validação de branch/`expected_sha`/ADR/dirty-check em `tmp_path` sem rede, e existência e seções essenciais do `ADR-0022`.
4. A entrega NÃO DEVE alterar nenhum arquivo listado em `harness/baseline.json` (`scripts/harness/*`, `harness/core.toml`, `.agents/hooks.json`, `src/kuara/cli.py`), nenhum arquivo sob `_PRODUCT_SURFACE_PREFIXES` (`harness/packs/*`, `harness/policies/*`, `plugin/*`, `src/*`) nem `CHANGELOG.md` ou `pyproject.toml`, passando integralmente em `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`, código `0`).

## Fora de Escopo

- Alterar `scripts/harness/*`, `harness/core.toml`, `harness/baseline.json` ou `.agents/hooks.json` neste PR.
- Criar Personal Access Tokens (PAT), GitHub Apps adicionais ou novos secrets no repositório para re-disparar automaticamente o workflow `ci.yml` após o push da selagem.
- Realizar bump de versão SemVer ou editar `CHANGELOG.md` (workflow interno de manutenção, sem alteração na superfície de produto).
- Projetar ou distribuir `.github/workflows/seal-baseline.yml` automaticamente via `kuara init` ou `harness/packs/github/templates/` para repositórios consumidores.
