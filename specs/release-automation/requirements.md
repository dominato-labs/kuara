# Requisitos: Automação de Tag e GitHub Release no Merge em `main`

## Introdução

Os gates de PR `changelog-version-sync` e `release-version-bump` (`harness/policies/release/scripts/check_changelog.py`) mantêm `CHANGELOG.md` e manifestos sincronizados a cada entrega, mas `.github/workflows/` contém apenas `ci.yml` (`contents: read`), sem etapa pós-merge para criar a tag `vX.Y.Z` e publicar a GitHub Release. As releases no GitHub ficaram paradas em `v0.7.2`. Esta spec (issue `#35`) adiciona um extrator `stdlib-only` de notas de release, o workflow `.github/workflows/release.yml`, um template opt-in no pack `github`, um aviso passivo `WARN` no `doctor.py` e testes determinísticos offline. A governança humana é preservada: todo bump de versão toca `critical_paths` e exige merge manual no GitHub.

## Glossário

- **Extrator**: script `harness/policies/release/scripts/extract_release_notes.py` (Python `>= 3.11`, somente biblioteca padrão) que devolve a seção `## [X.Y.Z]` do `CHANGELOG.md`.
- **Versão atual**: valor de `[project].version` em `pyproject.toml` na raiz do repositório.
- **Tag de release**: tag Git anotada `v<versão atual>` (por exemplo `v0.13.0`).
- **Template de release**: arquivo `harness/packs/github/templates/workflows/release.yml`, copiado manualmente (opt-in) por repositórios consumidores para `.github/workflows/release.yml`.

## Requisitos

### Requisito 1: Extrator determinístico de notas de release

**História:** Como mantenedor do Kûara, quero extrair exatamente a seção da versão atual do `CHANGELOG.md`, para publicar a GitHub Release com as notas fiéis daquela versão sem edição manual.

#### Critérios de Aceite

1. QUANDO o Extrator for executado sem `--version`, o sistema DEVE ler a Versão atual de `pyproject.toml` via `tomllib`, localizar o cabeçalho `## [<versão>]` (com ou sem sufixo ` - YYYY-MM-DD`) fora de blocos de código cercados (cercas CommonMark: até 3 espaços de indentação e `>= 3` crases ou tils; fecha só com o mesmo caractere, comprimento `>=` ao da abertura e sem info string) e gravar em `--output` (ou imprimir em `stdout` sem `--output`) somente as linhas entre esse cabeçalho e o próximo cabeçalho `## `, sem o próprio cabeçalho, sem linhas em branco iniciais ou finais e sem definições de link de referência (`[x]: url`) finais, encerrando com código `0`.
2. QUANDO o `CHANGELOG.md` contiver múltiplas versões, o Extrator DEVE devolver somente a seção cuja versão for exatamente igual à solicitada (por exemplo, pedir `0.10.0` nunca devolve `0.10.1` nem `0.1.0`).
3. SE a seção da versão estiver ausente ou não possuir nenhuma linha não vazia, ENTÃO o Extrator DEVE imprimir em `stderr` uma mensagem iniciada por `release-notes:` e encerrar com código `1`, sem gravar o arquivo de saída, sem alterar arquivos versionados e sem criar commits; SE a seção solicitada terminar dentro de um bloco de código cercado não fechado, ENTÃO o Extrator DEVE encerrar com código `1` e a mensagem `release-notes: unterminated code fence`, sem gravar saída.
4. SE a versão (de `pyproject.toml` ou de `--version`) não casar com a expressão SemVer `^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$` (somente dígitos ASCII e sem remover espaços ao redor), ENTÃO o Extrator DEVE encerrar com código `1` com mensagem `release-notes:` em `stderr`; SE um arquivo de entrada estiver ausente, for link simbólico, não for arquivo regular, exceder `1 MiB` ou não for UTF-8 válido, ou SE um arquivo de saída for link simbólico, ENTÃO o Extrator DEVE encerrar com código `2`.
5. QUANDO `--github-output <arquivo>` for informado e a extração tiver sucesso, o Extrator DEVE acrescentar a esse arquivo exatamente a linha `version=<versão>` (versão já validada pelo critério 1.4).

### Requisito 2: Workflow `.github/workflows/release.yml` idempotente

**História:** Como dono do repositório, quero que o merge em `main` crie a tag anotada e publique a GitHub Release automaticamente, para eliminar o esquecimento sem abrir mão do merge manual de PRs críticos.

#### Critérios de Aceite

1. QUANDO um `push` em `main` alterar `pyproject.toml` ou `CHANGELOG.md`, ou QUANDO o workflow for disparado por `workflow_dispatch`, e somente ENQUANTO a ref do run for `refs/heads/main` (guarda `if: github.ref == 'refs/heads/main'` no job; dispatch em outra branch não cria tag nem Release), `.github/workflows/release.yml` DEVE executar o Extrator e, se a Tag de release não existir, criar a tag anotada `v<versão>` apontando para `github.sha` via API do GitHub e publicar a GitHub Release com título `v<versão>` e as notas extraídas.
2. QUANDO a Tag de release e a GitHub Release correspondente (publicada ou rascunho, consultada pela listagem autenticada `repos/<repo>/releases` filtrando `tag_name`) já existirem, o workflow DEVE encerrar com código `0` (no-op) sem criar tag, Release ou qualquer outro artefato duplicado.
3. SE a Tag de release existir e a GitHub Release correspondente não existir, ENTÃO o workflow DEVE resolver o commit da tag (derreferenciando tag anotada) e, se ele for igual a `github.sha`, publicar somente a GitHub Release sobre a tag existente (`--verify-tag`), sem recriar nem mover a tag; SE o commit da tag for diferente de `github.sha`, ENTÃO o workflow DEVE falhar (`exit 1`) com mensagem clara, sem publicar Release.
4. ONDE o `workflow_dispatch` for usado com o input booleano `draft = true`, o workflow DEVE publicar a GitHub Release como rascunho; em `push` (input ausente) e com `draft = false` (padrão), a Release DEVE ser publicada; QUANDO a versão contiver sufixo prerelease (`-`), a Release DEVE ser criada com `--prerelease`.
5. O workflow DEVE declarar `permissions: contents: read` no topo, `contents: write` somente no job de release, `concurrency` com `cancel-in-progress: false`, `timeout-minutes` no job, `actions/checkout` fixada por SHA de 40 caracteres com `persist-credentials: false`, autenticação exclusiva por `GITHUB_TOKEN` (sem PAT ou segredo adicional) e nenhuma expressão `${{ ... }}` dentro de blocos `run:`.
6. SE o Extrator falhar (seção ausente, vazia ou versão inválida), ENTÃO o workflow DEVE falhar antes de criar qualquer tag ou Release; SE a consulta da tag falhar com erro diferente de HTTP `404` (por exemplo `403` ou `5xx`), ENTÃO o workflow DEVE falhar sem tentar criar a tag.

### Requisito 3: Template opt-in no pack `github`

**História:** Como mantenedor de um repositório consumidor do harness, quero um template de workflow de release pronto e seguro, para adotar a mesma automação com modo publicado ou rascunho.

#### Critérios de Aceite

1. O pack `github` DEVE fornecer `harness/packs/github/templates/workflows/release.yml` com as mesmas garantias de 2.1 a 2.6, caminho do Extrator configurável pela variável `RELEASE_NOTES_SCRIPT` (padrão `.harness/policies/release/scripts/extract_release_notes.py`) e modo padrão configurável pela variável `RELEASE_DEFAULT_DRAFT` (`false` = publicado, `true` = rascunho); o input `draft` do `workflow_dispatch` só pode forçar rascunho (rascunho QUANDO `draft = true` OU `RELEASE_DEFAULT_DRAFT = true`), nunca publicar com padrão `true`.
2. `harness/packs/github/rules/github.md` e `harness/policies/release/rules/release-craft.md` DEVEM documentar o template, sua ativação opt-in (cópia para `.github/workflows/release.yml`), os modos publicado e rascunho, o comportamento idempotente e os limites do `GITHUB_TOKEN` (tags criadas por ele não disparam outros workflows `on: push: tags`; Tag Rulesets que exigem assinatura ou bloqueiam o bot fazem a criação falhar).
3. Tanto `.github/workflows/release.yml` quanto o template DEVEM produzir `0` violações (nem `error` nem `warning`, inclusive com `--strict-finops`) em `harness/packs/github/scripts/check_github_workflows.py`.

### Requisito 4: Aviso passivo de release pendente no `doctor.py`

**História:** Como mantenedor, quero um aviso não bloqueante quando a versão atual não tiver tag, para perceber releases pendentes sem travar PRs.

#### Critérios de Aceite

1. QUANDO `scripts/harness/doctor.py` rodar em uma raiz com `.git`, `git` no `PATH` e Versão atual SemVer válida, e a tag `v<versão>` não existir em `git tag --list "v*"` e a versão for maior que a maior tag SemVer conhecida (ou não houver tag SemVer), o sistema DEVE emitir a linha `[WARN] release-tag: ...` com dica de correção, mantendo o check com `ok = True`.
2. QUANDO a tag `v<versão>` existir, o sistema DEVE emitir `[PASS] release-tag: v<versão> tagged`.
3. SE a raiz não tiver `.git`, `git` não estiver no `PATH`, `pyproject.toml` não tiver versão SemVer válida ou `git tag` falhar, ENTÃO o sistema DEVE omitir o check `release-tag` sem falhar.
4. O aviso `WARN` NÃO DEVE alterar o código de saída do `doctor.py` nem a linha final `DOCTOR PASSED`/`DOCTOR FAILED`, e a chamada `git` DEVE usar lista de argumentos com timeout `PROBE_TIMEOUT` pelo `runner` injetável.

### Requisito 5: Qualidade, escopo e verificação

**História:** Como dono do repositório, quero a entrega validada por testes offline e pelo gate completo, para mesclar com confiança.

#### Critérios de Aceite

1. Os testes em `tests/harness/` DEVEM cobrir 1.1 a 1.5, 2.5, 3.1, 3.3 e 4.1 a 4.4 de forma determinística, sem rede real, relógio real, `sleep` ou chamada real à API do GitHub.
2. A entrega DEVE manter intocados `ui_ux_design.md`, `harness/packs/web-ui/`, `plugin/skills/review/`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.
3. `uv run python scripts/harness/verify.py` DEVE concluir com `ALL GATES PASSED` (`exit 0`).

### Requisito 6: Desacoplamento da versão do perímetro anti-tamper (`ADR-0013`)

**História:** Como dono do repositório, quero que nenhum arquivo protegido por `harness/baseline.json` guarde a versão fixa do projeto, para que bumps futuros de versão nunca alterem hashes de controle nem exijam selagem humana de rotina.

#### Critérios de Aceite

1. QUANDO `scripts/harness/doctor.py` resolver a versão do kit via `resolve_kit_version(root, metadata_version=...)`, o sistema DEVE ler `[project].version` de `root / "pyproject.toml"` (arquivo regular não simbólico, `[project].name` ausente ou `"kuara"`, SemVer válido sem espaços laterais), recorrer a `importlib.metadata.version("kuara")` se ausente ou pertencente a outro projeto, e devolver `"unknown"` caso nenhuma fonte responda ou `pyproject.toml` seja inválido ou symlink.
2. NENHUM arquivo listado em `harness/baseline.json` DEVE conter `KIT_VERSION = "<semver>"`, `__version__ = "<semver>"` ou a literal da versão atual de `pyproject.toml`; `check_version(root, metadata_version=...)` DEVE reutilizar `resolve_kit_version` e `run_checks` DEVE passar `effective_harness`.
3. QUANDO `scripts/harness/fleet.py` inspecionar um checkout `source` sem `KIT_VERSION` literal em `doctor.py`, o sistema DEVE ler `[project].version` de `pyproject.toml`; QUANDO inspecionar um consumidor `vendored` sem literal em `doctor.py`, DEVE tratá-lo como `thin-repo` (`needs_upgrade = has_mutations`), preservando a detecção de versões *vendored* legadas (ex.: `0.1.0`).
4. `harness/policies/release/scripts/check_changelog.py` DEVE remover a leitura de `scripts/harness/doctor.py` (sem afrouxar nenhum outro manifesto sincronizado), `harness.toml` DEVE remover `doctor.py` da dica de `changelog-version-sync` e a decisão DEVE ser registrada em `docs/adr/0013-decouple-version-from-protected-harness.md`.

## Fora de Escopo

- Criar tags ou publicar releases a partir de hooks locais ou durante `verify.py` em PRs.
- Publicação automática no PyPI.
- Scaffolder automático do template de release (a adoção é cópia manual opt-in).
- Editar `scripts/harness/cli.py` ou `src/kuara/cli.py`; a regravação de `harness/baseline.json` é ação humana separada.
- Recriar releases históricas entre `v0.7.2` e a versão atual.
