# Requisitos: Contrato v1 do Catálogo Público da Landing (`landing-catalog-contract`)

## Introdução

O repositório canônico **Kûara** (`dominato-labs/kuara`) precisa expor um contrato público versionado e determinístico em `contracts/` (`catalog.v1.schema.json`, `catalog.pt-BR.json` e seus sidecars `.sha256`), acompanhado de um gerador `stdlib-only`, um gate de drift zero em `harness.toml` e testes determinísticos offline em `tests/harness/`. Esse contrato permite que consumidores externos, como a landing page (`dominato-labs/kuara-landing`), apresentem o núcleo e o catálogo do Kûara com números, metadados e descrições sempre sincronizados com a fonte canônica do repositório, sem acoplamento de runtime nem hardcoding manual de contagens ou versões.

## Glossário

- **Catálogo público (`contracts/catalog.pt-BR.json`)**: Artefato JSON determinístico em português do Brasil derivado das fontes canônicas do repositório (`pyproject.toml`, `harness/core.toml`, `harness/catalog.toml`, `harness/packs/*/pack.toml`, `plugin/rules/`, `plugin/agents/` e `plugin/skills/`) mais metadados editoriais curados.
- **Core Packs**: Os 10 packs opt-in mantidos em `harness/packs/` nas categorias `stack`, `domain` e `ci`, excluindo os 3 `packs-contrib` de `harness/packs-contrib/`.
- **Drift**: Qualquer divergência byte-a-byte entre o arquivo `contracts/catalog.pt-BR.json` versionado no repositório e a saída recém-gerada a partir do estado atual das fontes canônicas, ou divergência entre um contrato e seu sidecar `.sha256`.
- **JSON Schema Draft 2020-12**: Especificação de esquema JSON (`https://json-schema.org/draft/2020-12/schema`) que suporta `$defs`, `allOf` e `unevaluatedProperties: false` para fechar objetos derivados.
- **Sidecar `.sha256`**: Arquivo de integridade com hash SHA-256 calculado sobre o conteúdo normalizado em LF (`<64-hex>  <caminho-relativo-posix>\n`), compatível com `harness/packs/api-contracts/scripts/check_contract_hashes.py`.
- **Trilha (`track`)**: Agrupamento temático fixo de 6 categorias (`workflow-specs`, `security-ai`, `data-databricks`, `web-apis`, `cloud-iac`, `quality-releases`) usado para organizar as skills do catálogo na superfície pública.

## Requisitos

### Requisito 1: Esquema JSON Draft 2020-12 do Contrato v1 (`contracts/catalog.v1.schema.json`)

**História:** Como consumidor do catálogo público do Kûara, quero um JSON Schema Draft 2020-12 estrito em `contracts/catalog.v1.schema.json`, para validar a estrutura, os limites editoriais e a compatibilidade de versão do catálogo antes de publicá-lo.

#### Critérios de Aceite

1. O repositório DEVE conter `contracts/catalog.v1.schema.json` declarando `"$schema": "https://json-schema.org/draft/2020-12/schema"`, `"$id"` estável e `"title"` não vazio.
2. O esquema DEVE exigir `schema_version` com valor constante `"1.0"` e `locale` validado pelo padrão regex `^[a-z]{2}(-[A-Z]{2})?$`, preparando o contrato para futuros locales como `en`.
3. O esquema DEVE fechar todos os objetos raiz e subobjetos diretos com `"additionalProperties": false` e fechar todos os subtipos `*Item` derivados via `"allOf": [{"$ref": "#/$defs/baseItem"}]` com `"unevaluatedProperties": false`.
4. O esquema DEVE exigir no objeto raiz as seções obrigatórias `project`, `counts`, `core` e `playbook`, sendo:
   - `project` com `name`, `display_name`, `version`, `license`, `repository_url`, `providers` e `install` (contendo `quick_command`, `python_min_version` e `runtime_dependencies` inteiro com `minimum: 0`);
   - `counts` com contadores inteiros (`minimum: 0`) para `gates`, `guards`, `rules`, `subagents`, `tiers`, `packs`, `tracks` e `skills`;
   - `core` com listas obrigatórias `gates`, `guards`, `rules`, `subagents` e `tiers`;
   - `playbook` com listas obrigatórias `packs`, `tracks` e `skills`.
5. A definição `#/$defs/baseItem` DEVE exigir os campos `id`, `name` (`maxLength: 80`), `summary` (`maxLength: 160`), `problem_solved` (`maxLength: 220`) e `when_to_use` (`maxLength: 220`), todos não vazios (`minLength: 1`).
6. A definição `packItem` DEVE estender `#/$defs/baseItem` e exigir `category` (`enum: ["stack", "domain", "ci"]`), `init_flag` (padrão `^--packs [a-z0-9-]+$`) e `activates` (contendo inteiros `rules_count`, `gates_count`, `hooks_count` com `minimum: 0` e array `highlights` com itens string de `maxLength: 60`).
7. A definição `skillItem` DEVE estender `#/$defs/baseItem` e exigir `track_id` (`enum: ["workflow-specs", "security-ai", "data-databricks", "web-apis", "cloud-iac", "quality-releases"]`), `regime` (`enum: ["core", "profile", "constellation", "standalone", "meta"]`) e `tags` (array de 1 a 6 strings únicas com `maxLength: 32`).

### Requisito 2: Geração Determinística do Catálogo PT-BR e Sidecars `.sha256`

**História:** Como mantenedor do Kûara, quero um gerador `stdlib-only` que produza `contracts/catalog.pt-BR.json` e seus sidecars `.sha256` a partir das fontes canônicas do repositório, para eliminar divergências manuais de versão, contagens e itens publicados.

#### Critérios de Aceite

1. O gerador do catálogo DEVE executar exclusivamente com a biblioteca padrão do Python (`>= 3.11`, zero dependências externas) e gerar saída JSON determinística em UTF-8 com quebras de linha LF e zero timestamps voláteis.
2. QUANDO o gerador for executado duas vezes consecutivas sobre o mesmo estado do repositório, os bytes produzidos para `contracts/catalog.pt-BR.json` e para os sidecars `.sha256` DEVEM ser idênticos.
3. O gerador DEVE derivar automaticamente das fontes canônicas do repositório:
   - `project.version` a partir de `pyproject.toml`;
   - `project.install.runtime_dependencies` a partir da quantidade de dependências em `[project].dependencies` de `pyproject.toml` (valor `0`);
   - `counts` a partir dos itens efetivamente coletados do repositório (`6` gates de `harness/core.toml`, `10` guardas de `harness/core.toml`, `5` regras de `plugin/rules/`, `5` subagentes de `plugin/agents/`, `3` Tiers, `10` Core Packs de `harness/packs/`, `6` trilhas e todas as skills presentes em `plugin/skills/`, atualmente `53`), proibindo qualquer constante literal de contagem ou versão.
4. O gerador DEVE aplicar ordenação canônica estável: `core.tiers` na ordem numérica `0 -> 1 -> 2`; `playbook.tracks` na ordem fixa `workflow-specs`, `security-ai`, `data-databricks`, `web-apis`, `cloud-iac`, `quality-releases`; `core.gates` e `core.guards` na ordem declarada em `harness/core.toml`; e demais arrays (`rules`, `subagents`, `packs`, `skills`, `tags`) ordenados deterministicamente sem dependência de ordem de sistema de arquivos.
5. O catálogo gerado DEVE excluir os 3 packs de `harness/packs-contrib/` (`azure-cloud`, `bi-pbip`, `databricks`) da seção `playbook.packs` e manter os textos de `summary` dentro do alvo editorial de 110 a 140 caracteres sempre que possível, nunca ultrapassando 160 caracteres.
6. O gerador DEVE produzir sidecars `.sha256` determinísticos normalizados em LF no formato `<64-hex>  <caminho-relativo-posix>\n` para `contracts/catalog.v1.schema.json` e `contracts/catalog.pt-BR.json`, compatíveis com `harness/packs/api-contracts/scripts/check_contract_hashes.py`.

### Requisito 3: Gate de Drift Zero no `verify.py`

**História:** Como mantenedor do harness, quero um gate determinístico em `harness.toml` executado por `verify.py`, para bloquear qualquer mudança que quebre o esquema, altere o repositório sem regenerar o catálogo ou adultere os sidecars `.sha256`.

#### Critérios de Aceite

1. O arquivo `harness.toml` DEVE declarar um gate determinístico (grupo `harness`, `fast = true`) que valide `contracts/catalog.v1.schema.json`, `contracts/catalog.pt-BR.json` e seus sidecars `.sha256`.
2. QUANDO o gate for executado sobre o repositório sincronizado, o sistema DEVE validar conformidade de `contracts/catalog.pt-BR.json` contra `contracts/catalog.v1.schema.json`, consistência de `counts`, ausência de drift em relação à regeneração em memória e integridade dos sidecars `.sha256`, encerrando com código de saída `0`.
3. SE `contracts/catalog.pt-BR.json` divergir do estado atual do repositório (por exemplo, nova skill, remoção de pack ou mudança de versão em `pyproject.toml`), ENTÃO o gate DEVE encerrar com código de saída diferente de `0` e imprimir diagnóstico objetivo indicando como regenerar o catálogo.
4. SE qualquer sidecar `.sha256` estiver ausente, malformado ou com hash divergente do respectivo arquivo em `contracts/`, ENTÃO o gate DEVE encerrar com código de saída diferente de `0`.
5. SE um item do catálogo violar qualquer invariante do esquema (campo extra não avaliado, campo obrigatório ausente, limite de caracteres excedido, `locale` inválido, `track_id` ou `category` fora do enum, ou `counts` divergente), ENTÃO o gate DEVE encerrar com código de saída diferente de `0` apontando o caminho JSON e a regra violada.

### Requisito 4: Testes Determinísticos Offline e Cobertura de Regressão

**História:** Como engenheiro de qualidade do Kûara, quero uma suíte de testes determinísticos offline em `tests/harness/`, para garantir a idempotência do gerador, a precisão do validador de esquema e a detecção confiável de drift e adulterações.

#### Critérios de Aceite

1. A suíte em `tests/harness/` DEVE executar 100% offline usando `tmp_path` e fixtures sintéticas, sem chamadas de rede, sem relógio real e sem `sleep`, passando nos gates `test-determinism` e `test-integrity`.
2. Os testes DEVEM cobrir geração idempotente (duas execuções byte-a-byte idênticas), derivação automática de `project.version` e `counts` (incluindo exclusão dos `packs-contrib`) e verificação de compatibilidade dos sidecars `.sha256` com `check_contract_hashes.py`.
3. Os testes DEVEM incluir casos negativos parametrizados provando rejeição pelo validador para: propriedade desconhecida no objeto raiz (`additionalProperties: false`), propriedade desconhecida em `*Item` (`unevaluatedProperties: false`), `schema_version != "1.0"`, `locale` fora do padrão, limites `maxLength` excedidos, `counts` inconsistentes, drift de arquivo e sidecar `.sha256` adulterado ou com symlink/path escape.
4. QUANDO `uv run python scripts/harness/verify.py` for executado ao final da implementação, toda a suíte configurada (incluindo `ruff-format`, `ruff-lint`, `pyright`, `pytest` e o novo gate de catálogo) DEVE encerrar com código de saída `0` (`ALL GATES PASSED`).

### Requisito 5: Integridade do Harness, ADR e Versionamento SemVer

**História:** Como mantenedor de release do Kûara, quero preservar intactos os arquivos protegidos do harness, documentar a decisão arquitetural em ADR e manter os manifestos de versão sincronizados com os gates de release.

#### Critérios de Aceite

1. A entrega DEVE registrar a decisão arquitetural do contrato público `catalog.v1` e do novo gate em `docs/adr/0010-public-catalog-contract.md`.
2. ENQUANTO a spec for implementada por agentes, o conjunto de mudanças DEVE manter inalterados `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`, em conformidade com `ADR-0001` e `ADR-0009`.
3. QUANDO a branch contiver commits `feat(...)` sujeitos ao gate `release-version-bump`, a entrega DEVE sincronizar o bump MINOR de versão (`0.8.0 -> 0.9.0`) nos 10 manifestos verificados por `changelog-version-sync` (+ `uv.lock`) e isolar a selagem de `harness/baseline.json` (`check_tamper.py --update`) em uma tarefa dedicada com `- _Executor: humano_` antes da verificação final.

## Fora de Escopo

- Implementação de UI, layout, componentes ou copy de páginas da landing (`dominato-labs/kuara-landing`).
- Produção ou roteiro de vídeo explicativo do Core.
- Geração da tradução `contracts/catalog.en.json` nesta v1 (o esquema apenas prepara `locale`).
- Exposição dos 3 `packs-contrib` (`azure-cloud`, `bi-pbip`, `databricks`) no catálogo público v1.
- Edição de `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json` ou instalação global em `~/.gemini/config/`.
- Adição de dependências externas de runtime ou de desenvolvimento (`jsonschema`, `PyYAML`, etc.) em `pyproject.toml`.
