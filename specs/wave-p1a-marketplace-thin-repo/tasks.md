# Tarefas: wave-p1a-marketplace-thin-repo

## Visão Geral

A Onda P1-A (`wave-p1a-marketplace-thin-repo`, versão `0.2.0 -> 0.3.0`) está organizada em `9` fatias verticais sequenciais com TDD (teste que falha antes da implementação), respeitando estritamente a ordem **Etapa A -> Etapa B -> Etapa C** de blindagem de `src/kuara/cli.py`, preservando `changelog-version-sync` verde em todas as fatias intermediárias (os 4 manifestos raiz nascem em `0.2.0` na Fatia 2 e recebem o bump sincronizado `0.2.0 -> 0.3.0` na Fatia 7) e agrupando todas as ações humanas exclusivas em uma única pausa contígua na Fatia 8 (`8.1` e `8.2`):

1. **Fatia 1 (sem edição em arquivos monitorados por `harness/baseline.json`):** registro arquitetural `ADR-0005`, encerrando com `uv run python scripts/harness/verify.py --fast` em código `0` (`ALL GATES PASSED`).
2. **Fatias 2 a 7 (edições de agente em runtime, empacotamento e manifestos):** `P1.1` (4 manifestos raiz em `0.2.0`, `check_changelog.py` e `check_structure.py`), `ARCH-04` (remoção de duplicatas em `plugin/scripts/` e materialização determinística em `_build_backend.py`), `P1.2` Etapa A (`resolve_repo_root`, `hook.py`, `verify.py`, `doctor.py` e `src/kuara/cli.py`), `P1.2` + `ARCH-01` (Thin-Repo padrão, `--vendored`, `.harness/project/`, `dialect.py`, `check_structure.py` e `check_tamper.py`), `P1.2` Etapa B (blindagem de `src/kuara/cli.py` em `guards.py` e `check_tamper.py`) e bump SemVer sincronizado `0.2.0 -> 0.3.0`. Enquanto houver edições pendentes em arquivos de `scripts/harness/*.py` monitorados por `harness/baseline.json` (antes da selagem humana em `8.2`), cada fatia valida `pytest`, `ruff format --check .`, `ruff check .`, `pyright`, `check_secrets.py`, `check_untrusted.py`, `check_code_risks.py`, `check_structure.py` e `check_changelog.py --check-version-sync` em código `0`, confirmando que `check_tamper.py` acusa exclusivamente os módulos alterados nesta spec.
3. **Fatia 8 (única pausa humana consolidada com `- _Executor: humano_`):** atualização humana de `scripts/harness/cli.py` (`PROTECTED_MODULES` com `src/kuara/cli.py` e `resolve_repo_root` Python 3.6-safe) em `8.1` e selagem de `harness/baseline.json` via `check_tamper.py --update` em `8.2`.
4. **Fatia 9 (convergência pós-selagem humana e Gate 4):** testes de convergência `cli.py` <-> `config.py` e `harness/baseline.json` com `verify.py --fast` verde (`9.1`), seguidos por `verify.py` completo (`ALL GATES PASSED`), `git diff --stat` e auditoria independente com `code-reviewer` e `security-auditor` (`9.2`).

Regras do plano:

- Execução sequencial estrita de cima para baixo (`1` tarefa por vez), com dependências apontando apenas para trás e sem ciclos.
- **Atomicidade de executor:** nenhum nó mistura trabalho de agente e ação humana; `8.1` e `8.2` declaram `- _Executor: humano_` e antecedem as tarefas dependentes (`9.1`, `9.2`).
- Todas as tarefas são obrigatórias (nenhuma obrigatória depende de opcional).
- Todos os 24 critérios (`1.1`..`6.4`) de `specs/wave-p1a-marketplace-thin-repo/requirements.md` estão rastreados em `_Requisitos:_`.

## Fatia 1: Registro Arquitetural da Onda P1-A (`ADR-0005`)

- [x] 1. Documentar decisões arquiteturais e de segurança da Onda P1-A em `ADR-0005`
  - [x] 1.1 Escrever teste de presença e cobertura do `ADR-0005` (deve falhar)
    - Adicionar `test_adr_0005_documents_wave_p1a_controls` em `tests/harness/test_version_sync.py` exigindo `docs/adr/0005-wave-p1a-marketplace-thin-repo-and-single-source.md` com `Status: Accepted` e referências explícitas aos 4 manifestos raiz, modo Thin-Repo/`--vendored`, `kuara hook`, `.harness/project/`, materialização em `_build_backend.py` e blindagem de `src/kuara/cli.py`.
    - _Requisitos: 6.1_
    - _Arquivos:_ `tests/harness/test_version_sync.py`
    - _Verificação:_ `uv run pytest tests/harness/test_version_sync.py::test_adr_0005_documents_wave_p1a_controls -q` (deve falhar antes da criação do ADR)
    - Demo: `uv run pytest tests/harness/test_version_sync.py::test_adr_0005_documents_wave_p1a_controls -q`
  - [x] 1.2 Redigir `docs/adr/0005-wave-p1a-marketplace-thin-repo-and-single-source.md`
    - Documentar contexto, decisões `D1`..`D5`, impactos em arquivos monitorados por `harness/baseline.json`, sequenciamento Etapa A -> Etapa B -> Etapa C para `src/kuara/cli.py` e consequências de segurança e governança.
    - _Requisitos: 6.1_
    - _Depende de: 1.1_
    - _Arquivos:_ `docs/adr/0005-wave-p1a-marketplace-thin-repo-and-single-source.md`
    - _Verificação:_ `uv run pytest tests/harness/test_version_sync.py -q && uv run python scripts/harness/verify.py --fast`
    - Demo: `uv run python scripts/harness/verify.py --fast`

## Fatia 2: Manifestos Nativos de Marketplace na Raiz (`P1.1`, versão inicial `0.2.0`)

- [x] 2. Entregar os 4 manifestos nativos raiz (`0.2.0`) e estender `check_changelog.py` e `check_structure.py`
  - [x] 2.1 Escrever testes para manifestos nativos raiz, `check_native_manifests` e sincronia em `check_changelog.py` (devem falhar)
    - Adicionar em `tests/harness/test_check_structure.py` os testes `test_native_root_manifests_exist_with_valid_metadata_and_no_mcp` (validando versão atual `0.2.0`, licença `MIT`, URL canônica, zero placeholders e zero `mcpServers`/MCP nos 4 manifestos raiz) e `test_check_native_manifests_rejects_missing_fields_mcp_and_leaks` (incluindo cobertura de `leak_files`).
    - Adicionar em `tests/harness/test_release_craft.py` o teste `test_version_sync_covers_native_manifests_marketplace_and_package_init` validando `_collect_manifest_versions`, `_read_base_version` e `_extract_version_from_blob` para `gemini-extension.json`, `.claude-plugin/marketplace.json` (`metadata.version` e `plugins[i].version`) e `src/kuara/__init__.py`.
    - _Requisitos: 1.1, 1.2, 1.3_
    - _Depende de: 1.2_
    - _Arquivos:_ `tests/harness/test_check_structure.py`, `tests/harness/test_release_craft.py`
    - _Verificação:_ `uv run pytest tests/harness/test_check_structure.py tests/harness/test_release_craft.py -k "native_root_manifests or check_native_manifests or version_sync_covers_native" -q` (deve falhar antes da implementação)
    - Demo: `uv run pytest tests/harness/test_check_structure.py tests/harness/test_release_craft.py -k "native_root_manifests or check_native_manifests or version_sync_covers_native" -q`
  - [x] 2.2 Criar os 4 manifestos nativos raiz (`0.2.0`) e atualizar `check_changelog.py` e `check_structure.py`
    - Criar `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json` e `gemini-extension.json` conforme `design.md` inicialmente com `"version": "0.2.0"` (preservando `changelog-version-sync` verde até a Fatia 7 e mantendo `plugin/plugin.json` intacto com suas 8 chaves).
    - Atualizar `_collect_manifest_versions`, `_read_base_version` e `_extract_version_from_blob` em `harness/packs/release-craft/scripts/check_changelog.py` para cobrir `gemini-extension.json`, `.claude-plugin/marketplace.json` (`metadata.version` + `plugins[i].version`) e `src/kuara/__init__.py`.
    - Implementar `check_native_manifests` e incluir os 4 manifestos raiz em `leak_files` em `scripts/harness/check_structure.py`, preservando `tests/harness/test_smoke.py`.
    - _Requisitos: 1.1, 1.2, 1.3_
    - _Depende de: 2.1_
    - _Arquivos:_ `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `harness/packs/release-craft/scripts/check_changelog.py`, `scripts/harness/check_structure.py`
    - _Verificação:_ `uv run pytest tests/harness/test_check_structure.py tests/harness/test_release_craft.py tests/harness/test_smoke.py -q && uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run python scripts/harness/check_structure.py && uv run python harness/packs/release-craft/scripts/check_changelog.py --check-version-sync`
    - Demo: `uv run pytest tests/harness/test_check_structure.py tests/harness/test_release_craft.py tests/harness/test_smoke.py -q`

## Fatia 3: Eliminação de Duplicatas em `plugin/scripts/` e Materialização no Build (`ARCH-04`)

- [x] 3. Remover cópias duplicadas em `plugin/scripts/` e materializá-las deterministicamente em `_build_backend.py`
  - [x] 3.1 Atualizar e escrever testes para ausência de duplicatas no checkout e materialização no `.whl`/`.tar.gz` (devem falhar)
    - Atualizar `tests/harness/test_smoke.py` (`test_plugin_ships_only_the_shared_scripts` exigindo apenas `ecosystem_ops.py`, `pr_via_rest_api.py` e `spec_sync.py` em `plugin/scripts/`, e adicionar `test_plugin_shared_scripts_materialized_in_wheel_and_sdist`).
    - Adicionar em `tests/harness/test_packaging_cli.py` o teste `test_build_backend_materializes_shared_scripts_deterministically` validando paridade byte a byte com `scripts/harness/{check_secrets,validate_spec}.py` no `.whl` (`kuara/_kit/plugin/scripts/`) e no `.tar.gz` (`plugin/scripts/`), determinismo entre 2 builds consecutivos e `[build-system] requires = []`.
    - Adicionar em `tests/harness/test_check_structure.py` o teste `test_check_plugin_scripts_forbids_duplicates_and_resolves_skill_refs`.
    - _Requisitos: 5.1, 5.2, 5.3, 5.4_
    - _Depende de: 2.2_
    - _Arquivos:_ `tests/harness/test_smoke.py`, `tests/harness/test_packaging_cli.py`, `tests/harness/test_check_structure.py`
    - _Verificação:_ `uv run pytest tests/harness/test_smoke.py tests/harness/test_packaging_cli.py tests/harness/test_check_structure.py -k "shared_scripts or materializes_shared_scripts or forbids_duplicates" -q` (deve falhar antes da implementação)
    - Demo: `uv run pytest tests/harness/test_smoke.py tests/harness/test_packaging_cli.py tests/harness/test_check_structure.py -k "shared_scripts or materializes_shared_scripts or forbids_duplicates" -q`
  - [x] 3.2 Remover `plugin/scripts/{validate_spec,check_secrets}.py`, materializar no `_build_backend.py` e ajustar `check_structure.py`
    - Remover `plugin/scripts/validate_spec.py` e `plugin/scripts/check_secrets.py` do controle de versão, preservando os 3 helpers específicos do plugin.
    - Adicionar `MATERIALIZED_PLUGIN_SCRIPTS = ("check_secrets.py", "validate_spec.py")` em `src/kuara/_build_backend.py` e injetar os bytes validados por `_ensure_safe_file` em `_collect_wheel_files` (`kuara/_kit/plugin/scripts/`) e `_collect_sdist_files` (`plugin/scripts/`).
    - Atualizar `_check_plugin_scripts` e `_check_plugin_skills` em `scripts/harness/check_structure.py` para falhar se houver cópia duplicada em `plugin/scripts/` e resolver `../../scripts/{validate_spec,check_secrets}.py` nas skills para `scripts/harness/<nome>` sem relaxar escapes fora de `plugin/`.
    - _Requisitos: 5.1, 5.2, 5.3, 5.4_
    - _Depende de: 3.1_
    - _Arquivos:_ `plugin/scripts/validate_spec.py`, `plugin/scripts/check_secrets.py`, `src/kuara/_build_backend.py`, `scripts/harness/check_structure.py`
    - _Verificação:_ `uv run pytest tests/harness/test_smoke.py tests/harness/test_packaging_cli.py tests/harness/test_check_structure.py -q && uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run python scripts/harness/check_structure.py`
    - Demo: `uv run pytest tests/harness/test_smoke.py tests/harness/test_packaging_cli.py tests/harness/test_check_structure.py -q`

## Fatia 4: `resolve_repo_root`, `kuara hook` e `kuara verify`/`doctor` em Thin-Repo (`P1.2` — Etapa A)

- [x] 4. Implementar separação `repo_root` vs. `harness_root` e evoluir `src/kuara/cli.py` antes da blindagem (Etapa A)
  - [x] 4.1 Escrever testes para `resolve_repo_root`, `hook.py` *fail-closed* e `kuara hook`/`verify`/`doctor` em Thin-Repo (devem falhar)
    - Adicionar em `tests/harness/test_config.py` o teste `test_resolve_repo_root_precedence_and_agents_cwd` cobrindo precedência `--repo-root` > `$CLAUDE_PROJECT_DIR` > `.agents/` parent > `cwd`, rejeição de inexistente/arquivo/symlink e reconhecimento de `.harness/project/` e `.harness/baseline.json` em `detect_layout`.
    - Adicionar em `tests/harness/test_hook.py` o teste `test_pre_hook_invalid_repo_root_or_env_fails_closed` (caminho inexistente, arquivo regular e symlink em `--repo-root` e `CLAUDE_PROJECT_DIR` nos 2 dialetos) e verificar preservação de `--git-common-dir` no `stop`.
    - Adicionar em `tests/harness/test_packaging_cli.py` os testes `test_kuara_hook_subcommand_dual_dialect_fail_closed` e `test_kuara_verify_and_doctor_thin_repo_use_harness_root`.
    - _Requisitos: 2.1, 2.2, 2.3, 2.4_
    - _Depende de: 3.2_
    - _Arquivos:_ `tests/harness/test_config.py`, `tests/harness/test_hook.py`, `tests/harness/test_packaging_cli.py`
    - _Verificação:_ `uv run pytest tests/harness/test_config.py tests/harness/test_hook.py tests/harness/test_packaging_cli.py -k "resolve_repo_root or invalid_repo_root or kuara_hook_subcommand or kuara_verify_and_doctor_thin_repo" -q` (deve falhar antes da implementação)
    - Demo: `uv run pytest tests/harness/test_config.py tests/harness/test_hook.py tests/harness/test_packaging_cli.py -k "resolve_repo_root or invalid_repo_root or kuara_hook_subcommand or kuara_verify_and_doctor_thin_repo" -q`
  - [x] 4.2 Implementar `resolve_repo_root`, `harness_root` em `hook.py`/`verify.py`/`doctor.py` e `kuara hook` em `src/kuara/cli.py`
    - Implementar `_validate_explicit_repo_root` e `resolve_repo_root` em `scripts/harness/config.py` e atualizar `detect_layout` para `.harness/project/` e `.harness/baseline.json`.
    - Atualizar `scripts/harness/hook.py` (`parse_args`, `run`, `main`, `fast_verify`, `default_config_notice`) para suportar `--repo-root`, distinguir `repo_root` de `harness_root`, responder em dialeto *fail-closed* quando `repo_root`/`CLAUDE_PROJECT_DIR` for inválido em `PreToolUse` e preservar `resolve_stop_root` (`--git-common-dir`).
    - Atualizar `scripts/harness/verify.py` e `scripts/harness/doctor.py` para aceitar `harness_root: Path | None = None` retrocompatível.
    - Implementar `_run_hook_subcommand` (`kuara hook <pre|post|session-start|stop> --agent <antigravity|claude> [--repo-root <dir>]`) e o repasse explícito de `harness_root=source_root` em `kuara verify` e `kuara doctor` em `src/kuara/cli.py`, mantendo dialeto *fail-closed* em exceções.
    - _Requisitos: 2.1, 2.2, 2.3, 2.4_
    - _Depende de: 4.1_
    - _Arquivos:_ `scripts/harness/config.py`, `scripts/harness/hook.py`, `scripts/harness/verify.py`, `scripts/harness/doctor.py`, `src/kuara/cli.py`
    - _Verificação:_ `uv run pytest tests/harness/test_config.py tests/harness/test_hook.py tests/harness/test_hook_lifecycle.py tests/harness/test_packaging_cli.py tests/harness/test_verify.py tests/harness/test_doctor.py -q && uv run ruff format --check . && uv run ruff check . && uv run pyright`
    - Demo: `uv run pytest tests/harness/test_config.py tests/harness/test_hook.py tests/harness/test_packaging_cli.py -q`

## Fatia 5: Modo Thin-Repo Padrão, `--vendored` e Fonte Canônica `.harness/project/` (`P1.2` + `ARCH-01`)

- [x] 5. Tornar Thin-Repo padrão em `kuara init`, manter `--vendored`, unificar regras em `.harness/project/` e adaptar `dialect.py`, `check_structure.py` e `check_tamper.py`
  - [x] 5.1 Escrever/atualizar testes de Thin-Repo padrão, `--vendored`, `ARCH-01`, `check_hooks` dual-mode e `check_tamper` Thin-Repo (devem falhar)
    - Atualizar `tests/harness/test_init.py` com `test_init_default_thin_repo_skips_runtime_and_writes_kuara_hooks` (incluindo projeção leve de `.harness/packs/research-guard/` quando `--packs research-guard` for ativado em Thin-Repo), `test_init_vendored_copies_runtime_and_wires_runtime_cli_hooks`, `test_init_creates_canonical_project_rules_and_never_overwrites_on_force`, `test_init_claude_project_rules_use_at_imports_and_pass_structure` e `test_init_skip_templates_and_legacy_layout_backward_compat`, ajustando casos existentes que assumiam `--vendored` implícito.
    - Adicionar em `tests/harness/test_check_structure.py` os testes `test_check_hooks_accepts_thin_repo_vendored_and_plugin_root` e `test_check_project_rules_parity_detects_mirror_drift`.
    - Adicionar em `tests/harness/test_check_tamper.py` o teste `test_tamper_thin_repo_verifies_hooks_without_runtime_scripts`.
    - _Requisitos: 3.1, 3.2, 3.3, 3.5, 4.1, 4.2, 4.3, 4.4_
    - _Depende de: 4.2_
    - _Arquivos:_ `tests/harness/test_init.py`, `tests/harness/test_check_structure.py`, `tests/harness/test_check_tamper.py`
    - _Verificação:_ `uv run pytest tests/harness/test_init.py tests/harness/test_check_structure.py tests/harness/test_check_tamper.py -k "thin_repo or vendored or canonical_project_rules or at_imports or skip_templates or rules_parity or accepts_thin_repo" -q` (deve falhar antes da implementação)
    - Demo: `uv run pytest tests/harness/test_init.py tests/harness/test_check_structure.py tests/harness/test_check_tamper.py -k "thin_repo or vendored or canonical_project_rules or rules_parity" -q`
  - [x] 5.2 Implementar Thin-Repo padrão/`--vendored` e `ARCH-01` em `init.py`, `dialect.py`, `check_structure.py` e `check_tamper.py`
    - Atualizar `scripts/harness/dialect.py` adicionando os 4 comandos `kuara hook <event> --agent claude` em `CLAUDE_KIT_COMMANDS`.
    - Atualizar `scripts/harness/init.py` com flag `--vendored` (`Options.vendored = False` por padrão): em Thin-Repo omitir `.harness/runtime/*.py` e `.harness/core.toml`, gerar hooks `kuara hook <event> --agent <provider>` (sem aspas duplas em `.agents/hooks.json`) e preservar projeção leve de `.harness/packs/<pack>/` apenas para packs habilitados via `--packs`; em `--vendored` preservar projeção completa `.harness/runtime/*.py`, `.harness/core.toml` e hooks `.harness/runtime/cli.py`.
    - Implementar em `scripts/harness/init.py` a criação da fonte canônica `.harness/project/{product,tech,structure,anti-patterns}.md` (nunca sobrescrita mesmo com `--force`), ponteiros `@../../../.harness/project/<nome>.md` em `.claude/rules/project/*.md` (`paths:` em `anti-patterns.md`) e espelhos com frontmatter em `.agents/rules/*.md`, respeitando `[init] skip_templates` e retrocompatibilidade com layouts legados.
    - Atualizar `scripts/harness/check_structure.py` (`check_hooks` dual-mode Thin-Repo/`--vendored`/`${CLAUDE_PLUGIN_ROOT}` mantendo proibição de `"` em `.agents/hooks.json`, e `check_project_rules_parity` comparando SHA-256 LF entre `.agents/rules/*.md` e `.harness/project/*.md`).
    - Atualizar `scripts/harness/check_tamper.py` para aceitar consumidor Thin-Repo (`DOTDIR_LAYOUT` sem `.harness/runtime/*.py`) monitorando hooks presentes e `.harness/core.toml` quando existir.
    - _Requisitos: 3.1, 3.2, 3.3, 3.5, 4.1, 4.2, 4.3, 4.4_
    - _Depende de: 5.1_
    - _Arquivos:_ `scripts/harness/init.py`, `scripts/harness/dialect.py`, `scripts/harness/check_structure.py`, `scripts/harness/check_tamper.py`
    - _Verificação:_ `uv run pytest tests/harness/test_init.py tests/harness/test_dialect.py tests/harness/test_check_structure.py tests/harness/test_check_tamper.py -q && uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run python scripts/harness/check_structure.py`
    - Demo: `uv run pytest tests/harness/test_init.py tests/harness/test_check_structure.py tests/harness/test_check_tamper.py -q`

## Fatia 6: Blindagem de `src/kuara/cli.py` no Runtime Editável por Agente (`P1.2` — Etapa B)

- [x] 6. Proteger e monitorar `src/kuara/cli.py` em `guards.py` e `check_tamper.py` após conclusão da Etapa A
  - [x] 6.1 Escrever testes de proteção de `src/kuara/cli.py` em `test_guards.py` e `test_check_tamper.py` (devem falhar)
    - Adicionar `test_harness_integrity_protects_src_kuara_cli` em `tests/harness/test_guards.py` validando bloqueio em escrita direta e mutação via shell no `SOURCE_LAYOUT` em ambos os dialetos.
    - Adicionar `test_source_layout_monitors_src_kuara_cli` em `tests/harness/test_check_tamper.py` validando que `is_monitored_path` e `collect_blobs` no `SOURCE_LAYOUT` incluem `src/kuara/cli.py`.
    - _Requisitos: 2.2, 3.4_
    - _Depende de: 5.2_
    - _Arquivos:_ `tests/harness/test_guards.py`, `tests/harness/test_check_tamper.py`
    - _Verificação:_ `uv run pytest tests/harness/test_guards.py tests/harness/test_check_tamper.py -k "src_kuara_cli" -q` (deve falhar antes da implementação)
    - Demo: `uv run pytest tests/harness/test_guards.py tests/harness/test_check_tamper.py -k "src_kuara_cli" -q`
  - [x] 6.2 Implementar blindagem de `src/kuara/cli.py` em `scripts/harness/guards.py` e `scripts/harness/check_tamper.py`
    - Atualizar `scripts/harness/guards.py` para receber `repo_root` efetivo do dispatcher e incluir `"src/kuara/cli.py"` no perímetro protegido de `harness_integrity` no `SOURCE_LAYOUT`.
    - Atualizar `scripts/harness/check_tamper.py` (`is_monitored_path` e `collect_blobs`) para incluir `"src/kuara/cli.py"` no `SOURCE_LAYOUT` quando presente no disco.
    - _Requisitos: 2.2, 3.4_
    - _Depende de: 6.1_
    - _Arquivos:_ `scripts/harness/guards.py`, `scripts/harness/check_tamper.py`
    - _Verificação:_ `uv run pytest tests/harness/test_guards.py tests/harness/test_check_tamper.py tests/harness/test_hook.py -q && uv run ruff format --check . && uv run ruff check . && uv run pyright`
    - Demo: `uv run pytest tests/harness/test_guards.py tests/harness/test_check_tamper.py -q`

## Fatia 7: Bump SemVer Sincronizado `0.2.0 -> 0.3.0`

- [x] 7. Sincronizar a versão `0.3.0` em todos os manifestos, lockfile, documentação e `CHANGELOG.md`
  - [x] 7.1 Atualizar testes de sincronia de versão, empacotamento e manifestos raiz para `0.3.0` (devem falhar)
    - Atualizar `EXPECTED_VERSION = "0.3.0"` em `tests/harness/test_version_sync.py` (incluindo `test_all_manifests_match_current_version` cobrindo os 4 manifestos raiz e `uv.lock`), `tests/harness/test_packaging_cli.py` e `tests/harness/test_check_structure.py`.
    - _Requisitos: 1.1, 1.2, 6.2_
    - _Depende de: 6.2_
    - _Arquivos:_ `tests/harness/test_version_sync.py`, `tests/harness/test_packaging_cli.py`, `tests/harness/test_check_structure.py`
    - _Verificação:_ `uv run pytest tests/harness/test_version_sync.py tests/harness/test_packaging_cli.py tests/harness/test_check_structure.py -k "version or native_root_manifests" -q` (deve falhar por divergência `0.2.0` vs `0.3.0` antes da tarefa 7.2)
    - Demo: `uv run pytest tests/harness/test_version_sync.py tests/harness/test_packaging_cli.py -q`
  - [x] 7.2 Atualizar versão para `0.3.0` em todos os manifestos, `doctor.py`, `README.md`, `CHANGELOG.md` e `uv.lock`
    - Adicionar a seção `## [0.3.0] - 2026-12-29` no topo do `CHANGELOG.md` (Keep a Changelog 1.1.0) e sincronizar `"0.3.0"` em `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md` e `uv.lock` (preservando `packages/spec-board-mcp/package.json` em `0.1.0`).
    - Confirmar que `check_changelog.py --check-version-sync --require-bump` retorna `0` e que `check_tamper.py` acusa apenas os módulos `scripts/harness/*.py` alterados nesta spec e `src/kuara/cli.py`.
    - _Requisitos: 1.1, 1.2, 6.2_
    - _Depende de: 7.1_
    - _Arquivos:_ `CHANGELOG.md`, `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `uv.lock`
    - _Verificação:_ `uv run pytest tests/harness/test_version_sync.py tests/harness/test_packaging_cli.py tests/harness/test_check_structure.py -q && uv run python harness/packs/release-craft/scripts/check_changelog.py --check-version-sync --require-bump && uv run ruff check . && uv run pyright`
    - Demo: `uv run python harness/packs/release-craft/scripts/check_changelog.py --check-version-sync --require-bump`

## Fatia 8: Pausa Humana Consolidada — Raiz de Recuperação e Selagem Anti-Tamper (Etapa C)

- [x] 8. Executar as ações exclusivas do mantenedor humano em `scripts/harness/cli.py` e `harness/baseline.json`
  - [x] 8.1 Atualizar `scripts/harness/cli.py` com `src/kuara/cli.py` em `PROTECTED_MODULES` e `resolve_repo_root` Python 3.6-safe
    - _Executor: humano_
    - Atualizar `scripts/harness/cli.py` (raiz de recuperação protegida pelo `ADR-0001`, mantendo compatibilidade sintática Python 3.6+) para incluir `"src/kuara/cli.py"` em `PROTECTED_MODULES` / `NORMALIZED_PROTECTED` quando `RUNTIME_REL == "scripts/harness"` e adicionar `resolve_repo_root` convergente com `scripts/harness/config.py`.
    - _Requisitos: 2.2, 3.4, 6.3_
    - _Depende de: 7.2_
    - _Arquivos:_ `scripts/harness/cli.py`
    - _Verificação:_ `uv run python scripts/harness/check_structure.py && uv run ruff check scripts/harness/cli.py && uv run pyright scripts/harness/cli.py`
    - Demo: `uv run ruff check scripts/harness/cli.py && uv run pyright scripts/harness/cli.py`
  - [x] 8.2 Selar `harness/baseline.json` executando `check_tamper.py --update`
    - _Executor: humano_
    - Revisar os diffs dos módulos monitorados (`scripts/harness/{check_structure,config,hook,verify,doctor,init,dialect,guards,check_tamper,cli}.py` e `src/kuara/cli.py`), executar `uv run python scripts/harness/check_tamper.py --update` e confirmar `uv run python scripts/harness/check_tamper.py` com código de saída `0`.
    - _Requisitos: 3.4, 6.3_
    - _Depende de: 8.1_
    - _Arquivos:_ `harness/baseline.json`
    - _Verificação:_ `uv run python scripts/harness/check_tamper.py --update && uv run python scripts/harness/check_tamper.py`
    - Demo: `uv run python scripts/harness/check_tamper.py`

## Fatia 9: Convergência Pós-Selagem Humana, Verificação Completa e Auditoria Independente (Gate 4)

- [ ] 9. Validar convergência pós-selagem humana, executar `verify.py` completo e concluir auditoria independente
  - [ ] 9.1 Adicionar testes de convergência pós-selagem humana e validar `verify.py --fast` verde
    - Adicionar em `tests/harness/test_integrity.py` e `tests/harness/test_check_tamper.py` testes determinísticos validando que `cli.PROTECTED_MODULES` inclui `src/kuara/cli.py`, `cli.resolve_repo_root` converge com `config.resolve_repo_root` (incluindo rejeição de symlink/caminho inválido), `harness/baseline.json` contém `src/kuara/cli.py` e `check_tamper.py` retorna `0`.
    - Executar `uv run python scripts/harness/verify.py --fast` confirmando código de saída `0` (`ALL GATES PASSED`, agora incluindo `controls` / `check_tamper.py`).
    - _Requisitos: 2.2, 3.4, 6.3_
    - _Depende de: 8.2_
    - _Arquivos:_ `tests/harness/test_integrity.py`, `tests/harness/test_check_tamper.py`
    - _Verificação:_ `uv run pytest tests/harness/test_integrity.py tests/harness/test_check_tamper.py -q && uv run python scripts/harness/verify.py --fast`
    - Demo: `uv run python scripts/harness/verify.py --fast`
  - [ ] 9.2 Executar `verify.py` completo, inspecionar `git diff --stat` e concluir auditoria independente (`code-reviewer` e `security-auditor`)
    - Executar `uv run python scripts/harness/verify.py` (suíte completa, `exit 0` e `ALL GATES PASSED`), confirmar preservação integral das `52` skills em PT-BR, `16` packs, `10` guardas *fail-closed*, `4` hooks e `[project] dependencies = []`, e revisar `git diff --stat`.
    - Acionar em contexto independente os subagentes `code-reviewer` e `security-auditor`, corrigir eventuais achados `blocker`/`major` (reacionando pausa humana de `check_tamper.py --update` caso alguma correção toque arquivo monitorado) e reexecutar `uv run python scripts/harness/verify.py` até obter `ALL GATES PASSED` e `VEREDITO: PASS` de ambos os auditores; em seguida, solicitar permissão explícita do humano antes de abrir Pull Request.
    - _Requisitos: 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 3.5, 4.1, 4.2, 4.3, 4.4, 5.1, 5.2, 5.3, 5.4, 6.1, 6.2, 6.3, 6.4_
    - _Depende de: 9.1_
    - _Arquivos:_ `specs/wave-p1a-marketplace-thin-repo/tasks.md`, `specs/wave-p1a-marketplace-thin-repo/progress.md`
    - _Verificação:_ `uv run python scripts/harness/verify.py && git diff --stat`
    - Demo: `uv run python scripts/harness/verify.py`

## Notas

- **Etapa 4 fora de escopo:** nenhuma tarefa altera `~/.gemini/config/`, `~/.claude/` ou arquivos `mcp_config.json`/`.mcp.json` do usuário.
- **Pull Request e publicação externa:** somente após conclusão da tarefa `9.2` com `ALL GATES PASSED` e `VEREDITO: PASS` independente de `code-reviewer` e `security-auditor`, o coordenador pede permissão explícita ao humano antes de abrir PR ou publicar release/tag.
