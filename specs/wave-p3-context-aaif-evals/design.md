# Design: Onda P3 — Orçamento Agregado de Contexto, Conformidade AAIF, Delta Specs e Skill Evals (`v0.7.0`)

## Visão Geral

Este design detalha a arquitetura da **Onda P3** (`v0.6.0 -> v0.7.0`) do **Kûara** (`kuara`), atendendo aos **6 requisitos (27 critérios EARS)** de `specs/wave-p3-context-aaif-evals/requirements.md`:

- **Requisito 1 (`P3.1` / `CTX-01`):** Gate de orçamento agregado (`Quente + Morna <= 48.000 B` LF; frontmatters ativos por perfil base `1/2/3` e em consumidores `.agents/skills/` / `.claude/skills/` `<= 6.500 B` LF; anti-regressão de `databricks.md` sem `**/*.py`) em `scripts/harness/check_structure.py`.
- **Requisito 2 (`P3.2` / `CTX-02`):** Polaridade negativa obrigatória em PT-BR no `description` YAML (`30..1024` chars, `yaml_problems() == []`) e no corpo (`## Quando NÃO usar`) em `52/52` skills, validada em `check_structure.py` + `tests/harness/test_skill_polarity.py`.
- **Requisito 3 (`P3.2` / `CTX-03` + `CTX-05` PT-BR):** Fatiamento das `22` skills `> 5.000 B` para `references/*.md` em PT-BR (`52/52` com `SKILL.md <= 5.000 B` LF), leitura combinada do bundle em `tests/harness/test_rule_content.py`, `compatibility:` no frontmatter YAML, validador AAIF/`agentskills.io` `stdlib-only` com suporte opcional ao binário `skills-ref` (*Prefer Binary, Fallback `stdlib`*), e enxugamento de `plugin/rules/*.md` exclusivamente em PT-BR.
- **Requisito 4 (`P3.3`):** Seções opcionais de Delta Spec brownfield (`## ADDED`, `## MODIFIED`, `## REMOVED`) em `scripts/harness/validate_spec.py` (100% `stdlib-only` e standalone) + diretório opcional `docs/solutions/` (`README.md` e `_template.md` em PT-BR).
- **Requisito 5 (`P3.4` / `CTX-04`):** Suíte determinística offline `tests/skill_evals/` cobrindo `52/52` skills (`>= 104` casos positivos/negativos alinhados a `CTX-02`) e obediência às regras críticas, executável via `uv run pytest` sem rede/LLM e exportável para `promptfoo`/`agent-skills-eval`.
- **Requisito 6 (`P3.5`):** `docs/adr/0009-wave-p3-context-aaif-evals.md`, preservação 100% (`52` skills, `3` camadas, `10` guardas, `4` hooks, `dependencies = []`, `requires = []`, PT-BR), `0` edições em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, bump sincronizado `0.6.0 -> 0.7.0` + `uv.lock` na fatia final pré-humana e selagem de `harness/baseline.json` isolada na única tarefa `- _Executor: humano_`.

## Arquitetura

```mermaid
flowchart TD
  Skills["plugin/skills/* (52 skills PT-BR)\nSKILL.md <= 5000 B + references/*.md\npolaridade negativa + compatibility:"]
  Rules["plugin/rules/*.md (PT-BR enxuto)\nharness/templates/* + packs-contrib/databricks"]
  Catalog["harness/catalog.toml\n(perfis 1, 2, 3)"]
  Specs["specs/<feature>/requirements.md\n(tradicional ou Delta Spec)"]
  Solutions["docs/solutions/\nREADME.md + _template.md"]

  CheckStruct["scripts/harness/check_structure.py\n- check_context_budget (48KB / 6.5KB)\n- check_skill_folder (polaridade + AAIF)\n- optional skills-ref (Prefer Binary)"]
  ValSpec["scripts/harness/validate_spec.py\n(stdlib-only standalone)\n- Delta Specs ADDED/MODIFIED/REMOVED"]
  Evals["tests/skill_evals/\n- cases.json (52/52 pos+neg)\n- test_skill_triggers.py\n- test_rule_obedience.py"]
  Build["_build_backend.py\nmaterializa plugin/scripts/validate_spec.py"]

  Skills --> CheckStruct
  Rules --> CheckStruct
  Catalog --> CheckStruct
  Skills --> Evals
  Rules --> Evals
  Specs --> ValSpec
  ValSpec --> Build
  Solutions --> CheckStruct
```

### Princípios de Design e Restrições Invioláveis

1. **Idioma PT-BR obrigatório:** Zero tradução para inglês em `plugin/skills/`, `plugin/rules/`, `harness/packs*/`, `harness/policies/` e `plugin/agents/`.
2. **Módulos planos `stdlib-only`:** Nenhum subpacote aninhado sob `scripts/harness/`; `validate_spec.py` permanece 100% standalone (`python -I -X utf8`) sem importar outros módulos de `scripts/harness/`.
3. **Governança humana (`ADR-0001`, `ADR-0005`, `ADR-0008`):** `0` edições em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`. As alterações em `scripts/harness/check_structure.py`, `scripts/harness/validate_spec.py` e `scripts/harness/doctor.py` (bump `0.7.0`) exigem uma única atualização final de `harness/baseline.json` isolada na fatia `- _Executor: humano_`.
4. **Ordenação segura contra regressão:** As `52` skills (`CTX-02` polaridade + `CTX-03` fatiamento `<= 5.000 B` + `compatibility:`) e a leitura combinada em `test_rule_content.py` são concluídas **antes** de ativar as novas regras bloqueantes em `check_structure.py`, mantendo `verify --fast` verde em cada commit intermediário.

## Componentes e Contratos

| Componente | Interface pública (assinatura, entradas, saídas, erros) | Requisitos |
| :--- | :--- | :--- |
| `scripts/harness/check_structure.py` | Constantes `CONTEXT_HOT_WARM_MAX_BYTES = 48_000`, `SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500`, `SKILL_MAX_BYTES = 5_000`, `COMPATIBILITY_MAX = 500`, `AAIF_ALLOWED_FRONTMATTER_KEYS`; funções `check_context_budget(root: Path) -> list[str]`, `has_negative_polarity_description(desc: str) -> bool`, `has_negative_polarity_body(body: str) -> bool`, `validate_skill_aaif(folder: Path, meta: dict[str, str], body: str, *, raw_lf_bytes: int, which=..., runner=...) -> list[str]`, `resolve_skills_ref_binary(which=...) -> str \| None`. | 1.1–1.4, 2.3, 3.4 |
| `plugin/skills/*/SKILL.md` + `references/*.md` | `52/52` skills em PT-BR com `<= 5.000 B` LF em `SKILL.md`, fronteira negativa no `description` (`30..1024` chars) e seção `## Quando NÃO usar` no corpo, e `compatibility:` (`<= 500` chars) nas `21` skills com requisitos de runtime/hooks/ferramentas. | 2.1, 2.2, 3.1, 3.3, 3.6 |
| `plugin/rules/*.md` | Enxugamento em PT-BR das `4` regras core (`ai-security.md`, `behavior.md`, `security.md`, `testing.md`) abaixo de `24.638 B` LF totais sem perda normativa. | 3.5, 3.6 |
| `tests/harness/test_rule_content.py` | Helper `_skill_bundle_text(slug: str) -> str` atualizado para concatenar `SKILL.md` + `references/*.md` + `resources/*.md`, aplicado aos testes das skills fatiadas sem remover ou afrouxar asserções. | 3.2 |
| `tests/harness/test_skill_polarity.py` | Nova suíte determinística cobrindo `52/52` skills reais + casos sintéticos em `tmp_path`. | 2.4 |
| `scripts/harness/validate_spec.py` | Suporte opcional a `## ADDED`, `## MODIFIED` e `## REMOVED` em `validate_requirements_text()` (e extração em `spec-state.v1` JSON), 100% `stdlib-only` e standalone. | 4.1–4.4 |
| `docs/solutions/` | `docs/solutions/README.md` e `docs/solutions/_template.md` em PT-BR (camada fria consultável por `researcher`/`planner`). | 4.5 |
| `tests/skill_evals/` | `cases.json` (`>= 104` casos pos/neg para `52/52` skills + casos de obediência), `eval_runner.py` (matcher determinístico `stdlib-only` + exportador `promptfoo`/`agent-skills-eval`), `test_skill_triggers.py`, `test_rule_obedience.py`. | 5.1–5.4 |
| `docs/adr/0009-wave-p3-context-aaif-evals.md` + docs/release `0.7.0` | ADR-0009, `README.md`, `docs/CATALOG.md`, `CHANGELOG.md`, `uv.lock`, `doctor.py` e manifestos sincronizados para `0.7.0`. | 6.1–6.5 |

---

### Detalhamento 1: Orçamento de Contexto (`CTX-01`) e Impacto em Testes de Consumidor

#### 1.1 Cálculo Determinístico em `check_structure.py` (`check_context_budget`)
- **Normalização:** toda medição usa `len(path.read_bytes().replace(b"\r\n", b"\n"))` (bytes LF idênticos em Windows e Linux).
- **Modo canônico (quando `plugin/rules/` e `harness/templates/AGENTS.md` existem):**
  1. **Base `Quente + Morna` (`<= 48.000 B`):** soma de `harness/templates/AGENTS.md` + `plugin/rules/{ai-security,behavior,security,testing}.md` + `harness/templates/{product,tech,structure,anti-patterns}.md`. Valor atual: `35.591 B` (e cairá ainda mais após `CTX-05`).
  2. **Frontmatters por perfil base (`<= 6.500 B`):** para cada perfil `1`, `2`, `3` em `harness/catalog.toml`, soma o bloco `---\n...\n---\n` (em bytes LF) das skills `regime == "core"` unidas a `profiles.<id>.skills`. Valores atuais: Perfil 1 (`6` skills) = `2.122 B`; Perfil 2 (`8` skills) = `2.620 B`; Perfil 3 (`9` skills) = `3.098 B`. Mesmo somando ~`80 B` de polaridade + `compatibility:` por skill, o Perfil 3 ficará em `~3.800 B` (`<< 6.500 B`).
  3. **Proteção anti-regressão de `databricks.md`:** se `harness/packs-contrib/databricks/rules/databricks.md` existir, falha se `**/*.py` constar no campo `globs:` do frontmatter.
- **Modo consumidor (quando `.agents/skills/` ou `.claude/skills/` existe):**
  - Para cada diretório de skills presente (`.agents/skills/` e `.claude/skills/`, avaliados independentemente para não contar em dobro em `--agent all`), soma os bytes LF do bloco frontmatter de cada `<skill>/SKILL.md` instalado e falha se exceder `6.500 B`.

#### 1.2 Impacto Mapeado em `test_check_structure.py`, `test_init.py` e `test_profiles.py`
- **`tests/harness/test_init.py`:**
  - O cenário de maior peso com `check_structure.check_all(target)` é `test_projected_repository_passes_check_structure` (`L224-237`), que executa `init` com perfil padrão `2` + `("python", "node", "web-ui", "research-guard", "data-engineering", "bi-pbip", "terraform")` = `15` skills (`~4.700 B` hoje; ~`5.500 B` após `CTX-02` + `compatibility:`, com folga de `~1.000 B` abaixo de `6.500 B`).
  - Os demais testes em `test_init.py` com `check_all(target)` usam `--profile 1`, `2`, `3` sem acumular todos os 15 packs (`~2.700 B` a `~3.900 B`).
  - **Orçamento por `description`:** ao acrescentar polaridade negativa nas `44` skills e `compatibility:` nas `21` skills, manteremos cada aditivo conciso (`<= 90` chars) para garantir folga confortável sob `6.500 B` em todos os testes de consumidor.
- **`tests/harness/test_check_structure.py`:**
  - Todas as chamadas `init.main(...)` + `cs.check_all(target)` usam `--profile 1` (`~2.700 B <= 6.500 B`).
  - Fixtures sintéticas de `SKILL.md` em `test_check_structure.py` (`LONG_DESCRIPTION`, `SKILL`, `PLUGIN_SKILL` no cabeçalho do arquivo e `test_skill_description_bounds` em `L206-216`) serão atualizadas para incluir polaridade negativa válida (`"Nao use para outros dominios."` + `"## Quando NÃO usar\n\n- Fora deste escopo.\n"`), preservando 100% da cobertura de limites (`29/30/1024/1025` chars) e adicionando testes específicos para os novos erros (`> 5.000 B`, falta de polaridade, chave YAML não permitida, `compatibility > 500`, orçamento `> 48.000 B` e `> 6.500 B`).
- **`tests/harness/test_profiles.py`:**
  - Não invoca `check_structure.check_all` sobre `init` com todos os packs; impacto zero.

---

### Detalhamento 2: Mapeamento das `22` Skills `> 5.000 B`, `compatibility:` e Leitura Combinada em `test_rule_content.py`

#### 2.1 Mapeamento Exato das `22` Skills `> 5.000 B` para `references/*.md` (PT-BR)
Todas as `22` skills abaixo terão seu `SKILL.md` reduzido para `<= 4.800 B` LF (folga de segurança sob `5.000 B`), mantendo no `SKILL.md` o fluxo principal, gatilhos, diretrizes normativas essenciais, seção `## Quando NÃO usar` e links explícitos para `references/*.md` onde ficarão checklists extensos, exemplos, tabelas de referência e detalhes operacionais em PT-BR:

| # | Skill | Atual (B) | Destino em `references/` (existente ou novo em PT-BR) |
| :-: | :--- | ---: | :--- |
| 1 | `harness-setup` | 17.375 | `references/perfis-e-camadas.md`, `references/fluxo-e-diagnostico.md` (mantendo `resources/{adocao,context-templates}.md`) |
| 2 | `spec-driven` | 15.305 | `references/diretivas-e-sync-ledger.md`, `references/fases-e-gates.md` (mantendo `resources/*.md`) |
| 3 | `pipeline-ci-cd` | 11.751 | `references/finops-2026-and-releases.md` (existente) + `references/workflows-e-seguranca.md` |
| 4 | `code-gardening` | 7.001 | `references/ci-finops-and-ratchet.md` (existente) |
| 5 | `cross-repo-handoff` | 6.972 | `references/protocolo-e-contrato-handoff.md` |
| 6 | `create-specialist` | 6.664 | `references/triagem-e-grounding.md` (mantendo `resources/specialist-*.md`) |
| 7 | `product-video-tutorial` | 6.539 | `references/architecture-and-adapters.md`, `references/motion-audio-and-qa.md` (existentes) |
| 8 | `review` | 6.398 | `references/checklist-auditoria-owasp.md` |
| 9 | `frontend-visual-craft` | 6.370 | `references/pilares-e-critica-visual.md` |
| 10 | `ai-first-pipelines` | 6.332 | `references/agent-operable-architecture.md`, `references/databricks-ai-query-and-wap.md`, `references/finops-quarantine-and-security.md` (existentes) |
| 11 | `spark-delta-optimization` | 6.246 | `references/delta-protocol-and-releases.md` (existente) |
| 12 | `mcp-governance` | 6.154 | `references/controles-mcp-e-auditoria.md` |
| 13 | `ecosystem-delivery-orchestrator` | 6.088 | `references/platform-orchestration.md`, `references/rollout-and-cloud-safety.md` (existentes) |
| 14 | `chatbot-protocols-hitl` | 6.011 | `references/protocolos-e-isolamento-hitl.md` |
| 15 | `terraform-iac` | 5.734 | `references/state-seguranca-e-refatoracao.md` |
| 16 | `git-worktree-flow` | 5.476 | `references/worktree-e-politica-git.md` |
| 17 | `chatbot-agent-loop` | 5.456 | `references/orquestracao-e-roteamento.md` |
| 18 | `chatbot-context-memory` | 5.244 | `references/arquitetura-memoria-coala.md` |
| 19 | `azure-terraform-waf` | 5.220 | `references/official-docs-and-releases.md` (existente) |
| 20 | `chatbot-evals-llmops` | 5.197 | `references/metricas-evals-e-otel.md` |
| 21 | `powerbi-pbip-tmdl` | 5.152 | `references/local-modeling-and-static-mode.md` (existente) |
| 22 | `dataops-ci-cd` | 5.036 | `references/databricks-cli-and-security.md` (existente) |

#### 2.2 Campo `compatibility:` no Frontmatter YAML (`Req 3.3`)
- Aplicado às `21` skills que exigem hooks, scripts do harness ou ferramentas externas (ex.: `spec-driven`, `spec-fast-track`, `review`, `fix-bug`, `write-tests`, `git-worktree-flow`, `harness-setup`, `create-specialist`, `cross-repo-handoff`, `conventional-commits-pr`, `ecosystem-audit-triage`, `ecosystem-delivery-orchestrator`, `product-video-tutorial`, `explainer-video`, `frontend-visual-craft`, `playwright-edge-synthetic`, `pipeline-ci-cd`, `terraform-iac`, `azure-terraform-waf`, `postgres-ci-integration`, `pr-via-rest-api`).
- Formato: string curta entre aspas quando contiver `: ` ou caracteres YAML especiais, `<= 500` chars (ex.: `compatibility: "Requer Python >= 3.11 (stdlib) para validate_spec.py, spec_sync.py e verify.py."`).

#### 2.3 Leitura Combinada em `tests/harness/test_rule_content.py` (`Req 3.2`)
- Atualizar `_skill_bundle_text(slug: str) -> str` (`test_rule_content.py:1903-1910`) para concatenar `SKILL.md` + `sorted(references/*.md)` + `sorted(resources/*.md)`.
- Migrar os testes em `test_rule_content.py` que hoje leem apenas `SKILL.md` para as skills fatiadas (`review`, `create-specialist`, `harness-setup`, `git-worktree-flow`, `spec-driven`, `terraform-iac`, `dataops-ci-cd`, `pipeline-ci-cd`, `cross-repo-handoff`, `frontend-visual-craft`, `spark-delta-optimization`, `mcp-governance`, `ecosystem-delivery-orchestrator`) para usar `_skill_bundle_text(slug)`, preservando **100% das asserções normativas** (e mantendo leitura direta de `SKILL.md` onde o teste especificamente audita o frontmatter `description` ou o resumo de topo).
- Verificar também testes dedicados de skills (`test_ai_first_pipelines_skill.py`, `test_code_gardening_skill.py`, `test_product_video_skill.py`, `test_explainer_video_skill.py`) e garantir que todos leiam o bundle combinado quando validam diretrizes movidas para `references/`.

---

### Detalhamento 3: Validador AAIF / `skills-ref` em `scripts/harness/check_structure.py` (`Req 3.4`)

1. **Validador `stdlib-only` embutido (sempre executado em `check_skill_folder` e `_check_plugin_skills`):**
   - `SKILL_MAX_BYTES = 5_000`: compara `len(raw_lf_bytes) > SKILL_MAX_BYTES`.
   - `AAIF_ALLOWED_FRONTMATTER_KEYS = frozenset({"name", "description", "license", "compatibility", "metadata", "allowed-tools"})`: qualquer chave desconhecida no frontmatter YAML reprova com o nome da chave.
   - `COMPATIBILITY_MAX = 500`: se `compatibility` estiver presente, exige `1 <= len(val) <= 500` e `yaml_problems() == []`.
   - **Polaridade negativa (`CTX-02`):**
     - `NEGATIVE_DESC_RE`: `r"\b(n[aã]o\s+use|n[aã]o\s+se\s+aplica|fora\s+de\s+escopo|evite\s+para|exclu[ií]|exceto)\b"` (case-insensitive) no `description`.
     - `NEGATIVE_BODY_RE`: `r"(quando\s+n[aã]o\s+usar|n[aã]o\s+use\s+quando|fora\s+de\s+escopo|quando\s+n[aã]o\s+aplicar)"` (case-insensitive) no corpo do `SKILL.md`.
   - **Links relativos em `references/*.md`:** estender `_check_plugin_skills` para validar links relativos (`../` e `references/...`) também dentro de `references/*.md`, garantindo zero links quebrados após o fatiamento.
2. **Suporte opcional ao binário `skills-ref` (*Prefer Binary, Fallback `stdlib`*):**
   - Descoberta autocontida em `check_structure.py`: `resolve_skills_ref_binary(which=shutil.which) -> str | None` busca exclusivamente `which("skills-ref")` (nunca `npx -y`, `uvx`, `pip install` ou `@latest`).
   - Invocação quando presente: `argv = [binary, "validate", str(folder)]` executado via `runner(argv, capture_output=True, text=True, shell=False, timeout=30, check=False)` (com `# nosec B603` / justificativa explícita `>= 10` chars se necessário para linters, sempre lista `argv` sem `shell=True`).
   - Se `returncode != 0`, registra erro estruturado com o slug da skill e stderr/stdout resumido (sem vazar caminhos externos desnecessários).
   - Se `binary is None`, faz fallback silencioso e determinístico para o validador `stdlib-only` (já executado), sem falhar nem tentar baixar nada pela rede.
   - Parâmetros injetáveis `which` e `runner` permitem testar ambos os caminhos (binário ausente, binário verde, binário com erro e `TimeoutExpired`) de forma 100% determinística em `tests/harness/test_check_structure.py`.

---

### Detalhamento 4: Delta Specs Brownfield (`validate_spec.py`) e `docs/solutions/` (`Req 4`)

1. **Delta Specs em `scripts/harness/validate_spec.py`:**
   - Adicionar constante `DELTA_SECTION_HEADING = re.compile(r"^##\s+(?:\d+(?:\.\d+)*\.?\s+)?(ADDED|MODIFIED|REMOVED)\s*$", re.IGNORECASE)`.
   - Em `validate_requirements_text()`:
     - Detectar seções `## ADDED`, `## MODIFIED`, `## REMOVED` fora de blocos cercados (`fenced=False`).
     - Se nenhuma existir (specs tradicionais, como as `5` existentes), comportamento 100% inalterado (`SPEC VALID`).
     - Se uma ou mais existirem:
       - Proibir seção delta duplicada (ex.: dois `## ADDED` no mesmo `requirements.md`);
       - Exigir que cada seção delta declarada contenha ao menos um item de lista (`- ...`, `* ...`, `1. ...`) ou sub-heading `### ...` antes do próximo `## ` ou fim do arquivo;
       - Manter a validação integral de critérios EARS (`DEVE`/`DEVEM`/`SHALL`, sem `VAGUE_TERMS`) e `## Fora de Escopo`.
   - Em `parse_requirements` / `spec-state.v1` (`--json`): expor campo opcional `delta_sections: list[str]` (lista ordenada das seções delta presentes, vazia em specs tradicionais) sem quebrar consumidores existentes.
   - Manter `validate_spec.py` 100% `stdlib-only` e standalone (zero novos imports fora da stdlib; `test_validate_spec.py:650-693` continua verde).
2. **`docs/solutions/` (Camada Fria de Soluções):**
   - Criar `docs/solutions/README.md` (explicando finalidade, convenção de nomenclatura `YYYY-MM-DD-<slug>.md`, consulta por `researcher`/`planner` e regra de zero PII/segredos) e `docs/solutions/_template.md` (modelo enxuto em PT-BR: Sintoma, Causa Raiz, Solução Aplicada, Verificação, Prevenção).

---

### Detalhamento 5: Suíte Determinística `tests/skill_evals/` (`Req 5` / `CTX-04`)

- **Arquivos sob `tests/skill_evals/`:**
  1. `cases.json`: catálogo estruturado UTF-8 com:
     - `version`: `"1.0"`
     - `skills`: dicionário com todas as `52` skills, cada uma contendo `positive_prompts` (`>= 1` prompt realista em PT-BR que DEVE acionar a skill), `negative_prompts` (`>= 1` prompt alinhado à exclusão negativa `CTX-02` que NÃO DEVE acioná-la) e `expected_keywords` / `excluded_terms`.
     - `rule_obedience`: lista de casos verificando invariantes das regras críticas (zero credenciais hardcoded, conteúdo externo como dado, polaridade negativa, idioma PT-BR, `stdlib-only`).
  2. `eval_runner.py`: motor determinístico `stdlib-only` que:
     - Carrega frontmatters (`name`, `description`) e seções `Quando NÃO usar` de `plugin/skills/*/SKILL.md` em disco;
     - Avalia *trigger scoring* lexical normalizado (sem rede, sem LLM, sem relógio real) para verificar que cada `positive_prompt` pontua acima do limiar na skill alvo (e com margem sobre a cláusula de exclusão) e que cada `negative_prompt` aciona a fronteira negativa ou pontua melhor na skill alternativa adequada;
     - Fornece função pura `export_promptfoo_config(cases_path) -> dict` gerando estrutura compatível com `promptfoo` / `agent-skills-eval` para uso empírico opcional externo ao CI.
  3. `test_skill_triggers.py`: valida cobertura `52/52` (`>= 104` casos), `precision` e `recall` determinísticos offline e integridade do exportador `promptfoo`.
  4. `test_rule_obedience.py`: valida os casos de obediência às regras críticas em `plugin/rules/*.md`, `plugin/skills/*/SKILL.md` e `pyproject.toml`.
- **Compatibilidade com `harness.toml`:** `pytest`, `test-determinism` e `test-integrity` já varrem `tests/` inteiro; todos os arquivos em `tests/skill_evals/` seguirão estritamente as regras de determinismo (`0` rede, `0` relógio real, `0` `sleep`, `0` `skip`, `0` `# type: ignore` sem justificativa).

---

### Detalhamento 6: Ordenação Segura de Fatias e Única Fatia Humana

1. **Fatias pré-`check_structure`:** primeiro atualizamos `plugin/rules/*.md` (`CTX-05` PT-BR) e todas as `52` skills (`CTX-02` polaridade + `CTX-03` fatiamento `<= 5.000 B` em `references/` + `compatibility:`) junto com a leitura combinada em `tests/harness/test_rule_content.py` e a nova suíte `tests/harness/test_skill_polarity.py`.
2. **Ativação dos gates estruturais:** somente depois que `52/52` skills estão em conformidade é que ativamos o orçamento agregado (`CTX-01`), a polaridade obrigatória (`CTX-02`) e a conformidade AAIF/`skills-ref` (`CTX-03`) em `scripts/harness/check_structure.py` + `tests/harness/test_check_structure.py`.
3. **Delta Specs + `docs/solutions/` + `tests/skill_evals/`:** implementados em fatias independentes mantendo a versão `0.6.0` (para `changelog-version-sync` ficar sempre verde).
4. **Fatia final pré-humana (`ADR-0009` + bump `0.6.0 -> 0.7.0` + `uv.lock`):** atualiza `docs/adr/0009-wave-p3-context-aaif-evals.md`, `README.md`, `docs/CATALOG.md`, `CHANGELOG.md`, `scripts/harness/doctor.py`, manifestos, `uv.lock` e testes de versão.
5. **Única fatia humana (`- _Executor: humano_`):** executa `uv run python scripts/harness/check_tamper.py --update` para selar `harness/baseline.json` (cobrindo os 3 módulos modificados em `scripts/harness/`: `check_structure.py`, `validate_spec.py` e `doctor.py`), mantendo `0` edições em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.

## Modelo de Dados

- **Configuração de orçamento em `check_structure.py`:** constantes numéricas inteiras (`48_000`, `6_500`, `5_000`, `500`) e `frozenset` de chaves AAIF.
- **Esquema `tests/skill_evals/cases.json`:**
  ```json
  {
    "version": "1.0",
    "skills": {
      "<slug>": {
        "positive_prompts": ["..."],
        "negative_prompts": ["..."],
        "expected_signals": ["..."],
        "negative_signals": ["..."]
      }
    },
    "rule_obedience": [
      {
        "id": "OBED-01",
        "rule_file": "plugin/rules/security.md",
        "required_markers": ["..."],
        "forbidden_markers": ["..."]
      }
    ]
  }
  ```

## Tratamento de Erros

- **`check_structure.py`:** cada violação retorna string descritiva com caminho relativo, valor medido e limite (ex.: `context budget: base Quente+Morna is 49120 B, max 48000 B`; `plugin/skills/<slug>/SKILL.md: 5340 B exceeds AAIF limit of 5000 B`; `plugin/skills/<slug>/SKILL.md: missing negative polarity in description`). Timeout ou erro de `skills-ref` não derruba o processo com traceback não tratado: é convertido em entrada de erro na lista retornada.
- **`validate_spec.py`:** seções delta vazias ou duplicadas adicionam mensagem clara em `errors` (ex.: `requirements.md: duplicate delta section 'ADDED'` ou `requirements.md: empty delta section 'MODIFIED'`), retornando exit code `1`.
- **`tests/skill_evals/`:** falhas apontam exatamente o slug da skill e o prompt (positivo ou negativo) que falhou, facilitando diagnóstico imediato.

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Manter 100% das `52` skills, regras e `5` subagentes em PT-BR, aplicando `CTX-05` por concisão e remoção de redundâncias. | 2026-12-30 | Decisão fechada pelo usuário e coordenador. | Traduzir para inglês - rejeitada explicitamente pela diretriz do projeto. |
| D2 | Adotar `SKILL_MAX_BYTES = 5_000` (LF) e mover detalhes das `22` skills excedentes para `references/*.md` em PT-BR, atualizando `test_rule_content.py` para leitura combinada do bundle. | 2026-12-30 | Alinha com `CTX-03` e Progressive Disclosure sem perder nenhuma asserção normativa. | Manter `SKILL.md` monolítico ou remover testes - viola `CTX-03` e disciplina de testes. |
| D3 | Implementar validador AAIF/`agentskills.io` `stdlib-only` embutido em `check_structure.py` com invocação opcional de `skills-ref` via `shutil.which` (*Prefer Binary, Fallback `stdlib`*). | 2026-12-30 | Segue `ADR-0008` e mantém zero dependências Python e zero chamadas de rede. | Instalar `skills-ref` via `npx -y`/`uvx` ou exigir binário obrigatório - viola `MCP09` e quebra ambientes mínimos. |
| D4 | Medir orçamento agregado em bytes LF (`Quente + Morna <= 48.000 B` base; frontmatters ativos `<= 6.500 B` por perfil base e por diretório de skills em consumidor). | 2026-12-30 | Determinístico entre Windows e Linux e compatível com os cenários reais de `test_init.py` (`~5.500 B` no cenário com 7 packs). | Somar `.agents/skills/` + `.claude/skills/` juntos em `--agent all` - causaria contagem dupla artificial. |
| D5 | Implementar Delta Specs (`## ADDED`, `## MODIFIED`, `## REMOVED`) diretamente em `scripts/harness/validate_spec.py` sem módulos externos. | 2026-12-30 | Mantém execução standalone `python -I -X utf8` e materialização limpa por `_build_backend.py` (`ADR-0005`). | Criar helper irmão em `scripts/harness/` - quebraria `plugin/scripts/validate_spec.py` standalone. |
| D6 | Implementar `tests/skill_evals/` com motor lexical determinístico 100% offline + exportador para `promptfoo`/`agent-skills-eval`. | 2026-12-30 | Garante CI determinístico (`test-determinism` + `test-integrity` verdes) sem custo ou flakiness de LLM. | Chamar API de LLM real no `pytest` - viola determinismo e exige credenciais em CI. |
| D7 | Isolar a selagem de `harness/baseline.json` em única fatia `- _Executor: humano_` após todas as fatias de código e release `0.7.0`. | 2026-12-30 | Preserva governança humana (`ADR-0001`, `ADR-0008`) com apenas uma pausa humana na onda inteira. | Múltiplas pausas humanas por fatia - adiciona atrito desnecessário sem ganho de segurança. |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM01 injeção de prompt indireta | Conteúdo de `references/*.md`, `docs/solutions/*.md` e prompts em `tests/skill_evals/cases.json` | Todos os textos são auditados pelo gate `untrusted` (`check_untrusted.py`), tratados como dado e sem diretivas ocultas ou caracteres bidirecionais. | `check_untrusted.py` (`verify.py`) |
| LLM02 vazamento de segredo ou PII | Exemplos em `docs/solutions/_template.md`, `references/*.md` e prompts de `tests/skill_evals/cases.json` | Uso exclusivo de dados sintéticos, zero PII real e zero credenciais; scanner `secrets` ativo em todo o repositório. | `check_secrets.py` (`verify.py`) e `test_rule_obedience.py` |
| LLM05 saída não confiável / injeção de comando | Invocação opcional do binário `skills-ref` em `check_structure.py` | `argv` explícito como lista (`[binary, "validate", str(folder)]`), `shell=False`, `timeout=30`, descoberta estrita via `shutil.which("skills-ref")`. | `check_code_risks.py` e `test_check_structure.py` |
| LLM10 consumo ilimitado (denial-of-wallet / contexto) | Crescimento não controlado de regras, frontmatters e `SKILL.md` | Tetos determinísticos `48.000 B` (`Quente+Morna`), `6.500 B` (frontmatters ativos) e `5.000 B` (`SKILL.md`) impostos em `check_structure.py`, mais `timeout=30` no `skills-ref`. | `check_structure.py` e `test_check_structure.py` |
| ASI02 / ASI03 agência ou privilégio excessivo | Alteração de controles protegidos (`cli.py`, `core.toml`, `hooks.json`, `baseline.json`) | `0` edições em `cli.py`, `src/kuara/cli.py`, `core.toml` e `.agents/hooks.json`; selagem de `harness/baseline.json` isolada em tarefa `- _Executor: humano_`. | `check_controls.py`, `check_tamper.py` e auditoria `security-auditor` |
| MCP03 / MCP09 ferramenta envenenada ou instalação dinâmica | Execução de validadores externos (`skills-ref` ou `promptfoo`) | Proibição estrita de `npx -y`, `uvx`, `pip install` e `@latest`; nenhum servidor MCP novo é adicionado nem configurado. | `test_check_structure.py` e `test_binary_tools_contract.py` |

Considerado e não coberto: execução empírica contra LLMs remotos pagos (via `promptfoo`/APIs externas) — mantida fora do CI determinístico por política de zero rede e zero credenciais em testes automatizados, com exportação pronta para execução manual opt-in pelo mantenedor.

## Estratégia de Testes

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| 1.1 | Unitário | `test_context_budget_base_hot_warm_passes_and_rejects_overflow` | `tmp_path` com soma `<= 48.000 B` e `> 48.000 B` LF |
| 1.2 | Unitário | `test_context_budget_profile_frontmatters_passes_and_rejects_overflow` | `tmp_path` validando perfis `1/2/3` contra `6.500 B` |
| 1.3 | Unitário | `test_context_budget_consumer_skills_rejects_frontmatter_overflow` | `.agents/skills/` e `.claude/skills/` em `tmp_path` |
| 1.4 | Unitário | `test_databricks_rule_rejects_python_glob_regression` | `tmp_path` + verificação real em `harness/packs-contrib/databricks/` |
| 1.5 | Unitário | `tests/harness/test_check_structure.py` | Determinístico, `tmp_path`, sem rede nem `sleep` |
| 2.1, 2.2 | Estrutural | `tests/harness/test_skill_polarity.py::test_all_52_skills_have_negative_polarity` | Audita `52/52` skills reais + `30..1024` + `yaml_problems` |
| 2.3 | Unitário | `test_check_structure.py::test_skill_missing_negative_polarity_is_reported` | Casos negativos para `description` e corpo |
| 2.4 | Unitário | `tests/harness/test_skill_polarity.py` | `52/52` reais + sintéticos em `tmp_path` |
| 3.1 | Estrutural | `test_check_structure.py::test_all_52_skills_under_5000_bytes_and_valid_refs` | Verifica `<= 5.000 B` LF e links `references/*.md` |
| 3.2 | Integração | `tests/harness/test_rule_content.py` | `_skill_bundle_text` (`SKILL.md` + `references/` + `resources/`) |
| 3.3 | Estrutural | `test_check_structure.py::test_compatibility_field_validation_and_coverage` | `<= 500` chars, `yaml_problems`, cobertura das `21` skills |
| 3.4 | Unitário | `test_check_structure.py::test_aaif_validation_and_skills_ref_prefer_binary_fallback` | `which`/`runner` injetados (ausente, OK, erro, timeout) |
| 3.5 | Regressão | `test_rule_content.py` + `test_core_rules_reduced_below_baseline_pt_br` | `< 24.638 B` LF e `100%` dos testes de conteúdo verdes |
| 3.6 | Estrutural | `test_skill_polarity.py` + `test_rule_obedience.py` | Confirma PT-BR preservado |
| 4.1, 4.2 | Unitário | `test_validate_spec.py::test_delta_spec_sections_valid_empty_and_duplicate` | `ADDED`/`MODIFIED`/`REMOVED` válidos, vazios e duplicados |
| 4.3 | Regressão | `validate_spec.py --all` + `test_validate_spec.py` | `5/5` specs existentes + `wave-p3` retornam `SPEC VALID` |
| 4.4 | Isolamento | `test_validate_spec.py` (`python -I -X utf8`) + `test_packaging_cli.py` | Standalone `stdlib-only` e materialização `_build_backend.py` |
| 4.5 | Estrutural | `test_check_structure.py::test_docs_solutions_structure_is_valid` | `docs/solutions/README.md` e `_template.md` |
| 5.1 | Funcional | `tests/skill_evals/test_skill_triggers.py` | `52/52` skills, `>= 104` casos pos/neg, export `promptfoo` |
| 5.2 | Funcional | `tests/skill_evals/test_rule_obedience.py` | Regras críticas + PT-BR + `stdlib-only` |
| 5.3, 5.4 | Gate CI | `uv run pytest`, `test-determinism`, `test-integrity` | Código `0`, `0` skips, 100% offline |
| 6.1–6.5 | Gate completo | `uv run python scripts/harness/verify.py` + `git diff --stat` + `code-reviewer` + `security-auditor` | `15/15` `ALL GATES PASSED` e `VEREDITO: PASS` |
