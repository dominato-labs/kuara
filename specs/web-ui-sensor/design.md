# Design: Expansão do Sensor Web-UI (`check_web_ui.py`)

## Arquitetura Geral

O sensor `harness/packs/web-ui/scripts/check_web_ui.py` permanece um único executável `stdlib-only` (Python `>= 3.11`, zero imports de `scripts/harness/`), operando sob o gate único `web-ui-sanity` (`fast = true`) no padrão *Prefer Binary, Fallback `stdlib`*. A expansão organiza a análise estática em 4 blocos coesos dentro do próprio módulo:

1. **Configuração e Contenção (`load_web_ui_config`, `detect_primitives_dir`):** lê `<root>/.harness/config.toml` (precedência) ou `<root>/harness.toml` com `tomllib`, aplicando validação de contenção (`_resolve_contained`, `stat.S_ISREG`, limite `1 MiB`) e validação estrita de tipos.
2. **Motor de Waivers Locais (`extract_line_waivers`, `is_waived`):** extrai diretivas explícitas de supressão (`/* web-ui-sanity: allow <rule-id> */`, `// web-ui-sanity: allow <rule-id>`, `<!-- web-ui-sanity: allow <rule-id> -->`) por linha, autorizando apenas a regra nomeada na mesma linha ou na linha seguinte, sem curingas.
3. **Analisadores Estáticos (Tier A + DTCG `2025.10` + Coletores Tier B):**
   - **Markup AST-lite (`scan_markup_text`):** suporta `.html`, `.tsx`, `.jsx`, `.vue`, `.svelte`, `.astro`; mantém pilha de tags (para `label`, `button`/`a` e `role="tablist"`) e avalia regras Tier A (`a11y-*`, `tw-no-transition-all`, `ux-no-raw-secret-input`) e coletoras Tier B (`ui-no-raw-primitive`, `csp-no-inline-style`).
   - **CSS Estruturado (`scan_css_text`):** remove comentários preservando linhas, rastreia blocos `{ ... }`, seletor ativo e contexto `@media`/`@container` para avaliar regras Tier A (`css-no-transition-all`, `css-no-raw-100vh`, `a11y-no-outline-none-naked`) e coletoras Tier B (`css-no-important`, `css-parallel-budget`, `css-missing-responsive-collapse`).
   - **DTCG `2025.10` Posicional (`scan_dtcg_text`):** substitui `_find_json_key_line` por parser JSON posicional `stdlib-only` que registra a linha exata de cada chave/valor, valida cores estruturadas (`colorSpace`, `components`, `alpha`/`hex`), rejeita nós híbridos, rejeita `{{...}}`, valida existência de alvos `{a.b.c}` e detecta ciclos via DFS de 3 cores.
4. **Agregador de Ratchet Tier B (`apply_tier_b_ratchet`):** compara o total de ocorrências não suprimidas de cada métrica Tier B aos tetos em `[web_ui.baseline]`; quando `total <= teto`, não falha; quando `total > teto`, emite cada ocorrência `arquivo:linha: [<rule-id>]` e retorna código `1`.

```mermaid
flowchart TD
    A[CLI main / run_checks] --> B[load_web_ui_config via tomllib]
    B --> C[collect_target_files]
    C --> D[Binários opcionais: biome, stylelint, playwright+axe]
    C --> E[scan_css_text]
    C --> F[scan_markup_text]
    C --> G[scan_dtcg_text posicional + DFS]
    E --> H[Waiver Filter]
    F --> H
    G --> H
    H --> I[Tier A Findings: tolerância 0]
    H --> J[Tier B Candidates]
    J --> K[apply_tier_b_ratchet vs web_ui.baseline]
    I --> L{Falha externa ou findings?}
    K --> L
    D --> L
    L -- Sim --> M[exit 1]
    L -- Não --> N[exit 0]
```

## Componentes e Contratos

### 1. Configuração (`WebUiConfig` e `WebUiBaseline`)

```python
@dataclass(frozen=True, slots=True)
class WebUiBaseline:
    max_raw_primitives: int = 0
    max_css_file_lines: int = 800
    max_css_important: int = 0
    max_unresponsive_grids: int = 0


@dataclass(frozen=True, slots=True)
class WebUiConfig:
    strict_csp: bool = False
    primitives_dir: str | None = None
    primitive_exempt_globs: tuple[str, ...] = ()
    baseline: WebUiBaseline = WebUiBaseline()
```

- **Precedência de manifesto:** `.harness/config.toml` -> `harness.toml`.
- **Leitura segura (anti-TOCTOU):** antes de abrir o manifesto, verifica `is_symlink()` em cada componente intermediário relativo a `root` (ex.: `.harness/`) e no arquivo final; valida contenção via `_resolve_contained`; abre com `os.open` usando `os.O_NOFOLLOW` quando disponível, valida `stat.S_ISREG` via `os.fstat` e lê no máximo `1_048_576 + 1` bytes (`_CONFIG_MAX_BYTES = 1_048_576`). Em falha de contenção, symlink intermediário/externo, tamanho excedido, TOML inválido ou tipo inválido (`bool` em campo inteiro, inteiro `< 0`, `strict_csp` não-`bool`, `primitives_dir` escapando de `root`, `primitive_exempt_globs` contendo não-string, `..` ou caminho absoluto), lança `ConfigError`, imprime mensagem segura em `stderr` e retorna `2`.
- **Teto de leitura dos arquivos analisados:** leitura de arquivos UI/CSS/JSON sujeita ao teto `_MAX_SOURCE_BYTES = 2 * 1024 * 1024` (`2 MiB`, leitura limitada anti-DoS), retornando erro limpo (`exit 2`) se excedido.
- **Auto-detecção de `primitives_dir`:** quando `[web_ui].primitives_dir` é omitido, busca arquivos `**/ui/index.{ts,tsx,js}` (dentro de `root`, excluindo `IGNORE_DIRS`, `STATIC_EXCLUDED_DIRS` e `ROOT_EXCLUDED_DIRS`) que exportem `Button`, `Dialog`, `TabList` ou `Tabs` (via regex de `export`). Retorna o primeiro diretório pai `ui` em ordem lexicográfica determinística.

### 2. Waivers Locais Auditáveis

Padrões aceitos (um ou mais por linha, case-sensitive no prefixo `web-ui-sanity: allow`):
- `/* web-ui-sanity: allow <rule-id> */`
- `// web-ui-sanity: allow <rule-id>`
- `<!-- web-ui-sanity: allow <rule-id> -->`

Onde `<rule-id>` casa estritamente com `[a-z0-9][a-z0-9-]*`. Um waiver na linha `L` cobre achados na linha `L` e na linha `L + 1`. Regras com curinga (`*`) ou ID divergente não suprimem o achado.

### 3. Regras Tier A (*Fail-Closed*)

| Regra | Alvo | Critério de Detecção |
| :--- | :--- | :--- |
| `tw-no-transition-all` | Markup (`.html`, `.tsx`, `.jsx`, `.vue`, `.svelte`, `.astro`) | `\btransition-all\b` em atributo `class`, `className`, `:class` ou `v-bind:class`. |
| `a11y-tablist-children` | Markup | `<button>` descendente de ancestral com `role="tablist"` que declare `aria-pressed` ou não declare `role="tab"`. |
| `a11y-no-static-onclick` | Markup | `<div` ou `<span` com `onClick`/`@click`/`v-on:click` sem (`role` em `INTERACTIVE_ROLES` E handler em `onKeyDown`/`onKeyUp`/`@keydown`/`@keyup`/`v-on:keydown`/`v-on:keyup`). |
| `a11y-no-zoom-lock` | Markup | `<meta name="viewport">` cujo `content` contenha `user-scalable=no`, `user-scalable=0` ou `maximum-scale\s*=\s*(?:1(?:\.0+)?|0(?:\.\d+)?)(?=[\s,;]|$)` (case-insensitive, evitando falso positivo em `1.5` ou `10`). |
| `a11y-no-outline-none-naked` | Markup e CSS | Markup: `\boutline-none\b` em `class`/`className` sem `focus-visible:` no mesmo atributo. CSS: `\boutline\s*:\s*(?:none|0(?:px)?)\b` fora de seletor contendo `:focus-visible` no bloco atual ou em qualquer seletor ancestral na pilha de CSS Nesting `{ ... }` (ignorando `{`/`}` dentro de strings). |
| `ux-no-raw-secret-input` | Markup | `<input` com `type` ausente ou estático `"text"` (ignorando expressões dinâmicas JSX `type={...}` como toggle de senha) cujo `name` ou `id` case com `(?:api[_-]?key|secret|password|passwd|access[_-]?token|private[_-]?key)` (case-insensitive) e não contenha `search`/`filter`; ignora `placeholder`. |

### 4. Resolvedor DTCG `2025.10` (`scan_dtcg_text`)

- **Parser JSON posicional (`_parse_json_located`):** implementa lexer + parser recursivo descendente `stdlib-only` com limite explícito `_MAX_JSON_DEPTH = 64` (falhando com achado limpo sem `RecursionError`). Cada nó `_JsonNode(value, line)` e cada chave de objeto carrega sua linha exata (`1`-indexed); chaves duplicadas no mesmo objeto JSON emitem achado explícito `dtcg-2025-resolver` na linha da chave repetida em vez de sobrescrever silenciosamente.
- **Cores estruturadas `2025.10` e `$root`:** para `effective_type == "color"`, aceita `$value` string não vazia ou objeto com `"colorSpace"` (`str` não vazia) e `"components"` (`list` não vazia de `int|float` não-`bool` ou `"none"`), com opcionais `"alpha"` (`int|float` não-`bool`, `0 <= alpha <= 1`) e `"hex"` (`str` não vazia). Grupos que definem token `"$root"` (W3C DTCG `2025.10`) são aceitos sem falso positivo de nó híbrido e indexados pelo caminho do grupo para resolução de aliases.
- **Nó híbrido:** se o objeto contém `"$value"` e alguma chave sem prefixo `"$"`, emite `dtcg-2025-resolver` na linha real do nó.
- **Aliases e ciclos:**
  - `{{...}}` em `$value` string -> `dtcg-2025-resolver` na linha real do token.
  - Referência `{a.b.c}` ausente no índice de caminhos de tokens folha -> `dtcg-2025-resolver` na linha real do token.
  - Grafo direcionado `token_path -> target_path` percorrido via DFS iterativo/3-cores; qualquer aresta de retorno marca ciclo com `dtcg-2025-resolver` na linha real do token.

### 5. Regras Tier B (*Shrink-Only Ratchet*)

| Regra | Baseline | Critério de Detecção |
| :--- | :--- | :--- |
| `ui-no-raw-primitive` | `max_raw_primitives` (`0`) | Ativa quando `primitives_dir` configurado/detectado; conta `<button`, `<dialog` e `role="tablist"` fora de `primitives_dir` e `primitive_exempt_globs`. |
| `css-no-important` | `max_css_important` (`0`) | `!important` em CSS fora de bloco `@media` contendo `prefers-reduced-motion` com `reduce`. |
| `css-parallel-budget` | `max_css_file_lines` (`800`) | Arquivos `.css` (exceto `*tokens*.css`) com contagem de linhas `> max_css_file_lines`. |
| `css-missing-responsive-collapse` | `max_unresponsive_grids` (`0`) | Arquivos `.css` sem `@media` nem `@container` que contenham `grid-template-columns` com `>= 2` tracks rígidas/explícitas (`px`, `rem`, `em`, `ch`, `vw`, `%`, `fr`, `minmax(...)` ou `repeat(N, ...)` com `N >= 2`), ignorando tracks puramente intrínsecas (`auto`, `min-content`, `max-content` — ex.: `auto 1fr` não dispara) e excluindo `auto-fit`/`auto-fill`. |
| `csp-no-inline-style` | `strict_csp` (`false`) | Ativa apenas quando `strict_csp = true`; falha em atributo `style=` em markup (tolerância `0`, aceita waiver). |

## Decisões Arquiteturais

| ID | Data | Decisão | Motivo | Alternativa Descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2026-12-31 | Manter toda a expansão autocontida em `harness/packs/web-ui/scripts/check_web_ui.py` (`stdlib-only`, `0` imports de `scripts/harness/`). | Cumpre isolamento estrito da onda paralela `#20`/`#21` e contrato `test_security_fitness.py` / `test_binary_tools_contract.py`. | Extrair módulo em `scripts/harness/` (acoplaria pack ao core) ou novos arquivos no pack (fora da superfície isolada). |
| D2 | 2026-12-31 | Implementar parser JSON posicional `stdlib-only` em vez de `_find_json_key_line` baseado em regex. | Elimina erro de linha quando nomes de chaves se repetem em grupos distintos e evita backtracking regex (ReDoS). | Heurística regex por caminho (frágil com chaves repetidas e formatação arbitrária). |
| D3 | 2026-12-31 | Usar `dtcg-token-schema` para violações de schema legadas e `dtcg-2025-resolver` para regras `2025.10` (cor estruturada inválida, nó híbrido, `{{...}}`, alvo inexistente, ciclo DFS). | Preserva `100%` de retrocompatibilidade com testes existentes e oferece ID de regra explícito para waivers e diagnóstico. | Renomear todas as regras para `dtcg-2025-resolver` (quebraria testes legados). |
| D4 | 2026-12-31 | Aplicar `os.open` + `os.fstat` + limite `1 MiB` + `_resolve_contained` na leitura de `.harness/config.toml` / `harness.toml`. | Alinha contenção de manifesto ao padrão `ADR-0011` (`D1`) contra symlinks externos, FIFOs e DoS por arquivo gigante. | `Path.read_text()` direto (vulnerável a symlink externo e leitura sem teto). |
| D5 | 2026-12-31 | Rejeitar curingas em waivers locais (`allow *`) e limitar escopo à mesma linha ou linha anterior. | Garante auditabilidade granular sem permitir desativação silenciosa de controles. | Waiver por arquivo inteiro ou wildcard (enfraqueceria o gate *fail-closed*). |

## Segurança

Análise conforme `ai-security.md` (OWASP LLM / ASI / MCP) e `security.md`:

| Ameaça | Controle Aplicado | Verificação (Gate / Teste) |
| :--- | :--- | :--- |
| **LLM01 / ASI01 (Injeção de Prompt via conteúdo de arquivo/comentário)** | O sensor trata arquivos UI/CSS/JSON/TOML exclusivamente como dados estáticos e nunca ecoa trechos arbitrários de código ou comentários de waiver nas mensagens de saída (`Finding.message` usa apenas templates fixos, nomes de regras e nomes de chaves sanitizados/curtos). | `test_pack_web_ui.py` + inspeção de saída em `code-reviewer` e `security-auditor`. |
| **ASI03 / Path Traversal e Symlink Escape** | `_resolve_contained` obrigatório na descoberta de arquivos UI, na auto-detecção de `primitives_dir`, na validação de `[web_ui].primitives_dir` e na leitura de `.harness/config.toml` / `harness.toml`; checagem `is_symlink()` em cada componente intermediário, `os.O_NOFOLLOW`, `os.fstat` (`stat.S_ISREG`), leitura limitada a `1_048_576 + 1` bytes (manifesto) e `2 MiB` (fontes), e rejeição de `..`/caminhos absolutos em `primitive_exempt_globs`. | Testes de symlink escapando da raiz e glob inválido em `test_pack_web_ui.py`. |
| **LLM10 (Consumo Ilimitado / ReDoS / Stack Overflow)** | Regex lineares sem quantificadores aninhados ambíguos; teto `1 MiB` no manifesto TOML e `2 MiB` nos fontes; limite `_MAX_JSON_DEPTH = 64` no parser JSON posicional; DFS iterativo/3-cores para ciclos DTCG; `subprocess.run` com `shell=False` e `timeout` numérico explícito. | `test_binary_tools_contract.py`, `test_security_fitness.py` e testes de profundidade/ciclo DTCG em `test_pack_web_ui.py`. |
| **Execução Insegura / Desserialização (`security.md`)** | Zero `eval`/`exec`/`compile`, zero `pickle`/`marshal`/`shelve`, zero `shell=True`, zero imports fora da `stdlib`; leitura de configuração exclusivamente com `tomllib`. | `test_security_fitness.py` e `test_binary_tools_contract.py`. |
| **LLM02 / Exfiltração e PII** | Operação `100%` offline sem chamadas de rede; `ux-no-raw-secret-input` bloqueia campos de segredos em texto plano (`type="text"`), reduzindo exposição acidental de credenciais em UI. | `test_pack_web_ui.py` (testes sintéticos sem PII real). |
| **Ameaças consideradas e não aplicáveis** | **LLM08 (RAG/Vetores)** e **MCP03/MCP09/MCP10 (Servidores MCP):** `check_web_ui.py` não acessa bancos vetoriais, modelos LLM nem servidores MCP. | Revisão de arquitetura (`design.md`). |

## Estratégia de Testes

Mapeamento de cada requisito para testes determinísticos em `tests/harness/test_pack_web_ui.py`:

| Requisito | Casos de Teste Planejados |
| :--- | :--- |
| `1.1`, `1.5` | `test_binary_tools_contract.py` + `test_security_fitness.py` + `git diff --stat`. |
| `1.2` | Leitura de `.harness/config.toml` com precedência sobre `harness.toml`, defaults quando ausente, rejeição de symlink externo/TOML inválido/tipo inválido (`exit 2`), auto-detecção de `primitives_dir` (`**/ui/index.tsx`). |
| `1.3` | Waivers `/* ... */`, `// ...`, `<!-- ... -->` na mesma linha e linha anterior; não supressão para rule-id diferente ou wildcard `*`. |
| `1.4` | Descoberta e scan de `.svelte` e `.astro` mantendo exclusão de testes/docs/symlinks. |
| `2.1`–`2.6` | Casos positivos e negativos (falsos positivos evitados) para `tw-no-transition-all`, `a11y-tablist-children`, `a11y-no-static-onclick`, `a11y-no-zoom-lock`, `a11y-no-outline-none-naked` (markup + CSS) e `ux-no-raw-secret-input` (incluindo isenção de `search`/`filter`/`placeholder` e `type="password"`). |
| `3.1`–`3.4` | Cores DTCG `2025.10` válidas e inválidas, nó híbrido, `{{...}}`, alvo `{a.b.c}` inexistente, ciclo DFS (`A -> B -> A` e auto-ciclo), e linha real exata com chaves duplicadas em grupos diferentes. |
| `4.1`–`4.6` | `ui-no-raw-primitive` (com `primitives_dir` explícito, auto-detectado e `primitive_exempt_globs`), `css-no-important` (isenção em `@media (prefers-reduced-motion: reduce)`), `css-parallel-budget` (isenção de `*tokens*.css`), `css-missing-responsive-collapse` (com/sem `@media`/`@container` e `auto-fit`), `csp-no-inline-style` (`strict_csp=true` vs `false`), e ratchet `<= baseline` (passa) vs `> baseline` (falha). |
| `5.1`, `5.2` | Execução integral de `pytest` + `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`). |
