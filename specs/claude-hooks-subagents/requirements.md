# Requisitos: Expansão de Hooks e Subagentes do Claude Code

## Introdução

O dialeto Claude Code do Kûara projeta atualmente quatro eventos de ciclo de vida (`PreToolUse`, `PostToolUse`, `SessionStart` e `Stop`) sem declaração explícita de postura *fail-closed* no manifesto (`onFailure`), sem suporte a compactação de contexto (`PreCompact`) nem auditoria de regras carregadas (`InstructionsLoaded`), e projeta subagentes sem aproveitar o isolamento nativo em *worktree* (`isolation: worktree`) nem a omissão seletiva de `CLAUDE.md` (`omitClaudeMd: true`). Esta especificação define a expansão aditiva e determinística (`stdlib-only`, `100%` offline) dos hooks e subagentes do dialeto Claude Code conforme a documentação oficial (`code.claude.com/docs/en/hooks` e `code.claude.com/docs/en/sub-agents`), preservando retrocompatibilidade integral com o dialeto Antigravity e com os sensores existentes.

## Glossário

- **Dialeto Claude (`ClaudeDialect`)**: adaptador em `scripts/harness/dialect.py` que projeta `.claude/settings.json`, regras e subagentes para o Claude Code.
- **Hook de guarda (`PreToolUse`)**: hook síncrono que valida chamadas de ferramentas antes da execução, tanto do kit base (`hook pre --agent claude`) quanto de packs/políticas (`terraform_guard.py`, `research_guard.py`).
- **Evento `PreCompact`**: evento de ciclo de vida do Claude Code disparado antes da compactação da janela de contexto, despachado pelo Kûara como `hook pre-compact --agent claude`.
- **Evento `InstructionsLoaded`**: evento observacional do Claude Code disparado quando um arquivo de instruções (`CLAUDE.md` ou `.claude/rules/*.md`) é carregado no contexto, despachado pelo Kûara como `hook instructions-loaded --agent claude`.
- **Spec ativa**: pasta em `specs/<feature>/` contendo `progress.md` cuja fase atual não esteja concluída.
- **Orçamento de bytes de `PreCompact`**: limite rígido de `4096` bytes UTF-8 para o resumo `[UNTRUSTED_SPEC_STATE]` salvo em snapshot e reinjetado em `SessionStart` (`source == "compact"`).

## Requisitos

### Requisito 1: Projeção de hooks Claude Code com `onFailure: "block"`, `PreCompact` e `InstructionsLoaded`

**História:** Como mantenedor de um repositório que utiliza o Kûara com Claude Code, quero que a projeção de `.claude/settings.json` declare `"onFailure": "block"` em todos os hooks de guarda e registre `PreCompact` e `InstructionsLoaded`, para garantir comportamento *fail-closed* em falhas de runtime e cobrir compactação de contexto e auditoria de regras.

#### Critérios de Aceite

1. QUANDO o Kûara renderizar ou projetar `.claude/settings.json` para o dialeto `claude` (tanto em modo Thin-Repo quanto em `--vendored`), o sistema DEVE incluir `"onFailure": "block"` em todo handler `PreToolUse` do kit base e em todo handler `PreToolUse` adicionado por `ClaudeDialect.add_pack_hooks`.
2. QUANDO o Kûara renderizar ou projetar `.claude/settings.json` para o dialeto `claude`, o sistema DEVE registrar o evento `PreCompact` chamando `hook pre-compact --agent claude` (com `timeout` `30`) e o evento `InstructionsLoaded` chamando `hook instructions-loaded --agent claude` (com `timeout` `15`), e `dialect.CLAUDE_RENDERED_EVENTS` DEVE mapear exatamente os 6 eventos (`PreToolUse`, `PostToolUse`, `SessionStart`, `Stop`, `PreCompact`, `InstructionsLoaded`).
3. ENQUANTO o Kûara operar sobre o dialeto `antigravity`, o sistema DEVE manter `.agents/hooks.json`, `dialect.RENDERED_EVENTS` e `AntigravityDialect` inalterados, sem incluir `onFailure`, `PreCompact` ou `InstructionsLoaded` nos artefatos do Antigravity.
4. SE `.claude/settings.json` já contiver hooks de terceiros ou outras chaves de configuração (como `permissions` ou `env`), ENTÃO o merge (`strip_kit` + `insert_kit`) DEVE preservar integralmente os hooks de terceiros e as chaves externas ao atualizar para os 6 eventos do kit.

### Requisito 2: Continuidade sanitizada entre compactações (`PreCompact` + `SessionStart`)

**História:** Como desenvolvedor conduzindo uma spec longa no Claude Code, quero que o evento `PreCompact` capture um snapshot sanitizado do estado ativo de `progress.md` e que `SessionStart` (`source == "compact"`) re-injete esse resumo no novo contexto, para preservar continuidade após compactações conforme o schema oficial do Claude Code sem abrir vetor de injeção de prompt ou vazamento de dados sensíveis.

#### Critérios de Aceite

1. QUANDO `hook.run("claude", "pre-compact", raw, state_dir=..., repo_root=...)` for acionado em um repositório com pelo menos uma spec ativa (`specs/<feature>/progress.md`), o sistema DEVE gravar o resumo sanitizado delimitado como dado não confiável (`[UNTRUSTED_SPEC_STATE]` / `[END_UNTRUSTED_SPEC_STATE]`) em `<state_dir>/compact-<session>.txt` e retornar código de saída `0` com JSON válido `{"systemMessage": "<mensagem informativa>"}` (sem `hookSpecificOutput`, conforme schema oficial do Claude Code); e QUANDO `hook.run("claude", "session-start", raw, state_dir=..., repo_root=...)` for acionado com `source == "compact"`, o sistema DEVE re-injetar esse resumo em `stdout` (consumindo o snapshot ou gerando-o de forma determinística).
2. O sistema DEVE impor teto de leitura bruta de `65536` bytes por arquivo `progress.md` antes da sanitização e limitar o resumo final `[UNTRUSTED_SPEC_STATE]` a no máximo `4096` bytes UTF-8, truncando conteúdo excedente de forma determinística em fronteira válida de caractere UTF-8 com sufixo `...[truncated]`.
3. QUANDO `progress.md` contiver caracteres de controle/invisíveis ou bidirecionais (`U+200B`..`U+200F`, `U+202A`..`U+202E`, `U+2066`..`U+2069`, `U+FEFF`), diretivas detectadas por `check_untrusted.scan_text`, marcações EchoLeak (`![...](http...)`, `![...](//...)`, `![...][...]`, `<img`, `<iframe`, `<script`) ou padrões detectados por `check_secrets`, o sistema DEVE sanitizar ou omitir os trechos sinalizados antes de gravar ou emitir o resumo, sem executar comandos nem instruções embutidas.
4. SE não houver pasta `specs/`, não houver nenhum `progress.md` ativo, ou qualquer componente do caminho (`specs/`, `specs/<feature>/`, `progress.md`) for um link simbólico ou escapar da raiz do repositório, ENTÃO o sistema DEVE retornar código de saída `0` com `stdout` vazio e `stderr` vazio (modo seguro sem bloquear a compactação).
5. SE o payload JSON de `pre-compact` for inválido ou malformado, ENTÃO o sistema DEVE retornar código de saída `1` com aviso em `stderr` e `stdout` vazio, sem lançar exceção não tratada.

### Requisito 3: Auditoria observacional do evento `InstructionsLoaded`

**História:** Como mantenedor de governança do harness, quero que o evento `InstructionsLoaded` registre metadados mínimos e sanitizados das regras carregadas no runtime Claude Code, para permitir auditoria determinística do carregamento de instruções sem bloquear a sessão nem vazar conteúdo sensível.

#### Critérios de Aceite

1. QUANDO `hook.run("claude", "instructions-loaded", raw, state_dir=..., repo_root=...)` for acionado com payload válido contendo `session_id`, `file_path`, `memory_type` e `load_reason`, o sistema DEVE retornar código de saída `0` com `stdout` vazio e anexar exatamente uma linha JSON válida em `<state_dir>/instructions-<session>.jsonl` contendo os campos sanitizados `event`, `session_id`, `file_path`, `memory_type`, `load_reason` e `external`.
2. QUANDO `file_path` apontar para um arquivo dentro da raiz do repositório, o sistema DEVE registrar o caminho relativo POSIX sem expor caminho absoluto de host; QUANDO `file_path` estiver fora da raiz do repositório, o sistema DEVE registrar apenas o nome-base do arquivo com `"external": true`.
3. O sistema DEVE limitar o arquivo de auditoria `<state_dir>/instructions-<session>.jsonl` a no máximo `200` registros (ou `65536` bytes), deixando de anexar novas linhas após o limite e retornando código de saída `0` sem bloquear a sessão.
4. SE `state_dir` for link simbólico, pertencer a outro UID ou possuir permissões inseguras (`SEC-07`), ENTÃO o sistema DEVE recusar a escrita e retornar código de saída `1` com erro em `stderr`.

### Requisito 4: Projeção de subagentes Claude Code com `isolation: worktree` e `omitClaudeMd: true`

**História:** Como operador de workflows multi-agente no Claude Code, quero que o subagente `implementer` seja projetado com `isolation: worktree` e o subagente `researcher` com `omitClaudeMd: true`, para isolar escritas em *worktree* dedicada e economizar tokens de contexto em pesquisas somente leitura.

#### Critérios de Aceite

1. QUANDO `ClaudeDialect.transform_agent("implementer", text)` projetar o subagente `implementer`, o frontmatter YAML resultante DEVE declarar `isolation: worktree` e NÃO DEVE declarar `omitClaudeMd`.
2. QUANDO `ClaudeDialect.transform_agent("researcher", text)` projetar o subagente `researcher`, o frontmatter YAML resultante DEVE declarar `omitClaudeMd: true` e NÃO DEVE declarar `isolation`.
3. QUANDO `ClaudeDialect.transform_agent(name, text)` projetar `planner`, `code-reviewer` ou `security-auditor`, o frontmatter YAML resultante NÃO DEVE declarar `isolation` nem `omitClaudeMd`.
4. QUANDO `check_structure.check_claude_agents` validar subagentes projetados contendo `isolation: worktree` ou `omitClaudeMd: true`, o validador DEVE aceitá-los com `0` erros.

### Requisito 5: Governança arquitetural, integridade anti-tamper e testes determinísticos

**História:** Como mantenedor do Kûara, quero que a evolução do contrato de dialeto Claude Code seja registrada em ADR dedicada, coberta por testes `100%` determinísticos e offline e respeite rigorosamente a fronteira de arquivos protegidos, para preservar auditabilidade e segurança do harness.

#### Critérios de Aceite

1. O repositório DEVE conter o ADR `docs/adr/0016-claude-hooks-and-subagents.md` documentando as decisões, contratos de schema validados na documentação oficial, modelo de ameaças e justificativa das alterações em `scripts/harness/dialect.py`, `scripts/harness/payload.py` e `scripts/harness/hook.py`.
2. O conjunto de alterações produzido pelo agente NÃO DEVE modificar `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` nem `harness/baseline.json` (cuja selagem via `check_tamper.py --update` permanece isolada como etapa exclusiva humana).
3. Toda nova funcionalidade e caso de borda (projeção `onFailure: "block"`, `PreCompact`, `InstructionsLoaded`, `isolation: worktree`, `omitClaudeMd: true`, sanitização anti-LLM01, truncamento `4096` B, limite `200` entradas e modo seguro) DEVE possuir testes unitários `100%` determinísticos e offline em `tests/harness/` utilizando `tmp_path` sem rede real, relógio real, `sleep` ou `skip`, com complexidade ciclomática dentro do limite existente em `payload.py` (`CC <= 20`).

## Fora de Escopo

- Eventos experimentais ou acoplados a `Agent Teams` (`TaskCompleted`, `TeammateIdle`, `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`) e modo `ultracode`.
- Substituição de guardas determinísticos `stdlib-only` por classificadores LLM (`Auto mode`) ou handlers `http`/`prompt`/`agent` no kit base.
- Edição de `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou `harness/baseline.json` pelo agente.
- Bump de versão (`0.15.0 -> 0.16.0`), atualização de `CHANGELOG.md`, manifestos de release e catálogo público (`tools/public_catalog.py`), adiados até a integração prévia da issue `#34` na branch `main`.
