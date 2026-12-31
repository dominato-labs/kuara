# Tarefas: Governança MCP Aditiva para a Especificação `2026-07-28` (`mcp-2026-07`)

## Plano de Implementação

- [x] 1. Atualizar `plugin/rules/ai-security.md` e `plugin/skills/mcp-governance/` (aditivo `2025-11-25` + `2026-07-28`) com testes em `tests/harness/test_rule_content.py`
  - _Requisitos: 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 4.1_
  - Escrever primeiro os testes em `tests/harness/test_rule_content.py` exigindo os termos `2026-07-28` (`server/discover`, `SEP-991`, `CIMD`, `SEP-2322`, `input_required`) e preservando `100%` dos termos `2025-11-25` (`2025-11-25`, `SEP-1036`, `elicitation/create`, `-32042`, `tools/list`) em `plugin/rules/ai-security.md` e `plugin/skills/mcp-governance/`, além do teto `<= 5.000` B LF de `SKILL.md` e `0` `.py`.
  - Atualizar `plugin/rules/ai-security.md` (cirurgicamente na seção `MCP03 / MCP09 / MCP10`), `plugin/skills/mcp-governance/SKILL.md` (`<= 5.000` B LF) e `plugin/skills/mcp-governance/references/controles-e-auditoria.md`.
  - Verificação: `uv run pytest tests/harness/test_rule_content.py -q && uv run python scripts/harness/verify.py --fast` retorna `0` (`ALL GATES PASSED`).

- [x] 2. Registrar ADR `docs/adr/0014-mcp-2026-07-additive-governance.md`
  - _Requisitos: 3.4_
  - _Depende de: 1_
  - Documentar a absorção aditiva da revisão MCP `2026-07-28` preservando `2025-11-25`, a extensão offline de `scripts/harness/mcp_catalog.py` e a exigência de selagem humana de `harness/baseline.json` (`check_tamper.py --update`).
  - Verificação: `uv run python scripts/harness/verify.py --fast` retorna `0` (`ALL GATES PASSED`).

- [x] 3. Estender `scripts/harness/mcp_catalog.py` (offline, `stdlib-only`) e cobrir com testes determinísticos em `tests/harness/test_mcp_catalog.py`
  - _Requisitos: 3.1, 3.2, 3.3, 4.2_
  - _Depende de: 2_
  - Escrever primeiro os testes determinísticos offline (`tmp_path`, sem rede, sem relógio real, sem `sleep`, sem `skip`) em `tests/harness/test_mcp_catalog.py` cobrindo: retrocompatibilidade de `harness/mcp-catalog.toml` (`2025-03-26`) e configs `2025-11-25`; campos opcionais `2026-07-28` no catálogo; `_is_valid_cimd_url` (HTTPS, path não vazio, sem dot-path/fragment/userinfo, bloqueio anti-SSRF); rejeição de DCR não autorizado sem falso positivo para `pre-registered`; MRTR `mrtr_max_rounds` (`1..10`, rejeitando `bool`) e `require_explicit_consent`; `audit_mcp_metadata` escaneando `server/discover` `instructions` via `check_untrusted` e `require_tofu_pin=True`; e zero mutação em disco.
  - Implementar os campos opcionais e helpers em `scripts/harness/mcp_catalog.py` sem editar `harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` nem `.agents/hooks.json`.
  - Verificação: `uv run pytest tests/harness/test_mcp_catalog.py -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run python scripts/harness/check_secrets.py && uv run python scripts/harness/check_untrusted.py && uv run python scripts/harness/check_code_risks.py && uv run python scripts/harness/check_structure.py && uv run python harness/packs/github/scripts/check_oss_hygiene.py` retorna `0`.

- [x] 4. Selar `harness/baseline.json` após revisão humana da alteração em `scripts/harness/mcp_catalog.py`
  - _Executor: humano_
  - _Requisitos: 3.4, 4.3_
  - _Depende de: 3_
  - Executar `uv run python scripts/harness/check_tamper.py --update` na worktree `wt-mcp-2026-07`, revisar o diff de `harness/baseline.json` (apenas o digest de `scripts/harness/mcp_catalog.py`) e confirmar `uv run python scripts/harness/verify.py --fast` com `ALL GATES PASSED`.
