# Design: Automação de Tag e GitHub Release no Merge em `main`

## Visão Geral

Três peças independentes e um aviso passivo:

1. **Extrator** `harness/policies/release/scripts/extract_release_notes.py` (`stdlib-only`, Python `>= 3.11`), testável offline, que valida a versão e devolve as notas exatas.
2. **Workflow** `.github/workflows/release.yml` do próprio Kûara, que só orquestra: checkout, Extrator e chamadas `gh` autenticadas por `GITHUB_TOKEN`.
3. **Template** `harness/packs/github/templates/workflows/release.yml`, idêntico em garantias, parametrizado por `env:` para repositórios consumidores (`.harness/` layout).
4. **Aviso passivo** `release-tag` em `scripts/harness/doctor.py` (nível `WARN`, nunca falha).

```mermaid
flowchart TD
    A["push em main (paths: pyproject.toml, CHANGELOG.md) ou workflow_dispatch"] --> R{"github.ref == refs/heads/main?"}
    R -->|não| S["job pulado"]
    R -->|sim| B["actions/checkout SHA-pinned, persist-credentials: false"]
    B --> C["extract_release_notes.py --output notes --github-output"]
    C -->|"exit != 0"| X["job falha, nenhuma tag/Release"]
    C -->|"version=X.Y.Z"| D{"Release vX.Y.Z existe (listagem, inclui rascunho)?"}
    D -->|sim| N["no-op exit 0"]
    D -->|não| E{"Tag vX.Y.Z existe?"}
    E -->|não| F["gh api git/tags (anotada) + git/refs no github.sha"]
    E -->|sim| G{"commit da tag == github.sha?"}
    G -->|não| Y["exit 1, nenhuma Release"]
    F --> H["gh release create --verify-tag --notes-file [--draft]"]
    G -->|sim| H
```

## Componentes e Contratos

### Extrator (`extract_release_notes.py`)

- CLI: `python extract_release_notes.py [--changelog PATH] [--pyproject PATH] [--version X.Y.Z] [--output PATH] [--github-output PATH]`; padrões `CHANGELOG.md` e `pyproject.toml` relativos ao diretório corrente.
- Funções públicas puras: `read_project_version(text: str) -> str | None`, `extract_section(changelog: str, version: str) -> str | None` e `main(argv) -> int`.
- Leitura limitada: `os.open` com `O_RDONLY | O_NOFOLLOW` (`getattr(os, "O_NOFOLLOW", 0)`, mais `O_NONBLOCK` para não bloquear em FIFO), `os.fstat` + `stat.S_ISREG`, `<= 1 MiB` lendo no máximo limite + 1 bytes, UTF-8 estrito; violação (inclusive link simbólico) devolve `2`.
- Validação SemVer `^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$` (sem `\d`, que aceita dígitos Unicode; sem `strip()`) antes de qualquer uso; inválida devolve `1`.
- Varredura linear com cercas CommonMark: abertura com até 3 espaços e `>= 3` crases ou tils (crases sem crase na info string), guardando caractere e comprimento; fechamento só com o mesmo caractere, comprimento `>=` e sem info string; cerca aberta ao fim da seção pedida levanta `ValueError` (`main` devolve `1`, `release-notes: unterminated code fence`); cabeçalho `## [X.Y.Z]` casa por igualdade exata da versão entre colchetes; para no próximo `## ` fora de cerca; remove linhas em branco nas pontas e definições de link `^\[[^\]]+\]:\s*\S+` finais.
- Saída: grava `--output` só no sucesso via `os.open(O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0o644)`; `--github-output` recebe `version=<versão>` via `O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW`; link simbólico em saída devolve `2`. Mensagens de erro iniciam com `release-notes:` e nunca ecoam conteúdo do arquivo.

### Workflow e Template

- Gatilhos: `push` em `branches: [main]` com `paths: [pyproject.toml, CHANGELOG.md]` (atende `FINOPS-004`) e `workflow_dispatch` com input booleano `draft` (padrão `false`).
- `permissions: contents: read` no topo; job `release` com `if: github.ref == 'refs/heads/main'` (guarda de branch: `workflow_dispatch` em outra branch pula o job) e `contents: write`; `concurrency: { group: release, cancel-in-progress: false }` (literal; a guarda `if:` garante que só runs em `main` publicam); `runs-on: ubuntu-24.04`; `timeout-minutes: 10`.
- Único action externo: `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1` (mesmo pin do `ci.yml`), `persist-credentials: false`.
- Valores dinâmicos (`github.token`, `inputs.draft`, `steps.notes.outputs.version`) entram via `env:` do step; repositório e SHA vêm das variáveis padrão `GITHUB_REPOSITORY` e `GITHUB_SHA`; tudo é lido como `"$VAR"` no shell (`set -euo pipefail`). Nenhum `${{ }}` em `run:`.
- Idempotência: `gh api --paginate "repos/$GITHUB_REPOSITORY/releases" --jq '.[] | select(.tag_name == "<tag>") | .id'` (tag derivada de versão já validada por SemVer) (enxerga publicadas e rascunhos) não vazio -> no-op; senão `gh api repos/$GITHUB_REPOSITORY/git/ref/tags/$TAG --jq '.object.type + " " + .object.sha'` decide: sucesso = tag existe; saída com `HTTP 404` (`[[ "$ref_err" == *"HTTP 404"* ]]`) = tag ausente, cria a tag anotada (`POST git/tags` + `POST git/refs`); qualquer outro erro = falha. Tag existente: se o tipo for `tag`, derreferencia por `gh api repos/$GITHUB_REPOSITORY/git/tags/<sha> --jq .object.sha`; commit diferente de `GITHUB_SHA` falha com `exit 1`. Depois `gh release create "$TAG" --verify-tag --title "$TAG" --notes-file ...` com `--draft` opcional e `--prerelease` quando `VERSION` contiver `-`.
- Template: mesmas linhas, mais `env:` de job `RELEASE_NOTES_SCRIPT` (padrão `.harness/policies/release/scripts/extract_release_notes.py`) e `RELEASE_DEFAULT_DRAFT` (`"false"`); o modo efetivo é rascunho QUANDO `inputs.draft == "true"` OU `RELEASE_DEFAULT_DRAFT == "true"` (o input só força rascunho).

### Aviso `release-tag` e resolução dinâmica de versão no `doctor.py`

- `resolve_kit_version(root: Path = REPO_ROOT, *, metadata_version: Callable[[str], str] | None = None) -> str` (`stdlib-only`): lê `[project].version` de `root / "pyproject.toml"` (se regular, não simbólico, `name` ausente ou `"kuara"`, SemVer válido sem espaços laterais); senão consulta `(metadata_version or importlib.metadata.version)("kuara")` capturando `PackageNotFoundError`, `OSError` e `ValueError`; senão retorna `"unknown"`.
- `KIT_VERSION: str = resolve_kit_version(REPO_ROOT)` substitui a literal fixa; `check_version(root=REPO_ROOT, *, metadata_version=None)` chama `resolve_kit_version`; `run_checks` invoca `check_version(effective_harness)`.
- `Check` ganha campo `warn: bool = False`; `render` imprime `[WARN]` quando `ok and warn`. Código de saída e linha final continuam dependendo só de `ok`.
- `check_release_tag(root, runner, which) -> Check | None`: retorna `None` sem `.git`, sem `git` no `PATH`, sem versão SemVer em `pyproject.toml` ou com `git tag` falhando; executa `("git", "-C", str(root), "tag", "--list", "v*")` via `runner` com `PROBE_TIMEOUT`.
- Tag `v<versão>` presente -> `PASS`; ausente e versão maior que a maior tag SemVer (ou sem tags) -> `WARN` com dica "merge to main runs .github/workflows/release.yml"; ausente e versão menor -> `PASS` informativo.
- Chamado em `run_checks` logo após `check_version(effective_harness)`.

### Compatibilidade em `fleet.py` e `check_changelog.py`

- `scripts/harness/fleet.py`: `_read_pyproject_version(repo_dir)` lê `[project].version` de arquivo regular não simbólico como fallback de `_read_installed_version(repo_dir, "source")` quando `doctor.py` não traz literal; em `_inspect_repo`, consumidor `vendored` com `_read_installed_version == None` segue a regra de `thin-repo` (`needs_upgrade = has_mutations`, `installed_ver = None if needs_upgrade else doctor.KIT_VERSION`), preservando a comparação literal para *vendored* legado.
- `harness/policies/release/scripts/check_changelog.py`: remove `_KIT_VERSION_RE` e toda referência a `scripts/harness/doctor.py` em `_collect_manifest_versions`, `_extract_version_from_blob`, `_read_base_version` e `_read_current_version`, mantendo todos os demais manifestos. `harness.toml` remove `` `doctor.py` `` da dica de `changelog-version-sync`.

## Decisões

| ID | Data | Decisão | Motivo | Alternativa descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2026-12-31 | Tag anotada via API (`gh api git/tags` + `git/refs`), não `git push` | Mantém `persist-credentials: false` e não grava token no `.git/config` do runner | `git tag -a` + `git push` com credencial persistida |
| D2 | 2026-12-31 | Sem actions de terceiros para Release; usar `gh` pré-instalado | Reduz cadeia de suprimentos a 1 action SHA-pinned já auditada | `softprops/action-gh-release` |
| D3 | 2026-12-31 | Idempotência pela existência da Release, com recuperação "tag sem Release" | Uma falha entre criar tag e publicar Release não deixa a versão sem Release para sempre; continua sem duplicação | No-op apenas pela tag (perderia a Release em falha parcial) |
| D4 | 2026-12-31 | Extrator em `harness/policies/release/scripts/` | Notas derivam do `CHANGELOG.md`, domínio da policy `release`; projetado em consumidores sob `.harness/policies/` | Embutir Python inline no YAML |
| D5 | 2026-12-31 | Filtro `paths` no `push` | Atende `FINOPS-004` e evita runs a cada merge sem bump | Rodar em todo push em `main` |
| D6 | 2026-12-31 | Aviso usa a versão do working tree e tags locais | Diagnóstico offline e barato; em branch com bump o aviso é esperado e inofensivo | Consultar a API do GitHub (rede no doctor) |
| D7 | 2026-12-31 | Template adotado por cópia manual | Escopo mínimo e opt-in explícito | Scaffolder novo no `cli.py init` |
| D8 | 2026-12-31 | Existência da Release pela listagem `repos/<repo>/releases` (revisão externa) | `gh release view` não enxerga rascunhos e geraria rascunhos duplicados | `gh release view <tag>` |
| D10 | 2026-12-31 | Contrato de workflows passa a `ci.yml` + `release.yml` e o teste de vazamento isenta só expressões `${{ }}` em `templates/workflows/*.yml` (ADR-0012) | Workflow de release exige `contents: write` no job e expressões do GitHub Actions; o gate de produção `check_leaks` não muda | Template fora do pack ou sem `GITHUB_TOKEN` |
| D9 | 2026-12-31 | Só `HTTP 404` significa tag ausente; `--prerelease` para versões com `-` (revisão externa) | Erro `403`/`5xx` não pode cair no ramo de criação; prerelease não vira Latest | Tratar todo erro como ausência |
| D11 | 2026-12-31 | Guarda de branch `if: github.ref == 'refs/heads/main'` no job `release` (forma sem `${{ }}`) | `workflow_dispatch` pode rodar em qualquer branch; sem a guarda, um dispatch fora de `main` criaria tag/Release em commit não mesclado | Confiar só no filtro `branches` do `push` |
| D12 | 2026-12-31 | Tag existente sem Release só publica se o commit da tag (derreferenciando tag anotada) for `GITHUB_SHA`; senão `exit 1` | Evita publicar notas da versão atual sobre tag criada à mão em outro commit; reaproveita a consulta de existência | Publicar sobre qualquer tag existente |
| D13 | 2026-12-31 | No template, rascunho QUANDO `DRAFT == "true"` OU `RELEASE_DEFAULT_DRAFT == "true"` | Com padrão rascunho, um dispatch sem marcar a caixa (`draft = false`) não pode publicar direto | `${DRAFT:-$RELEASE_DEFAULT_DRAFT}` (input `false` sobrescrevia o padrão) |
| D14 | 2026-12-31 | Cercas CommonMark (caractere + comprimento, sem info string no fechamento, cerca aberta = erro `1`) e IO com `O_NOFOLLOW` | Info string ou cerca menor não pode fechar bloco e truncar/estender notas; `os.open` com `O_NOFOLLOW` elimina a corrida `is_symlink()` -> `open` | Alternância simples por prefixo ` ``` `/`~~~` e checagem `is_symlink()` prévia |
| D15 | 2026-12-31 | Desacoplar versão de `scripts/harness/doctor.py` e de todo arquivo em `harness/baseline.json` (`ADR-0013`) | Bumps de versão deixam de alterar hashes de controle e de exigir selagem humana rotineira; `fleet.py` mantém suporte a *vendored* legado e `check_changelog.py` mantém todos os demais manifestos | Remover `doctor.py` da baseline (enfraquece controle) ou criar arquivo de versão separado no runtime |

## Tratamento de Erros

- Extrator: `1` para regra de negócio (seção ausente/vazia, SemVer inválido, cerca de código não fechada), `2` para IO/uso (inclusive link simbólico); sem saída parcial.
- Workflow: `set -euo pipefail`; qualquer falha de API após o Extrator falha o job (fail-closed). Uma falha após criar a tag é recuperada no próximo run pela regra D3.
- Doctor: toda falha do probe `git` vira omissão do check, nunca `FAIL`.

## Segurança

| Ameaça | Controle | Verificação |
| :--- | :--- | :--- |
| **Script injection em `run:` (LLM05 / CI)** via versão, input ou nome de ref | Todos os valores dinâmicos via `env:`; versão validada por regex SemVer no Extrator antes de virar output; nenhum `${{ }}` em `run:` | Teste que varre `run:` do workflow e do template sem `${{`; teste de rejeição de versão inválida (`1.4`) |
| **Privilégio excessivo (ASI02/ASI03)** | `contents: read` no topo, `contents: write` só no job `release`; sem `id-token`, `packages` ou `write-all` | `check_github_workflows.py --strict-finops` com `0` violações; teste de permissões por job |
| **Credencial de longa duração / PAT** | Somente `GITHUB_TOKEN` efêmero via `GH_TOKEN: ${{ github.token }}`; `persist-credentials: false` | Teste que proíbe `secrets.` além de `github.token` e exige `persist-credentials: false` |
| **Cadeia de suprimentos de actions (LLM03)** | 1 action externa, pin SHA-40 com comentário de tag | Regra `unpinned-action` do lint |
| **Duplicação ou movimentação de tag/Release (integridade)** | Checagem de Release pela listagem (inclui rascunhos) e de tag antes de criar; só `HTTP 404` = ausente; nunca `-f`/force em refs; `--verify-tag` | Teste de conteúdo do script (ordem `releases` -> `git/ref` -> `HTTP 404` -> `git/tags` -> `release create`) |
| **Cancelamento de release em andamento** | `concurrency` com `cancel-in-progress: false` | Teste de conteúdo + lint |
| **Release a partir de branch não mesclada ou tag em commit divergente (integridade)** | Guarda `if: github.ref == 'refs/heads/main'` no job (D11); tag existente só é usada se apontar para `GITHUB_SHA` (D12) | Testes estáticos da guarda e da ordem `git/ref/tags` -> `HTTP 404` -> derreferência -> comparação -> `exit 1` |
| **Arquivo hostil no Extrator (DoS / encoding)** | Limite `1 MiB`, arquivo regular, UTF-8 estrito, varredura linear sem regex catastrófica | Testes de arquivo grande, binário e ausente (`exit 2`) |
| **Notas com conteúdo injetado (LLM01)** | Notas são publicadas como texto via `--notes-file`, nunca executadas nem interpoladas em shell; mensagens de erro não ecoam conteúdo | Revisão + teste de que `stderr` não contém o corpo da seção |
| **Aviso do doctor executando comandos arbitrários** | Lista fixa de argumentos, sem shell, timeout `PROBE_TIMEOUT`, `runner` injetável | Teste com `FakeRunner` verificando a chamada exata |
| **Ameaças consideradas e não aplicáveis** | LLM08 (RAG), MCP03/MCP09/MCP10 (sem servidor MCP), PII (notas vêm do `CHANGELOG.md` público já revisado no PR) | Revisão de arquitetura |

## Estratégia de Testes

| Critério | Teste planejado (`tests/harness/`) |
| :--- | :--- |
| 1.1, 1.2 | `test_release_notes.py`: seção válida, data opcional, cerca de código, links finais, múltiplas versões (`0.10.0` vs `0.10.1`/`0.1.0`) |
| 1.3 | `test_release_notes.py`: seção ausente e vazia -> `1`, sem arquivo de saída |
| 1.4 | `test_release_notes.py`: SemVer inválido -> `1`; arquivo ausente, `> 1 MiB`, não UTF-8 -> `2` |
| 1.5 | `test_release_notes.py`: `--github-output` recebe `version=X.Y.Z` |
| 2.1–2.6, 3.1, 3.3 | `test_release_workflow.py`: lint `--strict-finops` com `0` violações no workflow e no template; gatilhos, permissões, concurrency, pins, ausência de `${{` em `run:`, ordem de idempotência, `--verify-tag`, `--draft`, variáveis do template |
| 3.2 | `test_release_workflow.py`: docs citam o caminho do template e os modos |
| 4.1–4.4 | `test_doctor.py`: `WARN` sem tag, `PASS` com tag, omissão sem `.git`/`git`/versão/falha de `git`, render `[WARN]` com `DOCTOR PASSED` e código `0` |
| 5.3 | `uv run python scripts/harness/verify.py` |
