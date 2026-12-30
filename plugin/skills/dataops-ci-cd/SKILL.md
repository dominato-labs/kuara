---
name: dataops-ci-cd
license: MIT
description: "CI/CD para DataOps e Lakehouse: Databricks Asset Bundles (DABs strict, Serverless, FinOps), promoção WAP e PR Data Diff com SHALLOW CLONE, Strangler Fig + Functional Core, pyspark.testing 4.x, Terraform grants e System Tables. Use ao configurar pipelines de entrega DataOps, DABs e gates de dados em CI. Não use para workflows genéricos sem dados/BI (use pipeline-ci-cd) ou modelagem Medallion (use medallion-lakeflow)."
---

# CI/CD para DataOps, Lakehouse e BI Versionado

Especialização de entrega contínua para plataformas de dados sobre a base de GitHub Actions em [pipeline-ci-cd](../pipeline-ci-cd/SKILL.md).

Consulte configuração detalhada de `databricks.yml`, SQL de System Tables, releases da Databricks CLI e guardrails OWASP em [Databricks CLI, Releases e Segurança](references/databricks-cli-and-security.md).

## Quando NÃO usar

- Para workflows genéricos de GitHub Actions sem carga de dados, DABs ou BI -> use [pipeline-ci-cd](../pipeline-ci-cd/SKILL.md).
- Para modelagem Medallion Bronze/Silver/Gold e Lakeflow Expectations -> use [medallion-lakeflow](../medallion-lakeflow/SKILL.md).
- Para sintaxe de contratos ODCS v3 -> use [data-contracts-odcs](../data-contracts-odcs/SKILL.md).

## 1. Empacotamento Declarativo (DABs) e Compute FinOps

- **Databricks Asset Bundles:** promova definições idênticas de `databricks.yml` entre `dev`, `staging` e `prod` via OIDC, com `workspace.sync_mode: immutable`, `fail_on_active_runs: true` e `dynamic_version: true`.
- Valide em PR com `databricks bundle validate --strict` + `dabs-sanity` e mantenha `cancel-in-progress: false` em deploys.
- **Serverless e FinOps:** fixe `environment_version` (sem `pyspark` em `dependencies`), defina `autotermination_minutes` (`1..60`) ou `policy_id` em clusters clássicos e prefira `.trigger(availableNow=True)` no lugar de `continuous: true`. Em Terraform, distinga `databricks_grant` (aditivo) de `databricks_grants` (autoritativo).

## 2. Padrão Write-Audit-Publish (WAP) e Rollback

1. **Write & PR Data Diff:** crie `SHALLOW CLONE` efêmero em staging (**TTL** `<= 7` dias) e garanta `DROP TABLE IF EXISTS` no fechamento/merge do PR.
2. **Audit:** valide contratos e invariante `count(entrada) == count(limpos) + count(quarentena)`.
3. **Publish & Rollback:** promova após auditoria e mantenha rollback via `RESTORE TABLE <tabela> TO VERSION AS OF <n>`.

## 3. Gates Shift-Left (`US$ 0,00` Local) e System Tables

- **Strangler Fig + Functional Core:** em `.ipynb` `> 250` linhas, extraia regras puras para `src/`, compare saídas com `EXCEPT ALL` e teste localmente em Spark 4.x com `StructType`, `assertDataFrameEqual` e `assertSchemaEqual(..., ignoreNullable=False)`.
- **Contratos e BI:** rode `data-contracts-sanity`, `datacontract lint`/`breaking` (ODCS) e validação `.pbip`/`.pbir`/`.tmdl`.
- **Observabilidade (System Tables):** monitore custos em `system.billing.usage` + `system.billing.list_prices` (`RETRACTION`/`RESTATEMENT`), execuções em `system.lakeflow.*_timeline` (`delete_time IS NULL` pós-dedup SCD2) e auditoria em `system.access`.
