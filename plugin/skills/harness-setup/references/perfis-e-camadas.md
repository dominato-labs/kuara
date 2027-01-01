# Perfis de Maturidade, Camadas de Memória e Packs (`harness-setup`)

Referência detalhada de arquitetura de contexto em 3 camadas, árvore de decisão dos 3 perfis de maturidade e catálogo completo de packs do **Kûara**.

## 1. Arquitetura de Memória em 3 Camadas (`Core`, `Scoped/Recall`, `Archival`)

Baseado em evidências de engenharia de contexto (estudo da ETH Zurich sobre arquivos de agente inflados, degradação por *Context Rot* de ~2% por 100k tokens, *Lost-in-the-Middle*, *Prefix Caching* e memória virtual em camadas), distribua o conhecimento do repositório segundo a frequência e o custo de carregamento:

| Camada | Papel Cognitivo | Onde Vive | Carregamento | Orçamento |
| :--- | :--- | :--- | :--- | :--- |
| **Camada Quente (`Core Memory`)** | Mapa topográfico, comandos exatos, propósito e stack | `AGENTS.md` + `.harness/project/{product,tech,structure}.md` | `always_on` (prefixo estático para *Prefix Caching*) | `AGENTS.md <= 150` linhas (teto `200`); cada regra `always_on <= 80` linhas, sem catálogos inline |
| **Camada Morna (`Scoped / Recall Memory`)** | Armadilhas passadas, regras por camada/subdomínio e estado ativo | `.harness/project/anti-patterns.md`, `.agents/rules/<escopo>.md`, `specs/<feature>/progress.md` | *Progressive Disclosure*: `trigger: model_decision` ou `trigger: glob` (ex.: `src/silver/**`) | Abaixo de `24000` bytes por arquivo; carregado só no escopo pertinente |
| **Camada Fria (`Archival Context`)** | Catálogo de tabelas, resumo de pipelines, integrações e histórico | `docs/context/<arquivo>.md` e `docs/adr/` | Sob demanda via leitura de arquivos, indexado na seção `## Mapa de Conhecimento` do `AGENTS.md` | `0` tokens no prompt base até ser explicitamente lido |

> [!IMPORTANT]
> Contratos, ontologias e esquemas consumidos em **produção** por outros sistemas ou servidores MCP vivem sempre em `contracts/` ou `schemas/` na raiz do repositório — nunca dentro de `.agents/` nem misturados em `docs/context/`. Adote **Metadata & Lineage as Code** versionando catálogos, linhagem e métricas nessa Camada Fria (`docs/context/` + `contracts/`) com ponteiros enxutos no `AGENTS.md`, evitando inchar a Camada Quente e prevenindo **Context Rot**.

## 2. Árvore de Decisão: Os 3 Perfis de Maturidade do Repositório

Avalie **4 sinais objetivos** (subdomínios/camadas independentes, catálogo de dados/APIs que não cabe na Camada Quente, contratos externos consumidos por outros repositórios e criticidade/cadência de mudança) para recomendar um perfil e confirmar com o humano:

| Dimensão | **Perfil 1 — Essencial (Low Ceremony)** | **Perfil 2 — Engenharia Padrão (Standard)** | **Perfil 3 — Domínio Rico / Plataforma (High-Context)** |
| :--- | :--- | :--- | :--- |
| **Quando escolher** | Utilitários, scripts, CLIs internas, POCs, bibliotecas pequenas (`0`–`1` sinal) | Microsserviços, APIs, BFFs, servidores MCP, apps web (`1`–`2` sinais) | Lakehouses, monólitos modulares, plataformas multi-domínio e projetos BI complexos (`3`–`4` sinais) |
| **Camada Quente (`always_on`)** | `AGENTS.md` (`<= 100` linhas) + `tech.md` + `product.md` (1 parágrafo) + `structure.md` enxuto | `AGENTS.md` + `product.md`, `tech.md`, `structure.md` completos | `AGENTS.md` como roteador estrito + `product.md`, `tech.md`, `structure.md` concisos (zero tabelas extensas inline) |
| **Camada Morna (`Scoped / Recall`)** | `anti-patterns.md` + regras dos packs ativos | `anti-patterns.md` + regras dos packs ativos | `anti-patterns.md` + packs + regras segmentadas por `trigger: glob` (`.agents/rules/<camada>.md`) |
| **Camada Fria (`docs/context/`)** | Nenhuma (evite pastas extras) | Apenas `docs/adr/` quando houver decisão arquitetural | `docs/context/` estruturado (`pipeline-summary.md`, `data-catalog.md`, `integrations.md`) + `docs/adr/` |
| **Contratos externos** | N/A | `contracts/` ou `schemas/` na raiz, se aplicável | Obrigatório isolar em `contracts/` ou `schemas/` |
| **Especialistas locais** | Não necessário | Opcional | Recomendado via [create-specialist](../../create-specialist/SKILL.md) na pasta de agentes do provedor ativo |
| **Fluxo predominante** | Tier 0 e Tier 1 (`spec-fast-track`, sem pasta em `specs/`) | Tier 1 no dia a dia; Tier 2 (`specs/<feature>/`) em mudança de contrato/segurança/`>5` arquivos | Tier 1 para ajustes pontuais; Tier 2 (`specs/<feature>/`) para novas pipelines, tabelas, contratos ou refatorações amplas |

## 3. Packs Disponíveis (`13` = `10` Core + `3` Contrib) e Políticas Opt-In

| Pack | Quando ativar | O que adiciona |
| :--- | :--- | :--- |
| `python` | Código Python | `ruff`, `pyright` em modo strict, `pytest`, auditoria de dependências, determinismo de testes, verificação de comentários e regras contra `eval`, `exec`, `pickle` e `verify=False` |
| `node` | Código JavaScript ou TypeScript | Lint, checagem de tipos, testes e auditoria de dependências |
| `web-ui` | Interfaces web | Regra de UI com tokens DTCG, contraste WCAG 2.2 AA (`4.5:1` / `3:1`), paleta acessível, Core Web Vitals e 4 skills (`dtcg-design-tokens`, `dataviz-accessibility-darkmode`, `frontend-visual-craft`, `ux-ia-workspaces`) |
| `web-bff` | BFF e sessões OAuth/OIDC web | Regra BFF (`web-bff.md`) com cookies `__Host-`, `HttpOnly; Secure; SameSite=Lax`, CSRF, proibição de tokens em `localStorage`, gate `bff-security` e 2 skills (`modular-monolith-bff`, `auth-bff-oauth`) |
| `data-engineering` | Pipelines PySpark / SQL / Delta | Regra `data-engineering.md` (invariante `entrada == limpos + quarentena`, lógica `NULL`, LGPD, *Functional Core*, ponteiros de skills), gate estático estendido `spark-antipatterns` (`.py`/`.ipynb`/`.sql`) e 2 skills (`medallion-lakeflow`, `spark-delta-optimization`) |
| `data-contracts` | Contratos ODCS e *schema drift* | Regra `data-contracts.md` (`trigger: glob`), gate `data-contracts-sanity` (ODCS v3.x e contratos híbridos/sidecars `.sha256`) e 2 skills (`data-contracts-odcs`, `schema-drift-gatekeeper`) para contratos declarativos e bloqueio de quebra de esquema |
| `databricks` | Plataforma Databricks Lakehouse (`packs-contrib`) | Regra `databricks.md` (`trigger: glob`), gate `dabs-sanity` (DABs, Serverless, FinOps, LGPD, Lakeflow Connect, System Tables) e 3 skills (`dataops-ci-cd`, `medallion-lakeflow`, `spark-delta-optimization`) |
| `api-contracts` | Contratos JSON Schema, OpenAPI e cross-repo | Regra `api-contracts.md` (`trigger: glob`), gate `contract-hashes` (SHA-256 LF) e 3 skills (`json-schema-cross-repo`, `openapi-contract-first`, `cross-repo-handoff`) |
| `bi-pbip` | Projetos Power BI (`.pbip`/`.tmdl`, `packs-contrib`) | Regra `bi-pbip.md` (PBIP/DAX/Dataviz), gate `pbip-sanity` (indentação `.tmdl` por tab e detecção de PII em filtros JSON salvos) e 2 skills (`powerbi-pbip-tmdl`, `dataviz-accessibility-darkmode`) |
| `terraform` | Infraestrutura como Código (`.tf`/`.hcl`/`.tofu`) | Regra Terraform/OpenTofu agnóstica de nuvem, gate estático `terraform-sanity`, hook `PreToolUse` (`terraform_guard.py`) e skill `terraform-iac` |
| `azure-cloud` | Microsoft Azure, Entra ID e Fabric (`packs-contrib`) | Regra `azure-cloud.md` (`trigger: model_decision`) e 2 skills (`entra-fabric-oidc`, `azure-terraform-waf`) para Azure WAF/CAF, Terraform AVM e identidade federada OIDC sem segredos estáticos |
| `ai-agents` | Agentes LLM, Claude API, MCP, RAG e Chatbots | Regra `ai-agents.md` (`trigger: model_decision`) e 7 skills (`anthropic-claude-api`, `mcp-governance`, `secure-rag-design`, `chatbot-context-memory`, `chatbot-agent-loop`, `chatbot-protocols-hitl`, `chatbot-evals-llmops`) |
| `github` | Automação e CI/CD GitHub | Regra `github.md` (`trigger: glob`), gate `github-workflows-lint` e skill `pipeline-ci-cd` para workflows GitHub com OIDC, SHA-40 e FinOps (combine com `dataops-ci-cd` via `--skills` em dados) |

Políticas transversais opt-in (`[policies.*]` em `.harness/config.toml`): `research` (`research-policy.md` + hook `research_guard.py` para `docs/links.txt`) e `release` (`release-craft.md`, gates `changelog-sanity`/`version-bump` e skills `conventional-commits-pr`, `changelog-patch-notes`).
