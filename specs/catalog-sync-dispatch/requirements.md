# Requisitos: Disparo Cross-Repo de Sincronização Pós-Release do Catálogo

## Introdução

O workflow `.github/workflows/release.yml` (introduzido no `ADR-0012`) publica automaticamente a tag anotada `vX.Y.Z` e a GitHub Release no merge em `main` do repositório público `dominato-labs/kuara`, mas não notifica consumidores externos do catálogo público (`ADR-0010`) após a publicação efetiva de uma versão estável. Esta especificação adiciona outputs estruturados ao job `release` e um segundo job isolado `dispatch-catalog-sync` em `.github/workflows/release.yml` para emitir um evento `repository_dispatch` (`event_type: "kuara-catalog-release"`) para `dominato-labs/kuara-landing` usando token efêmero de instalação de um GitHub App dedicado (`dominato-catalog-sync`), sem chaves pessoais estáticas (PAT), sem impacto em forks ou Pull Requests, sem acoplar o template genérico do pack `github` e sem tocar arquivos protegidos por `harness/baseline.json`.

## Glossário

- **Job `release`**: primeiro job de `.github/workflows/release.yml`, responsável por extrair as notas do `CHANGELOG.md`, criar a tag anotada `v<versão>` quando ausente e publicar a GitHub Release de forma idempotente.
- **Job `dispatch-catalog-sync`**: segundo job de `.github/workflows/release.yml` (`needs: release`), executado apenas após publicação efetiva não-draft em `refs/heads/main` de `dominato-labs/kuara`.
- **Environment `catalog-dispatch`**: GitHub Environment configurado no repositório canônico com regra de proteção restrita exclusivamente à branch `main`, isolando a chave privada do GitHub App `dominato-catalog-sync`.
- **Evento `kuara-catalog-release`**: payload `repository_dispatch` enviado via `POST /repos/{owner}/{repo}/dispatches` contendo `tag`, `version` e `commit_sha`.
- **Template do pack `github`**: arquivo `harness/packs/github/templates/workflows/release.yml`, distribuído de forma opt-in a projetos consumidores do harness.

## Requisitos

### Requisito 1: Outputs estruturados e invariantes do job `release`

**História:** Como mantenedor do Kûara, quero que o job `release` exponha outputs explícitos indicando se uma GitHub Release não-draft foi efetivamente criada, para acionar etapas pós-release somente em publicações reais e inéditas.

#### Critérios de Aceite

1. O job `release` em `.github/workflows/release.yml` DEVE declarar `outputs:` explícitos com as chaves `published`, `tag`, `version` e `commit_sha`, onde `tag` corresponde a `v${VERSION}`, `version` corresponde à versão SemVer validada por `extract_release_notes.py` e `commit_sha` corresponde ao `${GITHUB_SHA}` de 40 dígitos hexadecimais do commit da release.
2. QUANDO `gh release create` concluir com código `0` e `DRAFT` for diferente de `"true"`, o step de publicação do job `release` DEVE gravar `published=true`, `tag=v${VERSION}` e `commit_sha=${GITHUB_SHA}` em `$GITHUB_OUTPUT`.
3. QUANDO a GitHub Release da tag `v${VERSION}` já existir na listagem autenticada (no-op idempotente) OU QUANDO `DRAFT` for igual a `"true"`, o step de publicação do job `release` DEVE gravar `published=false`, `tag=v${VERSION}` e `commit_sha=${GITHUB_SHA}` em `$GITHUB_OUTPUT` e encerrar com código `0`.
4. O job `release` DEVE preservar integralmente os invariantes do `ADR-0012`: `permissions: contents: read` no topo do workflow, `permissions: contents: write` exclusivamente no job `release`, `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (`v7.0.1`) com `persist-credentials: false`, autenticação por `GITHUB_TOKEN` efêmero e zero expressões `${{ ... }}` dentro de blocos `run:`.

### Requisito 2: Job isolado `dispatch-catalog-sync` com token efêmero de GitHub App

**História:** Como mantenedor do ecossistema Kûara, quero que uma nova release estável em `dominato-labs/kuara` emita um `repository_dispatch` autenticado por GitHub App efêmero para `dominato-labs/kuara-landing`, para automatizar a sincronização pública do catálogo sem usar PAT estático nem expor segredos fora da branch `main`.

#### Critérios de Aceite

1. `.github/workflows/release.yml` DEVE declarar o job `dispatch-catalog-sync` com `needs: release`, `if: github.ref == 'refs/heads/main' && github.repository == 'dominato-labs/kuara' && needs.release.outputs.published == 'true'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 5`, `environment: catalog-dispatch` e `permissions: contents: read` (sem nenhuma permissão `: write` no próprio repositório `dominato-labs/kuara`).
2. SE a variável `vars.CATALOG_SYNC_APP_ID` estiver vazia (`vars.CATALOG_SYNC_APP_ID == ''`), ENTÃO o job `dispatch-catalog-sync` DEVE executar um step condicional que emite anotação `::warning::` explícita informando a ausência de provisionamento do GitHub App e encerra com código `0`, pulando a geração de token e a chamada de dispatch sem falhar o workflow.
3. QUANDO `vars.CATALOG_SYNC_APP_ID` não estiver vazia (`vars.CATALOG_SYNC_APP_ID != ''`) e `needs.release.outputs.version` não contiver hífen (`!contains(needs.release.outputs.version, '-')`), o job `dispatch-catalog-sync` DEVE emitir um token de instalação de curta duração via `actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e` (`v3.5.0`) com `id: app_token`, `app-id: ${{ vars.CATALOG_SYNC_APP_ID }}`, `private-key: ${{ secrets.CATALOG_SYNC_APP_PRIVATE_KEY }}`, `owner: ${{ vars.CATALOG_SYNC_TARGET_OWNER || 'dominato-labs' }}`, `repositories: ${{ vars.CATALOG_SYNC_TARGET_REPO || 'kuara-landing' }}` e `permission-contents: write`.
4. QUANDO `vars.CATALOG_SYNC_APP_ID` não estiver vazia, o step de envio do `repository_dispatch` DEVE receber `GH_TOKEN`, `TAG`, `VERSION`, `COMMIT_SHA`, `TARGET_OWNER` e `TARGET_REPO` exclusivamente via bloco `env:` (com zero ocorrências de `${{` dentro de `run:`), ativar `set -euo pipefail`, validar `TAG` contra `^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$`, `COMMIT_SHA` contra `^[0-9a-f]{40}$`, e `TARGET_OWNER` e `TARGET_REPO` contra `^[A-Za-z0-9_.-]+$` rejeitando também `.`, `..` ou segmentos contendo `..`, e falhar com código `1` se qualquer formato divergir.
5. SE `VERSION` contiver hífen (`*-*`, indicando pré-release SemVer), ENTÃO o step de envio do `repository_dispatch` DEVE emitir anotação `::warning::` explícita e encerrar com código `0` antes de chamar a API `dispatches`, garantindo que apenas releases estáveis acionem a landing pública.
6. QUANDO `VERSION` for estável (sem `-`) e todas as validações de formato do critério 2.4 passarem, o step de envio DEVE serializar o JSON via `jq -n --arg tag "$TAG" --arg version "$VERSION" --arg commit_sha "$COMMIT_SHA"` com `event_type: "kuara-catalog-release"` e `client_payload: {tag, version, commit_sha}`, enviando-o por `gh api "repos/${TARGET_OWNER}/${TARGET_REPO}/dispatches" --method POST --input -`.

### Requisito 3: Isolamento do template opt-in do pack `github`

**História:** Como mantenedor de um projeto consumidor do pack `github`, quero que o template opt-in de release permaneça genérico e sem acoplamento ao repositório da landing do Kûara, para reutilizá-lo sem herdar jobs ou segredos específicos do repositório canônico.

#### Critérios de Aceite

1. O arquivo `harness/packs/github/templates/workflows/release.yml` DEVE permanecer inalterado, sem o job `dispatch-catalog-sync`, sem referências a `kuara-landing`, sem `environment: catalog-dispatch` e sem referências a `secrets.`.
2. Tanto `.github/workflows/release.yml` quanto `harness/packs/github/templates/workflows/release.yml` DEVEM continuar passando em `harness/packs/github/scripts/check_github_workflows.py` com `strict_finops=True` produzindo `0` violações.

### Requisito 4: Registro arquitetural (`ADR-0020`), testes determinísticos e perímetro de versão

**História:** Como mantenedor do Kûara, quero que a evolução de controle em `release.yml` seja documentada em ADR e verificada por testes estáticos offline sem exigir bump SemVer nem tocar na baseline anti-tamper, para preservar governança auditável.

#### Critérios de Aceite

1. A decisão arquitetural DEVE ser documentada em `docs/adr/0020-cross-repo-catalog-sync-dispatch.md`, registrando o contrato `kuara-catalog-release`, o modelo de menor privilégio (GitHub App dedicado + Environment `catalog-dispatch` restrito a `main` + action pinada por SHA-40), a filtragem de drafts, pré-releases e forks, a preservação do template agnóstico no pack `github` e a evolução controlada de `tests/harness/test_workflows.py`.
2. `tests/harness/test_workflows.py` DEVE continuar garantindo que apenas `ci.yml` e `release.yml` existam, que toda action externa use SHA-40, que zero expressões `${{` entrem em `run:`, que `contents: write` permaneça a única permissão `: write` de workflow/job em `release.yml` (exclusivamente no job `release`), que `dispatch-catalog-sync` declare `permissions: contents: read`, que `permission-contents: write` apareça apenas no input `with:` de `actions/create-github-app-token` e que `write-all`, `id-token`, `packages:` e `actions:` continuem ausentes.
3. `tests/harness/test_release_workflow.py` DEVE manter os testes de paridade do job `release` entre `.github/workflows/release.yml` e `harness/packs/github/templates/workflows/release.yml` (restringindo a proibição de `secrets.` ao template e ao job `release`) e adicionar testes offline determinísticos cobrindo os outputs do job `release` (`published`, `tag`, `version`, `commit_sha`), o bloqueio de `published=true` em draft/no-op, as guardas `if:` e `environment: catalog-dispatch` de `dispatch-catalog-sync`, o no-op com `::warning::` quando `CATALOG_SYNC_APP_ID` estiver vazio, o bloqueio de pré-releases (`*-*`), a validação regex de entradas e a construção via `jq -n` do payload `kuara-catalog-release`.
4. A entrega NÃO DEVE alterar nenhum arquivo listado em `harness/baseline.json`, nenhum arquivo sob `_PRODUCT_SURFACE_PREFIXES` (`scripts/harness/`, `harness/packs/`, `harness/packs-contrib/`, `harness/policies/`, `plugin/`, `src/`, `app/`) nem `CHANGELOG.md`, mantendo a versão `0.19.0` e passando integralmente em `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`, código `0`), incluindo `release-version-bump` e `repo-oss-hygiene`.

## Fora de Escopo

- Alterar ou implementar o workflow receptor em `dominato-labs/kuara-landing` (tratado em entrega própria naquele repositório).
- Provisionar manualmente o GitHub App `dominato-catalog-sync`, a chave privada ou o GitHub Environment `catalog-dispatch` nas configurações da organização/repositório no GitHub.
- Disparar sincronização automática da landing pública para releases em modo rascunho (`draft = true`) ou pré-releases (`vX.Y.Z-rc.N`).
- Alterar `harness/packs/github/templates/workflows/release.yml`, `harness/baseline.json` ou realizar bump SemVer além de `0.19.0`.
