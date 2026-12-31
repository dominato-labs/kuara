# Tarefas: Automação de Tag e GitHub Release no Merge em `main`

## Plano de Execução

- [x] 1. Extrator `stdlib-only` de notas de release
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 5.1_
  - Escrever primeiro `tests/harness/test_release_notes.py` (seção válida com e sem data, cerca de código com `## ` interno, links de referência finais, múltiplas versões `0.10.0` vs `0.10.1`/`0.1.0`, seção ausente e vazia -> `1` sem arquivo de saída, SemVer inválido -> `1`, arquivo ausente / `> 1 MiB` / não UTF-8 -> `2`, `--github-output` com `version=X.Y.Z`, `stderr` sem eco do corpo).
  - Implementar `harness/policies/release/scripts/extract_release_notes.py` conforme o design.
  - **Verificação:** `uv run pytest tests/harness/test_release_notes.py -q && uv run python scripts/harness/verify.py --fast`

- [x] 2. Workflow `release.yml`, template opt-in e documentação
  - _Requisitos: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 3.3, 5.1_
  - _Depende de: 1_
  - Escrever primeiro `tests/harness/test_release_workflow.py` (lint `--strict-finops` com `0` violações no workflow e no template, gatilhos com `paths`, permissões por job, `concurrency` sem cancelamento, pin SHA-40, `persist-credentials: false`, ausência de `${{` em `run:` e de `secrets.`, ordem listagem `repos/$REPO/releases` -> `git/ref` -> tratamento exclusivo de `HTTP 404` -> `git/tags` -> `gh release create --verify-tag`, `--draft`, `--prerelease`, notas sobre limites do `GITHUB_TOKEN` nas docs, variáveis `RELEASE_NOTES_SCRIPT`/`RELEASE_DEFAULT_DRAFT`, docs citando template e modos).
  - Criar `.github/workflows/release.yml` e `harness/packs/github/templates/workflows/release.yml`; documentar em `harness/packs/github/rules/github.md` e `harness/policies/release/rules/release-craft.md`.
  - **Verificação:** `uv run pytest tests/harness/test_release_workflow.py tests/harness/test_pack_github.py -q && uv run python scripts/harness/verify.py --fast`

- [x] 3. Aviso passivo `release-tag` no `doctor.py`
  - _Requisitos: 4.1, 4.2, 4.3, 4.4, 5.1_
  - _Depende de: 1_
  - Escrever primeiro os testes em `tests/harness/test_doctor.py` (`WARN` sem tag com `DOCTOR PASSED` e código `0`, `PASS` com tag, omissão sem `.git`, sem `git`, sem versão válida e com falha do `git`, chamada exata via `FakeRunner`).
  - Implementar o campo `warn` em `Check`, `check_release_tag` e o `[WARN]` em `render` de `scripts/harness/doctor.py`.
  - Editar `scripts/harness/doctor.py` invalida o hash selado em `harness/baseline.json`; até a tarefa 5 o gate `controls` acusa somente esse arquivo e os demais sensores rápidos rodam diretamente.
  - **Verificação:** `uv run pytest tests/harness/test_doctor.py -q && uv run ruff format --check . && uv run ruff check . && uv run pyright scripts/harness/doctor.py tests/harness/test_doctor.py`

- [x] 4. Sincronizar com `origin/main`, bump MINOR e `CHANGELOG.md`
  - _Requisitos: 1.1, 5.2_
  - _Depende de: 2, 3_
  - Após o merge da onda anterior em `origin/main`: `git merge origin/main` (sem rebase forçado), aplicar o próximo MINOR em todos os manifestos sincronizados pelo gate `changelog-version-sync`, regenerar `contracts/catalog.pt-BR.*` com `tools/public_catalog.py` e adicionar a seção da nova versão no `CHANGELOG.md`.
  - **Verificação:** `uv run python scripts/harness/verify.py --fast && uv run python harness/policies/release/scripts/extract_release_notes.py`

- [x] 5. Desacoplar versão do perímetro anti-tamper (`doctor.py`, `fleet.py`, `check_changelog.py`, `ADR-0013`)
  - _Requisitos: 6.1, 6.2, 6.3, 6.4_
  - _Depende de: 3, 4_
  - Escrever testes determinísticos com `tmp_path` em `tests/harness/test_doctor.py` e `tests/harness/test_pack_release_craft.py` (resolução via `pyproject.toml`, fallback `importlib.metadata` -> `"unknown"`, e contrato anti-tamper sem versão fixa em nenhum arquivo de `harness/baseline.json`).
  - Implementar `resolve_kit_version` em `scripts/harness/doctor.py`, atualizar `scripts/harness/fleet.py`, remover exigência de literal em `doctor.py` de `harness/policies/release/scripts/check_changelog.py` preservando demais manifestos, e registrar `docs/adr/0013-decouple-version-from-protected-harness.md`.
  - **Verificação:** `uv run pytest -q tests/harness/test_doctor.py tests/harness/test_fleet.py tests/harness/test_pack_release_craft.py tests/harness/test_readme_sync.py tests/harness/test_version_sync.py && uv run pyright`

- [x] 6. Selar `harness/baseline.json` após autorização do dono
  - _Requisitos: 5.3, 6.4_
  - _Depende de: 5_
  - _Executor: humano_
  - O dono autoriza e executa (ou autoriza explicitamente executar) `check_tamper.py --update` uma única vez para regravar os hashes de `scripts/harness/doctor.py` e `scripts/harness/fleet.py`.
  - **Verificação:** `uv run python scripts/harness/check_tamper.py`

- [x] 7. Gate completo e auditoria independente
  - _Requisitos: 5.1, 5.2, 5.3_
  - _Depende de: 6_
  - Executar o gate completo, reler `git diff --stat origin/main` e obter `VEREDITO: PASS` de `code-reviewer` e `security-auditor` em contexto novo.
  - **Verificação:** `uv run python scripts/harness/verify.py`
