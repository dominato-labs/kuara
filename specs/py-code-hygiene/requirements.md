# Requisitos: Gate Diferencial py-code-hygiene e Regra do Escoteiro Local

## Introdução

O pack `python` do Kûara já executa formatação, lint, tipagem estrita, testes, auditoria de dependências, determinismo, integridade de testes, comentários e migrações Alembic, mas não impede que novas alterações acumulem dívida estrutural silenciosa em código de produção (casts sem estreitamento, fronteiras opacas com `dict[str, object]`, imports tardios camuflando ciclos, funções infladas em complexidade ou parâmetros e protocolos privados duplicados). Esta especificação define o gate diferencial `py-code-hygiene` em modo ratchet AST e a Regra do Escoteiro Local nas diretrizes do plugin e do pack Python (`dominato-labs/kuara#11`).

## Glossário

- **Ratchet Diferencial**: Modo de análise que compara a árvore sintática (AST) do estado atual contra uma referência Git base, reprovando violações novas ou agravamentos de métricas legadas sem bloquear dívida histórica intocada.
- **CC (Complexidade Ciclomática)**: Contagem de caminhos independentes em uma função ou método (base `1` acrescida de pontos de ramificação AST: `If`, `For`, `AsyncFor`, `While`, `ExceptHandler`, `IfExp`, `match_case`, operadores booleanos adicionais em `BoolOp` e cláusulas `if` em comprehensions).
- **Sensor Report**: Arquivo JSON UTF-8 de esquema fechado (`source`, `by_rule`, `exceptions`, tamanho `<= 1 MiB`) consumido por `scripts/harness/health_metrics.py` via `parse_sensor_report`.
- **Regra do Escoteiro Local**: Diretriz operacional que instrui o agente a isolar lógica nova em submódulo ou helper coeso quando o arquivo-alvo exceder `500` LOC ou a função-alvo exceder `80` LOC ou `8` parâmetros, sem que a revisão trate essa extração como extrapolação de escopo.
- **Marcador de Escape**: Comentário estruturado na linha da ocorrência (`# type-escape: <motivo>` ou `# lazy-import: <motivo>`) cujo motivo possui ao menos `10` caracteres não vazios.

## Requisitos

### Requisito 1: Registro, isolamento stdlib e portabilidade do gate py-code-hygiene

**História:** Como mantenedor do Kûara, quero um gate `py-code-hygiene` autocontido no pack `python`, para executar verificação de higiene AST em qualquer layout suportado sem adicionar dependências externas nem alterar o núcleo protegido do harness.

#### Critérios de Aceite

1. O repositório DEVE conter o script `harness/packs/python/scripts/check_python_hygiene.py` compatível com Python `>= 3.11`, usando exclusivamente a biblioteca padrão e com zero imports de `scripts/harness/`.
2. O arquivo `harness/packs/python/pack.toml` DEVE registrar o gate `py-code-hygiene` apontando para `["python", "harness/packs/python/scripts/check_python_hygiene.py"]` com `group = "stack"`, `fast = true`, `timeout = 120` e `requires_glob = "**/*.py"`.
3. O script `check_python_hygiene.py` DEVE resolver a raiz do repositório por meio de `find_root` autocontido a partir de `Path.cwd()` (verificando `.harness/config.toml`, `harness.toml` e `.git`), operando em `SOURCE_LAYOUT`, `Thin-Repo` e `--vendored`.
4. ENQUANTO descobrir arquivos-alvo, o script `check_python_hygiene.py` DEVE restringir a análise a arquivos `.py` de produção, excluindo `tests/**`, `test/**`, `**/test_*.py`, `**/*_test.py`, `**/migrations/versions/*.py`, `.harness/**`, `.agents/**`, `.claude/**` e diretórios padrão de ambiente/cache (`.git`, `.venv`, `venv`, `node_modules`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, `.mypy_cache`, `dist`, `build`).
5. A entrega DEVE manter inalterados `harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `contracts/`, `harness.toml` e `CHANGELOG.md`.

### Requisito 2: Modo Ratchet Diferencial, análise integral e emissão de Sensor Report

**História:** Como desenvolvedor ou agente operando em repositórios com código legado, quero que o gate execute em modo ratchet diferencial por padrão e ofereça modos `--all` e `--emit-sensor-report`, para bloquear regressões novas sem paralisar o repositório por dívida preexistente e alimentar métricas de saúde.

#### Critérios de Aceite

1. QUANDO `check_python_hygiene.py` for executado sem `--all`, o sistema DEVE operar em modo ratchet diferencial comparando o AST da referência base (`--base-ref <ref>` quando informada, ou `git merge-base` com a referência base padrão detectada) contra o estado atual (`HEAD` e working tree) usando `git diff -U0`.
2. SE o repositório estiver com árvore limpa e sem diff comparável no modo ratchet diferencial, ENTÃO o script DEVE encerrar com código de saída `0`.
3. QUANDO a flag `--all` for informada, o script DEVE analisar integralmente todos os arquivos `.py` de produção no escopo (ou os caminhos explícitos passados na linha de comando) aplicando as 6 regras sem depender de diff Git.
4. QUANDO a flag `--emit-sensor-report <path>` for informada, o script DEVE gravar um JSON UTF-8 de tamanho menor ou igual a `1 MiB` com exatamente as chaves `source` (`"py-code-hygiene"`), `by_rule` (mapeamento de `rule_id` para contagem inteira não negativa de violações) e `exceptions` (contagem inteira não negativa de marcadores de escape válidos), aceito sem erro por `parse_sensor_report` em `scripts/harness/health_metrics.py`.
5. QUANDO houver ao menos 1 violação, o script DEVE imprimir cada achado no formato `caminho:linha: [regra] <detalhe acionável>` e encerrar com código de saída `1`; SE ocorrer erro de argumento CLI, caminho inexistente, tentativa de path traversal ou erro de sintaxe/Git irrecuperável, ENTÃO o script DEVE encerrar com código de saída `2`.

### Requisito 3: Regras AST de higiene estrutural Python

**História:** Como mantenedor de base de código Python, quero 6 regras AST determinísticas com marcadores de escape auditáveis, para impedir evasão de tipagem, acoplamento oculto e inflação de funções em código novo ou modificado.

#### Critérios de Aceite

1. QUANDO linhas novas ou modificadas contiverem chamada a `typing.cast` ou `typing_extensions.cast` (inclusive via alias de importação) sem uma checagem `isinstance(...)` prévia no mesmo escopo de função/bloco e sem `# type-escape: <motivo>` com motivo de ao menos `10` caracteres, o gate DEVE reportar violação `unjustified-cast`.
2. QUANDO uma função ou método público (nome não iniciado por `_`, excluindo dunders como `__init__`) novo ou com assinatura alterada expuser `dict[str, object]`, `Mapping[str, object]`, `dict[object, object]` ou `Mapping[object, object]` em anotação de parâmetro ou retorno sem `# type-escape: <motivo>` (`>= 10` caracteres), o gate DEVE reportar violação `opaque-dict-boundary`.
3. QUANDO uma declaração `import` ou `from ... import` referenciar módulo interno do repositório dentro do corpo de uma função ou método (fora de bloco `if TYPE_CHECKING:`) sem `# lazy-import: <motivo>` (`>= 10` caracteres), o gate DEVE reportar violação `cycle-hiding-import`.
4. QUANDO uma função ou método novo apresentar complexidade ciclomática `CC > 25` ou mais de `5` funções aninhadas (`nested_defs > 5`), ou QUANDO uma função ou método existente já acima desses limiares na base apresentar aumento (`CC_now > CC_base` ou `nested_defs_now > nested_defs_base`), o gate DEVE reportar violação `function-complexity-ratchet`; SE a função legada já estiver acima do limiar e não houver agravamento (`CC_now <= CC_base` e `nested_defs_now <= nested_defs_base`), ENTÃO o gate NÃO DEVE reportar violação.
5. QUANDO uma função ou método novo declarar mais de `10` parâmetros (excluindo `self` e `cls`, considerando posicionais, keyword-only, `*args` e `**kwargs`), ou QUANDO uma função ou método existente já com `> 10` parâmetros na base apresentar aumento (`args_now > args_base`), o gate DEVE reportar violação `function-args-ratchet`; SE a função legada não aumentar o total de parâmetros, ENTÃO o gate NÃO DEVE reportar violação.
6. QUANDO uma `ClassDef` nova possuir nome iniciado por `_` e herdar de `Protocol` (`Protocol`, `typing.Protocol` ou `typing_extensions.Protocol`) ou terminar em `Port` ou `Repository` sem `# type-escape: <motivo>` (`>= 10` caracteres), o gate DEVE reportar violação `private-port-protocol`.

### Requisito 4: Regra do Escoteiro Local e paridade estrutural

**História:** Como coordenador de agentes de engenharia, quero a Regra do Escoteiro Local documentada nas regras, agentes e skills de revisão do Kûara, para que implementadores isolem novas lógicas em helpers coesos e revisores não penalizem essa extração como extrapolação de escopo.

#### Critérios de Aceite

1. Os arquivos `plugin/rules/behavior.md`, `plugin/agents/implementer.md`, `plugin/agents/code-reviewer.md`, `plugin/skills/review/SKILL.md` e `harness/packs/python/rules/python.md` DEVEM documentar a Regra do Escoteiro Local exigindo isolamento em submódulo ou helper coeso quando o arquivo-alvo tiver `> 500` LOC ou a função-alvo tiver `> 80` LOC ou `> 8` parâmetros.
2. Os arquivos `plugin/agents/code-reviewer.md` e `plugin/skills/review/SKILL.md` DEVEM instruir explicitamente que essa extração coesa não deve ser classificada como extrapolação de escopo, bem como proibir protocolos privados duplicados e *lazy imports* usados para camuflar ciclos.
3. O arquivo `harness/packs/python/rules/python.md` e o catálogo `docs/CATALOG.md` DEVEM listar `py-code-hygiene` entre os `10` gates do pack `python`, documentando também os marcadores `# type-escape:` e `# lazy-import:`.
4. QUANDO `uv run python scripts/harness/check_structure.py` for executado após as edições, todos os limites estruturais (`AGENTS.md <= 200` linhas, regras `< 24.000` bytes, `plugin/skills/review/SKILL.md <= 5.000` bytes em LF) e a paridade multi-provedor (Google Antigravity e Claude Code) DEVEM passar com código de saída `0`.

### Requisito 5: Cobertura de testes determinísticos offline e verificação completa

**História:** Como mantenedor do Kûara, quero uma suíte de testes determinísticos offline para `check_python_hygiene.py` e atualização dos testes de contrato do pack `python`, para comprovar o comportamento do ratchet e manter o gate completo verde.

#### Critérios de Aceite

1. O repositório DEVE conter `tests/harness/test_check_python_hygiene.py` usando repositórios Git sintéticos em `tmp_path`, sem rede real, sem relógio real (`datetime.now`/`time.time`) e sem `time.sleep`.
2. A suíte `tests/harness/test_check_python_hygiene.py` DEVE cobrir todas as `6` regras AST (`unjustified-cast`, `opaque-dict-boundary`, `cycle-hiding-import`, `function-complexity-ratchet`, `function-args-ratchet`, `private-port-protocol`), incluindo casos de aprovação com marcador de escape válido (`>= 10` chars), reprovação com motivo curto (`< 10` chars), passagem de funções legadas com `CC > 25` ou `args > 10` quando não agravadas e falha quando agravadas, exclusão de arquivos de teste/migrações, modo `--all` e validação do JSON de `--emit-sensor-report` com `health_metrics.parse_sensor_report`.
3. Os testes existentes de contrato do pack `python` (`tests/harness/test_profiles.py`, `tests/harness/test_pack_python.py` e `tests/harness/test_check_structure.py`) DEVEM refletir a presença dos `10` gates do pack `python` (incluindo `py-code-hygiene` com `fast = true` e script stdlib-only).
4. QUANDO `uv run python scripts/harness/verify.py` for executado após a última edição, todos os gates configurados DEVEM encerrar com código de saída `0` (`ALL GATES PASSED`).

## Fora de Escopo

- Motores estruturais da Fase 2A (`dominato-labs/kuara#12`) e gates forenses adicionais.
- Qualquer edição em `contracts/`, `harness.toml`, `CHANGELOG.md`, `harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou bump de versão SemVer (reservados à integração final da onda paralela).
- Adição de dependências externas de runtime ou de desenvolvimento para análise AST.
- Instalação global do plugin em `~/.gemini/config/` (Etapa 4, reservada ao humano).
