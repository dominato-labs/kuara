# Design: Gate Diferencial py-code-hygiene e Regra do Escoteiro Local

## Visão Geral

Este design atende aos requisitos `1.1`–`5.4` da issue `dominato-labs/kuara#11` em duas frentes complementares e 100% disjuntas da issue `#10` em paralelo:

1. **Gate diferencial AST `py-code-hygiene`** (`harness/packs/python/scripts/check_python_hygiene.py`), `100% stdlib-only` (`Python >= 3.11`, zero imports de `scripts/harness/`), registrado em `harness/packs/python/pack.toml` com `fast = true`, `group = "stack"`, `timeout = 120` e `requires_glob = "**/*.py"`. Opera em modo ratchet diferencial por padrão (comparando AST da referência base vs. `HEAD`/working tree via `git diff -U0`), oferece modo `--all` e emite relatório JSON compatível com `parse_sensor_report` de `scripts/harness/health_metrics.py` via `--emit-sensor-report <path>`.
2. **Regra do Escoteiro Local** documentada de forma consistente em `plugin/rules/behavior.md`, `plugin/agents/implementer.md`, `plugin/agents/code-reviewer.md`, `plugin/skills/review/SKILL.md` e `harness/packs/python/rules/python.md`, acompanhada da atualização de `docs/CATALOG.md` e dos testes de contrato (`tests/harness/test_profiles.py`, `tests/harness/test_pack_python.py`, `tests/harness/test_check_structure.py`) e da nova suíte determinística offline `tests/harness/test_check_python_hygiene.py`.

Nenhum arquivo protegido pela tamper baseline (`harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`) nem arquivos-ímã da onda paralela (`contracts/`, `harness.toml`, `CHANGELOG.md`) são tocados.

## Arquitetura

```mermaid
flowchart LR
  CLI["check_python_hygiene.py (CLI stdlib-only)"] --> Root["find_root(Path.cwd())"]
  Root --> Mode{"--all ou caminhos?"}
  Mode -->|Ratchet padrao| GitDiff["git merge-base + git diff -U0 + untracked"]
  Mode -->|--all| Walk["Descoberta .py de producao"]
  GitDiff --> Filter["Filtro producao (exclui tests, migrations, .harness/.agents/.claude)"]
  Walk --> Filter
  Filter --> AST["Parser AST + tokenize (base vs atual)"]
  AST --> Rules["6 Regras AST + escape markers (>= 10 chars)"]
  Rules --> Out["stdout: caminho:linha: [regra] detalhe (exit 0/1/2)"]
  Rules -->|--emit-sensor-report| Report["JSON SensorReport (<= 1 MiB) -> health_metrics.py"]
```

### Topologia de Arquivos Afetados

| Arquivo | Ação | Responsabilidade |
| :--- | :--- | :--- |
| `harness/packs/python/scripts/check_python_hygiene.py` | Criar | Gate AST diferencial `stdlib-only` com 6 regras, ratchet Git, `--all` e `--emit-sensor-report`. |
| `harness/packs/python/pack.toml` | Editar | Registrar gate `py-code-hygiene` (`group = "stack"`, `fast = true`, `timeout = 120`, `requires_glob = "**/*.py"`). |
| `harness/packs/python/rules/python.md` | Editar | Documentar Regra do Escoteiro Local, marcadores `# type-escape:` / `# lazy-import:` e `py-code-hygiene` na tabela de gates. |
| `plugin/rules/behavior.md` | Editar | Incluir Regra do Escoteiro Local na seção `## 2. Simplicidade e Mudança Cirúrgica`. |
| `plugin/agents/implementer.md` | Editar | Instruir extração em submódulo/helper coeso (`> 500` LOC ou `> 80` LOC / `> 8` args) e proibir protocolos privados duplicados / lazy imports de ciclo. |
| `plugin/agents/code-reviewer.md` | Editar | Orientar revisão a não classificar extração coesa da Regra do Escoteiro Local como extrapolação de escopo; sinalizar protocolos privados duplicados e lazy imports de ciclo. |
| `plugin/skills/review/SKILL.md` | Editar | Refletir a Regra do Escoteiro Local no Passo 3 mantendo `SKILL.md <= 5.000` bytes LF. |
| `docs/CATALOG.md` | Editar | Atualizar linha do pack `python` com os `10` gates (incluindo `py-code-hygiene`). |
| `tests/harness/test_check_python_hygiene.py` | Criar | Suíte determinística offline com repositórios Git sintéticos em `tmp_path` cobrindo todas as 6 regras, ratchet, `--all` e `--emit-sensor-report`. |
| `tests/harness/test_profiles.py`, `tests/harness/test_pack_python.py`, `tests/harness/test_check_structure.py` | Editar | Atualizar contadores e listas de `9 -> 10` gates do pack `python`. |

## Componentes e Contratos

| Componente | Interface pública (assinatura, entradas, saídas, erros) | Requisitos |
| :--- | :--- | :--- |
| `find_root` | `find_root(start: Path \| None = None) -> Path`: sobe de `(start or Path.cwd()).resolve()` procurando `.harness/config.toml`, `harness.toml` ou `.git`. Fallback: `origin`. | 1.3 |
| `is_production_py` | `is_production_py(rel_posix: str) -> bool`: aceita apenas `.py`, rejeita `tests/**`, `test/**`, `**/tests/**`, `**/test/**`, `**/test_*.py`, `**/*_test.py`, `**/migrations/versions/*.py`, `.harness/**`, `.agents/**`, `.claude/**` e `EXCLUDED_DIRS`. | 1.4 |
| `resolve_base_ref` | `resolve_base_ref(root: Path, base_ref: str \| None) -> str \| None`: valida `--base-ref` contra `SAFE_GIT_REF_RE`, executa `git merge-base` ou detecta base (`origin/main`, `main`, `origin/master`, `master`, fallback `HEAD`). Retorna `None` se fora de repo Git ou sem commits (exit `0` no modo ratchet); levanta `HygieneError` (exit `2`) se `--base-ref` explícito for inválido. | 2.1, 2.2, 2.5 |
| `collect_diff_targets` | `collect_diff_targets(root: Path, base_sha: str) -> dict[str, DiffTarget]`: executa `git -c core.fsmonitor=false -c core.quotepath=false diff -U0 --no-ext-diff --no-textconv --no-color --diff-filter=AMR <base_sha>` (com mapeamento `old_path -> new_path` via `--name-status -z` para renomeações) + `git ls-files --others --exclude-standard -- "*.py"` e mapeia cada `.py` de produção para suas linhas novas/modificadas (`None` para arquivos novos/untracked) e o `base_rel_posix` correspondente para `git show <base_sha>:<base_rel_posix>`. | 2.1, 2.2 |
| `analyze_source` | `analyze_source(rel_posix: str, current_src: str, *, base_src: str \| None, changed_lines: frozenset[int] \| None, internal_roots: frozenset[str]) -> AnalysisResult`: aplica as 6 regras AST (cobrindo `FunctionDef` e `AsyncFunctionDef`, qualname hierárquico e ignorando stubs `@overload`) + leitura de marcadores via `tokenize` (linha `L` ou `L - 1`), retornando violações ordenadas `(line, rule)` sem ecoar código/comentários livres e contagem de marcadores de escape válidos (`exceptions`). | 3.1–3.6 |
| `write_sensor_report` | `write_sensor_report(path: Path, violations: Sequence[Violation], exceptions: int) -> None`: recusa symlink no destino, valida `<= 1 MiB` antes de gravar e escreve atomicamente (`tempfile.mkstemp(dir=out.parent)` + `os.chmod(..., 0o644)` + `os.replace`) JSON UTF-8 com exatamente `{"by_rule": {...}, "exceptions": int, "source": "py-code-hygiene"}`. | 2.4 |
| `main` | `main(argv: Sequence[str] \| None = None) -> int`: flags `--base-ref <ref>`, `--all`, `--emit-sensor-report <path>` e `paths` posicionais opcionais. Exit `0` (limpo), `1` (violações), `2` (erro de uso, path traversal, ref inválida ou sintaxe/Git irrecuperável). | 1.1, 2.1–2.5 |

## Modelo de Dados

### 1. Estruturas internas (`dataclasses(frozen=True, slots=True)`)

- `Violation(path: str, line: int, rule: str, detail: str)` com `render() -> str` no formato `f"{self.path}:{self.line}: [{self.rule}] {self.detail}"`.
- `FunctionMetrics(qualname: str, lineno: int, end_lineno: int, cc: int, nested_defs: int, arg_count: int, signature_lines: frozenset[int])`.
- `AnalysisResult(violations: tuple[Violation, ...], valid_escapes: int)`.

### 2. Regras AST e Critérios Exatos

| ID da Regra | Gatilho AST | Escopo no Ratchet | Escape Aceito (`>= 10` chars) |
| :--- | :--- | :--- | :--- |
| `unjustified-cast` | Chamada a `typing.cast` / `typing_extensions.cast` (com resolução de aliases de importação no módulo) em `FunctionDef`/`AsyncFunctionDef`/módulo sem `isinstance(...)` prévio no mesmo escopo. | Linha do `cast` em `changed_lines`. | `# type-escape: <motivo>` (linha `L` ou `L-1`) |
| `opaque-dict-boundary` | Função/método público (`FunctionDef`/`AsyncFunctionDef`, não iniciado por `_`, exceto dunders) com parâmetro ou retorno anotado como `dict[str, object]`, `Dict[str, object]`, `Mapping[str, object]`, `MutableMapping[str, object]`, `dict[object, object]` ou `Mapping[object, object]` (inclusive aninhados em `Optional`/`Union`/`| None` e *forward references* em string literal). | Função nova ou linha da assinatura em `changed_lines`. | `# type-escape: <motivo>` (linha `L` ou `L-1`) |
| `cycle-hiding-import` | `Import` / `ImportFrom` de módulo interno (relativo ou raiz presente na árvore do repo/`src/`, excluindo `sys.stdlib_module_names`) dentro de `FunctionDef`/`AsyncFunctionDef`, fora de `if TYPE_CHECKING:` / `if typing.TYPE_CHECKING:` (inclusive aliases). | Linha do import em `changed_lines`. | `# lazy-import: <motivo>` (linha `L` ou `L-1`) |
| `function-complexity-ratchet` | `CC > 25` ou `nested_defs > 5` em `FunctionDef`/`AsyncFunctionDef` (indexados por qualname hierárquico `Classe.metodo` / `fn.<locals>.inner`, ignorando stubs `@overload`). `CC = 1 +` (`If`, `For`, `AsyncFor`, `While`, `ExceptHandler`, `IfExp`, `match_case`, `comprehension.ifs`, `len(BoolOp.values) - 1`), sem somar sub-nós de `def`/`class` aninhados. | Função nova acima do limiar, ou função existente acima do limiar com `CC_now > CC_base` ou `nested_defs_now > nested_defs_base`. | Nenhum (extrair helper coeso). |
| `function-args-ratchet` | `arg_count > 10` em `FunctionDef`/`AsyncFunctionDef` (soma de `posonlyargs`, `args`, `kwonlyargs`, `*args`, `**kwargs`, excluindo `self`/`cls` em método de classe, ignorando stubs `@overload`). | Função nova com `> 10` args, ou função existente com `> 10` args e `args_now > args_base`. | Nenhum (agrupar em dataclass/config). |
| `private-port-protocol` | `ClassDef` com nome iniciado por `_` (não dunder) herdando de `Protocol` (`Protocol`, `typing.Protocol`, `typing_extensions.Protocol`, inclusive genérico `Protocol[...]`) ou terminando em `Port`/`Repository`. | `ClassDef` nova (ausente na base). | `# type-escape: <motivo>` (linha `L` ou `L-1`) |

### 3. Esquema JSON de `--emit-sensor-report`

```json
{
  "by_rule": {
    "unjustified-cast": 1
  },
  "exceptions": 2,
  "source": "py-code-hygiene"
}
```

- Chaves exatas: `{"source", "by_rule", "exceptions"}` (compatível com `SENSOR_REPORT_KEYS` em `scripts/harness/health_metrics.py`).
- `source`: constante `"py-code-hygiene"` (casa com `SAFE_SOURCE_ID_RE`).
- `by_rule`: apenas regras com contagem inteira `> 0` (chaves em kebab-case casando com `SAFE_RULE_ID_RE`).
- `exceptions`: contagem inteira não negativa de marcadores `# type-escape:` e `# lazy-import:` válidos (`len(reason.strip()) >= 10`) encontrados nos arquivos analisados.

## Tratamento de Erros

- `--base-ref` com formato inseguro (ex.: começando com `-`, contendo espaços ou caracteres de controle) ou inexistente no Git: mensagem acionável em `stderr` e `exit 2`.
- Caminho posicional ou `--emit-sensor-report` relativo escapando de `root` (via `..` ou symlink): rejeitado com `exit 2`.
- Arquivo `.py` com `SyntaxError` ou `UnicodeDecodeError` durante análise: reportado com `caminho:linha` em `stderr` e `exit 2` (*fail-closed*).
- Arquivo `.py` maior que `MAX_SOURCE_BYTES` (`2 MiB`): rejeitado com erro explícito (`exit 2`) para evitar consumo excessivo de memória/CPU.
- Execução `git` excedendo `30 s` (`TimeoutExpired`) ou binário `git` ausente quando `--base-ref` foi explicitamente solicitado: `exit 2` com mensagem clara. Sem `--base-ref` e fora de repositório Git (ou sem commits): `exit 0` (sem diff comparável).

## Decisões de Design

| ID | Data | Decisão | Motivo | Alternativa Descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2026-12-31 | Script `check_python_hygiene.py` 100% autocontido em `harness/packs/python/scripts/`, sem importar `scripts/harness/`. | Cumpre `test_security_fitness.py` e portabilidade entre `SOURCE_LAYOUT`, `Thin-Repo` e `--vendored`. | Reutilizar utilitários de `scripts/harness/` (quebraria isolamento de pack). |
| D2 | 2026-12-31 | Ratchet padrão via `git diff -U0 <base_sha>` + `git ls-files --others` e leitura da base via `git show <base_sha>:<path>`. | Cobre alterações commitadas na branch, staged, unstaged e arquivos novos *untracked* sem alterar o working tree nem exigir `stash`. | Comparar apenas `HEAD~1..HEAD` (perderia alterações no working tree e commits anteriores da branch). |
| D3 | 2026-12-31 | Cálculo de CC ignora sub-nós de `FunctionDef`/`AsyncFunctionDef`/`ClassDef` aninhados ao contabilizar o CC da função externa. | Evita dupla contagem entre função externa e nested helpers (já controlados por `nested_defs > 5`). | Somar AST inteiro recursivamente incluindo funções aninhadas (penalizaria injustamente closures legítimas). |
| D4 | 2026-12-31 | Detecção de módulos internos em `cycle-hiding-import` via imports relativos (`level > 0`) + nomes de pacotes/módulos de topo presentes na raiz e em `src/` (excluindo `sys.stdlib_module_names`). | 100% determinístico offline sem executar código nem depender de `sys.path` do ambiente. | Resolver imports dinamicamente com `importlib.util.find_spec` (risco de efeitos colaterais e dependência de virtualenv). |
| D5 | 2026-12-31 | `by_rule` do sensor report inclui apenas regras com contagem `> 0`, e `exceptions` conta marcadores `# type-escape:` / `# lazy-import:` válidos (`>= 10` chars). | Alinha-se ao padrão de `parse_sensor_report` e `test_health_metrics.py`, permitindo rastrear dívida suprimida no Code Gardening. | Emitir todas as 6 chaves zeradas ou omitir contagem de escapes. |
| D6 | 2026-12-31 | Não criar novo ADR nesta branch paralela. | A mudança adiciona um gate no pack `python` sem alterar arquitetura core, hooks ou `harness/baseline.json`, e evita colisão numérica com `ADR-0010` planejado pela `#10` em paralelo. Caso o humano deseje ADR dedicado, pode ser registrado como `ADR-0011` após integração da `#10`. | Criar `ADR-0010` nesta branch (conflito certo com `#10`). |

## Segurança

Modelo de ameaças OWASP LLM / ASI / MCP e segurança de código para `check_python_hygiene.py` e edições em `plugin/`:

| Ameaça | Controle | Gate / Teste que Verifica |
| :--- | :--- | :--- |
| **LLM01 / ASI01** (Injeção de prompt em comentários ou código-fonte analisado) | Análise puramente estática via `ast.parse` e `tokenize.generate_tokens`; saída em `stdout` e no JSON nunca ecoa texto livre de comentários (`# type-escape:` / `# lazy-import:`), docstrings ou trechos de código-fonte — apenas `rel_posix:line`, `rule_id` e métricas numéricas. | `test_security_fitness.py` (sem `eval`/`exec`/`compile`) + `check_untrusted.py` + `test_check_python_hygiene.py`. |
| **LLM05 / CWE-78** (Command Injection via `--base-ref` ou nomes de arquivo no `git`) | `subprocess.run` exclusivamente com lista `argv`, `shell=False`, `timeout=30`, `-c core.fsmonitor=false -c core.quotepath=false`, `--no-ext-diff --no-textconv --no-color`, separador `--`, e validação de `--base-ref` por regex estrita (`SAFE_GIT_REF_RE`, proibindo `-` inicial). | `test_security_fitness.py` + `test_check_python_hygiene.py` (teste de rejeição de `--base-ref` malicioso com exit `2`). |
| **CWE-22** (Path Traversal e Symlink Escape em caminhos CLI e `--emit-sensor-report`) | Resolução canônica via `Path.resolve()` e checagem `relative_to(root_resolved)` para caminhos relativos/posicionais; `--emit-sensor-report` recusa symlink no destino, valida `<= 1 MiB` antes de gravar e escreve atomicamente (`tempfile.mkstemp(dir=out.parent)` + `os.chmod(0o644)` + `os.replace`). | `test_check_python_hygiene.py` (teste de path traversal, symlink escape e escrita atômica). |
| **LLM02 / EchoLeak** (Vazamento de segredos, PII ou caminhos locais absolutos) | Saída CLI e `--emit-sensor-report` emitem apenas caminhos POSIX relativos, números de linha e códigos de regra; script nunca lê `.env` nem faz chamadas de rede. | `check_secrets.py` + `test_check_python_hygiene.py` (validação de payload JSON). |
| **LLM10** (Consumo ilimitado / DoS via arquivo gigante ou subprocesso travado) | `timeout=30` em toda invocação `git`, limite `MAX_SOURCE_BYTES = 2 MiB` por arquivo analisado e verificação `<= 1 MiB` no JSON emitido. | `test_check_python_hygiene.py` (verificação de limites e determinismo sem `sleep`). |
| **ASI02 / ASI03** (Alteração de controles do harness ou privilégio excessivo) | Zero edição em `harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`; script 100% stdlib-only. | `check_tamper.py` + `check_controls.py` + `test_security_fitness.py`. |
| **MCP03 / MCP09 / MCP10** (Envenenamento / Shadow MCP / Over-sharing) | Nenhum servidor MCP novo é configurado ou referenciado pela mudança. | `check_structure.py` (verifica ausência de `mcp_config.json` no plugin). |

**Ameaças consideradas e não cobertas:**
- **LLM08 (RAG/Vetores):** não se aplica, pois o gate não utiliza embeddings, índices vetoriais ou recuperação RAG.
- **Execução dinâmica de plugins/ast de terceiros:** mitigada por design (`stdlib-only`), sem carregamento dinâmico de módulos do repositório analisado.

## Estratégia de Testes

| Critério de Aceite | Teste Planejado |
| :--- | :--- |
| 1.1, 1.2, 1.3 | `test_pack_python.py` (10 gates + `stdlib-only` em `check_python_hygiene.py`), `test_profiles.py` (`EXPECTED_GATES`, `FAST_GATES`), `test_check_python_hygiene.py::test_find_root_layouts` (`SOURCE_LAYOUT`, `.harness/config.toml`, `.git`). |
| 1.4 | `test_check_python_hygiene.py::test_excludes_tests_migrations_and_harness_dirs`. |
| 1.5 | `git diff --stat` + `check_tamper.py` + `check_controls.py`. |
| 2.1, 2.2 | `test_check_python_hygiene.py::test_ratchet_clean_tree_exits_zero` e `test_ratchet_base_ref_and_untracked`. |
| 2.3 | `test_check_python_hygiene.py::test_all_mode_scans_entire_production_tree`. |
| 2.4 | `test_check_python_hygiene.py::test_emit_sensor_report_compatible_with_health_metrics` (validado com `health_metrics.parse_sensor_report`). |
| 2.5 | `test_check_python_hygiene.py::test_cli_errors_exit_2_invalid_ref_and_path_traversal`. |
| 3.1 | `test_check_python_hygiene.py::test_rule_unjustified_cast` (com e sem `isinstance`, com `# type-escape:` válido e `< 10` chars). |
| 3.2 | `test_check_python_hygiene.py::test_rule_opaque_dict_boundary` (todos os 4 tipos, método público vs privado, escape válido vs curto). |
| 3.3 | `test_check_python_hygiene.py::test_rule_cycle_hiding_import` (interno vs stdlib, `if TYPE_CHECKING:`, `# lazy-import:` válido vs curto). |
| 3.4 | `test_check_python_hygiene.py::test_rule_function_complexity_ratchet` (nova `> 25` / `nested_defs > 5` falha; legada `> 25` intocada ou igual passa; legada agravada falha). |
| 3.5 | `test_check_python_hygiene.py::test_rule_function_args_ratchet` (nova `> 10` excluindo `self`/`cls` falha; legada `> 10` igual passa; legada agravada falha). |
| 3.6 | `test_check_python_hygiene.py::test_rule_private_port_protocol` (`_Foo(Protocol)`, `_BarPort`, `_BazRepository`, escape válido vs curto). |
| 4.1, 4.2, 4.3, 4.4 | `test_check_structure.py` (10 gates em `docs/CATALOG.md`, limites de bytes/LF em `review/SKILL.md` e regras) + `test_check_python_hygiene.py::test_scout_rule_present_in_plugin_and_pack_docs`. |
| 5.1, 5.2, 5.3, 5.4 | `uv run python scripts/harness/verify.py` completo (`ALL GATES PASSED`). |
