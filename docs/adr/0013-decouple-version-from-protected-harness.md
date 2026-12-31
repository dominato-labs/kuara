# ADR-0013: Desacoplamento da Versão dos Arquivos Protegidos do Harness

- Date: 2026-12-31
- Status: Accepted

## Context

- `scripts/harness/doctor.py` fazia parte do perímetro anti-tamper (`harness/baseline.json`) e mantinha a versão do kit em literal (`KIT_VERSION = "X.Y.Z"`).
- Como consequência, todo bump SemVer alterava o hash SHA-256 de um arquivo protegido e obrigava uma regravação humana de `harness/baseline.json`, mesmo quando nenhum controle, guarda ou gate havia mudado.
- Isso gerava atrito recorrente em releases, misturava atualizações rotineiras de versão com eventos reais de alteração de controle e dificultava a auditoria de `harness/baseline.json`.
- A versão canônica já existe em `pyproject.toml` (`[project].version`), `src/kuara/__init__.py`, manifestos de plugin/marketplace e `README.md`, todos verificados pelo gate `changelog-version-sync` fora do perímetro anti-tamper.

## Decision

Remover a versão literal de `scripts/harness/doctor.py` e garantir que nenhum arquivo listado em `harness/baseline.json` armazene a versão fixa do projeto, reservando a selagem humana de `harness/baseline.json` exclusivamente para mudanças reais de controle.

1. **Resolução dinâmica em `scripts/harness/doctor.py`:** introduzir `resolve_kit_version(root: Path = REPO_ROOT, *, metadata_version: Callable[[str], str] | None = None) -> str` (`stdlib-only`), que resolve a versão nesta ordem:
   - `[project].version` de `root / "pyproject.toml"` via `tomllib`, apenas se for arquivo regular não simbólico, com `[project].name` ausente ou igual a `"kuara"` e versão SemVer válida sem espaços laterais;
   - `importlib.metadata.version("kuara")` (injetável via `metadata_version` para testes determinísticos offline), capturando `PackageNotFoundError`, `OSError` e `ValueError`;
   - fallback literal `"unknown"` quando nenhuma fonte responder.
   A constante de módulo passa a ser `KIT_VERSION: str = resolve_kit_version(REPO_ROOT)` e `check_version(root=REPO_ROOT, *, metadata_version=None)` reutiliza `resolve_kit_version`. Em `run_checks`, `check_version` recebe `effective_harness`.
2. **Compatibilidade dinâmica e legada em `scripts/harness/fleet.py`:** em `_read_installed_version(repo_dir, mode)`, quando `mode == "source"` e `doctor.py` não possuir `KIT_VERSION = "..."` literal, ler `[project].version` de `repo_dir / "pyproject.toml"` (arquivo regular não simbólico). Em `_inspect_repo`, quando `mode == "vendored"` e o `doctor.py` vendored não possuir versão literal (instalação pós-ADR-0013), tratar igual ao modo `thin-repo` (`needs_upgrade = has_mutations`, `installed_ver = None if needs_upgrade else doctor.KIT_VERSION`); quando possuir versão literal legada (por exemplo `"0.1.0"`), preservar a detecção de desatualização por comparação de versão.
3. **Remoção da checagem de literal em `doctor.py` no `check_changelog.py`:** retirar `scripts/harness/doctor.py` de `_collect_manifest_versions`, `_extract_version_from_blob`, `_read_base_version` e `_read_current_version`, removendo `_KIT_VERSION_RE` em `harness/policies/release/scripts/check_changelog.py` e retirando `doctor.py` da dica de `changelog-version-sync` em `harness.toml`. Todos os demais manifestos (`pyproject.toml`, `package.json`, `plugin/plugin.json`, `*-plugin/plugin.json`, `gemini-extension.json`, `.claude-plugin/marketplace.json`, `src/kuara/__init__.py` e `README.md`) permanecem estritamente verificados.
4. **Contrato anti-tamper automatizado:** adicionar teste em `tests/harness/test_doctor.py` percorrendo todas as entradas de `harness/baseline.json` e falhando se qualquer arquivo protegido contiver `KIT_VERSION = "<semver>"`, `__version__ = "<semver>"` ou a literal da versão atual de `pyproject.toml`.

## Consequences

- Bumps futuros de versão deixam de alterar o hash de `scripts/harness/doctor.py` e de qualquer outro arquivo de `harness/baseline.json`, eliminando a necessidade de selagem humana rotineira em releases.
- A selagem humana de `harness/baseline.json` passa a sinalizar exclusivamente alterações reais em código de controle, guardas, gates ou hooks.
- Instalações *vendored* legadas (com `KIT_VERSION = "0.1.0"` literal) continuam detectadas corretamente como desatualizadas pelo `fleet.py`.
- Repositórios consumidores com `pyproject.toml` de outro projeto (`name != "kuara"`) não contaminam a versão exibida pelo `doctor.py`, pois o resolvedor cai para `importlib.metadata` e, se ausente, `"unknown"`.
- A alteração de `scripts/harness/doctor.py` e `scripts/harness/fleet.py` para adotar este desacoplamento exige uma última selagem humana de `harness/baseline.json`.

### Alternativas descartadas

- **Retirar `doctor.py` de `harness/baseline.json`:** reduziria a proteção anti-tamper sobre um script de diagnóstico executável do harness; descartada em favor de remover apenas o dado mutável (`KIT_VERSION` literal).
- **Manter um arquivo de versão separado dentro de `scripts/harness/`:** ainda seria código/artefato no perímetro de runtime ou exigiria nova exclusão da baseline; `pyproject.toml` e `importlib.metadata` já cumprem esse papel com `stdlib-only`.
- **Ler apenas `importlib.metadata`:** em execuções direto do checkout sem instalação editável ou com pacote antigo no ambiente, poderia divergir do `pyproject.toml` local.
