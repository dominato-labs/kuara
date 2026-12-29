# Requisitos: wave-p1a-marketplace-thin-repo

## Introdução

A Onda P1-A (`wave-p1a-marketplace-thin-repo`, versão `0.2.0 -> 0.3.0`) entrega os manifestos nativos de marketplace multi-provedor na raiz do repositório (`P1.1`), torna o modo Thin-Repo o padrão do `kuara init` com subcomando `kuara hook` mantendo `--vendored` como opção secundária (`P1.2`), elimina o drift entre provedores nas 4 regras `project-owned` por meio de fonte canônica única em `.harness/project/` (`ARCH-01`) e remove a duplicação versionada de `validate_spec.py` e `check_secrets.py` em `plugin/scripts/` com materialização determinística durante o build (`ARCH-04`). A entrega preserva integralmente as `52` skills em PT-BR, os `16` packs, as `10` guardas *fail-closed*, os `4` hooks e o runtime `stdlib-only` (`[project] dependencies = []`), mantendo a governança humana sobre `scripts/harness/cli.py`, `harness/core.toml` e `harness/baseline.json` (`docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md`).

## Glossário

- **Modo Thin-Repo**: modo padrão de projeção do `kuara init` em que o repositório consumidor recebe apenas metadados, configurações, regras/skills/agentes (ou ponteiros) e hooks invocando `kuara hook`, sem copiar arquivos `.harness/runtime/*.py` para o repositório alvo.
- **Modo `--vendored`**: modo secundário explícito do `kuara init` voltado a ambientes *air-gapped* ou auditados, que projeta a cópia autocontida do runtime em `.harness/runtime/*.py` e configura os hooks apontando para `.harness/runtime/cli.py`.
- **`repo_root` vs. `harness_root`**: distinção explícita entre o diretório raiz do repositório consumidor inspecionado pelo harness (`repo_root`) e o diretório raiz que contém o runtime, templates e `core.toml` do kit (`harness_root`, seja `kuara/_kit/` no pacote instalado ou o checkout canônico do Kûara).
- **Dialeto *fail-closed***: contrato de bloqueio em `PreToolUse` em que toda violação ou falha de inspeção impede a chamada de ferramenta, retornando código de saída `0` com JSON `{"decision": "deny", "reason": ...}` para `--agent antigravity` e código de saída `2` com o motivo em `stderr` para `--agent claude`.
- **Regras `project-owned`**: os 4 arquivos editáveis pelo projeto consumidor (`product.md`, `tech.md`, `structure.md` e `anti-patterns.md`), cuja fonte canônica única passa a residir em `.harness/project/`.
- **Materialização no build**: geração automática, dentro do `.whl` e do `.tar.gz`, de cópias byte-idênticas de `validate_spec.py` e `check_secrets.py` a partir de `scripts/harness/` executada por `src/kuara/_build_backend.py` sem versionar duplicatas em `plugin/scripts/`.
- **Baseline anti-tamper**: manifesto `harness/baseline.json` (ou `.harness/baseline.json` no consumidor) contendo digests SHA-256 normalizados em LF dos arquivos de controle monitorados, atualizado exclusivamente pelo humano via `check_tamper.py --update`.

## Requisitos

### Requisito 1: Manifestos nativos de marketplace multi-provedor e validação de sincronia (`P1.1`)

**História:** Como distribuidor e usuário do Kûara nos ecossistemas Claude Code, Google Antigravity e Gemini CLI, quero manifestos nativos padronizados na raiz do repositório com sincronia de versão e validação estrutural automatizadas, para instalar o plugin pelos marketplaces oficiais sem duplicação de configuração ou exposição de servidores MCP não autorizados.

#### Critérios de Aceite

1. O repositório canônico DEVE conter na raiz os arquivos `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, `.antigravity-plugin/plugin.json` e `gemini-extension.json`, todos declarando versão `0.3.0`, licença `MIT`, URL canônica `https://github.com/MatheusR0drigues/kuara`, zero segredos ou placeholders e zero arquivos ou blocos `mcp_config.json`, `.mcp.json` ou `mcpServers` (`MCP09`).
2. QUANDO `harness/packs/release-craft/scripts/check_changelog.py` executar `_collect_manifest_versions`, `_read_base_version` ou `_extract_version_from_blob`, o gate DEVE validar a sincronia de versão também para `gemini-extension.json`, `.claude-plugin/marketplace.json` (versão nos metadados e em cada entrada de plugin declarada) e `src/kuara/__init__.py`, preservando a cobertura existente para `pyproject.toml`, `plugin/plugin.json`, `*-plugin/plugin.json`, `scripts/harness/doctor.py` e `README.md`.
3. QUANDO `scripts/harness/check_structure.py` validar o repositório canônico, o gate DEVE verificar a presença, a validade JSON, os campos obrigatórios (nome, versão, descrição, licença e URL canônica do repositório), a ausência de placeholders e a proibição de blocos MCP nos 4 manifestos nativos da raiz, preservando integralmente as verificações existentes de `plugin/plugin.json` e `tests/harness/test_smoke.py`.

### Requisito 2: Subcomando `kuara hook` e resolução explícita de `repo_root` vs. `harness_root` (`P1.2`)

**História:** Como engenheiro que executa o Kûara em modo Thin-Repo via pacote instalado (`uvx` ou `pip`), quero invocar os 4 hooks diretamente por `kuara hook` com resolução determinística do repositório consumidor, para aplicar todas as `10` guardas sem copiar scripts Python do runtime para dentro do projeto.

#### Critérios de Aceite

1. QUANDO o usuário ou provedor executar `kuara hook <pre|post|session-start|stop> --agent <antigravity|claude>` (com suporte opcional a `--repo-root <dir>`), o ponto de entrada `src/kuara/cli.py` DEVE despachar o evento ao runtime do kit mantendo o dialeto *fail-closed* (`exit 0` com JSON `{"decision": "deny", "reason": ...}` para `--agent antigravity` e `exit 2` com o motivo em `stderr` para `--agent claude`).
2. QUANDO `scripts/harness/cli.py`, `scripts/harness/config.py`, `scripts/harness/hook.py`, `scripts/harness/guards.py` ou `scripts/harness/check_tamper.py` resolverem o diretório raiz do repositório consumidor (`repo_root`), o runtime DEVE aplicar a ordem de precedência explícita: (1) argumento `--repo-root`, (2) variável de ambiente `$CLAUDE_PROJECT_DIR`, (3) `Path.cwd().parent` quando o diretório de trabalho atual for `.agents/` e (4) `Path.cwd()`, distinguindo `repo_root` (consumidor) de `harness_root` (`kuara/_kit/` ou checkout fonte) e preservando a validação de worktree via `--git-common-dir` no hook `stop`.
3. QUANDO `kuara verify` ou `kuara doctor` forem executados sobre um repositório consumidor em modo Thin-Repo, `src/kuara/cli.py` DEVE repassar `harness_root` explicitamente para que o runtime carregue `core.toml`, schemas e gates do kit sem exigir `.harness/runtime/*.py` no repositório alvo.
4. SE `--repo-root` ou `$CLAUDE_PROJECT_DIR` apontar para um caminho inexistente, um arquivo que não seja diretório ou um symlink inválido durante um evento `PreToolUse`, ENTÃO `kuara hook` e `scripts/harness/hook.py` DEVEM rejeitar a execução em dialeto *fail-closed* sem liberar a chamada de ferramenta.

### Requisito 3: Modo Thin-Repo padrão, modo `--vendored` secundário e perímetro anti-tamper (`P1.2`)

**História:** Como mantenedor de projetos consumidores do Kûara, quero que `kuara init` projete por padrão apenas metadados leves sem duplicar código Python do runtime, mantendo `--vendored` para ambientes isolados e preservando a proteção anti-tamper em ambos os modos.

#### Critérios de Aceite

1. QUANDO `kuara init` for executado sem a flag `--vendored`, o gerador DEVE operar em modo Thin-Repo, projetando exclusivamente os metadados e arquivos de configuração do projeto (`AGENTS.md`, `CLAUDE.md` quando o provedor Claude estiver ativo, `.harness/config.toml`, `.harness/project/*.md`, regras/skills/agentes ou ponteiros e hooks apontando para `kuara hook` sem aspas duplas em `.agents/hooks.json` e para `kuara hook` ou `${CLAUDE_PLUGIN_ROOT}` em `.claude/settings.json`), sem criar nem copiar arquivos em `.harness/runtime/*.py`.
2. QUANDO `kuara init --vendored` for executado, o gerador DEVE projetar a cópia completa do runtime em `.harness/runtime/*.py` e configurar os hooks apontando para `.harness/runtime/cli.py`, preservando o modo autocontido para ambientes *air-gapped* ou auditados.
3. QUANDO `scripts/harness/check_tamper.py` validar um repositório em modo Thin-Repo, o gate DEVE verificar a baseline anti-tamper sobre os arquivos de hooks configurados (`.agents/hooks.json` e/ou `.claude/settings.json`) e `.harness/core.toml` quando presente, sem falhar pela ausência de `.harness/runtime/*.py`.
4. No repositório canônico do Kûara, o perímetro anti-tamper (`harness/baseline.json`, `PROTECTED_MODULES` em `scripts/harness/cli.py` e `harness_integrity` em `scripts/harness/guards.py`) DEVE monitorar e proteger `src/kuara/cli.py` contra modificações não autorizadas por agentes.
5. QUANDO `scripts/harness/check_structure.py` validar arquivos de hooks, o gate DEVE aceitar comandos de hook tanto no formato Thin-Repo (`kuara hook ...`) quanto no formato `--vendored` (`.harness/runtime/cli.py ...` ou `scripts/harness/cli.py ...`), mantendo a proibição estrita de aspas duplas em `.agents/hooks.json`.

### Requisito 4: Fonte canônica única das 4 regras `project-owned` em `--agent all` (`ARCH-01`)

**História:** Como desenvolvedor que utiliza Antigravity e Claude Code simultaneamente (`--agent all`), quero editar `product.md`, `tech.md`, `structure.md` e `anti-patterns.md` em um único local canônico sob `.harness/project/` com detecção automática de divergência, para eliminar drift entre provedores.

#### Critérios de Aceite

1. QUANDO `kuara init` inicializar ou atualizar um repositório com regras de projeto, o gerador DEVE criar a fonte canônica única editável das 4 regras `project-owned` em `.harness/project/{product,tech,structure,anti-patterns}.md` e nunca sobrescrever esses arquivos quando já existirem no repositório consumidor, mesmo com `--force`.
2. QUANDO o provedor Claude estiver ativo (`--agent claude` ou `--agent all`), `kuara init` DEVE gerar `.claude/rules/project/{product,tech,structure,anti-patterns}.md` contendo ponteiros `@import` relativos para `.harness/project/<arquivo>.md` sem duplicar o corpo editável, mantendo conformidade com `check_claude_rules` e `check_references`.
3. QUANDO o provedor Antigravity estiver ativo (`--agent antigravity` ou `--agent all`), `kuara init` DEVE gerar `.agents/rules/{product,tech,structure,anti-patterns}.md` com o frontmatter YAML obrigatório (`trigger:` e `description:`) seguido pelo corpo idêntico ao de `.harness/project/<arquivo>.md`, e `scripts/harness/check_structure.py` DEVE comparar o digest SHA-256 normalizado em LF do corpo de cada `.agents/rules/<arquivo>.md` (após o frontmatter) contra `.harness/project/<arquivo>.md`, encerrando com código diferente de `0` e mensagem indicando ambos os caminhos sempre que houver drift.
4. ENQUANTO `[init] skip_templates` estiver configurado em `.harness/config.toml` (ou `harness.toml` legado) ou o repositório consumidor operar em layout legado isolado de `--agent antigravity` ou `--agent claude` sem `.harness/project/`, `kuara init` e `scripts/harness/check_structure.py` DEVEM preservar compatibilidade retroativa sem falhar nem sobrescrever regras já editadas pelo projeto.

### Requisito 5: Eliminação da duplicação em `plugin/scripts/` e materialização no build (`ARCH-04`)

**História:** Como mantenedor do Kûara, quero eliminar as cópias versionadas de `validate_spec.py` e `check_secrets.py` em `plugin/scripts/` e materializá-las automaticamente durante o empacotamento, para manter uma única fonte da verdade em `scripts/harness/` sem quebrar a distribuição do plugin.

#### Critérios de Aceite

1. Os arquivos duplicados `plugin/scripts/validate_spec.py` e `plugin/scripts/check_secrets.py` DEVEM ser removidos do controle de versão Git, mantendo versionados em `plugin/scripts/` exclusivamente os 3 helpers específicos do plugin (`ecosystem_ops.py`, `pr_via_rest_api.py` e `spec_sync.py`).
2. QUANDO `src/kuara/_build_backend.py` executar `build_wheel` ou `build_sdist`, o backend DEVE materializar automaticamente `validate_spec.py` e `check_secrets.py` a partir da fonte canônica `scripts/harness/{validate_spec.py,check_secrets.py}` em `kuara/_kit/plugin/scripts/` dentro do `.whl` e em `plugin/scripts/` dentro do `.tar.gz`, preservando saídas idênticas byte a byte em execuções consecutivas e mantendo `[build-system] requires = []` (`stdlib-only`).
3. QUANDO `scripts/harness/check_structure.py` executar `_check_plugin_scripts` e `_check_plugin_skills`, o gate DEVE falhar caso exista cópia versionada de `validate_spec.py` ou `check_secrets.py` em `plugin/scripts/` no repositório fonte e DEVE resolver referências `../../scripts/validate_spec.py` e `../../scripts/check_secrets.py` presentes nas skills para a fonte canônica `scripts/harness/{validate_spec.py,check_secrets.py}`.
4. Os testes `tests/harness/test_smoke.py` e `tests/harness/test_check_structure.py` DEVEM validar a ausência das cópias duplicadas no checkout fonte e a materialização byte-idêntica de `validate_spec.py` e `check_secrets.py` tanto no `.whl` quanto no `.tar.gz` gerados pelo build backend.

### Requisito 6: Governança, `ADR-0005`, bump `0.2.0 -> 0.3.0`, etapas humanas e verificação integral

**História:** Como mantenedor do repositório Kûara, quero registrar as decisões de arquitetura e controles em `ADR-0005`, sincronizar a versão `0.3.0` em todos os manifestos, isolar as alterações em arquivos protegidos sob executor humano e validar toda a suíte com revisão independente, para garantir rastreabilidade e integridade mecânica da Onda P1-A.

#### Critérios de Aceite

1. Todas as mudanças de contrato, runtime Thin-Repo, perímetro anti-tamper e materialização no build DEVEM ser documentadas em um novo ADR `docs/adr/0005-*.md` entregue no mesmo conjunto de mudanças.
2. A versão `0.3.0` DEVE estar sincronizada em `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `CHANGELOG.md`, `uv.lock` e nos testes de sincronia de versão.
3. ENQUANTO `scripts/harness/cli.py`, `harness/core.toml` e `harness/baseline.json` permanecerem sob governança humana (`docs/adr/0001-kuara-bootstrap-and-tamper-baseline.md`), toda edição em `scripts/harness/cli.py`, eventual edição em `harness/core.toml` e a atualização de `harness/baseline.json` via `uv run python scripts/harness/check_tamper.py --update` DEVEM ser isoladas em tarefas dedicadas com `- _Executor: humano_` posicionadas antes das tarefas dependentes, resultando em `uv run python scripts/harness/check_tamper.py` com código de saída `0`.
4. QUANDO a implementação da Onda P1-A estiver concluída, a execução de `uv run python scripts/harness/verify.py` DEVE encerrar com código `0` e imprimir `ALL GATES PASSED`, preservando integralmente as `52` skills em PT-BR, os `16` packs, as `10` guardas *fail-closed*, os `4` hooks e o runtime `stdlib-only` (`[project] dependencies = []`), e os subagentes independentes `code-reviewer` e `security-auditor` DEVEM emitir `VEREDITO: PASS`.

## Fora de Escopo

- **Itens reservados para a Onda P1-B:** refatoração `ARCH-02` (`dialect.py`), extração `ARCH-05` (`_shell_tokens.py`), fatiamento `ARCH-06` (`guards.py`) e `ARCH-07` (`packages/spec-board-mcp/src/ui/shell.ts` e `kuara fleet`).
- **Ondas P2 e P3:** itens `PACK-*`, `TOOL-*`, `MCP-02`/`MCP-03` e `CTX-*`.
- **Tradução para inglês:** regras, skills e subagentes permanecem integralmente em PT-BR.
- **Etapa 4 e publicação externa:** instalação global em `~/.gemini/config/` ou `~/.claude/`, publicação no PyPI/GitHub Releases e abertura automática de Pull Request sem permissão explícita do usuário.
- **Edição de arquivos sob governança humana por agentes:** agentes não editam `scripts/harness/cli.py`, `harness/core.toml` nem `harness/baseline.json` (restritos a tarefas humanas `- _Executor: humano_`).
