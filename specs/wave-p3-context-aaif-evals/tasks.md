# Plano de Implementação: Onda P3 — Orçamento Agregado de Contexto, Conformidade AAIF, Delta Specs e Skill Evals (`v0.7.0`)

## Visão Geral

O trabalho foi fatiado em **8 fatias verticais** ordenadas para manter `verify.py --fast` verde após cada entrega intermediária:

1. **Fatia 1 (`CTX-05` + bundle em `test_rule_content.py`):** habilita leitura combinada do bundle de skill (`SKILL.md` + `references/*.md` + `resources/*.md`) e enxuga `plugin/rules/*.md` em PT-BR.
2. **Fatias 2, 3 e 4 (`CTX-02` + `CTX-03` em `52/52` skills):** fatiamento das `22` skills `> 5.000 B` em 2 lotes de `11` skills para `references/*.md` em PT-BR, polaridade negativa nas `52/52` skills, `compatibility:` nas `21` skills elegíveis e criação de `tests/harness/test_skill_polarity.py`.
3. **Fatia 5 (`CTX-01` + AAIF/`skills-ref` em `check_structure.py`):** ativa os novos gates estruturais somente após `52/52` skills estarem em conformidade.
4. **Fatia 6 (`P3.3`):** Delta Specs brownfield (`## ADDED`, `## MODIFIED`, `## REMOVED`) em `scripts/harness/validate_spec.py` (standalone `stdlib-only`) e `docs/solutions/`.
5. **Fatia 7 (`CTX-04`):** suíte determinística offline `tests/skill_evals/` cobrindo `52/52` skills (`>= 104` casos) e obediência às regras críticas.
6. **Fatia 8 (`P3.5`):** `ADR-0009` + docs + bump `0.6.0 -> 0.7.0` + `uv.lock` na fatia final pré-humana, seguida pela **única fatia `- _Executor: humano_`** (`check_tamper.py --update`) e pelo checkpoint final (`verify.py` `15/15` + `code-reviewer` + `security-auditor`).

Regras do plano:

- As tarefas rodam de cima para baixo e as dependências só apontam para tarefas anteriores, sem dependência para frente e sem ciclos.
- **Atomicidade de executor:** apenas a tarefa `8.2` declara `- _Executor: humano_`; todas as demais são executadas pelo `implementer` (1 tarefa por vez, TDD Red->Green).
- A versão `0.6.0` permanece intocada nas Fatias 1..7 para `changelog-version-sync` ficar sempre verde; o bump `0.6.0 -> 0.7.0` ocorre exclusivamente na Tarefa `8.1`.
- `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json` permanecem com `0` linhas modificadas durante toda a onda.

## Tarefas

- [x] 1. Enxugamento PT-BR de `plugin/rules/*.md` (`CTX-05`) e leitura combinada do bundle em `tests/harness/test_rule_content.py`
  - [x] 1.1 Atualizar `_skill_bundle_text(slug)` em `tests/harness/test_rule_content.py` e adicionar teste de teto reduzido para `plugin/rules/*.md` (Red)
    - Estender `_skill_bundle_text(slug)` para concatenar `SKILL.md` + `references/*.md` + `resources/*.md`, migrar os testes de conteúdo das skills fatiadas sem afrouxar asserções, e adicionar `test_core_rules_reduced_below_baseline_pt_br` (deve falhar antes do enxugamento).
    - Demo: `uv run pytest tests/harness/test_rule_content.py -k test_core_rules_reduced_below_baseline_pt_br` falha confirmando Red.
    - _Requisitos: 3.2, 3.5, 3.6_
  - [x] 1.2 Enxugar `plugin/rules/{ai-security,behavior,security,testing}.md` exclusivamente em PT-BR (Green)
    - Remover redundâncias mantendo 100% das diretrizes normativas em PT-BR e reduzindo o total das `4` regras core abaixo de `24.638 B` LF.
    - Demo: `uv run pytest tests/harness/test_rule_content.py` e `uv run python scripts/harness/verify.py --fast` retornam código `0`.
    - _Requisitos: 3.2, 3.5, 3.6_
    - _Depende de: 1.1_

- [x] 2. Lote A das `22` skills `> 5.000 B` (11 maiores skills -> `references/*.md`, polaridade negativa e `compatibility:`)
  - [x] 2.1 Fatiar as `11` maiores skills `> 5.000 B` em PT-BR (`harness-setup`, `spec-driven`, `pipeline-ci-cd`, `code-gardening`, `cross-repo-handoff`, `create-specialist`, `product-video-tutorial`, `review`, `frontend-visual-craft`, `ai-first-pipelines`, `spark-delta-optimization`)
    - Reduzir cada `SKILL.md` para `<= 4.800 B` LF movendo detalhes/checklists/exemplos para `references/*.md` em PT-BR, adicionar polaridade negativa no `description` (`30..1024` chars, `yaml_problems() == []`) e seção `## Quando NÃO usar` no corpo, adicionar `compatibility:` onde aplicável, e ajustar leituras de bundle em testes dedicados dessas skills se necessário sem afrouxar asserções.
    - Demo: `uv run pytest tests/harness/test_rule_content.py tests/harness/test_code_gardening_skill.py tests/harness/test_product_video_skill.py tests/harness/test_ai_first_pipelines_skill.py` e `uv run python scripts/harness/verify.py --fast` retornam código `0`.
    - _Requisitos: 2.1, 2.2, 3.1, 3.2, 3.3, 3.6_
    - _Depende de: 1.2_

- [x] 3. Lote B das `22` skills `> 5.000 B` (11 skills restantes -> `references/*.md`, polaridade negativa e `compatibility:`)
  - [x] 3.1 Fatiar as `11` skills restantes `> 5.000 B` em PT-BR (`mcp-governance`, `ecosystem-delivery-orchestrator`, `chatbot-protocols-hitl`, `terraform-iac`, `git-worktree-flow`, `chatbot-agent-loop`, `chatbot-context-memory`, `azure-terraform-waf`, `chatbot-evals-llmops`, `powerbi-pbip-tmdl`, `dataops-ci-cd`)
    - Reduzir cada `SKILL.md` para `<= 4.800 B` LF movendo detalhes para `references/*.md` em PT-BR, adicionar polaridade negativa no `description` e seção `## Quando NÃO usar` no corpo, e adicionar `compatibility:` onde aplicável.
    - Demo: `uv run pytest tests/harness/test_rule_content.py` e `uv run python scripts/harness/verify.py --fast` retornam código `0`.
    - _Requisitos: 2.1, 2.2, 3.1, 3.2, 3.3, 3.6_
    - _Depende de: 2.1_

- [x] 4. Lote C das `30` skills `<= 5.000 B` e suíte `tests/harness/test_skill_polarity.py`
  - [x] 4.1 Criar `tests/harness/test_skill_polarity.py` validando `52/52` skills e casos sintéticos (Red)
    - Validar polaridade negativa em `description` + corpo (`## Quando NÃO usar`), `<= 5.000 B` LF em `52/52` `SKILL.md`, `yaml_problems() == []`, `compatibility:` (`<= 500` chars) e idioma PT-BR, incluindo casos sintéticos negativos em `tmp_path` (deve falhar antes do Lote C).
    - Demo: `uv run pytest tests/harness/test_skill_polarity.py` falha listando apenas as skills do Lote C ainda pendentes.
    - _Requisitos: 2.1, 2.2, 2.4, 3.1, 3.3, 3.6_
    - _Depende de: 3.1_
  - [x] 4.2 Atualizar as `30` skills `<= 5.000 B` com polaridade negativa e `compatibility:` em PT-BR (Green)
    - Adicionar cláusula negativa concisa no `description` (`<= 90` chars extras) e seção `## Quando NÃO usar` no corpo de todas as `30` skills restantes, além de `compatibility:` nas elegíveis, mantendo `<= 5.000 B` LF e `yaml_problems() == []`.
    - Demo: `uv run pytest tests/harness/test_skill_polarity.py tests/harness/test_rule_content.py tests/harness/test_explainer_video_skill.py` e `uv run python scripts/harness/verify.py --fast` retornam código `0`.
    - _Requisitos: 2.1, 2.2, 2.4, 3.1, 3.3, 3.6_
    - _Depende de: 4.1_

- [x] 5. Gate de Orçamento Agregado (`CTX-01`), Polaridade (`CTX-02`) e Conformidade AAIF/`skills-ref` (`CTX-03`) em `scripts/harness/check_structure.py`
  - [x] 5.1 Escrever testes (Red) em `tests/harness/test_check_structure.py` e atualizar fixtures sintéticas de `SKILL.md`
    - Atualizar `LONG_DESCRIPTION`, `SKILL`, `PLUGIN_SKILL` e `test_skill_description_bounds` com polaridade negativa válida; adicionar testes para orçamento `Quente + Morna <= 48.000 B`, frontmatters por perfil base e consumidor `<= 6.500 B`, proteção anti-regressão de `databricks.md` sem `**/*.py`, polaridade obrigatória, `SKILL_MAX_BYTES = 5_000`, `AAIF_ALLOWED_FRONTMATTER_KEYS`, `compatibility <= 500`, links em `references/*.md` e `skills-ref` opcional (*Prefer Binary, Fallback `stdlib`* com `which`/`runner` injetados).
    - Demo: `uv run pytest tests/harness/test_check_structure.py` falha nos novos testes confirmando Red.
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 2.3, 3.4_
    - _Depende de: 4.2_
  - [x] 5.2 Implementar `check_context_budget`, polaridade obrigatória e validador AAIF/`skills-ref` em `scripts/harness/check_structure.py` (Green)
    - Implementar validação `stdlib-only` em `check_structure.py` + `resolve_skills_ref_binary` / `validate_skill_aaif` (`shell=False`, `timeout=30`, sem `npx -y`/`uvx`/`@latest`), garantindo aprovação no repositório canônico e nos testes de consumidor (`test_init.py`).
    - Demo: `uv run pytest tests/harness/test_check_structure.py tests/harness/test_init.py tests/harness/test_skill_polarity.py` e `uv run python scripts/harness/verify.py --fast` retornam código `0`.
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 2.3, 3.4_
    - _Depende de: 5.1_

- [x] 6. Delta Specs Brownfield em `scripts/harness/validate_spec.py` e camada fria `docs/solutions/` (`P3.3`)
  - [x] 6.1 Escrever testes (Red) para Delta Specs em `tests/harness/test_validate_spec.py` e para `docs/solutions/` em `tests/harness/test_check_structure.py`
    - Cobrir seções `## ADDED`, `## MODIFIED` e `## REMOVED` (válidas, vazias, duplicadas, extração `delta_sections` em `--json`, standalone `python -I -X utf8` e regressão das `5` specs existentes) e presença/validação de `docs/solutions/README.md` e `docs/solutions/_template.md`.
    - Demo: `uv run pytest tests/harness/test_validate_spec.py -k delta` falha confirmando Red.
    - _Requisitos: 4.1, 4.2, 4.3, 4.4, 4.5_
    - _Depende de: 5.2_
  - [x] 6.2 Implementar Delta Specs em `scripts/harness/validate_spec.py` (standalone `stdlib-only`) e criar `docs/solutions/` em PT-BR (Green)
    - Adicionar validação de `## ADDED`/`## MODIFIED`/`## REMOVED` sem novos imports externos mantendo `python -I -X utf8` e materialização em `_build_backend.py`; criar `docs/solutions/README.md` e `docs/solutions/_template.md` em PT-BR.
    - Demo: `uv run pytest tests/harness/test_validate_spec.py tests/harness/test_packaging_cli.py`, `uv run python scripts/harness/validate_spec.py --all` e `uv run python scripts/harness/verify.py --fast` retornam código `0`.
    - _Requisitos: 4.1, 4.2, 4.3, 4.4, 4.5_
    - _Depende de: 6.1_

- [x] 7. Suíte Determinística Offline `tests/skill_evals/` (`P3.4` / `CTX-04`)
  - [x] 7.1 Implementar catálogo `cases.json` (`52/52` skills, `>= 104` casos pos/neg + obediência), `eval_runner.py` e testes `test_skill_triggers.py` e `test_rule_obedience.py`
    - Cobrir todas as `52` skills com prompts positivos e negativos alinhados a `CTX-02`, incluir casos de obediência às regras críticas, função pura `export_promptfoo_config()` compatível com `promptfoo`/`agent-skills-eval`, zero rede/relógio/`sleep`/`skip`.
    - Demo: `uv run pytest tests/skill_evals/`, `uv run python harness/packs/python/scripts/check_test_determinism.py`, `uv run python harness/packs/python/scripts/check_test_integrity.py` e `uv run python scripts/harness/verify.py --fast` retornam código `0`.
    - _Requisitos: 5.1, 5.2, 5.3, 5.4_
    - _Depende de: 6.2_

- [ ] 8. Governança (`ADR-0009`), Release `0.7.0`, Selagem Humana de `harness/baseline.json` e Checkpoint Final (`P3.5`)
  - [x] 8.1 Criar `docs/adr/0009-wave-p3-context-aaif-evals.md`, atualizar docs (`README.md`, `docs/CATALOG.md`, `CHANGELOG.md`) e aplicar bump sincronizado `0.6.0 -> 0.7.0` + `uv.lock`
    - Sincronizar `0.7.0` em `pyproject.toml`, `src/kuara/__init__.py`, `scripts/harness/doctor.py`, manifestos raiz/plugin, `README.md`, `CHANGELOG.md`, `docs/CATALOG.md`, `uv.lock` e testes (`test_version_sync.py`, `test_packaging_cli.py`, `test_check_structure.py`), preservando `0` edições em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.
    - Demo: `uv run pytest tests/harness/test_version_sync.py tests/harness/test_packaging_cli.py tests/harness/test_check_structure.py` e `uv run python harness/policies/release/scripts/check_changelog.py --check-version-sync` retornam código `0`.
    - _Requisitos: 6.1, 6.2, 6.3_
    - _Depende de: 7.1_
  - [ ] 8.2 Selar `harness/baseline.json` após alterações em `check_structure.py`, `validate_spec.py` e `doctor.py`
    - _Executor: humano_
    - Executar `uv run python scripts/harness/check_tamper.py --update` e confirmar `uv run python scripts/harness/check_tamper.py` verde.
    - Demo: `uv run python scripts/harness/check_tamper.py` imprime `OK` com código `0`.
    - _Requisitos: 6.4_
    - _Depende de: 8.1_
  - [ ] 8.3 Checkpoint final: `verify.py` completo (`15/15`), `git diff --stat` e auditorias independentes `code-reviewer` + `security-auditor`
    - Executar `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`), reler `git diff --stat` confirmando `0` edições em `cli.py`/`src/kuara/cli.py`/`core.toml`/`hooks.json`, e obter `VEREDITO: PASS` de `code-reviewer` e `security-auditor` em contexto independente.
    - Demo: `uv run python scripts/harness/verify.py` imprime `ALL GATES PASSED` e `progress.md` registra `VEREDITO: PASS`.
    - _Requisitos: 6.2, 6.5_
    - _Depende de: 8.2_

## Notas

- **Fora de escopo:** tradução EN (`CTX-05` EN rejeitada), Etapa 4 (instalação global em `~/.gemini/config/` ou `~/.claude/`), chamadas reais a LLMs/rede em CI e edição de `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.
- **Pausa humana:** ao concluir a Tarefa `8.1`, o coordenador pausa em `WAITING_HUMAN` na Tarefa `8.2` e notifica a sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d` via `send_message`.
