# Design: wave-p1a-marketplace-thin-repo

## Visão Geral

A Onda P1-A (`wave-p1a-marketplace-thin-repo`, versão `0.2.0 -> 0.3.0`) evolui o **Kûara** (`kuara`) para distribuição nativa em marketplaces multi-provedor e projeção leve em repositórios consumidores, mantendo quatro invariantes estruturais:

1. **Runtime e build `stdlib-only`:** `[project] dependencies = []` e `[build-system] requires = []` (Python `>= 3.11`), com empacotamento determinístico em `src/kuara/_build_backend.py`.
2. **Paridade *fail-closed* multi-provedor:** qualquer violação ou falha em `PreToolUse` retorna `exit 0` + JSON `{"decision": "deny", "reason": ...}` para `--agent antigravity` e `exit 2` + motivo em `stderr` para `--agent claude`, tanto via `kuara hook` (Thin-Repo) quanto via `.harness/runtime/cli.py` (`--vendored`).
3. **Preservação integral:** as `52` skills em PT-BR, os `16` packs, as `10` guardas *fail-closed* e os `4` hooks permanecem intactos; `plugin/plugin.json` preserva exatamente as `8` chaves verificadas por `tests/harness/test_smoke.py`.
4. **Governança humana e ordem segura de blindagem (`ADR-0001`):** `scripts/harness/cli.py`, `harness/core.toml` e `harness/baseline.json` permanecem exclusivos de tarefas humanas (`- _Executor: humano_`), e a blindagem de `src/kuara/cli.py` ocorre estritamente **após** a conclusão das edições do agente nesse arquivo.

Este design cobre integralmente todos os 24 critérios de aceite (`1.1`..`6.4`) de `specs/wave-p1a-marketplace-thin-repo/requirements.md`.

## Arquitetura

```mermaid
flowchart LR
  Marketplaces["Manifestos Raiz (Claude / Antigravity / Gemini)"] --> CheckStruct["scripts/harness/check_structure.py + check_changelog.py"]
  HookCaller["Provedor (Antigravity / Claude)"] --> KuaraCli["src/kuara/cli.py (kuara hook / verify / doctor / init)"]
  KuaraCli --> RootRes["config.resolve_repo_root (repo_root vs harness_root)"]
  RootRes --> HookDisp["scripts/harness/hook.py + guards.py (10 Guardas Fail-Closed)"]
  KuaraCli --> InitMod["scripts/harness/init.py (Thin-Repo padrao / --vendored)"]
  InitMod --> ProjectCanon[".harness/project/*.md (Fonte Canonica Unica)"]
  ProjectCanon --> ClaudePtr[".claude/rules/project/*.md (@import)"]
  ProjectCanon --> AgMirror[".agents/rules/*.md (Frontmatter + SHA-256 Parity)"]
  InitMod --> HooksOut[".agents/hooks.json + .claude/settings.json + .harness/baseline.json"]
  HooksOut --> TamperGate["scripts/harness/check_tamper.py (Thin-Repo + Source + Vendored)"]
  CanonScripts["scripts/harness/{check_secrets,validate_spec}.py"] --> BuildBack["src/kuara/_build_backend.py (Materializacao Deterministica)"]
  BuildBack --> DistArt["Wheel (.whl) + Sdist (.tar.gz)"]
```

Os subsistemas se organizam em cinco frentes coordenadas:

- **Frente 1 — Manifestos Nativos de Marketplace (`P1.1`):** adiciona `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json` e `gemini-extension.json` na raiz do repositório, estende `check_changelog.py` e `check_structure.py` (incluindo `check_leaks`) para validá-los sem alterar o contrato de 8 chaves de `plugin/plugin.json`.
- **Frente 2 — `kuara hook` e Separação `repo_root` vs. `harness_root` (`P1.2`):** centraliza `resolve_repo_root()` em `scripts/harness/config.py` (com contraparte Python 3.6-safe em `scripts/harness/cli.py`), adiciona `kuara hook <event> --agent <provider> [--repo-root <dir>]` em `src/kuara/cli.py` e propaga `harness_root` explicitamente em `kuara verify`, `kuara doctor` e `hook.run`.
- **Frente 3 — Modo Thin-Repo Padrão, `--vendored` e Blindagem de `src/kuara/cli.py` (`P1.2`):** altera `kuara init` para Thin-Repo por padrão (sem `.harness/runtime/*.py`, com hooks invocando `kuara hook`), preserva `--vendored`, adapta `check_tamper.py`, `dialect.py` e `check_structure.py` para ambos os modos e blinda `src/kuara/cli.py` no checkout canônico somente após a conclusão das edições do agente.
- **Frente 4 — Fonte Canônica Única das 4 Regras `project-owned` (`ARCH-01`):** cria `.harness/project/{product,tech,structure,anti-patterns}.md` sem frontmatter, aponta `.claude/rules/project/*.md` via `@../../../.harness/project/<nome>.md` (relativo ao diretório `.claude/rules/project/`, conforme semântica do Claude Code e `dialect._claude_resolve_import`) e valida a paridade SHA-256 (LF) do corpo de `.agents/rules/*.md` contra `.harness/project/*.md` em `check_structure.py`.
- **Frente 5 — Materialização no Build (`ARCH-04`) e Governança `0.3.0`:** remove `plugin/scripts/{validate_spec,check_secrets}.py` do Git, materializa ambos em `_build_backend.py`, atualiza `check_structure.py`, documenta em `docs/adr/0005-*.md`, sincroniza `0.3.0` e executa as etapas humanas de `scripts/harness/cli.py` e `harness/baseline.json`.

### Sequenciamento Obrigatório de Blindagem de `src/kuara/cli.py` (Anti-Auto-Bloqueio)

Para impedir que o hook `PreToolUse` (`harness_integrity`) bloqueie o próprio `implementer` durante a fase `Implement`, a blindagem de `src/kuara/cli.py` segue estritamente três etapas sequenciais:

1. **Etapa A — Evolução funcional de `src/kuara/cli.py` (agente):** implementar `kuara hook <event> --agent <provider> [--repo-root <dir>]`, o repasse explícito de `harness_root` em `kuara verify` e `kuara doctor`, e os testes unitários em `tests/harness/test_packaging_cli.py`, validando com `verify --fast` verde.
2. **Etapa B — Ativação da proteção no runtime editável por agente (agente, somente após Etapa A concluída):**
   - `scripts/harness/guards.py` (`harness_integrity`): incluir `"src/kuara/cli.py"` no perímetro protegido (mesma regra de bloqueio em escrita e mutação via shell aplicada a `scripts/harness/cli.py` quando no layout fonte).
   - `scripts/harness/check_tamper.py` (`is_monitored_path` e `collect_blobs`): monitorar `"src/kuara/cli.py"` no `SOURCE_LAYOUT` quando presente no disco.
3. **Etapa C — Fechamento sob governança humana (`- _Executor: humano_`, antes da verificação final):**
   - Editar `scripts/harness/cli.py` para incluir `"src/kuara/cli.py"` em `PROTECTED_MODULES` / `NORMALIZED_PROTECTED` (quando `RUNTIME_REL == "scripts/harness"`) e adicionar `resolve_repo_root` Python 3.6-safe.
   - Executar `uv run python scripts/harness/check_tamper.py --update` para gravar o digest SHA-256 de `src/kuara/cli.py` (e demais módulos alterados) em `harness/baseline.json`.

## Componentes e Contratos

| Componente | Interface pública (assinatura, entradas, saídas, erros) | Requisitos |
| :--- | :--- | :--- |
| Manifestos nativos raiz (`.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`) e `plugin/plugin.json` | 4 manifestos JSON na raiz com `"version": "0.3.0"`, `"license": "MIT"`, URL canônica `https://github.com/MatheusR0drigues/kuara`, zero placeholders e zero `mcpServers`/`mcp_config.json`/`.mcp.json`. `plugin/plugin.json` mantém exatamente suas `8` chaves com `"version": "0.3.0"`. | 1.1, 6.2 |
| `harness/packs/release-craft/scripts/check_changelog.py` | `_collect_manifest_versions(root_resolved)` inclui `gemini-extension.json`, `.claude-plugin/marketplace.json` (`metadata.version` e `plugins[i].version`) e `src/kuara/__init__.py` (`__version__`); `_extract_version_from_blob(rel_path, blob_text)` e `_read_base_version(...)` suportam esses mesmos arquivos preservando a cobertura atual. | 1.2, 6.2 |
| `scripts/harness/check_structure.py` (`check_native_manifests`, `check_project_rules_parity`, `check_hooks`, `_check_plugin_scripts`, `_check_plugin_skills`, `leak_files`) | `check_native_manifests(root)` valida presença, JSON, campos obrigatórios, versão, licença, URL canônica e proibição de MCP nos 4 manifestos raiz. `leak_files(root)` inclui os 4 manifestos raiz. `check_project_rules_parity(root)` compara SHA-256 (LF) do corpo de `.agents/rules/<nome>.md` com `.harness/project/<nome>.md` quando ambos existem. `check_hooks` aceita Thin-Repo (`kuara hook ...` / `${CLAUDE_PLUGIN_ROOT}` em Claude) e `--vendored` mantendo proibição de `"` em `.agents/hooks.json`. `_check_plugin_scripts` falha se `plugin/scripts/{validate_spec,check_secrets}.py` existir no checkout fonte e exige a fonte canônica em `scripts/harness/`. `_check_plugin_skills` resolve `../../scripts/{validate_spec,check_secrets}.py` para `scripts/harness/<nome>` sem relaxar escapes fora de `plugin/`. | 1.3, 3.5, 4.2, 4.3, 4.4, 5.1, 5.3 |
| `scripts/harness/config.py` (`resolve_repo_root`, `load`, `detect_layout`) | `resolve_repo_root(explicit: Path \| None = None, *, cwd: Path \| None = None, env: Mapping[str, str] \| None = None) -> Path`: aplica precedência (1) `explicit` (`--repo-root`), (2) `env["CLAUDE_PROJECT_DIR"]`, (3) `effective_cwd.parent` quando `effective_cwd.name == ".agents"` e `(effective_cwd.parent / ".agents").resolve() == effective_cwd.resolve()`, (4) `effective_cwd`. Lança `ValueError` se (1) ou (2) for inexistente, não-diretório ou symlink. `detect_layout(root)` reconhece também `.harness/project/` e `.harness/baseline.json` como `DOTDIR_LAYOUT`. | 2.2, 2.4 |
| `src/kuara/cli.py` (`main`, `_run_hook_subcommand`, `resolve_source_root`) | Subcomando `kuara hook <pre\|post\|session-start\|stop> --agent <antigravity\|claude> [--repo-root <dir>]`: resolve `harness_root = resolve_source_root()`, valida `--repo-root` via `config.resolve_repo_root` e invoca `hook.main(rest, harness_root=source_root)` capturando `ValueError`/`OSError`/`PermissionError` em dialeto *fail-closed* para `pre`. Em `kuara verify` e `kuara doctor`, repassa `harness_root=source_root` para operar sem `.harness/runtime/*.py` no consumidor. | 2.1, 2.3, 2.4 |
| `scripts/harness/hook.py` (`parse_args`, `run`, `main`, `fast_verify`, `default_config_notice`) | `parse_args(argv)` extrai `(event, agent, repo_root_arg)`. `run(..., repo_root: Path \| None = None, harness_root: Path \| None = None)` resolve `effective_repo_root` via `config.resolve_repo_root` (falha fechada em `pre` se inválido), distingue `repo_root` de `harness_root` em `fast_verify`, `default_config_notice`, `guards` e preserva `resolve_stop_root(event.cwd, effective_repo_root)` com `--git-common-dir`. | 2.1, 2.2, 2.4 |
| `scripts/harness/guards.py` (`harness_integrity` e propagação de `root`) | Recebe `repo_root` efetivo do dispatcher; em `harness_integrity`, protege `src/kuara/cli.py` contra escrita direta e mutação via shell no `SOURCE_LAYOUT` (ativado na Etapa B, após as edições funcionais em `src/kuara/cli.py`). | 2.2, 3.4 |
| `scripts/harness/init.py` + `scripts/harness/dialect.py` (`Options.vendored`, `kit_files`, `project_files`, `render_hooks`, `plan`) | Flag `--vendored` (padrão `False` = Thin-Repo). Em Thin-Repo: não projeta `.harness/runtime/*.py` nem `.harness/core.toml`; gera hooks do kit invocando `kuara hook <event> --agent <provider>` (sem aspas duplas em Antigravity), e **preserva** em `pack_files` a projeção leve de `.harness/packs/<pack>/` apenas para packs explicitamente habilitados (`--packs`) para que hooks de pack (`research-guard`, `terraform`) e `CLAUDE_PACK_HOOK_COMMAND_RE` / `_path_tokens` em `check_structure.py` continuem válidos no disco. Em `--vendored`: preserva projeção completa `.harness/runtime/*.py`, `.harness/core.toml`, `.harness/packs/` e hooks `.harness/runtime/cli.py`. Em ambos os modos: projeta fonte canônica `.harness/project/{product,tech,structure,anti-patterns}.md` (nunca sobrescritos nem com `--force`), ponteiros `@../../../.harness/project/<nome>.md` em `.claude/rules/project/*.md` e espelhos com frontmatter em `.agents/rules/*.md`, respeitando `[init] skip_templates`. | 3.1, 3.2, 4.1, 4.2, 4.3, 4.4 |
| `scripts/harness/check_tamper.py` (`is_monitored_path`, `collect_blobs`, `write_baseline`, `verify`) | Em `SOURCE_LAYOUT`: monitora hooks, `harness/core.toml`, `scripts/harness/*.py` e `src/kuara/cli.py` (quando presente). Em `DOTDIR_LAYOUT` Thin-Repo (sem `.harness/runtime/*.py`): `write_baseline` e `verify` aceitam baseline contendo os arquivos de hooks presentes e `.harness/core.toml` quando presente, sem exigir `.harness/runtime/*.py`. Em `DOTDIR_LAYOUT` `--vendored`: mantém exigência completa sobre `.harness/runtime/*.py` + `.harness/core.toml` + hooks. | 2.2, 3.3, 3.4 |
| `src/kuara/_build_backend.py` (`MATERIALIZED_PLUGIN_SCRIPTS`, `_collect_wheel_files`, `_collect_sdist_files`) | Materializa `scripts/harness/{check_secrets,validate_spec}.py` em `kuara/_kit/plugin/scripts/<nome>` (`.whl`) e `plugin/scripts/<nome>` (`.tar.gz`), com timestamps fixos (`ZIP_DATE_TIME`, `TAR_MTIME`) e validação `_ensure_safe_file` (sem symlinks). Mantém `[build-system] requires = []`. | 5.1, 5.2, 5.4 |
| `scripts/harness/verify.py` + `scripts/harness/doctor.py` | `verify.main(..., harness_root: Path \| None = None)` e `doctor.main(..., harness_root: Path \| None = None)` aceitam `harness_root` explícito (retrocompatível, padrão `None -> REPO_ROOT`) para carregar `core.toml`, catálogo e packs do kit instalado quando o consumidor estiver em Thin-Repo. | 2.3 |
| Governança (`docs/adr/0005-*.md`, `scripts/harness/cli.py`, `harness/baseline.json`, `CHANGELOG.md`, `README.md`, `pyproject.toml`, `uv.lock`) | `ADR-0005` documenta manifestos raiz, Thin-Repo/`kuara hook`, `ARCH-01`, `ARCH-04` e blindagem de `src/kuara/cli.py`. Bump `0.3.0` sincronizado em todos os manifestos. Etapas humanas isoladas (`- _Executor: humano_`) para `scripts/harness/cli.py` e `check_tamper.py --update`. | 6.1, 6.2, 6.3, 6.4 |

## Modelo de Dados

### 1. Os 4 Manifestos Nativos de Marketplace na Raiz (`P1.1`)

#### `.claude-plugin/marketplace.json`

```json
{
  "name": "kuara",
  "owner": {
    "name": "Matheus Rodrigues",
    "url": "https://github.com/MatheusR0drigues"
  },
  "metadata": {
    "version": "0.3.0",
    "description": "Kûara: harness open source de engenharia proporcional e segura (regras PT-BR, 52 skills, 16 packs, 10 guardas fail-closed e 5 subagentes)."
  },
  "plugins": [
    {
      "name": "kuara",
      "source": "./",
      "version": "0.3.0",
      "description": "Regras universais em PT-BR, 52 skills sob demanda, 5 subagentes nativos com auditoria baseada em evidências e runtime stdlib-only fail-closed.",
      "license": "MIT",
      "repository": "https://github.com/MatheusR0drigues/kuara"
    }
  ]
}
```

#### `.claude-plugin/plugin.json`

```json
{
  "name": "kuara",
  "version": "0.3.0",
  "description": "Kûara: regras universais em PT-BR, 52 skills sob demanda e 5 subagentes nativos com auditoria baseada em evidências para Claude Code.",
  "license": "MIT",
  "repository": "https://github.com/MatheusR0drigues/kuara",
  "homepage": "https://github.com/MatheusR0drigues/kuara",
  "skills": "./plugin/skills",
  "agents": "./plugin/agents"
}
```

#### `.antigravity-plugin/plugin.json`

```json
{
  "name": "kuara",
  "displayName": "Kûara",
  "version": "0.3.0",
  "description": "Kûara: regras universais em PT-BR, fluxo em 3 Tiers, 52 skills sob demanda e 5 subagentes nativos com auditoria baseada em evidências para Google Antigravity.",
  "license": "MIT",
  "repository": "https://github.com/MatheusR0drigues/kuara",
  "homepage": "https://github.com/MatheusR0drigues/kuara",
  "rules": "./plugin/rules",
  "skills": "./plugin/skills",
  "agents": "./plugin/agents"
}
```

#### `gemini-extension.json`

```json
{
  "name": "kuara",
  "version": "0.3.0",
  "description": "Kûara: harness open source de engenharia proporcional e segura com regras universais em PT-BR, 52 skills sob demanda e guardas fail-closed.",
  "license": "MIT",
  "repository": "https://github.com/MatheusR0drigues/kuara",
  "homepage": "https://github.com/MatheusR0drigues/kuara",
  "contextFileName": "AGENTS.md"
}
```

- **Proibição MCP (`MCP09`):** nenhum dos 4 manifestos pode conter a chave `"mcpServers"` (em qualquer profundidade) nem referenciar `mcp_config.json` ou `.mcp.json`.
- **Preservação de `plugin/plugin.json`:** mantém exatamente as `8` chaves verificadas em `tests/harness/test_smoke.py` (`name`, `displayName`, `version`, `description`, `license`, `repository`, `homepage`, `suggestedPrompts`), atualizando apenas `"version": "0.3.0"`.

### 2. Contrato de Resolução `resolve_repo_root` (`scripts/harness/config.py`)

```python
def _validate_explicit_repo_root(raw: str | Path, *, source_label: str) -> Path:
    candidate = Path(raw)
    if candidate.is_symlink() or os.path.islink(candidate):
        raise ValueError(f"{source_label} must not be a symlink: `{raw}`")
    if not candidate.exists():
        raise ValueError(f"{source_label} does not exist: `{raw}`")
    if not candidate.is_dir():
        raise ValueError(f"{source_label} is not a directory: `{raw}`")
    return candidate.resolve()


def resolve_repo_root(
    explicit: Path | None = None,
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    if explicit is not None:
        return _validate_explicit_repo_root(explicit, source_label="--repo-root")
    effective_env = os.environ if env is None else env
    env_dir = effective_env.get("CLAUDE_PROJECT_DIR", "").strip()
    if env_dir:
        return _validate_explicit_repo_root(env_dir, source_label="CLAUDE_PROJECT_DIR")
    effective_cwd = (Path.cwd() if cwd is None else cwd).resolve()
    if (
        effective_cwd.name == ".agents"
        and (effective_cwd.parent / ".agents").resolve() == effective_cwd
    ):
        return effective_cwd.parent
    return effective_cwd
```

- **Nota de segurança em symlinks:** em `PreToolUse`, qualquer `explicit` (`--repo-root`) ou `CLAUDE_PROJECT_DIR` que seja symlink (quebrado ou apontando para fora/arquivo) é rejeitado estritamente com `ValueError`, evitando confusão de identidade de repositório (`ASI03`).

### 3. Comandos de Hook em Modo Thin-Repo vs. `--vendored`

| Provedor | Modo Thin-Repo (padrão) | Modo `--vendored` | Plugin Marketplace (Claude) |
| :--- | :--- | :--- | :--- |
| Antigravity (`.agents/hooks.json`, sem `"`) | `kuara hook <event> --agent antigravity` | `python ../.harness/runtime/cli.py hook <event> --agent antigravity` | N/A |
| Claude Code (`.claude/settings.json`) | `kuara hook <event> --agent claude` | `python "${CLAUDE_PROJECT_DIR}/.harness/runtime/cli.py" hook <event> --agent claude` | `python "${CLAUDE_PLUGIN_ROOT}/scripts/harness/cli.py" hook <event> --agent claude` (aceito por `check_structure.py`) |

- `<event>` pertence a `("pre", "post", "session-start", "stop")`.
- Em `.agents/hooks.json`, a proibição de aspas duplas (`"` em qualquer comando) continua absoluta em todos os modos.
- Em `dialect.py`, `CLAUDE_KIT_COMMANDS` passa a incluir os 4 comandos `kuara hook <event> --agent claude` para que `strip_kit`, `insert_kit`, `kit_items` e `check_tamper` reconheçam entradas Thin-Repo como pertencentes ao kit.

### 4. Regras `project-owned` Canônicas e Espelhos (`ARCH-01`)

| Arquivo no consumidor | Papel | Conteúdo exato gerado pelo `kuara init` | Sobrescrito por `--force`? |
| :--- | :--- | :--- | :--- |
| `.harness/project/{product,tech,structure,anti-patterns}.md` | Fonte canônica única editável | Corpo puro em Markdown (sem frontmatter `--- ... ---`), derivado do template correspondente em `harness/templates/` com caminhos normalizados para `.harness/`. | **Nunca** (`project-owned`, `status = "kept"`). |
| `.claude/rules/project/{product,tech,structure}.md` | Ponteiro `@import` Claude | `@../../../.harness/project/<nome>.md\n` (relativo a `.claude/rules/project/`, resolvendo via `os.path.normpath` em `dialect._claude_resolve_import` para `<root>/.harness/project/<nome>.md` dentro de `root_path`; sem frontmatter, sem `trigger:`/`globs:`, compatível com `check_claude_rules` e `check_references`). | **Nunca** quando já existir (`project-owned`). |
| `.claude/rules/project/anti-patterns.md` | Ponteiro `@import` Claude sob demanda | Frontmatter `paths:\n  - ".claude/rules/project/anti-patterns.md"\n` seguido de `@../../../.harness/project/anti-patterns.md\n` (preserva escopo sob demanda e passa em `check_claude_rules` e `dialect._claude_resolve_import`). | **Nunca** quando já existir (`project-owned`). |
| `.agents/rules/{product,tech,structure,anti-patterns}.md` | Espelho Antigravity com frontmatter | Frontmatter YAML obrigatório (`trigger: always_on` para `product`/`tech`/`structure`; `trigger: model_decision` + `description:` para `anti-patterns`) + `\n\n` + corpo idêntico ao de `.harness/project/<nome>.md`. | **Nunca** sobrescreve edição do usuário; se `.harness/project/<nome>.md` já existir no disco durante a criação de `.agents/rules/<nome>.md`, inicializa o corpo a partir da fonte canônica. |

- **Algoritmo de paridade em `check_structure.check_project_rules_parity(root)`:**
  1. Se `(root / ".harness" / "project").is_dir()` for `False`, retorna `[]` (compatibilidade retroativa com layouts legados).
  2. Para cada `stem` em `config.INIT_TEMPLATE_NAMES` (`anti-patterns`, `product`, `structure`, `tech`):
     - `canonical = root / ".harness" / "project" / f"{stem}.md"`
     - `mirror = root / ".agents" / "rules" / f"{stem}.md"`
     - Se ambos forem arquivos regulares, computa `sha256_lf(canonical_text.strip())` e `sha256_lf(body_of(mirror_text).strip())`.
     - Se diferirem, adiciona erro: `".agents/rules/{stem}.md: body differs from canonical .harness/project/{stem}.md (sync both files)"`.

### 5. Materialização no Build (`ARCH-04`, `src/kuara/_build_backend.py`)

```python
MATERIALIZED_PLUGIN_SCRIPTS: tuple[str, ...] = ("check_secrets.py", "validate_spec.py")
```

- `_collect_wheel_files`: após coletar `plugin/`, injeta `files[f"kuara/_kit/plugin/scripts/{name}"] = _ensure_safe_file(root, Path("scripts/harness") / name).read_bytes()` para cada `name` em `MATERIALIZED_PLUGIN_SCRIPTS`.
- `_collect_sdist_files`: após coletar `plugin/`, injeta `files[f"plugin/scripts/{name}"] = _ensure_safe_file(root, Path("scripts/harness") / name).read_bytes()` para cada `name` em `MATERIALIZED_PLUGIN_SCRIPTS`.
- `_check_plugin_scripts` (`scripts/harness/check_structure.py`): falha se `(plugin / "scripts" / name).exists()` no repositório fonte (evitando reintrodução de duplicata) e falha se `(root / "scripts" / "harness" / name)` não for arquivo regular.
- `_check_plugin_skills`: para referências `../../scripts/<name>` onde `<name>` pertence a `SHARED_SCRIPTS`, valida `(root / "scripts" / "harness" / name).is_file()` em vez de exigir a cópia no disco sob `plugin/scripts/`, preservando integralmente o bloqueio de escapes para qualquer outro caminho fora de `plugin/`.

## Tratamento de Erros

| Modo de falha | Sinalização | Comportamento do sistema |
| :--- | :--- | :--- |
| `--repo-root` ou `$CLAUDE_PROJECT_DIR` inexistente, arquivo ou symlink em `PreToolUse` | Antigravity: `exit 0` + `{"decision": "deny", "reason": "BLOCKED by harness: invalid repo_root (...)"}`; Claude: `exit 2` + motivo em `stderr` | Falha fechada antes de avaliar qualquer ferramenta; não executa o comando nem usa `Path.cwd()` como fallback silencioso. |
| Exceção inesperada em `kuara hook pre` (`src/kuara/cli.py`) | Dialeto *fail-closed* nativo (`deny` JSON `exit 0` ou `exit 2` `stderr`) | Nunca permite passagem silenciosa em erro de importação, permissão ou argumento. |
| Drift entre `.agents/rules/<nome>.md` e `.harness/project/<nome>.md` | `check_structure.py` retorna `exit 1` listando ambos os caminhos | Impede conclusão de `verify.py` até que o corpo do espelho Antigravity seja sincronizado com a fonte canônica. |
| Cópia duplicada de `validate_spec.py` ou `check_secrets.py` em `plugin/scripts/` | `_check_plugin_scripts` retorna erro em `check_structure.py` (`exit 1`) | Impede reintrodução de arquivos duplicados fora da materialização do build. |
| Manifesto nativo raiz inválido, com placeholder, versão dessincronizada ou bloco `mcpServers` | `check_structure.py` e/ou `check_changelog.py` retornam `exit 1` com arquivo e campo exatos | Bloqueia merge/release até correção do manifesto. |
| Baseline Thin-Repo sem nenhum arquivo de hooks válido | `check_tamper.write_baseline` lança `ValueError` | Impede geração de baseline vazia em repositório sem hooks configurados. |
| Tentativa de agente editar `src/kuara/cli.py` após Etapa B | `harness_integrity` retorna `deny` (Antigravity) / `exit 2` (Claude) | Protege o ponto de entrada empacotado contra adulteração pós-blindagem. |

## Decisões

Toda decisão tomada com o usuário entra aqui na hora, com data. Decisão revista não é apagada: marque-a como substituída e aponte a nova.

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Adotar Thin-Repo como modo padrão do `kuara init`, mantendo `--vendored` explícito para ambientes *air-gapped*/auditados. | 2026-12-29 | Elimina cópia de ~25 scripts Python por repositório consumidor mantendo paridade de segurança via `kuara hook`; aprovado pelo usuário no Gate 1. | Manter `--vendored` como padrão com `--thin` opt-in - descartada porque perpetua drift e ruído nos diffs de todos os consumidores. |
| D2 | Usar `.harness/project/{product,tech,structure,anti-patterns}.md` (corpo puro) como fonte canônica única, `@../../../.harness/project/<nome>.md` em `.claude/rules/project/*.md` (mantendo `paths:` em `anti-patterns.md`) e espelho com frontmatter + gate SHA-256 em `.agents/rules/*.md`. | 2026-12-29 | Compatível com a semântica relativa de `@import` do Claude Code (`dialect._claude_resolve_import`), `check_claude_rules` e `check_references`, enquanto respeita a exigência de frontmatter YAML do Antigravity sem symlinks frágeis no Windows; aprovado pelo usuário no Gate 1. | Symlinks entre `.agents/rules/` e `.claude/rules/` ou `@.harness/project/...` relativo à raiz - descartadas porque symlinks quebram no Windows sem privilégio e `@.harness/...` resolve para `.claude/rules/project/.harness/...`. |
| D3 | Posicionar os 4 manifestos nativos na raiz (`.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`) mantendo `plugin/plugin.json` com suas 8 chaves originais. | 2026-12-29 | Atende descoberta nativa pelos 3 ecossistemas sem quebrar `tests/harness/test_smoke.py` nem ferramentas existentes; aprovado pelo usuário no Gate 1. | Substituir `plugin/plugin.json` pelos manifestos raiz - descartada por quebrar retrocompatibilidade do bundle local e da suíte `test_smoke.py`. |
| D4 | Materializar `check_secrets.py` e `validate_spec.py` em `src/kuara/_build_backend.py` durante `build_wheel` e `build_sdist` em vez de versionar cópias em `plugin/scripts/`. | 2026-12-29 | Mantém fonte única em `scripts/harness/`, preserva empacotamento determinístico `stdlib-only` e evita drift silencioso; aprovado pelo usuário no Gate 1. | Manter cópias versionadas com gate de igualdade - descartada porque exige sincronia manual a cada edição dos scripts canônicos. |
| D5 | Sequenciar a blindagem de `src/kuara/cli.py` estritamente em 3 etapas (A: edições funcionais -> B: `guards.py`/`check_tamper.py` -> C: humano em `scripts/harness/cli.py` e `check_tamper.py --update`). | 2026-12-29 | Garante proteção equivalente à raiz de recuperação sem causar auto-bloqueio do agente durante a implementação; definido no Design da Onda P1-A. | Blindar `src/kuara/cli.py` antes da edição funcional - descartada porque `harness_integrity` bloquearia o próprio `implementer`. |

## Segurança

Modelo de ameaças desta mudança (OWASP LLM, ASI e MCP, mais integridade de empacotamento e caminhos).

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM01 / ASI01 injeção de prompt indireta e desvio de objetivo | Conteúdo hostil em `.harness/project/*.md` ou manifestos raiz tentando injetar instruções ou manipular `@import` | `check_untrusted.py` + validação de caminhos relativos seguros em `dialect._claude_resolve_import` (bloqueia escape fora de `root_path`, caminhos absolutos/`~` e symlinks) e paridade SHA-256 em `check_project_rules_parity` | `check_untrusted.py`, `test_check_structure.py`, `test_init.py` |
| LLM02 divulgação de informação sensível e vazamento de contexto | Vazamento de segredos, tokens ou identificadores privados nos 4 manifestos raiz ou artefatos materializados no wheel/sdist | `check_secrets.py` + inclusão dos 4 manifestos raiz em `check_structure.leak_files()` + allowlist explícita em `_build_backend.py` | `check_secrets.py`, `check_structure.py`, `test_check_structure.py` |
| LLM05 saída do modelo como entrada não confiável | Argumento `--repo-root` ou `$CLAUDE_PROJECT_DIR` malformado, inexistente, apontando para arquivo ou symlink em `PreToolUse` | Validação estrita em `config.resolve_repo_root` com rejeição de symlinks/não-diretórios e resposta *fail-closed* em `src/kuara/cli.py` e `scripts/harness/hook.py` | `test_config.py`, `test_hook.py`, `test_packaging_cli.py` |
| ASI02 / ASI03 agência excessiva, abuso de privilégio e adulteração do harness | Edição não autorizada de `src/kuara/cli.py` (novo entrypoint de hooks Thin-Repo), `scripts/harness/cli.py` ou `.agents/hooks.json`; symlink traversal no build ou `init` | Inclusão de `src/kuara/cli.py` em `guards.harness_integrity`, `cli.PROTECTED_MODULES` e `harness/baseline.json`; validação `_ensure_safe_file` em `_build_backend.py`; tarefas humanas dedicadas (`- _Executor: humano_`) e `ADR-0005` | `test_guards.py`, `test_integrity.py`, `test_check_tamper.py`, `check_tamper.py`, `check_controls.py` |
| MCP03 / MCP09 / MCP10 envenenamento, Shadow MCP e context over-sharing | Inclusão acidental de `mcpServers`, `mcp_config.json` ou `.mcp.json` nos 4 manifestos nativos de marketplace | Proibição explícita de chaves/arquivos MCP em `check_structure.check_native_manifests` e `_check_plugin_forbidden` | `check_structure.py`, `test_check_structure.py`, `test_smoke.py` |

Considerado e não coberto: `LLM08` (RAG vetorial e ACL de índices) — fora de escopo porque a Onda P1-A não introduz nem altera pipelines RAG ou índices vetoriais; `LLM03` (pesos de modelos/datasets) — fora de escopo porque o Kûara não hospeda nem empacota pesos de modelos; `LLM10` (consumo ilimitado) — mitigação já coberta na Onda P0 (`SEC-08`, `[subagent_routing]`) sem alteração de orçamento nesta onda.

## Estratégia de Testes

Todos os testes abaixo são determinísticos, offline, executados em `tmp_path` com fakes/monkeypatch (sem rede real, sem relógio real, sem `sleep` e sem `skip`).

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| 1.1 | Unitário | `tests/harness/test_check_structure.py::test_native_root_manifests_exist_with_valid_metadata_and_no_mcp` | Valida os 4 manifestos raiz (`0.3.0`, `MIT`, URL canônica, zero placeholders e zero MCP). |
| 1.2 | Unitário | `tests/harness/test_release_craft.py::test_version_sync_covers_native_manifests_marketplace_and_package_init` | Valida `_collect_manifest_versions`, `_read_base_version` e `_extract_version_from_blob` para `gemini-extension.json`, `.claude-plugin/marketplace.json` e `src/kuara/__init__.py`. |
| 1.3 | Unitário | `tests/harness/test_check_structure.py::test_check_native_manifests_rejects_missing_fields_mcp_and_leaks` | Testa falhas por campo ausente, `mcpServers`, URL errada, placeholder e preserva `test_smoke.py`. |
| 2.1 | Integração unitária | `tests/harness/test_packaging_cli.py::test_kuara_hook_subcommand_dual_dialect_fail_closed` | Invoca `kuara.cli.main(["hook", "pre", "--agent", ...])` nos 2 dialetos e verifica `deny` (`exit 0`) e `exit 2` (`stderr`). |
| 2.2 | Unitário | `tests/harness/test_config.py::test_resolve_repo_root_precedence_and_agents_cwd` | Valida ordem `--repo-root` > `$CLAUDE_PROJECT_DIR` > `.agents/` parent > `cwd` e distinção `repo_root` vs `harness_root` + `--git-common-dir` no `stop`. |
| 2.3 | Integração unitária | `tests/harness/test_packaging_cli.py::test_kuara_verify_and_doctor_thin_repo_use_harness_root` | Executa `kuara verify` e `kuara doctor` em consumidor Thin-Repo (`tmp_path`) sem `.harness/runtime/*.py`. |
| 2.4 | Unitário | `tests/harness/test_hook.py::test_pre_hook_invalid_repo_root_or_env_fails_closed` | Testa caminho inexistente, arquivo regular e symlink em `--repo-root` e `CLAUDE_PROJECT_DIR` nos 2 dialetos. |
| 3.1 | Integração unitária | `tests/harness/test_init.py::test_init_default_thin_repo_skips_runtime_and_writes_kuara_hooks` | Verifica ausência de `.harness/runtime/*.py`, presença de `.harness/project/*.md`, hooks `kuara hook` sem `"` em Antigravity e projeção leve de `.harness/packs/research-guard/` quando `--packs research-guard` for ativado em Thin-Repo. |
| 3.2 | Integração unitária | `tests/harness/test_init.py::test_init_vendored_copies_runtime_and_wires_runtime_cli_hooks` | Verifica `--vendored` projetando `.harness/runtime/*.py`, `.harness/core.toml` e hooks `.harness/runtime/cli.py`. |
| 3.3 | Unitário | `tests/harness/test_check_tamper.py::test_tamper_thin_repo_verifies_hooks_without_runtime_scripts` | Valida `write_baseline` e `verify` em consumidor Thin-Repo sem `.harness/runtime/*.py`. |
| 3.4 | Unitário + Integridade | `tests/harness/test_guards.py::test_harness_integrity_protects_src_kuara_cli` + `tests/harness/test_check_tamper.py::test_source_layout_monitors_src_kuara_cli` | Valida proteção em `guards.py`, `check_tamper.py` e (após etapa humana) `cli.PROTECTED_MODULES` e `harness/baseline.json`. |
| 3.5 | Unitário | `tests/harness/test_check_structure.py::test_check_hooks_accepts_thin_repo_vendored_and_plugin_root` | Valida aceitação de `kuara hook`, `.harness/runtime/cli.py`, `${CLAUDE_PLUGIN_ROOT}` em Claude, hooks de pack (`research-guard`) em Thin-Repo e rejeição de `"` em `.agents/hooks.json`. |
| 4.1 | Integração unitária | `tests/harness/test_init.py::test_init_creates_canonical_project_rules_and_never_overwrites_on_force` | Verifica criação de `.harness/project/{product,tech,structure,anti-patterns}.md` e preservação com `--force`. |
| 4.2 | Integração unitária | `tests/harness/test_init.py::test_init_claude_project_rules_use_at_imports_and_pass_structure` | Verifica `@../../../.harness/project/<nome>.md` em `.claude/rules/project/*.md` (`paths:` em `anti-patterns.md`) e passagem em `check_claude_rules` + `check_references`. |
| 4.3 | Unitário + Gate | `tests/harness/test_check_structure.py::test_check_project_rules_parity_detects_mirror_drift` | Verifica frontmatter + corpo idêntico em `.agents/rules/*.md` e falha diagnóstica com ambos os caminhos quando há drift. |
| 4.4 | Unitário | `tests/harness/test_init.py::test_init_skip_templates_and_legacy_layout_backward_compat` | Valida `[init] skip_templates` e ausência de erro em layouts legados sem `.harness/project/`. |
| 5.1 | Unitário | `tests/harness/test_smoke.py::test_plugin_ships_only_the_shared_scripts` | Verifica remoção de `plugin/scripts/{validate_spec,check_secrets}.py` e permanência exata dos 3 helpers (`ecosystem_ops.py`, `pr_via_rest_api.py`, `spec_sync.py`). |
| 5.2 | Unitário | `tests/harness/test_packaging_cli.py::test_build_backend_materializes_shared_scripts_deterministically` | Valida materialização byte-idêntica no `.whl` e `.tar.gz`, determinismo entre 2 builds e `[build-system] requires = []`. |
| 5.3 | Unitário | `tests/harness/test_check_structure.py::test_check_plugin_scripts_forbids_duplicates_and_resolves_skill_refs` | Verifica falha se duplicata existir em `plugin/scripts/` e resolução de `../../scripts/{validate_spec,check_secrets}.py` nas skills. |
| 5.4 | Unitário | `tests/harness/test_smoke.py::test_plugin_shared_scripts_materialized_in_wheel_and_sdist` | Confirma paridade byte a byte entre `scripts/harness/` e os artefatos materializados no `.whl` e `.tar.gz`. |
| 6.1 | Unitário | `tests/harness/test_version_sync.py::test_adr_0005_documents_wave_p1a_controls` | Verifica existência e referências essenciais de `docs/adr/0005-*.md`. |
| 6.2 | Unitário + Gate | `tests/harness/test_version_sync.py::test_all_manifests_match_current_version` + `check_changelog.py` | Valida sincronia `0.3.0` em todos os manifestos, `uv.lock`, `doctor.py`, `README.md` e `CHANGELOG.md`. |
| 6.3 | Gate humano | `uv run python scripts/harness/check_tamper.py` (após tarefas `- _Executor: humano_`) | Verifica `exit 0` com `scripts/harness/cli.py` atualizado e `harness/baseline.json` contendo `src/kuara/cli.py`. |
| 6.4 | Suíte completa + Auditoria | `uv run python scripts/harness/verify.py` + `code-reviewer` + `security-auditor` | Exige `ALL GATES PASSED` (`exit 0`), 52 skills, 16 packs, 10 guardas, 4 hooks, `dependencies = []` e `VEREDITO: PASS` independente. |
