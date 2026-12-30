# ADR-0006: Refatoração Arquitetural, Consolidação Shell, UI Modular e Governança de Frota (Onda P1-B)

- Date: 2026-12-30
- Status: Accepted

## Context

Após a entrega de distribuição em marketplaces, modo Thin-Repo e fonte canônica única na Onda P1-A (`ADR-0005`, `0.3.0`), a Onda P1-B (`specs/wave-p1b-arch-refactor-fleet/`, bump `0.3.0 -> 0.4.0`) endereça cinco frentes de refatoração estrutural e operação multi-repositório mantendo integralmente o runtime `stdlib-only` (`[project] dependencies = []`, `[build-system] requires = []`), as `52` skills em PT-BR, os `16` packs, as `10` guardas *fail-closed* e os `4` hooks nos provedores **Google Antigravity** e **Claude Code**:

1. **Tradução implícita de dialetos (`ARCH-02`):** `scripts/harness/dialect.py` aplicava cadeias `.replace()` implícitas para adaptar caminhos, ferramentas, modelos/tiers e diretivas entre Antigravity e Claude Code, sem cobertura validada por teste determinístico sobre todos os símbolos conhecidos em `plugin/`.
2. **Duplicação de parsing shell (`ARCH-05`):** lógica de segmentação e tokenização shell estava duplicada entre `scripts/harness/guards.py`, `harness/packs/terraform/scripts/terraform_guard.py` e `harness/packs/github/scripts/check_github_workflows.py`, exigindo resolução uniforme nos quatro contextos de execução (checkout fonte, consumidor `--vendored`, consumidor **Thin-Repo** e execução standalone).
3. **Acoplamento, complexidade e carregamento ansioso em `guards.py` e `payload.py` (`ARCH-06`):** `scripts/harness/guards.py` concentrava cerca de `4.100` linhas em um único arquivo, carregando análise shell/git/egress mesmo em eventos `Read`/`Edit`/`Write` puros, enquanto `scripts/harness/payload.py::parse` e funções internas das guardas superavam o limiar de complexidade ciclomática `<= 20`.
4. **Monolito de UI no `spec-board-mcp` (`ARCH-07a`):** `packages/spec-board-mcp/src/ui/shell.ts` reunia `2.975` linhas em um único módulo, aumentando o acoplamento da interface web do servidor MCP.
5. **Ausência de auditoria e atualização em lote (`ARCH-07b`):** faltava um comando nativo `kuara fleet` para inspecionar e atualizar múltiplos repositórios consumidores (`thin-repo` e `vendored`) com segurança e preservação de arquivos `project-owned`.

Como esta onda cria novos módulos planos sob `scripts/harness/` (`_shell_tokens.py`, `_guards_paths.py`, `_guards_shell.py`, `_guards_secrets.py`, `_guards_egress.py`, `_guards_integrity.py`, `_guards_workflow.py` e `fleet.py`) e requer atualização de `scripts/harness/cli.py`, `src/kuara/cli.py` e `harness/baseline.json`, esta decisão formaliza a arquitetura, as alternativas descartadas, os controles de segurança e a fatia humana consolidada.

## Decision

1. **`D1` — Tabelas semânticas declarativas imutáveis em `scripts/harness/dialect.py` (`ARCH-02`):**
   - Substituir as cadeias `.replace()` de `_adapt_claude_paths`, `_adapt_claude_tools`, `ClaudeDialect.transform_agent` e `ClaudeDialect.transform_skill_markdown` por `_TranslationRule`, `_apply_translation_rules` e tabelas imutáveis (`_CLAUDE_PATH_RULES`, `_CLAUDE_TOOL_MAP` via `MappingProxyType`, `_CLAUDE_TOOL_POST_RULES`, `_CLAUDE_IMPLEMENTER_MODEL_RULES`, `_CLAUDE_COMMON_MODEL_RULES`, `_CLAUDE_SEND_MESSAGE_RULES`, `_CLAUDE_AGENTS_MD_RULES`).
   - Validar em `tests/harness/test_dialect.py` que todo símbolo conhecido em `_AG_TIER_MODELS`, `_AG_SUBAGENT_MODELS`, `_AG_SUBAGENT_TOOLS` e caminhos reais de `plugin/` possui cobertura declarada, mantendo `stdlib-only` e `pyright --strict`.
   - *Alternativa descartada:* parser AST/Markdown completo de terceiros — descartado por violar `stdlib-only` e adicionar complexidade desnecessária.

2. **`D2` — Núcleo plano `stdlib-only` em `scripts/harness/_shell_tokens.py` e resolução em 5 passos (`ARCH-05`):**
   - Consolidar segmentação top-level (`;`, `&&`, `||`, `|`, `&`, `\n`), tokenização tolerante a aspas desbalanceadas (`tokenize`, `tokenize_words`), extração de redirecionamentos e subshells `$(...)`/backticks, `strip_outer_quotes`, `unwrap_wrapper`, `keyword_body`, `command_verb` e `split_shell_lines` no módulo plano `scripts/harness/_shell_tokens.py` (sem exceções em entrada malformada, preservando avaliação *fail-closed*).
   - Migrar `scripts/harness/guards.py` (e `_guards_shell.py`), `harness/packs/terraform/scripts/terraform_guard.py` e `harness/packs/github/scripts/check_github_workflows.py` para reutilizar `_shell_tokens`, removendo os parsers duplicados.
   - Implementar `_load_shell_tokens()` nos scripts de pack com resolução em 5 passos: (1) `sys.modules.get("_shell_tokens")`; (2) checkout fonte `scripts/harness/_shell_tokens.py`; (3) consumidor `--vendored` `.harness/runtime/_shell_tokens.py`; (4) consumidor Thin-Repo via `kuara.cli.resolve_source_root()`; (5) `import _shell_tokens` em execução standalone — validando contenção (`not is_symlink()` e `resolve().is_relative_to(...)`) antes de `spec_from_file_location`.
   - *Alternativa descartada:* manter parser duplicado nos packs ou exigir `.harness/runtime/` em Thin-Repo — descartado por perpetuar drift ou quebrar o contrato Thin-Repo (`ADR-0005`).

3. **`D3` — Fatiamento plano de `guards.py` em `_guards_*.py` com padrão `_facade()` e `CC <= 20` (`ARCH-06`):**
   - Dividir `scripts/harness/guards.py` em seis módulos planos diretamente sob `scripts/harness/` (zero subdiretórios, preservando compatibilidade com `_is_nested_harness_subpackage`): `_guards_paths.py`, `_guards_shell.py`, `_guards_secrets.py`, `_guards_egress.py`, `_guards_integrity.py` e `_guards_workflow.py`.
   - Evitar ciclos de importação com `_facade()` em `_guards_paths.py` (`sys.modules.get("guards")`), sem `import guards` no topo dos submódulos, preservando todos os exports públicos (`ALL`, `CONFIRM`, `REPO_ROOT`, `FULL_WRITE_TOOLS`, `repo_relative`, as `10` guardas *fail-closed*) e pontos de *monkeypatch* usados pelos testes.
   - Decompor `scripts/harness/payload.py::parse` e as funções-alvo dos módulos `_guards_*.py` para complexidade ciclomática `<= 20` verificada por teste AST determinístico.
   - *Alternativa descartada:* criar subpacote `scripts/harness/guards/` — descartado por violar `_is_nested_harness_subpackage` e o layout plano de projeção.

4. **`D4` — *Lazy import* por domínio em `guards.py` / `hook.py` preservando `ALL` e `CONFIRM` (`ARCH-06`):**
   - Manter `guards.ALL` (9 guardas de bloqueio, `harness_integrity` por último) e `guards.CONFIRM` (`pr_confirmation`) inalterados para preservar a compatibilidade com `check_controls.py` e `harness/core.toml`.
   - Aplicar *lazy import* nas funções wrapper de `guards.py` (e coordenação com `scripts/harness/hook.py`) verificando `event.kind` antes de importar `_guards_shell`, `_guards_egress` ou `_guards_workflow`, garantindo que eventos `Read`/`Edit`/`Write` puros não carreguem módulos exclusivos de shell, git ou egress em `sys.modules`.
   - *Alternativa descartada:* substituir `guards.ALL` por registro dinâmico baseado em strings — descartado por quebrar `check_controls.py` e exigir alteração no contrato de controles.

5. **`D5` — Modularização da UI do `spec-board-mcp` preservando o contrato `dist/` (`ARCH-07a`):**
   - Refatorar `packages/spec-board-mcp/src/ui/shell.ts` em 10 módulos coesos sob `packages/spec-board-mcp/src/ui/` (`types.ts`, `state.ts`, `dom.ts`, `header.ts`, `tab-overview.ts`, `tab-tasks.ts`, `tab-specs.ts`, `tab-progress.ts`, `controller.ts` e `shell.ts` como fachada reexportando todos os símbolos públicos).
   - Preservar renderização exclusivamente via builders DOM seguros (`createElement`/`textContent`/`setAttribute`, zero `innerHTML`/`outerHTML`/`eval`/`new Function`), CSP `default-src 'none'`, geração determinística de `packages/spec-board-mcp/dist/` (`dist/server.mjs` e `dist/app.html` via `scripts/build.mjs`, mantidos fora do Git conforme `.gitignore`) e aderência integral a `harness/mcp-catalog.toml` validada por `scripts/verify.mjs` e `test_mcp_catalog.py`.
   - *Alternativa descartada:* versionar `packages/spec-board-mcp/dist/` no Git — descartado por conflitar com `.gitignore` e introduzir ruído de bundle em diffs.

6. **`D6` — Subcomando `kuara fleet` em `scripts/harness/fleet.py` (`ARCH-07b`):**
   - Implementar `scripts/harness/fleet.py` (`stdlib-only`) com subcomandos `status` e `upgrade` sobre `--repos`, `--manifest` (TOML/JSON) e `--root`, com `--json` opcional e inclusão de `"fleet.py"` em `OMITTED_CONSUMER_SCRIPTS` de `scripts/harness/init.py`.
   - Reutilizar `config.detect_layout`, `init.plan`, `init.apply`, `init._existing_providers`, `init._existing_selection`, `check_tamper.verify` e `doctor.KIT_VERSION`, operando em `--dry-run` por padrão, exigindo `--apply` explícito para mutações, preservando arquivos `project-owned`, bloqueando `config.SOURCE_LAYOUT`, criando `state_dir` com permissão `0o700` e sem invocar comandos `git`.
   - *Alternativa descartada:* reimplementar lógica paralela de cópia/projeção ou executar operações `git` automáticas — descartado por duplicar regras críticas de `init.py` e violar o princípio de menor agência (`ASI02`).

7. **`D7` — Bump `0.3.0 -> 0.4.0`, atualização do perímetro anti-tamper e fatia humana consolidada (`Req. 6.1–6.3`):**
   - Sincronizar o bump SemVer `0.3.0 -> 0.4.0` nos 12 arquivos monitorados antes da fatia humana.
   - Isolar todas as alterações sob governança exclusiva humana (`ADR-0001`, `ADR-0009`, `ASI03`) em uma única fatia contígua `- _Executor: humano_` ao final da execução técnica:
     - `scripts/harness/cli.py`: incluir `_shell_tokens.py`, `_guards_paths.py`, `_guards_shell.py`, `_guards_secrets.py`, `_guards_egress.py`, `_guards_integrity.py` e `_guards_workflow.py` em `_PROTECTED_FILENAMES` (preservando compatibilidade Python 3.6-safe).
     - `src/kuara/cli.py`: adicionar apenas `fleet` em `USAGE` e o despacho mínimo `elif command == "fleet":` para `scripts/harness/fleet.py`.
     - `harness/baseline.json`: selar os hashes SHA-256 atualizados (incluindo os 8 novos módulos planos sob `scripts/harness/`) via `uv run python scripts/harness/check_tamper.py --update`.
   - *Alternativa descartada:* dividir paradas humanas por frente ou permitir edição direta desses arquivos por agentes — descartado por violar a separação de privilégios (`ASI03`) e fragmentar a auditoria humana.

## Consequences

- **Segurança e integridade:** todos os novos módulos planos `scripts/harness/_*.py` e `scripts/harness/fleet.py` passam a integrar o perímetro anti-tamper (`harness/baseline.json`, `_RUNTIME_PREFIXES` em `guards.harness_integrity` e `_PROTECTED_FILENAMES` em `scripts/harness/cli.py`); `_load_shell_tokens()` valida contenção anti-symlink; `fleet.py` opera somente leitura por padrão e isola `state_dir` em `0o700`; `spec-board-mcp` mantém CSP `default-src 'none'` sem sinks DOM inseguros.
- **Governança durante fatias intermediárias:** entre a primeira edição de módulos monitorados em `scripts/harness/` e a execução da fatia humana consolidada, `check_tamper.py` apontará divergência esperada apenas nos arquivos refatorados nesta onda, sem enfraquecimento ou desativação de nenhum gate; a convergência total com `verify.py` (`ALL GATES PASSED`) ocorre imediatamente após `check_tamper.py --update` pelo humano.
- **Manutenibilidade e desempenho:** `guards.py` deixa de ser um monolito de `4.100` linhas, eventos `Read`/`Edit`/`Write` evitam carregar parsers shell/git/egress, a complexidade ciclomática das funções críticas fica limitada a `CC <= 20`, `dialect.py` passa a ter cobertura verificável por tabela declarativa, o parser shell existe em fonte única e `kuara fleet` viabiliza auditoria e atualização segura de múltiplos repositórios consumidores.
- **Proibições:** agentes não editam `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou `harness/baseline.json`; não se criam subdiretórios sob `scripts/harness/`; não se reintroduzem parsers shell duplicados nos packs nem `innerHTML`/`eval` em `packages/spec-board-mcp/src/ui/`.
