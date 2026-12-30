# Requisitos: Onda P2-B — Padrão "Prefer Binary, Fallback `stdlib`" (v0.6.0)

## Introdução

Esta especificação define a Onda P2-B do Kûara (`0.5.0 -> 0.6.0`, `ADR-0008`), que introduz o padrão arquitetural **Prefer Binary, Fallback `stdlib`** nos 9 domínios de gates (`TOOL-01` a `TOOL-09`). Quando binários especializados já estiverem instalados localmente no ambiente (`PATH` ou `<project_root>/node_modules/.bin/`), os gates utilizam essas ferramentas em modo seguro e determinístico; quando estiverem ausentes, os verificadores `stdlib-only` do Kûara continuam operando integralmente sem exigir instalação de dependências, preservando todas as regras exclusivas do Kûara, os invariantes de segurança e a compatibilidade com Windows e Linux.

## Glossário

- **Prefer Binary, Fallback `stdlib`**: padrão de execução em que um gate descobre opcionalmente um binário especializado local já instalado e, na ausência dele, executa integralmente o verificador `stdlib-only` (ou conclui com código de saída `0` e aviso informativo quando a etapa for exclusivamente complementar), sem nunca acionar instalação automática.
- **Descoberta Segura de Binário**: resolução de executável exclusivamente via `shutil.which` no `PATH` ou caminho contido sob `<project_root>/node_modules/.bin/` com verificação de ausência de symlink fora da raiz e contenção por `resolve().is_relative_to(resolved_root)`.
- **Regra Exclusiva do Kûara**: verificação proprietária do harness que não é substituída por binário externo e executa sempre, incluindo `FINOPS-001..010`, `AGENT-CI-001..004`, `secret_in_write`, waivers `[[audit.exceptions]]`, determinismo de testes, `terraform_guard.py`, sidecars `.sha256`, `check_pbip_sanity.py` e `check_ai_query_guard.py`.
- **Controles sob Governança Humana**: arquivos protegidos contra edição por agentes (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json`), cuja modificação exige execução exclusiva por humano.
- **Fallback Zero-Install**: execução completa de um gate usando apenas a biblioteca padrão do Python `>= 3.11`, com `PATH` isolado ou vazio, sem rede e sem falha por binário externo ausente.

## Requisitos

### Requisito 1: `TOOL-01` — Workflows GitHub com `zizmor` e `actionlint` opcionais (`harness/packs/github/`)

**História:** Como mantenedor de repositórios com GitHub Actions, quero que `harness/packs/github/scripts/check_github_workflows.py` execute `zizmor` e `actionlint` quando presentes no `PATH`, mantendo sempre as regras exclusivas do Kûara e o fallback `stdlib`, para ampliar a cobertura de análise de pipelines sem quebrar ambientes zero-install.

#### Critérios de Aceite

1. QUANDO `zizmor` e/ou `actionlint` estiverem disponíveis no `PATH`, o gate `github-workflows-lint` em `harness/packs/github/scripts/check_github_workflows.py` DEVE invocá-los via `subprocess.run` com lista `argv`, `shell=False` e `timeout` explícito sobre os arquivos `.github/workflows/*.y*ml` e reportar cada achado com código de saída `1` quando houver violação.
2. ENQUANTO `zizmor` e/ou `actionlint` estiverem presentes no `PATH`, o gate `github-workflows-lint` DEVE continuar executando integralmente todas as regras exclusivas `FINOPS-001..010` e `AGENT-CI-001..004`, sem suprimi-las nem delegá-las ao binário externo.
3. QUANDO `zizmor` e `actionlint` estiverem ausentes do `PATH`, o gate `github-workflows-lint` DEVE executar integralmente o verificador `stdlib` (incluindo `no-tab`, `unpinned-action`, `permissions-write-all`, `missing-permissions`, `checkout-persist-credentials`, `FINOPS-001..010` e `AGENT-CI-001..004`), emitir aviso informativo sobre o modo fallback e encerrar com código de saída `0` quando não houver violações.
4. QUANDO `zizmor` ou `actionlint` exceder o `timeout` configurado ou falhar na execução do processo, o gate DEVE encerrar com código de saída diferente de `0` e mensagem contendo o nome da ferramenta e o motivo da falha, sem invocar `npx -y`, `uvx` ou instalador externo.

### Requisito 2: `TOOL-02` — Scanner de Segredos com `gitleaks` e/ou `trufflehog` opcionais (`scripts/harness/check_secrets.py`)

**História:** Como engenheiro de segurança do harness, quero que `scripts/harness/check_secrets.py` complemente a varredura `stdlib` com `gitleaks` e/ou `trufflehog` em modo estritamente offline quando presentes no `PATH`, preservando o hook em memória e o fallback `stdlib`, para ampliar a detecção de credenciais sem introduzir dependência de rede ou duplicação no plugin.

#### Critérios de Aceite

1. QUANDO `gitleaks` e/ou `trufflehog` estiverem disponíveis no `PATH`, `scripts/harness/check_secrets.py` DEVE invocá-los em modo estritamente offline e sem validação de credenciais em rede (por exemplo, `--no-verification` no `trufflehog` e `detect --no-git` ou escopo de arquivos local no `gitleaks`), com `argv` em lista, `shell=False` e `timeout` explícito.
2. ENQUANTO `gitleaks` ou `trufflehog` estiverem presentes no `PATH`, `scripts/harness/check_secrets.py` DEVE continuar executando o scanner `stdlib` completo e a função `scan_text` utilizada pelo guarda `secret_in_write` em `scripts/harness/_guards_secrets.py` DEVE permanecer 100% `stdlib-only` em memória, sem invocar subprocessos externos.
3. QUANDO `gitleaks` e `trufflehog` estiverem ausentes do `PATH`, `scripts/harness/check_secrets.py` DEVE executar integralmente o scanner `stdlib` (padrões de credenciais, arquivos sensíveis e allowlist `secret-scan: allow`) sem falhar por ausência de binário externo e retornar código de saída `0` na ausência de segredos.
4. ONDE `scripts/harness/check_secrets.py` for materializado para distribuição do plugin, o build DEVE continuar usando `src/kuara/_build_backend.py` sem criar cópia duplicada versionada em `plugin/scripts/`.

### Requisito 3: `TOOL-03` — Pack Python com `ty`/`basedpyright` e `osv-scanner` preferenciais (`harness/packs/python/`)

**História:** Como desenvolvedor Python usando o pack `python`, quero que `py-types` suporte `ty` ou `basedpyright` como alternativas preferenciais/configuráveis a `pyright` e que `py-audit` suporte `osv-scanner` como alternativa preferencial a `pip-audit`, preservando waivers e os demais gates `stdlib`, para aproveitar verificadores nativos instalados sem perder governança.

#### Critérios de Aceite

1. QUANDO `ty` ou `basedpyright` estiverem presentes no ambiente (ou selecionados por configuração no pack `python`), o gate `py-types` DEVE executar o verificador preferencial com lista `argv`, `shell=False` e `timeout` explícito, e QUANDO nenhum deles estiver disponível DEVE executar `pyright` como fallback sem alterar o contrato de código de saída (`0` sem erros de tipo, `1` com erros).
2. QUANDO `osv-scanner` estiver disponível no `PATH`, `harness/packs/python/scripts/audit_deps.py` (`py-audit`) DEVE suportar sua execução em modo preferencial sobre o lockfile/requisitos exportados, e QUANDO `osv-scanner` estiver ausente DEVE executar `pip-audit` como fallback mantendo o comportamento de falha explícita em modo offline (`exit 1`).
3. ENQUANTO `osv-scanner` ou `pip-audit` for utilizado em `audit_deps.py`, o gate DEVE aplicar integralmente a camada de waivers `[[audit.exceptions]]` com validação obrigatória de `id`, `reason` (`>= 10` caracteres), `expires_at` (`<= 90` dias), `only_when_unfixed`, `adr` e `package`.
4. ONDE o pack `python` for executado, os scripts `check_test_determinism.py`, `check_test_integrity.py`, `verificar_comentarios.py` e `check_alembic_migrations.py` DEVEM permanecer intactos e 100% `stdlib-only`.

### Requisito 4: `TOOL-04` — Hardening e Ferramentas Preferenciais no Pack Node (`harness/packs/node/`)

**História:** Como mantenedor de projetos Node.js/TypeScript, quero hardening de leitura em `package.json` e suporte preferencial a `biome`/`oxlint` e `knip` em `harness/packs/node/scripts/run_node_gate.py`, com fallback para os scripts declarados em `package.json`, para eliminar riscos de symlink/DoS e reduzir configuração repetitiva.

#### Critérios de Aceite

1. QUANDO `load_package_scripts` em `harness/packs/node/scripts/run_node_gate.py` ler `package.json`, a função DEVE rejeitar com `ValueError` (e encerrar o gate com código `1`) qualquer `package.json` que seja symlink, que resolva fora de `resolved_root` (`not resolved.is_relative_to(resolved_root)`) ou cujo tamanho em bytes exceda `1_000_000`.
2. QUANDO o gate `node-lint` for executado e `biome` ou `oxlint` estiverem disponíveis via `PATH` ou `<root>/node_modules/.bin/` (validado contra symlink externo e escape de `resolved_root`), `run_node_gate.py` DEVE suportar sua execução preferencial (ou fallback para o script `lint` de `package.json` quando ausentes), retornando código `0` com aviso `[node-gate] SKIP` quando nem binário preferencial nem script `lint` existirem.
3. QUANDO `knip` estiver disponível via `PATH` ou `<root>/node_modules/.bin/` validado, o pack `node` DEVE suportar a execução de análise de código morto e exports não utilizados (`knip`) com `shell=False` e `timeout` explícito; QUANDO `knip` estiver ausente, o gate/etapa DEVE concluir com código de saída `0` e aviso informativo, sem tentar instalar `knip`.
4. QUANDO `run_node_gate.py` resolver qualquer executável em `<root>/node_modules/.bin/`, o código DEVE rejeitar caminhos que apontem para fora de `resolved_root` ou usem `npx -y` / `@latest`.

### Requisito 5: `TOOL-05` — Verificador Híbrido de UI/Acessibilidade no Pack Web-UI (`harness/packs/web-ui/`)

**História:** Como desenvolvedor frontend usando o pack `web-ui`, quero um gate híbrido em `harness/packs/web-ui/scripts/` que use `biome` CSS / `stylelint` e `@axe-core/playwright` quando presentes localmente e execute verificação estática `stdlib-only` de CSS/DTCG e acessibilidade HTML/JSX/Vue no fallback, para ter validação determinística mesmo sem toolchain Node instalada.

#### Critérios de Aceite

1. O repositório DEVE conter `harness/packs/web-ui/scripts/` com script `stdlib-only` de verificação híbrida registrado como gate em `harness/packs/web-ui/pack.toml` e refletido em `EXPECTED_GATES["web-ui"]` de `tests/harness/test_profiles.py`.
2. QUANDO `biome`, `stylelint` ou `@axe-core/playwright` estiverem presentes via `PATH` ou `<root>/node_modules/.bin/` (validados anti-symlink e contenção de raiz), o verificador de `harness/packs/web-ui/scripts/` DEVE invocá-los com `argv` em lista, `shell=False` e `timeout` explícito.
3. QUANDO nenhum binário externo de UI/CSS/acessibilidade estiver presente, o verificador de `harness/packs/web-ui/scripts/` DEVE executar integralmente o analisador estático `stdlib-only` sobre arquivos HTML, JSX, TSX, Vue, CSS e tokens DTCG (cobrindo higiene CSS/DTCG e checagens estáticas de acessibilidade como `alt` em `<img>`, rótulos em controles interativos e idioma do documento) e retornar código `0` na ausência de violações ou `1` com referência `arquivo:linha` quando encontrar violações.
4. QUANDO nenhum arquivo correspondente ao `requires_glob` do gate existir no repositório alvo, `verify.py` DEVE marcar o gate como `SKIPPED` com código de saída `0`.

### Requisito 6: `TOOL-06` — Terraform/OpenTofu com `tflint` e `trivy config` opcionais (`harness/packs/terraform/`)

**História:** Como engenheiro de infraestrutura como código, quero que `harness/packs/terraform/scripts/check_terraform_sanity.py` execute `tflint` e `trivy config` quando presentes no `PATH`, cubra arquivos `.tofu` além de `.tf`, e preserve `TF001..TF004` e `terraform_guard.py`, para reforçar auditoria IaC mantendo fallback zero-install.

#### Critérios de Aceite

1. QUANDO `tflint` e/ou `trivy` (`trivy config`) estiverem disponíveis no `PATH`, `harness/packs/terraform/scripts/check_terraform_sanity.py` DEVE invocá-los com lista `argv`, `shell=False` e `timeout` explícito e encerrar com código `1` se qualquer ferramenta reportar violação.
2. ENQUANTO `tflint` ou `trivy` estiverem presentes ou ausentes do `PATH`, `check_terraform_sanity.py` DEVE executar integralmente o verificador `stdlib` com as regras `TF001`, `TF002`, `TF003`, `TF004` e o mecanismo de exceção `# tf-sanity: ignore <motivo>`, encerrando com código `0` na ausência de violações mesmo quando `tflint` e `trivy` não existirem no `PATH`.
3. O arquivo `harness/packs/terraform/pack.toml` DEVE declarar `requires_glob = "**/*.tf, **/*.tofu"` no gate `terraform-sanity`, e `check_terraform_sanity.py` DEVE inspecionar tanto arquivos `.tf` quanto arquivos `.tofu`.
4. O hook `PreToolUse` em `harness/packs/terraform/scripts/terraform_guard.py` DEVE permanecer 100% `stdlib-only` e com seu comportamento *fail-closed* preservado sem alterações regressivas.

### Requisito 7: `TOOL-07` — Contratos OpenAPI com `oasdiff` e `vacuum` opcionais (`harness/packs/api-contracts/`)

**História:** Como arquiteto de contratos entre serviços, quero que `harness/packs/api-contracts/scripts/` execute `oasdiff` (para *breaking changes* quando houver especificação base) e `vacuum` (para lint OpenAPI) quando presentes no `PATH`, preservando 100% da verificação `stdlib` de sidecars `.sha256`, para detectar quebras contratuais sem perder a garantia determinística de integridade.

#### Critérios de Aceite

1. QUANDO `vacuum` estiver disponível no `PATH` e houver especificações OpenAPI no escopo do projeto, `harness/packs/api-contracts/scripts/` DEVE invocá-lo via `subprocess.run` com lista `argv`, `shell=False` e `timeout` explícito, reportando violações com código de saída `1`.
2. QUANDO `oasdiff` estiver disponível no `PATH` e houver especificação OpenAPI base identificável (por exemplo, referência base configurada ou arquivo base declarado), o gate DEVE executar `oasdiff breaking` com `shell=False` e `timeout` explícito e falhar com código `1` se detectar *breaking change*.
3. QUANDO `oasdiff` e `vacuum` estiverem ausentes do `PATH` (ou não houver spec base para `oasdiff`), o pack `api-contracts` DEVE executar integralmente a verificação `stdlib` de sidecars `.sha256` (`[ecosystem].contracts`, opção `--write` e normalização de quebras de linha LF) e encerrar com código `0` quando todos os digests corresponderem.
4. ENQUANTO `oasdiff` ou `vacuum` estiverem presentes no `PATH`, a verificação `stdlib` de sidecars `.sha256` DEVE continuar executando obrigatoriamente e falhar com código `1` diante de qualquer divergência de hash.

### Requisito 8: `TOOL-08` — Pack `bi-pbip` com `Tabular Editor CLI` opcional (`harness/packs-contrib/bi-pbip/`)

**História:** Como analista/engenheiro de BI trabalhando com PBIP/PBIR/TMDL, quero que `harness/packs-contrib/bi-pbip/` suporte `Tabular Editor CLI` (`TabularEditor` ou `TabularEditor3` com `-TMDL` / Best Practice Analyzer) como etapa complementar opcional quando presente no `PATH`, preservando integralmente o gate Linux zero-.NET `check_pbip_sanity.py`, para enriquecer a validação em estações Windows sem quebrar CI Linux.

#### Critérios de Aceite

1. QUANDO `TabularEditor` ou `TabularEditor3` estiver disponível no `PATH` e houver modelo TMDL/PBIP no escopo, `harness/packs-contrib/bi-pbip/` DEVE suportar sua execução como etapa complementar (ou gate dedicado com `fast = false`) utilizando `-TMDL` / análise BPA com lista `argv`, `shell=False` e `timeout` explícito.
2. QUANDO `TabularEditor` e `TabularEditor3` estiverem ausentes do `PATH` (incluindo CI Linux sem .NET), o pack `bi-pbip` DEVE encerrar a etapa opcional sem erro (código de saída `0` e aviso informativo) e executar integralmente o gate `stdlib` `check_pbip_sanity.py`.
3. ENQUANTO `TabularEditor` ou `TabularEditor3` estiverem presentes ou ausentes, `check_pbip_sanity.py` DEVE preservar todas as verificações `stdlib` existentes: indentação TMDL por tab, regras DAX (`dax-divide`, `dax-iferror`, `dax-var-return`), validação de `$schema` PBIR, detecção de PII em filtros JSON e baseline DAX.

### Requisito 9: `TOOL-09` — Pack `ai-agents` com `promptfoo` opcional e fallback estático (`harness/packs/ai-agents/`)

**História:** Como engenheiro de agentes de IA usando o pack `ai-agents`, quero que `harness/packs/ai-agents/scripts/` execute `promptfoo` apenas quando o binário local e `promptfooconfig.*` estiverem presentes — nunca via `npx promptfoo@latest` — e mantenha verificação estática `stdlib` de schemas de ferramentas/agentes mais `check_ai_query_guard.py` como fallback garantido, para avaliar agentes com segurança e determinismo.

#### Critérios de Aceite

1. O repositório DEVE conter `harness/packs/ai-agents/scripts/` com verificador `stdlib-only` registrado em `harness/packs/ai-agents/pack.toml` e refletido em `EXPECTED_GATES["ai-agents"]` de `tests/harness/test_profiles.py`.
2. QUANDO `promptfoo` estiver disponível via `PATH` ou `<root>/node_modules/.bin/` (validado anti-symlink e contenção de raiz) E existir arquivo `promptfooconfig.*` na raiz do projeto, o gate de `harness/packs/ai-agents/scripts/` DEVE invocá-lo via `subprocess.run` com lista `argv`, `shell=False` e `timeout` explícito; o código NUNCA DEVE invocar `npx`, `npx -y` ou `promptfoo@latest`.
3. QUANDO `promptfoo` ou `promptfooconfig.*` estiverem ausentes, o gate de `harness/packs/ai-agents/scripts/` DEVE executar integralmente a verificação estática `stdlib` de schemas de ferramentas/agentes (rejeitando JSON/YAML inválido, campos obrigatórios ausentes ou padrões proibidos) e encerrar com código `0` quando não houver violações, emitindo aviso informativo de que `promptfoo` foi pulado.
4. O gate global `scripts/harness/check_ai_query_guard.py` DEVE permanecer 100% intacto e `stdlib-only`, sem dependência de `promptfoo` nem alteração de seu contrato de saída.

### Requisito 10: Segurança Transversal de Binários, Invariantes do Harness, `ADR-0008` e Release `0.6.0`

**História:** Como mantenedor do Kûara, quero garantias transversais de descoberta segura de binários, testes determinísticos para os modos binário e fallback, registro arquitetural em `ADR-0008`, governança humana respeitada e release `0.6.0` sincronizado, para entregar a Onda P2-B com rastreabilidade completa e zero regressão.

#### Critérios de Aceite

1. ONDE qualquer gate ou script do repositório descobrir binários externos, o código DEVE usar exclusivamente `shutil.which` ou busca em `<project_root>/node_modules/.bin/` com verificação de contenção (`resolve().is_relative_to(resolved_root)`) e rejeição de symlink escapando da raiz, e NUNCA DEVE conter invocações de `npx -y`, `uvx`, `pip install` ou especificadores `@latest`.
2. ONDE qualquer gate executar um processo externo, a chamada DEVE usar `subprocess.run` com lista `argv`, `shell=False` e `timeout` numérico explícito, sem interpolação de entrada externa em comando shell.
3. O projeto DEVE manter `[project] dependencies = []` e `[build-system] requires = []` em `pyproject.toml`, além de preservar integralmente as `52` skills em PT-BR, as `3` camadas de packs/policies (`packs`, `packs-contrib`, `policies`), os `10` guardas *fail-closed* e os `4` hooks registrados.
4. ENQUANTO agentes executarem tarefas desta spec, o número de linhas editadas por agentes nos arquivos sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `harness/baseline.json`) DEVE ser exatamente `0`; qualquer ajuste necessário nesses arquivos DEVE ficar isolado em tarefa com `- _Executor: humano_`.
5. Cada um dos 9 domínios (`TOOL-01` a `TOOL-09`) DEVE possuir testes automatizados em `tests/harness/` 100% determinísticos e offline (sem rede real, sem relógio real, sem `sleep`, sem `skip`) cobrindo explicitamente: (a) caminho com binário presente via runner injetado ou `shutil.which` monkeypatched, e (b) caminho de fallback `stdlib` com `PATH` isolado/vazio.
6. A entrega DEVE incluir o registro arquitetural `docs/adr/0008-prefer-binary-fallback-stdlib.md` (ou slug equivalente `0008-*.md`), atualização de `README.md`, `docs/CATALOG.md` e `CHANGELOG.md` (seção `[0.6.0]`), e sincronização da versão `0.5.0 -> 0.6.0` em todos os manifestos verificados por `version-bump` e `check_structure.py`.
7. Ao final da implementação, `uv run python scripts/harness/verify.py` DEVE concluir com código de saída `0` (`ALL GATES PASSED`, `15/15` gates verdes) em Windows e no workflow de CI Linux.

## Fora de Escopo

- **Onda P3**: `CTX-01` a `CTX-05`, `skills-ref`, suíte `tests/skill_evals/` e Delta Specs.
- **Etapa 4 (Deploy Global)**: instalação ou alteração de arquivos em `~/.gemini/config/` ou `~/.claude/`.
- **Instalação automática de ferramentas externas**: nenhum gate baixa, instala ou atualiza binários em tempo de execução (`npx -y`, `uvx`, `pip install`, `brew`, `winget`, `choco`, `curl | sh`, `@latest`).
- **Dependências de terceiros no runtime**: adição de pacotes em `[project] dependencies` ou `[build-system] requires` de `pyproject.toml`.
- **Edição por agentes de controles sob governança humana**: qualquer modificação direta por agentes em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou `harness/baseline.json`.
- **Alteração de escopo de regras ou skills fora da Onda P2-B**: criação ou remoção de skills (mantendo `52`), alteração das 3 camadas de packs/policies ou modificação de contratos de guardas fora dos 9 domínios especificados.
