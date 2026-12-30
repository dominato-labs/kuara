# Progresso: Onda P2-B — Padrão "Prefer Binary, Fallback `stdlib`" (v0.6.0)

- **Feature:** `wave-p2b-prefer-binary-fallback` em `specs/wave-p2b-prefer-binary-fallback/`
- **Fase atual:** Implement
- **Última atualização:** 2026-12-30

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P2-B (`0.5.0 -> 0.6.0`, `ADR-0008`)
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Mapeamento de contratos; `requirements.md` (Gate 1 aprovado); `design.md` (Gate 2 aprovado); `tasks.md` (Gate 3 aprovado); Tarefa `1.1` (`TOOL-01` `github`: `zizmor`/`actionlint` opcionais + fallback `stdlib-only` em `check_github_workflows.py`); Tarefa `1.2` (`TOOL-02` `secrets`: `gitleaks`/`trufflehog` offline + pós-filtragem `[secrets]` + `--no-external-tools` em `scripts/harness/check_secrets.py`); Tarefa `2.1` (`TOOL-03` `python`: `run_typecheck.py` `ty -> basedpyright -> pyright` e `osv-scanner` preferencial com waivers em `audit_deps.py`); Tarefa `2.2` (`TOOL-04` `node`: hardening `package.json`, `resolve_node_binary` anti-symlink, `biome`/`oxlint` em `node-lint` e `node-dead-code` com `knip`); Tarefa `3.1` (`TOOL-05` `web-ui`: gate híbrido `web-ui-sanity` em `harness/packs/web-ui/scripts/check_web_ui.py` com `biome`/`stylelint`/`playwright`+`@axe-core/playwright` anti-symlink e fallback `stdlib-only` CSS/DTCG/a11y); Tarefa `3.2` (`TOOL-06` `terraform`: suporte a `*.tf`/`*.tofu`, `requires_glob = "**/*.tf, **/*.tofu"` e `tflint`/`trivy config` opcionais com fallback `TF001..TF004` em `harness/packs/terraform/scripts/check_terraform_sanity.py`); Tarefa `4.1` (`TOOL-07` `api-contracts`: gate `openapi-lint` em `harness/packs/api-contracts/scripts/check_openapi_contracts.py` com `vacuum`/`oasdiff breaking` + fallback `stdlib-only` preservando `check_contract_hashes.py`); Tarefa `4.2` (`TOOL-08` `bi-pbip`: gate complementar `pbip-bpa` em `harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py` com `TabularEditor3`/`TabularEditor` `-TMDL -A` e `SKIP` limpo em CI Linux zero-.NET preservando `check_pbip_sanity.py`); Tarefa `4.3` (`TOOL-09` `ai-agents`: gate `ai-agents-sanity` em `harness/packs/ai-agents/scripts/check_ai_agents.py` com `promptfoo` anti-symlink + fallback estático `stdlib-only` preservando `check_ai_query_guard.py`)
- **Em andamento:** Aguardando `5.1` (contrato transversal `test_binary_tools_contract.py`)
- **Bloqueios e anti-loop:** nenhum (`controls` / `check_tamper` aguardam selagem humana da baseline na tarefa `6.1` por alteração prévia de `scripts/harness/check_secrets.py` na tarefa `1.2`)
- **Próximo passo:** Executar Tarefa `5.1` (suíte transversal `tests/harness/test_binary_tools_contract.py` validando `TOOL-01..09` e invariantes do harness)

## Gates

- [x] Gate 1 (Specify): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 2 (Design): sensor=`pass` (`SPEC VALID` com `## Segurança`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [x] Gate 3 (Tasks): sensor=`pass` (`SPEC VALID`) | human=`approved` (2026-12-30, sessão coordenadora `72129a32-89e8-46d2-9bdb-2104c5edeb3d`)
- [ ] Gate 4 (Implement): sensor=`pending` | human=`pending` — `verify` completo verde + `git diff --stat` relido + `VEREDITO: PASS` do revisor independente

## Recall (Decisões Recentes)

- 2026-12-30 - Escopo fechado da Onda P2-B: padrão *Prefer Binary, Fallback `stdlib`* nos 9 domínios (`TOOL-01..09`), bump `0.5.0 -> 0.6.0` e `ADR-0008`, mantendo `stdlib-only`, 52 skills PT-BR, 3 camadas de packs/policies, 10 guardas e 4 hooks.
- 2026-12-30 - Controles sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json`) terão `0` linhas editadas por agentes e ficarão agrupados em fatia humana `- _Executor: humano_` em `tasks.md`.

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas vivem em `design.md` e `docs/adr/`.
