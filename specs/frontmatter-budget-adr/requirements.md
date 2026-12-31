# Requisitos: ADR-0011 e Calibração de Orçamento de Frontmatters por Perfil (`CTX-01 v2`)

**Feature:** `frontmatter-budget-adr`
**Issue:** `dominato-labs/kuara#19`
**Base:** `main @ 5d8627b` (`v0.10.0`)

## Contexto

Auditoria empírica em repositório consumidor Perfil 3 multi-pack (`31` skills projetadas em `.agents/skills/`) demonstrou que `SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500` em `scripts/harness/check_structure.py` é aplicado de forma indistinta tanto aos perfis base do catálogo (`harness/catalog.toml`) quanto aos diretórios de skills de repositórios consumidores (`.agents/skills/` e `.claude/skills/`). Um consumidor legítimo Perfil 3 soma `~11.937 B` LF em frontmatters projetados por `init.py`, provocando falso positivo estrutural no gate `structure`.

Além disso, a Onda P4 de evolução anti-AI-slop de UI, UX e engenharia front-end exige formalização arquitetural em `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md` (numeração calibrada para `main @ 5d8627b`, após `ADR-0010` já publicado) antes das entregas subsequentes (`#20` a `#24`).

## Requisitos

### Requisito 1: Preservação do teto base de frontmatters no catálogo canônico

**História:** Como mantenedor do Kûara, quero que a validação dos perfis base em `harness/catalog.toml` mantenha o teto estrito de `6.500 B` LF, para evitar inflação do conjunto mínimo de skills carregado no contexto inicial.

#### Critérios de Aceite

1. ENQUANTO `check_structure.py` validar `harness/catalog.toml` no repositório fonte, o sistema DEVE exigir que o somatório de frontmatters das skills ativas de cada perfil base (`1`, `2` e `3`) seja menor ou igual a `6.500` bytes LF (`SKILL_FRONTMATTER_BUDGET_MAX_BYTES = 6_500`).
2. SE o somatório de frontmatters de qualquer perfil base (`1`, `2` ou `3`) em `harness/catalog.toml` exceder `6.500` bytes LF, ENTÃO o sistema DEVE reportar erro indicando o nível do perfil, o total medido em bytes LF e o limite `6500 B`.

### Requisito 2: Orçamento de frontmatters escalado por perfil para repositórios consumidores (`CTX-01 v2`)

**História:** Como mantenedor de repositórios consumidores multi-pack, quero que `check_context_budget` aplique tetos de frontmatter proporcionais ao perfil declarado em `.harness/config.toml` ou `harness.toml`, para que consumidores Perfil 2 e Perfil 3 passem sem falsos positivos mantendo proteção contra inflação descontrolada.

#### Critérios de Aceite

1. QUANDO `check_structure.py` validar `.agents/skills/` ou `.claude/skills/` de um repositório consumidor com `project.profile = 3` declarado em `.harness/config.toml` ou `harness.toml`, o sistema DEVE aceitar somatório de frontmatters menor ou igual a `14.500` bytes LF em cada diretório avaliado independentemente e reprovar acima de `14.500` bytes LF com mensagem contendo o diretório, o total medido em bytes LF, o limite `14500 B` e o perfil `3`.
2. QUANDO `check_structure.py` validar `.agents/skills/` ou `.claude/skills/` de um repositório consumidor com `project.profile = 2` declarado em `.harness/config.toml` ou `harness.toml`, o sistema DEVE aceitar somatório menor ou igual a `9.500` bytes LF e reprovar acima de `9.500` bytes LF com mensagem contendo o diretório, o total medido em bytes LF, o limite `9500 B` e o perfil `2`.
3. QUANDO `check_structure.py` validar `.agents/skills/` ou `.claude/skills/` de um repositório consumidor com `project.profile = 1`, sem manifesto de configuração, sem chave `project.profile` ou com valor inválido/ilegível/symlink, o sistema DEVE aplicar de modo *fail-closed* o teto conservador de `6.500` bytes LF (Perfil 1) e reprovar acima de `6.500` bytes LF com mensagem contendo o diretório, o total medido em bytes LF, o limite `6500 B` e o perfil `1`.
4. O sistema DEVE ler a configuração do consumidor utilizando exclusivamente a biblioteca padrão do Python (`stdlib-only`), resolvendo `.harness/config.toml` com precedência sobre `harness.toml` via `config.resolve_config_path(root)` e rejeitando symlinks que escapem da raiz do repositório.

### Requisito 3: Registro arquitetural formal da Onda P4 (`ADR-0011`)

**História:** Como mantenedor e contribuidor do Kûara, quero um ADR numerado sequencialmente (`ADR-0011`) documentando as cinco decisões estruturantes da Onda P4, para garantir rastreabilidade de arquitetura e conformidade com a política de mudança de sensores.

#### Critérios de Aceite

1. O sistema DEVE conter `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md` redigido em PT-BR com cabeçalho padrão (`Date`, `Status`, `## Context`, `## Decision`, `## Consequences`).
2. O documento `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md` DEVE formalizar integralmente as decisões `D1` (orçamento de frontmatters por perfil `CTX-01 v2`), `D2` (adição da 54ª skill `ux-ia-workspaces` em regime `constellation` e `group = "web-ui"`), `D3` (Contrato Espacial de 4 Linhas / 2-Pass UI Gate para workspaces multi-painel), `D4` (sensor `check_web_ui.py` em 2 tiers: `Tier A` *fail-closed* e `Tier B` *shrink-only ratchet* via `[web_ui.baseline]` lido por `tomllib` autocontido) e `D5` (selagem humana obrigatória de `harness/baseline.json` no fechamento da onda, com alvo `0.10.0 -> 0.11.0`).

### Requisito 4: Cobertura de testes determinísticos e conformidade de gates

**História:** Como mantenedor do Kûara, quero testes parametrizados determinísticos e todos os sensores da suíte passando sem afrouxamento, para garantir não regressão e prontidão para selagem humana de `harness/baseline.json`.

#### Critérios de Aceite

1. O sistema DEVE incluir testes determinísticos parametrizados em `tests/harness/test_check_structure.py` (usando `tmp_path`, sem rede real, relógio real, `sleep` ou `skip`) cobrindo consumidores Perfil 1 (com manifesto e sem manifesto/inválido), Perfil 2 e Perfil 3 em `.agents/skills/` e `.claude/skills/` tanto no limite exato quanto em estouro de `+1` byte, além da preservação do limite `6.500 B` nos perfis base de `harness/catalog.toml`.
2. QUANDO `uv run pytest tests/harness/test_check_structure.py` e os gates configurados em `harness.toml` e `harness/core.toml` forem executados após a implementação, todos os gates DEVEM retornar código `0` (com exceção exclusiva de `tamper` enquanto a selagem humana de `harness/baseline.json` para `scripts/harness/check_structure.py` aguarda autorização do mantenedor).

## Fora de Escopo

- Editar `harness/baseline.json` ou executar `scripts/harness/check_tamper.py --update` sem autorização explícita do mantenedor humano (`ASI03`).
- Alterar `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou `harness.toml`.
- Criar a skill `ux-ia-workspaces`, atualizar `harness/catalog.toml`, expandir `check_web_ui.py` ou atualizar regras de `web-ui` (escopo das issues `#20` a `#24`).
- Aplicar bump SemVer `0.10.0 -> 0.11.0` ou alterar `CHANGELOG.md` e manifestos de versão (reservado ao fechamento da Onda P4 conforme D5).
