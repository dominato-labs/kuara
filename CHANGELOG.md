# Changelog

Todas as mudanças notáveis do **Kûara** (`kuara`) são documentadas neste arquivo.

O formato segue [Keep a Changelog 1.1.0](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adere ao [Versionamento Semântico 2.0.0](https://semver.org/lang/pt-BR/).

## [0.2.0] - 2026-12-29

### Adicionado

- **Roteamento declarativo de subagentes (`SEC-08`):** suporte à seção `[subagent_routing]` em `scripts/harness/config.py` (`SubagentRoutingConfig`, validação estrita de tokens, mesclagem aditiva segura com rejeição de conflito entre tokens leves e pesados/bloqueados e `load_subagent_routing`) e parametrização de `subagent_routing(event, config_path=None)` em `scripts/harness/guards.py` e `scripts/harness/hook.py` com falha fechada em `ConfigError`. A tabela canônica em `harness/core.toml` é aplicada na etapa humana da Onda P0.
- **Expansão somente leitura do catálogo MCP (`MCP-04`):** adiciona `3` novos servidores curados em `harness/mcp-catalog.toml` — `dbhub` (`@bytebase/dbhub@2.9.0` com `--config .harness/dbhub.readonly.toml`), `sentry-mcp` (`@sentry/mcp-server@4.9.0` com `--skills=inspect`) e `linear-readonly` (`https://mcp.linear.app/mcp/readonly`) — totalizando `14` servidores (`13` first-party + `context7`), 100% RO e validados passivamente sem escrever configs MCP do usuário.
- **Metadados de licença MIT e empacotamento PEP 639 (`LIC-01`..`LIC-03`):** declara `license = "MIT"`, `license-files = ["LICENSE"]`, `authors` e `classifiers` em `pyproject.toml`; atualiza `src/kuara/_build_backend.py` para emitir `Metadata-Version: 2.4` com `License-Expression: MIT`, `License-File: LICENSE`, `<dist-info>/licenses/LICENSE` no wheel/RECORD/`prepare_metadata_for_build_*` e `LICENSE` na raiz do sdist determinístico (`stdlib-only`); adiciona `license`, `repository` e `homepage` em `plugin/plugin.json` e `license: MIT` no frontmatter das `52` skills em `plugin/skills/*/SKILL.md`.
- **ADR de controles da Onda P0 (`docs/adr/0004`):** documenta `SEC-01`..`SEC-08`, `LIC-01`..`LIC-03`, `MCP-01`/`MCP-04`, o bump `0.2.0` e o fluxo de selagem humana de `harness/baseline.json` via `check_tamper.py --update`.

### Corrigido

- **Hardening de `data_egress` (`SEC-01`..`SEC-04`):** fecha bypasses em `curl`/`curl.exe` (métodos `-X<METHOD>` colados, `--request=<METHOD>`, `DELETE` e prefixos longos `--data-raw=`, `--data-urlencode=`, `--data-ascii=`, `--json=`, `--form-string=`, `--upload-file=`), endurece `_is_loopback_only_target` (parsing de flags com valor, `--url` e modo `is_pwsh` exigindo 100% de alvos `http(s)://` em loopback explícito), bloqueia `--method` e `--body-file`/`--body-data` em `wget`/`wget.exe` e bloqueia clientes HTTP inline em Python (`urllib.request`, `http.client`, `requests`, `httpx`) e Node.js (`fetch`, `http.request`, `https.request`) para destinos fora de loopback explícito, preservando paridade *fail-closed* Antigravity/Claude.
- **Hardening de `dangerous_shell` e `exfil_url` (`SEC-05` e `SEC-06`):** bloqueia `rm.exe` recursivo/forçado fora de alvos seguros, chaves coladas `/s/q` e `/q/s` em `rd`/`rmdir`/`del`/`erase` (e `.exe`), abreviações PowerShell de `-Recurse` + `-Force` em `Remove-Item`/`ri` (preservando `-f`/`-Filter`) e imagens Markdown ou embeds HTML auto-carregáveis externos com query string (`?`) ou fragmento (`#`) em eventos `write`.
- **Isolamento de `STATE_DIR` por UID em POSIX (`SEC-07`):** em `scripts/harness/hook.py`, resolve `STATE_DIR` para `kuara-<uid>` com criação `0o700` e validação `lstat()` (sem symlink, diretório regular, `st_uid == os.getuid()` e `(st_mode & 0o077) == 0`) em POSIX e `kuara` no Windows, com resposta *fail-closed* em `PreToolUse`. A convergência na raiz protegida `scripts/harness/cli.py` ocorre na etapa humana dedicada.
- **Referências do `spec-board-mcp` (`MCP-01`):** corrige `maintainer = "kuara"`, `official_docs_url = "https://github.com/MatheusR0drigues/kuara"` e caminhos `/path/to/kuara/packages/spec-board-mcp/dist/server.mjs` em `harness/mcp-catalog.toml`.

## [0.1.0] - 2026-12-29

### Adicionado

- **Bootstrap open source do Kûara (`kuara`) a partir do núcleo limpo `ai-harness v0.27.0`:** extrai o runtime `stdlib-only` (`scripts/harness/`), o catálogo multi-provedor unificado (`Google Antigravity` + `Claude Code`), `52` skills em PT-BR, `5` subagentes nativos, `16` packs opt-in (`harness/packs/`), `10` guardas `PreToolUse` *fail-closed*, `4` hooks de ciclo de vida, catálogo MCP curado (`harness/mcp-catalog.toml`), pacote companheiro `packages/spec-board-mcp/` e a suíte determinística de regressão (`tests/harness/`).
- **Empacotamento e CLI `kuara` (`src/kuara/`):** backend PEP 517/660 `stdlib-only` (`kuara._build_backend`) e CLI `kuara` (`init`, `verify`, `doctor`, `catalog`, `recommend`) prontos para `uvx` e distribuição open source sob licença MIT.
- **ADRs fundacionais consolidados (`docs/adr/0001`..`0003`):** consolida a governança de integridade (`scripts/harness/cli.py` protegido, `harness/baseline.json` SHA-256), a arquitetura multi-provedor sem espelhos externos, os perfis de contexto, os packs e o catálogo MCP sem carregar o histórico de `50` specs e `74` ADRs do repositório de origem.
