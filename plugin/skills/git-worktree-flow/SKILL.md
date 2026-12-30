---
name: git-worktree-flow
license: MIT
compatibility: "Requer Git >= 2.30 (git worktree), hook git_workflow/pr_confirmation (--agent antigravity|claude|all|auto) e verify.py."
description: "Padroniza o ciclo Git em branch de feature, com worktree dedicada opcional (../wt-<repo>-<slug>), commits livres após tarefas com verify --fast verde, push livre em branch de feature e pedido explícito de permissão para abrir Pull Request. Não use para criar PRs sem gh/MCP via REST (use pr-via-rest-api) ou orquestração multi-repositório (use ecosystem-delivery-orchestrator)."
---

# Fluxo Git com Branch de Feature, Worktree e PR (`git-worktree-flow`)

Define o ciclo padrão para qualquer alteração no repositório: branch de feature obrigatória, worktree opcional, commits frequentes após gates verdes e controle humano na abertura de Pull Requests.

Consulte comandos exatos de worktree, `spec_sync.py` e limpeza em [Worktree e Política Git](references/worktree-e-politica-git.md).

## Quando NÃO usar

- Para coordenar lotes paralelos entre múltiplos repositórios (`batch-plan` e `cleanup-worktrees`) -> use [ecosystem-delivery-orchestrator](../ecosystem-delivery-orchestrator/SKILL.md).
- Para publicar PR via API REST HTTPS quando `gh` e GitHub MCP estão ausentes -> use [pr-via-rest-api](../pr-via-rest-api/SKILL.md).
- Para redigir mensagens Conventional Commits e resumo de PR -> combine com [conventional-commits-pr](../conventional-commits-pr/SKILL.md).

## 1. Preparação da Branch e Worktree

- **Proibido editar, commitar ou dar push em `main`/`master`:** a guarda `git_workflow` bloqueia mutações na branch principal. Verifique `git branch --show-current` e `git rev-parse --git-dir` vs `--git-common-dir` (se já estiver em worktree, não crie outra aninhada).
- **Sincronização segura:** em `main`/`master`, apenas `git pull --ff-only origin main` é permitido antes de ramificar (`git pull --rebase` e `git merge` permanecem bloqueados).
- **Ramificação:** use `git switch -c <feat|fix|chore>/<slug> origin/main` (frente única) ou `git worktree add ../wt-<repo>-<slug> -b <feat|fix|chore>/<slug> origin/main` (trabalho paralelo). Instale dependências dentro da própria worktree (`uv sync` / `npm ci`), nunca com symlinks de `.venv`/`node_modules`.

## 2. Cadência de Commit e Push

- **Commit livre na branch de feature:** após cada tarefa relevante com `verify --fast` (ou lint/testes rápidos) verde, faça `git add` seletivo e `git commit`.
- **Push livre em branch de feature:** `git push -u origin <feat|fix|chore>/<slug>` é livre; proibido `--force`, `reset --hard`, `clean -f`, `branch -D` e `--no-verify`.

## 3. Abertura Coordenada de Pull Request

- **Nunca abra PR sem permissão explícita:** em **Antigravity** e **Claude Code** (`--agent antigravity|claude|all|auto`), a trava `pr_confirmation` atua em modo **fail-closed**.
- **Anti-defasagem:** rode `git fetch origin; git rev-list --left-right --count origin/main...HEAD` antes do PR; se houver commits atrás de `origin/main`, integre-os e reexecute `verify`.
- **Entrega coordenada (`spec_sync.py`):** valide `parity` (`PARITY VALID`), gere `pr-links`, peça aprovação e registre via `record-pr` conforme [worktree-e-politica-git.md](references/worktree-e-politica-git.md).

## 4. Limpeza Pós-Merge

- Após o merge, sincronize `main` com `git pull --ff-only origin main` e remova worktrees com `git worktree remove` + `git worktree prune` (nunca `rm -rf`).
