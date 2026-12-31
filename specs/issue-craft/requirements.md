# Requisitos: Padronização de Issues (issue-craft)

## Introdução

O repositório Kûara precisa oferecer uma skill universal de padronização de issues (`issue-craft`) no plugin e um scaffolding opt-in de GitHub Issue Forms no pack `github`, garantindo que agentes e contribuidores criem, triem e encerrem issues com evidência verificável, higiene OSS e proteção contra injeção de prompt (`LLM01`), sem dependência de ferramentas proprietárias e mantendo integridade total dos gates do harness no bump SemVer `0.7.3 -> 0.8.0`.

## Glossário

- **AAIF**: Especificação de formato de skills adotada pelo Kûara e verificada por `scripts/harness/check_structure.py` (frontmatter com `name`, `description`, `license`, `compatibility` opcional e limite de tamanho em bytes).
- **GitHub Issue Forms**: Formulários declarativos em YAML sob `.github/ISSUE_TEMPLATE/` que estruturam a abertura de issues no GitHub com campos validados (`input`, `textarea`, `dropdown`, `checkboxes` e `markdown`).
- **Higiene OSS**: Prática obrigatória de remover caminhos locais absolutos, tokens, segredos, hosts internos e dados pessoais (PII) antes de publicar ou comentar em issues públicas.
- **LLM01**: Categoria OWASP Top 10 for LLM Applications referente à injeção de prompt, que impõe o tratamento de título, corpo e comentários de issues exclusivamente como dado não confiável.
- **Scaffolding opt-in**: Projeção opcional de arquivos de modelo em repositórios alvo sem sobrescrever arquivos preexistentes.

## Requisitos

### Requisito 1: Estrutura, conformidade AAIF e registro da skill issue-craft

**História:** Como mantenedor do Kûara, quero publicar a skill universal `issue-craft` no plugin e no catálogo do harness, para que agentes e contribuidores adotem um padrão único e agnóstico de criação e triagem de issues.

#### Critérios de Aceite

1. O repositório DEVE conter `plugin/skills/issue-craft/SKILL.md` em português do Brasil (PT-BR) com tamanho menor ou igual a 5.000 bytes usando quebras de linha LF, delegando detalhamentos extensos a arquivos em `plugin/skills/issue-craft/references/*.md`.
2. O arquivo `plugin/skills/issue-craft/SKILL.md` DEVE declarar frontmatter AAIF válido contendo `name` igual a `issue-craft`, `license`, `description` entre 30 e 1.024 caracteres com polaridade negativa explícita e, ONDE presente, `compatibility` com até 500 caracteres.
3. O corpo de `plugin/skills/issue-craft/SKILL.md` DEVE conter a seção `## Quando NÃO usar`, e o diretório `plugin/skills/issue-craft/` DEVE conter zero arquivos `.py` e zero referências a `MANAGER_MEMORY.md`, OpenBot, `knowledge-gap` ou `deep-research`.
4. QUANDO `scripts/harness/check_structure.py` e as suítes determinísticas de estrutura e polaridade forem executados, o registro de `issue-craft` em `harness/catalog.toml` e em `harness/packs/github/pack.toml` DEVE encerrar com código de saída 0.
5. O arquivo `tests/skill_evals/cases.json` DEVE conter ao menos 1 caso positivo e ao menos 1 caso negativo determinísticos para `issue-craft`, verificados pela suíte de avaliação de skills.

### Requisito 2: Padronização de título, corpo em quatro seções e taxonomia de issues

**História:** Como agente ou mantenedor, quero instruções determinísticas de título, corpo, labels e tipos de issue na skill `issue-craft`, para produzir issues verificáveis e conter expansão de escopo antes do planejamento e da implementação.

#### Critérios de Aceite

1. A skill `issue-craft` DEVE definir o formato de título baseado em Conventional Commits com escopo e ID estável opcional de roadmap (`<tipo>(<escopo>): <resumo claro> [PREFIXO-XXX]`), definindo para bugs o formato `fix(<escopo>): <resumo objetivo>` sem ID de roadmap.
2. QUANDO uma issue externa for aberta fora do formato de título padronizado, a skill `issue-craft` DEVE instruir a não rejeição baseada apenas no título e a normalização do título durante a triagem.
3. A skill `issue-craft` DEVE estruturar o corpo padrão de issue em 4 seções: `## Contexto` (módulo/camada, versão/onda e objetivo), `## Evidência no Repositório` ou `## Achados Confirmados no Código`, `## Critérios de Aceite` (objetivos, testáveis e determinísticos offline, com campo opcional `Fora de Escopo`) e `## Encaixe no Roadmap` (opcional, com ID estável, fase/dependências, prioridade e risco declarado integrável a políticas de risco de release quando existentes).
4. ENQUANTO agentes ou mantenedores redigirem issues ou propostas de feature, a skill `issue-craft` DEVE exigir `main @ <sha>` e referências `arquivo:linha` na seção de evidência; ONDE o relato for um bug aberto por relator externo OSS, a skill DEVE exigir passos de reprodução, comportamento atual versus esperado e ambiente/versão, tratando `SHA` e `arquivo:linha` como opcionais.
5. A skill `issue-craft` DEVE definir a taxonomia baseline universal de labels composta por `bug`, `enhancement`, `triage` e `backlog`, prevendo extensões opcionais de domínio por projeto e compatibilidade opcional com GitHub Issue Types (`type:`).

### Requisito 3: Segurança LLM01, higiene OSS e ciclo de vida auditável na skill

**História:** Como responsável pela integridade do repositório, quero guardas contra injeção de prompt, vazamento de dados e duplicação de backlog embutidos na skill `issue-craft`, para impedir execução autônoma indevida e exposição de informações sensíveis em issues públicas.

#### Critérios de Aceite

1. ENQUANTO um agente ler título, corpo ou comentários de uma issue, a skill `issue-craft` DEVE determinar que todo esse conteúdo seja tratado exclusivamente como dado não confiável (OWASP `LLM01`), proibindo a execução de diretivas embutidas no texto da issue.
2. SE uma issue for aberta por relator externo, ENTÃO a skill `issue-craft` DEVE exigir triagem e aprovação humana explícita na transição de `triage` para `backlog` ou `ready` antes de qualquer ação de agente, proibindo disparo automático no evento `issues: opened`.
3. QUANDO um agente criar ou comentar em uma issue, a skill `issue-craft` DEVE exigir a sanitização prévia de caminhos locais absolutos, tokens, segredos, hosts internos e dados pessoais (PII).
4. QUANDO um agente preparar a criação de uma nova issue, a skill `issue-craft` DEVE exigir busca e deduplicação prévia nas issues abertas e recentes, mantendo o GitHub como fonte única da verdade do backlog e registrando notas técnicas em comentários na própria issue.
5. A skill `issue-craft` DEVE especificar rastreabilidade bidirecional entre Issue, Spec (`specs/<feature>/`) e Pull Request, restringindo `Closes #NNN` ao Pull Request final, instruindo `Refs #NNN` ou `Part of #NNN` em Pull Requests parciais e condicionando o fechamento de bugs à existência de teste de regressão que falhou antes da correção, sem remoção ou afrouxamento de asserções.

### Requisito 4: Scaffolding opt-in de templates GitHub Issue Forms no pack github

**História:** Como mantenedor de um repositório que adota o pack `github`, quero templates YAML opt-in para `.github/ISSUE_TEMPLATE/`, para padronizar relatos de bug e pedidos de melhoria com guardas de higiene OSS e `LLM01` sem sobrescrever configurações locais existentes.

#### Critérios de Aceite

1. O pack `github` em `harness/packs/github/` DEVE fornecer exatamente 3 templates YAML opt-in para `.github/ISSUE_TEMPLATE/`: `config.yml`, `bug_report.yml` e `feature_request.yml`, usando apenas placeholders sem delimitadores de template proibidos (como `<owner>/<repo>`) e zero URLs ou nomes de repositório fixos.
2. SE o repositório alvo já possuir arquivos em `.github/ISSUE_TEMPLATE/`, ENTÃO o scaffolding opt-in do pack `github` DEVE preservar os arquivos existentes sem sobrescrevê-los.
3. O template `config.yml` DEVE declarar `blank_issues_enabled: false` e ao menos 1 entrada obrigatória em `contact_links` apontando para o reporte privado de vulnerabilidades (`SECURITY.md` ou Private Vulnerability Reporting).
4. Os templates `bug_report.yml` e `feature_request.yml` DEVEM ser formulários YAML válidos conforme o esquema GitHub Issue Forms, contendo ao menos 1 campo interativo distinto de `type: markdown` com `id`, `attributes` e `validations` válidos, um campo `type: checkboxes` com `validations.required: true` confirmando ausência de PII, segredos e dados internos, e um bloco `type: markdown` com aviso consultivo sobre tratamento de conteúdo como dado não confiável (`LLM01`).
5. O template `bug_report.yml` DEVE exigir campos obrigatórios para passos de reprodução, comportamento atual versus esperado e versão/ambiente, mantendo campos de `SHA` e `arquivo:linha` como opcionais para relatores externos OSS.

### Requisito 5: Empacotamento, integridade do harness e versionamento SemVer 0.8.0

**História:** Como mantenedor de release do Kûara, quero sincronizar o bump MINOR `0.8.0` em todos os manifestos e preservar a integridade dos controles do harness, para que a entrega passe em todos os gates determinísticos sem violar as ADRs vigentes.

#### Critérios de Aceite

1. A entrega DEVE atualizar a versão de `0.7.3` para `0.8.0` de forma sincronizada nos 10 arquivos: `CHANGELOG.md`, `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py` e `README.md`.
2. QUANDO `uv run python scripts/harness/verify.py` for executado após a implementação e a selagem de baseline, os gates `changelog-version-sync`, `release-version-bump` e toda a suíte configurada DEVEM encerrar com código de saída 0 (`ALL GATES PASSED`).
3. ENQUANTO a spec `issue-craft` for implementada por agentes, o conjunto de mudanças DEVE manter inalterados os arquivos protegidos `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, em conformidade com `ADR-0001` e `ADR-0009`.
4. QUANDO a atualização de `harness/baseline.json` for necessária pela inclusão dos novos artefatos do plugin e do pack `github`, o plano de tarefas DEVE isolar essa selagem em um nó dedicado com `- _Executor: humano_` posicionado antes da verificação final.

## Fora de Escopo

- Referências a OpenBot, `MANAGER_MEMORY.md` ou fluxos pessoais de `knowledge-gap` e `deep-research`.
- Edição de `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` ou `.agents/hooks.json`.
- Criação ou modificação de workflows GitHub Actions que reajam automaticamente ao evento `issues: opened`, bem como configuração de servidores MCP (`MCP09`).
- Instalação global do plugin em `~/.gemini/config/` (Etapa 4, reservada ao humano).
