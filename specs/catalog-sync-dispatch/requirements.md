# Requisitos: Disparo Cross-Repo de Sincronização Pós-Release do Catálogo

## Introdução

O workflow `.github/workflows/release.yml` (introduzido no `ADR-0012`) publica automaticamente a tag anotada `vX.Y.Z` e a GitHub Release no merge em `main` do repositório público `dominato-labs/kuara`, mas não notifica consumidores externos do catálogo público (`ADR-0010`) após a publicação efetiva de uma versão estável. Esta especificação adiciona outputs estruturados ao job `release` e um segundo job isolado `dispatch-catalog-sync` em `.github/workflows/release.yml` para emitir um evento `repository_dispatch` (`event_type: "kuara-catalog-release"`) ao repositório consumidor configurado por secrets do Environment `catalog-dispatch`, usando token efêmero de instalação de um GitHub App dedicado, sem chaves pessoais estáticas (PAT), sem expor identificadores do consumidor ou do App no código ou nos logs públicos do GitHub Actions, sem impacto em forks ou Pull Requests, sem acoplar o template genérico do pack `github` e sem tocar arquivos protegidos por `harness/baseline.json`.

## Glossário

- **Job `release`**: primeiro job de `.github/workflows/release.yml`, responsável por extrair as notas do `CHANGELOG.md`, criar a tag anotada `v<versão>` quando ausente e publicar a GitHub Release de forma idempotente.
- **Job `dispatch-catalog-sync`**: segundo job de `.github/workflows/release.yml` (`needs: release`), executado apenas após publicação efetiva não-draft em `refs/heads/main` de `dominato-labs/kuara`.
- **Environment `catalog-dispatch`**: GitHub Environment configurado no repositório canônico com regra de proteção restrita exclusivamente à branch `main`, isolando e mascarando automaticamente nos logs desde a primeira leitura os secrets do GitHub App dedicado e do destino (`CATALOG_SYNC_APP_ID`, `CATALOG_SYNC_APP_PRIVATE_KEY`, `CATALOG_SYNC_TARGET_OWNER` e `CATALOG_SYNC_TARGET_REPO`).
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

### Requisito 2: Job isolado `dispatch-catalog-sync` com destino protegido por secrets de Environment e validação pré-token

**História:** Como mantenedor do ecossistema Kûara, quero que uma nova release estável em `dominato-labs/kuara` leia o ID do App e o destino exclusivamente via secrets do Environment `catalog-dispatch` e valide as entradas antes de emitir um token efêmero de GitHub App e enviar o `repository_dispatch`, para automatizar a sincronização do catálogo sem usar PAT estático, sem expor identificadores no código ou nos logs públicos do Actions e sem emitir tokens desnecessários.

#### Critérios de Aceite

1. `.github/workflows/release.yml` DEVE declarar o job `dispatch-catalog-sync` com `needs: release`, `if: github.ref == 'refs/heads/main' && github.repository == 'dominato-labs/kuara' && needs.release.outputs.published == 'true'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 5`, `environment: catalog-dispatch` e `permissions: contents: read` (sem nenhuma permissão `: write` no próprio repositório `dominato-labs/kuara`, sem referências a `vars.CATALOG_SYNC_*` e sem valores padrão literais identificando o consumidor).
2. SE qualquer um dos secrets `secrets.CATALOG_SYNC_APP_ID`, `secrets.CATALOG_SYNC_TARGET_OWNER` ou `secrets.CATALOG_SYNC_TARGET_REPO` estiver vazio, ENTÃO o step inicial de preparação (`id: prepare`) do job `dispatch-catalog-sync` DEVE receber esses insumos exclusivamente via `secrets.*` (garantindo mascaramento pelo runner no cabeçalho `env:` antes de iniciar o script), emitir anotação `::warning::` estática sem interpolar identificadores, gravar `ready=false` em `$GITHUB_OUTPUT` e encerrar com código `0`, pulando a geração de token e a chamada de dispatch sem falhar o workflow.
3. SE `VERSION` contiver hífen (`*-*`, indicando pré-release SemVer), ENTÃO o step inicial de preparação (`id: prepare`) DEVE emitir anotação `::warning::` explícita, gravar `ready=false` em `$GITHUB_OUTPUT` e encerrar com código `0` antes da emissão de qualquer token, garantindo que apenas releases estáveis acionem o consumidor.
4. QUANDO `APP_ID`, `TARGET_OWNER` e `TARGET_REPO` estiverem preenchidos e `VERSION` for estável (sem `-`), o step `prepare` DEVE receber os insumos exclusivamente via `env:` a partir de `secrets.CATALOG_SYNC_*` e `needs.release.outputs.*` (zero `${{` dentro de `run:` e zero `vars.*`), ativar `set -euo pipefail`, validar `APP_ID` contra `^[1-9][0-9]*$`, `TAG` contra `^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$` com igualdade `TAG == v${VERSION}`, `COMMIT_SHA` contra `^[0-9a-f]{40}$`, e `TARGET_OWNER` e `TARGET_REPO` contra `^[A-Za-z0-9_.-]+$` rejeitando `.`, `..` ou segmentos contendo `..`, emitindo mensagens estáticas em `stderr` sem ecoar valores sensíveis, falhando com código `1` antes de emitir token se qualquer validação divergir e gravando apenas `ready=true` em `$GITHUB_OUTPUT` quando aprovado.
5. QUANDO `steps.prepare.outputs.ready == 'true'`, o job `dispatch-catalog-sync` DEVE emitir um token de instalação de curta duração via `actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e` (`v3.5.0`) com `id: app_token`, `app-id: ${{ secrets.CATALOG_SYNC_APP_ID }}`, `private-key: ${{ secrets.CATALOG_SYNC_APP_PRIVATE_KEY }}`, `owner: ${{ secrets.CATALOG_SYNC_TARGET_OWNER }}`, `repositories: ${{ secrets.CATALOG_SYNC_TARGET_REPO }}` e `permission-contents: write`, mantendo o destino mascarado nos logs do runner e da action.
6. QUANDO `steps.prepare.outputs.ready == 'true'`, o step de envio do `repository_dispatch` DEVE receber `GH_TOKEN`, `TAG`, `VERSION`, `COMMIT_SHA`, `TARGET_OWNER` e `TARGET_REPO` exclusivamente via bloco `env:` com `TARGET_OWNER` e `TARGET_REPO` lidos de `secrets.CATALOG_SYNC_TARGET_OWNER` e `secrets.CATALOG_SYNC_TARGET_REPO` (zero `${{` em `run:` e zero `vars.*`), ativar `set -euo pipefail`, exigir `GH_TOKEN` não vazio e serializar o JSON via `jq -n --arg tag "$TAG" --arg version "$VERSION" --arg commit_sha "$COMMIT_SHA"` com `event_type: "kuara-catalog-release"` e `client_payload: {tag, version, commit_sha}`, enviando-o por `gh api "repos/${TARGET_OWNER}/${TARGET_REPO}/dispatches" --method POST --input -`.

### Requisito 3: Isolamento do template opt-in do pack `github`

**História:** Como mantenedor de um projeto consumidor do pack `github`, quero que o template opt-in de release permaneça genérico e sem acoplamento ao despacho pós-release do repositório canônico, para reutilizá-lo sem herdar jobs ou segredos específicos.

#### Critérios de Aceite

1. O arquivo `harness/packs/github/templates/workflows/release.yml` DEVE permanecer inalterado, sem o job `dispatch-catalog-sync`, sem `environment: catalog-dispatch`, sem chaves `CATALOG_SYNC_*` e sem referências a `secrets.` ou `vars.`.
2. Tanto `.github/workflows/release.yml` quanto `harness/packs/github/templates/workflows/release.yml` DEVEM continuar passando em `harness/packs/github/scripts/check_github_workflows.py` com `strict_finops=True` produzindo `0` violações.

### Requisito 4: Registro arquitetural (`ADR-0020`), recuperação operacional, higiene OSS e testes determinísticos

**História:** Como mantenedor do Kûara, quero que a evolução de controle em `release.yml` e a recuperação operacional de falhas de despacho sejam documentadas em ADR e verificadas por testes estáticos offline sem expor identificadores do consumidor, sem exigir bump SemVer e sem tocar na baseline anti-tamper, para preservar governança pública auditável.

#### Critérios de Aceite

1. A decisão arquitetural DEVE ser documentada em `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` sem citar slugs de repositórios consumidores ou de GitHub Apps internos nem assumir visibilidade pública do consumidor, registrando o contrato `kuara-catalog-release`, o fornecimento do ID do App e do destino exclusivamente via secrets do Environment `catalog-dispatch` para mascaramento automático nos logs desde a primeira leitura, a validação prévia à emissão do token efêmero pinado por SHA-40, a filtragem de drafts, pré-releases e forks, o procedimento de recuperação operacional (reexecução exclusiva do job falho vs. sincronização manual ou agendada no consumidor), a preservação do template agnóstico no pack `github` e a evolução controlada de `tests/harness/test_workflows.py`.
2. `tests/harness/test_workflows.py` DEVE continuar garantindo que apenas `ci.yml` e `release.yml` existam, que toda action externa use SHA-40, que zero expressões `${{` entrem em `run:`, que `contents: write` permaneça a única permissão `: write` de workflow/job em `release.yml` (exclusivamente no job `release`), que `dispatch-catalog-sync` declare `permissions: contents: read`, que `permission-contents: write` apareça apenas no input `with:` de `actions/create-github-app-token` e que `write-all`, `id-token`, `packages:` e `actions:` continuem ausentes.
3. `tests/harness/test_release_workflow.py` DEVE manter os testes de paridade do job `release` entre `.github/workflows/release.yml` e `harness/packs/github/templates/workflows/release.yml` (proibindo `vars.` em ambos, proibindo `secrets.` no template e no job `release` e restringindo `secrets.*` em `.github/workflows/release.yml` exclusivamente aos quatro secrets `CATALOG_SYNC_*` dentro de `dispatch-catalog-sync`) e validar com valores fictícios genéricos os outputs do job `release`, o bloqueio de `published=true` em draft/no-op, as guardas `if:` e `environment: catalog-dispatch` de `dispatch-catalog-sync`, a validação e o no-op no step `prepare` antes de emitir o token, o mascaramento completo dos identificadores nos logs simulados do runner e da action desde a primeira leitura (inclusive em skip por configuração parcial e com controle negativo contra `vars.*`), a ausência de defaults literais de destino, a construção via `jq -n` do payload `kuara-catalog-release` e a documentação de recuperação no `ADR-0020`.
4. A entrega NÃO DEVE alterar nenhum arquivo listado em `harness/baseline.json`, nenhum arquivo sob `_PRODUCT_SURFACE_PREFIXES` (`scripts/harness/`, `harness/packs/`, `harness/packs-contrib/`, `harness/policies/`, `plugin/`, `src/`, `app/`) nem `CHANGELOG.md`, mantendo a versão `0.19.0` e passando integralmente em `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`, código `0`), incluindo `release-version-bump` e `repo-oss-hygiene`.

## Fora de Escopo

- Alterar ou implementar o workflow receptor em repositórios consumidores externos do catálogo.
- Provisionar manualmente o GitHub App dedicado, a chave privada ou o GitHub Environment `catalog-dispatch` nas configurações da organização ou do repositório no GitHub.
- Disparar sincronização automática a partir de releases em modo rascunho (`draft = true`), de rascunhos promovidos posteriormente pela interface web do GitHub ou de pré-releases (`vX.Y.Z-rc.N`).
- Alterar `harness/packs/github/templates/workflows/release.yml`, `harness/baseline.json` ou realizar bump SemVer além de `0.19.0`.
