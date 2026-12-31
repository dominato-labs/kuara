# Progresso: code-gardening-wave2

- **Fase atual:** Gate 4 (Implement) — `WAITING_HUMAN` na tarefa `2.2` (`check_tamper.py --update`); `origin/main` (`v0.16.0`, `ADR-0016`) mesclado sem conflitos e bump `0.17.0` aplicado
- **Branch:** `feat/code-gardening-wave2`
- **Issue:** `#12`

## Gates
- [x] Gate 1 (Specify): `requirements.md` + `SPEC VALID` (aprovado pela sessão principal)
- [x] Gate 2 (Design): `design.md` (`## Segurança`) + revisão externa de conhecimento (`APROVADO COM AJUSTES`, 3 ajustes incorporados) + `SPEC VALID`
- [x] Gate 3 (Tasks): `tasks.md` + `SPEC VALID` (aprovado pela sessão principal)
- [ ] Gate 4 (Implement): tarefas de agente `1.1..2.1` concluídas; aguardando tarefa humana `2.2` (`check_tamper.py --update` + `verify.py` completo)

## Decisões e Bloqueios
- Ajustes do Gate 2 incorporados: cores fixas em `git diff --color-moved`, `-c core.quotePath=false` + `-z` + rejeição de `--base-ref` iniciado por `-`, leitura anti-TOCTOU (`O_NOFOLLOW` + `S_ISREG` + `<= 1 MiB` + `object_pairs_hook` sem chaves duplicadas), limpeza de `sitecustomize` em `finally` e clarificação `.yaml` (SHA-256) vs. `.json` (diff canônico).
- `origin/main` (`v0.16.0` / `ADR-0016`) mesclado sem conflitos; `ADR-0017` preservado sem colisão.
- Bump MINOR `0.16.0 -> 0.17.0`, `uv.lock`, `CHANGELOG.md` e catálogo público (`contracts/catalog.pt-BR.json` + `.sha256`) sincronizados.
- Pendência humana (`2.2`): executar `uv run python scripts/harness/check_tamper.py --update` para selar `scripts/harness/config.py` em `harness/baseline.json` (ADR-0009 / ADR-0017).
