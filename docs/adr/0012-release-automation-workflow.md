# ADR-0012: Automação de Releases com Workflow `release.yml`, Template Opt-in e Aviso Passivo `release-tag`

- Date: 2026-12-31
- Status: Accepted

## Context

- As tags e GitHub Releases do **Kûara** (`kuara`) pararam em `v0.7.2`, enquanto `pyproject.toml` e `CHANGELOG.md` seguiram evoluindo a cada PR mesclado. A publicação dependia de um passo manual que não era executado.
- O contrato de `tests/harness/test_workflows.py` só permitia o workflow `ci.yml`, estritamente read-only. Criar tags e Releases exige `contents: write`, o que muda esse contrato de controle.
- O runtime, os gates e o empacotamento continuam `stdlib-only` (`[project] dependencies = []`); nenhuma ação externa nova, nenhum segredo e nenhum token pessoal podem ser introduzidos.
- Repositórios consumidores do harness têm o mesmo problema, mas a adoção de um workflow com permissão de escrita precisa ser decisão explícita de cada mantenedor.

## Decision

Publicar tags anotadas e GitHub Releases automaticamente no merge em `main` por um workflow `release.yml` de menor privilégio, idempotente e `stdlib-only`, com template opt-in para consumidores e aviso passivo no `doctor`.

1. **Workflow `.github/workflows/release.yml`:** gatilhos `push` em `main` (filtrado por `pyproject.toml` e `CHANGELOG.md`) e `workflow_dispatch` com input `draft`; `permissions: contents: read` no topo e `contents: write` somente no job `release`; `concurrency` sem cancelamento; `timeout-minutes: 10`; único action externo `actions/checkout` fixado por SHA com `persist-credentials: false`; guarda de branch `if: github.ref == 'refs/heads/main'` no job `release`, de modo que um `workflow_dispatch` em outra branch não cria tag nem Release.
2. **Tag anotada via API com `GITHUB_TOKEN`:** a tag é criada por `POST git/tags` + `POST git/refs` com o token efêmero do job, sem segredos nem PAT. Valores dinâmicos entram via `env:` do step ou variáveis padrão do runner (`GITHUB_REPOSITORY`, `GITHUB_SHA`); nenhuma expressão do GitHub Actions é interpolada em `run:`.
3. **Idempotência pela listagem de Releases:** Release existente (publicada ou rascunho) resulta em no-op; tag existente sem Release publica apenas a Release (`--verify-tag`) somente se o commit da tag (derreferenciando tag anotada) for `GITHUB_SHA`, senão o job falha; somente `HTTP 404` na consulta da tag dispara a criação; qualquer outro erro falha o job.
4. **Extrator `stdlib-only`:** `harness/policies/release/scripts/extract_release_notes.py` lê a versão SemVer de `pyproject.toml`, valida a paridade com `CHANGELOG.md` e extrai as notas da seção correspondente.
5. **Template opt-in:** `harness/packs/github/templates/workflows/release.yml` é copiado manualmente pelo consumidor para `.github/workflows/release.yml`; `RELEASE_DEFAULT_DRAFT` define o modo padrão e o input `draft` só pode forçar rascunho.
6. **Aviso passivo `release-tag` no `doctor`:** `scripts/harness/doctor.py` emite `[WARN]` quando a versão declarada é maior que a maior tag SemVer e a tag correspondente não existe, sem alterar o código de saída.

### Mudanças de controle

- **Contrato de workflows:** passa de "apenas `ci.yml` read-only" para exatamente `ci.yml` + `release.yml`. `ci.yml` continua sem nenhuma permissão de escrita; `release.yml` mantém topo `contents: read` e a única linha de escrita permitida é `contents: write` dentro do job `release` (sem `write-all`, `id-token`, `packages` ou `actions`). Pin por SHA e ausência de expressões em `run:` passam a cobrir também `release.yml`.
- **Teste de vazamento em packs:** `tests/harness/test_profiles.py` trata chaves duplas como placeholder não resolvido. Fica isenta, de forma estreita, apenas a expressão completa do GitHub Actions (cifrão seguido de chaves duplas com identificadores, pontos, hífens, barras verticais, aspas simples e espaços) em arquivos `templates/workflows/*.yml`. Qualquer outro termo de vazamento e qualquer chave dupla remanescente continuam reprovando, com teste dedicado. O gate de produção `check_leaks` não muda.
- **Baseline de integridade:** a alteração de `scripts/harness/doctor.py` exige regravação humana de `harness/baseline.json`, fora da sessão de agente.

## Consequences

- Cada merge em `main` que altera a versão publica tag e Release sem passo manual; reexecuções são seguras graças à idempotência.
- Tags criadas com `GITHUB_TOKEN` não disparam outros workflows `on: push: tags`; Tag Rulesets que exijam assinatura ou bloqueiem o bot fazem a criação da tag falhar e precisam ser ajustados pelo mantenedor.
- O repositório passa a ter um workflow com `contents: write`; qualquer ampliação de permissão, novo action externo ou novo workflow continua reprovado pelo contrato de testes e exige novo ADR.
- Consumidores não recebem o workflow automaticamente; a adoção permanece manual e documentada nas regras do pack `github` e da policy `release`.

### Alternativas descartadas

- **PAT ou GitHub App com segredo:** amplia superfície de credenciais e exige rotação; descartado em favor do token efêmero do job.
- **Actions de terceiros para release:** adicionariam dependência externa à cadeia de suprimentos; `gh` e a API REST já presentes no runner bastam.
- **Tag leve via `git push`:** exigiria credenciais persistidas no checkout e não registraria mensagem anotada.
- **Projeção automática do template pelo `init`:** imporia permissão de escrita sem decisão explícita do consumidor.
- **Ampliar o `check_leaks` de produção para YAML:** desnecessário, pois o gate só varre `.md`/`.toml` em packs; a isenção fica restrita ao teste.
