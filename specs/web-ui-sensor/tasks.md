# Tarefas: Expansão do Sensor Web-UI (`check_web_ui.py`)

## Plano de Execução

- [x] 1. Leitor autocontido `[web_ui]` / `[web_ui.baseline]`, waivers locais e extensões `.svelte`/`.astro`
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5_
  - Escrever testes determinísticos em `tests/harness/test_pack_web_ui.py` cobrindo: precedência `.harness/config.toml` sobre `harness.toml`, defaults quando ausente, rejeição de symlink intermediário/externo, TOML inválido, tipos inválidos (`bool` em int, negativo), rejeição de `..`/caminho absoluto em `primitive_exempt_globs`, auto-detecção de `primitives_dir` (`**/ui/index.{ts,tsx,js}`), waivers locais (`/* ... */`, `// ...`, `<!-- ... -->` na mesma linha e linha anterior, rejeitando wildcard `*` e ID divergente) e descoberta de `.svelte`/`.astro`.
  - Implementar em `harness/packs/web-ui/scripts/check_web_ui.py` os dataclasses `WebUiBaseline` e `WebUiConfig`, `ConfigError`, `load_web_ui_config` (com checagem de symlinks intermediários, `os.O_NOFOLLOW`, `os.fstat`/`S_ISREG`, limite `1 MiB`), `_read_bounded_text` (`2 MiB`), `detect_primitives_dir`, `extract_line_waivers` / `is_waived` e inclusão de `.svelte`/`.astro` em `MARKUP_EXTENSIONS`.
  - **Verificação:** `uv run pytest tests/harness/test_pack_web_ui.py -q && uv run python scripts/harness/verify.py --fast`

- [x] 2. Regras universais Tier A (*fail-closed*) em Markup e CSS
  - _Requisitos: 1.3, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_
  - _Depende de: 1_
  - Escrever testes determinísticos em `tests/harness/test_pack_web_ui.py` cobrindo casos positivos, prevenção de falsos positivos e waivers para: `tw-no-transition-all`, `a11y-tablist-children`, `a11y-no-static-onclick`, `a11y-no-zoom-lock` (incluindo `1.5`/`10` válidos vs `1`/`1.0`/`no`/`0` inválidos), `a11y-no-outline-none-naked` (markup + CSS com Nesting e strings com chaves) e `ux-no-raw-secret-input` (incluindo isenção de `type={...}` dinâmico, `type="password"`, `search`/`filter` e `placeholder`).
  - Implementar as 6 regras Tier A em `harness/packs/web-ui/scripts/check_web_ui.py`, aplicando filtragem por waivers locais e preservando todas as regras pré-existentes sem ecoar conteúdo arbitrário nas mensagens.
  - **Verificação:** `uv run pytest tests/harness/test_pack_web_ui.py -q && uv run python scripts/harness/verify.py --fast`

- [x] 3. Resolvedor W3C DTCG `2025.10` posicional e detecção de ciclos DFS (`dtcg-2025-resolver`)
  - _Requisitos: 3.1, 3.2, 3.3, 3.4_
  - _Depende de: 1_
  - Escrever testes determinísticos em `tests/harness/test_pack_web_ui.py` cobrindo: cores estruturadas W3C DTCG `2025.10` válidas (`colorSpace`, `components`, `alpha`, `hex`) e inválidas, grupo com `$root`, linha real exata em chaves repetidas em grupos distintos, chaves duplicadas no mesmo objeto, profundidade acima de `_MAX_JSON_DEPTH`, nó híbrido (`$value` + filhos), rejeição de `{{...}}`, alvo `{a.b.c}` inexistente e detecção de ciclos (`A -> B -> A` e auto-ciclo) via DFS.
  - Substituir `_find_json_key_line` por parser JSON posicional `stdlib-only` (`_MAX_JSON_DEPTH = 64`) e implementar validação DTCG `2025.10` + grafo/DFS em `scan_dtcg_text` de `harness/packs/web-ui/scripts/check_web_ui.py`, preservando `dtcg-token-schema` nas violações legadas.
  - **Verificação:** `uv run pytest tests/harness/test_pack_web_ui.py -q && uv run python scripts/harness/verify.py --fast`

- [x] 4. Regras arquiteturais Tier B com ratchet `[web_ui.baseline]` e validação final
  - _Requisitos: 1.1, 1.5, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 5.1, 5.2_
  - _Depende de: 2, 3_
  - Escrever testes determinísticos em `tests/harness/test_pack_web_ui.py` cobrindo todas as 5 regras Tier B (`ui-no-raw-primitive` com `primitives_dir` explícito/auto-detectado e `primitive_exempt_globs`, `css-no-important` com isenção `@media (prefers-reduced-motion: reduce)`, `css-parallel-budget` com isenção `*tokens*.css`, `css-missing-responsive-collapse` com tracks rígidas vs `auto 1fr` vs `@media`/`@container`/`auto-fit`, `csp-no-inline-style` com `strict_csp=true/false`), waivers em Tier B e comportamento ratchet (`<= baseline` passa, `> baseline` falha).
  - Implementar os coletores Tier B e `apply_tier_b_ratchet` em `harness/packs/web-ui/scripts/check_web_ui.py`, garantindo `pyright` strict, `ruff`, `test_binary_tools_contract.py`, `test_security_fitness.py` e `verify.py` completo (`ALL GATES PASSED`).
  - **Verificação:** `uv run pytest tests/harness/test_pack_web_ui.py tests/harness/test_binary_tools_contract.py tests/harness/test_security_fitness.py -q && uv run python scripts/harness/verify.py`
