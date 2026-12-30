# Design: Onda P2-B — Padrão "Prefer Binary, Fallback `stdlib`" (v0.6.0)

## Visão Geral

Este design detalha a arquitetura da Onda P2-B do **Kûara** (`0.5.0 -> 0.6.0`, `ADR-0008`), implementando o padrão **Prefer Binary, Fallback `stdlib`** nos 9 domínios de gates (`TOOL-01` a `TOOL-09`). O objetivo é aproveitar binários especializados já instalados localmente no ambiente (`PATH` ou `<project_root>/node_modules/.bin/`) para elevar profundidade de análise estática e de segurança, mantendo 100% de funcionalidade determinística *zero-install* via biblioteca padrão do Python `>= 3.11`, preservando todas as regras exclusivas do Kûara, a integridade dos controles sob governança humana e a compatibilidade Windows/Linux.

**Premissas arquiteturais fixadas:**
- Runtime estritamente `stdlib-only` (`[project] dependencies = []`, `[build-system] requires = []`).
- Nenhum script dispara instalação ou download automático (`npx -y`, `uvx`, `pip install`, `@latest`).
- Controles sob governança humana (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`) têm **0 linhas editadas**; apenas `harness/baseline.json` é regenerado exclusivamente em tarefa humana (`- _Executor: humano_`) via `uv run python scripts/harness/check_tamper.py --update` após alterações em `scripts/harness/check_secrets.py` (`TOOL-02`) e `scripts/harness/doctor.py` (`KIT_VERSION = "0.6.0"`).

## Arquitetura

Cada domínio segue um fluxo uniforme em duas camadas: (1) descoberta segura e execução delimitada de binários externos opcionais; e (2) execução garantida das regras exclusivas do Kûara e/ou do verificador `stdlib-only` no fallback.

```mermaid
flowchart LR
    V["verify.py (Gate Runner)"] --> G["Script do Gate (stdlib-only)"]
    G --> D{"Descoberta Segura de Binario"}
    D -->|"Node tool: root/node_modules/.bin validado -> PATH"| B["Execucao subprocess.run (argv, shell=False, timeout)"]
    D -->|"Native tool: shutil.which(name)"| B
    D -->|"Ausente (Zero-Install)"| F["Fallback stdlib-only / SKIP informativo"]
    B --> N["Normalizacao + Filtros/Waivers do Kuara"]
    G --> K["Regras Exclusivas do Kuara (sempre ativas)"]
    N --> R["Agregacao Deterministica e Exit Code (0 / 1 / 2)"]
    F --> R
    K --> R
```

### Princípio de Isolamento de Helpers (Decisão D1)

Em vez de criar um módulo compartilhado `scripts/harness/_binary_tools.py`, o contrato de descoberta e execução segura é implementado como helper leve autocontido (~25–35 linhas `stdlib-only`) em cada script de pack e em `scripts/harness/check_secrets.py`, documentado em `docs/adr/0008-prefer-binary-fallback-stdlib.md` e verificado transversalmente por `tests/harness/test_binary_tools_contract.py`. Isso evita tocar em `scripts/harness/cli.py` (`_PROTECTED_FILENAMES`, sob governança humana), preserva `plugin/scripts/check_secrets.py` 100% standalone via `src/kuara/_build_backend.py` e respeita integralmente a regra de fitness em `tests/harness/test_security_fitness.py` (que proíbe imports estáticos de módulos de `scripts/harness/` nos scripts de pack, exceto `check_secrets`).

## Componentes e Contratos

### 1. Contrato Padrão de Descoberta e Execução Segura (Helper Autocontido)

Todo script que descobre ou invoca binários externos implementa o mesmo contrato:

- **Resolução de binários Node (`resolve_node_binary(name, root, *, which=shutil.which) -> str | None`)** — usado para `biome`, `oxlint`, `knip`, `stylelint`, `playwright`, `promptfoo`:
  1. Resolve `resolved_root = root.resolve()`.
  2. Em `<root>/node_modules/.bin/`, testa candidatos na ordem dependente de SO:
     - Windows (`os.name == "nt"`): `(f"{name}.cmd", f"{name}.exe", name)`.
     - POSIX (`os.name != "nt"`): `(name,)`.
  3. Para cada candidato existente (`candidate.exists()` ou `candidate.is_symlink()`):
     - Resolve `resolved = candidate.resolve(strict=True)`.
     - Aceita somente se `resolved.is_file()` **E** `resolved.is_relative_to(resolved_root)` (rejeita qualquer symlink que aponte para fora de `resolved_root`, mesmo que o alvo seja executável).
     - Se passar, retorna `str(resolved)`.
  4. Caso nenhum candidato local válido exista, executa fallback para `which(name)`.
- **Resolução de binários nativos não-Node (`resolve_native_binary(name, *, which=shutil.which) -> str | None`)** — usado para `zizmor`, `actionlint`, `gitleaks`, `trufflehog`, `ty`, `basedpyright`, `osv-scanner`, `tflint`, `trivy`, `oasdiff`, `vacuum`, `TabularEditor`, `TabularEditor3`:
  - Estritamente `which(name)` (nunca busca em `node_modules/.bin/`).
- **Execução segura (`run_tool(argv, *, cwd, timeout) -> CompletedProcess`)**:
  - Invoca `subprocess.run(list(argv), cwd=cwd, capture_output=True, text=True, shell=False, timeout=timeout, check=False)`.
  - Quando o comentário `# nosec B603` for necessário, inclui obrigatoriamente `# Bandit B603: <motivo>` na linha imediatamente acima (`tests/harness/test_security_fitness.py`).
  - Todas as funções públicas aceitam injeção de `which: Callable[[str], str | None]` e `runner: Callable[...]` para testes 100% determinísticos sem subprocessos reais.

---

### 2. Contratos por Domínio (`TOOL-01` a `TOOL-09`)

#### `TOOL-01` — Pack `github` (`harness/packs/github/scripts/check_github_workflows.py`)
- **Gate (`harness/packs/github/pack.toml`)**: `github-workflows-lint` inalterado (`group = "stack"`, `fast = true`, `timeout = 120`, `requires_glob = ".github/workflows/*.y*ml"`).
- **Fluxo**:
  1. Descobre workflows em `.github/workflows/*.y*ml` (ou caminhos explícitos passados na CLI).
  2. Executa **sempre** o verificador `stdlib` existente: regras de segurança (`no-tab`, `unpinned-action`, `permissions-write-all`, `missing-permissions`, `checkout-persist-credentials`) + regras exclusivas `FINOPS-001..010` e `AGENT-CI-001..004` + supressões `# workflow-lint: allow <rule> - <reason>`.
  3. Descobre nativamente `zizmor` e `actionlint` via `which`:
     - Se `zizmor` presente: executa `[zizmor_bin, "--offline", "--format", "plain", *workflow_paths]` com `shell=False` e `timeout=60`. Qualquer saída com erro ou `returncode != 0` gera finding atribuído a `zizmor` e causa `exit 1`.
     - Se `actionlint` presente: executa `[actionlint_bin, *workflow_paths]` com `shell=False` e `timeout=60`. Qualquer violação (`returncode != 0`) gera finding atribuído a `actionlint` e causa `exit 1`.
     - Se ambos ausentes: imprime aviso informativo `[workflow-lint] INFO: zizmor/actionlint not found in PATH; running stdlib-only checks` e retorna `0` se `stdlib` estiver limpo.
     - Se qualquer binário exceder `timeout` ou falhar por `OSError`: reporta erro com nome da ferramenta e motivo e retorna `1`.

#### `TOOL-02` — Scanner de Segredos (`scripts/harness/check_secrets.py`)
- **Gate (`harness/core.toml`)**: `secrets` inalterado (`group = "core"`, `fast = true`, `timeout = 120`).
- **Invariantes**:
  - `scan_text()` e `scripts/harness/_guards_secrets.py::secret_in_write` permanecem 100% em memória e `stdlib-only`, sem subprocessos.
  - `plugin/scripts/check_secrets.py` continua materializado por `src/kuara/_build_backend.py` sem cópia duplicada versionada e sem imports novos fora da stdlib.
  - Nova flag opt-out na CLI: `--no-external-tools` para depuração/isolamento.
- **Execução offline e higiene de dogfooding**:
  - Quando em modo repositório completo (não `--diff` e não `--no-external-tools`), após a coleta de `target_files` (já filtrada por `tracked`, `exempt_paths`, `MAX_FILE_BYTES`, não-binário e `.gitignore`) e execução integral do scanner `stdlib`:
    - `gitleaks` (se `which("gitleaks")`): executa `[gitleaks_bin, "detect", "--no-git", "--source", str(effective_root), "--report-format", "json", "--report-path", str(tmp_json), "--no-banner", "--exit-code", "0"]` com `shell=False` e `timeout=60`, usando arquivo JSON temporário em `tempfile.TemporaryDirectory()` removido em `finally` (tratando graciosamente arquivo ausente, vazio ou conteúdo `null`/`[]` como `0` achados).
    - `trufflehog` (se `which("trufflehog")`): executa `[trufflehog_bin, "filesystem", "--no-verification", "--no-update", "--json", str(effective_root)]` com `shell=False` e `timeout=60` (NDJSON em `stdout`, sem validação em rede).
  - **Filtragem obrigatória de findings externos**: cada finding reportado por `gitleaks`/`trufflehog` passa exatamente pelas mesmas políticas `[secrets]` de `harness.toml` / `.harness/config.toml`:
    1. Caminho normalizado relativo a `effective_root` deve pertencer ao conjunto `target_rel_set` (arquivos efetivamente no escopo do scan, excluindo `exempt_paths`, `EXCLUDED_DIRS`, `EXCLUDED_FILES`, binários e arquivos ignorados não rastreados).
    2. Lê a linha exata no arquivo fonte e descarta se contiver `secret-scan: allow`.
    3. Se o segredo/match informado pela ferramenta corresponder a `safe_values` ou `safe_patterns` (ou placeholders sintéticos reconhecidos por `_is_safe_match`), descarta.
    4. Deduplica achados cuja tupla `(rel_path, line)` já tenha sido reportada pelo scanner `stdlib`, evitando duplicidade no relatório.
  - Achados sobreviventes são anexados como `Finding(rel_path, line, f"gitleaks:{rule_id}")` / `Finding(rel_path, line, f"trufflehog:{detector}")` sem imprimir o valor do segredo no stdout.

#### `TOOL-03` — Pack `python` (`harness/packs/python/`)
- **Novo script `harness/packs/python/scripts/run_typecheck.py`** (`py-types` em `harness/packs/python/pack.toml`: `command = ["python", "harness/packs/python/scripts/run_typecheck.py"]`, `group = "stack"`, `fast = false`, `timeout = 300`, `requires_glob = "**/*.py"`):
  - Aceita `--checker auto|ty|basedpyright|pyright` (padrão `auto`) e `--root <dir>`.
  - Em `auto`, ordem determinística via `which`:
    1. `ty` -> `[ty_bin, "check"]`
    2. `basedpyright` -> `[basedpyright_bin]`
    3. fallback `pyright`: se `which("uv")` existir e houver `pyproject.toml`/`uv.lock`, `[uv_bin, "run", "pyright"]`; senão `which("pyright")` -> `[pyright_bin]`.
  - Mantém contrato de exit code (`0` limpo, `1` erros de tipo ou ferramenta indisponível, `2` uso inválido), `shell=False` e `timeout=300`.
- **Evolução de `harness/packs/python/scripts/audit_deps.py`** (`py-audit` em `pack.toml`: `fast = false`, `timeout = 600`, `requires_glob = "uv.lock"`):
  - Se `which("osv-scanner")` existir (e sem `--force-pip-audit`):
    - Exporta lockfile (`uv.lock` diretamente ou fallback para `requirements.txt` temporário exportado por `uv export --frozen`) e executa `[osv_bin, "scan", "--format", "json", "--lockfile", str(lockfile_path)]` com `shell=False` e `timeout=AUDIT_TIMEOUT`.
    - Converte o JSON OSV (`results[].packages[].vulnerabilities[]`) para o modelo existente `list[ReportedVulnerability]` (extraindo `package`, `version`, `vuln_id`, `aliases`, `fix_versions`).
    - Aplica integralmente a camada de waivers `[[audit.exceptions]]` (`id`, `reason >= 10`, `expires_at <= 90`, `only_when_unfixed`, `adr`, `package`) sem bifurcar regras de governança.
    - Falha explícita (`exit 1`) em erro de rede/offline (nunca silencia vulnerabilidades).
  - Se `osv-scanner` ausente: executa `pip-audit` exatamente como hoje.
- **Preservados intactos (`stdlib-only`)**: `check_test_determinism.py`, `check_test_integrity.py`, `verificar_comentarios.py`, `check_alembic_migrations.py`.
- **`EXPECTED_GATES["python"]`**: mantém os mesmos 9 nomes (`py-format`, `py-lint`, `py-types`, `py-tests`, `py-audit`, `py-determinism`, `py-test-integrity`, `py-comments`, `py-alembic`).

#### `TOOL-04` — Pack `node` (`harness/packs/node/scripts/run_node_gate.py`)
- **Hardening em `load_package_scripts(root)`**:
  - Define `MAX_PACKAGE_JSON_BYTES = 1_000_000`.
  - Antes de ler `pkg_path = root / "package.json"`:
    - Rejeita com `ValueError` se `pkg_path.is_symlink()`.
    - Resolve `resolved = pkg_path.resolve()` e rejeita com `ValueError` se `not resolved.is_relative_to(root.resolve())`.
    - Rejeita com `ValueError` se `pkg_path.stat().st_size > MAX_PACKAGE_JSON_BYTES`.
- **Gate `node-lint` (`run_node_gate.py lint`)**:
  1. Carrega `package.json` com hardening (se ausente, `[node-gate] SKIP`, `exit 0`; se inválido/symlink/oversize, `exit 1`).
  2. Verifica primeiro binário preferencial via `resolve_node_binary` na ordem `biome` (`[biome_bin, "check", "."]`) -> `oxlint` (`[oxlint_bin, "."]`). Se binário preferencial existir, executa-o diretamente (sem `npx`). Caso nenhum binário preferencial exista e `lint` esteja em `scripts` de `package.json`, executa `[manager, "run", "lint"]`. Se nem binário preferencial nem script `lint` existirem, imprime `[node-gate] SKIP` e retorna `0`.
- **Novo gate `node-dead-code` (`harness/packs/node/pack.toml`)**:
  - `command = ["python", "harness/packs/node/scripts/run_node_gate.py", "dead-code"]`, `group = "stack"`, `fast = false`, `timeout = 300`, `requires_glob = "package.json"`.
  - Valida `package.json` com hardening; resolve `knip` via `resolve_node_binary("knip", resolved_root)`.
  - Se `knip` presente: executa `[knip_bin]` com `shell=False` e `timeout=300`.
  - Se ausente: imprime `[node-gate] SKIP: knip not found in node_modules/.bin or PATH` e retorna `0`.
- **Impacto em `tests/harness/test_profiles.py`**: `EXPECTED_GATES["node"] = ("node-lint", "node-types", "node-tests", "node-audit", "node-dead-code")`; `FAST_GATES` mantém `node-lint`, `node-types`.

#### `TOOL-05` — Pack `web-ui` (`harness/packs/web-ui/scripts/check_web_ui.py`)
- **Novo gate `web-ui-sanity` em `harness/packs/web-ui/pack.toml`**:
  - `command = ["python", "harness/packs/web-ui/scripts/check_web_ui.py"]`, `group = "stack"`, `fast = true`, `timeout = 180`, `requires_glob = "**/*.html, **/*.css, **/*.tsx, **/*.jsx, **/*.vue, **/*tokens*.json"`.
- **Prefer Binary**:
  - `biome` (via `resolve_node_binary("biome", root)`): se presente e houver arquivos `.css`/UI, executa `[biome_bin, "check", *ui_files]` com `shell=False`, `timeout=60`.
  - `stylelint` (via `resolve_node_binary("stylelint", root)`): se presente e houver arquivos `.css`, executa `[stylelint_bin, *css_files]` com `shell=False`, `timeout=60`.
  - `playwright` + `@axe-core/playwright`: somente se `resolve_node_binary("playwright", root)` retornar binário válido **E** `<root>/node_modules/@axe-core/playwright` existir (validado `resolve().is_relative_to(resolved_root)` sem symlink externo) **E** existir configuração/teste axe (`*axe*.spec.*` ou `*a11y*.spec.*`), executa `[playwright_bin, "test", *axe_specs]` com `shell=False`, `timeout=120`.
- **Analisador estático `stdlib-only` (sempre executado e fallback garantido)**:
  - **CSS**: detecta `transition:\s*all\b` (`css-no-transition-all`) e `100vh` em regras sem `dvh`/`svh` na mesma declaração (`css-no-raw-100vh`).
  - **DTCG (`*tokens*.json`)**: valida JSON válido e que nós folha de token possuam `$value` e `$type` válidos (`dtcg-token-schema`).
  - **Acessibilidade HTML/JSX/TSX/Vue**:
    - `<img>` sem atributo `alt` (`a11y-img-alt`).
    - `<html>` sem atributo `lang` (`a11y-html-lang`).
    - `<button>` ou `<a>` sem texto visível e sem `aria-label`/`aria-labelledby` (`a11y-empty-interactive`).
    - `<input>` (exceto `type="hidden"|"submit"|"button"|"reset"`) sem `aria-label`, `aria-labelledby`, `id` associado a `<label for=...>` ou envolto por `<label>` (`a11y-input-label`).
  - Reporta cada violação no formato `arquivo:linha: [regra] mensagem` e retorna `1` se houver violação, `0` se limpo (com aviso informativo quando nenhum binário externo foi encontrado).
- **Impacto em `tests/harness/test_profiles.py`**: `EXPECTED_GATES["web-ui"] = ("web-ui-sanity",)`, adicionar `"web-ui-sanity"` a `FAST_GATES`, incluir `"web-ui"` nos testes de scripts de gate.

#### `TOOL-06` — Pack `terraform` (`harness/packs/terraform/scripts/check_terraform_sanity.py`)
- **Atualização em `harness/packs/terraform/pack.toml`**: `requires_glob = "**/*.tf, **/*.tofu"` no gate `terraform-sanity` (nome e `fast = true`, `timeout = 120` mantidos).
- **Evolução de `check_terraform_sanity.py`**:
  - `_iter_tf_files(root)` passa a coletar `*.tf` e `*.tofu`.
  - Mantém **sempre** as regras `stdlib` `TF001..TF004` e `# tf-sanity: ignore <motivo>`.
  - Descobre nativamente `tflint` e `trivy` via `which`:
    - Se `tflint` presente: `[tflint_bin, "--format", "compact"]` com `cwd=root`, `shell=False`, `timeout=60`.
    - Se `trivy` presente: `[trivy_bin, "config", "--exit-code", "1", "--severity", "HIGH,CRITICAL", str(root)]` com `shell=False`, `timeout=60`.
    - Qualquer violação (`returncode != 0`) ou erro/timeout de execução encerra com `exit 1`.
    - Se ausentes: aviso informativo `[terraform-sanity] INFO: tflint/trivy not found; stdlib checks active` e `exit 0` se `TF001..TF004` estiverem limpos.
- **`terraform_guard.py`**: 100% intacto, `stdlib-only`, *fail-closed*.
- **`EXPECTED_GATES["terraform"]`**: inalterado (`("terraform-sanity",)`).

#### `TOOL-07` — Pack `api-contracts` (`harness/packs/api-contracts/`)
- **Gate `contract-hashes` (`check_contract_hashes.py`)**: 100% intacto (`requires_glob = "contracts/**/*.sha256"`, `--write`, LF normalizado).
- **Novo gate dedicado `openapi-lint` (`harness/packs/api-contracts/scripts/check_openapi_contracts.py`)**:
  - Justificativa do gate dedicado (Decisão D5): `contract-hashes` usa `requires_glob = "contracts/**/*.sha256"`; projetos OpenAPI sem `.sha256` pulariam `openapi-lint` se estivessem fundidos.
  - Registro em `harness/packs/api-contracts/pack.toml`: `name = "openapi-lint"`, `command = ["python", "harness/packs/api-contracts/scripts/check_openapi_contracts.py"]`, `group = "stack"`, `fast = true`, `timeout = 180`, `requires_glob = "**/openapi*.y*ml, **/openapi*.json, contracts/**/*.y*ml"`.
  - **Fluxo**:
    1. Descobre especificações OpenAPI no escopo (exclui `*.base.*` da lista de alvos primários, pareando `<stem>.base.<ext>` ou `--base <path>` como base de comparação).
    2. Se `which("vacuum")` presente: executa `[vacuum_bin, "lint", str(spec)]` com `shell=False`, `timeout=60`.
    3. Se `which("oasdiff")` presente **E** existir spec base identificável (`--base` ou arquivo `<stem>.base.<ext>`): executa `[oasdiff_bin, "breaking", str(base_spec), str(spec)]` com `shell=False`, `timeout=60` (`returncode != 0` -> `exit 1`). Se não houver spec base, emite aviso informativo e pula apenas o diff.
    4. Fallback `stdlib-only` (executado sempre): valida JSON bem-formado (para `.json`) ou estrutura YAML linear (para `.yml`/`.yaml`) exigindo presença de chave raiz `openapi` (ou `swagger`), `info` e `paths`, retornando `1` em spec malformada e `0` quando válida.
- **Impacto em `tests/harness/test_profiles.py`**: `EXPECTED_GATES["api-contracts"] = ("contract-hashes", "openapi-lint")`, adicionar `"openapi-lint"` a `FAST_GATES`.

#### `TOOL-08` — Pack `bi-pbip` (`harness/packs-contrib/bi-pbip/`)
- **Gate `pbip-sanity` (`check_pbip_sanity.py`)**: 100% intacto (`fast = true`, Linux zero-.NET, indentação TMDL, `dax-divide`/`dax-iferror`/`dax-var-return`, `$schema` PBIR, PII em filtros JSON, baseline DAX).
- **Novo gate complementar `pbip-bpa` (`harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py`)**:
  - Registro em `harness/packs-contrib/bi-pbip/pack.toml`: `name = "pbip-bpa"`, `command = ["python", "harness/packs-contrib/bi-pbip/scripts/check_tabular_editor.py"]`, `group = "stack"`, `fast = false`, `timeout = 300`, `requires_glob = "**/*.tmdl, **/*.pbip"`.
  - Descobre nativamente na ordem `TabularEditor3` -> `TabularEditor` via `which`.
  - Se ausente (ex.: CI Linux sem .NET): imprime `[pbip-bpa] SKIP: TabularEditor3/TabularEditor not found in PATH (zero-.NET fallback active)` e retorna `0`.
  - Se presente e houver pasta de modelo TMDL (`definition/` ou `*.SemanticModel/definition`): executa `[te_bin, str(model_dir), "-TMDL", "-A"]` (ou regras BPA configuráveis via `--bpa-rules <path>`) com `shell=False` e `timeout=300`, retornando `1` em violações ou timeout.
- **Impacto em `tests/harness/test_profiles.py`**: `EXPECTED_GATES["bi-pbip"] = ("pbip-sanity", "pbip-bpa")` (`pbip-bpa` **não** entra em `FAST_GATES`).

#### `TOOL-09` — Pack `ai-agents` (`harness/packs/ai-agents/scripts/check_ai_agents.py`)
- **Novo gate `ai-agents-sanity` em `harness/packs/ai-agents/pack.toml`**:
  - `command = ["python", "harness/packs/ai-agents/scripts/check_ai_agents.py"]`, `group = "stack"`, `fast = true`, `timeout = 300`, `requires_glob = "**/promptfooconfig.*, **/tools*.json, **/*.tools.json, **/*.agent.json"`.
- **Prefer Binary (`promptfoo`)**:
  - Descobre `promptfoo` via `resolve_node_binary("promptfoo", root)` (validado anti-symlink e `is_relative_to(resolved_root)`).
  - Procura configuração na raiz: `promptfooconfig.{yaml,yml,json,js,mjs,cjs}`.
  - Somente quando **ambos** existirem: executa `[promptfoo_bin, "eval", "--no-progress-bar", "-c", str(config_file)]` com `cwd=root`, `shell=False`, `timeout=240`. **Nunca** invoca `npx`, `npx -y` ou `promptfoo@latest`.
  - Se um ou ambos ausentes: imprime `[ai-agents-sanity] INFO: promptfoo skipped (binary or promptfooconfig.* absent); running stdlib static checks`.
- **Fallback / etapa estática `stdlib-only` (sempre executada)**:
  - Inspeciona `tools*.json`, `*.tools.json`, `*.agent.json` sob `root` (ignorando `node_modules`, `.git`, `.venv`).
  - Valida JSON estrito, presença de campos obrigatórios em cada definição de ferramenta/agente (`name` não vazio, `description` não vazio e `parameters` ou `inputSchema` objeto quando definição de tool), e rejeita padrões proibidos no conteúdo (`npx -y`, `@latest`, `shell=True`, padrões de segredo literais).
  - Retorna `0` se limpo, `1` se houver violações ou falha no `promptfoo`.
- **`scripts/harness/check_ai_query_guard.py`**: 100% intacto e `stdlib-only`.
- **Impacto em `tests/harness/test_profiles.py`**: `EXPECTED_GATES["ai-agents"] = ("ai-agents-sanity",)`, adicionar `"ai-agents-sanity"` a `FAST_GATES`.

---

### 3. Governança Humana e Bump de Versão `0.5.0 -> 0.6.0`

| Arquivo | Modificado por Agente? | Modificado por Humano? | Motivo |
| :--- | :--- | :--- | :--- |
| `scripts/harness/cli.py` | **Não (0 linhas)** | Não | Decisão D1 elimina necessidade de adicionar módulo protegido em `_PROTECTED_FILENAMES`. |
| `src/kuara/cli.py` | **Não (0 linhas)** | Não | Sem alteração na CLI empacotável. |
| `harness/core.toml` | **Não (0 linhas)** | Não | Gate `secrets` mantém mesmo nome, comando e timeout. |
| `.agents/hooks.json` | **Não (0 linhas)** | Não | 4 hooks e 10 guardas preservados integralmente. |
| `harness/baseline.json` | **Não (0 linhas)** | **Sim (`- _Executor: humano_`)** | Regenerado via `uv run python scripts/harness/check_tamper.py --update` após alterações em `scripts/harness/check_secrets.py` e `scripts/harness/doctor.py` (`KIT_VERSION = "0.6.0"`). |

## Modelo de Dados

As estruturas principais permanecem enxutas, tipadas (`@dataclass(frozen=True, slots=True)`) e 100% `stdlib-only`:

```python
@dataclass(frozen=True, slots=True)
class ToolResult:
    tool: str
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    error: str | None = None
```

- **Findings padronizados**:
  - `check_secrets.py`: reutiliza `Finding(path: str, line: int, rule: str)` com prefixo `gitleaks:<rule>` / `trufflehog:<detector>`, sem armazenar nem imprimir o valor bruto do segredo.
  - `audit_deps.py`: reutiliza `ReportedVulnerability(package, version, vuln_id, aliases, fix_versions)` para ambos os backends (`osv-scanner` e `pip-audit`).
  - `check_web_ui.py`, `check_openapi_contracts.py`, `check_ai_agents.py`: `Finding(path: str, line: int, rule: str, message: str)` renderizado como `{path}:{line}: [{rule}] {message}`.

## Tratamento de Erros

| Cenário | Comportamento Esperado | Exit Code |
| :--- | :--- | :---: |
| Binário externo ausente no `PATH` / `node_modules/.bin/` | Executa fallback `stdlib-only` (ou `SKIP` informativo em etapas puramente complementares como `node-dead-code` e `pbip-bpa`). | `0` (se `stdlib` limpo) |
| Violação encontrada por binário externo ou verificador `stdlib` | Imprime resumo `arquivo:linha` + dica acionável, sem vazar segredos. | `1` |
| `subprocess.TimeoutExpired` em binário externo | Reporta `[<gate>] ERROR: <tool> timed out after <N>s`. Nunca silencia falha. | `1` (ou `124` em `run_node_gate.py`) |
| `OSError` / saída JSON malformada de ferramenta externa (`osv-scanner`, `gitleaks`, `trufflehog`) | Reporta erro explícito com nome da ferramenta e motivo; falha fechado. | `1` |
| Symlink escapando de `resolved_root` em `node_modules/.bin/` | Candidato rejeitado silenciosamente na resolução local; tenta `PATH` ou cai em fallback. | `0` / fallback |
| `package.json` symlink, fora da raiz ou `> 1_000_000` bytes (`TOOL-04`) | `load_package_scripts` levanta `ValueError`; gate imprime erro claro e encerra. | `1` |
| `py-audit` offline (`osv-scanner` ou `pip-audit`) | Falha explícita com instrução para reexecutar online (nunca pula auditoria de CVEs). | `1` |
| Erro de argumentos na CLI | Mensagem de uso via `argparse`. | `2` |

## Decisões

| ID | Decisão | Data | Motivo | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| **D1** | Helper leve autocontido (~25–35 linhas `stdlib-only`) em cada script de pack e em `check_secrets.py` + `ADR-0008` + suíte transversal `test_binary_tools_contract.py`. | 2026-12-30 | Evita editar `scripts/harness/cli.py` (governança humana), preserva `plugin/scripts/check_secrets.py` standalone em `_build_backend.py` e respeita `test_security_fitness.py` (sem import estático de `scripts/harness/` nos packs). | Módulo compartilhado `scripts/harness/_binary_tools.py` — exigiria editar `cli.py`, alterar `_build_backend.py` e usar `importlib` dinâmico em 9 packs. |
| **D2** | Execução estritamente offline para `gitleaks` (`--no-git`) e `trufflehog` (`--no-verification --no-update`) com pós-filtragem pelas regras `[secrets]` e deduplicação por `(path, line)`. | 2026-12-30 | Evita egresso de rede (`LLM02`/`ASI02`) e impede falsos positivos no dogfooding de `verify.py --fast` sobre `tests/fixtures/` e `specs/`. | Rodar ferramentas externas sem filtragem ou com verificação online — vazaria credenciais candidatas e quebraria fixtures sintéticas. |
| **D3** | `run_typecheck.py` com ordem determinística `ty -> basedpyright -> pyright` e flag `--checker auto|ty|basedpyright|pyright`, sem alterar o schema de `scripts/harness/config.py`. | 2026-12-30 | Mantém `config.py` e `harness.toml` retrocompatíveis e mínimos, cumprindo `3.1` sem drift de schema. | Adicionar seção `[python]` em `config.py` — complexidade desnecessária e impacto adicional em `baseline.json`. |
| **D4** | Conversão do JSON do `osv-scanner` para o modelo `ReportedVulnerability` existente em `audit_deps.py`, reutilizando integralmente o motor de waivers `[[audit.exceptions]]`. | 2026-12-30 | Garante paridade absoluta de governança (`expires_at <= 90`, `only_when_unfixed`, `adr`) entre `osv-scanner` e `pip-audit`. | Lógica de waivers separada para `osv-scanner` — risco de divergência de política de segurança. |
| **D5** | Gate dedicado `openapi-lint` em `harness/packs/api-contracts/pack.toml` em vez de fundir `vacuum`/`oasdiff` em `check_contract_hashes.py`. | 2026-12-30 | `contract-hashes` usa `requires_glob = "contracts/**/*.sha256"`; fundir faria projetos OpenAPI sem `.sha256` pularem `vacuum`/`oasdiff`. | Embutir em `check_contract_hashes.py` — quebraria disparo em repositórios OpenAPI sem sidecars `.sha256`. |
| **D6** | Gate dedicado `pbip-bpa` (`fast = false`) em `harness/packs-contrib/bi-pbip/pack.toml`, mantendo `pbip-sanity` (`fast = true`) 100% Linux zero-.NET. | 2026-12-30 | Separa verificação rápida `stdlib` (sempre ativa em `verify --fast`) da análise BPA .NET mais pesada (`fast = false`) com `SKIP` limpo em CI Linux. | Invocar `TabularEditor` dentro de `check_pbip_sanity.py` — atrasaria `verify --fast` em estações Windows. |
| **D7** | `node-dead-code` (`fast = false`) como gate separado no pack `node` e `check_ai_agents.py` exigindo binário local + `promptfooconfig.*` (nunca `npx`). | 2026-12-30 | `knip` analisa grafo inteiro de módulos (lento para `--fast`); `npx`/`@latest` violam segurança de supply chain (`MCP09`/`ASI02`). | Rodar `knip` em `node-lint` ou usar `npx promptfoo@latest` — degrada `--fast` e viola regra de zero download automático. |

## Segurança

| Ameaça (OWASP LLM / ASI / MCP) | Risco na Onda P2-B | Controle Planejado | Gate / Teste Verificador |
| :--- | :--- | :--- | :--- |
| **ASI02 — Uso Indevido de Ferramentas / Supply Chain Execution** | Execução implícita de código remoto via `npx -y`, `uvx`, `pip install` ou `@latest` durante gates locais. | Proibição total de instaladores automáticos; descoberta restrita a `shutil.which` e `<root>/node_modules/.bin/` validado. | `tests/harness/test_binary_tools_contract.py` (varredura AST/regex em todos os scripts) + `check_code_risks.py`. |
| **LLM05 — Saída / Entrada Não Confiável (Command Injection)** | Interpolação de nomes de arquivo ou argumentos em shell (`shell=True`) ao invocar binários externos. | Todas as chamadas usam `subprocess.run(argv_list, shell=False, timeout=N)` com lista `argv` e `# Bandit B603` justificado. | `tests/harness/test_security_fitness.py` + `check_code_risks.py`. |
| **Path Traversal / Symlink Escape (`CWE-59` / `CWE-22`)** | Symlink malicioso em `<root>/node_modules/.bin/` ou em `package.json` apontando para executável/arquivo fora do repositório. | Validação obrigatória `candidate.resolve(strict=True).is_relative_to(resolved_root)` em `resolve_node_binary` e rejeição de symlink + limite `1_000_000` bytes em `load_package_scripts`. | `tests/harness/test_binary_tools_contract.py` + `tests/harness/test_pack_node.py`. |
| **LLM02 — Vazamento de Segredos / Egresso de Dados** | `trufflehog` ou `gitleaks` enviando credenciais candidatas para APIs externas para verificação online, ou imprimindo segredos no stdout. | Flags obrigatórias `--no-verification --no-update` (`trufflehog`) e `detect --no-git` (`gitleaks`); relatório imprime apenas `path:line: [tool:rule]`, nunca o valor do segredo. | `tests/harness/test_check_secrets.py` (assert nos argumentos `argv` e ausência do valor no stdout). |
| **LLM10 — Consumo Ilimitado (DoS / Hang)** | Binário externo travado em loop infinito ou `package.json` gigante causando OOM/hang no CI. | `timeout` numérico explícito em toda chamada `subprocess.run`; `MAX_PACKAGE_JSON_BYTES = 1_000_000` em `run_node_gate.py`; `MAX_FILE_BYTES = 1_000_000` em `check_secrets.py`. | `tests/harness/test_binary_tools_contract.py` + testes unitários de timeout em cada domínio. |
| **ASI03 — Alteração de Controles pelo Próprio Agente** | Agente modificar `cli.py`, `core.toml`, `hooks.json` ou `baseline.json` para contornar tamper/governança. | 0 linhas editadas por agentes nos 5 arquivos protegidos; regeneração de `harness/baseline.json` isolada em tarefa `- _Executor: humano_`. | `scripts/harness/check_tamper.py`, `scripts/harness/check_controls.py` e `git diff --stat`. |
| **LLM01 / ASI01 — Injeção de Prompt em Conteúdo Analisado** | Workflows YAML, schemas OpenAPI, JSON de tools ou saídas de binários contendo texto hostil. | Saídas de binários e arquivos de projeto são tratados estritamente como dados estruturados (JSON/linhas) sem execução dinâmica (`eval`/`exec`/`pickle` banidos). | `scripts/harness/check_untrusted.py` + `tests/harness/test_security_fitness.py`. |
| **MCP03 / MCP09 / MCP10 — Governança MCP** | Introdução acidental de configuração MCP ou pacotes `@latest` em schemas de `ai-agents`. | Nenhum `mcp_config.json` é adicionado; `check_ai_agents.py` bloqueia explicitamente `npx -y` e `@latest` em definições de tools/agentes. | `tests/harness/test_pack_ai_agents.py` + `scripts/harness/check_structure.py`. |

Considerado e não coberto:
- **LLM03 (Assinatura criptográfica de binários pré-instalados no host):** a verificação GPG/cosign de binários já instalados no `PATH` do host (`gitleaks`, `tflint`, `trivy`) está fora do escopo do runtime `stdlib-only`; assume-se governança do ambiente local/CI pelo mantenedor, mitigando sequestro via workspace por contenção de `node_modules/.bin/`.
- **LLM08 (Authorization-First RAG / Vetores):** não se aplica aos gates estáticos da Onda P2-B, pois nenhum script da entrega consulta ou indexa bancos vetoriais; a diretriz permanece coberta pela skill `secure-rag-design` no pack `ai-agents`.

## Estratégia de Testes

Todos os testes são 100% determinísticos e offline (`tmp_path`, `monkeypatch` em `shutil.which`, runners injetados, sem rede real, sem relógio real, sem `sleep`, sem `skip`).

| Critério(s) | Cenários de Teste | Arquivo de Teste |
| :--- | :--- | :--- |
| `1.1`, `1.2`, `1.3`, `1.4` | `zizmor` e/ou `actionlint` presentes (mock `which` + `runner`), regras exclusivas `FINOPS-001..010` e `AGENT-CI-001..004` sempre ativas, fallback `stdlib` com `PATH` vazio, tratamento de timeout/erro sem `npx`/`uvx`. | `tests/harness/test_pack_github.py` |
| `2.1`, `2.2`, `2.3`, `2.4` | `gitleaks` (`--no-git`) e `trufflehog` (`--no-verification --no-update`) offline, filtragem por `exempt_paths`/`safe_values`/`secret-scan: allow`, deduplicação `(path, line)`, `--no-external-tools`, `scan_text` sem subprocesso, fallback `stdlib`, build standalone sem duplicação em `plugin/scripts/`. | `tests/harness/test_check_secrets.py`, `tests/harness/test_packaging_cli.py` |
| `3.1`, `3.2`, `3.3`, `3.4` | `run_typecheck.py` com `ty`, `basedpyright`, fallback `pyright` e `--checker`; `audit_deps.py` com `osv-scanner` JSON + waivers `[[audit.exceptions]]` (`id`, `reason`, `expires_at`, `only_when_unfixed`, `adr`, `package`), fallback `pip-audit` e falha offline; integridade dos 4 scripts `stdlib`. | `tests/harness/test_pack_python.py`, `tests/harness/test_security_fitness.py` |
| `4.1`, `4.2`, `4.3`, `4.4` | Hardening `load_package_scripts` (symlink, path escape, `> 1_000_000` bytes); `node-lint` com `biome`/`oxlint` em `node_modules/.bin` validado e `PATH`, fallback `package.json`, `SKIP` limpo; `node-dead-code` com `knip` presente/ausente; rejeição de symlink escapando da raiz e ausência de `npx -y`/`@latest`. | `tests/harness/test_pack_node.py` |
| `5.1`, `5.2`, `5.3`, `5.4` | Registro de `web-ui-sanity` em `pack.toml` e `EXPECTED_GATES["web-ui"]`; `biome`/`stylelint`/`playwright`+`@axe-core/playwright` presentes via mock; fallback `stdlib` (CSS `transition: all`/`100vh`, DTCG `$value`/`$type`, HTML/JSX/Vue `alt`/`lang`/botão vazio/input sem label); `SKIPPED` quando sem arquivos no glob. | `tests/harness/test_pack_web_ui.py`, `tests/harness/test_profiles.py` |
| `6.1`, `6.2`, `6.3`, `6.4` | `tflint` e `trivy config` presentes/ausentes; `TF001..TF004` + `# tf-sanity: ignore` preservados; cobertura de `*.tf` e `*.tofu` + `requires_glob`; `terraform_guard.py` intacto e *fail-closed*. | `tests/harness/test_terraform_pack.py` |
| `7.1`, `7.2`, `7.3`, `7.4` | `vacuum lint` e `oasdiff breaking` (com e sem spec base) presentes/ausentes; fallback `stdlib` OpenAPI; preservação integral de `check_contract_hashes.py` (`--write`, LF, falha em divergência). | `tests/harness/test_pack_api_contracts.py`, `tests/harness/test_domain_packs.py`, `tests/harness/test_profiles.py` |
| `8.1`, `8.2`, `8.3` | `TabularEditor3`/`TabularEditor` presentes (`-TMDL`, `-A`) e ausentes (`SKIP` `exit 0` em Linux zero-.NET); preservação integral de `check_pbip_sanity.py` (TMDL, DAX, PBIR `$schema`, PII, baseline). | `tests/harness/test_pack_bi_pbip.py`, `tests/harness/test_domain_packs.py`, `tests/harness/test_profiles.py` |
| `9.1`, `9.2`, `9.3`, `9.4` | Registro de `ai-agents-sanity` em `pack.toml` e `EXPECTED_GATES["ai-agents"]`; `promptfoo` + `promptfooconfig.*` presentes (sem `npx`/`@latest`); fallback estático `stdlib` de schemas JSON de tools/agentes; `check_ai_query_guard.py` intacto. | `tests/harness/test_pack_ai_agents.py`, `tests/harness/test_check_ai_query_guard.py`, `tests/harness/test_profiles.py` |
| `10.1`, `10.2`, `10.3`, `10.4`, `10.5`, `10.6`, `10.7` | Contrato transversal de descoberta segura (Windows `.cmd`/`.exe` + POSIX, contenção de symlink, zero `npx -y`/`uvx`/`pip install`/`@latest`, `shell=False`, `timeout` explícito); invariantes (`dependencies = []`, `52` skills, `3` camadas, `10` guardas, `4` hooks); `0` edições por agentes em arquivos humanos; `ADR-0008`, `CHANGELOG.md`, `README.md`, `docs/CATALOG.md`, `0.5.0 -> 0.6.0`; `verify.py` `ALL GATES PASSED`. | `tests/harness/test_binary_tools_contract.py`, `tests/harness/test_security_fitness.py`, `tests/harness/test_profiles.py`, `verify.py` |
