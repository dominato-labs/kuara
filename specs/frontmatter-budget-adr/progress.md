# Progresso: frontmatter-budget-adr

## Estado Atual
- **Fase:** `WAITING_HUMAN` — Tarefa 3 (`- _Executor: humano_`: selagem de `harness/baseline.json` + abertura do PR `#19`)
- **Worktree:** `/data/OpenBot/Workspaces/kuara/wt-frontmatter-budget-adr`
- **Branch:** `feat/frontmatter-budget-adr` (base `main @ 5d8627b`, `v0.10.0`)
- **Issue:** `dominato-labs/kuara#19`

## Gates
- [x] Gate 1 (`Specify`): `requirements.md` validado com `SPEC VALID`
- [x] Gate 2 (`Design` + `## Segurança`): `design.md` validado com `SPEC VALID` + parecer do Bibliotecário (`APROVADO COM AJUSTES`, ajustes incorporados; avanço direto autorizado pelo dono)
- [x] Gate 3 (`Tasks`): `tasks.md` validado com `SPEC VALID`
- [ ] Gate 4 (`Implement`): Tarefas 1 e 2 concluídas e commitadas; sensores verdes (exceto drift esperado de `harness/baseline.json` sobre `scripts/harness/check_structure.py`); `code-reviewer` (`VEREDITO: PASS`) e `security-auditor` (`VEREDITO: PASS`); branch enviada via `git push`; aguardando autorização humana para `check_tamper.py --update` e abertura do PR (`Closes #19`)

## Decisões Registradas
- Numeração do ADR calibrada para `docs/adr/0011-web-ui-anti-slop-ux-workspaces-and-profile-budget.md` (`ADR-0010` já existe em `main @ 5d8627b`).
- Versão alvo de fechamento da Onda P4 em D5 calibrada para `0.10.0 -> 0.11.0`.
- Estratégia de commits (`docs(...)`, `chore(...)`, `test(...)`) definida para manter o gate `release-version-bump` verde sem antecipar bump SemVer antes do fechamento da Onda P4.
- Ajustes do Bibliotecário incorporados em `design.md` e `tasks.md`: checagem anti-symlink em componentes intermediários + `stat.S_ISREG`/`os.fstat`, leitura limitada anti-TOCTOU `fh.read(1_048_576 + 1)`, chave TOML `[project].profile` explicitada e testada nos dois manifestos + coexistência independente `.agents/skills/` e `.claude/skills/`, e nó humano `- _Executor: humano_` isolado para selagem de `harness/baseline.json`.
