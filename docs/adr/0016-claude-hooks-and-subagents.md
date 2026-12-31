# ADR-0016: Expansão de Hooks e Subagentes do Dialeto Claude Code (`PreCompact`, `InstructionsLoaded`, `onFailure: "block"`, `isolation: worktree` e `omitClaudeMd`)

- Date: 2026-12-31
- Status: Accepted

## Context

- O dialeto Claude Code do **Kûara** (`scripts/harness/dialect.py`, `harness/templates/settings.claude.json`, `scripts/harness/payload.py` e `scripts/harness/hook.py`) projetava apenas quatro eventos (`PreToolUse`, `PostToolUse`, `SessionStart` e `Stop`) sem declaração explícita de postura *fail-closed* no manifesto (`onFailure`) e projetava subagentes em `.claude/agents/*.md` sem aproveitar o isolamento nativo em *worktree* nem a omissão seletiva de `CLAUDE.md`.
- A documentação oficial do Claude Code (`code.claude.com/docs/en/hooks` e `code.claude.com/docs/en/sub-agents`, `v2.1.329+`) disponibiliza nativamente, com zero dependência externa:
  - `"onFailure": "block"` em handlers `command`/`http` para impor falha fechada quando o hook crasha, excede o timeout ou retorna saída inválida;
  - `PreCompact` (disparado antes da compactação da janela de contexto; aceita `systemMessage` e efeitos colaterais locais, mas não suporta `hookSpecificOutput.additionalContext`, delegando a reinjeção de contexto pós-compactação a `SessionStart` quando `source == "compact"`);
  - `InstructionsLoaded` (evento estritamente observacional com `file_path`, `memory_type` e `load_reason`);
  - `isolation: worktree` e `omitClaudeMd: true` no frontmatter YAML de subagentes em `.claude/agents/*.md`.
- `scripts/harness/dialect.py`, `scripts/harness/payload.py` e `scripts/harness/hook.py` integram o perímetro anti-tamper monitorado por `harness/baseline.json`; portanto, sua evolução exige justificativa arquitetural explícita neste ADR e selagem humana posterior da baseline (`check_tamper.py --update`).

## Decision

Expandir de forma estritamente aditiva, `stdlib-only` e `100%` offline o dialeto Claude Code e o dispatcher de hooks do Kûara, preservando integralmente o dialeto Google Antigravity (`.agents/hooks.json`, `AntigravityDialect`) e a fronteira de recuperação (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`).

1. **Manifesto e projeção de hooks (`harness/templates/settings.claude.json` e `scripts/harness/dialect.py`):**
   - Declarar `"onFailure": "block"` em todos os handlers `PreToolUse` do dialeto Claude (template base e `ClaudeDialect.add_pack_hooks` para packs/policies como `terraform` e `research`). Hooks observacionais ou pós-execução (`PostToolUse`, `SessionStart`, `Stop`, `PreCompact`, `InstructionsLoaded`) não recebem `onFailure: "block"` para evitar travamento por erro transitório.
   - Expandir `CLAUDE_RENDERED_EVENTS` para seis eventos: `PreToolUse` (`pre`), `PostToolUse` (`post`), `SessionStart` (`session-start`), `Stop` (`stop`), `PreCompact` (`pre-compact`, `timeout: 30`) e `InstructionsLoaded` (`instructions-loaded`, `timeout: 15`). `scripts/harness/check_structure.py` e `scripts/harness/init.py` consomem `dialect.CLAUDE_RENDERED_EVENTS` dinamicamente, permanecendo inalterados.
   - Preservar `AntigravityDialect`, `RENDERED_EVENTS` e `harness/templates/hooks.antigravity.json` intactos.

2. **Frontmatter de subagentes Claude Code (`scripts/harness/dialect.py`):**
   - Declarar `_CLAUDE_SUBAGENT_ISOLATION = {"implementer": "worktree"}` e `_CLAUDE_SUBAGENT_OMIT_CLAUDE_MD = {"researcher": True}`.
   - Em `ClaudeDialect.transform_agent`, emitir `isolation: worktree` apenas para `implementer` e `omitClaudeMd: true` apenas para `researcher`, deixando `planner`, `code-reviewer` e `security-auditor` sem esses campos.

3. **Normalização de payloads (`scripts/harness/payload.py`):**
   - Estender `EVENTS` com `"pre-compact"` e `"instructions-loaded"`.
   - Adicionar campos opcionais (`str = ""`) ao dataclass `Event`: `file_path`, `memory_type`, `load_reason`, `compact_trigger` e `session_source`, extraídos em helper dedicado (`_extract_lifecycle_fields`) mantendo a complexidade ciclomática de todas as funções dentro do teto `CC <= 20`.

4. **Continuidade pós-compactação e auditoria observacional (`scripts/harness/hook.py`):**
   - **`handle_pre_compact` + `SessionStart (source == "compact")`:** `PreCompact` coleta specs ativas em `specs/*/progress.md` em ordem alfabética determinística (rejeitando symlinks em `specs/`, `specs/<feature>/` e `progress.md`, abrindo com `O_NOFOLLOW` + `stat.S_ISREG` e teto pré-leitura de `65536` bytes), sanitiza caracteres invisíveis/bidi, diretivas sinalizadas por `check_untrusted.scan_text`, segredos sinalizados por `check_secrets.scan_text` e marcações EchoLeak completas (`![...](http...)`, `![...](//...)`, `![...][...]`, `<img`, `<iframe`, `<script`), encapsula em `[UNTRUSTED_SPEC_STATE]` / `[END_UNTRUSTED_SPEC_STATE]` dentro de `4096` bytes UTF-8 (`...[truncated]`), grava o snapshot em `<state_dir>/compact-<session>.txt` (`SEC-07`, `0o600`, `O_NOFOLLOW`) e emite apenas `{"systemMessage": "..."}` (sem `hookSpecificOutput`). No `SessionStart` com `source == "compact"`, o dispatcher consome o snapshot (ou gera o resumo em fallback) e o re-injeta em `stdout`. Sem spec ativa ou em caso de symlink/erro de leitura, retorna `Response(0)` silencioso.
   - **`handle_instructions_loaded`:** estritamente observacional (retorna `Response(0)` com `stdout` vazio). Valida `STATE_DIR` (`SEC-07`), recusa log alvo se for symlink, relativiza `file_path` ao `repo_root` (ou registra apenas basename com `"external": true` quando externo), trunca strings em `256` caracteres e anexa 1 linha JSON em `<state_dir>/instructions-<session>.jsonl` usando `O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW` (`0o600`), respeitando o teto de `200` linhas ou `65536` bytes por sessão.

5. **Integridade anti-tamper e fronteira humana:**
   - Manter intocados pelo agente `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`, `scripts/harness/check_structure.py`, `scripts/harness/init.py` e `harness/baseline.json`.
   - Selar os novos digests de `scripts/harness/dialect.py`, `scripts/harness/payload.py` e `scripts/harness/hook.py` exclusivamente por ação humana (`uv run python scripts/harness/check_tamper.py --update`).

## Consequences

- **Postura *fail-closed* nativa no Claude Code:** crashes ou timeouts em hooks `PreToolUse` (base e packs) passam a bloquear a ação em vez de degradar para *fail-open* (`ASI02`/`ASI03`).
- **Continuidade resiliente e segura entre compactações:** o par oficial `PreCompact` -> `SessionStart (source == "compact")` preserva o estado ativo da spec sob sanitização anti-LLM01, anti-EchoLeak, anti-TOCTOU e orçamento estrito de `4096` bytes.
- **Isolamento e economia de contexto em subagentes:** `implementer` passa a executar em worktree dedicada (`isolation: worktree`) e `researcher` evita carregar `CLAUDE.md` desnecessariamente (`omitClaudeMd: true`).
- **Custo controlado de integridade:** apenas 3 arquivos protegidos (`dialect.py`, `payload.py`, `hook.py`) exigem atualização humana única de `harness/baseline.json`.
- **Limites explícitos:** eventos experimentais (`TaskCompleted`, `TeammateIdle`, `Agent Teams`, `ultracode`) e classificadores LLM (`Auto mode`) permanecem fora de escopo; a validação de runtime do binário proprietário do Claude Code permanece externa à suíte offline do Kûara.

### Alternativas descartadas

- **Emitir `hookSpecificOutput.additionalContext` diretamente em `PreCompact`:** descartada porque o schema oficial do Claude Code não aceita `hookSpecificOutput` em `PreCompact`; adotado o padrão oficial de snapshot em `PreCompact` + reinjeção em `SessionStart (source == "compact")`.
- **Aplicar `"onFailure": "block"` em todos os 6 eventos:** descartada porque `InstructionsLoaded` é estritamente observacional e bloquearia carregamento de instruções em erro transitório.
- **Ordenar specs ativas por `mtime` em `PreCompact`:** descartada por não-determinismo; adotada ordem alfabética fixa.
- **Alterar `check_structure.py` ou `init.py`:** descartada por ampliar desnecessariamente a superfície de arquivos protegidos em `harness/baseline.json`.
