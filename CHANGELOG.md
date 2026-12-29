# Changelog

Todas as mudanças notáveis do **Kûara** (`kuara`) são documentadas neste arquivo.

O formato segue [Keep a Changelog 1.1.0](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adere ao [Versionamento Semântico 2.0.0](https://semver.org/lang/pt-BR/).

## [0.1.0] - 2026-12-29

### Adicionado

- **Bootstrap open source do Kûara (`kuara`) a partir do núcleo limpo `ai-harness v0.27.0`:** extrai o runtime `stdlib-only` (`scripts/harness/`), o catálogo multi-provedor unificado (`Google Antigravity` + `Claude Code`), `52` skills em PT-BR, `5` subagentes nativos, `16` packs opt-in (`harness/packs/`), `10` guardas `PreToolUse` *fail-closed*, `4` hooks de ciclo de vida, catálogo MCP curado (`harness/mcp-catalog.toml`), pacote companheiro `packages/spec-board-mcp/` e a suíte determinística de regressão (`tests/harness/`).
- **Empacotamento e CLI `kuara` (`src/kuara/`):** backend PEP 517/660 `stdlib-only` (`kuara._build_backend`) e CLI `kuara` (`init`, `verify`, `doctor`, `catalog`, `recommend`) prontos para `uvx` e distribuição open source sob licença MIT.
- **ADRs fundacionais consolidados (`docs/adr/0001`..`0003`):** consolida a governança de integridade (`scripts/harness/cli.py` protegido, `harness/baseline.json` SHA-256), a arquitetura multi-provedor sem espelhos externos, os perfis de contexto, os packs e o catálogo MCP sem carregar o histórico de `50` specs e `74` ADRs do repositório de origem.
