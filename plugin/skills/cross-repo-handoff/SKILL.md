---
name: cross-repo-handoff
license: MIT
compatibility: "Requer Python >= 3.11 (stdlib) para validate_spec.py e spec_sync.py."
description: "Protocolo agêntico multi-repositório sem Context Rot: mapa frio docs/context/ecosystem-contracts.md (<= 1024 tokens), Handoff Brief (<= 1500 tokens), ordem Producer-First e 1 sessão por repo. Use em mudanças cross-repo. Não use para specs em repositório único (use spec-driven)."
---

# Cross-Repo Handoff e Orçamento de Contexto Multi-Repo

Use esta skill ao coordenar mudanças de contrato entre repositórios independentes sem degradar o *Prefix Caching* nem inflar a janela de contexto.

Consulte a referência completa:
- [Protocolo, Selagem e Sync Ledger](references/protocolo-e-contrato-handoff.md) — topologia `[ecosystem]` (Federado e Híbrido `control_repo`), classes taxonômicas (`api_data`, `bidirectional`, `semantic_state`, `fanout_1_to_n`), Selagem em Dois Tempos (`jcs-sha256-v1`), sequenciamento *Producer-First* e todos os comandos de `spec_sync.py`.

## Quando NÃO usar

- Para features, refatorações ou ondas dentro de um único repositório sem impacto em pares -> use [spec-driven](../spec-driven/SKILL.md) (ou `spec-fast-track` em Tier 1).
- Para auditar portfólio multi-repositório antes de decidir escopo e prioridades -> use [ecosystem-audit-triage](../ecosystem-audit-triage/SKILL.md).
- Para executar entrega em lotes Code/IaC pós-triagem aprovada -> use [ecosystem-delivery-orchestrator](../ecosystem-delivery-orchestrator/SKILL.md).

## Resumo do Protocolo

1. **Orçamento de Contexto:** mantenha apenas 1 ponteiro em `AGENTS.md` para `docs/context/ecosystem-contracts.md` (`<= 1024` tokens, gerado com `validate_spec.py --render-ecosystem-index --write`) e classifique a spec em `specs/<feature>/spec.meta.json` (`xrepo-spec-meta-v1`).
2. **Selagem em Dois Tempos e Handoff Brief (`<= 1500` tokens):**
   - *Tempo 1 (Pré-review):* emita `handoff-<par>.md` via `validate_spec.py --emit-handoff` com digest `jcs-sha256-v1:<64-hex>`, delta estrutural e critérios EARS; proibido código interno, caminhos absolutos, segredos ou marcação EchoLeak.
   - *Tempo 2 (Pós-merge):* sele `.spec-lock.json` via `validate_spec.py --seal-lock --anchor-ref <sha40-ou-tag>` (rejeita âncoras mutáveis).
3. **Producer-First (3 Ondas) + `1` sessão por repositório:** `Expand` (produtor + `.sha256`) -> `Adopt` (consumidor via Handoff Brief) -> `Contract` (major v2).
4. **Sync Ledger (`spec_sync.py`):** use [spec_sync.py](../../scripts/spec_sync.py) (`init`, `update`, `dispatch`, `watch` compatível com `fullyIdle: false`, `parity` recalcando `.sha256` em LF -> `PARITY VALID`, `pr-links` / `record-pr` com `pr_confirmation` / `cross_ref_pending` / `--cross-ref-synced`, e `resume-hint`).
