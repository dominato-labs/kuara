# Progresso: release-automation

## Estado Atual
- **Fase:** Gate 4 (`Implement`) — `WAITING_HUMAN` na Tarefa 5 (selagem humana de `harness/baseline.json`)
- **Worktree:** `wt-release-automation`
- **Branch:** `feat/release-automation`
- **Issue:** `#35`

## Gates
- [x] Gate 1 (`Specify`): `requirements.md` com `SPEC VALID`, aprovado pela sessão principal (governança permanente do dono)
- [x] Gate 2 (`Design` + `## Segurança`): `design.md` com `SPEC VALID` + revisão externa de conhecimento (`APROVADO COM AJUSTES`, 3 ajustes incorporados como D8/D9 e critérios 2.2, 2.4, 2.6, 3.2) + aprovação pela sessão principal
- [x] Gate 3 (`Tasks`): `tasks.md` com `SPEC VALID`, aprovado pela sessão principal
- [ ] Gate 4 (`Implement`): Tarefas 1–4 concluídas; revisões independentes intermediárias concluídas (`security-auditor` `VEREDITO: PASS`; `code-reviewer` `VEREDITO: FAIL` na 1ª rodada corrigido em `0ebb876` e `154141a` -> re-revisão `VEREDITO: PASS`). Aguardando autorização humana para a Tarefa 5 (`check_tamper.py --update` em `harness/baseline.json` por edição em `scripts/harness/doctor.py`) e execução final da Tarefa 6 (`verify.py` completo + revisão final pós-bump).

## Decisões Registradas
- Integração sequencial: `#22` mesclada em `origin/main` (`1938cac`, versão `0.11.0`); `origin/main` sincronizada via `git merge origin/main` (`97f529e`) e bump MINOR definido como `0.12.0`.
- Regravar `harness/baseline.json` é nó humano (Tarefa 5); nenhum agente sela sem autorização explícita do dono.
- ADR-0012 adicionada em `docs/adr/0012-release-automation-workflow.md` documentando `.github/workflows/release.yml`, guarda `refs/heads/main`, verificação de commit de tag existente, isenção estreita em `tests/harness/test_profiles.py` e selagem de `harness/baseline.json`.
