# ADR-0002: Runtime Unificado Multi-Provedor e Empacotamento `stdlib-only`

- Date: 2026-12-29
- Status: Accepted

## Context

O Kûara precisa atender simultaneamente múltiplos provedores de agentes (**Google Antigravity** e **Claude Code**) a partir de uma única fonte canônica, sem espelhos externos frágeis e sem exigir dependências de terceiros em runtime.

## Decision

1. **Fonte única multi-provedor (herda `ADR-0075` e `ADR-0076`):** `scripts/harness/dialect.py` (`DialectAdapter`), `scripts/harness/config.py` (`[project].providers`), `scripts/harness/init.py` e `tools/install.py` (`--agent antigravity|claude|all|auto`) projetam configurações nativas de Antigravity e Claude Code diretamente desta base, sem transpiladores externos ou workflows de espelho.
2. **Layout `.harness/` em repositórios consumidores (herda `ADR-0038` e `ADR-0061`):** `kuara init` / `cli.py init` consolida o runtime, baseline e packs do consumidor sob `<alvo>/.harness/`, mantendo `AGENTS.md` como mapa compartilhado (importado por `CLAUDE.md` via `@AGENTS.md`).
3. **Empacotamento Python `stdlib-only` (`src/kuara/`):** o pacote `kuara` usa backend PEP 517/660 in-tree (`kuara._build_backend`, `requires = []`, `[project] dependencies = []`) e expõe a CLI `kuara` (`init`, `verify`, `doctor`, `catalog`, `recommend`) pronta para execução via `uvx` ou instalação local.
4. **Hook `Stop` fail-safe (`fullyIdle`, herda `ADR-0050`):** o hook `Stop` evita executar `verify --fast` enquanto `fullyIdle` for `false` (aguardando subagentes ou tarefas em segundo plano), preservando marcadores de mutação e teto de continuações.

## Consequences

- Nenhuma dependência externa é exigida em runtime (`Python >= 3.11`, biblioteca padrão apenas).
- O caminho para a Onda `P1` (manifestos nativos `.claude-plugin`, `.antigravity-plugin`, `gemini-extension.json` e modo Thin-Repo primário com `--vendored` secundário) parte de uma CLI e empacotamento já determinísticos.
