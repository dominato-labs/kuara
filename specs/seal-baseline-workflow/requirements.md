# Requisitos: Selagem Humana de `harness/baseline.json` via `workflow_dispatch`

## Introdução

No repositório canônico **Kûara** (`dominato-labs/kuara`), a baseline anti-tamper `harness/baseline.json` protege os arquivos críticos do harness (`scripts/harness/*.py`, `harness/core.toml`, `.agents/hooks.json` e `src/kuara/cli.py`), e a guarda `Guard 3` (`ASI03`) impede que agentes de IA atualizem esse arquivo por conta própria. Quando um Pull Request altera legitimamente um arquivo protegido com o devido ADR em `docs/adr/`, o mantenedor humano precisava abrir um terminal local ou no container para executar `check_tamper.py --update`, commitar e fazer push na branch de feature. Esta especificação introduz o workflow manual `.github/workflows/seal-baseline.yml` acionado exclusivamente por `workflow_dispatch` a partir da branch `main`, separando a computação da baseline em um job somente leitura (`compute`) da publicação em um runner limpo protegido por ambiente com aprovação humana obrigatória (`publish`, `environment: baseline-sealing`), preservando o `Guard 3` (`ASI03`), sem credenciais estáticas (PAT), sem cache compartilhado, sem tocar arquivos protegidos por `harness/baseline.json` e sem bump de versão.

## Glossário

- **Workflow `seal-baseline.yml`**: arquivo `.github/workflows/seal-baseline.yml` executado sob demanda via `workflow_dispatch` a partir de `refs/heads/main`.
- **Job `compute`**: primeiro job de `.github/workflows/seal-baseline.yml`, com `permissions: contents: read`, responsável por validar entradas, conferir `HEAD == EXPECTED_SHA` e ADR em `docs/adr/`, executar `check_tamper.py --update` e `check_controls.py` e exportar apenas o conteúdo validado de `harness/baseline.json` e seu digest SHA-256.
- **Job `publish`**: segundo job de `.github/workflows/seal-baseline.yml` (`needs: compute`), executado em runner limpo (zero `uses:`), protegido por `environment: baseline-sealing` (revisores humanos obrigatórios vinculados a `main`) e único job com `permissions: contents: write`, responsável por revalidar o JSON recebido, criar o commit sobre `EXPECTED_SHA` e publicar atomicamente somente se a referência remota ainda apontar para `EXPECTED_SHA`.
- **Branch de feature alvo (`inputs.branch`)**: nome da branch remota (`feat/*`, `fix/*` ou `chore/*`) cuja cópia de `harness/baseline.json` será recalculada e selada.
- **SHA esperado (`inputs.expected_sha`)**: hash Git SHA-40 obrigatório fornecido pelo mantenedor para travar a ponta exata da branch alvo contra alteração concorrente (TOCTOU) tanto no checkout quanto na publicação.

## Requisitos

### Requisito 1: Gatilho manual, separação de jobs, aprovação humana e menor privilégio

**História:** Como mantenedor humano do Kûara, quero que a computação da baseline ocorra em um job somente leitura e que a publicação com `contents: write` ocorra em um runner limpo protegido por ambiente com aprovação humana obrigatória, para impedir que código da branch alvo ou disparos automatizados via API escrevam na branch sem aprovação humana explícita.

#### Critérios de Aceite

1. O arquivo `.github/workflows/seal-baseline.yml` DEVE declarar exclusivamente o gatilho `workflow_dispatch:` com os inputs obrigatórios `branch` (tipo `string`, `required: true`) e `expected_sha` (tipo `string`, `required: true`), sem gatilhos `push`, `pull_request`, `pull_request_target`, `schedule` ou `workflow_call`.
2. `.github/workflows/seal-baseline.yml` DEVE declarar `permissions: {}` no nível do workflow (zero permissões herdadas por padrão), `permissions:` contendo exclusivamente `contents: read` no job `compute`, e `permissions:` contendo exclusivamente `contents: write` no job `publish`, sem `write-all`, `id-token`, `packages:` ou `actions:`.
3. O job `compute` DEVE declarar `if: github.ref == 'refs/heads/main'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 10`, e o job `publish` DEVE declarar `needs: compute`, `if: github.ref == 'refs/heads/main' && needs.compute.outputs.changed == 'true'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 5` e `environment: baseline-sealing`, além de bloco `concurrency:` no workflow com `cancel-in-progress: false`.
4. O workflow `.github/workflows/seal-baseline.yml` DEVE usar exclusivamente `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (`v7.0.1`) pinada por SHA-40 completo com `ref: refs/heads/${{ inputs.branch }}` e `persist-credentials: false` somente no job `compute`, sem `uses:` no job `publish`, sem `astral-sh/setup-uv` e sem cache compartilhado (`enable-cache: true`).
5. Nenhum bloco `run:` em `.github/workflows/seal-baseline.yml` DEVE conter interpolação `${{ ... }}`; todos os valores provenientes de `inputs.*`, `needs.compute.outputs.*` e `github.token` DEVEM ser repassados exclusivamente por meio de blocos `env:` no nível de step (nunca em `env:` global de job).

### Requisito 2: Validação estrita de entradas, anti-TOCTOU obrigatório e exigência de ADR

**História:** Como mantenedor do Kûara, quero que o workflow rejeite nomes de branch inválidos, divergência do SHA esperado obrigatório e branches sem ADR em `docs/adr/`, para garantir que apenas commits revisados de branches de feature documentadas tenham sua baseline selada.

#### Critérios de Aceite

1. QUANDO o job `compute` iniciar a etapa de validação de entradas (antes de fazer checkout da branch alvo), o workflow DEVE validar `TARGET_BRANCH` contra o padrão `^(feat|fix|chore)/[A-Za-z0-9._/-]+$` com comprimento máximo de `128` caracteres e rejeitar com código de saída `1` qualquer valor que seja `main` ou `master`, que contenha `..`, `//`, `@{` ou `/.`, que comece por `-`, que termine em `/`, `.` ou `.lock`, ou que contenha segmentos iniciados por `.` ou terminados em `.lock`.
2. SE `EXPECTED_SHA` estiver vazio ou não corresponder ao padrão `^[0-9a-f]{40}$`, ENTÃO o step de validação de entradas DEVE encerrar com código de saída `1` antes de efetuar checkout ou executar scripts da branch alvo.
3. QUANDO o commit `HEAD` da branch alvo após o checkout divergir do valor de `EXPECTED_SHA`, o job `compute` DEVE falhar com código de saída `1` sem executar `check_tamper.py --update` nem acionar `publish`.
4. QUANDO o diff entre `origin/main` e `HEAD` da branch alvo (`git diff --name-only --diff-filter=AM origin/main...HEAD -- docs/adr/`) não contiver ao menos um arquivo `docs/adr/*.md` (excluindo `docs/adr/0000-template.md`), o job `compute` DEVE falhar com código de saída `1` com mensagem explícita referenciando a obrigatoriedade de ADR antes de executar a selagem.

### Requisito 3: Computação `stdlib-only` isolada e publicação atômica condicional ao SHA remoto exato

**História:** Como mantenedor do Kûara, quero que o job `compute` execute os scripts da branch alvo sem permissão de escrita e exporte apenas o conteúdo validado de `harness/baseline.json`, e que o job `publish` em runner limpo publique o commit somente se a referência remota ainda apontar exatamente para `EXPECTED_SHA`, para eliminar risco de comprometimento do runner privilegiado e de corridas TOCTOU na escrita.

#### Critérios de Aceite

1. QUANDO as validações de branch, SHA esperado e ADR passarem no job `compute`, o workflow DEVE executar `python3 scripts/harness/check_tamper.py --update` e `python3 scripts/harness/check_controls.py` em step dedicado sem `GH_TOKEN` nem `GITHUB_TOKEN` no seu bloco `env:`.
2. QUANDO `git status --porcelain` estiver vazio após a execução de `check_tamper.py --update` e `check_controls.py`, o job `compute` DEVE gravar `changed=false` em `$GITHUB_OUTPUT` e encerrar com código de saída `0`, fazendo com que o job `publish` não seja executado.
3. SE `git status --porcelain` listar qualquer arquivo diferente de `harness/baseline.json` (modificado, adicionado, deletado ou não rastreado), ENTÃO o job `compute` DEVE abortar com código de saída `1` sem acionar `publish`.
4. QUANDO `git status --porcelain` indicar alteração exclusiva em `harness/baseline.json`, o job `compute` DEVE validar o esquema JSON v2 de `harness/baseline.json` (`version == 2` e mapa `files` não vazio com chaves de caminhos monitorados válidos e digests SHA-256 hex de 64 caracteres) e exportar `changed=true`, `baseline_b64` e `baseline_sha256` em `$GITHUB_OUTPUT`.
5. QUANDO o job `publish` executar em runner limpo (após aprovação no environment `baseline-sealing`), o workflow DEVE revalidar `TARGET_BRANCH`, `EXPECTED_SHA`, `BASELINE_SHA256` e o esquema JSON v2 decodificado de `BASELINE_B64`, inicializar um repositório Git isolado em diretório temporário limpo (sem executar código da branch alvo e com `-c core.hooksPath=/dev/null -c core.fsmonitor=false`), conferir que a referência remota `refs/heads/${TARGET_BRANCH}` existe e aponta exatamente para `EXPECTED_SHA`, gravar exclusivamente `harness/baseline.json`, criar o commit filho direto de `EXPECTED_SHA` com a mensagem exata `chore(harness): seal baseline.json via workflow_dispatch` sob identidade `github-actions[bot]` e executar `git push --force-with-lease="refs/heads/${TARGET_BRANCH}:${EXPECTED_SHA}"` com `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=http.https://github.com/.extraheader` e `GIT_CONFIG_VALUE_0` mascarado via `::add-mask::`, falhando se a branch remota tiver sido removida, avançada ou recuada, sem introduzir novos secrets ou PATs.

### Requisito 4: Governança (`ADR-0022`), conformidade de sensores e testes determinísticos offline

**História:** Como mantenedor do Kûara, quero que a arquitetura de 2 jobs, o environment protegido, a publicação condicional ao SHA remoto exato e o procedimento correto de CI pós-selagem sejam documentados em ADR e verificados por testes estáticos e comportamentais offline sem alterar arquivos protegidos do harness nem exigir bump de versão, para manter a auditabilidade e permitir uso imediato após o merge.

#### Critérios de Aceite

1. A decisão arquitetural DEVE ser documentada em `docs/adr/0022-workflow-dispatch-baseline-sealing.md`, cobrindo a preservação do `Guard 3` (`ASI03`), a separação de jobs (`compute` read-only vs. `publish` em runner limpo sem `uses:`), o environment `baseline-sealing` com revisores humanos obrigatórios vinculados a `main`, a proteção anti-TOCTOU obrigatória por `expected_sha` no checkout e na publicação atômica (`--force-with-lease=<ref>:<expected_sha>`), o isolamento `stdlib-only` sem cache nem token no step de selagem, a exigência de ADR no diff, o comportamento do `GITHUB_TOKEN` quanto ao não re-disparo de checks `on: pull_request`, o procedimento correto para disparar uma nova execução do CI sobre o **novo commit selado** (fechar e reabrir o PR ou push autenticado como usuário, explicando por que "Re-run jobs" não serve por reutilizar o SHA anterior) e conferir que o check `verify` foi registrado no SHA do commit selado, além da atualização controlada de `tests/harness/test_workflows.py`.
2. `tests/harness/test_workflows.py` DEVE declarar exatamente `["ci.yml", "release.yml", "seal-baseline.yml"]`, validar `permissions: {}` no topo, `permissions: contents: read` no job `compute` e `contents: write` exclusivamente no job `publish` (com `environment: baseline-sealing` e zero `uses:`) para `seal-baseline.yml` (mantendo `permissions: contents: read` para `ci.yml` e `release.yml`), manter a proibição de `write-all`, `id-token`, `packages:` e `actions:`, e aplicar as checagens de pinagem SHA-40 e ausência de `${{` em `run:` também a `seal-baseline.yml`.
3. `tests/harness/test_seal_baseline_workflow.py` DEVE verificar de forma determinística e offline: conformidade de `.github/workflows/seal-baseline.yml` com `harness/packs/github/scripts/check_github_workflows.py` (`strict_finops=True` com `0` violações), gatilho exclusivo `workflow_dispatch`, inputs obrigatórios `branch` e `expected_sha`, separação de jobs `compute` (`contents: read`) e `publish` (`environment: baseline-sealing`, `contents: write`, zero `uses:`), guarda `refs/heads/main`, `permissions: {}` no topo, uso exclusivo de `actions/checkout` pinado por SHA-40 com `ref: refs/heads/...` e `persist-credentials: false`, isolamento de `GH_TOKEN` fora do step de selagem, uso de `core.hooksPath=/dev/null`, `GIT_CONFIG_*` e `--force-with-lease`, zero interpolação `${{` em `run:`, comportamento da lógica de validação de branch/`expected_sha`/ADR/dirty-check/validação JSON v2 e comportamento real da publicação condicional ao SHA remoto exato em `tmp_path` sem rede (incluindo sucesso no SHA exato, falha em branch removida, falha em branch avançada e falha em branch recuada), e existência e seções essenciais do `ADR-0022`.
4. A entrega NÃO DEVE alterar nenhum arquivo listado em `harness/baseline.json` (`scripts/harness/*`, `harness/core.toml`, `.agents/hooks.json`, `src/kuara/cli.py`), nenhum arquivo sob `_PRODUCT_SURFACE_PREFIXES` (`harness/packs/*`, `harness/policies/*`, `plugin/*`, `src/*`) nem `CHANGELOG.md` ou `pyproject.toml`, passando integralmente em `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`, código `0`).

## Fora de Escopo

- Alterar `scripts/harness/*`, `harness/core.toml`, `harness/baseline.json` ou `.agents/hooks.json` neste PR.
- Provisionar manualmente o GitHub Environment `baseline-sealing` e seus revisores obrigatórios nas configurações do repositório no GitHub (ação administrativa do mantenedor após ou antes do merge, documentada no `ADR-0022`).
- Criar Personal Access Tokens (PAT), GitHub Apps adicionais ou novos secrets no repositório para re-disparar automaticamente o workflow `ci.yml` após o push da selagem.
- Realizar bump de versão SemVer ou editar `CHANGELOG.md` (workflow interno de manutenção, sem alteração na superfície de produto).
- Projetar ou distribuir `.github/workflows/seal-baseline.yml` automaticamente via `kuara init` ou `harness/packs/github/templates/` para repositórios consumidores.
