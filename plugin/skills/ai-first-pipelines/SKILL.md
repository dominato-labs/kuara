---
name: ai-first-pipelines
license: MIT
description: "Arquitetura Agent-Operable e estágios de IA/LLM em lote no Databricks Lakehouse (ai_query, funções nativas, WAP, FinOps, quarentena LGPD e OWASP LLM/ASI). Use ao projetar ou revisar pipelines testáveis por agentes e inferência batch. Não use para modelagem Medallion pura, tuning Spark/Delta, ODCS, schema drift, DABs ou streaming."
---

# Pipelines AI-First (`ai-first-pipelines`)

Diretriz normativa para construir pipelines de dados operáveis por agentes (**Dimensão A**) com estágios de IA/LLM em lote no Databricks Lakehouse (**Dimensão B**), governança FinOps *fail-closed* e segurança OWASP.

- **Dimensão A (Core/Shell + Troféu em 4 camadas):** [Arquitetura Agent-Operable e Troféu de Testes](./references/agent-operable-architecture.md)
- **Dimensão B (`ai_query`, funções nativas e WAP):** [Databricks `ai_query`, Funções Nativas e WAP](./references/databricks-ai-query-and-wap.md)
- **FinOps, Quarentena LGPD, OWASP e `check_ai_query_guard.py`:** [FinOps, Quarentena e Segurança OWASP](./references/finops-quarantine-and-security.md)

## Quando NÃO usar (Fronteiras de Delegação)

Não use esta skill isoladamente quando a demanda pertencer exclusivamente a uma das especialidades abaixo:

| Demanda | Delegar para | Fronteira |
| :--- | :--- | :--- |
| Modelagem Bronze/Silver/Gold, Lakeflow e SCD Tipo 2 | `medallion-lakeflow` | Esta skill cobre arquitetura *Agent-Operable* e estágios LLM. |
| Tuning físico Spark/Delta (shuffle, skew, Liquid Clustering) | `spark-delta-optimization` | Esta skill exige consulta única (sem micro-batching Python). |
| Autoria completa de manifestos ODCS YAML e SLAs | `data-contracts-odcs` | Esta skill exige contratos tipados nas fronteiras do estágio. |
| Governança e evolução de schema drift corporativo | `schema-drift-gatekeeper` | Esta skill valida estritamente o contrato de saída de `ai_query`. |
| Empacotamento DABs (`databricks.yml`), workflows e PBIP | `dataops-ci-cd` | Esta skill define WAP de estágio LLM com quarentena e conservação. |
| Controle de WIP, backpressure e filas de streaming | `etl-queue-wip` | Esta skill cobre inferência batch Lakehouse, não filas contínuas. |

## Regras Nucleares (Dimensão A + Dimensão B + FinOps/OWASP)

1. **Dimensão A — *Agent-Operable*:** isole *Functional Core* puro (`DataFrame`/`StructType`, Pydantic v2, `0` rede, `0` LLM, `0` `spark.table(...)`) da *Imperative Shell*. Proibido `inferSchema=True` e `SELECT *`; siga o Troféu de Testes de Dados em `4` camadas (`ruff`/`pyright`/`check_ai_query_guard.py`, unitários/`property-based` a `US$ 0,00`, contratos `StructType`/Pandera/ODCS, e *data diff* em clone isolado).
2. **Dimensão B — `ai_query` e WAP:** priorize `ai_mask`, `ai_classify`, `ai_extract`, `ai_summarize`, `ai_translate`, `ai_parse_document` e `ai_sentiment`. Em `ai_query`, use argumentos nomeados (`endpoint`, `request`, `returnType`) com `failOnError => false`, `modelParameters` (`DBR >= 15.3`), `responseFormat` (`DBR >= 15.4 LTS`) e desempacote `(response, errorMessage)` — proibido micro-batching Python. Grave `_input_hash`, `_prompt_version`, `_model_id`, `_processed_at` e `_batch_id`, publique via WAP (`RESTORE TABLE ... TO VERSION AS OF`) e audite em `system.billing.usage`.
3. **FinOps (*fail-closed*), Quarentena e OWASP (`LLM01`/`LLM02`/`LLM05`/`LLM10`/`ASI02`):** filtre deltas com `LEFT ANTI JOIN`/`MERGE` (reexecução = `US$ 0,00`), aplique *Pre-Flight Budget Gate* fail-closed (`max_rows_per_run`, `max_batch_budget_usd`), contenha entrada/saída (`max_input_chars`, `max_tokens`, `"strict": true`, `LIMIT`/hash em `dev`, fakes a `US$ 0,00` em CI), garanta conservação (`count(entrada_delta) == count(validos_schema) + count(quarentena_ia)` com ACLs LGPD e circuit breaker canário) e delimite dados não confiáveis.
