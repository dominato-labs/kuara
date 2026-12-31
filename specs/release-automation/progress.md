# Progresso: release-automation

## Estado Atual
- **Fase:** Gate 4 (`Implement`) concluído — pronto para Pull Request (`Closes #35`)
- **Worktree:** `wt-release-automation`
- **Branch:** `feat/release-automation`
- **Issue:** `#35`

## Gates
- [x] Gate 1 (`Specify`): `requirements.md` com `SPEC VALID`, aprovado pela sessão principal (governança permanente do dono)
- [x] Gate 2 (`Design` + `## Segurança`): `design.md` com `SPEC VALID` + revisão externa de conhecimento (`APROVADO COM AJUSTES`, 3 ajustes incorporados como D8/D9 e critérios 2.2, 2.4, 2.6, 3.2) + aprovação pela sessão principal
- [x] Gate 3 (`Tasks`): `tasks.md` com `SPEC VALID`, aprovado pela sessão principal
- [x] Gate 4 (`Implement`): Tarefas 1–7 concluídas, `verify.py` completo (`ALL GATES PASSED`, 16 gates) e auditoria independente final (`code-reviewer` + `security-auditor`, ambos `VEREDITO: PASS`).

## Decisões Registradas
- Integração sequencial: `#22` mesclada em `origin/main` (`1938cac`, versão `0.11.0`); `origin/main` sincronizada via `git merge origin/main` (`97f529e`) e bump MINOR definido como `0.12.0`.
- Escopo adicional aprovado: versão desacoplada de `scripts/harness/doctor.py` (resolução `pyproject.toml` -> `importlib.metadata` -> `"unknown"`, sem literais em nenhum arquivo de `harness/baseline.json`), `fleet.py` compatível com resolução dinâmica e legado *vendored*, `check_changelog.py` atualizado sem enfraquecer demais manifestos e `ADR-0013` registrada em `docs/adr/0013-decouple-version-from-protected-harness.md`.
- Regravar `harness/baseline.json` é nó humano (Tarefa 6); nenhum agente sela sem autorização explícita do dono.
