---
trigger: model_decision
description: "Padronização de entregas: Conventional Commits 1.0.0, Pull Requests com evidência real e blast radius, CHANGELOG Keep a Changelog + SemVer e Patch Notes factuais."
---

# Governança de Entregas (`release-craft`)

Padroniza como mudanças são registradas em commits, revisadas em Pull Requests e comunicadas em `CHANGELOG.md` e Patch Notes.

## 1. Conventional Commits e Atomicidade

- Formato obrigatório: `<tipo>[escopo opcional][!]: <descrição imperativa>` (tipos: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `ci`, `build`, `perf`).
- Cada commit representa uma unidade coesa com sensores rápidos verdes (`verify --fast` ou testes/lint do projeto), sem misturar refatoração alheia ao escopo nem segredos.
- Mudanças incompatíveis usam `!` no cabeçalho ou rodapé `BREAKING CHANGE: <impacto e migração>`.

## 2. Pull Requests Estruturados

- Todo PR declara: **Resumo** (1–3 frases objetivas), **Raio de Impacto** (contratos/esquemas afetados), **Evidência Real** (saída dos gates executados após a última edição) e **Rollback** (passos objetivos).
- Nunca declare testes ou gates como aprovados sem ter executado após a última alteração; siga a skill `conventional-commits-pr`.

## 3. CHANGELOG e Patch Notes Factuais

- `CHANGELOG.md` segue **Keep a Changelog 1.1.0** (`# Changelog`, `## [Unreleased]` ou `## [X.Y.Z] - YYYY-MM-DD`, subseções `Added/Changed/Deprecated/Removed/Fixed/Security` ou equivalentes em PT-BR) e **SemVer 2.0.0**.
- Os gates `changelog-sanity` (`--check-version-sync`) e `version-bump` (`--require-bump`) garantem paridade entre `CHANGELOG.md` e os manifestos e exigem incremento SemVer (`MINOR` em `feat`/novo pack/skill/agente; `PATCH` em `fix` de produto ou edição de `CHANGELOG.md`).
- Patch Notes para usuários seguem os **3 Pilares (Verdade, Acesso e Privacidade)**: no máximo `3` entregas visíveis derivadas do diff real, separando refatorações internas em `held_back` e omitindo PII/segredos; siga a skill `changelog-patch-notes` (e, para Patch Notes em vídeo de 25–45 s, componha com a skill opcional `--skills product-video-tutorial`).

## 4. Release automática (opt-in)

- Para publicar tags e GitHub Releases após merge em `main`, copie o template de workflow `release.yml` do pack `github` (pasta templates/workflows do pack) para `.github/workflows/release.yml` (adoção manual opt-in).
- Configure `RELEASE_DEFAULT_DRAFT` (`"false"` = publicado, `"true"` = sempre rascunho); o input `draft` em `workflow_dispatch` só força rascunho e nunca publica quando o padrão for `"true"`; sufixos `-` aplicam `--prerelease`.
- O job `release` só roda em `refs/heads/main` (`if: github.ref == 'refs/heads/main'`); `workflow_dispatch` em outra branch não cria tag nem Release.
- A execução é idempotente: Release existente resulta em no-op, tag sem Release publica apenas a Release (`--verify-tag`) quando a tag aponta para o commit do run (`GITHUB_SHA`; caso contrário o job falha) e somente `HTTP 404` dispara criação de tag anotada.
- **Limites do `GITHUB_TOKEN`:** tags criadas com `GITHUB_TOKEN` não disparam outros workflows `on: push: tags`; Tag Rulesets que exijam assinatura ou bloqueiem o bot fazem a criação da tag falhar.
