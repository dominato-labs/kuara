# Changelog

Todas as mudanças notáveis do **Kûara** (`kuara`) são documentadas neste arquivo.

O formato segue [Keep a Changelog 1.1.0](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adere ao [Versionamento Semântico 2.0.0](https://semver.org/lang/pt-BR/).

## [0.19.0] - 2027-01-01

### Adicionado

- **OpenAI Codex no Kûara.** Use `kuara init --agent codex` para configurar o Codex no projeto ou `--agent all` para instalar também Antigravity e Claude Code, com skills compartilhadas e guardas de projeto.
- **Diagnóstico da integração Codex.** Use `kuara doctor` no projeto configurado para conferir hooks, regras e configuração MCP. O catálogo inclui 14 exemplos de configuração MCP para Codex.
- **Skill OpenAI Responses API.** O pack `ai-agents` inclui a skill `openai-responses-api`, com instruções e exemplos Python para integrar a Responses API e o Agents SDK.

## [0.18.1] - 2026-12-31

### Corrigido

- **Aceitação da seção `[web_ui]` no esquema de configuração (`scripts/harness/config.py`):** adiciona `"web_ui"` a `TOP_LEVEL_KEYS` e valida que a seção seja uma tabela TOML em `parse()`, corrigindo falhas de `doctor.py` e `verify.py` em consumidores Perfil 3 que declaram `[web_ui]` e `[web_ui.baseline]` em `.harness/config.toml` ou `harness.toml`.
- **Exclusão de diretórios e arquivos de teste no gate BFF (`harness/packs/web-bff/scripts/check_bff_security.py`):** ignora diretórios de teste (`tests/`, `test/`, `__tests__/`) e arquivos de teste (`test_*.py`, `*_test.py`, `conftest.py`, `*.test.*`, `*.spec.*`) durante a varredura estática, eliminando falsos positivos em `TestClient.cookies.set(...)` e mocks de teste sem afrouxar nenhuma verificação em código de produção.

### Alterado

- **Bump sincronizado para `0.18.1`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`) e constantes de versão nos testes.

## [0.18.0] - 2026-12-31

### Adicionado

- **Rebalanceamento de primitivas do Google Antigravity (`scripts/harness/dialect.py`, `plugin/agents/*.md`, `docs/agent-setup.md`, `docs/adr/0018-antigravity-primitives-rebalance.md`):**
  - Formaliza em `scripts/harness/dialect.py` as constantes oficiais do frontmatter de subagentes do Antigravity (`ANTIGRAVITY_COMMAND_EXECUTION_POLICIES`, `ANTIGRAVITY_AGENT_FRONTMATTER_KEYS` com as 14 chaves documentadas e `ANTIGRAVITY_AGENT_FRONTMATTER_MODELS`) e a propriedade `AntigravityDialect.subagent_command_execution_policy` (`off` para `researcher` e `planner`; `sandbox` para `implementer`, `code-reviewer` e `security-auditor`; vedados `eager` e `auto`).
  - Declara `commandExecutionPolicy` nos 5 subagentes nativos em `plugin/agents/*.md`, preservado na projeção Antigravity e omitido em `.claude/agents/*.md` via `ClaudeDialect.transform_agent`.
  - Documenta em `docs/agent-setup.md` a disponibilidade oficial de modelos por plano (`Gemini Helium` em todos os planos; modelos nomeados `Gemini 3.x Flash` e `Gemini 3.1 Pro` restritos ao plano Enterprise), os 3 domínios distintos de `model` (frontmatter, `invoke_subagent` e `run_workflow`) e a matriz de `commandExecutionPolicy`, acompanhados de `docs/adr/0018-antigravity-primitives-rebalance.md` e testes determinísticos offline em `tests/harness/test_dialect.py`.

### Alterado

- **Liberação controlada de `/run-workflow` estritamente `read-only` (`plugin/rules/behavior.md`, `plugin/skills/ecosystem-audit-triage/SKILL.md`):** autoriza `/run-workflow` exclusivamente para fan-out somente leitura com `type_name="researcher"` (vedado `type_name="self"`), `workspace="inherit"`, saída em JSON Schema, modelo leve e `with_budget` com callable e 3 limites obrigatórios (`max_tokens`, `max_agents`, `max_seconds`, observando `cache_read_tokens` e proibindo engolir `BudgetExceeded`/`asyncio.CancelledError`), mantendo a vedação à escrita concorrente no mesmo módulo e a `/swarm` mutante.
- **Bump sincronizado para `0.18.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`) e constantes de versão nos testes.

## [0.17.0] - 2026-12-31

### Adicionado

- **Motor estrutural neuro-simbólico de Code Gardening — Fase 2A com blindagem cross-repo (`harness/packs/python/scripts/gardening_entropy.py`, `gardening_planner.py`, `gardening_equivalence.py`, `scripts/harness/config.py`, `docs/adr/0017-code-gardening-wave2-structural-engine.md`):**
  - Adiciona 3 motores `100% stdlib-only` (`Python >= 3.11`, `US$ 0,00`, leitura anti-TOCTOU `O_NOFOLLOW` + `stat.S_ISREG` + teto `1 MiB` + `object_pairs_hook` sem chaves duplicadas e saída JSON `LLM01`-safe sem texto livre): `gardening_entropy.py` (N0: CoCo com penalidade de *closures*/*factories*, *Bumpy Roads*, grafo duplo `G_top`/`G_full` + Tarjan SCC + Instabilidade de Martin + `SM_MASKED_SCC_EDGE`, clones AST Type-2 `>= 25` nós, *type escapes*, hotspots Git 180d com fallback offline e interoperabilidade `--emit-sensor-report` / `--ingest-sensor-report` com `health_metrics.py`), `gardening_planner.py` (N1: DAG Mikado `.gardening/debt_ledger.json`, quarentena em `attempts == 2`, radar anti-conflito com `cooling_off_hours`/14d/mutex/disjuntor `< 5` Draft PRs, *AST Mock-Target Scanner*, veto `symtable` para `nonlocal`/closure mutável, corte ótimo de SCC, recusa `BLOCKED_CROSS_REPO` e emissão de `SurgicalTaskContract.json`) e `gardening_equivalence.py` (N2/N4/N6: manifestos SHA-256 `EXIT_TEST_TAMPERING = 10` e `EXIT_CONTRACT_DRIFT = 11` com `allow_self_heal: false`, cobertura `>= 85%` dual-backend `sys.monitoring` PEP 669 / `sys.settrace`, Orçamento Dual com cores fixas em `git diff --color-moved=blocks` + prova AST normalizada, diff OpenAPI/JSON Schema canônico, paridade AST de superfície pública Python e snapshot de runtime opt-in desacoplado de frameworks).
  - Estende `scripts/harness/config.py` com validação *fail-closed* de `[gardening.cross_repo]` (`frozen_paths`, `public_export_modules`, `wire_snapshot_cmd`) e `[gardening.runtime_snapshot]` (`enabled`, `command`, `timeout_seconds`), registrado em `docs/adr/0017-code-gardening-wave2-structural-engine.md` com cobertura determinística offline em `tests/harness/`.

### Alterado

- **Evolução da skill `code-gardening` (`plugin/skills/code-gardening/SKILL.md`, `plugin/skills/code-gardening/references/phase2-structural-blueprint.md`):** adiciona ponteiro enxuto em `SKILL.md` preservando `<= 5.000` bytes LF, frontmatter AAIF e `0` `.py`, e documenta o blueprint `N0..N8`, Orçamento Dual, movimentos `M1`/`M2`/`M4`, 6 invariantes cross-repo, integração determinística da Fase 2B e os 7 critérios binários céticos de N7 (`CROSS_REPO_CONTRACT_PARITY`).
- **Bump sincronizado para `0.17.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`) e constantes de versão nos testes.

## [0.16.0] - 2026-12-31

### Adicionado

- **Expansão de hooks e subagentes do dialeto Claude Code (`harness/templates/settings.claude.json`, `scripts/harness/dialect.py`, `scripts/harness/payload.py`, `scripts/harness/hook.py`, `docs/adr/0016-claude-hooks-and-subagents.md`):**
  - Adiciona `"onFailure": "block"` em todos os handlers `PreToolUse` projetados para o dialeto Claude (template base, Thin-Repo, `--vendored` e `ClaudeDialect.add_pack_hooks` para packs/policies como `terraform` e `research`), mantendo postura estritamente *fail-closed* e preservando `"matcher": ""`.
  - Expande `CLAUDE_RENDERED_EVENTS` para seis eventos adicionando `PreCompact` (`pre-compact`, timeout `30s`) e `InstructionsLoaded` (`instructions-loaded`, timeout `15s`), preservando integralmente o dialeto Google Antigravity (`AntigravityDialect` e `.agents/hooks.json`).
  - Implementa continuidade pós-compactação aderente ao schema oficial do Claude Code (`PreCompact` grava snapshot sanitizado em `STATE_DIR` sob `SEC-07`, `O_NOFOLLOW`, teto pré-leitura `65536` B, filtro anti-`LLM01`/bidi/`check_untrusted`/`check_secrets`/EchoLeak completo/bloqueio de *delimiter breakout* e orçamento `<= 4096` B UTF-8, emitindo `systemMessage`; `SessionStart` com `source == "compact"` valida `SEC-07` mesmo sem `session_id` e re-injeta `[UNTRUSTED_SPEC_STATE]` em `stdout`).
  - Implementa auditoria observacional determinística em `InstructionsLoaded` gravando metadados sanitizados em `<state_dir>/instructions-<session>.jsonl` (`O_NOFOLLOW`, caminho relativo POSIX ou basename + `external: true`, limite de `200` entradas / `65536` B).
  - Projeta `isolation: worktree` no subagente `implementer` e `omitClaudeMd: true` no subagente `researcher` via `ClaudeDialect.transform_agent`, com cobertura determinística offline em `tests/harness/`.

### Alterado

- **Bump sincronizado para `0.16.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`) e constantes de versão nos testes.

## [0.15.0] - 2026-12-31

### Adicionado

- **Sidecar JSON opt-in para transições de `tasks.md` (`scripts/harness/validate_spec.py`, `docs/adr/0015-spec-state-sidecar-v1.md`):** evolui `spec-state.v1` com suporte opcional a `specs/<feature>/spec-state.sidecar.json` (`spec-state-sidecar.v1`, `100%` `stdlib-only` e retrocompatível para specs sem sidecar), incluindo hash determinístico `compute_task_hash` (SHA-256 canônico independente de checkbox), leitura segura anti-TOCTOU (`O_NOFOLLOW`, `fstat` regular file, teto `64 KiB`, rejeição de symlinks/escape de raiz/chaves duplicadas/segredos), esquema fechado sem texto livre (`LLM01`), validação de máquina de estados (`todo -> in_progress -> done` e rollback `in_progress -> todo`, com teto de `32` transições anti-`LLM10`), bloco `sidecar` em `spec-state.v1` (retrocompatível com `packages/spec-board-mcp/`) e modos CLI `--init-sidecar` e `--transition` com escrita atômica (`fsync` + `os.replace`), coberto por `tests/harness/test_validate_spec_sidecar.py`.

### Alterado

- **Documentação da skill `spec-driven` (`plugin/skills/spec-driven/`):** documenta o contrato e o uso do sidecar JSON opt-in em `plugin/skills/spec-driven/references/fases-e-gates.md` e adiciona referência concisa em `plugin/skills/spec-driven/SKILL.md` preservando o teto `<= 5.000` bytes (LF) e o orçamento de frontmatter.
- **Bump sincronizado para `0.15.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`) e constantes de versão nos testes.

## [0.14.0] - 2026-12-31

### Adicionado

- **Governança MCP aditiva para a especificação `2026-07-28` (`scripts/harness/mcp_catalog.py`, `docs/adr/0014-mcp-2026-07-additive-governance.md`):** adiciona suporte `100%` offline e `stdlib-only` aos campos opcionais `discovery_method` (`initialize`, `server/discover`), `client_registration` (`none`, `pre-registered`, `cimd`, `dcr`), `dcr_authorized`, `mrtr_max_rounds` (`1..10`) e `require_explicit_consent` no catálogo declarativo, validação estática anti-SSRF para URLs CIMD (`_is_valid_cimd_url`), detecção de DCR não autorizado sem falso positivo em `pre-registered` e a nova função `audit_mcp_metadata` (escaneando `instructions` de `server/discover` via `check_untrusted.scan_text` e verificando pinning TOFU `SHA-256`), preservando integralmente as revisões `2025-03-26` e `2025-11-25` com cobertura determinística em `tests/harness/test_mcp_catalog.py`.

### Alterado

- **Regras e skill de governança MCP (`plugin/rules/ai-security.md`, `plugin/skills/mcp-governance/`):** incorpora aditivamente `server/discover` (`SEP-2575`), preferência por CIMD (`SEP-991`) sobre DCR (`RFC 7591`) e salvaguardas de MRTR `input_required` (`SEP-2322`: teto `1..10` rodadas anti-`LLM10` e consentimento humano explícito `ASI02`), preservando `100%` dos invariantes de `2025-11-25` (`URL Mode Elicitation` `SEP-1036`, `-32042`, proibição de *Form Mode* para credenciais/pagamentos e TOFU `SHA-256` sobre "tools/list") e os tetos de bytes vigentes, coberto por `tests/harness/test_rule_content.py`.
- **Bump sincronizado para `0.14.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`) e `tests/harness/test_public_catalog.py`.

## [0.13.0] - 2026-12-31

### Adicionado

- **Sensor determinístico `oss-hygiene` em 2 camadas (`harness/packs/github/scripts/check_oss_hygiene.py`):** script `100%` `stdlib-only` (`0` imports de `scripts/harness/`, `shell=False`, `timeout=30`, leitura limitada anti-TOCTOU cross-OS) que bloqueia caminhos absolutos de máquina (`oss-host-path`), IPs privados RFC 1918 (`oss-private-ip`), domínios internos `.local`/`.internal`/`.corp`/`.lan` (`oss-internal-domain`) e e-mails pessoais não canônicos (`oss-personal-email`) com suporte a `oss-hygiene: allow` na linha exata, combinado com denylist privada estritamente fora do Git (`.harness/oss-denylist.local`, `KUARA_OSS_DENYLIST_FILE` ou `KUARA_OSS_DENYLIST`) com zero eco do termo casado em logs (`oss-private-denylist`) e guarda anti-versionamento (`oss-denylist-tracked`), coberto por `tests/harness/test_oss_hygiene.py`.
- **Empacotamento opt-in no pack `github` e guia de adoção (`docs/oss-hygiene.md`):** registra o gate `oss-hygiene` (`fast = true`, `requires_glob = ".harness/oss-hygiene.toml, oss-hygiene.toml"`) em `harness/packs/github/pack.toml` com impacto `+0` bytes no orçamento de frontmatter (`ADR-0011`), ativa `repo-oss-hygiene` em `harness.toml` + `oss-hygiene.toml` no próprio repositório e ignora `.harness/oss-denylist.local` e `*.oss-denylist.local` em `.gitignore`.

### Alterado

- **Checklist `PUBLIC_REPO_HYGIENE` nos revisores/skills e regra de `progress.md`:** adiciona o critério semântico `PUBLIC_REPO_HYGIENE` em `plugin/skills/review/` (preservando a Revisão Inferencial de UI e o limite `<= 5.000` B LF), `plugin/agents/code-reviewer.md`, `plugin/agents/security-auditor.md` e `plugin/skills/issue-craft/`, e proíbe caminhos absolutos de host em `specs/*/progress.md` via `plugin/skills/spec-driven/`.
- **Saneamento inicial do `kuara`:** remove caminhos absolutos de máquina em `specs/*/progress.md` (substituídos por nomes relativos de worktree) e troca o exemplo de prefixo legado em `plugin/skills/issue-craft/` e `tests/harness/test_issue_craft.py` pelo placeholder neutro `[APP-042]`.
- **Bump sincronizado para `0.13.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`) e constantes de versão nos testes.

## [0.12.0] - 2026-12-31

### Adicionado

- **Extrator `stdlib-only` de notas de release (`harness/policies/release/scripts/extract_release_notes.py`):** lê a versão SemVer de `pyproject.toml`, valida a paridade e extrai as notas da seção correspondente em `CHANGELOG.md` (ignorando cercas de código com `## ` interno, suportando seções com ou sem data e links de referência finais, com detecção de `H2` restrita a até `3` espaços), grava `version=X.Y.Z` via `--github-output` sem ecoar o corpo em `stderr` e retorna códigos de saída determinísticos (`0`/`1`/`2`), coberto por `tests/harness/test_release_notes.py`.
- **Workflow idempotente `.github/workflows/release.yml` e template opt-in (`harness/packs/github/templates/workflows/release.yml`):** automatiza a criação de tag anotada via API REST (`git/tags` + `git/refs`) e GitHub Release (`gh release create --verify-tag`, com `--draft` e `--prerelease`) no merge em `main` e via `workflow_dispatch`, com guarda `if: github.ref == 'refs/heads/main'` no job `release`, permissões mínimas (`contents: read` no topo e `contents: write` apenas no job `release`), `concurrency` sem cancelamento, `actions/checkout` fixado por SHA-40 com `persist-credentials: false`, zero interpolação `${{` em `run:` e zero `secrets.`, idempotência via listagem de Releases (`HTTP 404` exclusivo para criação e verificação do commit da tag existente contra `GITHUB_SHA`), além das variáveis `RELEASE_NOTES_SCRIPT` e `RELEASE_DEFAULT_DRAFT` no template opt-in, coberto por `tests/harness/test_release_workflow.py`.
- **Aviso passivo `release-tag` no `doctor` (`scripts/harness/doctor.py`):** adiciona o campo `warn` em `Check`, `check_release_tag` e a saída `[WARN]` em `render` para alertar quando a versão de `pyproject.toml` é maior que a maior tag SemVer e não possui tag `v<version>`, mantendo `DOCTOR PASSED` e código de saída `0` (com omissão limpa sem `.git`, sem `git`, sem versão válida ou em falha do `git`), com testes determinísticos offline em `tests/harness/test_doctor.py`.
- **Decisão arquitetural `ADR-0012` (`docs/adr/0012-release-automation-workflow.md`):** registra a adoção do workflow `release.yml`, a mudança controlada de `tests/harness/test_workflows.py` (de apenas `ci.yml` para `ci.yml` + `release.yml`), a isenção estreita de expressões do GitHub Actions em `templates/workflows/*.yml` em `tests/harness/test_profiles.py` e a selagem humana de `harness/baseline.json` após alterações em `scripts/harness/doctor.py`.
- **Desacoplamento da versão do perímetro anti-tamper (`ADR-0013`, `docs/adr/0013-decouple-version-from-protected-harness.md`):** adiciona `resolve_kit_version()` em `scripts/harness/doctor.py` (`pyproject.toml` via `tomllib` -> `importlib.metadata.version("kuara")` -> `"unknown"`), remove a literal `KIT_VERSION` de `doctor.py` (nenhum arquivo de `harness/baseline.json` guarda versão fixa), adapta `scripts/harness/fleet.py` para instalações dinâmicas e legadas *vendored*, retira `doctor.py` da verificação de paridade de `harness/policies/release/scripts/check_changelog.py` e da dica de `harness.toml` mantendo todos os demais manifestos, e adiciona teste de contrato anti-tamper em `tests/harness/test_doctor.py`.

### Alterado

- **Regras de `github` e `release-craft`:** documenta a adoção manual do template opt-in `release.yml`, os modos de execução (`RELEASE_DEFAULT_DRAFT`, `draft`, `prerelease`), a guarda `refs/heads/main` e as limitações de tags criadas com `GITHUB_TOKEN` em `harness/packs/github/rules/github.md` e `harness/policies/release/rules/release-craft.md`.
- **Contratos de workflows e vazamento em packs:** atualiza `tests/harness/test_workflows.py` para permitir exatamente `ci.yml` (read-only) e `release.yml` (`contents: write` restrito ao job `release`) e `tests/harness/test_profiles.py` com isenção estreita para expressões completas do GitHub Actions em `templates/workflows/*.yml`.
- **Bump sincronizado para `0.12.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`) e constantes de versão nos testes (`tests/harness/test_check_structure.py`, `tests/harness/test_doctor.py`, `tests/harness/test_packaging_cli.py`, `tests/harness/test_public_catalog.py`, `tests/harness/test_version_sync.py`).

## [0.11.0] - 2026-12-31

### Adicionado

- **Nova skill `ux-ia-workspaces` (`54ª` skill do catálogo, `4ª` do pack `web-ui`):** adiciona `plugin/skills/ux-ia-workspaces/SKILL.md` (`<= 5.000 B` LF, frontmatter AAIF `<= 300 B` LF, polaridade negativa dupla, `0` scripts `.py`), `references/contrato-espacial-e-workspaces-densos.md` (Contrato Espacial em 2 Passes, teto `<= 3` painéis em `1280px`, exclusividade `Canvas | Tabela | Código` via `Tabs`, máx. `1` CTA `primary` por superfície e `<= 4` ações por barra) e `references/colapso-responsivo-e-formularios.md` (4 faixas responsivas, inspetores overlay `< 1200px`, modo claro genuíno mobile `100vw`, revisão humana `ASI09` sem reticências antes de `Inserir`, `StickySaveBar`, proibição de bloquear `paste` WCAG 3.3.8 e internals em `<details>`).

### Alterado

- **Evolução das skills de UI, tokens DTCG `2025.10`, dark mode e Smoke Visual 3-viewports:** evolui `frontend-visual-craft` (frontmatter enxugado, *Reuse Before Create* e nova referência `references/primitivos-estado-e-css.md`), `dtcg-design-tokens` (formato W3C DTCG `2025.10` OKLCH com compatibilidade de gamut sRGB, proibição de nó misto, Tailwind v4 e contrato white-label seguro sob CSP estrita blindando tokens HITL), `dataviz-accessibility-darkmode` (`color-scheme: dark`, `<meta name="theme-color">`, `<select>` nativo e paridade de modo claro mobile `100vw`) e `playwright-edge-synthetic` (frontmatter enxugado e Smoke Visual em 3 viewports `1280x800`, `768x1024`, `390x844` com WCAG 2.2 SC `2.5.8` / `2.4.11`, `bypassCSP: false` e `prefers-reduced-motion: reduce`).
- **Bump sincronizado para `0.11.0` e catálogo de `54` skills:** atualiza `harness/catalog.toml`, `harness/packs/web-ui/pack.toml`, `tools/public_catalog_editorial.pt-BR.toml`, `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`), `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py` (selado em `harness/baseline.json`), `README.md`, `docs/CATALOG.md`, `CONTRIBUTING.md`, `tests/skill_evals/cases.json` e testes determinísticos.

## [0.10.0] - 2026-12-31

### Adicionado

- **Gate diferencial AST `py-code-hygiene` no pack `python` (`harness/packs/python/scripts/check_python_hygiene.py`):** adiciona analisador `100% stdlib-only` (`Python >= 3.11`, zero imports de `scripts/harness/`, `find_root` autocontido para `SOURCE_LAYOUT`, `Thin-Repo` e `--vendored`) em modo ratchet diferencial via `git diff -U0` (com mapeamento de renomeações e arquivos novos *untracked*), modos `--all` e `--emit-sensor-report <path>` (JSON atômico `<= 1 MiB` compatível com `health_metrics.parse_sensor_report`) e `6` regras AST (`unjustified-cast`, `opaque-dict-boundary`, `cycle-hiding-import`, `function-complexity-ratchet`, `function-args-ratchet`, `private-port-protocol`) cobrindo `FunctionDef` e `AsyncFunctionDef`, com suíte determinística offline em `tests/harness/test_check_python_hygiene.py`.

### Alterado

- **Pack `python`, catálogo e Regra do Escoteiro Local (`9 -> 10` gates):** registra `py-code-hygiene` em `harness/packs/python/pack.toml` (`group = "stack"`, `fast = true`, `timeout = 120`, `requires_glob = "**/*.py"`), atualiza `docs/CATALOG.md`, regenera `contracts/catalog.pt-BR.json` (+ sidecar `.sha256`), atualiza os testes de contrato (`tests/harness/test_profiles.py`, `tests/harness/test_pack_python.py`, `tests/harness/test_check_structure.py`) e documenta a Regra do Escoteiro Local (`> 500` LOC no arquivo ou `> 80` LOC / `> 8` parâmetros na função) em `plugin/rules/behavior.md`, `plugin/agents/implementer.md`, `plugin/agents/code-reviewer.md`, `plugin/skills/review/SKILL.md` (`<= 5.000 B` LF) e `harness/packs/python/rules/python.md`.
- **Bump sincronizado para `0.10.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `contracts/catalog.pt-BR.json` (com sidecar `.sha256`) e constantes de versão nos testes.

## [0.9.0] - 2026-12-31

### Adicionado

- **Contrato público v1 do catálogo (`contracts/`):** adiciona o esquema JSON Schema Draft 2020-12 `contracts/catalog.v1.schema.json` (`additionalProperties: false` nos objetos diretos e `unevaluatedProperties: false` nos subtipos `*Item` via `allOf`), o artefato determinístico `contracts/catalog.pt-BR.json` (`6` gates, `10` guardas, `5` regras, `5` subagentes, `3` Tiers, `10` Core Packs, `6` trilhas e `53` skills) e os sidecars LF-normalized SHA-256 `contracts/catalog.v1.schema.sha256` e `contracts/catalog.pt-BR.sha256` compatíveis com `harness/packs/api-contracts/scripts/check_contract_hashes.py`.
- **Gerador e validador Draft 2020-12 `stdlib-only` em `tools/`:** adiciona `tools/public_catalog.py` (`--check` / `--write`, `--root`, `--locale`, `--json`) fora de `scripts/harness/`, com separação entre fontes canônicas dinâmicas e camada editorial curada `tools/public_catalog_editorial.pt-BR.toml` (checagem bidirecional *fail-closed*), salvaguardas de paridade Python vs. ECMA-262/Ajv2020 (`bool` vs `int`, âncora `$`, `$ref` local estrito e `format: "uri"` restrito a `https://`), contenção anti-symlink e escrita atômica.
- **Gate rápido `public-catalog`, testes determinísticos e `ADR-0010`:** registra o gate `public-catalog` em `harness.toml` (`fast = true`, `timeout = 60`), a suíte offline `tests/harness/test_public_catalog.py` e o documento `docs/adr/0010-public-catalog-contract.md` (incluindo a regra explícita de evolução assimétrica produtor-consumidor cross-repo).

### Alterado

- **Bump sincronizado para `0.9.0`:** atualiza `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md` (incluindo `ADR-0010` na tabela de ADRs), `contracts/catalog.pt-BR.json` (com sidecar `.sha256`) e constantes de versão nos testes (`tests/harness/test_check_structure.py`, `tests/harness/test_doctor.py`, `tests/harness/test_packaging_cli.py`, `tests/harness/test_public_catalog.py`, `tests/harness/test_version_sync.py`).

## [0.8.0] - 2026-12-30

### Adicionado

- **Skill universal `issue-craft` (`plugin/skills/issue-craft/`):** adiciona a skill de padronização de issues (Conventional Commits no título, corpo em 4 seções, evidência verificável para issues internos, taxonomia de labels/GitHub Issue Types, triagem humana anti-`LLM01`, higiene OSS, deduplicação prévia e rastreabilidade `Issue <-> Spec <-> PR`) com `SKILL.md` enxuto (`<= 5.000 B` LF, PT-BR, polaridade negativa AAIF) e referências em `references/issue-templates.md` e `references/triage-and-lifecycle.md`.
- **Scaffolding opt-in de GitHub Issue Forms no pack `github`:** adiciona os 3 templates YAML em `harness/packs/github/templates/ISSUE_TEMPLATE/` (`config.yml`, `bug_report.yml`, `feature_request.yml`) e o script `stdlib-only` `harness/packs/github/scripts/scaffold_issue_templates.py` (com `--target`, `--repo`, `--dry-run`, `--json`, política *no-overwrite* e contenção anti-symlink), além de testes determinísticos offline em `tests/harness/test_issue_craft.py`.

### Alterado

- **Catálogo, pack `github`, evals e manifestos (`52 -> 53` skills):** registra `issue-craft` em `harness/catalog.toml`, `harness/packs/github/pack.toml`, `harness/packs/github/rules/github.md`, `docs/CATALOG.md`, `CONTRIBUTING.md`, `README.md`, manifestos de plugin/marketplace e suíte `tests/skill_evals/` (casos positivos e negativos determinísticos).
- **Bump sincronizado para `0.8.0`:** atualiza `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `uv.lock` e constantes de versão nos testes (`tests/harness/test_version_sync.py`, `tests/harness/test_packaging_cli.py`, `tests/harness/test_check_structure.py`).

## [0.7.3] - 2026-12-30

### Alterado

- **URL canônica da organização (`dominato-labs/kuara`):** atualiza a URL canônica do repositório para `https://github.com/dominato-labs/kuara` em `pyproject.toml`, `README.md`, `harness/mcp-catalog.toml`, `scripts/harness/check_structure.py` (`CANONICAL_REPO_URL`), manifestos de marketplace (`plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`) e suíte de testes de estrutura/empacotamento.

## [0.7.2] - 2026-12-30

### Corrigido

- **Resolução de runtime `scripts/harness/` nos scripts de packs em consumidores *Thin-Repo*:** atualiza os `5` scripts dependentes de `check_secrets.py` (`check_contract_hashes.py`, `check_data_contracts.py`, `check_spark_antipatterns.py`, `check_pbip_sanity.py`, `check_dabs_sanity.py`) e os `2` scripts dependentes de `_shell_tokens.py` (`check_github_workflows.py`, `terraform_guard.py`) para resolver o runtime autorizado a partir de `--vendored`, checkout canônico, `KUARA_HARNESS_ROOT` (propagado por `scripts/harness/verify.py`), pacote `kuara` instalado (`kuara.cli` / `importlib.util.find_spec`) e diretórios de instalação isolada (`uv tool` / `pipx` / `PATH`), mantendo contenção anti-symlink e *fail-closed*; atualiza os *fix hints* de `verify.py`, `check_structure.py` e `config.py` para orientar `kuara hook` / `kuara init` em modo *Thin-Repo*.
- **Falsos positivos de a11y em `harness/packs/web-ui/scripts/check_web_ui.py`:** ignora arquivos de teste (`*.test.*`, `*.spec.*`), diretórios de teste/fixtures (`test/`, `tests/`, `__tests__/`, `e2e/`, `fixtures/`) e documentação estática (`docs/`) na coleta de `ui_files` e `token_files`, preservando a coleta de `*axe*.spec.*` / `*a11y*.spec.*` e 100% da detecção em código de produção.

## [0.7.1] - 2026-12-30

### Corrigido

- **Fallback de `core.toml` e scanners core em consumidores *Thin-Repo* (`kuara verify`):** corrige `scripts/harness/config.py` para fazer fallback automático para o `harness/core.toml` e packs/policies do pacote instalado ao carregar `.harness/config.toml` em modo *Thin-Repo* (mantendo *fail-closed* quando `.harness/runtime/` existe em modo `--vendored` e `.harness/core.toml` está ausente); propaga `--repo-root` e `--config` em `scripts/harness/verify.py` para todos os scanners core (`check_secrets.py`, `check_untrusted.py`, `check_controls.py`, `check_code_risks.py`, `check_structure.py`) e ajusta o hint de reexecução em modo *Thin-Repo* para `kuara verify`.
- **UX de recomendação em `scripts/harness/catalog.py`:** atualiza `Suggested command:` emitido por `kuara recommend` para `kuara init ...` em vez de `python scripts/harness/cli.py init ...`.

## [0.7.0] - 2026-12-30

### Adicionado

- **Orçamento agregado de contexto, polaridade negativa e conformidade AAIF (`CTX-01..03`, `docs/adr/0009-wave-p3-context-aaif-evals.md`):** adiciona `check_context_budget` em `scripts/harness/check_structure.py` impondo `Quente + Morna <= 48.000 B` LF na base canônica, somatório de frontmatters ativos `<= 6.500 B` LF por perfil (`1..3`) e por diretório de skills em consumidores (`.agents/skills/`, `.claude/skills/`), proteção anti-regressão contra `**/*.py` em `harness/packs-contrib/databricks/rules/databricks.md`, validação AAIF/`agentskills.io` `stdlib-only` (`SKILL_MAX_BYTES = 5_000`, `AAIF_ALLOWED_FRONTMATTER_KEYS`, `COMPATIBILITY_MAX = 500`), suporte opcional a `skills-ref` (*Prefer Binary, Fallback `stdlib`*) e a suíte `tests/harness/test_skill_polarity.py`.
- **Delta Specs brownfield e camada fria `docs/solutions/` (`P3.3`):** estende `scripts/harness/validate_spec.py` (standalone `stdlib-only`) para aceitar seções opcionais `## ADDED`, `## MODIFIED` e `## REMOVED` (rejeitando duplicadas ou vazias e expondo `delta_sections` no `--json`) e cria `docs/solutions/README.md` e `docs/solutions/_template.md` em PT-BR.
- **Suíte determinística offline `tests/skill_evals/` (`CTX-04`):** adiciona catálogo `tests/skill_evals/cases.json` cobrindo `52/52` skills (`104` casos positivos e negativos alinhados a `CTX-02`) e `5` casos de obediência às regras críticas (`OBED-01`..`OBED-05`), além de `tests/skill_evals/eval_runner.py` (com exportador puro `export_promptfoo_config()` para `promptfoo`/`agent-skills-eval`), `tests/skill_evals/test_skill_triggers.py` e `tests/skill_evals/test_rule_obedience.py`.

### Alterado

- **Fatiamento Progressive Disclosure e enxugamento PT-BR (`CTX-02`, `CTX-03`, `CTX-05`):** fatia as `22` skills `> 5.000 B` movendo detalhes para `references/*.md` em PT-BR (`52/52` skills com `SKILL.md <= 5.000 B` LF), adiciona polaridade negativa em `52/52` skills e `compatibility:` em `21` skills, atualiza `_skill_bundle_text` em `tests/harness/test_rule_content.py` para leitura combinada e enxuga as `4` regras core em `plugin/rules/` (`24.638 B -> 17.436 B` LF) preservando `100%` do idioma PT-BR.
- **Documentação e bump sincronizado para `0.7.0`:** atualiza `README.md`, `docs/CATALOG.md`, `scripts/harness/doctor.py`, `uv.lock`, manifestos de pacote/plugin e testes de versão (`ADR-0009`).

## [0.6.0] - 2026-12-30

### Adicionado

- **Padrão *Prefer Binary, Fallback `stdlib`* nos 9 domínios de gates (`TOOL-01..09`, `docs/adr/0008-prefer-binary-fallback-stdlib.md`):** adota descoberta segura local (`shutil.which` + `<root>/node_modules/.bin/` validado anti-symlink com contenção em `resolved_root`), invocação `shell=False` com `timeout` explícito e fallback `stdlib-only` garantido sem instaladores automáticos (`npx -y`, `uvx`, `pip install`, `@latest`), coberto transversalmente por `tests/harness/test_binary_tools_contract.py`.
- **Novos gates e verificadores especializados:** adiciona `harness/packs/python/scripts/run_typecheck.py` (`ty -> basedpyright -> pyright`), `node-dead-code` (`knip`) em `harness/packs/node/scripts/run_node_gate.py`, `web-ui-sanity` (`harness/packs/web-ui/scripts/check_web_ui.py` com `biome`/`stylelint`/`playwright` + `@axe-core/playwright` e analisador CSS/DTCG/WCAG `stdlib`), `openapi-lint` (`harness/packs/api-contracts/scripts/check_openapi_contracts.py` com `vacuum`/`oasdiff` e validador `stdlib`), `pbip-bpa` (`harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py` com `TabularEditor3`/`TabularEditor` e `SKIP` limpo em Linux zero-.NET) e `ai-agents-sanity` (`harness/packs/ai-agents/scripts/check_ai_agents.py` com `promptfoo` local e validação estática de schemas).

### Alterado

- **Segurança offline em `secrets`, `github`, `python`, `node` e `terraform`:** integra `zizmor`/`actionlint` preservando `FINOPS-001..010` e `AGENT-CI-001..004` em `check_github_workflows.py` (`TOOL-01`); integra `gitleaks detect --no-git` e `trufflehog filesystem --no-verification --no-update --json` com pós-filtragem `[secrets]`, deduplicação e `--no-external-tools` em `scripts/harness/check_secrets.py` (`TOOL-02`); adiciona `osv-scanner` preferencial compartilhando waivers `[[audit.exceptions]]` em `audit_deps.py` (`TOOL-03`); endurece `load_package_scripts` (`MAX_PACKAGE_JSON_BYTES = 1_000_000`, bloqueio de symlink/escape) e prioriza `biome`/`oxlint` em `node-lint` (`TOOL-04`); expande `check_terraform_sanity.py` para `*.tofu` e `tflint`/`trivy config` (`TOOL-06`).
- **Documentação e bump sincronizado para `0.6.0`:** atualiza `README.md`, `docs/CATALOG.md`, `scripts/harness/doctor.py` e manifestos de pacote/plugin (`ADR-0008`).

## [0.5.0] - 2026-12-30

### Adicionado

- **Reorganização dos 16 packs em 3 camadas e aliases retroativos (`docs/adr/0007-packs-3layers-policies-and-mcp-tofu.md`):** separa os packs em Camada 1 (`harness/packs/`, `10` Core Packs agnósticos de vendor com consolidação `ai-agents`), Camada 2 (`harness/policies/`, `2` Policies declarativas `research` e `release` ativadas via `[policies.research]` / `[policies.release]`, padrão `enabled = false`) e Camada 3 (`harness/packs-contrib/`, `3` Contrib Packs `azure-cloud`, `databricks`, `bi-pbip`), com deduplicação e compatibilidade retroativa em `scripts/harness/config.py`, `scripts/harness/init.py`, `scripts/harness/verify.py` e `scripts/harness/check_structure.py`.
- **Gate AST `bff-security` e runner multi-lockfile `node`:** adiciona `harness/packs/web-bff/scripts/check_bff_security.py` (`stdlib-only`, verificando prefixo `__Host-`, flags `HttpOnly`/`Secure`, CSRF e armazenamento de JWT) e `harness/packs/node/scripts/run_node_gate.py` (`pnpm`, `yarn`, `bun`, `npm` com detecção via `detect_node_package_manager` e skip limpo de scripts opcionais ausentes).
- **Verificação TOFU offline de schemas MCP (`MCP-02`):** adiciona `"remote-https-unpinned"` a `PINNING_MODES`, implementa `compute_tools_list_sha256`, `load_mcp_schemas_lock` (*fail-closed* contra symlinks, traversal e lockfiles `> 1 MiB`) e `verify_mcp_schemas` em `scripts/harness/mcp_catalog.py`, além das flags `--verify-mcp-schemas` e `--mcp-payloads-dir` em `scripts/harness/doctor.py`.

### Alterado

- **Desacoplamento `MCP-03` e heurísticas de `catalog.py`:** remove `microsoft-learn` de `terraform` e `databricks-*` de `data-engineering`/`data-contracts`; corrige falsos positivos/negativos em `scripts/harness/catalog.py` (`*.py` avulsos, `poetry.lock`/`Pipfile`, `@angular/core`/`angular.json`, `web-bff` standalone, `*.tofu`, YAML sem marcador ODCS, novos SDKs de IA e `"fabric"` genérico) e atualiza globs de `terraform.md` e `databricks.md` e tradução PT-BR de `py-alembic`.
- **Classificação honesta em `harness/mcp-catalog.toml`:** reclassifica os `7` servidores `streamable-http` sem snapshot SHA-256 em disco para `"remote-https-unpinned"`.
- **Cobertura anti-tamper, release e documentação:** amplia `scripts/harness/_guards_integrity.py` para proteger `.harness/policies` e `.claude/rules/policies` em repositórios consumidores, inclui `"harness/packs-contrib/"` e `"harness/policies/"` em `harness/policies/release/scripts/check_changelog.py`, e sincroniza `README.md`, `docs/CATALOG.md` e manifestos para `0.5.0` (`ADR-0007`).

## [0.4.0] - 2026-12-30

### Adicionado

- **Operação multi-repositório `kuara fleet` (`ARCH-07b`):** adiciona `scripts/harness/fleet.py` (`stdlib-only`) com os subcomandos `status` e `upgrade` sobre `--repos`, `--manifest` (TOML/JSON) e `--root`, operando em `--dry-run` por padrão, preservando arquivos `project-owned`, respeitando modos `thin-repo`/`vendored` e provedores existentes, bloqueando `SOURCE_LAYOUT`, isolando `state_dir` em `0o700` e incluindo `"fleet.py"` em `OMITTED_CONSUMER_SCRIPTS` de `scripts/harness/init.py`.
- **Módulo compartilhado de tokenização shell (`ARCH-05`):** extrai o módulo plano `stdlib-only` `scripts/harness/_shell_tokens.py` (segmentação top-level, tokenização tolerante a aspas desbalanceadas, subshells `$(...)`/backticks e resolução segura nos quatro contextos de execução com validação anti-symlink) e migra os três consumidores (`scripts/harness/guards.py`/`_guards_shell.py`, `harness/packs/terraform/scripts/terraform_guard.py` e `harness/packs/github/scripts/check_github_workflows.py`).
- **ADR de controles da Onda P1-B (`docs/adr/0006`):** documenta `ARCH-02`, `ARCH-05`, `ARCH-06`, `ARCH-07a`, `ARCH-07b`, a restrição de módulos planos sob `scripts/harness/`, o bump SemVer `0.3.0 -> 0.4.0` e a fatia humana consolidada (`scripts/harness/cli.py`, `src/kuara/cli.py` e `harness/baseline.json`).

### Alterado

- **Tabelas semânticas declarativas de dialetos (`ARCH-02`):** substitui as cadeias `.replace()` implícitas em `scripts/harness/dialect.py` por `_TranslationRule`, `_apply_translation_rules` e tabelas imutáveis (`MappingProxyType` e tuplas) com cobertura determinística verificada sobre símbolos e caminhos de `plugin/`.
- **Decomposição de `payload.py` e fatiamento plano com *lazy import* em `guards.py` (`ARCH-06`):** reduz a complexidade ciclomática de `scripts/harness/payload.py::parse` e das guardas críticas para `CC <= 20`, divide `scripts/harness/guards.py` em seis módulos planos `scripts/harness/_guards_*.py` (`paths`, `shell`, `secrets`, `egress`, `integrity`, `workflow`) preservando fachada retrocompatível (`_facade()`, `ALL`, `CONFIRM`) e aplica *lazy import* por domínio para eventos `Read`/`Edit`/`Write` em `guards.py`/`hook.py`.
- **Modularização da UI do `spec-board-mcp` (`ARCH-07a`):** divide `packages/spec-board-mcp/src/ui/shell.ts` em 10 módulos coesos (`types`, `state`, `dom`, `header`, `tab-overview`, `tab-tasks`, `tab-specs`, `tab-progress`, `controller` e fachada `shell.ts`), mantendo builders DOM seguros sem `innerHTML`/`eval`, CSP `default-src 'none'`, geração de `dist/` via `scripts/verify.mjs` e aderência a `harness/mcp-catalog.toml`.

## [0.3.0] - 2026-12-29

### Adicionado

- **Manifestos nativos raiz de marketplace e extensão (`P1.1`):** adiciona `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json` e `gemini-extension.json` com licença `MIT`, URLs canônicas, zero placeholders e zero `mcpServers`/`.mcp.json`/`mcp_config.json`, preservando `plugin/plugin.json` intacto; estende `harness/packs/release-craft/scripts/check_changelog.py` e `scripts/harness/check_structure.py` (`check_native_manifests`, `leak_files`) para validar sincronia SemVer de todos os manifestos e `src/kuara/__init__.py`.
- **Modo Thin-Repo padrão e subcomando `kuara hook` (`P1.2`):** torna o modo Thin-Repo padrão em `kuara init` (omitindo `.harness/runtime/*.py` e `.harness/core.toml`, mantendo `--vendored` como opção secundária), adiciona `kuara hook <pre|post|session-start|stop> --agent <antigravity|claude> [--repo-root <dir>]` em `src/kuara/cli.py`, separa `repo_root` e `harness_root` em `scripts/harness/hook.py`, `scripts/harness/verify.py` e `scripts/harness/doctor.py`, e centraliza `resolve_repo_root` com rejeição *fail-closed* de symlinks e caminhos inválidos.
- **Fonte canônica única das regras de projeto em `.harness/project/` (`ARCH-01`):** projeta `.harness/project/{product,tech,structure,anti-patterns}.md` como fonte editável única com ponteiros `@../../../.harness/project/<nome>.md` em `.claude/rules/project/` e checagem de paridade SHA-256 contra `.agents/rules/` em `scripts/harness/check_structure.py` (`check_project_rules_parity`).
- **ADR de controles da Onda P1-A (`docs/adr/0005`):** documenta `P1.1`, `P1.2`, `ARCH-01`, `ARCH-04`, o bump SemVer `0.3.0`, a blindagem de `src/kuara/cli.py` e o sequenciamento Etapa A -> Etapa B -> Etapa C para selagem humana.

### Alterado

- **Materialização determinística de scripts compartilhados no build (`ARCH-04`):** remove as cópias versionadas duplicadas `plugin/scripts/validate_spec.py` e `plugin/scripts/check_secrets.py`, materializando-as a partir de `scripts/harness/` em `src/kuara/_build_backend.py` durante a geração determinística de wheel e sdist e atualizando `scripts/harness/check_structure.py` para rejeitar duplicatas no checkout fonte.
- **Blindagem de `src/kuara/cli.py` (`P1.2` Etapa B):** inclui `src/kuara/cli.py` no perímetro protegido de `harness_integrity` em `scripts/harness/guards.py` e no monitoramento de `scripts/harness/check_tamper.py` no `SOURCE_LAYOUT`.

## [0.2.0] - 2026-12-29

### Adicionado

- **Roteamento declarativo de subagentes (`SEC-08`):** suporte à seção `[subagent_routing]` em `harness/core.toml` e `scripts/harness/config.py` (`SubagentRoutingConfig`, validação estrita de tokens, mesclagem aditiva segura com rejeição de conflito entre tokens leves e pesados/bloqueados e `load_subagent_routing`) e parametrização de `subagent_routing(event, config_path=None)` em `scripts/harness/guards.py` e `scripts/harness/hook.py` com falha fechada em `ConfigError`.
- **Expansão somente leitura do catálogo MCP (`MCP-04`):** adiciona `3` novos servidores curados em `harness/mcp-catalog.toml` — `dbhub` (`@bytebase/dbhub@2.9.0` com `--config .harness/dbhub.readonly.toml`), `sentry-mcp` (`@sentry/mcp-server@4.9.0` com `--skills=inspect`) e `linear-readonly` (`https://mcp.linear.app/mcp/readonly`) — totalizando `14` servidores (`13` first-party + `context7`), 100% RO e validados passivamente sem escrever configs MCP do usuário.
- **Metadados de licença MIT e empacotamento PEP 639 (`LIC-01`..`LIC-03`):** declara `license = "MIT"`, `license-files = ["LICENSE"]`, `authors` e `classifiers` em `pyproject.toml`; atualiza `src/kuara/_build_backend.py` para emitir `Metadata-Version: 2.4` com `License-Expression: MIT`, `License-File: LICENSE`, `<dist-info>/licenses/LICENSE` no wheel/RECORD/`prepare_metadata_for_build_*` e `LICENSE` na raiz do sdist determinístico (`stdlib-only`); adiciona `license`, `repository` e `homepage` em `plugin/plugin.json` e `license: MIT` no frontmatter das `52` skills em `plugin/skills/*/SKILL.md`.
- **ADR de controles da Onda P0 (`docs/adr/0004`):** documenta `SEC-01`..`SEC-08`, `LIC-01`..`LIC-03`, `MCP-01`/`MCP-04`, o bump `0.2.0` e o fluxo de selagem humana de `harness/baseline.json` via `check_tamper.py --update`.

### Corrigido

- **Hardening de `data_egress` (`SEC-01`..`SEC-04`):** fecha bypasses em `curl`/`curl.exe` (métodos `-X<METHOD>` colados, `--request=<METHOD>`, `DELETE` e prefixos longos `--data-raw=`, `--data-urlencode=`, `--data-ascii=`, `--json=`, `--form-string=`, `--upload-file=`), endurece `_is_loopback_only_target` (parsing de flags com valor, `--url` e modo `is_pwsh` exigindo 100% de alvos `http(s)://` em loopback explícito), bloqueia `--method` e `--body-file`/`--body-data` em `wget`/`wget.exe` e bloqueia clientes HTTP inline em Python (`urllib.request`, `http.client`, `requests`, `httpx`) e Node.js (`fetch`, `http.request`, `https.request`) para destinos fora de loopback explícito, preservando paridade *fail-closed* Antigravity/Claude.
- **Hardening de `dangerous_shell` e `exfil_url` (`SEC-05` e `SEC-06`):** bloqueia `rm.exe` recursivo/forçado fora de alvos seguros, chaves coladas `/s/q` e `/q/s` em `rd`/`rmdir`/`del`/`erase` (e `.exe`), abreviações PowerShell de `-Recurse` + `-Force` em `Remove-Item`/`ri` (preservando `-f`/`-Filter`) e imagens Markdown ou embeds HTML auto-carregáveis externos com query string (`?`) ou fragmento (`#`) em eventos `write`.
- **Isolamento de `STATE_DIR` por UID em POSIX (`SEC-07`):** em `scripts/harness/hook.py` e `scripts/harness/cli.py`, resolve `STATE_DIR` para `kuara-<uid>` com criação `0o700` e validação `lstat()` (sem symlink, diretório regular, `st_uid == os.getuid()` e `(st_mode & 0o077) == 0`) em POSIX e `kuara` no Windows, com resposta *fail-closed* em `PreToolUse`.
- **Referências do `spec-board-mcp` (`MCP-01`):** corrige `maintainer = "kuara"`, `official_docs_url = "https://github.com/MatheusR0drigues/kuara"` e caminhos `/path/to/kuara/packages/spec-board-mcp/dist/server.mjs` em `harness/mcp-catalog.toml`.

## [0.1.0] - 2026-12-29

### Adicionado

- **Bootstrap open source do Kûara (`kuara`) a partir do núcleo limpo `ai-harness v0.27.0`:** extrai o runtime `stdlib-only` (`scripts/harness/`), o catálogo multi-provedor unificado (`Google Antigravity` + `Claude Code`), `52` skills em PT-BR, `5` subagentes nativos, `16` packs opt-in (`harness/packs/`), `10` guardas `PreToolUse` *fail-closed*, `4` hooks de ciclo de vida, catálogo MCP curado (`harness/mcp-catalog.toml`), pacote companheiro `packages/spec-board-mcp/` e a suíte determinística de regressão (`tests/harness/`).
- **Empacotamento e CLI `kuara` (`src/kuara/`):** backend PEP 517/660 `stdlib-only` (`kuara._build_backend`) e CLI `kuara` (`init`, `verify`, `doctor`, `catalog`, `recommend`) prontos para `uvx` e distribuição open source sob licença MIT.
- **ADRs fundacionais consolidados (`docs/adr/0001`..`0003`):** consolida a governança de integridade (`scripts/harness/cli.py` protegido, `harness/baseline.json` SHA-256), a arquitetura multi-provedor sem espelhos externos, os perfis de contexto, os packs e o catálogo MCP sem carregar o histórico de `50` specs e `74` ADRs do repositório de origem.
