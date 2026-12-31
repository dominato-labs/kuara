# Plano de Tarefas: py-code-hygiene

- [x] 1. Implementar o gate diferencial `check_python_hygiene.py` e suíte determinística offline `test_check_python_hygiene.py`
  - Escrever primeiro os testes determinísticos offline em `tests/harness/test_check_python_hygiene.py` (repositórios Git sintéticos em `tmp_path`, sem rede, relógio real ou `sleep`) cobrindo `find_root` nos 3 layouts (`SOURCE_LAYOUT`, `.harness/config.toml`, `.git`), exclusões de produção, ratchet diferencial (legada `CC > 25` e `args > 10` passam quando não agravadas e falham quando agravadas; renomeações; arquivos untracked; árvore limpa `exit 0`), `--all`, `--emit-sensor-report` validado por `health_metrics.parse_sensor_report`, todas as 6 regras AST (`FunctionDef` + `AsyncFunctionDef`, aliases, `@overload`, marcadores `>= 10` chars vs `< 10` chars), zero eco de comentários/código em stdout/JSON (`LLM01`) e erros de segurança (`--base-ref` malicioso, path traversal e symlink escape com `exit 2`).
  - Implementar `harness/packs/python/scripts/check_python_hygiene.py` (`100% stdlib-only`, Python `>= 3.11`, zero imports de `scripts/harness/`, `pyright --strict` e `ruff` limpos).
  - Demo/Verificação: `uv run pytest tests/harness/test_check_python_hygiene.py -q && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 1.1, 1.3, 1.4, 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 5.1, 5.2_

- [ ] 2. Registrar `py-code-hygiene` no pack `python`, no catálogo e nos testes de contrato
  - Atualizar `tests/harness/test_profiles.py`, `tests/harness/test_pack_python.py` e `tests/harness/test_check_structure.py` para os `10` gates do pack `python` (incluindo `py-code-hygiene` com `fast = true`, `group = "stack"`, `timeout = 120`, `requires_glob = "**/*.py"` e validação `stdlib-only`).
  - Registrar `py-code-hygiene` em `harness/packs/python/pack.toml` e atualizar a linha do pack `python` em `docs/CATALOG.md`.
  - Demo/Verificação: `uv run pytest tests/harness/test_profiles.py tests/harness/test_pack_python.py tests/harness/test_check_structure.py -q && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 1.2, 4.3, 5.3_
  - _Depende de: 1_

- [ ] 3. Documentar a Regra do Escoteiro Local no plugin e no pack `python` com testes de conformidade
  - Adicionar testes em `tests/harness/test_check_python_hygiene.py` validando a presença da Regra do Escoteiro Local (`> 500` LOC, `> 80` LOC / `> 8` parâmetros, não extrapolação de escopo na revisão, proibição de protocolos privados duplicados e lazy imports de ciclo), a presença de `py-code-hygiene` e marcadores em `harness/packs/python/rules/python.md`, e o orçamento `plugin/skills/review/SKILL.md <= 5.000` bytes LF.
  - Atualizar `plugin/rules/behavior.md`, `plugin/agents/implementer.md`, `plugin/agents/code-reviewer.md`, `plugin/skills/review/SKILL.md` e `harness/packs/python/rules/python.md` mantendo limites de `check_structure.py` e paridade multi-provedor.
  - Demo/Verificação: `uv run python scripts/harness/check_structure.py && uv run pytest tests/harness/test_check_python_hygiene.py -q && uv run python scripts/harness/verify.py --fast`
  - _Requisitos: 4.1, 4.2, 4.3, 4.4_
  - _Depende de: 2_

- [ ] 4. Executar verificação completa e auditar perímetro sem tocar arquivos protegidos ou da onda paralela
  - Executar `uv run python scripts/harness/verify.py` completo (`ALL GATES PASSED`) e confirmar via `git diff --stat` que nenhum arquivo protegido (`harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`) nem arquivo da onda paralela `#10` (`contracts/`, `harness.toml`, `CHANGELOG.md`) foi modificado.
  - Demo/Verificação: `uv run python scripts/harness/verify.py`
  - _Requisitos: 1.5, 5.4_
  - _Depende de: 3_
