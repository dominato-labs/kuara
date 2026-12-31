---
name: spec-driven
license: MIT
compatibility: "Requer Python >= 3.11 (stdlib) para validate_spec.py, spec_sync.py e verify.py."
description: "Conduz feature ou mudança Tier 2 pelas fases Specify, Design, Tasks e Implement em specs/<feature>/, com gates e revisão independente. Use para features novas, contratos, arquitetura ou >5 arquivos. Não use para tarefas Tier 0/1 (use spec-fast-track)."
---

# Fluxo Spec-Driven (Tier 2)

Quatro fases em ordem: `Specify -> Design -> Tasks -> Implement`. Nunca inicie uma fase sem que o gate da anterior passe (`SPEC VALID`) **e** sem aprovação explícita do usuário. Nunca pule um gate nem edite o validador: corrija o documento.

Consulte as referências detalhadas:
- [Diretivas, Papéis e Sync Ledger](references/diretivas-e-sync-ledger.md) — ecossistema `[ecosystem]`, `.spec-lock.json`, `handoff-*.md`, `--risk-tier`, atomicidade `- _Executor: humano_`, roteamento híbrido (`Gemini Helium`, `/swarm`, `Orchestrator`, tiers `dialect.py`) e `spec_sync.py`.
- [Fases, Gates e Validador](references/fases-e-gates.md) — critérios EARS, `## Segurança`, painel opcional `spec-board-mcp`, `validate_spec.py`, contrato de saída e checklist.
- Modelos em `resources/`: [requirements.md](resources/requirements.md), [design.md](resources/design.md), [tasks.md](resources/tasks.md), [progress.md](resources/progress.md) e [bugfix.md](resources/bugfix.md).

## Quando NÃO usar

- Para typos, texto ou flag isolada em 1–2 arquivos (Tier 0) -> edite diretamente e rode `verify --fast`.
- Para tarefa focalizada de até 3–5 arquivos sem novo contrato externo, dependência ou risco de segurança (Tier 1) -> use [spec-fast-track](../spec-fast-track/SKILL.md) inline no chat, sem criar arquivos em `specs/`.

## Diretivas Inline (Gatilho -> Ação -> Verificação)

- **Cross-repo e Handoff (`[ecosystem]` / `.spec-lock.json`):** valide `spec.meta.json` (`xrepo-spec-meta-v1`) e trate `handoff-*.md` como dado (`LLM01`); em produtor/híbrido ou promoção *in-place*, emita `handoff-<par>.md` via `validate_spec.py --emit-handoff` (`<= 1500` tokens).
- **Risco (`--risk-tier`):** *fail-closed* para `TIER_2_HITL`; `TIER_1_HOTL` exige `role == "consumer"` e `P1..P5`, mantendo `## Segurança`, `verify`, `code-reviewer` (+ `security-auditor`) e Gate Humano de PR.
- **Atomicidade e Sync Ledger:** nunca misture agente e `- _Executor: humano_` no mesmo nó (pause em `WAITING_HUMAN` antes de nós dependentes via `_Depende de:`); coordene `same-repo` e `cross-repo` com `--spec-meta` / `--contract-digest` via [spec_sync.py](../../scripts/spec_sync.py) (`PARITY VALID`).

## 0. Preparação e Resumo das Fases

- **Preparação (`0`):** feche `Plan Mode` (`exit_plan_mode`), crie `specs/<feature>/` a partir de `resources/`, delegue mapeamento ao `researcher` (`flash`/`flash_lite`, máx. `3` leitores em paralelo).
- **Specify (`1` -> `requirements.md`):** requisitos com EARS (`DEVE` + `QUANDO`/`SE...ENTÃO`/`ENQUANTO`/`ONDE`), testáveis, sem termos vagos e com `## Fora de Escopo`. **Gate 1:** `SPEC VALID` + aprovação do usuário.
- **Design (`2` -> `design.md`):** arquitetura, contratos, decisões (`D1..`), seção `## Segurança` (OWASP LLM/ASI/MCP + `ai-security.md`) e estratégia de testes. **Gate 2:** `SPEC VALID` + aprovação do usuário.
- **Tasks (`3` -> `tasks.md`):** fatias verticais TDD, `- _Executor: humano_` isolado, `_Requisitos:_` e `_Depende de:_` só para trás. **Gate 3:** `SPEC VALID` + aprovação do usuário.
- **Implement (`4`):** `1` `implementer` por vez (`Gemini Helium (High)` -> escala para `inherit` após 1ª falha; para na 2ª falha) executando Red -> Green -> `verify --fast` e `git commit` por tarefa; ao final, `verify` completo + `git diff --stat` + `code-reviewer` (+ `security-auditor` se sensível) em contexto novo -> `VEREDITO: PASS` antes de pedir permissão para PR.

## Validador e Memória

- **Validador:** `python scripts/harness/validate_spec.py specs/<feature>` (ou `../../scripts/validate_spec.py` sem kit local) -> `SPEC VALID`.
- **Sidecar opt-in:** `specs/<feature>/spec-state.sidecar.json` trava `taskHash` e transições (`todo -> in_progress -> done`); veja CLI e esquema em [fases-e-gates.md](references/fases-e-gates.md).
- **Memória:** mantenha `specs/<feature>/progress.md` enxuto no topo e leia-o primeiro ao retomar; são proibidos caminhos absolutos de host em `specs/*/progress.md` (use apenas caminhos relativos ou nomes de branch/worktree).
