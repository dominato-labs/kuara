# Progresso: code-gardening-wave2

- **Fase atual:** Gate 4 (Implement) — `WAITING_HUMAN` na tarefa `2.2` (`check_tamper.py --update`); tarefas de agente `1.1..2.1` concluídas; executando sensores e revisões independentes (`code-reviewer` + `security-auditor`)
- **Branch:** `feat/code-gardening-wave2`
- **Issue:** `#12`

## Gates
- [x] Gate 1 (Specify): `requirements.md` + `SPEC VALID` (aprovado pela sessão principal)
- [x] Gate 2 (Design): `design.md` (`## Segurança`) + revisão externa de conhecimento (`APROVADO COM AJUSTES`, 3 ajustes incorporados) + `SPEC VALID`
- [x] Gate 3 (Tasks): `tasks.md` + `SPEC VALID` (aprovado pela sessão principal)
- [ ] Gate 4 (Implement): tarefas TDD concluídas + `verify` + `code-reviewer` + `security-auditor`

## Decisões e Bloqueios
- Ajustes do Gate 2 incorporados: cores fixas em `git diff --color-moved`, `-c core.quotePath=false` + `-z` + rejeição de `--base-ref` iniciado por `-`, leitura anti-TOCTOU (`O_NOFOLLOW` + `S_ISREG` + `<= 1 MiB` + `object_pairs_hook` sem chaves duplicadas), limpeza de `sitecustomize` em `finally` e clarificação `.yaml` (SHA-256) vs. `.json` (diff canônico).
- Bump de versão (`0.16.0 -> 0.17.0`), `CHANGELOG.md` e catálogo público adiados até o merge da fila anterior (`#31`).
- ADR reservado como `0017` para evitar colisão com `0016` da fila anterior.
- Selagem de `harness/baseline.json` (`check_tamper.py --update`) após extensão de `scripts/harness/config.py` isolada como tarefa `2.2` (`- _Executor: humano_`).
