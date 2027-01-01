# Requisitos: Arquitetura Multi-Provedor Unificada e Provedor OpenAI Codex

## Introdução

O Kûara (`v0.18.1`) projeta configurações, regras, skills, subagentes e hooks para Google Antigravity e Claude Code, mas mantém acoplamentos textuais ao Antigravity dentro de `plugin/` e ramificações condicionais por provedor espalhadas pelo runtime. Esta especificação introduz uma camada declarativa de capacidades por provedor (`ProviderCapabilities`), neutraliza o catálogo `plugin/`, adiciona suporte completo de runtime, governança MCP e marketplace para o **OpenAI Codex** (`--agent codex`) respaldado na documentação oficial vigente (`developers.openai.com/codex/`), e adiciona a skill `openai-responses-api` ao pack `ai-agents` mantendo o runtime `100% stdlib-only` e offline.

## Glossário

- **ProviderCapabilities**: Estrutura imutável em `scripts/harness/dialect.py` que descreve caminhos de destino, formato de subagentes, eventos de hook suportados, protocolo de resposta e teto de bytes de instruções de cada provedor registrado.
- **apply_patch**: Ferramenta canônica de criação, edição, remoção e movimentação de arquivos do OpenAI Codex cujo diff completo é entregue em `tool_input.command` nos eventos `PreToolUse` e `PostToolUse`.
- **execpolicy (`.codex/rules/kuara.rules`)**: Camada declarativa Starlark nativa do OpenAI Codex (`prefix_rule`) avaliada *in-process* com precedência estrita `forbidden > prompt > allow`.
- **Bloco gerenciado TOML**: Seção delimitada por marcadores `# >>> kuara managed start >>>` e `# <<< kuara managed end <<<` em `.codex/config.toml`, validada sintaticamente via `tomllib.loads` antes da gravação.

## Requisitos

### Requisito 1: Registro do provedor `codex`, `ProviderCapabilities` e compilação declarativa de subagentes

**História:** Como mantenedor do Kûara, quero que os três provedores (`antigravity`, `claude` e `codex`) sejam dirigidos por descritores declarativos de capacidades e por um manifesto neutro de subagentes, para eliminar ramificações hardcoded e traduções frágeis por regex sobre prosa em português.

#### Critérios de Aceite

1. QUANDO `scripts/harness/config.py`, `scripts/harness/dialect.py` e `tools/install.py` declararem os provedores suportados, o sistema DEVE expor `SUPPORTED_PROVIDERS = ("antigravity", "claude", "codex")` e `PROVIDER_CHOICES = ("antigravity", "claude", "codex", "all", "auto")`, registrando `CodexDialect` em `DIALECTS` com `ProviderCapabilities` explícitas para os três provedores.
2. QUANDO `harness/agents.toml` e `plugin/agents/*.md` forem compilados por cada `DialectAdapter`, o sistema DEVE gerar `.agents/agents/*.md` com exclusivamente as 14 chaves oficiais do Antigravity (`commandExecutionPolicy` igual a `off` para `researcher`/`planner` e `sandbox` para os demais), `.claude/agents/*.md` com frontmatter válido do Claude Code (`isolation: worktree` em `implementer` e `omitClaudeMd: true` em `researcher`, sem `commandExecutionPolicy`) e `.codex/agents/*.toml` parseável por `tomllib.loads` contendo `name`, `description`, `developer_instructions`, `model = "gpt-6-luna"` em `researcher`, `model = "gpt-6.2-sol"` em `implementer` e `features.shell_tool = false` com `features.request_permissions_tool = false` em `researcher` e `planner`.
3. QUANDO `scripts/harness/check_structure.py` inspecionar `plugin/rules/`, `plugin/agents/`, `plugin/skills/` e os manifestos raiz, o gate `structure` DEVE aceitar referências legítimas a `.codex` (removendo `\.codex\b` de `LEAK_TERMS`), validar o teto cumulativo de `32768` bytes para `AGENTS.md` quando `codex` estiver ativo e verificar que nenhum arquivo em `plugin/` contém placeholders não resolvidos ou blocos `mcpServers`.

### Requisito 2: Normalização *fail-closed* de payloads do Codex e compensação `execpolicy`

**História:** Como engenheiro de segurança, quero que edições via `apply_patch`, delegações via `spawn_agent` e confirmações de Pull Request no OpenAI Codex mantenham proteção determinística equivalente aos demais provedores, para impedir contornos por falha aberta ou diferenças de payload.

#### Critérios de Aceite

1. QUANDO `scripts/harness/payload.py` processar um evento `pre` para `agent="codex"` com `tool_name="apply_patch"`, o parser DEVE extrair todos os caminhos declarados em cabeçalhos `*** Add File:`, `*** Update File:`, `*** Delete File:` e `*** Move to:` para `Event.paths` com `kind="write"`, extrair exclusivamente as linhas adicionadas iniciadas por `+` (ignorando `+++` e linhas removidas `-`) para `Event.content` e lançar `PayloadError` caso nenhum caminho alvo válido esteja presente.
2. QUANDO `scripts/harness/payload.py` e `scripts/harness/_guards_workflow.py` avaliarem ferramentas de shell e subagentes do Codex (`Bash`, `exec_command`, `spawn_agent`, `followup_task`, `send_input`), o sistema DEVE classificar `exec_command` como `kind="shell"`, classificar `spawn_agent`/`followup_task`/`send_input` como `kind="subagent"` e bloquear em `subagent_routing` delegações `researcher` ou `explorer` que solicitem modelos pesados (`astra`) ou esforço `xhigh`, `max` ou `ultra`, aceitando tokens leves (`luna`, `terra`, `mini` e `sol` até `high`).
3. QUANDO `scripts/harness/hook.py` responder a eventos do agente `codex`, o dispatcher DEVE emitir código de saída `2` com motivo em `stderr` tanto em bloqueios `PreToolUse` quanto em guardas de confirmação (`ask` / `pr_confirmation`, jamais emitindo `permissionDecision: "ask"`), emitir JSON `{"decision": "block", "reason": ...}` para continuação no `Stop` (e saída `0` com `stdout` vazio ao encerrar), suportar snapshot sanitizado em `PreCompact` com reinjeção em `SessionStart` quando `source == "compact"` e resolver `repo_root` com segurança anti-symlink mesmo quando `cwd` for um subdiretório do repositório.
4. QUANDO `scripts/harness/_guards_integrity.py` avaliar escritas ou comandos shell em qualquer provedor, a guarda `privileged_config` DEVE bloquear mutações não autorizadas em `.codex/hooks.json`, `.codex/config.toml`, `.codex/rules/**`, `.codex/agents/**`, `.codex/instructions/{core,packs,policies}/**` e no diretório global `~/.codex/` ou `$CODEX_HOME`.

### Requisito 3: Projeção deduplicada em `kuara init`, merge seguro de `.codex/config.toml`, MCP e Marketplaces

**História:** Como usuário que adota o Kûara em repositórios multi-agente, quero executar `kuara init --agent codex` ou `kuara init --agent all` sem duplicar `.agents/skills/` e sem perder comentários ou servidores MCP manuais em `.codex/config.toml`, além de poder instalar o catálogo via Codex Marketplace.

#### Critérios de Aceite

1. QUANDO `kuara init` projetar arquivos para `--agent codex` ou `--agent all`, o gerador DEVE deduplicar `.agents/skills/` e `AGENTS.md` (gravando cada caminho compartilhado uma única vez com verificação SHA-256 e executando remoção de órfãos somente após todos os provedores ativos), projetar `.codex/hooks.json`, `.codex/agents/*.toml`, `.codex/instructions/` e `.codex/rules/kuara.rules` (com `prefix_rule` `decision = "prompt"` para `gh pr create`/`merge` e `decision = "forbidden"` para `git push --force`), atualizar apenas o bloco delimitado em `.codex/config.toml` validando o TOML completo via `tomllib.loads` antes de gravar, e recusar `--target` dentro de `~/.codex/` ou `$CODEX_HOME`.
2. QUANDO `scripts/harness/mcp_catalog.py` validar `harness/mcp-catalog.toml` e `scripts/harness/doctor.py` auditar um repositório com `codex` ativo, o sistema DEVE validar `snippets.codex` para todos os servidores curados (`~/.codex/config.toml` para escopo `user` e `.codex/config.toml` para escopo `project`, usando `env_vars`, `http_headers` e `env_http_headers` sem segredos literais), inspecionar `[mcp_servers]` em `.codex/config.toml` contra Trifecta Letal e pinning inválido, verificar integridade de `.codex/rules/kuara.rules` e emitir aviso diagnóstico caso `shell_environment_policy.ignore_default_excludes` não esteja definido como `false`.
3. QUANDO `check_structure.py` validar os manifestos nativos de distribuição, o repositório DEVE conter `.codex-plugin/plugin.json`, `plugin/.codex-plugin/plugin.json` e `.agents/plugins/marketplace.json` (com `"source": {"source": "local", "path": "./plugin"}`), todos sincronizados na versão SemVer vigente e sem chaves `hooks` ou `mcpServers`.

### Requisito 4: Skill `openai-responses-api` no pack `ai-agents`, ADR-0019 e verificação offline

**História:** Como engenheiro desenvolvendo sistemas com a API da OpenAI, quero uma skill dedicada à Responses API e ao OpenAI Agents SDK no pack `ai-agents`, acompanhada de ADR e suíte determinística verde.

#### Critérios de Aceite

1. QUANDO o pack `ai-agents` e `harness/catalog.toml` forem carregados, o catálogo DEVE incluir `plugin/skills/openai-responses-api/SKILL.md` com tamanho menor ou igual a `5000` bytes LF, cláusula explícita de polaridade negativa (`CTX-02`) na descrição, arquivo complementar em `references/` (`CTX-03`) cobrindo Responses API (`/v1/responses`, `/v1/responses/compact`, `text.format` estrito, armadilha de cache de `instructions` no GPT-6.2+ e desligamento da Assistants API) e OpenAI Agents SDK (`Guardrails`, `MCPServerStreamableHttp` vs `HostedMCPTool` e `trace_include_sensitive_data=False`), além de casos determinísticos em `tests/skill_evals/cases.json`.
2. QUANDO todas as tarefas de código forem concluídas, o repositório DEVE conter `docs/adr/0019-unified-three-provider-architecture-and-openai-codex.md` e os comandos `uv run python scripts/harness/validate_spec.py --all`, `uv run python scripts/harness/verify.py --fast`, `uv run pytest` e `uv run pyright` DEVEM encerrar com código de saída `0` de forma `100%` offline, isolando a atualização de `harness/baseline.json` em tarefa exclusiva de executor humano.

## Fora de Escopo

- Adicionar dependências externas fora da biblioteca padrão do Python (`tomli-w`, `tomlkit`, `pyyaml`) ao pacote de runtime `kuara`.
- Suportar modelos OpenAI aposentados (`gpt-5.4`, `gpt-5.3-codex-spark`, `o3`, `o4-mini`) como padrões de template.
- Injetar lifecycle hooks ou servidores MCP dentro dos manifestos distribuíveis de marketplace (`.codex-plugin/plugin.json`, `plugin/.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`).
- Editar `scripts/harness/cli.py`, `.agents/hooks.json` ou `harness/baseline.json` por ação de agente (a selagem de `harness/baseline.json` é executada exclusivamente por humano).
