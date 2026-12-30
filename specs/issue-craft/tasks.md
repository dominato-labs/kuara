# Plano de Implementação: Padronização de Issues (issue-craft)

## Visão Geral

A implementação da feature `issue-craft` está dividida em 3 fatias verticais sequenciais (7 subtarefas executáveis), sempre seguindo Red -> Green (teste antes da implementação):

1. **Skill `issue-craft`, catálogo, pack `github` e evals (`52 -> 53` skills):** cobertura de testes AAIF/conteúdo/polaridade/evals seguida da criação da skill universal em `plugin/skills/issue-craft/` e atualização dos catálogos e contadores.
2. **Templates opt-in `.github/ISSUE_TEMPLATE/` e scaffolder `stdlib-only` no pack `github`:** testes determinísticos em `tmp_path` (sem `PyYAML`) seguidos da criação dos 3 formulários YAML e do script `harness/packs/github/scripts/scaffold_issue_templates.py`.
3. **Versionamento SemVer `0.8.0`, selagem humana e checkpoint final:** bump MINOR sincronizado nos 10 manifestos + `uv.lock` (+ constantes de versão nos testes), nó exclusivo de selagem humana de `harness/baseline.json` (`- _Executor: humano_`) e verificação integral (`verify.py` completo + revisões independentes).

Regras do plano:

- As tarefas executam de cima para baixo; `_Depende de:_` aponta exclusivamente para tarefas anteriores, sem ciclos e sem dependências para frente.
- **Atomicidade de executor:** a selagem de `harness/baseline.json` é isolada no nó dedicado `3.2` com `- _Executor: humano_`, posicionado antes do checkpoint final `3.3`.
- Toda tarefa de implementação valida com `pytest` e `uv run python scripts/harness/verify.py --fast` antes do commit (exceto `3.1`, cujo `check_tamper` aguarda a selagem humana em `3.2`); a tarefa final exige `uv run python scripts/harness/verify.py` completo (`ALL GATES PASSED`).
- Arquivos protegidos (`scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml`, `.agents/hooks.json`) permanecem estritamente inalterados.

## Tarefas

- [x] 1. Skill `issue-craft`, catálogo, pack `github` e evals (`52 -> 53` skills)
  - [x] 1.1 Escrever os testes da skill `issue-craft`, adicionar casos em `tests/skill_evals/cases.json` e atualizar contadores/listas `52 -> 53` (devem falhar)
    - Criar `tests/harness/test_issue_craft.py` com testes determinísticos offline cobrindo: tamanho `<= 5.000` bytes LF em PT-BR e links existentes em `references/*.md`; frontmatter AAIF (`name`, `license`, `description` `30..1024` chars com polaridade negativa, `compatibility <= 500` chars); seção `## Quando NÃO usar`, zero `.py` e ausência de `MANAGER_MEMORY.md`, `OpenBot`, `knowledge-gap` e `deep-research`; formato de título Conventional Commits (`<tipo>(<escopo>): <resumo claro> [PREFIXO-XXX]` e `fix(<escopo>): <resumo objetivo>` sem ID de roadmap) e normalização sem rejeição de títulos externos; corpo em 4 seções (`## Contexto`, `## Evidência no Repositório` / `## Achados Confirmados no Código`, `## Critérios de Aceite` com `Fora de Escopo`, `## Encaixe no Roadmap`); evidência obrigatória (`main @ <sha>` e `arquivo:linha`) para internos vs. opcional para bugs externos OSS; taxonomia baseline (`bug`, `enhancement`, `triage`, `backlog`) + extensões e GitHub Issue Types (`type:`); guardas `LLM01`, triagem humana (`triage -> backlog`/`ready`) proibindo disparo em `issues: opened`, higiene OSS, deduplicação prévia com GitHub como fonte única da verdade e rastreabilidade bidirecional (`Closes #NNN` apenas no PR final, `Refs #NNN`/`Part of #NNN` em parciais, teste de regressão obrigatório).
    - Adicionar ao menos 1 caso positivo e 1 caso negativo determinísticos para `issue-craft` em `tests/skill_evals/cases.json`.
    - Atualizar os contadores e listas `52 -> 53` (incluindo `ELIGIBLE_COMPATIBILITY_SKILLS` e `github.skills`) em `tests/harness/test_skill_polarity.py`, `tests/skill_evals/test_skill_triggers.py`, `tests/skill_evals/test_rule_obedience.py`, `tests/skill_evals/eval_runner.py`, `tests/harness/test_check_structure.py`, `tests/harness/test_rule_content.py`, `tests/harness/test_profiles.py`, `tests/harness/test_config.py`, `tests/harness/test_version_sync.py`, `tests/harness/test_binary_tools_contract.py` e `tests/harness/test_readme_sync.py`.
    - Confirmar que os novos testes falham antes da implementação da skill (fase Red).
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 3.5_
  - [x] 1.2 Implementar `plugin/skills/issue-craft/` e registrar a skill no catálogo, pack `github`, documentação e manifestos (`53 skills`)
    - Criar `plugin/skills/issue-craft/SKILL.md` (`<= 5.000` bytes UTF-8 com LF, PT-BR, frontmatter AAIF com polaridade negativa e seção `## Quando NÃO usar`, sem arquivos `.py` e sem referências proibidas).
    - Criar `plugin/skills/issue-craft/references/issue-templates.md` (modelos completos de título, corpo em 4 seções para feature/proposta vs. bug interno vs. bug externo OSS e tabela de taxonomia de labels/GitHub Issue Types) e `plugin/skills/issue-craft/references/triage-and-lifecycle.md` (triagem humana `triage -> backlog`/`ready`, checklist anti-`LLM01`, sanitização OSS, deduplicação prévia e rastreabilidade `Issue <-> Spec <-> PR`).
    - Registrar `issue-craft` em `harness/catalog.toml`, `harness/packs/github/pack.toml`, `harness/packs/github/rules/github.md` (ponteiro em `## Skills Relacionadas`), `docs/CATALOG.md`, `CONTRIBUTING.md`, `README.md` e manifestos do plugin (`53 skills`).
    - Executar a suíte `pytest` afetada e `uv run python scripts/harness/verify.py --fast` até ficarem verdes (fase Green).
    - _Demo: uv run pytest tests/harness/test_issue_craft.py tests/harness/test_skill_polarity.py tests/skill_evals/test_skill_triggers.py -q && uv run python scripts/harness/verify.py --fast_
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 2.4, 2.5, 3.1, 3.2, 3.3, 3.4, 3.5_
    - _Depende de: 1.1_
- [x] 2. Templates opt-in `.github/ISSUE_TEMPLATE/` e scaffolder `stdlib-only` no pack `github`
  - [x] 2.1 Escrever os testes dos 3 templates GitHub Issue Forms e do scaffolder `scaffold_issue_templates.py` em `tests/harness/test_issue_craft.py` (devem falhar)
    - Adicionar em `tests/harness/test_issue_craft.py` validação estrutural `stdlib-only` (sem `PyYAML`) dos 3 templates em `harness/packs/github/templates/ISSUE_TEMPLATE/`: presença exata de `config.yml`, `bug_report.yml` e `feature_request.yml`, ausência de delimitadores de template proibidos e de URLs/repositórios fixos; `config.yml` com `blank_issues_enabled: false` e ao menos 1 entrada obrigatória em `contact_links` para reporte privado de vulnerabilidades; `bug_report.yml` e `feature_request.yml` conformes ao esquema GitHub Issue Forms (campo interativo distinto de `markdown` com `id`/`attributes`/`validations`, `type: checkboxes` com `required: true` de higiene OSS e bloco `type: markdown` consultivo `LLM01`); `bug_report.yml` exigindo reprodução, comportamento atual versus esperado e ambiente/versão com `SHA` e `arquivo:linha` opcionais.
    - Adicionar testes determinísticos em `tmp_path` para `harness/packs/github/scripts/scaffold_issue_templates.py`: criação inicial em `.github/ISSUE_TEMPLATE/`, preservação sem sobrescrita (`skipped`, exit `0`), `--dry-run`, `--json`, `--repo` válido (`<owner>/<repo>`) e inválido (exit `2`), `--target` inválido (exit `2`) e contenção anti-symlink / path traversal (exit `2`).
    - Confirmar que os novos testes falham antes da implementação dos templates e do scaffolder (fase Red).
    - _Requisitos: 4.1, 4.2, 4.3, 4.4, 4.5_
    - _Depende de: 1.2_
  - [x] 2.2 Criar os 3 templates YAML opt-in e o scaffolder `stdlib-only` no pack `github`
    - Criar `harness/packs/github/templates/ISSUE_TEMPLATE/config.yml`, `harness/packs/github/templates/ISSUE_TEMPLATE/bug_report.yml` e `harness/packs/github/templates/ISSUE_TEMPLATE/feature_request.yml` usando apenas o placeholder `<owner>/<repo>`, sem delimitadores de template proibidos e sem URLs fixas.
    - Implementar `harness/packs/github/scripts/scaffold_issue_templates.py` (`stdlib-only`, Python `>= 3.11`, tipagem compatível com `pyright` strict e `ruff` limpo) com interface CLI `--target`, `--repo`, `--dry-run`, `--json`, política *no-overwrite* (`skipped`) e proteção *fail-closed* contra symlinks e path traversal.
    - Executar `pytest`, `ruff`, `pyright` e `uv run python scripts/harness/verify.py --fast` até ficarem verdes (fase Green).
    - _Demo: uv run pytest tests/harness/test_issue_craft.py -q && uv run ruff check harness/packs/github/scripts/scaffold_issue_templates.py && uv run pyright harness/packs/github/scripts/scaffold_issue_templates.py && uv run python scripts/harness/verify.py --fast_
    - _Requisitos: 4.1, 4.2, 4.3, 4.4, 4.5_
    - _Depende de: 2.1_
- [ ] 3. Versionamento SemVer `0.8.0`, selagem humana e checkpoint final
  - [x] 3.1 Sincronizar versão SemVer MINOR `0.7.3 -> 0.8.0` nos 10 manifestos, `uv.lock` e testes de versão
    - Atualizar a versão de `0.7.3` para `0.8.0` em `CHANGELOG.md`, `pyproject.toml`, `src/kuara/__init__.py`, `plugin/plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.antigravity-plugin/plugin.json`, `gemini-extension.json`, `scripts/harness/doctor.py`, `README.md`, `uv.lock` e constantes de versão nos testes (`tests/harness/test_version_sync.py`, `tests/harness/test_packaging_cli.py`, `tests/harness/test_check_structure.py`).
    - Conferir via `git diff --name-only` que `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json` permanecem intactos.
    - Validar `changelog-version-sync` e `release-version-bump` via `uv run python harness/policies/release/scripts/check_changelog.py --check-version-sync --require-bump` (aguardando `3.2` para selagem humana de `harness/baseline.json`).
    - _Demo: uv run python harness/policies/release/scripts/check_changelog.py --check-version-sync --require-bump && git diff --name-only_
    - _Requisitos: 5.1, 5.3_
    - _Depende de: 2.2_
  - [x] 3.2 Selar `harness/baseline.json` após o bump de `scripts/harness/doctor.py`
    - Executar `uv run python scripts/harness/check_tamper.py --update` para atualizar o hash de `harness/baseline.json` com os artefatos aprovados da entrega.
    - _Executor: humano_
    - _Demo: uv run python scripts/harness/check_tamper.py_
    - _Requisitos: 5.3, 5.4_
    - _Depende de: 3.1_
  - [ ] 3.3 Checkpoint final: `verify.py` completo, inspeção de diff, revisões independentes e fechamento de `progress.md`
    - Executar `uv run python scripts/harness/verify.py` completo e confirmar saída `0` (`ALL GATES PASSED`), incluindo `changelog-version-sync`, `release-version-bump`, `check_controls` e `check_tamper`.
    - Reler `git diff --stat` confirmando escopo cirúrgico, zero segredos/PII e integridade dos arquivos protegidos.
    - Obter `VEREDITO: PASS` independente de `code-reviewer` e `security-auditor` em contexto novo e atualizar `specs/issue-craft/progress.md` com as evidências finais.
    - _Demo: uv run python scripts/harness/verify.py_
    - _Requisitos: 5.1, 5.2, 5.3, 5.4_
    - _Depende de: 3.2_

## Notas

- **Arquivos protegidos fora de escopo:** `scripts/harness/cli.py`, `src/kuara/cli.py`, `harness/core.toml` e `.agents/hooks.json` não devem ser modificados em nenhuma etapa (`ADR-0001`, `ADR-0009`).
- **Scaffolding estritamente opt-in:** `scripts/harness/init.py` não é alterado; a projeção de `.github/ISSUE_TEMPLATE/` ocorre exclusivamente mediante execução explícita de `harness/packs/github/scripts/scaffold_issue_templates.py`.
- **Sem novas dependências:** os testes de validação estrutural YAML em `tests/harness/test_issue_craft.py` e o scaffolder usam somente biblioteca padrão Python `>= 3.11`.
- **Sem automação em `issues: opened` nem MCP:** nenhum workflow GitHub Actions reativo a issues externas e nenhuma configuração de servidor MCP são incluídos nesta entrega.
- **Etapa 4 fora de escopo:** nenhuma alteração em `~/.gemini/config/` é realizada durante a execução desta spec.
