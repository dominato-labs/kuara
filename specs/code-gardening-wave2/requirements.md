# Requisitos: Motor Estrutural de Code Gardening (Wave 2 — Fase 2A)

## Introdução

Esta especificação define o motor estrutural determinístico da Fase 2A de Code Gardening (`N0..N6`), a blindagem de contratos cross-repo (6 invariantes), a evolução da skill `code-gardening` e a cobertura de testes determinísticos offline no repositório `kuara`. Os três scripts do motor rodam `100%` com biblioteca padrão do Python `>= 3.11` (`stdlib-only`), a custo `US$ 0,00`, com contratos JSON fechados resistentes a injeção de prompt (`LLM01`), preparando o encaixe limpo da coleta unificada da Fase 2B sem acoplar o harness a frameworks específicos.

## Glossário

- **CoCo (Complexidade Cognitiva)**: métrica determinística calculada sobre a AST Python que soma incrementos estruturais de fluxo de controle e penalidades de profundidade de aninhamento, incluindo aninhamento em *closures* de funções fábrica (*factories*).
- **Bumpy Road**: função que contém `>= 2` blocos aninhados distintos de profundidade `>= 2` separados por trechos de menor profundidade no mesmo corpo.
- **Grafo Duplo (`G_top` vs. `G_full`)**: par de grafos direcionados de imports internos do repositório, onde `G_top` considera apenas imports no nível de módulo e `G_full` inclui imports locais ou tardios dentro de funções, métodos ou condicionais.
- **SCC (Componente Fortemente Conectado)**: subgrafo maximal de `>= 2` módulos mutuamente alcançáveis calculado pelo algoritmo de Tarjan.
- **`SM_MASKED_SCC_EDGE`**: sinalização emitida quando uma aresta presente em `G_full` e ausente em `G_top` fecha ou participa de um SCC, indicando dependência circular mascarada por import tardio.
- **Clone AST Type-2**: par de subárvores AST com `>= 25` nós estruturais cujas representações normalizadas (substituindo nomes de identificadores e valores literais por marcadores canônicos) geram o mesmo hash SHA-256.
- **Orçamento Dual**: conjunto de limites quantitativos de edição em refatoração estrutural que separa linhas movidas com equivalência AST (`L_move <= 350`) de linhas efetivamente alteradas (`L_churn <= 75`), impondo `L_eff = L_churn + 0.10 * L_move <= 100` e no máximo `6` arquivos tocados.
- **DAG Mikado (`.gardening/debt_ledger.json`)**: grafo acíclico direcionado de dívidas estruturais com registro de tentativas, quarentena automática após `2` falhas e regra *Regressão = Novo Nó + Reversão Total*.
- **`EXIT_TEST_TAMPERING` (código `10`)**: código de saída dedicado emitido ao detectar alteração de `>= 1` byte em arquivos de teste ou configuração protegida entre os nós N2 e N4/N6.
- **`EXIT_CONTRACT_DRIFT` (código `11`)**: código de saída dedicado emitido ao detectar alteração de `>= 1` byte em `frozen_paths`, divergência de OpenAPI/Schema canônico ou quebra de superfície pública Python entre N2 e N4/N6.

## Requisitos

### Requisito 1: Motor de Entropia Estrutural (`gardening_entropy.py`, Nó N0 — Zona 0)

**História:** Como mantenedor de um projeto Python, quero medir entropia estrutural, acoplamento cíclico, clones AST e hotspots de churn a custo `US$ 0,00` e sem dependências externas, para priorizar refatorações estruturais com dados verificáveis e saída segura contra `LLM01`.

#### Critérios de Aceite

1. ENQUANTO executado em Python `>= 3.11`, o script `harness/packs/python/scripts/gardening_entropy.py` DEVE operar exclusivamente com módulos da biblioteca padrão (`stdlib-only`), sem chamadas de rede e sem invocar modelos de linguagem (`US$ 0,00`).
2. QUANDO analisar arquivos `.py` do repositório, o motor DEVE calcular para cada função a Complexidade Cognitiva (*CoCo*) somando penalidades de aninhamento em *closures* de funções fábrica (*factories*) e DEVE sinalizar *Bumpy Roads* sempre que uma mesma função apresentar `>= 2` blocos aninhados distintos de profundidade `>= 2`.
3. QUANDO construir o grafo de dependências internas, o motor DEVE gerar tanto `G_top` (imports top-level) quanto `G_full` (todos os imports), executar o algoritmo de Tarjan sobre ambos para listar todos os SCCs de tamanho `>= 2`, calcular a Instabilidade de Martin `I = Ce / (Ca + Ce)` (com `I = 0.0` quando `Ca + Ce == 0`) para cada módulo e emitir a sinalização `SM_MASKED_SCC_EDGE` para cada aresta presente em `G_full` e ausente em `G_top` que integre um SCC.
4. QUANDO inspecionar subárvores AST do escopo de produção, o motor DEVE detectar clones AST Type-2 normalizando identificadores e literais e reportando todo grupo de `>= 2` ocorrências com `>= 25` nós AST idênticos após normalização.
5. QUANDO calcular métricas de escape de tipagem e hotspot de histórico, o motor DEVE contabilizar ocorrências de `Any`, `cast`, `# type: ignore` e `# type-escape:` por arquivo e DEVE calcular `hotspot_score = entropia * churn_180d` usando `git log` determinístico nos últimos `180` dias, aplicando fallback determinístico (`churn_180d = 0`, `git_history_available = false`) sem falha quando o diretório não possuir histórico Git.
6. QUANDO emitir o relatório JSON principal, o motor DEVE produzir um objeto com esquema fechado (`additionalProperties: false`), com `0` texto livre proveniente de mensagens de commit, comentários ou docstrings, validando todos os caminhos relativos contra `git ls-files` (rejeitando `..` e caminhos fora da raiz do repositório) e rejeitando com código de saída `2` qualquer campo que contenha caracteres Unicode de controle das categorias `Cc` ou `Cf`.
7. ONDE a flag `--emit-sensor-report <path>` for fornecida, o motor DEVE gravar um arquivo JSON compatível com o contrato `--sensor-report` de `scripts/harness/health_metrics.py` contendo exclusivamente as chaves `{"source": "gardening-entropy", "by_rule": {...}, "exceptions": <int>}` e sair com código `0`.
8. ONDE a flag `--ingest-sensor-report <path>` for fornecida uma ou mais vezes (por exemplo, com a saída de `py-code-hygiene`), o motor DEVE validar o esquema fechado `{"source", "by_rule", "exceptions"}`, incorporar as contagens agregadas na triagem unificada de entropia sem LLM e encerrar com código `2` caso o arquivo exceda `1_048_576` bytes ou viole o esquema.

### Requisito 2: Motor de Planejamento Mikado (`gardening_planner.py`, Nó N1 — Zona 1)

**História:** Como mantenedor que opera refatorações estruturais incrementais, quero selecionar automaticamente o próximo alvo elegível via DAG Mikado com proteções anti-conflito e veto estático de riscos, para emitir contratos cirúrgicos de tarefa a `US$ 0,00` sem gerar conflitos de merge nem quebrar mocks ou closures.

#### Critérios de Aceite

1. ENQUANTO executado em Python `>= 3.11`, o script `harness/packs/python/scripts/gardening_planner.py` DEVE operar exclusivamente com biblioteca padrão (`stdlib-only`), a custo `US$ 0,00`, retornando código `0` ao emitir contrato ou concluir sem alvo elegível e código `2` diante de entrada ou esquema inválido.
2. QUANDO ler ou atualizar `.gardening/debt_ledger.json`, o planejador DEVE manter um DAG Mikado persistente onde cada regressão registrada aplica a regra *Regressão = Novo Nó + Reversão Total* (criando nó pré-requisito e marcando reversão do nó atual), coloca o nó em estado `QUARANTINED` automaticamente quando `attempts == 2` e regenera contratos limpos sem acionar rebase por LLM.
3. QUANDO aplicar o radar anti-conflito antes de selecionar um alvo, o planejador DEVE excluir arquivos modificados dentro da janela configurável `cooling_off_hours` (padrão `>= 72` horas, com override explícito via `--cooling-off-hours 0` para execuções manuais), excluir arquivos tocados em branches ou PRs ativos nos últimos `14` dias, impor mutex de no máximo `1` Draft PR aberto por pacote de domínio e respeitar o disjuntor global bloqueando novas seleções quando o total de Draft PRs abertos for `>= 5`.
4. QUANDO inspecionar o diretório `tests/**` com o *AST Mock-Target Scanner*, o planejador DEVE detectar chamadas a `mock.patch`, `unittest.mock.patch` e `monkeypatch.setattr` cujos alvos literais referenciem símbolos do módulo candidato e DEVE incluir todas as âncoras encontradas como restrições imutáveis no contrato ou vetar a movimentação quando o símbolo não puder ser preservado por re-exportação.
5. QUANDO avaliar funções candidatas à extração usando `symtable`, o planejador DEVE vetar automaticamente qualquer bloco que contenha variáveis `nonlocal` ou estado mutável capturado por *closure*, registrando o motivo estruturado no ledger sem gerar contrato para esse bloco.
6. QUANDO selecionar o próximo alvo de um SCC, o planejador DEVE escolher deterministicamente a aresta de corte de menor fan-in/fan-out acumulado (com desempate lexicográfico por caminho de módulo) e DEVE emitir `SurgicalTaskContract.json` com esquema fechado `LLM01`-safe (`additionalProperties: false`), fatia de contexto restrita aos arquivos e intervalos de linha do alvo e exatamente um movimento dentre `M1_EXTRACT_CLOSURE_ROUTER`, `M2_BREAK_CYCLE_DIP` ou `M4_CONSOLIDATE_CLONES`.

### Requisito 3: Motor de Equivalência e Orçamento Dual (`gardening_equivalence.py`, Nós N2, N4 e N6)

**História:** Como mantenedor responsável pela segurança comportamental das refatorações, quero provar de forma determinística que testes e configurações permaneceram intocados, que o bloco alterado possui cobertura mínima e que o diff respeita o Orçamento Dual e o snapshot de runtime, para impedir regressões silenciosas antes da revisão.

#### Critérios de Aceite

1. ENQUANTO executado em Python `>= 3.11`, o script `harness/packs/python/scripts/gardening_equivalence.py` DEVE operar exclusivamente com biblioteca padrão (`stdlib-only`), a custo `US$ 0,00`, sem exigir `pytest-cov` ou dependências externas de cobertura.
2. QUANDO gravar o manifesto de baseline no nó N2 e validá-lo nos nós N4 e N6, o motor DEVE calcular e comparar o digest `SHA-256` de todos os arquivos correspondentes a `tests/**`, `pyproject.toml`, `ruff.toml`, `pyrightconfig.json` e `tsconfig*.json`; SE `>= 1` byte diferir ou qualquer arquivo protegido for adicionado ou removido, ENTÃO o motor DEVE encerrar imediatamente com código de saída `10` (`EXIT_TEST_TAMPERING`) e sinalizar `allow_self_heal: false` para impedir a execução do nó N5.
3. QUANDO medir a cobertura de linhas executadas do bloco-alvo em N2, o motor DEVE exigir cobertura `>= 85%` (falhando a elegibilidade caso contrário), utilizando `sys.monitoring` (PEP 669) em Python `>= 3.12` e fallback determinístico via `sys.settrace` ou `trace` em Python `3.11`, e DEVE expor a flag `--coverage-backend auto|monitoring|trace` para permitir validação determinística de ambos os backends.
4. QUANDO avaliar o diff no nó N4 (Orçamento Dual), o motor DEVE combinar prova de linhas movidas por hash AST normalizado com a saída de `git diff --color-moved=blocks --color-moved-ws=allow-indentation-change` e DEVE aprovar somente quando `L_move <= 350`, `L_churn <= 75`, `L_eff = L_churn + 0.10 * L_move <= 100` e o total de arquivos modificados for `<= 6`, encerrando com código `1` caso qualquer limite seja excedido.
5. ONDE `[gardening.runtime_snapshot]` estiver habilitado em `harness.toml` (ou auto-detectado por configuração declarada, sem importar ou acoplar `kuara` a FastAPI em projetos Python puros), o motor DEVE comparar o snapshot de runtime entre N2 e N6 exigindo igualdade ordenada de `[(r.path, sorted(r.methods)) for r in app.routes]`, igualdade de chaves de `app.exception_handlers`, igualdade de `__pydantic_complete__` em todos os modelos registrados e queda monotônica estrita (`metric_after < metric_before`) da métrica-alvo definida no contrato.

### Requisito 4: Blindagem Cross-Repo (6 Invariantes Obrigatórias)

**História:** Como mantenedor de repositórios que produzem ou consomem contratos compartilhados, quero impedir que refatorações de jardinagem alterem schemas, rotas OpenAPI ou superfícies públicas Python, para evitar quebras silenciosas em consumidores externos.

#### Critérios de Aceite

1. QUANDO `scripts/harness/config.py` carregar `harness.toml`, o carregador DEVE aceitar e validar as subseções opcionais `[gardening.cross_repo]` (com chaves `frozen_paths`, `public_export_modules` e `wire_snapshot_cmd`, usando como padrão para `frozen_paths` a lista `contracts/**`, `schemas/**`, `openapi*.json`, `openapi*.yaml`, `proto/**`, `*.schema.json` e `*.sha256`) e `[gardening.runtime_snapshot]`, rejeitando chaves desconhecidas com erro de configuração.
2. QUANDO `gardening_equivalence.py` comparar o manifesto SHA-256 de `frozen_paths` entre N2 e N4/N6, SE `>= 1` byte for alterado, adicionado ou removido em qualquer caminho de `frozen_paths`, ENTÃO o motor DEVE abortar imediatamente com código de saída `11` (`EXIT_CONTRACT_DRIFT`) e sinalizar `allow_self_heal: false`.
3. QUANDO `gardening_planner.py` (N1) avaliar um alvo cuja fatia ou movimento toque qualquer caminho em `frozen_paths` ou uma fronteira pública/wire protegida sem preservação garantida, o planejador DEVE recusar o alvo a `US$ 0,00`, registrar o estado `BLOCKED_CROSS_REPO` em `.gardening/debt_ledger.json` com indicação de escalonamento humano (`cross-repo-handoff`) e não emitir `SurgicalTaskContract.json` para esse alvo.
4. ONDE um snapshot OpenAPI ou JSON Schema estiver configurado (via arquivo em `frozen_paths` ou saída JSON offline de `wire_snapshot_cmd`), `gardening_equivalence.py` DEVE comparar as serializações canônicas via `json.dumps(..., sort_keys=True)` entre N2 e N6 exigindo igualdade estrita de `paths`, `methods`, `operationId`, `$defs` ou `components.schemas`, listas `required`, enums fechados, códigos de status HTTP e cabeçalhos; SE qualquer campo diferir, ENTÃO o motor DEVE encerrar com código `11` (`EXIT_CONTRACT_DRIFT`).
5. QUANDO `gardening_equivalence.py` comparar a superfície pública Python entre N2 e N6 por análise AST dos módulos em `public_export_modules` e arquivos `__init__.py` do pacote afetado, o motor DEVE exigir preservação integral de `__all__` (ou do conjunto de símbolos públicos sem prefixo `_` quando `__all__` não existir) e das assinaturas de parâmetros posicionais, nomeados e padrões (inclusive quando expostos via fachadas de re-exportação), encerrando com código `11` (`EXIT_CONTRACT_DRIFT`) diante de qualquer remoção ou alteração incompatível.
6. O documento `plugin/skills/code-gardening/references/phase2-structural-blueprint.md` DEVE definir explicitamente o 7º critério binário cético de auditoria em N7 (`CROSS_REPO_CONTRACT_PARITY`) a ser verificado pelo `code-reviewer` antes de aprovar qualquer entrega estrutural.

### Requisito 5: Evolução da Skill `code-gardening` e Conformidade AAIF

**História:** Como usuário e mantenedor do plugin de engenharia, quero que a skill `code-gardening` documente o blueprint estrutural da Fase 2A e o encaixe da Fase 2B sem violar o orçamento de contexto AAIF nem quebrar contratos existentes, para manter o carregamento de skills enxuto e auditável.

#### Critérios de Aceite

1. QUANDO `plugin/skills/code-gardening/SKILL.md` for atualizado para referenciar a Fase 2A e `./references/phase2-structural-blueprint.md`, a alteração DEVE adicionar no máximo `20` linhas ao corpo, manter o arquivo com `<= 5.000` bytes (LF) e `<= 200` linhas, manter o frontmatter YAML dentro do orçamento AAIF, manter `0` arquivos `.py` dentro de `plugin/skills/code-gardening/` e manter `100%` dos testes existentes em `tests/harness/test_code_gardening_skill.py` passando sem modificação que enfraqueça asserções.
2. O sistema DEVE criar `plugin/skills/code-gardening/references/phase2-structural-blueprint.md` documentando todos os itens a seguir: Blueprint `N0..N8`, fórmulas e limites do Orçamento Dual (`L_move <= 350`, `L_churn <= 75`, `L_eff <= 100`, `<= 6` arquivos), os `3` movimentos (`M1_EXTRACT_CLOSURE_ROUTER`, `M2_BREAK_CYCLE_DIP`, `M4_CONSOLIDATE_CLONES`), os schemas JSON `LLM01`-safe, as `6` invariantes de blindagem cross-repo, a integração determinística da Fase 2B (`py-code-hygiene` e sensores + `cooling_off_hours` + Draft PR auditável com `0` auto-merge) e os `7` critérios binários céticos do `code-reviewer` em N7.
3. ENQUANTO `scripts/harness/check_structure.py` validar a pasta `plugin/skills/code-gardening/`, todos os arquivos da skill DEVEM passar com código de saída `0`, contendo `0` ocorrências de `LEAK_TERMS`, `0` caminhos absolutos de host e `0` referências a orquestradores privados.

### Requisito 6: ADR e Cobertura de Testes Determinísticos Offline

**História:** Como mantenedor do harness, quero registrar a decisão arquitetural da Wave 2 em ADR e cobrir todos os algoritmos e modos de falha silenciosos com testes determinísticos offline, para garantir rastreabilidade de controles e evitar regressões em Python `3.11+`.

#### Critérios de Aceite

1. O sistema DEVE criar `docs/adr/0017-code-gardening-wave2-structural-engine.md` documentando a arquitetura dos motores `N0..N6`, os códigos de saída dedicados (`10` e `11`), a extensão de `scripts/harness/config.py` (`[gardening.cross_repo]` e `[gardening.runtime_snapshot]`) e o impacto sobre controles, mantendo a selagem de `harness/baseline.json` isolada como tarefa explícita de executor humano.
2. O sistema DEVE fornecer testes automatizados em `tests/harness/` executando exclusivamente em diretórios temporários (`tmp_path`), com `0` chamadas de rede, `0` leituras de relógio real e `0` chamadas a `sleep`, aprovados tanto em `pytest` quanto nos gates `py-determinism` e `py-test-integrity`.
3. QUANDO a suíte de testes em `tests/harness/` for executada, ela DEVE conter casos determinísticos que verifiquem todos os seguintes cenários e modos de falha:
   - fallback de cobertura entre backend `monitoring` (Python `>= 3.12`) e backend `trace` (Python `3.11`);
   - detecção de alteração de `1` byte em testes ou configs retornando código `10` (`EXIT_TEST_TAMPERING`);
   - detecção de alteração de `1` byte em `frozen_paths` retornando código `11` (`EXIT_CONTRACT_DRIFT`);
   - recusa em N1 gravando `BLOCKED_CROSS_REPO` em `.gardening/debt_ledger.json`;
   - divergência de `operationId` ou schema em snapshot OpenAPI retornando código `11`;
   - quebra de `__all__` ou assinatura de re-exportação pública Python retornando código `11`;
   - inversão de precedência de rotas no snapshot de runtime falhando a verificação N6;
   - detecção de âncoras `mock.patch` / `unittest.mock.patch` / `monkeypatch.setattr` em `tests/**`;
   - veto automático de `nonlocal` via `symtable`;
   - detecção de SCC por Tarjan e sinalização `SM_MASKED_SCC_EDGE`;
   - detecção de clones AST Type-2 com `>= 25` nós normalizados;
   - aprovação e reprovação dos limites do Orçamento Dual (`L_move`, `L_churn`, `L_eff`, `<= 6` arquivos);
   - interoperabilidade de `--emit-sensor-report` e `--ingest-sensor-report` com `scripts/harness/health_metrics.py --sensor-report`.

## Fora de Escopo

- **Clones AST Type-3 (MinHash LSH), micro-mutação AST e movimentos `M3`/`M5`:** reservados para a Fase 2B futura após consolidação operacional dos movimentos `M1`, `M2` e `M4`.
- **Gate `py-code-hygiene` e Regra do Escoteiro Local:** já entregues na demanda anterior; esta spec apenas consome seus relatórios JSON determinísticos via `--ingest-sensor-report`.
- **Demais gates derivados da análise forense:** `.gitattributes`, `check_deploy_parity.py`, Blast Radius em `validate_spec.py` e regras `phantom-app-state`/`catchall-http-mock` em `check_test_integrity.py` não fazem parte desta entrega.
- **Bump de versão, `CHANGELOG.md` e regeneração de catálogo público:** a transição `0.16.0 -> 0.17.0`, a atualização de `CHANGELOG.md` e a regeneração do catálogo ficam adiadas até o merge da fila anterior para evitar conflito em arquivos-ímã.
- **Execução automática de LLM ou auto-merge em CI:** nenhum workflow com LLM ou merge automático é habilitado por padrão; o motor estrutural opera em modo determinístico offline (`US$ 0,00`) e a revisão humana permanece obrigatória.
