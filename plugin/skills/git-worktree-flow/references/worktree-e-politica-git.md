# Worktrees Dedicadas, Política Git e Fechamento Coordenado de PRs

Referência operacional para preparação de branches/worktrees, sincronização com `origin/main` e fechamento coordenado de PRs via `spec_sync.py`.

## 1. Preparação da Branch e Worktree

1. **Verificar contexto atual:**
   - `git branch --show-current` mostra a branch. Em `main`/`master` a guarda `git_workflow` bloqueia edição, commit e push: troque de branch antes de editar.
   - Compare `git rev-parse --git-dir` e `git rev-parse --git-common-dir`. Se diferirem, a sessão já está em uma worktree: continue nela e **não** crie outra aninhada.
2. **Sincronizar branch base antes de ramificar (opcional):**
   - Em `main`/`master`, `git pull --ff-only origin main` (ou `master`) é permitido para sincronizar o checkout principal. `git pull` sem `--ff-only`, `git pull --rebase` e `git merge` permanecem bloqueados em `main`/`master`.
3. **Escolha do diretório de trabalho:**
   - **Checkout atual (frente única):**
     ```bash
     git fetch origin
     git switch -c <feat|fix|chore>/<slug> origin/main
     ```
   - **Worktree dedicada (paralelo ou checkout ocupado):**
     ```bash
     git fetch origin
     git worktree add ../wt-<repo>-<slug> -b <feat|fix|chore>/<slug> origin/main
     ```
   (Em repositórios locais sem remoto `origin`, use `main` como base.)
4. **Dependências por worktree:** execute `uv sync` (ou `pnpm install` / `npm ci`) dentro da própria worktree. **Nunca** crie symlinks de `.venv` ou `node_modules` entre worktrees.

## 2. Checagem de Defasagem e Abertura de PR

- Verifique commits ausentes antes de abrir PR:
  ```bash
  git fetch origin; git rev-list --left-right --count origin/main...HEAD
  ```
  Se o contador à esquerda for `> 0`, integre `origin/main` (`git rebase origin/main` ou `git merge origin/main`) e reexecute `verify` antes de pedir abertura do PR.
- **Trava por provedor (`--agent antigravity|claude|all|auto`):** em **Antigravity** e **Claude Code**, o hook `PreToolUse` (`pr_confirmation`, *fail-closed* em ambos) exige confirmação interativa (`force_ask` / `ask`) para abrir PR. Sem `gh` nem GitHub MCP, use `pr_via_rest_api.py --request-approval` e aguarde aprovação explícita antes de passar `--approved-by` e `--approval-ref`.
- Apresente sempre: resumo objetivo, lista de commits, saída real de `verify` e veredito da revisão.

## 3. Fechamento Coordenado de PRs Sincronizados

Em entregas `cross-repo` ou ondas `same-repo` coordenadas por `../../../scripts/spec_sync.py`, mantenha estritamente `1` sessão por repositório:

1. Confirme zero defasagem executando `git fetch origin; git rev-list --left-right --count origin/main...HEAD` e reexecute `verify` se houver rebase/merge.
2. Execute `python ../../../scripts/spec_sync.py parity --correlation-id <id>` e exija `PARITY VALID` antes de prosseguir.
3. Gere o bloco de vínculo com `python ../../../scripts/spec_sync.py pr-links --correlation-id <id> --participant <chave>` e peça aprovação explícita ao usuário via `pr_confirmation` (ou `pr_via_rest_api.py --request-approval`).
4. Após abrir o PR aprovado, registre-o com `python ../../../scripts/spec_sync.py record-pr --correlation-id <id> --participant <chave> --pr-number <N> --pr-url <URL> --head-sha <SHA>`. Se o Ledger sinalizar `cross_ref_pending` no PR irmão, atualize a descrição do PR irmão somente após confirmação explícita do usuário e finalize com `record-pr --cross-ref-synced`.

## 4. Limpeza Pós-Merge

- Após o merge, `git pull --ff-only origin main` é permitido na `main`/`master`.
- Nunca apague worktrees com `rm -rf`; use:
  ```bash
  git worktree remove ../wt-<repo>-<slug>
  git worktree prune
  ```
- Liste `git worktree list` para remover worktrees antigas cujos PRs já foram mesclados.
