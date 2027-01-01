<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme-banner-light.svg">
    <img alt="Kûara — Harness de engenharia de software open source para Google Antigravity, Claude Code e OpenAI Codex" src="docs/assets/readme-banner-light.svg" width="100%">
  </picture>
</p>

# Kûara (`kuara`)

Harness de engenharia de software open source multi-provedor para **Google Antigravity**, **Claude Code** e **OpenAI Codex**, versão **0.19.0** ([CHANGELOG](CHANGELOG.md), licença [MIT](LICENSE)).

O **Kûara** (`kuara`) transforma qualquer repositório em um ambiente seguro e verificável para agentes: regras universais em PT-BR, `55 skills` sob demanda, `5 subagentes` nativos, hooks de ciclo de vida, `10` guardas de segurança em tempo real e gates determinísticos — extraído do núcleo limpo do `ai-harness v0.27.0` ([ADR-0001](docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md), [ADR-0002](docs/adr/0002-multi-provider-unified-runtime-and-packaging.md)).

> [!NOTE]
> Em runtime, todos os scripts do harness (`scripts/harness/`, `plugin/scripts/` e `harness/packs/`) dependem apenas da biblioteca padrão do Python (`>= 3.11`, `[project] dependencies = []`). Ferramentas como `pytest`, `ruff` e `pyright` são usadas apenas no desenvolvimento do próprio Kûara via `uv`.

---

## O que o Kûara entrega

- **Núcleo multi-provedor unificado ([ADR-0002](docs/adr/0002-multi-provider-unified-runtime-and-packaging.md)):** suporta **Google Antigravity**, **Claude Code** e **OpenAI Codex** a partir de uma única fonte canônica (`scripts/harness/dialect.py`, `--agent antigravity|claude|codex|all|auto`), compartilhando um único `<alvo>/.harness/` e `AGENTS.md` (importado por `CLAUDE.md` via `@AGENTS.md`).
- **Pacote e CLI `kuara` (`src/kuara/`):** empacotamento PEP 517/660 `stdlib-only` (`kuara._build_backend`, `requires = []`) expondo `kuara init`, `kuara verify`, `kuara doctor`, `kuara catalog` e `kuara recommend`.
- **Integridade mecânica e catálogo completo ([ADR-0001](docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md), [ADR-0003](docs/adr/0003-context-profiles-packs-and-mcp-governance.md), [ADR-0007](docs/adr/0007-packs-3layers-policies-and-mcp-tofu.md), [ADR-0008](docs/adr/0008-prefer-binary-fallback-stdlib.md), [ADR-0009](docs/adr/0009-wave-p3-context-aaif-evals.md)):** `10` guardas `PreToolUse` *fail-closed*, baseline SHA-256 (`harness/baseline.json`), `55 skills`, `5 subagentes`, `13` packs em 2 camadas (`10` Core + `3` Contrib) e `2` Policies declarativas (`[policies.research]`, `[policies.release]`), catálogo MCP curado (`harness/mcp-catalog.toml`) com verificação TOFU `--verify-mcp-schemas` e servidor companheiro `packages/spec-board-mcp/`.
- **Padrão *Prefer Binary, Fallback `stdlib`* (`TOOL-01..09`, [ADR-0008](docs/adr/0008-prefer-binary-fallback-stdlib.md)):** os `9` domínios de gates aproveitam binários locais seguros quando presentes (`PATH` ou `<root>/node_modules/.bin/` validado anti-symlink, `shell=False`, `timeout` explícito e zero `npx -y`/`uvx`/`@latest`), mantendo 100% de fallback `stdlib-only` e regras exclusivas do Kûara.
- **Orçamento de contexto, AAIF, Delta Specs e Skill Evals ([ADR-0009](docs/adr/0009-wave-p3-context-aaif-evals.md)):** teto agregado de contexto (`CTX-01`: base `Quente + Morna <= 48.000 B` LF, frontmatters ativos `<= 6.500 B` LF), polaridade negativa em `55/55` skills (`CTX-02`), Progressive Disclosure AAIF/`agentskills.io` (`SKILL.md <= 5.000 B` LF com `references/*.md` e `skills-ref` opcional, `CTX-03`), regras core enxutas em PT-BR (`CTX-05`), Delta Specs brownfield (`## ADDED`/`## MODIFIED`/`## REMOVED`), camada fria `docs/solutions/` e suíte determinística offline `tests/skill_evals/` (`CTX-04`).

---

## Como a arquitetura funciona

| Superfície | Origem no repo | Onde atua | O que entrega |
| :--- | :--- | :--- | :--- |
| **Kit Local (standalone)** | `scripts/harness/` + `harness/` + `plugin/` | Cada repositório alvo, via `kuara init` / `cli.py init` | Core Bundle e packs em `<alvo>/.agents/`, `<alvo>/.claude/` e `<alvo>/.codex/` conforme os provedores ativos, hooks, baseline `<alvo>/.harness/baseline.json` e config `<alvo>/.harness/config.toml`. Com `--vendored`, inclui `<alvo>/.harness/core.toml` e `<alvo>/.harness/runtime/`. |
| **Plugin Distribuível** | `plugin/` | Catálogo de plugin (`kuara`) | Catálogo completo: regras universais, `55 skills`, `5 subagentes` e scripts auxiliares (`check_secrets.py`, `validate_spec.py`, `pr_via_rest_api.py`). **Não** injeta `hooks.json` nem altera `mcp_config.json`. |

### Core Bundle (projetado em todo repositório)

| Tipo | Itens |
| :--- | :--- |
| Regras (`4`) | `security.md`, `ai-security.md`, `behavior.md`, `testing.md` |
| Subagentes (`5`) | `researcher`, `planner`, `implementer`, `code-reviewer`, `security-auditor` |
| Skills (`6`) | `spec-fast-track`, `spec-driven`, `review`, `fix-bug`, `write-tests`, `git-worktree-flow` |

---

## Estrutura do repositório

| Caminho | Finalidade |
| :--- | :--- |
| `src/kuara/` | CLI `kuara` e backend PEP 517/660 `stdlib-only` (`_build_backend.py`, `cli.py`). |
| `plugin/` | Catálogo distribuível: `plugin/plugin.json`, `plugin/rules/`, `plugin/skills/` (55), `plugin/agents/` (5) e `plugin/scripts/`. |
| `scripts/harness/` | Runtime `stdlib-only`: CLI, dispatcher de hooks (`hook.py`), guardas (`guards.py`), scanners, `catalog.py`, `verify.py`, `doctor.py`, `check_tamper.py` e `init.py`. |
| `harness/core.toml` | Baseline obrigatório com `required_gates` e `required_guards`, mesclado antes do `harness.toml` de cada projeto. |
| `harness/catalog.toml` | Manifesto declarativo de perfis (`1..3`), packs e skills (`core`, `profile`, `constellation`, `standalone`, `meta`). |
| `harness/mcp-catalog.toml` | Catálogo declarativo *First-Party First* de servidores MCP curados para recomendação opt-in e auditoria passiva. |
| `harness/baseline.json` | Hashes SHA-256 (LF) dos arquivos protegidos do kit para detecção de adulteração ([ADR-0001](docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md)). |
| `harness/templates/` | Sementes `project-owned` usadas pelo `init.py` (`AGENTS.md`, `harness.toml`, `hooks.antigravity.json`, `product.md`, `tech.md`, `structure.md`, `anti-patterns.md`, `links.txt`). |
| `harness/packs/` | `10` Core Packs opt-in agnósticos de vendor (`stack`, `domain`, `ci`). |
| `harness/packs-contrib/` | `3` Contrib Packs especializados de vendor (`azure-cloud`, `databricks`, `bi-pbip`). |
| `harness/policies/` | `2` Policies declarativas opt-in (`[policies.research]`, `[policies.release]`). |
| `harness.toml` | Configuração deste repositório: gates do grupo `harness` e escopo dos scanners locais. |
| `.agents/hooks.json` | Hooks ativos protegendo o próprio Kûara (`CWD = .agents/`, comandos sem aspas duplas). |
| `packages/spec-board-mcp/` | Servidor MCP `stdio` local somente leitura para o contrato `spec-state.v1`. |
| `docs/` | ADRs (`docs/adr/`), soluções (`docs/solutions/`), [catálogo de perfis/packs/skills](docs/CATALOG.md), [guia de setup](docs/agent-setup.md), [princípios](docs/harness-principles.md) e [modelo de ameaças](docs/llm-threat-model.md). |
| `tests/` | Suíte determinística (`tests/harness/`, `tests/skill_evals/`) e fixtures (`tests/fixtures/`), sem rede real, relógio real ou `sleep`. |
| `tools/` | Instalador multi-provedor [install.py](tools/install.py) e utilitários de diagnóstico. |

---

## Guia rápido de uso

### 1. Instalar o kit em um repositório (`kuara init` / `cli.py init`)

Consulte o roteiro de 1 prompt em [INSTALL_WITH_AGENT.md](INSTALL_WITH_AGENT.md) e o catálogo completo em [docs/CATALOG.md](docs/CATALOG.md):

```powershell
# Inspecionar sinais do projeto e obter recomendação determinística
kuara recommend --target <caminho-do-projeto> --json

# Simular sem gravar arquivos (multi-provedor: antigravity, claude, codex, all ou auto)
kuara init --target <caminho-do-projeto> --agent all --profile 2 --packs python --dry-run

# Instalar ou atualizar com --force
kuara init --target <caminho-do-projeto> --agent antigravity --profile 2 --packs python,web-bff --skills verify-app
```

No destino (`<alvo>`), a infraestrutura fica em `<alvo>/.harness/`. No modo padrão, instale `kuara` de forma persistente no `PATH` do cliente e valide com `kuara doctor` e `kuara verify`. Com `--vendored`, mantenha Python 3.11 ou superior disponível como `python` no `PATH` do cliente e valide com `python .harness/runtime/doctor.py` e `python .harness/runtime/verify.py`.

Para adotar no Codex, selecione `--agent codex`. Depois de validar a instalação, revise a confiança dos hooks do projeto no comando `/hooks` do cliente. O marketplace do Codex usa `.agents/plugins/marketplace.json` para localizar o catálogo em `plugin/`. Para instalar também as regras de execução e os hooks do projeto, use `kuara init`.

### 2. Desenvolver e verificar dentro deste repositório

Pré-requisito: `uv` + Python `>= 3.11`.

```powershell
uv sync
uv run python scripts/harness/verify.py
```

| Objetivo | Comando |
| :--- | :--- |
| Gate rápido (entre tarefas) | `uv run python scripts/harness/verify.py --fast` |
| Gate completo (conclusão) | `uv run python scripts/harness/verify.py` |
| Diagnóstico do ambiente | `uv run python scripts/harness/doctor.py` |
| Integridade SHA-256 dos controles | `uv run python scripts/harness/check_tamper.py` |
| Suíte de testes | `uv run pytest` |
| Lint, formatação e tipagem estrita | `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` |

---

## Controles, guardas e packs

### Guardas em tempo real (`scripts/harness/guards.py`)

Obrigatórias via `required_guards` em `harness/core.toml`:

1. `secret_in_write` — bloqueia segredos e credenciais em escritas, edições, prompts e argumentos MCP.
2. `sensitive_file` — bloqueia leitura/busca em `.env*`, chaves privadas e credenciais locais.
3. `privileged_config` — protege `.agents/hooks.json`, `harness/core.toml`, `harness/baseline.json`, configs MCP e `~/.gemini/config/`.
4. `dangerous_shell` — bloqueia comandos destrutivos e mutações em caminhos protegidos.
5. `data_egress` — bloqueia envio de arquivos/dados para fora via clientes de rede e sockets.
6. `exfil_url` — bloqueia URLs remotas com payloads codificados em Markdown/HTML ou shell.
7. `subagent_routing` — exige modelos leves em tarefas delegadas de pesquisa/execução fechada.
8. `git_workflow` — bloqueia edições/commits diretos em `main`/`master`.
9. `harness_integrity` — impede quebra sintática, shadowing e escrita direta em `scripts/harness/cli.py`.
10. `pr_confirmation` — exige aprovação humana explícita para abertura de Pull Request.

### Core Packs (`harness/packs/`, `10`), Contrib (`harness/packs-contrib/`, `3`) e Policies (`harness/policies/`, `2`)

| Pack (Core) | Regras | Skills | Gates / hooks |
| :--- | :--- | :--- | :--- |
| `python` | `python.md` | — | `py-format`, `py-lint`, `py-types`, `py-tests`, `py-audit`, `py-determinism`, `py-test-integrity`, `py-comments`, `py-alembic`. |
| `node` | `node.md` | — | `node-lint`, `node-types`, `node-tests`, `node-audit`, `node-dead-code`. |
| `web-ui` | `ui_ux_design.md` | `dtcg-design-tokens`, `dataviz-accessibility-darkmode`, `frontend-visual-craft`, `ux-ia-workspaces` | `web-ui-sanity` (WCAG 2.2 AA, DTCG e Core Web Vitals). |
| `web-bff` | `web-bff.md` | `modular-monolith-bff`, `auth-bff-oauth` | `bff-security` (fronteira BFF, OAuth/OIDC com `__Host-` e CSRF). |
| `data-engineering` | `data-engineering.md` | `medallion-lakeflow`, `spark-delta-optimization` | `spark-antipatterns`. |
| `data-contracts` | `data-contracts.md` | `data-contracts-odcs`, `schema-drift-gatekeeper` | `data-contracts-sanity`. |
| `api-contracts` | `api-contracts.md` | `json-schema-cross-repo`, `openapi-contract-first`, `cross-repo-handoff` | `contract-hashes`, `openapi-lint`. |
| `terraform` | `terraform.md` | `terraform-iac` | `terraform-sanity` (`*.tf`/`*.tofu`) e hook `PreToolUse` (`terraform_guard.py`). |
| `ai-agents` | `ai-agents.md` | `anthropic-claude-api`, `mcp-governance`, `secure-rag-design`, `chatbot-context-memory`, `chatbot-agent-loop`, `chatbot-protocols-hitl`, `chatbot-evals-llmops` | `ai-agents-sanity`, integrações LLM, RAG com ACL, governança MCP e chatbots. |
| `github` | `rules/github.md` | `pipeline-ci-cd` | `github-workflows-lint` (`zizmor`/`actionlint`, OIDC, SHA pinning, FinOps e `AGENT-CI-*`). |

| Pack (Contrib) | Regras | Skills | Gates / hooks |
| :--- | :--- | :--- | :--- |
| `azure-cloud` | `azure-cloud.md` | `entra-fabric-oidc`, `azure-terraform-waf` | Azure WAF/CAF, AVM, Entra ID e Microsoft Fabric OIDC. |
| `databricks` | `databricks.md` | `dataops-ci-cd`, `medallion-lakeflow`, `spark-delta-optimization` | `dabs-sanity`. |
| `bi-pbip` | `bi-pbip.md` | `powerbi-pbip-tmdl`, `dataviz-accessibility-darkmode` | `pbip-sanity`, `pbip-bpa`. |

| Policy (`[policies]`) | Regras | Skills | Gates / hooks |
| :--- | :--- | :--- | :--- |
| `research` | `research-policy.md` | — | Hook `PreToolUse` (`research_guard.py`). |
| `release` | `release-craft.md` | `conventional-commits-pr`, `changelog-patch-notes` | `changelog-sanity`, `version-bump`. |

### Decisões Arquiteturais (ADRs)

| ADR | Escopo |
| :--- | :--- |
| [ADR-0001](docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md) | Bootstrap do Kûara, raiz de recuperação (`scripts/harness/cli.py`) e baseline anti-tamper |
| [ADR-0002](docs/adr/0002-multi-provider-unified-runtime-and-packaging.md) | Runtime unificado multi-provedor (`DialectAdapter`) e empacotamento `stdlib-only` |
| [ADR-0003](docs/adr/0003-context-profiles-packs-and-mcp-governance.md) | Perfis de contexto, packs de domínio, catálogo MCP e `spec-board-mcp` |
| [ADR-0004](docs/adr/0004-wave-p0-security-hardening-and-declarative-routing.md) | Hardening de segurança da Onda P0, roteamento declarativo e empacotamento PEP 639 |
| [ADR-0005](docs/adr/0005-wave-p1a-marketplace-thin-repo-and-single-source.md) | Distribuição em marketplaces, modo Thin-Repo, fonte canônica única e build (Onda P1-A) |
| [ADR-0006](docs/adr/0006-wave-p1b-arch-refactor-and-fleet.md) | Refatoração arquitetural, consolidação shell, UI modular e governança de frota (Onda P1-B) |
| [ADR-0007](docs/adr/0007-packs-3layers-policies-and-mcp-tofu.md) | Packs em 3 camadas, policies declarativas, desacoplamento `MCP-03` e pinning TOFU `MCP-02` (Onda P2-A) |
| [ADR-0008](docs/adr/0008-prefer-binary-fallback-stdlib.md) | Padrão *Prefer Binary, Fallback `stdlib`* nos 9 domínios de gates (`TOOL-01..09`, Onda P2-B) |
| [ADR-0009](docs/adr/0009-wave-p3-context-aaif-evals.md) | Orçamento agregado de contexto (`CTX-01..05`), conformidade AAIF, Delta Specs e `tests/skill_evals/` (Onda P3) |
| [ADR-0010](docs/adr/0010-public-catalog-contract.md) | Contrato v1 do catálogo público (`catalog.v1`), validador Draft 2020-12 `stdlib-only`, gate `public-catalog` e evolução assimétrica cross-repo |

---

## Repositório e Licença

- Repositório: `https://github.com/dominato-labs/kuara`
- Licença: [MIT](LICENSE)
- Contribuição e segurança: [CONTRIBUTING.md](CONTRIBUTING.md) e [SECURITY.md](SECURITY.md)
