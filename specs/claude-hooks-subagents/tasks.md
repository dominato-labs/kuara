# Plano de Implementação: Expansão de Hooks e Subagentes do Claude Code

## Visão Geral

O trabalho é dividido em três fatias verticais determinísticas (`dialect` + template -> `payload` + `hook` -> ADR-0016 + sensores), seguidas de revisão independente (`code-reviewer` + `security-auditor`) e da etapa dedicada exclusiva humana para selagem de `harness/baseline.json`.

Regras do plano:

- As tarefas rodam de cima para baixo e as dependências só apontam para tarefas anteriores, sem dependência para frente e sem ciclos.
- **Atomicidade de executor:** a selagem de `harness/baseline.json` (`check_tamper.py --update`) é isolada no nó `5.1` com `- _Executor: humano_` e nunca delegada ao `implementer`.
- O teste vem antes da implementação em cada fatia vertical (par TDD Red -> Green no mesmo turno).
- As referências de requisitos citam IDs de critérios que existem em `requirements.md`.

## Tarefas

- [x] 1. Projeção de hooks e subagentes no dialeto Claude Code (`settings.claude.json` e `dialect.py`)
  - [x] 1.1 Escrever testes de projeção de `"onFailure": "block"`, `PreCompact`, `InstructionsLoaded`, `isolation: worktree` e `omitClaudeMd: true` (devem falhar)
    - Adicionar testes em `tests/harness/test_dialect.py` cobrindo `CLAUDE_RENDERED_EVENTS` (6 eventos), `"onFailure": "block"` em `PreToolUse` (template, Thin-Repo, `--vendored` e `add_pack_hooks`), preservação de hooks de terceiros no merge, `AntigravityDialect` inalterado, `transform_agent` para `implementer`/`researcher`/demais e validação em `check_structure.check_claude_agents`.
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 4.1, 4.2, 4.3, 4.4_
  - [x] 1.2 Implementar projeção em `harness/templates/settings.claude.json` e `scripts/harness/dialect.py` e atualizar fixtures de testes existentes
    - Atualizar `harness/templates/settings.claude.json`, `CLAUDE_RENDERED_EVENTS`, `ClaudeDialect.add_pack_hooks` e `ClaudeDialect.transform_agent`; atualizar fixtures legadas de 4 eventos em `tests/harness/` para os 6 eventos oficiais.
    - Demo: `uv run pytest tests/harness/test_dialect.py tests/harness/test_init.py tests/harness/test_check_structure.py -q`
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 4.1, 4.2, 4.3, 4.4_
    - _Depende de: 1.1_

- [x] 2. Parsing de payload e handlers `PreCompact`, `SessionStart (source=="compact")` e `InstructionsLoaded` (`payload.py` e `hook.py`)
  - [x] 2.1 Escrever testes determinísticos de payload e handlers (devem falhar)
    - Adicionar testes em `tests/harness/test_payload.py` (`pre-compact`, `instructions-loaded`, `source == "compact"`, `CC <= 20`) e em `tests/harness/test_hook.py` (snapshot `PreCompact` + `systemMessage`, reinjeção em `SessionStart` com `source == "compact"`, teto pré-leitura `65536` B, truncamento UTF-8 `4096` B, sanitização bidi/untrusted/EchoLeak completo/segredos, anti-TOCTOU/symlinks em todos os níveis, no-op seguro, JSON inválido, `InstructionsLoaded` relativo/externo, teto `200` linhas e `SEC-07` em `STATE_DIR`).
    - _Requisitos: 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 5.3_
    - _Depende de: 1.2_
  - [x] 2.2 Implementar parsing em `scripts/harness/payload.py` e handlers em `scripts/harness/hook.py`
    - Estender `EVENTS` e `Event` em `payload.py` via helper dedicado mantendo `CC <= 20`; implementar `handle_pre_compact`, reinjeção pós-compactação em `handle_session_start` e `handle_instructions_loaded` em `hook.py` com `O_NOFOLLOW`, `SEC-07`, sanitização completa e limites de bytes/linhas.
    - Demo: `uv run pytest tests/harness/test_payload.py tests/harness/test_hook.py -q`
    - _Requisitos: 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 5.3_
    - _Depende de: 2.1_

- [x] 3. Governança arquitetural (ADR-0016) e validação da suíte completa de sensores
  - [x] 3.1 Redigir `docs/adr/0016-claude-hooks-and-subagents.md` e validar sensores automatizados
    - Criar `docs/adr/0016-claude-hooks-and-subagents.md` documentando decisões (`D1..D7`), contratos validados na documentação oficial e justificativa para `dialect.py`, `payload.py` e `hook.py`.
    - Executar `uv run ruff format --check .`, `uv run ruff check .`, `uv run pyright`, `uv run python scripts/harness/validate_spec.py --all`, `uv run python scripts/harness/check_structure.py`, `uv run python harness/packs/github/scripts/check_oss_hygiene.py` e `uv run pytest` (registrando explicitamente a pendência esperada de `check_tamper` para os 3 arquivos protegidos até a tarefa `5.1`).
    - Demo: `uv run ruff check . && uv run pyright && uv run python scripts/harness/validate_spec.py --all`
    - _Requisitos: 5.1, 5.2, 5.3_
    - _Depende de: 2.2_

- [x] 4. Revisão independente de código e segurança
  - [x] 4.1 Executar `code-reviewer` e `security-auditor` em contexto independente sobre o diff completo
    - Releitura de `git diff --stat` confirmando que `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` e `harness/baseline.json` permanecem intactos; obter `VEREDITO: PASS` de ambos os revisores.
    - _Requisitos: 5.1, 5.2, 5.3_
    - _Depende de: 3.1_

- [ ] 5. Selagem humana de `harness/baseline.json` e gate final
  - [ ] 5.1 Atualizar `harness/baseline.json` e executar `uv run python scripts/harness/verify.py` completo
    - _Executor: humano_
    - Executar `uv run python scripts/harness/check_tamper.py --update` para selar os hashes de `scripts/harness/dialect.py`, `scripts/harness/payload.py` e `scripts/harness/hook.py`, seguido de `uv run python scripts/harness/verify.py` com `ALL GATES PASSED`.
    - _Requisitos: 5.2, 5.3_
    - _Depende de: 4.1_

## Notas

- Bump de versão (`0.15.0 -> 0.16.0`), `CHANGELOG.md`, catálogo público e abertura de Pull Request ficam adiados para após o merge da issue `#34` na branch `main`.
