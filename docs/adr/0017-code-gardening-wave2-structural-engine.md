# ADR-0017: Motor Estrutural de Code Gardening (Wave 2 — Fase 2A)

- Date: 2026-12-31
- Status: Accepted

## Context

A evolução da skill `code-gardening` para a Wave 2 exige transformar diagnósticos pontuais de higiene em um pipeline determinístico de refatoração estrutural (**Fase 2A**, nós `N0..N6`), já preparado para acoplar a coleta unificada da **Fase 2B** (ingestão de relatórios de sensores como `py-code-hygiene`, emissão para `health_metrics.py`, cadência `cooling_off_hours` e Draft PR auditável sem *auto-merge*).

O cenário do repositório impõe restrições estritas:

- **Runtime `stdlib-only` em Python `>= 3.11`:** scripts executados em `harness/packs/python/scripts/` e `scripts/harness/` não podem adicionar dependências externas (`[project] dependencies = []`), acessar rede nem invocar LLMs (`US$ 0,00` nos nós `N0..N6`).
- **Prevenção de adulteração e *contract drift*:** ciclos automatizados de *Self-Heal* (`N5`) não podem mascarar falhas editando testes, configurações de toolchain, contratos congelados (`frozen_paths`), schemas OpenAPI ou superfícies públicas Python.
- **Agnosticismo de framework:** o motor não deve importar FastAPI, Pydantic ou qualquer biblioteca de aplicação no processo do verificador.
- **Separação de arquivos-ímã e controles:** a numeração `0017` é reservada para evitar colisão com a fila anterior (`0016`, `CHANGELOG.md`, bump de versão e catálogo público). Como `scripts/harness/config.py` integra o perímetro anti-tamper (`harness/baseline.json`), sua extensão exige registro formal em ADR (`ASI03`) e selagem humana posterior da baseline (`ADR-0009`).

## Decision

Adotar um motor estrutural determinístico em três scripts `100% stdlib-only` (`N0..N6`), códigos de saída dedicados para violações de integridade, dual-backend de cobertura compatível com Python `3.11+`, snapshot de runtime opt-in desacoplado, seis invariantes de blindagem cross-repo e extensão controlada de `scripts/harness/config.py`.

1. **Três motores `100% stdlib-only` (`N0..N6`) em `harness/packs/python/scripts/`:**
   - **`gardening_entropy.py` (N0 — Zona 0):** calcula Complexidade Cognitiva (*CoCo*) com penalidade de aninhamento em *closures*/*factories*, detecta *Bumpy Roads* (`>= 2` blocos com profundidade `>= 2`), constrói o grafo duplo `G_top`/`G_full`, executa Tarjan SCC, calcula a Instabilidade de Martin (`I = Ce / (Ca + Ce)`, `0.0` se `Ca + Ce == 0`), sinaliza `SM_MASKED_SCC_EDGE`, detecta clones AST Type-2 normalizados (`>= 25` nós), contabiliza escapes de tipagem (`Any`, `cast`, `# type: ignore`, `# type-escape:`) e calcula `hotspot_score = entropia * churn_180d` (com fallback determinístico `git_history_available = false` sem `.git`). Emite JSON `v2.0` fechado (`LLM01`-safe, zero texto livre de commits/comentários/docstrings), `--emit-sensor-report` compatível com `scripts/harness/health_metrics.py --sensor-report` e `--ingest-sensor-report` (repetível, `<= 1_048_576` bytes).
   - **`gardening_planner.py` (N1 — Zona 1):** mantém o DAG Mikado em `.gardening/debt_ledger.json` (checagem DFS de aciclicidade, regra *Regressão = Novo Nó + Reversão Total* na 1ª falha e `QUARANTINED` automático quando `attempts == 2`), aplica o radar anti-conflito (`cooling_off_hours` padrão `72`, override `0`, janela de `14` dias de branches/PRs ativos, mutex de `1` Draft PR por pacote e disjuntor global `< 5` Draft PRs), executa *AST Mock-Target Scanner* em `tests/**` (`mock.patch`, `unittest.mock.patch`, `monkeypatch.setattr`), aplica veto via `symtable` para `nonlocal` e estado mutável capturado em *closure*, escolhe a aresta de corte SCC de menor `fan-in + fan-out` (desempate lexicográfico), aplica veto preventivo `BLOCKED_CROSS_REPO` com `cross-repo-handoff` e emite `SurgicalTaskContract.json` (`M1_EXTRACT_CLOSURE_ROUTER`, `M2_BREAK_CYCLE_DIP` ou `M4_CONSOLIDATE_CLONES`).
   - **`gardening_equivalence.py` (N2, N4 e N6 — Zona 2):** em `baseline` (N2) grava manifestos SHA-256 de testes/configs e `frozen_paths`, valida cobertura `>= 85%` e captura snapshots OpenAPI/AST/runtime; em `check-budget` (N4) revalida manifestos e aplica o Orçamento Dual combinando `git diff --color=always --color-moved=blocks --color-moved-ws=allow-indentation-change` (cores ANSI explícitas e `--name-only -z`, rejeitando `--base-ref` iniciado por `-`) com prova AST normalizada (`L_move <= 350`, `L_churn <= 75`, `L_eff = L_churn + 0.10 * L_move <= 100` e `<= 6` arquivos); em `verify` (N6) revalida manifestos, diff OpenAPI/JSON Schema canônico, paridade AST pública Python, snapshot de runtime opt-in e queda monotônica estrita (`metric_after < metric_before`).
   - **Fronteira de I/O e subprocessos:** todos os JSONs de entrada usam leitura anti-TOCTOU (`os.open` com `O_NOFOLLOW`, `stat.S_ISREG`, teto `1_048_576` bytes e `object_pairs_hook` rejeitando chaves duplicadas), caminhos relativos POSIX validados (sem `..`), rejeição de caracteres Unicode `Cc`/`Cf`, escrita atômica via arquivo temporário + `os.replace`, e subprocessos com `shell=False`, lista `argv` e `timeout` finito.

2. **Códigos de saída dedicados (`10` e `11`) com `allow_self_heal: false`:**
   - `0` (`EXIT_OK`): conclusão válida (ou N1 sem alvo elegível / `BLOCKED_CROSS_REPO` registrado no ledger).
   - `1` (`EXIT_CHECK_FAILED`): único código recuperável por `N5` (máximo `2` tentativas) — cobertura `< 85%` em N2, violação do Orçamento Dual em N4, regressão funcional/runtime ou métrica não-monotônica em N6.
   - `2` (`EXIT_INVALID_INPUT`): erro *fail-closed* de CLI, esquema, Unicode `Cc`/`Cf`, traversal, JSON duplicado, `--base-ref` iniciado por `-` ou relatório `> 1_048_576` bytes.
   - `10` (`EXIT_TEST_TAMPERING`): divergência `>= 1` byte, adição ou remoção em `tests/**`, `pyproject.toml`, `ruff.toml`, `pyrightconfig.json` ou `tsconfig*.json`. Curto-circuita `N5` (`allow_self_heal: false`) com reversão total imediata.
   - `11` (`EXIT_CONTRACT_DRIFT`): divergência `>= 1` byte em `frozen_paths`, drift OpenAPI/JSON Schema canônico ou quebra de superfície pública Python (`__all__`/assinaturas). Curto-circuita `N5` (`allow_self_heal: false`) com reversão total e escalonamento `BLOCKED_CROSS_REPO`.

3. **Dual-backend de cobertura em `N2` (`>= 85%`, sem `pytest-cov`):**
   - Expor `--coverage-backend auto|monitoring|trace`: em `auto`, seleciona `sys.monitoring` (PEP 669, evento `LINE`) quando `sys.version_info >= (3, 12)` e faz fallback determinístico para `sys.settrace` em Python `3.11` (forçar `monitoring` em `3.11` falha com código `2`).
   - A coleta injeta um bootstrap `sitecustomize` temporário `stdlib-only` e remove o diretório temporário em bloco `finally`.

4. **Desacoplamento do runtime snapshot via `[gardening.runtime_snapshot]`:**
   - Recurso opt-in (`enabled = false` por padrão), sem qualquer importação de FastAPI ou Pydantic em `kuara`.
   - Quando habilitado, executa `command` (`argv` em lista, `shell=False`, `timeout_seconds` de `1..300`, padrão `30`) em modo offline e valida esquema fechado exigindo igualdade exata de ordem em `routes`, chaves em `exception_handlers` e flags `__pydantic_complete__` em `pydantic_models`.

5. **Extensão controlada de `scripts/harness/config.py`:**
   - Adicionar `DEFAULT_FROZEN_PATHS`, `GARDENING_CROSS_REPO_KEYS`, `GARDENING_RUNTIME_SNAPSHOT_KEYS`, `PYTHON_MODULE_RE` e duas dataclasses congeladas (`slots=True`):
     - `GardeningCrossRepoSettings`: `frozen_paths` (padrão `contracts/**`, `schemas/**`, `openapi*.json`, `openapi*.yaml`, `proto/**`, `*.schema.json`, `*.sha256`), `public_export_modules: tuple[str, ...] = ()` e `wire_snapshot_cmd: tuple[str, ...] = ()`.
     - `GardeningRuntimeSnapshotSettings`: `enabled: bool = False`, `command: tuple[str, ...] = ()` e `timeout_seconds: int = 30`.
   - Estender `_parse_gardening` para rejeitar de forma *fail-closed* (`ConfigError`) chaves desconhecidas, globs inválidos (`..` ou caracteres de controle), módulos fora de `PYTHON_MODULE_RE`, `enabled = true` sem `command` e `timeout_seconds` fora de `1..300`.

6. **Seis invariantes obrigatórias de blindagem cross-repo:**
   1. Configuração declarativa validada em `[gardening.cross_repo]`.
   2. Imutabilidade SHA-256 byte-a-byte de `frozen_paths` (incluindo `.yaml`) -> `EXIT_CONTRACT_DRIFT = 11` (`allow_self_heal: false`).
   3. Veto preventivo em N1 registrando `BLOCKED_CROSS_REPO` em `.gardening/debt_ledger.json` com `cross-repo-handoff` e sem emitir contrato.
   4. Igualdade canônica OpenAPI / JSON Schema (`json.dumps(..., sort_keys=True)`) sobre `.json` em `frozen_paths` e saída offline de `wire_snapshot_cmd` (`paths`, `methods`, `operationId`, `$defs`/`components.schemas`, `required`, `enum`, status HTTP e `headers`) -> `EXIT_CONTRACT_DRIFT = 11`.
   5. Paridade AST de superfície pública Python (`__all__` ou símbolos sem prefixo `_` e assinaturas, inclusive re-exportações) em `public_export_modules` e `__init__.py` tocados -> `EXIT_CONTRACT_DRIFT = 11`.
   6. 7º critério binário cético `CROSS_REPO_CONTRACT_PARITY` exigido pelo `code-reviewer` em N7 (documentado em `plugin/skills/code-gardening/references/phase2-structural-blueprint.md`).

7. **Encaixe da Fase 2B e evolução enxuta da skill `code-gardening`:**
   - `plugin/skills/code-gardening/SKILL.md` permanece dentro do orçamento AAIF (`<= 5.000` bytes LF, `<= 200` linhas, `0` arquivos `.py`, acréscimo de no máximo `20` linhas) e aponta para `./references/phase2-structural-blueprint.md`, que centraliza o blueprint `N0..N8`, o Orçamento Dual, os `3` movimentos, os schemas `LLM01`-safe, as `6` invariantes, os ganchos da Fase 2B (`--ingest-sensor-report`, `--emit-sensor-report`, `cooling_off_hours`, Draft PR com `0` *auto-merge*) e os `7` critérios binários céticos de N7.

8. **Impacto sobre controles do harness e selagem humana (`ASI03` / `ADR-0009`):**
   - `scripts/harness/config.py` é arquivo monitorado por `harness/baseline.json`; sua modificação é estritamente aditiva nas subseções opcionais de `[gardening]` e justificada por este ADR.
   - A atualização do digest SHA-256 em `harness/baseline.json` via `python scripts/harness/check_tamper.py --update` permanece **isolada em tarefa de executor humano** (`- _Executor: humano_`), seguida da execução de `verify.py` completo.
   - `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json` permanecem inalterados.

## Consequences

### Positivas

- Coleta de entropia, planejamento Mikado, verificação de cobertura e prova de equivalência operam offline a `US$ 0,00`, sem dependências externas em Python `3.11+`.
- Separação rígida entre falha recuperável (`1`) e violação de integridade (`10`/`11`) elimina ciclos de *Self-Heal* que tentam adulterar testes ou contratos congelados.
- Proteção cross-repo em múltiplas camadas (N1 preventivo, N4/N6 determinísticos e N7 independente) reduz o risco de quebra silenciosa em consumidores externos.
- Interfaces `--ingest-sensor-report` e `--emit-sensor-report` viabilizam a integração direta da Fase 2B com `py-code-hygiene` e `health_metrics.py` sem reescrever os motores `N0..N6`.
- A skill `code-gardening` preserva o orçamento AAIF e mantém carregamento enxuto por divulgação progressiva (`references/phase2-structural-blueprint.md`).

### Negativas

- A alteração em `scripts/harness/config.py` provoca divergência esperada em `check_tamper.py` até que o mantenedor humano execute `check_tamper.py --update` e sele `harness/baseline.json`.
- A ausência de PyYAML impede diff semântico em arquivos `.yaml` de `frozen_paths`; eles ficam protegidos por imutabilidade SHA-256 byte-a-byte (qualquer reformatação dispara código `11`).
- Comandos declarados pelo projeto em `wire_snapshot_cmd` e `runtime_snapshot.command` executam fora de sandbox de sistema operacional, mitigados apenas por `argv` em lista (`shell=False`), `timeout` e limite de saída (`1_048_576` bytes).
- A medição de cobertura via `sys.settrace` em Python `3.11` tem overhead maior do que `sys.monitoring` em Python `3.12+`, aceito para preservar a matriz mínima `3.11`.

### Alternativas consideradas e descartadas

- **Adotar `radon`, `coverage.py`, `pydeps` ou `PyYAML`:** descartada por violar o contrato `stdlib-only` do runtime do harness (`[project] dependencies = []`).
- **Usar código de saída `1` genérico para todas as falhas:** descartada porque impediria o pipeline de distinguir falha recuperável de refatoração de adulteração de testes ou *contract drift*.
- **Exigir Python `>= 3.12` ou `pytest-cov`:** descartada por quebrar compatibilidade com Python `3.11` e exigir dependência externa.
- **Importar FastAPI ou Pydantic condicionalmente em `gardening_equivalence.py`:** descartada por acoplar o harness a frameworks específicos e executar código do projeto no processo do verificador.
- **Medir Orçamento Dual apenas com `git diff --numstat` ou apenas com `--color-moved`:** descartada por permitir mascarar reescritas semânticas como código movido.
- **Atualizar `CHANGELOG.md`, versão, catálogo público e `harness/baseline.json` automaticamente na mesma tarefa de agente:** descartada por risco de conflito em arquivos-ímã e violação da separação de controles (`ADR-0009`).
- **Incluir clones AST Type-3 (MinHash LSH), micro-mutação AST e movimentos `M3`/`M5` nesta entrega:** adiados para a Fase 2B após consolidação operacional de `M1`, `M2` e `M4`.

### Conformidade OWASP LLM/ASI/MCP

| Ameaça | Controle aplicado |
| :--- | :--- |
| **LLM01** (injeção indireta) | Schemas JSON fechados sem texto livre de commits/comentários/docstrings, caminhos validados sem `..`, rejeição *fail-closed* (exit `2`) de Unicode `Cc`/`Cf` e teto `1_048_576` bytes. |
| **LLM02** (divulgação sensível) | Emissão restrita a métricas, hashes SHA-256, nomes de símbolos e linhas; erros sanitizados; zero chamadas de rede e zero referências remotas. |
| **LLM05** (saída de modelo não confiável) | Manifestos SHA-256 em N4/N6 (`10`/`11`, `allow_self_heal: false`), Orçamento Dual com prova AST, diff OpenAPI canônico e paridade AST pública. |
| **LLM10** (consumo ilimitado) | Quarentena em `attempts == 2`, disjuntor global `< 5` Draft PRs, mutex `1` PR/pacote, `timeout` em subprocessos e limite `1_048_576` bytes em relatórios. |
| **ASI02** (agência excessiva) | Draft PR com revisão humana obrigatória (`0` *auto-merge*), veto `BLOCKED_CROSS_REPO`, veto `symtable` e preservação de âncoras `mock.patch`. |
| **ASI03** (abuso de privilégio) | Extensão de `config.py` documentada neste ADR; selagem de `harness/baseline.json` restrita a executor humano; `shell=False` com `argv` em lista. |
| **MCP03 / MCP09** (envenenamento / Shadow MCP) | Nenhum servidor ou arquivo de configuração MCP é criado, modificado ou consumido. |
