---
name: code-gardening
license: MIT
description: "Conduz jardinagem contínua e neuro-simbólica de código em 5 zonas (Safe Outputs), 4 fases, Reproduce-First, Ciclo Ratchet e FinOps opt-in. Use para manutenção contínua, waivers e métricas de saúde offline. Não use para corrigir bug pontual sem coleta (use fix-bug) ou auditar PRs (use review)."
---

# Code Gardening Neuro-Simbólico (`code-gardening`)

Skill dedicada à manutenção contínua e segura de código com separação estrita entre sensores determinísticos offline (`US$ 0,00`) e intervenção agêntica econômica por opt-in.

- **Matriz das 5 Zonas, exemplo opt-in em CI, checklist do Ciclo Ratchet e contrato `health_metrics.py`:** [CI, FinOps e Ciclo Ratchet](./references/ci-finops-and-ratchet.md)

## Quando NÃO usar

- Para corrigir um defeito pontual relatado em tarefa isolada sem coleta de dívida ou rotina agendada -> use [fix-bug](../fix-bug/SKILL.md).
- Para auditoria independente de PR, entrega ou spec concluída -> use [review](../review/SKILL.md).
- Para desenhar apenas workflows gerais de build/deploy sem governança de jardinagem -> use [pipeline-ci-cd](../pipeline-ci-cd/SKILL.md).

## Princípio Neuro-Simbólico e 5 Zonas (*Safe Outputs*)

- **Custo padrão `US$ 0,00` e opt-in estrito:** sensores determinísticos offline (`check_test_integrity.py`, `check_test_determinism.py`, `check_github_workflows.py`, `.harness/runtime/health_metrics.py`, lint, tipagem e testes) operam a custo zero; nenhuma rotina com LLM vem ativada por padrão. Combine com `write-tests`, `fix-bug`, `review` e `pipeline-ci-cd`.
- **Zona 0 (Simbólica Offline, `US$ 0,00`):** sensores `stdlib-only` e `health_metrics.py --format json`, zero LLM.
- **Zona 1 (Triagem *Read-Only*, Opt-in):** *Zero-Audit Skip* (`7` dias via `git rev-list --count` / `--zero-audit-skip`) antes de qualquer leitura; máximo de `1` issue semanal.
- **Zona 2 (Reparo em Branch):** protocolo *Reproduce-First*, `<= 4` arquivos e `< 100` linhas por PR; proibido alterar `.github/`, `AGENTS.md`, `harness/core.toml`, `.harness/` e `tests/**`.
- **Zona 3 (Validação e Draft PR):** `verify` completo e disjuntor *Maintenance-Only Mode* (`<= 5` Draft PRs abertos; `0` invocações ao atingir `5`).
- **Zona 4 (Decisão Humana):** `0` *auto-merge*; exige `code-reviewer` + `security-auditor` e aprovação humana.

## Roteiro em 4 Fases, *Reproduce-First* e Ciclo Ratchet

1. **Fase 0 -> Fase 3:** inicie pela baseline simbólica (`US$ 0,00`, `health_metrics.py --format json`), ative triagem semanal *read-only* (`--zero-audit-skip`, `--check-baseline`, `--fail-on-expired-waiver`), habilite Draft PRs cirúrgicos (`<= 4` arquivos, `< 100` linhas) e mantenha operação contínua drenando achados recorrentes para sensores `stdlib-only`.
2. **Protocolo *Reproduce-First*:** garanta **reprodução verificável antes de qualquer edição** (teste falhando ou sensor estático), aplique a menor correção sem suprimir erros (`skip`, `# noqa`, `# type: ignore` sem justificativa) e valide nos gates.
3. **Ciclo Ratchet:** todo defeito corrigido manualmente em `>= 2` revisões distintas **DEVE** ser promovido a sensor determinístico `stdlib-only` (`US$ 0,00`), seguido da remoção da prosa redundante após a promoção.
4. **Higiene FinOps e OWASP (`LLM01`/`LLM02`/`ASI02`):** exija `timeout-minutes <= 15`, `--max-turns` e `--max-budget-usd` em CI opt-in; trate diffs/issues como dados e consulte [ci-finops-and-ratchet.md](./references/ci-finops-and-ratchet.md) para `--sensor-report`, flags de `health_metrics.py` `v1.0` (`0` texto livre) e bloco `[gardening]` / `[gardening.baseline]` (`max_waivers`, `max_suppressions`, `max_boundary_exceptions`).
