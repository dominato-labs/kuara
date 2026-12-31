# Plano de Tarefas: Sidecar JSON Opt-in para Transições de `tasks.md` (`spec-state.v1`)

## 1. Implementação, CLI, Documentação e ADR

- [x] 1. Implementar leitura segura anti-TOCTOU, esquema fechado, `compute_task_hash` e `validate_spec_sidecar` em `scripts/harness/validate_spec.py` com testes TDD em `tests/harness/test_validate_spec_sidecar.py`
  - Escrever primeiro os testes determinísticos offline cobrindo retrocompatibilidade sem sidecar, esquema fechado, limites de segurança (`O_NOFOLLOW`, symlink, 64 KiB, chaves duplicadas, segredo), `taskHash` determinístico, paridade de IDs, `feature`, transições válidas/inválidas e divergência contra `tasks.md`.
  - Implementar as constantes e funções `stdlib-only` em `scripts/harness/validate_spec.py` até todos os testes passarem com `ruff` e `pyright` limpos.
  - _Requisitos: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 4.3, 5.3_
  - Demo: `uv run pytest tests/harness/test_validate_spec_sidecar.py tests/harness/test_validate_spec.py -q`

- [x] 2. Integrar `validate_spec_sidecar` em `validate_spec_dir` e `build_spec_state` (bloco `sidecar` em `spec-state.v1`), implementar modos CLI `--init-sidecar` e `--transition` com escrita atômica (`fsync`) e validar `packages/spec-board-mcp/`
  - Escrever primeiro os testes de integração para `validate_spec_dir`, `--json` (incluindo retorno antecipado `not dir_exists` e consistência de `validatorPassed`/`validationErrors`), `--init-sidecar` (recusando `tasks.md` inválido e arquivo/symlink existente) e `--transition` (anti-deadlock de ordem, idempotência, rejeição de salto/regressão/hash divergente).
  - Implementar a integração e os subcomandos CLI em `scripts/harness/validate_spec.py` e rodar `node packages/spec-board-mcp/scripts/verify.mjs`.
  - _Requisitos: 3.4, 4.1, 4.2, 4.3, 5.3_
  - _Depende de: 1_
  - Demo: `uv run pytest tests/harness/test_validate_spec_sidecar.py tests/harness/test_validate_spec_json.py -q && node packages/spec-board-mcp/scripts/verify.mjs`

- [x] 3. Documentar o sidecar opt-in em `plugin/skills/spec-driven/` e registrar o ADR `docs/adr/0015-spec-state-sidecar-v1.md`
  - Atualizar `plugin/skills/spec-driven/references/fases-e-gates.md` com o contrato e comandos CLI do sidecar, adicionar menção enxuta em `plugin/skills/spec-driven/SKILL.md` preservando `<= 5000` bytes (LF) e orçamento de frontmatter, e criar `docs/adr/0015-spec-state-sidecar-v1.md`.
  - Validar `check_structure.py`, `check_oss_hygiene.py`, `ruff`, `pyright` e suíte `pytest`.
  - _Requisitos: 5.1, 5.2, 5.3_
  - _Depende de: 2_
  - Demo: `uv run python scripts/harness/check_structure.py && uv run python harness/packs/github/scripts/check_oss_hygiene.py`

## 2. Selagem Humana e Fechamento na Fila de PRs

- [x] 4. Selar `harness/baseline.json` para a alteração governada em `scripts/harness/validate_spec.py`
  - Executar `uv run python scripts/harness/check_tamper.py --update` após revisar o diff e o ADR `docs/adr/0015-spec-state-sidecar-v1.md`.
  - _Executor: humano_
  - _Requisitos: 5.2, 5.4_
  - _Depende de: 1, 2, 3_
  - Demo: `uv run python scripts/harness/check_controls.py`

- [x] 5. Sincronizar com `origin/main` após merge da fila de PRs, aplicar bump SemVer/`CHANGELOG.md` e validar `verify.py` completo
  - Executar `git merge origin/main`, conferir numeração do ADR, atualizar versão/manifestos/`CHANGELOG.md` e rodar `uv run python scripts/harness/verify.py` (`ALL GATES PASSED`).
  - _Requisitos: 5.4_
  - _Depende de: 4_
  - Demo: `uv run python scripts/harness/verify.py`
