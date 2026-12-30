---
name: pipeline-ci-cd
license: MIT
compatibility: "Requer GitHub Actions, CLI gh opcional e check_github_workflows.py para validação estática."
description: "CI/CD universal e seguro no GitHub Actions com OIDC, Actions em SHA-40, anti-script-injection, Environments e FinOps 2026. Use ao criar ou revisar workflows .github/workflows/ e composite actions. Não use para pipelines exclusivos de DataOps/DABs (use dataops-ci-cd) ou Terraform puro (use terraform-iac)."
---

# CI/CD Universal e Supply Chain Security no GitHub Actions

Padrão agnóstico de stack para pipelines de integração e entrega contínua no GitHub Actions, focado em autenticidade efêmera, menor privilégio, isolamento contra injeção e FinOps 2026. Quando o pipeline promover cargas Lakehouse, PySpark, contratos ODCS ou projetos PBIP/TMDL, combine esta skill com [dataops-ci-cd](../dataops-ci-cd/SKILL.md).

Consulte as referências completas:
- [Workflows Seguros, Hardening e Orquestração](references/workflows-e-seguranca.md) — OIDC, pinning SHA-40, prevenção de script injection, `concurrency`, GitHub Environments, Reusable Workflows, tokens efêmeros via GitHub App e canários zero-tráfego / preview Firebase Hosting.
- [FinOps 2026, Vetores, MCP/CLI e Release Notes](references/finops-2026-and-releases.md) — crédito compartilhado (`$12`/`$18`), `ceil(1 min)`, SKUs (`ubuntu-slim`/`ubuntu-24.04`), topologias `P1`/`P2b`, anti-bypass de path filtering, cache/egress Docker, API `2026-03-10`, orçamento por PR e canais oficiais.

## Quando NÃO usar

- Para pipelines exclusivos de DataOps, Databricks Asset Bundles (DABs) ou Write-Audit-Publish Lakehouse -> use [dataops-ci-cd](../dataops-ci-cd/SKILL.md).
- Para provisionamento Terraform/OpenTofu puro, gestão de tfstate e refatoração de módulos IaC -> use [terraform-iac](../terraform-iac/SKILL.md).
- Para federação OIDC específica entre GitHub Actions, Microsoft Entra ID e Microsoft Fabric -> use [entra-fabric-oidc](../entra-fabric-oidc/SKILL.md).

## Regras Invioláveis de Execução

1. **Identidade e Supply Chain:** use OIDC (`id-token: write` só no job necessário, `permissions: contents: read` no topo), fixe toda `uses:` pelo **SHA-40** completo com comentário de versão, defina `persist-credentials: false` no `actions/checkout` e nunca adivinhe hashes (valide com GitHub MCP ou `gh`).
2. **Prevenção de Script Injection:** proibido interpolar expressões do contexto GitHub diretamente em `run:`; mapeie entradas externas via `env:` e leia entre aspas duplas (`"$VAR"`). Todo job exige `timeout-minutes`.
3. **Orquestração e Ambientes:** `cancel-in-progress: true` em PRs e `false` em deploy (`staging`/`prod`); proteja deploys com *GitHub Environments* e centralize lógica repetida em `workflow_call` / composite actions.
4. **FinOps 2026 e Anti-Bypass:** evite micro-jobs (regra `ceil(1 min)`), use `ubuntu-slim` (`$0,002/min`, `<= 15 min`) para gates leves e `ubuntu-24.04` para builds/Docker (`ubuntu-24.04-arm` proibido para `linux/amd64` Cloud Run); proibido `on.pull_request.paths` em `required_checks` e `push/main` duplicado; force `is_full=true` em bots/lockfiles e aplique política **fail-open** no `git diff` (`fetch-depth: 2`).
5. **Validação:** audite estaticamente com `check_github_workflows.py` (`FINOPS-001`..`FINOPS-010`, `--strict-finops`), revise os 6 vetores operacionais e documente o **Orçamento Estimado por PR** conforme [finops-2026-and-releases.md](references/finops-2026-and-releases.md).
