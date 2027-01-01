# Design: Disparo Cross-Repo de Sincronização Pós-Release do Catálogo

## Visão Geral

Hoje `.github/workflows/release.yml` executa um único job `release` (`permissions: contents: write`) que extrai as notas da versão atual em `pyproject.toml`/`CHANGELOG.md`, cria a tag anotada `vX.Y.Z` via API REST com `GITHUB_TOKEN` e publica a GitHub Release de forma idempotente (`ADR-0012`). Como eventos criados com `GITHUB_TOKEN` não acionam workflows subsequentes nem alcançam outros repositórios, o repositório consumidor `dominato-labs/kuara-landing` não recebe notificação automática quando uma nova release estável do catálogo público (`ADR-0010`) é publicada.

Este design atende aos Requisitos `1.1`–`4.4` dividindo `.github/workflows/release.yml` em dois jobs com fronteiras de privilégio disjuntas:

1. **Job `release`** (`contents: write` apenas no próprio `dominato-labs/kuara`, zero acesso a segredos de Environment): publica a tag/Release e exporta `published`, `tag`, `version` e `commit_sha`.
2. **Job `dispatch-catalog-sync`** (`contents: read` no `kuara`, isolado no Environment `catalog-dispatch` restrito a `main`): consome os outputs do job `release`, gera um installation access token efêmero e restrito ao repositório alvo via `actions/create-github-app-token` (pinado por SHA-40) e emite `repository_dispatch` (`kuara-catalog-release`) apenas para releases estáveis efetivamente publicadas.

## Arquitetura

```mermaid
flowchart TD
    T["push em main (pyproject.toml, CHANGELOG.md) ou workflow_dispatch"] --> J1["Job release (contents: write, sem Environment)"]
    J1 --> E{"Release já existia?"}
    E -->|sim| O1["published=false, exit 0 (no-op)"]
    E -->|não| C["Cria tag anotada (se ausente) + gh release create"]
    C --> D{"DRAFT == true?"}
    D -->|sim| O2["published=false (rascunho não dispara sync)"]
    D -->|não| O3["published=true, tag, version, commit_sha"]
    O1 --> G{"main && dominato-labs/kuara && published == 'true'?"}
    O2 --> G
    O3 --> G
    G -->|não| S1["Job dispatch-catalog-sync pulado"]
    G -->|sim| J2["Job dispatch-catalog-sync (contents: read, env: catalog-dispatch)"]
    J2 --> A{"vars.CATALOG_SYNC_APP_ID configurado?"}
    A -->|não| W1["::warning:: App não provisionado -> exit 0"]
    A -->|sim| P{"VERSION contém '-' (pré-release)?"}
    P -->|sim| W2["::warning:: Pré-release ignorada (sem emitir token) -> exit 0"]
    P -->|não| Tok["actions/create-github-app-token@SHA40 (kuara-landing, contents: write)"]
    Tok --> Val["Valida regex e anti-traversal de TAG, COMMIT_SHA, TARGET_OWNER e TARGET_REPO"]
    Val --> Post["jq -n payload -> POST /repos/{owner}/{repo}/dispatches"]
```

## Componentes e Contratos

| Componente | Interface pública (entradas, saídas, invariantes e erros) | Requisitos |
| :--- | :--- | :--- |
| `.github/workflows/release.yml` — job `release` | Mantém `if: github.ref == 'refs/heads/main'`, `permissions: contents: write`, `timeout-minutes: 10` e step `id: publish`. Exporta `outputs`: `published` (`"true"` somente após `gh release create` com `DRAFT != "true"`; `"false"` em no-op ou rascunho), `tag` (`v${VERSION}`), `version` (`steps.notes.outputs.version`) e `commit_sha` (`${GITHUB_SHA}`). | `1.1`, `1.2`, `1.3`, `1.4` |
| `.github/workflows/release.yml` — job `dispatch-catalog-sync` | `needs: release`, `if: github.ref == 'refs/heads/main' && github.repository == 'dominato-labs/kuara' && needs.release.outputs.published == 'true'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 5`, `environment: catalog-dispatch`, `permissions: contents: read`. Sem `actions/checkout` (opera apenas sobre outputs em memória). Emite no-op (`exit 0` + `::warning::`) se `vars.CATALOG_SYNC_APP_ID == ''` ou se `VERSION` for pré-release (`*-*`); valida entradas por regex estrita e posta `kuara-catalog-release` via `jq -n` + `gh api`. | `2.1`, `2.2`, `2.3`, `2.4`, `2.5`, `2.6` |
| `harness/packs/github/templates/workflows/release.yml` | Permanece inalterado (1 único job `release`, zero `secrets.`, zero acoplamento a `kuara-landing` ou `catalog-dispatch`). | `3.1`, `3.2` |
| `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` | ADR formalizando a topologia de 2 jobs, o modelo de segurança do GitHub App `dominato-catalog-sync`, a fronteira com o template do pack `github` e o ajuste estrito de `tests/harness/test_workflows.py`. | `4.1` |
| `tests/harness/test_workflows.py` e `tests/harness/test_release_workflow.py` | Testes estáticos offline (`stdlib-only` + `pytest`) validando permissões por job, pins SHA-40, ausência de `${{` em `run:`, lint `strict_finops=True`, paridade do job `release` com o template e invariantes do job `dispatch-catalog-sync`. | `3.2`, `4.2`, `4.3`, `4.4` |

## Modelo de Dados

### Outputs do job `release`

```yaml
outputs:
  published: ${{ steps.publish.outputs.published }}   # "true" | "false"
  tag: ${{ steps.publish.outputs.tag }}               # ex.: "v0.19.0"
  version: ${{ steps.notes.outputs.version }}         # ex.: "0.19.0"
  commit_sha: ${{ steps.publish.outputs.commit_sha }} # SHA-40 lowercase
```

### Contrato do evento `repository_dispatch`

Endpoint: `POST /repos/{TARGET_OWNER}/{TARGET_REPO}/dispatches` (defaults: `TARGET_OWNER = "dominato-labs"`, `TARGET_REPO = "kuara-landing"`).

```json
{
  "event_type": "kuara-catalog-release",
  "client_payload": {
    "tag": "v0.19.0",
    "version": "0.19.0",
    "commit_sha": "457b5d5000000000000000000000000000000000"
  }
}
```

Regras de validação no consumidor/emissor antes da chamada HTTP:
- `TAG`: `^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$` e igualdade estrutural com `v${VERSION}`
- `VERSION`: sem `-` para disparo automático da landing estável (`*-*` encerra em no-op `exit 0` com `::warning::`)
- `COMMIT_SHA`: `^[0-9a-f]{40}$`
- `TARGET_OWNER` e `TARGET_REPO`: `^[A-Za-z0-9_.-]+$` e proibição explícita de `.`, `..` ou substring `..` (defesa anti-traversal na URI REST)

## Tratamento de Erros

- **Release já existente (reexecução / idempotência):** o job `release` grava `published=false` em `$GITHUB_OUTPUT` antes de `exit 0`; `dispatch-catalog-sync` é pulado pela guarda `needs.release.outputs.published == 'true'`, evitando dispatches duplicados.
- **Release em rascunho (`workflow_dispatch` com `draft: true`):** o job `release` cria o rascunho normalmente, mas grava `published=false`; `dispatch-catalog-sync` é pulado para nunca sincronizar rascunho na landing pública.
- **GitHub App ainda não provisionado (`vars.CATALOG_SYNC_APP_ID == ''`):** `dispatch-catalog-sync` emite `::warning::` explícito e encerra com `exit 0`, garantindo degradação graciosa antes da configuração inicial do Environment `catalog-dispatch` sem marcar o workflow de release como falho.
- **Pré-release SemVer (`VERSION` contendo `-`):** o step de dispatch detecta `*-*`, emite `::warning::` explícito e encerra com `exit 0` sem acionar a landing estável.
- **Formato inválido de `TAG`, `COMMIT_SHA`, `TARGET_OWNER` ou `TARGET_REPO`, ou falha HTTP na API `dispatches` / emissão de token:** `set -euo pipefail` encerra o step com código `!= 0` (fail-closed) e mensagem em `stderr` sem ecoar `GH_TOKEN` nem a chave privada; como `release` já concluiu em job separado, a tag e a GitHub Release publicadas permanecem íntegras.

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Separar o disparo cross-repo em um segundo job `dispatch-catalog-sync` (`permissions: contents: read`, `environment: catalog-dispatch`) sem `actions/checkout` | 2027-01-01 | Evita misturar `contents: write` no `kuara` com a chave privada do GitHub App no mesmo job/processo e dispensa checkout de código no job que lida com o segredo cross-repo (contrato aprovado pelo mantenedor) | Executar o dispatch dentro do próprio job `release` — descartado por violar separação de privilégios (`ASI02`/`ASI03`) |
| D2 | Autenticar via GitHub App dedicado (`dominato-catalog-sync`) com `actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e` (`v3.5.0`) restrito a `kuara-landing` e `permission-contents: write` | 2027-01-01 | Elimina PAT estático de usuário, gera token efêmero revogado ao fim do job e limita o escopo ao único repositório receptor e à permissão mínima exigida por `/dispatches` | Fine-grained PAT estático — descartado por expiração/rotação manual e vínculo a conta humana; OIDC `id-token: write` sem chave — descartado por exigir `id-token: write` bloqueado por `test_workflows.py` e ser restrito a apps privados internos |
| D3 | Proteger ` dispatch-catalog-sync` simultaneamente por `github.repository == 'dominato-labs/kuara'`, `github.ref == 'refs/heads/main'`, `needs.release.outputs.published == 'true'` e `environment: catalog-dispatch` | 2027-01-01 | Impede execução em forks, branches de feature, reexecuções idempotentes e releases em rascunho (`draft = true`), isolando o secret do App no Environment protegido | Guardar apenas por `github.ref` sem `github.repository` nem `published == 'true'` — descartado por tentar rodar em forks (falhando sem secret) ou disparar sync em drafts/no-ops |
| D4 | Degradar em no-op limpo (`::warning::` + `exit 0`) quando `vars.CATALOG_SYNC_APP_ID == ''` ou quando `VERSION` contiver `-` | 2027-01-01 | Permite mesclar o workflow antes do provisionamento do App no GitHub sem quebrar releases e garante que pré-releases não atualizem a vitrine estável da landing | Falhar o workflow sem App provisionado ou disparar `kuara-catalog-release` em pré-releases — descartado por acoplamento operacional rígido e risco de publicar versão instável na landing |
| D5 | Serializar o JSON do dispatch com `jq -n --arg ...` lendo apenas variáveis de ambiente pré-validadas por regex e zero `${{ }}` em `run:` | 2027-01-01 | Previne command injection em shell e JSON injection no payload enviado à API REST (`LLM05`) | Interpolar strings JSON manualmente via `cat <<EOF` ou `${{ }}` inline — descartado por risco de quebra/injeção de sintaxe |
| D6 | Manter `harness/packs/github/templates/workflows/release.yml` inalterado e ajustar `test_workflows.py` / `test_release_workflow.py` de forma cirúrgica | 2027-01-01 | O template opt-in do pack `github` serve a projetos consumidores genéricos (que não despacham para `kuara-landing`) e não tocar `harness/packs/` evita bump SemVer desnecessário sobre `v0.19.0` | Copiar o job `dispatch-catalog-sync` para o template do pack — descartado por vazar acoplamento do repositório canônico aos consumidores e forçar bump MINOR |
| D7 | Condicionar também o step `app_token` a `!contains(needs.release.outputs.version, '-')` e bloquear segmentos `.` / `..` em `TARGET_OWNER` e `TARGET_REPO` | 2027-01-01 | Recomendação da revisão arquitetural de Gate 2: evita emitir e revogar um installation token sem uso em pré-releases e adiciona defesa em profundidade contra path traversal na rota `repos/{owner}/{repo}/dispatches` | Emitir o token antes de checar pré-release ou aceitar `..` em `^[A-Za-z0-9_.-]+$` — descartado por superfície desnecessária |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM05 / CI Script & JSON Injection | Interpolação de `TAG`, `VERSION`, `COMMIT_SHA`, `TARGET_OWNER` ou `TARGET_REPO` em comandos shell ou JSON | Zero `${{ }}` em `run:`; passagem exclusiva via `env:`; regex estrita (`^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$`, `^[0-9a-f]{40}$`, `^[A-Za-z0-9_.-]+$`); construção JSON com `jq -n --arg` e leitura por `gh api --input -` | `test_no_expression_is_interpolated_into_a_run_script` (`test_workflows.py`) e `test_dispatch_catalog_sync_validation_and_payload` (`test_release_workflow.py`) |
| ASI02 / ASI03 Privilégio excessivo e mistura de credenciais | Uso do mesmo job para escrever tags no `kuara` e segurar a chave privada do App cross-repo, ou concessão ampla de permissões ao token do App | Jobs separados: `release` tem `contents: write` sem acesso ao Environment `catalog-dispatch`; `dispatch-catalog-sync` tem `permissions: contents: read`, não executa `actions/checkout` e solicita apenas `permission-contents: write` restrito a `owner`/`repositories` da landing | `test_workflow_declares_read_only_permissions` (`test_workflows.py`), `check_github_workflows.py --strict-finops` e `test_dispatch_catalog_sync_job_security_invariants` (`test_release_workflow.py`) |
| LLM02 / Exposição de segredos em forks, PRs ou logs | Disparo em forks/branches não confiáveis ou vazamento de chave privada/token em saída de erro | Workflow só dispara em `push` para `main` e `workflow_dispatch`; guarda tripla `github.ref == 'refs/heads/main' && github.repository == 'dominato-labs/kuara' && needs.release.outputs.published == 'true'`; segredo isolado em `environment: catalog-dispatch`; `create-github-app-token` mascara e revoga o token ao fim do job | `test_dispatch_catalog_sync_job_security_invariants` (`test_release_workflow.py`) e gate `secrets` |
| LLM03 Cadeia de suprimentos em GitHub Actions | Uso de tag mutável (`@v3`) em action de autenticação | Pinagem por commit SHA-40 imutável `actions/create-github-app-token@acaece7d8da19e4b5d04e168913c70a76932682e # v3.5.0` | `test_every_action_is_pinned_to_a_commit_sha` (`test_workflows.py`) e regra `unpinned-action` de `check_github_workflows.py` |
| Integridade cross-repo (sincronização indevida de draft ou pré-release) | `workflow_dispatch` com `draft: true`, reexecução idempotente ou tag `-rc`/`-beta` disparando atualização da landing estável | `published=false` quando Release já existe ou `DRAFT == "true"`; filtro explícito de `*-*` no step de dispatch encerrando em `exit 0` antes de `gh api` | `test_release_job_outputs_block_draft_and_noop` e `test_dispatch_catalog_sync_skips_prerelease_and_unconfigured_app` (`test_release_workflow.py`) |
| LLM02 / Higiene OSS em repositório público | Vazamento de caminhos de host, topologia interna ou identificadores privados em spec, ADR, workflow ou testes | Redação agnóstica de ambiente local em todos os artefatos versionados e validação pelo sensor determinístico de higiene | Gate `repo-oss-hygiene` (`check_oss_hygiene.py`) em `verify.py` |

Considerado e não coberto: `LLM01` (nenhum conteúdo textual livre do `CHANGELOG.md` é enviado no `client_payload`, que carrega apenas `tag`, `version` e `commit_sha`), `LLM08` (sem RAG ou índice vetorial) e `MCP03`/`MCP09`/`MCP10` (nenhum servidor MCP é adicionado ou invocado pelo workflow).

## Estratégia de Testes

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| `1.1`, `1.2`, `1.3`, `1.4` | Unitário estático | `test_release_job_declares_outputs_and_blocks_draft_or_existing` em `tests/harness/test_release_workflow.py` | Verifica mapeamento de `outputs:` (`published`, `tag`, `version`, `commit_sha`), escrita de `published=false` no ramo `existing` e quando `DRAFT == "true"`, e `published=true` apenas após criação não-draft |
| `2.1`, `2.2`, `2.3` | Unitário estático | `test_dispatch_catalog_sync_job_security_invariants` em `tests/harness/test_release_workflow.py` | Verifica `needs: release`, expressão `if:` completa, `runs-on: ubuntu-24.04`, `timeout-minutes: 5`, `environment: catalog-dispatch`, `permissions: contents: read`, ausência de `actions/checkout`, no-op `vars.CATALOG_SYNC_APP_ID == ''` com `::warning::` e inputs exatos de `create-github-app-token` SHA-40 |
| `2.4`, `2.5`, `2.6` | Unitário estático | `test_dispatch_catalog_sync_validation_and_payload` em `tests/harness/test_release_workflow.py` | Verifica passagem exclusiva via `env:`, `set -euo pipefail`, regex de `TAG`/`COMMIT_SHA`/`TARGET_OWNER`/`TARGET_REPO`, guarda de pré-release (`*-*`) antes de `gh api`, e comando `jq -n` + `gh api ... dispatches --method POST --input -` com `kuara-catalog-release` |
| `3.1`, `3.2` | Unitário estático | `test_release_workflow_passes_strict_finops_lint` e `test_pack_template_stays_agnostic_without_catalog_dispatch` em `tests/harness/test_release_workflow.py` | Confirma `0` violações sob `strict_finops=True` nos dois arquivos e ausência de `dispatch-catalog-sync`, `secrets.` e `kuara-landing` no template do pack `github` |
| `4.1`, `4.2`, `4.3`, `4.4` | Unitário + Gate completo | `test_workflow_declares_read_only_permissions` em `tests/harness/test_workflows.py` + `uv run python scripts/harness/verify.py` | Confirma invariante estrito de linhas `write`, ADR presente com referências válidas (`structure`), sem bump SemVer (`release-version-bump`) e higiene pública (`repo-oss-hygiene`) |
