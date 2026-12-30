# Design: wave-p1b-arch-refactor-fleet

## Visão Geral

A Onda P1-B do Kûara (`v0.3.0 -> v0.4.0`, governada pelo `ADR-0006`) executa cinco frentes de refatoração estrutural e governança multi-repositório sobre o runtime `stdlib-only` (`[project] dependencies = []`, `[build-system] requires = []`), preservando integralmente o contrato de segurança *fail-closed*, as `52` skills em PT-BR, os `16` packs, as `10` guardas e os `4` hooks nos provedores **Google Antigravity** e **Claude Code**:

- **`ARCH-02` (Req. 1.1–1.4):** substitui as cadeias `.replace()` em `scripts/harness/dialect.py` por tabelas semânticas declarativas imutáveis com cobertura validada por teste determinístico.
- **`ARCH-05` (Req. 2.1–2.4):** consolida a segmentação e tokenização shell duplicada em `scripts/harness/guards.py`, `harness/packs/terraform/scripts/terraform_guard.py` e `harness/packs/github/scripts/check_github_workflows.py` no módulo plano `scripts/harness/_shell_tokens.py`, com resolução determinística nos 4 contextos de execução (checkout fonte, consumidor `--vendored`, consumidor **Thin-Repo** e invocação standalone).
- **`ARCH-06` (Req. 3.1–3.5):** fatia `scripts/harness/guards.py` (`4.100` linhas) em módulos planos por domínio sob `scripts/harness/_guards_*.py`, introduz *lazy import* por domínio na fachada `guards.py` / `hook.py`, decompõe funções acima do limiar em `scripts/harness/payload.py` e `_guards_*.py` para complexidade ciclomática `<= 20` e inclui os novos módulos planos no perímetro anti-tamper.
- **`ARCH-07a` (Req. 4.1–4.3):** modulariza `packages/spec-board-mcp/src/ui/shell.ts` (`2.975` linhas) em 10 módulos coesos sob `packages/spec-board-mcp/src/ui/`, mantendo intactos exports públicos, CSP `default-src 'none'`, geração determinística de `dist/server.mjs` e `dist/app.html` (não versionados por `.gitignore:14`) e coerência com `harness/mcp-catalog.toml`.
- **`ARCH-07b` (Req. 5.1–5.6):** cria `scripts/harness/fleet.py` (`fleet status` e `fleet upgrade` com `--dry-run` padrão e `--apply` explícito) reutilizando `init.plan`/`init.apply` e integra o despacho mínimo em `src/kuara/cli.py`.
- **Governança (Req. 6.1–6.5):** registra o `docs/adr/0006-*.md`, sincroniza o bump `0.3.0 -> 0.4.0` nos 12 arquivos monitorados e isola todas as edições sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, eventual `harness/core.toml` e atualização de `harness/baseline.json`) em uma única fatia contígua `- _Executor: humano_`.

## Arquitetura

```mermaid
flowchart TD
  CLI["kuara CLI (src/kuara/cli.py)"] --> Hook["hook.py (Dispatcher)"]
  CLI --> Init["init.py (Projection Engine)"]
  CLI --> Fleet["fleet.py (ARCH-07b)"]

  Init --> Dialect["dialect.py (ARCH-02 Tabelas Declarativas)"]
  Fleet --> Init
  Fleet --> Tamper["check_tamper.py / config.py"]

  Hook --> Payload["payload.py (CC <= 20)"]
  Hook --> GuardsFacade["guards.py (Fachada Lazy + ALL/CONFIRM)"]

  GuardsFacade --> GPaths["_guards_paths.py (Paths + _facade)"]
  GuardsFacade --> GSecrets["_guards_secrets.py (Secrets/Sensitive)"]
  GuardsFacade --> GIntegrity["_guards_integrity.py (Privileged/Integrity)"]
  GuardsFacade -. "lazy (event.kind == shell)" .-> GShell["_guards_shell.py"]
  GuardsFacade -. "lazy (event.kind == shell/write)" .-> GEgress["_guards_egress.py"]
  GuardsFacade -. "lazy (event.kind == shell/subagent)" .-> GWorkflow["_guards_workflow.py"]

  GShell --> ShellTokens["_shell_tokens.py (ARCH-05 stdlib-only)"]
  GEgress --> ShellTokens
  TFGuard["packs/terraform/scripts/terraform_guard.py"] -. "_load_shell_tokens()" .-> ShellTokens
  GHCheck["packs/github/scripts/check_github_workflows.py"] -. "_load_shell_tokens()" .-> ShellTokens

  SpecUI["packages/spec-board-mcp/src/ui/shell.ts (Fachada)"] --> UISub["types / state / dom / header / tabs / controller"]
  UISub --> DistBuild["scripts/build.mjs -> dist/server.mjs + dist/app.html"]
  DistBuild --> Catalog["harness/mcp-catalog.toml + scripts/verify.mjs"]
```

### Topologia de Módulos

- **Módulos planos sob `scripts/harness/` (zero subdiretórios, compatível com `_is_nested_harness_subpackage`):**
  - `scripts/harness/dialect.py` (`ARCH-02`) — tabelas semânticas declarativas imutáveis.
  - `scripts/harness/_shell_tokens.py` (`ARCH-05`) — núcleo `stdlib-only` de segmentação, tokenização e *unwrap* shell.
  - `scripts/harness/_guards_paths.py` (`ARCH-06`) — normalização Windows/MSYS/NTFS ADS, detecção de worktree, `repo_relative` e helper anti-ciclo `_facade()`.
  - `scripts/harness/_guards_shell.py` (`ARCH-06`) — parsing de comandos compostos, PowerShell/cmd, `dangerous_shell`, `_git_command`, `_segment_cwds`.
  - `scripts/harness/_guards_secrets.py` (`ARCH-06`) — cache de configuração de segredos, `secret_in_write`, `sensitive_file`.
  - `scripts/harness/_guards_egress.py` (`ARCH-06`) — `data_egress`, `exfil_url`, análise de curl/wget/pwsh/HTTP inline.
  - `scripts/harness/_guards_integrity.py` (`ARCH-06`) — `privileged_config`, `harness_integrity`, `_is_privileged_target`, `_removal_and_destinations`, `_touches_protected_module`, `_is_nested_harness_subpackage`.
  - `scripts/harness/_guards_workflow.py` (`ARCH-06`) — `subagent_routing`, `git_workflow`, `pr_confirmation`.
  - `scripts/harness/guards.py` (`ARCH-06`) — fachada canônica preservando todos os exports públicos/internos, `ALL`, `CONFIRM` e despacho com *lazy import*.
  - `scripts/harness/payload.py` (`ARCH-06`) — `parse()` decomposto em helpers com CC `<= 20`.
  - `scripts/harness/fleet.py` (`ARCH-07b`) — auditoria e upgrade multi-repositório (`status`, `upgrade`).
- **Scripts de pack consumidores de `_shell_tokens.py` (`ARCH-05`):**
  - `harness/packs/terraform/scripts/terraform_guard.py`
  - `harness/packs/github/scripts/check_github_workflows.py`
- **UI modular do `spec-board-mcp` (`ARCH-07a`):**
  - `packages/spec-board-mcp/src/ui/{types,state,dom,header,tab-overview,tab-tasks,tab-specs,tab-progress,controller,shell}.ts`
- **Arquivos sob governança humana (isolados na fatia humana consolidada):**
  - `scripts/harness/cli.py` — inclusão dos 7 novos módulos `_*.py` em `_PROTECTED_FILENAMES`.
  - `src/kuara/cli.py` — despacho mínimo `fleet` em `main()` e atualização de `USAGE`.
  - `harness/baseline.json` — regenerado via `uv run python scripts/harness/check_tamper.py --update` cobrindo os novos módulos sob `scripts/harness/`.

## Componentes e Contratos

| Componente | Interface pública (assinatura, entradas, saídas, erros) | Requisitos |
| :--- | :--- | :--- |
| `scripts/harness/dialect.py` | Tabelas imutáveis `_CLAUDE_PATH_RULES`, `_CLAUDE_TOOL_MAP` (`MappingProxyType`), `_CLAUDE_TOOL_POST_RULES`, `_CLAUDE_IMPLEMENTER_MODEL_RULES`, `_CLAUDE_COMMON_MODEL_RULES`, `_CLAUDE_SEND_MESSAGE_RULES`, `_CLAUDE_AGENTS_MD_RULES`; helper `_apply_translation_rules(text: str, rules: tuple[_TranslationRule, ...]) -> str`; preserva assinatura e saída de `_adapt_claude_paths`, `_adapt_claude_tools`, `ClaudeDialect.transform_agent`, `ClaudeDialect.transform_skill_markdown` e todas as constantes de módulo (`_AG_TIER_MODELS`, `_AG_SUBAGENT_MODELS`, `_AG_SUBAGENT_TOOLS`). | 1.1, 1.2, 1.3, 1.4 |
| `scripts/harness/_shell_tokens.py` | Dataclass `Segment(text: str, piped_in: bool, conditional: bool = False)`; funções puras `stdlib-only`: `split_top_level(cmd: str) -> list[Segment]`, `tokenize(text: str) -> list[str]`, `tokenize_words(text: str) -> list[tuple[str, bool]]`, `extract_redirections(tokens: Sequence[str]) -> tuple[list[str], list[str]]`, `extract_subshells(text: str) -> list[str]`, `strip_outer_quotes(token: str) -> str`, `unwrap_wrapper(tokens: Sequence[str]) -> list[str]`, `keyword_body(tokens: Sequence[str]) -> list[str]`, `command_verb(tokens: Sequence[str]) -> str`, `split_shell_lines(script: str) -> list[str]`. Nunca lança exceção em aspas desbalanceadas. | 2.1, 2.2, 2.4 |
| `_load_shell_tokens()` em `terraform_guard.py` e `check_github_workflows.py` | Resolução determinística em 5 passos: (1) `sys.modules.get("_shell_tokens")`; (2) checkout fonte `here.parents[4] / "scripts" / "harness" / "_shell_tokens.py"`; (3) consumidor `--vendored` `here.parents[3] / "runtime" / "_shell_tokens.py"`; (4) consumidor Thin-Repo via `kuara.cli.resolve_source_root() / "scripts" / "harness" / "_shell_tokens.py"`; (5) `import _shell_tokens` quando `scripts/harness` já está em `sys.path`. Cada candidato em disco passa por validação de contenção (sem symlink escapando da raiz autorizada) antes de `importlib.util.spec_from_file_location`. Em falha total, lança `RuntimeError` (*fail-closed* em `terraform_guard.py`). | 2.2, 2.3 |
| `scripts/harness/guards.py` + `scripts/harness/_guards_*.py` | Fachada preserva `ALL` (9 guardas, `harness_integrity` por último), `CONFIRM` (`pr_confirmation`), `REPO_ROOT`, `FULL_WRITE_TOOLS`, `repo_relative` e todos os pontos de monkeypatch (`os`, `config`, `_is_windows`, `_strip_win32_device_prefix`, `_normalize_input_path`, `_worktree_info`, `_safe_secret_settings`, `_is_privileged_target`, `_git_command`, `_parse_commands`, `_command_verb`, `_unwrap_wrapper`). Wrappers em `guards.py` fazem guarda de `event.kind` **antes** do *lazy import* do submódulo (`dangerous_shell`, `git_workflow`, `pr_confirmation` retornam `None` sem importar `_guards_shell`/`_guards_workflow` quando `event.kind != "shell"`; `data_egress` retorna `None` sem importar `_guards_egress` quando `event.kind != "shell"`). Submódulos acessam a fachada via `_facade()` (`sys.modules.get("guards")`) sem `import guards` no topo (zero ciclo). | 3.1, 3.2, 3.3, 3.4, 3.5 |
| `scripts/harness/payload.py` | `parse(agent: str, event: str, raw: str) -> Event` preservada; lógica interna decomposta em `_parse_raw_json`, `_extract_tool_call`, `_normalize_search_tool`, `_normalize_shell_or_subagent`, `_validate_pre_event`, cada função com CC `<= 20`. | 3.4 |
| `packages/spec-board-mcp/src/ui/*.ts` | `shell.ts` atua como fachada reexportando todos os símbolos públicos (`validateSpecState`, `parseToolResultState`, `snapshotSignature`, `normalizeSyncLedger`, `formatUiWorkspaceLine`, `renderSpecBoard`, `createSpecBoardController` e tipos públicos) a partir de `types.ts`, `state.ts`, `dom.ts`, `header.ts`, `tab-overview.ts`, `tab-tasks.ts`, `tab-specs.ts`, `tab-progress.ts` e `controller.ts`. `scripts/build.mjs` gera `dist/server.mjs` e `dist/app.html` com CSP `default-src 'none'` e zero `innerHTML`/`outerHTML`/`eval`/`new Function`. | 4.1, 4.2, 4.3 |
| `scripts/harness/fleet.py` | `main(argv: Sequence[str] | None = None, *, source: Path = SOURCE_ROOT, cwd: Path | None = None) -> int`; subcomandos `status` e `upgrade`; seleção por `--repos <dir...>`, `--manifest <toml|json>`, `--root <dir>`; flags `--json`, `--dry-run` (padrão em `upgrade`), `--apply`, `--state-dir <dir>`. Reutiliza `config.detect_layout`, `init.plan`, `init.apply`, `init._existing_providers`, `init._existing_selection`, `check_tamper.verify`, `doctor.KIT_VERSION`. Bloqueia `config.SOURCE_LAYOUT` em `upgrade`. | 5.1, 5.2, 5.3, 5.4, 5.5 |
| `src/kuara/cli.py` (fatia humana) | Adiciona `fleet` a `USAGE` e ramo mínimo `elif command == "fleet": return _run_fleet_subcommand(rest, source_root=source_root, cwd=effective_cwd)`. | 5.6, 6.3 |
| `scripts/harness/cli.py` + `harness/baseline.json` (fatia humana) | Inclui `_shell_tokens.py`, `_guards_paths.py`, `_guards_shell.py`, `_guards_secrets.py`, `_guards_egress.py`, `_guards_integrity.py`, `_guards_workflow.py` em `_PROTECTED_FILENAMES` e atualiza `harness/baseline.json` via `check_tamper.py --update`. | 3.5, 6.3 |

### Detalhamento do Padrão Anti-Ciclo e *Lazy Import* (`ARCH-06`)

1. **Zero import circular:** nenhum arquivo `_guards_*.py` importa `guards` no nível de módulo. `_guards_paths.py` define:
   ```python
   def _facade() -> ModuleType | None:
       return sys.modules.get("guards")
   ```
   Consultas a símbolos passíveis de `monkeypatch.setattr(guards, ...)` em testes (`os`, `config`, `_is_windows`, `_worktree_info`, `_safe_secret_settings`, `_is_privileged_target`) resolvem primeiro `getattr(_facade(), name, local_default)`.
2. **Despacho *lazy* em `guards.py`:** `guards.ALL` mantém exatamente as 9 funções de entrada na ordem atual (`secret_in_write`, `sensitive_file`, `privileged_config`, `dangerous_shell`, `data_egress`, `exfil_url`, `subagent_routing`, `git_workflow`, `harness_integrity`) e `guards.CONFIRM` mantém `(pr_confirmation,)`, satisfazendo `check_controls.py` sem alterar `harness/core.toml`.
   - Para eventos `Read` (`event.kind == "read"`), apenas `_guards_paths`, `_guards_secrets` e `_guards_integrity` (quando aplicável) são carregados; `_guards_shell`, `_guards_egress` e `_guards_workflow` permanecem fora de `sys.modules`.
   - Para eventos `Edit`/`Write` (`event.kind == "write"`), `exfil_url` checa padrões Markdown/HTML diretamente (ou via helper leve sem carregar parser shell), enquanto `dangerous_shell`, `data_egress`, `git_workflow` e `pr_confirmation` retornam `None` antes do import de `_guards_shell` / `_guards_egress` / `_guards_workflow`.
   - Para `subagent_routing`, se `event.kind != "subagent"`, retorna `None` imediatamente antes de importar `_guards_workflow`.

### Detalhamento da Cadeia `_load_shell_tokens()` (`ARCH-05`)

Ambos os scripts de pack (`terraform_guard.py` e `check_github_workflows.py`) compartilham a mesma lógica compacta de resolução sem dependência externa:

1. Se `"_shell_tokens"` já estiver em `sys.modules`, retorna `sys.modules["_shell_tokens"]`.
2. Constrói candidatos autorizados `(base_dir, candidate_path)` na ordem:
   - Checkout fonte: `(here.parents[4] / "scripts" / "harness", here.parents[4] / "scripts" / "harness" / "_shell_tokens.py")`.
   - Consumidor `--vendored`: `(here.parents[3] / "runtime", here.parents[3] / "runtime" / "_shell_tokens.py")`.
   - Consumidor **Thin-Repo**: tenta `import kuara.cli`; se disponível, resolve `src_root = kuara.cli.resolve_source_root()` e adiciona `(src_root / "scripts" / "harness", src_root / "scripts" / "harness" / "_shell_tokens.py")`.
3. Para cada par `(base_dir, candidate)`, valida que `candidate.exists()`, `not candidate.is_symlink()` e `candidate.resolve().is_relative_to(base_dir.resolve())`; ao encontrar o primeiro válido, carrega via `importlib.util.spec_from_file_location("_shell_tokens", candidate)`, registra em `sys.modules["_shell_tokens"]` e executa `loader.exec_module(mod)`.
4. Fallback standalone: se nenhum candidato de disco acima existir, tenta `import _shell_tokens` (cobre execuções onde `scripts/harness` já está em `sys.path`).
5. Se ainda assim não resolver, lança `RuntimeError("Could not locate authorized _shell_tokens module")`; em `terraform_guard.py`, o handler *fail-closed* converte a falha em decisão `deny`.

## Modelo de Dados

### `scripts/harness/dialect.py` (`ARCH-02`)

```python
@dataclass(frozen=True, slots=True)
class _TranslationRule:
    pattern: str
    replacement: str
    is_regex: bool = False
    flags: int = 0
```

- `_CLAUDE_PATH_RULES: tuple[_TranslationRule, ...]` — regras ordenadas de tradução de caminhos (`.agents/rules/{security,ai-security,behavior,testing}.md` -> `.claude/rules/core/...`, regras de projeto -> `.claude/rules/project/...`, `.agents/hooks.json` -> `.claude/settings.json`, `.agents/rules/`, `.agents/skills/`, `.agents/agents/`, `.agents/`).
- `_CLAUDE_TOOL_MAP: Mapping[str, str]` (`MappingProxyType`) — mapa canônico `read_file -> Read`, `edit_file -> Edit`, `write_file -> Write`, `run_command -> Bash`, `search_web -> WebSearch`, `manage_task -> Bash`, etc.
- `_CLAUDE_TOOL_POST_RULES: tuple[_TranslationRule, ...]` — normalizações pós-mapa (tratamento contextual de `manage_task` e colapso de duplicatas como `` `Bash` e `Bash` ``).
- `_CLAUDE_IMPLEMENTER_MODEL_RULES` e `_CLAUDE_COMMON_MODEL_RULES: tuple[_TranslationRule, ...]` — mapeamentos de `Gemini Helium (High)`/`Gemini Helium`, `flash_lite`, `flash`, `inherit`.
- `_CLAUDE_SEND_MESSAGE_RULES: tuple[_TranslationRule, ...]` e `_CLAUDE_AGENTS_MD_RULES: tuple[_TranslationRule, ...]`.

### `scripts/harness/_shell_tokens.py` (`ARCH-05`)

```python
@dataclass(frozen=True, slots=True)
class Segment:
    text: str
    piped_in: bool
    conditional: bool = False
```

- `tokenize_words(text: str) -> list[tuple[str, bool]]` retorna pares `(palavra, was_quoted)` para permitir que `check_github_workflows.py` distinga argumentos entre aspas de tokens não citados.

### `scripts/harness/fleet.py` (`ARCH-07b`)

```python
@dataclass(frozen=True, slots=True)
class FleetRepoStatus:
    path: str
    mode: Literal["thin-repo", "vendored", "unmanaged", "source", "error"]
    installed_version: str | None
    kit_version: str
    providers: tuple[str, ...]
    tamper_ok: bool | None
    upgrade_status: Literal["up-to-date", "outdated", "unmanaged", "source-blocked", "error"]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class FleetUpgradeEntry:
    path: str
    mode: str
    applied: bool
    planned_actions: dict[str, int]  # contagem por status de init.Action
    skipped_reason: str | None = None
    error: str | None = None
```

- **Schema de `--manifest`:**
  - TOML: `repos = ["/abs/path/repo-a", "rel/path/repo-b"]` (caminhos relativos resolvidos contra o diretório do manifesto, rejeitando `..` que tente escapar quando inválido ou inexistente).
  - JSON: `{"repos": ["..."]}`.
  - Qualquer outra estrutura ou valor não-string em `repos` produz erro de validação explícito e código de saída `1`.

### `packages/spec-board-mcp/src/ui/` (`ARCH-07a`)

- Preserva integralmente `TabId`, `SpecsSubTab`, `TaskFilter`, `MobileTaskView`, `SpecBoardUiState`, `KeydownEventLike`, `ClipboardLike`, `DomElementLike`, `DomDocumentLike`, `SpecBoardBridge`, `SpecValidationResult`, `NormalizedSyncParticipant` e demais tipos em `types.ts`, reexportados por `shell.ts`.

## Tratamento de Erros

| Componente | Modo de falha | Sinalização e comportamento | Logging / Segurança |
| :--- | :--- | :--- | :--- |
| `dialect.py` | Regra ausente para modelo/ferramenta/caminho em `plugin/` | Falha determinística no teste de cobertura em `test_dialect.py` antes do merge | Sem dados sensíveis; lista apenas identificador não mapeado |
| `_shell_tokens.py` | Aspas desbalanceadas, subshells aninhadas, caracteres de controle | Retorna segmentos/tokens parciais sem lançar exceção (fallback determinístico), preservando avaliação *fail-closed* | Nunca executa o comando analisado |
| `_load_shell_tokens()` | Módulo ausente ou symlink escapando da raiz autorizada | Lança `RuntimeError`; em `terraform_guard.py` produz decisão `deny` (*fail-closed*); em `check_github_workflows.py` retorna exit code `1` | Reporta apenas caminho relativo/motivo genérico, sem vazar env |
| `guards.py` / `hook.py` | Erro inesperado em *lazy import* ou guarda | `hook.py` captura `Exception` no despacho `pre` e emite `{"decision": "deny"}` (Antigravity) ou stderr + exit `2` (Claude) | Nunca vaza segredos, conteúdo de arquivo ou variáveis de ambiente |
| `fleet.py` | Caminho inexistente, não-diretório, symlink quebrado ou manifesto malformado | Registra `mode="error"`, `error=<mensagem>` na entrada correspondente, continua processando os demais repos e retorna exit code `1` | Nunca imprime valores de segredos ou tokens; caminhos normalizados |
| `fleet.py upgrade` | Alvo é `SOURCE_LAYOUT` (checkout do próprio Kûara) ou `unmanaged` | Recusa modificação, marca `skipped_reason` (`source-blocked` / `unmanaged`) e retorna exit code `1` para `source-blocked` | Garante zero escrita no checkout fonte e zero comandos `git` |
| `spec-board-mcp` UI | Payload inválido ou erro de bridge | `validateSpecState` retorna `{ ok: false, error }`; renderização segura via `textContent` / DOM builders | Zero `innerHTML`, zero stack trace sensível na UI |

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Usar tabelas declarativas imutáveis (`tuple[_TranslationRule, ...]` + `MappingProxyType`) em `scripts/harness/dialect.py`. | 2026-12-30 | Elimina cadeias `.replace()` implícitas, preserva `stdlib-only` e permite teste determinístico de cobertura (`ARCH-02`; coordenador/spec). | Parser AST/Markdown completo de terceiros — viola `stdlib-only` e adiciona complexidade desnecessária. |
| D2 | Consolidar parsing shell no módulo plano `scripts/harness/_shell_tokens.py` com resolução em 5 passos (`_load_shell_tokens()`) validando contenção anti-symlink. | 2026-12-30 | Atende simultaneamente checkout fonte, `--vendored`, Thin-Repo e standalone sem subpacotes (`ARCH-05`; coordenador/spec). | Duplicar parser nos packs ou exigir `.harness/runtime/` em Thin-Repo — mantém drift ou quebra Thin-Repo. |
| D3 | Fatiar `guards.py` em 6 módulos planos `_guards_*.py` sob `scripts/harness/` usando helper anti-ciclo `_facade()` via `sys.modules.get("guards")`. | 2026-12-30 | Compatível com `_is_nested_harness_subpackage`, evita import circular e preserva 100% dos monkeypatches de `test_guards.py` (`ARCH-06`; coordenador/spec). | Subpacote `scripts/harness/guards/` — bloqueado por `_is_nested_harness_subpackage` e quebra projeção plana. |
| D4 | Aplicar *lazy import* dentro das funções wrapper de `guards.py` após checagem rápida de `event.kind`, mantendo `guards.ALL` e `guards.CONFIRM` inalterados. | 2026-12-30 | Evita carregar módulos shell/git/egress em eventos `Read`/`Edit`/`Write` sem quebrar `check_controls.py` nem alterar `harness/core.toml` (`ARCH-06`; coordenador/spec). | Trocar `guards.ALL` por lista de strings/registry dinâmico — quebraria `check_controls.py` e exigiria alterar baseline de controles. |
| D5 | Modularizar `packages/spec-board-mcp/src/ui/shell.ts` em 10 arquivos coesos mantendo `dist/` gerado sob demanda (ignorado em `.gitignore:14`). | 2026-12-30 | Reduz acoplamento de `2.975` linhas preservando exports públicos, CSP `default-src 'none'` e aderência a `mcp-catalog.toml` (`ARCH-07a`; coordenador/spec). | Versionar `dist/` no Git — conflita com `.gitignore:14` e gera churn de bundle em diffs. |
| D6 | Implementar `kuara fleet` em `scripts/harness/fleet.py` reutilizando `init.plan`/`init.apply` com `--dry-run` padrão, bloqueio de `SOURCE_LAYOUT` e zero comandos `git`. | 2026-12-30 | Garante paridade de regras de projeção, preservação de arquivos `project-owned` e operação segura multi-repo (`ARCH-07b`; coordenador/spec). | Reimplementar cópia de arquivos em `fleet.py` ou rodar `git commit`/`push` — duplicaria lógica crítica de `init.py` e violaria menor agência (`ASI02`). |
| D7 | Agrupar todas as edições sob governança humana (`cli.py`, `src/kuara/cli.py`, `harness/baseline.json`) em uma única fatia `- _Executor: humano_` e registrar tudo no `ADR-0006`. | 2026-12-30 | Respeita `ADR-0009` e `ASI03` (agente não altera raiz de recuperação nem baseline anti-tamper), mantendo uma única parada humana (`Req. 6.1–6.3`; coordenador/spec). | Múltiplas interrupções humanas por frente ou edição direta pelo agente — viola governança do harness ou fragmenta revisão. |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM01 / ASI01 — Injeção de prompt e desvio de objetivo | Comandos shell ofuscados, subshells `$(...)`/backticks ou aspas desbalanceadas tentando burlar guardas em `guards.py` ou `terraform_guard.py`; conteúdo malicioso em manifests/specs renderizados no `spec-board-mcp` | `_shell_tokens.py` extrai subshells e tokeniza sem falhar em aspas desbalanceadas (*fail-closed*); `spec-board-mcp` renderiza apenas via `textContent` (zero `innerHTML`) sob CSP `default-src 'none'` | `tests/harness/test_shell_tokens.py`, `tests/harness/test_guards.py`, `tests/harness/test_terraform_pack.py`, `node packages/spec-board-mcp/scripts/verify.mjs`, `check_untrusted.py` |
| LLM02 / EchoLeak — Vazamento de segredos ou PII | `fleet.py` expondo tokens/conteúdo de arquivos em logs/relatórios; regressão em `secret_in_write`, `sensitive_file`, `data_egress` ou `exfil_url` durante o fatiamento de `guards.py` | `fleet.py` inspeciona apenas metadados do harness e nunca imprime segredos; `guards.ALL` mantém as 9 guardas de bloqueio na ordem exata com cobertura total de regressão | `tests/harness/test_guards.py`, `tests/harness/test_fleet.py`, `check_secrets.py`, `check_controls.py` |
| LLM05 — Saída do modelo / entrada externa não confiável | Caminhos maliciosos em `--repos`/`--manifest`/`--root` no `fleet.py`; symlinks apontando para fora da raiz autorizada no `_load_shell_tokens()` ou `fleet.py` | Validação estrita de fronteira (existência, diretório, contenção via `resolve().is_relative_to(...)`, rejeição de symlink externo); zero `shell=True`, zero `eval`/`exec` | `tests/harness/test_fleet.py`, `tests/harness/test_shell_tokens.py`, `check_code_risks.py` |
| ASI02 — Uso indevido de ferramentas e menor agência | `kuara fleet upgrade` sobrescrevendo arquivos `project-owned`, executando `git push`/`reset --hard`/`clean` ou modificando o checkout fonte do Kûara | `--dry-run` é o padrão; `--apply` exige flag explícita, reutiliza `init.plan`/`init.apply` (`project-owned` nunca sobrescritos), bloqueia `config.SOURCE_LAYOUT` e nunca invoca `git` | `tests/harness/test_fleet.py`, `tests/harness/test_init.py` |
| ASI03 — Abuso de identidade e privilégio / adulteração do harness | Novos módulos planos `scripts/harness/_*.py` fora do perímetro anti-tamper ou agente editando `cli.py`/`src/kuara/cli.py`/`baseline.json` | Todos os `_*.py` entram em `_PROTECTED_FILENAMES` (`cli.py`), `guards.harness_integrity` (`_RUNTIME_PREFIXES`) e `harness/baseline.json` via fatia humana única (`- _Executor: humano_`); `state_dir` de `fleet.py` criado com `mode=0o700` | `check_tamper.py`, `check_controls.py`, `tests/harness/test_guards.py`, `tests/harness/test_fleet.py` |
| MCP03 / MCP09 — Envenenamento ou servidor MCP não aprovado | Drift entre bundle `packages/spec-board-mcp/dist/` e `harness/mcp-catalog.toml` após refatoração de `shell.ts` | `harness/mcp-catalog.toml` mantém `pinned_artifact = "packages/spec-board-mcp@0.1.0"`, snippets para `dist/server.mjs` e `read_only_enforced = true`, validados por `verify.mjs` e `test_mcp_catalog.py` | `node packages/spec-board-mcp/scripts/verify.mjs`, `tests/harness/test_mcp_catalog.py` |
| XSS / Violação de CSP (clássico Web) | Refatoração de `packages/spec-board-mcp/src/ui/shell.ts` reintroduzindo `innerHTML`, `outerHTML`, `eval` ou `new Function` | Builders DOM tipados em `dom.ts` usando exclusivamente `createElement`/`textContent`/`setAttribute`; verificação automatizada no build e nos testes | `node packages/spec-board-mcp/scripts/verify.mjs` |

Considerado e não coberto: **LLM08 (RAG/Vetores)** e **LLM10 (consumo ilimitado de tokens em API de LLM)** — esta onda não introduz pipelines RAG, índices vetoriais nem chamadas de rede a APIs de LLM em tempo de execução.

## Estratégia de Testes

Todos os testes são determinísticos, isolados em `tmp_path`, sem rede real, sem relógio real, sem `sleep` e sem `skip`.

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| 1.1 | Unitário | `tests/harness/test_dialect.py::test_claude_translation_tables_are_immutable_and_declarative` | Verifica imutabilidade (`tuple`/`MappingProxyType`) e aplicação via `_apply_translation_rules` |
| 1.2 | Unitário / Regressão | `tests/harness/test_dialect.py` e `tests/harness/test_init.py` | Suíte completa existente sem regressões nem resíduos do dialeto de origem |
| 1.3 | Unitário (Cobertura) | `tests/harness/test_dialect.py::test_claude_translation_covers_all_known_antigravity_symbols` | Inspeciona `_AG_TIER_MODELS`, `_AG_SUBAGENT_MODELS`, `_AG_SUBAGENT_TOOLS`, `_CLAUDE_TOOL_MAP` e caminhos reais em `plugin/` |
| 1.4 | Estático / Gate | `uv run pyright` + `check_structure.py` | `pyright --strict` com 0 erros e verificação `stdlib-only` |
| 2.1 | Unitário | `tests/harness/test_shell_tokens.py::test_split_tokenize_extract_and_unwrap` | Cobre `;`, `&&`, `||`, `|`, `&`, `\n`, aspas, escapes, `$(...)`, backticks, `tokenize_words`, `unwrap_wrapper` |
| 2.2 | Unitário / Estático | `tests/harness/test_shell_tokens.py::test_consumers_reuse_shared_module_without_duplicates` | Confirma que `_guards_shell.py`, `terraform_guard.py` e `check_github_workflows.py` importam `_shell_tokens` sem parsers duplicados |
| 2.3 | Integração local | `tests/harness/test_shell_tokens.py::test_pack_scripts_resolve_shell_tokens_in_all_four_contexts` | Simula (a) checkout fonte, (b) `--vendored`, (c) Thin-Repo via `kuara.cli.resolve_source_root()`, (d) standalone/`spec_from_file_location` e rejeição de symlink externo |
| 2.4 | Unitário (Borda) | `tests/harness/test_shell_tokens.py::test_unbalanced_quotes_and_nested_subshells_never_raise` | Garante retorno determinístico sem exceção para avaliação *fail-closed* |
| 3.1 | Estático / Estrutural | `tests/harness/test_guards.py::test_guard_modules_are_flat_under_scripts_harness` | Confirma existência de `_guards_*.py` planos e zero subdiretórios sob `scripts/harness/` |
| 3.2 | Unitário / Regressão | `tests/harness/test_guards.py` (suíte completa) | Valida preservação de `ALL`, `CONFIRM`, exports e todos os monkeypatches via `_facade()` |
| 3.3 | Unitário / Integração local | `tests/harness/test_hook.py::test_read_and_write_events_lazy_load_guards` + `test_check_controls.py` | Executa `hook.py` em subprocesso ou ambiente limpo de `sys.modules` comprovando que `Read`/`Write` não carregam `_guards_shell`, `_guards_egress` ou `_guards_workflow` |
| 3.4 | Estático (AST) | `tests/harness/test_guards.py::test_cyclomatic_complexity_within_limit` | Calcula CC via `ast` para `payload.py::parse` e funções-alvo em `_guards_*.py`, exigindo `CC <= 20` |
| 3.5 | Gate / Segurança | `check_tamper.py` + `tests/harness/test_guards.py::test_new_runtime_modules_are_protected` | Verifica presença de todos os `_*.py` em `harness/baseline.json`, `_RUNTIME_PREFIXES` e `_PROTECTED_FILENAMES` (após fatia humana) |
| 4.1 | Unitário (Node) | `packages/spec-board-mcp/test/*.test.mjs` via `node packages/spec-board-mcp/scripts/verify.mjs` | Valida todos os exports públicos de `src/ui/shell.ts` |
| 4.2 | Estático / Segurança | `packages/spec-board-mcp/scripts/verify.mjs` | Confirma zero `innerHTML`/`outerHTML`/`eval`/`new Function` em `src/ui/` e `dist/app.html` e CSP `default-src 'none'` |
| 4.3 | Integração local / Gate | `node packages/spec-board-mcp/scripts/verify.mjs` + `uv run pytest tests/harness/test_mcp_catalog.py` | Confirma `tsc --noEmit`, `build.mjs`, `node --test`, `smoke.mjs` e coerência com `harness/mcp-catalog.toml` |
| 5.1 | Unitário / Integração local | `tests/harness/test_fleet.py::test_fleet_status_sources_and_json_output` | Cobre `--repos`, `--manifest` (TOML/JSON), `--root`, modos `thin-repo`/`vendored`/`unmanaged`, tabela e `--json` |
| 5.2 | Unitário / Integração local | `tests/harness/test_fleet.py::test_fleet_upgrade_dry_run_is_default_and_readonly` | Compara snapshot de hashes antes/depois comprovando zero escrita sem `--apply` |
| 5.3 | Integração local | `tests/harness/test_fleet.py::test_fleet_upgrade_apply_preserves_project_owned_and_blocks_source` | Verifica preservação de `project-owned`, respeito a modo/provedores, bloqueio de `SOURCE_LAYOUT` e zero chamadas a `git` |
| 5.4 | Unitário (Erros) | `tests/harness/test_fleet.py::test_fleet_invalid_paths_continue_and_return_nonzero` | Caminho inexistente, arquivo não-diretório e symlink quebrado reportam erro sem abortar repos válidos e retornam exit `!= 0` |
| 5.5 | Unitário (Segurança) | `tests/harness/test_fleet.py::test_fleet_state_dir_mode_0700` | Verifica criação de `state_dir` com permissão `0o700` em POSIX e validação de não-symlink |
| 5.6 | Integração local (pós-humana) | `tests/harness/test_packaging_cli.py::test_kuara_fleet_dispatch` | Valida despacho `kuara fleet --help` e `kuara fleet status` via `src/kuara/cli.py` |
| 6.1 | Estrutural | Verificação de `docs/adr/0006-*.md` + `check_structure.py` | Confirma ADR presente e bem formado |
| 6.2 | Gate | `uv run python scripts/harness/verify.py --group harness` (`changelog-version-sync`) + `test_check_structure.py` | Confirma os 12 arquivos sincronizados em `0.4.0` |
| 6.3 | Validação de Spec | `uv run python scripts/harness/validate_spec.py --all` | Confirma fatia humana única (`- _Executor: humano_`), dependências só para trás e sem mistura de executor |
| 6.4 | Gate Completo | `uv run python scripts/harness/verify.py` | Exige `ALL GATES PASSED` com exit `0` após a fatia humana consolidada |
| 6.5 | Auditoria Independente | `code-reviewer` + `security-auditor` em contexto isolado | Ambos emitem `VEREDITO: PASS` sobre o diff completo |
