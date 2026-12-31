# Plano de Tarefas: Contrato v1 do Catálogo Público da Landing (`landing-catalog-contract`)

- [x] 1. Contrato JSON Schema Draft 2020-12 e Validador `stdlib-only`
  - [x] 1.1 Criar `contracts/catalog.v1.schema.json` (Draft 2020-12 com `additionalProperties: false` nos objetos raiz/diretos e `unevaluatedProperties: false` nos `*Item` compostos via `allOf` + `#/$defs/baseItem`), implementar o validador `stdlib-only` em `tools/public_catalog.py` (com rejeição de `bool` em `integer`/`number`, distinção `bool`/`int` em `uniqueItems`, paridade ECMA-262 para `$` sem aceitar `\n` final, bloqueio *fail-closed* de `$ref` externo e `format: "uri"` restrito a `https://` via `urlsplit`) e escrever testes unitários e negativos parametrizados (TDD Red -> Green) em `tests/harness/test_public_catalog.py`.
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 4.1, 4.3_
    - _Verificação:_ `uv run pytest tests/harness/test_public_catalog.py -q && uv run python scripts/harness/verify.py --fast`

- [x] 2. Camada Editorial PT-BR, Gerador Determinístico e Sidecars `.sha256`
  - [x] 2.1 Criar `tools/public_catalog_editorial.pt-BR.toml` cobrindo 100% dos itens canônicos (`6` gates, `10` guardas, `5` regras, `5` subagentes, `3` Tiers, `10` Core Packs, `6` trilhas fixas e todas as `53` skills, excluindo `packs-contrib`, com `summary` no alvo editorial 110–140 chars `<= 160`), completar `build_catalog`, `write_catalog`, `check_catalog` e CLI (`--write`/`--check`/`--root`/`--locale`/`--json`) em `tools/public_catalog.py` com escrita atômica (`mkstemp(dir=target.parent)` + `chmod(0o644)` + `os.replace`) e deduplicação de `tags[]` antes do corte aos 6 itens, gerar `contracts/catalog.pt-BR.json` e os sidecars `contracts/catalog.v1.schema.sha256` e `contracts/catalog.pt-BR.sha256`, e adicionar testes de idempotência, derivação automática, ordenação, drift, symlinks/path escape e compatibilidade com `check_contract_hashes.py` em `tests/harness/test_public_catalog.py`.
    - _Requisitos: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.2, 3.3, 3.4, 3.5, 4.1, 4.2, 4.3_
    - _Depende de: 1.1_
    - _Verificação:_ `uv run python tools/public_catalog.py --check && uv run python harness/packs/api-contracts/scripts/check_contract_hashes.py && uv run pytest tests/harness/test_public_catalog.py -q && uv run python scripts/harness/verify.py --fast`

- [ ] 3. Gate `public-catalog`, ADR 0010, Bump SemVer `0.9.0` e Selagem Humana
  - [ ] 3.1 Adicionar o gate `public-catalog` em `harness.toml`, criar `docs/adr/0010-public-catalog-contract.md` (incluindo a regra de evolução assimétrica produtor-consumidor), sincronizar o bump SemVer MINOR `0.8.0 -> 0.9.0` nos 10 manifestos (`CHANGELOG.md`, `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`) + `uv.lock`, atualizar testes que fixam a versão esperada se houver, e regenerar `contracts/catalog.pt-BR.json` e os sidecars `.sha256` refletindo `0.9.0` sem editar `harness/baseline.json`, `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` ou `.agents/hooks.json`.
    - _Requisitos: 2.3, 3.1, 3.2, 4.4, 5.1, 5.2, 5.3_
    - _Depende de: 2.1_
    - _Verificação:_ `uv run python tools/public_catalog.py --check && uv run python harness/policies/release/scripts/check_changelog.py --check-version-sync --require-bump && uv run pytest tests/harness/test_public_catalog.py -q && uv run pyright && uv run ruff check . && uv run ruff format --check .`

  - [ ] 3.2 Selar `harness/baseline.json` executando `uv run python scripts/harness/check_tamper.py --update` após atualização de `KIT_VERSION` em `scripts/harness/doctor.py`.
    - _Executor: humano_
    - _Requisitos: 5.2, 5.3_
    - _Depende de: 3.1_
    - _Verificação:_ `uv run python scripts/harness/check_tamper.py`

  - [ ] 3.3 Executar `uv run python scripts/harness/verify.py` completo após a selagem humana de `harness/baseline.json` e confirmar `ALL GATES PASSED`.
    - _Requisitos: 4.4, 5.2, 5.3_
    - _Depende de: 3.2_
    - _Verificação:_ `uv run python scripts/harness/verify.py`
