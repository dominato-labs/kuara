# Progresso: release-automation

## Estado Atual
- **Fase:** Gate 4 (`Implement`) — `WAITING_HUMAN` na Tarefa 6 (selagem humana única de `harness/baseline.json`)
- **Worktree:** `wt-release-automation`
- **Branch:** `feat/release-automation`
- **Issue:** `#35`

## Gates
- [x] Gate 1 (`Specify`): `requirements.md` com `SPEC VALID`, aprovado pela sessão principal (governança permanente do dono)
- [x] Gate 2 (`Design` + `## Segurança`): `design.md` com `SPEC VALID` + revisão externa de conhecimento (`APROVADO COM AJUSTES`, 3 ajustes incorporados como D8/D9 e critérios 2.2, 2.4, 2.6, 3.2) + aprovação pela sessão principal
- [x] Gate 3 (`Tasks`): `tasks.md` com `SPEC VALID`, aprovado pela sessão principal
- [ ] Gate 4 (`Implement`): Tarefas 1–5 (incluindo desacoplamento de versão do perímetro anti-tamper + `ADR-0013`) concluídas. Aguardando autorização humana única para a Tarefa 6 (`check_tamper.py --update` em `harness/baseline.json` para `scripts/harness/doctor.py` e `scripts/harness/fleet.py`) e fechamento da Tarefa 7 (`verify.py` completo + revisão final).

## Decisões Registradas
- Integração sequencial: `#22` mesclada em `origin/main` (`1938cac`, versão `0.11.0`); `origin/main` sincronizada via `git merge origin/main` (`97f529e`) e bump MINOR definido como `0.12.0`.
- Escopo adicional aprovado: versão desacoplada de `scripts/harness/doctor.py` (resolução `pyproject.toml` -> `importlib.metadata` -> `"unknown"`, sem literais em nenhum arquivo de `harness/baseline.json`), `fleet.py` compatível com resolução dinâmica e legado *vendored*, `check_changelog.py` atualizado sem enfraquecer demais manifestos e `ADR-0013` registrada em `docs/adr/0013-decouple-version-from-protected-harness.md`.
- Regravar `harness/baseline.json` é nó humano (Tarefa 6); nenhum agente sela sem autorização explícita do dono.
