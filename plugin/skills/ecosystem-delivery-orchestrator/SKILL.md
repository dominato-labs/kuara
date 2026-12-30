---
name: ecosystem-delivery-orchestrator
license: MIT
compatibility: "Requer Git (worktrees), Python >= 3.11 (ecosystem_ops.py, spec_sync.py) e CLI gh opcional (--gh-user)."
description: "Orquestrador de entrega multi-repositório em Lote 1 (code) e Lote 2 (iac): gera plano topológico via ecosystem_ops.py batch-plan, serializa hotspots (single-writer), limita a 1 executor por repositório e exige revisão independente e Gate Humano 2. Use após triagem aprovada no Gate Humano 1. Não use para triagem inicial ou entregas em repositório único."
---

# Orquestração de Entrega Multi-Repositório (`ecosystem-delivery-orchestrator`)

Coordena a entrega de mudanças aprovadas entre múltiplos repositórios em lotes determinísticos (`code` e `iac`), compondo as skills do harness sem duplicar regras internas.

- **Despacho, Modo A/B e paralelismo multi-provedor (`--agent antigravity|claude|all|auto`):** [Orquestração por Plataforma](references/platform-orchestration.md)
- **Rollout topológico, Terraform Plan/Apply, travas e limpeza:** [Segurança de Rollout e Cloud](references/rollout-and-cloud-safety.md)

## Quando NÃO usar

- Para auditar e gerar o manifesto inicial `audit-candidates.json` antes do Gate Humano 1 -> use [ecosystem-audit-triage](../ecosystem-audit-triage/SKILL.md).
- Para feature ou correção isolada em um único repositório -> use [spec-driven](../spec-driven/SKILL.md), [spec-fast-track](../spec-fast-track/SKILL.md) ou [fix-bug](../fix-bug/SKILL.md).

## 1. Pré-Condição e Plano Determinístico (`batch-plan`)

1. **Confirmar Gate Humano 1:** exija `audit-candidates.json` (`schema_version = "1.0"`) com `ID`s aprovados; sem manifesto aprovado, execute primeiro [ecosystem-audit-triage](../ecosystem-audit-triage/SKILL.md).
2. **Gerar plano topológico:**
   ```bash
   python ../../scripts/ecosystem_ops.py batch-plan --manifest <caminho-audit-candidates.json> --worktree-parent .. --json
   ```
3. **Invariantes:**
   - **Separação de lotes:** **Lote 1 (`code`)** precede **Lote 2 (`iac`)**.
   - **Serialização de *hotspots* (*single-writer*):** arquivos listados em `hotspots[]` executam estritamente em série (`code` antes de `iac`).
   - **1 executor por repositório:** `max_executors_per_repo = 1`, sempre em worktree dedicada (`../wt-<repo-slug>-<batch-slug>-code` ou `-iac`), respeitando `cross_repo_deps`.

## 2. Composição de Skills

Delegue cada etapa à respectiva skill do harness (sem duplicar regras):

- Triagem inicial: [ecosystem-audit-triage](../ecosystem-audit-triage/SKILL.md)
- Branches, worktrees e closeout PR: [git-worktree-flow](../git-worktree-flow/SKILL.md)
- Bugs e testes: [fix-bug](../fix-bug/SKILL.md) e [write-tests](../write-tests/SKILL.md)
- Contratos cross-repo: [cross-repo-handoff](../cross-repo-handoff/SKILL.md)
- Auditoria independente: [review](../review/SKILL.md)
- Infraestrutura Lote 2 (`iac`): [terraform-iac](../terraform-iac/SKILL.md)
- Release e vídeo pós-merge (opcionais): [changelog-patch-notes](../changelog-patch-notes/SKILL.md) e [product-video-tutorial](../product-video-tutorial/SKILL.md)

## 3. Fluxo de Execução, Gate Humano 2 e Limpeza

1. **Lote 1 (`code`):** execute `1` executor por repo seguindo [platform-orchestration.md](references/platform-orchestration.md) (Modo A ou Modo B) com `verify.py` verde.
2. **Revisão independente:** acione `code-reviewer` e `security-auditor` (quando aplicável) em contexto novo até `VEREDITO: PASS`.
3. **Lote 2 (`iac`):** execute `plan` somente leitura conforme [rollout-and-cloud-safety.md](references/rollout-and-cloud-safety.md), bloqueando `apply`.
4. **Gate Humano 2 (`OWASP ASI02 / ASI03`):** obtenha autorização explícita antes de abrir PR, fazer merge, rodar `terraform apply` ou mutar recursos em nuvem.
5. **Limpeza pós-merge (`cleanup-worktrees`):** simule sempre com `--dry-run` padrão antes de aplicar `--apply` (`git worktree remove` e `git branch -d`, nunca `-D`):
   ```bash
   python ../../scripts/ecosystem_ops.py cleanup-worktrees --repo <dir-repo> --paths <wt1,wt2> --json
   python ../../scripts/ecosystem_ops.py cleanup-worktrees --repo <dir-repo> --paths <wt1,wt2> --delete-branches --apply --json
   ```
