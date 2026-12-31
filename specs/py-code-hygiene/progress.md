# Progresso: py-code-hygiene

## Estado Atual
- **Fase:** Gate 3 (`Tasks`) -> Gate 4 (`Implement`)
- **Worktree:** `/data/OpenBot/Workspaces/kuara/wt-py-code-hygiene`
- **Branch:** `feat/py-code-hygiene`
- **Issue:** `dominato-labs/kuara#11`
- **Aprovação humana Gate 2:** `APROVO` recebido em 2026-12-31.

## Gates
- [x] Gate 1 (`Specify`): `requirements.md` validado com `SPEC VALID`
- [x] Gate 2 (`Design` + `## Segurança`): `design.md` validado com `SPEC VALID` + parecer Bibliotecário (`APROVADO COM AJUSTES`, ajustes incorporados) + aprovação humana explícita (`APROVO`)
- [x] Gate 3 (`Tasks`): `tasks.md` validado com `SPEC VALID`
- [-] Gate 4 (`Implement`): tarefas 1, 2 e 3 concluídas (`check_python_hygiene.py` + `test_check_python_hygiene.py`, registro de `py-code-hygiene` em `pack.toml`, `docs/CATALOG.md` e testes de contrato, e Regra do Escoteiro Local documentada no plugin e em `rules/python.md`); próximo passo: tarefa 4 (verificação completa `verify.py` e auditoria de perímetro)

## Decisões Registradas
- Escopo 100% disjunto da `#10` em paralelo: zero edição em `contracts/`, `harness.toml`, `CHANGELOG.md`, `harness/baseline.json` e `scripts/harness/cli.py`.
- Sem novo ADR nesta branch (D6) para evitar colisão com `ADR-0010` da `#10`.
- Ajustes do Bibliotecário incorporados em `design.md`: flags seguras de `git diff` (`--no-ext-diff --no-textconv --no-color --diff-filter=AMR` + mapeamento rename), `AsyncFunctionDef`, qualname hierárquico sem `@overload`, `Optional`/`Union`/forward refs em `opaque-dict-boundary`, zero eco de comentários/código em saída (`LLM01`) e escrita atômica `mkstemp + chmod 0o644 + os.replace` no sensor report.
