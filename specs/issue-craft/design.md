# Design: Padronização de Issues (issue-craft)

## Visão Geral

O Kûara hoje distribui 52 skills no plugin (`plugin/skills/`) e o pack `github` em `harness/packs/github/` (com a skill `pipeline-ci-cd` e o linter de workflows `check_github_workflows.py`), mas não oferece um padrão universal de criação, triagem e encerramento de issues nem templates opt-in de GitHub Issue Forms.

Este design atende integralmente aos requisitos `1.1`–`5.4` introduzindo:
- A skill universal `plugin/skills/issue-craft/SKILL.md` (`<= 5.000` bytes LF, conforme `ADR-0009`) com detalhamento em `plugin/skills/issue-craft/references/`.
- O registro de `issue-craft` em `harness/catalog.toml`, `harness/packs/github/pack.toml`, `docs/CATALOG.md`, `plugin/plugin.json` e suítes de polaridade/evals/estrutura (`52 -> 53` skills).
- Três templates YAML opt-in de GitHub Issue Forms em `harness/packs/github/templates/ISSUE_TEMPLATE/` (`config.yml`, `bug_report.yml`, `feature_request.yml`), sem delimitadores `{{` (evitando falso positivo de `check_leaks`).
- Um scaffolder opt-in `stdlib-only` em `harness/packs/github/scripts/scaffold_issue_templates.py`, que projeta os 3 templates em `<target>/.github/ISSUE_TEMPLATE/` sem sobrescrever arquivos preexistentes e sem tocar em `scripts/harness/init.py`.
- A sincronização de versão SemVer MINOR `0.7.3 -> 0.8.0` nos 10 manifestos verificados por `changelog-version-sync` e `release-version-bump` (+ `uv.lock`), preservando intactos os arquivos protegidos (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`) e isolando a selagem de `harness/baseline.json` (`check_tamper.py --update`) em tarefa dedicada `- _Executor: humano_`.

## Arquitetura

```mermaid
flowchart LR
  User["Mantenedor ou Agente"] --> Skill["plugin/skills/issue-craft/SKILL.md"]
  Skill --> Refs["plugin/skills/issue-craft/references/*.md"]
  Catalog["harness/catalog.toml e pack.toml (github)"] --> Skill
  User --> Scaffolder["scaffold_issue_templates.py (--target, --repo, --dry-run, --json)"]
  Templates["harness/packs/github/templates/ISSUE_TEMPLATE/*.yml"] --> Scaffolder
  Scaffolder --> Target[".github/ISSUE_TEMPLATE/ (nao sobrescreve existentes)"]
  Gates["verify.py (check_structure, check_leaks, pytest, changelog, tamper)"] --> Skill
  Gates --> Templates
  Gates --> Scaffolder
```

Responsabilidades por localização no repositório:
- `plugin/skills/issue-craft/SKILL.md`: contrato enxuto AAIF (`<= 5.000` bytes LF) com regras invioláveis de título, corpo em 4 seções, taxonomia de labels, `LLM01`, higiene OSS, deduplicação e rastreabilidade `Issue <-> Spec <-> PR`.
- `plugin/skills/issue-craft/references/issue-templates.md`: modelos completos de corpo de issue (feature/proposta vs. bug interno vs. bug externo OSS), exemplos de título e tabela de taxonomia de labels/GitHub Issue Types.
- `plugin/skills/issue-craft/references/triage-and-lifecycle.md`: fluxo de triagem humana (`triage -> backlog/ready`), checklist anti-`LLM01`, sanitização OSS, deduplicação e regras de fechamento (`Closes #NNN` vs. `Refs #NNN` / `Part of #NNN`, teste de regressão obrigatório).
- `harness/catalog.toml` e `harness/packs/github/pack.toml`: metadados de catálogo e associação ao pack `github`.
- `harness/packs/github/templates/ISSUE_TEMPLATE/{config.yml,bug_report.yml,feature_request.yml}`: fontes canônicas de GitHub Issue Forms opt-in, usando `<owner>/<repo>` como placeholder único em `config.yml`.
- `harness/packs/github/scripts/scaffold_issue_templates.py`: CLI `stdlib-only` (Python `>= 3.11`, compatível com `pyright --strict` e `ruff`) que projeta os 3 templates de forma segura e idempotente.
- `tests/harness/test_issue_craft.py`: testes determinísticos offline da skill, dos 3 templates YAML e do scaffolder em `tmp_path`.
- Manifestos de release e contadores (`CHANGELOG.md`, `pyproject.toml`, `uv.lock`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `CONTRIBUTING.md`, `docs/CATALOG.md`, `tests/skill_evals/cases.json`, `tests/skill_evals/eval_runner.py`, `tests/skill_evals/test_skill_triggers.py`, `tests/skill_evals/test_rule_obedience.py`, `tests/harness/test_skill_polarity.py`, `tests/harness/test_check_structure.py`, `tests/harness/test_rule_content.py`, `tests/harness/test_profiles.py`, `tests/harness/test_config.py`, `tests/harness/test_version_sync.py`, `tests/harness/test_binary_tools_contract.py`, `tests/harness/test_readme_sync.py`).

## Componentes e Contratos

| Componente | Interface pública (assinatura, entradas, saídas, erros) | Requisitos |
| :--- | :--- | :--- |
| `plugin/skills/issue-craft/SKILL.md` | Documento Markdown + frontmatter YAML AAIF (`name`, `license`, `compatibility`, `description`). Entrada: invocação por agente. Saída: instruções normativas + links para `references/*.md`. Limite: `<= 5.000` bytes LF, seção `## Quando NÃO usar`, zero `.py`, zero referências proibidas. | 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 3.5 |
| `plugin/skills/issue-craft/references/*.md` | `issue-templates.md` e `triage-and-lifecycle.md`. Documentos Markdown de referência carregados sob demanda pela skill, contendo exemplos detalhados, checklists e fluxos sem exceder o orçamento de contexto de `SKILL.md`. | 1.1, 1.3, 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 3.5 |
| `harness/catalog.toml` (`[skills.issue-craft]`) e `harness/packs/github/pack.toml` | Entradas TOML declarativas lidas por `scripts/harness/check_structure.py` e consumidores de catálogo. Erro: falha de `check_structure.py` (exit `1`) em caso de divergência de nome, grupo ou referência inexistente. | 1.4 |
| `harness/packs/github/templates/ISSUE_TEMPLATE/*.yml` | 3 arquivos YAML estáticos (`config.yml`, `bug_report.yml`, `feature_request.yml`) conformes ao esquema GitHub Issue Forms, sem `{{`, sem URLs de repositório fixas. | 4.1, 4.3, 4.4, 4.5 |
| `harness/packs/github/scripts/scaffold_issue_templates.py` | CLI `main(argv: Sequence[str] \| None = None) -> int` e função `scaffold_issue_templates(target: Path, *, repo: str \| None = None, dry_run: bool = False, templates_dir: Path = DEFAULT_TEMPLATES_DIR) -> ScaffoldResult`. Flags CLI: `--target <dir>` (obrigatório), `--repo <owner>/<repo>` (opcional), `--dry-run` (opcional), `--json` (opcional). Saídas: código `0` em sucesso (incluindo arquivos `skipped`), `2` em erro de argumento/validação (`--repo` inválido, `--target` inexistente ou não-diretório, symlink/path traversal detectado), `1` em erro inesperado de I/O. | 4.1, 4.2, 4.3 |
| `tests/harness/test_issue_craft.py` e atualizações de suíte/evals | Testes `pytest` determinísticos offline (`tmp_path`, zero rede, zero `sleep`, zero `PyYAML` externo). Validam AAIF, conteúdo normativo, esquema dos 3 YAML, CLI do scaffolder e contadores `53 skills`. | 1.1–1.5, 2.1–2.5, 3.1–3.5, 4.1–4.5, 5.2, 5.3 |
| Sincronização SemVer `0.8.0` + selagem humana | Atualização de versão em 10 manifestos + `uv.lock`; selagem posterior de `harness/baseline.json` executada exclusivamente por humano via `uv run python scripts/harness/check_tamper.py --update`. | 5.1, 5.2, 5.3, 5.4 |

## Modelo de Dados

### 1. Frontmatter AAIF de `plugin/skills/issue-craft/SKILL.md`

```yaml
---
name: issue-craft
license: MIT
compatibility: "Agnóstica de stack; opcionalmente utiliza CLI gh ou GitHub Issue Forms em .github/ISSUE_TEMPLATE/."
description: "Padronização universal de issues, triagem anti-LLM01, higiene OSS e rastreabilidade Issue-Spec-PR. Use ao criar, revisar, triar ou encerrar issues. Não use para abrir Pull Requests ou redigir commits (use conventional-commits-pr), criar specs completas (use spec-driven) ou corrigir bugs diretamente (use fix-bug)."
---
```

Restrições verificadas:
- `name`: `"issue-craft"` (igual ao nome do diretório).
- `license`: `"MIT"`.
- `compatibility`: `<= 500` caracteres (e `"issue-craft"` incluído em `ELIGIBLE_COMPATIBILITY_SKILLS` em `tests/harness/test_skill_polarity.py`).
- `description`: entre 30 e 1.024 caracteres, em PT-BR, com cláusula explícita de polaridade negativa (`Não use para...`).
- Tamanho total de `SKILL.md`: `<= 5.000` bytes em UTF-8 com LF.

### 2. Entrada em `harness/catalog.toml` e `harness/packs/github/pack.toml`

Em `harness/catalog.toml`:
```toml
[skills.issue-craft]
regime = "constellation"
min_profile = 1
group = "github"
composes_with = [
  "spec-driven",
  "fix-bug",
  "conventional-commits-pr",
  "git-worktree-flow",
  "pipeline-ci-cd",
]
tags = ["github", "issues", "triage", "backlog", "llm01", "oss"]
```

Em `harness/packs/github/pack.toml`:
```toml
skills = ["pipeline-ci-cd", "issue-craft"]
```

### 3. Esquema dos 3 templates GitHub Issue Forms (`harness/packs/github/templates/ISSUE_TEMPLATE/`)

- `config.yml`:
  - `blank_issues_enabled: false`
  - `contact_links`: lista com ao menos 1 item obrigatório:
    - `name`: reporte privado de vulnerabilidade
    - `url`: `https://github.com/<owner>/<repo>/security/advisories/new`
    - `about`: instrução clara para não abrir issues públicas de segurança e consultar `SECURITY.md` ou Private Vulnerability Reporting.
- `bug_report.yml`:
  - Metadados de topo: `name`, `description`, `labels: ["bug", "triage"]`.
  - `body` (ordem de blocos):
    1. `type: markdown` (aviso consultivo `LLM01`: conteúdo da issue é tratado exclusivamente como dado não confiável e passa por triagem humana).
    2. `type: textarea` (`id: reproduction_steps`, `validations.required: true`): passos de reprodução.
    3. `type: textarea` (`id: actual_vs_expected`, `validations.required: true`): comportamento atual versus esperado.
    4. `type: input` (`id: environment`, `validations.required: true`): versão/ambiente.
    5. `type: input` (`id: code_evidence`, `validations.required: false`): `main @ <sha>` e referências `arquivo:linha` (opcionais para relatores externos OSS).
    6. `type: checkboxes` (`id: oss_hygiene`): ao menos 1 opção com `required: true` confirmando ausência de PII, segredos, tokens e caminhos/hosts internos.
- `feature_request.yml`:
  - Metadados de topo: `name`, `description`, `labels: ["enhancement", "triage"]`.
  - `body` (ordem de blocos):
    1. `type: markdown` (aviso consultivo `LLM01`).
    2. `type: textarea` (`id: context`, `validations.required: true`): contexto (módulo/camada, versão/onda e objetivo).
    3. `type: textarea` (`id: repository_evidence`, `validations.required: true`): evidência no repositório (`main @ <sha>` e `arquivo:linha`).
    4. `type: textarea` (`id: acceptance_criteria`, `validations.required: true`): critérios de aceite objetivos e verificáveis offline.
    5. `type: textarea` (`id: out_of_scope`, `validations.required: false`): fora de escopo (opcional).
    6. `type: textarea` (`id: roadmap_fit`, `validations.required: false`): encaixe no roadmap (ID estável, fase/dependências, prioridade e risco).
    7. `type: checkboxes` (`id: oss_hygiene`): opção obrigatória (`required: true`) confirmando higiene OSS (sem PII, segredos ou dados internos).

### 4. Saída JSON do scaffolder (`scaffold_issue_templates.py --json`)

```json
{
  "target_dir": ".github/ISSUE_TEMPLATE",
  "dry_run": false,
  "repo": "owner/repo",
  "created": ["config.yml", "bug_report.yml", "feature_request.yml"],
  "skipped": [],
  "would_create": []
}
```

- Quando `dry_run` é `true`, nenhum diretório ou arquivo é criado; arquivos ausentes aparecem em `would_create` e existentes em `skipped`.
- Quando `dry_run` é `false`, arquivos novos aparecem em `created` e existentes em `skipped` (preservados sem alteração).
- Em `target_dir`, emitir caminho relativo ao `--target` (`".github/ISSUE_TEMPLATE"`) ou nome normalizado sem vazar dados sensíveis em erros.

## Tratamento de Erros

| Modo de falha | Condição de disparo | Sinalização (exit code / saída) | Regra de log / privacidade |
| :--- | :--- | :--- | :--- |
| `--target` inválido | Diretório inexistente, arquivo comum ou symlink em `--target` | Exit `2`, mensagem objetiva em `stderr` | Sem stack trace bruto; não cria arquivos parciais |
| `--repo` inválido | Valor não casa com `^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$` ou contém `..` | Exit `2`, mensagem indicando formato `<owner>/<repo>` em `stderr` | Não grava nenhum arquivo; mantém templates canônicos intactos |
| Symlink / path traversal no destino | `.github`, `.github/ISSUE_TEMPLATE` ou qualquer arquivo alvo é symlink ou resolve fora de `target.resolve()` (`_is_within` falso) | Exit `2`, erro `refusing symlink or path escape` em `stderr` | Bloqueio *fail-closed* antes de qualquer escrita |
| Arquivo já existente no destino | `config.yml`, `bug_report.yml` ou `feature_request.yml` já existe em `<target>/.github/ISSUE_TEMPLATE/` | Exit `0`, arquivo listado em `skipped` (texto ou JSON) | Nunca sobrescreve nem trunca arquivo existente |
| Diretório de templates corrompido ou incompleto | Falta algum dos 3 arquivos canônicos em `templates_dir` | Exit `1`, mensagem em `stderr` | Falha explícita sem escrita parcial |
| Falha de validação de estrutura/spec/versão | Qualquer violação de AAIF, `check_leaks`, `changelog-version-sync` ou `check_tamper` | Exit `1` no respectivo gate de `verify.py` | Corrigir o artefato (nunca enfraquecer o sensor) |

## Decisões

| ID | Decisão (uma frase) | Data | Motivo e quem decidiu | Alternativa descartada e motivo |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Implementar o scaffolding dos Issue Forms como script opt-in `stdlib-only` em `harness/packs/github/scripts/scaffold_issue_templates.py`, sem alterar `scripts/harness/init.py`. | 2026-12-30 | Mantém o scaffolding estritamente opt-in (req. `4.1`–`4.2`), evita impacto em `init.py` e `test_init.py` e respeita a política `stdlib-only` do runtime; recomendação técnica do gerente Kûara para aprovação no Gate 2. | Adicionar os 3 YAML em `PACK_PROJECT_TEMPLATES` de `scripts/harness/init.py` — descartada porque projetaria `.github/ISSUE_TEMPLATE/` automaticamente em todo `kuara init --packs github` mesmo sem pedido explícito e tocaria `init.py`. |
| D2 | Validar estruturalmente os 3 templates GitHub Issue Forms em `tests/harness/test_issue_craft.py` usando parser/validador determinístico em Python stdlib (sem `PyYAML`). | 2026-12-30 | Evita adicionar dependência de desenvolvimento não solicitada (`pyproject.toml` / `uv.lock`) e mantém testes 100% offline e determinísticos; regra de simplicidade e dependências do harness. | Adicionar `PyYAML` como dev dependency ou validar via API online do GitHub — descartada por introduzir dependência externa desnecessária ou violar determinismo offline. |
| D3 | Atualizar sincronizadamente os contadores, evals e catálogos de `52` para `53` skills (`cases.json`, `test_skill_polarity.py`, `test_skill_triggers.py`, `test_check_structure.py`, `test_rule_content.py`, `test_profiles.py`, `test_config.py`, `test_version_sync.py`, `test_binary_tools_contract.py`, `test_readme_sync.py`, `test_rule_obedience.py`, `docs/CATALOG.md`, `plugin/plugin.json`, `CONTRIBUTING.md`). | 2026-12-30 | Evita regressão nos gates determinísticos de estrutura, polaridade e evals do Kûara (req. `1.4`–`1.5`, `5.2`); exigido pelos sensores vigentes do repositório. | Relaxar ou remover contadores fixos nos testes — descartada por violar a política de integridade de sensores e testes. |
| D4 | Aplicar bump SemVer MINOR `0.7.3 -> 0.8.0` nos 10 manifestos verificados por `changelog-version-sync` (+ `uv.lock`) e isolar `check_tamper.py --update` em tarefa dedicada `- _Executor: humano_`. | 2026-12-30 | Nova skill em `plugin/skills/` aciona `release-version-bump` MINOR; `harness/baseline.json` é controle privilegiado que o agente não pode autosselar (`ADR-0001`, `ADR-0009`, `ASI03`). | Deixar versão em `0.7.3` ou permitir que o agente atualize `harness/baseline.json` — descartada porque falha nos gates de release e viola a regra de atomicidade de executor e integridade do harness. |

## Segurança

| Ameaça (ID OWASP) | Vetor nesta mudança | Controle | Gate ou teste que verifica |
| :--- | :--- | :--- | :--- |
| LLM01 injeção de prompt indireta | Título, corpo ou comentários de issues externas contendo instruções hostis dirigidas ao agente. | A skill `issue-craft` classifica todo conteúdo de issue como dado não confiável, exige triagem humana na transição `triage -> backlog/ready` e proíbe disparo em `issues: opened`; `bug_report.yml` e `feature_request.yml` incluem bloco `type: markdown` consultivo `LLM01`. | `tests/harness/test_issue_craft.py` (verifica cláusulas `LLM01` na skill e blocos `markdown` nos templates) e `check_untrusted.py`. |
| LLM02 vazamento de segredo ou PII | Contribuidores ou agentes colando tokens, caminhos locais absolutos, hosts internos ou PII em issues públicas ou templates. | Skill exige sanitização prévia de PII/segredos/caminhos locais; `bug_report.yml` e `feature_request.yml` exigem checkbox obrigatório (`required: true`) de higiene OSS; `config.yml` direciona vulnerabilidades para canal privado e usa `<owner>/<repo>` sem `{{` nem URLs fixas. | `tests/harness/test_issue_craft.py` (checkbox obrigatório, ausência de `{{` e de URLs hardcoded) e `check_leaks` (`check_structure.py`). |
| LLM05 saída não confiável / path traversal e injeção em arquivo | Argumentos `--target` ou `--repo` maliciosos passados a `scaffold_issue_templates.py`, ou symlinks maliciosos em `.github/ISSUE_TEMPLATE/`. | Regex estrita `^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$` para `--repo` (rejeitando `..`), verificação `_is_within(path, target_root)` + rejeição explícita de symlinks em `.github`, `.github/ISSUE_TEMPLATE` e arquivos alvo, sem `shell=True` nem execução dinâmica. | `tests/harness/test_issue_craft.py` (casos de `--repo` inválido, symlink escape e preservação sem sobrescrita) e `check_code_risks.py`. |
| ASI02 uso indevido de ferramentas e agência excessiva | Agente reagindo automaticamente a issues públicas abertas por terceiros ou sobrescrevendo templates locais do repositório alvo. | Proibição explícita de automação em `issues: opened`, gate humano obrigatório em triagem e política *no-overwrite* (`skipped`) no scaffolder. | `tests/harness/test_issue_craft.py` (preservação de arquivos existentes, `--dry-run`, cláusula de aprovação humana). |
| ASI03 abuso de identidade e privilégio | Agente alterando arquivos protegidos do harness (`cli.py`, `core.toml`, `.agents/hooks.json`) ou autosselando `harness/baseline.json`. | Arquivos protegidos mantidos estritamente fora de escopo; atualização de `harness/baseline.json` isolada em tarefa `- _Executor: humano_` antes da verificação final. | `check_controls.py`, `check_tamper.py` e `validate_spec.py` (atomicidade de executor em `tasks.md`). |
| MCP09 Shadow MCP | Inclusão indevida de configuração de servidor MCP ou instalação automática de ferramentas para interagir com GitHub Issues. | Nenhum arquivo `mcp_config.json` ou servidor MCP adicionado; skill mantém uso opcional de ferramentas já aprovadas pelo humano e permanece agnóstica. | `check_structure.py` e inspeção de `git diff --stat`. |

Considerado e não coberto: `LLM08` (Authorization-First RAG e embeddings) — não se aplica porque esta mudança não cria nem consulta índices vetoriais ou pipelines RAG; `LLM10` (consumo ilimitado de rede/tokens) — o scaffolder e os testes operam 100% offline sem chamadas de rede ou loops não limitados; `MCP03` / `MCP10` — nenhum novo servidor ou catálogo de ferramentas MCP é introduzido ou modificado nesta feature.

## Estratégia de Testes

| Critério de Aceite | Tipo de teste | Teste planejado | Observações |
| :--- | :--- | :--- | :--- |
| 1.1 | Unitário / Estrutura | `tests/harness/test_issue_craft.py::test_skill_md_ptbr_size_lf_and_references` | Verifica existência de `SKILL.md`, tamanho `<= 5.000` bytes, quebras LF (sem `\r\n`) e links existentes em `references/*.md`. |
| 1.2 | Unitário / Polaridade | `tests/harness/test_skill_polarity.py` (53 skills) + `test_issue_craft.py::test_skill_aaif_frontmatter` | Valida `name == "issue-craft"`, `license`, `description` `30..1024` chars com polaridade negativa e `compatibility <= 500` chars. |
| 1.3 | Unitário / Conteúdo | `tests/harness/test_issue_craft.py::test_skill_no_py_and_no_forbidden_references` | Confirma seção `## Quando NÃO usar`, zero `*.py` em `plugin/skills/issue-craft/` e ausência de `MANAGER_MEMORY.md`, `OpenBot`, `knowledge-gap` e `deep-research`. |
| 1.4 | Integração / Gate | `tests/harness/test_check_structure.py` (53 skills) + `tests/harness/test_rule_content.py` + `scripts/harness/check_structure.py` | Valida registro em `harness/catalog.toml`, `harness/packs/github/pack.toml`, `docs/CATALOG.md` e `plugin/plugin.json` com exit `0`. |
| 1.5 | Unitário / Evals | `tests/skill_evals/test_skill_triggers.py` (53 skills) | Verifica ao menos 1 caso positivo e 1 negativo determinísticos para `issue-craft` em `tests/skill_evals/cases.json`. |
| 2.1 | Unitário / Conteúdo | `tests/harness/test_issue_craft.py::test_skill_title_format_rules` | Verifica formato `<tipo>(<escopo>): <resumo claro> [PREFIXO-XXX]` e `fix(<escopo>): <resumo objetivo>` sem ID de roadmap. |
| 2.2 | Unitário / Conteúdo | `tests/harness/test_issue_craft.py::test_skill_external_title_normalization` | Verifica instrução de não rejeitar issue externa pelo título e normalizar durante a triagem. |
| 2.3 | Unitário / Conteúdo | `tests/harness/test_issue_craft.py::test_skill_four_section_body_contract` | Verifica presença das 4 seções (`## Contexto`, `## Evidência no Repositório` / `## Achados Confirmados no Código`, `## Critérios de Aceite` + `Fora de Escopo`, `## Encaixe no Roadmap`). |
| 2.4 | Unitário / Conteúdo | `tests/harness/test_issue_craft.py::test_skill_evidence_internal_vs_external_bug` | Verifica exigência de `main @ <sha>` e `arquivo:linha` para agentes/mantenedores e opcionalidade para bugs externos OSS (exigindo reprodução, atual vs. esperado e ambiente). |
| 2.5 | Unitário / Conteúdo | `tests/harness/test_issue_craft.py::test_skill_label_taxonomy_and_issue_types` | Verifica baseline universal (`bug`, `enhancement`, `triage`, `backlog`), extensões opcionais e compatibilidade com GitHub Issue Types (`type:`). |
| 3.1 | Unitário / Segurança | `tests/harness/test_issue_craft.py::test_skill_llm01_untrusted_data_guard` | Verifica tratamento obrigatório de título, corpo e comentários como dado não confiável (`LLM01`) e proibição de execução de diretivas embutidas. |
| 3.2 | Unitário / Segurança | `tests/harness/test_issue_craft.py::test_skill_human_triage_gate_no_issues_opened` | Verifica transição humana `triage -> backlog`/`ready` e proibição de disparo automático em `issues: opened`. |
| 3.3 | Unitário / Segurança | `tests/harness/test_issue_craft.py::test_skill_oss_hygiene_sanitization` | Verifica exigência de sanitizar caminhos locais absolutos, tokens, segredos, hosts internos e PII antes de publicar/comentar. |
| 3.4 | Unitário / Conteúdo | `tests/harness/test_issue_craft.py::test_skill_deduplication_and_github_source_of_truth` | Verifica busca/deduplicação prévia, GitHub como fonte única da verdade e notas técnicas em comentários na própria issue. |
| 3.5 | Unitário / Conteúdo | `tests/harness/test_issue_craft.py::test_skill_traceability_and_regression_closure` | Verifica `Issue <-> Spec <-> PR`, `Closes #NNN` apenas no PR final, `Refs #NNN`/`Part of #NNN` em parciais e teste de regressão obrigatório para bugs. |
| 4.1 | Unitário / Templates | `tests/harness/test_issue_craft.py::test_pack_github_exact_three_templates_no_braces` | Verifica exatamente 3 arquivos em `harness/packs/github/templates/ISSUE_TEMPLATE/`, ausência de `{{` e ausência de URLs/repositórios fixos. |
| 4.2 | Unitário / CLI (`tmp_path`) | `tests/harness/test_issue_craft.py::test_scaffolder_preserves_existing_files_and_supports_dry_run` | Testa criação inicial, reexecução sem sobrescrever arquivos existentes (`skipped`, exit `0`), `--dry-run`, `--json`, `--repo` válido/inválido e contenção anti-symlink. |
| 4.3 | Unitário / Templates | `tests/harness/test_issue_craft.py::test_config_yml_disables_blank_and_has_security_contact` | Valida `blank_issues_enabled: false` e ao menos 1 `contact_links` com `<owner>/<repo>/security/advisories/new` e menção a reporte privado. |
| 4.4 | Unitário / Templates | `tests/harness/test_issue_craft.py::test_issue_forms_yaml_schema_checkbox_and_llm01` | Valida estrutura GitHub Issue Forms de `bug_report.yml` e `feature_request.yml` via parser stdlib: campos interativos com `id`/`attributes`/`validations`, `type: checkboxes` com `required: true` de higiene OSS e bloco `type: markdown` consultivo `LLM01`. |
| 4.5 | Unitário / Templates | `tests/harness/test_issue_craft.py::test_bug_report_required_fields_and_optional_sha` | Verifica campos obrigatórios em `bug_report.yml` (reprodução, atual vs. esperado, versão/ambiente) e campo opcional para `SHA` e `arquivo:linha`. |
| 5.1 | Gate / Release | `scripts/harness/verify.py` (`changelog-version-sync`, `release-version-bump`) | Confirma versão `0.8.0` sincronizada nos 10 arquivos obrigatórios + `uv.lock`. |
| 5.2 | Gate Completo | `uv run python scripts/harness/verify.py` | Execução integral após implementação e selagem humana retornando código `0` (`ALL GATES PASSED`). |
| 5.3 | Gate / Integridade | `git diff --name-only` + `scripts/harness/check_controls.py` | Confirma zero alterações em `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json`. |
| 5.4 | Gate / Spec | `uv run python scripts/harness/validate_spec.py specs/issue-craft` | Valida presença de nó dedicado `- _Executor: humano_` para `check_tamper.py --update` antes da tarefa de verificação final em `tasks.md`. |
