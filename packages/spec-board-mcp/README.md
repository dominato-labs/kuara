# spec-board-mcp

Servidor MCP `stdio` local **somente leitura** que expõe o estado determinístico de especificações (`specs/<feature>/`) via `validate_spec.py --json` (`spec-state.v1`) e o recurso `ui://spec-board/app.html`.

Este pacote vive isolado fora de `plugin/` e `scripts/harness/` e só deve ser instalado/habilitado pelo usuário de forma opt-in (conforme `MCP09`).

## Pré-requisitos

- Node.js `>= 22`
- Python `>= 3.11` com `scripts/harness/validate_spec.py` no repositório alvo

## Instalação, Build e Testes

```bash
npm --prefix packages/spec-board-mcp install
npm --prefix packages/spec-board-mcp run typecheck
npm --prefix packages/spec-board-mcp run build
npm --prefix packages/spec-board-mcp test
```

## Resolução da Raiz do Workspace

O servidor resolve a raiz do workspace na seguinte ordem de precedência (6 camadas):

1. Parâmetro opcional `workspace` da ferramenta (`open_spec_board` / `get_spec_snapshot`), confinado estritamente às worktrees retornadas por `git worktree list --porcelain` do repositório-base (ou apenas ao próprio workspace-base em diretórios não-Git); qualquer outro caminho é rejeitado com `WORKSPACE_NOT_ALLOWED`.
2. Argumento CLI `--workspace <dir>` ou `--workspace=<dir>`
3. Variável `SPEC_BOARD_WORKSPACE`
4. MCP `roots` (`roots/list` com timeout de `3000` ms, aceitando apenas URIs `file://` de diretórios locais existentes, priorizando o primeiro com `specs/` e invalidando o cache ao receber `notifications/roots/list_changed`)
5. Variável `CLAUDE_PROJECT_DIR`
6. `process.cwd()`

### Transparência de Workspace, Polling e Divergência

- **Metadados de workspace:** a raiz efetivamente lida, a branch (ou `HEAD destacado`) e o commit curto (`7–12` dígitos hexadecimais) são exibidos no resumo textual, no cabeçalho do painel, em `spec-state.v1` (`workspaceGit`) e nas mensagens de erro, com degradação graciosa para apenas a raiz em pastas não-Git.
- **Polling no painel:** o controlador da UI preserva o `workspace` ativo em todas as atualizações automáticas e manuais (`refresh`, `pollTick`, `selectFeature`).
- **Divergência entre worktrees (`worktreeDivergence`):** quando a mesma `feature` possui diferenças nos arquivos monitorados (`requirements.md`, `design.md`, `tasks.md`, `progress.md`, `spec.meta.json`) em worktrees irmãs, o servidor emite `worktreeDivergence` em `spec-state.v1` e exibe um aviso no resumo textual e no cabeçalho do painel, com limites determinísticos (`20` worktrees irmãs, `1 MiB` por arquivo, orçamento de `3000` ms e symlinks externos ignorados).

## Configuração em Repositório Consumidor (Escopo `user`)

Registre o servidor uma única vez no escopo `user` com o caminho absoluto de `server.mjs`, **sem** `--workspace`, para que ele acompanhe a sessão ativa:

```json
{
  "mcpServers": {
    "spec-board-mcp": {
      "type": "stdio",
      "command": "node",
      "args": ["/path/to/ai-harness/packages/spec-board-mcp/dist/server.mjs"]
    }
  }
}
```

> Kits antigos cujo `validate_spec.py` não suporta `--json` retornam `VALIDATOR_UNSUPPORTED` com a raiz, o script encontrado e a orientação de atualizar o kit.

## Variáveis de Ambiente

- `SPEC_BOARD_WORKSPACE`: caminho absoluto da raiz do workspace contendo `specs/`.
- `CLAUDE_PROJECT_DIR`: fallback automático quando `workspace`, `--workspace`, `SPEC_BOARD_WORKSPACE` e MCP `roots` não estão definidos (antes de `process.cwd()`).
- `SPEC_BOARD_APP_HTML`: override opcional do caminho de `app.html`.

## Segurança e Modelo de Confiança (*Workspace Trust*)

- Somente leitura: nenhuma mutação em `specs/` ou arquivos de configuração MCP.
- Confinamento de worktree (`WORKSPACE_NOT_ALLOWED`): o parâmetro opcional `workspace` aceita apenas caminhos canônicos (`realpath`) pertencentes às worktrees listadas por `git worktree list --porcelain` do repositório-base (ou igualdade estrita com o workspace-base fora do Git), bloqueando *path traversal*, subdiretórios arbitrários, prefixos `-`, bytes `\0` e symlinks externos antes de invocar `validate_spec.py`.
- Validação estrita de `feature` (`^[a-z0-9][a-z0-9-]{0,63}$`) com verificação de `lstat`/`realpath` dentro de `<workspace>/specs/`.
- Confinamento do validador: `validate_spec.py` resolvido no workspace também passa por `lstat`/`realpath` dentro da raiz do workspace; o servidor usa apenas o Python do sistema (nunca `.venv` do repositório aberto) e repassa uma allowlist mínima de variáveis de ambiente (`PATH`, `SYSTEMROOT`/`COMSPEC`/`PATHEXT`, `HOME`/`USERPROFILE`, `TMP`/`TEMP`/`TMPDIR`, `AI_HARNESS_SYNC_DIR`, `PYTHONUTF8`, `PYTHONIOENCODING`), impedindo vazamento de tokens globais do usuário.
- **Workspace Trust em escopo `user`:** ao registrar o servidor globalmente em escopo `user`, `open_spec_board` executa `validate_spec.py` presente no repositório aberto — habilite/use o servidor apenas em workspaces confiáveis. A raiz efetivamente lida (além de branch/commit e aviso de divergência) é exibida intencionalmente no resumo, no painel e nos erros para transparência operacional (sem jamais vazar alvos externos de symlinks ou stack traces).
- Subprocessos `git` (`execFile("git", ..., { shell: false })`) com allowlist mínima de variáveis de ambiente e timeout de `3000` ms; subprocesso `validate_spec.py --json` invocado exclusivamente com `shell: false` e timeout máximo de `10_000` ms.
