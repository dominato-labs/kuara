---
name: spark-delta-optimization
license: MIT
description: "Otimização prática de PySpark e Delta Lake: Spark UI, AQE, Liquid Clustering (CLUSTER BY), Deletion Vectors, UniForm, CDF, Spark 4.x/DBR 17.3+ (ANSI e pyspark.testing), SHALLOW CLONE, LGPD e Functional Core. Use ao diagnosticar gargalos Spark ou definir layout físico Delta. Não use para modelagem Medallion (use medallion-lakeflow), estágios LLM (use ai-first-pipelines) ou CI/CD (use dataops-ci-cd)."
---

# Otimização de PySpark e Delta Lake

Diretrizes práticas para diagnosticar e corrigir gargalos de custo, memória e latência em jobs PySpark e tabelas Delta Lake antes de escalar cluster ou memória de driver.

- **Protocolo Delta (UniForm, CDF), detalhes Spark 4.x/DBR 17.3+, LGPD, docs oficiais e OWASP:** [Protocolo Delta, UniForm, CDF e Release Notes](references/delta-protocol-and-releases.md)

## Quando NÃO usar

- Para modelagem em camadas Bronze/Silver/Gold, Lakeflow Declarative Pipelines ou SCD Tipo 2 -> use [medallion-lakeflow](../medallion-lakeflow/SKILL.md).
- Para estágios de inferência LLM em lote (`ai_query`) e pipelines operáveis por agentes -> use [ai-first-pipelines](../ai-first-pipelines/SKILL.md).
- Para empacotamento DABs, pipelines CI/CD ou contratos ODCS -> use [dataops-ci-cd](../dataops-ci-cd/SKILL.md) ou [data-contracts-odcs](../data-contracts-odcs/SKILL.md).

## Diagnóstico, Vetorização e Spark 4.x (`DBR 17.3+`)

1. **Diagnóstico primeiro:** localize *skew*, *spill* (`Memory`/`Disk`), *small files* e *shuffle* no **Spark UI / Query Profile** e confira *predicate pushdown* com `df.explain("formatted")`.
2. **Memória do driver e UDFs:** proibido `.toPandas()` e `.collect()` sem `.limit(N)` explícito. Substitua `@udf`/`udf()` linha-a-linha por funções nativas `pyspark.sql.functions`, SQL ou `@pandas_udf` (**Apache Arrow**). Evite `.cache()`/`.persist()` manuais onde houver Photon e Disk Cache (use `.unpersist()` se iterativo).
3. **ANSI e Functional Core (`US$ 0,00`):** no Spark 4.x / **DBR 17.3+**, `spark.sql.ansi.enabled = true` é padrão (use `try_cast` só quando intencional). Teste transformações puras em memória com `pyspark.testing` (`assertDataFrameEqual`, `assertSchemaEqual`, `ignoreNullable=False`, `includeDiffRows=True`).

## Layout Físico Delta, Retenção e Checklist

- **Layout e shuffle:** use **Liquid Clustering** (`CLUSTER BY`) + `OPTIMIZE` em tabelas novas (no lugar de `PARTITIONED BY` rígido/`ZORDER`), mantenha **Deletion Vectors**, **AQE** (`spark.sql.adaptive.enabled = true`), *salting* controlado para *skew*, **Delta UniForm** e **Change Data Feed (CDF)** com escritas idempotentes (`MERGE INTO` / `replaceWhere`).
- **Armadilhas, retenção e LGPD:** nunca combine `replaceWhere` com `partitionOverwriteMode = dynamic`; troque `NOT IN (SELECT ...)` por `NOT EXISTS`; alinhe `delta.logRetentionDuration` e `delta.deletedFileRetentionDuration` para `RESTORE TABLE`; atenção a `SHALLOW CLONE` + `VACUUM` fora do UC e `DROP FEATURE 'columnMapping'` (`DBR 15.4 LTS+`). Em exclusão LGPD com DVs, execute `DELETE` -> `REORG TABLE ... APPLY (PURGE)` -> retenção -> `VACUUM` e evite **AES-GCM** linha-a-linha em Parquet (prefira Identity Vault ou HMAC).

### Checklist Rápido
- [ ] Zero `.toPandas()`/`.collect()` sem `.limit(N)` e zero `@udf` simples.
- [ ] Filtros antes de `join`/`groupBy`, sem `NOT IN (SELECT ...)` nem `replaceWhere` + `partitionOverwriteMode = dynamic`.
- [ ] Functional Core testado com `pyspark.testing` (`ignoreNullable=False`) compatível com ANSI.
- [ ] `Liquid Clustering` + Deletion Vectors + retenção alinhada antes de `VACUUM`.
