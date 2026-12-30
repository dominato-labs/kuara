# Requisitos: Onda P2-A — Reorganização dos 16 Packs em 3 Camadas, Desacoplamento MCP-03 e Pinning TOFU MCP-02

## Introdução

O catálogo atual do **Kûara** (`kuara`) organiza 16 packs no mesmo nível, combina packs agnósticos de tecnologia com packs específicos de vendor e políticas transversais, possui falsos positivos e falsos negativos na recomendação automática em `catalog.py`, mistura recomendações cruzadas de servidores MCP de terceiros em packs neutros (`MCP-03`) e declara a postura `remote-tofu-sha256` para servidores `streamable-http` sem snapshot SHA-256 em disco (`MCP-02`). Esta especificação define os critérios verificáveis para reorganizar os 16 packs em 3 camadas (Core Packs, Policies declarativas em `[policies]` e namespace `packs-contrib`), desacoplar recomendações de MCP por vendor e implementar verificação TOFU real ou classificação `remote-https-unpinned`, preservando compatibilidade retroativa, governança humana e o runtime `stdlib-only` na versão `0.5.0`.

## Glossário

- **Camada 1 (Core Packs)**: conjunto oficial de 10 packs agnósticos de vendor em `harness/packs/` (`python`, `node`, `web-ui`, `web-bff`, `terraform`, `data-engineering`, `data-contracts`, `api-contracts`, `ai-agents` e `github`).
- **Camada 2 (Policies declarativas)**: políticas transversais opcionais configuradas sob a seção `[policies]` (`[policies.research]` e `[policies.release]`) em `.harness/config.toml` ou `harness.toml`, sem custo `always_on` quando inativas.
- **Camada 3 (`packs-contrib`)**: namespace de contribuição para os 3 packs especializados de vendor (`azure-cloud`, `databricks` e `bi-pbip`), resolvido de forma transparente pelos comandos do Kûara.
- **Alias legado**: identificador de pack anterior à Onda P2-A (`ai-engineering`, `chatbot-agents`, `research-guard`, `release-craft`) aceito em configurações existentes e em `--packs` para manter compatibilidade retroativa.
- **Manifesto Python**: arquivo de definição ou lock de projeto Python (`pyproject.toml`, `requirements*.txt`, `setup.py`, `setup.cfg`, `poetry.lock` ou `Pipfile`).
- **Marcador ODCS**: chave de cabeçalho de contrato de dados Open Data Contract Standard no conteúdo YAML (`apiVersion`, `kind: DataContract`, `dataContractSpecification` ou marcador equivalente ODCS).
- **Snapshot TOFU SHA-256**: registro em disco do hash SHA-256 do payload `tools/list` de um servidor MCP remoto `streamable-http`, usado para detectar alteração não autorizada de schema (*drift*).
- **Classificação honesta de pinning MCP**: rótulo de segurança emitido por `mcp_catalog.py` e `doctor.py` que distingue `remote-tofu-sha256` (hash TOFU presente em disco e íntegro) de `remote-https-unpinned` (servidor remoto sem snapshot TOFU pinado em disco).

## Requisitos

### Requisito 1: Precisão, tradução e documentação do Core Pack `python` (`PACK-01`)

**História:** Como pessoa desenvolvedora que usa o Kûara em repositórios heterogêneos, quero que o pack `python` seja recomendado apenas quando existir manifesto Python, reconheça `poetry.lock` e `Pipfile`, exiba dicas em PT-BR e liste todos os seus gates no catálogo, para evitar falsos positivos em projetos com scripts `.py` avulsos e manter a documentação sincronizada.

#### Critérios de Aceite

1. QUANDO `catalog.py` executar `recommend` em um repositório contendo apenas arquivos `*.py` avulsos sem nenhum manifesto Python (`pyproject.toml`, `requirements*.txt`, `setup.py`, `setup.cfg`, `poetry.lock` ou `Pipfile`), o sistema NÃO DEVE recomendar o pack `python`.
2. QUANDO `catalog.py` executar `recommend` em um repositório contendo `poetry.lock` ou `Pipfile` (além dos manifestos já suportados `pyproject.toml`, `requirements*.txt`, `setup.py` e `setup.cfg`), o sistema DEVE incluir `python` na lista de packs recomendados.
3. ENQUANTO o gate `py-alembic` estiver declarado em `harness/packs/python/pack.toml`, o campo `hint` DEVE estar redigido em português do Brasil (PT-BR), sem frases em inglês.
4. ENQUANTO `docs/CATALOG.md` documentar o Core Pack `python`, a tabela do catálogo DEVE listar exatamente todos os `9` gates do pack `python`, incluindo `py-alembic`.

### Requisito 2: Detecção de lockfiles em `node` (`PACK-02`), ampliação de `web-ui` (`PACK-03`) e detecção independente + gate AST em `web-bff` (`PACK-04`)

**História:** Como pessoa desenvolvedora de aplicações web e BFF, quero que o pack `node` reconheça lockfiles sem falhar na ausência de scripts opcionais, que `web-ui` detecte projetos Angular e arquivos `.html`/`.jsx` fora de `src/`/`app/`, e que `web-bff` funcione em repositórios próprios com verificação AST de cookies e CSRF, para cobrir stacks web reais sem falsos positivos nem falsos negativos.

#### Critérios de Aceite

1. QUANDO um repositório contiver `pnpm-lock.yaml`, `yarn.lock`, `bun.lock`, `bun.lockb` ou `package-lock.json`, o sistema DEVE identificar o gerenciador de pacotes correspondente no catálogo e na execução dos gates do pack `node`.
2. SE um repositório com o pack `node` ativo possuir `package.json` sem os scripts `lint` ou `typecheck`, ENTÃO os gates correspondentes do pack `node` DEVEM concluir sem falso positivo (código de saída `0` ou estado `SKIPPED`), sem exigir que o projeto declare scripts inexistentes.
3. QUANDO `catalog.py` executar `recommend` em um repositório contendo `@angular/core` em `package.json`, um arquivo `angular.json`, ou arquivos `.html` ou `.jsx` fora dos diretórios `src/` e `app/`, o sistema DEVE recomendar o pack `web-ui`.
4. QUANDO `catalog.py` executar `recommend` em um repositório backend independente que não satisfaça os critérios de `web-ui`, mas contenha bibliotecas BFF/Auth ou diretórios `bff`, `routes` ou `app/api` combinados com servidor web ou biblioteca de autenticação, o sistema DEVE recomendar o pack `web-bff`.
5. ONDE o pack `web-bff` (preservando o identificador `web-bff`) estiver habilitado, o sistema DEVE executar um gate determinístico baseado em AST e exclusivamente `stdlib-only` que valide a presença e conformidade de cookies com prefixo `__Host-`, atributos `HttpOnly`, `Secure`, `SameSite` e higiene CSRF/BFF, retornando código de saída diferente de `0` quando detectar violação e `0` quando o código estiver conforme.

### Requisito 3: Ajustes dos Core Packs `terraform` (`PACK-05`), `data-engineering` (`PACK-08`), `data-contracts` (`PACK-10`), `api-contracts` (`PACK-11`) e `github` (`PACK-15`)

**História:** Como pessoa mantenedora de infraestrutura, dados e APIs, quero que `terraform` suporte OpenTofu, `data-engineering` seja agnóstico de vendor, `data-contracts` exija marcador ODCS e `api-contracts` e `github` permaneçam íntegros com documentação exata, para eliminar recomendações incorretas e manter a separação entre Core e vendor.

#### Critérios de Aceite

1. QUANDO um repositório contiver arquivos `*.tofu` (com ou sem arquivos `*.tf`), o comando `recommend` em `catalog.py` DEVE recomendar o pack `terraform`, e o frontmatter `globs` da regra `terraform.md` DEVE incluir o padrão para arquivos `*.tofu`.
2. QUANDO `catalog.py` executar `recommend` em um repositório contendo apenas `databricks.yml` ou dependências `databricks*` sem outros indicadores genéricos de engenharia de dados, o sistema NÃO DEVE recomendar `data-engineering`, removendo `databricks*` de `DATA_ENG_DEPS` e a checagem de `databricks.yml` da heurística de `data-engineering`.
3. QUANDO `catalog.py` inspecionar arquivos `schemas/*.yaml`, `schemas/*.yml`, `contracts/*.yaml` ou `contracts/*.yml` sem marcador ODCS/DataContract no conteúdo (como manifests Kubernetes ou Helm), o sistema NÃO DEVE recomendar `data-contracts`.
4. QUANDO um arquivo YAML inspecionado por `catalog.py` contiver marcador ODCS/DataContract (`apiVersion` com `kind: DataContract` ou `dataContractSpecification`), o sistema DEVE recomendar `data-contracts`.
5. ENQUANTO os Core Packs `api-contracts` e `github` permanecerem na Camada 1, o sistema DEVE preservar 100% dos seus gates e skills existentes sem regressão, e `README.md` DEVE referenciar `rules/github.md` no lugar da referência incorreta `github-ci.md`.

### Requisito 4: Fusão dos packs de IA em `ai-agents` (`PACK-13` + `PACK-14`) com compatibilidade retroativa

**História:** Como pessoa desenvolvedora de sistemas com LLMs e agentes, quero um único Core Pack `ai-agents` que unifique `ai-engineering` e `chatbot-agents` sem skills duplicadas, detecte os principais SDKs de IA e mantenha compatibilidade com projetos existentes, para simplificar a adoção e evitar quebra em repositórios já configurados.

#### Critérios de Aceite

1. ENQUANTO o catálogo oficial da Camada 1 estiver carregado, o sistema DEVE expor o Core Pack `ai-agents` consolidando `ai-engineering` e `chatbot-agents` com `0` skills duplicadas entre si (`mcp-governance`, `secure-rag-design`, `anthropic-claude-api` e skills `chatbot-*`).
2. QUANDO `catalog.py` executar `recommend` em um repositório que declare qualquer uma das dependências `openai`, `google-genai`, `@google/genai`, `litellm`, `pydantic-ai`, `smolagents`, `mastra` ou `@ai-sdk/` (além dos indicadores já suportados anteriormente por `ai-engineering` e `chatbot-agents`), o sistema DEVE recomendar o pack `ai-agents`.
3. SE um projeto referenciar os aliases legados `ai-engineering` ou `chatbot-agents` em `.harness/config.toml`, `harness.toml` ou na flag `--packs`, ENTÃO o sistema DEVE resolver transparentemente a referência para `ai-agents` com código de saída `0`, sem exigir edição manual imediata do projeto consumidor.

### Requisito 5: Camada 2 — Policies declarativas `[policies.research]` (`PACK-07`) e `[policies.release]` (`PACK-16`)

**História:** Como pessoa mantenedora de repositórios, quero habilitar políticas de pesquisa e de release de forma explícita na seção `[policies]` da configuração sem custo `always_on` quando desativadas e sem auto-recomendação indevida, para controlar exatamente quando cada política entra em vigor preservando compatibilidade com nomes antigos.

#### Critérios de Aceite

1. QUANDO um arquivo de configuração declarar a seção `[policies]` com as subseções `[policies.research]` e/ou `[policies.release]`, os módulos `config.py` (`TOP_LEVEL_KEYS`), `init.py`, `verify.py`, `catalog.py` e `check_structure.py` DEVEM aceitar, validar e processar a seção sem emitir erro de chave desconhecida.
2. QUANDO `catalog.py` executar `recommend` em um repositório contendo apenas um arquivo `docs/links.txt` avulso ou apenas um arquivo `CHANGELOG.md` simples, o sistema NÃO DEVE recomendar nem ativar automaticamente `[policies.research]` (`research-guard`) nem `[policies.release]` (`release-craft`).
3. ENQUANTO `[policies.research]` estiver desabilitado ou ausente na configuração do projeto, o sistema NÃO DEVE projetar nem carregar `research-policy.md` como regra `always_on` (`0` bytes adicionados ao contexto `always_on`).
4. QUANDO `[policies.research]` estiver habilitado via `enabled = true` em `.harness/config.toml`/`harness.toml` OU via alias legado `packs = ["research-guard"]` / `--packs research-guard`, o sistema DEVE executar 100% das verificações de `research_guard.py` e disponibilizar `research-policy.md`.
5. QUANDO `[policies.release]` estiver habilitado via `enabled = true` em `.harness/config.toml`/`harness.toml` OU via alias legado `packs = ["release-craft"]` / `--packs release-craft`, o sistema DEVE executar 100% dos `2` gates de `check_changelog.py` (`changelog-sanity` e `version-bump`) e disponibilizar as skills `conventional-commits-pr` e `changelog-patch-notes`.

### Requisito 6: Camada 3 — Namespace `packs-contrib` para packs especializados de vendor (`PACK-06`, `PACK-09`, `PACK-12`)

**História:** Como pessoa mantenedora do Kûara, quero isolar os packs específicos de vendor (`azure-cloud`, `databricks` e `bi-pbip`) em um namespace de contribuição com resolução transparente e heurísticas precisas, para separar o núcleo agnóstico dos packs de ecossistemas proprietários sem quebrar projetos que dependem deles.

#### Critérios de Aceite

1. QUANDO um usuário ou teste invocar `--packs`, `recommend`, inicialização Thin-Repo, inicialização `--vendored`, build de pacote `.whl`/sdist em `_build_backend.py`, `check_structure.py` ou `check_leaks` referenciando `azure-cloud`, `databricks` ou `bi-pbip`, o sistema DEVE resolver os 3 packs a partir do namespace de contribuição (`packs-contrib`) com código de saída `0` e sem exigir caminho físico manual pelo usuário.
2. QUANDO `catalog.py` executar `recommend` em um repositório contendo referências genéricas à palavra `fabric` (como `fabric.js` ou Hyperledger Fabric) sem identificadores Azure, o sistema NÃO DEVE recomendar `azure-cloud`, tendo removido `"fabric"` de `AZURE_WORDS`.
3. QUANDO `catalog.py` executar `recommend` em um repositório contendo qualquer um dos identificadores `microsoft/fabric`, `fabric_workspace`, `fabric-cicd`, `azurerm`, `azuread`, `azapi` ou `azure/login`, o sistema DEVE recomendar `azure-cloud`.
4. ENQUANTO a regra `databricks.md` do pack `databricks` estiver versionada no namespace `packs-contrib`, o campo `globs:` no seu frontmatter NÃO DEVE conter `**/*.py`, mantendo os demais globs específicos de Databricks e com a suíte `tests/harness/test_pack_databricks.py` atualizada e verde.
5. ENQUANTO o pack `bi-pbip` residir no namespace `packs-contrib`, o sistema DEVE preservar 100% dos seus gates (`pbip-sanity`), regra e skills sem regressão funcional.

### Requisito 7: Desacoplamento de recomendações cruzadas de servidores MCP por vendor (`MCP-03`)

**História:** Como pessoa usuária de packs agnósticos de vendor, quero que `terraform`, `data-engineering` e `data-contracts` não recomendem servidores MCP de fornecedores específicos, para que recomendações de servidores externos correspondam apenas ao ecossistema efetivamente adotado no repositório.

#### Critérios de Aceite

1. ENQUANTO `harness/packs/terraform/pack.toml` declarar recomendações de servidores MCP, a lista NÃO DEVE conter `"microsoft-learn"`, que DEVE permanecer declarada apenas nos packs de vendor aplicáveis (`azure-cloud` e `bi-pbip`).
2. ENQUANTO `harness/packs/data-engineering/pack.toml` e `harness/packs/data-contracts/pack.toml` declararem recomendações de servidores MCP, nenhuma dessas listas DEVE conter `"databricks-devhub-docs"` ou `"databricks-unity-gateway"`, que DEVEM permanecer declarados no pack `databricks`.
3. QUANDO a suíte `tests/harness/test_mcp_catalog.py` for executada via `pytest`, todos os testes atualizados que verificam o desacoplamento `MCP-03` DEVEM passar com código de saída `0`.

### Requisito 8: Pinning TOFU real de schemas MCP (`--verify-mcp-schemas`) e classificação honesta (`MCP-02`)

**História:** Como pessoa engenheira de segurança, quero que servidores MCP remotos `streamable-http` sem snapshot SHA-256 em disco sejam classificados explicitamente como `remote-https-unpinned` e que o comando `--verify-mcp-schemas` valide hashes TOFU reais em disco contra o payload `tools/list`, para eliminar falsas garantias de integridade e detectar *drift* de schema de forma determinística.

#### Critérios de Aceite

1. SE um servidor MCP remoto `streamable-http` em `harness/mcp-catalog.toml` ou na configuração inspecionada por `mcp_catalog.py` e `doctor.py` não possuir snapshot/hash TOFU SHA-256 gravado em disco, ENTÃO o sistema DEVE classificá-lo explicitamente como `remote-https-unpinned` e NÃO DEVE classificá-lo como `remote-tofu-sha256`.
2. QUANDO um servidor MCP remoto `streamable-http` possuir snapshot/hash TOFU SHA-256 gravado em disco e o hash calculado sobre o payload `tools/list` coincidir com o hash pinado, o sistema DEVE classificá-lo como `remote-tofu-sha256`.
3. QUANDO `doctor.py --verify-mcp-schemas` ou `kuara doctor --verify-mcp-schemas` for executado contra um snapshot/payload `tools/list` cujo hash SHA-256 divergir do hash TOFU pinado em disco, o sistema DEVE reportar divergência (*drift*) indicando o identificador do servidor e os hashes esperados/observados e retornar código de saída diferente de `0`.
4. QUANDO os testes unitários em `tests/harness/test_doctor.py` e `tests/harness/test_mcp_catalog.py` forem executados, a verificação de classificação (`remote-https-unpinned` vs `remote-tofu-sha256`) e detecção de *drift* DEVE executar de forma 100% determinística em disco local sem realizar chamadas de rede.

### Requisito 9: Preservação de invariantes, governança humana, documentação e release `0.5.0`

**História:** Como pessoa mantenedora do Kûara, quero que a Onda P2-A preserve todas as skills, guardas, hooks e o runtime `stdlib-only`, respeite os arquivos sob governança humana, registre o `ADR-0007` e sincronize a versão para `0.5.0`, para garantir estabilidade e rastreabilidade completa da entrega.

#### Critérios de Aceite

1. ENQUANTO a entrega da Onda P2-A estiver concluída, o repositório DEVE preservar exatamente `52` skills em PT-BR, `10` guardas *fail-closed*, `4` hooks e `[project] dependencies = []` (runtime `stdlib-only`, sem imports de terceiros em `scripts/harness/`).
2. ENQUANTO a Onda P2-A for implementada por agentes, `0` linhas DEVEM ser alteradas nos arquivos protegidos por governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json`), em conformidade com `ADR-0001`, `ADR-0005` e `ADR-0006`.
3. QUANDO a Onda P2-A estiver concluída, o repositório DEVE conter um documento `docs/adr/0007-*.md` registrando as decisões das 3 camadas, `MCP-03` e `MCP-02`, manter `README.md` e `docs/CATALOG.md` atualizados com a nova taxonomia e apresentar a versão `0.5.0` sincronizada em todos os arquivos verificados pelo gate `changelog-version-sync`.
4. QUANDO `uv run python scripts/harness/verify.py` for executado após a última edição da Onda P2-A, todos os `15/15` gates DEVEM concluir com `ALL GATES PASSED` e código de saída `0` tanto em Windows quanto em Linux CI.

## Fora de Escopo

- **Onda P2-B (`v0.6.0`) — Integração de ferramentas externas (`TOOL-01`..`TOOL-09`)**: padrão *Prefer Binary, Fallback stdlib* envolvendo `zizmor`, `actionlint`, `gitleaks`, `trufflehog`, `ty`/`basedpyright`, `osv-scanner`, `biome`/`oxlint`/`knip`, `@axe-core/playwright`, `tflint`/`trivy`, `oasdiff`/`vacuum`, `Tabular Editor CLI` e `promptfoo`, pois pertencem à próxima onda após a estabilização das 3 camadas.
- **Onda P3 — Engenharia de contexto e avaliação de skills (`CTX-01`..`CTX-05`)**: teto agregado `Quente+Morna`, polaridade negativa `52/52`, fatiamento de `SKILL.md > 5 KB`, `skills-ref`, `tests/skill_evals/` e Delta Specs, reservados para etapa posterior.
- **Instalação global do plugin (Etapa 4)**: qualquer instalação ou alteração em `~/.gemini/config/` ou `~/.claude/` permanece ação manual exclusiva do humano.
- **Novos servidores MCP no catálogo**: adição de servidores além dos `14` já presentes em `harness/mcp-catalog.toml` (`MCP-04` já entregue).
