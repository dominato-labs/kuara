# Progresso: Onda P2-A — Reorganização dos 16 Packs em 3 Camadas, Desacoplamento MCP-03 e Pinning TOFU MCP-02

- **Feature:** `wave-p2a-packs-3layers-mcp02` em `specs/wave-p2a-packs-3layers-mcp02/`
- **Fase atual:** Implement
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P2-A (`0.4.0 -> 0.5.0`, `ADR-0007`)
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Pesquisa de contratos, `requirements.md` (Gate 1 aprovado), `design.md` (Gate 2 aprovado), `tasks.md` (Gate 3 aprovado), Fatia 1 (`1.1` + `1.2`: `python` PT-BR, `node` multi-lockfile, `web-bff` `bff-security`, `terraform` `*.tofu`, desacoplamento `MCP-03`), Fatia 2 (`2.1` + `2.2`: Camada 1 `ai-agents`, Camada 2 `harness/policies/{research,release}` + `[policies]`, Camada 3 `harness/packs-contrib/{azure-cloud,databricks,bi-pbip}`, `_guards_integrity.py`, `check_changelog.py`, `harness.toml`, `README.md`, `docs/CATALOG.md`), Fatia 3 (`3.1` + `3.2`: `detect_node_package_manager` e heurísticas `PACK-01`..`PACK-16` em `scripts/harness/catalog.py`), Fatia 4 (`4.1` + `4.2`: classificação `remote-https-unpinned`, `compute_tools_list_sha256`, `load_mcp_schemas_lock`, `verify_mcp_schemas` e `--verify-mcp-schemas`/`--mcp-payloads-dir` em `mcp_catalog.py` e `doctor.py`)
- **Em andamento:** Aguardando validação/commit da Fatia 4 pelo coordenador (nota: `check_tamper.py` acusa os módulos modificados em `scripts/harness/` até a fatia humana `6.1`)
- **Bloqueios e anti-loop:** nenhum (`baseline.json` intacto por regra até fatia humana `6.1`)
- **Próximo passo:** Fatia 5 (`5.1` + `5.2`: Documentação, `ADR-0007` e bump `0.4.0 -> 0.5.0`)

## Gates

- [x] Gate 1 (Specify): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 2 (Design): sensor=`pass` (`SPEC VALID` com `## Segurança`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 3 (Tasks): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` completo verde + `git diff --stat` relido + `VEREDITO: PASS` do revisor independente

## Recall (Decisões Recentes)

- 2026-12-30 - Escopo fechado da Onda P2-A: 16 packs em 3 camadas (10 Core Packs, 2 Policies em `[policies.*]` e 3 packs em `packs-contrib`), `MCP-03` e `MCP-02` (`--verify-mcp-schemas` + `remote-https-unpinned`), bump `0.4.0 -> 0.5.0` e `ADR-0007`.
- 2026-12-30 - Todos os arquivos sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json`) permanecerão em fatia humana dedicada `- _Executor: humano_` em `tasks.md`.

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas vivem em `design.md` e `docs/adr/`.
