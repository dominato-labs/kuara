# ADR-0009: Orçamento Agregado de Contexto, Conformidade AAIF, Delta Specs e Skill Evals (Onda P3)

- Date: 2026-12-30
- Status: Accepted

## Context

Após a entrega do padrão *Prefer Binary, Fallback `stdlib`* na Onda P2-B (`ADR-0008`, `0.6.0`), a auditoria arquitetural do **Kûara** (`kuara`) identificou lacunas na gestão agregada do orçamento de contexto (`CTX-01`..`CTX-05`), na padronização AAIF/`agentskills.io` das `52` skills, no suporte a Delta Specs brownfield e na avaliação determinística offline de disparo de skills:

- `scripts/harness/check_structure.py` validava apenas tetos individuais por arquivo (`24.000 B`), sem teto agregado para as camadas `Quente + Morna` nem para o somatório dos frontmatters ativos por perfil ou consumidor;
- `22/52` skills possuíam `SKILL.md > 5.000 B` (com pico de `17.375 B` em `harness-setup`), `44/52` não declaravam fronteira negativa no `description` YAML (`51/52` sem cláusula de exclusão no corpo) e `0/52` declaravam `compatibility:`;
- as `4` regras core (`plugin/rules/{ai-security,behavior,security,testing}.md`) somavam `24.638 B` LF;
- `scripts/harness/validate_spec.py` validava apenas `requirements.md` tradicionais e não existia camada fria estruturada `docs/solutions/` nem suíte determinística offline `tests/skill_evals/`.

Ao mesmo tempo, a evolução precisa preservar integralmente os invariantes do projeto: `100%` do catálogo em PT-BR (rejeição explícita de tradução para inglês), `52` skills, `3` camadas (`packs`, `packs-contrib`, `policies`), `10` guardas *fail-closed*, `4` hooks em `.agents/hooks.json`, runtime e empacotamento estritamente `stdlib-only` (`[project] dependencies = []`, `[build-system] requires = []`), e `0` edições por agentes em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`.

## Decision

1. **`D1` — Orçamento Agregado de Contexto (`CTX-01`) em `scripts/harness/check_structure.py`:**
   - Implementar `check_context_budget(root)` com medição determinística em bytes LF:
     - Base `Quente + Morna <= 48.000 B` (`CONTEXT_HOT_WARM_MAX_BYTES = 48_000`), somando `harness/templates/AGENTS.md`, `plugin/rules/{ai-security,behavior,security,testing}.md` e `harness/templates/{product,tech,structure,anti-patterns}.md` (reduzida para `28.389 B` LF após `CTX-05`);
     - Frontmatters ativos por perfil base (`1`, `2`, `3` em `harness/catalog.toml`) e em repositórios consumidores (`.agents/skills/` e `.claude/skills/` avaliados independentemente para evitar contagem dupla em `--agent all`) `<= 6.500 B` (`SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500`);
     - Proteção anti-regressão garantindo que `harness/packs-contrib/databricks/rules/databricks.md` não inclua `**/*.py` no campo `globs:`.

2. **`D2` — Polaridade Negativa Obrigatória (`CTX-02`) e Preservação 100% em PT-BR (`CTX-05`):**
   - Exigir polaridade negativa explícita em PT-BR no `description` YAML (`30..1024` chars, `yaml_problems() == []`) e no corpo (`## Quando NÃO usar`) em `52/52` skills, validada por `scripts/harness/check_structure.py` e `tests/harness/test_skill_polarity.py`.
   - Rejeitar tradução para inglês (`CTX-05` EN descartada): manter `100%` das `52` skills, regras e `5` subagentes em PT-BR e enxugar as `4` regras core (`ai-security.md`, `behavior.md`, `security.md`, `testing.md`) sem perda normativa de `24.638 B` para `17.436 B` LF.

3. **`D3` — Progressive Disclosure (`CTX-03`), `compatibility:` e Conformidade AAIF/`agentskills.io`:**
   - Fatiar as `22` skills que excediam `5.000 B` movendo checklists, exemplos e detalhes para `references/*.md` em PT-BR, garantindo `SKILL.md <= 5.000 B` LF em `52/52` skills (pico atual de `4.652 B`), com atualização de `_skill_bundle_text` em `tests/harness/test_rule_content.py` para leitura combinada do bundle sem afrouxar asserções.
   - Declarar `compatibility:` (`<= 500` chars) nas `21` skills elegíveis com requisitos de runtime, hooks ou ferramentas externas.
   - Embutir validador AAIF/`agentskills.io` `stdlib-only` em `scripts/harness/check_structure.py` (`SKILL_MAX_BYTES = 5_000`, `AAIF_ALLOWED_FRONTMATTER_KEYS`, `COMPATIBILITY_MAX = 500`, validação de links relativos em `references/*.md`) e adicionar suporte opcional ao binário `skills-ref` via `resolve_skills_ref_binary` e `validate_skill_aaif` no padrão *Prefer Binary, Fallback `stdlib`* (`shell=False`, `timeout=30`, zero `npx -y`/`uvx`/`@latest`).

4. **`D4` — Delta Specs Brownfield e Camada Fria `docs/solutions/` (`P3.3`):**
   - Estender `scripts/harness/validate_spec.py` (mantendo execução 100% `stdlib-only` e standalone `python -I -X utf8`, materializada no build por `src/kuara/_build_backend.py`) para aceitar opcionalmente as seções `## ADDED`, `## MODIFIED` e `## REMOVED`, rejeitando seções delta duplicadas ou vazias e expondo `delta_sections` no `--json`, sem alterar a validação das specs tradicionais.
   - Criar `docs/solutions/README.md` e `docs/solutions/_template.md` em PT-BR como camada fria consultável para registro de soluções sem PII ou segredos.

5. **`D5` — Suíte Determinística Offline `tests/skill_evals/` (`CTX-04`):**
   - Criar `tests/skill_evals/cases.json` cobrindo `52/52` skills (`104` casos positivos/negativos alinhados à polaridade negativa `CTX-02`) e `5` casos de obediência às regras críticas (`OBED-01`..`OBED-05`).
   - Implementar `tests/skill_evals/eval_runner.py`, `tests/skill_evals/test_skill_triggers.py` e `tests/skill_evals/test_rule_obedience.py` 100% offline (`stdlib-only`, zero rede, zero relógio real, zero `sleep`/`skip`) e expor função pura `export_promptfoo_config()` para auditoria empírica externa opcional com `promptfoo` / `agent-skills-eval`.

6. **`D6` — Preservação de Invariantes, Governança Humana e Bump `0.6.0 -> 0.7.0`:**
   - Preservar `100%` dos invariantes: `52` skills em PT-BR, `3` camadas (`packs`, `packs-contrib`, `policies`), `10` guardas *fail-closed*, `4` hooks em `.agents/hooks.json`, `[project] dependencies = []` e `[build-system] requires = []`.
   - Manter `0` edições em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`; concentrar a selagem de `harness/baseline.json` em única tarefa humana (`- _Executor: humano_`) via `uv run python scripts/harness/check_tamper.py --update` após alterações em `scripts/harness/check_structure.py`, `scripts/harness/validate_spec.py` e `scripts/harness/doctor.py`.
   - Aplicar bump sincronizado `0.6.0 -> 0.7.0` em `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `scripts/harness/doctor.py` (`KIT_VERSION`), `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `docs/CATALOG.md`, `CHANGELOG.md` e testes de versão (preservando `packages/spec-board-mcp/package.json` em `0.1.0` conforme `ADR-0004`).

## Consequences

- **Previsibilidade e economia de contexto:** tetos mecânicos (`48.000 B` base, `6.500 B` frontmatters, `5.000 B` `SKILL.md`) impedem inflação silenciosa da janela inicial dos agentes enquanto preservam `100%` da cobertura normativa em PT-BR via `references/*.md` e regras enxutas.
- **Qualidade de disparo e interoperabilidade AAIF:** polaridade negativa em `52/52` skills, `compatibility:` nas `21` skills aplicáveis e suíte offline `tests/skill_evals/` reduzem falsos positivos de ativação sem depender de chamadas externas pagas em CI.
- **Restrições preservadas:** nenhum gate ou teste pode introduzir dependências externas em runtime ou chamadas de rede/LLM em CI; arquivos protegidos sob governança humana permanecem inalterados e `harness/baseline.json` só é atualizado pelo mantenedor humano via `check_tamper.py --update`.
