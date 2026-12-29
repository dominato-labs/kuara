# ADR-0005: Distribuição em Marketplaces, Modo Thin-Repo, Fonte Canônica Única e Materialização no Build (Onda P1-A)

- Date: 2026-12-29
- Status: Accepted

## Context

Após o hardening da Onda P0 (`ADR-0004`, `0.2.0`), a Onda P1-A (`specs/wave-p1a-marketplace-thin-repo/`, bump `0.2.0 -> 0.3.0`) endereça quatro frentes de distribuição, acoplamento e manutenção do **Kûara** mantendo integralmente o runtime `stdlib-only` (`[project] dependencies = []`), as `52` skills em PT-BR, os `16` packs, as `10` guardas *fail-closed* e os `4` hooks:

1. **Descoberta nativa em marketplaces (`P1.1`):** ausência dos manifestos nativos na raiz exigidos pelos ecossistemas **Claude Code**, **Google Antigravity** e **Gemini CLI**, além de lacuna na validação automática de sincronia de versão para esses arquivos e `src/kuara/__init__.py`.
2. **Projeção pesada em repositórios consumidores (`P1.2`):** `kuara init` copiava os scripts de `.harness/runtime/*.py` e `.harness/core.toml` para todo projeto consumidor, aumentando ruído de diff e risco de drift quando o pacote `kuara` já fornece o runtime instalado.
3. **Drift entre provedores nas 4 regras `project-owned` (`ARCH-01`):** em `--agent all`, `product.md`, `tech.md`, `structure.md` e `anti-patterns.md` podiam divergir entre `.claude/rules/project/` e `.agents/rules/`.
4. **Duplicação versionada de scripts compartilhados (`ARCH-04`):** `plugin/scripts/validate_spec.py` e `plugin/scripts/check_secrets.py` duplicavam arquivos de `scripts/harness/`.

Como a entrega modifica módulos monitorados por `harness/baseline.json` (`scripts/harness/check_structure.py`, `scripts/harness/config.py`, `scripts/harness/hook.py`, `scripts/harness/verify.py`, `scripts/harness/doctor.py`, `scripts/harness/init.py`, `scripts/harness/dialect.py`, `scripts/harness/guards.py`, `scripts/harness/check_tamper.py` e `scripts/harness/cli.py`) e eleva `src/kuara/cli.py` a ponto de entrada direto dos hooks em modo Thin-Repo, esta decisão registra os controles, a ordem segura de blindagem e o perímetro de governança humana antes da selagem final.

## Decision

1. **`D1` — Modo Thin-Repo padrão, `--vendored` secundário e subcomando `kuara hook` (`P1.2`):**
   - Tornar o modo **Thin-Repo** o padrão de `kuara init` (`Options.vendored = False`): o gerador projeta apenas metadados, configurações, regras/ponteiros, `.harness/packs/<pack>/` para packs explicitamente habilitados via `--packs` e hooks invocando `kuara hook <event> --agent <provider>` (sem aspas duplas em `.agents/hooks.json`), omitindo `.harness/runtime/*.py` e `.harness/core.toml`.
   - Preservar `--vendored` como opção explícita para ambientes *air-gapped* ou auditados, mantendo a cópia completa em `.harness/runtime/*.py` e os hooks apontando para `.harness/runtime/cli.py`.
   - Adicionar `kuara hook <pre|post|session-start|stop> --agent <antigravity|claude> [--repo-root <dir>]` em `src/kuara/cli.py` e repassar `harness_root` explicitamente em `kuara hook`, `kuara verify` e `kuara doctor` (`scripts/harness/hook.py`, `scripts/harness/verify.py`, `scripts/harness/doctor.py`), separando `repo_root` (consumidor) de `harness_root` (kit instalado ou checkout fonte).
   - Centralizar `resolve_repo_root` em `scripts/harness/config.py` (com contraparte Python 3.6-safe em `scripts/harness/cli.py`) seguindo a precedência `--repo-root` > `$CLAUDE_PROJECT_DIR` > pai de `.agents/` > `cwd`, rejeitando caminho inexistente, não-diretório ou symlink em `PreToolUse` de forma *fail-closed* (`exit 0` + `{"decision": "deny", "reason": ...}` em Antigravity; `exit 2` + `stderr` em Claude Code) e preservando `--git-common-dir` no hook `stop`.
   - Adaptar `scripts/harness/dialect.py` (`CLAUDE_KIT_COMMANDS`), `scripts/harness/check_structure.py` (`check_hooks`) e `scripts/harness/check_tamper.py` para aceitar tanto Thin-Repo (baseline sobre hooks presentes e `.harness/core.toml` quando existir) quanto `--vendored` e `${CLAUDE_PLUGIN_ROOT}` em Claude Code.

2. **`D2` — Fonte canônica única das 4 regras `project-owned` em `.harness/project/` (`ARCH-01`):**
   - Criar em `kuara init` a fonte canônica única editável em `.harness/project/{product,tech,structure,anti-patterns}.md` (corpo Markdown puro, sem frontmatter YAML, nunca sobrescrito mesmo com `--force`).
   - Em `--agent claude` / `--agent all`, gerar ponteiros relativos `@../../../.harness/project/<nome>.md` em `.claude/rules/project/<nome>.md` (mantendo frontmatter `paths:` em `.claude/rules/project/anti-patterns.md`), preservando conformidade com `check_claude_rules` e `dialect._claude_resolve_import`.
   - Em `--agent antigravity` / `--agent all`, gerar `.agents/rules/<nome>.md` com frontmatter obrigatório (`trigger:`/`description:`) e corpo inicializado a partir de `.harness/project/<nome>.md`, validando paridade SHA-256 (LF) em `scripts/harness/check_structure.py` (`check_project_rules_parity`).
   - Preservar `[init] skip_templates` e retrocompatibilidade total com layouts legados que não possuem `.harness/project/`.

3. **`D3` — Os 4 manifestos nativos de marketplace na raiz e sincronia `0.3.0` (`P1.1`):**
   - Adicionar na raiz `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json` e `gemini-extension.json`, todos com licença `MIT`, URL canônica `https://github.com/MatheusR0drigues/kuara`, zero placeholders e zero `mcpServers`, `mcp_config.json` ou `.mcp.json` (`MCP09`).
   - Preservar `plugin/plugin.json` intacto com suas `8` chaves verificadas por `tests/harness/test_smoke.py`.
   - Estender `harness/packs/release-craft/scripts/check_changelog.py` (`_collect_manifest_versions`, `_read_base_version`, `_extract_version_from_blob`) e `scripts/harness/check_structure.py` (`check_native_manifests`, `leak_files`) para validar os 4 manifestos raiz e `src/kuara/__init__.py`, sincronizando o bump SemVer `0.2.0 -> 0.3.0` em todos os manifestos, `scripts/harness/doctor.py`, `README.md`, `CHANGELOG.md` e `uv.lock`.

4. **`D4` — Materialização determinística de scripts compartilhados no build (`ARCH-04`):**
   - Remover `plugin/scripts/validate_spec.py` e `plugin/scripts/check_secrets.py` do controle de versão Git, mantendo em `plugin/scripts/` apenas `ecosystem_ops.py`, `pr_via_rest_api.py` e `spec_sync.py`.
   - Materializar ambos a partir de `scripts/harness/` em `src/kuara/_build_backend.py` (`MATERIALIZED_PLUGIN_SCRIPTS`, validados via `_ensure_safe_file` sem symlinks) para `kuara/_kit/plugin/scripts/` no `.whl` e `plugin/scripts/` no `.tar.gz`, mantendo build determinístico e `[build-system] requires = []`.
   - Atualizar `_check_plugin_scripts` e `_check_plugin_skills` em `scripts/harness/check_structure.py` para rejeitar duplicatas em `plugin/scripts/` no checkout fonte e resolver referências `../../scripts/{validate_spec,check_secrets}.py` das skills para `scripts/harness/` sem relaxar escapes fora de `plugin/`.

5. **`D5` — Sequenciamento Etapa A -> Etapa B -> Etapa C para blindagem de `src/kuara/cli.py` e selagem humana:**
   - **Etapa A (agente):** evoluir `src/kuara/cli.py` (`kuara hook` e repasse de `harness_root` em `kuara verify`/`kuara doctor`) enquanto o arquivo ainda não está bloqueado por `harness_integrity`.
   - **Etapa B (agente, após Etapa A):** incluir `src/kuara/cli.py` no perímetro de `harness_integrity` em `scripts/harness/guards.py` (escrita direta e mutação via shell no `SOURCE_LAYOUT`) e em `is_monitored_path` / `collect_blobs` de `scripts/harness/check_tamper.py`.
   - **Etapa C (exclusiva do humano, `- _Executor: humano_`):** atualizar `scripts/harness/cli.py` (`PROTECTED_MODULES`/`NORMALIZED_PROTECTED` com `src/kuara/cli.py` quando `RUNTIME_REL == "scripts/harness"` e `resolve_repo_root` Python 3.6-safe) e selar `harness/baseline.json` executando `uv run python scripts/harness/check_tamper.py --update`, validando `uv run python scripts/harness/check_tamper.py` com código `0`.

## Consequences

- **Segurança:** `src/kuara/cli.py` recebe proteção equivalente à raiz de recuperação (`scripts/harness/cli.py`) contra adulteração por agentes; `--repo-root` e `$CLAUDE_PROJECT_DIR` passam a rejeitar symlinks e caminhos inválidos em `PreToolUse` (*fail-closed*); os 4 manifestos raiz ficam blindados contra `mcpServers` (`MCP09`) e vazamentos (`check_structure.py`, `check_secrets.py`).
- **Governança e compatibilidade:** `scripts/harness/cli.py`, `harness/core.toml` e `harness/baseline.json` permanecem sob controle exclusivo humano (`ADR-0001`). Durante as fatias intermediárias entre a primeira edição de arquivo monitorado e a Etapa C, `check_tamper.py` acusará divergência esperada apenas nos módulos desta onda até a selagem humana com `check_tamper.py --update`, sem desativação ou enfraquecimento de nenhum gate.
- **Manutenibilidade:** consumidores em Thin-Repo não acumulam cópias de runtime Python, regras `project-owned` têm fonte canônica única em `.harness/project/` com detecção de drift em `.agents/rules/`, e `plugin/scripts/` deixa de duplicar scripts de `scripts/harness/` sem afetar a distribuição empacotada.
- **Proibições:** agentes não editam `scripts/harness/cli.py`, `harness/core.toml` ou `harness/baseline.json`; não se reintroduzem cópias versionadas de `validate_spec.py` ou `check_secrets.py` em `plugin/scripts/`; não se incluem blocos MCP nos manifestos raiz nem se enfraquece a proibição de `"` em `.agents/hooks.json`.
