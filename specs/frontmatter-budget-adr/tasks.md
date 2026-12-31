# Tarefas: ADR-0011 e Calibração de Orçamento de Frontmatters por Perfil (`CTX-01 v2`)

**Feature:** `frontmatter-budget-adr`
**Issue:** `dominato-labs/kuara#19`

## Lista de Tarefas

- [x] 1. Criar `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md` em PT-BR formalizando D1 a D5 da Onda P4
  - Redigir o ADR no formato canônico do repositório (`Date`, `Status: Accepted`, `## Context`, `## Decision`, `## Consequences`), documentando D1 (`CTX-01 v2`), D2 (`54ª` skill `ux-ia-workspaces`, `constellation`, `group = "web-ui"`), D3 (Contrato Espacial de 4 Linhas / 2-Pass UI Gate), D4 (sensor `check_web_ui.py` em 2 tiers: `Tier A` *fail-closed* + `Tier B` *shrink-only ratchet* via `[web_ui.baseline]` lido por `tomllib` autocontido) e D5 (selagem humana obrigatória de `harness/baseline.json` no fechamento da onda, alvo `0.10.0 -> 0.11.0`, com nota histórica da abertura sobre `v0.8.0`).
  - Validar que não há referências quebradas ou vazamentos (`uv run python scripts/harness/check_structure.py` e `uv run python scripts/harness/verify.py --fast`).
  - _Requisitos: 3.1, 3.2_

- [x] 2. Implementar calibração por perfil em `scripts/harness/check_structure.py` com TDD (testes primeiro em `tests/harness/test_check_structure.py`)
  - **Red:** adicionar em `tests/harness/test_check_structure.py` os testes determinísticos offline (`tmp_path`) `test_context_budget_consumer_scales_by_profile` (parametrizado para `.harness/config.toml` e `harness.toml`, Perfis `1`, `2` e `3`, `.agents/skills/` e `.claude/skills/` independentes e em coexistência no limite exato + estouro de `+1` byte) e `test_context_budget_consumer_profile_fail_closed_and_precedence` (ausência de manifesto, `profile` ausente, `true`, `"2"`, `0`, `4`, TOML malformado, symlink no arquivo, symlink no diretório `.harness/`, e precedência `.harness/config.toml > harness.toml`), confirmando falha antes da implementação.
  - **Green:** implementar em `scripts/harness/check_structure.py` as constantes `CONSUMER_SKILL_FRONTMATTER_BUDGET_BY_PROFILE` e `_CONSUMER_CONFIG_MAX_BYTES`, o helper *fail-closed* `_consumer_profile(root)` (com checagem anti-symlink em componentes intermediários, `stat.S_ISREG` + `os.fstat`, leitura limitada anti-TOCTOU `fh.read(_CONSUMER_CONFIG_MAX_BYTES + 1)` e `tomllib.loads` `stdlib-only`) e atualizar `check_context_budget(root)` preservando `SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500` para os perfis base em `harness/catalog.toml`.
  - **Verificação:** rodar `uv run pytest tests/harness/test_check_structure.py`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` e `uv run python scripts/harness/verify.py --fast` (exceto o drift esperado de `tamper` sobre `scripts/harness/check_structure.py`, pois `harness/baseline.json` é selado exclusivamente no nó humano `3`).
  - _Requisitos: 1.1, 1.2, 2.1, 2.2, 2.3, 2.4, 4.1, 4.2_
  - _Depende de: 1_

- [x] 3. Selar `harness/baseline.json` após revisão independente e push da branch
  - _Executor: humano_
  - Após o `verify.py` completo (todos os gates verdes exceto `tamper` sobre `scripts/harness/check_structure.py`), `code-reviewer` (`VEREDITO: PASS`), `security-auditor` (`VEREDITO: PASS`) e push em `origin/feat/frontmatter-budget-adr`, o mantenedor humano autoriza ou executa `uv run python scripts/harness/check_tamper.py --update` para selar `harness/baseline.json` e autoriza a abertura do PR (`Closes #19`) para o **GitHub (Revisor)**.
  - _Requisitos: 4.2_
  - _Depende de: 2_
