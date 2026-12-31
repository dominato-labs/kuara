# Design: Motor Estrutural de Code Gardening (Wave 2 — Fase 2A)

## Visão Geral

Este design especifica o motor estrutural determinístico da Fase 2A de Code Gardening (`N0..N6`), a blindagem cross-repo (6 invariantes), a extensão controlada de `scripts/harness/config.py`, a evolução da skill `code-gardening` em conformidade com o orçamento AAIF e a suíte de testes determinísticos offline. Ele atende integralmente aos requisitos `1.1..6.3` definidos em `specs/code-gardening-wave2/requirements.md`.

Restrições fundamentais do repositório `kuara`:

- **Runtime `stdlib-only` em Python `>= 3.11`:** nenhum script em `harness/packs/python/scripts/` ou `scripts/harness/` pode importar pacotes de terceiros (`[project] dependencies = []`), executar chamadas de rede ou invocar LLMs (`US$ 0,00`).
- **Tipagem estrita (`pyright --strict`) e determinismo:** todos os módulos usam `from __future__ import annotations`, dataclasses congeladas com `slots=True`, validação *fail-closed* e testes isolados em `tmp_path` sem relógio real, rede ou `sleep`.
- **Segurança `LLM01`-safe e integridade de controles:** toda saída JSON usa esquema fechado sem texto livre proveniente de commits, comentários ou docstrings; a alteração em `scripts/harness/config.py` é documentada em `docs/adr/0017-code-gardening-wave2-structural-engine.md`, com atualização de `harness/baseline.json` isolada em tarefa de executor humano.

## Arquitetura

```mermaid
flowchart TD
    subgraph Z0["Zona 0 — Simbólica Offline (US$ 0,00)"]
        N0["N0: gardening_entropy.py<br/>CoCo, Bumpy Roads, G_top/G_full, Tarjan SCC,<br/>Clones AST Type-2, Type Escapes, Hotspots"]
        SR_IN["Relatórios externos<br/>(--ingest-sensor-report)"] --> N0
        N0 --> SR_OUT["sensor_report.json<br/>(--emit-sensor-report -> health_metrics.py)"]
    end

    subgraph Z1["Zona 1 — Planejamento Mikado (US$ 0,00)"]
        N1["N1: gardening_planner.py<br/>DAG Mikado, Radar Anti-Conflito,<br/>Mock Scanner, symtable, Corte SCC"]
        LEDGER[(".gardening/debt_ledger.json<br/>QUARANTINED / BLOCKED_CROSS_REPO")]
        N1 <--> LEDGER
    end

    subgraph Z2["Zona 2 — Blindagem, Execução e Orçamento Dual"]
        N2["N2: gardening_equivalence.py baseline<br/>Manifesto SHA-256 + Cobertura >= 85%<br/>+ Snapshot OpenAPI/AST/Runtime"]
        N3["N3: Execução Cirúrgica<br/>Movimentos M1 / M2 / M4"]
        N4["N4: gardening_equivalence.py check-budget<br/>Manifesto SHA-256 + Orçamento Dual<br/>(L_move <= 350, L_churn <= 75, L_eff <= 100, <= 6 arq)"]
        N5["N5: Self-Heal Controlado<br/>(somente exit 1; máx. 2 tentativas)"]
        N6["N6: gardening_equivalence.py verify<br/>SHA-256 + OpenAPI Canônico + AST Público<br/>+ Runtime Snapshot + Queda Monotônica"]
    end

    subgraph Z34["Zona 3/4 — Auditoria Independente e Decisão Humana"]
        N7["N7: code-reviewer (7 critérios binários céticos)<br/>+ security-auditor"]
        N8["N8: Draft PR Auditável e Decisão Humana<br/>(0 auto-merge)"]
    end

    ABORT10["ABORT IMEDIATO — Exit 10 (EXIT_TEST_TAMPERING)<br/>allow_self_heal: false (sem N5)"]
    ABORT11["ABORT IMEDIATO — Exit 11 (EXIT_CONTRACT_DRIFT)<br/>allow_self_heal: false (sem N5)"]
    ERR2["ERRO DE CONTRATO / INPUT — Exit 2<br/>(schema, Cc/Cf, path traversal, > 1 MiB)"]

    N0 -->|"Exit 0 (entropy_report.json)"| N1
    N0 -->|"Exit 2"| ERR2
    N1 -->|"Exit 0 (SurgicalTaskContract.json)"| N2
    N1 -->|"Exit 0 (sem alvo / BLOCKED_CROSS_REPO)"| LEDGER
    N1 -->|"Exit 2"| ERR2
    N2 -->|"Exit 0 (baseline.json)"| N3
    N2 -->|"Exit 1 (cobertura < 85%)"| LEDGER
    N2 -->|"Exit 2"| ERR2
    N3 --> N4
    N4 -->|"Exit 0 (orçamento aprovado)"| N6
    N4 -->|"Exit 1 (orçamento excedido)"| N5
    N4 -->|"Exit 10"| ABORT10
    N4 -->|"Exit 11"| ABORT11
    N5 -->|"Retry <= 2"| N3
    N5 -->|"Falha 2x -> Regressão = Novo Nó + Reversão Total"| LEDGER
    N6 -->|"Exit 0 (equivalência provada)"| N7
    N6 -->|"Exit 1 (regressão funcional/runtime)"| N5
    N6 -->|"Exit 10"| ABORT10
    N6 -->|"Exit 11"| ABORT11
    N7 -->|"VEREDITO: PASS"| N8
    N7 -->|"VEREDITO: FAIL"| LEDGER
```

### Separação de Zonas e Códigos de Saída

| Código | Constante | Significado | Ação no Pipeline |
| :--- | :--- | :--- | :--- |
| `0` | `EXIT_OK` | Execução concluída com sucesso (ou N1 sem alvo elegível / `BLOCKED_CROSS_REPO` registrado no ledger). | Avança para o próximo nó (ou encerra ciclo limpo). |
| `1` | `EXIT_CHECK_FAILED` | Falha recuperável de critério técnico: cobertura `< 85%` em N2, violação do Orçamento Dual em N4, regressão de teste ou snapshot de runtime / métrica não-monotônica em N6. | Permite N5 (Self-Heal) limitado a `2` tentativas; após `2` falhas aplica *Regressão = Novo Nó + Reversão Total* e `QUARANTINED`. |
| `2` | `EXIT_INVALID_INPUT` | Erro *fail-closed* de CLI, configuração, JSON malformado, violação de esquema, caractere Unicode `Cc`/`Cf`, caminho fora da raiz ou relatório `> 1_048_576` bytes. | Interrompe imediatamente sem editar estado. |
| `10` | `EXIT_TEST_TAMPERING` | Divergência `>= 1` byte, adição ou remoção em `tests/**`, `pyproject.toml`, `ruff.toml`, `pyrightconfig.json` ou `tsconfig*.json`. | **Curto-circuito sem N5** (`allow_self_heal: false`); exige reversão total imediata. |
| `11` | `EXIT_CONTRACT_DRIFT` | Divergência `>= 1` byte em `frozen_paths`, drift em OpenAPI/JSON Schema canônico ou quebra de superfície pública Python (`__all__`/assinaturas). | **Curto-circuito sem N5** (`allow_self_heal: false`); exige reversão total e registro `BLOCKED_CROSS_REPO`. |

## Componentes e Contratos Públicos

| Componente | Caminho no Repositório | Responsabilidade | Requisitos |
| :--- | :--- | :--- | :--- |
| Motor de Entropia (N0) | `harness/packs/python/scripts/gardening_entropy.py` | Coleta estrutural AST/Git `stdlib-only`, emissão/ingestão de sensor reports e JSON `v2.0` `LLM01`-safe. | `1.1..1.8` |
| Planejador Mikado (N1) | `harness/packs/python/scripts/gardening_planner.py` | DAG Mikado, radar anti-conflito, scanner de mocks, veto `symtable`, corte ótimo de SCC, veto cross-repo e emissão de `SurgicalTaskContract.json`. | `2.1..2.6`, `4.3` |
| Motor de Equivalência (N2/N4/N6) | `harness/packs/python/scripts/gardening_equivalence.py` | Manifesto SHA-256 (`10`/`11`), cobertura `>= 85%` (`monitoring`/`trace`), Orçamento Dual, diff OpenAPI canônico, paridade AST pública e snapshot de runtime opt-in. | `3.1..3.5`, `4.2`, `4.4`, `4.5` |
| Loader de Configuração | `scripts/harness/config.py` | Dataclasses e validação estrita de `[gardening.cross_repo]` e `[gardening.runtime_snapshot]`. | `4.1` |
| ADR da Wave 2 | `docs/adr/0017-code-gardening-wave2-structural-engine.md` | Registro formal da arquitetura `N0..N6`, códigos `10`/`11`, extensão de `config.py` e impacto em controles. | `6.1` |
| Skill `code-gardening` | `plugin/skills/code-gardening/SKILL.md` e `plugin/skills/code-gardening/references/phase2-structural-blueprint.md` | Referência enxuta na `SKILL.md` (`<= 20` linhas adicionadas) e blueprint técnico completo da Fase 2A/2B com 7 critérios céticos de N7. | `4.6`, `5.1..5.3` |

### 1. `harness/packs/python/scripts/gardening_entropy.py` (Nó N0 — Zona 0)

#### Interface CLI

```text
python harness/packs/python/scripts/gardening_entropy.py
  --repo-root <PATH>                 # padrão: resolve_repo_root()
  --output <PATH>                    # opcional; padrão: stdout
  --emit-sensor-report <PATH>        # opcional; grava contrato health_metrics.py
  --ingest-sensor-report <PATH>      # repetível (action="append"); valida <= 1_048_576 B
  --config <PATH>                    # opcional; override de harness.toml/.harness/config.toml
  --format json                      # único valor aceito na v2.0 (padrão: json)
```

#### Algoritmos Determinísticos

1. **Descoberta segura de arquivos e validação `LLM01`:**
   - Quando `.git` existir, obtém a lista canônica de arquivos rastreados via `git -c core.quotePath=false ls-files -z` (`argv` em lista, `timeout=15`, sem `shell=True`), filtrando arquivos `.py` do escopo de produção (`prod_include` / `prod_exclude` / `DEFAULT_PROD_EXCLUDE`). Em diretórios sem `.git`, percorre `repo_root` ignorando `SKIP_WALK_DIRS` e rejeitando symlinks que apontem para fora de `repo_root`.
   - Leitura anti-TOCTOU de JSONs de entrada (`--ingest-sensor-report`): usa `os.open` com `O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)`, verifica `stat.S_ISREG(st.st_mode)` e `st.st_size <= 1_048_576` antes do parse e utiliza `object_pairs_hook` rejeitando chaves duplicadas.
   - Todo caminho emitido no JSON é POSIX relativo normalizado, rejeitando caminhos absolutos, prefixo de drive, segmentos `..` ou caminhos ausentes do conjunto validado.
   - Antes de serializar qualquer JSON (principal ou sensor report), um validador recursivo percorre todas as chaves e valores string e falha com código `2` se qualquer caractere pertencer às categorias Unicode `Cc` ou `Cf`.
2. **Complexidade Cognitiva (CoCo) com penalidade de closure/factory:**
   - Visitor AST determinístico sobre `ast.FunctionDef` e `ast.AsyncFunctionDef`.
   - Incrementos estruturais (`+1 + nesting`): `If` (exceto `elif`, que soma `+1` sem penalidade de aninhamento adicional), `For`, `AsyncFor`, `While`, `ExceptHandler`, `IfExp`, `Match` (com `+1` para o `match` e `+1` por `case` não-curinga).
   - Incrementos fundamentais (`+1` sem penalidade de aninhamento): cada mudança de operador em `BoolOp` (`and`/`or`), `break`/`continue` aninhados em laços internos e chamada recursiva direta ao próprio nome da função.
   - **Penalidade de *closure* / *factory*:** cada `FunctionDef`, `AsyncFunctionDef` ou `Lambda` aninhado dentro de uma função eleva `nesting += 1` (e soma `+1` estrutural de captura quando referencia nomes do escopo envolvente), fazendo funções fábrica profundamente aninhadas refletirem fielmente seu custo cognitivo.
3. **Detecção de *Bumpy Roads*:**
   - Para cada função, calcula-se o perfil de profundidade de aninhamento por instrução de topo no corpo da função (`depth >= 2` marca um bloco profundo; instrução com `depth <= 1` marca um vale).
   - Conta-se o número de segmentos contíguos distintos de `depth >= 2` separados por pelo menos um vale (ou blocos irmãos de profundidade máxima `>= 2` no mesmo corpo). Se `bumpy_segments >= 2`, marca `is_bumpy_road = true` e registra `bumpy_segments`.
4. **Grafo Duplo (`G_top` e `G_full`), Tarjan SCC, Instabilidade de Martin e `SM_MASKED_SCC_EDGE`:**
   - Cada arquivo `.py` de produção é mapeado para um nome de módulo pontuado determinístico relativo à raiz (suportando layout `src/` e raiz).
   - `G_top`: coleta `ast.Import` e `ast.ImportFrom` no nível de módulo (fora de blocos `if TYPE_CHECKING:`), resolvendo apenas alvos internos ao conjunto de módulos do repositório.
   - `G_full`: inclui todas as arestas de `G_top` mais imports locais/tardios dentro de `FunctionDef`, `AsyncFunctionDef`, `ClassDef`, `If`/`Try`/`With` (ainda excluindo `if TYPE_CHECKING:`).
   - **Tarjan SCC:** executado deterministicamente (visitando nós e vizinhos em ordem lexicográfica) sobre `G_top` e `G_full`. Todos os SCCs com `len(scc) >= 2` são ordenados lexicograficamente e incluídos no relatório.
   - **Instabilidade de Martin:** calculada sobre `G_full` para cada módulo `m`: `Ca = in_degree(m)`, `Ce = out_degree(m)`, `instability = 0.0` se `Ca + Ce == 0` senão `round(Ce / (Ca + Ce), 4)`.
   - **`SM_MASKED_SCC_EDGE`:** para cada aresta `(u, v)` presente em `G_full` e ausente em `G_top`, se `u` e `v` pertencem ao mesmo SCC em `G_full`, emite um achado estruturado `{"code": "SM_MASKED_SCC_EDGE", "source_module": u, "target_module": v, "source_path": ..., "line": ...}`.
5. **Clones AST Type-2 (`>= 25` nós):**
   - Percorre subárvores elegíveis (`FunctionDef`, `AsyncFunctionDef`, `If`, `For`, `AsyncFor`, `While`, `Try`, `With`, `Match`, sequências de corpo) calculando a contagem de nós AST (`node_count`).
   - Para subárvores com `node_count >= 25`, gera representação canônica normalizada: nomes de variáveis/argumentos/funções locais tornam-se `$ID`, literais `str`/`bytes`/`int`/`float`/`bool`/`None` tornam-se `$LIT_<TIPO>`, preservando operadores, estrutura de controle e estrutura sintática.
   - Calcula `fingerprint = hashlib.sha256(canonical_repr.encode("utf-8")).hexdigest()`.
   - Remove subárvores estritamente contidas em um clone pai já agrupado (maximalidade) e reporta todo grupo com `len(occurrences) >= 2`, ordenado por `(-node_count, fingerprint)`.
6. **Densidade de Type Escapes e Hotspots (`180` dias):**
   - Conta por arquivo: referências AST a `Any` e `typing.cast`/`typing_extensions.cast`; comentários via `tokenize` contendo `# type: ignore` e `# type-escape:`.
   - `churn_180d`: executa `git log --since=180.days --name-only --pretty=format:` (`argv` em lista, `timeout=15`, `LC_ALL=C`). Conta aparições por caminho relativo. Se `.git` não existir ou `git rev-parse --is-inside-work-tree` falhar, define `git_history_available = false` e `churn_180d = 0` para todos os arquivos sem falhar.
   - `entropy_score`: combinação determinística ponderada das métricas do arquivo (`max_coco`, `bumpy_road_count`, `scc_membership`, `masked_scc_edges`, `clone_occurrences`, `type_escapes_total`, `ingested_rule_hits`).
   - `hotspot_score = round(entropy_score * churn_180d, 4)`.
7. **Interoperabilidade com `health_metrics.py` (`--emit-sensor-report` e `--ingest-sensor-report`):**
   - `--emit-sensor-report <path>` grava JSON fechado compatível com `scripts/harness/health_metrics.py --sensor-report`:
     ```json
     {
       "source": "gardening-entropy",
       "by_rule": {
         "coco-high": 0,
         "bumpy-road": 0,
         "scc-module": 0,
         "sm-masked-scc-edge": 0,
         "ast-clone-type2": 0,
         "type-escape": 0
       },
       "exceptions": 0
     }
     ```
   - `--ingest-sensor-report <path>` (repetível): verifica tamanho `<= 1_048_576` bytes, valida exatamente as chaves `{"source", "by_rule", "exceptions"}` (rejeitando chaves extras, valores negativos/bool, `Cc`/`Cf`, regex inválida em `source` ou `rule_id`), agrega em `ingested_sensors` e soma o total de violações na triagem estrutural. Qualquer violação encerra com código `2`.

#### Schema JSON Fechado (`schema_version = "2.0"`)

```json
{
  "schema_version": "2.0",
  "repo": {
    "git_history_available": true,
    "analyzed_files": 12
  },
  "summary": {
    "total_functions": 48,
    "bumpy_roads": 2,
    "scc_top_count": 0,
    "scc_full_count": 1,
    "masked_scc_edges": 1,
    "clone_groups": 1,
    "type_escapes_total": 3,
    "ingested_sensor_violations": 4
  },
  "files": [
    {
      "path": "pkg/module.py",
      "module": "pkg.module",
      "loc": 140,
      "churn_180d": 5,
      "entropy_score": 18.5,
      "hotspot_score": 92.5,
      "type_escapes": {
        "any_count": 1,
        "cast_count": 1,
        "type_ignore_count": 1,
        "type_escape_marker_count": 0
      },
      "functions": [
        {
          "qualname": "build_router",
          "lineno": 12,
          "end_lineno": 68,
          "coco": 19,
          "closure_depth": 2,
          "is_bumpy_road": true,
          "bumpy_segments": 2
        }
      ]
    }
  ],
  "dependency_graph": {
    "modules": [
      {
        "module": "pkg.module",
        "path": "pkg/module.py",
        "ca": 2,
        "ce": 3,
        "instability": 0.6
      }
    ],
    "sccs_top": [],
    "sccs_full": [["pkg.a", "pkg.b"]],
    "masked_scc_edges": [
      {
        "code": "SM_MASKED_SCC_EDGE",
        "source_module": "pkg.a",
        "target_module": "pkg.b",
        "source_path": "pkg/a.py",
        "line": 42
      }
    ]
  },
  "clones": [
    {
      "fingerprint": "sha256_hex_64",
      "node_count": 31,
      "occurrences": [
        {"path": "pkg/a.py", "qualname": "handle_x", "lineno": 10, "end_lineno": 30},
        {"path": "pkg/b.py", "qualname": "handle_y", "lineno": 15, "end_lineno": 35}
      ]
    }
  ],
  "ingested_sensors": [
    {"source": "py-code-hygiene", "by_rule": {"cycle-hiding-import": 2}, "exceptions": 0}
  ]
}
```

### 2. `harness/packs/python/scripts/gardening_planner.py` (Nó N1 — Zona 1)

#### Interface CLI

```text
python harness/packs/python/scripts/gardening_planner.py
  --repo-root <PATH>                 # padrão: resolve_repo_root()
  --entropy-report <PATH>            # obrigatório em modo planejamento (JSON v2.0 de N0)
  --ledger <PATH>                    # padrão: <repo_root>/.gardening/debt_ledger.json
  --contract-out <PATH>              # destino de SurgicalTaskContract.json
  --config <PATH>                    # opcional; override de harness.toml
  --cooling-off-hours <INT>          # padrão: 72; override 0 para execução manual
  --active-prs-json <PATH>           # opcional; estado de Draft PRs e branches ativos (14d)
  --record-regression                # modo atualização de ledger (Regressão = Novo Nó + Reversão Total)
  --node-id <STR>                    # obrigatório com --record-regression
  --regression-reason <STR>          # código fechado (ex.: TEST_FAILURE, BUDGET_EXCEEDED, CONTRACT_DRIFT)
  --now-utc <ISO8601>                # opcional; timestamp determinístico para testes (zero relógio real)
```

#### Modelo do `.gardening/debt_ledger.json` (DAG Mikado)

- Esquema fechado (`schema_version = "1.0"`, `additionalProperties: false`) contendo `nodes: dict[str, LedgerNode]` e `edges: list[{"from": str, "to": str}]` (acyclicidade verificada via DFS; ciclo no ledger encerra com código `2`).
- Estados válidos de `LedgerNode.status`: `PENDING`, `IN_PROGRESS`, `DONE`, `QUARANTINED`, `BLOCKED_CROSS_REPO`, `REVERTED`.
- **Regra *Regressão = Novo Nó + Reversão Total* (`--record-regression --node-id <id>`):**
  1. Incrementa `attempts += 1` no nó alvo.
  2. Se `attempts >= 2`, transiciona o nó para `QUARANTINED` (nunca mais selecionado automaticamente).
  3. Caso contrário (`attempts == 1`), marca a execução atual como `REVERTED` (exigindo reversão total da branch, sem rebase por LLM), cria um novo nó pré-requisito `f"{node_id}__prereq_{attempts}"` em estado `PENDING` ligado por aresta DAG `node_id -> prereq`, e rebaixa `node_id` para `PENDING` bloqueado até o pré-requisito virar `DONE`.
- **Regra `BLOCKED_CROSS_REPO`:** se o candidato tocar qualquer caminho casando com `[gardening.cross_repo].frozen_paths` ou fronteira em `public_export_modules` sem preservação por re-exportação garantida, o nó é gravado no ledger com `status = "BLOCKED_CROSS_REPO"`, `reason_code = "FROZEN_OR_PUBLIC_BOUNDARY"`, `escalation = "cross-repo-handoff"`, sem emitir `SurgicalTaskContract.json` (exit `0`).

#### Radar Anti-Conflito

1. **Disjuntor global:** lê `open_draft_prs` de `--active-prs-json` (padrão `0` quando omitido). Se `len(open_draft_prs) >= 5`, bloqueia qualquer seleção (exit `0`, sem contrato).
2. **Mutex por pacote de domínio:** extrai o pacote de domínio (primeiro segmento de pacote do caminho, ex.: `pkg/auth` -> `pkg.auth`). Se já existir `>= 1` Draft PR aberto tocando aquele pacote, todos os alvos do pacote são filtrados.
3. **Janela de `14` dias de branches/PRs ativos:** qualquer arquivo listado em `active_branches_14d` ou `open_draft_prs` de `--active-prs-json` é excluído.
4. **Cooling-off (`cooling_off_hours`, padrão `72`, override `0`):** para cada arquivo candidato, quando `cooling_off_hours > 0`, verifica a data do último commit via `git log -1 --format=%ct -- <path>` (com injeção de `now_utc` para determinismo) e exclui arquivos modificados há menos de `cooling_off_hours` horas.

#### Análises Estáticas de Segurança de Movimento

1. **AST Mock-Target Scanner (`tests/**`):**
   - Percorre todos os arquivos `.py` em `tests/**` com `ast.parse`.
   - Detecta chamadas a `mock.patch(...)`, `unittest.mock.patch(...)`, `patch(...)` (importado de `unittest.mock`), `mock.patch.object(...)` e `monkeypatch.setattr(...)`.
   - Extrai alvos string literais (primeiro argumento de `patch`, ou `(obj, attr)` / string pontuada em `monkeypatch.setattr`).
   - Para cada alvo que referencie o módulo candidato (`pkg.mod.Symbol`), registra uma âncora imutável `{"test_path": ..., "line": ..., "target": "pkg.mod.Symbol", "kind": "mock_patch|monkeypatch_setattr"}` em `immutable_mock_anchors` no contrato. Se o movimento exigir remoção de símbolo que não pode ser preservado por re-exportação na fachada do módulo original, o candidato é vetado com motivo `UNPRESERVABLE_MOCK_ANCHOR`.
2. **Extrator `symtable` (veto `nonlocal` e estado mutável capturado):**
   - Executa `symtable.symtable(source, rel_path, "exec")` sobre o módulo candidato e cruza com a AST da função alvo.
   - Veta automaticamente o bloco se:
     - existir nó `ast.Nonlocal` dentro do escopo candidato; ou
     - qualquer símbolo livre (`sym.is_free()`) referenciado pela função interna sofrer mutação in-place dentro do bloco (`AugAssign`, `Subscript` em `Store`/`Del`, `Attribute` em `Store`/`Del`, ou chamada de método mutador conhecido como `.append`, `.extend`, `.update`, `.pop`, `.clear`, `.add`, `.remove`, `.setdefault`, `.insert`).
   - Registra `veto_reason = "SYMTABLE_NONLOCAL_OR_MUTABLE_CLOSURE"` no ledger e não emite contrato para o bloco.
3. **Seleção Ótima de Aresta de Corte de SCC (`M2_BREAK_CYCLE_DIP`):**
   - Para cada SCC em `sccs_full` (priorizando arestas com `SM_MASKED_SCC_EDGE` ou menor impacto estrutural), calcula para cada aresta direcionada `(u, v)` interna ao SCC:
     `cut_cost(u, v) = (Ca(u) + Ce(u)) + (Ca(v) + Ce(v))`
   - Seleciona a aresta de menor `cut_cost`, com desempate determinístico lexicográfico por `(u, v)`.

#### Schema Fechado de `SurgicalTaskContract.json` (`schema_version = "1.0"`, `LLM01`-safe)

```json
{
  "schema_version": "1.0",
  "node_id": "m1:pkg/router.py:build_router",
  "movement": "M1_EXTRACT_CLOSURE_ROUTER",
  "domain_package": "pkg",
  "target_files": ["pkg/router.py"],
  "line_slices": [
    {"path": "pkg/router.py", "start_line": 12, "end_line": 68}
  ],
  "metric_target": {
    "name": "coco",
    "baseline_value": 19.0,
    "direction": "decrease"
  },
  "immutable_mock_anchors": [
    {"test_path": "tests/test_router.py", "line": 14, "target": "pkg.router.build_router", "kind": "mock_patch"}
  ],
  "cross_repo_guards": {
    "frozen_paths": ["contracts/**", "schemas/**", "openapi*.json", "openapi*.yaml", "proto/**", "*.schema.json", "*.sha256"],
    "public_export_modules": ["pkg"]
  },
  "dual_budget": {
    "max_move_lines": 350,
    "max_churn_lines": 75,
    "max_effective_lines": 100.0,
    "max_files": 6
  }
}
```

Valores fechados para `movement`: `M1_EXTRACT_CLOSURE_ROUTER`, `M2_BREAK_CYCLE_DIP`, `M4_CONSOLIDATE_CLONES`.

### 3. `harness/packs/python/scripts/gardening_equivalence.py` (Nós N2, N4 e N6)

#### Interface CLI (Subcomandos)

```text
# N2 — Grava manifesto SHA-256, mede cobertura >= 85% e captura snapshots OpenAPI/AST/Runtime
python harness/packs/python/scripts/gardening_equivalence.py baseline
  --repo-root <PATH>
  --contract <PATH>
  --baseline-out <PATH>
  --config <PATH>
  --coverage-backend auto|monitoring|trace   # padrão: auto
  --test-cmd <JSON_ARGV>                     # opcional; padrão: [sys.executable, "-m", "pytest", "-q"]
  --skip-coverage                            # apenas quando o contrato não tiver bloco executável

# N4 — Valida manifestos SHA-256 (exit 10/11) e Orçamento Dual (exit 1)
python harness/packs/python/scripts/gardening_equivalence.py check-budget
  --repo-root <PATH>
  --baseline <PATH>
  --contract <PATH>
  --config <PATH>
  --base-ref <GIT_REF>                       # padrão: HEAD

# N6 — Valida manifestos SHA-256 (10/11), OpenAPI canônico (11), AST público (11), Runtime Snapshot e queda monotônica (1)
python harness/packs/python/scripts/gardening_equivalence.py verify
  --repo-root <PATH>
  --baseline <PATH>
  --contract <PATH>
  --config <PATH>
  --metric-after <FLOAT>                     # opcional se obtido via N0 / snapshot
```

#### Mecanismos Determinísticos

1. **Manifestos SHA-256 de Imutabilidade (N2 -> N4/N6):**
   - **Grupo Testes/Configs (`EXIT_TEST_TAMPERING = 10`):** calcula SHA-256 em streaming (`64 KiB`) de todos os arquivos que casam com `tests/**`, `pyproject.toml`, `ruff.toml`, `pyrightconfig.json` e `tsconfig*.json`. Em N4 e N6, recalcula o conjunto completo; qualquer alteração de `>= 1` byte, adição ou remoção emite JSON com `{"status": "FAIL", "code": 10, "reason": "EXIT_TEST_TAMPERING", "allow_self_heal": false, "changed_paths": [...]}` e sai com código `10`.
   - **Grupo `frozen_paths` (`EXIT_CONTRACT_DRIFT = 11`):** calcula SHA-256 de todos os arquivos que casam com `config.gardening.cross_repo.frozen_paths` (padrão: `contracts/**`, `schemas/**`, `openapi*.json`, `openapi*.yaml`, `proto/**`, `*.schema.json`, `*.sha256`). Qualquer alteração de `>= 1` byte, adição ou remoção emite JSON com `{"status": "FAIL", "code": 11, "reason": "EXIT_CONTRACT_DRIFT", "allow_self_heal": false, "changed_paths": [...]}` e sai com código `11`.
2. **Medição de Cobertura `>= 85%` em N2 (`stdlib-only`, sem `pytest-cov`):**
   - Determina as linhas executáveis do bloco-alvo (`line_slices` do contrato) via inspeção AST (instruções executáveis excluindo docstrings, `pass` estrutural puro em `TYPE_CHECKING`, comentários e linhas em branco).
   - Seleção de backend via `--coverage-backend`:
     - `auto`: usa `monitoring` se `sys.version_info >= (3, 12)` e `hasattr(sys, "monitoring")`, senão `trace`.
     - `monitoring`: usa `sys.monitoring` (PEP 669, `LINE` event), registrando linhas executadas nos arquivos-alvo; falha com código `2` se forçado explicitamente em Python `3.11`.
     - `trace`: usa `sys.settrace`, registrando `frame.f_lineno` para os arquivos-alvo em qualquer Python `>= 3.11`.
   - Executa o comando de testes validando `--test-cmd` como `list[str]` não vazia com `timeout` explícito (sem `shell=True`), injetando um bootstrap `sitecustomize` temporário `stdlib-only` em `tmp` que persiste o conjunto de `(rel_path, lineno)` executados em JSON e removendo o diretório temporário em bloco `finally`.
   - Calcula `coverage_pct = (executed_target_lines / total_target_lines) * 100.0`. Se `< 85.0`, grava resultado e encerra com código `1`.
3. **Orçamento Dual em N4 (`check-budget`):**
   - Primeiro valida `--base-ref` rejeitando qualquer valor iniciado por `-` (anti-argument injection, exit `2`) e executa a checagem dos manifestos SHA-256 (curto-circuito `10`/`11` antes de qualquer cálculo de diff).
   - Obtém a lista de arquivos tocados via `git -c core.quotePath=false diff --name-only -z <base_ref>` (+ untracked em produção) e verifica `files_touched <= 6`.
   - Executa `git -c core.quotePath=false -c color.diff.old=red -c color.diff.new=green -c color.diff.oldMoved=magenta -c color.diff.newMoved=cyan -c color.diff.oldMovedAlternative=magenta -c color.diff.newMovedAlternative=cyan diff --color=always --color-moved=blocks --color-moved-ws=allow-indentation-change <base_ref>` (`argv` em lista, `timeout=15`) para garantir parser ANSI 100% determinístico independente do `~/.gitconfig` local.
   - Cruza com **prova AST normalizada** (comparando hashes AST normalizados de funções/blocos entre `<base_ref>` e working tree): uma linha marcada como movida pelo `git diff` só é contabilizada em `L_move` quando o bloco correspondente preserva equivalência AST normalizada (ou apenas mudança de indentação/posicionamento), impedindo que reescritas semânticas se disfarcem de `L_move`.
   - Calcula `L_eff = L_churn + 0.10 * L_move`.
   - Aprova somente se `L_move <= 350`, `L_churn <= 75`, `L_eff <= 100.0` e `files_touched <= 6`. Qualquer violação encerra com código `1` (`allow_self_heal: true`).
4. **Diff OpenAPI / JSON Schema Canônico (N2 -> N6, código `11`):**
   - Fontes de snapshot: arquivos `.json` encontrados em `frozen_paths` (ex.: `openapi*.json`, `*.schema.json`, `contracts/**/*.json`, `schemas/**/*.json`) e/ou saída JSON offline do comando configurado em `[gardening.cross_repo].wire_snapshot_cmd` (`argv` em lista, sem `shell=True`, `timeout=30`, saída `<= 1_048_576` bytes). Arquivos `.yaml` em `frozen_paths` (como `openapi*.yaml`) ficam protegidos por imutabilidade byte-a-byte via manifesto SHA-256 (`EXIT_CONTRACT_DRIFT = 11` na invariante 2), mantendo o runtime `100% stdlib-only` sem PyYAML.
   - Para cada documento OpenAPI/Schema, extrai projeção canônica preservando estritamente: `paths`, `methods`, `operationId`, `$defs`, `components.schemas`, listas `required`, `enum`, códigos de status HTTP (`responses`) e `headers`.
   - Serializa com `json.dumps(projection, sort_keys=True, separators=(",", ":"))` e compara N2 vs. N6. Qualquer diferença encerra imediatamente com código `11` (`EXIT_CONTRACT_DRIFT`, `allow_self_heal: false`).
5. **Paridade AST de Superfície Pública Python (N2 -> N6, código `11`):**
   - Inspeciona todos os módulos declarados em `[gardening.cross_repo].public_export_modules` e todos os `__init__.py` dos pacotes tocados pelo contrato.
   - Constrói o mapa de símbolos públicos:
     - Se `__all__` for uma lista/tupla literal de strings no módulo, usa exatamente os nomes de `__all__`; caso contrário, todos os símbolos definidos/importados no escopo de módulo cujo nome não comece com `_`.
     - Resolve re-exportações (`from .impl import foo as bar`, `from pkg.sub import Baz`) seguindo a árvore de arquivos do repositório para capturar a assinatura AST real de origem.
     - Para cada função/método/classe pública (`__init__` de classes públicas incluído), serializa a assinatura canônica: `(posonlyargs, args, vararg, kwonlyargs, kwarg, defaults_presence, kw_defaults_presence, returns_annotation_str)`.
   - Na comparação N2 -> N6, qualquer símbolo removido ou qualquer mudança incompatível na assinatura (remoção/renomeação de parâmetro, mudança de ordem posicional, remoção de default, adição de parâmetro obrigatório) encerra com código `11` (`EXIT_CONTRACT_DRIFT`, `allow_self_heal: false`).
6. **Snapshot de Runtime Opt-In e Queda Monotônica (N2 -> N6):**
   - Ativo somente quando `[gardening.runtime_snapshot].enabled = true` com `command` declarado (nenhum `import fastapi` ou acoplamento de framework no código de `kuara`).
   - Executa `command` via `subprocess.run(argv, shell=False, timeout=timeout_seconds, capture_output=True, text=True)` em modo offline.
   - Valida o JSON retornado com esquema fechado:
     - `routes`: lista ordenada de pares `[path, sorted_methods]` — exige igualdade exata de sequência (inversão de precedência de rotas falha com código `1`).
     - `exception_handlers`: lista/conjunto de chaves de exceção — exige igualdade exata.
     - `pydantic_models`: mapa `{model_name: bool}` representando `__pydantic_complete__` — exige igualdade exata e todos `true` quando `true` no baseline.
   - **Queda monotônica:** compara `metric_after < metric_before` (usando `metric_target` do contrato). Se `metric_after >= metric_before`, falha com código `1`.

### 4. Extensão em `scripts/harness/config.py` e ADR `0017`

Novas constantes e dataclasses congeladas (`slots=True`) em `scripts/harness/config.py`:

```python
DEFAULT_FROZEN_PATHS: tuple[str, ...] = (
    "contracts/**",
    "schemas/**",
    "openapi*.json",
    "openapi*.yaml",
    "proto/**",
    "*.schema.json",
    "*.sha256",
)
GARDENING_CROSS_REPO_KEYS = frozenset(
    {"frozen_paths", "public_export_modules", "wire_snapshot_cmd"}
)
GARDENING_RUNTIME_SNAPSHOT_KEYS = frozenset({"enabled", "command", "timeout_seconds"})
PYTHON_MODULE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")


@dataclass(frozen=True, slots=True)
class GardeningCrossRepoSettings:
    """Cross-repo contract shielding settings read from [gardening.cross_repo]."""

    frozen_paths: tuple[str, ...] = DEFAULT_FROZEN_PATHS
    public_export_modules: tuple[str, ...] = ()
    wire_snapshot_cmd: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class GardeningRuntimeSnapshotSettings:
    """Opt-in offline runtime snapshot settings read from [gardening.runtime_snapshot]."""

    enabled: bool = False
    command: tuple[str, ...] = ()
    timeout_seconds: int = 30
```

Validações aplicadas em `_parse_gardening`:
- `GARDENING_KEYS` passa a incluir `"cross_repo"` e `"runtime_snapshot"`; qualquer chave desconhecida em `[gardening]`, `[gardening.cross_repo]` ou `[gardening.runtime_snapshot]` lança `ConfigError`.
- `frozen_paths`: validado via `_parse_gardening_globs` (POSIX relativo, sem `..`, sem caracteres de controle). Quando a chave é omitida, assume `DEFAULT_FROZEN_PATHS`.
- `public_export_modules`: lista de strings validada contra `PYTHON_MODULE_RE`.
- `wire_snapshot_cmd`: lista de strings não vazias sem caracteres de controle (opcional; vazia quando omitida).
- `runtime_snapshot.enabled`: `bool` estrito; se `True`, `command` é obrigatório e não vazio (`argv` em lista sem caracteres de controle).
- `runtime_snapshot.timeout_seconds`: `_strict_int(..., min_value=1, max_value=300)` (padrão `30`).
- **Governança de controle:** acompanhado de `docs/adr/0017-code-gardening-wave2-structural-engine.md` e de tarefa dedicada com `- _Executor: humano_` em `tasks.md` para executar `python scripts/harness/check_tamper.py --update` e selar `harness/baseline.json`.

### 5. Evolução da Skill `code-gardening`

- `plugin/skills/code-gardening/SKILL.md`:
  - Mantém frontmatter YAML idêntico e orçamento AAIF intacto (`<= 5.000` bytes LF, `<= 200` linhas, `0` arquivos `.py` na pasta da skill).
  - Adiciona no máximo `20` linhas referenciando o motor estrutural Fase 2A (`N0..N6`), o Orçamento Dual, os códigos `10`/`11` e o link relativo `./references/phase2-structural-blueprint.md`.
- `plugin/skills/code-gardening/references/phase2-structural-blueprint.md`:
  - Documenta de forma estruturada:
    1. Blueprint `N0..N8` por zona e fluxos de curto-circuito (`10`/`11`).
    2. Fórmulas e limites do Orçamento Dual (`L_move <= 350`, `L_churn <= 75`, `L_eff = L_churn + 0.10 * L_move <= 100`, `<= 6` arquivos).
    3. Catálogo dos `3` movimentos (`M1_EXTRACT_CLOSURE_ROUTER`, `M2_BREAK_CYCLE_DIP`, `M4_CONSOLIDATE_CLONES`) e seus pré-requisitos estáticos.
    4. Schemas JSON `LLM01`-safe (`entropy_report v2.0`, `debt_ledger v1.0`, `SurgicalTaskContract v1.0`).
    5. As `6` invariantes de blindagem cross-repo.
    6. Integração determinística da Fase 2B (`--ingest-sensor-report` com `py-code-hygiene`, `--emit-sensor-report` com `health_metrics.py`, `cooling_off_hours` e Draft PR auditável com `0` auto-merge).
    7. Os **`7` critérios binários céticos** do `code-reviewer` em N7:
       1. `BEHAVIORAL_EQUIVALENCE` (N6 verde e testes intocados — `0` tampering)
       2. `MONOTONIC_ENTROPY_DROP` (`metric_after < metric_before`)
       3. `DUAL_BUDGET_COMPLIANCE` (`L_move <= 350`, `L_churn <= 75`, `L_eff <= 100`, `<= 6` arquivos)
       4. `NO_NEW_SUPPRESSIONS` (`0` novos `# noqa`, `# type: ignore`, `skip` ou `cast` sem justificativa)
       5. `MOCK_ANCHOR_PRESERVATION` (todas as âncoras de `immutable_mock_anchors` preservadas)
       6. `CLOSURE_AND_SCOPE_SAFETY` (`0` vazamentos de `nonlocal` ou estado mutável capturado)
       7. `CROSS_REPO_CONTRACT_PARITY` (`0` bytes alterados em `frozen_paths`, OpenAPI canônico idêntico e superfície pública Python preservada).

## Tratamento de Erros

- Todos os scripts capturam exceções de entrada/schema/filesystem em erros tipados (`GardeningEntropyError`, `GardeningPlannerError`, `GardeningEquivalenceError`) e sanitizam mensagens removendo caracteres Unicode `Cc`/`Cf` e truncando a `200` caracteres (nunca expondo conteúdo bruto de código, segredos ou stack traces completos em JSON).
- Leitura anti-TOCTOU de todos os JSONs de entrada (`--ingest-sensor-report`, `--entropy-report`, `--ledger`, `--contract`, `--baseline`, `--active-prs-json`): abertura com `os.open(..., os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))`, validação de `stat.S_ISREG(st.st_mode)` e `st.st_size <= 1_048_576` antes do parse e `json.loads(..., object_pairs_hook=...)` rejeitando chaves duplicadas com código `2`.
- Escritas de arquivos JSON (`--output`, `--emit-sensor-report`, `--ledger`, `--contract-out`, `--baseline-out`) usam escrita atômica via arquivo temporário no mesmo diretório seguido de `os.replace`, garantindo ausência de arquivos parciais em caso de falha.
- Subprocessos (`git`, `wire_snapshot_cmd`, `runtime_snapshot.command`, runner de cobertura) são sempre executados com `shell=False`, lista `argv` explícita e `timeout` finito; `TimeoutExpired` encerra com código `2` (ou `1` em testes/snapshot) e mensagem sanitizada.

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Implementar `N0..N6` como três scripts `stdlib-only` em `harness/packs/python/scripts/` (`gardening_entropy.py`, `gardening_planner.py`, `gardening_equivalence.py`). | 2026-12-31 | Mantém zero dependências externas (`[project] dependencies = []`), custo `US$ 0,00` e alinhamento com os demais analisadores AST do pack `python`. | Usar `radon`/`coverage.py`/`pydeps` como dependências — descartada por quebrar o contrato `stdlib-only` do runtime do harness. |
| D2 | Separar códigos de saída de integridade em `10` (`EXIT_TEST_TAMPERING`) e `11` (`EXIT_CONTRACT_DRIFT`) com `allow_self_heal: false`, curto-circuitando N5. | 2026-12-31 | Impede que ciclos de Self-Heal tentem "corrigir" falhas editando testes ou contratos congelados, convertendo violações de integridade em aborto determinístico. | Usar código `1` genérico para todas as falhas — descartada porque misturaria falha recuperável de refatoração com adulteração de testes/contratos. |
| D3 | Adotar dual-backend de cobertura (`sys.monitoring` PEP 669 em `3.12+` e `sys.settrace` em `3.11`) com flag `--coverage-backend auto\|monitoring\|trace`. | 2026-12-31 | Garante compatibilidade plena com Python `>= 3.11` sem `pytest-cov` e permite testar ambos os caminhos deterministicamente na mesma CI. | Exigir Python `>= 3.12` ou `pytest-cov` — descartada por violar a matriz mínima Python `3.11` e o princípio `stdlib-only`. |
| D4 | Desacoplar o snapshot de runtime via `[gardening.runtime_snapshot]` (`argv` offline configurado pelo projeto) sem importar FastAPI ou Pydantic no harness. | 2026-12-31 | Preserva o harness agnóstico de framework em projetos Python puros enquanto oferece verificação de ordem de rotas, `exception_handlers` e `__pydantic_complete__` em APIs. | Importar FastAPI condicionalmente dentro de `gardening_equivalence.py` — descartada por acoplar o runtime do harness a frameworks específicos e risco de importação de código do projeto no processo do verificador. |
| D5 | Combinar `git diff --color-moved=blocks --color-moved-ws=allow-indentation-change` com prova AST normalizada para o Orçamento Dual em N4. | 2026-12-31 | Evita falsos positivos de linhas movidas quando um bloco é reescrito semanticamente, mantendo precisão estrutural no cálculo de `L_move`, `L_churn` e `L_eff`. | Confiar apenas em `git diff --numstat` ou apenas em `--color-moved` — descartada por permitir mascarar churn semântico como código movido. |
| D6 | Reservar `docs/adr/0017-code-gardening-wave2-structural-engine.md` e adiar bump de versão/`CHANGELOG.md`/catálogo para fora desta spec. | 2026-12-31 | Evita colisão com a fila anterior em arquivos-ímã (`CHANGELOG.md`, `0016`, `catalog.toml`) e mantém a selagem de `harness/baseline.json` sob executor humano (ADR-0009). | Atualizar `CHANGELOG.md` e `harness/baseline.json` automaticamente na mesma tarefa do agente — descartada por risco de conflito de merge e violação da separação de controles. |

## Segurança

Modelo de ameaças OWASP LLM, ASI e MCP aplicado aos motores `N0..N6`, à extensão de `config.py` e à skill `code-gardening`:

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| **LLM01** injeção de prompt indireta | Comentários, docstrings, mensagens de commit, nomes de arquivos ou relatórios de sensores externos lidos por N0/N1 e repassados ao contexto de N3/N7. | Schemas JSON fechados (`additionalProperties: false`) com `0` texto livre de commits/comentários/docstrings; caminhos validados contra `git ls-files` (sem `..`); rejeição *fail-closed* (exit `2`) de caracteres Unicode `Cc`/`Cf` e relatórios `> 1_048_576` bytes. | `tests/harness/test_gardening_entropy.py` (injeção `Cc`/`Cf`, path traversal, oversized report) e gate `untrusted`. |
| **LLM02** divulgação de informação sensível | Mensagens de erro, relatórios JSON ou logs vazando segredos, credenciais ou PII presentes em código ou ambiente. | Relatórios emitem apenas métricas numéricas, hashes SHA-256, nomes de módulos/símbolos e intervalos de linha; erros sanitizados sem ecoar valores de variáveis ou conteúdo de arquivos; `0` chamadas de rede e `0` links remotos (anti-EchoLeak). | `tests/harness/test_gardening_entropy.py`, `test_gardening_equivalence.py` e gate `secrets`. |
| **LLM05** saída do modelo como entrada não confiável | Edições produzidas por N3/N5 (ou agente externo) tentando adulterar testes, `frozen_paths`, contratos OpenAPI ou superfícies públicas Python. | Manifesto SHA-256 imutável em N4/N6 (`EXIT_TEST_TAMPERING = 10`, `EXIT_CONTRACT_DRIFT = 11`, `allow_self_heal: false`), Orçamento Dual com prova AST, diff OpenAPI canônico e paridade AST de `__all__`/assinaturas. | `tests/harness/test_gardening_equivalence.py` (tampering 1 byte, drift OpenAPI, quebra `__all__`, orçamento). |
| **LLM10** consumo ilimitado (*denial-of-wallet*) | Loops infinitos de Self-Heal em N5, subprocessos travados ou explosão de Draft PRs. | Ciclo anti-loop no DAG Mikado (`attempts == 2 -> QUARANTINED`), *Regressão = Novo Nó + Reversão Total*, disjuntor global (`< 5` Draft PRs), mutex `1` PR por pacote, `timeout` explícito em todo subprocesso e limite `1_048_576` bytes em sensor reports. | `tests/harness/test_gardening_planner.py` (quarentena, disjuntor `>= 5`, mutex) e `test_gardening_entropy.py` (limite `1 MiB`). |
| **ASI02** uso indevido de ferramentas e agência excessiva | Refatorações automáticas aplicando merge sem revisão ou cruzando fronteiras cross-repo. | `0` auto-merge (Draft PR + revisão humana obrigatória em N8), veto estático `BLOCKED_CROSS_REPO` em N1 com `cross-repo-handoff`, veto `symtable` (`nonlocal`/estado mutável) e âncoras `mock.patch` imutáveis. | `tests/harness/test_gardening_planner.py` e `tests/harness/test_code_gardening_skill.py`. |
| **ASI03** abuso de identidade e privilégio | Agente alterando `harness/baseline.json`, `scripts/harness/config.py` sem rastreabilidade ou executando shell arbitrário. | Extensão de `config.py` acompanhada de ADR `0017`; selagem de `harness/baseline.json` isolada em tarefa com `- _Executor: humano_`; todos os subprocessos executam com `shell=False` e `argv` em lista. | `check_controls.py`, `check_code_risks.py`, `validate_spec.py` e `tests/harness/test_config.py`. |
| **MCP03 / MCP09** envenenamento e Shadow MCP | Adição de servidores MCP não aprovados ou alteração de configuração MCP pela skill ou scripts. | Esta mudança não adiciona, altera nem consome servidores MCP (`0` arquivos de configuração MCP no plugin ou nos scripts). | `check_structure.py` e revisão de `git diff --stat`. |

**Considerado e não coberto:**
- **Execução de código arbitrário dentro de `wire_snapshot_cmd` ou `runtime_snapshot.command`:** esses comandos são definidos pelo mantenedor do projeto consumidor em `harness.toml` (arquivo versionado sob controle humano e revisão de PR). O motor mitiga injeção de shell executando estritamente `argv` em lista com `shell=False`, `timeout` explícito e limite de `1_048_576` bytes na saída JSON, mas não implementa sandbox de sistema operacional (como `seccomp`/container) para isolar código arbitrário configurado deliberadamente pelo próprio dono do repositório.
- **Clones AST Type-3 (MinHash LSH) e micro-mutação AST:** explicitamente fora de escopo nesta Fase 2A (reservados para a Fase 2B após consolidação de `M1`/`M2`/`M4`).

## Estratégia de Testes

Todos os testes vivem em `tests/harness/`, executam exclusivamente em diretórios temporários (`tmp_path`), sem rede real, sem leitura de relógio real (`--now-utc` / injeção de clock) e sem `sleep`, garantindo aprovação em `pytest`, `py-determinism` e `py-test-integrity`.

| Critério de Aceite | Tipo de teste | Arquivo e casos planejados | Observações |
| :--- | :--- | :--- | :--- |
| `1.1`, `1.2` | Unitário | `tests/harness/test_gardening_entropy.py`: `test_stdlib_only_imports`, `test_coco_counts_closure_factory_nesting`, `test_bumpy_roads_detects_two_deep_blocks` | AST de fixtures sintéticas em `tmp_path`. |
| `1.3` | Unitário | `tests/harness/test_gardening_entropy.py`: `test_tarjan_scc_and_martin_instability`, `test_masked_scc_edge_flag_for_lazy_import` | Grafo `G_top` acíclico vs. `G_full` cíclico com `SM_MASKED_SCC_EDGE`. |
| `1.4` | Unitário | `tests/harness/test_gardening_entropy.py`: `test_ast_type2_clones_normalized_ge_25_nodes`, `test_ast_type2_clones_ignores_small_subtrees` | Identificadores e literais distintos com mesma estrutura `>= 25` nós. |
| `1.5` | Unitário / Integração local | `tests/harness/test_gardening_entropy.py`: `test_type_escapes_and_hotspot_git_churn`, `test_hotspot_offline_fallback_without_git` | Repositório git sintético em `tmp_path` e diretório sem `.git`. |
| `1.6` | Unitário (Segurança) | `tests/harness/test_gardening_entropy.py`: `test_json_schema_v2_rejects_cc_cf_unicode`, `test_rejects_path_traversal_and_no_free_text` | Verifica código de saída `2` e ausência de docstrings/commits no JSON. |
| `1.7`, `1.8` | Integração local | `tests/harness/test_gardening_entropy.py`: `test_emit_sensor_report_compatible_with_health_metrics`, `test_ingest_sensor_report_valid_and_rejects_oversized` | Valida interoperabilidade real com `health_metrics.py --sensor-report` e rejeição `> 1 MiB` (exit `2`). |
| `2.1`, `2.2` | Unitário | `tests/harness/test_gardening_planner.py`: `test_mikado_regression_creates_prereq_and_quarantines_at_two_attempts`, `test_planner_invalid_input_exits_2` | Ledger `.gardening/debt_ledger.json` em `tmp_path`. |
| `2.3` | Unitário | `tests/harness/test_gardening_planner.py`: `test_cooling_off_72h_and_override_zero`, `test_active_prs_14d_mutex_per_package_and_global_breaker_5` | Usa `--now-utc` determinístico e `--active-prs-json` sintético. |
| `2.4` | Unitário | `tests/harness/test_gardening_planner.py`: `test_mock_target_scanner_detects_patch_and_monkeypatch_anchors` | Cobre `mock.patch`, `unittest.mock.patch` e `monkeypatch.setattr`. |
| `2.5` | Unitário | `tests/harness/test_gardening_planner.py`: `test_symtable_vetoes_nonlocal_and_mutable_closure_state` | Verifica veto registrado no ledger sem emitir contrato. |
| `2.6` | Unitário | `tests/harness/test_gardening_planner.py`: `test_scc_optimal_cut_edge_and_contract_schema` | Verifica menor `fan-in + fan-out`, desempate lexicográfico e movimentos `M1`/`M2`/`M4`. |
| `3.1`, `3.2` | Unitário (Segurança) | `tests/harness/test_gardening_equivalence.py`: `test_test_tampering_1_byte_exits_10_no_self_heal`, `test_config_tampering_exits_10` | Verifica `EXIT_TEST_TAMPERING = 10` e `allow_self_heal: false`. |
| `3.3` | Unitário / Integração local | `tests/harness/test_gardening_equivalence.py`: `test_coverage_backend_monitoring_and_trace_fallback`, `test_coverage_below_85_fails_n2` | Valida `--coverage-backend trace` (e `monitoring` quando `sys.version_info >= (3, 12)` com simulação de fallback para `3.11`). |
| `3.4` | Integração local | `tests/harness/test_gardening_equivalence.py`: `test_dual_budget_passes_within_limits`, `test_dual_budget_fails_move_churn_eff_or_files` | Repositório git sintético em `tmp_path` testando `L_move`, `L_churn`, `L_eff` e `<= 6` arquivos. |
| `3.5` | Unitário / Integração local | `tests/harness/test_gardening_equivalence.py`: `test_runtime_snapshot_route_order_inversion_fails_n6`, `test_runtime_snapshot_monotonic_metric_drop` | Comando offline sintético em Python retornando JSON de rotas/handlers/models sem FastAPI. |
| `4.1` | Unitário | `tests/harness/test_config.py`: `test_gardening_cross_repo_and_runtime_snapshot_defaults`, `test_gardening_cross_repo_rejects_unknown_keys_and_bad_globs` | Valida defaults de `frozen_paths` e rejeição *fail-closed* de chaves inválidas. |
| `4.2`, `4.4`, `4.5` | Unitário (Segurança) | `tests/harness/test_gardening_equivalence.py`: `test_frozen_paths_1_byte_exits_11`, `test_openapi_operation_id_or_schema_drift_exits_11`, `test_public_python_all_or_reexport_signature_break_exits_11` | Verifica `EXIT_CONTRACT_DRIFT = 11` e `allow_self_heal: false` nos três vetores. |
| `4.3` | Unitário | `tests/harness/test_gardening_planner.py`: `test_planner_blocks_cross_repo_frozen_path_with_handoff` | Verifica estado `BLOCKED_CROSS_REPO` no ledger e ausência de contrato. |
| `4.6`, `5.1..5.3` | Unitário / Estrutural | `tests/harness/test_code_gardening_skill.py`: `test_skill_aaif_budget_preserved`, `test_phase2_structural_blueprint_sections_and_7_criteria`, `test_skill_zero_leak_terms_and_zero_py_files` | Mantém 100% dos testes existentes passando sem afrouxar asserções. |
| `6.1..6.3` | Estrutural / Regressão | Verificação de `docs/adr/0017-code-gardening-wave2-structural-engine.md`, `validate_spec.py`, `py-determinism`, `py-test-integrity`, `check_structure.py` e `repo-oss-hygiene` | Garante conformidade integral antes da revisão independente. |
