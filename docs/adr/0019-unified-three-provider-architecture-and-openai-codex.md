# ADR-0019: Arquitetura Multi-Provedor Orientada a Capacidades (`ProviderCapabilities`), Neutralização Semântica de `plugin/` e Suporte Nativo ao OpenAI Codex (`--agent codex`)

- Date: 2027-01-01
- Status: Proposed

## Context

- O **Kûara** (`v0.18.1`) suporta **Google Antigravity** e **Claude Code** via `scripts/harness/dialect.py` (`ADR-0002`, `ADR-0016`, `ADR-0018`), porém sua fonte canônica em `plugin/rules/`, `plugin/agents/` e `plugin/skills/` foi redigida com vocabulário específico do Antigravity (`read_file`, `run_command`, `Gemini Helium (High)`, `.agents/rules/`), dependendo de mais de 50 regras regex em `ClaudeDialect` e expondo prosa não traduzida quando consumida diretamente via Marketplace (`.claude-plugin/`).
- Além disso, `init.py`, `doctor.py`, `check_structure.py`, `hook.py` e `src/kuara/cli.py` contêm ramificações imperativas `if provider == "claude": ... else:` e `check_structure.py` bloqueia `\.codex\b` em `LEAK_TERMS`.
- A consulta à documentação oficial do **OpenAI Codex** (`developers.openai.com/codex/`, verificada em `2027-01-01`) e o benchmark de repositórios multi-provedor (`obra/superpowers`, `EveryInc/compound-engineering-plugin`, `affaan-m/ECC`, `dyoshikawa/rulesync`, `llima/craftar-cli` e `spxrogers/agentsync`) demonstraram seis requisitos determinantes para suportar o provedor `codex` sem regressão de segurança:
  1. Os hooks do Codex (`.codex/hooks.json`, estáveis por padrão) são **fail-open** em crashes/timeouts e **não suportam** `"permissionDecision": "ask"` em `PreToolUse` (retornar `"ask"` falha o hook e libera a chamada); a confirmação humana (`pr_confirmation`) e bloqueios de comandos críticos exigem compensação *in-process* via `.codex/rules/kuara.rules` (Starlark `execpolicy`, `forbidden > prompt > allow`).
  2. Edições de arquivo no Codex disparam `PreToolUse` com `"tool_name": "apply_patch"` e o diff completo dentro de `tool_input.command`, exigindo parser *fail-closed* em `scripts/harness/payload.py`.
  3. O Codex descobre skills nativamente em `$REPO_ROOT/.agents/skills/<name>/SKILL.md` (mesmo caminho do Antigravity, exigindo deduplicação no `init.py`), mas omite `description` da listagem inicial no CLI `0.176.0+` a menos que `[features] omit_skill_descriptions = false` esteja ativo.
  4. O Codex não suporta `@import` em `AGENTS.md`, reserva `.codex/rules/` para arquivos Starlark `*.rules` e aplica orçamento cumulativo padrão `project_doc_max_bytes = 32768` (`32 KiB`).
  5. Subagentes customizados no Codex são arquivos TOML em `.codex/agents/<name>.toml` que **herdam obrigatoriamente** `sandbox_mode`, `approval_policy` e `mcp_servers` da sessão pai, permitindo restringir `features.shell_tool = false` e `features.request_permissions_tool = false`.
  6. Na família vigente **GPT-6** (`developers.openai.com/codex/models`), `gpt-6-luna` está disponível em todos os planos (incluindo Free e Go), `gpt-6.2-sol` cobre o tier `balanced` nos planos Plus+ e API, e `gpt-6.3-astra` cobre o tier `frontier` (enquanto `gpt-5.4`/`5.5`/`5.6` e `o3`/`o4-mini` foram aposentados/desligados em 2026).

## Decision

Evoluir o Kûara para uma arquitetura multi-provedor unificada de 3 provedores (`antigravity`, `claude` e `codex`), `100% stdlib-only` e offline, estruturada em cinco decisões:

1. **Desacoplamento entre Prosa Neutra (`plugin/`) e Metadados de Subagentes (`harness/agents.toml`):**
   - Incluir as regras nativas do Codex na baseline dos projetos consumidores; scripts/harness/check_tamper.py passa a monitorar o caminho declarado pelo adaptador.
   - Neutralizar a prosa de `plugin/rules/`, `plugin/agents/` e `plugin/skills/` usando capacidades semânticas e tiers (`fast`, `balanced`, `frontier`), renomeando `plugin/rules/AGENTS.md` para `plugin/rules/global-contract.md` para evitar auto-ingestão indevida de `AGENTS.md` interno.
   - Declarar os metadados estruturados dos 5 subagentes em `harness/agents.toml` e compilá-los diretamente em `.agents/agents/*.md` (Antigravity, `14` chaves oficiais), `.claude/agents/*.md` (Claude Code, com `isolation: worktree` e `omitClaudeMd: true`) e `.codex/agents/*.toml` (OpenAI Codex, `gpt-6-luna` em `researcher`, `gpt-6.2-sol` em `implementer`, `features.shell_tool = false` em `researcher`/`planner`).

2. **`ProviderCapabilities` e Despacho Polimórfico (`scripts/harness/dialect.py`, `init.py`, `hook.py`, `doctor.py`):**
   - Estender `SUPPORTED_PROVIDERS = ("antigravity", "claude", "codex")` e `PROVIDER_CHOICES = ("antigravity", "claude", "codex", "all", "auto")`.
   - Introduzir `ProviderCapabilities` e métodos de protocolo de hook em `DialectAdapter`, eliminando ramificações `if is_claude:` em `hook.py` e deduplicando caminhos compartilhados (`.agents/skills/` e `AGENTS.md`) por hash SHA-256 em `init.py` antes da limpeza tardia de órfãos.

3. **Normalização *Fail-Closed* de `apply_patch`/`spawn_agent` e Dupla Camada `.codex/hooks.json` + `.codex/rules/kuara.rules`:**
   - Implementar `_extract_apply_patch` em `scripts/harness/payload.py` extraindo todos os caminhos de `Add File`, `Update File`, `Delete File` e `Move to` para `paths` e apenas linhas adicionadas (`+`) para `content`, falhando fechado (`PayloadError`) quando não houver caminho alvo válido.
   - Em `hook.py`, `ask(..., agent="codex")` nunca emite `permissionDecision: "ask"`; retorna bloqueio `exit 2` + `stderr` instrutivo, trabalhando em conjunto com `.codex/rules/kuara.rules` (`prefix_rule` `decision = "prompt"` para `gh pr create`/`merge` e `decision = "forbidden"` para comandos destrutivos).
   - Despachar merge de PR no Codex pelo mesmo controle de confirmação, inclusive chamadas MCP. O ponto de entrada em scripts/harness/guards.py delega ao controle em scripts/harness/_guards_workflow.py. A mudança de digest da fachada integra a selagem humana da Tarefa 5.1.
   - Projeções thin chamam `kuara hook`. Com `--vendored`, o Codex usa Python para localizar a raiz do checkout a partir do diretório da sessão e chamar `.harness/runtime/cli.py`. O diagnóstico exige uma chamada síncrona em cada evento.
   - O inventário protegido `.harness/projection.json` registra caminhos e digests dos arquivos de skill projetados. A limpeza acontece depois da união dos provedores e requer o digest registrado e a correspondência com o conteúdo do kit confiável. Arquivos sem correspondência e skills com edições ou adições manuais são preservados.
   - Habilitar `PreCompact` + `SessionStart (source == "compact")` para `codex` reutilizando o snapshot sanitizado de `ADR-0016`.

4. **Merge Delimitado em `.codex/config.toml`, Governança MCP e Marketplaces:**
   - Gerenciar em `.codex/config.toml` apenas um bloco delimitado por marcadores (`# >>> kuara managed start >>>` ... `# <<< kuara managed end <<<`) validado via `tomllib.loads()` antes da escrita, preservando comentários e `[mcp_servers]` do usuário.
   - Estender `mcp_catalog.py` (`SNIPPET_CLIENTS` com `"codex"`), `doctor.py` (auditoria de `[mcp_servers]`, `.codex/rules/kuara.rules` e alerta sobre `shell_environment_policy.ignore_default_excludes = true`) e manifestos nativos (`.codex-plugin/plugin.json`, `plugin/.codex-plugin/plugin.json` e `.agents/plugins/marketplace.json` apontando para `"./plugin"` sem `hooks` nem `mcpServers`). Os dois manifestos de plugin declaram a versão da distribuição. O marketplace local obtém sua versão do manifesto apontado por `./plugin`.

5. **Integridade Anti-Tamper e Fronteira Humana:**
   - Preservar `scripts/harness/cli.py`, `.agents/hooks.json`, `harness/core.toml` e `harness/baseline.json` intocados pelo agente; selar os novos digests em `harness/baseline.json` exclusivamente em tarefa humana dedicada (`uv run python scripts/harness/check_tamper.py --update`).

   - A selagem desta entrega cobre `scripts/harness/_guards_integrity.py`, `scripts/harness/_guards_workflow.py`, `scripts/harness/check_structure.py`, `scripts/harness/check_tamper.py`, `scripts/harness/config.py`, `scripts/harness/dialect.py`, `scripts/harness/doctor.py`, `scripts/harness/guards.py`, `scripts/harness/hook.py`, `scripts/harness/init.py`, `scripts/harness/mcp_catalog.py`, `scripts/harness/payload.py`, `scripts/harness/validate_spec.py` e `src/kuara/cli.py`.

## Consequences

- **Segurança multi-provedor consistente (`ASI02`/`ASI03`/`LLM01`/`MCP09`):** `apply_patch` passa pelas mesmas 10 guardas de escrita que `Write`/`Edit`/`write_to_file`, `.codex/rules/kuara.rules` compensa *in-process* o comportamento *fail-open* e a ausência de `"ask"` no Codex, e `_guards_integrity.py` protege `.codex/` e `~/.codex/` (`$CODEX_HOME`).
- **Catálogo e perfis de agentes:** os três marketplaces distribuem skills com instruções compartilhadas. No Codex, os perfis de agentes em TOML e os hooks de projeto são instalados por `kuara init`.
- **Permissões dos subagentes Codex:** os perfis de pesquisa e planejamento desabilitam shell e pedidos de ampliação de permissões. A sessão pai define sandbox e permissões. As restrições de ferramenta complementam as guardas para chamadas cobertas pelo hook. [Contrato de subagentes do Codex](https://learn.chatgpt.com/docs/agent-configuration/subagents).
- **Zero duplicação em workspaces híbridos:** `--agent all` compartilha `.agents/skills/`, `AGENTS.md` e `.harness/` sem sobrescritas conflitantes.

### Alternativas descartadas

- **Clonar `_CLAUDE_TOOL_MAP` e regexes de prosa para um `_CODEX_TOOL_MAP`:** descartada pelo histórico de corrupção textual e por não atender instalações diretas via Marketplace (`EveryInc/compound-engineering-plugin PR #2228`).
- **Emitir `"permissionDecision": "ask"` em `PreToolUse` para o Codex:** descartada porque a documentação oficial do Codex confirma que `"ask"` não é suportado, falha o hook e permite a execução (*fail-open*).
- **Apontar `.agents/plugins/marketplace.json` para `"path": "./"` ou adicionar `$schema` `agent-plugins.org` em `plugin/plugin.json`:** o contrato Kûara exige o caminho explícito do pacote distribuível `./plugin`. A configuração preserva as oito chaves de `plugin/plugin.json` e evita as restrições do schema externo (`openai/codex#37027`).
- **Adicionar dependência externa (`tomli-w` / `tomlkit`) para editar `.codex/config.toml`:** descartada por violar o invariante `stdlib-only` (`ADR-0002`).
