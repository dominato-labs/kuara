# Requisitos: Expansão do Sensor Web-UI (`check_web_ui.py`)

## Introdução

O sensor `harness/packs/web-ui/scripts/check_web_ui.py` do pack `web-ui` valida atualmente `7` regras estáticas básicas (`css-no-transition-all`, `css-no-raw-100vh`, `dtcg-token-schema`, `a11y-img-alt`, `a11y-html-lang`, `a11y-empty-interactive`, `a11y-input-label`), mantendo o padrão *Prefer Binary, Fallback `stdlib`*. Conforme `ADR-0011` (`D4`) e a issue `dominato-labs/kuara#21`, esta especificação expande `check_web_ui.py` mantendo um único gate rápido `web-ui-sanity` (`fast = true`), `100%` `stdlib-only` e com `0` imports de `scripts/harness/`, organizado em dois níveis: **Tier A** (*fail-closed* universal com tolerância `0` e waiver local auditável) e **Tier B** (*shrink-only ratchet* controlado por `[web_ui.baseline]` em `harness.toml` ou `.harness/config.toml`).

## Glossário

- **Tier A (*Fail-Closed*)**: Conjunto de regras determinísticas universais com tolerância `0` que sempre reprovam o gate (`exit 1`), exceto quando suprimidas linha a linha por um waiver local explícito.
- **Tier B (*Shrink-Only Ratchet*)**: Conjunto de regras arquiteturais e de orçamento cujas ocorrências são comparadas a tetos declarados em `[web_ui.baseline]`; contagens menores ou iguais ao teto passam, enquanto qualquer excesso reprova o gate (`exit 1`).
- **Waiver Local Auditável**: Comentário explícito na mesma linha ou na linha imediatamente anterior à ocorrência (`/* web-ui-sanity: allow <rule-id> */`, `// web-ui-sanity: allow <rule-id>` ou `<!-- web-ui-sanity: allow <rule-id> -->`) que suprime somente a regra `<rule-id>` naquela ocorrência.
- **DTCG `2025.10`**: Especificação W3C Design Tokens Community Group `2025.10`, incluindo valores estruturados de cor (`colorSpace`, `components`, `alpha`/`hex` opcionais), resolução de aliases `{a.b.c}` sem ciclos e proibição de nós híbridos.
- **`primitives_dir`**: Diretório de primitivos de UI (`Button`, `Dialog`, `TabList`/`Tabs`) configurado em `[web_ui].primitives_dir` ou auto-detectado via `**/ui/index.{ts,tsx,js}`.

## Requisitos

### Requisito 1: Isolamento `stdlib-only`, leitor `[web_ui]` / `[web_ui.baseline]` e waivers locais

**História:** Como mantenedor do Kûara, quero que `check_web_ui.py` leia configurações de `[web_ui]` e `[web_ui.baseline]` de forma autocontida e suporte waivers locais auditáveis, para habilitar o modelo em 2 tiers sem acoplar o pack ao core do harness nem adicionar dependências externas.

#### Critérios de Aceite

1. O script `harness/packs/web-ui/scripts/check_web_ui.py` DEVE permanecer `100%` `stdlib-only` (Python `>= 3.11`), com `0` imports de `scripts/harness/`, `shell=False` e `timeout` numérico explícito em toda chamada a `subprocess.run`, preservando o gate único `web-ui-sanity` (`fast = true`) e passando integralmente em `tests/harness/test_binary_tools_contract.py` e `tests/harness/test_security_fitness.py`.
2. QUANDO existir `<root>/.harness/config.toml` ou `<root>/harness.toml` (com precedência de `.harness/config.toml` sobre `harness.toml`), o script DEVE ler as tabelas `[web_ui]` e `[web_ui.baseline]` via `tomllib` autocontido, aplicando contenção via `_resolve_contained` (rejeitando symlinks que escapem de `<root>`, arquivos não regulares ou maiores que `1 MiB`); SE o arquivo for ausente ou as tabelas não estiverem declaradas, ENTÃO o script DEVE aplicar os padrões `[web_ui]` (`strict_csp = false`, `primitives_dir = null` com auto-detecção, `primitive_exempt_globs = []`) e `[web_ui.baseline]` (`max_raw_primitives = 0`, `max_css_file_lines = 800`, `max_css_important = 0`, `max_unresponsive_grids = 0`); SE o TOML for inválido ou algum campo possuir tipo inválido (como `bool` em campo inteiro ou inteiro negativo), ENTÃO o script DEVE emitir erro em `stderr` e encerrar com código de saída `2`.
3. QUANDO uma linha de violação (Tier A ou Tier B associada a linha) possuir na mesma linha ou na linha imediatamente anterior um comentário de waiver `/* web-ui-sanity: allow <rule-id> */`, `// web-ui-sanity: allow <rule-id>` ou `<!-- web-ui-sanity: allow <rule-id> -->` com `<rule-id>` exatamente igual ao identificador da regra, o sistema DEVE suprimir somente essa ocorrência dessa regra; SE o waiver informar outro `<rule-id>` ou curinga, ENTÃO o sistema NÃO DEVE suprimir a violação.
4. ENQUANTO coletar arquivos de UI sob `<root>`, o sistema DEVE incluir as extensões de markup `.html`, `.tsx`, `.jsx`, `.vue`, `.svelte` e `.astro` (além de `.css` e `*tokens*.json`), preservando exclusões de diretórios ignorados, testes/fixtures e `docs/` de topo, além da contenção de symlinks via `_resolve_contained`.
5. A entrega DEVE modificar exclusivamente arquivos em `specs/web-ui-sensor/**`, `harness/packs/web-ui/scripts/check_web_ui.py` e `tests/harness/test_pack_web_ui.py`, mantendo intocados `plugin/`, `harness/catalog.toml`, `harness/packs/web-ui/pack.toml`, `harness/packs/web-ui/rules/`, `contracts/`, `CHANGELOG.md`, `scripts/harness/` e `harness/baseline.json`.

### Requisito 2: Regras Universais Tier A (*Fail-Closed*, tolerância `0`)

**História:** Como desenvolvedor front-end, quero regras estáticas universais de acessibilidade, Tailwind e UX executando em modo *fail-closed*, para bloquear defeitos críticos antes do merge.

#### Critérios de Aceite

1. QUANDO um arquivo `.html`, `.tsx`, `.jsx`, `.vue`, `.svelte` ou `.astro` contiver `\btransition-all\b` em atributo `class` ou `className` (incluindo expressões literais em JSX), o sistema DEVE reportar `arquivo:linha: [tw-no-transition-all]` e encerrar com código `1`.
2. QUANDO um elemento `<button>` descendente de um ancestral com `role="tablist"` declarar `aria-pressed` ou omitir `role="tab"`, o sistema DEVE reportar `arquivo:linha: [a11y-tablist-children]` na linha do `<button>` e encerrar com código `1`.
3. QUANDO um elemento `<div` ou `<span` declarar `onClick` ou `@click` sem possuir simultaneamente um `role` interativo (`button`, `link`, `menuitem`, `tab`, `checkbox`, `radio`, `switch`, `option`, `treeitem`, `gridcell`, `combobox`, `slider`, `spinbutton`, `textbox`) e ao menos um handler de teclado (`onKeyDown`, `onKeyUp`, `@keydown`, `@keyup`), o sistema DEVE reportar `arquivo:linha: [a11y-no-static-onclick]` e encerrar com código `1`.
4. QUANDO um elemento `<meta name="viewport">` contiver `user-scalable=no`, `user-scalable=0` ou `maximum-scale=1` (incluindo `maximum-scale=1.0`, case-insensitive) no atributo `content`, o sistema DEVE reportar `arquivo:linha: [a11y-no-zoom-lock]` e encerrar com código `1`.
5. QUANDO um atributo `class` ou `className` em markup contiver `outline-none` sem `focus-visible:` no mesmo atributo, OU QUANDO uma regra CSS declarar `outline: none` ou `outline: 0` sem `:focus-visible` no seletor correspondente, o sistema DEVE reportar `arquivo:linha: [a11y-no-outline-none-naked]` e encerrar com código `1`.
6. QUANDO um elemento `<input` com `type="text"` ou sem atributo `type` possuir `name` ou `id` que case (case-insensitive) com `(?:api[_-]?key|secret|password|passwd|access[_-]?token|private[_-]?key)` e não contenha `search` nem `filter` no mesmo atributo (ignorando `placeholder`), o sistema DEVE reportar `arquivo:linha: [ux-no-raw-secret-input]` e encerrar com código `1`.

### Requisito 3: Validador e Resolvedor W3C DTCG `2025.10` (`dtcg-2025-resolver`)

**História:** Como mantenedor de design systems, quero validação precisa de tokens W3C DTCG `2025.10` com números de linha reais e detecção de ciclos de aliases, para evitar falsos positivos em cores estruturadas e detectar referências quebradas.

#### Critérios de Aceite

1. QUANDO `scan_dtcg_text` analisar um arquivo `*tokens*.json` contendo tokens com `$type == "color"` cujo `$value` seja string CSS válida (como `oklch(...)` ou `#hex`) ou objeto estruturado W3C DTCG `2025.10` (`{"colorSpace": "<str>", "components": [<num|"none">, ...]}` com campos opcionais `alpha` numérico e `hex` string), o sistema DEVE aceitar os tokens com `0` falsos positivos; SE o objeto de cor omitir `colorSpace` ou `components` ou tiver tipos inválidos, ENTÃO DEVE reportar violação apontando a linha real do token.
2. SE um objeto de token DTCG declarar simultaneamente `$value` e sub-objetos filhos de grupo (chaves não iniciadas por `$`), ENTÃO o sistema DEVE rejeitar o nó híbrido reportando violação na linha real do token infrator.
3. SE um `$value` string contiver sintaxe de alias dupla `{{...}}`, referenciar caminho `{a.b.c}` inexistente no documento de tokens ou participar de ciclo de aliases (`A -> B -> A`) detectado por DFS, ENTÃO o sistema DEVE reportar violação na linha real do token infrator (substituindo a busca linear ingênua `_find_json_key_line` por rastreamento posicional de chaves JSON).
4. Todas as violações pré-existentes de `dtcg-token-schema` (JSON inválido, raiz não-objeto, `$type` desconhecido/ausente, `$value` vazio, folha escalar) DEVEM continuar sendo reportadas com a linha real do nó infrator no documento JSON.

### Requisito 4: Regras Arquiteturais Tier B com Ratchet `[web_ui.baseline]`

**História:** Como líder técnico de aplicações web em evolução, quero regras arquiteturais controladas por ratchet `[web_ui.baseline]`, para impedir novas regressões de reuso de primitivos, `!important`, orçamento de CSS, grids não responsivos e CSP sem bloquear bases legadas.

#### Critérios de Aceite

1. ONDE `primitives_dir` estiver configurado em `[web_ui]` ou auto-detectado (existência de `**/ui/index.{ts,tsx,js}` dentro de `<root>` exportando `Button`, `Dialog` ou `TabList`/`Tabs`), o sistema DEVE contar ocorrências de `<button`, `<dialog` e `role="tablist"` em arquivos de markup fora de `primitives_dir` e fora dos padrões em `primitive_exempt_globs` (excluindo ocorrências com waiver `ui-no-raw-primitive`); SE a contagem exceder `max_raw_primitives`, ENTÃO o sistema DEVE falhar com código `1` listando `arquivo:linha: [ui-no-raw-primitive]`.
2. QUANDO arquivos `.css` contiverem `!important` fora de blocos `@media (prefers-reduced-motion: reduce)` (excluindo ocorrências com waiver `css-no-important`), o sistema DEVE contabilizar as ocorrências; SE o total exceder `max_css_important`, ENTÃO DEVE falhar com código `1` listando `arquivo:linha: [css-no-important]`.
3. QUANDO um arquivo `.css` (excluindo arquivos cujo nome case com `*tokens*.css`) possuir contagem de linhas estritamente superior a `max_css_file_lines`, o sistema DEVE reportar `arquivo:1: [css-parallel-budget]` informando a contagem medida e o teto e encerrar com código `1`.
4. QUANDO arquivos `.css` declararem `grid-template-columns` multi-coluna (`>= 2` tracks fixas ou `minmax(...)` explícitas, excluindo `auto-fit`/`auto-fill`) sem nenhum bloco `@media` nem `@container` no mesmo arquivo (excluindo ocorrências com waiver `css-missing-responsive-collapse`), o sistema DEVE contabilizar as ocorrências; SE o total exceder `max_unresponsive_grids`, ENTÃO DEVE falhar com código `1` listando `arquivo:linha: [css-missing-responsive-collapse]`.
5. ONDE `strict_csp = true` estiver configurado em `[web_ui]`, QUANDO um arquivo de markup declarar atributo `style=` sem waiver `csp-no-inline-style`, o sistema DEVE reportar `arquivo:linha: [csp-no-inline-style]` e encerrar com código `1`; ONDE `strict_csp = false` (padrão), o sistema NÃO DEVE reportar `csp-no-inline-style`.
6. ENQUANTO todas as contagens das regras Tier B permanecerem menores ou iguais aos respectivos tetos em `[web_ui.baseline]` e não houver violações Tier A nem falhas de binários externos, o sistema DEVE encerrar com código de saída `0`.

### Requisito 5: Cobertura de testes determinísticos e verificação integral

**História:** Como mantenedor do Kûara, quero testes determinísticos offline para todas as regras novas e regressões, para garantir estabilidade do gate `web-ui-sanity` em qualquer ambiente.

#### Critérios de Aceite

1. O arquivo `tests/harness/test_pack_web_ui.py` DEVE conter testes determinísticos offline (usando `tmp_path`, sem rede real, sem relógio real e sem `time.sleep`) cobrindo: leitor `[web_ui]` / `[web_ui.baseline]` (incluindo precedência, erros de validação e rejeição de symlink externo), auto-detecção de `primitives_dir`, waivers locais em todos os formatos de comentário, todas as `6` novas regras Tier A, o resolvedor DTCG `2025.10` (cores estruturadas, linha real em chaves duplicadas, nó híbrido, `{{...}}`, alvo inexistente e ciclo DFS), todas as `5` regras Tier B e o comportamento ratchet (`<= baseline` passa, `> baseline` falha).
2. QUANDO `uv run pytest tests/harness/test_pack_web_ui.py tests/harness/test_binary_tools_contract.py tests/harness/test_security_fitness.py` e `uv run python scripts/harness/verify.py` forem executados após a última edição, todos os testes e gates DEVEM encerrar com código de saída `0` (`ALL GATES PASSED`).

## Fora de Escopo

- Edição de skills em `plugin/` (`KUA-UI-02` / `#20`), regras em `harness/packs/web-ui/rules/` (`KUA-UI-03`), `harness/packs/web-ui/pack.toml`, `harness/catalog.toml`, `scripts/harness/check_structure.py` (`#19`), `contracts/`, `CHANGELOG.md` ou `harness/baseline.json` (`KUA-UI-06`).
- Dividir `web-ui-sanity` em múltiplos gates (permanece gate único `fast = true`).
- Bump SemVer `0.10.0 -> 0.11.0` (reservado ao fechamento da Onda P4 na issue `#23`).
- Adição de dependências externas de runtime ou de desenvolvimento para análise CSS/HTML/JS/JSON.
