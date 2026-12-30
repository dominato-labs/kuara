# Requisitos: Onda P3 — Orçamento Agregado de Contexto, Conformidade AAIF, Delta Specs e Skill Evals (`v0.7.0`)

## Introdução

A Onda P3 conclui a migração open source do **Kûara** (`kuara`, `v0.6.0 -> v0.7.0`) atacando a última lacuna da auditoria arquitetural (`CTX-01`..`CTX-05`, Delta Specs brownfield e captura de soluções em `docs/solutions/`). Hoje `scripts/harness/check_structure.py` valida apenas tetos individuais por arquivo (`24.000 B`), `22/52` skills possuem `SKILL.md > 5.000 B` (com pico de `17.375 B` em `harness-setup`), `44/52` skills não declaram fronteira negativa no `description` YAML (`51/52` sem cláusula de exclusão no corpo), `0/52` declaram `compatibility:`, não há validação AAIF/`agentskills.io` nem suporte a Delta Specs em `validate_spec.py`, e não existe suíte determinística `tests/skill_evals/` para precisão e revocação de disparo das `52` skills. Esta entrega fecha todas essas lacunas mantendo **100% do idioma PT-BR** (rejeição explícita de tradução para inglês), **100% da paridade comportamental** (`52` skills, `3` camadas de packs/policies, `10` guardas *fail-closed*, `4` hooks), runtime **`stdlib-only`** e governança humana dos controles protegidos (`ADR-0001`..`ADR-0008`).

## Glossário

- **Orçamento Agregado (`Quente + Morna`):** soma em bytes normalizados LF (`\r\n -> \n`) dos arquivos carregados no boot base de um consumidor (`harness/templates/AGENTS.md` + `4` regras core de `plugin/rules/` + `4` templates `project-owned` em `harness/templates/{product,tech,structure,anti-patterns}.md`), além da soma dos frontmatters YAML das skills ativas por perfil (`1`, `2`, `3`).
- **Polaridade Negativa (`CTX-02`):** declaração explícita de quando a skill **NÃO** deve ser acionada, presente tanto no campo `description` do frontmatter YAML quanto em seção/cláusula explícita no corpo do `SKILL.md` em PT-BR.
- **Bundle de Skill:** conjunto de `SKILL.md` + `references/*.md` + `resources/*.md` sob `plugin/skills/<slug>/`.
- **Conformidade AAIF / `agentskills.io`:** aderência ao esquema aberto de `SKILL.md` (`name`, `description` `30..1024` chars, `license`, `compatibility` opcional quando há dependências de runtime/hooks/ferramentas, corpo `<= 5.000 B` LF via Progressive Disclosure) validada por verificador `stdlib-only` embutido e, opcionalmente, pelo binário `skills-ref` no `PATH` (*Prefer Binary, Fallback `stdlib`*).
- **Delta Spec Brownfield:** extensão opcional em `requirements.md` de uma spec usando cabeçalhos estruturados `## ADDED`, `## MODIFIED` e `## REMOVED` para registrar deltas incrementais em sistemas existentes sem quebrar o validador de specs.
- **Skill Eval Determinístico:** caso de teste estruturado em `tests/skill_evals/` que avalia prompts positivos (disparo esperado) e negativos (não disparo alinhado a `CTX-02`) das `52` skills e obediência às regras críticas, 100% offline e sem chamadas de rede ou LLM em CI.

## Requisitos

### Requisito 1: Gate de Orçamento Agregado de Contexto (`P3.1` / `CTX-01`)

**História:** Como mantenedor do Kûara, quero um gate determinístico em `scripts/harness/check_structure.py` que limite o orçamento agregado de contexto (`Quente + Morna` e soma de frontmatters de skills ativas), para evitar regressões silenciosas de estouro de janela nos perfis e projetos consumidores.

#### Critérios de Aceite

1. QUANDO `scripts/harness/check_structure.py` executar sobre o repositório canônico, o sistema DEVE medir em bytes LF (`\r\n -> \n`) o orçamento base `Quente + Morna` (`harness/templates/AGENTS.md` + `plugin/rules/{ai-security,behavior,security,testing}.md` + `harness/templates/{product,tech,structure,anti-patterns}.md`) e reprovar com mensagem contendo o valor medido e o teto SE a soma exceder `48.000` bytes.
2. QUANDO `scripts/harness/check_structure.py` executar sobre o repositório canônico, o sistema DEVE medir em bytes LF a soma dos frontmatters YAML das skills ativas de cada perfil base (`1`/`essential`, `2`/`standard`, `3`/`platform` conforme `harness/catalog.toml`) e reprovar SE qualquer perfil base exceder `6.500` bytes (`~1.750` tokens estimados).
3. QUANDO `scripts/harness/check_structure.py` executar sobre um repositório consumidor que possua `.agents/skills/` ou `.claude/skills/`, o sistema DEVE somar os frontmatters YAML das skills instaladas e reprovar SE o total exceder `6.500` bytes.
4. QUANDO `scripts/harness/check_structure.py` validar `harness/packs-contrib/databricks/rules/databricks.md`, o sistema DEVE verificar que `globs:` não contém `**/*.py`, prevenindo regressão da colisão tripla de contexto em arquivos Python.
5. O sistema DEVE cobrir os cenários de aprovação e reprovação dos tetos `48.000` bytes e `6.500` bytes e a proteção de `databricks.md` em `tests/harness/test_check_structure.py` usando `tmp_path` sem rede real nem `sleep`.

### Requisito 2: Polaridade Negativa Obrigatória nas `52/52` Skills (`P3.2` / `CTX-02`)

**História:** Como usuário do Kûara, quero que todas as `52` skills declarem fronteiras negativas explícitas em PT-BR no frontmatter `description` e no corpo do `SKILL.md`, para reduzir disparos falsos positivos entre skills de domínios adjacentes.

#### Critérios de Aceite

1. O sistema DEVE conter cláusula de exclusão negativa explícita em PT-BR (por exemplo `Não use para...`, `Não se aplica a...`, `Exceto...` ou `Fora de escopo:`) no campo `description` do frontmatter YAML em `52` de `52` arquivos `plugin/skills/*/SKILL.md`, mantendo `30 <= len(description) <= 1024` caracteres e `yaml_problems() == []`.
2. O sistema DEVE conter seção ou cláusula explícita de exclusão negativa no corpo Markdown (`Quando NÃO usar` ou equivalente normativo em PT-BR) em `52` de `52` arquivos `plugin/skills/*/SKILL.md`.
3. QUANDO `scripts/harness/check_structure.py` validar qualquer skill sob `plugin/skills/`, `.agents/skills/` ou `.claude/skills/`, o sistema DEVE reprovar com o slug da skill SE faltar polaridade negativa no `description` ou no corpo do `SKILL.md`.
4. O sistema DEVE incluir a suíte `tests/harness/test_skill_polarity.py` validando `52/52` skills reais do repositório e casos sintéticos negativos em `tmp_path`, garantindo taxa de `0` falhas.

### Requisito 3: Progressive Disclosure (`SKILL.md <= 5.000 B`), `compatibility:`, Conformidade AAIF/`skills-ref` e Enxugamento PT-BR (`P3.2` / `CTX-03` + `CTX-05`)

**História:** Como mantenedor do Kûara, quero que todas as `52` skills respeitem o teto `<= 5.000` bytes no `SKILL.md` com detalhes em `references/`, declarem `compatibility:` quando exigirem hooks/scripts/ferramentas e passem na validação AAIF/`agentskills.io`, enquanto `plugin/rules/*.md` é enxugado em PT-BR sem perda normativa.

#### Critérios de Aceite

1. O sistema DEVE manter `<= 5.000` bytes LF em `52` de `52` arquivos `plugin/skills/*/SKILL.md`, movendo checklists extensos, exemplos e tabelas detalhadas das `22` skills que hoje excedem `5.000` bytes para arquivos `references/*.md` em **PT-BR** referenciados pelo respectivo `SKILL.md`, preservando `100%` das diretrizes normativas.
2. O sistema DEVE atualizar os testes em `tests/harness/test_rule_content.py` que hoje leem apenas `SKILL.md` para usar leitura combinada do bundle (`SKILL.md` + `references/*.md` + `resources/*.md`) quando o conteúdo normativo foi fatiado, mantendo `100%` das asserções normativas sem afrouxar nem remover nenhuma verificação.
3. O sistema DEVE declarar o campo `compatibility:` no frontmatter YAML (string `<= 500` caracteres passando `yaml_problems()`) em todas as skills que exigem hooks, scripts do harness ou ferramentas externas (incluindo as skills com `external_requirements` em `harness/catalog.toml` e as que invocam `validate_spec.py`, `spec_sync.py`, `ecosystem_ops.py` ou `verify.py`).
4. QUANDO `scripts/harness/check_structure.py` validar `plugin/skills/*/SKILL.md`, o sistema DEVE executar validação de conformidade AAIF/`agentskills.io` `stdlib-only` (limite `<= 5.000` bytes LF em `SKILL.md`, chaves permitidas de frontmatter incluindo `name`, `description`, `license`, `compatibility`, `metadata`, `allowed-tools`, tamanho de `compatibility <= 500` caracteres e existência de links relativos em `SKILL.md` e `references/*.md`) e, ONDE o binário `skills-ref` estiver disponível no `PATH`, DEVE invocá-lo via padrão *Prefer Binary, Fallback `stdlib`* (`shell=False`, `timeout` explícito, sem rede e sem `npx -y`/`uvx`/`@latest`), fazendo fallback determinístico para o validador `stdlib-only` SE o binário estiver ausente.
5. O sistema DEVE enxugar `plugin/rules/*.md` exclusivamente em **PT-BR** (zero tradução para inglês), reduzindo o total das `4` regras core (`ai-security.md`, `behavior.md`, `security.md`, `testing.md`) abaixo dos `24.638` bytes LF atuais sem falhar nenhuma asserção de `tests/harness/test_rule_content.py`.
6. O sistema DEVE manter todas as `52` skills, todas as regras (`plugin/rules/`, `harness/packs*/`, `harness/policies/`) e todos os `5` subagentes (`plugin/agents/*.md`) em **português do Brasil (PT-BR)**.

### Requisito 4: Delta Specs Brownfield e Camada Fria `docs/solutions/` (`P3.3`)

**História:** Como desenvolvedor trabalhando em bases brownfield, quero registrar deltas `ADDED` / `MODIFIED` / `REMOVED` em specs e consultar soluções resolvidas em `docs/solutions/`, para evoluir sistemas existentes sem multiplicar pastas mortas ou repetir diagnósticos.

#### Critérios de Aceite

1. QUANDO um arquivo `requirements.md` contiver seções opcionais de Delta Spec (`## ADDED`, `## MODIFIED` ou `## REMOVED`, com prefixo numérico opcional), `scripts/harness/validate_spec.py` DEVE validar que cada seção delta presente não está vazia (contém ao menos um item de lista ou sub-requisito), que não há seções delta duplicadas e que os critérios EARS e `## Fora de Escopo` permanecem válidos, imprimindo `SPEC VALID` em caso de conformidade.
2. SE uma seção de Delta Spec (`## ADDED`, `## MODIFIED` ou `## REMOVED`) estiver vazia ou duplicada em `requirements.md`, ENTÃO `scripts/harness/validate_spec.py` DEVE retornar código de saída diferente de `0` com mensagem identificando a seção delta inválida.
3. QUANDO `scripts/harness/validate_spec.py --all` executar sobre as `5` specs existentes (`wave-p0-hardening`, `wave-p1a-marketplace-thin-repo`, `wave-p1b-arch-refactor-fleet`, `wave-p2a-packs-3layers-mcp02`, `wave-p2b-prefer-binary-fallback`), o sistema DEVE continuar retornando `SPEC VALID` para `5` de `5` specs sem exigir seções delta em specs tradicionais.
4. O sistema DEVE manter `scripts/harness/validate_spec.py` 100% `stdlib-only` e standalone (`python -I -X utf8`), preservando a materialização determinística de `plugin/scripts/validate_spec.py` por `src/kuara/_build_backend.py` e cobrindo Delta Specs em `tests/harness/test_validate_spec.py`.
5. O sistema DEVE padronizar o diretório opcional `docs/solutions/` contendo `docs/solutions/README.md` e `docs/solutions/_template.md` em PT-BR (camada fria consultável por `researcher`/`planner`), mantendo `scripts/harness/check_structure.py` verde.

### Requisito 5: Suíte Determinística `tests/skill_evals/` (`P3.4` / `CTX-04`)

**História:** Como mantenedor do Kûara, quero uma suíte determinística `tests/skill_evals/` cobrindo todas as `52` skills e regras críticas, para detectar regressões de trigger precision/recall e obediência em CI sem chamadas de rede ou custo de LLM.

#### Critérios de Aceite

1. O sistema DEVE criar `tests/skill_evals/` contendo catálogo estruturado (JSON/YAML `stdlib`-legível, exportável para `promptfoo` / `agent-skills-eval`) com ao menos `1` prompt positivo (que DEVE acionar a skill) e `1` prompt negativo alinhado a `CTX-02` (que NÃO DEVE acioná-la) para cada uma das `52` skills (`>= 104` casos de disparo no total).
2. O sistema DEVE incluir em `tests/skill_evals/` casos determinísticos de obediência às regras críticas do Kûara (zero credenciais hardcoded, conteúdo externo como dado, polaridade negativa, idioma PT-BR e `stdlib-only`), validados contra os metadados e contratos reais das skills e regras em disco.
3. QUANDO `uv run pytest tests/skill_evals/` e `uv run pytest` (acionado por `harness.toml`) executarem em ambiente offline sem acesso à rede e sem API keys, o sistema DEVE executar todos os testes de `tests/skill_evals/` com código de saída `0` e `0` skips.
4. QUANDO os gates `test-determinism` e `test-integrity` executarem sobre `tests/`, o sistema DEVE aprovar todos os arquivos em `tests/skill_evals/` com código de saída `0` (sem rede real, sem relógio real, sem `sleep`, sem `# type: ignore` sem justificativa `>= 10` caracteres).

### Requisito 6: Governança, `ADR-0009`, Preservação Comportamental e Release `0.7.0` (`P3.5`)

**História:** Como mantenedor do Kûara, quero registrar todas as decisões arquiteturais da Onda P3 no `ADR-0009`, sincronizar documentação e versão `0.7.0` e isolar a selagem humana de `harness/baseline.json`, para fechar a migração open source com rastreabilidade integral.

#### Critérios de Aceite

1. O sistema DEVE adicionar `docs/adr/0009-wave-p3-context-aaif-evals.md` no formato padrão de `docs/adr/0001`..`0008` documentando o orçamento agregado (`CTX-01`), polaridade negativa (`CTX-02`), Progressive Disclosure + AAIF/`skills-ref` (`CTX-03`), enxugamento PT-BR (`CTX-05`), Delta Specs + `docs/solutions/` e `tests/skill_evals/` (`CTX-04`).
2. O sistema DEVE preservar `0` linhas modificadas em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, mantendo `[project] dependencies = []`, `[build-system] requires = []`, `52` skills, `3` camadas (`10` Core + `3` Contrib + `2` Policies), `10` guardas *fail-closed* e `4` hooks.
3. O sistema DEVE manter a versão `0.6.0` nas fatias intermediárias (para `changelog-version-sync` permanecer verde) e aplicar o bump sincronizado `0.6.0 -> 0.7.0` em `pyproject.toml`, `src/kuara/__init__.py`, `scripts/harness/doctor.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `README.md`, `CHANGELOG.md`, `docs/CATALOG.md`, `uv.lock` e testes de sincronia de versão apenas na fatia final pré-humana.
4. O sistema DEVE isolar a atualização de `harness/baseline.json` (`uv run python scripts/harness/check_tamper.py --update`) em uma única tarefa dedicada com `- _Executor: humano_` em `tasks.md`.
5. QUANDO a fatia humana concluir e `uv run python scripts/harness/verify.py` executar, o sistema DEVE retornar `ALL GATES PASSED` (`15/15` gates verdes), seguido de auditorias independentes `code-reviewer` e `security-auditor` com `VEREDITO: PASS`.

## Fora de Escopo

- **Tradução de skills, regras ou subagentes para inglês (`CTX-05` EN):** rejeitada explicitamente por decisão arquitetural fechada; todo conteúdo normativo permanece em PT-BR.
- **Etapa 4 (instalação global do plugin em `~/.gemini/config/` ou `~/.claude/`):** permanece 100% manual pelo mantenedor humano fora desta sessão.
- **Chamadas reais a LLMs, APIs pagas ou execução online de `promptfoo`/`skills-ref` via rede no CI:** a suíte `tests/skill_evals/` roda 100% offline/determinística; execução contra LLMs reais é apenas opcional e externa ao CI.
- **Edição de controles sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`) ou atualização autônoma de `harness/baseline.json`:** estritamente proibidas a agentes (`ADR-0001`..`ADR-0008`).
- **Criação de subpacotes aninhados sob `scripts/harness/` ou adição de dependências Python em runtime/build:** `[project] dependencies = []` e `[build-system] requires = []` permanecem inalterados.
