# ADR-0010: Contrato v1 do Catálogo Público (`catalog.v1`) e Validação `stdlib-only`

- Date: 2026-12-31
- Status: Accepted

## Context

O **Kûara** (`kuara`) já concentra a fonte canônica de seu núcleo (`6` gates e `10` guardas em `harness/core.toml`, `5` regras em `plugin/rules/`, `5` subagentes em `plugin/agents/`, `3` Tiers em `plugin/rules/AGENTS.md`) e de seu catálogo (`10` Core Packs em `harness/packs/`, `53` skills em `plugin/skills/`, metadados em `harness/catalog.toml` e `pyproject.toml`). Consumidores externos como a landing page pública do projeto precisavam ler esses dados de forma estruturada e auditável, mas não havia um contrato versionado com esquema estrito, verificação de drift nem integridade criptográfica.

Ao mesmo tempo, a solução precisa preservar os invariantes arquiteturais do repositório:

- runtime e gates estritamente `stdlib-only` (`[project] dependencies = []`), sem adicionar `jsonschema` ou outras dependências externas em `pyproject.toml` e `uv.lock`;
- não poluir `scripts/harness/` (kit distribuído a repositórios consumidores via `kuara init`) com um utilitário específico do próprio repositório `kuara`;
- manter zero timestamps voláteis, zero caminhos absolutos locais e proteção contra symlinks, path traversal, `$ref` externo e URIs não-HTTPS;
- manter `0` edições em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, isolando a selagem de `harness/baseline.json` como ação humana exclusiva.

## Decision

1. **Contrato JSON Schema Draft 2020-12 e sidecars `.sha256` em `contracts/`:**
   - Publicar `contracts/catalog.v1.schema.json` (JSON Schema Draft 2020-12, `schema_version = "1.0"`) com `additionalProperties: false` nos objetos raiz e diretos (`project`, `install`, `counts`, `core`, `playbook`, `activates`) e `unevaluatedProperties: false` nos subtipos `*Item` compostos via `allOf` com `#/$defs/baseItem`.
   - Gerar `contracts/catalog.pt-BR.json` de forma determinística em UTF-8 LF (ordenação estável de todas as listas, sem timestamps voláteis e com `counts` derivados diretamente de `len(...)`).
   - Manter os sidecars LF-normalized SHA-256 `contracts/catalog.v1.schema.sha256` e `contracts/catalog.pt-BR.sha256` no formato `<64-hex>  contracts/<arquivo>\n`, totalmente compatíveis com `harness/packs/api-contracts/scripts/check_contract_hashes.py`.

2. **Isolamento do gerador/validador em `tools/` e separação entre fatos dinâmicos e camada editorial:**
   - Posicionar o gerador e validador `stdlib-only` em `tools/public_catalog.py` (com CLI explícita `--check` / `--write`, `--root`, `--locale` e `--json`), fora de `scripts/harness/`, evitando projetá-lo nos repositórios consumidores.
   - Separar fatos estruturais derivados dinamicamente das fontes canônicas (`pyproject.toml`, `harness/core.toml`, `harness/catalog.toml`, `harness/packs/`, `plugin/rules/`, `plugin/agents/`, `plugin/skills/`) da camada editorial curada por locale em `tools/public_catalog_editorial.pt-BR.toml`, com validação bidirecional *fail-closed* (zero itens canônicos sem entrada editorial e zero entradas órfãs).
   - Aplicar deduplicação preservando ordem antes do corte aos `6` primeiros itens em `tags` quando `harness/catalog.toml` declarar mais de 6 tags, e excluir explicitamente `harness/packs-contrib/` do bloco público de `playbook.packs`.
   - Executar leitura e escrita com contenção anti-symlink (`relative_to(root.resolve())`) e escrita atômica via arquivo temporário no mesmo diretório com `os.chmod(0o644)` e `os.replace`.

3. **Validador Draft 2020-12 `stdlib-only` com salvaguardas de paridade Python vs. ECMA-262/Ajv2020:**
   - Implementar `validate_against_schema` em `tools/public_catalog.py` usando apenas a biblioteca padrão do Python `>= 3.11`, cobrindo `$defs`, `$ref`, `allOf`, `additionalProperties: false` e `unevaluatedProperties: false`.
   - Garantir paridade semântica com validadores ECMA-262/Ajv2020: rejeitar `bool` em campos `integer`/`number` e distinguir `bool` de `int` em `uniqueItems`; validar âncora `$` sem aceitar `\n` final (`fullmatch`/equivalente estrito); bloquear `$ref` externo (*fail-closed*, permitindo apenas `#/$defs/...`); e restringir `format: "uri"` a URLs `https://` com `netloc` não vazio via `urllib.parse.urlsplit`.

4. **Regra explícita de evolução assimétrica cross-repo:**
   - **Produtor fechado (`dominato-labs/kuara`):** o esquema `contracts/catalog.v1.schema.json` permanece estritamente fechado (`additionalProperties: false` nos objetos diretos e `unevaluatedProperties: false` nos subtipos `*Item`), garantindo que nenhum campo acidental, caminho local ou metadado não revisado vaze no artefato público.
   - **Consumidor tolerante ou travado por hash (ex.: `kuara-landing`):** consumidores externos DEVEM adotar leitura tolerante a campos opcionais desconhecidos na v1 ou consumir uma cópia vendored travada pelo digest de `contracts/catalog.pt-BR.sha256` e `contracts/catalog.v1.schema.sha256`, nunca acoplando parsing frágil sem validação de integridade.
   - **Quebra exige `v2`:** adições compatíveis podem evoluir dentro da série `v1`, mas qualquer remoção/renomeação de campo obrigatório ou mudança incompatível nos enums fechados (`track_id`, `regime`, `category`) DEVE introduzir um novo contrato `v2`, preservando estabilidade para consumidores existentes.

5. **Gate rápido `public-catalog`, testes offline e bump SemVer `0.8.0 -> 0.9.0`:**
   - Adicionar o gate `public-catalog` em `harness.toml` (`command = ["python", "tools/public_catalog.py", "--check"]`, `group = "harness"`, `fast = true`, `timeout = 60`).
   - Cobrir contrato, idempotência, derivação canônica, casos negativos parametrizados, drift e compatibilidade com `check_contract_hashes.py` em `tests/harness/test_public_catalog.py` (100% offline, determinístico e com `tmp_path`).
   - Sincronizar o bump SemVer MINOR `0.8.0 -> 0.9.0` nos 10 manifestos verificados por `changelog-version-sync` (`CHANGELOG.md`, `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`), `uv.lock` e constantes de versão nos testes, regenerando `contracts/catalog.pt-BR.json` e os sidecars `.sha256`. Como `scripts/harness/doctor.py` integra `harness/baseline.json`, a atualização da baseline via `scripts/harness/check_tamper.py --update` permanece isolada como etapa exclusivamente humana (`ASI03`).

## Consequences

- **Fonte pública única e auditável:** consumidores externos passam a contar com contrato versionado Draft 2020-12, artefato determinístico em PT-BR e sidecars `.sha256` com drift zero garantido em CI pelo gate rápido `public-catalog`.
- **Baixo acoplamento e zero dependências extras:** `scripts/harness/` permanece enxuto para repositórios clientes, e `pyproject.toml`/`uv.lock` continuam sem nenhuma dependência adicional de runtime ou validação JSON Schema.
- **Disciplina de evolução cross-repo:** qualquer mudança incompatível no formato ou em enums fechados obriga versionamento explícito para `v2`, evitando quebras silenciosas em consumidores externos como a landing page.
- **Custo operacional controlado:** alterações em `plugin/skills/`, `harness/packs/`, `harness/core.toml`, `harness/catalog.toml` ou versão do pacote exigem regeneração de `contracts/catalog.pt-BR.json` e sidecars via `tools/public_catalog.py --write` (e atualização correspondente em `tools/public_catalog_editorial.pt-BR.toml` quando surgirem ou saírem itens canônicos).
