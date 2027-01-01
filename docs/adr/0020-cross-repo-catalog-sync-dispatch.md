# ADR-0020: Disparo Cross-Repo de Sincronização Pós-Release do Catálogo

- Date: 2027-01-01
- Status: Accepted

## Context

- O `ADR-0012` (`docs/adr/0012-release-automation-workflow.md`) automatizou a criação de tags anotadas e GitHub Releases em `.github/workflows/release.yml` utilizando o `GITHUB_TOKEN` efêmero do job `release`. Entretanto, eventos produzidos com `GITHUB_TOKEN` não acionam workflows subsequentes nem atravessam fronteiras de repositório.
- O repositório público `dominato-labs/kuara-landing` consome o contrato público do catálogo definido no `ADR-0010` (`docs/adr/0010-public-catalog-contract.md`, artefatos `contracts/catalog.pt-BR.json` e `contracts/catalog.v1.schema.json`) e precisa ser notificado automaticamente quando uma nova release estável é efetivamente publicada em `dominato-labs/kuara`.
- A notificação cross-repo precisa operar sem PAT pessoal estático, sem expor credenciais em Pull Requests, branches secundárias ou forks, sem disparar sincronização em rascunhos (`draft`) ou pré-releases SemVer, sem acoplar consumidores do pack `github` ao repositório da landing e sem alterar arquivos protegidos por `harness/baseline.json`.

## Decision

Dividir `.github/workflows/release.yml` em dois jobs com fronteiras de privilégio disjuntas para emitir um evento `repository_dispatch` (`kuara-catalog-release`) a `dominato-labs/kuara-landing` somente após a publicação efetiva de uma release estável em `dominato-labs/kuara`, usando token efêmero de um GitHub App dedicado.

1. **Outputs explícitos no job `release`:** o job `release` preserva integralmente os invariantes do `ADR-0012` (`permissions: contents: write` apenas no próprio job, `actions/checkout` fixado por SHA com `persist-credentials: false`, zero segredos e autenticação via `GITHUB_TOKEN`) e expõe os outputs `published`, `tag`, `version` e `commit_sha`. O valor `published=true` é gravado somente após `gh release create` concluir com sucesso quando `DRAFT != "true"`. Em releases em modo rascunho (`draft`) ou quando a GitHub Release já existir na listagem autenticada (no-op idempotente), o step grava `published=false` e encerra com código `0`.
2. **Segundo job isolado `dispatch-catalog-sync`:** declarado com `needs: release`, `runs-on: ubuntu-24.04`, `timeout-minutes: 5`, `permissions: contents: read` (sem permissão de escrita no próprio `dominato-labs/kuara`), sem `actions/checkout` e isolado no Environment `catalog-dispatch` restrito exclusivamente à branch `main`. A guarda tripla `if: github.ref == 'refs/heads/main' && github.repository == 'dominato-labs/kuara' && needs.release.outputs.published == 'true'` impede execução em forks, branches de feature, reexecuções idempotentes e releases em rascunho (`draft`).
3. **Autenticação cross-repo de menor privilégio via GitHub App:** quando `vars.CATALOG_SYNC_APP_ID` estiver configurado e a versão não indicar pré-release (`!contains(needs.release.outputs.version, '-')`), o step `app_token` usa `actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e` (`v3.5.0`) para emitir um token de instalação de curta duração do GitHub App público `dominato-catalog-sync`, escopado a `dominato-labs/kuara-landing` (`vars.CATALOG_SYNC_TARGET_OWNER` / `vars.CATALOG_SYNC_TARGET_REPO` como overrides opcionais) e com `permission-contents: write` restrito ao bloco `with:` da action. Se `vars.CATALOG_SYNC_APP_ID` estiver vazio, um step condicional emite `::warning::` explícito e encerra com código `0` (degradação limpa sem falhar a publicação da release).
4. **Envio seguro do `repository_dispatch` (`kuara-catalog-release`):** o step de despacho recebe `GH_TOKEN`, `TAG`, `VERSION`, `COMMIT_SHA`, `TARGET_OWNER` e `TARGET_REPO` exclusivamente via bloco `env:`, mantendo zero expressões de contexto do GitHub Actions interpoladas em blocos `run:`. O script ativa `set -euo pipefail`, trata pré-releases (`*-*`) como no-op com `::warning::` e código `0` antes de qualquer chamada HTTP, valida o formato estrito de `TAG`, `COMMIT_SHA`, `TARGET_OWNER` e `TARGET_REPO` (bloqueando segmentos `.`, `..` e substrings `..` contra path traversal), exige `TAG` igual a `v` seguido de `VERSION`, serializa o payload (`event_type: "kuara-catalog-release"` e `client_payload` contendo `tag`, `version` e `commit_sha`) via `jq -n --arg` e envia por `gh api "repos/${TARGET_OWNER}/${TARGET_REPO}/dispatches" --method POST --input -`.
5. **Fronteira de distribuição do pack `github`:** o template opt-in `harness/packs/github/templates/workflows/release.yml` permanece inalterado, genérico e livre de `dispatch-catalog-sync`, `catalog-dispatch`, referências a `dominato-labs/kuara-landing` ou segredos. Ambos os workflows continuam aprovados por `harness/packs/github/scripts/check_github_workflows.py` em modo estrito FinOps.

### Mudanças de controle

- **`tests/harness/test_workflows.py`:** mantém `ci.yml` e `release.yml` como os únicos workflows permitidos, preserva a exigência de pinagem por commit SHA-40 e ausência de expressões de contexto do GitHub Actions em `run:`, garante que `contents: write` permaneça a única permissão `: write` de workflow/job em `release.yml` (restrita ao job `release`), exige `permissions: contents: read` em `dispatch-catalog-sync`, audita `permission-contents: write` exclusivamente no bloco `with:` de `actions/create-github-app-token` e continua barrando `write-all`, `id-token`, `packages:` e `actions:`.
- **`tests/harness/test_release_workflow.py`:** preserva a paridade do job `release` com `harness/packs/github/templates/workflows/release.yml`, proíbe `secrets.` no template e no job `release`, restringe qualquer referência a `secrets.` em `.github/workflows/release.yml` exclusivamente a `secrets.CATALOG_SYNC_APP_PRIVATE_KEY` dentro de `dispatch-catalog-sync` e verifica deterministicamente os outputs, guardas contra `draft`, pré-releases e forks, validações de formato, degradação limpa e montagem do payload `kuara-catalog-release`.
- **Integridade da baseline:** nenhuma alteração é feita em `harness/baseline.json` ou em código distribuído sob o kit local.

## Consequences

- Cada release estável inédita publicada em `main` de `dominato-labs/kuara` aciona automaticamente a sincronização do catálogo em `dominato-labs/kuara-landing` com payload mínimo e auditável (`tag`, `version`, `commit_sha`).
- Falhas no provisionamento inicial do App (`vars.CATALOG_SYNC_APP_ID` vazio) ou falhas transitórias na API de dispatch não comprometem nem revertem a tag ou a GitHub Release já publicadas no job `release`.
- Pré-releases SemVer, releases em modo `draft`, reexecuções idempotentes e execuções originadas de forks ou branches fora de `main` nunca acionam o dispatch nem acessam a chave privada do GitHub App.
- O mantenedor precisa provisionar manualmente o GitHub App `dominato-catalog-sync` e o Environment `catalog-dispatch` (restrito à branch `main`) para ativar o envio efetivo em produção.
- Consumidores do template opt-in `harness/packs/github/templates/workflows/release.yml` não herdam acoplamento, segredos nem jobs específicos de `dominato-labs/kuara`.

### Alternativas descartadas

- **PAT estático (fine-grained ou clássico):** introduz credencial de longa duração vinculada a conta humana, exige rotação manual e amplia o raio de impacto em caso de vazamento.
- **OIDC com `id-token: write` sem chave privada:** exigiria conceder `id-token: write`, permissão deliberadamente bloqueada pelo contrato de `tests/harness/test_workflows.py`, e não atende de forma direta à emissão de token cross-repo via `actions/create-github-app-token`.
- **Executar o dispatch dentro do próprio job `release`:** misturaria `contents: write` no repositório canônico com a chave privada do GitHub App e com o código checado por `actions/checkout`, violando o princípio de separação de privilégios.
- **Propagar o job `dispatch-catalog-sync` para `harness/packs/github/templates/workflows/release.yml`:** vazaria acoplamento específico de `dominato-labs/kuara-landing` para consumidores genéricos do pack `github` e introduziria superfície de segredo desnecessária em projetos terceiros.
