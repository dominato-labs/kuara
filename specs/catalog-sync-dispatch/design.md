# Design: Disparo Cross-Repo de Sincronização Pós-Release do Catálogo

## Visão Geral

Hoje `.github/workflows/release.yml` executa um único job `release` (`permissions: contents: write`) que extrai as notas da versão atual em `pyproject.toml`/`CHANGELOG.md`, cria a tag anotada `vX.Y.Z` via API REST com `GITHUB_TOKEN` e publica a GitHub Release de forma idempotente (`ADR-0012`). Como eventos criados com `GITHUB_TOKEN` não acionam workflows subsequentes nem alcançam outros repositórios, consumidores externos do catálogo público (`ADR-0010`) não recebem notificação automática quando uma nova release estável é publicada.

Este design atende aos Requisitos `1.1`–`4.4` dividindo `.github/workflows/release.yml` em dois jobs com fronteiras de privilégio disjuntas e destino parametrizado exclusivamente por secrets do Environment `catalog-dispatch` (zero slugs de consumidores ou de apps internos no código público ou nos logs públicos do GitHub Actions):

1. **Job `release`** (`contents: write` apenas no próprio `dominato-labs/kuara`, zero acesso a segredos de Environment): publica a tag/Release e exporta `published`, `tag`, `version` e `commit_sha`.
2. **Job `dispatch-catalog-sync`** (`contents: read` no `kuara`, isolado no Environment `catalog-dispatch` restrito a `main`, zero actions externas `uses:`): lê `CATALOG_SYNC_APP_ID`, `CATALOG_SYNC_TARGET_OWNER` e `CATALOG_SYNC_TARGET_REPO` exclusivamente via `secrets.*` desde o primeiro step (`prepare`), valida presença, filtro de versão estável e formato estrito das entradas **antes** de expor `CATALOG_SYNC_APP_PRIVATE_KEY` e, na etapa seguinte (`ready == 'true'`), assina o JWT RS256 em memória com `openssl`, obtém e mascara o token efêmero de instalação via API REST (omitindo completamente `app-slug` e `token` de `$GITHUB_OUTPUT` para evitar exposição sob `ACTIONS_STEP_DEBUG`), envia o `repository_dispatch` (`kuara-catalog-release`) e revoga o token em `trap cleanup EXIT`.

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
    J2 --> A{"APP_ID, TARGET_OWNER e TARGET_REPO configurados?"}
    A -->|não| W1["::warning:: Configuração incompleta -> ready=false, exit 0"]
    A -->|sim| P{"VERSION contém '-' (pré-release)?"}
    P -->|sim| W2["::warning:: Pré-release ignorada -> ready=false, exit 0"]
    P -->|não| Val["Valida regex e anti-traversal de APP_ID, TAG, COMMIT_SHA, TARGET_OWNER e TARGET_REPO -> ready=true"]
    Val --> Tok["JWT RS256 em memória + POST /access_tokens (zero GITHUB_OUTPUT, ::add-mask::, trap DELETE /installation/token)"]
    Tok --> Post["jq -n payload -> POST /repos/{owner}/{repo}/dispatches"]
```

## Componentes e Contratos

| Componente | Interface pública (entradas, saídas, invariantes e erros) | Requisitos |
| :--- | :--- | :--- |
| `.github/workflows/release.yml` — job `release` | Mantém `if: github.ref == 'refs/heads/main'`, `permissions: contents: write`, `timeout-minutes: 10` e step `id: publish`. Exporta `outputs`: `published` (`"true"` somente após `gh release create` com `DRAFT != "true"`; `"false"` em no-op ou rascunho), `tag` (`v${VERSION}`), `version` (`steps.notes.outputs.version`) e `commit_sha` (`${GITHUB_SHA}`). | `1.1`, `1.2`, `1.3`, `1.4` |
| `.github/workflows/release.yml` — job `dispatch-catalog-sync` | `needs: release`, `if: github.ref == 'refs/heads/main' && github.repository == 'dominato-labs/kuara' && needs.release.outputs.published == 'true'`, `runs-on: ubuntu-24.04`, `timeout-minutes: 5`, `environment: catalog-dispatch`, `permissions: contents: read`. Sem `actions/checkout`, sem `uses:`, sem `vars.*` e sem defaults literais de consumidor. Step `prepare` recebe `CATALOG_SYNC_APP_ID`, `CATALOG_SYNC_TARGET_OWNER` e `CATALOG_SYNC_TARGET_REPO` via `secrets.*`, bloqueia pré-release (`*-*`) e valida regex/anti-traversal antes de emitir `ready=true`; o segundo step roda apenas com `steps.prepare.outputs.ready == 'true'`, lê `CATALOG_SYNC_APP_PRIVATE_KEY`, assina JWT RS256 em memória, mascara `app_jwt`, `app_slug` e `install_token` via `::add-mask::`, omite qualquer escrita em `$GITHUB_OUTPUT`, despacha `kuara-catalog-release` e revoga o token em `trap`. | `2.1`, `2.2`, `2.3`, `2.4`, `2.5`, `2.6` |
| `harness/packs/github/templates/workflows/release.yml` | Permanece inalterado (1 único job `release`, zero `secrets.` ou `vars.`, zero acoplamento a `catalog-dispatch` ou `CATALOG_SYNC_*`). | `3.1`, `3.2` |
| `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` | ADR agnóstico de consumidor formalizando a topologia de 2 jobs, a proteção do ID do App e do destino via secrets de Environment para mascaramento nos logs, a validação pré-token, os procedimentos de recuperação operacional, a fronteira com o template do pack `github` e o ajuste estrito de `tests/harness/test_workflows.py`. | `4.1` |
| `tests/harness/test_workflows.py` e `tests/harness/test_release_workflow.py` | Testes estáticos offline (`stdlib-only` + `pytest`) com valores fictícios genéricos validando permissões por job, pins SHA-40, ausência de `${{` em `run:`, lint `strict_finops=True`, paridade do job `release` com o template, validação pré-token, mascaramento dos identificadores nos logs desde a primeira leitura e ausência de identificadores de consumidor. | `3.2`, `4.2`, `4.3`, `4.4` |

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

Endpoint: `POST /repos/{TARGET_OWNER}/{TARGET_REPO}/dispatches` (`TARGET_OWNER` e `TARGET_REPO` lidos exclusivamente de `secrets.CATALOG_SYNC_TARGET_OWNER` e `secrets.CATALOG_SYNC_TARGET_REPO` no Environment `catalog-dispatch`, sem `vars.*` e sem fallback literal no YAML).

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

Regras de validação no step `prepare` antes de qualquer emissão de token ou chamada HTTP:
- `APP_ID`, `TARGET_OWNER` e `TARGET_REPO`: não vazios (ausência degrada em `ready=false`, `::warning::` estático e `exit 0`, com valores preenchidos já mascarados em `env:` por virem de `secrets.*`)
- `VERSION`: sem `-` para disparo automático estável (`*-*` degrada em `ready=false`, `::warning::` e `exit 0`)
- `APP_ID`: `^[1-9][0-9]*$`
- `TAG`: `^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$` e igualdade estrutural com `v${VERSION}`
- `COMMIT_SHA`: `^[0-9a-f]{40}$`
- `TARGET_OWNER` e `TARGET_REPO`: `^[A-Za-z0-9_.-]+$` e proibição explícita de `.`, `..` ou substring `..` (defesa anti-traversal na URI REST)

## Tratamento de Erros e Recuperação Operacional

- **Release já existente (reexecução completa / idempotência):** o job `release` grava `published=false` em `$GITHUB_OUTPUT` antes de `exit 0`; `dispatch-catalog-sync` é pulado pela guarda `needs.release.outputs.published == 'true'`, evitando dispatches duplicados.
- **Release em rascunho (`workflow_dispatch` com `draft: true`):** o job `release` cria o rascunho normalmente, mas grava `published=false`; `dispatch-catalog-sync` é pulado. Promover posteriormente um rascunho pela interface web do GitHub também não dispara este workflow (`push`/`workflow_dispatch`).
- **Configuração de destino/App ID ainda não provisionada (`CATALOG_SYNC_APP_ID`, `CATALOG_SYNC_TARGET_OWNER` ou `CATALOG_SYNC_TARGET_REPO` vazios) ou pré-release (`*-*`):** o step `prepare` emite `::warning::`, grava `ready=false` e encerra com `exit 0` antes de ler a chave privada ou emitir token, mantendo o workflow verde.
- **Chave privada ausente/inválida (`CATALOG_SYNC_APP_PRIVATE_KEY`) ou falha transitória no envio após publicação (`release` verde com `published=true` e `dispatch-catalog-sync` vermelho com `exit 1`):** como `CATALOG_SYNC_APP_PRIVATE_KEY` só é lida na etapa pós-`prepare` (`ready == 'true'`), sua ausência ou erro falha explicitamente essa etapa sem afetar a tag e a GitHub Release já publicadas. Para reenviar o evento no GitHub Actions após corrigir o secret ou a falha transitória, o operador deve reexecutar **apenas os jobs falhos** (`Re-run failed jobs` ou reexecução individual de `dispatch-catalog-sync`), o que reutiliza os outputs `published=true`, `tag`, `version` e `commit_sha` da execução original do job `release`. Reexecutar o workflow inteiro (`Re-run all jobs`) encontra a GitHub Release já existente, grava `published=false` e pula o despacho.
- **Sincronização fora do despacho automático (envio pulado em `exit 0` por falta de configuração ou rascunho promovido manualmente na interface):** deve ser recuperada acionando o gatilho manual (`workflow_dispatch`) ou aguardando a rotina agendada no próprio repositório consumidor.

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Separar o disparo cross-repo em um segundo job `dispatch-catalog-sync` (`permissions: contents: read`, `environment: catalog-dispatch`) sem `actions/checkout` | 2027-01-01 | Evita misturar `contents: write` no `kuara` com a chave privada do GitHub App no mesmo job/processo e dispensa checkout de código no job que lida com o segredo cross-repo | Executar o dispatch dentro do próprio job `release` — descartado por violar separação de privilégios (`ASI02`/`ASI03`) |
| D2 | Autenticar via GitHub App dedicado emitindo installation token efêmero restrito ao repositório consumidor configurado no Environment com `{permissions: {contents: "write"}}` e revogação em `trap` (evoluído por `D10`) | 2027-01-01 | Elimina PAT estático de usuário, gera token efêmero revogado ao fim do step e limita o escopo ao único repositório receptor e à permissão mínima exigida por `/dispatches` | Fine-grained PAT estático — descartado por expiração/rotação manual e vínculo a conta humana; OIDC `id-token: write` sem chave — descartado por exigir `id-token: write` bloqueado por `test_workflows.py` |
| D3 | Proteger `dispatch-catalog-sync` simultaneamente por `github.repository == 'dominato-labs/kuara'`, `github.ref == 'refs/heads/main'`, `needs.release.outputs.published == 'true'` e `environment: catalog-dispatch` | 2027-01-01 | Impede execução em forks, branches de feature, reexecuções completas idempotentes e releases em rascunho (`draft = true`), isolando o secret do App no Environment protegido | Guardar apenas por `github.ref` sem `github.repository` nem `published == 'true'` — descartado por tentar rodar em forks ou disparar sync em drafts/no-ops |
| D4 | Degradar em no-op limpo (`::warning::` + `ready=false` + `exit 0`) quando a configuração do Environment estiver incompleta ou quando `VERSION` contiver `-` | 2027-01-01 | Permite operar o workflow sem falha antes do provisionamento completo do Environment e impede que pré-releases acionem sincronização estável | Falhar o workflow sem App provisionado ou disparar `kuara-catalog-release` em pré-releases — descartado por acoplamento rígido e risco de publicar versão prévia |
| D5 | Serializar o JSON do dispatch com `jq -n --arg ...` lendo apenas variáveis de ambiente pré-validadas por regex e zero `${{ }}` em `run:` | 2027-01-01 | Previne command injection em shell e JSON injection no payload enviado à API REST (`LLM05`) | Interpolar strings JSON manualmente via `cat <<EOF` ou `${{ }}` inline — descartado por risco de quebra/injeção de sintaxe |
| D6 | Manter `harness/packs/github/templates/workflows/release.yml` inalterado e ajustar `test_workflows.py` / `test_release_workflow.py` de forma cirúrgica | 2027-01-01 | O template opt-in do pack `github` serve a projetos consumidores genéricos e não tocar `harness/packs/` evita bump SemVer desnecessário sobre `v0.19.0` | Copiar o job `dispatch-catalog-sync` para o template do pack — descartado por vazar acoplamento específico aos consumidores e forçar bump MINOR |
| D7 | Evitar emissão de token em pré-releases e bloquear segmentos `.` / `..` em `TARGET_OWNER` e `TARGET_REPO` | 2027-01-01 | Recomendação da revisão arquitetural de Gate 2: evita emitir e revogar installation token sem uso em pré-releases e adiciona defesa contra path traversal na rota `repos/{owner}/{repo}/dispatches` | Emitir token antes de filtrar pré-release ou aceitar `..` em `^[A-Za-z0-9_.-]+$` — descartado por superfície desnecessária |
| D8 | Remover defaults e slugs de consumidor/App de todo o repositório público, parametrizando o destino apenas no Environment `catalog-dispatch`, validando no step `prepare` antes de emitir o token e documentando a recuperação operacional (`Re-run failed jobs` vs. sync no consumidor) | 2027-01-02 | Remediação dos achados `major` (higiene OSS) e `minor` (recuperação de entrega) da revisão do PR #48: evita expor topologia/identificadores do consumidor privado no repositório público, impede emissão de token com entradas malformadas e orienta a operação em falhas parciais | Manter valores fallback literais `|| '...'` no YAML público — descartado por expor identificadores internos do consumidor |
| D9 | Ler `CATALOG_SYNC_APP_ID`, `CATALOG_SYNC_TARGET_OWNER` e `CATALOG_SYNC_TARGET_REPO` exclusivamente via `secrets.*` do Environment `catalog-dispatch` (zero `vars.*`) e validar o mascaramento com valores fictícios | 2027-01-02 | Remediação do achado `major` da revisão do PR #49: o runner imprime o bloco `env:` antes de executar o script `prepare` (inclusive quando o envio é pulado); usar `secrets.*` ativa o `SecretMasker` do runner desde a primeira leitura | Manter `vars.*` ou emitir `::add-mask::` dentro de `run:` para os inputs — descartado porque `ScriptHandler.cs` já imprimiu os valores de `env:` antes da primeira linha do script |
| D10 | Substituir `actions/create-github-app-token` por emissão e revogação direta do token de instalação (`openssl` + `curl` + `jq`) sem gravar `app-slug` nem `token` em `$GITHUB_OUTPUT`, mascarando `app_slug`/`app_jwt`/`install_token` com `::add-mask::` e distinguindo no `ADR-0020` a ausência de `CATALOG_SYNC_APP_PRIVATE_KEY` (`exit 1`) | 2027-01-02 | Remediação dos achados `major` (`app-slug` exposto em `##[debug]Set output` sob `ACTIONS_STEP_DEBUG` por `FileCommandManager.cs`, já que o secret numérico `APP_ID` não cobre o slug textual do App) e `minor` (distinção documental da chave privada) da revisão do PR #50 | Manter `actions/create-github-app-token` ou adicionar um 5º secret manual `APP_SLUG` — descartado porque a action sempre grava `app-slug` em `$GITHUB_OUTPUT` e um secret separado poderia divergir do slug retornado pela API |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM05 / CI Script & JSON Injection | Interpolação de `TAG`, `VERSION`, `COMMIT_SHA`, `TARGET_OWNER` ou `TARGET_REPO` em comandos shell ou JSON | Zero `${{ }}` em `run:`; passagem exclusiva via `env:`; validação regex estrita e anti-traversal (`.`/`..`) no step `prepare` **antes** da emissão do token; construção JSON com `jq -n --arg` e leitura por `gh api --input -` | `test_no_expression_is_interpolated_into_a_run_script` (`test_workflows.py`) e `test_dispatch_catalog_sync_validation_and_payload` (`test_release_workflow.py`) |
| ASI02 / ASI03 Privilégio excessivo e mistura de credenciais | Uso do mesmo job para escrever tags no `kuara` e segurar a chave privada do App cross-repo, ou emissão de token antes de validar entradas | Jobs separados: `release` tem `contents: write` sem acesso ao Environment `catalog-dispatch`; `dispatch-catalog-sync` tem `permissions: contents: read`, não executa `actions/checkout`, valida configuração/entradas no step `prepare` e só emite token com `permission-contents: write` quando `steps.prepare.outputs.ready == 'true'` | `test_workflow_declares_read_only_permissions` (`test_workflows.py`), `check_github_workflows.py --strict-finops` e `test_dispatch_catalog_sync_job_security_invariants` (`test_release_workflow.py`) |
| LLM02 / Exposição de segredos e identificadores em forks, PRs ou logs (incluindo `ACTIONS_STEP_DEBUG`) | Disparo em forks/branches não confiáveis, impressão de `env:` pelo runner ou registro de outputs (`##[debug]Set output app-slug = ...`) pelo `FileCommandManager` sob depuração de steps | Workflow só dispara em `push` para `main` e `workflow_dispatch`; guarda tripla `github.ref == 'refs/heads/main' && github.repository == 'dominato-labs/kuara' && needs.release.outputs.published == 'true'`; chave privada, ID do App e destino lidos exclusivamente como `secrets.*` em `environment: catalog-dispatch` (zero `vars.*`); etapa de token/despacho omite `app-slug` e `token` de `$GITHUB_OUTPUT`, registra `::add-mask::` para `app_jwt`, `app_slug` e `install_token` e revoga o token em `trap` | `test_dispatch_catalog_sync_job_security_invariants`, `test_dispatch_catalog_sync_masks_dummy_identifiers_across_all_steps` (`test_release_workflow.py`) e gate `secrets` |
| LLM03 Cadeia de suprimentos em GitHub Actions | Uso de tag mutável em action externa ou código de terceiros com acesso à chave privada do App | `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1` pinado por SHA-40 no job `release` e zero actions externas (`uses:`) no job `dispatch-catalog-sync` | `test_every_action_is_pinned_to_a_commit_sha` (`test_workflows.py`) e regra `unpinned-action` de `check_github_workflows.py` |
| Integridade cross-repo (sincronização indevida de draft ou pré-release) | `workflow_dispatch` com `draft: true`, reexecução completa ou tag `-rc`/`-beta` disparando sincronização estável | `published=false` quando Release já existe ou `DRAFT == "true"`; filtro explícito de `*-*` no step `prepare` (`ready=false`, `exit 0`) antes do token e de `gh api` | `test_release_job_declares_outputs_and_blocks_draft_or_existing` e `test_dispatch_catalog_sync_validation_and_payload` (`test_release_workflow.py`) |
| LLM02 / Higiene OSS em repositório público | Vazamento de caminhos de host, topologia interna ou identificadores de repositórios consumidores/apps privados em workflow, logs públicos, ADR, spec, testes ou descrição de PR | Destino e App ID parametrizados exclusivamente por `secrets.*` sem `vars.*` nem defaults literais; documentação e testes com identificadores fictícios genéricos; validação pelo sensor de higiene e testes dedicados | Gate `repo-oss-hygiene` (`check_oss_hygiene.py`), `test_dispatch_catalog_sync_masks_dummy_identifiers_across_all_steps` e `test_adr_0020_records_cross_repo_catalog_sync_dispatch` (`test_release_workflow.py`) |

Considerado e não coberto: `LLM01` (nenhum conteúdo textual livre do `CHANGELOG.md` é enviado no `client_payload`, que carrega apenas `tag`, `version` e `commit_sha`), `LLM08` (sem RAG ou índice vetorial) e `MCP03`/`MCP09`/`MCP10` (nenhum servidor MCP é adicionado ou invocado pelo workflow).

A resposta da emissão passa por um arquivo temporário de acesso restrito, removido após a leitura. O `trap` exige transporte bem-sucedido e HTTP `204` para confirmar a revogação. Emite aviso fixo em caso de falha e preserva o código de saída original.

## Estratégia de Testes

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| `1.1`, `1.2`, `1.3`, `1.4` | Unitário estático | `test_release_job_declares_outputs_and_blocks_draft_or_existing` em `tests/harness/test_release_workflow.py` | Verifica mapeamento de `outputs:` (`published`, `tag`, `version`, `commit_sha`), escrita de `published=false` no ramo `existing` e quando `DRAFT == "true"`, e `published=true` apenas após criação não-draft |
| `2.1`, `2.2`, `2.3`, `2.4`, `2.5` | Unitário estático + Simulação de mascaramento e depuração | `test_dispatch_catalog_sync_job_security_invariants`, `test_dispatch_catalog_sync_validation_and_payload` e `test_dispatch_catalog_sync_masks_dummy_identifiers_across_all_steps` em `tests/harness/test_release_workflow.py` | Verifica `needs: release`, guarda `if:`, `environment: catalog-dispatch`, `permissions: contents: read`, ausência de `uses:` e `vars.*`, validação pré-token em `prepare`, emissão/revogação direta pela API REST sem `app-slug` ou `token` em `$GITHUB_OUTPUT` e mascaramento completo nos logs normais e de depuração (`ACTIONS_STEP_DEBUG` / `Set output`) com `app_slug` fictício |
| `2.5` (revogação) | Bash com transporte simulado | `test_dispatch_catalog_sync_revocation_preserves_dispatch_result` | Exercita HTTP `204`, outros status HTTP e erros de transporte, verificando o aviso, a remoção da resposta temporária e a preservação do resultado do despacho |
| `2.6` | Unitário estático | `test_dispatch_catalog_sync_validation_and_payload` em `tests/harness/test_release_workflow.py` | Verifica etapa condicionada a `steps.prepare.outputs.ready == 'true'`, checagem de `APP_PRIVATE_KEY` e `install_token` não vazios e comando `jq -n` + `gh api ... dispatches --method POST --input -` com `kuara-catalog-release` |
| `3.1`, `3.2` | Unitário estático | `test_release_workflow_passes_strict_finops_lint` e `test_pack_template_stays_agnostic_without_catalog_dispatch` em `tests/harness/test_release_workflow.py` | Confirma `0` violações sob `strict_finops=True` nos dois arquivos e ausência de `dispatch-catalog-sync`, `secrets.` e `CATALOG_SYNC_` no template do pack `github` |
| `4.1`, `4.2`, `4.3`, `4.4` | Unitário + Gate completo | `test_workflow_declares_read_only_permissions` (`test_workflows.py`), `test_adr_0020_records_cross_repo_catalog_sync_dispatch` (`test_release_workflow.py`) + `uv run python scripts/harness/verify.py` | Confirma invariante estrito de linhas `write`, ADR com recuperação operacional documentada e sem slugs internos, sem bump SemVer (`release-version-bump`) e higiene pública (`repo-oss-hygiene`) |
