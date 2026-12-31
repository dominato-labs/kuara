# Progresso: Expansão de Hooks e Subagentes do Claude Code

- **Feature:** `claude-hooks-subagents` em `specs/claude-hooks-subagents/`
- **Fase atual:** Review
- **Última atualização:** 2026-12-31

Memória paginada entre sessões: mantenha o **Core State** acima de 40 linhas enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`. É proibido registrar caminhos absolutos de host em `specs/*/progress.md`: use exclusivamente caminhos relativos ou nomes de branch/worktree.

## Core State (Estado Ativo)

- **Correlation ID:** n/a
- **Sync Mode:** none
- **Wave:** P5 (issue #31; sincronizada com `origin/main` pós-PR #42 `v0.15.0`, bump `0.16.0` aplicado)
- **Handoff Origem:** n/a
- **Spec Par:** n/a
- **Concluído:** Gate 1 (`SPEC VALID`), Gate 2 (`SPEC VALID` + revisão externa `APROVADO COM AJUSTES`), Gate 3 (`SPEC VALID`), Tarefas `1.1–1.2`, `2.1–2.2`, `3.1` (`ADR-0016` + sensores), `4.1` (`code-reviewer` `PASS` + `security-auditor` `PASS`), sync com `origin/main` e bump `0.16.0` (`CHANGELOG.md`, manifestos, `uv.lock`, catálogo público)
- **Em andamento:** `WAITING_HUMAN` no nó `5.1` (`- _Executor: humano_`: selagem de `harness/baseline.json`)
- **Bloqueios e anti-loop:** nenhum (drift esperado de `check_tamper` exclusivamente em `scripts/harness/dialect.py`, `scripts/harness/payload.py` e `scripts/harness/hook.py` até a tarefa humana `5.1`)
- **Próximo passo:** aguardar selagem humana de `harness/baseline.json` (`uv run python scripts/harness/check_tamper.py --update`), rodar `verify.py` completo (`ALL GATES PASSED`) e abrir PR (`Closes #31`)

## Gates

- [x] Gate 1 (Specify): sensor=`pass` | human=`approved` — `validate_spec.py` imprimiu `SPEC VALID`
- [x] Gate 2 (Design): sensor=`pass` | human=`approved` — `validate_spec.py` imprimiu `SPEC VALID` + revisão externa `APROVADO COM AJUSTES` incorporados (`PreCompact` + `SessionStart` `source=="compact"`, `O_NOFOLLOW`/teto pré-leitura, EchoLeak completo)
- [x] Gate 3 (Tasks): sensor=`pass` | human=`approved` — `validate_spec.py` imprimiu `SPEC VALID` (dependências só para trás, sem ciclos, nó humano 5.1 isolado)
- [ ] Gate 4 (Implement): sensor=`waiting_human` | human=`pending` — 13 sensores estáticos/estruturais verdes + `code-reviewer` `VEREDITO: PASS` + `security-auditor` `VEREDITO: PASS`; pendente apenas selagem humana de `harness/baseline.json` (nó `5.1`) e `verify.py` completo pós-selagem

## Recall (Decisões Recentes)

- 2026-12-31 - Escopo confirmado na documentação oficial do Claude Code (`PreCompact` gravando snapshot + `systemMessage` e `SessionStart` com `source == "compact"` reinjetando `[UNTRUSTED_SPEC_STATE]`, `InstructionsLoaded` observacional com `file_path`/`memory_type`/`load_reason`, `"onFailure": "block"` em hooks de guarda `PreToolUse`, `isolation: worktree` no `implementer` e `omitClaudeMd: true` no `researcher`).
- 2026-12-31 - Arquivos protegidos tocados limitados estritamente a `scripts/harness/dialect.py`, `scripts/harness/payload.py` e `scripts/harness/hook.py`, documentados em `docs/adr/0016-claude-hooks-and-subagents.md`; selagem de `harness/baseline.json` isolada como tarefa humana.

## Archival (Referências Frias)

- Decisões arquiteturais consolidadas e alternativas descartadas vivem em `design.md` e `docs/adr/0016-claude-hooks-and-subagents.md`.
