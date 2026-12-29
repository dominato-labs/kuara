# ADR-0003: Perfis de Contexto, Packs de Domínio, Catálogo MCP e `spec-board-mcp`

- Date: 2026-12-29
- Status: Accepted

## Context

Para escalar o uso de agentes com baixo desperdício de tokens, segurança verificável e cobertura por stack, o Kûara organiza regras, skills, packs, sensores de dados e recomendações MCP em camadas declarativas e verificáveis offline.

## Decision

1. **Engenharia de contexto em 3 camadas e 3 perfis (herda `ADR-0015` e `ADR-0016`):** separa Camada Quente (`AGENTS.md` `<= 200` linhas e regras core), Camada Morna (regras de packs/skills sob demanda) e Camada Fria (`docs/adr/`, `docs/context/`, `specs/`), com roteamento proporcional em 3 Tiers e `16` packs opt-in em `harness/packs/`.
2. **Catálogo MCP declarativo e `spec-board-mcp` (herda `ADR-0062`):**
   - `D1`–`D7`: catálogo `harness/mcp-catalog.toml` curado *First-Party First*, recomendação passiva opt-in (`cli.py init --recommend --json`, sem gravar configs MCP), auditoria passiva offline em `doctor.py` e contrato `spec-state.v1` em `validate_spec.py --json` alimentando `packages/spec-board-mcp/`.
   - Cobertura de controles OWASP: `MCP01`, `MCP02`, `MCP03`, `MCP04`, `MCP09`, `MCP10`, `LLM01`, `LLM02`, `LLM05`, `LLM10`, `ASI02` e `ASI03`.
   - Alterações em sensores ou baseline exigem `check_tamper.py --update` pelo mantenedor humano (`ADR-0001`).
3. **Packs de dados, IA e FinOps (herda `ADR-0068`..`ADR-0074`):** mantém os gates determinísticos `stdlib-only` incluindo `dabs-sanity` (`harness/packs/databricks/scripts/check_dabs_sanity.py`) com verificações de FinOps e segurança, `data-contracts-sanity`, `contract-hashes`, `pbip-sanity`, `terraform-sanity`, `check_ai_query_guard.py`, `health_metrics.py` e governança alinhada a `ADR-0014` (`ADR-0001`).

## Consequences

- Toda a documentação de catálogo (`docs/CATALOG.md`), segurança (`docs/llm-threat-model.md`) e testes de conformidade de MCP e packs ficam ancorados em ADRs fundacionais ativos, sem depender de arquivos removidos na extração.
