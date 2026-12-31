# Referência: Blueprint Estrutural da Fase 2A/2B (`N0..N8`)

Detalhamento técnico da evolução estrutural da skill `code-gardening` em Python `>= 3.11` (`stdlib-only`, `US$ 0,00` nos nós `N0..N6`), complementar a [ci-finops-and-ratchet.md](./ci-finops-and-ratchet.md).

## 1. Blueprint `N0..N8` por Zona de Confiança

Os scripts do motor estrutural vivem em `harness/packs/python/scripts/` e separam estritamente coleta simbólica offline, planejamento determinístico, prova de equivalência, auditoria independente e decisão humana.

| Nó | Zona | Componente | Responsabilidade Principal | Saída / Códigos |
| :--- | :--- | :--- | :--- | :--- |
| **N0** | Zona 0 | `gardening_entropy.py` | Coleta AST/Git offline: CoCo com penalidade de *closures*/*factories*, *Bumpy Roads*, grafo duplo `G_top`/`G_full`, SCCs de Tarjan, Instabilidade de Martin (`I = Ce / (Ca + Ce)`), `SM_MASKED_SCC_EDGE`, clones AST Type-2 (`>= 25` nós), escapes de tipagem (`Any`, `cast`, `# type: ignore`, `# type-escape:`) e `hotspot_score = entropia * churn_180d` (fallback offline sem `.git`). | `entropy_report` JSON `v2.0` (`0` ok, `2` input inválido) |
| **N1** | Zona 1 | `gardening_planner.py` | DAG Mikado em `.gardening/debt_ledger.json`, radar anti-conflito (`cooling_off_hours`, `14` dias de branches/PRs ativos, mutex `1` PR/pacote, disjuntor `< 5` Draft PRs), *AST Mock-Target Scanner* em `tests/**`, veto `symtable` (`nonlocal`/estado mutável), corte ótimo de SCC e recusa `BLOCKED_CROSS_REPO`. | `SurgicalTaskContract` JSON `v1.0` (`0` ok/sem alvo, `2` input inválido) |
| **N2** | Zona 2 | `gardening_equivalence.py baseline` | Grava manifesto SHA-256 de testes/configs e `frozen_paths`, mede cobertura `>= 85%` do bloco-alvo (`--coverage-backend auto\|monitoring\|trace`: `sys.monitoring` em `3.12+`, `sys.settrace` em `3.11`, sem `pytest-cov`) e captura snapshots OpenAPI/AST/runtime. | `baseline` JSON `v1.0` (`0` ok, `1` cobertura `< 85%`, `2` inválido) |
| **N3** | Zona 2 | Execução Cirúrgica | Aplica exatamente um movimento aprovado no contrato (`M1_EXTRACT_CLOSURE_ROUTER`, `M2_BREAK_CYCLE_DIP` ou `M4_CONSOLIDATE_CLONES`) respeitando fatias de linha e âncoras imutáveis. | Diff local na branch isolada |
| **N4** | Zona 2 | `gardening_equivalence.py check-budget` | Revalida manifestos SHA-256 antes do diff e calcula o Orçamento Dual combinando `git diff --color-moved=blocks --color-moved-ws=allow-indentation-change` com prova AST normalizada. | `0` aprovado, `1` orçamento excedido, `10`/`11` aborto imediato |
| **N5** | Zona 2 | Self-Heal Controlado | Acionado **somente** em exit `1` (`allow_self_heal: true`), máximo `2` tentativas. Após `2` falhas aplica *Regressão = Novo Nó + Reversão Total* e marca o nó `QUARANTINED` no ledger. | Retry limitado ou reversão total |
| **N6** | Zona 2 | `gardening_equivalence.py verify` | Revalida manifestos SHA-256 (`10`/`11`), diff OpenAPI/JSON Schema canônico (`11`), paridade AST pública (`11`), snapshot de runtime opt-in (`routes`, `exception_handlers`, `__pydantic_complete__`) e queda monotônica estrita (`metric_after < metric_before`). | `0` equivalência provada, `1` regressão, `10`/`11` aborto imediato |
| **N7** | Zona 3 | `code-reviewer` + `security-auditor` | Auditoria independente em contexto separado aplicando os `7` critérios binários céticos abaixo. | `VEREDITO: PASS` ou `FAIL` |
| **N8** | Zona 4 | Draft PR e Decisão Humana | Publicação de Draft PR auditável com revisão humana obrigatória e `0` *auto-merge*. | Merge manual ou descarte |

### Códigos de Saída Dedicados (Curto-Circuito sem `N5`)

| Código | Constante | Condição | `allow_self_heal` | Ação Obrigatória |
| :--- | :--- | :--- | :--- | :--- |
| `0` | `EXIT_OK` | Nó concluído com sucesso (ou `N1` sem alvo elegível / `BLOCKED_CROSS_REPO`). | n/a | Avança ao próximo nó ou encerra limpo. |
| `1` | `EXIT_CHECK_FAILED` | Cobertura `< 85%` (`N2`), violação do Orçamento Dual (`N4`), regressão funcional/runtime ou métrica não-monotônica (`N6`). | `true` | Permite `N5` (máx. `2` tentativas). |
| `2` | `EXIT_INVALID_INPUT` | Esquema inválido, Unicode `Cc`/`Cf`, caminho fora da raiz, JSON duplicado, `--base-ref` iniciado por `-` ou relatório `> 1_048_576` bytes. | `false` | Interrompe imediatamente (*fail-closed*). |
| `10` | `EXIT_TEST_TAMPERING` | Divergência `>= 1` byte, adição ou remoção em `tests/**`, `pyproject.toml`, `ruff.toml`, `pyrightconfig.json` ou `tsconfig*.json`. | `false` | Aborto imediato sem `N5` e reversão total. |
| `11` | `EXIT_CONTRACT_DRIFT` | Divergência `>= 1` byte em `frozen_paths`, drift OpenAPI/JSON Schema canônico ou quebra de superfície pública Python (`__all__`/assinaturas). | `false` | Aborto imediato sem `N5`, reversão total e registro `BLOCKED_CROSS_REPO`. |

## 2. Fórmulas e Limites do Orçamento Dual (`N4`)

O Orçamento Dual impede que reescritas amplas ou semânticas se disfarcem de simples movimentação de código:

- **Definição das métricas:**
  - `L_move`: linhas marcadas como movidas por `git diff --color-moved=blocks --color-moved-ws=allow-indentation-change` **e** confirmadas por hash AST normalizado (apenas realocação ou mudança de indentação).
  - `L_churn`: linhas efetivamente inseridas, removidas ou alteradas semanticamente fora da prova AST de equivalência.
  - `L_eff = L_churn + 0.10 * L_move`: esforço efetivo ponderado do diff.
- **Limites obrigatórios (todos simultâneos):**
  - `L_move <= 350`
  - `L_churn <= 75`
  - `L_eff = L_churn + 0.10 * L_move <= 100`
  - `<= 6` arquivos modificados no total (incluindo arquivos novos em produção).

Qualquer violação retorna código `1` com `allow_self_heal: true`, orientando redução cirúrgica do diff sem editar testes ou contratos protegidos.

## 3. Os 3 Movimentos Estruturais Permitidos (`N3`)

Todo `SurgicalTaskContract` autoriza exatamente **um** movimento fechado:

| Movimento | Alvo / Gatilho | Pré-requisitos Estáticos (`N1`/`N2`) | Regra de Preservação |
| :--- | :--- | :--- | :--- |
| `M1_EXTRACT_CLOSURE_ROUTER` | Funções com *Bumpy Road* (`>= 2` blocos com profundidade `>= 2`) ou `CoCo` elevada. | Veto `symtable` limpo (`0` `nonlocal` e `0` estado mutável capturado em *closure*); cobertura `>= 85%`. | Preservar assinatura pública e todas as âncoras em `immutable_mock_anchors` via re-exportação quando aplicável. |
| `M2_BREAK_CYCLE_DIP` | SCCs de tamanho `>= 2` em `G_full` (priorizando `SM_MASKED_SCC_EDGE`). | Aresta de corte de menor custo `fan-in + fan-out` (desempate lexicográfico); cobertura `>= 85%`. | Quebrar acoplamento por inversão de dependência/protocolo sem alterar imports públicos externos nem `__all__`. |
| `M4_CONSOLIDATE_CLONES` | Grupos de clones AST Type-2 (`>= 2` ocorrências com `>= 25` nós normalizados). | Ausência de conflito em `frozen_paths` e cobertura `>= 85%` em todos os blocos consolidados. | Extrair helper coeso sem introduzir parâmetros artificiais nem quebrar contratos ou mocks existentes. |

Movimentos `M3`/`M5`, clones AST Type-3 (MinHash LSH) e micro-mutação AST permanecem fora de escopo até consolidação de `M1`, `M2` e `M4`.

## 4. Schemas JSON `LLM01`-Safe (Esquema Fechado)

Todos os contratos entre nós aplicam `additionalProperties: false`, leitura anti-TOCTOU (`O_NOFOLLOW`, `S_ISREG`, limite `<= 1_048_576` bytes, rejeição de chaves duplicadas), validação de caminhos relativos contra `git ls-files` (sem `..`), rejeição (exit `2`) de caracteres Unicode `Cc`/`Cf` e **zero texto livre** de commits, comentários ou docstrings:

- **`entropy_report` (`schema_version = "2.0"`):** chaves raiz `schema_version`, `repo`, `summary`, `files`, `dependency_graph`, `clones`, `ingested_sensors` (`files[].functions` reporta apenas `qualname`, linhas, `coco`, `closure_depth`, `is_bumpy_road`, `bumpy_segments`; `dependency_graph` traz `modules`, `sccs_top`, `sccs_full`, `masked_scc_edges`).
- **`debt_ledger` (`schema_version = "1.0"`):** `.gardening/debt_ledger.json` contendo `nodes` (estados fechados `PENDING`, `IN_PROGRESS`, `DONE`, `QUARANTINED`, `BLOCKED_CROSS_REPO`, `REVERTED`) e `edges` acíclicas (DFS rejeita ciclos com exit `2`). Regressão na 1ª tentativa aplica *Regressão = Novo Nó + Reversão Total*; `attempts == 2` transiciona automaticamente para `QUARANTINED`.
- **`SurgicalTaskContract` (`schema_version = "1.0"`):** chaves raiz `schema_version`, `node_id`, `movement`, `domain_package`, `target_files`, `line_slices`, `metric_target`, `immutable_mock_anchors`, `cross_repo_guards`, `dual_budget`.

## 5. Blindagem Cross-Repo (6 Invariantes Obrigatórias)

1. **Configuração declarativa validada (`[gardening.cross_repo]`):** aceita `frozen_paths` (padrão: `contracts/**`, `schemas/**`, `openapi*.json`, `openapi*.yaml`, `proto/**`, `*.schema.json`, `*.sha256`), `public_export_modules` e `wire_snapshot_cmd`, rejeitando chaves desconhecidas ou globs inseguros. Complementa o bloco opt-in `[gardening.runtime_snapshot]` (`enabled`, `command`, `timeout_seconds`), sem acoplar o harness a FastAPI.
2. **Imutabilidade SHA-256 de `frozen_paths` (`EXIT_CONTRACT_DRIFT = 11`):** qualquer alteração de `>= 1` byte, adição ou remoção em `frozen_paths` (incluindo `.yaml`) aborta `N4`/`N6` imediatamente com código `11` e `allow_self_heal: false`.
3. **Veto preventivo em `N1` (`BLOCKED_CROSS_REPO`):** alvos cuja fatia ou movimento toque `frozen_paths` ou fronteira pública desprotegida são recusados a `US$ 0,00`, registrados em `.gardening/debt_ledger.json` com `status = "BLOCKED_CROSS_REPO"` e escalonamento `cross-repo-handoff`, sem emitir `SurgicalTaskContract`.
4. **Igualdade canônica OpenAPI / JSON Schema (`EXIT_CONTRACT_DRIFT = 11`):** compara projeções serializadas com `json.dumps(..., sort_keys=True)` de arquivos `.json` em `frozen_paths` e saída offline de `wire_snapshot_cmd`, exigindo igualdade estrita de `paths`, `methods`, `operationId`, `$defs`, `components.schemas`, `required`, `enum`, códigos de status HTTP e `headers`.
5. **Paridade AST pública Python (`EXIT_CONTRACT_DRIFT = 11`):** inspeciona `public_export_modules` e `__init__.py` dos pacotes tocados (incluindo fachadas de re-exportação), exigindo preservação integral de `__all__` (ou símbolos públicos sem prefixo `_`) e das assinaturas posicionais, nomeadas, padrões e retornos.
6. **Critério binário cético em `N7` (`CROSS_REPO_CONTRACT_PARITY`):** auditoria explícita pelo `code-reviewer` confirmando que nenhum contrato de fio, schema congelado ou superfície pública foi alterado.

## 6. Integração Determinística da Fase 2B

O motor da Fase 2A foi desenhado para encaixar a coleta unificada da Fase 2B sem reescrever `N0..N6` e sem introduzir LLM na triagem:

- **Ingestão de sensores externos (`--ingest-sensor-report`):** `gardening_entropy.py` aceita a flag `--ingest-sensor-report <path>` (repetível), validando o esquema fechado `{"source", "by_rule", "exceptions"}` (`<= 1_048_576` bytes, exit `2` se inválido). Isso permite incorporar diretamente relatórios de `py-code-hygiene` e de outros sensores `stdlib-only` na priorização de hotspots.
- **Emissão para `health_metrics.py` (`--emit-sensor-report`):** `gardening_entropy.py --emit-sensor-report <path>` grava `{"source": "gardening-entropy", "by_rule": {...}, "exceptions": <int>}`, diretamente compatível com `scripts/harness/health_metrics.py --sensor-report <path>`.
- **Cadência e segurança operacional (`cooling_off_hours` e Draft PR):** o planejador `N1` aplica `cooling_off_hours` (padrão `>= 72` horas; override manual `--cooling-off-hours 0`), janela de `14` dias de branches/PRs ativos, mutex de `1` Draft PR por pacote e disjuntor global `< 5` Draft PRs. Toda entrega gera **Draft PR** auditável com `0` *auto-merge* (sem auto-merge em CI).

## 7. Os 7 Critérios Binários Céticos do `code-reviewer` em `N7`

Antes de aprovar qualquer entrega estrutural (`VEREDITO: PASS`), o `code-reviewer` verifica cada critério como `PASS`/`FAIL` binário com evidência real (uma única falha implica `VEREDITO: FAIL`):

| # | Critério Binário | Evidência Exigida |
| :--- | :--- | :--- |
| 1 | `BEHAVIORAL_EQUIVALENCE` | Saída `0` de `N6`, `0` ocorrências de `EXIT_TEST_TAMPERING` (`10`) e suíte de testes/snapshots intactos. |
| 2 | `MONOTONIC_ENTROPY_DROP` | Queda estrita da métrica-alvo do contrato (`metric_after < metric_before`). |
| 3 | `DUAL_BUDGET_COMPLIANCE` | Evidência `N4` aprovando `L_move <= 350`, `L_churn <= 75`, `L_eff <= 100` e `<= 6` arquivos. |
| 4 | `NO_NEW_SUPPRESSIONS` | Zero novos `# noqa`, `# type: ignore`, `# type-escape:`, `cast`, `Any` ou `skip` introduzidos sem justificativa. |
| 5 | `MOCK_ANCHOR_PRESERVATION` | Todas as âncoras listadas em `immutable_mock_anchors` (`mock.patch`, `unittest.mock.patch`, `monkeypatch.setattr`) preservadas. |
| 6 | `CLOSURE_AND_SCOPE_SAFETY` | Zero vazamentos de `nonlocal`, estado mutável capturado em *closure* ou efeitos colaterais de escopo após extração. |
| 7 | `CROSS_REPO_CONTRACT_PARITY` | Zero bytes alterados em `frozen_paths`, OpenAPI/JSON Schema canônico idêntico e paridade AST pública Python comprovada (`0` ocorrências de `EXIT_CONTRACT_DRIFT`). |
