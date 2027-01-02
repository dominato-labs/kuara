# Plano de Implementação: Disparo Cross-Repo de Sincronização Pós-Release do Catálogo

## Visão Geral

A implementação está fatiada em três tarefas verticais sequenciais na worktree `wt-catalog-sync-dispatch` (`chore/catalog-sync-dispatch`), preservando `v0.19.0` sem bump SemVer (`0` edições em `harness/baseline.json`, `_PRODUCT_SURFACE_PREFIXES` ou `CHANGELOG.md`). Cada fatia de código segue TDD (`Red -> Green` no mesmo turno do `implementer`) e encerra com `verify.py --fast` verde.

## Tarefas

- [x] 1. Outputs do job `release`, job isolado `dispatch-catalog-sync` e testes estáticos de workflow
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 4.2, 4.3_
  - Atualizar primeiro `tests/harness/test_workflows.py` e `tests/harness/test_release_workflow.py` (devem falhar contra o `.github/workflows/release.yml` atual):
    - Em `tests/harness/test_workflows.py`: validar que `contents: write` continua sendo a única permissão `: write` de workflow/job em `release.yml` (restrita a `jobs.release.permissions`), que `dispatch-catalog-sync` declara `permissions: contents: read`, que as únicas linhas com `\bwrite\b` em `release.yml` são `["contents: write", "permission-contents: write"]` (esta última dentro do `with:` de `actions/create-github-app-token`), e que `write-all`, `id-token`, `packages:` e `actions:` permanecem ausentes.
    - Em `tests/harness/test_release_workflow.py`: preservar a paridade do job `release` entre `.github/workflows/release.yml` e `harness/packs/github/templates/workflows/release.yml` (proibindo `secrets.` no template e no job `release`), e adicionar testes dedicados cobrindo `outputs:` do job `release` (`published`, `tag`, `version`, `commit_sha` com `published=false` em draft ou Release já existente), guardas `if:` + `environment: catalog-dispatch` + ausência de `actions/checkout` em `dispatch-catalog-sync`, degradação com `::warning::` + `exit 0` quando `vars.CATALOG_SYNC_APP_ID == ''`, guarda `!contains(needs.release.outputs.version, '-')` em `app_token` e bloqueio de pré-release (`*-*`), validação regex/anti-traversal (`..`) de `TAG`/`COMMIT_SHA`/`TARGET_OWNER`/`TARGET_REPO` com `set -euo pipefail`, payload `kuara-catalog-release` via `jq -n` + `gh api ... dispatches --method POST --input -` e ausência total de acoplamento em `harness/packs/github/templates/workflows/release.yml`.
  - Atualizar `.github/workflows/release.yml` conforme o design, mantendo `harness/packs/github/templates/workflows/release.yml` intocado.
  - _Demo: `uv run pytest tests/harness/test_workflows.py tests/harness/test_release_workflow.py -q && uv run python scripts/harness/verify.py --fast`_

- [x] 2. Registro arquitetural `ADR-0020` e verificação documental
  - _Requisitos: 4.1, 4.4_
  - _Depende de: 1_
  - Escrever primeiro teste determinístico em `tests/harness/test_release_workflow.py` exigindo `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` com cobertura do contrato `kuara-catalog-release`, do modelo de segurança do GitHub App + Environment `catalog-dispatch`, da filtragem de drafts/pré-releases/forks, da fronteira com o template do pack `github` e da evolução de `tests/harness/test_workflows.py` (deve falhar antes de criar o ADR).
  - Criar `docs/adr/0020-cross-repo-catalog-sync-dispatch.md` seguindo o padrão dos ADRs existentes e as regras de higiene OSS (`repo-oss-hygiene`) e referências válidas (`check_structure.py`).
  - _Demo: `uv run pytest tests/harness/test_release_workflow.py -q && uv run python scripts/harness/verify.py --fast`_

- [x] 3. Verificação completa (`verify.py`) e auditorias independentes (`code-reviewer` + `security-auditor`)
  - _Requisitos: 1.4, 3.1, 3.2, 4.2, 4.3, 4.4_
  - _Depende de: 2_
  - Executar `uv run python scripts/harness/verify.py` completo (`ALL GATES PASSED`, incluindo `release-version-bump` e `repo-oss-hygiene`), inspecionar `git diff --stat origin/main` confirmando zero alterações fora de `.github/workflows/release.yml`, `docs/adr/0020-cross-repo-catalog-sync-dispatch.md`, `specs/catalog-sync-dispatch/*` e `tests/harness/test_*workflow*.py`, e obter `VEREDITO: PASS` independente de `code-reviewer` e `security-auditor`.
  - _Demo: `uv run python scripts/harness/verify.py`_

## Notas

- Commits devem usar prefixos que não acionem bump SemVer em `release-version-bump` (`chore(ci): ...`, `docs(adr): ...`, `test(harness): ...`).
- Nenhum arquivo listado em `harness/baseline.json` ou sob `_PRODUCT_SURFACE_PREFIXES` pode ser modificado.
