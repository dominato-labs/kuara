# Design: ADR-0011 e Calibração de Orçamento de Frontmatters por Perfil (`CTX-01 v2`)

**Feature:** `frontmatter-budget-adr`
**Issue:** `dominato-labs/kuara#19`
**Base:** `main @ 5d8627b` (`v0.10.0`)

## Arquitetura

A mudança é cirúrgica e atua em duas frentes complementares:

1. **Formalização Arquitetural (`docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md`):** registra em PT-BR as decisões `D1` a `D5` da Onda P4, calibradas para a linha de base atual (`main @ 5d8627b`, `v0.10.0`, alvo de fechamento `0.10.0 -> 0.11.0`, após `ADR-0010` já publicado).
2. **Calibração do Sensor `check_context_budget` (`scripts/harness/check_structure.py`):** separa o orçamento de frontmatters dos perfis base no catálogo canônico (`6.500 B` LF fixo) do orçamento aplicado aos diretórios de skills de repositórios consumidores (`.agents/skills/` e `.claude/skills/`), que passa a ser escalado pelo `project.profile` declarado no manifesto do consumidor (`.harness/config.toml` com precedência sobre `harness.toml`).

```mermaid
flowchart TD
    A["check_context_budget(root)"] --> B["Base Quente+Morna <= 48.000 B LF"]
    A --> C["Catálogo Fonte (harness/catalog.toml)"]
    C --> C1["Perfis base 1, 2, 3 <= 6.500 B LF (fixo)"]
    A --> D["Consumidores (.agents/skills/, .claude/skills/)"]
    D --> E["_consumer_profile(root)"]
    E --> E1["resolve_config_path(root) (.harness/config.toml > harness.toml)"]
    E1 --> E2{"Arquivo regular, sem symlink, <= 1 MiB, TOML válido e profile in {1,2,3}?"}
    E2 -- Sim --> F["Mapeia teto: 1->6.500 B, 2->9.500 B, 3->14.500 B"]
    E2 -- Não (fail-closed) --> G["Fallback conservador: Perfil 1 (6.500 B)"]
    F --> H["Valida cada diretório independentemente"]
    G --> H
    H --> I{"total > limite?"}
    I -- Sim --> J["Erro com dir, total B LF, max B e profile"]
    I -- Não --> K["OK"]
```

## Componentes e Contratos Públicos

### 1. Constantes e Helper em `scripts/harness/check_structure.py`

- **Preservada sem alteração:**
  - `SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500` (usada na validação dos perfis base em `harness/catalog.toml` e como teto do Perfil 1).
- **Nova constante determinística (read-only via `Mapping` / `dict[int, int]`):**
  ```python
  CONSUMER_SKILL_FRONTMATTER_BUDGET_BY_PROFILE: dict[int, int] = {
      1: SKILL_FRONTMATTER_BUDGET_MAX_BYTES,  # 6_500 B LF (essential / default)
      2: 9_500,  # standard
      3: 14_500,  # platform multi-dominio
  }
  _CONSUMER_CONFIG_MAX_BYTES = 1_048_576
  ```
- **Nova função interna `_consumer_profile(root: Path) -> int`:**
  1. Resolve o manifesto via `target = config.resolve_config_path(root)` (que já prioriza `.harness/config.toml` sobre `harness.toml`). Ambos os formatos usam a mesma chave TOML canônica: seção `[project]`, chave `profile` (`[project]\nprofile = 1 | 2 | 3`, conforme `scripts/harness/config.py:87,1446`).
  2. Valida segurança de caminho *fail-closed* (incluindo componentes intermediários e proteção contra arquivos especiais/FIFOs):
     - Verifica se `target` está dentro de `root` via `rel_parts = target.relative_to(root).parts`; percorre cada prefixo intermediário (`cur = root / part`) e retorna `1` se qualquer componente intermediário ou o arquivo final for symlink (`cur.is_symlink() or os.path.islink(cur)`).
     - Executa `st = os.lstat(target)` dentro de `try/except OSError`; se não `stat.S_ISREG(st.st_mode)` (bloqueando diretórios, FIFOs e dispositivos especiais cujo `st_size == 0` travaria a leitura) -> retorna `1`.
     - Resolve `resolved_root = root.resolve()` e `resolved_target = target.resolve()`; se não `resolved_target.is_relative_to(resolved_root)` -> retorna `1`.
  3. Leitura limitada anti-TOCTOU: abre `resolved_target` em modo binário (`"rb"`), confirma `stat.S_ISREG(os.fstat(fh.fileno()).st_mode)` e lê no máximo `raw = fh.read(_CONSUMER_CONFIG_MAX_BYTES + 1)`. Se `len(raw) > _CONSUMER_CONFIG_MAX_BYTES` -> retorna `1` (*fail-closed*). Decodifica UTF-8 (`raw.decode("utf-8-sig")`) e analisa via `tomllib.loads(...)` dentro de `try/except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError)` -> em erro, retorna `1`.
  4. Extrai `project = data.get("project")`; se `isinstance(project, dict)`, extrai `raw_profile = cast(dict[str, object], project).get("profile")`.
  5. Verifica estritamente `not isinstance(raw_profile, bool) and isinstance(raw_profile, int) and raw_profile in CONSUMER_SKILL_FRONTMATTER_BUDGET_BY_PROFILE` (evitando `isinstance(True, int) == True` em Python). Se válido, retorna `raw_profile`; caso contrário, retorna `1`.

### 2. Atualização de `check_context_budget(root: Path) -> list[str]`

- Mantém intacta a validação de `CONTEXT_HOT_WARM_MAX_BYTES` (`48_000`), a validação dos perfis base de `harness/catalog.toml` (`SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500`) e a validação anti-regressão de `databricks.md`.
- Na validação de consumidores (`.agents/skills`, `.claude/skills`):
  - Calcula `consumer_profile = _consumer_profile(root)` e `consumer_limit = CONSUMER_SKILL_FRONTMATTER_BUDGET_BY_PROFILE[consumer_profile]` uma única vez antes do loop dos diretórios (somente quando pelo menos um dos diretórios existir, ou de forma leve antes do loop).
  - Para cada `rel_dir` existente em `(".agents/skills", ".claude/skills")`, soma `_frontmatter_lf_bytes(folder / "SKILL.md")` dos subdiretórios regulares (ignorando arquivos não-diretório via `_folders(skills_dir)`).
  - Quando `consumer_total > consumer_limit`, emite:
    ```python
    f"context budget: {rel_dir}/ skill frontmatters total {consumer_total} B LF "
    f"(max {consumer_limit} B for profile {consumer_profile})"
    ```
  - Compatibilidade retroativa: a mensagem preserva os tokens esperados pelos testes existentes (`context budget:`, `{rel_dir}/`, `{consumer_total} B LF`, `max {consumer_limit} B`) e adiciona `for profile {consumer_profile}` para diagnóstico explícito.

### 3. Documento `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md`

- Segue o padrão editorial dos ADRs `0009` e `0010` (`Date`, `Status: Accepted`, `## Context`, `## Decision`, `## Consequences`), redigido em PT-BR.
- Formaliza explicitamente:
  - **D1:** Orçamento de frontmatters escalado por perfil (`CTX-01 v2`: `6.500 B` / `9.500 B` / `14.500 B` LF para consumidores; `6.500 B` LF fixo nos perfis base do catálogo).
  - **D2:** Adição da `54ª` skill (`ux-ia-workspaces`, `regime = "constellation"`, `group = "web-ui"`).
  - **D3:** Contrato Espacial de 4 Linhas (2-Pass UI Gate) para workspaces multi-painel.
  - **D4:** Sensor `check_web_ui.py` em 2 tiers (`Tier A` *fail-closed* + `Tier B` *shrink-only ratchet* via `[web_ui.baseline]` lido por `tomllib` autocontido).
  - **D5:** Selagem humana obrigatória de `harness/baseline.json` e fechamento SemVer da Onda P4 (`0.10.0 -> 0.11.0`, com nota histórica de que a issue `#19` foi aberta originalmente sobre `v0.8.0`).

### 4. Conformidade com o Gate `release-version-bump`

- A análise de `harness/policies/release/scripts/check_changelog.py` (`_validate_version_bump`, linhas 396–411) mostra que `--require-bump` exige incremento MINOR quando há commit `feat(...)`/`feat:`/`BREAKING CHANGE:` ou adição em `_MINOR_ADDED_PREFIXES`, e PATCH quando `CHANGELOG.md` é editado ou há commit `fix(...)` tocando `_PRODUCT_SURFACE_PREFIXES`.
- Como `D5` define o bump `0.10.0 -> 0.11.0` apenas no fechamento da Onda P4 (e esta issue `#19` não altera `CHANGELOG.md` nem adiciona arquivos em `_MINOR_ADDED_PREFIXES`), todos os commits desta branch usarão prefixos `docs(...)`, `chore(...)` e `test(...)` (sem `feat:` nem `fix:`), mantendo `release-version-bump` verde (`CHANGELOG SANITY PASSED`) no `verify.py` e no CI do PR.

## Modelo de Dados e Tratamento de Erros

- Não há alteração de schema em `harness.toml`, `.harness/config.toml` ou `harness/catalog.toml`: `project.profile` já é chave suportada em `scripts/harness/config.py:87` (`PROJECT_KEYS = frozenset({"name", "profile", "providers"})`) com valores válidos `1`, `2` ou `3`.
- Erros de leitura, TOML malformado, tipo inválido (`bool`, `str`, `float`), perfil fora de `{1, 2, 3}`, symlink ou arquivo acima de `1 MiB` resultam em fallback determinístico *fail-closed* para Perfil `1` (`6.500 B` LF), nunca afrouxando o limite nem lançando exceção não tratada.

## Decisões de Design

| ID | Data | Decisão | Motivo | Alternativa Descartada |
| :--- | :--- | :--- | :--- | :--- |
| D1 | 2026-12-31 | Manter `6.500 B` LF nos perfis base de `harness/catalog.toml` e escalar apenas diretórios consumidores por `project.profile` (`6.500` / `9.500` / `14.500 B`). | Elimina falso positivo em consumidores Perfil 3 multi-pack (`~11.937 B`) sem afrouxar o orçamento mínimo dos perfis base no repositório fonte. | Subir `SKILL_FRONTMATTER_BUDGET_MAX_BYTES` globalmente para `14.500 B` (enfraqueceria o controle no catálogo fonte e em consumidores Perfil 1). |
| D2 | 2026-12-31 | Fallback *fail-closed* para Perfil `1` (`6.500 B`) em ausência de manifesto, `project.profile` ausente/inválido, `bool`, TOML quebrado ou symlink. | Garante postura conservadora de segurança e evita escalonamento indevido de limite via manifesto malformado ou symlink externo. | Inferir perfil pela contagem de skills ou falhar com exceção (quebraria consumidores mínimos sem `harness.toml` que já passam hoje). |
| D3 | 2026-12-31 | Usar `config.resolve_config_path(root)` + `tomllib` direto com guarda anti-symlink e teto de `1 MiB`. | Reutiliza a precedência canônica `.harness/config.toml > harness.toml` sem disparar validação completa de `core.toml` em repositórios/fixtures parciais. | Chamar `config.load_config(root)` (exige `core.toml` presente, quebrando testes e consumidores mínimos que só têm `.agents/skills/` e `harness.toml`). |
| D4 | 2026-12-31 | Numerar o ADR como `0011` (`docs/adr/0011-...md`) e atualizar alvo em D5 para `0.10.0 -> 0.11.0`. | `ADR-0010` já foi publicado em `main @ 5d8627b` (`v0.10.0`); evita colisão de numeração e preserva sequência canônica. | Sobrescrever ou renumerar `ADR-0010` (quebraria referências históricas já mescladas na `main`). |
| D5 | 2026-12-31 | Adotar commits `docs(...)` / `chore(...)` / `test(...)` na branch da issue `#19`. | Alinha com `check_changelog.py --require-bump` mantendo `release-version-bump` verde sem antecipar bump `0.10.0 -> 0.11.0` antes do fechamento da Onda P4. | Aplicar bump `0.10.0 -> 0.11.0` nesta issue (anteciparia release incompleta da Onda P4 e tocaria `CHANGELOG.md` e `doctor.py` prematuramente). |

## Segurança

Análise baseada no checklist `ai-security.md` e `security.md` (OWASP LLM / ASI / MCP):

| Ameaça | Controle Aplicado | Gate / Teste que Verifica |
| :--- | :--- | :--- |
| **LLM01 / ASI01 (Injeção via manifesto ou conteúdo de skill)** | `_consumer_profile(root)` lê apenas a chave tipada `project.profile` (`int` estrito em `{1, 2, 3}`, excluindo `bool`) via `tomllib.loads`; nenhum texto do manifesto é ecoado na mensagem de erro nem executado. | `test_check_structure.py` (casos de perfil inválido/string/bool) + `check_untrusted.py` |
| **LLM02 (Exposição de caminhos ou dados sensíveis)** | Mensagens de erro em `check_context_budget` expõem apenas `rel_dir` fixo (`.agents/skills/` ou `.claude/skills/`), inteiros medidos/limite e número do perfil (`1..3`); zero caminhos absolutos locais, PII ou segredos. | `check_secrets.py` + inspeção de assertions em `test_check_structure.py` |
| **LLM05 / Path Traversal & Symlink Escape** | `_consumer_profile(root)` rejeita symlinks em cada componente intermediário (ex.: `.harness/`) e no arquivo final, confirma `stat.S_ISREG` (antes e após abrir via `os.fstat`) e verifica `resolved_target.is_relative_to(root.resolve())`, aplicando fallback *fail-closed* para Perfil `1` (`6.500 B`). | `test_check_structure.py` (casos de symlink no arquivo e em `.harness/`) + `check_code_risks.py` |
| **LLM10 (Consumo ilimitado / DoS / TOCTOU)** | Leitura limitada anti-TOCTOU via `fh.read(_CONSUMER_CONFIG_MAX_BYTES + 1)` (`1 MiB`), bloqueio de FIFOs via `stat.S_ISREG` e execução única de `_consumer_profile(root)` por chamada de `check_context_budget`. | Revisão de código (`code-reviewer`, `security-auditor`) + `test_check_structure.py` |
| **ASI02 / ASI03 (Alteração não autorizada do próprio harness / tamper)** | Mudança em `scripts/harness/check_structure.py` é formalmente justificada por `ADR-0011` no mesmo diff; `harness/baseline.json` **não** é alterado por agente, ficando isolado em pausa humana explícita (`check_tamper.py --update`). Zero edição em `cli.py`, `harness/core.toml` e `.agents/hooks.json`. | `check_controls.py`, `check_tamper.py` (falha esperada até selagem humana) e `security-auditor` |
| **MCP03 / MCP09 / MCP10** | Não aplicável a esta mudança: nenhum servidor MCP, esquema de ferramenta ou configuração MCP é criado, editado ou invocado pelo código de produção. | `check_structure.py` (`check_mcp_catalog`, `check_native_manifests`) |
| **LLM03 / LLM08 (Pesos, datasets, RAG vetorial)** | Não aplicável: mudança puramente estática em gate `stdlib-only` e documentação ADR, sem modelos, embeddings ou bancos vetoriais. | Revisão de escopo (`git diff --stat`) |

## Estratégia de Testes

Todos os testes serão adicionados em `tests/harness/test_check_structure.py` com `tmp_path`, 100% determinísticos e offline:

| Critério | Teste Planejado em `tests/harness/test_check_structure.py` |
| :--- | :--- |
| 1.1, 1.2 | Preservar e validar `test_context_budget_profile_frontmatters_passes_and_rejects_overflow` garantindo que perfis base `1`, `2` e `3` de `harness/catalog.toml` continuam limitados estritamente a `6.500 B` LF mesmo quando consumidores têm perfis maiores. |
| 2.1, 2.2, 2.3 | Novo teste parametrizado `test_context_budget_consumer_scales_by_profile` cobrindo `(config_rel, profile, expected_limit)` para `.harness/config.toml` e `harness.toml`, perfis `1` (`6.500 B`), `2` (`9.500 B`) e `3` (`14.500 B`), avaliando `.agents/skills/` e `.claude/skills/` independentemente: aprovação no limite exato (`== expected_limit`, inclusive quando ambos os diretórios coexistem no limite exato e sua soma excede o teto) e rejeição em `expected_limit + 1` contendo diretório, total medido, `expected_limit` e `profile {profile}`. |
| 2.3, 2.4 | Novo teste `test_context_budget_consumer_profile_fail_closed_and_precedence` cobrindo: ausência de manifesto, `project.profile` ausente, valor `bool` (`true`), string (`"2"`), inteiros fora do intervalo (`0`, `4`), TOML inválido, symlink no arquivo final, symlink no diretório intermediário `.harness/` apontando para fora do `tmp_path` (todos caindo *fail-closed* para Perfil `1` / `6.500 B`) e precedência de `.harness/config.toml` sobre `harness.toml`. |
| 3.1, 3.2 | Validação estrutural de `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md` via `check_structure.py` (`check_references`, sem links quebrados) e verificação de conteúdo D1–D5. |
| 4.1, 4.2 | Execução de `uv run pytest tests/harness/test_check_structure.py`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run python scripts/harness/verify.py --fast` e `uv run python scripts/harness/verify.py` (documentando `tamper` como única falha esperada pré-selagem). |
