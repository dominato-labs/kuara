# Progresso: web-ui-sensor

## Estado Atual
- **Fase:** Gate 4 (`Implement`) — todas as 4 tarefas concluídas e `verify.py` completo verde; em auditoria independente (`code-reviewer` + `security-auditor`)
- **Worktree:** `/data/OpenBot/Workspaces/kuara/wt-web-ui-sensor`
- **Branch:** `feat/web-ui-sensor`
- **Issue:** `dominato-labs/kuara#21`

## Gates
- [x] Gate 1 (`Specify`): `requirements.md` validado com `SPEC VALID`
- [x] Gate 2 (`Design` + `## Segurança`): `design.md` validado com `SPEC VALID` + parecer do Bibliotecário (`APROVADO COM AJUSTES`, 4 ajustes incorporados) + aprovação direta pela sessão principal (governança permanente do dono)
- [x] Gate 3 (`Tasks`): `tasks.md` validado com `SPEC VALID`
- [ ] Gate 4 (`Implement`): `verify.py` completo (`ALL GATES PASSED`) + `code-reviewer` (`PASS`) + `security-auditor` (`PASS`) + PR aberto e encaminhado ao GitHub (Revisor)

## Decisões Registradas
- Escopo estritamente isolado da onda paralela `#20`: tocar apenas `specs/web-ui-sensor/**`, `harness/packs/web-ui/scripts/check_web_ui.py` e `tests/harness/test_pack_web_ui.py`.
- Usar commits `chore(...)` / `docs(...)` sem tocar `CHANGELOG.md` nem bump SemVer (reservado à `#23`).
- Ajustes do Bibliotecário (Gate 2) incorporados em `design.md`: anti-TOCTOU com symlinks intermediários + `os.O_NOFOLLOW` + leitura limitada (`1 MiB` config, `2 MiB` fontes) + rejeição de `..`/absoluto em `primitive_exempt_globs`; `_MAX_JSON_DEPTH = 64`, `$root` e detecção de chaves duplicadas em DTCG; isenção de `type={...}` JSX em `ux-no-raw-secret-input`, regex estrita em `a11y-no-zoom-lock`, pilha CSS Nesting em `a11y-no-outline-none-naked`; e definição explícita de tracks rígidas ignorando `auto`/`min-content`/`max-content` em `css-missing-responsive-collapse`.
