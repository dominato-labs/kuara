# Progresso: `web-ui-skills` (`dominato-labs/kuara#20`)

## Core State (Estado Ativo)

- **Feature:** `web-ui-skills`
- **Issue:** `dominato-labs/kuara#20`
- **Worktree / Branch:** `/data/OpenBot/Workspaces/kuara/wt-web-ui-skills` (`feat/web-ui-skills`)
- **Fase atual:** Gate 4 (`Implement`) — **PAUSADO por conflito de contrato em `release-version-bump`**
- **Correlation ID:** N/A
- **Sync Mode:** N/A
- **Wave:** P4 (paralela com `#21`)
- **Bloqueios ativos:**
  - `harness/policies/release/scripts/check_changelog.py:67-73` (`_MINOR_ADDED_PREFIXES` inclui `"plugin/skills/"`) exige bump MINOR `0.10.0 -> 0.11.0` ao adicionar `plugin/skills/ux-ia-workspaces/`, mesmo com commits `chore(...)`.
  - O bump `0.10.0 -> 0.11.0` altera `CHANGELOG.md`, `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/marketplace.json`, `README.md`, `contracts/catalog.pt-BR.*` e `scripts/harness/doctor.py` (`KIT_VERSION`, selado em `harness/baseline.json:21` -> exige selagem humana via `check_tamper.py --update`), o que conflita com a restrição explícita do brief/ADR-0011 D5 de manter `0.10.0` até a `#23`.

## Histórico de Gates

- **Gate 1 (`Specify`):** `SPEC VALID` (aprovado pela sessão principal)
- **Gate 2 (`Design` + `## Segurança`):** parecer do Bibliotecário `APROVADO COM AJUSTES` (3 ajustes incorporados); aprovado pela sessão principal
- **Gate 3 (`Tasks`):** `SPEC VALID` (aprovado pela sessão principal)
- **Gate 4 (`Implement`):**
  - Tarefa `1` (`frontend-visual-craft`): concluída e commitada (`c65e32f`), `verify --fast` verde
  - Tarefa `2` (`dtcg-design-tokens`, `dataviz-accessibility-darkmode`, `playwright-edge-synthetic`): concluída e commitada (`8881dc3`), `verify --fast` verde
  - Tarefa `3` (`ux-ia-workspaces` + catálogo `54` skills + `contracts/catalog.pt-BR.*` + testes/evals): conteúdo concluído; **13/14 gates de `verify.py` verdes** (`secrets`, `untrusted`, `controls`, `code-risks`, `specs`, `structure`, `ruff-format`, `ruff-lint`, `pyright`, `pytest`, `test-determinism`, `test-integrity`, `changelog-version-sync`) + `public-catalog` verde; pausado exclusivamente em `release-version-bump` aguardando decisão do dono sobre bump `0.10.0 -> 0.11.0` + selagem humana de `harness/baseline.json`
  - Revisores independentes (`code-reviewer`, `security-auditor`) e abertura de PR: pendentes do desbloqueio de `release-version-bump`
