# Progresso: Governança MCP Aditiva `2026-07-28` (`mcp-2026-07`)

## Estado Atual

- **Feature:** `mcp-2026-07` (issue `dominato-labs/kuara#32`)
- **Branch / Worktree:** `feat/mcp-2026-07` (`wt-mcp-2026-07`)
- **Fase atual:** Fase 4 (`Implement`) — Tarefas 1, 2 e 3 concluídas; aguardando nó humano da Tarefa 4 (`WAITING_HUMAN`: selagem de `harness/baseline.json` via `check_tamper.py --update`) e liberação da fila de PRs (`#23`)
- **Próximo passo:** revisões independentes (`code-reviewer` + `security-auditor`), `git push -u origin feat/mcp-2026-07` e aguardar selagem humana + merge da `#23` para bump/changelog/catálogo e abertura de PR

## Decisões e Gates

- **Validação normativa (`2026-12-31`):** confirmados na especificação oficial `modelcontextprotocol.io` (`2026-07-28`) os nomes exatos: `server/discover` (SEP-2575), CIMD (SEP-991, `client_id` URL `https://`, `client_id_metadata_document_supported: true`, DCR RFC 7591 depreciado) e MRTR (SEP-2322, `InputRequiredResult`, `resultType: "input_required"`, `inputRequests`, `requestState`, `inputResponses`).
- **Proteção anti-tamper:** `scripts/harness/mcp_catalog.py` é monitorado por `harness/baseline.json`; a alteração será documentada em `docs/adr/0014-mcp-2026-07-additive-governance.md` e a selagem (`check_tamper.py --update`) ficará isolada em nó `- _Executor: humano_`.
- **Fila `critical_paths`:** bump de versão, `CHANGELOG.md`, catálogo público e abertura de PR adiados até a liberação pós-merge da issue `#23`.

## Bloqueios

- Nenhum no momento.
