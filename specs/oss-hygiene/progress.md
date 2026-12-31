# Progresso: oss-hygiene

- **Feature:** `oss-hygiene` em `specs/oss-hygiene/`
- **Fase atual:** Implement (Gate 4 — Tarefa 4)
- **Última atualização:** 2026-12-31

Memória paginada entre sessões: mantenha o **Core State** enxuto no topo para retomadas baratas; detalhes históricos ficam arquivados em `design.md` e `docs/adr/`.

## Core State (Estado Ativo)

- **Worktree / Branch:** `wt-oss-hygiene` (`feat/oss-hygiene`, base `origin/main` `1938cac`)
- **Issue:** `dominato-labs/kuara#36`
- **Concluído:** Gate 1, Gate 2, Gate 3, Tarefa 1 (`check_oss_hygiene.py`, `.gitignore`, `test_oss_hygiene.py`), Tarefa 2 (`github/pack.toml`, `docs/oss-hygiene.md`, `test_profiles.py`, catálogo público) e Tarefa 3 (`PUBLIC_REPO_HYGIENE` nos revisores/skills e regra de `progress.md` em `spec-driven`)
- **Em andamento:** Tarefa 4 (saneamento de `specs/*/progress.md` e `issue-craft`, criação de `oss-hygiene.toml`, ativação em `harness.toml` e validação integral)
- **Bloqueios e anti-loop:** Nenhum
- **Próximo passo:** Concluir Tarefa 4, executar `verify.py` completo e acionar `code-reviewer` + `security-auditor` em contexto novo

## Gates

- [x] Gate 1 (Specify): sensor=`SPEC VALID` | approval=`approved` — `validate_spec.py specs/oss-hygiene` -> `SPEC VALID`
- [x] Gate 2 (Design): sensor=`SPEC VALID` | approval=`approved` — `design.md` com `## Segurança` + revisão externa de conhecimento (`APROVADO COM AJUSTES`, 3 ajustes incorporados)
- [x] Gate 3 (Tasks): sensor=`SPEC VALID` | approval=`approved` — `tasks.md` validado com `SPEC VALID`
- [ ] Gate 4 (Implement): sensor=`pending` | approval=`pending` — `verify.py` completo verde + `code-reviewer` (`PASS`) + `security-auditor` (`PASS`)

## Recall (Decisões Recentes)

- 2026-12-31 - Empacotamento opt-in no pack `github` (`harness/packs/github/scripts/check_oss_hygiene.py` + `requires_glob = ".harness/oss-hygiene.toml, oss-hygiene.toml"`) escolhido para evitar edição de arquivos selados (`scripts/harness/config.py`, `harness/core.toml`, `harness/baseline.json`) e preservar `+0` bytes no orçamento de frontmatter (`ADR-0011`).
- 2026-12-31 - Ajustes da revisão externa de conhecimento (Gate 2) incorporados: `getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)` + `is_symlink()` cross-OS; auto-exclusão da denylist efetiva no fallback `os.walk` e anti-tracking para `denylist_file` customizado; simplificação do Req 2.4 e fronteiras estritas `(?<![0-9.])...(?![0-9.])` em `oss-private-ip`.
- 2026-12-31 - Fila de PR: aguardar merge da `#35` antes de abrir PR e regenerar versão/`CHANGELOG.md` sobre `origin/main`.
- 2026-12-31 - Nomenclatura do gate em `harness.toml`: registrado como `repo-oss-hygiene` para evitar colisão com `oss-hygiene` do pack `github` em `test_pack_gate_names_do_not_collide_with_repository_gates`.
