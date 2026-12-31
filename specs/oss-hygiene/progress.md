# Progresso: oss-hygiene

- **Feature:** `oss-hygiene` em `specs/oss-hygiene/`
- **Fase atual:** Gate 4 concluído — aguardando fila de PR (`#35`)
- **Última atualização:** 2026-12-31

Memória paginada entre sessões: mantenha o **Core State** enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Worktree / Branch:** `wt-oss-hygiene` (`feat/oss-hygiene`, base `origin/main` `1938cac`)
- **Issue:** `dominato-labs/kuara#36`
- **Concluído:** Gate 1, Gate 2, Gate 3, Tarefas 1–4, `verify.py --fast` verde (`repo-oss-hygiene` incluso), suíte completa `pytest` + `pyright` strict verdes, `code-reviewer` (`VEREDITO: PASS`) e `security-auditor` (`VEREDITO: PASS`)
- **Em andamento:** Aguardando merge da `#35` em `origin/main` para sincronizar (`git merge origin/main`), gerar bump de versão + `CHANGELOG.md`, reexecutar `verify.py` completo e abrir PR
- **Bloqueios e anti-loop:** Fila de `critical_paths` (prioridade da `#35`); zero bloqueios técnicos ou humanos de selagem
- **Próximo passo:** Quando o merge da `#35` for confirmado, executar `git merge origin/main`, regenerar versão/`CHANGELOG.md`, rodar `verify.py` completo e abrir PR

## Gates

- [x] Gate 1 (Specify): sensor=`SPEC VALID` | approval=`approved` — `validate_spec.py specs/oss-hygiene` -> `SPEC VALID`
- [x] Gate 2 (Design): sensor=`SPEC VALID` | approval=`approved` — `design.md` com `## Segurança` + revisão externa de conhecimento (`APROVADO COM AJUSTES`, 3 ajustes incorporados)
- [x] Gate 3 (Tasks): sensor=`SPEC VALID` | approval=`approved` — `tasks.md` validado com `SPEC VALID`
- [x] Gate 4 (Implement): sensor=`verify --fast + pytest + pyright` | review=`VEREDITO: PASS` (`code-reviewer` + `security-auditor` sobre `d4c4a22`) — apenas `release-version-bump` adiado até o merge da `#35`

## Recall (Decisões Recentes)

- 2026-12-31 - Empacotamento opt-in no pack `github` (`harness/packs/github/scripts/check_oss_hygiene.py` + `requires_glob = ".harness/oss-hygiene.toml, oss-hygiene.toml"`) escolhido para evitar edição de arquivos selados (`scripts/harness/config.py`, `harness/core.toml`, `harness/baseline.json`) e preservar `+0` bytes no orçamento de frontmatter (`ADR-0011`).
- 2026-12-31 - Ajustes da revisão externa de conhecimento (Gate 2) incorporados: `getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)` + `is_symlink()` cross-OS; auto-exclusão da denylist efetiva no fallback `os.walk` e anti-tracking para `denylist_file` customizado; simplificação do Req 2.4 e fronteiras estritas `(?<![0-9.])...(?![0-9.])` em `oss-private-ip`.
- 2026-12-31 - Fila de PR: aguardar merge da `#35` antes de abrir PR e regenerar versão/`CHANGELOG.md` sobre `origin/main`.
- 2026-12-31 - Nomenclatura do gate em `harness.toml`: registrado como `repo-oss-hygiene` para evitar colisão com `oss-hygiene` do pack `github` em `test_pack_gate_names_do_not_collide_with_repository_gates`.
