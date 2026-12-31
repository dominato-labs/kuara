# Design: Contrato v1 do Catálogo Público da Landing (`landing-catalog-contract`)

## Visão Geral

O repositório **Kûara** (`dominato-labs/kuara`, atualmente em `v0.8.0` no `main @ 0cd93be`) já concentra toda a fonte canônica de seu núcleo (`6` gates e `10` guardas em `harness/core.toml`, `5` regras em `plugin/rules/`, `5` subagentes em `plugin/agents/`, `3` Tiers em `plugin/rules/AGENTS.md`) e de seu catálogo (`10` Core Packs em `harness/packs/`, `53` skills em `plugin/skills/`, metadados em `harness/catalog.toml` e `pyproject.toml`), mas ainda não expõe um artefato público versionado por contrato para consumidores externos como `dominato-labs/kuara-landing`.

Este design atende aos requisitos `1.1`–`5.3` introduzindo:
- O esquema estrito JSON Schema Draft 2020-12 em `contracts/catalog.v1.schema.json` (com `additionalProperties: false` nos objetos raiz/diretos e `unevaluatedProperties: false` nos `*Item` que compõem `#/$defs/baseItem` via `allOf`).
- A camada editorial curada por locale em `tools/public_catalog_editorial.pt-BR.toml`, separada dos fatos estruturais derivados dinamicamente do repositório (`version`, `runtime_dependencies`, `counts`, `packs`, `activates.*_count`, `skills`, `regime`, `tags`, `gates`, `guards`, `rules`, `subagents`).
- O gerador e validador `stdlib-only` em `tools/public_catalog.py` (`--write` e `--check`), que gera `contracts/catalog.pt-BR.json` e os sidecars LF-normalized SHA-256 (`contracts/catalog.v1.schema.sha256` e `contracts/catalog.pt-BR.sha256`), além de validar o esquema Draft 2020-12 offline, a consistência de `counts`, o drift zero byte-a-byte e a integridade dos sidecars.
- O novo gate rápido `public-catalog` em `harness.toml`, o registro arquitetural em `docs/adr/0010-public-catalog-contract.md`, a suíte determinística offline em `tests/harness/test_public_catalog.py` e o bump SemVer MINOR `0.8.0 -> 0.9.0` com selagem humana isolada de `harness/baseline.json`.

## Arquitetura

```mermaid
flowchart LR
  Sources["Fontes Canônicas (pyproject.toml, core.toml, catalog.toml, packs/*/pack.toml, plugin/)"] --> Gen["tools/public_catalog.py (--write / --check)"]
  Editorial["tools/public_catalog_editorial.pt-BR.toml"] --> Gen
  Schema["contracts/catalog.v1.schema.json"] --> Gen
  Gen --> Catalog["contracts/catalog.pt-BR.json"]
  Gen --> Sidecars["contracts/catalog.v1.schema.sha256 e catalog.pt-BR.sha256"]
  Gate["verify.py -> gate public-catalog (harness.toml)"] --> Gen
  ContractHashes["check_contract_hashes.py (compatibilidade)"] --> Sidecars
  Landing["Consumidor externo (ex.: kuara-landing)"] -.-> Schema
  Landing -.-> Catalog
  Landing -.-> Sidecars
```

Responsabilidades por caminho no repositório:
- `contracts/catalog.v1.schema.json`: contrato JSON Schema Draft 2020-12 estrito (`schema_version = "1.0"`).
- `contracts/catalog.v1.schema.sha256`: sidecar LF-normalized SHA-256 de `contracts/catalog.v1.schema.json`.
- `contracts/catalog.pt-BR.json`: artefato público determinístico em UTF-8 LF gerado a partir do repositório + camada editorial PT-BR.
- `contracts/catalog.pt-BR.sha256`: sidecar LF-normalized SHA-256 de `contracts/catalog.pt-BR.json`.
- `tools/public_catalog_editorial.pt-BR.toml`: textos editoriais curados em PT-BR (`name`, `summary` alvo 110–140 chars `<= 160`, `problem_solved <= 220`, `when_to_use <= 220`), mapeamento `skill -> track_id` das 53 skills, definições das 6 trilhas e dos 3 Tiers, e `highlights` dos 10 Core Packs.
- `tools/public_catalog.py`: módulo e CLI `stdlib-only` (Python `>= 3.11`, compatível com `pyright --strict` e `ruff`) responsável por coletar fontes canônicas, mesclar camada editorial, gerar JSON/sidecars atomicamente e executar validação completa (`schema + counts + drift + sidecars`).
- `harness.toml`: declaração do gate `public-catalog` (`group = "harness"`, `fast = true`, `timeout = 60`).
- `docs/adr/0010-public-catalog-contract.md`: ADR registrando o contrato `catalog.v1`, a estratégia de validação Draft 2020-12 `stdlib-only` e o gate de drift zero.
- `tests/harness/test_public_catalog.py`: suíte determinística offline (`tmp_path`, sem rede, sem relógio real, sem `sleep`).

## Componentes e Contratos

| Componente | Interface pública (assinatura, entradas, saídas, erros) | Requisitos |
| :--- | :--- | :--- |
| `contracts/catalog.v1.schema.json` | Documento JSON Schema Draft 2020-12 (`$schema`, `$id`, `title`, `$defs`, `properties`, `required`, `additionalProperties: false`, `unevaluatedProperties: false`). | 1.1–1.7 |
| `tools/public_catalog_editorial.pt-BR.toml` | Manifesto TOML por locale com seções `[project]`, `[tiers.<id>]`, `[tracks.<id>]`, `[gates.<id>]`, `[guards.<id>]`, `[rules.<id>]`, `[subagents.<id>]`, `[packs.<id>]`, `[skills.<id>]`. Falha *fail-closed* se faltar entrada para qualquer item canônico do repositório ou se existir entrada órfã. | 2.3–2.5 |
| `tools/public_catalog.py` | Funções públicas: `build_catalog(root: Path, *, locale: str = "pt-BR") -> dict[str, object]`, `render_catalog_json(payload: dict[str, object]) -> str`, `validate_against_schema(instance: object, schema: dict[str, object]) -> list[str]`, `check_catalog(root: Path, *, locale: str = "pt-BR") -> list[str]`, `write_catalog(root: Path, *, locale: str = "pt-BR") -> list[str]`, `main(argv: Sequence[str] \| None = None) -> int`. Flags CLI: `--check` (default se omitido? Não: exigir `--check` ou `--write` explicitamente), `--write`, `--root <dir>`, `--locale <locale>`, `--json`. Exit `0` sucesso, `1` violação de contrato/drift/sidecar, `2` argumento inválido ou violação de symlink/path escape. | 2.1–2.6, 3.1–3.5 |
| Gate `public-catalog` em `harness.toml` | `command = ["python", "tools/public_catalog.py", "--check"]`, `group = "harness"`, `fast = true`, `timeout = 60`. | 3.1–3.5 |
| `tests/harness/test_public_catalog.py` | Testes `pytest` determinísticos offline validando schema, gerador, idempotência, casos negativos parametrizados, drift e compatibilidade com `check_contract_hashes.py`. | 4.1–4.4 |
| `docs/adr/0010-public-catalog-contract.md` + bump SemVer `0.9.0` | ADR arquitetural + atualização sincronizada de versão nos 10 manifestos (`pyproject.toml`, `CHANGELOG.md`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`) + `uv.lock` + selagem humana isolada de `harness/baseline.json`. | 5.1–5.3 |

## Modelo de Dados

### 1. Estrutura Raiz de `contracts/catalog.v1.schema.json`

- `"$schema": "https://json-schema.org/draft/2020-12/schema"`
- `"$id": "https://github.com/dominato-labs/kuara/contracts/catalog.v1.schema.json"`
- `"title": "Kûara Public Catalog Contract v1"`
- `"type": "object"`, `"additionalProperties": false`
- `"required": ["schema_version", "locale", "project", "counts", "core", "playbook"]`
- `schema_version`: `{"const": "1.0"}`
- `locale`: `{"type": "string", "pattern": "^[a-z]{2}(-[A-Z]{2})?$"}`
- `project` (`additionalProperties: false`):
  - `name` (`string`, `minLength: 1`, `maxLength: 64`)
  - `display_name` (`string`, `minLength: 1`, `maxLength: 80`)
  - `version` (`string`, padrão SemVer `^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?$`)
  - `license` (`string`, `minLength: 1`, `maxLength: 32`)
  - `repository_url` (`string`, `format: "uri"`, padrão `^https://`)
  - `providers` (`array` de strings únicas `minItems: 1`, `maxItems: 8`)
  - `install` (`object`, `additionalProperties: false`):
    - `quick_command` (`string`, `minLength: 1`, `maxLength: 160`)
    - `python_min_version` (`string`, padrão `^\d+\.\d+$`)
    - `runtime_dependencies` (`integer`, `minimum: 0`)
- `counts` (`additionalProperties: false`, todos `integer`, `minimum: 0`):
  - `gates`, `guards`, `rules`, `subagents`, `tiers`, `packs`, `tracks`, `skills`
- `core` (`additionalProperties: false`):
  - `gates`: `array` de `#/$defs/gateItem` (`minItems: 1`)
  - `guards`: `array` de `#/$defs/guardItem` (`minItems: 1`)
  - `rules`: `array` de `#/$defs/ruleItem` (`minItems: 1`)
  - `subagents`: `array` de `#/$defs/subagentItem` (`minItems: 1`)
  - `tiers`: `array` de `#/$defs/tierItem` (`minItems: 1`)
- `playbook` (`additionalProperties: false`):
  - `packs`: `array` de `#/$defs/packItem` (`minItems: 1`)
  - `tracks`: `array` de `#/$defs/trackItem` (`minItems: 1`)
  - `skills`: `array` de `#/$defs/skillItem` (`minItems: 1`)

### 2. Definições `#/$defs/*Item` (com `allOf` + `unevaluatedProperties: false`)

- `baseItem`:
  - `type: "object"`
  - `required: ["id", "name", "summary", "problem_solved", "when_to_use"]`
  - `id`: `string`, `pattern: "^[a-z0-9][a-z0-9._-]{0,63}$"`
  - `name`: `string`, `minLength: 1`, `maxLength: 80`
  - `summary`: `string`, `minLength: 1`, `maxLength: 160` (alvo editorial 110–140 chars)
  - `problem_solved`: `string`, `minLength: 1`, `maxLength: 220`
  - `when_to_use`: `string`, `minLength: 1`, `maxLength: 220`
  - Nota Draft 2020-12: `baseItem` **não** define `additionalProperties: false` (para permitir extensão via `allOf`); cada subtipo `*Item` aplica `"allOf": [{"$ref": "#/$defs/baseItem"}]` e `"unevaluatedProperties": false`.
- `gateItem`, `guardItem`, `ruleItem`, `subagentItem`, `trackItem`: estendem `baseItem` via `allOf` + `unevaluatedProperties: false` (sem campos extras obrigatórios nesta v1, mantendo o formato enxuto).
- `tierItem`: estende `baseItem` + `level` (`integer`, `minimum: 0`, `maximum: 2`) + `unevaluatedProperties: false`.
- `packItem`: estende `baseItem` + `category` (`enum: ["stack", "domain", "ci"]`) + `init_flag` (`string`, `pattern: "^--packs [a-z0-9-]+$"`) + `activates` (`object`, `additionalProperties: false`, `required: ["rules_count", "gates_count", "hooks_count", "highlights"]`, onde `*_count` são inteiros `minimum: 0` e `highlights` é `array` de 1 a 6 strings únicas com `maxLength: 60`) + `unevaluatedProperties: false`.
- `skillItem`: estende `baseItem` + `track_id` (`enum: ["workflow-specs", "security-ai", "data-databricks", "web-apis", "cloud-iac", "quality-releases"]`) + `regime` (`enum: ["core", "profile", "constellation", "standalone", "meta"]`) + `tags` (`array` de 1 a 6 strings únicas com `minLength: 1`, `maxLength: 32`) + `unevaluatedProperties: false`.

### 3. Derivação Canônica, Ordenação e Normalização de Tags

- `project.version`: lido de `pyproject.toml` (`[project].version`); `project.license` de `[project].license`; `project.repository_url` de `[project.urls].Repository`; `project.install.python_min_version` extraído de `[project].requires-python` (`>=3.11` -> `"3.11"`); `project.install.runtime_dependencies` = `len([project].dependencies)` (`0`).
- `core.gates`: na ordem exata de `[controls].required_gates` em `harness/core.toml` (`6` itens).
- `core.guards`: na ordem exata de `[controls].required_guards` em `harness/core.toml` (`10` itens).
- `core.rules`: arquivos `*.md` de `plugin/rules/` ordenados lexicograficamente pelo stem em minúsculas (`agents`, `ai-security`, `behavior`, `security`, `testing` — `5` itens).
- `core.subagents`: arquivos `*.md` de `plugin/agents/` ordenados lexicograficamente pelo stem (`code-reviewer`, `implementer`, `planner`, `researcher`, `security-auditor` — `5` itens).
- `core.tiers`: ordenados numericamente `0 -> 1 -> 2` (`tier-0`, `tier-1`, `tier-2` — `3` itens).
- `playbook.packs`: diretórios de `harness/packs/` (excluindo `harness/packs-contrib/`), ordenados por categoria (`stack`, `domain`, `ci`) e depois por `id` lexicográfico (`10` itens); `activates.rules_count`, `activates.gates_count` e `activates.hooks_count` derivados de `harness/packs/<id>/pack.toml`.
- `playbook.tracks`: na ordem fixa exigida (`workflow-specs`, `security-ai`, `data-databricks`, `web-apis`, `cloud-iac`, `quality-releases` — `6` itens).
- `playbook.skills`: todas as pastas com `SKILL.md` em `plugin/skills/` (atualmente `53`), ordenadas por `id` lexicográfico; `regime` derivado de `harness/catalog.toml`; `tags` derivadas de `harness/catalog.toml`, com **deduplicação preservando ordem antes do corte** aos `6` primeiros itens quando `catalog.toml` declarar mais de 6 tags (caso atual de `explainer-video` com 8 e `ai-first-pipelines` com 7), cada tag validada em `1..32` chars.
- Serialização determinística: zero timestamps voláteis no payload, ordenação determinística em todas as listas (nunca ordem de sistema de arquivos) e saída UTF-8 sem BOM com `\n` final (LF).
- Escrita atômica: `tempfile.mkstemp(dir=target.parent)` no mesmo diretório de destino (evitando `EXDEV` entre filesystems), limpeza do arquivo temporário em `except`, ajuste de permissão `os.chmod(tmp_path, 0o644)` antes de `os.replace(tmp_path, target)`.
- `counts`: calculados diretamente via `len(...)` sobre cada lista gerada, sem literais fixos.

### 4. Distribuição das 53 Skills nas 6 Trilhas (`tracks`)

- `workflow-specs` (`11`): `create-specialist`, `cross-repo-handoff`, `ecosystem-audit-triage`, `ecosystem-delivery-orchestrator`, `git-worktree-flow`, `harness-setup`, `issue-craft`, `pr-via-rest-api`, `repo-map`, `spec-driven`, `spec-fast-track`.
- `security-ai` (`9`): `anthropic-claude-api`, `chatbot-agent-loop`, `chatbot-context-memory`, `chatbot-evals-llmops`, `chatbot-protocols-hitl`, `mcp-governance`, `responsible-scraping`, `secure-rag-design`, `vault-graph-rag`.
- `data-databricks` (`10`): `ai-first-pipelines`, `data-contracts-odcs`, `dataops-ci-cd`, `etl-queue-wip`, `medallion-lakeflow`, `postgres-ci-integration`, `powerbi-pbip-tmdl`, `schema-drift-gatekeeper`, `spark-delta-optimization`, `streamlit-production`.
- `web-apis` (`10`): `auth-bff-oauth`, `dataviz-accessibility-darkmode`, `dtcg-design-tokens`, `frontend-visual-craft`, `json-schema-cross-repo`, `modular-monolith-bff`, `openapi-contract-first`, `playwright-edge-synthetic`, `resilience-patterns`, `verify-app`.
- `cloud-iac` (`3`): `azure-terraform-waf`, `entra-fabric-oidc`, `terraform-iac`.
- `quality-releases` (`10`): `changelog-patch-notes`, `code-gardening`, `conventional-commits-pr`, `explainer-video`, `fix-bug`, `pipeline-ci-cd`, `pr-impact-analysis`, `product-video-tutorial`, `review`, `write-tests`.

### 5. Formato dos Sidecars `.sha256`

Compatível 100% com `harness/packs/api-contracts/scripts/check_contract_hashes.py`:
- `contracts/catalog.v1.schema.sha256`: `<64-hex>  contracts/catalog.v1.schema.json\n`
- `contracts/catalog.pt-BR.sha256`: `<64-hex>  contracts/catalog.pt-BR.json\n`
Hash calculado sobre os bytes do arquivo após normalização `CRLF`/`CR` -> `LF`.

## Tratamento de Erros

| Modo de falha | Condição de disparo | Sinalização (exit code / saída) | Regra de log / privacidade |
| :--- | :--- | :--- | :--- |
| Symlink ou path escape | Qualquer arquivo em `contracts/`, `tools/` ou fonte canônica ser symlink ou resolver fora de `root.resolve()` | Exit `2`, mensagem `refusing symlink or path escape` em `stderr` | Bloqueio *fail-closed* antes de leitura ou escrita |
| Locale inválido | `--locale` fora de `^[a-z]{2}(-[A-Z]{2})?$` ou arquivo editorial ausente | Exit `2`, mensagem objetiva em `stderr` | Sem stack trace bruto; não grava arquivos |
| Cobertura editorial incompleta ou órfã | Item canônico no repo sem entrada no TOML editorial, ou entrada editorial sem item correspondente no repo | Exit `1`, listando o(s) ID(s) faltantes/órfãos em `stderr` | Falha explícita sem gerar arquivo parcial |
| Violação de esquema Draft 2020-12 | Campo obrigatório ausente, tipo errado, `maxLength`, `enum`, `pattern`, `additionalProperties: false`, `unevaluatedProperties: false` ou `counts` divergente | Exit `1`, listando caminho JSON (`$.playbook.skills[0].summary`) e regra violada | Diagnóstico determinístico sem vazar caminhos absolutos locais |
| Drift detectado | Bytes de `contracts/catalog.pt-BR.json` diferem da geração determinística em memória | Exit `1`, instruindo `uv run python tools/public_catalog.py --write` | Não modifica o arquivo em modo `--check` |
| Sidecar `.sha256` ausente ou divergente | Sidecar ausente, formato inválido ou hash incompatível com o alvo em `contracts/` | Exit `1`, indicando arquivo e prefixo de hash esperado vs. obtido | Compatível com `check_contract_hashes.py` |

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Posicionar o gerador/validador em `tools/public_catalog.py` e a camada editorial em `tools/public_catalog_editorial.pt-BR.toml`, fora de `scripts/harness/`. | 2026-12-31 | Mantém `scripts/harness/` (runtime distribuído aos repositórios consumidores via `kuara init`) enxuto e sem código específico da landing do próprio Kûara, além de já estar coberto por `pyright`, `pytest` e `[code_risks]` em `harness.toml`. | Colocar em `scripts/harness/check_public_catalog.py` — descartada porque projetaria um utilitário exclusivo do repositório `kuara` para dentro do kit local distribuído aos clientes. |
| D2 | Separar fatos estruturais (derivados dinamicamente de `pyproject.toml`, `core.toml`, `catalog.toml`, `pack.toml`, `plugin/`) da camada editorial curada por locale (`tools/public_catalog_editorial.<locale>.toml`) com checagem bidirecional estrita (zero ausentes, zero órfãos). | 2026-12-31 | Garante derivação automática de versão e contagens sem hardcoding, mantém textos editoriais PT-BR de alta qualidade dentro do alvo 110–140 chars e prepara o terreno para `catalog.en.json` sem duplicar lógica. | Extrair `summary`/`problem_solved`/`when_to_use` automaticamente dos `SKILL.md` com heurísticas de regex — descartada porque geraria textos truncados ou fora do alvo editorial e quebraria com mudanças de formatação Markdown. |
| D3 | Implementar validador JSON Schema Draft 2020-12 `stdlib-only` em `tools/public_catalog.py` cobrindo todas as palavras-chave usadas pelo contrato (`$defs`, `$ref` local estrito sob `#/$defs/`, `allOf`, `additionalProperties: false`, `unevaluatedProperties: false`), com salvaguardas de paridade Python vs. ECMA-262/Ajv2020. | 2026-12-31 | Respeita a política `stdlib-only` sem adicionar `jsonschema` em `pyproject.toml`/`uv.lock`, mantendo execução 100% offline e determinística: rejeita `isinstance(v, bool)` em `integer`/`number` e distingue `bool` de `int` em `uniqueItems`; garante paridade ECMA-262 para `$` (sem aceitar `\n` final); bloqueia `$ref` externo (*fail-closed*); restringe `format: "uri"` a `https://` com `netloc` não vazio via `urllib.parse.urlsplit`. | Adicionar `jsonschema` como dependência de desenvolvimento — descartada por violar o requisito de zero novas dependências externas nesta entrega. |
| D4 | Adotar a convenção de sidecar `<stem>.sha256` (`contracts/catalog.v1.schema.sha256` e `contracts/catalog.pt-BR.sha256`) com hash SHA-256 normalizado em LF e documentar no ADR `0010` a regra de evolução assimétrica cross-repo. | 2026-12-31 | Alinha 100% com `harness/packs/api-contracts/scripts/check_contract_hashes.py` (`Path.with_suffix(".sha256")`); o ADR `0010` registra explicitamente que o produtor fecha o esquema (`additionalProperties`/`unevaluatedProperties: false`), o consumidor (`kuara-landing`) adota leitura tolerante ou cópia vendored travada por `.sha256`, e quebras em enums fechados ou remoção de campos exigem bump para `v2`. | Usar `<arquivo>.json.sha256` — descartada porque `check_contract_hashes.py` procura `with_suffix(".sha256")` para `*.schema.json` (embora valide qualquer `*.sha256` sob `contracts/`). |
| D5 | Aplicar bump SemVer MINOR `0.8.0 -> 0.9.0` nos 10 manifestos (+ `uv.lock`), registrar `docs/adr/0010-public-catalog-contract.md` e isolar `check_tamper.py --update` em tarefa `- _Executor: humano_` especificando o arquivo hasheado afetado (`scripts/harness/doctor.py`). | 2026-12-31 | O gate `release-version-bump` exige bump MINOR para branches com commits `feat(...)`; como `scripts/harness/doctor.py` (`KIT_VERSION`) é hasheado por `harness/baseline.json` (diferente de `harness.toml`, que não está na baseline), a selagem via `check_tamper.py --update` é ação exclusivamente humana (`ADR-0001`, `ADR-0009`, `ASI03`). | Manter `0.8.0` ou permitir que o agente atualize `harness/baseline.json` — descartada porque quebra `release-version-bump` ou viola `ASI03`. |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM01 injeção de prompt indireta | Textos de `SKILL.md`, `pack.toml` ou camada editorial contendo diretivas ocultas ou caracteres invisíveis propagados para o JSON público. | Leitura estrutural restrita a campos tipados (`tomllib` / frontmatter) e varredura anti-conteúdo não confiável sobre todo o repositório, incluindo `contracts/` e `tools/`. | `check_untrusted.py` + `tests/harness/test_public_catalog.py`. |
| LLM02 vazamento de segredo, PII ou caminhos locais | Exportação acidental de caminhos absolutos da máquina, segredos, tokens ou PII em `contracts/catalog.pt-BR.json` ou mensagens de erro. | Esquema fechado (`additionalProperties: false` / `unevaluatedProperties: false`), limites rígidos de caracteres, zero caminhos absolutos no JSON e varredura de segredos em `contracts/` e `tools/`. | `check_secrets.py` + `tests/harness/test_public_catalog.py` (verifica ausência de caminhos locais e rejeição de campos extras). |
| LLM05 saída não confiável / path traversal, symlink escape e URI maliciosa | `--root`, `--locale` malicioso, symlinks em `contracts/`, `$ref` externo (SSRF) ou URI `javascript:`/`data:`/`file:` em `repository_url`. | Regex estrita `^[a-z]{2}(-[A-Z]{2})?$` para `--locale` (sem aceitar `\n` final), `_has_symlink_component` + `relative_to(root_resolved)`, escrita atômica `mkstemp(dir=target.parent)` + `chmod(0o644)` + `os.replace`, bloqueio de `$ref` externo (apenas `#/$defs/...`), validação `format: "uri"` exigindo `https://` + `netloc` via `urlsplit`, zero `eval`/`exec`/`shell=True`. | `check_code_risks.py` + `tests/harness/test_public_catalog.py` (casos de symlink, path escape, `--locale` com `\n`, `$ref` externo e URI não-HTTPS). |
| ASI02 uso indevido de ferramentas e agência excessiva | Alteração de arquivos em `critical_paths` (`contracts/**`, `harness.toml`) ou abertura de PR sem aprovação humana. | Pausa explícita no Gate 2 com parecer do Bibliotecário antes de `Tasks`/`Implement`, e pausa obrigatória antes de abrir PR no Gate 4. | Governança de gates da spec (`progress.md`) e `.github/release-risk-policy.json`. |
| ASI03 abuso de identidade e privilégio | Agente alterando `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou autosselando `harness/baseline.json`. | Arquivos protegidos mantidos intactos; selagem de `harness/baseline.json` isolada em nó `- _Executor: humano_` em `tasks.md`. | `check_controls.py`, `check_tamper.py` e `validate_spec.py`. |
| MCP09 Shadow MCP | Adição indevida de servidor MCP ou ferramenta externa para gerar/validar o catálogo. | Solução 100% local `stdlib-only`, zero alterações em configurações MCP. | `check_structure.py` e inspeção de `git diff --stat`. |

Considerado e não coberto: `LLM08` (Authorization-First RAG e vetores) — esta entrega não cria nem consulta índices vetoriais ou pipelines RAG; `LLM10` (consumo ilimitado de rede/tokens) — gerador, validador e testes são 100% offline, determinísticos e com timeout explícito de 60s no gate; `MCP03` / `MCP10` — nenhum servidor ou catálogo MCP é criado ou modificado nesta feature.

## Estratégia de Testes

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| 1.1–1.7 | Unitário / Schema | `tests/harness/test_public_catalog.py::test_schema_2020_12_structure_and_constraints` | Verifica `$schema`, `$id`, `title`, `schema_version` const `"1.0"`, `locale` regex, `additionalProperties: false` nos objetos raiz/diretos, `unevaluatedProperties: false` + `allOf` em todos os `*Item`, limites `maxLength` e enums. |
| 2.1, 2.2 | Unitário / Idempotência (`tmp_path`) | `tests/harness/test_public_catalog.py::test_generator_is_stdlib_deterministic_and_idempotent` | Executa `write_catalog` duas vezes em `tmp_path` e afirma igualdade byte-a-byte em UTF-8 LF, sem timestamps voláteis. |
| 2.3, 2.5 | Unitário / Derivação (`tmp_path`) | `tests/harness/test_public_catalog.py::test_derives_version_counts_and_excludes_contrib_packs` | Verifica derivação automática de `project.version`, `runtime_dependencies == 0`, `counts` (`6/10/5/5/3/10/6/53` no repo atual), exclusão de `azure-cloud`/`bi-pbip`/`databricks` e falha quando nova skill/versão entra sem regeneração. |
| 2.4 | Unitário / Ordenação | `tests/harness/test_public_catalog.py::test_canonical_ordering_of_tiers_tracks_and_arrays` | Confirma `tiers` `0->1->2`, `tracks` na ordem fixa das 6 trilhas, `gates`/`guards` na ordem de `core.toml` e ordenação estável dos demais arrays. |
| 2.6 | Integração / Sidecars | `tests/harness/test_public_catalog.py::test_sidecars_lf_sha256_and_contract_hashes_compat` | Verifica formato `<64-hex>  contracts/...` normalizado em LF e executa `check_contract_hashes.check_paths` com zero achados. |
| 3.1–3.5 | Unitário / Gate (`tmp_path`) | `tests/harness/test_public_catalog.py::test_check_catalog_detects_drift_and_tampered_sidecars` | Confirma exit `0` no repo sincronizado e exit `!= 0` para drift no JSON, sidecar ausente, sidecar com hash divergente, symlink e `--locale` inválido. |
| 4.1–4.3 | Unitário / Negativos Parametrizados | `tests/harness/test_public_catalog.py::test_schema_validator_rejects_invalid_payloads` | Parametrizado cobrindo propriedade extra na raiz (`additionalProperties: false`), propriedade extra em `packItem`/`skillItem` (`unevaluatedProperties: false`), `schema_version != "1.0"`, `locale` inválido (incluindo `"pt-BR\n"`), `bool` em campo `integer`, `$ref` externo, URI não-HTTPS (`javascript:`/`file:`), `maxLength` excedido, `track_id`/`category` fora do enum, `counts` inconsistentes e regressão de deduplicação + truncamento para skills com `> 6` tags. |
| 4.4 | Gate Completo | `uv run python scripts/harness/verify.py` | Execução integral de todos os gates (`ruff`, `pyright`, `pytest`, `public-catalog`, `test-determinism`, `test-integrity`, `changelog-version-sync`, `release-version-bump`) com saída `ALL GATES PASSED`. |
| 5.1–5.3 | Gate / Integridade | `git diff --name-only` + `scripts/harness/check_controls.py` + `scripts/harness/check_tamper.py` + `scripts/harness/validate_spec.py` | Confirma ADR `0010`, arquivos protegidos intocados, versão `0.9.0` sincronizada e nó humano de selagem em `tasks.md`. |
