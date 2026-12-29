# ADR-0004: Hardening de Segurança da Onda P0, Roteamento Declarativo e Empacotamento PEP 639

- Date: 2026-12-29
- Status: Accepted

## Context

Após o bootstrap `0.1.0` (`ADR-0001`..`ADR-0003`), a auditoria da Onda P0 (`specs/wave-p0-hardening/`) identificou lacunas nas guardas `PreToolUse` (`SEC-01`..`SEC-06`), falta de isolamento por UID no diretório temporário de estado em ambientes POSIX multiusuário (`SEC-07`), listas de modelos de roteamento acopladas em código Python (`SEC-08`), ausência de metadados de licença MIT no padrão PEP 639 (`LIC-01`..`LIC-03`) e referências legadas mais lacunas de cobertura no catálogo MCP somente leitura (`MCP-01`, `MCP-04`).

Como as correções alteram seis arquivos monitorados pela baseline anti-tamper `harness/baseline.json` (`scripts/harness/guards.py`, `scripts/harness/hook.py`, `scripts/harness/cli.py`, `scripts/harness/config.py`, `harness/core.toml` e `scripts/harness/doctor.py`), esta decisão precisa ficar registrada antes da selagem humana prevista no `ADR-0001`, preservando o runtime `stdlib-only` e a paridade multi-provedor (**Google Antigravity** e **Claude Code**).

## Decision

1. **Hardening de guardas `PreToolUse` (`SEC-01`..`SEC-06` em `scripts/harness/guards.py`, `D5`):**
   - `data_egress`: endurecer `curl`/`curl.exe` (`-X<METHOD>`, `--request=<METHOD>` para `POST`/`PUT`/`PATCH`/`DELETE` e prefixos longos `--data-raw=`, `--data-urlencode=`, `--data-ascii=`, `--json=`, `--form-string=`, `--data=`, `--data-binary=`, `--form=`, `--upload-file=` case-insensitive, mantendo `-d`/`-F`/`-T` case-sensitive), parser de flags com valor e `--url` em `_is_loopback_only_target` exigindo ao menos um alvo e 100% em loopback explícito (`http`/`https`), `wget`/`wget.exe` (`piped_in`, `--post-*`, `--body-*`, `--method`) e clientes HTTP inline em Python (`urllib.request`, `http.client`, `requests`, `httpx`) e Node.js (`-e`, `--eval`, `-p`, `--print`).
   - `dangerous_shell`: cobrir `rm.exe`, chaves coladas `/s/q` e `/q/s` (qualquer caixa) em `rd`/`rmdir`/`del`/`erase` (e `.exe`), e abreviações PowerShell válidas de `-Recurse` (`-r`..`-recurse`) com `-Force` (`-fo`..`-force`) em `Remove-Item`/`ri`, preservando `-f` isolado e `-Filter`.
   - `exfil_url`: bloquear em eventos `write` imagens Markdown remotas e elementos HTML auto-carregáveis fora de loopback contendo `?` ou `#` (sem criar allowlist nova em `harness.toml`), preservando imagens remotas estáticas sem `?`/`#`, caminhos locais e links comuns.
   - Todas as violações preservam o contrato *fail-closed* multi-provedor: código `0` com JSON `{"decision": "deny", "reason": ...}` para Antigravity e código `2` com motivo em `stderr` para Claude Code.

2. **Isolamento POSIX de `STATE_DIR` (`SEC-07` em `scripts/harness/hook.py` e `scripts/harness/cli.py`, `D3`):**
   - Em sistemas POSIX (`os.name != "nt"`), convergir `STATE_DIR` em `scripts/harness/hook.py` e `scripts/harness/cli.py` para `Path(tempfile.gettempdir()) / f"kuara-{os.getuid()}"`, criado com modo `0o700` e validado via `lstat()` antes de qualquer leitura ou escrita (`not S_ISLNK`, `S_ISDIR`, `st_uid == os.getuid()` e `(st_mode & 0o077) == 0`). Qualquer violação lança `PermissionError` e mantém `PreToolUse` em modo *fail-closed*.
   - No Windows (`os.name == "nt"`), resolver para `Path(tempfile.gettempdir()) / "kuara"` sem chamar `os.getuid()`.
   - Por ser a raiz de recuperação protegida pelo `ADR-0001`, a edição de `scripts/harness/cli.py` permanece isolada em tarefa executada exclusivamente pelo mantenedor humano.

3. **Roteamento declarativo `[subagent_routing]` (`SEC-08` em `harness/core.toml`, `scripts/harness/config.py`, `scripts/harness/guards.py` e `scripts/harness/hook.py`, `D4`):**
   - Declarar as 8 listas canônicas de classificação de modelos em `[subagent_routing]` no `harness/core.toml` (`heavy_model_tokens`, `heavy_swarm_tokens`, `light_claude_tokens`, `light_antigravity_models`, `light_antigravity_tokens`, `light_swarm_unconditional_tokens`, `light_swarm_tiered_tokens`, `light_swarm_allowed_tiers`).
   - Validar o esquema em `scripts/harness/config.py` com mesclagem exclusivamente aditiva entre `harness/core.toml` e `harness.toml`/`.harness/config.toml`, lançando `ConfigError` em chave desconhecida, tipo inválido ou colisão entre token leve do projeto e token pesado/bloqueado da baseline.
   - Conectar `subagent_routing(event, config_path=None)` em `scripts/harness/guards.py` e `scripts/harness/hook.py`, falhando fechado em qualquer `ConfigError`.

4. **Empacotamento PEP 639, catálogo MCP somente leitura e versão `0.2.0` (`LIC-01`..`LIC-03`, `MCP-01`, `MCP-04`, `D1`, `D2`, `D6`):**
   - Atualizar `src/kuara/_build_backend.py` (`stdlib-only`, determinístico) para emitir `Metadata-Version: 2.4` com `License-Expression: MIT`, `License-File: LICENSE`, `<dist-info>/licenses/LICENSE` no `.whl`/RECORD e `LICENSE` na raiz do `.tar.gz`, acompanhado de metadados MIT em `pyproject.toml` (sem classifier `License :: ...`), `plugin/plugin.json` (`license`, `repository`, `homepage`) e `license: MIT` no frontmatter das `52` `SKILL.md`.
   - Em `harness/mcp-catalog.toml` (sem alterar `scripts/harness/mcp_catalog.py` nem gravar configs MCP do usuário), corrigir `spec-board-mcp` para `kuara` e adicionar o trio read-only com pinagem exata: `dbhub` (`@bytebase/dbhub@2.9.0` via `--config .harness/dbhub.readonly.toml`), `sentry-mcp` (`@sentry/mcp-server@4.9.0` via `--skills=inspect`) e `linear-readonly` (`https://mcp.linear.app/mcp/readonly`), totalizando `14` servidores RO (`13` first-party + `context7`).
   - Sincronizar o bump SemVer `0.1.0 -> 0.2.0` em `scripts/harness/doctor.py`, `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `README.md` e `CHANGELOG.md` (preservando `packages/spec-board-mcp/package.json` em `0.1.0` e a versão histórica `0.1.0` no `ADR-0001`).

5. **Selagem humana da baseline anti-tamper (`harness/baseline.json`):**
   - Concluídas as edições nos arquivos monitorados (`scripts/harness/guards.py`, `scripts/harness/hook.py`, `scripts/harness/cli.py`, `scripts/harness/config.py`, `harness/core.toml` e `scripts/harness/doctor.py`), o mantenedor humano deve revisar o diff e executar `uv run python scripts/harness/check_tamper.py --update`, validando em seguida `check_tamper.py` e `verify.py` com código `0`.

## Consequences

- Fica mais difícil contornar `data_egress`, `dangerous_shell` ou `exfil_url`, sequestrar `STATE_DIR` em `/tmp` multiusuário ou enfraquecer o roteamento de subagentes por configuração de projeto.
- Fica mais simples atualizar listas de modelos permitidos/bloqueados de forma aditiva em `[subagent_routing]` e distribuir pacotes Python `stdlib-only` conformes ao PEP 639 com catálogo MCP somente leitura atualizado.
- Fica proibido: agentes editarem `scripts/harness/cli.py` ou `harness/baseline.json`, remover tokens de bloqueio de `[subagent_routing]` via `harness.toml`, reintroduzir `--readonly` legado no `dbhub@2.9.0` ou publicar embeds remotos com `?`/`#` em arquivos verificados por `exfil_url`.
- `harness/baseline.json` reportará divergência esperada para os arquivos monitorados alterados entre as fatias de implementação até a selagem humana via `check_tamper.py --update`, sem desativação nem afrouxamento do gate `controls`.
