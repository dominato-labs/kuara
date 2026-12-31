# ADR-0011: Onda P4 — Anti-AI-Slop de UI, UX de Workspaces Multi-Painel e Orçamento de Frontmatters por Perfil (`CTX-01 v2`)

- Date: 2026-12-31
- Status: Accepted

## Context

Após a publicação do contrato público `catalog.v1` em `ADR-0010` (base atual `main @ 5d8627b`, versão `0.10.0`), duas frentes convergiram na preparação da **Onda P4** do **Kûara** (`kuara`), voltada a UI, UX e engenharia front-end anti-AI-slop:

- **Falso positivo de orçamento de contexto em consumidores multi-pack:** auditoria empírica em repositório consumidor Perfil 3 (`platform`, `31` skills projetadas em `.agents/skills/`) mediu `~11.937 B` LF em frontmatters projetados por `init.py`. Como `scripts/harness/check_structure.py` aplica `SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500` de forma indistinta tanto aos perfis base do catálogo canônico (`harness/catalog.toml`) quanto aos diretórios de skills de repositórios consumidores (`.agents/skills/` e `.claude/skills/`), consumidores legítimos Perfil 2 e Perfil 3 falham no gate `structure` mesmo sem inflação do catálogo fonte.
- **Lacunas de engenharia de UI/UX e governança anti-AI-slop:** o catálogo atual conta com `53` skills em `plugin/skills/` e o sensor `harness/packs/web-ui/scripts/check_web_ui.py` combina ferramentas opcionais (`biome`, `stylelint`, `playwright` com `@axe-core/playwright`) e analisador estático `stdlib-only` (`css-no-transition-all`, `css-no-raw-100vh`, `dtcg-token-schema` e `a11y-*`). Faltam formalização arquitetural para arquitetura de informação em workspaces multi-painel, verificação espacial antes da implementação visual e evolução gradual de heurísticas estáticas sem quebrar repositórios legados.

Ao mesmo tempo, a Onda P4 precisa preservar os invariantes estruturais do repositório:

- runtime, gates e empacotamento estritamente `stdlib-only` (`[project] dependencies = []`, `[build-system] requires = []`);
- `100%` das skills, regras e subagentes em PT-BR e em conformidade com `CTX-02`/`CTX-03`/AAIF (`SKILL.md <= 5.000 B` LF, polaridade negativa explícita e `references/*.md` para detalhes);
- preservação do teto base de `6.500 B` LF para os perfis `1`, `2` e `3` em `harness/catalog.toml` e do teto `48.000 B` LF da base `Quente + Morna`;
- `0` edições por agentes em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json`, mantendo a selagem de integridade como ação exclusivamente humana (`ASI03`).

## Decision

1. **`D1` — Orçamento de Frontmatters Escalado por Perfil para Consumidores (`CTX-01 v2`):**
   - Manter `SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500` estrito para a validação dos perfis base (`1`, `2` e `3`) em `harness/catalog.toml` no repositório fonte.
   - Introduzir `CONSUMER_SKILL_FRONTMATTER_BUDGET_BY_PROFILE` em `scripts/harness/check_structure.py`, aplicando tetos proporcionais ao `project.profile` declarado pelo consumidor em cada diretório avaliado independentemente (`.agents/skills/` e `.claude/skills/`, evitando contagem dupla em `--agent all`):
     - **Perfil 1 (`essential` / default):** `6.500 B` LF;
     - **Perfil 2 (`standard`):** `9.500 B` LF;
     - **Perfil 3 (`platform` multi-domínio):** `14.500 B` LF.
   - Resolver o manifesto via `config.resolve_config_path(root)` (precedência `.harness/config.toml` sobre `harness.toml`) e ler `[project].profile` exclusivamente com `tomllib` (`stdlib-only`), em modo *fail-closed* para Perfil `1` (`6.500 B` LF) diante de: ausência de manifesto, ausência da chave `project.profile`, valor `bool`/não-inteiro/fora de `{1, 2, 3}`, TOML inválido, symlink em componente intermediário ou no arquivo final, arquivo não regular (`stat.S_ISREG` + `os.fstat`, bloqueando diretórios e FIFOs), escape da raiz via `resolve()` ou tamanho acima de `1 MiB` (`_CONSUMER_CONFIG_MAX_BYTES = 1_048_576`, leitura limitada anti-TOCTOU).
   - Emitir diagnóstico explícito contendo o diretório, o total medido em bytes LF, o teto aplicado e o perfil resolvido (`for profile {consumer_profile}`).

2. **`D2` — Adição da `54ª` Skill (`ux-ia-workspaces`):**
   - Planejar a expansão do catálogo de `53` para `54` skills com a adição de `ux-ia-workspaces` em `plugin/skills/ux-ia-workspaces/` e `harness/catalog.toml`, classificada com `regime = "constellation"` e `group = "web-ui"`.
   - Redigir a nova skill `100%` em PT-BR, respeitando `SKILL.md <= 5.000 B` LF, polaridade negativa explícita no `description` YAML e no corpo (`## Quando NÃO usar`), `references/*.md` para aprofundamentos e cobertura offline correspondente em `tests/skill_evals/`. A criação efetiva da skill pertence às issues subsequentes da onda (`#20` a `#24`).

3. **`D3` — Contrato Espacial de 4 Linhas (2-Pass UI Gate) para Workspaces Multi-Painel:**
   - Adotar o **Contrato Espacial de 4 Linhas** como disciplina obrigatória de desenho antes da geração de código em interfaces e workspaces multi-painel (**2-Pass UI Gate**):
     - **Passo 1 (Contrato Espacial):** definir de forma enxuta, em 4 linhas estruturadas, a hierarquia e o papel de cada região/superfície, o fluxo primário e a ação principal, o comportamento de densidade/recolhimento e responsividade em viewports menores, e os estados críticos (vazio, carregamento, erro e foco/acessibilidade).
     - **Passo 2 (Implementação e Verificação):** implementar a interface estritamente aderente ao contrato aprovado e validar contra os sensores estáticos e visuais do pack `web-ui` antes da entrega.
   - Evitar geração direta de layouts genéricos ou painéis redundantes típicos de *AI slop* sem hierarquia de informação, orçamento de densidade ou critérios de responsividade previamente explicitados.

4. **`D4` — Sensor `check_web_ui.py` em 2 Tiers (`Tier A` *fail-closed* + `Tier B` *shrink-only ratchet*):**
   - Evoluir `harness/packs/web-ui/scripts/check_web_ui.py` (mantendo runtime `100%` `stdlib-only` e padrão *Prefer Binary, Fallback `stdlib`*) em dois níveis complementares de rigor:
     - **`Tier A` (*fail-closed*):** violações determinísticas críticas (acessibilidade base, contratos de tokens DTCG, anti-padrões estruturais bloqueantes e falhas de ferramentas obrigatórias presentes) que sempre retornam código de saída diferente de zero, sem exceção de baseline.
     - **`Tier B` (*shrink-only ratchet*):** heurísticas progressivas anti-AI-slop e de higiene de UI controladas por `[web_ui.baseline]` no manifesto do consumidor, lido diretamente por `tomllib` autocontido dentro do próprio script (sem acoplamento a imports do core do kit). Contagens abaixo ou iguais ao teto registrado passam; qualquer aumento acima do baseline reprova (*ratchet* monotônico apenas para baixo, exigindo redução ou manutenção até zerar).
   - A expansão efetiva de `check_web_ui.py` e das regras do pack `web-ui` será entregue nas issues subsequentes da Onda P4 (`#20` a `#24`).

5. **`D5` — Selagem Humana Obrigatória de `harness/baseline.json` e Fechamento SemVer (`0.10.0 -> 0.11.0`):**
   - Isolar a atualização de `harness/baseline.json` (`uv run python scripts/harness/check_tamper.py --update`) como etapa exclusivamente humana (`- _Executor: humano_`), após `verify.py` completo (com exceção exclusiva do drift esperado de `tamper` sobre `scripts/harness/check_structure.py`) e auditoria independente (`code-reviewer` e `security-auditor` com `VEREDITO: PASS`).
   - Agrupar o bump SemVer MINOR `0.10.0 -> 0.11.0` (e atualização de `CHANGELOG.md`, manifestos e `contracts/catalog.pt-BR.json`) apenas no fechamento da Onda P4. Na issue `#19`, manter prefixos `docs(...)`, `chore(...)` e `test(...)` nos commits para preservar conformidade com o gate `release-version-bump` sem antecipar release parcial.
   - **Nota histórica de numeração e versão:** a issue `dominato-labs/kuara#19` foi aberta originalmente sobre `v0.8.0`, antes da publicação de `ADR-0010` e do lançamento de `v0.10.0` em `main @ 5d8627b`. Este ADR adota a numeração sequencial `ADR-0011` e recalibra o alvo de fechamento da onda para `0.10.0 -> 0.11.0`, preservando a continuidade histórica sem colisão com `ADR-0010`.

## Consequences

- **Fim dos falsos positivos em consumidores multi-pack sem afrouxar o núcleo:** consumidores legítimos Perfil 2 (`9.500 B` LF) e Perfil 3 (`14.500 B` LF) passam a validar seus diretórios de skills de forma realista, enquanto o catálogo fonte (`harness/catalog.toml`) e consumidores Perfil 1 ou sem manifesto válido permanecem travados em `6.500 B` LF (*fail-closed*).
- **Rigor progressivo e baixo atrito na adoção de anti-AI-slop:** o modelo em 2 tiers (`Tier A` *fail-closed* + `Tier B` *shrink-only ratchet* via `[web_ui.baseline]`) impede novas regressões em UI/UX sem inviabilizar a adoção em bases legadas e mantém `check_web_ui.py` autocontido (`stdlib-only`).
- **Base arquitetural única para as entregas `#20` a `#24`:** a adição da `54ª` skill (`ux-ia-workspaces`) e o Contrato Espacial de 4 Linhas passam a contar com contrato explícito, preservando conformidade AAIF, PT-BR e `tests/skill_evals/`.
- **Custo operacional e governança preservados:** cada alteração em arquivos monitorados (`scripts/harness/check_structure.py` nesta issue; `check_web_ui.py` e `doctor.py` no fechamento da onda) exige selagem humana explícita de `harness/baseline.json` via `check_tamper.py --update`, mantendo o princípio `ASI03` intacto e evitando bump SemVer prematuro antes do fechamento da Onda P4.
